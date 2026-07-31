import json

import pytest

from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
    ReviewDecision,
    StoryboardArtifactRef,
    StoryboardReview,
    VideoTaskRecord,
    VideoTaskStatus,
)
from runtime_actions import (
    ProjectAccessError,
    allowed_project_actions,
    build_action_response,
    ensure_project_access,
    list_owned_projects,
    safe_project_summary,
)


def owned_planned_state(
    planned_state: ProjectState,
) -> ProjectState:
    return ProjectState.model_validate(
        {
            **planned_state.model_dump(mode="python"),
            "owner_user_id": "learning_user",
        }
    )


def approved_state(
    planned_state: ProjectState,
) -> ProjectState:
    assert planned_state.plan is not None
    shot_ids = [
        shot.shot_id for shot in planned_state.plan.shots
    ]
    reviews = {
        shot_id: StoryboardReview(
            shot_id=shot_id,
            decision=ReviewDecision.APPROVED,
            reviewer_id="learning_user",
        )
        for shot_id in shot_ids
    }
    return ProjectState(
        project_id=planned_state.project_id,
        owner_user_id="learning_user",
        stage=ProjectStage.STORYBOARDS_APPROVED,
        brief=planned_state.brief,
        plan=planned_state.plan,
        approval_status=ApprovalStatus.APPROVED,
        approved_shot_ids=shot_ids,
        storyboard_reviews=reviews,
        storyboard_refs={
            shot_id: f"artifacts/{shot_id}.jpeg"
            for shot_id in shot_ids
        },
    )


def test_project_access_requires_matching_owner(
    planned_state: ProjectState,
) -> None:
    state = owned_planned_state(planned_state)

    ensure_project_access(state, "learning_user")

    with pytest.raises(
        ProjectAccessError,
        match="无权访问",
    ):
        ensure_project_access(state, "another_user")


def test_project_access_rejects_legacy_ownerless_state(
    planned_state: ProjectState,
) -> None:
    with pytest.raises(
        ProjectAccessError,
        match="所有权迁移",
    ):
        ensure_project_access(
            planned_state,
            "learning_user",
        )


def test_plan_ready_allowed_actions(
    planned_state: ProjectState,
) -> None:
    state = owned_planned_state(planned_state)

    assert allowed_project_actions(state) == [
        "get_project",
        "generate_storyboards",
    ]


def test_video_submit_action_respects_sequence_gate(
    planned_state: ProjectState,
) -> None:
    state = approved_state(planned_state)
    assert "submit_video_task" in allowed_project_actions(state)

    state.video_tasks["shot_1"] = VideoTaskRecord(
        shot_id="shot_1",
        task_id="task-1",
        model="video-model",
        status=VideoTaskStatus.RUNNING,
    )
    state = ProjectState.model_validate(
        state.model_dump(mode="python")
    )

    actions = allowed_project_actions(state)
    assert "refresh_video_task" in actions
    assert "submit_video_task" not in actions


def test_safe_summary_does_not_expose_result_urls(
    planned_state: ProjectState,
) -> None:
    state = approved_state(planned_state)
    state.video_tasks["shot_1"] = VideoTaskRecord(
        shot_id="shot_1",
        task_id="task-1",
        model="video-model",
        status=VideoTaskStatus.SUCCEEDED,
        video_url=(
            "https://example.com/video.mp4?"
            "X-Tos-Signature=secret-signature"
        ),
        last_frame_url=(
            "https://example.com/frame.jpg?"
            "token=secret-token"
        ),
    )
    state.last_error = (
        "download failed: https://example.com/?token=secret"
    )
    state.storyboard_refs["shot_1"] = StoryboardArtifactRef(
        tos_uri=(
            "tos://private-bucket/cineagent/projects/"
            "other-secret-path/storyboards/shot_1.jpeg"
        ),
        sha256="a" * 64,
        size_bytes=123,
        content_type="image/jpeg",
    )
    state = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    state.final_video_ref = (
        "tos://private-bucket/cineagent/projects/"
        "other-secret-path/final/movie.mp4"
    )

    summary = safe_project_summary(state)
    serialized = summary.model_dump_json()

    assert "secret-signature" not in serialized
    assert "secret-token" not in serialized
    assert "download failed" not in serialized
    assert "private-bucket" not in serialized
    assert "other-secret-path" not in serialized
    assert (
        summary.video_tasks["shot_1"].video_url_available
        is True
    )
    assert summary.last_error_available is True


def test_action_response_contains_safe_next_actions(
    planned_state: ProjectState,
) -> None:
    state = owned_planned_state(planned_state)

    response = build_action_response(
        "get_project",
        state,
    )
    payload = json.loads(response.model_dump_json())

    assert payload["ok"] is True
    assert payload["project_id"] == state.project_id
    assert payload["allowed_actions"] == [
        "get_project",
        "generate_storyboards",
    ]
    assert payload["project"]["shot_count"] == 3
    assert payload["project"]["brief"] == (
        state.brief.model_dump(mode="json")
    )
    assert payload["project"]["plan"] == (
        state.plan.model_dump(mode="json")
        if state.plan is not None
        else None
    )


def test_list_owned_projects_returns_safe_summaries(
    monkeypatch: pytest.MonkeyPatch,
    planned_state: ProjectState,
) -> None:
    state = owned_planned_state(planned_state)
    state.state_version = 7

    def fake_list(
        user_id: str,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[list[ProjectState], str | None]:
        assert user_id == "learning_user"
        assert limit == 10
        assert cursor == "cursor-1"
        return [state], "cursor-2"

    monkeypatch.setattr(
        "runtime_actions.list_project_states_for_user",
        fake_list,
    )

    response = list_owned_projects(
        user_id="learning_user",
        limit=10,
        cursor="cursor-1",
    )

    assert response.next_cursor == "cursor-2"
    assert response.projects[0].project_id == state.project_id
    assert response.projects[0].theme == state.brief.theme
    assert response.projects[0].state_version == 7
    assert "generate_storyboards" in (
        response.projects[0].allowed_actions
    )


def test_storyboard_projects_allow_asset_download(
    planned_state: ProjectState,
) -> None:
    state = approved_state(planned_state)

    assert "get_project_asset_download" in (
        allowed_project_actions(state)
    )
