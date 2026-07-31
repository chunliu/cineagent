from __future__ import annotations

import json
import logging
import os
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from assembly_workflow import (
    DEFAULT_WORKER_PATH,
    PROJECT_TOS_PREFIX,
    project_tos_mount_path,
    project_user_session_id,
)
from domain_models import (
    AssemblyTaskError,
    AssemblyTaskStatus,
    ProjectStage,
    ProjectState,
    StoredArtifactRef,
    VideoArchiveTaskRecord,
    VideoTaskStatus,
)
from observability import log_event, observed_operation
from project_store import (
    DEFAULT_STATE_DIR,
    load_project_state,
    save_project_state,
)
from sandbox_command_client import (
    AsyncCommandResult,
    AsyncCommandStatus,
    SandboxCommandClient,
    SandboxCommandError,
)
from tos_assets import (
    TosAssetError,
    delete_tos_object_if_exists,
    parse_tos_uri,
    publish_project_worker,
    verify_tos_object,
    write_tos_json_object,
)


logger = logging.getLogger(__name__)
CLIP_PATH_RE = re.compile(
    r"^clips/shot_[1-3]-[0-9a-f]{16}\.mp4$"
)
FRAME_PATH_RE = re.compile(
    r"^last-frames/shot_[1-3]-[0-9a-f]{16}"
    r"\.(?:jpg|png|webp)$"
)


class VideoArchiveWorkflowError(RuntimeError):
    """Sandbox 视频归档工作流失败。"""


def _sandbox_task_not_found(error: SandboxCommandError) -> bool:
    message = str(error).lower()
    return (
        error.error_code in {"NotFound", "ResourceNotFound"}
        or ("404" in message and "not found" in message)
    )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _required_tool_id(tool_id: str | None) -> str:
    resolved = tool_id or os.getenv(
        "AGENTKIT_MEDIA_SANDBOX_TOOL_ID"
    )
    if not resolved:
        raise VideoArchiveWorkflowError(
            "未配置 AGENTKIT_MEDIA_SANDBOX_TOOL_ID"
        )
    return resolved


