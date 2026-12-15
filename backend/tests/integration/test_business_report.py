"""Rollback-only facts: never use the production DSN for integration tests."""

import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.errors import AppError
from app.models.access import Session, StaffMember, User
from app.models.content import Location, Venue
from app.models.enums import (
    FulfillmentMode,
    LoyaltyOperationType,
    OperationStatus,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PermissionCode,
    Role,
    UserStatus,
)
from app.models.loyalty import LoyaltyOperation, Visit
from app.models.orders import CustomerOrder, OrderLine, OrderSuborder
from app.repositories.business import BusinessRepository
from app.repositories.observability import ObservationRepository
from app.security.rbac import Actor
from app.services.analytics import Observations, business_report


@pytest.mark.asyncio
async def test_business_facts_and_scope() -> None:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql+asyncpg://"):
        pytest.skip("PostgreSQL required")
    engine = create_async_engine(url)
    now = datetime(2034, 5, 4, 12, tzinfo=UTC)
    a, b, c, staff, venue, loc = [uuid4() for _ in range(6)]
    actor = Actor(
        user_id=c,
        telegram_id=2,
        role=Role.OWNER,
        session_id=uuid4(),
        staff_member_id=staff,
        permissions=frozenset({PermissionCode.ADMIN_EVENTS_READ}),
    )
    try:
        async with async_sessionmaker(engine)() as db:
            db.add_all([User(id=i, first_name="QA", created_at=now) for i in [a, b, c]])
            db.add(Venue(id=venue, name="Test", slug=venue.hex))
            await db.flush()
            db.add(StaffMember(id=staff, user_id=c, role=Role.OWNER))
            db.add(
                Location(
                    id=loc,
                    venue_id=venue,
                    name="Test",
                    slug=loc.hex,
                    address="QA",
                    timezone="UTC",
                    opening_hours={},
                    sort_order=0,
                )
            )
            db.add(
                Session(
                    user_id=c,
                    token_hash=uuid4().hex * 2,
                    created_at=now,
                    expires_at=now + timedelta(days=1),
                )
            )
            await db.flush()
            ops = []
            for user, kind, amount, points in [
                (a, "purchase_accrual", 10000, 10),
                (a, "purchase_accrual", 20000, 22),
                (b, "points_redemption", 30000, -20),
                (a, "purchase_accrual", 9000, 9),
                (b, "purchase_accrual", 100, 1),
                (c, "welcome_bonus", None, 15),
                (c, "bulk_bonus", None, 200),
                (c, "admin_adjustment", None, -6),
                (c, "operation_reversal", None, 7),
                (a, "purchase_accrual", 5000, 5),
            ]:
                ops.append(
                    LoyaltyOperation(
                        id=uuid4(),
                        user_id=user,
                        location_id=loc,
                        actor_staff_id=staff,
                        operation_type=LoyaltyOperationType(kind),
                        status=OperationStatus.COMMITTED,
                        points_delta=points,
                        purchase_amount_minor=amount,
                        occurred_at=now,
                        request_hash=uuid4().hex * 2,
                        idempotency_key=str(uuid4()),
                    )
                )
            ops[1].reward_bonus_points = 2
            ops[3].status = OperationStatus.REVERSED
            ops[4].status = OperationStatus.PENDING
            ops[9].occurred_at = now - timedelta(days=1)
            db.add_all(ops)
            await db.flush()
            db.add(
                Visit(
                    user_id=a,
                    location_id=loc,
                    operation_id=ops[0].id,
                    staff_member_id=staff,
                    business_date=now.date(),
                    visited_at=now,
                    streak_after=1,
                )
            )
            await db.flush()
            repo = BusinessRepository(db)
            result = await business_report(
                actor,
                repo,
                start=now.date(),
                end=now.date(),
                now=now,
                detail="buyers",
                staff=staff,
                venue=venue,
            )
            totals = result["totals"]
            assert isinstance(totals, list)
            current = {x["metric"]: x for x in totals if not x["period"]}
            assert {k: v["n"] for k, v in current.items()} == {
                "buyers": 2,
                "sales": 3,
                "new": 1,
                "returning": 1,
                "repeat": 1,
                "active": 1,
                "registered": 3,
                "visits": 1,
                "earned": 2,
                "gifts": 2,
                "spent": 1,
                "restored": 1,
                "adjusted": 1,
                "bulk": 1,
            }
            assert current["sales"]["amount"] == 60000
            assert current["sales"]["average"] == 20000
            assert {
                k: current[k]["amount"]
                for k in ["earned", "gifts", "spent", "restored", "adjusted", "bulk"]
            } == {
                "earned": 30,
                "gifts": 17,
                "spent": 20,
                "restored": 7,
                "adjusted": -6,
                "bulk": 200,
            }
            assert any(
                x["metric"] == "sales" and x["period"] == 1 and x["amount"] == 5000 for x in totals
            )
            rows = result["rows"]
            assert isinstance(rows, list)
            assert sorted(x["purchases"] for x in rows) == [1, 2]
            chart = result["chart"]
            assert isinstance(chart, list)
            assert [(x["sales"], x["visits"]) for x in chart] == [(3, 1), (3, 1)]
            for venue_filter, employee in [(venue, uuid4()), (uuid4(), staff)]:
                empty = await business_report(
                    actor, repo, days=1, now=now, staff=employee, venue=venue_filter, detail="sales"
                )
                assert empty["rows"] is None
            filtered = await business_report(
                actor, repo, days=1, now=now, kind="points_redemption", detail="sales"
            )
            selected = filtered["rows"]
            assert isinstance(selected, list)
            assert [x["amount"] for x in selected] == [30000]
            for role in (Role.COURIER, Role.STAFF, Role.CUSTOMER):
                restricted = replace(actor, role=role)
                with pytest.raises(AppError):
                    await business_report(restricted, repo, now=now)
                with pytest.raises(AppError):
                    Observations(ObservationRepository(db), restricted)
            monitor = Observations(
                ObservationRepository(db), replace(actor, permissions=frozenset(PermissionCode))
            )
            assert (await monitor.attention(venue))["approvals"] == 1
            assert (await monitor.attention(uuid4()))["approvals"] == 0
            assert (await monitor.trace(ops[0].id))[0]["id"] == ops[0].id
            assert "QA" not in str(rows)
            for metric, summary in current.items():
                listing = await business_report(
                    actor, repo, days=1, now=now, venue=venue, staff=staff, detail=metric
                )
                entries = listing["rows"]
                assert isinstance(entries, list)
                assert len(entries) == summary["n"]
                assert sum(x["amount"] for x in entries) == summary["amount"]
            merged = await db.get(User, b)
            assert merged is not None
            merged.status = UserStatus.MERGED
            merged.merged_into_user_id = a
            merged.merged_at = now
            await db.flush()
            single = (await business_report(actor, repo, days=1, now=now, detail="buyers"))["rows"]
            assert isinstance(single, list)
            assert [x["purchases"] for x in single] == [3]
            for i in range(27):
                oid, sid = uuid4(), uuid4()
                state = OrderStatus.CANCELLED if i == 0 else OrderStatus.DELIVERED
                db.add(
                    CustomerOrder(
                        id=oid,
                        user_id=a,
                        created_at=now,
                        fulfillment_mode=FulfillmentMode.PICKUP,
                        status=state,
                        idempotency_key=str(oid),
                        request_hash="a" * 64,
                        contact_phone="+79990000000",
                        subtotal_minor=200,
                        promotion_discount_minor=0,
                        points_discount_minor=0,
                        delivery_fee_minor=0,
                        total_minor=200,
                        payment_method=PaymentMethod.CASH,
                        payment_status=PaymentStatus.UNPAID,
                    )
                )
                await db.flush()
                db.add(
                    OrderSuborder(
                        id=sid,
                        order_id=oid,
                        venue_id=venue,
                        status=state,
                        subtotal_minor=200,
                        promotion_discount_minor=0,
                        total_minor=200,
                    )
                )
                await db.flush()
                db.add(
                    OrderLine(
                        suborder_id=sid,
                        client_line_id=uuid4(),
                        item_name="Historical",
                        quantity=2,
                        unit_base_price_minor=100,
                        unit_modifiers_price_minor=0,
                        subtotal_minor=200,
                        promotion_discount_minor=0,
                        total_minor=200,
                    )
                )
            await db.flush()
            seen: set[str] = set()
            for page, size in [(1, 25), (2, 1)]:
                report = await business_report(
                    actor,
                    repo,
                    days=1,
                    now=now,
                    kind="order",
                    venue=venue,
                    detail="sales",
                    page=page,
                )
                assert report["products"] == [
                    {"name": "Historical", "quantity": 52, "amount": 5200}
                ]
                items = report["rows"]
                assert isinstance(items, list)
                assert len(items) == size
                seen.update(x["id"] for x in items)
            assert len(seen) == 26
            with pytest.raises(AppError):
                await business_report(actor, repo, start=now.date() + timedelta(days=1), now=now)
    finally:
        await engine.dispose()
