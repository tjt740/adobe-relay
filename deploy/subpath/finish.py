import fcntl
phase='state'
def audit():
    global phase
    phase='canonical'
    s,b,h=request(mount)
    if s not in (301,302,307,308) or not any(k.lower()=='location' and v in (base+'/',mount+'/') for k,v in h):
        raise RuntimeError()
    phase='site'
    status,body,headers=request(mount+'/sign-in')
    if status!=200 or b'/ai/static/' not in body: raise RuntimeError()
    phase='auth'
    if request(mount+'/v1/models')[0] not in (401,403): raise RuntimeError()
    phase='backend'
    payload=json.loads(request(mount+'/api/status')[1])
    if not payload['success'] or payload['data']['server_address']!=base: raise RuntimeError()
    phase='primary'
    if request('/')[0]!=200 or request('/api/v1/settings/public')[0]!=200: raise RuntimeError()

def close_original():
    global phase
    lock=open(root/'install.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if not (root/'MOUNTED').is_file(): stop('state')
    before=app.baseline()
    cfg=(root/'compose.json').read_text()
    services=json.loads(cfg)
    meta=json.loads((root/'mount-meta.json').read_text())
    if len(site_blocks())!=1 or meta['location'] not in site_blocks()[0][1]: stop('state')
    audit()
    phase='restricted'
    mid=app.compose('ps','-q','mounted')
    bind=json.loads(app.unique_info(mid,'{{json .HostConfig.PortBindings}}'))
    active=[binding for routes in bind.values() for binding in routes]
    if len(active)!=1 or not active[0]['HostIp'].startswith('127.') or int(active[0]['HostPort'])!=meta['port']: stop(phase)
    phase='listener'
    if 'edge' in services['services']:
        cid=app.compose('ps','-q','edge')
        if not cid or app.unique_info(cid,'{{ index .Config.Labels "com.docker.compose.project" }}')!=app.PROJECT: stop('state')
        saved=services['services'].pop('edge')
        if saved.get('ports')!=[str(original.port)+':'+str(original.port)]: stop('state')
        try:
            app.compose('rm','--stop','--force','edge')
            app.write('compose.json',json.dumps(services,indent=2))
            app.compose('config','-q')
            time.sleep(2)
            if re.search(r':'+str(original.port)+r'\s',app.call('ss','-H','-ltn')): raise RuntimeError()
            audit()
            if app.baseline()!=before: raise RuntimeError()
        except Exception:
            try:
                app.write('compose.json',cfg)
                app.compose('up','-d','--no-deps','edge')
            except Exception: stop('rollback')
            stop(phase)
    if re.search(r':'+str(original.port)+r'\s',app.call('ss','-H','-ltn')): stop('listener')
    app.write('PORT_RETIRED',str(int(time.time())))
    print('OK canonical site auth backend restricted retired primary')
try:
    close_original()
except Exception:
    stop(phase)
