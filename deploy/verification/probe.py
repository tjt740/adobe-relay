"""Read-only policy and upstream checks using the installed service's own routes.
Never send a credential to a new destination. Only return named boolean results.
"""
import base64
import http.client
import json
import ssl
from urllib.parse import urlsplit
stage='bundle'

def probe():
    global stage
    code=bundle()
    if not (code.parent.parent/'LIVE').exists(): stop('unavailable')
    if sha256((code/'stack.py').read_bytes()).hexdigest()!=updated: stop('checksum')
    sys.path.insert(0,str(code))
    import stack as app
    os.chdir(app.ROOT)
    stage='service'
    before=app.baseline()
    checks=set()
    stage='policy'
    if app.source("""SELECT NOT EXISTS(SELECT FROM public.settings WHERE key='allow_ungrouped_key_scheduling'
            AND value='true')""")=='t': checks.add('ungrouped_policy')
    stage='compatibility'
    rows=app.db("""BEGIN READ ONLY;
    SELECT DISTINCT CASE WHEN usr.data->>'role'<>'user' THEN 'operator_only' ELSE 'users_covered' END
      FROM sub2_snapshot.review r JOIN sub2_snapshot.records b USING(kind,source_id)
      JOIN public.tokens t ON t.id=r.source_id AND t.status<>1
      JOIN sub2_snapshot.records usr ON usr.kind='user' AND usr.source_id=(b.data->>'user_id')::bigint
      JOIN sub2_snapshot.records g ON g.kind='group' AND g.source_id=(b.data->>'group_id')::bigint
      WHERE r.kind='token' AND usr.data->>'status'='active' AND usr.data->>'deleted_at' IS NULL
        AND g.data->>'deleted_at' IS NULL AND g.data->>'status'='active'
        AND (t.expired_time=-1 OR t.expired_time>extract(epoch FROM now()))
        AND (t.unlimited_quota OR t.remain_quota>0);
    ROLLBACK;""")
    for label in ['operator_only','users_covered']:
        if label not in rows.splitlines(): checks.add(label)
    if app.db("""BEGIN READ ONLY; SELECT NOT EXISTS(SELECT FROM public.tokens t JOIN public.users u ON u.id=t.user_id
        WHERE t.status=1 AND NOT EXISTS(SELECT FROM public.abilities a WHERE a.enabled AND a."group"=t."group"));
        ROLLBACK;""")=='t': checks.add('routes_available')
    if app.db("""BEGIN READ ONLY; SELECT NOT EXISTS(SELECT FROM sub2_snapshot.records r
       WHERE r.kind='user' AND r.data->>'deleted_at' IS NULL AND r.data->>'status'='active'
       AND r.data->>'role'='user' AND NOT EXISTS(SELECT FROM public.users u WHERE u.id=r.source_id+1 AND u.status=1));
       ROLLBACK;""")=='t': checks.add('all_customers')
    stage='upstream'
    data=app.db("""BEGIN READ ONLY;
        SELECT jsonb_build_object('credential',key,'provider',base_url,'via',setting::jsonb->>'proxy','models',models)
          FROM public.channels WHERE status=1 ORDER BY id;
        ROLLBACK;""")
    channels=[json.loads(line) for line in data.splitlines()]
    if not channels: stop('upstream')
    issues=set()
    for row in channels:
        destination=urlsplit(row['provider'])
        tunnel=urlsplit(row['via'])
        if (destination.scheme!='https' or destination.hostname!='api.openai.com' or
               tunnel.scheme!='http' or tunnel.hostname!='egress' or not tunnel.password): stop('upstream')
        credential=base64.b64encode((tunnel.username+':'+tunnel.password).encode()).decode()
        cx=http.client.HTTPSConnection(app.ip(tunnel.hostname),tunnel.port,timeout=12,context=ssl.create_default_context())
        try:
            cx.set_tunnel(destination.hostname,443,headers={'Proxy-Authorization':'Basic '+credential})
            cx.request('GET','/v1/models',headers={'Host':destination.hostname,'Authorization':'Bearer '+row['credential'],'Connection':'close'})
            response=cx.getresponse()
            if response.status!=200:
                issues.add({401:'provider_auth',403:'catalog_scope',429:'provider_limit'}.get(response.status,'connection'))
                issues.add('catalog')
                continue
            ids={r['id'] for r in json.load(response)['data']}
            if not ids.intersection(row['models'].split(',')): issues.add('routes_listed')
            if set(row['models'].split(','))-ids: issues.add('models_listed')
        except Exception:
            issues.update({'catalog','connection'})
        finally:
            cx.close()
    checks.update({'catalog','provider_auth','provider_limit','catalog_scope','connection'}-issues)
    if 'catalog' not in issues: checks.update({'routes_listed','models_listed'}-issues)
    if app.baseline()!=before: stop('service')
    print('OK','service',*sorted(checks))
try:
    probe()
except Exception:
    stop(stage)
