"""Run the already-reviewed code handoff, retaining every accepted request."""
import datetime, fcntl, json, os, pathlib, subprocess, sys, traceback

ROOT=pathlib.Path('/opt/adobe-relay/releases/transparent-edits-20261231')
SHA=(ROOT/'expected-sha').read_text().strip()
def progress(step,state,**extra):
 obj={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'step':step,'state':state,**extra}
 p=ROOT/'progress.json';p.write_text(json.dumps(obj,ensure_ascii=False));p.chmod(0o600)
 print(json.dumps(obj,ensure_ascii=False),flush=True)
def run_step(name,args,timeout=1700):
 progress(name,'running')
 subprocess.run(args,cwd=ROOT,check=True,timeout=timeout)
 progress(name,'done')
if __name__=='__main__':
 os.umask(0o077)
 orchestration=open('/opt/adobe-relay/shared/.adobe-deploy.lock','a');fcntl.flock(orchestration,fcntl.LOCK_EX|fcntl.LOCK_NB)
 lock=open(ROOT/'driver.lock','a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (ROOT/'after.json').exists(),'Already complete'
 heartbeat=None
 try:
  run_step('prepare-candidate',[sys.executable,str(ROOT/'rolling.py'),'prepare','--sha',SHA])
  heartbeat=subprocess.Popen([sys.executable,str(ROOT/'rolling.py'),'heartbeat'])
  for step in ['route-canary','drain-old']:
   run_step(step,[sys.executable,str(ROOT/'rolling.py'),step])
  import readiness
  state=readiness.verified_app('c955e43e6b96b2f2cc5de57dc7d3a12e09a081eb')
  assert state['Id']==json.loads((ROOT/'rolling-prepared.json').read_text())['old_id']
  import rolling
  assert rolling.rule_present() and rolling.health(6667)
  assert rolling.redis('GET',rolling.LEASE)==rolling.RID
  assert not rolling.pending_uploads(rolling.APP)
  assert not any(v for p,v in rolling.slot_prefixes().items() if p!=json.loads((ROOT/'rolling-prepared.json').read_text())['canary_prefix'])
  assert rolling.running_checks_observation()==0
  run_step('canonical-recreate',['bash','/opt/adobe-relay/deploy/primary/release.sh','adobe-relay:'+SHA,'adobe-relay:c955e43e6b96b2f2cc5de57dc7d3a12e09a081eb','--keep-canary-on-failure'],timeout=600)
  for step in ['route-canonical','drain-canary','cleanup']:
   run_step(step,[sys.executable,str(ROOT/'rolling.py'),step])
  run_step('preservation-verification',[sys.executable,str(ROOT/'audit.py'),'after'],timeout=180)
  run_step('runtime-verification',[sys.executable,str(ROOT/'audit.py'),'verify'],timeout=180)
  progress('complete','done')
 except Exception as e:
  progress('failed','attention_required',error=str(e)[:400]);traceback.print_exc();raise
 finally:
  # On a failed handoff leave heartbeat alive to protect accepted canary slots.
  if heartbeat is not None and (ROOT/'rolling-finished.json').exists():heartbeat.terminate();heartbeat.wait(timeout=10)
