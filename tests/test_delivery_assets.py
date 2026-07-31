from datetime import datetime, timezone

import pytest

import delivery
from domain_models import (
    ProjectStage,
    ProjectState,
    StoryboardArtifactRef,
)


def test_storyboard_asset_download_verifies_state_reference(
    monkeypatch: pytest.MonkeyPatch,
    planned_state: ProjectState,
) -> None:
    artifact = StoryboardArtifactRef(
        tos_uri=(
            "tos://cineagent-test-content/cineagent/projects/"
            "cine_storyboard_test/storyboards/shot_1.jpeg"
        ),
        sha256="a" * 64,
        size_bytes=1234,
        content_type="image/jpeg",
    )
    state = planned_state.model_copy(
        update={"storyboard_refs": {"shot_1": artifact}}
    )
    verified: dict[str, object] = {}

    monkeypatch.setattr(
        delivery,
        "load_project_state",
        lambda *_args, **_kwargs: state,
    )
    monkeypatch.setattr(
        delivery,
        "verify_tos_object",
        lambda bucket, key, **kwargs: verified.update(
            {"bucket": bucket, "key": key, **kwargs}
        ),
    )
    monkeypatch.setattr(
        delivery,
        "create_presigned_get_url",
        lambda *_args, **_kwargs: "https://signed.example/storyboard",
    )

    result = delivery.create_project_asset_download(
        state.project_id,
        asset_type="storyboard",
        shot_id="shot_1",
        expires_seconds=600,
    )

    assert result.download_url == (
        "https://signed.example/storyboard"
    )
    assert result.content_type == "image/jpeg"
    assert verified["expected_sha256"] == "a" * 64
    assert verified["expected_size_bytes"] == 1234
    assert result.expires_at > datetime.now(timezone.utc)


def test_report_asset_requires_existing_verified_json(
    monkeypatch: pytest.MonkeyPatch,
    planned_state: ProjectState,
) -> None:
    state = planned_state.model_copy(
        update={
            "stage": ProjectStage.ASSEMBLED,
            "final_video_ref": (
                "tos://cineagent-test-content/cineagent/projects/"
                "cine_storyboard_test/final/final.mp4"
            ),
        }
    )
    monkeypatch.setattr(
        delivery,
        "load_project_state",
        lambda *_args, **_kwargs: state,
    )
    monkeypatch.setattr(
        delivery,
        "read_tos_json_object_if_exists",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(
        delivery.DeliveryError,
        match="尚未生成",
    ):
        delivery.create_project_asset_download(
            state.project_id,
            asset_type="manifest",
        )
