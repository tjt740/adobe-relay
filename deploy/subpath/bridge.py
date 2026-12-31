"""Create an internal-only web listener, validate it, then add two locations under the selected virtual host."""
import base64
import copy
import fcntl
import io
import stat
import tarfile
import tempfile
import secrets

stage='service'
signals=set()
def must(value,name):
    if not value: stop(name)
def verify(value,name):
    if not value: raise RuntimeError(name)
    signals.add(name)
def sql_literal(s):
    if not re.fullmatch(r'https://[a-z0-9.-]+(?::\d+|/ai)?',s): raise ValueError('base')
    return "'"+s+"'"

def unpack():
    data=base64.b64decode(payload,validate=True)
    if sha256(data).hexdigest()!=digest: stop('digest')
    out=root/'site'/digest
    if not out.exists():
        out.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as temp:
            assets=Path(temp)/'web'
            assets.mkdir(mode=0o755)
            assets.chmod(0o755)
            with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
                if sum(m.size for m in archive)>200*1024**2: stop('size')
                for member in archive:
                    rel=Path(member.name)
                    if rel.is_absolute() or '..' in rel.parts or not (member.isfile() or member.isdir()): stop('archive')
                    dest=assets/rel
                    if member.isdir():
                        dest.mkdir(parents=True,exist_ok=True)
                        dest.chmod(0o755)
                        continue
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    with archive.extractfile(member) as src, dest.open('xb') as f:
                        shutil.copyfileobj(src,f)
                    dest.chmod(0o644)
                for folder in assets.rglob('*'):
                    if folder.is_dir(): folder.chmod(0o755)
            if '/ai/static/' not in (assets/'index.html').read_text(): stop('assets')
            assets.rename(out)
    return out

def bridge_config():
    conf=(code/'edge.conf').read_text()
    conf,n=re.subn(r'    listen \d+ ssl;', '    listen 8080;',conf)
    if n!=1: stop('template')
    conf=re.sub(r'(?m)^    ssl_.*\n','',conf)
    conf=conf.replace('  access_log off;',"""  include /etc/nginx/mime.types;
  default_type application/octet-stream;
  access_log off;
  gzip on;
  gzip_types text/css application/javascript image/svg+xml;""")
    conf=conf.replace('$binary_remote_addr zone=peer:','$http_x_real_ip zone=peer:')
    conf=conf.replace('    location / {',r"""    root /srv/site;
    location = /index.html {
      add_header Cache-Control 'no-store' always;
      add_header X-Content-Type-Options nosniff always;
      add_header X-Frame-Options SAMEORIGIN always;
    }
    location ^~ /static/ { try_files $uri =404; }
    location / { try_files $uri $uri/ /index.html; }
    location ~ ^/(api|v1|v1beta|mj|pg|suno|[^/]+/mj|dashboard/billing)(/|$) {
      proxy_cookie_path /api/user/auth /ai/api/user/auth;
      proxy_cookie_path / /ai/;
      proxy_redirect ~^(/.*)$ /ai$1;""")
    conf=conf.replace('X-Real-IP $remote_addr','X-Real-IP $http_x_real_ip')
    conf=conf.replace('X-Forwarded-For $remote_addr','X-Forwarded-For $http_x_real_ip')
    return conf

def locations(port):
    loc=r"""
    # BEGIN isolated application mount
    location = /ai {
        if ($host != SITE_HOST) { return 404; }
        return 308 /ai/$is_args$args;
    }
    location ^~ /ai/ {
        if ($host != SITE_HOST) { return 404; }
        client_max_body_size 64m;
        proxy_http_version 1.1;
        proxy_pass http://LOOPBACK/;
        proxy_set_header Host SITE_HOST;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Cookie "new_api_refresh=$cookie_new_api_refresh; new_api_has_session=$cookie_new_api_has_session";
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Forwarded "";
        proxy_redirect off;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 650s;
        proxy_send_timeout 650s;
        access_log off;
    }
    # END isolated application mount
"""
    return loc.replace('SITE_HOST',domain).replace('LOOPBACK',port)

def replace_site(path,old,new):
    if path.read_text()!=old: raise RuntimeError('changed')
    attrs=path.stat()
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.mount-')
    try:
        with os.fdopen(fd,'w') as fp:
            fp.write(new)
            os.fchmod(fp.fileno(),stat.S_IMODE(attrs.st_mode))
            os.fchown(fp.fileno(),attrs.st_uid,attrs.st_gid)
            fp.flush()
            os.fsync(fp.fileno())
        if path.read_text()!=old: raise RuntimeError('changed')
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

def test_login():
    def post(path,payload,cookie='',origin=secure):
        h={'Origin':origin,'Content-Type':'application/json','Cookie':cookie}
        status,body,headers=request(mount+'/api/user/'+path,method='POST',data=json.dumps(payload).encode(),headers=h)
        ck=[v for k,v in headers if k.lower()=='set-cookie' and v.startswith('new_api_refresh=')]
        return status,json.loads(body),ck[0] if ck else ''
    user,pwd=(root/'admin-login').read_text().splitlines()
    status,obj,ck=post('login',{'username':user,'password':pwd})
    verify(status==200 and obj['success'] and obj['data']['user']['role']==100,'login')
    try:
        verify('path=/ai/api/user/auth' in ck.lower() and 'secure' in ck.lower() and 'httponly' in ck.lower(),'scope')
        verify(post('auth/refresh',{},ck.split(';')[0],origin='https://invalid.example')[0]==403,'origin')
        status,obj,new=post('auth/refresh',{},ck.split(';')[0])
        if new: ck=new
        verify(status==200 and obj['success'] and new,'refresh')
    finally:
        status,obj,_=post('auth/logout',{},ck.split(';')[0])
        verify(status==200 and obj['success'],'logout')
    status,obj,_=post('auth/refresh',{},ck.split(';')[0])
    verify(status!=200 or not obj.get('success'),'revoked')

