from __future__ import annotations

import logging
from pathlib import Path

from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
)
from project_store import (
    DEFAULT_STATE_DIR,
    load_project_state,
    save_project_state,
    uses_tos_state_backend,
)
from storyboard_assets import (
    StoryboardAssetError,
    ensure_remote_storyboard,
    persist_storyboard_artifact,
    verify_storyboard_artifact,
)
from storyboard_tool import generate_storyboard
from observability import log_event, observed_operation


logger = logging.getLogger(__name__)


class StoryboardWorkflowError(RuntimeError):
    """项目级故事板工作流失败。"""


def _checkpoint(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState:
    """重新校验并持久化一个状态检查点。"""

    validated_state = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    save_project_state(
        validated_state,
        state_dir=state_dir,
    )
    return validated_state


async def generate_project_storyboards(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    force: bool = False,
) -> ProjectState:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )

    allowed_stages = {
        ProjectStage.PLAN_READY,
        ProjectStage.STORYBOARDS_READY,
    }

    if state.stage not in allowed_stages:
        raise StoryboardWorkflowError(
            "当前项目阶段不允许生成故事板："
            f"{state.stage.value}"
        )

    if state.plan is None:
        raise StoryboardWorkflowError(
            "项目没有 DirectorPlan"
        )

    # 显式重新生成会让旧审批失效。
    if force:
        state.stage = ProjectStage.PLAN_READY
        state.approval_status = ApprovalStatus.PENDING
        state.approved_shot_ids = []
        state.storyboard_reviews = {}
        state.storyboard_refs = {}
        state.last_error = None
        state = _checkpoint(state, state_dir)

    assert state.plan is not None
    continuity_anchor = state.plan.shots[0]
    storyboard_refs = dict(state.storyboard_refs)

    for shot in state.plan.shots: # type: ignore
        existing_ref = storyboard_refs.get(shot.shot_id)

        if existing_ref is not None and not force:
            try:
                if verify_storyboard_artifact(existing_ref):
                    if (
                        uses_tos_state_backend()
                        and existing_ref.tos_uri is None
                    ):
                        existing_ref = ensure_remote_storyboard(
                            state.project_id,
                            shot.shot_id,
                            existing_ref,
                        )
                        storyboard_refs[
                            shot.shot_id
                        ] = existing_ref
                    log_event(
                        logger,
                        "storyboard.reused",
                        project_id=state.project_id,
                        shot_id=shot.shot_id,
                    )
                    continue
            except StoryboardAssetError as exc:
                raise StoryboardWorkflowError(str(exc)) from exc

        log_event(
            logger,
            "storyboard.generate.started",
            project_id=state.project_id,
            shot_id=shot.shot_id,
        )

        try:
            with observed_operation(
                "cineagentv2.storyboard.generate",
                project_id=state.project_id,
                shot_id=shot.shot_id,
                force=force,
            ):
                result = await generate_storyboard(
                    project_id=state.project_id,
                    shot=shot.model_dump(mode="json"),
                    brief=state.brief.model_dump(mode="json"),
                    continuity_anchor=(
                        continuity_anchor.model_dump(
                            mode="json"
                        )
                    ),
                    force=force,
                    content_locale=state.content_locale,
                )
        except Exception as exc:
            state.stage = ProjectStage.PLAN_READY
            state.storyboard_refs = storyboard_refs
            state.last_error = (
                f"{shot.shot_id}: {exc}"
            )
            _checkpoint(state, state_dir)

            raise StoryboardWorkflowError(
                "故事板生成中断："
                f"shot_id={shot.shot_id}, error={exc}"
            ) from exc

        try:
            artifact_ref = persist_storyboard_artifact(
                state.project_id,
                shot.shot_id,
                result["artifact_ref"],
            )
        except StoryboardAssetError as exc:
            state.stage = ProjectStage.PLAN_READY
            state.storyboard_refs = storyboard_refs
            state.last_error = f"{shot.shot_id}: {exc}"
            _checkpoint(state, state_dir)
            raise StoryboardWorkflowError(str(exc)) from exc
        storyboard_refs[shot.shot_id] = artifact_ref

        # 每成功一张立即保存，支持断点恢复。
        state.stage = ProjectStage.PLAN_READY
        state.storyboard_refs = storyboard_refs
        state.last_error = None
        state = _checkpoint(state, state_dir)

        log_event(
            logger,
            "storyboard.generate.completed",
            project_id=state.project_id,
            shot_id=shot.shot_id,
            status=result["status"],
        )

    expected_shot_ids = {
        shot.shot_id for shot in state.plan.shots # type: ignore
    }
    actual_shot_ids = set(storyboard_refs)

    if actual_shot_ids != expected_shot_ids:
        missing = sorted(
            expected_shot_ids - actual_shot_ids
        )
        raise StoryboardWorkflowError(
            f"故事板尚未完整生成：missing={missing}"
        )

    unavailable = []
    for shot_id, artifact in storyboard_refs.items():
        try:
            available = verify_storyboard_artifact(artifact)
        except StoryboardAssetError:
            available = False
        if not available:
            unavailable.append(shot_id)
    if unavailable:
        raise StoryboardWorkflowError(
            "故事板引用不可用："
            f"{unavailable}"
        )

    state.stage = ProjectStage.STORYBOARDS_READY
    state.approval_status = ApprovalStatus.PENDING
    state.approved_shot_ids = []
    state.storyboard_reviews = {}
    state.storyboard_refs = storyboard_refs
    state.last_error = None

    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "storyboards.ready",
        project_id=checkpoint.project_id,
        stage=checkpoint.stage.value,
        storyboard_count=len(checkpoint.storyboard_refs),
    )
    return checkpoint
