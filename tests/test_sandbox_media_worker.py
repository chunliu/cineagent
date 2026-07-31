import hashlib
import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest

import sandbox_media_worker as worker


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _make_clip(workspace: Path, name: str) -> Path:
    path = workspace / "clips" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"fake-{name}".encode())
    return path


def _input_probe() -> dict:
    return {
        "streams": [
            {"codec_type": "video"},
            {"codec_type": "audio"},
        ],
        "format": {"duration": "10.080"},
    }


def _output_probe() -> dict:
    return {
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1280,
                "height": 720,
                "pix_fmt": "yuv420p",
                "avg_frame_rate": "24/1",
            },
            {
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
            },
        ],
        "format": {"duration": "30.240"},
    }


def test_resolve_clip_paths_rejects_path_traversal(
    tmp_path: Path,
) -> None:
    _make_clip(tmp_path, "shot_1.mp4")

    with pytest.raises(worker.MediaWorkerError, match="受控路径"):
        worker.resolve_clip_paths(
            tmp_path,
            [
                "clips/shot_1.mp4",
                "clips/../shot_2.mp4",
                "clips/shot_3.mp4",
            ],
        )


def test_resolve_clip_paths_requires_ordered_three_shots(
    tmp_path: Path,
) -> None:
    for name in ("shot_1.mp4", "shot_2.mp4", "shot_3.mp4"):
        _make_clip(tmp_path, name)

    with pytest.raises(worker.MediaWorkerError, match="顺序"):
        worker.resolve_clip_paths(
            tmp_path,
            [
                "clips/shot_2.mp4",
                "clips/shot_1.mp4",
                "clips/shot_3.mp4",
            ],
        )


def test_build_ffmpeg_command_never_uses_shell_text(
    tmp_path: Path,
) -> None:
    inputs = [
        tmp_path / "shot_1.mp4",
        tmp_path / "shot_2.mp4",
        tmp_path / "shot_3.mp4",
    ]
    command = worker.build_ffmpeg_command(
        inputs,
        tmp_path / "final.mp4",
    )

    assert isinstance(command, list)
    assert command[0] == "ffmpeg"
    assert "concat=n=3:v=1:a=1" in command[command.index("-filter_complex") + 1]
    assert "shell=True" not in command
    assert command[-1] == str(tmp_path / "final.mp4")


def test_validate_final_media_rejects_wrong_resolution() -> None:
    probe = _output_probe()
    probe["streams"][0]["width"] = 1920

    with pytest.raises(worker.MediaWorkerError, match="width"):
        worker.validate_final_media(probe)


def test_assemble_video_writes_content_addressed_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs = [
        "clips/shot_1-1111111111111111.mp4",
        "clips/shot_2-2222222222222222.mp4",
        "clips/shot_3-3333333333333333.mp4",
    ]
    input_paths = {
        _make_clip(tmp_path, Path(value).name).resolve()
        for value in inputs
    }

    def fake_probe(path: Path) -> dict:
        if path.resolve() in input_paths:
            return _input_probe()
        return _output_probe()

    def fake_run(command: list[str]) -> CompletedProcess[str]:
        assert command[0] == "ffmpeg"
        Path(command[-1]).write_bytes(b"assembled-video")
        return CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(worker, "probe_media", fake_probe)
    monkeypatch.setattr(worker, "run_checked", fake_run)

    result = worker.assemble_video(
        "cine_test_project",
        inputs,
        workspace=tmp_path,
    )

    output_relative = result["output"]["path"]
    output_path = tmp_path / output_relative
    manifest_path = tmp_path / result["manifest_path"]

    assert result["status"] == "succeeded"
    assert output_path.read_bytes() == b"assembled-video"
    assert output_path.name.startswith("cine_test_project-")
    assert len(result["output"]["sha256"]) == 64
    assert result["output"]["media"]["duration_seconds"] == 30.24
    assert json.loads(manifest_path.read_text())["project_id"] == (
        "cine_test_project"
    )


def test_assemble_video_records_local_size_before_tos_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs = [
        "clips/shot_1-1111111111111111.mp4",
        "clips/shot_2-2222222222222222.mp4",
        "clips/shot_3-3333333333333333.mp4",
    ]
    input_paths = {
        _make_clip(tmp_path, Path(value).name).resolve()
        for value in inputs
    }

    def fake_probe(path: Path) -> dict:
        if path.resolve() in input_paths:
            return _input_probe()
        return _output_probe()

    def fake_run(command: list[str]) -> CompletedProcess[str]:
        Path(command[-1]).write_bytes(b"assembled-video")
        return CompletedProcess(command, 0, "", "")

    def delayed_tos_copy(
        _source: Path,
        destination: Path,
        _sha256: str,
    ) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"")

    monkeypatch.setattr(worker, "probe_media", fake_probe)
    monkeypatch.setattr(worker, "run_checked", fake_run)
    monkeypatch.setattr(worker, "_copy_if_needed", delayed_tos_copy)

    result = worker.assemble_video(
        "cine_test_project",
        inputs,
        workspace=tmp_path,
    )

    assert result["output"]["size_bytes"] == len(b"assembled-video")


