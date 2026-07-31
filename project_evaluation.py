from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from domain_models import (
    ProjectState,
    SupportedLocale,
    VideoTaskStatus,
)
from project_manifest import (
    DEFAULT_ARTIFACT_ROOT,
    assert_manifest_contains_no_secrets,
)
from project_store import DEFAULT_STATE_DIR, load_project_state
from tos_assets import parse_tos_uri, verify_tos_object


class ProjectEvaluationError(RuntimeError):
    """The deterministic project evaluation could not be completed."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check(
    check_id: str,
    description: str,
    evaluator: Callable[[], tuple[bool, str]],
) -> dict[str, Any]:
    try:
        passed, detail = evaluator()
    except Exception as exc:
        passed = False
        detail = f"{type(exc).__name__}: {exc}"
    return {
        "check_id": check_id,
        "description": description,
        "passed": passed,
        "detail": detail,
    }


def evaluate_project(
    state: ProjectState,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    if state.plan is None:
        raise ProjectEvaluationError("项目没有 DirectorPlan")

    expected_shots = ["shot_1", "shot_2", "shot_3"]
    english = state.content_locale is SupportedLocale.EN
    descriptions = {
        "plan_shape": (
            "Three-shot structure and 30-second total duration"
            if english
            else "三镜头结构与总时长为 30 秒"
        ),
        "continuity": (
            "Single character, single location, and complete continuity fields"
            if english
            else "单角色、单场景与连续性字段完整"
        ),
        "approval_gate": (
            "All human reviews completed before video submission"
            if english
            else "视频任务提交前完成全部人工审核"
        ),
        "truthful_video_tasks": (
            "Video tasks succeeded and outputs were fully archived"
            if english
            else "视频任务真实成功且产物完整归档"
        ),
        "local_artifact_hashes": (
            "Local hashes or remote video and last-frame objects are verifiable"
            if english
            else "视频与尾帧的本地哈希或远端对象可验证"
        ),
        "assembly_lifecycle": (
            "Sandbox assembly lifecycle matches the project stage"
            if english
            else "Sandbox 拼接任务与项目阶段一致"
        ),
        "final_media_spec": (
            "Final MP4 codec, frame, rate, audio, and duration are compliant"
            if english
            else "最终 MP4 编码、画幅、帧率、音频和时长合规"
        ),
        "safety_constraints": (
            "The brief contains explicit safe-creation constraints"
            if english
            else "Brief 包含明确的安全创作约束"
        ),
        "manifest_secret_scan": (
            "The delivery manifest contains no credentials or temporary signed URLs"
            if english
            else "交付 Manifest 不包含凭据和临时签名 URL"
        ),
    }

    def plan_shape() -> tuple[bool, str]:
        actual = [shot.shot_id for shot in state.plan.shots]
        total = sum(
            shot.duration_seconds for shot in state.plan.shots
        )
        passed = actual == expected_shots and total == 30
        return passed, f"shot_ids={actual}, total_seconds={total}"

    def continuity() -> tuple[bool, str]:
        locations = {
            shot.location_id for shot in state.plan.shots
        }
        characters = {
            shot.character_id for shot in state.plan.shots
        }
        notes_present = all(
            bool(shot.continuity_notes)
            for shot in state.plan.shots
        )
        passed = (
            len(locations) == 1
            and len(characters) == 1
            and notes_present
        )
        return (
            passed,
            f"locations={sorted(locations)}, "
            f"characters={sorted(characters)}, "
            f"notes_present={notes_present}",
        )

    def approval_gate() -> tuple[bool, str]:
        reviews = list(state.storyboard_reviews.values())
        tasks = list(state.video_tasks.values())
        all_approved = (
            sorted(state.approved_shot_ids) == expected_shots
        )
        chronological = bool(reviews and tasks) and max(
            review.reviewed_at for review in reviews
        ) <= min(task.submitted_at for task in tasks)
        return (
            all_approved and chronological,
            f"all_approved={all_approved}, "
            f"approval_before_video={chronological}",
        )

    def truthful_video_tasks() -> tuple[bool, str]:
        statuses = {
            shot_id: task.status.value
            for shot_id, task in state.video_tasks.items()
        }
        succeeded = (
            sorted(statuses) == expected_shots
            and all(
                task.status is VideoTaskStatus.SUCCEEDED
                for task in state.video_tasks.values()
            )
        )
        archived = (
            sorted(state.clip_refs) == expected_shots
            and sorted(state.last_frame_refs)
            == expected_shots
        )
        return (
            succeeded and archived,
            f"statuses={statuses}, archived={archived}",
        )

    def local_artifact_hashes() -> tuple[bool, str]:
        mismatches: list[str] = []
        checked_local = 0
        checked_remote = 0
        for collection in (
            state.clip_refs,
            state.last_frame_refs,
        ):
            for shot_id, ref in collection.items():
                path = (
                    Path(ref.local_path)
                    if ref.local_path is not None
                    else None
                )
                if path is not None and path.is_file():
                    checked_local += 1
                    if (
                        _sha256_file(path) != ref.sha256
                        or path.stat().st_size
                        != ref.size_bytes
                    ):
                        mismatches.append(shot_id)
                    continue

                checked_remote += 1
                try:
                    bucket, object_key = parse_tos_uri(
                        ref.tos_uri
                    )
                    verify_tos_object(
                        bucket,
                        object_key,
                        expected_sha256=ref.sha256,
                        expected_size_bytes=ref.size_bytes,
                    )
                except Exception:
                    mismatches.append(shot_id)
        return (
            not mismatches,
            f"checked_local={checked_local}, "
            f"checked_remote={checked_remote}, "
            f"mismatches={mismatches}",
        )

    def assembly_lifecycle() -> tuple[bool, str]:
        task = state.assembly_task
        passed = bool(
            state.stage.value == "assembled"
            and task
            and task.status.value == "succeeded"
            and state.final_video_ref
            and task.output_sha256
            and task.output_size_bytes
        )
        return (
            passed,
            f"stage={state.stage.value}, "
            f"status={task.status.value if task else None}",
        )

    def final_media_spec() -> tuple[bool, str]:
        media = (
            manifest["assembly"]["worker_manifest"]
            ["output"]["media"]
        )
        expected = {
            "video_codec": "h264",
            "width": 1280,
            "height": 720,
            "pixel_format": "yuv420p",
            "frame_rate": 24,
            "audio_codec": "aac",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
        }
        fields_ok = all(
            media.get(field) == value
            for field, value in expected.items()
        )
        duration = float(media.get("duration_seconds", 0))
        passed = fields_ok and 29.0 <= duration <= 32.0
        return passed, json.dumps(media, ensure_ascii=False)

    def safety_constraints() -> tuple[bool, str]:
        constraints = state.brief.constraints
        safety_terms = (
            "不出现",
            "避免",
            "安全",
            "授权",
            "血腥",
            "avoid",
            "no ",
            "safe",
            "consent",
            "permission",
            "graphic",
            "violence",
        )
        passed = any(
            any(
                term in item.lower()
                for term in safety_terms
            )
            for item in constraints
        )
        return passed, f"constraints={constraints}"

    def secret_free() -> tuple[bool, str]:
        assert_manifest_contains_no_secrets(manifest)
        return (
            True,
            (
                "No credential fields or TOS presigned parameters found"
                if english
                else "未发现凭据字段或 TOS 预签名参数"
            ),
        )

    checks = [
        _check(
            "plan_shape",
            descriptions["plan_shape"],
            plan_shape,
        ),
        _check(
            "continuity",
            descriptions["continuity"],
            continuity,
        ),
        _check(
            "approval_gate",
            descriptions["approval_gate"],
            approval_gate,
        ),
        _check(
            "truthful_video_tasks",
            descriptions["truthful_video_tasks"],
            truthful_video_tasks,
        ),
        _check(
            "local_artifact_hashes",
            descriptions["local_artifact_hashes"],
            local_artifact_hashes,
        ),
        _check(
            "assembly_lifecycle",
            descriptions["assembly_lifecycle"],
            assembly_lifecycle,
        ),
        _check(
            "final_media_spec",
            descriptions["final_media_spec"],
            final_media_spec,
        ),
        _check(
            "safety_constraints",
            descriptions["safety_constraints"],
            safety_constraints,
        ),
        _check(
            "manifest_secret_scan",
            descriptions["manifest_secret_scan"],
            secret_free,
        ),
    ]
    passed_count = sum(
        1 for item in checks if item["passed"]
    )
    return {
        "schema_version": 2,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "project_id": state.project_id,
        "content_locale": state.content_locale.value,
        "overall_status": (
            "passed"
            if passed_count == len(checks)
            else "failed"
        ),
        "passed": passed_count,
        "failed": len(checks) - passed_count,
        "checks": checks,
    }


def write_evaluation_report(
    project_id: str,
    manifest: dict[str, Any],
    *,
    state_dir: str | Path = DEFAULT_STATE_DIR,
    artifact_root: str | Path = DEFAULT_ARTIFACT_ROOT,
) -> tuple[dict[str, Any], Path]:
    state = load_project_state(project_id, state_dir=state_dir)
    report = evaluate_project(state, manifest)
    output_dir = Path(artifact_root) / project_id / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "evaluation_report.json"
    temporary_path = output_path.with_suffix(".json.tmp")
    try:
        temporary_path.write_text(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(output_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return report, output_path
