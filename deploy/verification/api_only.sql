-- Preserve previously allowed relay calls without copying dashboard credentials or an administrative role.
BEGIN;
SET LOCAL lock_timeout='2s';
SET LOCAL statement_timeout='25s';
SET LOCAL search_path=pg_catalog,public;
LOCK TABLE public.users,public.tokens IN SHARE ROW EXCLUSIVE MODE;
DO $guard$
BEGIN
 IF to_regclass('sub2_snapshot.report') IS NULL OR to_regclass('sub2_snapshot.api_only') IS NOT NULL
    OR (SELECT count(*) FROM public.users WHERE role>1)<>1
    OR NOT EXISTS(SELECT FROM public.users WHERE role=100 AND id=1 AND status=1)
 THEN RAISE EXCEPTION 'Ineligible'; END IF;
END $guard$;
CREATE TEMP TABLE still_permitted(token_id bigint PRIMARY KEY,user_id bigint,group_id bigint,digest text) ON COMMIT DROP;
-- FRESH_ALLOWLIST
CREATE TABLE sub2_snapshot.api_only AS
SELECT t.id token_id,u.id user_id,t.status previous_token_status,u.status previous_user_status,
       u.email previous_email,now() applied_at
FROM sub2_snapshot.review r
JOIN sub2_snapshot.records k ON k.kind=r.kind AND k.source_id=r.source_id
JOIN public.tokens t ON t.id=k.source_id AND t.deleted_at IS NULL AND t.status=2
JOIN sub2_snapshot.records src ON src.kind='user' AND src.source_id=(k.data->>'user_id')::bigint
JOIN public.users u ON u.id=src.source_id+1 AND u.id=t.user_id AND u.id>1 AND u.role=1 AND u.status=2
JOIN sub2_snapshot.records g ON g.kind='group' AND g.source_id=(k.data->>'group_id')::bigint
JOIN sub2_snapshot.groups grp ON grp.id=g.source_id AND grp.code=t."group" AND grp.ratio>0
JOIN still_permitted permit ON permit.token_id=t.id AND permit.user_id=src.source_id AND permit.group_id=grp.id
     AND permit.digest=encode(sha256(convert_to(t.key,'UTF8')),'hex')
WHERE r.kind='token' AND src.data->>'role'='admin' AND src.data->>'status'='active'
  AND src.data->>'deleted_at' IS NULL AND u.deleted_at IS NULL AND u.password='' AND u.access_token IS NULL
  AND u.email=lower(btrim(src.data->>'email')) AND u.auth_version=1
  AND k.data->>'status'='active' AND k.data->>'deleted_at' IS NULL
  AND g.data->>'status'='active' AND g.data->>'deleted_at' IS NULL AND g.data->>'subscription_type'='standard'
  AND (t.unlimited_quota OR t.remain_quota>0) AND (t.expired_time=-1 OR t.expired_time>extract(epoch FROM now()))
  AND coalesce(nullif(k.data->'ip_blacklist','null'::jsonb),'[]')='[]'::jsonb
  AND coalesce((k.data->>'rate_limit_5h')::numeric,0)=0
  AND coalesce((k.data->>'rate_limit_1d')::numeric,0)=0
  AND coalesce((k.data->>'rate_limit_7d')::numeric,0)=0
  AND NOT EXISTS(SELECT FROM sub2_snapshot.key_review h WHERE h.id=t.id)
  AND EXISTS(SELECT FROM public.abilities a WHERE a.enabled AND a."group"=t."group")
  AND EXISTS(SELECT FROM public.options o WHERE o.key='group_ratio_setting.group_special_usable_group'
       AND (o.value::jsonb->u."group") ? ('+:'||t."group"));
REVOKE ALL ON sub2_snapshot.api_only FROM PUBLIC;
ALTER TABLE sub2_snapshot.api_only ADD PRIMARY KEY (token_id);
UPDATE public.users u SET status=1,email='' FROM sub2_snapshot.api_only a WHERE a.user_id=u.id;
UPDATE public.tokens t SET status=1 FROM sub2_snapshot.api_only a WHERE a.token_id=t.id;
DO $verify$
BEGIN
 IF EXISTS(SELECT FROM sub2_snapshot.api_only a JOIN public.users u ON a.user_id=u.id
       JOIN public.tokens t ON a.token_id=t.id
       WHERE u.role<>1 OR u.password<>'' OR u.email<>'' OR u.access_token IS NOT NULL
          OR u.id=1 OR t.user_id<>u.id OR u.status<>1 OR t.status<>1)
   THEN RAISE EXCEPTION 'Role check failed'; END IF;
END $verify$;
UPDATE sub2_snapshot.report SET summary=summary||jsonb_build_object(
    'active_keys_at_import',summary->'active_keys',
    'api_only_accounts',(SELECT count(DISTINCT user_id) FROM sub2_snapshot.api_only),
    'api_only_keys',(SELECT count(*) FROM sub2_snapshot.api_only),
    'active_keys',(SELECT count(*) FROM public.tokens WHERE status=1 AND deleted_at IS NULL));
COMMIT;
