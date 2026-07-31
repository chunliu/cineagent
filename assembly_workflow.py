from __future__ import annotations

import json
import logging
import os
import re
import shlex
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

from domain_models import (
    AssemblyTaskError,
    AssemblyTaskRecord,
    AssemblyTaskStatus,
    ProjectStage,
    ProjectState,
)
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
    list_tos_object_keys,
    parse_tos_uri,
    publish_project_worker,
    read_tos_json_object_if_exists,
    verify_tos_object,
    write_tos_json_object,
)
from observability import log_event, observed_operation


DEFAULT_WORKER_PATH = Path(__file__).with_name(
    "sandbox_media_worker.py"
)
PROJECT_TOS_PREFIX = "cineagentv2/projects/{project_id}/"
SANDBOX_SESSION_LAYOUT_VERSION = "tos-v1"
logger = logging.getLogger(__name__)


class AssemblyWorkflowError(RuntimeError):
    """Project-level Sandbox assembly workflow failed."""


def _sandbox_task_not_found(error: SandboxCommandError) -> bool:
    message = str(error).lower()
    return (
        error.error_code in {"NotFound", "ResourceNotFound"}
        or ("404" in message and "not found" in message)
    )


@dataclass(frozen=True)
class AssemblyPreview:
    project_id: str
    tool_id: str
    user_session_id: str
    worker_path: str
    clip_paths: tuple[str, str, str]
    command: str


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _checkpoint(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState:
    validated = ProjectState.model_validate(
        state.model_dump(mode="python")
    )
    save_project_state(validated, state_dir=state_dir)
    return validated


def _required_tool_id(tool_id: str | None) -> str:
    resolved = tool_id or os.getenv(
        "AGENTKIT_MEDIA_SANDBOX_TOOL_ID"
    )
    if not resolved:
        raise AssemblyWorkflowError(
            "未配置 AGENTKIT_MEDIA_SANDBOX_TOOL_ID"
        )
    return resolved


def project_user_session_id(project_id: str) -> str:
    return (
        f"cineagentv2-media-{project_id.replace('_', '-')}-"
        f"{SANDBOX_SESSION_LAYOUT_VERSION}"
    )


def project_tos_mount_path(project_id: str) -> str:
    return "/" + PROJECT_TOS_PREFIX.format(
        project_id=project_id
    )


def _project_relative_path(
    project_id: str,
    tos_uri: str,
) -> tuple[str, str]:
    bucket, key = parse_tos_uri(tos_uri)
    prefix = PROJECT_TOS_PREFIX.format(project_id=project_id)
    if not key.startswith(prefix):
        raise AssemblyWorkflowError(
            "TOS 对象不属于当前项目："
            f"key={key}"
        )

    relative = PurePosixPath(key.removeprefix(prefix))
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) < 2
    ):
        raise AssemblyWorkflowError(
            f"非法项目内路径：{relative}"
        )
    return bucket, relative.as_posix()


def build_assembly_command(
    project_id: str,
    worker_path: str,
    clip_paths: Sequence[str],
) -> str:
    if len(clip_paths) != 3:
        raise AssemblyWorkflowError("拼接命令必须包含三个片段")

    arguments = [
        "python3",
        worker_path,
        "assemble",
        project_id,
    ]
    for clip_path in clip_paths:
        arguments.extend(["--input", clip_path])
    return shlex.join(arguments)


def _load_ready_project(
    project_id: str,
    state_dir: str | Path,
) -> ProjectState:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    if state.stage is not ProjectStage.VIDEOS_READY:
        raise AssemblyWorkflowError(
            "只有 videos_ready 项目可以提交拼接任务："
            f"stage={state.stage.value}"
        )
    if state.plan is None:
        raise AssemblyWorkflowError("项目没有 DirectorPlan")
    return state


