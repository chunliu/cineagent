from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from domain_models import (
    ApprovalStatus,
    ProjectStage,
    ProjectState,
    VideoTaskStatus,
)
from project_store import (
    DEFAULT_STATE_DIR,
    load_project_state,
    save_project_state,
)
from tos_assets import (
    TosObjectRef,
    create_presigned_get_url,
    parse_tos_uri,
    verify_tos_object,
)
from storyboard_assets import (
    StoryboardAssetError,
    ensure_remote_storyboard,
)
from video_tool import (
    VideoToolError,
    get_video_model_name,
    get_video_task,
    submit_video_task,
)
from observability import log_event, observed_operation


logger = logging.getLogger(__name__)


class VideoWorkflowError(RuntimeError):
    """项目级视频任务工作流失败。"""


@dataclass(frozen=True)
class SubmissionAsset:
    role: Literal["first_frame", "last_frame"]
    source: Literal[
        "approved_storyboard",
        "previous_shot_last_frame",
    ]
    bucket: str
    object_key: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class VideoSubmissionPreview:
    project_id: str
    shot_id: str
    model: str
    mode: Literal["first_frame", "first_last_frame"]
    duration_seconds: int
    aspect_ratio: Literal["16:9"]
    inputs: tuple[SubmissionAsset, ...]
    previous_shot_id: str | None
    cost_confirmed: bool = False


def _checkpoint(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState:
    validated = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    save_project_state(validated, state_dir=state_dir)
    return validated


def _load_approved_project(
    project_id: str,
    state_dir: str | Path,
) -> ProjectState:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )

    if state.stage not in {
        ProjectStage.STORYBOARDS_APPROVED,
        ProjectStage.VIDEOS_SUBMITTED,
    }:
        raise VideoWorkflowError(
            "当前项目阶段不允许处理视频任务："
            f"{state.stage.value}"
        )

    if (
        state.approval_status
        is not ApprovalStatus.APPROVED
    ):
        raise VideoWorkflowError(
            "提交视频任务前必须批准全部故事板"
        )

    if state.plan is None:
        raise VideoWorkflowError(
            "项目没有 DirectorPlan"
        )

    return state


def _find_shot(state: ProjectState, shot_id: str):
    assert state.plan is not None
    for shot in state.plan.shots:
        if shot.shot_id == shot_id:
            return shot

    raise VideoWorkflowError(
        f"项目中不存在镜头: {shot_id}"
    )


def _shot_position(
    state: ProjectState,
    shot_id: str,
) -> int:
    assert state.plan is not None
    for index, shot in enumerate(state.plan.shots):
        if shot.shot_id == shot_id:
            return index

    raise VideoWorkflowError(
        f"项目中不存在镜头: {shot_id}"
    )


def _validate_previous_shots(
    state: ProjectState,
    current_position: int,
) -> None:
    assert state.plan is not None

    for previous_shot in state.plan.shots[:current_position]:
        previous_shot_id = previous_shot.shot_id
        previous_task = state.video_tasks.get(
            previous_shot_id
        )
        if (
            previous_task is None
            or previous_task.status
            is not VideoTaskStatus.SUCCEEDED
        ):
            raise VideoWorkflowError(
                "必须按镜头顺序提交；前序视频任务尚未成功："
                f"shot_id={previous_shot_id}"
            )

        if previous_shot_id not in state.clip_refs:
            raise VideoWorkflowError(
                "前序视频尚未归档："
                f"shot_id={previous_shot_id}"
            )

        if previous_shot_id not in state.last_frame_refs:
            raise VideoWorkflowError(
                "前序视频尾帧尚未归档："
                f"shot_id={previous_shot_id}"
            )