def exercise(baseline,home):
    global stage
    stage='client'
    for i in range(18):
        try:
            status,html,_=request(mount+'/')
            if status==200 and b'/ai/static/' in html: break
        except Exception: pass
        time.sleep(1)
    verify(status==200 and b'/ai/static/' in html,'page')
    st,_,hd=request(mount)
    dest=next((v for k,v in hd if k.lower()=='location'),'')
    verify(st in [301,302,307,308] and dest in [base+'/',mount+'/'],'canonical')
    verify(request(mount+'/sign-in')[1]==html and request(mount+'/dashboard')[1]==html,'spa')
    js=re.search(rb'src="(/ai/static/[^"]+\.js)"',html)
    verify(js and request(js[1].decode())[0]==200,'asset')
    info=json.loads(request(mount+'/api/status')[1])['data']
    verify(info['server_address']==base and info['setup'] and not info['register_enabled'],'settings')
    stage='auth'
    test_login()
    stage='models'
    verify(request(mount+'/v1/models')[0] in [401,403],'anonymous')
    key=app.db("""SELECT t.key FROM public.tokens t JOIN public.users u ON u.id=t.user_id WHERE t.status=1
       AND t.allow_ips='' AND t.deleted_at IS NULL AND u.status=1 AND u.quota>0
       AND EXISTS(SELECT FROM public.abilities a WHERE a.enabled AND a."group"=t."group") LIMIT 1""")
    st,b,_=request(mount+'/v1/models',headers={'Authorization':'Bearer sk-'+key})
    verify(st==200 and json.loads(b)['data'],'authorized')
    stage='primary'
    verify(app.baseline()==baseline and request('/')[0]==home and request('/api/v1/settings/public')[0]==200,'primary')

def go():
    global stage
    lock=open(root/'install.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    baseline=app.baseline()
    home=request('/')[0]
    must(home==200 and (root/'LIVE').exists(),'service')
    must(not (root/'MOUNTED').exists(),'already')
    blocks=site_blocks()
    must(len(blocks)==1,'site')
    path,initial,index,section=blocks[0]
    must(not re.search(r'(?m)^\s*location\s+[^;{\n]*/ai(?:[/ \t$]|$)',app.call('nginx','-T')),'collision')
    must(re.fullmatch(r'[a-z0-9.-]+',domain),'site')
    original_file=(root/'compose.json').read_text()
    config=json.loads(original_file)
    must('mounted' not in config['services'] and 'edge' in config['services'],'state')
    old=app.db("SELECT value FROM public.options WHERE key='ServerAddress'")
    must(old==app.ORIGIN,'state')
    stage='unpack'
    assets=unpack()
    stage='prepare'
    loopback=socket.gethostbyname('localhost')
    must(loopback.startswith('127.'),'loopback')
    with socket.socket() as s:
        s.bind((loopback,0))
        port=s.getsockname()[1]
    endpoint=loopback+':'+str(port)
    mounted=copy.deepcopy(config['services']['edge'])
    mounted.update(ports=[endpoint+':8080'],volumes=['./mounted.conf:/etc/nginx/nginx.conf:ro',str(assets)+':/srv/site:ro'])
    config['services']['mounted']=mounted
    config['services']['app']['environment']['SESSION_COOKIE_TRUSTED_URL']=secure
    inc=locations(endpoint)
    updated_site=initial[:index]+inc+initial[index:]
    app.write('before-mount.nginx',initial)
    app.write('before-mount.json',original_file)
    app.write('mounted.conf',bridge_config())
    metadata=dict(site=str(path),before=sha256(initial.encode()).hexdigest(),after=sha256(updated_site.encode()).hexdigest(),
          location=inc,package=digest,port=port)
    app.write('mount-meta.json',json.dumps(metadata))
    edited=started=changed=False
    try:
        stage='prepare'
        app.write('compose.json',json.dumps(config,indent=2))
        app.compose('config','-q')
        app.compose('run','--rm','--no-deps','--entrypoint','nginx','mounted','-t')
        app.compose('up','-d','--no-deps','mounted')
        stage='internal'
        for i in range(15):
            time.sleep(1)
            try:
                c=http.client.HTTPConnection(loopback,port,timeout=4)
                c.request('GET','/sign-in',headers={'Host':domain})
                check=c.getresponse().read()
                if b'/ai/static/' in check: break
            except Exception: pass
        else: raise RuntimeError('internal')
        stage='settings'
        app.db("UPDATE public.options SET value="+sql_literal(base)+" WHERE key='ServerAddress'")
        changed=True
        started=True
        app.start()
        stage='nginx'
        replace_site(path,initial,updated_site)
        edited=True
        app.call('nginx','-t')
        app.call('nginx','-s','reload')
        exercise(baseline,home)
        app.write('MOUNTED',digest+'\n')
    except Exception as err:
        reason=str(err)
        if reason in ['page','canonical','spa','asset','settings','login','scope','origin','refresh','logout','revoked','anonymous','authorized','primary']: stage=reason
        try:
            if edited:
                replace_site(path,updated_site,initial)
                app.call('nginx','-t')
                app.call('nginx','-s','reload')
            if changed: app.db("UPDATE public.options SET value="+sql_literal(old)+" WHERE key='ServerAddress'")
            app.compose('rm','-s','-f','mounted')
            app.write('compose.json',original_file)
            if started: app.start()
            if baseline!=app.baseline(): stop('rollback')
        except Exception:
            stop('rollback')
        stop(stage)
    print('OK',*sorted(signals))
try:
    go()
except Exception:
    stop(stage)
