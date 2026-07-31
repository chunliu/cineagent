import json

import pytest

import assembly_workflow
from assembly_workflow import (
    AssemblyWorkflowError,
    _recover_assembly_from_tos,
    build_assembly_command,
    parse_worker_result,
    project_user_session_id,
    refresh_assembly,
)
from domain_models import (
    AssemblyTaskRecord,
    AssemblyTaskStatus,
    ProjectStage,
    ProjectState,
    StoredArtifactRef,
)
from sandbox_command_client import (
    SandboxCommandError,
)


def test_project_session_id_uses_project_dimension() -> None:
    assert project_user_session_id(
        "cine_botanic_reflection"
    ) == "cineagentv2-media-cine-botanic-reflection-tos-v1"


def test_build_assembly_command_has_fixed_shape() -> None:
    command = build_assembly_command(
        "cine_botanic_reflection",
        "worker/sandbox_media_worker-abcdef.py",
        [
            "clips/shot_1-1111111111111111.mp4",
            "clips/shot_2-2222222222222222.mp4",
            "clips/shot_3-3333333333333333.mp4",
        ],
    )

    assert command.startswith(
        "python3 worker/sandbox_media_worker-abcdef.py "
        "assemble cine_botanic_reflection"
    )
    assert command.count("--input") == 3
    assert "shell=True" not in command


def test_build_assembly_command_requires_three_clips() -> None:
    with pytest.raises(
        AssemblyWorkflowError,
        match="三个片段",
    ):
        build_assembly_command(
            "cine_botanic_reflection",
            "worker/worker.py",
            ["clips/shot_1.mp4"],
        )


def test_parse_worker_result_accepts_verified_shape() -> None:
    payload = {
        "schema_version": 1,
        "project_id": "cine_botanic_reflection",
        "status": "succeeded",
        "output": {
            "path": (
                "final/cine_botanic_reflection-"
                "0123456789abcdef.mp4"
            ),
            "sha256": "a" * 64,
            "size_bytes": 1234,
            "content_type": "video/mp4",
        },
        "manifest_path": (
            "final/cine_botanic_reflection-"
            "0123456789abcdef.json"
        ),
    }

    parsed = parse_worker_result(
        "cine_botanic_reflection",
        json.dumps(payload),
    )

    assert parsed["output"]["sha256"] == "a" * 64


def test_parse_worker_result_rejects_cross_project_output() -> None:
    with pytest.raises(
        AssemblyWorkflowError,
        match="错误的 project_id",
    ):
        parse_worker_result(
            "cine_botanic_reflection",
            json.dumps(
                {
                    "project_id": "cine_other_project",
                    "status": "succeeded",
                }
            ),
        )


def _running_assembly_state() -> ProjectState:
    task = AssemblyTaskRecord(
        tool_id="t-test",
        user_session_id="session-test",
        task_id="task-test",
        worker_path="worker/worker.py",
        status=AssemblyTaskStatus.RUNNING,
    )
    return ProjectState.model_construct(
        project_id="cine_recovery_test",
        stage=ProjectStage.VIDEOS_READY,
        assembly_task=task,
        clip_refs={
            "shot_1": StoredArtifactRef(
                tos_uri=(
                    "tos://cineagent-test/"
                    "cineagentv2/projects/cine_recovery_test/"
                    "clips/shot_1-aaaaaaaaaaaaaaaa.mp4"
                ),
                sha256="a" * 64,
                size_bytes=100,
                content_type="video/mp4",
            )
        },
        last_error="old error",
    )


def test_recover_assembly_repairs_zero_size_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _running_assembly_state()
    prefix = "cineagentv2/projects/cine_recovery_test/"
    manifest_key = (
        prefix + "final/cine_recovery_test-bbbbbbbbbbbbbbbb.json"
    )
    manifest = {
        "schema_version": 1,
        "project_id": "cine_recovery_test",
        "status": "succeeded",
        "output": {
            "path": (
                "final/cine_recovery_test-"
                "bbbbbbbbbbbbbbbb.mp4"
            ),
            "sha256": "b" * 64,
            "size_bytes": 0,
            "content_type": "video/mp4",
        },
    }
    written: dict[str, object] = {}

    monkeypatch.setattr(
        assembly_workflow,
        "list_tos_object_keys",
        lambda **_kwargs: ([manifest_key], None),
    )
    monkeypatch.setattr(
        assembly_workflow,
        "read_tos_json_object_if_exists",
        lambda *_args, **_kwargs: manifest,
    )
    monkeypatch.setattr(
        assembly_workflow,
        "verify_tos_object",
        lambda *_args, **_kwargs: 1234,
    )
    monkeypatch.setattr(
        assembly_workflow,
        "write_tos_json_object",
        lambda key, payload, **_kwargs: written.update(
            {"key": key, "payload": payload}
        ),
    )
    monkeypatch.setattr(
        assembly_workflow,
        "_checkpoint",
        lambda current, _state_dir: current,
    )

    recovered = _recover_assembly_from_tos(state, "unused")

    assert recovered is not None
    assert recovered.stage is ProjectStage.ASSEMBLED
    assert recovered.assembly_task is not None
    assert (
        recovered.assembly_task.status
        is AssemblyTaskStatus.SUCCEEDED
    )
    assert recovered.assembly_task.output_size_bytes == 1234
    assert recovered.last_error is None
    assert written["key"] == manifest_key
    assert written["payload"]["output"]["size_bytes"] == 1234


def test_missing_sandbox_task_becomes_retryable_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _running_assembly_state()

    class MissingTaskClient:
        def view(self, **_kwargs: object) -> object:
            raise SandboxCommandError(
                "ViewAsyncCommand failed: 404: Session not found",
                error_code="OperationFailed",
            )

    monkeypatch.setattr(
        assembly_workflow,
        "_load_ready_project",
        lambda *_args, **_kwargs: state,
    )
    monkeypatch.setattr(
        assembly_workflow,
        "load_project_state",
        lambda *_args, **_kwargs: state,
    )
    monkeypatch.setattr(
        assembly_workflow,
        "_recover_assembly_from_tos",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        assembly_workflow,
        "_checkpoint",
        lambda current, _state_dir: current,
    )

    failed = refresh_assembly(
        state.project_id,
        state_dir="unused",
        client=MissingTaskClient(),  # type: ignore[arg-type]
    )

    assert failed.assembly_task is not None
    assert (
        failed.assembly_task.status
        is AssemblyTaskStatus.FAILED
    )
    assert failed.assembly_task.error is not None
    assert (
        failed.assembly_task.error.code
        == "SandboxTaskNotFound"
    )
