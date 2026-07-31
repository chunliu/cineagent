import json
import logging

import pytest

from observability import log_event, safe_fields


def test_log_event_emits_structured_json(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logger = logging.getLogger("cineagent.test")

    with caplog.at_level(logging.INFO, logger="cineagent.test"):
        log_event(
            logger,
            "assembly.refresh.completed",
            project_id="cine_test_project",
            task_id="task-test",
            task_status="succeeded",
        )

    payload = json.loads(caplog.records[-1].message)
    assert payload["event"] == "assembly.refresh.completed"
    assert payload["project_id"] == "cine_test_project"
    assert payload["task_status"] == "succeeded"
    assert "timestamp" in payload


@pytest.mark.parametrize(
    "field_name",
    [
        "api_key",
        "secret_key",
        "session_token",
        "authorization",
        "video_url",
    ],
)
def test_observability_rejects_sensitive_fields(
    field_name: str,
) -> None:
    with pytest.raises(ValueError, match="敏感信息"):
        safe_fields({field_name: "should-not-be-logged"})
