"""Disposable lab only. No worker, HTTP transport or external sends."""

import asyncio
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import AppEnvironment, Settings
from app.core.errors import AppError
from app.models.access import StaffMember
from app.models.content import Location
from app.models.customers import CustomerMerge
from app.models.enums import PermissionCode, Role
from app.models.loyalty import LoyaltySettings, PointTransaction
from app.models.loyalty_v2 import LoyaltyWallet, PointLot
from app.repositories.customer_merges import CustomerMergeRepository
from app.repositories.customers import CustomerRepository
from app.repositories.identity import IdentityRepository
from app.repositories.loyalty import LoyaltyRepository
from app.security.rbac import Actor
from app.security.telegram import TelegramUserData
from app.services.customer_merges import CustomerMergeService
from app.services.customers import CustomerService, VerifiedPhoneLinkCoordinator
from app.services.identity import IdentityService
from app.services.identity import RegistrationResult as Registration
from app.services.loyalty import LoyaltyService

URL = "postgresql+asyncpg://postgres@127.0.0.1:55421/merge_lab"


async def run() -> None:
    engine = create_async_engine(URL)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions.begin() as s:
        staff = (await s.scalars(select(StaffMember).where(StaffMember.role == Role.ADMIN))).one()
        point = (await s.scalars(select(Location).where(Location.is_active.is_(True)))).first()
        assert point
        actor = Actor(
            staff.user_id, 1000000000001, uuid4(), Role.ADMIN, staff.id, frozenset(PermissionCode)
        )
        settings = (await s.scalars(select(LoyaltySettings))).one()
        settings.welcome_bonus_points = 150
    for scenario in ("parallel", "earn", "spend", "claim", "reopen"):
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
        assert source.points_balance == 150
        async with sessions() as session:
            bot = IdentityService(
                settings=Settings(app_env=AppEnvironment.DEVELOPMENT),
                repository=IdentityRepository(session),
            )
            registered = await bot.register_telegram_user(TelegramUserData(id=tg, first_name="Lab"))
            assert registered.created
            assert not (
                await bot.register_telegram_user(TelegramUserData(id=tg, first_name="Lab"))
            ).created
        primary = await login(tg)
        assert not primary.created
        again = await login(tg)
        assert not again.created
        assert again.card.loyalty_state.points_balance == 150

        async def link(identity: int, number: str = number) -> str:
            async with sessions() as session:
                service = VerifiedPhoneLinkCoordinator(
                    CustomerService(CustomerRepository(session)),
                    CustomerMergeService(CustomerMergeRepository(session)),
                )
                try:
                    return (
                        await service.link(
                            telegram_id=identity, contact_user_id=identity, phone="+7" + number
                        )
                    ).status
                except AppError as exc:
                    return str(exc.code)

        async def write(spend: bool, uid: UUID = source.user_id) -> int:
            async with sessions() as session:
                loyalty = LoyaltyService(LoyaltyRepository(session))
                try:
                    if spend:
                        op = await loyalty.confirm_redemption(
                            actor,
                            user_id=uid,
                            purchase_amount_minor=50000,
                            requested_points=50,
                            location_id=point.id,
                            idempotency_key=str(uuid4()),
                        )
                    else:
                        op = await loyalty.confirm_accrual(
                            actor,
                            user_id=uid,
                            purchase_amount_minor=50000,
                            location_id=point.id,
                            idempotency_key=str(uuid4()),
                        )
                    assert op.points_delta == (-50 if spend else 50)
                    return op.points_delta
                except AppError as exc:
                    if exc.status_code not in (404, 409):
                        raise
                    return 0

        outcomes: tuple[str, ...]
        delta = 0
        if scenario == "reopen":
            # Callback delivered after the Mini App closes; no frontend polling.
            outcomes = (await link(tg), await link(tg))
            assert outcomes[0] == "merged"
            async with sessions() as session:
                old = await IdentityRepository(session).get_card_view(primary.identity.user.id)
                assert old is not None
                assert old.loyalty_state.points_balance == 300
        elif scenario == "claim":
            await login(tg + 1)
            outcomes = await asyncio.gather(link(tg), link(tg + 1))
        elif scenario == "parallel":
            outcomes = await asyncio.gather(link(tg), link(tg))
        else:
            outcome, delta = await asyncio.gather(link(tg), write(scenario == "spend"))
            outcomes = (outcome,)
        async with sessions() as session:
            merge = (
                await session.scalars(
                    select(CustomerMerge).where(CustomerMerge.source_user_id == source.user_id)
                )
            ).one()
            ids = [source.user_id, merge.canonical_user_id]
            balances = (
                await session.scalars(
                    select(LoyaltyWallet.balance_points).where(LoyaltyWallet.user_id.in_(ids))
                )
            ).all()
            assert sorted(balances) == [0, 300 + delta]
            journal = (
                await session.execute(
                    select(func.sum(PointTransaction.delta), func.count()).where(
                        PointTransaction.user_id.in_(ids)
                    )
                )
            ).one()
            assert journal[0] == 300 + delta
            assert journal[1] == 4 + int(delta != 0)
            lots = await session.scalar(
                select(func.sum(PointLot.remaining_points))
                .join(LoyaltyWallet)
                .where(LoyaltyWallet.user_id.in_(ids))
            )
            assert lots == journal[0]
            print(scenario, outcomes, sorted(balances), lots, journal[1])
        fresh = await login(tg if primary.identity.user.id == ids[1] else tg + 1)
        assert fresh.card.loyalty_state.points_balance == 300 + delta
        assert fresh.card.phone_linked
        if scenario == "claim":
            loser = await login(tg + 1 if primary.identity.user.id == ids[1] else tg)
            assert not loser.card.phone_linked
            assert loser.card.loyalty_state.points_balance == 150
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