def prepare_assembly(
    project_id: str,
    *,
    tool_id: str | None = None,
    worker_path: str,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> AssemblyPreview:
    state = _load_ready_project(project_id, state_dir)
    resolved_tool_id = _required_tool_id(tool_id)

    if state.assembly_task is not None:
        raise AssemblyWorkflowError(
            "项目已经存在拼接任务："
            f"task_id={state.assembly_task.task_id}, "
            f"status={state.assembly_task.status.value}"
        )

    buckets: set[str] = set()
    clip_paths: list[str] = []
    for shot in state.plan.shots:
        artifact = state.clip_refs[shot.shot_id]
        bucket, relative = _project_relative_path(
            state.project_id,
            artifact.tos_uri,
        )
        if not relative.startswith("clips/"):
            raise AssemblyWorkflowError(
                f"视频片段不在 clips/ 目录：{relative}"
            )
        verify_tos_object(
            bucket,
            PROJECT_TOS_PREFIX.format(
                project_id=state.project_id
            )
            + relative,
        )
        buckets.add(bucket)
        clip_paths.append(relative)

    if len(buckets) != 1:
        raise AssemblyWorkflowError(
            "三个视频片段必须位于同一个 TOS Bucket"
        )

    command = build_assembly_command(
        state.project_id,
        worker_path,
        clip_paths,
    )
    return AssemblyPreview(
        project_id=state.project_id,
        tool_id=resolved_tool_id,
        user_session_id=project_user_session_id(
            state.project_id
        ),
        worker_path=worker_path,
        clip_paths=tuple(clip_paths),  # type: ignore[arg-type]
        command=command,
    )


def _assembly_status(
    status: AsyncCommandStatus,
) -> AssemblyTaskStatus:
    return {
        AsyncCommandStatus.RUNNING: AssemblyTaskStatus.RUNNING,
        AsyncCommandStatus.SUCCEEDED: AssemblyTaskStatus.SUCCEEDED,
        AsyncCommandStatus.FAILED: AssemblyTaskStatus.FAILED,
        AsyncCommandStatus.UNKNOWN: AssemblyTaskStatus.UNKNOWN,
    }[status]


def submit_assembly(
    project_id: str,
    *,
    confirm_sandbox_cost: bool,
    tool_id: str | None = None,
    worker_source: str | Path = DEFAULT_WORKER_PATH,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    client: SandboxCommandClient | None = None,
) -> ProjectState:
    if not confirm_sandbox_cost:
        raise AssemblyWorkflowError(
            "Sandbox 媒体处理会占用计算资源；"
            "请显式确认 --confirm-sandbox-cost"
        )

    state = _load_ready_project(project_id, state_dir)
    log_event(
        logger,
        "assembly.submit.started",
        project_id=state.project_id,
        stage=state.stage.value,
    )
    try:
        with observed_operation(
            "cineagentv2.assembly.worker.publish",
            project_id=state.project_id,
        ):
            worker_object = publish_project_worker(
                state.project_id,
                worker_source,
            )
    except Exception as exc:
        raise AssemblyWorkflowError(
            f"发布 Sandbox Worker 失败：{exc}"
        ) from exc

    prefix = PROJECT_TOS_PREFIX.format(
        project_id=state.project_id
    )
    if not worker_object.key.startswith(prefix):
        raise AssemblyWorkflowError(
            "Worker TOS 对象不属于当前项目"
        )
    worker_relative = worker_object.key.removeprefix(prefix)

    preview = prepare_assembly(
        project_id,
        tool_id=tool_id,
        worker_path=worker_relative,
        state_dir=state_dir,
    )

    owns_client = client is None
    command_client = client or SandboxCommandClient(
        region=os.getenv("AGENTKIT_SANDBOX_REGION", "cn-beijing")
    )
    try:
        with observed_operation(
            "cineagentv2.assembly.sandbox.submit",
            project_id=state.project_id,
            tool_id=preview.tool_id,
            user_session_id=preview.user_session_id,
        ):
            bucket = next(iter({
                parse_tos_uri(ref.tos_uri)[0]
                for ref in state.clip_refs.values()
            }))
            command_client.ensure_tos_session(
                tool_id=preview.tool_id,
                user_session_id=preview.user_session_id,
                bucket_name=bucket,
                bucket_path=project_tos_mount_path(
                    state.project_id
                ),
                ttl_seconds=3600,
            )
            submitted = command_client.submit(
                tool_id=preview.tool_id,
                user_session_id=preview.user_session_id,
                command=preview.command,
                exec_dir="/home/gem/workspace",
                ttl_seconds=3600,
            )
    except SandboxCommandError as exc:
        state.last_error = str(exc)
        _checkpoint(state, state_dir)
        raise AssemblyWorkflowError(str(exc)) from exc
    finally:
        if owns_client:
            command_client.close()

    now = _utc_now()
    initial_status = _assembly_status(submitted.status)
    if initial_status is AssemblyTaskStatus.FAILED:
        error = AssemblyTaskError(
            code="SandboxSubmitFailed",
            message=submitted.output or "Sandbox 拒绝执行拼接任务",
        )
    else:
        error = None

    persisted_status = (
        AssemblyTaskStatus.RUNNING
        if initial_status is AssemblyTaskStatus.SUCCEEDED
        else initial_status
    )
    state.assembly_task = AssemblyTaskRecord(
        tool_id=preview.tool_id,
        user_session_id=preview.user_session_id,
        task_id=submitted.task_id,
        worker_path=preview.worker_path,
        status=persisted_status,
        submitted_at=now,
        updated_at=now,
        error=error,
    )
    state.last_error = error.message if error else None
    if initial_status is AssemblyTaskStatus.SUCCEEDED:
        state = apply_async_result(state, submitted)
    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "assembly.submit.accepted",
        project_id=state.project_id,
        stage=checkpoint.stage.value,
        tool_id=preview.tool_id,
        user_session_id=preview.user_session_id,
        task_id=submitted.task_id,
        task_status=checkpoint.assembly_task.status.value,
    )
    return checkpoint


