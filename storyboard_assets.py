from __future__ import annotations

import hashlib
import mimetypes
import os
from pathlib import Path, PurePosixPath

from domain_models import StoryboardArtifactRef
from project_store import uses_tos_state_backend
from tos_assets import (
    TosAssetError,
    TosObjectRef,
    download_tos_object,
    parse_tos_uri,
    publish_storyboard,
    verify_tos_object,
)


DEFAULT_ARTIFACT_ROOT = Path("artifacts")
STORYBOARD_MAX_BYTES = 20 * 1024 * 1024


class StoryboardAssetError(RuntimeError):
    """故事板持久化、校验或本地恢复失败。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(
            lambda: source.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)
    return digest.hexdigest()


def _content_type(path: Path) -> str:
    return (
        mimetypes.guess_type(path.name)[0]
        or "application/octet-stream"
    )


def _remote_ref(
    local_path: Path,
    published: TosObjectRef,
) -> StoryboardArtifactRef:
    return StoryboardArtifactRef(
        local_path=str(local_path),
        tos_uri=f"tos://{published.bucket}/{published.key}",
        sha256=published.sha256,
        size_bytes=published.size_bytes,
        content_type=_content_type(local_path),
    )


def persist_storyboard_artifact(
    project_id: str,
    shot_id: str,
    local_path: str | Path,
    *,
    require_remote: bool | None = None,
) -> StoryboardArtifactRef:
    source = Path(local_path)
    if not source.is_file():
        raise StoryboardAssetError(
            f"故事板本地文件不存在：{source}"
        )
    if source.stat().st_size <= 0:
        raise StoryboardAssetError(
            f"故事板本地文件为空：{source}"
        )

    should_publish = (
        uses_tos_state_backend()
        if require_remote is None
        else require_remote
    )
    if not should_publish:
        return StoryboardArtifactRef(local_path=str(source))

    try:
        published = publish_storyboard(
            project_id,
            shot_id,
            source,
        )
    except TosAssetError as exc:
        raise StoryboardAssetError(
            f"故事板上传 TOS 失败：{exc}"
        ) from exc
    return _remote_ref(source, published)


def verify_storyboard_artifact(
    artifact: StoryboardArtifactRef,
) -> bool:
    if artifact.tos_uri is not None:
        bucket, key = parse_tos_uri(artifact.tos_uri)
        try:
            verify_tos_object(bucket, key)
        except TosAssetError as exc:
            raise StoryboardAssetError(
                f"故事板 TOS 对象不可用：{exc}"
            ) from exc
        return True

    if artifact.local_path is None:
        return False
    path = Path(artifact.local_path)
    return path.is_file() and path.stat().st_size > 0


def ensure_remote_storyboard(
    project_id: str,
    shot_id: str,
    artifact: StoryboardArtifactRef,
) -> StoryboardArtifactRef:
    if artifact.tos_uri is not None:
        verify_storyboard_artifact(artifact)
        return artifact
    if artifact.local_path is None:
        raise StoryboardAssetError(
            f"{shot_id} 没有可发布的本地故事板"
        )
    return persist_storyboard_artifact(
        project_id,
        shot_id,
        artifact.local_path,
        require_remote=True,
    )


def _cache_path(
    project_id: str,
    artifact: StoryboardArtifactRef,
) -> Path:
    if artifact.tos_uri is None:
        if artifact.local_path is None:
            raise StoryboardAssetError("故事板没有可用路径")
        return Path(artifact.local_path)

    _, key = parse_tos_uri(artifact.tos_uri)
    filename = PurePosixPath(key).name
    root = Path(
        os.getenv(
            "CINEAGENT_ARTIFACT_ROOT",
            str(DEFAULT_ARTIFACT_ROOT),
        )
    )
    return root / project_id / "storyboards" / filename


def materialize_storyboard(
    project_id: str,
    shot_id: str,
    artifact: StoryboardArtifactRef,
) -> Path:
    target = _cache_path(project_id, artifact)
    if target.is_file() and target.stat().st_size > 0:
        if (
            artifact.sha256 is not None
            and _sha256_file(target) != artifact.sha256
        ):
            target.unlink()
        else:
            return target

    if artifact.tos_uri is None:
        raise StoryboardAssetError(
            f"{shot_id} 的本地故事板不存在且没有 TOS 备份"
        )

    bucket, key = parse_tos_uri(artifact.tos_uri)
    try:
        download_tos_object(
            bucket,
            key,
            target,
            max_bytes=STORYBOARD_MAX_BYTES,
        )
    except TosAssetError as exc:
        raise StoryboardAssetError(
            f"恢复故事板缓存失败：{exc}"
        ) from exc

    if (
        artifact.sha256 is not None
        and _sha256_file(target) != artifact.sha256
    ):
        target.unlink(missing_ok=True)
        raise StoryboardAssetError(
            f"{shot_id} 的故事板 SHA-256 校验失败"
        )
    if (
        artifact.size_bytes is not None
        and target.stat().st_size != artifact.size_bytes
    ):
        target.unlink(missing_ok=True)
        raise StoryboardAssetError(
            f"{shot_id} 的故事板大小校验失败"
        )
    return target
