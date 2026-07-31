"""Deterministic media operations executed inside an AgentKit CodeEnv Sandbox.

The worker deliberately accepts a narrow, structured interface.  It never
executes model-provided shell text: FFmpeg and FFprobe arguments are assembled
as argument lists after all project and path values have been validated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Sequence


DEFAULT_WORKSPACE = Path("/home/gem/workspace")
PROJECT_ID_RE = re.compile(r"^cine_[a-z0-9][a-z0-9_-]{2,63}$")
SHOT_CLIP_RE = re.compile(r"^shot_[1-3](?:-[0-9a-f]{16})?\.mp4$")
ARCHIVE_JOB_RE = re.compile(
    r"^shot_[1-3]-[a-zA-Z0-9._-]+\.json$"
)
MAX_ARCHIVE_JOB_BYTES = 64 * 1024
MAX_VIDEO_BYTES = 500 * 1024 * 1024
MAX_IMAGE_BYTES = 30 * 1024 * 1024
TOS_READBACK_DELAYS_SECONDS = (0.0, 0.1, 0.25, 0.5, 1.0, 2.0)


class MediaWorkerError(RuntimeError):
    """Raised when an assembly request or generated artifact is invalid."""


def validate_project_id(project_id: str) -> str:
    if not PROJECT_ID_RE.fullmatch(project_id):
        raise MediaWorkerError(
            "project_id 必须匹配 cine_[a-z0-9][a-z0-9_-]{2,63}"
        )
    return project_id


def resolve_clip_paths(
    workspace: Path,
    inputs: Sequence[str],
) -> list[Path]:
    if len(inputs) != 3:
        raise MediaWorkerError("assemble 必须且只能接收三个视频片段")

    if len(set(inputs)) != 3:
        raise MediaWorkerError("三个视频片段路径不能重复")

    clips_root = (workspace / "clips").resolve()
    resolved: list[Path] = []

    for raw_path in inputs:
        relative = PurePosixPath(raw_path)
        if (
            relative.is_absolute()
            or len(relative.parts) != 2
            or relative.parts[0] != "clips"
            or not SHOT_CLIP_RE.fullmatch(relative.parts[1])
        ):
            raise MediaWorkerError(
                "输入必须是 clips/shot_1.mp4、"
                "clips/shot_1-<16位哈希>.mp4 等受控路径"
            )

        candidate = (workspace / Path(*relative.parts)).resolve()
        if not candidate.is_relative_to(clips_root):
            raise MediaWorkerError("输入路径不能离开 clips 目录")
        if not candidate.is_file():
            raise MediaWorkerError(f"视频片段不存在：{raw_path}")
        if candidate.stat().st_size <= 0:
            raise MediaWorkerError(f"视频片段为空：{raw_path}")

        resolved.append(candidate)

    expected_shots = ["shot_1", "shot_2", "shot_3"]
    actual_shots = [
        path.name.split("-", 1)[0].removesuffix(".mp4")
        for path in resolved
    ]
    if actual_shots != expected_shots:
        raise MediaWorkerError(
            "输入必须按 shot_1、shot_2、shot_3 的顺序提供"
        )

    return resolved


def run_checked(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            list(command),
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise MediaWorkerError(f"找不到媒体命令：{command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        if len(detail) > 4000:
            detail = detail[-4000:]
        raise MediaWorkerError(
            f"{command[0]} 执行失败，exit_code={exc.returncode}: {detail}"
        ) from exc


def probe_media(path: Path) -> dict[str, Any]:
    result = run_checked(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaWorkerError(f"FFprobe 返回无效 JSON：{path}") from exc


def require_input_streams(path: Path, probe: dict[str, Any]) -> None:
    streams = probe.get("streams")
    if not isinstance(streams, list):
        raise MediaWorkerError(f"无法读取媒体流：{path.name}")

    if not any(stream.get("codec_type") == "video" for stream in streams):
        raise MediaWorkerError(f"视频片段缺少视频流：{path.name}")
    if not any(stream.get("codec_type") == "audio" for stream in streams):
        raise MediaWorkerError(f"视频片段缺少音频流：{path.name}")


def build_ffmpeg_command(
    inputs: Sequence[Path],
    output_path: Path,
) -> list[str]:
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y"]
    for input_path in inputs:
        command.extend(["-i", str(input_path)])

    filters: list[str] = []
    concat_inputs: list[str] = []
    for index in range(len(inputs)):
        filters.append(
            f"[{index}:v]"
            "scale=1280:720:force_original_aspect_ratio=decrease,"
            "pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,fps=24,format=yuv420p,setpts=PTS-STARTPTS"
            f"[v{index}]"
        )
        filters.append(
            f"[{index}:a]"
            "aformat=sample_fmts=fltp:"
            "sample_rates=48000:channel_layouts=stereo,"
            "aresample=async=1:first_pts=0,"
            "asetpts=PTS-STARTPTS"
            f"[a{index}]"
        )
        concat_inputs.extend([f"[v{index}]", f"[a{index}]"])

    filters.append(
        "".join(concat_inputs)
        + f"concat=n={len(inputs)}:v=1:a=1[vout][aout]"
    )

    command.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return command


def _first_stream(
    probe: dict[str, Any],
    codec_type: str,
) -> dict[str, Any]:
    for stream in probe.get("streams", []):
        if stream.get("codec_type") == codec_type:
            return stream
    raise MediaWorkerError(f"最终视频缺少 {codec_type} 流")


def validate_final_media(probe: dict[str, Any]) -> dict[str, Any]:
    video = _first_stream(probe, "video")
    audio = _first_stream(probe, "audio")
    format_info = probe.get("format", {})

    try:
        duration = float(format_info["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MediaWorkerError("最终视频缺少合法时长") from exc

    expected_video = {
        "codec_name": "h264",
        "width": 1280,
        "height": 720,
        "pix_fmt": "yuv420p",
    }
    for field, expected in expected_video.items():
        if video.get(field) != expected:
            raise MediaWorkerError(
                f"最终视频 {field} 应为 {expected}，"
                f"实际为 {video.get(field)}"
            )

    if video.get("avg_frame_rate") not in {"24/1", "48/2"}:
        raise MediaWorkerError(
            "最终视频帧率必须为 24 fps，"
            f"实际为 {video.get('avg_frame_rate')}"
        )
    if audio.get("codec_name") != "aac":
        raise MediaWorkerError("最终音频编码必须为 AAC")
    if str(audio.get("sample_rate")) != "48000":
        raise MediaWorkerError("最终音频采样率必须为 48000 Hz")
    if audio.get("channels") != 2:
        raise MediaWorkerError("最终音频必须为双声道")
    if not 29.0 <= duration <= 32.0:
        raise MediaWorkerError(
            f"最终视频时长应约为 30 秒，实际为 {duration:.3f} 秒"
        )

    return {
        "duration_seconds": round(duration, 3),
        "video_codec": video["codec_name"],
        "width": video["width"],
        "height": video["height"],
        "pixel_format": video["pix_fmt"],
        "frame_rate": 24,
        "audio_codec": audio["codec_name"],
        "audio_sample_rate": int(audio["sample_rate"]),
        "audio_channels": audio["channels"],
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _matches_sha256_with_retry(path: Path, expected_sha256: str) -> bool:
    """Allow a TOS FUSE write to become visible before declaring mismatch."""

    for delay_seconds in TOS_READBACK_DELAYS_SECONDS:
        if delay_seconds:
            time.sleep(delay_seconds)
        try:
            if path.is_file() and sha256_file(path) == expected_sha256:
                return True
        except OSError:
            # A mounted object may briefly disappear while its write or rename
            # is being committed. Retry before surfacing a stable failure.
            continue
    return False


def _copy_if_needed(source: Path, destination: Path, sha256: str) -> None:
    """Publish a content-addressed artifact through a TOS FUSE mount safely.

    A previous interrupted write can leave a zero-length or partial object at
    the final content-addressed path. Stage and verify a fresh copy before
    replacing that recoverable residue. Files whose name does not identify the
    expected content are never overwritten.
    """

    if sha256_file(source) != sha256:
        raise MediaWorkerError(
            f"源文件哈希校验失败：{source.name}"
        )

    if destination.exists():
        if destination.is_symlink() or not destination.is_file():
            raise MediaWorkerError(
                f"目标路径不是受控普通文件：{destination.name}"
            )
        if _matches_sha256_with_retry(destination, sha256):
            return
        if sha256[:16] not in destination.name:
            raise MediaWorkerError(
                f"目标文件已存在但不属于当前内容：{destination.name}"
            )

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.with_name(
        f".{destination.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        shutil.copyfile(source, staging)
        if not _matches_sha256_with_retry(staging, sha256):
            raise MediaWorkerError(
                f"TOS 临时对象完整性校验失败：{destination.name}"
            )

        staging.replace(destination)
        if not _matches_sha256_with_retry(destination, sha256):
            raise MediaWorkerError(
                f"TOS 目标对象完整性校验失败：{destination.name}"
            )
    finally:
        try:
            staging.unlink(missing_ok=True)
        except OSError:
            # The final artifact result is authoritative; failure to clean an
            # invisible temporary FUSE entry must not mask it.
            pass


def _resolve_archive_job_path(
    workspace: Path,
    raw_path: str,
) -> Path:
    relative = PurePosixPath(raw_path)
    if (
        relative.is_absolute()
        or len(relative.parts) != 2
        or relative.parts[0] != "archive-jobs"
        or not ARCHIVE_JOB_RE.fullmatch(relative.parts[1])
    ):
        raise MediaWorkerError(
            "归档任务必须位于 archive-jobs/shot_<n>-*.json"
        )
    jobs_root = (workspace / "archive-jobs").resolve()
    candidate = (
        workspace / Path(*relative.parts)
    ).resolve()
    if not candidate.is_relative_to(jobs_root):
        raise MediaWorkerError(
            "归档任务路径不能离开 archive-jobs 目录"
        )
    if not candidate.is_file():
        raise MediaWorkerError("归档任务描述不存在")
    if not 0 < candidate.stat().st_size <= MAX_ARCHIVE_JOB_BYTES:
        raise MediaWorkerError("归档任务描述大小无效")
    return candidate


def _download_https(
    url: str,
    destination: Path,
    *,
    max_bytes: int,
) -> None:
    if not url.startswith("https://"):
        raise MediaWorkerError("媒体下载地址必须使用 HTTPS")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CineAgent-Sandbox/1.0"},
    )
    total = 0
    try:
        with urllib.request.urlopen(
            request,
            timeout=300,
        ) as response:
            content_length = response.headers.get(
                "Content-Length"
            )
            if (
                content_length
                and content_length.isdigit()
                and int(content_length) > max_bytes
            ):
                raise MediaWorkerError("媒体产物超过大小限制")
            with destination.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise MediaWorkerError(
                            "媒体产物超过大小限制"
                        )
                    output.write(chunk)
    except MediaWorkerError:
        raise
    except (
        urllib.error.HTTPError,
        urllib.error.URLError,
        TimeoutError,
    ) as exc:
        raise MediaWorkerError(
            "Sandbox 下载媒体产物失败"
        ) from exc
    if total <= 0:
        raise MediaWorkerError("Sandbox 下载的媒体产物为空")


def _source_video_media(
    probe: dict[str, Any],
    *,
    expected_duration_seconds: int,
) -> dict[str, Any]:
    video = _first_stream(probe, "video")
    format_info = probe.get("format", {})
    try:
        width = int(video["width"])
        height = int(video["height"])
        duration = float(
            format_info.get("duration")
            or video["duration"]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise MediaWorkerError(
            "视频产物缺少尺寸或时长"
        ) from exc
    if width <= 0 or height <= 0:
        raise MediaWorkerError("视频产物尺寸无效")
    if abs(width / height - 16 / 9) > 0.05:
        raise MediaWorkerError(
            f"视频产物不是 16:9：{width}x{height}"
        )
    if abs(duration - expected_duration_seconds) > 2.0:
        raise MediaWorkerError(
            "视频产物时长不符合镜头定义："
            f"expected={expected_duration_seconds}, "
            f"actual={duration:.3f}"
        )
    return {
        "codec_name": video.get("codec_name"),
        "width": width,
        "height": height,
        "duration_seconds": round(duration, 3),
    }


def _last_frame_media(
    probe: dict[str, Any],
    *,
    video_width: int,
    video_height: int,
) -> tuple[dict[str, Any], str, str]:
    stream = _first_stream(probe, "video")
    try:
        width = int(stream["width"])
        height = int(stream["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MediaWorkerError(
            "尾帧产物缺少有效尺寸"
        ) from exc
    if width < 512 or height < 288:
        raise MediaWorkerError(
            f"尾帧分辨率过低：{width}x{height}"
        )
    if abs(width / height - video_width / video_height) > 0.02:
        raise MediaWorkerError(
            "尾帧宽高比与视频不一致："
            f"video={video_width}x{video_height}, "
            f"frame={width}x{height}"
        )
    codec = str(stream.get("codec_name") or "")
    formats = {
        "png": (".png", "image/png"),
        "mjpeg": (".jpg", "image/jpeg"),
        "jpeg": (".jpg", "image/jpeg"),
        "webp": (".webp", "image/webp"),
    }
    if codec not in formats:
        raise MediaWorkerError(
            f"不支持的尾帧图片编码：{codec}"
        )
    suffix, content_type = formats[codec]
    return (
        {
            "codec_name": codec,
            "width": width,
            "height": height,
        },
        suffix,
        content_type,
    )


def archive_video_artifacts(
    project_id: str,
    job: str,
    *,
    workspace: Path = DEFAULT_WORKSPACE,
) -> dict[str, Any]:
    validate_project_id(project_id)
    workspace = workspace.resolve()
    job_path = _resolve_archive_job_path(workspace, job)
    try:
        try:
            payload = json.loads(
                job_path.read_text(encoding="utf-8")
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MediaWorkerError(
                "归档任务描述不是有效 JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise MediaWorkerError("归档任务描述顶层必须是对象")
        if payload.get("project_id") != project_id:
            raise MediaWorkerError("归档任务 project_id 不一致")
        shot_id = payload.get("shot_id")
        if shot_id not in {"shot_1", "shot_2", "shot_3"}:
            raise MediaWorkerError("归档任务 shot_id 无效")
        if not job_path.name.startswith(f"{shot_id}-"):
            raise MediaWorkerError(
                "归档任务文件名与 shot_id 不一致"
            )
        expected_duration = payload.get(
            "expected_duration_seconds"
        )
        if (
            not isinstance(expected_duration, int)
            or not 5 <= expected_duration <= 15
        ):
            raise MediaWorkerError("归档任务镜头时长无效")
        video_url = payload.get("video_url")
        frame_url = payload.get("last_frame_url")
        if not isinstance(video_url, str) or not isinstance(
            frame_url, str
        ):
            raise MediaWorkerError("归档任务缺少媒体下载地址")

        with tempfile.TemporaryDirectory(
            prefix=f"{project_id}-{shot_id}-",
            dir="/tmp",
        ) as temporary_directory:
            temporary_root = Path(temporary_directory)
            video_source = temporary_root / "video.mp4"
            frame_source = temporary_root / "last-frame.bin"
            _download_https(
                video_url,
                video_source,
                max_bytes=MAX_VIDEO_BYTES,
            )
            _download_https(
                frame_url,
                frame_source,
                max_bytes=MAX_IMAGE_BYTES,
            )

            video_media = _source_video_media(
                probe_media(video_source),
                expected_duration_seconds=expected_duration,
            )
            frame_media, frame_suffix, frame_content_type = (
                _last_frame_media(
                    probe_media(frame_source),
                    video_width=video_media["width"],
                    video_height=video_media["height"],
                )
            )
            video_sha256 = sha256_file(video_source)
            frame_sha256 = sha256_file(frame_source)
            # TOS FUSE may briefly report a zero-length destination
            # immediately after copyfile returns. The downloaded source is
            # the byte stream that was hashed and probed, so capture its
            # authoritative size before leaving the temporary directory.
            video_size_bytes = video_source.stat().st_size
            frame_size_bytes = frame_source.stat().st_size
            clip_relative = PurePosixPath("clips") / (
                f"{shot_id}-{video_sha256[:16]}.mp4"
            )
            frame_relative = PurePosixPath("last-frames") / (
                f"{shot_id}-{frame_sha256[:16]}{frame_suffix}"
            )
            clip_path = workspace / Path(
                *clip_relative.parts
            )
            frame_path = workspace / Path(
                *frame_relative.parts
            )
            _copy_if_needed(
                video_source,
                clip_path,
                video_sha256,
            )
            _copy_if_needed(
                frame_source,
                frame_path,
                frame_sha256,
            )

        return {
            "schema_version": 1,
            "project_id": project_id,
            "shot_id": shot_id,
            "status": "succeeded",
            "clip": {
                "path": clip_relative.as_posix(),
                "sha256": video_sha256,
                "size_bytes": video_size_bytes,
                "content_type": "video/mp4",
                "media": video_media,
            },
            "last_frame": {
                "path": frame_relative.as_posix(),
                "sha256": frame_sha256,
                "size_bytes": frame_size_bytes,
                "content_type": frame_content_type,
                "media": frame_media,
            },
        }
    finally:
        # 下载地址属于短期敏感信息，无论成功失败都删除任务描述。
        job_path.unlink(missing_ok=True)


def assemble_video(
    project_id: str,
    inputs: Sequence[str],
    *,
    workspace: Path = DEFAULT_WORKSPACE,
) -> dict[str, Any]:
    validate_project_id(project_id)
    workspace = workspace.resolve()
    clip_paths = resolve_clip_paths(workspace, inputs)

    input_manifest: list[dict[str, Any]] = []
    for raw_path, clip_path in zip(inputs, clip_paths, strict=True):
        input_probe = probe_media(clip_path)
        require_input_streams(clip_path, input_probe)
        input_manifest.append(
            {
                "path": raw_path,
                "sha256": sha256_file(clip_path),
                "size_bytes": clip_path.stat().st_size,
            }
        )

    with tempfile.TemporaryDirectory(
        prefix=f"{project_id}-",
        dir="/tmp",
    ) as temporary_directory:
        temporary_output = Path(temporary_directory) / "assembled.mp4"
        run_checked(build_ffmpeg_command(clip_paths, temporary_output))

        if (
            not temporary_output.is_file()
            or temporary_output.stat().st_size <= 0
        ):
            raise MediaWorkerError("FFmpeg 未生成有效的最终视频")

        media = validate_final_media(probe_media(temporary_output))
        output_sha256 = sha256_file(temporary_output)
        output_size_bytes = temporary_output.stat().st_size
        output_name = f"{project_id}-{output_sha256[:16]}.mp4"
        output_relative = PurePosixPath("final") / output_name
        output_path = workspace / Path(*output_relative.parts)
        _copy_if_needed(temporary_output, output_path, output_sha256)

    result = {
        "schema_version": 1,
        "project_id": project_id,
        "status": "succeeded",
        "inputs": input_manifest,
        "output": {
            "path": output_relative.as_posix(),
            "sha256": output_sha256,
            "size_bytes": output_size_bytes,
            "content_type": "video/mp4",
            "media": media,
        },
    }

    manifest_path = output_path.with_suffix(".json")
    manifest_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    result["manifest_path"] = (
        PurePosixPath("final") / manifest_path.name
    ).as_posix()
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="CineAgent Sandbox 媒体 Worker"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    assemble_parser = subparsers.add_parser(
        "assemble",
        help="标准化并拼接三个视频片段",
    )
    assemble_parser.add_argument("project_id")
    assemble_parser.add_argument(
        "--input",
        action="append",
        dest="inputs",
        required=True,
        help="项目挂载根目录下的 clips/shot_*.mp4；必须提供三次",
    )
    assemble_parser.add_argument(
        "--workspace",
        type=Path,
        default=DEFAULT_WORKSPACE,
        help=argparse.SUPPRESS,
    )
    archive_parser = subparsers.add_parser(
        "archive",
        help="下载、校验并归档一个镜头的视频和尾帧",
    )
    archive_parser.add_argument("project_id")
    archive_parser.add_argument(
        "--job",
        required=True,
        help="项目挂载根目录下的 archive-jobs/shot_*.json",
    )
    archive_parser.add_argument(
        "--workspace",
        type=Path,
        default=DEFAULT_WORKSPACE,
        help=argparse.SUPPRESS,
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "assemble":
            result = assemble_video(
                args.project_id,
                args.inputs,
                workspace=args.workspace,
            )
        elif args.command == "archive":
            result = archive_video_artifacts(
                args.project_id,
                args.job,
                workspace=args.workspace,
            )
        else:  # pragma: no cover - argparse prevents this branch
            raise MediaWorkerError(f"未知命令：{args.command}")
    except MediaWorkerError as exc:
        print(
            json.dumps(
                {"status": "failed", "error": str(exc)},
                ensure_ascii=False,
            )
        )
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
