"""SQL queries for public review creation and moderation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access import StaffMember, User
from app.models.content import Venue
from app.models.engagement import PublicReview, ReviewShift
from app.models.enums import ReceiptStatus, ReviewStatus, Role, TipProfileStatus, UserStatus
from app.models.orders import CustomerOrder, OrderSuborder
from app.models.receipts import Receipt
from app.models.staff import StaffTipProfile


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    review: PublicReview
    venue_name: str
    employee_name: str | None


class ReviewRepository:
    """Repository whose service owns the commit boundary."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._transaction()

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[None]:
        if not self._session.in_transaction():
            async with self._session.begin():
                yield
            return
        try:
            yield
        except BaseException:
            await self._session.rollback()
            raise
        else:
            await self._session.commit()

    async def get_user(self, user_id: UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def get_venue(self, venue_id: UUID) -> Venue | None:
        return await self._session.get(Venue, venue_id)

    async def get_employee(self, staff_id: UUID) -> StaffMember | None:
        return await self._session.get(StaffMember, staff_id)

    async def order_time(self, order_id: UUID, user_id: UUID, venue_id: UUID) -> datetime | None:
        return cast(
            datetime | None,
            await self._session.scalar(
                select(CustomerOrder.created_at)
                .join(OrderSuborder, OrderSuborder.order_id == CustomerOrder.id)
                .where(
                    CustomerOrder.id == order_id,
                    CustomerOrder.user_id == user_id,
                    OrderSuborder.venue_id == venue_id,
                )
                .limit(1)
            ),
        )

    @staticmethod
    def _completed_receipts(user_id: UUID, venue_id: UUID) -> tuple[ColumnElement[bool], ...]:
        return (
            Receipt.user_id == user_id,
            Receipt.venue_id == venue_id,
            Receipt.status == ReceiptStatus.ACTIVE,
            Receipt.is_draft.is_(False),
        )

    async def receipts_for_review(
        self, user_id: UUID, venue_id: UUID
    ) -> list[tuple[UUID, datetime]]:
        rows = await self._session.execute(
            select(Receipt.id, Receipt.created_at)
            .where(
                *self._completed_receipts(user_id, venue_id),
                ~select(PublicReview.id).where(PublicReview.receipt_id == Receipt.id).exists(),
            )
            .order_by(Receipt.created_at.desc())
            .limit(20)
        )
        return [(receipt_id, created_at) for receipt_id, created_at in rows]

    async def receipt_time(
        self, receipt_id: UUID, user_id: UUID, venue_id: UUID, *, lock: bool = False
    ) -> datetime | None:
        statement = select(Receipt.created_at).where(
            *self._completed_receipts(user_id, venue_id), Receipt.id == receipt_id
        )
        if lock:
            statement = statement.with_for_update()
        return cast(datetime | None, await self._session.scalar(statement))

    async def has_receipt_review(self, receipt_id: UUID) -> bool:
        result = await self._session.scalar(
            select(PublicReview.id).where(PublicReview.receipt_id == receipt_id).limit(1)
        )
        return result is not None

    async def shifts(self, venue_id: UUID) -> list[ReviewShift]:
        return list(
            (
                await self._session.scalars(
                    select(ReviewShift)
                    .where(ReviewShift.venue_id == venue_id)
                    .order_by(ReviewShift.starts_at.desc())
                    .limit(100)
                )
            ).all()
        )

    async def assigned_staff(self, venue_id: UUID, instant: datetime) -> set[UUID]:
        rows = await self._session.scalars(
            select(ReviewShift.staff_ids).where(
                ReviewShift.venue_id == venue_id,
                ReviewShift.starts_at <= instant,
                ReviewShift.ends_at > instant,
            )
        )
        return {UUID(value) for staff_ids in rows for value in staff_ids}

    async def employee_cards(self, staff_ids: set[UUID]) -> list[dict[str, str]]:
        rows = (
            await self._session.execute(
                select(
                    StaffMember.id,
                    func.coalesce(
                        StaffTipProfile.published_name, StaffMember.display_name, User.first_name
                    ),
                    StaffTipProfile.published_photo_media_id,
                )
                .join(User, User.id == StaffMember.user_id)
                .outerjoin(
                    StaffTipProfile,
                    and_(
                        StaffTipProfile.staff_member_id == StaffMember.id,
                        StaffTipProfile.is_visible.is_(True),
                        StaffTipProfile.status == TipProfileStatus.APPROVED,
                    ),
                )
                .where(
                    StaffMember.id.in_(staff_ids),
                    StaffMember.is_active.is_(True),
                    StaffMember.archived_at.is_(None),
                    StaffMember.role != Role.COURIER,
                    User.status == UserStatus.ACTIVE,
                )
                .order_by(StaffMember.id)
            )
        ).all()
        return [
            {
                "id": str(staff_id),
                "name": name,
                "photo_url": f"/api/v1/media/{photo}" if photo else "",
            }
            for staff_id, name, photo in rows
        ]

    async def save_shift(self, values: dict[str, object]) -> ReviewShift:
        insert_shift = insert(ReviewShift).values(**values)
        return (
            await self._session.scalars(
                insert_shift.on_conflict_do_update(
                    index_elements=[ReviewShift.id],
                    set_={key: value for key, value in values.items() if key != "id"},
                ).returning(ReviewShift),
                execution_options={"populate_existing": True},
            )
        ).one()

    async def get(self, review_id: UUID, *, for_update: bool = False) -> PublicReview | None:
        statement = select(PublicReview).where(PublicReview.id == review_id)
        if for_update:
            statement = statement.with_for_update()
        return cast(PublicReview | None, await self._session.scalar(statement))

    async def list_records(
        self,
        *,
        status: ReviewStatus | None = None,
        user_id: UUID | None = None,
        venue_id: UUID | None = None,
        limit: int = 100,
    ) -> list[ReviewRecord]:
        filters = []
        if status is not None:
            filters.append(PublicReview.status == status)
        if user_id is not None:
            filters.append(PublicReview.user_id == user_id)
        if venue_id is not None:
            filters.append(PublicReview.venue_id == venue_id)
        rows = (
            await self._session.execute(
                select(PublicReview, Venue.name, StaffMember.display_name)
                .join(Venue, Venue.id == PublicReview.venue_id)
                .outerjoin(StaffMember, StaffMember.id == PublicReview.employee_staff_id)
                .where(*filters)
                .order_by(PublicReview.created_at.desc(), PublicReview.id.desc())
                .limit(limit)
            )
        ).all()
        return [
            ReviewRecord(review=row[0], venue_name=row[1], employee_name=row[2]) for row in rows
        ]

    async def active_customer(self, user_id: UUID) -> User | None:
        return cast(
            User | None,
            await self._session.scalar(
                select(User).where(User.id == user_id, User.status == UserStatus.ACTIVE)
            ),
        )

    def add_all(self, values: list[object]) -> None:
        self._session.add_all(values)

    async def flush(self) -> None:
        await self._session.flush()


def review_record(review: PublicReview, venue: Venue, employee: StaffMember | None) -> ReviewRecord:
    return ReviewRecord(
        review=review,
        venue_name=venue.name,
        employee_name=employee.display_name if employee is not None else None,
    )
