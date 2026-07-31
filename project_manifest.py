from __future__ import annotations

import hashlib
import importlib.metadata
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from domain_models import ProjectState
from project_store import DEFAULT_STATE_DIR, load_project_state
from tos_assets import (
    build_storyboard_object_key,
    parse_tos_uri,
    read_tos_json_object,
    verify_tos_object,
)
from storyboard_assets import (
    StoryboardAssetError,
    materialize_storyboard,
)


DEFAULT_ARTIFACT_ROOT = Path("artifacts")


class ProjectManifestError(RuntimeError):
    """A project manifest could not be built safely."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _git_metadata() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        result = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    status = run("status", "--short")
    return {
        "commit": run("rev-parse", "HEAD"),
        "dirty": bool(status) if status is not None else None,
    }


def _storyboard_manifest(state: ProjectState) -> dict[str, Any]:
    result: dict[str, Any] = {}
    bucket: str | None = None
    if state.clip_refs:
        bucket, _ = parse_tos_uri(
            next(iter(state.clip_refs.values())).tos_uri
        )

    for shot_id, artifact in sorted(state.storyboard_refs.items()):
        if artifact.tos_uri is not None:
            remote_bucket, object_key = parse_tos_uri(
                artifact.tos_uri
            )
            verify_tos_object(remote_bucket, object_key)
            item: dict[str, Any] = {
                "tos_uri": artifact.tos_uri,
                "sha256": artifact.sha256,
                "size_bytes": artifact.size_bytes,
                "content_type": artifact.content_type,
            }
        else:
            try:
                path = materialize_storyboard(
                    state.project_id,
                    shot_id,
                    artifact,
                )
            except StoryboardAssetError as exc:
                raise ProjectManifestError(str(exc)) from exc
            sha256 = sha256_file(path)
            item = {
                "local_path": str(path),
                "sha256": sha256,
                "size_bytes": path.stat().st_size,
            }
        if bucket is not None and artifact.tos_uri is None:
            object_key = build_storyboard_object_key(
                state.project_id,
                shot_id,
                sha256,
                path.suffix,
            )
            verify_tos_object(bucket, object_key)
            item["tos_uri"] = f"tos://{bucket}/{object_key}"
        result[shot_id] = item
    return result


def _worker_manifest(state: ProjectState) -> dict[str, Any]:
    task = state.assembly_task
    if task is None or not task.manifest_path:
        raise ProjectManifestError("项目缺少成功的拼接任务清单")
    if not state.final_video_ref:
        raise ProjectManifestError("项目缺少 final_video_ref")

    bucket, final_key = parse_tos_uri(state.final_video_ref)
    final_suffix = task.output_path or ""
    if not final_key.endswith(final_suffix):
        raise ProjectManifestError(
            "final_video_ref 与 assembly_task.output_path 不一致"
        )

    project_prefix = (
        f"cineagentv2/projects/{state.project_id}/"
    )
    manifest_key = project_prefix + task.manifest_path
    verify_tos_object(bucket, final_key)
    verify_tos_object(bucket, manifest_key)
    payload = read_tos_json_object(bucket, manifest_key)

    output = payload.get("output")
    if not isinstance(output, dict):
        raise ProjectManifestError("Worker 清单缺少 output")
    if output.get("sha256") != task.output_sha256:
        raise ProjectManifestError(
            "Worker 清单与 ProjectState 的最终视频哈希不一致"
        )
    if output.get("size_bytes") != task.output_size_bytes:
        raise ProjectManifestError(
            "Worker 清单与 ProjectState 的最终视频大小不一致"
        )
    return payload


def build_project_manifest(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> dict[str, Any]:
    state = load_project_state(project_id, state_dir=state_dir)
    if state.plan is None:
        raise ProjectManifestError("项目没有 DirectorPlan")

    worker_manifest = _worker_manifest(state)
    video_tasks = {
        shot_id: {
            "task_id": task.task_id,
            "model": task.model,
            "status": task.status.value,
            "submitted_at": task.submitted_at.isoformat(),
            "updated_at": task.updated_at.isoformat(),
            "video_output_archived": shot_id in state.clip_refs,
            "last_frame_archived": shot_id in state.last_frame_refs,
        }
        for shot_id, task in sorted(state.video_tasks.items())
    }

    manifest = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project_id": state.project_id,
        "content_locale": state.content_locale.value,
        "prompt_templates": {
            "director": "cineagent-director-v2",
            "storyboard": "cineagent-storyboard-v2",
            "video": "cineagent-video-v2",
        },
        "stage": state.stage.value,
        "brief": state.brief.model_dump(mode="json"),
        "plan": state.plan.model_dump(mode="json"),
        "approval": {
            "status": state.approval_status.value,
            "approved_shot_ids": state.approved_shot_ids,
            "reviews": {
                shot_id: review.model_dump(mode="json")
                for shot_id, review in sorted(
                    state.storyboard_reviews.items()
                )
            },
        },
        "storyboards": _storyboard_manifest(state),
        "video_tasks": video_tasks,
        "archive_tasks": {
            shot_id: task.model_dump(mode="json")
            for shot_id, task in sorted(
                state.archive_tasks.items()
            )
        },
        "clips": {
            shot_id: ref.model_dump(mode="json")
            for shot_id, ref in sorted(state.clip_refs.items())
        },
        "last_frames": {
            shot_id: ref.model_dump(mode="json")
            for shot_id, ref in sorted(
                state.last_frame_refs.items()
            )
        },
        "assembly": {
            "task": (
                state.assembly_task.model_dump(mode="json")
                if state.assembly_task
                else None
            ),
            "worker_manifest": worker_manifest,
            "final_video_ref": state.final_video_ref,
        },
        "software": {
            "python": sys.version.split()[0],
            "agentkit_sdk_python": _package_version(
                "agentkit-sdk-python"
            ),
            "veadk_python": _package_version("veadk-python"),
            "git": _git_metadata(),
        },
    }
    assert_manifest_contains_no_secrets(manifest)
    return manifest


def assert_manifest_contains_no_secrets(
    manifest: dict[str, Any],
) -> None:
    serialized = json.dumps(
        manifest,
        ensure_ascii=False,
    ).lower()
    forbidden = {
        "x-tos-signature": "TOS 预签名参数",
        "x-tos-credential": "TOS Credential",
        '"api_key"': "API Key 字段",
        '"access_key"': "Access Key 字段",
        '"secret_key"': "Secret Key 字段",
        '"session_token"': "Session Token 字段",
        '"authorization"': "Authorization 字段",
    }
    matches = [
        label
        for token, label in forbidden.items()
        if token in serialized
    ]
    if matches:
        raise ProjectManifestError(
            "项目 Manifest 包含敏感字段："
            + ", ".join(matches)
        )


def write_project_manifest(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    artifact_root: str | Path = DEFAULT_ARTIFACT_ROOT,
) -> tuple[dict[str, Any], Path]:
    manifest = build_project_manifest(
        project_id,
        state_dir=state_dir,
    )
    output_dir = (
        Path(artifact_root) / project_id / "reports"
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "project_manifest.json"
    temporary_path = output_path.with_suffix(".json.tmp")
    try:
        temporary_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(output_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return manifest, output_path
