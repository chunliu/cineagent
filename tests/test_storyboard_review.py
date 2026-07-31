from pathlib import Path

import pytest

from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
    ReviewDecision,
)
from project_store import (
    load_project_state,
    save_project_state,
)
from storyboard_review import (
    StoryboardReviewError,
    review_storyboard,
)


def make_review_ready_state(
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
    )


def test_approve_and_reject_are_persisted(
    tmp_path: Path,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    initial = make_review_ready_state(planned_state)

    save_project_state(
        initial,
        state_dir=state_dir,
    )

    review_storyboard(
        initial.project_id,
        "shot_1",
        ReviewDecision.APPROVED,
        "learning_user",
        state_dir=state_dir,
    )
    result = review_storyboard(
        initial.project_id,
        "shot_2",
        ReviewDecision.REJECTED,
        "learning_user",
        reason="倒影看起来像第二个实体人物",
        state_dir=state_dir,
    )

    restored = load_project_state(
        initial.project_id,
        state_dir=state_dir,
    )

    assert result.approval_status is ApprovalStatus.PARTIAL
    assert restored.approval_status is ApprovalStatus.PARTIAL
    assert restored.stage is ProjectStage.STORYBOARDS_READY
    assert restored.approved_shot_ids == ["shot_1"]
    assert (
        restored.storyboard_reviews["shot_2"].reason
        == "倒影看起来像第二个实体人物"
    )


def test_all_approved_advances_project_stage(
    tmp_path: Path,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    initial = make_review_ready_state(planned_state)

    save_project_state(
        initial,
        state_dir=state_dir,
    )

    for shot_id in ["shot_1", "shot_2", "shot_3"]:
        result = review_storyboard(
            initial.project_id,
            shot_id,
            ReviewDecision.APPROVED,
            "learning_user",
            state_dir=state_dir,
        )

    assert result.approval_status is ApprovalStatus.APPROVED
    assert result.stage is ProjectStage.STORYBOARDS_APPROVED
    assert result.approved_shot_ids == [
        "shot_1",
        "shot_2",
        "shot_3",
    ]


def test_cannot_review_before_storyboards_ready(
    tmp_path: Path,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"

    save_project_state(
        planned_state,
        state_dir=state_dir,
    )

    with pytest.raises(
        StoryboardReviewError,
        match="只有 storyboards_ready 阶段允许审核",
    ):
        review_storyboard(
            planned_state.project_id,
            "shot_1",
            ReviewDecision.APPROVED,
            "learning_user",
            state_dir=state_dir,
        )
