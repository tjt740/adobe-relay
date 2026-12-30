"""Read-only production checks for official OpenAI image account tests. No request replay."""
from pathlib import Path
import datetime as dt, fcntl, hashlib, json, os, re, shutil, subprocess, time, urllib.request

root=Path('/opt/adobe-relay')
app='adobe-relay-app-1'
def run(*args):
    return subprocess.run(args,capture_output=True,check=True,timeout=14,text=True).stdout.strip()
def log(data):
    print('IMAGE_TEST_PREFLIGHT',json.dumps(data,sort_keys=True),flush=True)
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
    lua="""local slots=0 local waiting=0 local c='0' local n=0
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
    until c=='0' or n>=100
    return cjson.encode({account_slots=slots,waiting=waiting,complete=c=='0'})"""
    return json.loads(redis('EVAL_RO',lua,'0'))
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
    log(dict(at=now(),version=revision[1] if revision else None,tag=live if re.fullmatch(r'adobe-relay:[\w.-]+',live) else 'unexpected',image=d['Image'],started=d['State']['StartedAt'],healthy=d['State']['Health']['Status'],app_limit=d['HostConfig']['Memory'],cpus=os.cpu_count(),disk_free_gib=shutil.disk_usage(root).free//2**30,release_script=release_hash,canary=active,existing_release=any((root/'releases').glob('*image*400*'))))
if __name__=='__main__':
    summary()
    for i in range(4):
        if i: time.sleep(10)
        log(sample())

