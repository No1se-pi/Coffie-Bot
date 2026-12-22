"""Request actor loading and backend-enforced RBAC dependencies."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.errors import AppError, ErrorCode
from app.core.logging import observe_event
from app.db.session import get_db_session
from app.models.access import Session, StaffMember, User
from app.models.enums import PermissionCode, Role, UserStatus
from app.security.sessions import hash_session_token

bearer_scheme = HTTPBearer(auto_error=False)

STAFF_DEFAULT_PERMISSIONS = frozenset(
    {
        PermissionCode.CARD_LOOKUP,
        PermissionCode.CUSTOMERS_CREATE,
        PermissionCode.POINTS_ACCRUE,
        PermissionCode.POINTS_REDEEM,
        PermissionCode.VISITS_MARK,
        PermissionCode.STAMPS_ADD,
        PermissionCode.REWARDS_REDEEM,
        PermissionCode.OWN_OPERATIONS_REVERSE,
        PermissionCode.OWN_TIP_PROFILE_MANAGE,
        PermissionCode.ORDERS_READ,
        PermissionCode.ORDERS_MANAGE,
        PermissionCode.RECEIPTS_READ,
        PermissionCode.RECEIPTS_MANAGE,
        PermissionCode.SUBSCRIPTIONS_READ,
        PermissionCode.SUBSCRIPTIONS_MANAGE,
    }
)
ADMIN_PERMISSIONS = STAFF_DEFAULT_PERMISSIONS | frozenset(
    {
        PermissionCode.ADMIN_USERS_READ,
        PermissionCode.ADMIN_USERS_MANAGE,
        PermissionCode.ADMIN_STAFF_MANAGE,
        PermissionCode.ADMIN_EVENTS_READ,
        PermissionCode.ADMIN_SETTINGS_MANAGE,
        PermissionCode.ADMIN_CONTENT_MANAGE,
        PermissionCode.ADMIN_BROADCASTS_MANAGE,
        PermissionCode.ADMIN_FEEDBACK_MANAGE,
        PermissionCode.ADMIN_REVIEWS_MANAGE,
        PermissionCode.ADMIN_BULK_BONUS_MANAGE,
        PermissionCode.ADMIN_DELIVERY_MANAGE,
    }
)
COURIER_PERMISSIONS = frozenset(
    {
        PermissionCode.COURIER_ORDERS_READ,
        PermissionCode.COURIER_ORDERS_CLAIM,
        PermissionCode.COURIER_ORDERS_UPDATE,
    }
)
OWNER_PERMISSIONS = frozenset(PermissionCode)


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UUID
    telegram_id: int
    session_id: UUID
    role: Role
    staff_member_id: UUID | None
    permissions: frozenset[PermissionCode]

    def can(self, permission: PermissionCode) -> bool:
        return permission in self.permissions


def resolve_permissions(
    role: Role,
    overrides: Mapping[PermissionCode, bool] | None = None,
) -> frozenset[PermissionCode]:
    if role is Role.CUSTOMER:
        return frozenset()
    if role is Role.OWNER:
        return OWNER_PERMISSIONS
    if role is Role.ADMIN:
        return ADMIN_PERMISSIONS
    if role is Role.COURIER:
        return COURIER_PERMISSIONS

    permissions = set(STAFF_DEFAULT_PERMISSIONS)
    for permission, allowed in (overrides or {}).items():
        if permission not in STAFF_DEFAULT_PERMISSIONS:
            continue
        if allowed:
            permissions.add(permission)
        else:
            permissions.discard(permission)
    return frozenset(permissions)


async def load_actor(
    session: AsyncSession,
    *,
    raw_token: str,
    pepper: str | None,
    now: datetime | None = None,
    session_limits: dict[Role, int] | None = None,
    sensitive: bool = False,
) -> Actor:
    current_time = now or datetime.now(UTC)
    token_hash = hash_session_token(raw_token, pepper=pepper)
    statement = (
        select(Session)
        .options(
            joinedload(Session.user)
            .selectinload(User.staff_member)
            .selectinload(StaffMember.permissions)
        )
        .where(
            Session.token_hash == token_hash,
            Session.revoked_at.is_(None),
            Session.expires_at > current_time,
        )
    )
    db_session = await session.scalar(statement)
    if (
        db_session is None
        or db_session.user.telegram_id is None
        or db_session.user.status
        in {
            UserStatus.INACTIVE,
            UserStatus.ANONYMIZED,
            UserStatus.MERGED,
        }
    ):
        raise AppError(
            code=ErrorCode.INVALID_SESSION,
            message="Session is invalid or expired",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    staff = db_session.user.staff_member
    if staff is None or not staff.is_active:
        role = Role.CUSTOMER
        staff_id = None
        permissions: frozenset[PermissionCode] = frozenset()
    else:
        role = staff.role
        # A promotion must never extend privileges to an old customer login.
        if (
            session_limits
            and (current_time - db_session.created_at).total_seconds() >= session_limits[role]
        ):
            raise AppError(
                code=ErrorCode.INVALID_SESSION, message="Войдите заново", status_code=401
            )
        # Browser sessions require a recent login for high-impact administrative changes.
        if (
            sensitive
            and role in (Role.ADMIN, Role.OWNER)
            and (current_time - db_session.created_at).total_seconds() > 300
        ):
            raise AppError(
                code=ErrorCode.INVALID_SESSION,
                message="Для этого действия войдите заново.",
                status_code=401,
            )
        staff_id = staff.id
        overrides = {item.permission: item.allowed for item in staff.permissions}
        permissions = resolve_permissions(role, overrides)

    return Actor(
        user_id=db_session.user.id,
        telegram_id=db_session.user.telegram_id,
        session_id=db_session.id,
        role=role,
        staff_member_id=staff_id,
        permissions=permissions,
    )


def browser_request(request: Request) -> bool:
    if request.headers.get("X-Coffie-Web") != "1":
        return False
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin" or (
        origin and origin not in request.app.state.settings.cors_origins
    ):
        raise AppError(
            code=ErrorCode.INVALID_SESSION, message="Недопустимый источник запроса", status_code=403
        )
    return True


async def get_current_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Actor:
    # Custom header requires a preflight. Cross-origin callers cannot opt into cookie auth.
    if credentials is None and browser_request(request):
        cookie = request.cookies.get("__Host-coffie")
        if cookie:
            credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=cookie)
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code=ErrorCode.AUTHENTICATION_REQUIRED,
            message="Authentication is required",
            details={"dev_auth": True}
            if request.app.state.settings.dev_auth_enabled and request.url.path == "/api/v1/me"
            else None,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    settings = request.app.state.settings
    pepper = (
        settings.session_token_pepper.get_secret_value()
        if settings.session_token_pepper is not None
        else None
    )
    actor = await load_actor(
        session,
        raw_token=credentials.credentials,
        pepper=pepper,
        sensitive=bool(request.cookies.get("__Host-coffie"))
        and request.method in ("POST", "PUT", "PATCH", "DELETE")
        and request.url.path.startswith(
            (
                "/api/v1/admin/staff",
                "/api/v1/admin/customer-merge",
                "/api/v1/admin/bulk-bonus",
                "/api/v1/admin/settings",
            )
        ),
        session_limits={
            role: settings.session_ttl_seconds
            if role in (Role.ADMIN, Role.OWNER)
            else settings.browser_staff_seconds
            for role in Role
        },
    )
    # A different tab may have replaced the cookie after the form was opened.
    expected = request.headers.get("X-Coffie-Actor")
    if expected and expected != str(actor.user_id):
        raise AppError(
            code=ErrorCode.INVALID_SESSION,
            message="Профиль изменился. Войдите снова.",
            status_code=401,
        )
    if request.method != "GET" and not request.url.path.endswith("/diagnostics"):
        observe_event(__name__, "actor_authenticated", service="backend", outcome="ok")
    return actor


def require_roles(*allowed_roles: Role) -> Callable[..., Awaitable[Actor]]:
    allowed = frozenset(allowed_roles)

    async def dependency(actor: Annotated[Actor, Depends(get_current_actor)]) -> Actor:
        if actor.role not in allowed:
            raise AppError(
                code=ErrorCode.FORBIDDEN,
                message="Insufficient role",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return actor

    return dependency


def require_permissions(*required_permissions: PermissionCode) -> Callable[..., Awaitable[Actor]]:
    required = frozenset(required_permissions)

    async def dependency(actor: Annotated[Actor, Depends(get_current_actor)]) -> Actor:
        if not required.issubset(actor.permissions):
            raise AppError(
                code=ErrorCode.FORBIDDEN,
                message="Insufficient permissions",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return actor

    return dependency
