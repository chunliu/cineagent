import hashlib
from pathlib import Path

import pytest

import storyboard_assets
from domain_models import StoryboardArtifactRef
from storyboard_assets import (
    StoryboardAssetError,
    materialize_storyboard,
    persist_storyboard_artifact,
)
from tos_assets import TosObjectRef


def test_local_backend_keeps_local_storyboard(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = tmp_path / "shot_1.jpeg"
    source.write_bytes(b"storyboard")
    monkeypatch.setattr(
        storyboard_assets,
        "uses_tos_state_backend",
        lambda: False,
    )

    artifact = persist_storyboard_artifact(
        "cine_storyboard_asset_test",
        "shot_1",
        source,
    )

    assert artifact.local_path == str(source)
    assert artifact.tos_uri is None


def test_tos_backend_publishes_storyboard_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    content = b"storyboard"
    source = tmp_path / "shot_1.jpeg"
    source.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    monkeypatch.setattr(
        storyboard_assets,
        "uses_tos_state_backend",
        lambda: True,
    )
    monkeypatch.setattr(
        storyboard_assets,
        "publish_storyboard",
        lambda *_args: TosObjectRef(
            bucket="cineagent-test-content",
            key=(
                "cineagent/projects/"
                "cine_storyboard_asset_test/"
                f"storyboards/shot_1-{digest[:16]}.jpeg"
            ),
            sha256=digest,
            size_bytes=len(content),
            reused=False,
        ),
    )

    artifact = persist_storyboard_artifact(
        "cine_storyboard_asset_test",
        "shot_1",
        source,
    )

    assert artifact.tos_uri is not None
    assert artifact.sha256 == digest
    assert artifact.size_bytes == len(content)
    assert artifact.content_type == "image/jpeg"


def test_materialize_restores_missing_local_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    content = b"remote-storyboard"
    digest = hashlib.sha256(content).hexdigest()
    artifact = StoryboardArtifactRef(
        local_path="/old-container/shot_1.jpeg",
        tos_uri=(
            "tos://cineagent-test-content/cineagent/projects/"
            "cine_storyboard_asset_test/storyboards/"
            f"shot_1-{digest[:16]}.jpeg"
        ),
        sha256=digest,
        size_bytes=len(content),
        content_type="image/jpeg",
    )
    monkeypatch.setenv(
        "CINEAGENT_ARTIFACT_ROOT",
        str(tmp_path / "cache"),
    )

    def fake_download(
        _bucket: str,
        _key: str,
        target_path: str | Path,
        **_kwargs,
    ) -> Path:
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    monkeypatch.setattr(
        storyboard_assets,
        "download_tos_object",
        fake_download,
    )

    restored = materialize_storyboard(
        "cine_storyboard_asset_test",
        "shot_1",
        artifact,
    )

    assert restored.read_bytes() == content
    assert str(restored).startswith(str(tmp_path / "cache"))


def test_materialize_rejects_hash_mismatch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    expected = b"expected-storyboard"
    digest = hashlib.sha256(expected).hexdigest()
    artifact = StoryboardArtifactRef(
        tos_uri=(
            "tos://cineagent-test-content/cineagent/projects/"
            "cine_storyboard_asset_test/storyboards/"
            f"shot_1-{digest[:16]}.jpeg"
        ),
        sha256=digest,
        size_bytes=len(expected),
        content_type="image/jpeg",
    )
    monkeypatch.setenv(
        "CINEAGENT_ARTIFACT_ROOT",
        str(tmp_path / "cache"),
    )

    def fake_download(
        _bucket: str,
        _key: str,
        target_path: str | Path,
        **_kwargs,
    ) -> Path:
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"tampered-storyboard")
        return target

    monkeypatch.setattr(
        storyboard_assets,
        "download_tos_object",
        fake_download,
    )

    with pytest.raises(
        StoryboardAssetError,
        match="SHA-256 校验失败",
    ):
        materialize_storyboard(
            "cine_storyboard_asset_test",
            "shot_1",
            artifact,
        )
