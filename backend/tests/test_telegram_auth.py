from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest

from app.core.errors import AppError
from app.security.telegram import TelegramInitDataVerifier, TelegramLoginVerifier

BOT_TOKEN = "123456789:development-test-token"


def signed_init_data(*, auth_date: datetime, user_id: int = 42) -> str:
    fields = {
        "signature": "public-signature-is-part-of-bot-token-hmac-input",
        "query_id": "query-123",
        "auth_date": str(int(auth_date.timestamp())),
        "user": json.dumps(
            {
                "id": user_id,
                "first_name": "Ярослав",
                "username": "coffee_guest",
                "language_code": "ru",
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    }
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def verifier() -> TelegramInitDataVerifier:
    return TelegramInitDataVerifier(bot_token=BOT_TOKEN, ttl=timedelta(minutes=15))


def signed_web_login(*, auth_date: datetime, user_id: int = 42) -> dict[str, str | int]:
    fields: dict[str, str | int] = {
        "id": user_id,
        "first_name": "Ярослав",
        "username": "coffee_owner",
        "auth_date": int(auth_date.timestamp()),
    }
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hashlib.sha256(BOT_TOKEN.encode()).digest()
    fields["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return fields


def test_verifies_signature_freshness_and_user() -> None:
    now = datetime(2026, 7, 21, 12, tzinfo=UTC)

    verified = verifier().verify(signed_init_data(auth_date=now), now=now)

    assert verified.user.id == 42
    assert verified.user.first_name == "Ярослав"
    assert verified.auth_date == now
    assert verified.query_id == "query-123"


def test_rejects_tampered_init_data() -> None:
    now = datetime(2026, 7, 21, 12, tzinfo=UTC)
    init_data = signed_init_data(auth_date=now).replace("coffee_guest", "other_guest")

    with pytest.raises(AppError, match="Invalid Telegram"):
        verifier().verify(init_data, now=now)


def test_rejects_expired_init_data() -> None:
    now = datetime(2026, 7, 21, 12, tzinfo=UTC)

    with pytest.raises(AppError):
        verifier().verify(signed_init_data(auth_date=now - timedelta(minutes=16)), now=now)


def test_rejects_duplicate_fields() -> None:
    now = datetime(2026, 7, 21, 12, tzinfo=UTC)
    init_data = f"{signed_init_data(auth_date=now)}&auth_date={int(now.timestamp())}"

    with pytest.raises(AppError):
        verifier().verify(init_data, now=now)


def test_rejects_naive_reference_time() -> None:
    naive_now = datetime(2026, 7, 21, 12, tzinfo=UTC).replace(tzinfo=None)

    with pytest.raises(ValueError, match="timezone-aware"):
        verifier().verify(signed_init_data(auth_date=naive_now.replace(tzinfo=UTC)), now=naive_now)


def test_verifies_browser_login_with_its_distinct_signature_algorithm() -> None:
    now = datetime(2026, 8, 27, 12, tzinfo=UTC)
    verifier = TelegramLoginVerifier(bot_token=BOT_TOKEN, ttl=timedelta(minutes=10))

    user = verifier.verify(signed_web_login(auth_date=now), now=now)

    assert (user.id, user.first_name, user.username) == (42, "Ярослав", "coffee_owner")


def test_browser_login_rejects_tampering_and_expiration() -> None:
    now = datetime(2026, 8, 27, 12, tzinfo=UTC)
    verifier = TelegramLoginVerifier(bot_token=BOT_TOKEN, ttl=timedelta(minutes=10))
    tampered = signed_web_login(auth_date=now)
    tampered["username"] = "attacker"

    with pytest.raises(AppError):
        verifier.verify(tampered, now=now)
    with pytest.raises(AppError):
        verifier.verify(signed_web_login(auth_date=now - timedelta(minutes=11)), now=now)


@pytest.mark.asyncio
async def test_web_cookie_identity_and_revocation(monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    from uuid import uuid4

    import httpx
    from pydantic import SecretStr
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import Settings
    from app.db.session import Database
    from app.main import create_app

    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql+asyncpg://"):
        pytest.skip("PostgreSQL required")
    engine = create_async_engine(url)
    connection = await engine.connect()
    transaction = await connection.begin()
    sessions = async_sessionmaker(
        connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    settings = Settings(
        app_env="test",
        database_url=url,
        bot_token=SecretStr(BOT_TOKEN),
        cors_origins=["https://test"],
    )
    app = create_app(settings=settings, database=Database(engine, sessions))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test/api/v1/"
        ) as client:
            for path in ["venues", "menu/items", "menu/categories", "contacts", "promotions"]:
                assert (await client.get(path)).status_code == 200
            assert (await client.get("me")).status_code == 401
            payload = signed_web_login(
                auth_date=datetime.now(UTC), user_id=uuid4().int % 10**12 + 10**12
            )
            headers = {"X-Coffie-Web": "1", "origin": "https://test"}

            async def login() -> str:
                response = await client.post("auth/telegram/web", json=payload, headers=headers)
                assert response.status_code == 200
                assert not response.json()["access_token"]
                for flag in ["httponly", "secure", "samesite=strict"]:
                    assert flag in response.headers["set-cookie"].lower()
                return str(response.json()["user"]["id"])

            uid = await login()
            assert (
                await client.get("me", headers={**headers, "X-Coffie-Actor": str(uuid4())})
            ).status_code == 401
            old = client.cookies["__Host-coffie"]
            assert await login() == uid
            assert (await client.get("me")).status_code == 401
            assert (
                await client.post("auth/logout", headers={**headers, "origin": "https://other"})
            ).status_code == 403
            assert (await client.post("auth/logout-others", headers=headers)).status_code == 204
            assert (
                await client.get("me", headers={"authorization": "Bearer " + old})
            ).status_code == 401
            assert (await client.get("me", headers=headers)).json()["user"]["id"] == uid
            assert (await client.post("auth/logout", headers=headers)).status_code == 204
            assert (await client.get("me", headers=headers)).status_code == 401
            from uuid import UUID

            from sqlalchemy import update

            from app.api.routes import auth
            from app.models.access import BrowserChallenge, User
            from app.models.customers import CustomerIdentity
            from app.models.enums import IdentityProvider

            sent: list[tuple[int, str]] = []

            async def capture(config: Settings, recipient: int, code: str) -> None:
                sent.append((recipient, code))

            monkeypatch.setattr(auth, "deliver_code", capture)
            username = "web" + uuid4().hex[:12]
            async with sessions.begin() as s:
                await s.execute(update(User).where(User.id == UUID(uid)).values(username=username))
                s.add(
                    CustomerIdentity(
                        user_id=UUID(uid),
                        subject="+79261112233",
                        provider=IdentityProvider.PHONE,
                        is_verified=True,
                    )
                )

            async def start(value: str) -> None:
                response = await client.post(
                    "auth/otp/request", json={"identifier": value}, headers=headers
                )
                assert response.status_code == 202
                assert response.json() == {"accepted": True}

            async def verify(code: str) -> httpx.Response:
                return await client.post("auth/otp/verify", json={"code": code}, headers=headers)

            await start("@missing" + username)
            assert not sent
            await start("@" + username.upper())
            assert sent[0][0] == payload["id"]
            original = client.cookies["__Host-coffie-attempt"]
            await start("8(926)111-22-33")
            assert len(sent) == 1
            assert (await verify(sent[0][1])).status_code == 400
            client.cookies.clear()
            client.cookies.set("__Host-coffie-attempt", original, domain="test.local", path="/")
            wrong = "000000" if sent[0][1] != "000000" else "111111"
            for _ in range(5):
                assert (await verify(wrong)).status_code == 400
            assert (await verify(sent[0][1])).status_code == 400
            async with sessions.begin() as s:
                await s.execute(
                    update(BrowserChallenge)
                    .where(BrowserChallenge.user_id == UUID(uid))
                    .values(created_at=datetime.now(UTC) - timedelta(minutes=6))
                )
            await start("8(926)111-22-33")
            assert len(sent) > 1
            cookie = client.cookies["__Host-coffie-attempt"]
            assert (
                await client.post(
                    "auth/otp/verify", json={"code": "private-value"}, headers=headers
                )
            ).status_code == 422
            success = await verify(sent[-1][1])
            assert success.status_code == 200
            assert success.json()["user"]["id"] == uid
            assert success.json()["access_token"] == ""
            client.cookies.clear()
            client.cookies.set("__Host-coffie-attempt", cookie, domain="test.local", path="/")
            assert (await verify(sent[-1][1])).status_code == 400
    finally:
        await transaction.rollback()
        await connection.close()
        await engine.dispose()
