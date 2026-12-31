"""Operate the authorized release with exact CI artifacts and preserved guards."""
import base64,datetime,hashlib,json,os,pathlib,re,subprocess,sys
phase,sha,build=sys.argv[1:]
from image_candidate import TARGET,CURRENT,RUN
assert phase in ['preflight','prepare','start','resume-drain','status','verify']
assert sha==TARGET and build==RUN and not sys.flags.optimize
assert re.fullmatch('[0-9a-f]{40}',sha) and build.isdigit()
root='/opt/adobe-relay/releases/image-size-auto-20261231'
options=['-i',os.environ.get('PRIMARY_SSH_IDENTITY',str(pathlib.Path.home()/'.ssh/deploy_key')),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
target='root@103.173.179.143'
# Pin the migrated production host using the previously recorded host public key.
known=pathlib.Path('creative_primary_hosts')
known.write_text('103.173.179.143 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPsfyzfkVQh9erpMYJ0ccGN0oZB7LdVWgoO8cnoe1kPq\n')
options+=['-o','UserKnownHostsFile='+str(known),'-o','IdentitiesOnly=yes','-o','HostKeyAlgorithms=ssh-ed25519']
def remote(script):return subprocess.run(['ssh',*options,target,'python3 -'],input=script,text=True,check=True,timeout=900)
def copy(paths,dest=root+'/'):subprocess.run(['scp',*options,*map(str,paths),target+':'+dest],check=True,timeout=300)
folder=pathlib.Path(__file__).parent
staged=['rolling.py', 'audit.py', 'load-candidate.py', 'driver.py', 'observe.py', 'business-verify.py', 'api-verify.py', 'route-guard-review.py', 'verify-deployment.py', 'resume-drain.py', 'review-credentials.py', 'backup_guard.py', 'route_guard.py', 'current_result.py', 'readiness.py', 'migration-manifest.json', 'image_candidate.json']
checksums={name:hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in staged}
release_hash=hashlib.sha256(pathlib.Path('deploy/primary/release.sh').read_bytes()).hexdigest()
readiness=(folder/'readiness.py').read_text()
if phase in ['prepare','start','preflight']:
 remote(readiness+f"""
assert hashlib.sha256((root/'deploy/primary/release.sh').read_bytes()).hexdigest()=='{release_hash}'
summary()
verify_date()
quiet_window('{CURRENT}')
verify_date()
""")
if phase=='preflight' or phase=='prepare':
 # Exercise the same read-only snapshot before creating a directory, tag or backup.
 snapshot_source=(folder/'audit.py').read_text().split("if __name__")[0]
 remote(snapshot_source+'''
baseline=snapshot()
print('AUDITED_BASELINE',json.dumps({'services':len(baseline['containers']), 'accounts':len(baseline['account_state']), 'manual':len(baseline['manual_proxy_account_ids']), 'docs_active':'ActiveState=active' in baseline['docs_process']}))
assert baseline['containers'][APP]['image']==OLD_IMAGE
assert len(baseline['containers'])==7
assert not ROOT.exists()
assert not subprocess.check_output(['docker','image','ls','-q',ROLLBACK_IMAGE]).strip()
''')
if phase=='preflight':pass
elif phase=='prepare':
 ci=json.loads(subprocess.check_output(['gh','api','repos/tjt740/adobe-relay/actions/runs/'+build]))
 assert ci['head_sha']==sha and ci['status']=='completed' and ci['conclusion']=='success' and ci['path']=='.github/workflows/deploy-adobe-relay.yml'
 subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('source_guard.py')),sha],check=True)
 artifact=pathlib.Path(os.environ.get('PRIMARY_RELEASE_ARTIFACT','release-artifact'))
 archive=artifact/'release-images.tar.gz';digest=hashlib.sha256(archive.read_bytes()).hexdigest()
 assert pathlib.Path(str(archive)+'.sha256').read_text().split()==[digest,archive.name]
 (artifact/'ci-proof.json').write_text(json.dumps({'application_sha':sha,'workflow_run':int(build),'conclusion':'success','archive_sha256':digest}))
 remote(f"import pathlib; r=pathlib.Path('{root}'); assert not r.exists(); r.mkdir(mode=0o700); (r/'artifact').mkdir(mode=0o700)")
 copy([folder/name for name in staged])
 copy([archive,pathlib.Path(str(archive)+'.sha256'),artifact/'ci-proof.json'],root+'/artifact/')
 release_hash=hashlib.sha256(pathlib.Path('deploy/primary/release.sh').read_bytes()).hexdigest()
 remote(f"""import fcntl,hashlib,importlib.util,json,pathlib,subprocess,sys,datetime
orchestration=open('/opt/adobe-relay/shared/.adobe-deploy.lock','a');fcntl.flock(orchestration,fcntl.LOCK_EX|fcntl.LOCK_NB)
r=pathlib.Path('{root}')
assert hashlib.sha256(pathlib.Path('/opt/adobe-relay/deploy/primary/release.sh').read_bytes()).hexdigest()=='{release_hash}'
for name,digest in {checksums!r}.items(): assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
(r/'expected-sha').write_text('{sha}');(r/'expected-run').write_text('{build}')
if not (r/'before.json').exists():subprocess.run([sys.executable,str(r/'audit.py'),'before'],check=True)
spec=importlib.util.spec_from_file_location('audit',r/'audit.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
if not (r/'installed-migrations-before.json').exists():a.save('installed-migrations-before.json',json.loads(a.sql("SELECT json_object_agg(filename,checksum) FROM schema_migrations")))
if not (r/'premigration-backup.json').exists():
 lock=open('/opt/adobe-relay/.release.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 d=pathlib.Path('/opt/adobe-relay/backups')/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-before-image-size-auto-20261231');d.mkdir(mode=0o700)
 with (d/'database.dump').open('wb') as f:subprocess.run(['docker','exec','adobe-relay-postgres-1','pg_dump','-U','sub2api','-d','sub2api','-Fc'],stdout=f,check=True,timeout=180)
 with (d/'database.dump').open('rb') as f:subprocess.run(['docker','exec','-i','adobe-relay-postgres-1','pg_restore','--list'],stdin=f,stdout=subprocess.DEVNULL,check=True,timeout=60)
 a.save('premigration-backup.json',{{'path':str(d),'verified':True,'sha256':hashlib.file_digest((d/'database.dump').open('rb'),'sha256').hexdigest()}})
 lock.close()
if not (r/'image-loaded.json').exists():subprocess.run([sys.executable,str(r/'load-candidate.py')],check=True)
proof=json.loads((r/'image-loaded.json').read_text())
assert proof['sha']=='{sha}' and proof['workflow_run']==int('{build}') and proof['changed_routing'] is False
print('VERIFIED_PREPARE',proof['sha'],proof['image_id'],proof['archive_sha256'])
""")
elif phase=='start':
 remote(f"""import json,pathlib,subprocess,hashlib,sys
r=pathlib.Path('{root}')
assert (r/'expected-sha').read_text().strip()=='{sha}' and json.loads((r/'image-loaded.json').read_text())['sha']=='{sha}'
assert (r/'expected-run').read_text().strip()=='{build}'
assert hashlib.sha256(pathlib.Path('/opt/adobe-relay/deploy/primary/release.sh').read_bytes()).hexdigest()=='{release_hash}'
for name,digest in {checksums!r}.items(): assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
sys.path.insert(0,str(r))
import audit as a
old=a.inspect(a.APP)
assert old['Config']['Image']==a.OLD_IMAGE and a.inspect(a.ROLLBACK_IMAGE)['Id']==old['Image']==a.inspect(a.OLD_IMAGE)['Id']
assert old['Id']==json.loads((r/'before.json').read_text())['containers'][a.APP]['id']
assert a.inspect('adobe-relay:{sha}')['Id']==json.loads((r/'image-loaded.json').read_text())['image_id']
assert a.inspect('adobe-relay:{sha}')['Id']!=old['Image']
assert json.loads((r/'premigration-backup.json').read_text())['verified']
assert not (r/'progress.json').exists(), 'Already started; inspect saved evidence'
subprocess.run(['systemd-run','--unit=image-size-auto-20261231-release','--collect','--property=WorkingDirectory={root}','--property=StandardOutput=append:{root}/driver.log','--property=StandardError=append:{root}/driver.log','/usr/bin/python3',str(r/'driver.py')],check=True)
print(json.dumps({{'driver_dispatched':True,'application_sha':'{sha}'}}))
""")
elif phase=='resume-drain':
 copy([pathlib.Path(__file__).with_name('resume-drain.py')])
 remote(f"""import subprocess,pathlib,json
r=pathlib.Path('{root}');p=json.loads((r/'progress.json').read_text())
assert p['step']=='failed' and "'drain-canary'" in p['error']
assert not (r/'canary-drain-retry-1.json').exists()
subprocess.run(['systemd-run','--unit=image-size-auto-20261231-drain-retry1','--collect','--property=WorkingDirectory={root}','--property=StandardOutput=append:{root}/driver.log','--property=StandardError=append:{root}/driver.log','/usr/bin/python3',str(r/'resume-drain.py')],check=True)
print('Existing canary natural drain continuation dispatched')
""")
# Keep supervising this single detached release. A timeout here never stops
# customer requests, relaunches the driver, or causes another rollout.
if phase=='start':
 remote(f"""import pathlib,time,json
r=pathlib.Path('{root}')
assert (r/'expected-sha').read_text().strip()=='{sha}'
end=time.monotonic()+780
shown=None
while time.monotonic()<end:
    try:
        step=json.loads((r/'progress.json').read_text())
    except (FileNotFoundError,json.JSONDecodeError):
        time.sleep(3)
        continue
    marker=(step.get('step'),step.get('state'))
    if marker!=shown:
        print('IMAGE_SIZE_RELEASE_PROGRESS',step.get('at'),marker,flush=True)
        shown=marker
    if marker==('complete','done'):break
    if marker[0]=='failed':raise RuntimeError('Review driver progress before taking further action')
    time.sleep(10)
else:raise TimeoutError('Handoff continues independently; inspect status, do not redeploy')
""")

 phase='verify'
