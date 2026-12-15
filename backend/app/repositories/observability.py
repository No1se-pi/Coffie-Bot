"""Bounded read models. Never return freeform audit or notification payloads."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class ObservationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def attention(self, venue: UUID | None) -> dict[str, int]:
        row = (
            (
                await self.session.execute(
                    text("""
        SELECT
         (SELECT count(*) FROM loyalty_operations o LEFT JOIN locations l ON l.id=o.location_id
          WHERE o.status='pending' AND o.operation_type='purchase_accrual'
          AND (cast(:venue AS uuid) IS NULL OR l.venue_id=:venue)) AS approvals,
         (SELECT count(*) FROM receipts WHERE is_draft AND status='active'
          AND (cast(:venue AS uuid) IS NULL OR venue_id=:venue)) AS drafts,
         (SELECT count(*) FROM public_reviews WHERE status='pending'
          AND (cast(:venue AS uuid) IS NULL OR venue_id=:venue)) AS reviews,
         (SELECT count(*) FROM receipts r JOIN receipt_risk_flags f ON f.receipt_id=r.id
          WHERE f.code='duplicate_receipt_number' AND f.resolved_at IS NULL AND r.status='active'
          AND (cast(:venue AS uuid) IS NULL OR r.venue_id=:venue)) AS duplicates,
         (SELECT count(*) FROM feedback_items WHERE status='new') AS feedback,
         (SELECT count(*) FROM staff_tip_profiles WHERE status='pending_review') AS tips,
         (SELECT count(*) FROM staff_members s WHERE s.is_active AND s.role='staff'
          AND NOT EXISTS(SELECT 1 FROM staff_benefit_policies p
          WHERE p.staff_id=s.id AND p.enabled)) AS benefits,
         (SELECT count(*) FROM broadcasts WHERE status='failed') AS broadcasts
        """),
                    {"venue": venue},
                )
            )
            .mappings()
            .one()
        )
        return {key: int(value) for key, value in row.items()}

    async def trace(self, operation: UUID) -> list[dict[str, object]]:
        # Original and reversal share the same root. Do not infer by time or amount.
        rows = await self.session.execute(
            text("""
        WITH root AS (SELECT coalesce(reversal_of_id,id) AS id FROM loyalty_operations
         WHERE id=:operation), ops AS (
         SELECT o.* FROM loyalty_operations o JOIN root r ON o.id=r.id OR o.reversal_of_id=r.id
        ), timeline AS (
          SELECT o.occurred_at AS at_time,o.operation_type AS kind,o.id,
          s.display_name AS actor,o.points_delta AS points,o.purchase_amount_minor AS amount
          FROM ops o LEFT JOIN staff_members s ON s.id=o.actor_staff_id
          UNION ALL SELECT r.created_at,'receipt',r.id,s.display_name,NULL,r.amount_minor
          FROM receipts r JOIN ops o ON r.loyalty_operation_id=o.id
          LEFT JOIN staff_members s ON s.id=r.created_by_staff_id
          UNION ALL SELECT a.created_at,a.event_type,a.id,s.display_name,NULL,NULL
          FROM audit_events a JOIN ops o ON a.object_id=o.id AND a.object_type='loyalty_operation'
          LEFT JOIN staff_members s ON s.id=a.actor_staff_id
          UNION ALL SELECT n.created_at,'queued',n.id,NULL,NULL,NULL
          FROM notification_outbox n JOIN ops o ON n.payload->>'operation_id'=cast(o.id AS text)
          UNION ALL SELECT coalesce(n.sent_at,n.updated_at),'notification.'||n.status,
          n.id,NULL,NULL,NULL FROM notification_outbox n
          JOIN ops o ON n.payload->>'operation_id'=cast(o.id AS text)
          WHERE n.status IN ('sent','failed')
        ) SELECT * FROM timeline ORDER BY at_time,id,kind LIMIT 100
        """),
            {"operation": operation},
        )
        return [dict(row) for row in rows.mappings()]