def test_copy_if_needed_repairs_mismatched_content_addressed_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "TOS_READBACK_DELAYS_SECONDS", (0.0,))
    source_bytes = b"complete-video"
    source = tmp_path / "source.mp4"
    source.write_bytes(source_bytes)
    source_sha256 = _sha256(source_bytes)
    destination = tmp_path / f"shot_2-{source_sha256[:16]}.mp4"
    destination.write_bytes(b"interrupted-write")

    worker._copy_if_needed(source, destination, source_sha256)

    assert destination.read_bytes() == source_bytes
    assert not list(tmp_path.glob(f".{destination.name}.*.tmp"))


def test_copy_if_needed_does_not_overwrite_unrelated_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "TOS_READBACK_DELAYS_SECONDS", (0.0,))
    source_bytes = b"complete-video"
    source = tmp_path / "source.mp4"
    source.write_bytes(source_bytes)
    destination = tmp_path / "shot_2-unrelated.mp4"
    destination.write_bytes(b"existing-valid-content")

    with pytest.raises(worker.MediaWorkerError, match="不属于当前内容"):
        worker._copy_if_needed(source, destination, _sha256(source_bytes))

    assert destination.read_bytes() == b"existing-valid-content"


def test_copy_if_needed_keeps_existing_target_when_staging_is_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker, "TOS_READBACK_DELAYS_SECONDS", (0.0,))
    source_bytes = b"complete-video"
    source = tmp_path / "source.mp4"
    source.write_bytes(source_bytes)
    source_sha256 = _sha256(source_bytes)
    destination = tmp_path / f"shot_2-{source_sha256[:16]}.mp4"
    destination.write_bytes(b"interrupted-write")

    def corrupt_copy(_source: Path, target: Path) -> None:
        target.write_bytes(b"corrupt-staging-object")

    monkeypatch.setattr(worker.shutil, "copyfile", corrupt_copy)

    with pytest.raises(worker.MediaWorkerError, match="临时对象完整性"):
        worker._copy_if_needed(source, destination, source_sha256)

    assert destination.read_bytes() == b"interrupted-write"
    assert not list(tmp_path.glob(f".{destination.name}.*.tmp"))


def test_archive_video_artifacts_uses_job_file_and_cleans_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jobs = tmp_path / "archive-jobs"
    jobs.mkdir()
    job = jobs / "shot_1-task123.json"
    job.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "project_id": "cine_archive_test",
                "shot_id": "shot_1",
                "expected_duration_seconds": 10,
                "video_url": "https://example.com/video",
                "last_frame_url": (
                    "https://example.com/frame"
                ),
            }
        ),
        encoding="utf-8",
    )

    def fake_download(
        url: str,
        destination: Path,
        *,
        max_bytes: int,
    ) -> None:
        assert url.startswith("https://")
        assert max_bytes > 0
        destination.write_bytes(
            b"video-bytes"
            if destination.name == "video.mp4"
            else b"frame-bytes"
        )

    def fake_probe(path: Path) -> dict:
        if path.name == "video.mp4":
            return {
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 1280,
                        "height": 720,
                        "duration": "10.0",
                    }
                ],
                "format": {"duration": "10.0"},
            }
        return {
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "mjpeg",
                    "width": 1024,
                    "height": 576,
                }
            ],
            "format": {},
        }

    monkeypatch.setattr(
        worker,
        "_download_https",
        fake_download,
    )
    monkeypatch.setattr(worker, "probe_media", fake_probe)

    result = worker.archive_video_artifacts(
        "cine_archive_test",
        "archive-jobs/shot_1-task123.json",
        workspace=tmp_path,
    )

    assert result["status"] == "succeeded"
    assert result["clip"]["path"].startswith(
        "clips/shot_1-"
    )
    assert result["last_frame"]["path"].startswith(
        "last-frames/shot_1-"
    )
    assert not job.exists()
    assert (tmp_path / result["clip"]["path"]).is_file()
    assert (
        tmp_path / result["last_frame"]["path"]
    ).is_file()
