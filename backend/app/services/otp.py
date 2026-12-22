import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.errors import AppError
from app.models.access import BrowserChallenge
from app.models.enums import Role
from app.repositories.otp import LoginRepository
from app.security.sessions import issue_session_token
from app.services.customers import normalize_phone
from app.services.identity import (
    AuthenticationResult,
    RegistrationResult,
    _identity_view,
    _session_pepper,
)


def digest(settings: Settings, value: str) -> str:
    if not settings.bot_token:
        raise AppError(
            code="otp_unavailable", message="Вход по коду временно недоступен", status_code=503
        )
    key = _session_pepper(settings) or settings.bot_token.get_secret_value()
    return hmac.digest(key.encode(), value.encode(), "sha256").hex()


async def begin(
    repo: LoginRepository, settings: Settings, identifier: str, peer: str
) -> tuple[str, int | None, str]:
    value = identifier.strip()
    username = value.removeprefix("@").lower()
    phone = None
    if not re.fullmatch("[a-z][a-z0-9_]{3,31}", username):
        phone = normalize_phone(value)
    key = uuid4()
    secret = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1000000):06d}"
    now = datetime.now(UTC)
    source = digest(settings, "peer:" + peer)
    async with repo.transaction():
        if not await repo.budget(source, now):
            raise AppError(
                code="otp_limit",
                message="Слишком много попыток. Попробуйте через 10 минут.",
                status_code=429,
            )
        user = await repo.recipient(phone, username)
        row = BrowserChallenge(
            id=key,
            created_at=now,
            user_id=user.id if user else None,
            telegram_id=user.telegram_id if user else None,
            source=source,
            binding=digest(settings, secret),
            digest=digest(settings, f"{key}:{code}"),
            attempts=0,
            used=False,
        )
        await repo.replace(row)
    return f"{key}.{secret}", row.telegram_id, code


async def finish(
    repo: LoginRepository, settings: Settings, cookie: str, code: str, peer: str, agent: str
) -> AuthenticationResult:
    invalid = AppError(
        code="otp_invalid",
        message="Код неверный или истёк. Проверьте код или запросите новый.",
        status_code=400,
    )
    try:
        raw, secret = cookie.split(".", 1)
        key = UUID(raw)
    except ValueError:
        raise invalid from None
    async with repo.transaction():
        # Lock user before challenge, same order as resend. Commit failed attempts too.
        uid = await repo.lookup(key)
        user = await repo.recipient(None, "", uid) if uid else None
        row = await repo.lock(key)
        now = datetime.now(UTC)
        if (
            row
            and not row.used
            and row.attempts < 5
            and row.created_at > now - timedelta(minutes=5)
            and hmac.compare_digest(row.binding, digest(settings, secret))
        ):
            row.attempts += 1
            if (
                user
                and row.user_id == user.id
                and row.telegram_id == user.telegram_id
                and hmac.compare_digest(row.digest, digest(settings, f"{key}:{code}"))
            ):
                access = await repo.get_identity_access(user.id)
                card = await repo.get_card_view(user.id)
                if access and card:
                    row.used = True
                    identity = _identity_view(access)
                    ttl = (
                        settings.browser_customer_seconds
                        if not identity.staff
                        else (
                            settings.session_ttl_seconds
                            if identity.role in (Role.ADMIN, Role.OWNER)
                            else settings.browser_staff_seconds
                        )
                    )
                    issued = issue_session_token(
                        ttl=timedelta(seconds=ttl), pepper=_session_pepper(settings), now=now
                    )
                    repo.create_session(
                        user_id=user.id, issued=issued, ip_address=peer[:45], user_agent=agent[:512]
                    )
                    return AuthenticationResult(
                        issued.raw_token,
                        issued.expires_at,
                        RegistrationResult(identity, card, False),
                    )
    raise invalid
