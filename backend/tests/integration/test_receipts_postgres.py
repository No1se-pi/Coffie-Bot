"""PostgreSQL coverage for receipt idempotency, history, and risk flags."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes.media import serve_media, serve_receipt_media
from app.core.config import Settings
from app.core.errors import AppError
from app.models.access import StaffMember, User
from app.models.audit import AuditEvent
from app.models.cards import UserCard
from app.models.content import Location, Venue
from app.models.delivery import NotificationOutbox
from app.models.engagement import PublicReview
from app.models.enums import MediaStatus, PermissionCode, ReceiptSource, Role, UserStatus
from app.models.loyalty import LoyaltyOperation, PointTransaction, UserLoyaltyState, Visit
from app.models.loyalty_v2 import LoyaltyWallet, PointLot
from app.models.media import MediaFile
from app.models.receipts import Receipt, ReceiptRevision, ReceiptRiskFlag
from app.repositories.loyalty import LoyaltyRepository
from app.repositories.receipts import ReceiptRepository
from app.repositories.reviews import ReviewRepository
from app.security.rbac import Actor
from app.services.loyalty import LoyaltyService
from app.services.receipts import (
    ReceiptCreateCommand,
    ReceiptEditCommand,
    ReceiptService,
)
from app.services.reviews import ReviewCreateCommand, ReviewService


def _database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value or not value.startswith("postgresql+asyncpg://"):
        pytest.skip("An async PostgreSQL DATABASE_URL is required")
    return value


def _actor(user_id: UUID, staff_id: UUID) -> Actor:
    return Actor(
        user_id=user_id,
        telegram_id=1,
        session_id=uuid4(),
        role=Role.STAFF,
        staff_member_id=staff_id,
        permissions=frozenset(
            {
                PermissionCode.RECEIPTS_READ,
                PermissionCode.RECEIPTS_MANAGE,
                PermissionCode.POINTS_ACCRUE,
            }
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["documentary", "accrual", "draft"])
async def test_receipt_create_and_edit_are_idempotent_and_append_only(
    mode: str, tmp_path: Path
) -> None:
    with_accrual = mode != "documentary"
    is_draft = mode == "draft"
    engine = create_async_engine(_database_url())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    customer_id, staff_user_id, staff_id, venue_id, media_id = (uuid4() for _ in range(5))
    location_id = uuid4()
    username = f"receipt_{customer_id.hex[:15]}"
    async with sessions() as session, session.begin():
        session.add_all(
            [
                User(
                    id=customer_id,
                    telegram_id=None,
                    first_name="Receipt customer",
                    username=username,
                    status=UserStatus.ACTIVE,
                ),
                User(
                    id=staff_user_id,
                    telegram_id=None,
                    first_name="Receipt staff",
                    status=UserStatus.ACTIVE,
                ),
                Venue(
                    id=venue_id,
                    slug=f"receipt-{venue_id.hex}",
                    name="Receipt venue",
                    is_active=True,
                    sort_order=0,
                ),
            ]
        )
        await session.flush()
        session.add(
            StaffMember(
                id=staff_id,
                user_id=staff_user_id,
                role=Role.STAFF,
                display_name="Test barista",
                is_active=True,
            )
        )
        session.add(
            MediaFile(
                id=media_id,
                storage_key=f"receipt/{media_id}.jpg",
                original_filename="receipt.jpg",
                detected_mime="image/jpeg",
                byte_size=100,
                sha256="0" * 64,
                kind="receipt",
                status=MediaStatus.ACTIVE,
                uploaded_by_user_id=staff_user_id,
                attributes={},
            )
        )

    actor = _actor(staff_user_id, staff_id)
    if with_accrual:
        async with sessions() as session, session.begin():
            session.add_all(
                [
                    Location(
                        id=location_id,
                        venue_id=venue_id,
                        slug=f"receipt-{venue_id.hex}",
                        name="Receipt point",
                        address="Test",
                        is_active=True,
                    ),
                    UserCard(
                        user_id=customer_id, qr_token=uuid4().hex, short_code=uuid4().hex[:12]
                    ),
                    UserLoyaltyState(user_id=customer_id, points_balance=0),
                ]
            )
    create_key = str(uuid4())
    command = ReceiptCreateCommand(
        user_id=customer_id,
        venue_id=venue_id,
        amount_minor=20000 if with_accrual else 6_000_000,
        image_media_id=None if is_draft else media_id,
        source=ReceiptSource.MANUAL,
        accrual_location_id=location_id if with_accrual else None,
        save_as_draft=is_draft,
    )
    async with sessions() as session:
        service = ReceiptService(
            ReceiptRepository(session),
            LoyaltyService(LoyaltyRepository(session, join_transaction=True)),
        )
        # Authentication reads the actor on the same request session before the route.
        await session.scalar(select(User.id).where(User.id == staff_user_id))
        created = await service.create(actor, command, idempotency_key=create_key)
        replay = await service.create(actor, command, idempotency_key=create_key)
        receipt_id = created.receipt.id
        assert replay.receipt.id == receipt_id
        assert replay.idempotent_replay is True
        assert created.flags == ()
        if not is_draft:
            async with sessions() as another:
                with pytest.raises(AppError) as duplicate:
                    await ReceiptService(
                        ReceiptRepository(another),
                        LoyaltyService(LoyaltyRepository(another, join_transaction=True)),
                    ).create(actor, command, idempotency_key=str(uuid4()))
                assert duplicate.value.status_code == 409
        operation_id = created.receipt.loyalty_operation_id
        assert replay.receipt.loyalty_operation_id == operation_id
        if is_draft:
            assert replay.receipt.is_draft
            assert operation_id is None
        other_staff = _actor(uuid4(), uuid4())
        with pytest.raises(AppError) as forbidden:
            await service.get(other_staff, receipt_id)
        assert forbidden.value.status_code == 404
        assert await service.list(other_staff, limit=10) == []
        owner = replace(other_staff, role=Role.OWNER)
        matches = await service.list(
            owner,
            limit=20,
            staff="barista",
            venue="Receipt venue",
            state="draft" if is_draft else "active",
        )
        assert receipt_id in {row.receipt.id for row in matches}
        assert next(row for row in matches if row.receipt.id == receipt_id) == await service.get(
            owner, receipt_id
        )
        assert all(not row.flags for row in await service.list(actor, limit=20))
        assert not await service.list(owner, limit=20, staff="nonexistent employee")
        assert not await service.list(owner, limit=20, venue="nonexistent cafe")
        assert not await service.list(owner, limit=20, staff="Test barista", state="cancelled")

    if mode == "documentary":
        image_path = tmp_path / "receipt" / f"{media_id}.jpg"
        image_path.parent.mkdir()
        image_path.write_bytes(b"test image bytes")
        app = FastAPI()
        app.state.settings = Settings(media_root=tmp_path)
        request = Request(scope={"type": "http", "app": app})
        async with sessions() as session:
            owner = Actor(uuid4(), 0, uuid4(), Role.OWNER, uuid4(), frozenset(PermissionCode))
            private = await serve_receipt_media(media_id, request, owner, session)
            assert private.headers["cache-control"] == "private, no-store"
            for media_request in (
                serve_media(media_id, request, session),
                serve_receipt_media(media_id, request, other_staff, session),
            ):
                with pytest.raises(AppError) as forbidden_photo:
                    await media_request
                assert forbidden_photo.value.status_code == 404

    edit_key = str(uuid4())
    edit = ReceiptEditCommand(
        image_media_id=media_id,
        receipt_number="F-42",
        external_id=None,
        fiscal_data={"shift": 7},
        accrue_on_completion=is_draft,
        note="Добавлено после сверки",
    )
    async with sessions() as session:
        service = ReceiptService(
            ReceiptRepository(session),
            LoyaltyService(LoyaltyRepository(session, join_transaction=True)),
        )
        changed = await service.edit(actor, receipt_id, edit, idempotency_key=edit_key)
        replay = await service.edit(actor, receipt_id, edit, idempotency_key=edit_key)
        assert changed.receipt.current_revision == 2
        assert replay.receipt.current_revision == 2
        assert replay.idempotent_replay is True
        assert not replay.receipt.is_draft
        operation_id = replay.receipt.loyalty_operation_id
        assert [item.revision for item in replay.revisions] == [1, 2]

    if is_draft:
        async with sessions() as session:
            reviews = ReviewRepository(session)
            assert [
                item_id for item_id, _ in await reviews.receipts_for_review(customer_id, venue_id)
            ] == [receipt_id]
            assert await reviews.receipts_for_review(staff_user_id, venue_id) == []
            user = Actor(customer_id, 0, uuid4(), Role.CUSTOMER, None, frozenset())
            review = await ReviewService(reviews).create(
                user,
                ReviewCreateCommand(venue_id, 5, "Хорошее обслуживание", receipt_id=receipt_id),
            )
            assert review.review.receipt_id == receipt_id
            assert await reviews.receipts_for_review(customer_id, venue_id) == []
            await session.execute(delete(PublicReview).where(PublicReview.id == review.review.id))
            await session.commit()
    async with sessions() as session, session.begin():
        flags = list(
            await session.scalars(
                select(ReceiptRiskFlag).where(ReceiptRiskFlag.receipt_id == receipt_id)
            )
        )
        assert {flag.code for flag in flags} == (set() if with_accrual else {"high_amount"})
        if with_accrual:
            assert operation_id is not None
            operation = await session.get(LoyaltyOperation, operation_id)
            assert operation is not None
            assert operation.points_delta == 20
            state = await session.scalar(
                select(UserLoyaltyState).where(UserLoyaltyState.user_id == customer_id)
            )
            assert state is not None
            assert state.points_balance == 20
            for query in (username, "@" + username):
                result = await LoyaltyRepository(session).list_users(
                    query=query, user_status=UserStatus.ACTIVE, page=1, page_size=20
                )
                assert [user.id for user in result.items] == [customer_id]
        assert (
            await session.scalar(
                select(ReceiptRevision)
                .where(ReceiptRevision.receipt_id == receipt_id)
                .order_by(ReceiptRevision.revision)
            )
            is not None
        )
        await session.execute(
            delete(ReceiptRiskFlag).where(ReceiptRiskFlag.receipt_id == receipt_id)
        )
        await session.execute(
            delete(ReceiptRevision).where(ReceiptRevision.receipt_id == receipt_id)
        )
        await session.execute(delete(AuditEvent).where(AuditEvent.object_id == receipt_id))
        await session.execute(delete(Receipt).where(Receipt.id == receipt_id))
        if with_accrual:
            await session.execute(
                delete(NotificationOutbox).where(NotificationOutbox.user_id == customer_id)
            )
            await session.execute(
                delete(AuditEvent).where(AuditEvent.subject_user_id == customer_id)
            )
            await session.execute(delete(Visit).where(Visit.user_id == customer_id))
            await session.execute(
                delete(PointTransaction).where(PointTransaction.user_id == customer_id)
            )
            await session.execute(
                delete(PointLot).where(PointLot.source_operation_id == operation_id)
            )
            await session.execute(delete(LoyaltyWallet).where(LoyaltyWallet.user_id == customer_id))
            await session.execute(
                delete(LoyaltyOperation).where(LoyaltyOperation.user_id == customer_id)
            )
            await session.execute(
                delete(UserLoyaltyState).where(UserLoyaltyState.user_id == customer_id)
            )
            await session.execute(delete(UserCard).where(UserCard.user_id == customer_id))
            await session.execute(delete(Location).where(Location.id == location_id))
        await session.execute(delete(MediaFile).where(MediaFile.id == media_id))
        await session.execute(delete(StaffMember).where(StaffMember.id == staff_id))
        await session.execute(delete(Venue).where(Venue.id == venue_id))
        await session.execute(delete(User).where(User.id.in_({customer_id, staff_user_id})))
    await engine.dispose()