def parse_worker_result(
    project_id: str,
    output: str | None,
) -> dict[str, Any]:
    if not output:
        raise AssemblyWorkflowError("Sandbox 成功响应缺少 Worker 输出")
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise AssemblyWorkflowError(
            "Sandbox Worker 返回了无效 JSON"
        ) from exc

    if not isinstance(payload, dict):
        raise AssemblyWorkflowError(
            "Sandbox Worker 输出必须是 JSON 对象"
        )
    if payload.get("status") != "succeeded":
        raise AssemblyWorkflowError(
            "Sandbox Worker 未报告 succeeded"
        )
    if payload.get("project_id") != project_id:
        raise AssemblyWorkflowError(
            "Sandbox Worker 返回了错误的 project_id"
        )

    output_info = payload.get("output")
    if not isinstance(output_info, dict):
        raise AssemblyWorkflowError("Worker 输出缺少 output")

    output_path = output_info.get("path")
    manifest_path = payload.get("manifest_path")
    sha256 = output_info.get("sha256")
    size_bytes = output_info.get("size_bytes")
    if (
        not isinstance(output_path, str)
        or not output_path.startswith("final/")
        or not output_path.endswith(".mp4")
        or not isinstance(manifest_path, str)
        or not manifest_path.startswith("final/")
        or not manifest_path.endswith(".json")
        or not isinstance(sha256, str)
        or len(sha256) != 64
        or not isinstance(size_bytes, int)
        or size_bytes < 0
    ):
        raise AssemblyWorkflowError(
            "Worker 输出清单字段不完整或非法"
        )
    if (
        ".." in PurePosixPath(output_path).parts
        or ".." in PurePosixPath(manifest_path).parts
    ):
        raise AssemblyWorkflowError("Worker 输出路径不能包含 ..")
    return payload


