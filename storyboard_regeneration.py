from __future__ import annotations

from hashlib import sha256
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
from storyboard_review import calculate_approval_status
from storyboard_tool import generate_storyboard
from storyboard_assets import persist_storyboard_artifact


class RejectedStoryboardRegenerationError(
    RuntimeError
):
    """选择性重生成被驳回故事板失败。"""


def build_revision_id(
    review: StoryboardReview,
) -> str:
    """同一条审核记录稳定映射到同一个 revision_id。"""

    review_payload = review.model_dump_json()
    digest = sha256(
        review_payload.encode("utf-8")
    ).hexdigest()[:12]

    return f"review-{digest}"


def _checkpoint(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState:
    validated_state = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    save_project_state(
        validated_state,
        state_dir=state_dir,
    )
    return validated_state


def _sync_review_summary(
    state: ProjectState,
) -> None:
    if state.plan is None:
        raise RejectedStoryboardRegenerationError(
            "项目没有 DirectorPlan"
        )

    shot_order = [
        shot.shot_id for shot in state.plan.shots
    ]

    state.approved_shot_ids = [
        shot_id
        for shot_id in shot_order
        if (
            shot_id in state.storyboard_reviews
            and state.storyboard_reviews[
                shot_id
            ].decision
            is ReviewDecision.APPROVED
        )
    ]

    state.approval_status = calculate_approval_status(
        state,
        state.storyboard_reviews,
    )

    if state.approval_status is ApprovalStatus.APPROVED:
        state.stage = (
            ProjectStage.STORYBOARDS_APPROVED
        )
    else:
        state.stage = ProjectStage.STORYBOARDS_READY


async def regenerate_rejected_storyboards(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )

    if state.stage is not ProjectStage.STORYBOARDS_READY:
        raise RejectedStoryboardRegenerationError(
            "只有 storyboards_ready 阶段允许"
            "重新生成被驳回故事板；"
            f"当前阶段={state.stage.value}"
        )

    if state.plan is None:
        raise RejectedStoryboardRegenerationError(
            "项目没有 DirectorPlan"
        )

    rejected_items = []

    for shot in state.plan.shots:
        review = state.storyboard_reviews.get(
            shot.shot_id
        )

        if (
            review is not None
            and review.decision
            is ReviewDecision.REJECTED
        ):
            rejected_items.append((shot, review))

    if not rejected_items:
        raise RejectedStoryboardRegenerationError(
            "项目中没有被驳回的故事板"
        )

    continuity_anchor = state.plan.shots[0]

    for shot, review in rejected_items:
        if not review.reason:
            raise RejectedStoryboardRegenerationError(
                f"{shot.shot_id} 缺少驳回原因"
            )

        revision_id = build_revision_id(review)

        try:
            result = await generate_storyboard(
                project_id=state.project_id,
                shot=shot.model_dump(mode="json"),
                brief=state.brief.model_dump(
                    mode="json"
                ),
                continuity_anchor=(
                    continuity_anchor.model_dump(
                        mode="json"
                    )
                ),
                revision_feedback=review.reason,
                revision_id=revision_id,
                content_locale=state.content_locale,
            )

            if result.get("shot_id") != shot.shot_id:
                raise RejectedStoryboardRegenerationError(
                    "Tool 返回了错误的 shot_id："
                    f"expected={shot.shot_id}, "
                    f"actual={result.get('shot_id')}"
                )

            local_artifact_ref = result.get("artifact_ref")
            if (
                not isinstance(local_artifact_ref, str)
                or not local_artifact_ref
            ):
                raise RejectedStoryboardRegenerationError(
                    f"{shot.shot_id} 没有有效的 "
                    "artifact_ref"
                )
            artifact_ref = persist_storyboard_artifact(
                state.project_id,
                shot.shot_id,
                local_artifact_ref,
            )
        except Exception as exc:
            failed_state = state.model_copy(deep=True)
            failed_state.last_error = (
                f"{shot.shot_id}: {exc}"
            )
            _checkpoint(failed_state, state_dir)

            raise RejectedStoryboardRegenerationError(
                "重新生成被驳回故事板失败："
                f"shot_id={shot.shot_id}, "
                f"error={exc}"
            ) from exc

        candidate = state.model_copy(deep=True)

        storyboard_refs = dict(
            candidate.storyboard_refs
        )
        storyboard_refs[shot.shot_id] = artifact_ref
        candidate.storyboard_refs = storyboard_refs

        # 新故事板尚未审核，因此删除旧的 rejected 记录。
        reviews = dict(candidate.storyboard_reviews)
        reviews.pop(shot.shot_id, None)
        candidate.storyboard_reviews = reviews

        candidate.last_error = None
        _sync_review_summary(candidate)

        # 每成功一张立即保存，支持断点恢复。
        state = _checkpoint(candidate, state_dir)

    return state
