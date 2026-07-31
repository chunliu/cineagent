import asyncio
import json
from types import SimpleNamespace

import pytest
from starlette.exceptions import HTTPException

import action_service as cineagent
from domain_models import (
    ApprovalStatus,
    CreateProjectRequest,
    EvaluateDirectorPlanRequest,
    ProjectStage,
    ProjectState,
    ReviewDecision,
    StoryboardReview,
    SupportedLocale,
)
from runtime_actions import ProjectConflictError


def test_create_project_assigns_header_user_as_owner(
    monkeypatch,
    sample_brief,
    sample_plan,
) -> None:
    saved: list[ProjectState] = []

    def missing_state(_project_id: str) -> ProjectState:
        raise FileNotFoundError

    async def fake_run(**_kwargs) -> str:
        return sample_plan.model_dump_json()

    monkeypatch.setattr(
        cineagent,
        "load_project_state",
        missing_state,
    )
    monkeypatch.setattr(
        cineagent,
        "save_project_state",
        lambda state: saved.append(state),
    )
    monkeypatch.setattr(cineagent.runner, "run", fake_run)

    state = asyncio.run(
        cineagent.create_project(
            CreateProjectRequest(
                action="create_project",
                project_id="cine_runtime_create_test",
                brief=sample_brief,
            ),
            user_id="learning_user",
            session_id="runtime-create-test",
        )
    )

    assert state.owner_user_id == "learning_user"
    assert saved == [state]


def test_create_project_uses_english_runner_and_persists_locale(
    monkeypatch,
    sample_brief,
    sample_plan,
) -> None:
    saved: list[ProjectState] = []
    captured: dict = {}

    def missing_state(_project_id: str) -> ProjectState:
        raise FileNotFoundError

    async def fake_run(**kwargs) -> str:
        captured.update(kwargs)
        return sample_plan.model_dump_json()

    monkeypatch.setattr(
        cineagent,
        "load_project_state",
        missing_state,
    )
    monkeypatch.setattr(
        cineagent,
        "save_project_state",
        lambda state: saved.append(state),
    )
    monkeypatch.setattr(
        cineagent,
        "get_director_runner",
        lambda _locale: SimpleNamespace(run=fake_run),
    )

    state = asyncio.run(
        cineagent.create_project(
            CreateProjectRequest(
                action="create_project",
                project_id="cine_runtime_english",
                content_locale="en",
                brief=sample_brief,
            ),
            user_id="learning_user",
            session_id="runtime-english-test",
        )
    )

    assert state.content_locale is SupportedLocale.EN
    assert (
        "Write all creative fields in English"
        in captured["messages"]
    )
    assert saved == [state]


def test_evaluate_director_plan_is_stateless(
    monkeypatch,
    sample_brief,
    sample_plan,
) -> None:
    captured: dict = {}

    async def fake_run(**kwargs) -> str:
        captured.update(kwargs)
        return sample_plan.model_dump_json()

    monkeypatch.setattr(
        cineagent,
        "get_director_runner",
        lambda _locale: SimpleNamespace(run=fake_run),
    )
    monkeypatch.setattr(
        cineagent,
        "load_project_state",
        lambda *_args, **_kwargs: pytest.fail(
            "evaluation must not load project state"
        ),
    )
    monkeypatch.setattr(
        cineagent,
        "save_project_state",
        lambda *_args, **_kwargs: pytest.fail(
            "evaluation must not save project state"
        ),
    )

    response = asyncio.run(
        cineagent.evaluate_director_plan(
            EvaluateDirectorPlanRequest(
                action="evaluate_director_plan",
                sample_id="basic_zh_01",
                brief=sample_brief,
            ),
            user_id="cineagent_eval_v1",
            session_id="eval-v1-basic-zh-01",
        )
    )

    assert response.sample_id == "basic_zh_01"
    assert response.plan == sample_plan
    assert captured["user_id"] == "cineagent_eval_v1"
    assert captured["session_id"] == "eval-v1-basic-zh-01"
    assert "CreativeBrief" in captured["messages"]


def test_evaluate_director_plan_repairs_invalid_model_output_once(
    monkeypatch,
    sample_brief,
    sample_plan,
) -> None:
    calls: list[dict] = []

    async def fake_run(**kwargs) -> str:
        calls.append(kwargs)
        if len(calls) == 1:
            invalid = sample_plan.model_dump(mode="json")
            del invalid["shots"][1]["scene_description"]
            return json.dumps(invalid)
        return sample_plan.model_dump_json()

    monkeypatch.setattr(
        cineagent,
        "get_director_runner",
        lambda _locale: SimpleNamespace(run=fake_run),
    )

    response = asyncio.run(
        cineagent.evaluate_director_plan(
            EvaluateDirectorPlanRequest(
                action="evaluate_director_plan",
                sample_id="repair_en_01",
                content_locale="en",
                brief=sample_brief,
            ),
            user_id="cineagent_eval_v2",
            session_id="eval-v2-repair-en-01",
        )
    )

    assert response.plan == sample_plan
    assert len(calls) == 2
    assert (
        "Regenerate the complete director plan from scratch"
        in calls[1]["messages"]
    )
    assert calls[0]["session_id"] == calls[1]["session_id"]