def _checkpoint(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState:
    validated = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    save_project_state(validated, state_dir=state_dir)
    return validated


def _load_archivable_project(
    project_id: str,
    shot_id: str,
    state_dir: str | Path,
) -> tuple[ProjectState, int]:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    if state.stage not in {
        ProjectStage.STORYBOARDS_APPROVED,
        ProjectStage.VIDEOS_SUBMITTED,
    }:
        raise VideoArchiveWorkflowError(
            "当前项目阶段不允许归档视频产物："
            f"{state.stage.value}"
        )
    if state.plan is None:
        raise VideoArchiveWorkflowError(
            "项目没有 DirectorPlan"
        )
    shot = next(
        (
            item
            for item in state.plan.shots
            if item.shot_id == shot_id
        ),
        None,
    )
    if shot is None:
        raise VideoArchiveWorkflowError(
            f"项目中不存在镜头：{shot_id}"
        )
    task = state.video_tasks.get(shot_id)
    if (
        task is None
        or task.status is not VideoTaskStatus.SUCCEEDED
        or not task.video_url
        or not task.last_frame_url
    ):
        raise VideoArchiveWorkflowError(
            "只有包含完整输出的 succeeded 视频任务"
            "才能提交 Sandbox 归档"
        )
    return state, shot.duration_seconds


def _archive_status(
    status: AsyncCommandStatus,
) -> AssemblyTaskStatus:
    return {
        AsyncCommandStatus.RUNNING: AssemblyTaskStatus.RUNNING,
        AsyncCommandStatus.SUCCEEDED: AssemblyTaskStatus.SUCCEEDED,
        AsyncCommandStatus.FAILED: AssemblyTaskStatus.FAILED,
        AsyncCommandStatus.UNKNOWN: AssemblyTaskStatus.UNKNOWN,
    }[status]


def _job_relative_path(
    shot_id: str,
    task_id: str,
) -> str:
    return f"archive-jobs/{shot_id}-{task_id}.json"


def build_archive_command(
    project_id: str,
    worker_path: str,
    job_path: str,
) -> str:
    return shlex.join(
        [
            "python3",
            worker_path,
            "archive",
            project_id,
            "--job",
            job_path,
        ]
    )


def _safe_failure_message(output: str | None) -> str:
    if not output:
        return "Sandbox 视频归档任务失败"
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        return "Sandbox 视频归档任务失败"
    error = payload.get("error")
    if not isinstance(error, str) or not error:
        return "Sandbox 视频归档任务失败"
    return error[:1000]


def parse_archive_result(
    project_id: str,
    shot_id: str,
    output: str | None,
) -> dict:
    if not output:
        raise VideoArchiveWorkflowError(
            "Sandbox 归档任务没有返回结果"
        )
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise VideoArchiveWorkflowError(
            "Sandbox 归档任务返回了无效 JSON"
        ) from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or payload.get("status") != "succeeded"
        or payload.get("project_id") != project_id
        or payload.get("shot_id") != shot_id
    ):
        raise VideoArchiveWorkflowError(
            "Sandbox 归档任务结果标识无效"
        )
    clip = payload.get("clip")
    frame = payload.get("last_frame")
    if not isinstance(clip, dict) or not isinstance(frame, dict):
        raise VideoArchiveWorkflowError(
            "Sandbox 归档任务缺少输出信息"
        )
    if not CLIP_PATH_RE.fullmatch(str(clip.get("path", ""))):
        raise VideoArchiveWorkflowError(
            "Sandbox 返回了非法视频路径"
        )
    if not FRAME_PATH_RE.fullmatch(
        str(frame.get("path", ""))
    ):
        raise VideoArchiveWorkflowError(
            "Sandbox 返回了非法尾帧路径"
        )
    for item, label in ((clip, "视频"), (frame, "尾帧")):
        sha256 = item.get("sha256")
        size_bytes = item.get("size_bytes")
        content_type = item.get("content_type")
        if (
            not isinstance(sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", sha256) is None
            or not isinstance(size_bytes, int)
            or size_bytes <= 0
            or not isinstance(content_type, str)
            or not content_type
        ):
            raise VideoArchiveWorkflowError(
                f"Sandbox 返回的{label}元数据无效"
            )
        if sha256[:16] not in item["path"]:
            raise VideoArchiveWorkflowError(
                f"Sandbox 返回的{label}路径与哈希不一致"
            )
    return payload


def submit_video_archive(
    project_id: str,
    shot_id: str,
    *,
    confirm_sandbox_cost: bool,
    tool_id: str | None = None,
    worker_source: str | Path = DEFAULT_WORKER_PATH,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    client: SandboxCommandClient | None = None,
) -> ProjectState:
    if not confirm_sandbox_cost:
        raise VideoArchiveWorkflowError(
            "Sandbox 下载与校验会占用计算资源；"
            "请显式确认 confirm_sandbox_cost"
        )
    state, expected_duration = _load_archivable_project(
        project_id,
        shot_id,
        state_dir,
    )
    if (
        shot_id in state.clip_refs
        and shot_id in state.last_frame_refs
    ):
        raise VideoArchiveWorkflowError(
            f"{shot_id} 的媒体产物已经归档"
        )
    existing = state.archive_tasks.get(shot_id)
    if existing is not None and existing.status in {
        AssemblyTaskStatus.QUEUED,
        AssemblyTaskStatus.RUNNING,
        AssemblyTaskStatus.UNKNOWN,
        AssemblyTaskStatus.SUCCEEDED,
    }:
        raise VideoArchiveWorkflowError(
            "镜头已存在不可重复提交的归档任务："
            f"status={existing.status.value}"
        )

    resolved_tool_id = _required_tool_id(tool_id)
    task_id = uuid4().hex
    job_path = _job_relative_path(shot_id, task_id)
    project_prefix = PROJECT_TOS_PREFIX.format(
        project_id=project_id
    )
    job_key = project_prefix + job_path
    video_task = state.video_tasks[shot_id]

    with observed_operation(
        "cineagentv2.video.archive.prepare",
        project_id=project_id,
        shot_id=shot_id,
        tool_id=resolved_tool_id,
    ):
        worker = publish_project_worker(
            project_id,
            worker_source,
        )
        if not worker.key.startswith(project_prefix):
            raise VideoArchiveWorkflowError(
                "Sandbox Worker 不属于当前项目"
            )
        worker_path = worker.key.removeprefix(
            project_prefix
        )
        write_tos_json_object(
            job_key,
            {
                "schema_version": 1,
                "project_id": project_id,
                "shot_id": shot_id,
                "expected_duration_seconds": expected_duration,
                "video_url": video_task.video_url,
                "last_frame_url": video_task.last_frame_url,
            },
            max_bytes=64 * 1024,
            metadata={
                "cineagent-project-id": project_id,
                "cineagent-shot-id": shot_id,
            },
            artifact_kind="video-archive-job",
            forbid_overwrite=True,
        )

    now = _utc_now()
    state.archive_tasks[shot_id] = VideoArchiveTaskRecord(
        shot_id=shot_id,
        tool_id=resolved_tool_id,
        user_session_id=project_user_session_id(project_id),
        task_id=task_id,
        worker_path=worker_path,
        job_path=job_path,
        status=AssemblyTaskStatus.QUEUED,
        submitted_at=now,
        updated_at=now,
    )
    state.last_error = None
    state = _checkpoint(state, state_dir)

    owns_client = client is None
    command_client = client or SandboxCommandClient(
        region=os.getenv(
            "AGENTKIT_SANDBOX_REGION",
            "cn-beijing",
        )
    )
    try:
        with observed_operation(
            "cineagentv2.video.archive.sandbox.submit",
            project_id=project_id,
            shot_id=shot_id,
            tool_id=resolved_tool_id,
            task_id=task_id,
        ):
            bucket = os.environ.get("TOS_BUCKET")
            if not bucket:
                raise VideoArchiveWorkflowError(
                    "未配置 TOS_BUCKET"
                )
            command_client.ensure_tos_session(
                tool_id=resolved_tool_id,
                user_session_id=project_user_session_id(
                    project_id
                ),
                bucket_name=bucket,
                bucket_path=project_tos_mount_path(
                    project_id
                ),
                ttl_seconds=3600,
            )
            submitted = command_client.submit(
                tool_id=resolved_tool_id,
                user_session_id=project_user_session_id(
                    project_id
                ),
                task_id=task_id,
                command=build_archive_command(
                    project_id,
                    worker_path,
                    job_path,
                ),
                exec_dir="/home/gem/workspace",
                ttl_seconds=3600,
            )
    except SandboxCommandError as exc:
        latest = load_project_state(
            project_id,
            state_dir=state_dir,
        )
        latest.archive_tasks[shot_id] = (
            latest.archive_tasks[shot_id].model_copy(
                update={
                    "status": AssemblyTaskStatus.UNKNOWN,
                    "updated_at": _utc_now(),
                }
            )
        )
        latest.last_error = (
            "Sandbox 归档提交结果不确定，请刷新任务"
        )
        _checkpoint(latest, state_dir)
        raise VideoArchiveWorkflowError(
            "Sandbox 归档提交结果不确定，请刷新任务"
        ) from exc
    finally:
        if owns_client:
            command_client.close()

    latest = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    if submitted.task_id != task_id:
        latest.archive_tasks[shot_id] = (
            latest.archive_tasks[shot_id].model_copy(
                update={"task_id": submitted.task_id}
            )
        )
    status = _archive_status(submitted.status)
    if status is AssemblyTaskStatus.SUCCEEDED:
        # 极短任务也统一通过结果应用逻辑落盘。
        return _apply_archive_result(
            latest,
            shot_id,
            submitted,
            state_dir,
        )
    error = (
        AssemblyTaskError(
            code="SandboxArchiveFailed",
            message=_safe_failure_message(submitted.output),
        )
        if status is AssemblyTaskStatus.FAILED
        else None
    )
    latest.archive_tasks[shot_id] = (
        latest.archive_tasks[shot_id].model_copy(
            update={
                "status": status,
                "updated_at": _utc_now(),
                "error": error,
            }
        )
    )
    latest.last_error = error.message if error else None
    checkpoint = _checkpoint(latest, state_dir)
    log_event(
        logger,
        "video.archive.submitted",
        project_id=project_id,
        shot_id=shot_id,
        task_id=submitted.task_id,
        task_status=status.value,
    )
    return checkpoint


def _apply_archive_result(
    state: ProjectState,
    shot_id: str,
    result: AsyncCommandResult,
    state_dir: str | Path,
) -> ProjectState:
    task = state.archive_tasks[shot_id]
    status = _archive_status(result.status)
    now = _utc_now()
    job_key = (
        PROJECT_TOS_PREFIX.format(
            project_id=state.project_id
        )
        + task.job_path
    )
    if status is AssemblyTaskStatus.FAILED:
        error = AssemblyTaskError(
            code="SandboxArchiveFailed",
            message=_safe_failure_message(result.output),
        )
        state.archive_tasks[shot_id] = task.model_copy(
            update={
                "status": status,
                "updated_at": now,
                "error": error,
            }
        )
        state.last_error = error.message
        delete_tos_object_if_exists(job_key)
        return _checkpoint(state, state_dir)
    if status is not AssemblyTaskStatus.SUCCEEDED:
        state.archive_tasks[shot_id] = task.model_copy(
            update={
                "status": status,
                "updated_at": now,
                "error": None,
            }
        )
        return _checkpoint(state, state_dir)

    try:
        payload = parse_archive_result(
            state.project_id,
            shot_id,
            result.output,
        )
        prefix = PROJECT_TOS_PREFIX.format(
            project_id=state.project_id
        )
        bucket = os.environ.get("TOS_BUCKET")
        if not bucket:
            raise VideoArchiveWorkflowError(
                "未配置 TOS_BUCKET"
            )
        clip = payload["clip"]
        frame = payload["last_frame"]
        for item in (clip, frame):
            verify_tos_object(
                bucket,
                prefix + item["path"],
                expected_sha256=item["sha256"],
                expected_size_bytes=item["size_bytes"],
            )
    except (VideoArchiveWorkflowError, TosAssetError):
        error = AssemblyTaskError(
            code="SandboxArchiveInvalid",
            message=(
                "Sandbox 归档产物校验失败，可以安全地重新提交"
            ),
        )
        state.archive_tasks[shot_id] = task.model_copy(
            update={
                "status": AssemblyTaskStatus.FAILED,
                "updated_at": now,
                "error": error,
            }
        )
        state.last_error = error.message
        delete_tos_object_if_exists(job_key)
        return _checkpoint(state, state_dir)

    state.clip_refs[shot_id] = StoredArtifactRef(
        local_path=None,
        tos_uri=f"tos://{bucket}/{prefix}{clip['path']}",
        sha256=clip["sha256"],
        size_bytes=clip["size_bytes"],
        content_type=clip["content_type"],
    )
    state.last_frame_refs[shot_id] = StoredArtifactRef(
        local_path=None,
        tos_uri=f"tos://{bucket}/{prefix}{frame['path']}",
        sha256=frame["sha256"],
        size_bytes=frame["size_bytes"],
        content_type=frame["content_type"],
    )
    state.archive_tasks[shot_id] = task.model_copy(
        update={
            "status": AssemblyTaskStatus.SUCCEEDED,
            "updated_at": now,
            "error": None,
        }
    )
    assert state.plan is not None
    expected_shots = {
        shot.shot_id for shot in state.plan.shots
    }
    if (
        set(state.clip_refs) == expected_shots
        and set(state.last_frame_refs) == expected_shots
        and all(
            video.status is VideoTaskStatus.SUCCEEDED
            for video in state.video_tasks.values()
        )
    ):
        state.stage = ProjectStage.VIDEOS_READY
    state.last_error = None
    delete_tos_object_if_exists(job_key)
    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "video.archive.completed",
        project_id=state.project_id,
        shot_id=shot_id,
        task_id=task.task_id,
        task_status="succeeded",
        clip_size_bytes=clip["size_bytes"],
        frame_size_bytes=frame["size_bytes"],
    )
    return checkpoint


