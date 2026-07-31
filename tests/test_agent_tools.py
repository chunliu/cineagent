import asyncio
import json
from types import SimpleNamespace

import agent_tools


def test_get_preferences_is_supported_without_confirmation() -> None:
    assert "get_preferences" in agent_tools.SUPPORTED_ACTIONS
    assert "get_preferences" not in agent_tools.PAID_ACTION_CONFIRMATION_FIELDS


class FakeToolContext:
    def __init__(self, confirmation=None) -> None:
        self.user_id = "session_user"
        self.session = SimpleNamespace(id="agent-session")
        self.tool_confirmation = confirmation
        self.requested_confirmation = None

    def request_confirmation(self, *, hint=None, payload=None) -> None:
        self.requested_confirmation = {
            "hint": hint,
            "payload": payload,
        }


def test_tool_rejects_transport_identity_override() -> None:
    context = FakeToolContext()

    result = asyncio.run(
        agent_tools.execute_cineagent_action(
            "get_project",
            json.dumps(
                {
                    "project_id": "cine_v2_test",
                    "user_id": "attacker",
                }
            ),
            context,
        )
    )

    assert result["error"]["code"] == "FORBIDDEN_ARGUMENT"


def test_paid_action_requests_native_confirmation() -> None:
    context = FakeToolContext()
    arguments = {
        "project_id": "cine_v2_test",
        "shot_id": "shot_1",
    }

    result = asyncio.run(
        agent_tools.execute_cineagent_action(
            "submit_video_task",
            json.dumps(arguments),
            context,
        )
    )

    assert result == {
        "ok": False,
        "status": "confirmation_required",
        "action": "submit_video_task",
    }
    assert context.requested_confirmation["payload"] == {
        "action": "submit_video_task",
        "arguments": arguments,
    }


def test_confirmed_paid_action_uses_session_identity(
    monkeypatch,
) -> None:
    arguments = {
        "project_id": "cine_v2_test",
        "shot_id": "shot_1",
    }
    confirmation = SimpleNamespace(
        confirmed=True,
        payload={
            "action": "submit_video_task",
            "arguments": arguments,
        },
    )
    context = FakeToolContext(confirmation)
    calls: list[tuple[dict, dict]] = []

    async def fake_invoke(payload: dict, headers: dict) -> dict:
        calls.append((payload, headers))
        return {"ok": True}

    monkeypatch.setattr(agent_tools, "invoke_action", fake_invoke)
    result = asyncio.run(
        agent_tools.execute_cineagent_action(
            "submit_video_task",
            json.dumps(arguments),
            context,
        )
    )

    assert result == {"ok": True}
    assert calls == [
        (
            {
                "action": "submit_video_task",
                "project_id": "cine_v2_test",
                "shot_id": "shot_1",
                "confirm_cost": True,
            },
            {
                "user_id": "session_user",
                "session_id": "agent-session",
            },
        )
    ]


def test_confirmation_payload_must_match_action() -> None:
    context = FakeToolContext(
        SimpleNamespace(
            confirmed=True,
            payload={
                "action": "submit_video_task",
                "arguments": {
                    "project_id": "cine_other",
                    "shot_id": "shot_1",
                },
            },
        )
    )

    result = asyncio.run(
        agent_tools.execute_cineagent_action(
            "submit_video_task",
            json.dumps(
                {
                    "project_id": "cine_v2_test",
                    "shot_id": "shot_1",
                }
            ),
            context,
        )
    )

    assert result["error"]["code"] == "CONFIRMATION_MISMATCH"
