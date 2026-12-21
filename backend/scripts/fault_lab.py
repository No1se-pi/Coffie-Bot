"""Only the disposable fault_lab fixture. Real child process exits, no network sends."""

import asyncio
import math
import os
import sys
from datetime import UTC, datetime, timedelta
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import QueuePool

from app.models.enums import PermissionCode, Role
from app.repositories.delivery import DeliveryRepository, NotificationJob
from app.repositories.loyalty import LoyaltyRepository
from app.security.rbac import Actor
from app.services.loyalty import LoyaltyService

URL = "postgresql+asyncpg://postgres@127.0.0.1:55421/fault_lab"


async def run(mode: str = "parent", key: str = "") -> None:
    engine = create_async_engine(URL, pool_size=10, max_overflow=5, pool_timeout=20)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.connect() as c:
        sid, uid = (
            await c.execute(text("select id,user_id from staff_members where role='admin'"))
        ).one()
        point = await c.scalar(text("select id from locations where is_active order by id limit 1"))
        guest = await c.scalar(
            text("select canonical_user_id from customer_merges order by id limit 1")
        )
        assert guest
        assert point
        assert await c.scalar(text("select current_database()")) == "fault_lab"
    actor = Actor(uid, 1000000000001, uuid4(), Role.ADMIN, sid, frozenset(PermissionCode))

    async def write(k: str) -> UUID:
        async with sessions() as s:
            if mode == "before":
                # Flush and exit with an open connection, before COMMIT reaches PostgreSQL.
                @event.listens_for(s.sync_session, "before_commit")
                def stop(session: object) -> None:
                    os._exit(73)

            result = await LoyaltyService(LoyaltyRepository(s)).confirm_accrual(
                actor,
                user_id=guest,
                location_id=point,
                purchase_amount_minor=50000,
                idempotency_key=k,
            )
            if mode == "after":
                os._exit(74)
            assert result.points_delta == 50
            return result.operation_id

    async def state() -> tuple[int, ...]:
        async with engine.connect() as c:
            return tuple(
                (
                    await c.execute(
                        text("""
              select (select sum(points_balance) from user_loyalty_states),
                     (select sum(delta) from point_transactions),
                     (select sum(remaining_points) from point_lots),
                     (select count(*) from loyalty_operations),
                     (select count(*) from point_transactions),
                     (select count(*) from audit_events where event_type='points.accrued')
            """)
                    )
                ).one()
            )

    async def claim() -> list[NotificationJob]:
        async with sessions() as s:
            return await DeliveryRepository(s).claim_notifications(
                now=datetime.now(UTC), lease_for=timedelta(seconds=1), limit=1
            )

    if mode == "worker":
        job = (await claim())[0]
        print(job.id, job.lease_until.isoformat(), job.attempts, flush=True)
        os._exit(75)
    if mode != "parent":
        await write(key)
        raise AssertionError("fault not reached")

    async def crash(stage: str, expected: int, k: str = "") -> str:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "scripts.fault_lab", stage, k, stdout=asyncio.subprocess.PIPE
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
        assert proc.returncode == expected
        return out.decode().strip()

    start = await state()

    def check(current: tuple[int, ...], n: int) -> None:
        assert current == tuple(
            v + n * d for v, d in zip(start, (50, 50, 50, 1, 1, 1), strict=True)
        ), current
        assert current[0] == current[1] == current[2]

    for i, stage in enumerate(("before", "after")):
        k = str(uuid4())
        await crash(stage, 73 + i, k)
        check(await state(), 2 * i)
        ids = await asyncio.gather(*(write(k) for _ in range(20)))
        assert len(set(ids)) == 1
        check(await state(), i + 1)
        print(stage, "20 retries one entry", flush=True)
    job_id, lease, attempts = (await crash("worker", 75)).split()
    await asyncio.sleep(1.2)
    retried = (await claim())[0]
    assert str(retried.id) == job_id
    assert retried.attempts == int(attempts) + 1
    async with sessions() as s:
        repo = DeliveryRepository(s)
        assert not await repo.mark_notification_sent(
            retried.id, lease_until=datetime.fromisoformat(lease), sent_at=datetime.now(UTC)
        )
        assert await repo.mark_notification_sent(
            retried.id, lease_until=retried.lease_until, sent_at=datetime.now(UTC)
        )
    check(await state(), 2)
    print("lease reclaimed and stale ack rejected", flush=True)
    queries = 0
    peak = 0

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def count(*args: object) -> None:
        nonlocal queries, peak
        queries += 1
        pool = engine.sync_engine.pool
        assert isinstance(pool, QueuePool)
        peak = max(peak, pool.checkedout())

    n = 2
    for clients in (1, 5, 10, 25, 50):
        queries = peak = 0

        async def sample() -> float:
            begin = perf_counter()
            await write(str(uuid4()))
            return (perf_counter() - begin) * 1000

        begin = perf_counter()
        durations = sorted(await asyncio.gather(*(sample() for _ in range(clients))))
        elapsed = perf_counter() - begin
        print(
            clients,
            round(clients / elapsed, 1),
            *(round(durations[math.ceil(clients * q / 100) - 1], 1) for q in (50, 95, 99)),
            queries,
            peak,
            flush=True,
        )
        n += clients
        check(await state(), n)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run(*sys.argv[1:]))
