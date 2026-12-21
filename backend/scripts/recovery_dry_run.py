"""Preview manually investigated cases against a consistent snapshot. No apply mode."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: UUID
    profile_id: UUID
    cause: str = Field(pattern=r"^(documented_missing_credit|documented_wrong_debit)$")
    evidence_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    before: int = Field(ge=0)
    version: int = Field(ge=0)
    delta: int = Field(gt=0)


class Snapshot(BaseModel):
    active: bool
    points: int
    version: int
    wallet: int
    lots: int
    journal: int
    prior: bool


def preview(case: Evidence, state: Snapshot) -> dict[str, object]:
    if state.prior or not state.active or state.version != case.version:
        raise ValueError("Already handled, inactive or stale case")
    if not (state.points == state.wallet == state.lots == state.journal == case.before):
        raise ValueError("Inconsistent opening balance")
    fingerprint = hashlib.sha256(
        json.dumps(
            {"format": 1, "case": case.model_dump(mode="json"), "state": state.model_dump()},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return {
        "case": str(case.case_id),
        "cause": case.cause,
        "before": case.before,
        "after": case.before + case.delta,
        "delta": case.delta,
        "version": state.version,
        "key": f"recovery:{case.case_id}",
        "fingerprint": fingerprint,
        "rollback": "linked_compensating_reversal",
        "requires_owner_review": True,
    }


SQL = text("""
select u.status='active' and u.merged_into_user_id is null as active,
 s.points_balance as points,s.version,
 (select coalesce(sum(balance_points),0) from loyalty_wallets where user_id=u.id) wallet,
 (select coalesce(sum(remaining_points),0) from point_lots l
    join loyalty_wallets w on w.id=l.wallet_id where w.user_id=u.id) lots,
 (select coalesce(sum(delta),0) from point_transactions where user_id=u.id) journal,
 exists(select from loyalty_operations where idempotency_key=:key) as prior
from users u join user_loyalty_states s on s.user_id=u.id where u.id=:profile
""")


async def run(cases: list[Evidence]) -> None:
    for attr in ("profile_id", "case_id", "evidence_sha256"):
        if len({getattr(c, attr) for c in cases}) != len(cases):
            raise ValueError("Duplicate case, profile or evidence")
    engine = create_async_engine(str(get_settings().database_url), hide_parameters=True)
    proposals = []
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            await conn.execute(text("SET LOCAL statement_timeout='5s'"))
            for case in cases:
                row = (
                    (
                        await conn.execute(
                            SQL, {"profile": case.profile_id, "key": f"recovery:{case.case_id}"}
                        )
                    )
                    .mappings()
                    .one()
                )
                proposals.append(preview(case, Snapshot.model_validate(dict(row))))
    finally:
        await engine.dispose()
    print(json.dumps({"dry_run": True, "proposals": proposals}, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass one private evidence JSON file. No write mode.")
    try:
        asyncio.run(run(TypeAdapter(list[Evidence]).validate_json(Path(sys.argv[1]).read_bytes())))
    except Exception:
        raise SystemExit("Preview refused. Check evidence, state and read-only access.") from None
