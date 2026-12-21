from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.routes.diagnostics import Batch, Observation, accept


def test_observations_are_bounded_and_do_not_accept_free_text() -> None:
    actor = uuid4()
    event = Observation(
        code="CF-ABCDEF012345",
        flow="balance",
        stage="send",
        build="20261221.1",
        width=390,
        visible=True,
        online=True,
        elapsed=1,
        status=0,
        platform="ios",
        api="8.0",
    )
    assert accept(actor, event, 100)
    assert not accept(actor, event, 101)
    for n in range(2, 121):
        assert accept(actor, event.model_copy(update={"elapsed": n}), 101)
    assert not accept(actor, event.model_copy(update={"elapsed": 121}), 101)
    assert accept(actor, event.model_copy(update={"elapsed": 121}), 161)
    for key in ("message", "token", "url", "stage", "code", "platform", "api", "build"):
        with pytest.raises(ValidationError):
            Observation.model_validate({**event.model_dump(), key: "private content"})
    with pytest.raises(ValidationError):
        Batch(events=[event] * 21)
