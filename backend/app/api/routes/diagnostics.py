"""Loss-tolerant client observations, never a financial source of truth."""

from collections import OrderedDict
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.logging import observe_event
from app.security.rbac import Actor, get_current_actor

router = APIRouter(tags=["diagnostics"])


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: str = Field(pattern=r"^CF-[A-F0-9]{12}$", max_length=15)
    stage: Literal[
        "open",
        "parsed",
        "valid",
        "retry",
        "ready",
        "click",
        "invalid",
        "selected",
        "uploaded",
        "saved",
        "rendered",
        "network",
        "offline",
        "resume",
        "exception",
        "chunk",
        "camera",
        "timeout",
        "rejected",
        "react",
        "failed",
        "received",
        "send",
        "contact",
        "cancelled",
        "stale",
    ]
    flow: Literal[
        "app", "promotion", "balance", "phone", "receipt", "review", "order", "auth", "other"
    ]
    build: str = Field(pattern=r"^[0-9]{8}[.][0-9]{1,3}$", max_length=12)
    width: int = Field(ge=0, le=10000)
    platform: Literal[
        "ios", "android", "web", "tdesktop", "unknown", "macos", "weba", "webk", "browser", "pwa"
    ]
    visible: bool
    online: bool
    elapsed: int = Field(ge=0, le=86400000)
    api: str = Field(pattern=r"^([0-9]{1,2}[.][0-9]{1,2}|unknown)$", max_length=7)
    status: int = Field(ge=0, le=599)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[Observation] = Field(min_length=1, max_length=20)


# Local budgets limit diagnostic noise only. Never use these for financial decisions.
_budgets: OrderedDict[UUID, tuple[float, int]] = OrderedDict()
_seen: OrderedDict[tuple[UUID, str, str, int], float] = OrderedDict()


def accept(actor_id: UUID, event: Observation, now: float) -> bool:
    key = (actor_id, event.code, event.stage, event.elapsed)
    if now - _seen.get(key, now - 301) < 300:
        return False
    start, count = _budgets.get(actor_id, (now, 0))
    if now - start >= 60:
        start, count = now, 0
    if count >= 120:
        return False
    _budgets[actor_id] = (start, count + 1)
    _seen[key] = now
    while len(_budgets) > 4096:
        _budgets.popitem(last=False)
    while len(_seen) > 16384 or (_seen and now - next(iter(_seen.values())) > 300):
        _seen.popitem(last=False)
    return True


@router.post("/diagnostics", status_code=204)
async def record(
    request: Request,
    tasks: BackgroundTasks,
    batch: Batch,
    actor: Annotated[Actor, Depends(get_current_actor)],
) -> Response:
    from app.services.platforms import record as collect

    samples: list[tuple[str, UUID | None, UUID | None, int | None]] = []
    for event in batch.events:
        if accept(actor.user_id, event, monotonic()):
            if event.stage in (
                "network",
                "timeout",
                "failed",
                "camera",
                "react",
                "exception",
                "chunk",
                "rejected",
            ) or (event.stage == "ready" and event.flow == "app"):
                kind = "load" if event.stage == "ready" else event.stage
                samples.append(
                    (kind, actor.user_id, None, event.elapsed if kind == "load" else None)
                )
            observe_event(
                __name__,
                "client_observation",
                service="frontend",
                diagnostic_code=event.code,
                **event.model_dump(exclude={"code"}),
            )
    if samples:
        first = batch.events[0]
        medium = first.platform if first.platform in ("browser", "pwa", "unknown") else "telegram"
        tasks.add_task(
            collect, request.app.state.database.session_factory, medium, first.build, samples
        )
    return Response(status_code=204)