def apply_async_result(
    state: ProjectState,
    result: AsyncCommandResult,
) -> ProjectState:
    task = state.assembly_task
    if task is None:
        raise AssemblyWorkflowError("项目没有拼接任务")
    if result.task_id != task.task_id:
        raise AssemblyWorkflowError("异步响应 task_id 与项目状态不一致")

    now = _utc_now()
    status = _assembly_status(result.status)
    if status in {
        AssemblyTaskStatus.RUNNING,
        AssemblyTaskStatus.UNKNOWN,
    }:
        state.assembly_task = task.model_copy(
            update={"status": status, "updated_at": now}
        )
        state.last_error = None
        return state

    if status is AssemblyTaskStatus.FAILED:
        message = result.output or (
            f"Sandbox 命令失败，exit_code={result.exit_code}"
        )
        error = AssemblyTaskError(
            code="SandboxCommandFailed",
            message=message[-4000:],
        )
        state.assembly_task = task.model_copy(
            update={
                "status": AssemblyTaskStatus.FAILED,
                "updated_at": now,
                "error": error,
            }
        )
        state.last_error = error.message
        return state

    payload = parse_worker_result(
        state.project_id,
        result.output,
    )
    output_info = payload["output"]
    output_path = output_info["path"]
    manifest_path = payload["manifest_path"]
    prefix = PROJECT_TOS_PREFIX.format(
        project_id=state.project_id
    )

    first_clip = next(iter(state.clip_refs.values()))
    bucket, _ = parse_tos_uri(first_clip.tos_uri)
    actual_size_bytes = verify_tos_object(
        bucket,
        prefix + output_path,
        expected_sha256=output_info["sha256"],
        expected_size_bytes=(
            output_info["size_bytes"]
            if output_info["size_bytes"] > 0
            else None
        ),
    )
    verify_tos_object(bucket, prefix + manifest_path)
    if output_info["size_bytes"] != actual_size_bytes:
        output_info["size_bytes"] = actual_size_bytes
        write_tos_json_object(
            prefix + manifest_path,
            payload,
            artifact_kind="assembly-manifest",
        )

    state.assembly_task = task.model_copy(
        update={
            "status": AssemblyTaskStatus.SUCCEEDED,
            "updated_at": now,
            "output_path": output_path,
            "manifest_path": manifest_path,
            "output_sha256": output_info["sha256"],
            "output_size_bytes": actual_size_bytes,
            "error": None,
        }
    )
    state.final_video_ref = f"tos://{bucket}/{prefix}{output_path}"
    state.stage = ProjectStage.ASSEMBLED
    state.last_error = None
    return state


def _recover_assembly_from_tos(
    state: ProjectState,
    state_dir: str | Path,
) -> ProjectState | None:
    task = state.assembly_task
    if task is None or not state.clip_refs:
        return None

    prefix = PROJECT_TOS_PREFIX.format(
        project_id=state.project_id
    )
    final_prefix = prefix + "final/"
    manifest_keys, _next_token = list_tos_object_keys(
        prefix=final_prefix,
        max_keys=100,
    )
    candidates: list[tuple[dict[str, Any], str, int]] = []
    first_clip = next(iter(state.clip_refs.values()))
    bucket, _ = parse_tos_uri(first_clip.tos_uri)

    for manifest_key in sorted(manifest_keys):
        if not manifest_key.endswith(".json"):
            continue
        try:
            payload = read_tos_json_object_if_exists(
                manifest_key,
                require_integrity_metadata=False,
            )
            if not isinstance(payload, dict):
                continue
            payload["manifest_path"] = manifest_key.removeprefix(
                prefix
            )
            parsed = parse_worker_result(
                state.project_id,
                json.dumps(payload),
            )
            output = parsed["output"]
            output_path = output["path"]
            sha256 = output["sha256"]
            filename = PurePosixPath(output_path).name
            if (
                re.fullmatch(r"[0-9a-f]{64}", sha256) is None
                or sha256[:16] not in filename
            ):
                continue
            actual_size = verify_tos_object(
                bucket,
                prefix + output_path,
                expected_sha256=sha256,
            )
            if actual_size <= 0:
                continue
            candidates.append(
                (parsed, manifest_key, actual_size)
            )
        except (
            AssemblyWorkflowError,
            TosAssetError,
            ValueError,
        ):
            continue

    if len(candidates) != 1:
        return None

    payload, manifest_key, actual_size = candidates[0]
    output = payload["output"]
    output["size_bytes"] = actual_size
    manifest_path = manifest_key.removeprefix(prefix)
    payload["manifest_path"] = manifest_path
    write_tos_json_object(
        manifest_key,
        payload,
        artifact_kind="assembly-manifest",
    )

    now = _utc_now()
    state.assembly_task = task.model_copy(
        update={
            "status": AssemblyTaskStatus.SUCCEEDED,
            "updated_at": now,
            "output_path": output["path"],
            "manifest_path": manifest_path,
            "output_sha256": output["sha256"],
            "output_size_bytes": actual_size,
            "error": None,
        }
    )
    state.final_video_ref = (
        f"tos://{bucket}/{prefix}{output['path']}"
    )
    state.stage = ProjectStage.ASSEMBLED
    state.last_error = None
    checkpoint = _checkpoint(state, state_dir)
    log_event(
        logger,
        "assembly.recovered.from_tos",
        project_id=checkpoint.project_id,
        task_id=task.task_id,
        output_path=output["path"],
        output_size_bytes=actual_size,
    )
    return checkpoint


