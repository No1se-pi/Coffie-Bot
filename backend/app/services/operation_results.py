"""Only a minimal receipt for a command that the caller may still perform."""

from uuid import UUID

from app.models.enums import PermissionCode, Role
from app.repositories.operation_results import ResultRepository
from app.security.rbac import Actor

_REQUIRED = {
    "purchase_accrual": PermissionCode.POINTS_ACCRUE,
    "points_redemption": PermissionCode.POINTS_REDEEM,
    "admin_adjustment": PermissionCode.ADMIN_USERS_MANAGE,
    "visit_mark": PermissionCode.VISITS_MARK,
    "stamp_added": PermissionCode.STAMPS_ADD,
    "receipt": PermissionCode.RECEIPTS_MANAGE,
    "receipt_edit": PermissionCode.RECEIPTS_MANAGE,
    "pass_use": PermissionCode.SUBSCRIPTIONS_MANAGE,
    "bulk": PermissionCode.ADMIN_BULK_BONUS_MANAGE,
}


async def operation_result(
    repo: ResultRepository, actor: Actor, kind: str, key: UUID
) -> tuple[UUID, str] | None:
    if kind in _REQUIRED:
        if not actor.staff_member_id or not actor.can(_REQUIRED[kind]):
            return None
    elif kind == "pass_issue":
        if actor.role not in (Role.ADMIN, Role.OWNER):
            return None
    elif kind not in {"order", "pass_purchase", "points_product_purchase", "benefit"}:
        return None
    return await repo.lookup(actor, kind, str(key))
