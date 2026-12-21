"""PostgreSQL coverage for Phase 7 moderation, passes, and bulk bonus."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.errors import AppError
from app.models.access import StaffMember, User
from app.models.audit import AuditEvent
from app.models.cards import UserCard
from app.models.content import MenuCategory, MenuItem, Promotion, Venue
from app.models.delivery import NotificationOutbox
from app.models.engagement import (
    BulkBonusBatch,
    BulkBonusItem,
    CustomerPass,
    PassPurchase,
    PassTemplate,
    PassTemplateCategory,
    PassTemplateItem,
    PassTemplateVenue,
    PassUsage,
    PublicReview,
    ReviewShift,
)
from app.models.enums import (
    CardStatus,
    LoyaltyOperationType,
    PaymentMethod,
    PermissionCode,
    PromotionStatus,
    ReviewStatus,
    Role,
    UserStatus,
)
from app.models.loyalty import LoyaltyOperation, PointTransaction, UserLoyaltyState
from app.models.loyalty_v2 import LoyaltyWallet, PointLot
from app.repositories.admin import AdminRepository
from app.repositories.bulk_bonus import BulkBonusRepository
from app.repositories.delivery import NotificationJob
from app.repositories.public import PublicRepository
from app.repositories.reviews import ReviewRepository
from app.repositories.subscriptions import SubscriptionRepository
from app.security.rbac import Actor
from app.services.admin import AdminService
from app.services.bulk_bonus import BulkBonusCommand, BulkBonusOutcome, BulkBonusService
from app.services.notifications import render_notification
from app.services.reviews import ReviewCreateCommand, ReviewService
from app.services.subscriptions import SubscriptionService, TemplateCreateCommand


def _database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value or not value.startswith("postgresql+asyncpg://"):
        pytest.skip("An async PostgreSQL DATABASE_URL is required")
    return value


def _actor(user_id: UUID, staff_id: UUID, role: Role) -> Actor:
    return Actor(
        user_id=user_id,
        telegram_id=1,
        session_id=uuid4(),
        role=role,
        staff_member_id=staff_id,
        permissions=frozenset(PermissionCode),
    )


@pytest.mark.asyncio
async def test_news_publication_scope_priority_and_expiry() -> None:
    engine = create_async_engine(_database_url())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner_id, staff_id, first_venue, second_venue = (uuid4() for _ in range(4))
    now = datetime.now(UTC)
    async with sessions() as session, session.begin():
        session.add(User(id=owner_id, first_name="Editor", status=UserStatus.ACTIVE))
        session.add_all(
            Venue(id=venue_id, slug=venue_id.hex, name=name, is_active=True)
            for venue_id, name in ((first_venue, "First"), (second_venue, "Second"))
        )
        await session.flush()
        session.add(StaffMember(id=staff_id, user_id=owner_id, role=Role.OWNER))
        session.add_all(
            [
                Promotion(
                    venue_id=second_venue,
                    title="Local",
                    body="Local content",
                    created_by_staff_id=staff_id,
                    status=PromotionStatus.PUBLISHED,
                ),
                Promotion(
                    venue_id=first_venue,
                    title="Expired",
                    body="Expired content",
                    created_by_staff_id=staff_id,
                    status=PromotionStatus.PUBLISHED,
                    organization_wide=True,
                    ends_at=now - timedelta(minutes=1),
                ),
            ]
        )
    try:
        async with sessions() as session:
            actor = _actor(owner_id, staff_id, Role.OWNER)
            service = AdminService(repository=AdminRepository(session))
            key = uuid4()

            async def submit(title: str = "News") -> Promotion:
                async with sessions() as writer:
                    return await AdminService(repository=AdminRepository(writer)).create_promotion(
                        idempotency_key=key,
                        actor=actor,
                        venue_id=first_venue,
                        title=title,
                        body="Information",
                        image_media_id=None,
                        button_label="Открыть",
                        button_url="https://example.com/news",
                        starts_at=None,
                        ends_at=now + timedelta(minutes=10),
                        material_type="news",
                        organization_wide=True,
                        pinned=True,
                    )

            news, retry = await asyncio.gather(submit(), submit())
            assert news.id == retry.id
            assert retry.button_url == "https://example.com/news"
            with pytest.raises(AppError) as conflict:
                await submit("Different")
            assert conflict.value.code == "idempotency_conflict"
            assert news.status is PromotionStatus.DRAFT
            assert not news.pricing_enabled
            await service.publish_promotion(actor=actor, promotion_id=news.id, now=now)
            public = PublicRepository(session)
            items = await public.list_promotions(active=True, venue_id=second_venue, now=now)
            assert [item.title for item in items] == ["News", "Local"]
            visible_later = await public.list_promotions(
                active=True, venue_id=second_venue, now=now + timedelta(minutes=11)
            )
            assert [item.title for item in visible_later] == ["Local"]
    finally:
        async with sessions() as session, session.begin():
            await session.execute(delete(AuditEvent).where(AuditEvent.actor_user_id == owner_id))
            await session.execute(
                delete(Promotion).where(Promotion.created_by_staff_id == staff_id)
            )
            await session.execute(delete(StaffMember).where(StaffMember.id == staff_id))
            await session.execute(delete(User).where(User.id == owner_id))
            await session.execute(delete(Venue).where(Venue.id.in_([first_venue, second_venue])))
        await engine.dispose()


@pytest.mark.asyncio
async def test_reviews_pass_usage_race_and_bulk_bonus_are_auditable() -> None:
    engine = create_async_engine(_database_url())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    customer_id, admin_user_id, admin_id, venue_id, category_id, item_id = (
        uuid4() for _ in range(6)
    )
    card_id, state_id = uuid4(), uuid4()
    async with sessions() as session, session.begin():
        session.add_all(
            [
                User(
                    id=customer_id,
                    telegram_id=None,
                    first_name="Phase seven customer",
                    status=UserStatus.ACTIVE,
                ),
                User(
                    id=admin_user_id,
                    telegram_id=None,
                    first_name="Phase seven admin",
                    status=UserStatus.ACTIVE,
                ),
                Venue(
                    id=venue_id,
                    slug=f"phase-seven-{venue_id.hex}",
                    name="Phase seven venue",
                    is_active=True,
                    sort_order=0,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                StaffMember(
                    id=admin_id,
                    user_id=admin_user_id,
                    role=Role.ADMIN,
                    is_active=True,
                ),
                UserCard(
                    id=card_id,
                    user_id=customer_id,
                    qr_token=f"phase-seven-{card_id.hex}",
                    short_code=card_id.hex[:12],
                    status=CardStatus.ACTIVE,
                ),
                UserLoyaltyState(
                    id=state_id,
                    user_id=customer_id,
                    points_balance=0,
                    visit_streak=0,
                    allowed_misses_used=0,
                    stamp_count=0,
                    version=1,
                ),
                MenuCategory(
                    id=category_id,
                    venue_id=venue_id,
                    name="Pass category",
                    is_visible=True,
                    sort_order=0,
                ),
            ]
        )
        await session.flush()
        session.add(
            MenuItem(
                id=item_id,
                venue_id=venue_id,
                category_id=category_id,
                name="Pass coffee",
                price_minor=20_000,
                labels=[],
                is_available=True,
                is_visible=True,
                sort_order=0,
            )
        )

    customer = _actor(customer_id, admin_id, Role.CUSTOMER)
    admin = _actor(admin_user_id, admin_id, Role.ADMIN)
    employee_without_optional_overrides = Actor(
        user_id=admin_user_id,
        telegram_id=1,
        session_id=uuid4(),
        role=Role.STAFF,
        staff_member_id=admin_id,
        permissions=frozenset(),
    )

    async with sessions() as session:
        reviews = ReviewService(ReviewRepository(session))
        now = datetime.now(UTC)
        shift_id = uuid4()
        await reviews.save_shift(
            admin,
            shift_id,
            venue_id,
            now - timedelta(hours=1),
            now + timedelta(hours=1),
            {admin_id},
        )
        assert [card["id"] for card in await reviews.on_shift(customer, venue_id, None)] == [
            str(admin_id)
        ]
        created = await reviews.create(
            customer,
            ReviewCreateCommand(
                venue_id=venue_id, rating=5, text="Очень хороший кофе", staff_ids=(admin_id,)
            ),
        )
        assert created.review.reviewed_staff[0]["id"] == str(admin_id)
        assert await reviews.list_public(venue_id=venue_id, limit=10) == []
        moderated = await reviews.moderate(
            admin,
            created.review.id,
            target_status=ReviewStatus.APPROVED,
            note="Проверено",
        )
        assert moderated.review.status is ReviewStatus.APPROVED
        assert len(await reviews.list_public(venue_id=venue_id, limit=10)) == 1
        review_id = created.review.id

    async with sessions() as session:
        subscriptions = SubscriptionService(SubscriptionRepository(session))
        template = await subscriptions.create_template(
            admin,
            TemplateCreateCommand(
                name="Один кофе",
                description="Тест конкурентного использования",
                total_uses=1,
                validity_days=30,
                price_minor=15_000,
                purchase_enabled=True,
                image_media_id=None,
                venue_ids=frozenset({venue_id}),
                category_ids=frozenset({category_id}),
                item_ids=frozenset(),
            ),
        )
        issued = await subscriptions.issue(
            admin,
            user_id=customer_id,
            template_id=template.template.id,
            idempotency_key=str(uuid4()),
        )
        assert issued.value.qr_payload.startswith("coffee-pass:v1:")
        pass_id, template_id = issued.value.id, template.template.id
        purchase = await subscriptions.purchase(
            customer,
            template_id=template_id,
            payment_method=PaymentMethod.CARD_ON_RECEIPT,
            idempotency_key=str(uuid4()),
        )
        confirmed_purchase = await subscriptions.confirm_purchase(
            employee_without_optional_overrides, purchase.id
        )
        assert confirmed_purchase.status == "paid"
        assert confirmed_purchase.customer_pass_id is not None
        customer_passes = await subscriptions.list_customer(admin, customer_id)
        confirmed_pass = next(
            value.customer_pass
            for value in customer_passes
            if value.customer_pass.id == confirmed_purchase.customer_pass_id
        )
        purchased_pass = await subscriptions.lookup_qr(
            employee_without_optional_overrides,
            confirmed_pass.qr_payload,
        )
        assert purchased_pass.user.id == customer_id
        assert purchased_pass.customer_short_code == card_id.hex[:12]
        purchase_id = purchase.id
        purchased_pass_id = confirmed_purchase.customer_pass_id

    async def redeem_once() -> str:
        async with sessions() as session:
            try:
                await SubscriptionService(SubscriptionRepository(session)).use(
                    admin,
                    pass_id=pass_id,
                    venue_id=venue_id,
                    item_id=item_id,
                    idempotency_key=str(uuid4()),
                )
                return "used"
            except AppError as exc:
                return str(exc.code)

    outcomes = await asyncio.gather(redeem_once(), redeem_once())
    assert outcomes.count("used") == 1
    assert len([value for value in outcomes if value != "used"]) == 1

    async with sessions() as session:
        notifications = list(
            (
                await session.scalars(
                    select(NotificationOutbox).where(
                        NotificationOutbox.user_id == customer_id,
                        NotificationOutbox.event_type == "subscription.used",
                    )
                )
            ).all()
        )
        assert len(notifications) == 1
        assert notifications[0].payload == {
            "subscription_name": "Один кофе",
            "item_name": "Pass coffee",
            "remaining_uses": 0,
        }

    bulk_key = str(uuid4())
    command = BulkBonusCommand(
        customer_ids=frozenset({customer_id}),
        points_per_user=25,
        reason="Компенсация за тест",
        venue_id=venue_id,
        guest_message="С праздником! <b>Текст без разметки</b>",
    )
    async with sessions() as session:
        bonuses = BulkBonusService(BulkBonusRepository(session))
        preview = await bonuses.preview(admin, command)
        assert preview.preview_hash != (await bonuses.preview(admin, command)).preview_hash

        async def submit(key: str) -> BulkBonusOutcome:
            async with sessions() as independent:
                return await BulkBonusService(BulkBonusRepository(independent)).confirm(
                    admin, command, preview_hash=preview.preview_hash, idempotency_key=key
                )

        first, second = await asyncio.gather(submit(bulk_key), submit(str(uuid4())))
        assert first.batch.id == second.batch.id
        assert first.replay != second.replay
        replay = await bonuses.confirm(
            admin,
            command,
            preview_hash=preview.preview_hash,
            idempotency_key=bulk_key,
        )
        assert first.batch.id == replay.batch.id
        assert replay.replay is True
        assert first.batch.guest_message == command.guest_message
        batch_id = first.batch.id
        operation_id = first.items[0].operation_id

    async with sessions() as session, session.begin():
        state = await session.get(UserLoyaltyState, state_id)
        assert state is not None
        assert state.points_balance == 25
        assert (
            len(
                (
                    await session.scalars(
                        select(AuditEvent).where(AuditEvent.object_id == batch_id)
                    )
                ).all()
            )
            == 1
        )
        operation = await session.get(LoyaltyOperation, operation_id)
        assert operation is not None
        assert operation.operation_type is LoyaltyOperationType.BULK_BONUS
        assert operation.points_delta == 25
        jobs = (
            await session.scalars(
                select(NotificationOutbox).where(
                    NotificationOutbox.user_id == customer_id,
                    NotificationOutbox.event_type == "points.bulk_bonus",
                )
            )
        ).all()
        assert len(jobs) == 1
        job = jobs[0]
        rendered = render_notification(
            NotificationJob(
                id=job.id,
                telegram_id=None,
                event_type=job.event_type,
                payload=job.payload,
                attempts=1,
                lease_until=job.created_at,
            ),
            webapp_url=None,
        )
        assert rendered.text.startswith(preview.notification_text)
        assert command.reason not in rendered.text
        assert command.guest_message is not None
        assert command.guest_message in rendered.text

        # Delete only synthetic rows in reverse dependency order.
        await session.execute(
            delete(NotificationOutbox).where(NotificationOutbox.user_id == customer_id)
        )
        await session.execute(
            delete(AuditEvent).where(
                (AuditEvent.actor_user_id == admin_user_id)
                | (
                    AuditEvent.object_id.in_(
                        {review_id, pass_id, template_id, batch_id, purchase_id}
                    )
                )
            )
        )
        await session.execute(delete(PassUsage).where(PassUsage.pass_id == pass_id))
        await session.execute(delete(PassPurchase).where(PassPurchase.id == purchase_id))
        await session.execute(delete(CustomerPass).where(CustomerPass.id == purchased_pass_id))
        await session.execute(delete(CustomerPass).where(CustomerPass.id == pass_id))
        await session.execute(
            delete(PassTemplateVenue).where(PassTemplateVenue.template_id == template_id)
        )
        await session.execute(
            delete(PassTemplateCategory).where(PassTemplateCategory.template_id == template_id)
        )
        await session.execute(
            delete(PassTemplateItem).where(PassTemplateItem.template_id == template_id)
        )
        await session.execute(delete(PassTemplate).where(PassTemplate.id == template_id))
        await session.execute(delete(PublicReview).where(PublicReview.id == review_id))
        await session.execute(delete(ReviewShift).where(ReviewShift.id == shift_id))
        await session.execute(delete(BulkBonusItem).where(BulkBonusItem.batch_id == batch_id))
        await session.execute(delete(BulkBonusBatch).where(BulkBonusBatch.id == batch_id))
        await session.execute(
            delete(PointTransaction).where(PointTransaction.operation_id == operation_id)
        )
        await session.execute(delete(PointLot).where(PointLot.source_operation_id == operation_id))
        await session.execute(delete(LoyaltyOperation).where(LoyaltyOperation.id == operation_id))
        await session.execute(delete(LoyaltyWallet).where(LoyaltyWallet.user_id == customer_id))
        await session.execute(delete(MenuItem).where(MenuItem.id == item_id))
        await session.execute(delete(MenuCategory).where(MenuCategory.id == category_id))
        await session.execute(delete(UserCard).where(UserCard.id == card_id))
        await session.execute(delete(UserLoyaltyState).where(UserLoyaltyState.id == state_id))
        await session.execute(delete(StaffMember).where(StaffMember.id == admin_id))
        await session.execute(delete(Venue).where(Venue.id == venue_id))
        await session.execute(delete(User).where(User.id.in_({customer_id, admin_user_id})))
    await engine.dispose()
