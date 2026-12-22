from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import String, cast, delete, func, select, text, update

from app.models.access import BrowserChallenge as Challenge
from app.models.access import User
from app.models.customers import CustomerIdentity as Identity
from app.models.enums import IdentityProvider as Provider
from app.models.enums import UserStatus
from app.repositories.identity import IdentityRepository


class LoginRepository(IdentityRepository):
    async def recipient(
        self, phone: str | None, username: str, uid: UUID | None = None
    ) -> User | None:
        telegram = (
            select(Identity.id)
            .where(
                Identity.user_id == User.id,
                Identity.is_verified,
                Identity.provider == Provider.TELEGRAM,
                Identity.subject == cast(User.telegram_id, String),
            )
            .exists()
        )
        query = select(User).where(User.status == UserStatus.ACTIVE, telegram)
        if uid is not None:
            query = query.where(User.id == uid)
        elif phone:
            query = query.where(
                select(Identity.id)
                .where(
                    Identity.user_id == User.id,
                    Identity.provider == Provider.PHONE,
                    Identity.subject == phone,
                    Identity.is_verified,
                )
                .exists()
            )
        else:
            query = query.where(func.lower(User.username) == username)
        users = (
            await self._session.scalars(query.order_by(User.id).limit(2).with_for_update())
        ).all()
        return users[0] if len(users) == 1 else None

    async def budget(self, source: str, now: datetime) -> bool:
        # Serialize requests from the same peer across API workers.
        await self._session.execute(
            text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": source}
        )
        await self._session.execute(
            delete(Challenge).where(Challenge.created_at < now - timedelta(hours=1))
        )
        return (
            int(
                await self._session.scalar(
                    select(func.count())
                    .select_from(Challenge)
                    .where(
                        Challenge.source == source,
                        Challenge.created_at > now - timedelta(minutes=10),
                    )
                )
                or 0
            )
            < 30
        )

    async def replace(self, row: Challenge) -> bool:
        if row.user_id:
            recent = (
                await self._session.scalars(
                    select(Challenge.created_at)
                    .where(
                        Challenge.user_id == row.user_id,
                        Challenge.created_at > row.created_at - timedelta(minutes=15),
                    )
                    .order_by(Challenge.created_at.desc())
                    .limit(4)
                )
            ).all()
            if len(recent) >= 4 or (recent and recent[0] > row.created_at - timedelta(seconds=60)):
                row.user_id = None
                row.telegram_id = None
            else:
                await self._session.execute(
                    update(Challenge).where(Challenge.user_id == row.user_id).values(used=True)
                )
        self._session.add(row)
        return row.user_id is not None

    async def lock(self, key: UUID) -> Challenge | None:
        return (
            await self._session.scalars(
                select(Challenge).where(Challenge.id == key).with_for_update()
            )
        ).one_or_none()

    async def lookup(self, key: UUID) -> UUID | None:
        return await self._session.scalar(select(Challenge.user_id).where(Challenge.id == key))