def publish_project_storyboard(
    project_id: str,
    shot_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> TosObjectRef:
    state = _load_approved_project(
        project_id,
        state_dir,
    )
    _find_shot(state, shot_id)

    storyboard_ref = state.storyboard_refs.get(shot_id)
    if storyboard_ref is None:
        raise VideoWorkflowError(
            f"镜头没有故事板引用: {shot_id}"
        )

    try:
        remote_ref = ensure_remote_storyboard(
            state.project_id,
            shot_id,
            storyboard_ref,
        )
        if remote_ref != storyboard_ref:
            state.storyboard_refs[shot_id] = remote_ref
            _checkpoint(state, state_dir)
        assert remote_ref.tos_uri is not None
        assert remote_ref.sha256 is not None
        assert remote_ref.size_bytes is not None
        bucket, key = parse_tos_uri(remote_ref.tos_uri)
        return TosObjectRef(
            bucket=bucket,
            key=key,
            sha256=remote_ref.sha256,
            size_bytes=remote_ref.size_bytes,
            reused=True,
        )
    except StoryboardAssetError as exc:
        raise VideoWorkflowError(
            "发布故事板失败："
            f"shot_id={shot_id}, error={exc}"
        ) from exc


def prepare_project_video_submission(
    project_id: str,
    shot_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> VideoSubmissionPreview:
    state = _load_approved_project(
        project_id,
        state_dir,
    )
    shot = _find_shot(state, shot_id)
    current_position = _shot_position(
        state,
        shot_id,
    )

    existing_task = state.video_tasks.get(shot_id)
    if existing_task is not None:
        raise VideoWorkflowError(
            "该镜头已经存在视频任务，拒绝重复提交："
            f"shot_id={shot_id}, "
            f"task_id={existing_task.task_id}"
        )

    _validate_previous_shots(
        state,
        current_position,
    )

    storyboard_asset = publish_project_storyboard(
        project_id,
        shot_id,
        state_dir=state_dir,
    )
    # publish_project_storyboard 可能迁移了旧的本地引用并推进
    # state_version；后续逻辑必须基于最新远端状态继续。
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )

    if current_position == 0:
        inputs = (
            SubmissionAsset(
                role="first_frame",
                source="approved_storyboard",
                bucket=storyboard_asset.bucket,
                object_key=storyboard_asset.key,
                sha256=storyboard_asset.sha256,
                size_bytes=storyboard_asset.size_bytes,
            ),
        )
        mode: Literal[
            "first_frame",
            "first_last_frame",
        ] = "first_frame"
        previous_shot_id = None
    else:
        assert state.plan is not None
        previous_shot_id = state.plan.shots[
            current_position - 1
        ].shot_id
        previous_frame = state.last_frame_refs[
            previous_shot_id
        ]
        previous_bucket, previous_key = parse_tos_uri(
            previous_frame.tos_uri
        )
        if previous_bucket != storyboard_asset.bucket:
            raise VideoWorkflowError(
                "前序尾帧与当前故事板不在同一 TOS Bucket"
            )

        try:
            verify_tos_object(
                previous_bucket,
                previous_key,
                expected_sha256=previous_frame.sha256,
                expected_size_bytes=(
                    previous_frame.size_bytes
                ),
            )
        except Exception as exc:
            raise VideoWorkflowError(
                "前序尾帧 TOS 对象不可用："
                f"{exc}"
            ) from exc

        inputs = (
            SubmissionAsset(
                role="first_frame",
                source="previous_shot_last_frame",
                bucket=previous_bucket,
                object_key=previous_key,
                sha256=previous_frame.sha256,
                size_bytes=previous_frame.size_bytes,
            ),
            SubmissionAsset(
                role="last_frame",
                source="approved_storyboard",
                bucket=storyboard_asset.bucket,
                object_key=storyboard_asset.key,
                sha256=storyboard_asset.sha256,
                size_bytes=storyboard_asset.size_bytes,
            ),
        )
        mode = "first_last_frame"

    try:
        model = get_video_model_name()
    except VideoToolError as exc:
        raise VideoWorkflowError(str(exc)) from exc

    return VideoSubmissionPreview(
        project_id=state.project_id,
        shot_id=shot.shot_id,
        model=model,
        mode=mode,
        duration_seconds=shot.duration_seconds,
        aspect_ratio="16:9",
        inputs=inputs,
        previous_shot_id=previous_shot_id,
    )


def submit_project_video_task(
    project_id: str,
    shot_id: str,
    *,
    confirm_cost: bool,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    if not confirm_cost:
        raise VideoWorkflowError(
            "真实视频生成会产生费用；"
            "请显式传入 --confirm-cost"
        )

    state = _load_approved_project(
        project_id,
        state_dir,
    )
    log_event(
        logger,
        "video.submit.started",
        project_id=state.project_id,
        shot_id=shot_id,
        stage=state.stage.value,
    )
    shot = _find_shot(state, shot_id)
    preview = prepare_project_video_submission(
        project_id,
        shot_id,
        state_dir=state_dir,
    )
    state = _load_approved_project(
        project_id,
        state_dir,
    )
    signed_urls = {
        item.role: create_presigned_get_url(
            item.object_key
        )
        for item in preview.inputs
    }

    try:
        with observed_operation(
            "cineagentv2.video.submit",
            project_id=state.project_id,
            shot_id=shot_id,
            model=preview.model,
        ):
            task = submit_video_task(
                shot,
                signed_urls["first_frame"],
                signed_urls.get("last_frame"),
                state.content_locale,
            )
    except VideoToolError as exc:
        state.last_error = f"{shot_id}: {exc}"
        _checkpoint(state, state_dir)
        raise VideoWorkflowError(str(exc)) from exc

    state.video_tasks[shot_id] = task
    expected_shot_ids = {
        item.shot_id for item in state.plan.shots
    }
    if set(state.video_tasks) == expected_shot_ids:
        state.stage = ProjectStage.VIDEOS_SUBMITTED

    state.last_error = None
    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "video.submit.accepted",
        project_id=checkpoint.project_id,
        shot_id=shot_id,
        task_id=task.task_id,
        task_status=task.status.value,
        stage=checkpoint.stage.value,
    )
    return checkpoint


def refresh_project_video_task(
    project_id: str,
    shot_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    state = _load_approved_project(
        project_id,
        state_dir,
    )
    _find_shot(state, shot_id)

    existing_task = state.video_tasks.get(shot_id)
    if existing_task is None:
        raise VideoWorkflowError(
            f"镜头尚未提交视频任务: {shot_id}"
        )

    try:
        with observed_operation(
            "cineagentv2.video.view",
            project_id=state.project_id,
            shot_id=shot_id,
            task_id=existing_task.task_id,
        ):
            refreshed_task = get_video_task(existing_task)
    except VideoToolError as exc:
        state.last_error = f"{shot_id}: {exc}"
        _checkpoint(state, state_dir)
        raise VideoWorkflowError(str(exc)) from exc

    state.video_tasks[shot_id] = refreshed_task
    state.last_error = None
    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "video.refresh.completed",
        project_id=checkpoint.project_id,
        shot_id=shot_id,
        task_id=refreshed_task.task_id,
        task_status=refreshed_task.status.value,
        stage=checkpoint.stage.value,
    )
    return checkpoint


def retry_failed_project_video_task(
    project_id: str,
    shot_id: str,
    *,
    confirm_cost: bool,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    """仅对已明确 failed 的任务执行一次人工确认后的重试。"""

    state = _load_approved_project(project_id, state_dir)
    _find_shot(state, shot_id)
    failed_task = state.video_tasks.get(shot_id)
    if (
        failed_task is None
        or failed_task.status is not VideoTaskStatus.FAILED
    ):
        raise VideoWorkflowError(
            "只有状态明确为 failed 的视频任务才能重试"
        )

    state.video_tasks.pop(shot_id)
    if state.stage is ProjectStage.VIDEOS_SUBMITTED:
        state.stage = ProjectStage.STORYBOARDS_APPROVED
    state.last_error = None
    _checkpoint(state, state_dir)
    try:
        return submit_project_video_task(
            project_id,
            shot_id,
            confirm_cost=confirm_cost,
            state_dir=state_dir,
        )
    except Exception:
        restored = load_project_state(
            project_id,
            state_dir=state_dir,
        )
        restored.video_tasks[shot_id] = failed_task
        if (
            set(restored.video_tasks)
            == {
                shot.shot_id
                for shot in restored.plan.shots
            }
        ):
            restored.stage = ProjectStage.VIDEOS_SUBMITTED
        _checkpoint(restored, state_dir)
        raise
