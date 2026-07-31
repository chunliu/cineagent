from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from domain_models import ProjectStage
from project_evaluation import write_evaluation_report
from project_manifest import write_project_manifest
from project_store import (
    DEFAULT_STATE_DIR,
    load_project_state,
)
from tos_assets import (
    create_presigned_get_url,
    parse_tos_uri,
    read_tos_json_object_if_exists,
    verify_tos_object,
    write_tos_json_object,
)


class DeliveryError(RuntimeError):
    """最终交付物尚未就绪或无法安全发布。"""


@dataclass(frozen=True)
class DeliveryReport:
    project_id: str
    manifest_tos_uri: str
    evaluation_tos_uri: str
    overall_status: str
    passed: int
    failed: int


@dataclass(frozen=True)
class FinalVideoDownload:
    project_id: str
    download_url: str
    expires_at: datetime


@dataclass(frozen=True)
class ProjectAssetDownload:
    project_id: str
    asset_type: str
    shot_id: str | None
    download_url: str
    expires_at: datetime
    content_type: str


def _report_object_key(
    project_id: str,
    filename: str,
) -> str:
    if filename not in {
        "project_manifest.json",
        "evaluation_report.json",
    }:
        raise DeliveryError("不支持的报告文件名")
    return (
        f"cineagentv2/projects/{project_id}/reports/{filename}"
    )


def build_and_publish_reports(
    project_id: str,
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> DeliveryReport:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    if state.stage is not ProjectStage.ASSEMBLED:
        raise DeliveryError(
            "只有 assembled 项目可以生成最终报告"
        )

    manifest, _manifest_path = write_project_manifest(
        project_id,
        state_dir=state_dir,
    )
    evaluation, _evaluation_path = (
        write_evaluation_report(
            project_id,
            manifest,
            state_dir=state_dir,
        )
    )

    manifest_key = _report_object_key(
        project_id,
        "project_manifest.json",
    )
    evaluation_key = _report_object_key(
        project_id,
        "evaluation_report.json",
    )
    metadata = {"cineagent-project-id": project_id}
    write_tos_json_object(
        manifest_key,
        manifest,
        max_bytes=4 * 1024 * 1024,
        metadata=metadata,
        artifact_kind="project-report",
    )
    write_tos_json_object(
        evaluation_key,
        evaluation,
        max_bytes=1024 * 1024,
        metadata=metadata,
        artifact_kind="project-evaluation",
    )

    bucket = parse_tos_uri(state.final_video_ref)[0]
    verify_tos_object(bucket, manifest_key)
    verify_tos_object(bucket, evaluation_key)
    return DeliveryReport(
        project_id=project_id,
        manifest_tos_uri=f"tos://{bucket}/{manifest_key}",
        evaluation_tos_uri=(
            f"tos://{bucket}/{evaluation_key}"
        ),
        overall_status=evaluation["overall_status"],
        passed=evaluation["passed"],
        failed=evaluation["failed"],
    )


def create_final_video_download(
    project_id: str,
    *,
    expires_seconds: int = 900,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> FinalVideoDownload:
    state = load_project_state(
        project_id,
        state_dir=state_dir,
    )
    if (
        state.stage is not ProjectStage.ASSEMBLED
        or state.final_video_ref is None
    ):
        raise DeliveryError("最终视频尚未生成")

    bucket, object_key = parse_tos_uri(
        state.final_video_ref
    )
    expected_size = (
        state.assembly_task.output_size_bytes
        if state.assembly_task is not None
        else None
    )
    verify_tos_object(
        bucket,
        object_key,
        expected_size_bytes=expected_size,
    )
    if (
        state.assembly_task is None
        or state.assembly_task.output_sha256 is None
        or state.assembly_task.output_sha256[:16]
        not in object_key
    ):
        raise DeliveryError(
            "最终视频路径与已验证的拼接哈希不一致"
        )
    return FinalVideoDownload(
        project_id=project_id,
        download_url=create_presigned_get_url(
            object_key,
            expires_seconds=expires_seconds,
        ),
        expires_at=(
            datetime.now(timezone.utc)
            + timedelta(seconds=expires_seconds)
        ),
    )


def create_project_asset_download(
    project_id: str,
    *,
    asset_type: str,
    shot_id: str | None = None,
    expires_seconds: int = 900,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectAssetDownload:
    state = load_project_state(project_id, state_dir=state_dir)

    if asset_type == "storyboard":
        if shot_id is None:
            raise DeliveryError("故事板下载必须指定 shot_id")
        artifact = state.storyboard_refs.get(shot_id)
        if (
            artifact is None
            or artifact.tos_uri is None
            or artifact.sha256 is None
            or artifact.size_bytes is None
            or artifact.content_type is None
        ):
            raise DeliveryError("故事板尚未持久化")
        bucket, object_key = parse_tos_uri(artifact.tos_uri)
        verify_tos_object(
            bucket,
            object_key,
            expected_sha256=artifact.sha256,
            expected_size_bytes=artifact.size_bytes,
        )
        content_type = artifact.content_type
    elif asset_type in {"manifest", "evaluation"}:
        if state.stage is not ProjectStage.ASSEMBLED:
            raise DeliveryError("项目报告尚未生成")
        filename = (
            "project_manifest.json"
            if asset_type == "manifest"
            else "evaluation_report.json"
        )
        object_key = _report_object_key(project_id, filename)
        payload = read_tos_json_object_if_exists(
            object_key,
            max_bytes=4 * 1024 * 1024,
        )
        if payload is None:
            raise DeliveryError("项目报告尚未生成")
        bucket = parse_tos_uri(state.final_video_ref or "")[0]
        verify_tos_object(bucket, object_key)
        content_type = "application/json"
    else:
        raise DeliveryError("不支持的项目资源类型")

    return ProjectAssetDownload(
        project_id=project_id,
        asset_type=asset_type,
        shot_id=shot_id,
        download_url=create_presigned_get_url(
            object_key,
            expires_seconds=expires_seconds,
        ),
        expires_at=(
            datetime.now(timezone.utc)
            + timedelta(seconds=expires_seconds)
        ),
        content_type=content_type,
    )
