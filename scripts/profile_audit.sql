-- Projection only. Never infer common ownership from names, amounts or timestamps.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout='10s';
SET LOCAL timezone='UTC';
WITH RECURSIVE paths AS (
 SELECT id root,id,merged_into_user_id nxt,ARRAY[id] seen,false cycle FROM users WHERE status='merged'
 UNION ALL SELECT p.root,u.id,u.merged_into_user_id,p.seen||u.id,u.id=ANY(p.seen)
 FROM paths p JOIN users u ON u.id=p.nxt WHERE NOT p.cycle
), profiles AS (
 SELECT u.id,u.status,u.created_at,u.telegram_id,s.points_balance b,
 EXISTS(SELECT FROM customer_identities i WHERE i.user_id=u.id AND i.provider='phone' AND i.is_verified) phone,
 EXISTS(SELECT FROM customer_identities i WHERE i.user_id=u.id AND i.provider='telegram' AND i.is_verified) tg
 FROM users u LEFT JOIN user_loyalty_states s ON s.user_id=u.id
), w AS (
 SELECT user_id,count(*) n,sum(points_delta) points FROM loyalty_operations
 WHERE operation_type='welcome_bonus' AND status='committed' GROUP BY user_id
), unlinked AS (SELECT * FROM profiles WHERE phone AND NOT tg AND status='active' AND b>0),
a AS (SELECT lot_id,sum(points) used FROM point_allocations WHERE allocation_type<>'reversal_restore' GROUP BY lot_id)
SELECT json_build_object(
'unlinked',(SELECT json_build_array(count(*),sum(b)) FROM unlinked),
'new_unlinked_incident_window',(SELECT json_build_array(count(*),sum(b)) FROM unlinked WHERE created_at BETWEEN '2026-12-19 10:40Z' AND '2026-12-19 12:45Z'),
'zero_with_both',(SELECT count(*) FROM profiles WHERE phone AND tg AND b=0 AND status='active'),
'zero_tg_without_phone',(SELECT count(*) FROM profiles WHERE tg AND NOT phone AND b=0 AND status='active'),
'missing_state',(SELECT count(*) FROM profiles WHERE status='active' AND b IS NULL),
'ambiguous',(SELECT count(*) FROM (SELECT user_id,provider FROM customer_identities GROUP BY 1,2 HAVING count(*)>1) x),
'merged_with_identity',(SELECT count(*) FROM profiles WHERE status='merged' AND (phone OR tg OR b<>0)),
'broken_chains',(SELECT count(DISTINCT root) FROM paths p LEFT JOIN users u ON u.id=p.nxt WHERE cycle OR (nxt IS NOT NULL AND u.id IS NULL) OR (nxt IS NULL AND EXISTS(SELECT FROM users t WHERE t.id=p.id AND t.status='merged'))),
'merge_mismatches',(SELECT count(*) FROM customer_merges m LEFT JOIN point_transactions d ON d.operation_id=m.source_points_operation_id LEFT JOIN point_transactions c ON c.operation_id=m.canonical_points_operation_id WHERE d.delta IS DISTINCT FROM -m.points_transferred OR c.delta IS DISTINCT FROM m.points_transferred OR m.canonical_points_after<>m.canonical_points_before+m.points_transferred),
'both_welcome',(SELECT json_build_array(count(*),sum(x.points+y.points)) FROM customer_merges m JOIN w x ON x.user_id=m.source_user_id JOIN w y ON y.user_id=m.canonical_user_id),
'duplicate_welcome',(SELECT count(*) FROM w WHERE n>1),
'allocations',(SELECT count(*) FROM point_lots l LEFT JOIN a ON a.lot_id=l.id WHERE l.initial_points-l.remaining_points<>coalesce(a.used,0)),
'overdue',(SELECT coalesce(sum(remaining_points),0) FROM point_lots WHERE expires_at<=now()),
'expired',(SELECT json_build_array(count(distinct user_id),sum(-points_delta)) FROM loyalty_operations WHERE operation_type LIKE '%expir%' AND points_delta<0),
'bad_transactions',(SELECT count(*) FROM loyalty_operations o LEFT JOIN point_transactions t ON t.operation_id=o.id WHERE (o.status<>'committed' AND t.id IS NOT NULL) OR (o.status='committed' AND o.points_delta<>0 AND t.delta IS DISTINCT FROM o.points_delta)),
'stranded',(SELECT count(*) FROM profiles p WHERE status='merged' AND (EXISTS(SELECT FROM customer_passes WHERE user_id=p.id) OR EXISTS(SELECT FROM customer_orders WHERE user_id=p.id) OR EXISTS(SELECT FROM loyalty_operations WHERE user_id=p.id AND status='pending'))),
'snapshot_sha256',(SELECT encode(sha256(convert_to('v1:'||coalesce(string_agg(json_build_array(id,user_id,operation_id,delta,balance_before,balance_after,created_at)::text,E'\n' ORDER BY id),''),'UTF8')),'hex') FROM point_transactions)
);
COMMIT;
