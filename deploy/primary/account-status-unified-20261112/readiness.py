"""Read-only production checks for official image request compatibility. No request replay."""
from pathlib import Path
import datetime as dt, fcntl, hashlib, json, os, re, shutil, subprocess, time, urllib.request

root=Path('/opt/adobe-relay')
app='adobe-relay-app-1'
def run(*args):
    return subprocess.run(args,capture_output=True,check=True,timeout=14,text=True).stdout.strip()
def log(data):
    print('TRANSPARENT_EDIT_CHECK',json.dumps(data,sort_keys=True),flush=True)
def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()
def inspect():
    return json.loads(run('docker','inspect',app))[0]
def locks_available():
    held=[]
    try:
        for path in [root/'.release.lock',root/'shared/.adobe-deploy.lock',Path('/opt/adobe-team-cookie/.release.lock'),Path('/opt/adobe-team-cookie/.incremental-release.lock')]:
            f=path.open('r')
            held.append(f)
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    finally:
        for f in held: f.close()
def redis(*args):
    return run('docker','exec','adobe-relay-redis-1','redis-cli','--raw',*args)
def rate():
    statement="""SELECT json_build_object(
    'ok_5m',(SELECT count(*) FROM usage_logs WHERE created_at > now()-interval '5 minutes'),
    'http5xx_5m',(SELECT count(*) FROM ops_error_logs WHERE created_at > now()-interval '5 minutes' AND status_code>=500),
    'checks',(SELECT count(*) FROM accounts WHERE deleted_at IS NULL AND extra->'okad_connection_test'->>'state'='running'))"""
    return json.loads(run('docker','exec','adobe-relay-postgres-1','psql','-U','sub2api','-d','sub2api','-Atq','-v','ON_ERROR_STOP=1','-c',"BEGIN READ ONLY;SET LOCAL statement_timeout='6s';"+statement+';COMMIT;'))
def counts():
    lua="""local slots=0 local waiting=0 local c=ARGV[1] local n=0
    repeat
      local res=redis.call('SCAN',c,'COUNT',400)
      c=res[1] n=n+1
      for _,k in ipairs(res[2]) do
        if string.match(k,'^concurrency:account:%d+$') and redis.call('TYPE',k).ok=='zset' then
          slots=slots+redis.call('ZCARD',k)
        elseif string.match(k,'^concurrency:wait:%d+$') or string.match(k,'^wait:account:%d+$') then
          waiting=waiting+tonumber(redis.call('GET',k) or 0)
        end
      end
    until c=='0' or n>=16
    return cjson.encode({account_slots=slots,waiting=waiting,cursor=c})"""
    slots=waiting=0
    cursor='0'
    for _ in range(64):
        batch=json.loads(redis('EVAL_RO',lua,'0',cursor))
        slots+=batch['account_slots']
        waiting+=batch['waiting']
        cursor=batch['cursor']
        if cursor=='0':
            return dict(account_slots=slots,waiting=waiting,complete=True)
    raise RuntimeError('Concurrency scan incomplete')
def sample():
    d=inspect()
    with urllib.request.urlopen('http://127.0.0.1:6666/health',timeout=5) as response:
        health=response.status
    raw=run('nsenter','-t',str(d['State']['Pid']),'-n','ss','-nti','state','established','sport = :8080')
    uploads=sum(1 for block in re.split(r'\n(?=\S)',raw)[1:] if int((re.search(r'bytes_sent:(\d+)',block) or ['','0'])[1])<=128)
    data=dict(at=now(),health=health,locks_free=locks_available(),lease_free=redis('EXISTS','concurrency:rolling_deployment')=='0',load1=os.getloadavg()[0],ram_available_mib=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])//1024,inputs=uploads,restarts=d['RestartCount'],oom=d['State']['OOMKilled'],container=d['Id'][:12])
    for kind,func in [('db',rate),('redis',counts)]:
        try:data.update(func())
        except Exception as exc:data[kind+'_read_error']=type(exc).__name__
    return data
