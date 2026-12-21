"""PostgreSQL adapter for receipt creation, revisions, and risk counts."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access import StaffMember, User
from app.models.audit import AuditEvent
from app.models.content import Location, Venue
from app.models.enums import ReceiptStatus
from app.models.loyalty import LoyaltySettings
from app.models.media import MediaFile
from app.models.receipts import Receipt, ReceiptRevision, ReceiptRiskFlag, ReceiptRiskSettings


class ReceiptRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def location_belongs_to_venue(self, location_id: UUID, venue_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(Location.id).where(
                    Location.id == location_id,
                    Location.venue_id == venue_id,
                    Location.is_active.is_(True),
                )
            )
        )

    async def has_staff_photo(self, media_id: UUID, staff_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(Receipt.id)
                .where(Receipt.image_media_id == media_id, Receipt.created_by_staff_id == staff_id)
                .limit(1)
            )
        )

    def transaction(self) -> AbstractAsyncContextManager[None]:
        return self._transaction()

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[None]:
        # FastAPI shares the session with authentication, which may have
        # already started a read transaction. Only own implicit transactions.
        transaction = self._session.sync_session.get_transaction()
        if transaction is None:
            async with self._session.begin():
                yield
            return
        if transaction.origin.name != "AUTOBEGIN":
            raise RuntimeError("Unexpected explicit outer receipt transaction")
        try:
            yield
            await self._session.commit()
        except BaseException:
            await self._session.rollback()
            raise

    async def acquire_idempotency_lock(self, staff_id: UUID, key: str) -> None:
        digest = hashlib.sha256(f"receipt:{staff_id}:{key}".encode()).digest()
        lock_id = int.from_bytes(digest[:8], "big", signed=True)
        await self._session.execute(select(func.pg_advisory_xact_lock(lock_id)))

    async def get_by_idempotency(self, staff_id: UUID, key: str) -> Receipt | None:
        return cast(
            Receipt | None,
            await self._session.scalar(
                select(Receipt).where(
                    Receipt.created_by_staff_id == staff_id, Receipt.idempotency_key == key
                )
            ),
        )

    async def get(self, receipt_id: UUID, *, for_update: bool = False) -> Receipt | None:
        statement = select(Receipt).where(Receipt.id == receipt_id)
        if for_update:
            statement = statement.with_for_update()
        return cast(Receipt | None, await self._session.scalar(statement))

    async def get_revision_by_key(self, key: str) -> ReceiptRevision | None:
        return cast(
            ReceiptRevision | None,
            await self._session.scalar(
                select(ReceiptRevision).where(ReceiptRevision.idempotency_key == key)
            ),
        )

    async def get_audit_by_key(self, key: str) -> AuditEvent | None:
        return cast(
            AuditEvent | None,
            await self._session.scalar(select(AuditEvent).where(AuditEvent.idempotency_key == key)),
        )

    async def list_revisions(self, receipt_id: UUID) -> list[ReceiptRevision]:
        return list(
            await self._session.scalars(
                select(ReceiptRevision)
                .where(ReceiptRevision.receipt_id == receipt_id)
                .order_by(ReceiptRevision.revision, ReceiptRevision.id)
            )
        )

    async def list_flags(self, receipt_id: UUID) -> list[ReceiptRiskFlag]:
        return list(
            await self._session.scalars(
                select(ReceiptRiskFlag)
                .where(ReceiptRiskFlag.receipt_id == receipt_id)
                .order_by(ReceiptRiskFlag.created_at, ReceiptRiskFlag.id)
            )
        )

    async def staff_name(self, staff_id: UUID) -> str:
        return (
            await self._session.scalar(
                select(StaffMember.display_name).where(StaffMember.id == staff_id)
            )
            or "Сотрудник без имени"
        )

    async def business_settings(self) -> LoyaltySettings:
        return (
            await self._session.scalars(
                select(LoyaltySettings).where(LoyaltySettings.singleton_key == "default")
            )
        ).one()

    async def list_receipts(
        self,
        *,
        limit: int,
        staff_id: UUID | None = None,
        offset: int = 0,
        staff: str = "",
        venue: str = "",
        started: datetime | None = None,
        ended: datetime | None = None,
        state: str = "",
    ) -> list[Receipt]:
        statement = (
            select(Receipt).order_by(Receipt.created_at.desc(), Receipt.id.desc()).limit(limit)
        )
        if staff_id is not None:
            statement = statement.where(Receipt.created_by_staff_id == staff_id)
        if staff:
            statement = statement.join(
                StaffMember, StaffMember.id == Receipt.created_by_staff_id
            ).where(StaffMember.display_name.icontains(staff, autoescape=True))
        if venue:
            statement = statement.join(Venue, Venue.id == Receipt.venue_id).where(
                Venue.name.icontains(venue, autoescape=True)
            )
        if started:
            statement = statement.where(Receipt.created_at >= started)
        if ended:
            statement = statement.where(Receipt.created_at < ended)
        if state == "cancelled":
            statement = statement.where(Receipt.status == ReceiptStatus.CANCELLED)
        elif state:
            statement = statement.where(
                Receipt.status == ReceiptStatus.ACTIVE, Receipt.is_draft.is_(state == "draft")
            )
        return list(await self._session.scalars(statement.offset(offset)))

    async def page_details(
        self, receipts: list[Receipt], *, include_flags: bool
    ) -> tuple[
        dict[UUID, tuple[str, str, str]],
        dict[UUID, list[ReceiptRevision]],
        dict[UUID, list[ReceiptRiskFlag]],
    ]:
        # Only hydrate the already authorised page, preserving stable detail order.
        names: dict[UUID, tuple[str, str, str]] = {}
        revisions: dict[UUID, list[ReceiptRevision]] = {}
        flags: dict[UUID, list[ReceiptRiskFlag]] = {}
        ids = [receipt.id for receipt in receipts]
        if not ids:
            return names, revisions, flags
        rows = await self._session.execute(
            select(
                Receipt.id, User.first_name, User.last_name, Venue.name, StaffMember.display_name
            )
            .select_from(Receipt)
            .join(User, User.id == Receipt.user_id)
            .join(Venue, Venue.id == Receipt.venue_id)
            .join(StaffMember, StaffMember.id == Receipt.created_by_staff_id)
            .where(Receipt.id.in_(ids))
        )
        for key, first, last, venue, staff in rows:
            names[key] = (
                " ".join(part for part in (first, last) if part),
                venue,
                staff or "Сотрудник без имени",
            )
        for rev in await self._session.scalars(
            select(ReceiptRevision)
            .where(ReceiptRevision.receipt_id.in_(ids))
            .order_by(ReceiptRevision.revision, ReceiptRevision.id)
        ):
            revisions.setdefault(rev.receipt_id, []).append(rev)
        if include_flags:
            for flag in await self._session.scalars(
                select(ReceiptRiskFlag)
                .where(ReceiptRiskFlag.receipt_id.in_(ids))
                .order_by(ReceiptRiskFlag.created_at, ReceiptRiskFlag.id)
            ):
                flags.setdefault(flag.receipt_id, []).append(flag)
        return names, revisions, flags

    async def get_user(self, user_id: UUID) -> User | None:
        return cast(User | None, await self._session.scalar(select(User).where(User.id == user_id)))

    async def get_venue(self, venue_id: UUID) -> Venue | None:
        return cast(
            Venue | None, await self._session.scalar(select(Venue).where(Venue.id == venue_id))
        )

    async def get_media(self, media_id: UUID) -> MediaFile | None:
        return cast(
            MediaFile | None,
            await self._session.scalar(
                select(MediaFile).where(MediaFile.id == media_id).with_for_update()
            ),
        )

    async def image_used_elsewhere(self, media_id: UUID, receipt_id: UUID | None) -> bool:
        # Called after locking the media row. Replaced images remain in the journal.
        stmt = select(ReceiptRevision.id).where(ReceiptRevision.image_media_id == media_id)
        if receipt_id is not None:
            stmt = stmt.where(ReceiptRevision.receipt_id != receipt_id)
        return await self._session.scalar(stmt.limit(1)) is not None

    async def settings(self) -> ReceiptRiskSettings:
        value = await self._session.scalar(
            select(ReceiptRiskSettings).where(ReceiptRiskSettings.singleton_key == "default")
        )
        if value is None:
            raise RuntimeError("Receipt risk settings are missing")
        return value

    async def count_since(
        self,
        *,
        since: datetime,
        staff_id: UUID | None = None,
        user_id: UUID | None = None,
        amount_minor: int | None = None,
    ) -> int:
        statement = (
            select(func.count())
            .select_from(Receipt)
            .where(Receipt.created_at >= since, Receipt.is_draft.is_(False))
        )
        if staff_id is not None:
            statement = statement.where(Receipt.created_by_staff_id == staff_id)
        if user_id is not None:
            statement = statement.where(Receipt.user_id == user_id)
        if amount_minor is not None:
            statement = statement.where(Receipt.amount_minor == amount_minor)
        return int(await self._session.scalar(statement) or 0)

    async def count_number(self, receipt_number: str, *, excluding_id: UUID | None = None) -> int:
        statement = (
            select(func.count())
            .select_from(Receipt)
            .where(func.lower(Receipt.receipt_number) == receipt_number.casefold())
        )
        if excluding_id is not None:
            statement = statement.where(Receipt.id != excluding_id)
        return int(await self._session.scalar(statement) or 0)

    async def count_staff_cancellations(self, staff_id: UUID, *, since: datetime) -> int:
        statement = (
            select(func.count())
            .select_from(Receipt)
            .where(
                Receipt.cancelled_by_staff_id == staff_id,
                Receipt.cancelled_at >= since,
            )
        )
        return int(await self._session.scalar(statement) or 0)

    def add(self, value: object) -> None:
        self._session.add(value)

    def add_all(self, values: list[object]) -> None:
        self._session.add_all(values)

    async def flush(self) -> None:
        await self._session.flush()
