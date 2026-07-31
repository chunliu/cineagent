from __future__ import annotations

from pathlib import Path

from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
    ReviewDecision,
    StoryboardReview,
)
from project_store import (
    DEFAULT_STATE_DIR,
    load_project_state,
    save_project_state,
)


class StoryboardReviewError(RuntimeError):
    """故事板审核操作无效。"""


def calculate_approval_status(
    state: ProjectState,
    reviews: dict[str, StoryboardReview],
) -> ApprovalStatus:
    if state.plan is None:
        raise StoryboardReviewError(
            "项目没有 DirectorPlan"
        )

    expected_shot_ids = {
        shot.shot_id for shot in state.plan.shots
    }

    approved_shot_ids = {
        shot_id
        for shot_id, review in reviews.items()
        if review.decision is ReviewDecision.APPROVED
    }

    rejected_shot_ids = {
        shot_id
        for shot_id, review in reviews.items()
        if review.decision is ReviewDecision.REJECTED
    }

    if not reviews:
        return ApprovalStatus.PENDING

    if approved_shot_ids == expected_shot_ids:
        return ApprovalStatus.APPROVED

    if (
        rejected_shot_ids == expected_shot_ids
        and set(reviews) == expected_shot_ids
    ):
        return ApprovalStatus.REJECTED

    return ApprovalStatus.PARTIAL


def review_storyboard(
    project_id: str,
    shot_id: str,
    decision: ReviewDecision,
    reviewer_id: str,
    *,
    reason: str | None = None,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )

    if state.stage is not ProjectStage.STORYBOARDS_READY:
        raise StoryboardReviewError(
            "只有 storyboards_ready 阶段允许审核；"
            f"当前阶段={state.stage.value}"
        )

    if state.plan is None:
        raise StoryboardReviewError(
            "项目没有 DirectorPlan"
        )

    expected_shot_ids = [
        shot.shot_id for shot in state.plan.shots
    ]

    if shot_id not in expected_shot_ids:
        raise StoryboardReviewError(
            f"未知镜头：{shot_id}"
        )

    if shot_id not in state.storyboard_refs:
        raise StoryboardReviewError(
            f"镜头 {shot_id} 没有故事板"
        )

    review = StoryboardReview(
        shot_id=shot_id,
        decision=decision,
        reviewer_id=reviewer_id,
        reason=reason,
    )

    reviews = dict(state.storyboard_reviews)
    reviews[shot_id] = review

    approved_shot_ids = [
        candidate_shot_id
        for candidate_shot_id in expected_shot_ids
        if (
            candidate_shot_id in reviews
            and reviews[candidate_shot_id].decision
            is ReviewDecision.APPROVED
        )
    ]

    approval_status = calculate_approval_status(
        state,
        reviews,
    )

    candidate = state.model_copy(deep=True)
    candidate.storyboard_reviews = reviews
    candidate.approved_shot_ids = approved_shot_ids
    candidate.approval_status = approval_status
    candidate.last_error = None

    if approval_status is ApprovalStatus.APPROVED:
        candidate.stage = (
            ProjectStage.STORYBOARDS_APPROVED
        )
    else:
        candidate.stage = ProjectStage.STORYBOARDS_READY

    # model_copy(update=...) 不会自动执行完整校验，
    # 因此在保存前显式重新校验。
    validated_state = ProjectState.model_validate(
        candidate.model_dump(mode="python")
    )

    save_project_state(
        validated_state,
        state_dir=state_dir,
    )

    return validated_state
