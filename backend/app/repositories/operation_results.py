"""Look up a write by its exact key and authenticated author only."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.engagement import BulkBonusBatch, CustomerPass, PassPurchase, PassUsage
from app.models.enums import LoyaltyOperationType
from app.models.orders import CustomerOrder
from app.models.receipts import Receipt, ReceiptRevision
from app.models.staff_benefits import StaffBenefitOperation
from app.repositories.loyalty import LoyaltyRepository
from app.repositories.orders import OrderRepository
from app.repositories.receipts import ReceiptRepository
from app.security.rbac import Actor


class ResultRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def lookup(self, actor: Actor, kind: str, key: str) -> tuple[UUID, str] | None:
        # Wait behind a write already in progress before reading its committed result.
        uid, staff = actor.user_id, actor.staff_member_id
        if kind in LoyaltyOperationType:
            repo = LoyaltyRepository(self.session)
            await repo.acquire_idempotency_lock(kind, key)
            op = await repo.get_operation_by_idempotency(
                operation_type=LoyaltyOperationType(kind), idempotency_key=key
            )
            if not op or op.actor_user_id != uid:
                return None
            if kind == "points_product_purchase":
                if op.user_id != uid:
                    return None
            elif not staff or op.actor_staff_id != staff:
                return None
            return op.id, op.status.value
        if kind == "order":
            await OrderRepository(self.session).acquire_idempotency_lock(uid, key)
            order = await self.session.scalar(
                select(CustomerOrder).where(
                    CustomerOrder.user_id == uid, CustomerOrder.idempotency_key == key
                )
            )
            return (order.id, order.status.value) if order else None
        if kind == "pass_purchase":
            purchase = await self.session.scalar(
                select(PassPurchase).where(
                    PassPurchase.user_id == uid, PassPurchase.idempotency_key == key
                )
            )
            return (purchase.id, purchase.status) if purchase else None
        if not staff:
            return None
        if kind == "receipt":
            await ReceiptRepository(self.session).acquire_idempotency_lock(staff, key)
            receipt = await self.session.scalar(
                select(Receipt).where(
                    Receipt.created_by_staff_id == staff, Receipt.idempotency_key == key
                )
            )
            return (receipt.id, receipt.status.value) if receipt else None
        result: UUID | None = None
        if kind == "receipt_edit":
            result = await self.session.scalar(
                select(ReceiptRevision.receipt_id).where(
                    ReceiptRevision.edited_by_staff_id == staff,
                    ReceiptRevision.idempotency_key == f"receipt-edit:{uid}:{key}",
                )
            )
        elif kind == "benefit":
            result = await self.session.scalar(
                select(StaffBenefitOperation.id).where(
                    StaffBenefitOperation.staff_id == staff,
                    StaffBenefitOperation.idempotency_key == "purchase:" + key,
                )
            )
        elif kind == "pass_use":
            result = await self.session.scalar(
                select(PassUsage.id).where(
                    PassUsage.actor_staff_id == staff, PassUsage.idempotency_key == key
                )
            )
        elif kind == "pass_issue":
            result = await self.session.scalar(
                select(CustomerPass.id).where(
                    CustomerPass.issued_by_staff_id == staff, CustomerPass.idempotency_key == key
                )
            )
        elif kind == "bulk":
            batch = await self.session.scalar(
                select(BulkBonusBatch).where(
                    BulkBonusBatch.created_by_staff_id == staff,
                    BulkBonusBatch.idempotency_key == key,
                )
            )
            return (batch.id, batch.status.value) if batch else None
        return (result, "committed") if result else None
