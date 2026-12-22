"""Do not put the original idempotency key in a URL or access log."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.repositories.operation_results import ResultRepository
from app.security.rbac import Actor, get_current_actor
from app.services.operation_results import operation_result

router = APIRouter(tags=["operations"])


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: UUID
    kind: str = Field(max_length=32)


class Result(BaseModel):
    operation_id: UUID | None = None
    status: str = "unknown"


@router.post("/me/operation-result")
async def lookup(
    body: Lookup,
    response: Response,
    actor: Annotated[Actor, Depends(get_current_actor)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Result:
    response.headers["Cache-Control"] = "private, no-store"
    found = await operation_result(ResultRepository(session), actor, body.kind, body.key)
    return Result(operation_id=found[0], status=found[1]) if found else Result()