def test_evaluate_director_plan_action_returns_plan(
    monkeypatch,
    sample_brief,
    sample_plan,
) -> None:
    async def fake_evaluate(
        request,
        *,
        user_id,
        session_id,
    ):
        assert user_id == "cineagent_eval_v1"
        assert session_id == "eval-v1-basic-en-01"
        return cineagent.EvaluateDirectorPlanResponse(
            sample_id=request.sample_id,
            content_locale=request.content_locale,
            plan=sample_plan,
        )

    monkeypatch.setattr(
        cineagent,
        "evaluate_director_plan",
        fake_evaluate,
    )

    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "evaluate_director_plan",
                "sample_id": "basic_en_01",
                "content_locale": "en",
                "brief": sample_brief.model_dump(
                    mode="json"
                ),
            },
            {
                "user_id": "cineagent_eval_v1",
                "session_id": "eval-v1-basic-en-01",
            },
        )
    )

    assert response["action"] == "evaluate_director_plan"
    assert response["sample_id"] == "basic_en_01"
    assert response["content_locale"] == "en"
    assert response["plan"] == sample_plan.model_dump(
        mode="json"
    )


def test_runtime_localizes_safe_error_detail_to_english(
    monkeypatch,
) -> None:
    def missing_project(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        missing_project,
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            cineagent.invoke_action(
                {
                    "action": "get_project",
                    "project_id": "cine_missing_english",
                    "response_locale": "en",
                },
                {
                    "user_id": "learning_user",
                    "session_id": "runtime-error-en",
                },
            )
        )

    assert error.value.status_code == 404
    assert error.value.detail == {
        "code": "PROJECT_NOT_FOUND",
        "message": "Project not found.",
    }


def test_create_project_rejects_duplicate_before_llm(
    monkeypatch,
    planned_state,
) -> None:
    called = False

    async def fake_run(**_kwargs) -> str:
        nonlocal called
        called = True
        return ""

    monkeypatch.setattr(
        cineagent,
        "load_project_state",
        lambda _project_id: planned_state,
    )
    monkeypatch.setattr(cineagent.runner, "run", fake_run)

    with pytest.raises(
        ProjectConflictError,
        match="project_id 已存在",
    ):
        asyncio.run(
            cineagent.create_project(
                CreateProjectRequest(
                    project_id=planned_state.project_id,
                    brief=planned_state.brief,
                ),
                user_id="learning_user",
                session_id="runtime-duplicate-test",
            )
        )

    assert called is False


def test_get_project_action_returns_safe_response(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )

    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "get_project",
                "project_id": owned.project_id,
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-get-test",
            },
        )
    )

    assert response["ok"] is True
    assert response["action"] == "get_project"
    assert response["project_id"] == owned.project_id
    assert response["allowed_actions"] == [
        "get_project",
        "generate_storyboards",
    ]


def test_generate_storyboards_action_uses_owned_project(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    ready = ProjectState(
        project_id=owned.project_id,
        owner_user_id="learning_user",
        stage=ProjectStage.STORYBOARDS_READY,
        brief=owned.brief,
        plan=owned.plan,
        storyboard_refs={
            shot_id: f"artifacts/{shot_id}.jpeg"
            for shot_id in ["shot_1", "shot_2", "shot_3"]
        },
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )

    async def fake_generate(
        project_id: str,
        *,
        force: bool,
    ) -> ProjectState:
        assert project_id == owned.project_id
        assert force is False
        return ready

    monkeypatch.setattr(
        cineagent,
        "generate_project_storyboards",
        fake_generate,
    )

    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "generate_storyboards",
                "project_id": owned.project_id,
                "confirm_cost": True,
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-storyboards-test",
            },
        )
    )

    assert response["stage"] == "storyboards_ready"
    assert set(response["project"]["storyboards"]) == {
        "shot_1",
        "shot_2",
        "shot_3",
    }
    serialized = str(response)
    assert "artifacts/" not in serialized


def test_review_action_uses_header_user_as_reviewer(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    ready = ProjectState(
        project_id=owned.project_id,
        owner_user_id="learning_user",
        stage=ProjectStage.STORYBOARDS_READY,
        brief=owned.brief,
        plan=owned.plan,
        storyboard_refs={
            shot_id: f"artifacts/{shot_id}.jpeg"
            for shot_id in ["shot_1", "shot_2", "shot_3"]
        },
    )
    captured: dict = {}
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: ready,
    )
    monkeypatch.setattr(
        cineagent,
        "verify_storyboard_artifact",
        lambda artifact: True,
    )

    def fake_review(
        project_id,
        shot_id,
        decision,
        reviewer_id,
        *,
        reason,
    ):
        captured.update(
            project_id=project_id,
            shot_id=shot_id,
            decision=decision,
            reviewer_id=reviewer_id,
            reason=reason,
        )
        reviewed = ready.model_copy(deep=True)
        reviewed.storyboard_reviews = {
            shot_id: StoryboardReview(
                shot_id=shot_id,
                decision=decision,
                reviewer_id=reviewer_id,
                reason=reason,
            )
        }
        reviewed.approval_status = ApprovalStatus.PARTIAL
        return ProjectState.model_validate(
            reviewed.model_dump(mode="python")
        )

    monkeypatch.setattr(
        cineagent,
        "review_storyboard",
        fake_review,
    )

    asyncio.run(
        cineagent.invoke_action(
            {
                "action": "review_storyboard",
                "project_id": ready.project_id,
                "shot_id": "shot_2",
                "decision": "rejected",
                "reason": "倒影必须限制在水面区域",
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-review-test",
            },
        )
    )

    assert captured["reviewer_id"] == "learning_user"
    assert captured["decision"] is ReviewDecision.REJECTED


