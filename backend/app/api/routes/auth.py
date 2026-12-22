"""Telegram Mini App authentication and opaque-session logout routes."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import get_db_session
from app.repositories.identity import IdentityRepository
from app.schemas.identity import (
    AuthResponse,
    PasswordLoginRequest,
    TelegramAuthRequest,
    TelegramWebLoginRequest,
    auth_response,
)
from app.security.rbac import Actor, browser_request, get_current_actor
from app.services.identity import IdentityService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/telegram",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
)
async def telegram_auth(
    payload: TelegramAuthRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthResponse:
    settings = cast(Settings, request.app.state.settings)
    service = IdentityService(
        settings=settings,
        repository=IdentityRepository(session),
    )
    result = await service.authenticate(
        payload.init_data,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    return auth_response(result)


@router.post(
    "/telegram/web",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
)
async def telegram_web_auth(
    response: Response,
    payload: TelegramWebLoginRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthResponse:
    web = browser_request(request)
    settings = cast(Settings, request.app.state.settings)
    result = await IdentityService(
        settings=settings,
        repository=IdentityRepository(session),
    ).authenticate_web_login(
        payload.model_dump(),
        browser=web,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    return _login_response(response, auth_response(result), web)


@router.post("/password", response_model=AuthResponse, status_code=status.HTTP_200_OK)
async def password_auth(
    response: Response,
    payload: PasswordLoginRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthResponse:
    """Authenticate the single configured admin without trusting browser roles."""

    web = browser_request(request)
    settings = cast(Settings, request.app.state.settings)
    result = await IdentityService(
        settings=settings,
        repository=IdentityRepository(session),
    ).authenticate_password(
        payload.username,
        payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    return _login_response(response, auth_response(result), web)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    actor: Annotated[Actor, Depends(get_current_actor)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    settings = cast(Settings, request.app.state.settings)
    service = IdentityService(
        settings=settings,
        repository=IdentityRepository(session),
    )
    await service.logout(session_id=actor.session_id, user_id=actor.user_id)
    response = Response(status_code=204)
    if browser_request(request):
        response.delete_cookie("__Host-coffie", secure=True, httponly=True, samesite="strict")
    return response


@router.post("/logout-others", status_code=204)
async def logout_others(
    actor: Annotated[Actor, Depends(get_current_actor)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    from datetime import UTC, datetime

    await IdentityRepository(session).revoke_others(
        actor.user_id, actor.session_id, datetime.now(UTC)
    )
    return Response(status_code=204)


def _client_ip(request: Request) -> str | None:
    """Use the socket peer; proxy-header trust must be configured centrally."""

    return request.client.host if request.client is not None else None


def _login_response(response: Response, data: AuthResponse, web: bool) -> AuthResponse:
    response.headers["Cache-Control"] = "no-store"
    if web:
        from datetime import UTC, datetime

        response.set_cookie(
            "__Host-coffie",
            data.access_token,
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=None
            if data.user.role.value in ("admin", "owner")
            else max(1, int((data.expires_at - datetime.now(UTC)).total_seconds())),
        )
        data.access_token = ""
    return data
