import json

import pytest

import video_archive_workflow
from domain_models import (
    AssemblyTaskStatus,
    ProjectState,
    VideoArchiveTaskRecord,
)
from sandbox_command_client import (
    AsyncCommandResult,
    SandboxCommandError,
)
from video_archive_workflow import (
    VideoArchiveWorkflowError,
    _sandbox_task_not_found,
    build_archive_command,
    parse_archive_result,
)


def valid_result() -> dict:
    return {
        "schema_version": 1,
        "project_id": "cine_archive_test",
        "shot_id": "shot_1",
        "status": "succeeded",
        "clip": {
            "path": "clips/shot_1-aaaaaaaaaaaaaaaa.mp4",
            "sha256": "a" * 64,
            "size_bytes": 100,
            "content_type": "video/mp4",
            "media": {
                "codec_name": "h264",
                "width": 1280,
                "height": 720,
                "duration_seconds": 10.0,
            },
        },
        "last_frame": {
            "path": (
                "last-frames/shot_1-bbbbbbbbbbbbbbbb.jpg"
            ),
            "sha256": "b" * 64,
            "size_bytes": 20,
            "content_type": "image/jpeg",
            "media": {
                "codec_name": "mjpeg",
                "width": 1280,
                "height": 720,
            },
        },
    }


def test_archive_command_contains_no_media_url() -> None:
    command = build_archive_command(
        "cine_archive_test",
        "worker/sandbox_media_worker-abc.py",
        "archive-jobs/shot_1-task123.json",
    )

    assert command == (
        "python3 worker/sandbox_media_worker-abc.py "
        "archive cine_archive_test "
        "--job archive-jobs/shot_1-task123.json"
    )
    assert "http" not in command


def test_sandbox_task_not_found_recognizes_wrapped_404() -> None:
    error = SandboxCommandError(
        "ViewAsyncCommand 失败：OperationFailed: "
        "Execute operation in sandbox fail: "
        "404: Session task-123 not found",
        error_code="OperationFailed",
    )

    assert _sandbox_task_not_found(error)


def test_invalid_sandbox_result_becomes_retryable_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = VideoArchiveTaskRecord(
        shot_id="shot_1",
        tool_id="t-test",
        user_session_id="session-test",
        task_id="task-test",
        worker_path="worker/sandbox_media_worker-test.py",
        job_path="archive-jobs/shot_1-task-test.json",
        status=AssemblyTaskStatus.RUNNING,
    )
    state = ProjectState.model_construct(
        project_id="cine_archive_test",
        archive_tasks={"shot_1": task},
        clip_refs={},
        last_frame_refs={},
        video_tasks={},
        last_error=None,
    )
    result = AsyncCommandResult.model_validate(
        {
            "ToolId": "t-test",
            "TaskId": "task-test",
            "Status": "succeeded",
            "Output": json.dumps(
                {
                    **valid_result(),
                    "clip": {
                        **valid_result()["clip"],
                        "size_bytes": 0,
                    },
                }
            ),
            "ExitCode": 0,
        }
    )
    monkeypatch.setattr(
        video_archive_workflow,
        "_checkpoint",
        lambda current, _state_dir: current,
    )
    monkeypatch.setattr(
        video_archive_workflow,
        "delete_tos_object_if_exists",
        lambda _key: None,
    )

    recovered = video_archive_workflow._apply_archive_result(
        state,
        "shot_1",
        result,
        "unused",
    )

    assert (
        recovered.archive_tasks["shot_1"].status
        is AssemblyTaskStatus.FAILED
    )
    assert (
        recovered.archive_tasks["shot_1"].error.code
        == "SandboxArchiveInvalid"
    )


def test_parse_archive_result_accepts_safe_shape() -> None:
    parsed = parse_archive_result(
        "cine_archive_test",
        "shot_1",
        json.dumps(valid_result()),
    )

    assert parsed["clip"]["sha256"] == "a" * 64
    assert parsed["last_frame"]["sha256"] == "b" * 64


def test_parse_archive_result_rejects_cross_project() -> None:
    result = valid_result()
    result["project_id"] = "cine_other_project"

    with pytest.raises(
        VideoArchiveWorkflowError,
        match="标识无效",
    ):
        parse_archive_result(
            "cine_archive_test",
            "shot_1",
            json.dumps(result),
        )