def test_storyboard_cost_confirmation_is_required(
    planned_state,
) -> None:
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            cineagent.invoke_action(
                {
                    "action": "generate_storyboards",
                    "project_id": planned_state.project_id,
                    "confirm_cost": False,
                },
                {
                    "user_id": "learning_user",
                    "session_id": "runtime-cost-gate-test",
                },
            )
        )
    assert error.value.status_code == 422


def test_review_payload_cannot_spoof_reviewer(
    planned_state,
) -> None:
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            cineagent.invoke_action(
                {
                    "action": "review_storyboard",
                    "project_id": planned_state.project_id,
                    "shot_id": "shot_1",
                    "decision": "approved",
                    "reviewer_id": "spoofed_user",
                },
                {
                    "user_id": "learning_user",
                    "session_id": "runtime-review-spoof-test",
                },
            )
        )
    assert error.value.status_code == 422


def test_video_runtime_actions_use_owned_project(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )

    submitted: dict[str, object] = {}

    def fake_submit(
        project_id,
        shot_id,
        *,
        confirm_cost,
    ):
        submitted.update(
            project_id=project_id,
            shot_id=shot_id,
            confirm_cost=confirm_cost,
        )
        return owned

    monkeypatch.setattr(
        cineagent,
        "submit_project_video_task",
        fake_submit,
    )
    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "submit_video_task",
                "project_id": owned.project_id,
                "shot_id": "shot_1",
                "confirm_cost": True,
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-video-submit-test",
            },
        )
    )

    assert submitted == {
        "project_id": owned.project_id,
        "shot_id": "shot_1",
        "confirm_cost": True,
    }
    assert response["action"] == "submit_video_task"


def test_archive_runtime_action_returns_safe_summary(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )
    monkeypatch.setattr(
        cineagent,
        "submit_video_archive",
        lambda project_id, shot_id, confirm_sandbox_cost: owned,
    )

    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "archive_video_artifacts",
                "project_id": owned.project_id,
                "shot_id": "shot_1",
                "confirm_sandbox_cost": True,
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-video-archive-test",
            },
        )
    )
    assert response["action"] == "archive_video_artifacts"


def test_assembly_runtime_actions(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )
    monkeypatch.setattr(
        cineagent,
        "submit_assembly",
        lambda project_id, confirm_sandbox_cost: owned,
    )
    monkeypatch.setattr(
        cineagent,
        "refresh_assembly",
        lambda project_id: owned,
    )

    headers = {
        "user_id": "learning_user",
        "session_id": "runtime-assembly-test",
    }
    submitted = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "submit_assembly",
                "project_id": owned.project_id,
                "confirm_sandbox_cost": True,
            },
            headers,
        )
    )
    refreshed = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "refresh_assembly",
                "project_id": owned.project_id,
            },
            headers,
        )
    )

    assert submitted["action"] == "submit_assembly"
    assert refreshed["action"] == "refresh_assembly"


def test_download_action_returns_response_object(
    monkeypatch,
    planned_state,
) -> None:
    owned = planned_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setattr(
        cineagent,
        "get_owned_project",
        lambda project_id, user_id: owned,
    )
    monkeypatch.setattr(
        cineagent,
        "create_final_video_download",
        lambda project_id, expires_seconds: SimpleNamespace(
            project_id=project_id,
            download_url=(
                "https://tos.example/final.mp4?signed=secret"
            ),
            expires_at=SimpleNamespace(
                isoformat=lambda: "2026-07-28T12:00:00+00:00"
            ),
        ),
    )

    response = asyncio.run(
        cineagent.invoke_action(
            {
                "action": "get_final_video_download",
                "project_id": owned.project_id,
                "expires_seconds": 300,
            },
            {
                "user_id": "learning_user",
                "session_id": "runtime-download-test",
            },
        )
    )
    payload = json.loads(response.body)
    assert payload["download_url"].endswith(
        "signed=secret"
    )
    assert response.status_code == 200


def test_missing_identity_header_is_bad_request() -> None:
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            cineagent.invoke_action(
                {"action": "get_project", "project_id": "cine_abc"},
                {"session_id": "missing-user"},
            )
        )
    assert error.value.status_code == 400
