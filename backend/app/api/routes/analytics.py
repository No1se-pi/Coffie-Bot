"""Owner/admin dashboard and aggregate analytics endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.enums import PermissionCode
from app.repositories.analytics import AnalyticsRepository
from app.repositories.business import BusinessRepository
from app.repositories.observability import ObservationRepository
from app.schemas.analytics import (
    AdminAnalyticsResponse,
    AdminDashboardResponse,
    analytics_response,
    dashboard_response,
)
from app.security.rbac import Actor, require_permissions
from app.services.analytics import AnalyticsService, Observations, business_report

router = APIRouter(prefix="/admin", tags=["admin-analytics"])

Observer = Annotated[Actor, Depends(require_permissions(PermissionCode.ADMIN_EVENTS_READ))]


@router.get("/attention")
async def attention(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    actor: Observer,
    venue: UUID | None = None,
) -> dict[str, int]:
    return await Observations(ObservationRepository(session), actor).attention(venue)


@router.get("/operations/{operation}/timeline")
async def timeline(
    operation: UUID, session: Annotated[AsyncSession, Depends(get_db_session)], actor: Observer
) -> list[dict[str, object]]:
    return await Observations(ObservationRepository(session), actor).trace(operation)


@router.get("/analytics/business")
async def business(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    actor: Annotated[Actor, Depends(require_permissions(PermissionCode.ADMIN_EVENTS_READ))],
    days: Annotated[int, Query(ge=1, le=366)] = 30,
    start: date | None = None,
    end: date | None = None,
    venue: UUID | None = None,
    staff: UUID | None = None,
    kind: Literal[
        "purchase_accrual",
        "points_redemption",
        "receipt",
        "order",
        "bulk_bonus",
        "welcome_bonus",
        "operation_reversal",
        "admin_adjustment",
        "points_product_purchase",
        "visit_mark",
    ]
    | None = None,
    detail: Literal[
        "sales",
        "buyers",
        "new",
        "returning",
        "repeat",
        "active",
        "registered",
        "visits",
        "earned",
        "gifts",
        "bulk",
        "adjusted",
        "restored",
        "spent",
    ]
    | None = None,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
) -> dict[str, object]:
    return await business_report(
        actor,
        BusinessRepository(session),
        days=days,
        start=start,
        end=end,
        venue=venue,
        staff=staff,
        kind=kind,
        detail=detail,
        page=page,
    )


def _service(session: AsyncSession) -> AnalyticsService:
    return AnalyticsService(AnalyticsRepository(session))


@router.get("/dashboard", response_model=AdminDashboardResponse)
async def get_dashboard(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    actor: Annotated[
        Actor,
        Depends(require_permissions(PermissionCode.ADMIN_EVENTS_READ)),
    ],
) -> AdminDashboardResponse:
    return dashboard_response(await _service(session).dashboard(actor))


@router.get("/analytics", response_model=AdminAnalyticsResponse)
async def get_analytics(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    actor: Annotated[
        Actor,
        Depends(require_permissions(PermissionCode.ADMIN_EVENTS_READ)),
    ],
    days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> AdminAnalyticsResponse:
    return analytics_response(await _service(session).analytics(actor, days=days))


@router.get("/analytics/platforms")
async def platforms(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    actor: Observer,
    days: Annotated[int, Query(ge=1, le=90)] = 30,
) -> dict[str, object]:
    return await Observations(ObservationRepository(session), actor).platforms(days)
