"""Restore eligible API access, never console privileges. All comparisons run locally."""
import json
import re

stage='bundle'
def apply_api_only():
    global stage
    code=bundle()
    if not (code.parent.parent/'LIVE').is_file(): stop('unavailable')
    if sha256((code/'stack.py').read_bytes()).hexdigest()!=updated: stop('checksum')
    sys.path.insert(0,str(code))
    import stack as app
    os.chdir(app.ROOT)
    stage='service'
    before=app.baseline()
    state=app.db("SELECT to_regclass('sub2_snapshot.api_only') IS NOT NULL")
    if state=='f':
        stage='policy'
        # Check the effective live binding, key identity and restrictions again before enabling.
        rows=app.source("""SELECT k.id,k.user_id,k.group_id,
             encode(sha256(convert_to(regexp_replace(k.key,'^sk-',''),'UTF8')),'hex')
           FROM api_keys k JOIN users u ON u.id=k.user_id JOIN groups g ON g.id=k.group_id
           LEFT JOIN user_group_rate_multipliers ov ON ov.user_id=u.id AND ov.group_id=g.id
           WHERE k.deleted_at IS NULL AND k.status='active' AND u.role='admin' AND u.status='active'
           AND u.deleted_at IS NULL AND g.deleted_at IS NULL AND g.status='active'
           AND (NOT u.restrict_public_groups AND NOT g.is_exclusive OR EXISTS(
             SELECT FROM user_allowed_groups ug WHERE ug.user_id=u.id AND ug.group_id=g.id))
           AND coalesce(ov.rpm_override,nullif(g.rpm_limit,0),u.rpm_limit,0)=0
           AND g.subscription_type='standard' AND (k.expires_at IS NULL OR k.expires_at>now())
           AND (k.quota=0 OR k.quota>k.quota_used)
           AND k.rate_limit_5h=0 AND k.rate_limit_1d=0 AND k.rate_limit_7d=0
           AND coalesce(nullif(k.ip_blacklist::jsonb,'null'::jsonb),'[]'::jsonb)='[]'::jsonb
           AND coalesce(nullif(k.ip_whitelist::jsonb,'null'::jsonb),'[]'::jsonb)='[]'::jsonb""")
        statements=[]
        for line in rows.splitlines():
            if not re.fullmatch(r'[0-9]+\|[0-9]+\|[0-9]+\|[0-9a-f]{64}',line): stop('policy')
            tid,uid,gid,digest=line.split('|')
            statements.append("INSERT INTO still_permitted VALUES (%d,%d,%d,'%s');"%(int(tid),int(uid),int(gid),digest))
        if not statements: stop('ineligible')
        stage='apply'
        app.db(migration.replace('-- FRESH_ALLOWLIST','\n'.join(statements)))
    stage='verify'
    signals=set()
    report=app.db('SELECT summary FROM sub2_snapshot.report')
    app.write('migration-report.json',json.dumps(json.loads(report),indent=2))
    proof=app.db("""BEGIN READ ONLY;
      SELECT NOT EXISTS(SELECT FROM sub2_snapshot.api_only a LEFT JOIN public.users u ON a.user_id=u.id
          LEFT JOIN public.tokens t ON t.id=a.token_id WHERE u.id IS NULL OR u.role<>1 OR u.password<>''
            OR u.email<>'' OR u.access_token IS NOT NULL OR u.id=1 OR u.status<>1 OR t.status<>1 OR t.user_id<>u.id)
        AND (SELECT count(*) FROM public.users WHERE role>1)=1;
      ROLLBACK;""")
    if proof!='t': stop('roles')
    signals.add('roles')
    missed=app.db("""BEGIN READ ONLY;
       SELECT EXISTS(SELECT FROM sub2_snapshot.review r JOIN sub2_snapshot.records b USING(kind,source_id)
       JOIN public.tokens t ON t.id=r.source_id AND t.status<>1
       JOIN sub2_snapshot.records usr ON usr.kind='user' AND usr.source_id=(b.data->>'user_id')::bigint
       JOIN sub2_snapshot.records g ON g.kind='group' AND g.source_id=(b.data->>'group_id')::bigint
       WHERE r.kind='token' AND usr.data->>'status'='active' AND usr.data->>'deleted_at' IS NULL
       AND g.data->>'deleted_at' IS NULL AND g.data->>'status'='active'
       AND (t.expired_time=-1 OR t.expired_time>extract(epoch FROM now()))
       AND (t.unlimited_quota OR t.remain_quota>0));
       ROLLBACK;""")
    if missed=='f': signals.add('coverage')
    test=app.db("""SELECT t.key FROM public.tokens t JOIN sub2_snapshot.api_only a ON a.token_id=t.id
       WHERE t.allow_ips='' AND t.status=1 ORDER BY t.id LIMIT 1""")
    stage='model_access'
    if test:
        models=app.api('/v1/models',token='sk-'+test)['data']
        if models and all(x['id'].startswith('gpt-image-') for x in models): signals.add('model_access')
    if app.baseline()!=before: stop('service')
    signals.add('service')
    print('OK',*sorted(signals))
try:
    apply_api_only()
except Exception:
    stop(stage)
