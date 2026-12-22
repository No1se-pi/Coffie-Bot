"""Disposable lab only. No worker, HTTP transport or external sends."""

import asyncio
from dataclasses import replace
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import AppEnvironment, Settings
from app.models.access import StaffMember
from app.models.content import Location
from app.models.enums import PermissionCode, Role, WalletMode
from app.models.loyalty import LoyaltySettings, PointTransaction
from app.models.loyalty_v2 import LoyaltyWallet, PointLot
from app.repositories.customer_merges import CustomerMergeRepository
from app.repositories.customers import CustomerRepository
from app.repositories.identity import IdentityRepository
from app.repositories.loyalty import LoyaltyRepository
from app.repositories.operation_results import ResultRepository
from app.security.rbac import Actor
from app.services.customer_merges import CustomerMergeService
from app.services.customers import CustomerService, VerifiedPhoneLinkCoordinator
from app.services.identity import IdentityService
from app.services.identity import RegistrationResult as Registration
from app.services.loyalty import LoyaltyService
from app.services.operation_results import operation_result

URL = "postgresql+asyncpg://postgres@127.0.0.1:55421/verify22_"


async def run(mode: WalletMode) -> None:
    engine = create_async_engine(URL + mode.value)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions.begin() as s:
        staff = (await s.scalars(select(StaffMember).where(StaffMember.role == Role.ADMIN))).one()
        point = (await s.scalars(select(Location).where(Location.is_active.is_(True)))).first()
        assert point
        actor = Actor(
            staff.user_id, 1000000000001, uuid4(), Role.ADMIN, staff.id, frozenset(PermissionCode)
        )
        settings = (await s.scalars(select(LoyaltySettings))).one()
        assert settings.wallet_mode == mode
        assert settings.welcome_bonus_points == 0
    try:
        number = "926" + str(1000000 + uuid4().int % 9000000)
        tg = 7400000000000 + uuid4().int % 100000000

        async def login(identity: int) -> Registration:
            async with sessions() as session:
                config = Settings(
                    app_env=AppEnvironment.DEVELOPMENT,
                    dev_auth_enabled=True,
                    dev_auth_telegram_id=identity,
                )
                return (
                    await IdentityService(
                        settings=config, repository=IdentityRepository(session)
                    ).authenticate("")
                ).registration

        async with sessions() as session:
            source = await CustomerService(CustomerRepository(session)).create_phone_customer(
                actor,
                phone="8" + number,
                display_name="Lab",
                venue_id=point.venue_id,
                idempotency_key=str(uuid4()),
            )
        assert source.points_balance == 0

        async def change(spend: bool) -> None:
            user = primary.identity.user.id if spend else source.user_id
            key = uuid4()
            ids = set()
            for _ in range(2):
                async with sessions() as session:
                    service = LoyaltyService(LoyaltyRepository(session))
                    if spend:
                        op = await service.confirm_redemption(
                            actor,
                            user_id=user,
                            purchase_amount_minor=50000,
                            requested_points=100,
                            location_id=point.id,
                            idempotency_key=str(key),
                        )
                    else:
                        op = await service.confirm_accrual(
                            actor,
                            user_id=user,
                            purchase_amount_minor=500000,
                            location_id=point.id,
                            idempotency_key=str(key),
                        )
                    assert op.points_delta == (-100 if spend else 500)
                    ids.add(op.operation_id)
            assert len(ids) == 1
            async with sessions() as session:
                repo = ResultRepository(session)
                kind = "points_redemption" if spend else "purchase_accrual"
                assert await operation_result(repo, actor, kind, key) == (ids.pop(), "committed")
                assert not await operation_result(
                    repo, replace(actor, staff_member_id=uuid4()), kind, key
                )
                assert not await operation_result(
                    repo, replace(actor, permissions=frozenset()), kind, key
                )

        await change(False)
        primary = await login(tg)
        assert primary.card.loyalty_state.points_balance == 0
        async with sessions() as session:
            service = VerifiedPhoneLinkCoordinator(
                CustomerService(CustomerRepository(session)),
                CustomerMergeService(CustomerMergeRepository(session)),
            )
            assert (
                await service.link(telegram_id=tg, contact_user_id=tg, phone="+7" + number)
            ).status == "merged"
        fresh = await login(tg)
        assert fresh.card.phone_linked
        assert fresh.card.loyalty_state.points_balance == 500
        await change(True)
        final = await login(tg)
        assert final.card.loyalty_state.points_balance == 400
        async with sessions() as session:
            uid = final.identity.user.id
            ids = [source.user_id, uid]
            history = await IdentityRepository(session).list_history(
                user_id=uid, operation_type=None, page=1, page_size=100
            )
            assert sorted(o.points_delta for o in history.items) == [-500, -100, 500, 500]
            journal = (
                await session.execute(
                    select(func.sum(PointTransaction.delta), func.count()).where(
                        PointTransaction.user_id.in_(ids)
                    )
                )
            ).one()
            assert tuple(journal) == (400, 4)
            assert (
                await session.scalar(
                    select(func.sum(PointLot.remaining_points))
                    .join(LoyaltyWallet)
                    .where(LoyaltyWallet.user_id == uid)
                )
                == 400
            )
            assert (
                await session.scalar(
                    select(func.sum(LoyaltyWallet.balance_points)).where(
                        LoyaltyWallet.user_id == source.user_id
                    )
                )
                == 0
            )
            print(
                mode,
                "0 -> 500 -> merge -> 500 -> 400, lineage",
                history.total,
                "journal",
                tuple(journal),
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    for mode in WalletMode:
        asyncio.run(run(mode))