def refresh_video_archive(
    project_id: str,
    shot_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    client: SandboxCommandClient | None = None,
) -> ProjectState:
    state, _duration = _load_archivable_project(
        project_id,
        shot_id,
        state_dir,
    )
    task = state.archive_tasks.get(shot_id)
    if task is None:
        raise VideoArchiveWorkflowError(
            f"{shot_id} 尚未提交 Sandbox 归档任务"
        )
    if task.status is AssemblyTaskStatus.SUCCEEDED:
        return state

    owns_client = client is None
    command_client = client or SandboxCommandClient(
        region=os.getenv(
            "AGENTKIT_SANDBOX_REGION",
            "cn-beijing",
        )
    )
    try:
        with observed_operation(
            "cineagentv2.video.archive.sandbox.view",
            project_id=project_id,
            shot_id=shot_id,
            tool_id=task.tool_id,
            task_id=task.task_id,
        ):
            result = command_client.view(
                tool_id=task.tool_id,
                user_session_id=task.user_session_id,
                task_id=task.task_id,
            )
    except SandboxCommandError as exc:
        if (
            task.status is AssemblyTaskStatus.UNKNOWN
            and _sandbox_task_not_found(exc)
        ):
            latest = load_project_state(
                project_id,
                state_dir=state_dir,
            )
            error = AssemblyTaskError(
                code="SandboxTaskNotFound",
                message=(
                    "Sandbox 中不存在该归档任务，"
                    "可以安全地重新提交"
                ),
            )
            latest.archive_tasks[shot_id] = (
                latest.archive_tasks[shot_id].model_copy(
                    update={
                        "status": AssemblyTaskStatus.FAILED,
                        "updated_at": _utc_now(),
                        "error": error,
                    }
                )
            )
            latest.last_error = error.message
            return _checkpoint(latest, state_dir)
        raise VideoArchiveWorkflowError(
            "查询 Sandbox 归档任务失败"
        ) from exc
    finally:
        if owns_client:
            command_client.close()

    latest = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    return _apply_archive_result(
        latest,
        shot_id,
        result,
        state_dir,
    )
