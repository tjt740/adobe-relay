"""Load only the exact successful CI artifact; leave routing and current data intact."""
import datetime, hashlib, json, os, subprocess
from pathlib import Path

ROOT=Path('/opt/adobe-relay/releases/transparent-edits-20261231')
SHA=(ROOT/'expected-sha').read_text().strip()
RUN=int((ROOT/'expected-run').read_text())
os.umask(0o077)
def inspect(name):return json.loads(subprocess.check_output(['docker','inspect',name],text=True))[0]
proof=json.loads((ROOT/'artifact/ci-proof.json').read_text())
assert proof['application_sha']==SHA and proof['workflow_run']==RUN and proof['conclusion']=='success'
archive=ROOT/'artifact/release-images.tar.gz'
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
assert digest==proof['archive_sha256']
assert (ROOT/'artifact/release-images.tar.gz.sha256').read_text().split()==[digest,'release-images.tar.gz']
before=json.loads((ROOT/'before.json').read_text())
old=inspect('adobe-relay-app-1')
assert old['Id']==before['containers']['adobe-relay-app-1']['id']
assert old['Config']['Image']=='adobe-relay:c955e43e6b96b2f2cc5de57dc7d3a12e09a081eb'
assert not (ROOT/'image-loaded.json').exists(),'Candidate already loaded; inspect its saved evidence'
p=subprocess.run(['docker','load','--input',str(archive)],text=True,capture_output=True,timeout=180)
(ROOT/'image-load.log').write_text(p.stdout+p.stderr)
assert p.returncode==0,'Image load failed; no traffic changed'
image=inspect('adobe-relay:'+SHA)
assert old['Id']==inspect('adobe-relay-app-1')['Id']
assert old['Image']==inspect('adobe-relay:before-transparent-edits-20261231')['Id']
assert inspect(old['Config']['Image'])['Id']==old['Image']
version=subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','/app/sub2api',image['Id'],'-version'],text=True,stderr=subprocess.STDOUT,timeout=20)
assert 'commit: '+SHA in version and 'Sub2API 0.2.19' in version
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sha':SHA,'workflow_run':RUN,'image_id':image['Id'],'archive_sha256':digest,'changed_routing':False}
(ROOT/'image-loaded.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out))
