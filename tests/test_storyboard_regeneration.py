import asyncio
from pathlib import Path

import pytest

import storyboard_regeneration
from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
    ReviewDecision,
    StoryboardReview,
)
from project_store import (
    load_project_state,
    save_project_state,
)
from storyboard_regeneration import (
    RejectedStoryboardRegenerationError,
    regenerate_rejected_storyboards,
)
from storyboard_tool import StoryboardToolError


def make_partially_reviewed_state(
    planned_state: ProjectState,
) -> ProjectState:
    return ProjectState(
        project_id=planned_state.project_id,
        stage=ProjectStage.STORYBOARDS_READY,
        brief=planned_state.brief,
        plan=planned_state.plan,
        storyboard_refs={
            "shot_1": "artifacts/shot_1.jpeg",
            "shot_2": "artifacts/shot_2.jpeg",
            "shot_3": "artifacts/shot_3.jpeg",
        },
        approval_status=ApprovalStatus.PARTIAL,
        approved_shot_ids=["shot_1"],
        storyboard_reviews={
            "shot_1": StoryboardReview(
                shot_id="shot_1",
                decision=ReviewDecision.APPROVED,
                reviewer_id="learning_user",
            ),
            "shot_2": StoryboardReview(
                shot_id="shot_2",
                decision=ReviewDecision.REJECTED,
                reviewer_id="learning_user",
                reason="shot_2 必须是水面倒影",
            ),
            "shot_3": StoryboardReview(
                shot_id="shot_3",
                decision=ReviewDecision.REJECTED,
                reviewer_id="learning_user",
                reason="shot_3 不能出现第二个实体人物",
            ),
        },
    )


def test_only_rejected_storyboards_are_regenerated(
    tmp_path: Path,
    monkeypatch,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    artifact_root = tmp_path / "artifacts"
    initial = make_partially_reviewed_state(
        planned_state
    )

    save_project_state(
        initial,
        state_dir=state_dir,
    )

    calls: list[dict] = []

    async def fake_generate_storyboard(
        **kwargs,
    ) -> dict:
        calls.append(kwargs)

        shot_id = kwargs["shot"]["shot_id"]
        revision_id = kwargs["revision_id"]
        target = (
            artifact_root
            / f"{shot_id}--{revision_id}.jpeg"
        )
        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        target.write_bytes(b"revised-image")

        return {
            "status": "succeeded",
            "shot_id": shot_id,
            "artifact_ref": str(target),
            "model": "unit-test-model",
        }

    monkeypatch.setattr(
        storyboard_regeneration,
        "generate_storyboard",
        fake_generate_storyboard,
    )

    result = asyncio.run(
        regenerate_rejected_storyboards(
            initial.project_id,
            state_dir=state_dir,
        )
    )

    assert [
        call["shot"]["shot_id"] for call in calls
    ] == ["shot_2", "shot_3"]

    assert calls[0]["revision_feedback"] == (
        "shot_2 必须是水面倒影"
    )
    assert calls[1]["revision_feedback"] == (
        "shot_3 不能出现第二个实体人物"
    )

    assert result.storyboard_refs[
        "shot_1"
    ].local_path == "artifacts/shot_1.jpeg"
    assert "--review-" in (
        result.storyboard_refs["shot_2"].local_path
        or ""
    )
    assert "--review-" in (
        result.storyboard_refs["shot_3"].local_path
        or ""
    )

    assert set(result.storyboard_reviews) == {
        "shot_1"
    }
    assert result.approved_shot_ids == ["shot_1"]
    assert result.approval_status is ApprovalStatus.PARTIAL
    assert result.stage is ProjectStage.STORYBOARDS_READY
    assert result.last_error is None


def test_regeneration_checkpoints_partial_success(
    tmp_path: Path,
    monkeypatch,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    artifact_root = tmp_path / "artifacts"
    initial = make_partially_reviewed_state(
        planned_state
    )

    save_project_state(
        initial,
        state_dir=state_dir,
    )

    async def partially_failing_tool(
        **kwargs,
    ) -> dict:
        shot_id = kwargs["shot"]["shot_id"]

        if shot_id == "shot_3":
            raise StoryboardToolError(
                "simulated image failure"
            )

        target = (
            artifact_root
            / "shot_2--revised.jpeg"
        )
        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        target.write_bytes(b"revised-image")

        return {
            "status": "succeeded",
            "shot_id": shot_id,
            "artifact_ref": str(target),
            "model": "unit-test-model",
        }

    monkeypatch.setattr(
        storyboard_regeneration,
        "generate_storyboard",
        partially_failing_tool,
    )

    with pytest.raises(
        RejectedStoryboardRegenerationError,
        match="shot_3",
    ):
        asyncio.run(
            regenerate_rejected_storyboards(
                initial.project_id,
                state_dir=state_dir,
            )
        )

    restored = load_project_state(
        initial.project_id,
        state_dir=state_dir,
    )

    assert "--revised.jpeg" in (
        restored.storyboard_refs["shot_2"].local_path
        or ""
    )
    assert "shot_2" not in restored.storyboard_reviews
    assert (
        restored.storyboard_reviews[
            "shot_3"
        ].decision
        is ReviewDecision.REJECTED
    )
    assert restored.approved_shot_ids == ["shot_1"]
    assert restored.approval_status is ApprovalStatus.PARTIAL
    assert restored.stage is ProjectStage.STORYBOARDS_READY
    assert restored.last_error is not None
    assert "shot_3" in restored.last_error


def test_regeneration_requires_rejected_storyboards(
    tmp_path: Path,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"

    ready_without_reviews = ProjectState(
        project_id=planned_state.project_id,
        stage=ProjectStage.STORYBOARDS_READY,
        brief=planned_state.brief,
        plan=planned_state.plan,
        storyboard_refs={
            "shot_1": "artifacts/shot_1.jpeg",
            "shot_2": "artifacts/shot_2.jpeg",
            "shot_3": "artifacts/shot_3.jpeg",
        },
    )

    save_project_state(
        ready_without_reviews,
        state_dir=state_dir,
    )

    with pytest.raises(
        RejectedStoryboardRegenerationError,
        match="没有被驳回的故事板",
    ):
        asyncio.run(
            regenerate_rejected_storyboards(
                ready_without_reviews.project_id,
                state_dir=state_dir,
            )
        )
