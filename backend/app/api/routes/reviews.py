"""Customer review submission, approved feed, and admin moderation."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.enums import PermissionCode, ReviewStatus
from app.repositories.reviews import ReviewRepository
from app.schemas.reviews import (
    ReviewCreateRequest,
    ReviewListResponse,
    ReviewModerateRequest,
    ReviewResponse,
    review_response,
)
from app.security.rbac import Actor, get_current_actor, require_permissions
from app.services.reviews import ReviewCreateCommand, ReviewService

router = APIRouter(tags=["reviews"])
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentActor = Annotated[Actor, Depends(get_current_actor)]
ReviewAdmin = Annotated[Actor, Depends(require_permissions(PermissionCode.ADMIN_REVIEWS_MANAGE))]


def _service(session: AsyncSession) -> ReviewService:
    return ReviewService(ReviewRepository(session))


class ShiftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    venue_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    staff_ids: set[UUID] = Field(min_length=1, max_length=30)


class ShiftOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    venue_id: UUID
    starts_at: datetime
    ends_at: datetime
    staff_ids: list[UUID]


class ReviewReceipt(BaseModel):
    id: UUID
    created_at: datetime


@router.get("/reviews/receipts", response_model=list[ReviewReceipt])
async def review_receipts(
    actor: CurrentActor, session: DatabaseSession, venue_id: UUID
) -> list[ReviewReceipt]:
    records = await _service(session).receipts_for_review(actor, venue_id)
    return [
        ReviewReceipt(id=receipt_id, created_at=created_at) for receipt_id, created_at in records
    ]


@router.get("/reviews/on-shift")
async def review_shift_staff(
    actor: CurrentActor,
    session: DatabaseSession,
    venue_id: UUID,
    order_id: UUID | None = None,
    receipt_id: UUID | None = None,
) -> list[dict[str, str]]:
    return await _service(session).on_shift(actor, venue_id, order_id, receipt_id)


@router.get("/admin/review-shifts", response_model=list[ShiftOutput])
async def list_review_shifts(
    actor: ReviewAdmin,
    session: DatabaseSession,
    venue_id: UUID,
) -> list[ShiftOutput]:
    return [
        ShiftOutput.model_validate(shift)
        for shift in await _service(session).shifts(actor, venue_id)
    ]


@router.put("/admin/review-shifts/{shift_id}", response_model=ShiftOutput)
async def save_review_shift(
    shift_id: UUID,
    payload: ShiftInput,
    actor: ReviewAdmin,
    session: DatabaseSession,
) -> ShiftOutput:
    return ShiftOutput.model_validate(
        await _service(session).save_shift(
            actor,
            shift_id,
            payload.venue_id,
            payload.starts_at,
            payload.ends_at,
            payload.staff_ids,
        )
    )


@router.get("/reviews", response_model=ReviewListResponse)
async def approved_reviews(
    _actor: CurrentActor,
    session: DatabaseSession,
    venue_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ReviewListResponse:
    values = await _service(session).list_public(venue_id=venue_id, limit=limit)
    return ReviewListResponse(
        items=[review_response(value, include_moderation=False) for value in values]
    )


@router.post("/reviews", response_model=ReviewResponse, status_code=status.HTTP_201_CREATED)
async def create_review(
    payload: ReviewCreateRequest, actor: CurrentActor, session: DatabaseSession
) -> ReviewResponse:
    value = await _service(session).create(
        actor,
        ReviewCreateCommand(
            venue_id=payload.venue_id,
            order_id=payload.order_id,
            receipt_id=payload.receipt_id,
            employee_staff_id=payload.employee_staff_id,
            rating=payload.rating,
            text=payload.text,
            author_display_name=payload.author_display_name,
            staff_ids=tuple(payload.staff_ids),
        ),
    )
    return review_response(value, include_moderation=True)


@router.get("/me/reviews", response_model=ReviewListResponse)
async def my_reviews(
    actor: CurrentActor,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ReviewListResponse:
    values = await _service(session).list_mine(actor, limit=limit)
    return ReviewListResponse(
        items=[review_response(value, include_moderation=True) for value in values]
    )


@router.get("/admin/reviews", response_model=ReviewListResponse)
async def moderation_queue(
    actor: ReviewAdmin,
    session: DatabaseSession,
    review_status: Annotated[ReviewStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ReviewListResponse:
    values = await _service(session).list_moderation(
        actor, review_status=review_status, limit=limit
    )
    return ReviewListResponse(
        items=[review_response(value, include_moderation=True) for value in values]
    )


@router.post("/admin/reviews/{review_id}/moderate", response_model=ReviewResponse)
async def moderate_review(
    review_id: UUID,
    payload: ReviewModerateRequest,
    actor: ReviewAdmin,
    session: DatabaseSession,
) -> ReviewResponse:
    value = await _service(session).moderate(
        actor, review_id, target_status=payload.status, note=payload.moderation_note
    )
    return review_response(value, include_moderation=True)
