import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

import agent_server
import app as runtime_app


def test_agent_server_exposes_standard_routes() -> None:
    paths = {
        getattr(route, "path", "")
        for route in runtime_app.app.router.routes
    }

    assert "/list-apps" in paths
    assert "/apps/{app_name}/app-info" in paths
    assert "/apps/{app_name}/users/{user_id}/sessions" in paths
    assert "/run" in paths
    assert "/run_sse" in paths
    assert "/invoke" in paths
    assert "/actions/invoke" in paths
    assert runtime_app.app.router.routes[0].path == "/actions/invoke"


def test_list_apps_identifies_cineagentv2() -> None:
    response = TestClient(runtime_app.app).get("/list-apps")

    assert response.status_code == 200
    assert response.json() == ["cineagentv2"]


def test_standard_session_lifecycle() -> None:
    client = TestClient(runtime_app.app)
    session_path = (
        "/apps/cineagentv2/users/session_user/"
        "sessions/session-lifecycle"
    )

    created = client.post(session_path, json={})
    fetched = client.get(session_path)
    listed = client.get(
        "/apps/cineagentv2/users/session_user/sessions"
    )

    assert created.status_code == 200
    assert created.json()["id"] == "session-lifecycle"
    assert fetched.status_code == 200
    assert fetched.json()["id"] == "session-lifecycle"
    assert listed.status_code == 200
    assert [
        session["id"] for session in listed.json()
    ] == ["session-lifecycle"]


def test_action_route_preserves_deterministic_contract(
    monkeypatch,
) -> None:
    calls: list[tuple[dict, dict]] = []

    async def fake_invoke(payload: dict, headers: dict) -> dict:
        calls.append((payload, headers))
        return {"ok": True, "action": payload["action"]}

    monkeypatch.setattr(runtime_app, "invoke_action", fake_invoke)
    response = TestClient(runtime_app.app).post(
        "/actions/invoke",
        headers={
            "user_id": "learning_user",
            "session_id": "v2-action-route",
        },
        json={"action": "list_projects", "limit": 10},
    )

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "action": "list_projects",
    }
    assert calls == [
        (
            {"action": "list_projects", "limit": 10},
            {
                "user_id": "learning_user",
                "session_id": "v2-action-route",
            },
        )
    ]


def test_evaluation_callback_returns_unmodified_json(
    monkeypatch,
) -> None:
    async def fake_invoke(payload: dict, headers: dict) -> dict:
        assert payload["sample_id"] == "sample_en_01"
        assert headers == {
            "user_id": "evaluation_user",
            "session_id": "evaluation-session",
        }
        return {
            "action": "evaluate_director_plan",
            "sample_id": "sample_en_01",
            "plan": {"shots": []},
        }

    monkeypatch.setattr(agent_server, "invoke_action", fake_invoke)
    payload = {
        "action": "evaluate_director_plan",
        "sample_id": "sample_en_01",
    }
    context = SimpleNamespace(
        user_id="evaluation_user",
        session=SimpleNamespace(
            id="evaluation-session",
            events=[
                SimpleNamespace(
                    author="user",
                    content=SimpleNamespace(
                        parts=[
                            SimpleNamespace(
                                text=json.dumps(payload)
                            )
                        ]
                    ),
                )
            ],
        ),
    )

    content = asyncio.run(
        agent_server._deterministic_evaluation(
            callback_context=context
        )
    )

    assert content is not None
    assert json.loads(content.parts[0].text) == {
        "action": "evaluate_director_plan",
        "sample_id": "sample_en_01",
        "plan": {"shots": []},
    }
