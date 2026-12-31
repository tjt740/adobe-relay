try:
    app.baseline()
    flags=['service']
    blocks=site_blocks()
    if blocks: flags.append('site')
    if len(blocks)==1:
        flags.append('single')
        p,raw,idx,s=blocks[0]
        if p.is_file() and p.stat().st_uid==0: flags.append('regular')
        if not re.search(r'(?m)^\s*location\s+[^;{\n]*/ai(?:[/ \t$]|$)',app.call('nginx','-T')): flags.append('free')
        if re.search(r'(?m)^\s*location\s+/\s*\{',s): flags.append('root_ok')
        if re.search(r'(?m)^\s*listen\s+[^;]*\bssl\b',s): flags.append('tls')
        if re.search(r'(?m)^\s*server_name\s+'+re.escape(domain)+r'\s*;',s): flags.append('exact')
        if not re.search(r'(?m)^\s{0,4}(return|rewrite)\s+',s): flags.append('no_rewrite')
        if request('/')[0]==200: flags.append('client_ok')
        if request('/api/v1/settings/public')[0]==200: flags.append('api_ok')
        if request(mount)[1]==request('/')[1]: flags.append('redirect')
    if app.db("SELECT value FROM public.options WHERE key='ServerAddress'")==app.ORIGIN: flags.append('old_settings')
    if request('/api/status',original.port)[0]==200: flags.append('distinct')
    if shutil.disk_usage(root).free>1024**3: flags.append('assets')
    with socket.socket() as s:
        s.bind(('localhost',0))
        flags.append('no_listener')
    print('OK',*flags)
except Exception:
    stop('config')
