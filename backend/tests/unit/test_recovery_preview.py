from uuid import uuid4

import pytest
from scripts.recovery_dry_run import Evidence, Snapshot, preview


def test_recovery_requires_consistent_unchanged_state_and_never_reuses_a_receipt() -> None:
    case = Evidence(
        case_id=uuid4(),
        profile_id=uuid4(),
        cause="documented_wrong_debit",
        evidence_sha256="b" * 64,
        before=25,
        version=3,
        delta=9,
    )
    state = Snapshot(active=True, points=25, version=3, wallet=25, lots=25, journal=25, prior=False)
    result = preview(case, state)
    assert result == preview(case, state)
    assert result["after"] == 34
    assert str(case.profile_id) not in str(result)
    for field in ("version", "wallet", "points", "journal", "lots", "active", "prior"):
        with pytest.raises(ValueError, match=r"Already|Inconsistent"):
            preview(
                case,
                state.model_copy(
                    update={field: (field == "prior") if field in ("active", "prior") else 99}
                ),
            )