def summary():
    d=inspect()
    output=subprocess.run(['docker','exec',app,'/app/sub2api','-version'],capture_output=True,text=True,timeout=10)
    revision=re.search(r'commit: ([a-f0-9]{40})',output.stdout+output.stderr)
    release_hash=hashlib.sha256((root/'deploy/primary/release.sh').read_bytes()).hexdigest()
    active='adobe-relay-memory-canary' in run('docker','ps','-a','--format','{{.Names}}').splitlines()
    live=d['Config']['Image']
    log(dict(at=now(),version=revision[1] if revision else None,tag=live if re.fullmatch(r'adobe-relay:[\w.-]+',live) else 'unexpected',image=d['Image'],started=d['State']['StartedAt'],healthy=d['State']['Health']['Status'],app_limit=d['HostConfig']['Memory'],cpus=os.cpu_count(),disk_free_gib=shutil.disk_usage(root).free//2**30,release_script=release_hash,canary=active,existing_release=(root/'releases'/'image-size-auto-20261231').exists()))

# Gate only the start of the rollout, never interrupt an in-flight drain.
def require_headroom(row):
    if not (row['complete'] and row['waiting'] == 0 and row['account_slots'] <= 12
            and row['inputs'] <= 16 and row['checks'] <= 2
            and row['load1'] < min(5.0, (os.cpu_count() or 1) * 0.4)
            and row['ram_available_mib'] >= 8192 and row['health'] == 200
            and row['http5xx_5m'] <= 2 and row['http5xx_5m'] <= 0.02 * row['ok_5m']
            and not row['oom']):
        raise RuntimeError('Not a quiet window, or observations incomplete')
def verified_app(expected):
    state=inspect()
    assert state['Config']['Image']=='adobe-relay:'+expected and state['State']['Health']['Status']=='healthy'
    ver=subprocess.run(['docker','exec',app,'/app/sub2api','-version'],capture_output=True,text=True,check=True,timeout=10)
    assert 'commit: '+expected in ver.stdout+ver.stderr
    return state
def quiet_window(expected, count=7):
    state=verified_app(expected)
    assert state['Image']=='sha256:21ca96db8bc44c7cd0cfbe83d33d27be8cd6a4ab1b0aa2207756609d96ea017d'
    # Compare the live executable with the exact digest-pinned, previously verified image.
    expected_binary=run('docker','run','--rm','--pull=never','--network=none','--read-only','--entrypoint=/bin/busybox',state['Image'],'sha256sum','/app/sub2api').split()[0]
    assert hashlib.sha256(Path('/proc/{}/exe'.format(state['State']['Pid'])).read_bytes()).hexdigest()==expected_binary
    assert run('adobe-relay','ps','-q','app')==state['Id']
    assert state['HostConfig']['Memory']==9395240960 and state['HostConfig']['CpuShares']==8192
    assert state['HostConfig']['MemorySwap']==18790481920
    assert all(m['Type']=='bind' and m['Destination']!='/app/sub2api' for m in state['Mounts'])
    for f,h in [('resources.yml','23c392286a478b8227a8de7cd0721e98da328b038465c6745a604ecf17c9f9f6'),('compose.yml','ae199e1eb32f183134d23236665150570f5e2ae665daa98c94b14b538e8ffbc6'),('clash.yml','33c7365798952139c1cb9d1a79350a9051247704422d58279d14b1f70303fd3f')]:
        assert hashlib.sha256((root/'shared'/f).read_bytes()).hexdigest()==h, f
    service=json.loads(run('adobe-relay','config','--format','json'))['services']['app']
    settings=service['environment']
    assert service['image']==state['Config']['Image']
    assert int(service['mem_limit'])==9395240960 and int(service['cpu_shares'])==8192
    assert settings['GOMAXPROCS']=='6' and settings['GOMEMLIMIT']=='3072MiB'
    live=dict(e.split('=',1) for e in state['Config']['Env'])
    assert all(live.get(k)==v for k,v in settings.items()),'App environment differs from compose'
    assert all((root/'shared'/f).exists() for f in ['.env','data/config.yaml'])
    assert all(shutil.which(n) for n in ('iptables','nsenter','ss','systemd-run'))
    assert '127.0.0.1:6666' in run('nginx','-T')
    assert all(p not in run('ss','-lnt') for p in [':6667 '])
    assert not run('docker','ps','-a','-q','--filter','name=^/adobe-relay-memory-canary$')
    assert shutil.disk_usage(root).free > 6 * 1024**3
    assert '6667' not in run('iptables-save','-t','nat')
    base=(state['Id'][:12],state['RestartCount'])
    for index in range(count):
        if index: time.sleep(10)
        r=sample()
        log(r)
        assert (r['container'],r['restarts']) == base and r['locks_free'] and r['lease_free']
        require_headroom(r)
    assert verified_app(expected)['Id']==state['Id']
def verify_date():
    assert dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()=='2026-12-31'
