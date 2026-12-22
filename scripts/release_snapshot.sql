-- Run inside the same read-only REPEATABLE READ transaction as pg_export_snapshot().
-- Use the identical UTC cutoff on the isolated restore, even near midnight.
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout='30s';
WITH identity_counts AS (
 SELECT count(distinct user_id) FILTER (WHERE provider='phone') phones,
        count(distinct user_id) FILTER (WHERE provider='telegram') telegram
 FROM customer_identities WHERE is_verified
), live AS (
 SELECT * FROM point_lots WHERE remaining_points>0 AND
 (expires_at IS NULL OR expires_at>:'cutoff'::timestamptz)
), journal AS (
 SELECT user_id,sum(delta) points FROM point_transactions GROUP BY user_id
), wallets AS (
 SELECT user_id,sum(balance_points) points FROM loyalty_wallets GROUP BY user_id
), lots AS (
 SELECT wallet_id,sum(remaining_points) points FROM point_lots GROUP BY wallet_id
)
SELECT json_build_object(
 'schema',(SELECT version_num FROM alembic_version),
 'users',(SELECT count(*) FROM users),
 'active',(SELECT count(*) FROM users WHERE status='active'),
 'phone',phones,'telegram',telegram,
 'wallets',(SELECT count(*) FROM loyalty_wallets),
 'wallet_total',(SELECT coalesce(sum(points),0) FROM wallets),
 'available',(SELECT coalesce(sum(remaining_points),0) FROM live),
 'journal',(SELECT coalesce(sum(points),0) FROM journal),
 'active_lots',(SELECT count(*) FROM live),
 'operations',(SELECT count(*) FROM loyalty_operations),
 'postings',(SELECT count(*) FROM point_transactions),
 'passes',(SELECT count(*) FROM customer_passes),
 'uses',(SELECT coalesce(sum(remaining_uses),0) FROM customer_passes),
 'pending',(SELECT count(*) FROM loyalty_operations WHERE status='pending'),
 'pending_points',(SELECT coalesce(sum(points_delta),0) FROM loyalty_operations WHERE status='pending'),
 'duplicates',(SELECT count(operation_id)-count(distinct operation_id) FROM point_transactions),
 'mismatches',(SELECT count(*) FROM user_loyalty_states s FULL JOIN journal j USING(user_id)
  FULL JOIN wallets w USING(user_id) WHERE coalesce(s.points_balance,0)<>coalesce(j.points,0)
  OR coalesce(s.points_balance,0)<>coalesce(w.points,0) OR s.points_balance<0),
 'lot_mismatches',(SELECT count(*) FROM loyalty_wallets w LEFT JOIN lots l ON w.id=l.wallet_id
  WHERE w.balance_points<>coalesce(l.points,0) OR w.balance_points<0),
 'ledger_sha256',(SELECT encode(sha256(convert_to('v1:'||coalesce(string_agg(json_build_array(id,user_id,operation_id,delta,balance_before,balance_after,created_at)::text,E'\n' ORDER BY id),''),'UTF8')),'hex') FROM point_transactions),
 'lots_sha256',(SELECT encode(sha256(convert_to(coalesce(string_agg(row_to_json(l)::text,E'\n' ORDER BY id),''),'UTF8')),'hex') FROM point_lots l)
) FROM identity_counts;
