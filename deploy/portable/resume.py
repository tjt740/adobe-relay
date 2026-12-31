"""Validate a previously staged root-owned bundle. All deployment parameters stay on the machine."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

expected={
    'install.py':'82392038213304b713b5048c59e165703020763f86bd3d8fa33b3f324f843e11',
    'edge.conf':'1472fb780fe9cd695f28e7613f3cd75fc494b6cb8dbac9fb4668670fea194fbc',
    'begin.sql':'0afccd8f2d6228071c4d5c8951585086e0ceb7565f72de78dd074318fd25ba28',
    'source.sql':'048c6441059a84e44e5aa051218e188f9ce9412160107cfd1992e2acde1098e4',
    'import.sql':'8a95410662ce90f7d7dbd4b928985d457b3f747b7ee59cbee63f46c9014df03b',
    'activate.sql':'ff10800ecf88c7fc2d5ae3f5f1873c6e4dc3fa021910d131140b794415e91650'
}
old='069dfaa522e9616f6e18dd029f22b4c1843c3371faf8735701f10e34b7b6f48b'
updated='62d7c9aff893ad4274e9b0805e33b69b088d59000979d1e146697c8f22e79ecb'
def stop(label):
    print('FAIL',label)
    sys.exit(1)
def trusted(p):
    return p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022
def bundle():
    packages=[]
    for owner in Path('/opt').glob('*/.owner'):
        if not trusted(owner.parent) or not trusted(owner) or owner.stat().st_size>32: continue
        if owner.read_bytes()!=b'isolated-v1\n': continue
        for item in (owner.parent/'releases').glob('*/install.py'):
            if trusted(item.parent) and trusted(item) and sha256(item.read_bytes()).hexdigest()==expected['install.py']:
                packages.append(item.parent)
    if len(packages)!=1: stop('bundle')
    folder=packages[0]
    for name,digest in expected.items():
        p=folder/name
        if not trusted(p) or sha256(p.read_bytes()).hexdigest()!=digest: stop('checksum')
    return folder

def fix_certificate_check(p):
    if not trusted(p): stop('checksum')
    text=p.read_text()
    digest=sha256(text.encode()).hexdigest()
    if digest==updated: return
    if digest!=old: stop('checksum')
    # Some openssl versions return from -checkend before executing -checkhost.
    text=text.replace('    for cert in certs:', '    matched=False\n    valid=False\n    for cert in certs:')
    text=text.replace("'-noout','-checkend','3600','-checkhost'", "'-noout','-checkhost'")
    text=text.replace("            pub=call('openssl'", """            matched=True
            call('openssl','x509','-in',cert,'-noout','-checkend','3600')
            valid=True
            pub=call('openssl'""")
    text=text.replace("    raise Halt('certificate')","    raise Halt('cert_pair' if valid else ('cert_validity' if matched else 'cert_host'))")
    if sha256(text.encode()).hexdigest()!=updated: stop('checksum')
    dest=p.with_suffix('.part')
    dest.write_text(text)
    dest.replace(p)

if __name__=='__main__':
    os.umask(0o077)
    package=bundle()
    if (package.parent.parent/'LIVE').exists(): stop('published')
    fix_certificate_check(package/'stack.py')
    cmd=subprocess.run(['python3','-B','install.py'],cwd=package,capture_output=True)
    sys.stdout.buffer.write(cmd.stdout)
    sys.exit(cmd.returncode)
