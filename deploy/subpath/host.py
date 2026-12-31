import re
import json
import socket
import ssl
import http.client
import shutil
import time
from urllib.parse import urlsplit
code=bundle()
if not (code.parent.parent/'LIVE').is_file(): stop('bundle')
if sha256((code/'stack.py').read_bytes()).hexdigest()!=updated: stop('checksum')
sys.path.insert(0,str(code))
import stack as app
root=app.ROOT
os.chdir(root)
os.umask(0o077)
original=urlsplit(app.ORIGIN)
domain=original.hostname
secure='https://'+domain
mount='/ai'
base=secure+mount

def site_blocks():
    dump=app.call('nginx','-T')
    parts=re.split(r'^# configuration file (.+?):\s*$',dump,flags=re.M)
    blocks=[]
    for fn in parts[1::2]:
        path=Path(fn).resolve()
        if not trusted(path) or not path.is_file(): continue
        raw=path.read_text()
        for m in re.finditer(r'(?ms)^([ \t]*)server\s*\{(.*?)^\1\}[ \t]*(?:#.*?$)?',raw):
            section=m[2]
            names=re.findall(r'(?m)^\s*server_name\s+([^;]+);',section)
            if not any(domain in v.split() for v in names): continue
            if not re.search(r'(?m)^\s*listen\s+[^;]*\b443\b[^;]*;',section): continue
            blocks.append((path,raw,m.start(2),section))
    return blocks

def request(path,port=443,method='GET',data=None,headers=None):
    cx=http.client.HTTPSConnection(domain,port,timeout=12,context=ssl.create_default_context())
    cx._create_connection=lambda addr,*a,**kw: socket.create_connection(('localhost',port),timeout=12)
    try:
        cx.request(method,path,body=data,headers=headers or {})
        result=cx.getresponse()
        return result.status,result.read(),result.getheaders()
    finally:
        cx.close()
