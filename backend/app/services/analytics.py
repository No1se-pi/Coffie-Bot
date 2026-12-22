"""Business-facing orchestration for privacy-safe administrative aggregates."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import status

from app.core.errors import AppError, ErrorCode
from app.models.enums import PermissionCode, Role
from app.repositories.analytics import AnalyticsRepository
from app.repositories.business import BusinessRepository
from app.repositories.observability import ObservationRepository
from app.security.rbac import Actor
from app.services.loyalty_calculations import business_date_for, business_day_bounds_utc


@dataclass(frozen=True, slots=True)
class DashboardView:
    generated_at: datetime
    values: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class AnalyticsView:
    generated_at: datetime
    days: int
    started_at: datetime
    ended_at: datetime
    orders_by_day: tuple[Mapping[str, Any], ...]
    values: Mapping[str, Any]


class AnalyticsService:
    def __init__(self, repository: AnalyticsRepository) -> None:
        self._repository = repository

    async def dashboard(self, actor: Actor, *, now: datetime | None = None) -> DashboardView:
        _require_analytics(actor)
        current_time = _aware_now(now)
        timezone_name, boundary_minutes = await self._repository.clock_settings()
        business_date = business_date_for(
            current_time,
            timezone_name=timezone_name,
            boundary_minutes=boundary_minutes,
        )
        started_at, ended_at = business_day_bounds_utc(
            business_date,
            timezone_name=timezone_name,
            boundary_minutes=boundary_minutes,
        )
        return DashboardView(
            generated_at=current_time,
            values=await self._repository.dashboard(
                started_at=started_at,
                ended_at=ended_at,
                current_time=current_time,
            ),
        )

    async def analytics(
        self,
        actor: Actor,
        *,
        days: int,
        now: datetime | None = None,
    ) -> AnalyticsView:
        _require_analytics(actor)
        current_time = _aware_now(now)
        timezone_name, _ = await self._repository.clock_settings()
        started_at = current_time - timedelta(days=days)
        raw = await self._repository.analytics(
            started_at=started_at,
            ended_at=current_time,
            timezone_name=timezone_name,
        )
        by_day = {row["day"]: row for row in raw.pop("orders_by_day")}
        local_today = current_time.astimezone(ZoneInfo(timezone_name)).date()
        # A complete series keeps chart spacing stable even on quiet days.
        orders_by_day: list[Mapping[str, Any]] = []
        for offset in range(days - 1, -1, -1):
            day = local_today - timedelta(days=offset)
            orders_by_day.append(by_day.get(day, {"day": day, "orders": 0, "revenue_minor": 0}))
        return AnalyticsView(
            generated_at=current_time,
            days=days,
            started_at=started_at,
            ended_at=current_time,
            orders_by_day=tuple(orders_by_day),
            values=raw,
        )


async def business_report(
    actor: Actor,
    repository: BusinessRepository,
    *,
    days: int = 30,
    start: date | None = None,
    end: date | None = None,
    venue: UUID | None = None,
    staff: UUID | None = None,
    kind: str | None = None,
    detail: str | None = None,
    page: int = 1,
    now: datetime | None = None,
) -> dict[str, object]:
    _require_analytics(actor)
    if actor.role not in (Role.ADMIN, Role.OWNER):
        raise AppError(code=ErrorCode.FORBIDDEN, message="Недостаточно прав", status_code=403)
    zone, boundary = await AnalyticsRepository(repository.session).clock_settings()
    today = business_date_for(_aware_now(now), timezone_name=zone, boundary_minutes=boundary)
    last = end or today
    if last.year < 2000:
        raise AppError(code="invalid_range", message="Недопустимый период", status_code=422)
    first = start or last - timedelta(days=days - 1)
    length = (last - first).days + 1
    if not 1 <= length <= 366 or first.year < 2000 or last > today:
        raise AppError(
            code="invalid_range",
            message="Выберите от 1 до 366 дней без будущих дат",
            status_code=422,
        )

    def bounds(day: date) -> tuple[datetime, datetime]:
        return business_day_bounds_utc(day, timezone_name=zone, boundary_minutes=boundary)

    prior = first - timedelta(days=length)
    data = await repository.report(
        start=bounds(first)[0],
        finish=bounds(last)[1],
        previous=bounds(prior)[0],
        zone=zone,
        boundary=boundary,
        venue=venue,
        staff=staff,
        kind=kind,
        detail=detail,
        page=page,
    )
    return {
        **data,
        "start": first.isoformat(),
        "end": last.isoformat(),
        "previous": prior.isoformat(),
        "zone": zone,
        "boundary": boundary,
        "dates": [(first + timedelta(days=i)).isoformat() for i in range(length)],
    }


class Observations:
    def __init__(self, repository: ObservationRepository, actor: Actor) -> None:
        _require_analytics(actor)
        if actor.role not in (Role.ADMIN, Role.OWNER):
            raise AppError(code=ErrorCode.FORBIDDEN, message="Недостаточно прав", status_code=403)
        self.repo = repository
        self.actor = actor

    async def platforms(self, days: int) -> dict[str, object]:
        return await self.repo.platforms(days)

    async def attention(self, venue: UUID | None) -> dict[str, int]:
        p = PermissionCode
        permissions = {
            "approvals": p.ADMIN_USERS_MANAGE,
            "reviews": p.ADMIN_REVIEWS_MANAGE,
            "drafts": p.RECEIPTS_READ,
            "duplicates": p.RECEIPTS_READ,
            "tips": p.ADMIN_STAFF_MANAGE,
            "feedback": p.ADMIN_FEEDBACK_MANAGE,
            "broadcasts": p.ADMIN_BROADCASTS_MANAGE,
        }
        counts = await self.repo.attention(venue)
        visible = {k: counts[k] for k, perm in permissions.items() if self.actor.can(perm)}
        if self.actor.role == Role.OWNER:
            visible["benefits"] = counts["benefits"]
        return visible

    async def trace(self, operation: UUID) -> list[dict[str, object]]:
        return await self.repo.trace(operation)


def _require_analytics(actor: Actor) -> None:
    if not actor.can(PermissionCode.ADMIN_EVENTS_READ):
        raise AppError(
            code=ErrorCode.FORBIDDEN,
            message="Insufficient permissions",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _aware_now(value: datetime | None) -> datetime:
    result = value or datetime.now(UTC)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return result.astimezone(UTC)