if phase in ('verify','status'):
 remote(readiness+f"""
summary()
log(sample())
r=Path('{root}')
for name in ('rolling-old-drained','rolling-canary-drained','image-loaded','premigration-backup','rolling-prepared','rolling-route-canary','rolling-route-canonical','rolling-finished','progress','rolling-old-drain-progress','rolling-canary-drain-progress','after','api-verification','observation','deployment-verification'):
 p=r/(name+'.json')
 if not p.is_file():continue
 record=json.loads(p.read_text())
 fields=('at','step','state','sha','candidate_sha','workflow_run','image_id','application_sha','verified','backup','passed','temporary_redirect','temporary_container_removed','temporary_nat_rule_removed','rolling_lease_removed','status')
 result={{k:record[k] for k in fields if k in record}}
 if record.get('samples'):
  result['last_sample']=record['samples'][-1]
  result['count']=len(record['samples'])
 print(name,json.dumps(result))
logpath=r/'driver.log'
if logpath.exists():
 for line in logpath.read_text(errors='replace').splitlines()[-24:]:
  if re.match(r'^(?:  File "/opt/adobe-relay/releases/image-size-auto-20261231/[a-z-]+.py", line [0-9]+|[A-Za-z]+Error:)',line):
   print(line.split(':')[0][:135])
""")
if phase=='verify':
 remote(f"""import pathlib,subprocess,sys,json,importlib.util,datetime
r=pathlib.Path('{root}')
assert (r/'expected-sha').read_text().strip()=='{sha}'
assert json.loads((r/'progress.json').read_text())['step']=='complete'
import hashlib
for name,digest in {checksums!r}.items(): assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest,name
assert (r/'expected-run').read_text().strip()=='{build}'
spec=importlib.util.spec_from_file_location('audit',r/'audit.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
before=json.loads((r/'before.json').read_text());current=a.snapshot();preserved=a.check_preserved(before,current)
others={{name:{{'pid':a.inspect(name)['State']['Pid'],'started':item['started'],'restarts':item['restarts'],'image':item['image'],'resources':item['resources']}} for name,item in current['containers'].items() if name!=a.APP}}
assert all(item['started']==before['containers'][name]['started'] and item['restarts']==before['containers'][name]['restarts'] for name,item in others.items())
if not (r/'process-preservation.json').exists():a.save('process-preservation.json',{{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'passed':True,'other_processes':others,'docs_process':current['docs_process'],'preserved':preserved}})
for script,out in [('business-verify.py','business-verification.json'),('review-credentials.py','credential-change-review.json'),('route-guard-review.py','route-guard-review.json'),('api-verify.py','api-verification.json'),('observe.py','observation.json'),('verify-deployment.py','deployment-verification.json')]:
 if not (r/out).exists():subprocess.run([sys.executable,str(r/script)],check=True,timeout=240)
""")
if phase in ('status','verify'):
 remote(readiness+f"""
r=Path('{root}')
if (r/'rolling-route-canary.json').exists():
    t=dt.datetime.fromisoformat(json.loads((r/'rolling-route-canary.json').read_text())['at']).isoformat()
    assert (r/'expected-sha').read_text().strip()=='{sha}'
    sql_stmt=f'''BEGIN READ ONLY;SET LOCAL statement_timeout='8s';
    WITH span AS (SELECT '{{t}}'::timestamptz AS since),
    errs AS (SELECT status_code, count(*) AS n FROM ops_error_logs,span
              WHERE created_at>=since and status_code>=400 GROUP BY status_code),
    checks AS (SELECT (extra->>'last_check_at')::timestamptz AS checked,
       extra->>'last_check_success' AS success,extra->>'last_check_status_code' AS code
       FROM accounts WHERE platform='openai' AND type='apikey' AND deleted_at IS NULL)
    SELECT json_build_object('since',since,'until',now(),
        'image_usage',(SELECT count(*) FROM usage_logs WHERE created_at>=since AND image_count>0),
        'images',(SELECT coalesce(sum(image_count),0) FROM usage_logs WHERE created_at>=since AND image_count>0),
        'http_errors',(SELECT json_object_agg(status_code,n) FROM errs),
        'post_switch_latest_key_checks',(SELECT count(*) FROM checks WHERE checked>=since),
        'latest_key_checks_passed',(SELECT count(*) FROM checks WHERE checked>=since AND success='true'),
        'latest_key_checks_400',(SELECT count(*) FROM checks WHERE checked>=since AND code='400'))
    FROM span; COMMIT;'''
    log(json.loads(run('docker','exec','adobe-relay-postgres-1','psql','-U','sub2api','-d','sub2api','-Atq','-v','ON_ERROR_STOP=1','-c',sql_stmt)))
    for who in [app,'adobe-relay-memory-canary']:
        if not run('docker','ps','-q','--filter','name=^/'+who+'$'):continue
        d=json.loads(run('docker','inspect',who))[0]
        log(dict(live=who,health=d['State']['Health']['Status'],restarts=d['RestartCount'],oom=d['State']['OOMKilled'],image=d['Image']))
""")
if phase in ('status','verify'):
 remote(readiness+f"""
r=Path('{root}')
if (r/'rolling-route-canary.json').is_file():
    t=dt.datetime.fromisoformat(json.loads((r/'rolling-route-canary.json').read_text())['at']).isoformat()
    q=f'''BEGIN READ ONLY; SET LOCAL statement_timeout='8s';
    WITH e AS (
       SELECT status_code AS code,
       CASE WHEN request_path ~ '/admin/accounts/[^/]+/test' THEN 'admin-account-test'
            WHEN request_path LIKE '%/images/edits%' THEN 'image-edits'
            WHEN request_path LIKE '%/images/generations%' THEN 'image-generations'
            ELSE 'other' END AS endpoint,
       CASE WHEN concat_ws(' ',error_message,upstream_error_message) ILIKE '%response_format%' THEN 'mentions-response-format'
            WHEN concat_ws(' ',error_message,upstream_error_message) ~* 'invalid size|invalid image dimensions|no compatible size|divisible by 16|longest edge|unknown parameter.*resolution' THEN 'image-dimensions-or-resolution'
            WHEN concat_ws(' ',error_message,upstream_error_message) ~* 'safety system|content_policy_violation|moderation_blocked|safety_violations|safety_critical|safety_violation' THEN 'safety-message'
            ELSE 'other' END AS reason
       FROM ops_error_logs WHERE created_at>='{{t}}'::timestamptz AND status_code>=400
    ) SELECT json_agg(x) FROM (SELECT code, endpoint, reason,count(*) AS n FROM e GROUP BY 1,2,3 ORDER BY 1,2,3) x; COMMIT;'''
    log(dict(error_groups=json.loads(run('docker','exec','adobe-relay-postgres-1','psql','-U','sub2api','-d','sub2api','-Atq','-v','ON_ERROR_STOP=1','-c',q) or '[]')))
""")

if phase=='verify':
 remote(readiness+f"""
r=Path('{root}')
assert json.loads((r/'deployment-verification.json').read_text())['application_sha']=='{sha}'
assert verified_app('{sha}')['Image']==json.loads((r/'image-loaded.json').read_text())['image_id']
since=json.loads((r/'rolling-route-canonical.json').read_text())['at']
report=subprocess.run(['docker','logs','--since',since,'--tail','20000',app],text=True,capture_output=True,check=True,timeout=20)
lines=report.stdout.splitlines()+report.stderr.splitlines()
log(dict(canonical_since=since,adapted_size_attempts=sum('image size adapted from=' in l for l in lines),transparent_repair_logs=sum('transparent edit repaired count=' in l for l in lines),busy_skips=sum('transparent edit skipped: local slots busy' in l for l in lines),deploy_verified=True))
""")
