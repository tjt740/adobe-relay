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

# Do not change routes, invoke the application binary or print raw config or logs.
def check(label, fn):
    try:log({label:fn()})
    except Exception as e:log({label:type(e).__name__})
def route():
    text=run('nginx','-T')
    result=[]
    for block in re.split(r'(?m)^# configuration file ',text):
        if not re.search(r'creative\.cheap|sub2api|adobe-relay|:6666\b',block): continue
        result.append({'conf':block.partition(':')[0][:140] if block.startswith('/etc/nginx/') else 'include',
            'upstream':sorted(set(re.findall(r'(?m)^\s*(?:proxy_pass\s+https?://|server\s+)([\w.:-]+)(?=[/;\s])',block)))[:30],
            'domain':'creative.cheap' in block,'is_default':bool(re.search(r'listen .*default_server',block))})
    return result
def apps():
    d=inspect()
    def info(d):
        pid=d['State']['Pid']
        exe=Path('/proc')/str(pid)/'exe'
        return dict(name=d['Name'],started=d['State']['StartedAt'],state=d['State']['Status'],restarts=d['RestartCount'],
          health=d['State'].get('Health',{}).get('Status'),tag=d['Config']['Image'],image=d['Image'],limit=d['HostConfig']['Memory']//2**20,
          exe=os.readlink(exe) if exe.exists() else None,mode=d['HostConfig']['NetworkMode'],ports=d['NetworkSettings']['Ports'],
          mounts=[(m['Source'],m['Destination']) for m in d['Mounts'] if m['Destination'].startswith('/app') and 'data' not in m['Destination']],
          wd=d['Config']['Labels'].get('com.docker.compose.project.working_dir'))
    log(info(d))
    for line in run('docker','ps','--format','{{.Names}} {{.Image}}').splitlines():
        name=line.split()[0]
        if name!=app and re.search('adobe-relay:|sub2|creative|adobe.+app|nginx',line,re.I):
            log(info(json.loads(run('docker','inspect',name))[0]))
    return sorted([p.name for p in Path('/opt').iterdir() if re.search(r'sub2|adobe|relay|creative',p.name,re.I)])
def processes():
    out=[]
    for p in Path('/proc').glob('[0-9]*'):
        try:
            exe=os.readlink(p/'exe')
            if not re.search(r'sub2api|adobe-relay|creative-relay',exe,re.I):continue
            out.append(dict(exe=exe,wd=os.readlink(p/'cwd'),pid=p.name,
             digest=hashlib.sha256((p/'exe').read_bytes()).hexdigest(),
             service=re.findall(r'[\w.-]+\.service',(p/'cgroup').read_text())))
        except OSError:pass
    return out
def health(public,local=False):
    url='https://creative.cheap/health' if public else 'http://127.0.0.1:6666/health'
    cmd=['curl','-sS','--max-time','8','--noproxy','*','--output','/dev/null','--write-out','%{http_code}']
    if local:cmd+=['--resolve','creative.cheap:443:127.0.0.1']
    r=subprocess.run(cmd+[url],capture_output=True,text=True,timeout=10)
    return {'code':r.stdout[:3],'exit':r.returncode}
def ports():
    return sorted(set(re.findall(r'(?m):(\d+)\s+\S+\s+users:\(\("(sub2api|nginx|adobe-relay|docker-proxy)"',run('ss','-lntp'))))[:36]
def db_time():
    stmt="BEGIN READ ONLY;SET LOCAL statement_timeout='5s';SELECT now(),(SELECT created_at FROM usage_logs ORDER BY id DESC LIMIT 1),(SELECT max(id) FROM accounts);COMMIT;"
    return run('docker','exec','adobe-relay-postgres-1','psql','-U','sub2api','-d','sub2api','-Atq','-v','ON_ERROR_STOP=1','-c',stmt)
log(dict(at=now(),locks_free=locks_available(),load1=os.getloadavg()[0],ram_mib=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])//1024))
for label,fn in [('relay',apps),('proxy',route),('running',processes),('app_ports',ports),('public',lambda:health(True)),('origin_tls',lambda:health(True,True)),('old_health',lambda:health(False)),('db_latest',db_time),('db',rate),('slots',counts),('lease_free',lambda:redis('EXISTS','concurrency:rolling_deployment')=='0')]:
    check(label,fn)
