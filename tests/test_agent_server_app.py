import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

import agent_server
import app as runtime_app
from runtime_identity import RuntimeIdentity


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


def test_custom_jwt_identity_overrides_spoofed_user_header(
    monkeypatch,
) -> None:
    derived_user_id = "user_0123456789abcdef0123456789abcdef"
    calls: list[dict] = []

    async def fake_authenticate(_request):
        return RuntimeIdentity(
            issuer="https://identity.example",
            subject="subject-1",
            user_id=derived_user_id,
            claims={},
        )

    async def fake_invoke(_payload: dict, headers: dict) -> dict:
        calls.append(headers)
        return {"ok": True, "action": "list_projects"}

    monkeypatch.setenv("CINEAGENT_RUNTIME_IDENTITY_MODE", "oidc_jwt")
    monkeypatch.setattr(runtime_app, "authenticate_request", fake_authenticate)
    monkeypatch.setattr(runtime_app, "invoke_action", fake_invoke)

    response = TestClient(runtime_app.app).post(
        "/actions/invoke",
        headers={
            "authorization": "Bearer valid.jwt.signature",
            "user_id": "user_attacker",
            "session_id": "identity-bound-action",
        },
        json={"action": "list_projects", "limit": 10},
    )

    assert response.status_code == 200
    assert calls == [
        {
            "user_id": derived_user_id,
            "session_id": "identity-bound-action",
        }
    ]


def test_custom_jwt_rejects_cross_user_agent_server_path(
    monkeypatch,
) -> None:
    async def fake_authenticate(_request):
        return RuntimeIdentity(
            issuer="https://identity.example",
            subject="subject-1",
            user_id="user_0123456789abcdef0123456789abcdef",
            claims={},
        )

    monkeypatch.setenv("CINEAGENT_RUNTIME_IDENTITY_MODE", "oidc_jwt")
    monkeypatch.setattr(runtime_app, "authenticate_request", fake_authenticate)

    response = TestClient(runtime_app.app).get(
        "/apps/cineagentv2/users/user_attacker/sessions",
        headers={"authorization": "Bearer valid.jwt.signature"},
    )

    assert response.status_code == 403


def test_custom_jwt_rejects_cross_user_run_body(monkeypatch) -> None:
    async def fake_authenticate(_request):
        return RuntimeIdentity(
            issuer="https://identity.example",
            subject="subject-1",
            user_id="user_0123456789abcdef0123456789abcdef",
            claims={},
        )

    monkeypatch.setenv("CINEAGENT_RUNTIME_IDENTITY_MODE", "oidc_jwt")
    monkeypatch.setattr(runtime_app, "authenticate_request", fake_authenticate)

    response = TestClient(runtime_app.app).post(
        "/run",
        headers={"authorization": "Bearer valid.jwt.signature"},
        json={"userId": "user_attacker", "sessionId": "session-1"},
    )

    assert response.status_code == 403


def test_custom_jwt_requires_bearer_but_keeps_health_public(
    monkeypatch,
) -> None:
    monkeypatch.setenv("CINEAGENT_RUNTIME_IDENTITY_MODE", "oidc_jwt")
    client = TestClient(runtime_app.app)

    protected = client.get("/list-apps")
    health = client.get("/health")

    assert protected.status_code == 401
    assert health.status_code == 200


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
