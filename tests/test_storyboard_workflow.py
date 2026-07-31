import asyncio
from pathlib import Path

import pytest

import storyboard_workflow
from domain_models import (
    ProjectStage,
    ProjectState,
)
from project_store import (
    load_project_state,
    save_project_state,
)
from storyboard_tool import StoryboardToolError
from storyboard_workflow import (
    StoryboardWorkflowError,
    generate_project_storyboards,
)


def test_workflow_generates_three_storyboards(
    tmp_path: Path,
    monkeypatch,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    artifact_root = tmp_path / "artifacts"

    save_project_state(
        planned_state,
        state_dir=state_dir,
    )

    async def fake_generate_storyboard(
        project_id: str,
        shot: dict,
        brief: dict,
        continuity_anchor: dict,
        force: bool = False,
        content_locale=None,
    ) -> dict:
        shot_id = shot["shot_id"]
        target = (
            artifact_root
            / project_id
            / "storyboards"
            / f"{shot_id}.jpeg"
        )
        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        target.write_bytes(
            f"image-{shot_id}".encode()
        )

        return {
            "status": "succeeded",
            "shot_id": shot_id,
            "artifact_ref": str(target),
            "model": "unit-test-model",
        }

    monkeypatch.setattr(
        storyboard_workflow,
        "generate_storyboard",
        fake_generate_storyboard,
    )

    result = asyncio.run(
        generate_project_storyboards(
            planned_state.project_id,
            state_dir=state_dir,
        )
    )

    restored = load_project_state(
        planned_state.project_id,
        state_dir=state_dir,
    )

    assert result.stage is ProjectStage.STORYBOARDS_READY
    assert restored.stage is ProjectStage.STORYBOARDS_READY
    assert set(restored.storyboard_refs) == {
        "shot_1",
        "shot_2",
        "shot_3",
    }
    assert all(
        ref.local_path is not None
        and Path(ref.local_path).is_file()
        for ref in restored.storyboard_refs.values()
    )
    assert restored.last_error is None


def test_workflow_checkpoints_partial_success(
    tmp_path: Path,
    monkeypatch,
    planned_state: ProjectState,
) -> None:
    state_dir = tmp_path / "state"
    artifact_root = tmp_path / "artifacts"

    save_project_state(
        planned_state,
        state_dir=state_dir,
    )

    async def partially_failing_tool(
        project_id: str,
        shot: dict,
        brief: dict,
        continuity_anchor: dict,
        force: bool = False,
        content_locale=None,
    ) -> dict:
        shot_id = shot["shot_id"]

        if shot_id == "shot_2":
            raise StoryboardToolError(
                "simulated image error"
            )

        target = (
            artifact_root
            / project_id
            / "storyboards"
            / f"{shot_id}.jpeg"
        )
        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        target.write_bytes(b"image")

        return {
            "status": "succeeded",
            "shot_id": shot_id,
            "artifact_ref": str(target),
            "model": "unit-test-model",
        }

    monkeypatch.setattr(
        storyboard_workflow,
        "generate_storyboard",
        partially_failing_tool,
    )

    with pytest.raises(
        StoryboardWorkflowError,
        match="shot_2",
    ):
        asyncio.run(
            generate_project_storyboards(
                planned_state.project_id,
                state_dir=state_dir,
            )
        )

    restored = load_project_state(
        planned_state.project_id,
        state_dir=state_dir,
    )

    assert restored.stage is ProjectStage.PLAN_READY
    assert set(restored.storyboard_refs) == {
        "shot_1",
    }
    assert restored.last_error is not None
    assert "shot_2" in restored.last_error
