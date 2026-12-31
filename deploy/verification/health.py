import http.client
import json
import socket
import ssl
from urllib.parse import urlsplit

stage='bundle'
signals=set()
def flag(name,value):
    if value: signals.add(name)
def required(name,value):
    if not value: stop(name)
    signals.add(name)
def check():
    global stage
    code=bundle()
    if not (code.parent.parent/'LIVE').is_file(): stop('unavailable')
    if sha256((code/'stack.py').read_bytes()).hexdigest()!=updated: stop('checksum')
    sys.path.insert(0,str(code))
    import stack as app
    os.chdir(app.ROOT)
    stage='service'
    before=app.baseline()
    services=[json.loads(app.call('docker','inspect',cid))[0] for cid in app.compose('ps','-q').splitlines()]
    required('ready',len(services)==len(json.loads((app.ROOT/'compose.json').read_text())['services']) and
             all(s['State']['Running'] and not s['State']['OOMKilled'] and not s['RestartCount'] for s in services))
    required('isolated',all(s['Config']['Labels']['com.docker.compose.project']==app.PROJECT
        and len(s['NetworkSettings']['Networks'])==1 for s in services)
        and len(set(n for s in services for n in s['NetworkSettings']['Networks']))==1
        and sum(bool(s['HostConfig']['PortBindings']) for s in services)==1)
    required('limits',all(s['HostConfig']['Memory']>0 and s['HostConfig']['NanoCpus']>0 for s in services))
    required('protected_home',all((app.ROOT/x).stat().st_mode&0o077==0 for x in ['admin-login','migration-report.json','installation.json','compose.json']))
    stage='db'
    def ok(sql):
        return app.db('BEGIN READ ONLY; '+sql+'; ROLLBACK;')=='t'
    required('history',ok("""SELECT (SELECT count(*) FROM sub2_snapshot.user_map)=(summary->>'users')::bigint
       AND (SELECT count(*) FROM sub2_snapshot.records WHERE kind='token')=(summary->>'tokens')::bigint
       AND (SELECT count(*) FROM sub2_snapshot.records WHERE kind='redemption')=(summary->>'redemptions')::bigint
       AND (SELECT count(*) FROM public.logs WHERE type=2)>=(summary->>'usage')::bigint
       AND NOT has_schema_privilege('apiapp','sub2_snapshot','USAGE') FROM sub2_snapshot.report"""))
    required('active_states',ok("""SELECT NOT EXISTS(SELECT FROM sub2_snapshot.records i LEFT JOIN public.channels c
       ON c.id=i.source_id WHERE i.kind='account' AND i.data->>'deleted_at' IS NULL
         AND (c.status=1) IS DISTINCT FROM (i.data->>'status'='active' AND i.data->>'schedulable'='true'))"""))
    required('pricing',ok("""SELECT EXISTS(SELECT FROM public.abilities WHERE enabled) AND NOT EXISTS(
       SELECT FROM public.abilities a WHERE a.enabled AND (NOT EXISTS(SELECT FROM public.options o
       WHERE o.key='billing_setting.billing_expr' AND o.value::jsonb ? a.model)
       OR NOT EXISTS(SELECT FROM public.options o WHERE o.key='billing_setting.billing_mode'
       AND o.value::jsonb->>a.model='tiered_expr')))"""))
    required('ratios',ok("""SELECT NOT EXISTS(SELECT FROM sub2_snapshot.groups g JOIN public.options o ON o.key='GroupRatio'
        WHERE g.ratio IS DISTINCT FROM (o.value::jsonb->>g.code)::numeric)"""))
    # Fixed booleans only. All account information stays in the private local review table.
    reasons=app.db("""BEGIN READ ONLY;
      SELECT DISTINCT CASE
       WHEN usr.data->>'role'<>'user' THEN 'privileged'
       WHEN usr.data->>'totp_enabled'='true' THEN 'mfa'
       WHEN usr.data->>'signup_source'<>'email' THEN 'auth_method'
       WHEN r.kind='user' OR u.status<>1 THEN 'pending_accounts'
       WHEN t.expired_time>0 AND t.expired_time<=extract(epoch FROM now()) THEN 'expiry'
       WHEN NOT t.unlimited_quota AND t.remain_quota<=0 THEN 'quota'
       WHEN coalesce(nullif(b.data->'ip_blacklist','null'::jsonb),'[]')<>'[]'::jsonb THEN 'blacklist'
       WHEN greatest((b.data->>'rate_limit_5h')::numeric,(b.data->>'rate_limit_1d')::numeric,
                    (b.data->>'rate_limit_7d')::numeric)>0 THEN 'budgets'
       WHEN b.data->>'group_id' IS NULL THEN 'ungrouped'
       WHEN g.source_id IS NULL OR g.data->>'deleted_at' IS NOT NULL OR g.data->>'status'<>'active'
            OR g.data->>'subscription_type'<>'standard' THEN 'group_status'
       WHEN (coalesce((usr.data->>'restrict_public_groups')::bool,false) OR (g.data->>'is_exclusive')::bool)
            AND NOT EXISTS(SELECT FROM sub2_snapshot.records ug WHERE ug.kind='user_group'
                 AND ug.data->>'user_id'=b.data->>'user_id' AND ug.data->>'group_id'=b.data->>'group_id') THEN 'restricted'
       WHEN coalesce((ov.data->>'rpm_override')::bigint,nullif((g.data->>'rpm_limit')::bigint,0),
             (usr.data->>'rpm_limit')::bigint,0)<>0 OR (g.data->>'rate_multiplier')::numeric<=0 THEN 'rates'
       ELSE 'other' END
      FROM sub2_snapshot.review r JOIN sub2_snapshot.records b USING(kind,source_id)
      LEFT JOIN public.tokens t ON t.id=r.source_id AND r.kind='token'
      JOIN sub2_snapshot.records usr ON usr.kind='user' AND usr.source_id=CASE WHEN r.kind='user'
          THEN r.source_id ELSE (b.data->>'user_id')::bigint END
      JOIN public.users u ON u.id=usr.source_id+1
      LEFT JOIN sub2_snapshot.records g ON g.kind='group' AND g.source_id=(b.data->>'group_id')::bigint
      LEFT JOIN sub2_snapshot.records ov ON ov.kind='override' AND ov.data->>'user_id'=b.data->>'user_id'
             AND ov.data->>'group_id'=b.data->>'group_id'
      WHERE r.kind IN ('user','token') AND (r.kind='user' OR t.status<>1);
      ROLLBACK;""").splitlines()
    for reason in 'privileged mfa auth_method pending_accounts quota expiry blacklist budgets group_status ungrouped restricted rates other'.split():
        flag(reason,reason not in reasons)
    flag('key_state',not reasons)
    stage='tls'
    location=urlsplit(app.ORIGIN)
    def send(path,body=None,cookie=None):
        c=http.client.HTTPSConnection(location.hostname,location.port,context=ssl.create_default_context(),timeout=10)
        c._create_connection=lambda addr,*a,**kw: socket.create_connection(('localhost',location.port),timeout=10)
        headers={'Origin':app.ORIGIN,'Content-Type':'application/json','Connection':'close'}
        if cookie: headers['Cookie']=cookie
        try:
            c.request('POST' if body is not None else 'GET',path,body=json.dumps(body).encode() if body is not None else None,headers=headers)
            resp=c.getresponse()
            ck=next((val for name,val in resp.getheaders() if name.lower()=='set-cookie' and val.startswith('new_api_refresh=')),'')
            return resp.status,json.loads(resp.read()),ck
        finally:
            c.close()
    stage='login'
    username,password=(app.ROOT/'admin-login').read_text().splitlines()
    status,res,ck=send('/api/user/login',{'username':username,'password':password})
    required('login',status==200 and res['success'] and res['data']['user']['role']==100)
    try:
        required('secure_auth','secure' in ck.lower() and 'httponly' in ck.lower() and 'path=/api/user/auth' in ck.lower())
        stage='refresh'
        status,res,fresh=send('/api/user/auth/refresh',{},ck.split(';')[0])
        if fresh: ck=fresh
        required('refresh',status==200 and res['success'] and bool(fresh))
    finally:
        stage='logout'
        status,res,_=send('/api/user/auth/logout',{},ck.split(';')[0])
        required('logout',status==200 and res['success'])
    required('service',before==app.baseline())
    print('OK',*sorted(signals))
try:
    check()
except Exception:
    stop(stage)
