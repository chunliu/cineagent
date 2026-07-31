import json

import pytest

from assembly_workflow import (
    AssemblyWorkflowError,
    build_assembly_command,
    parse_worker_result,
    project_user_session_id,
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