def refresh_assembly(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    client: SandboxCommandClient | None = None,
) -> ProjectState:
    state = _load_ready_project(project_id, state_dir)
    task = state.assembly_task
    if task is None:
        raise AssemblyWorkflowError("项目尚未提交拼接任务")

    owns_client = client is None
    command_client = client or SandboxCommandClient(
        region=os.getenv("AGENTKIT_SANDBOX_REGION", "cn-beijing")
    )
    try:
        with observed_operation(
            "cineagentv2.assembly.sandbox.view",
            project_id=state.project_id,
            tool_id=task.tool_id,
            user_session_id=task.user_session_id,
            task_id=task.task_id,
        ):
            result = command_client.view(
                tool_id=task.tool_id,
                user_session_id=task.user_session_id,
                task_id=task.task_id,
            )
    except SandboxCommandError as exc:
        if _sandbox_task_not_found(exc):
            latest = load_project_state(
                project_id,
                state_dir=state_dir,
            )
            recovered = _recover_assembly_from_tos(
                latest,
                state_dir,
            )
            if recovered is not None:
                return recovered
            current_task = latest.assembly_task
            if current_task is None:
                raise AssemblyWorkflowError(
                    "项目拼接任务状态已发生变化"
                ) from exc
            error = AssemblyTaskError(
                code="SandboxTaskNotFound",
                message=(
                    "Sandbox 中不存在该拼接任务，"
                    "且未发现唯一的合法最终产物，可以安全地重新提交"
                ),
            )
            latest.assembly_task = current_task.model_copy(
                update={
                    "status": AssemblyTaskStatus.FAILED,
                    "updated_at": _utc_now(),
                    "error": error,
                }
            )
            latest.last_error = error.message
            return _checkpoint(latest, state_dir)
        state.last_error = str(exc)
        _checkpoint(state, state_dir)
        raise AssemblyWorkflowError(str(exc)) from exc
    finally:
        if owns_client:
            command_client.close()

    updated = apply_async_result(state, result)
    checkpoint = _checkpoint(updated, state_dir)
    log_event(
        logger,
        "assembly.refresh.completed",
        project_id=checkpoint.project_id,
        stage=checkpoint.stage.value,
        tool_id=task.tool_id,
        user_session_id=task.user_session_id,
        task_id=task.task_id,
        task_status=checkpoint.assembly_task.status.value,
        exit_code=result.exit_code,
    )
    return checkpoint


def retry_failed_assembly(
    project_id: str,
    *,
    confirm_sandbox_cost: bool,
    tool_id: str | None = None,
    worker_source: str | Path = DEFAULT_WORKER_PATH,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    client: SandboxCommandClient | None = None,
) -> ProjectState:
    """清除已明确失败的 Sandbox 任务并重新提交。"""

    state = _load_ready_project(project_id, state_dir)
    failed_task = state.assembly_task
    if (
        failed_task is None
        or failed_task.status is not AssemblyTaskStatus.FAILED
    ):
        raise AssemblyWorkflowError(
            "只有状态明确为 failed 的拼接任务才能重试"
        )

    state.assembly_task = None
    state.last_error = None
    _checkpoint(state, state_dir)
    try:
        return submit_assembly(
            project_id,
            confirm_sandbox_cost=confirm_sandbox_cost,
            tool_id=tool_id,
            worker_source=worker_source,
            state_dir=state_dir,
            client=client,
        )
    except Exception:
        restored = load_project_state(
            project_id,
            state_dir=state_dir,
        )
        restored.assembly_task = failed_task
        _checkpoint(restored, state_dir)
        raise
