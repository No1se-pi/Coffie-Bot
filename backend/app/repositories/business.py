"""One consistent PostgreSQL snapshot for totals, comparisons and drill-down."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Never infer a sale from a positive delta. Order redemptions are per suborder.
REPORT = """
WITH RECURSIVE profiles(id,customer) AS (
 SELECT id,id FROM users WHERE merged_into_user_id IS NULL
 UNION ALL SELECT u.id,p.customer FROM users u JOIN profiles p ON u.merged_into_user_id=p.id
), ops AS (
 SELECT o.*,l.venue_id FROM loyalty_operations o LEFT JOIN locations l ON l.id=o.location_id
 WHERE o.status='committed' AND o.occurred_at<:finish
 AND NOT EXISTS(SELECT 1 FROM loyalty_operations r WHERE r.reversal_of_id=o.id AND
    r.status='committed')
), sales AS (
 SELECT o.id,o.user_id,o.occurred_at AS at_time,o.purchase_amount_minor AS amount,
 o.venue_id,o.actor_staff_id AS staff,o.operation_type AS kind FROM ops o
 WHERE o.operation_type IN ('purchase_accrual','points_redemption') AND o.purchase_amount_minor>0
 AND NOT EXISTS(SELECT 1 FROM order_point_redemptions d WHERE d.loyalty_operation_id=o.id)
 AND NOT EXISTS(SELECT 1 FROM receipts r WHERE r.loyalty_operation_id=o.id AND r.status='cancelled')
 UNION ALL
 SELECT id,user_id,created_at,amount_minor,venue_id,created_by_staff_id,'receipt'
 FROM receipts WHERE status='active' AND NOT is_draft AND loyalty_operation_id IS
    NULL AND created_at<:finish
 UNION ALL
 SELECT o.id,o.user_id,o.created_at,
 CASE WHEN cast(:venue AS uuid) IS NULL THEN o.total_minor ELSE sum(s.total_minor)::bigint END,
 cast(:venue AS uuid),NULL,'order'
 FROM customer_orders o JOIN order_suborders s ON s.order_id=o.id
 WHERE o.status='delivered' AND s.status<>'cancelled' AND o.created_at<:finish
 AND (cast(:venue AS uuid) IS NULL OR s.venue_id=:venue) GROUP BY o.id
), periods AS (
 SELECT 0 AS period,cast(:start AS timestamptz) AS lo,cast(:finish AS timestamptz) AS hi
 UNION ALL SELECT 1,:previous,:start
), selected AS (
 SELECT s.*,p.customer,d.period,d.lo FROM sales s JOIN profiles p ON s.user_id=p.id
 JOIN periods d ON s.at_time>=d.lo AND s.at_time<d.hi
 WHERE (cast(:venue AS uuid) IS NULL OR s.venue_id=:venue)
 AND (cast(:staff AS uuid) IS NULL OR s.staff=:staff)
 AND (cast(:kind AS text) IS NULL OR s.kind=:kind)
), first_sales AS (
 SELECT p.customer,min(s.at_time) AS first_at FROM sales s JOIN profiles p ON p.id=s.user_id
 WHERE cast(:venue AS uuid) IS NULL OR s.venue_id=:venue GROUP BY p.customer
), buyers AS (
 SELECT period,customer,min(at_time) AS at_time,sum(amount) AS amount,count(*) AS purchases,
 min(first_at)<lo AS has_prior
 FROM selected s JOIN first_sales USING(customer) GROUP BY period,customer,lo
), visits_in_scope AS (
 SELECT v.id,v.visited_at AS at_time,p.customer,d.period FROM visits v
 JOIN ops o ON o.id=v.operation_id JOIN profiles p ON p.id=v.user_id
 JOIN periods d ON v.visited_at>=d.lo AND v.visited_at<d.hi
 LEFT JOIN locations l ON l.id=v.location_id
 WHERE (cast(:venue AS uuid) IS NULL OR l.venue_id=:venue)
 AND (cast(:staff AS uuid) IS NULL OR v.staff_member_id=:staff)
 AND (cast(:kind AS text) IS NULL OR o.operation_type=:kind)
), movements AS (
 SELECT o.id,p.customer,o.occurred_at AS at_time,d.period,b.metric,b.amount
 FROM ops o JOIN profiles p ON p.id=o.user_id
 JOIN periods d ON o.occurred_at>=d.lo AND o.occurred_at<d.hi
 CROSS JOIN LATERAL (VALUES
 ('earned',CASE WHEN o.operation_type='purchase_accrual' THEN
    o.points_delta-o.reward_bonus_points END),
 ('gifts',CASE WHEN o.operation_type='welcome_bonus' THEN o.points_delta ELSE
    o.reward_bonus_points END),
 ('bulk',CASE WHEN o.operation_type='bulk_bonus' THEN o.points_delta END),
 ('adjusted',CASE WHEN o.operation_type='admin_adjustment' THEN o.points_delta END),
 ('restored',CASE WHEN o.operation_type='operation_reversal' AND o.points_delta>0
    THEN o.points_delta END),
 ('spent',CASE WHEN o.operation_type IN
    ('points_redemption','points_product_purchase') AND o.points_delta<0 THEN -o.points_delta END)
 ) b(metric,amount)
 WHERE b.amount<>0 AND (cast(:venue AS uuid) IS NULL OR o.venue_id=:venue)
 AND (cast(:staff AS uuid) IS NULL OR o.actor_staff_id=:staff)
 AND (cast(:kind AS text) IS NULL OR o.operation_type=:kind)
), facts AS (
 SELECT period,'sales' AS metric,id,customer,at_time,amount,1::bigint AS purchases FROM selected
 UNION ALL SELECT period,m,customer,customer,at_time,amount,purchases FROM buyers
 CROSS JOIN LATERAL unnest(ARRAY['buyers',CASE WHEN has_prior THEN 'returning' ELSE 'new' END,
 CASE WHEN purchases>1 THEN 'repeat' END]) m WHERE m IS NOT NULL
 UNION ALL SELECT period,'visits',id,customer,at_time,0,0 FROM visits_in_scope
 UNION ALL SELECT period,metric,id,customer,at_time,amount,0 FROM movements
 UNION ALL SELECT d.period,'registered',u.id,u.id,u.created_at,0,0 FROM users u
 JOIN periods d ON u.created_at>=d.lo AND u.created_at<d.hi WHERE u.status<>'merged'
 UNION ALL SELECT d.period,'active',p.customer,p.customer,max(a.t),0,0 FROM sessions s
 JOIN profiles p ON p.id=s.user_id CROSS JOIN LATERAL (VALUES(s.created_at),(s.last_seen_at)) a(t)
 JOIN periods d ON a.t>=d.lo AND a.t<d.hi GROUP BY d.period,p.customer
), buckets AS (
 SELECT metric,at_time AT TIME ZONE :zone AS local_time FROM facts
 WHERE period=0 AND metric IN ('sales','visits')
), chart AS (
 SELECT bucket,count(*) FILTER(WHERE metric='sales') AS sales,count(*)
    FILTER(WHERE metric='visits') AS visits
 FROM buckets CROSS JOIN LATERAL (VALUES
 (to_char(local_time-make_interval(mins=>:boundary),'YYYY-MM-DD')),
    (to_char(local_time,'HH24'))) b(bucket)
 GROUP BY bucket
), details AS (
 SELECT CASE WHEN f.id=f.customer THEN left(cast(f.customer AS text),8)
 ELSE cast(f.id AS text) END AS id,
 concat('Гость · ',left(cast(f.customer AS text),8)) AS name,
 f.at_time,f.amount,f.purchases
 FROM facts f WHERE period=0 AND metric=:detail
 ORDER BY at_time DESC,f.id LIMIT 25 OFFSET :offset
), products AS (
 SELECT l.item_name AS name,sum(l.quantity) AS quantity,sum(l.total_minor) AS amount FROM selected a
 JOIN order_suborders s ON s.order_id=a.id JOIN order_lines l ON l.suborder_id=s.id
 WHERE a.period=0 AND a.kind='order' AND s.status<>'cancelled'
 AND (cast(:venue AS uuid) IS NULL OR s.venue_id=:venue)
 GROUP BY l.menu_item_id,l.item_name ORDER BY quantity DESC,name,l.menu_item_id LIMIT 10
)
SELECT json_build_object(
 'totals',(SELECT json_agg(t) FROM (SELECT period,metric,count(*) AS n,sum(amount) AS amount,
 round(avg(amount)) AS average FROM facts GROUP BY period,metric)t),
 'chart',(SELECT json_agg(c ORDER BY bucket) FROM chart c),
 'rows',(SELECT json_agg(r ORDER BY at_time DESC,id) FROM details r),
 'products',(SELECT json_agg(i) FROM products i),
 'venues',(SELECT json_agg(json_build_object('id',id,'name',name) ORDER BY name) FROM venues),
 'staff',(SELECT
    json_agg(json_build_object('id',s.id,'name',coalesce(s.display_name,u.first_name))
    ORDER BY s.id)
 FROM staff_members s JOIN users u ON u.id=s.user_id)
)
"""


class BusinessRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def report(
        self,
        *,
        start: datetime,
        finish: datetime,
        previous: datetime,
        zone: str,
        boundary: int,
        venue: UUID | None,
        staff: UUID | None,
        kind: str | None,
        detail: str | None,
        page: int,
    ) -> dict[str, object]:
        params = {
            "start": start,
            "finish": finish,
            "previous": previous,
            "zone": zone,
            "boundary": boundary,
            "venue": venue,
            "staff": staff,
            "kind": kind,
            "detail": detail,
            "offset": (page - 1) * 25,
        }
        result = await self.session.scalar(text(REPORT), params)
        return dict(result)
