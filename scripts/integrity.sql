-- Aggregate-only snapshot. A reversal compensates the original journal entry.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '5s';
WITH journal AS (
 SELECT user_id,sum(delta) AS points FROM point_transactions GROUP BY user_id
), wallets AS (
 SELECT user_id,sum(balance_points) AS points FROM loyalty_wallets GROUP BY user_id
), lots AS (
 SELECT wallet_id,sum(remaining_points) AS points FROM point_lots GROUP BY wallet_id
), benefits AS (
 SELECT grant_id,sum(delta) AS points FROM staff_benefit_operations GROUP BY grant_id
), usages AS (
 SELECT pass_id,sum(uses_before-uses_after) AS used FROM pass_usages GROUP BY pass_id
)
SELECT json_build_object(
 'schema',(SELECT version_num FROM alembic_version),
 'operations',(SELECT count(*) FROM loyalty_operations),
 'journal_total',(SELECT coalesce(sum(points),0) FROM journal),
 'balances',(SELECT count(*) FROM user_loyalty_states s FULL JOIN journal j USING(user_id)
  FULL JOIN wallets w USING(user_id) WHERE coalesce(s.points_balance,0)<>coalesce(j.points,0)
  OR coalesce(s.points_balance,0)<>coalesce(w.points,0) OR s.points_balance<0),
 'lots',(SELECT count(*) FROM loyalty_wallets w LEFT JOIN lots l ON w.id=l.wallet_id
  WHERE w.balance_points<>coalesce(l.points,0) OR w.balance_points<0),
 'duplicate_entries',(SELECT count(operation_id)-count(distinct operation_id) FROM point_transactions),
 'duplicate_reversals',(SELECT count(reversal_of_id)-count(distinct reversal_of_id) FROM loyalty_operations),
 'duplicate_months',(SELECT count(*)-count(distinct (staff_id,period)) FROM staff_benefit_grants),
 'staff_balances',(SELECT count(*) FROM staff_benefit_grants g LEFT JOIN benefits b ON b.grant_id=g.id
  WHERE g.remaining_points<>coalesce(b.points,0) OR g.remaining_points<0),
 'passes',(SELECT count(*) FROM customer_passes p LEFT JOIN usages u ON p.id=u.pass_id
  WHERE p.remaining_uses<>p.total_uses-coalesce(u.used,0)),
 'pending_reviews',(SELECT count(*) FROM loyalty_operations WHERE status='pending' AND operation_type='purchase_accrual'),
 'other_pending',(SELECT count(*) FROM loyalty_operations WHERE status='pending' AND operation_type<>'purchase_accrual'),
 'failed_24h',(SELECT count(*) FROM notification_outbox WHERE status='failed' AND created_at>=now()-interval '24 hours'),
 'queue_depth',(SELECT count(*) FROM notification_outbox WHERE status IN ('pending','processing')),
 'oldest_task_seconds',(SELECT greatest(0,extract(epoch FROM now()-min(created_at)))::bigint
  FROM notification_outbox WHERE status IN ('pending','processing')),
 'queue_lag_seconds',(SELECT coalesce(max(extract(epoch FROM now()-coalesce(lease_until,next_attempt_at,created_at))),0)::bigint
  FROM notification_outbox WHERE status IN ('pending','processing') AND coalesce(lease_until,next_attempt_at,created_at)<now())
);
COMMIT;
