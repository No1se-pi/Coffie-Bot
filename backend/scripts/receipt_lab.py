"""Count SQL statements on the synthetic database. Roll back all fixture rows."""

import asyncio
from time import perf_counter
from uuid import uuid4

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models.access import StaffMember
from app.models.content import Venue
from app.models.enums import PermissionCode, ReceiptSource, ReceiptStatus, Role
from app.models.receipts import Receipt
from app.repositories.receipts import ReceiptRepository
from app.security.rbac import Actor
from app.services.receipts import ReceiptService


async def run() -> None:
    engine = create_async_engine("postgresql+asyncpg://postgres@127.0.0.1:55421/qa")
    calls = 0

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def count(*args: object) -> None:
        nonlocal calls
        calls += 1

    async with AsyncSession(engine) as session:
        staff = (await session.scalars(select(StaffMember))).one()
        venue = (await session.scalars(select(Venue))).first()
        assert venue
        actor = Actor(
            staff.user_id,
            1,
            uuid4(),
            Role.ADMIN,
            staff.id,
            frozenset({PermissionCode.RECEIPTS_READ}),
        )
        for _ in range(26):
            session.add(
                Receipt(
                    user_id=actor.user_id,
                    venue_id=venue.id,
                    amount_minor=1000,
                    is_draft=True,
                    source=ReceiptSource.MANUAL,
                    status=ReceiptStatus.ACTIVE,
                    idempotency_key=str(uuid4()),
                    request_hash="a" * 64,
                    created_by_staff_id=staff.id,
                )
            )
        await session.flush()
        service = ReceiptService(ReceiptRepository(session))
        for _ in range(3):
            calls = 0
            start = perf_counter()
            page = await service.list(actor, limit=26)
            assert len(page) == 26
            print(calls, round((perf_counter() - start) * 1000, 2))
        await session.rollback()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
