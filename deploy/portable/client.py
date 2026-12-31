"""Use the repository's existing pinned deploy target. Do not expose settings or process output."""
import ast
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile

TRUSTED='4601ccb818e1c6aba0d8a7fe7b22073bd87f2cd6a9fc43b03dd8abe556fc0f2b'
def connection():
    source=next((p.read_bytes() for p in Path('deploy').rglob('operations.py')
           if not p.is_symlink() and sha256(p.read_bytes()).hexdigest()==TRUSTED),None)
    if not source: raise SystemExit('Deploy reference unavailable')
    pin=None
    host=None
    for n in ast.parse(source).body:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='target':
            host=ast.literal_eval(n.value)
        if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and ast.unparse(n.value.func)=='known.write_text':
            pin=ast.literal_eval(n.value.args[0])
    if not host or not pin or not re.fullmatch(r'[a-z]+@[0-9.]+',host) or not pin.startswith(host.split('@')[-1]+' ssh-ed25519 '):
        raise SystemExit('Pin verification failed')
    return host,pin
def execute(script,positive,negative,required):
    host,pin=connection()
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as temp:
        identity=Path(temp)/'identity'
        known=Path(temp)/'known'
        identity.write_text(os.environ.pop('SSH_KEY').strip()+'\n')
        known.write_text(pin)
        command=['ssh','-i',str(identity),'-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
          '-o','UserKnownHostsFile='+str(known),'-o','HostKeyAlgorithms=ssh-ed25519','-o','ConnectTimeout=25',
          '-o','ServerAliveInterval=20','-o','ServerAliveCountMax=6',host,'python3 -IB -']
        try:
            result=subprocess.run(command,input=script,capture_output=True,timeout=2310)
        except Exception:
            raise SystemExit('Connection unavailable') from None
        flags=result.stdout.decode(errors='replace').split()
        if result.returncode:
            if len(flags)==2 and flags[0]=='FAIL' and flags[1] in negative:
                raise SystemExit('Stopped at '+flags[1])
            raise SystemExit('Status unavailable')
        if not flags or flags[0]!='OK' or not set(flags[1:])<=positive or not required<=set(flags):
            raise SystemExit('Incomplete readiness checks')
        for name in sorted(positive):
            print(name,'OK' if name in flags else 'REVIEW')
if __name__=='__main__':
    allowed=set("""reconciled channel_state formats token_matched user_matched redemption_matched eligible_logins
        eligible_keys authenticated_list primary_unchanged published egress subscription_check""".split())
    errors=set("""bundle checksum initial cert_host cert_validity cert_pair ownership published resources images certificate
       compose database transport probe setup headroom snapshot transaction validation restart edge_check publish local_tls
       primary_changed integrity primary upstream read_only_copy application settings reconcile port access access_denied
       access_models unexpected_models price_missing model_missing channel_missing channel_mismatch route_mismatch
       customers_missing keys_missing login_mismatch reconciliation inconsistent fresh_initialized duplicate_key
       too_long invalid_input out_of_range not_exist violates_not-null syntax_error""".split())
    execute(Path(__file__).with_name('resume.py').read_bytes(),allowed,errors,
            {'reconciled','channel_state','primary_unchanged','authenticated_list','published'})
