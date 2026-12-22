import logging
import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.observability import store_platform


async def record(
    factory: async_sessionmaker[AsyncSession],
    platform: str,
    build: str,
    events: list[tuple[str, UUID | None, UUID | None, int | None]],
) -> None:
    # Best-effort telemetry runs after the main response, never inside a money transaction.
    if not events:
        return
    if platform not in ("telegram", "browser", "pwa"):
        platform = "unknown"
    if not re.fullmatch(r"[0-9]{8}[.][0-9]{1,3}", build):
        build = "unknown"
    try:
        async with factory.begin() as session:
            await store_platform(
                session,
                [
                    {
                        "created_at": datetime.now(UTC),
                        "platform": platform,
                        "build": build,
                        "kind": kind,
                        "user_id": uid,
                        "object_id": oid,
                        "duration": duration,
                    }
                    for kind, uid, oid, duration in events
                ],
            )
    except Exception:
        logging.getLogger(__name__).warning("platform_sample_dropped")
