"""Operate the authorized release with exact CI artifacts and preserved guards."""
import base64,datetime,hashlib,json,os,pathlib,re,subprocess,sys
phase,sha,build=sys.argv[1:]
assert phase in ['preflight','prepare','start','resume-drain','review-operator-edits','docs-access','status','verify','archive']
assert re.fullmatch('[0-9a-f]{40}',sha) and build.isdigit()
root='/opt/adobe-relay/releases/account-status-unified-20261112'
options=['-i',os.environ.get('PRIMARY_SSH_IDENTITY',str(pathlib.Path.home()/'.ssh/deploy_key')),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=20','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
target='root@173.234.15.150'
def remote(script):return subprocess.run(['ssh',*options,target,'python3 -'],input=script,text=True,check=True,timeout=900)
def copy(paths,dest=root+'/'):subprocess.run(['scp',*options,*map(str,paths),target+':'+dest],check=True,timeout=300)
# Preflight-only operator branch, for the currently deployed account-status baseline.
if phase != 'preflight' or sha != '871822afc3d6b30d51a2abbbbbcddf5644cd5f89' or build != '43165084326':
    raise SystemExit('Only read-only preflight on the last reviewed application is permitted')
remote(pathlib.Path(__file__).with_name('image_test_preflight.py').read_text())
