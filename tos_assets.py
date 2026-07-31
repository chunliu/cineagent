from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import tos

from domain_models import PROJECT_ID_PATTERN


DEFAULT_PRESIGNED_URL_EXPIRES_SECONDS = 24 * 60 * 60
SHOT_ID_PATTERN = re.compile(r"^shot_[1-3]$")
ArtifactKind = Literal[
    "storyboards",
    "clips",
    "last-frames",
]


class TosAssetError(RuntimeError):
    """TOS 素材发布或预签名失败。"""


@dataclass(frozen=True)
class TosObjectRef:
    bucket: str
    key: str
    sha256: str
    size_bytes: int
    reused: bool


def parse_tos_uri(tos_uri: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"tos://([^/]+)/(.+)",
        tos_uri,
    )
    if match is None:
        raise TosAssetError(
            f"非法 TOS URI: {tos_uri!r}"
        )

    return match.group(1), match.group(2)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(
            lambda: source.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)
    return digest.hexdigest()


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise TosAssetError(f"未配置 {name}")
    return value


def _runtime_role_name() -> str | None:
    explicit_role = os.getenv("TOS_ROLE_NAME", "").strip()
    if explicit_role:
        return explicit_role

    role_trn = os.getenv("RUNTIME_IAM_ROLE_TRN", "").strip()
    if not role_trn:
        return None
    match = re.fullmatch(
        r"trn:iam::\d+:role/([A-Za-z0-9+=,.@_-]{1,128})",
        role_trn,
    )
    if match is None:
        raise TosAssetError("RUNTIME_IAM_ROLE_TRN 格式无效")
    return match.group(1)


def _load_tos_client() -> tuple[tos.TosClientV2, str]:
    endpoint = _required_env("TOS_ENDPOINT")
    region = _required_env("TOS_REGION")
    bucket = _required_env("TOS_BUCKET")
    access_key = (
        os.getenv("TOS_ACCESS_KEY")
        or os.getenv("VOLCENGINE_ACCESS_KEY")
        or ""
    )
    secret_key = (
        os.getenv("TOS_SECRET_KEY")
        or os.getenv("VOLCENGINE_SECRET_KEY")
        or ""
    )

    security_token = (
        os.getenv("TOS_SECURITY_TOKEN")
        or os.getenv("VOLCENGINE_SESSION_TOKEN")
        or os.getenv("VOLCENGINE_SECURITY_TOKEN")
    )
    if security_token and (
        not security_token.isascii()
        or "<" in security_token
        or ">" in security_token
    ):
        raise TosAssetError(
            "TOS_SECURITY_TOKEN 仍是无效占位值；"
            "长期 AK/SK 场景请删除该变量，"
            "临时凭证场景请填写真实 Token"
        )

    if bool(access_key) != bool(secret_key):
        raise TosAssetError("TOS 访问凭据必须同时配置 AK 和 SK")

    if access_key and secret_key:
        client = tos.TosClientV2(
            access_key,
            secret_key,
            endpoint,
            region,
            security_token=security_token or None,
        )
    else:
        role_name = _runtime_role_name()
        if role_name is None:
            raise TosAssetError(
                "未配置 TOS AK/SK，且未发现 Runtime IAM Role"
            )
        client = tos.TosClientV2(
            endpoint=endpoint,
            region=region,
            credentials_provider=tos.EcsCredentialsProvider(
                role_name
            ),
        )
    return client, bucket


def build_storyboard_object_key(
    project_id: str,
    shot_id: str,
    content_sha256: str,
    suffix: str,
) -> str:
    if re.fullmatch(PROJECT_ID_PATTERN, project_id) is None:
        raise TosAssetError(
            f"非法 project_id: {project_id!r}"
        )

    if SHOT_ID_PATTERN.fullmatch(shot_id) is None:
        raise TosAssetError(f"非法 shot_id: {shot_id!r}")

    if re.fullmatch(r"[0-9a-f]{64}", content_sha256) is None:
        raise TosAssetError("content_sha256 必须是 64 位小写十六进制")

    normalized_suffix = suffix.lower()
    if normalized_suffix not in {
        ".jpeg",
        ".jpg",
        ".png",
        ".webp",
    }:
        raise TosAssetError(
            f"不支持的故事板文件格式: {suffix!r}"
        )

    return (
        f"cineagentv2/projects/{project_id}/storyboards/"
        f"{shot_id}-{content_sha256[:16]}{normalized_suffix}"
    )


def build_generated_artifact_object_key(
    project_id: str,
    shot_id: str,
    content_sha256: str,
    suffix: str,
    artifact_kind: Literal["clips", "last-frames"],
) -> str:
    if re.fullmatch(PROJECT_ID_PATTERN, project_id) is None:
        raise TosAssetError(
            f"非法 project_id: {project_id!r}"
        )

    if SHOT_ID_PATTERN.fullmatch(shot_id) is None:
        raise TosAssetError(f"非法 shot_id: {shot_id!r}")

    if re.fullmatch(r"[0-9a-f]{64}", content_sha256) is None:
        raise TosAssetError("content_sha256 必须是 64 位小写十六进制")

    normalized_suffix = suffix.lower()
    allowed_suffixes = {
        "clips": {".mp4", ".mov"},
        "last-frames": {".png", ".jpeg", ".jpg", ".webp"},
    }
    if normalized_suffix not in allowed_suffixes[artifact_kind]:
        raise TosAssetError(
            f"{artifact_kind} 不支持文件格式: {suffix!r}"
        )

    return (
        f"cineagentv2/projects/{project_id}/{artifact_kind}/"
        f"{shot_id}-{content_sha256[:16]}{normalized_suffix}"
    )


def build_worker_object_key(
    project_id: str,
    content_sha256: str,
) -> str:
    if re.fullmatch(PROJECT_ID_PATTERN, project_id) is None:
        raise TosAssetError(
            f"非法 project_id: {project_id!r}"
        )
    if re.fullmatch(r"[0-9a-f]{64}", content_sha256) is None:
        raise TosAssetError("content_sha256 必须是 64 位小写十六进制")

    return (
        f"cineagentv2/projects/{project_id}/worker/"
        f"sandbox_media_worker-{content_sha256[:16]}.py"
    )


def _publish_file(
    project_id: str,
    shot_id: str,
    local_path: str | Path,
    artifact_kind: ArtifactKind,
) -> TosObjectRef:
    source = Path(local_path)
    if not source.is_file():
        raise TosAssetError(
            f"故事板文件不存在: {source}"
        )

    size_bytes = source.stat().st_size
    if size_bytes <= 0:
        raise TosAssetError(
            f"故事板文件为空: {source}"
        )

    content_sha256 = _sha256_file(source)
    if artifact_kind == "storyboards":
        object_key = build_storyboard_object_key(
            project_id,
            shot_id,
            content_sha256,
            source.suffix,
        )
    else:
        object_key = build_generated_artifact_object_key(
            project_id,
            shot_id,
            content_sha256,
            source.suffix,
            artifact_kind,
        )

    client, bucket = _load_tos_client()
    reused = False

    try:
        client.head_object(bucket, object_key)
        reused = True
    except tos.exceptions.TosServerError as exc:
        if exc.status_code != 404:
            raise TosAssetError(
                "检查 TOS 对象失败："
                f"http_status={exc.status_code}, "
                f"code={exc.code}"
            ) from exc

    if not reused:
        content_type = (
            mimetypes.guess_type(source.name)[0]
            or "application/octet-stream"
        )
        try:
            client.put_object_from_file(
                bucket,
                object_key,
                str(source),
                content_length=size_bytes,
                content_type=content_type,
                forbid_overwrite=True,
                meta={
                    "cineagent-project-id": project_id,
                    "cineagent-shot-id": shot_id,
                    "cineagent-sha256": content_sha256,
                },
            )
        except (
            tos.exceptions.TosClientError,
            tos.exceptions.TosServerError,
        ) as exc:
            raise TosAssetError(
                "上传故事板到 TOS 失败："
                f"{type(exc).__name__}"
            ) from exc

    return TosObjectRef(
        bucket=bucket,
        key=object_key,
        sha256=content_sha256,
        size_bytes=size_bytes,
        reused=reused,
    )


def publish_storyboard(
    project_id: str,
    shot_id: str,
    local_path: str | Path,
) -> TosObjectRef:
    return _publish_file(
        project_id,
        shot_id,
        local_path,
        "storyboards",
    )


def publish_generated_artifact(
    project_id: str,
    shot_id: str,
    local_path: str | Path,
    artifact_kind: Literal["clips", "last-frames"],
) -> TosObjectRef:
    return _publish_file(
        project_id,
        shot_id,
        local_path,
        artifact_kind,
    )


def publish_project_worker(
    project_id: str,
    local_path: str | Path,
) -> TosObjectRef:
    source = Path(local_path)
    if not source.is_file():
        raise TosAssetError(f"Sandbox Worker 不存在: {source}")
    if source.suffix.lower() != ".py":
        raise TosAssetError("Sandbox Worker 必须是 Python 文件")

    size_bytes = source.stat().st_size
    if size_bytes <= 0:
        raise TosAssetError("Sandbox Worker 文件为空")

    content_sha256 = _sha256_file(source)
    object_key = build_worker_object_key(
        project_id,
        content_sha256,
    )
    client, bucket = _load_tos_client()
    reused = False

    try:
        client.head_object(bucket, object_key)
        reused = True
    except tos.exceptions.TosServerError as exc:
        if exc.status_code != 404:
            raise TosAssetError(
                "检查 Sandbox Worker 失败："
                f"http_status={exc.status_code}, code={exc.code}"
            ) from exc

    if not reused:
        try:
            client.put_object_from_file(
                bucket,
                object_key,
                str(source),
                content_length=size_bytes,
                content_type="text/x-python",
                forbid_overwrite=True,
                meta={
                    "cineagent-project-id": project_id,
                    "cineagent-sha256": content_sha256,
                    "cineagent-artifact-kind": "sandbox-worker",
                },
            )
        except (
            tos.exceptions.TosClientError,
            tos.exceptions.TosServerError,
        ) as exc:
            raise TosAssetError(
                "上传 Sandbox Worker 到 TOS 失败："
                f"{type(exc).__name__}"
            ) from exc

    return TosObjectRef(
        bucket=bucket,
        key=object_key,
        sha256=content_sha256,
        size_bytes=size_bytes,
        reused=reused,
    )


def verify_tos_object(
    bucket: str,
    object_key: str,
    *,
    expected_sha256: str | None = None,
    expected_size_bytes: int | None = None,
) -> int:
    client, configured_bucket = _load_tos_client()
    if bucket != configured_bucket:
        raise TosAssetError(
            "TOS URI 的 Bucket 与当前配置不一致"
        )

    try:
        head = client.head_object(bucket, object_key)
    except tos.exceptions.TosServerError as exc:
        raise TosAssetError(
            "TOS 对象不可用："
            f"http_status={exc.status_code}, "
            f"code={exc.code}"
        ) from exc

    if (
        expected_size_bytes is not None
        and head.content_length != expected_size_bytes
    ):
        raise TosAssetError(
            "TOS 对象大小与 ProjectState 不一致"
        )

    if expected_sha256 is not None:
        metadata = getattr(head, "meta", {}) or {}
        stored_sha256 = metadata.get(
            "cineagent-sha256"
        )
        metadata_matches = (
            stored_sha256 == expected_sha256
        )
        legacy_content_addressed_key_matches = (
            stored_sha256 is None
            and expected_sha256[:16] in object_key
        )
        if not (
            metadata_matches
            or legacy_content_addressed_key_matches
        ):
            raise TosAssetError(
                "TOS 对象 SHA-256 与 ProjectState 不一致"
            )
    return int(head.content_length)


def download_tos_object(
    bucket: str,
    object_key: str,
    target_path: str | Path,
    *,
    max_bytes: int = 20 * 1024 * 1024,
) -> Path:
    """下载私有 TOS 对象到原子替换的本地缓存文件。"""

    if max_bytes <= 0:
        raise TosAssetError("max_bytes 必须大于 0")
    target = Path(target_path)
    client, configured_bucket = _load_tos_client()
    if bucket != configured_bucket:
        raise TosAssetError(
            "TOS URI 的 Bucket 与当前配置不一致"
        )

    try:
        head = client.head_object(bucket, object_key)
        content_length = getattr(head, "content_length", None)
        if (
            isinstance(content_length, int)
            and content_length > max_bytes
        ):
            raise TosAssetError("TOS 对象超过下载大小限制")
        response = client.get_object(bucket, object_key)
        content = response.read(max_bytes + 1)
    except TosAssetError:
        raise
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "下载 TOS 对象失败："
            f"{type(exc).__name__}"
        ) from exc

    if not content:
        raise TosAssetError("TOS 下载对象为空")
    if len(content) > max_bytes:
        raise TosAssetError("TOS 对象超过下载大小限制")

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / (
        f".{target.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary.write_bytes(content)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def read_tos_json_object(
    bucket: str,
    object_key: str,
    *,
    max_bytes: int = 1024 * 1024,
) -> dict:
    if max_bytes <= 0:
        raise TosAssetError("max_bytes 必须大于 0")

    client, configured_bucket = _load_tos_client()
    if bucket != configured_bucket:
        raise TosAssetError(
            "TOS JSON 对象的 Bucket 与当前配置不一致"
        )

    try:
        head = client.head_object(bucket, object_key)
        content_length = getattr(head, "content_length", None)
        if (
            isinstance(content_length, int)
            and content_length > max_bytes
        ):
            raise TosAssetError("TOS JSON 对象超过大小限制")

        response = client.get_object(
            bucket,
            object_key,
            range_start=0,
            range_end=max_bytes,
        )
        content = response.read(max_bytes + 1)
    except TosAssetError:
        raise
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "读取 TOS JSON 对象失败："
            f"{type(exc).__name__}"
        ) from exc

    if len(content) > max_bytes:
        raise TosAssetError("TOS JSON 对象超过大小限制")
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TosAssetError("TOS 对象不是有效的 UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise TosAssetError("TOS JSON 顶层必须是对象")
    return payload


def read_tos_json_object_if_exists(
    object_key: str,
    *,
    max_bytes: int = 1024 * 1024,
    require_integrity_metadata: bool = True,
) -> dict[str, Any] | None:
    """读取当前配置 Bucket 中的 JSON；对象不存在时返回 None。"""

    if not object_key or ".." in Path(object_key).parts:
        raise TosAssetError("非法的 TOS JSON object_key")
    if max_bytes <= 0:
        raise TosAssetError("max_bytes 必须大于 0")

    client, bucket = _load_tos_client()
    try:
        head = client.head_object(bucket, object_key)
    except tos.exceptions.TosServerError as exc:
        if exc.status_code == 404:
            return None
        raise TosAssetError(
            "检查 TOS JSON 对象失败："
            f"http_status={exc.status_code}, code={exc.code}"
        ) from exc
    except tos.exceptions.TosClientError as exc:
        raise TosAssetError(
            "检查 TOS JSON 对象失败：TosClientError"
        ) from exc

    content_length = getattr(head, "content_length", None)
    if (
        isinstance(content_length, int)
        and content_length > max_bytes
    ):
        raise TosAssetError("TOS JSON 对象超过大小限制")

    try:
        response = client.get_object(
            bucket,
            object_key,
            range_start=0,
            range_end=max_bytes,
        )
        content = response.read(max_bytes + 1)
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "读取 TOS JSON 对象失败："
            f"{type(exc).__name__}"
        ) from exc

    if len(content) > max_bytes:
        raise TosAssetError("TOS JSON 对象超过大小限制")
    metadata = getattr(head, "meta", {}) or {}
    expected_sha256 = metadata.get("cineagent-sha256")
    if require_integrity_metadata:
        if (
            not isinstance(expected_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None
            or hashlib.sha256(content).hexdigest() != expected_sha256
        ):
            raise TosAssetError("TOS JSON 对象完整性校验失败")
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TosAssetError("TOS 对象不是有效的 UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise TosAssetError("TOS JSON 顶层必须是对象")
    return payload


def list_tos_object_keys(
    *,
    prefix: str,
    continuation_token: str | None = None,
    max_keys: int = 100,
) -> tuple[list[str], str | None]:
    """分页列出当前 Bucket 中指定前缀的对象键。"""

    if not prefix or ".." in Path(prefix).parts:
        raise TosAssetError("非法的 TOS prefix")
    if not 1 <= max_keys <= 1000:
        raise TosAssetError("max_keys 必须在 1 到 1000 之间")

    client, bucket = _load_tos_client()
    try:
        result = client.list_objects_type2(
            bucket,
            prefix=prefix,
            continuation_token=continuation_token,
            max_keys=max_keys,
            list_only_once=True,
        )
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "列出 TOS 对象失败："
            f"{type(exc).__name__}"
        ) from exc

    keys = [
        item.key
        for item in (getattr(result, "contents", None) or [])
        if isinstance(getattr(item, "key", None), str)
    ]
    next_token = getattr(result, "next_continuation_token", None)
    return keys, next_token or None


def write_tos_json_object(
    object_key: str,
    payload: dict[str, Any],
    *,
    max_bytes: int = 1024 * 1024,
    metadata: dict[str, str] | None = None,
    artifact_kind: str = "project-state",
    if_match: str | None = None,
    forbid_overwrite: bool | None = None,
) -> str | None:
    """将小型 JSON 对象写入当前配置的私有 TOS Bucket。"""

    if not object_key or ".." in Path(object_key).parts:
        raise TosAssetError("非法的 TOS JSON object_key")
    if max_bytes <= 0:
        raise TosAssetError("max_bytes 必须大于 0")

    content = (
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    if len(content) > max_bytes:
        raise TosAssetError("待写入的 TOS JSON 对象超过大小限制")

    digest = hashlib.sha256(content).hexdigest()
    safe_metadata = {
        "cineagent-sha256": digest,
        "cineagent-artifact-kind": artifact_kind,
        **(metadata or {}),
    }
    client, bucket = _load_tos_client()
    try:
        result = client.put_object(
            bucket,
            object_key,
            content=content,
            content_length=len(content),
            content_type="application/json",
            content_sha256=digest,
            meta=safe_metadata,
            if_match=if_match,
            forbid_overwrite=forbid_overwrite,
        )
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "写入 TOS JSON 对象失败："
            f"{type(exc).__name__}"
        ) from exc
    return getattr(result, "etag", None)


def get_tos_object_etag_if_exists(
    object_key: str,
) -> str | None:
    """返回当前 Bucket 对象 ETag；对象不存在时返回 None。"""

    if not object_key or ".." in Path(object_key).parts:
        raise TosAssetError("非法的 TOS object_key")
    client, bucket = _load_tos_client()
    try:
        head = client.head_object(bucket, object_key)
    except tos.exceptions.TosServerError as exc:
        if exc.status_code == 404:
            return None
        raise TosAssetError(
            "检查 TOS 对象版本失败："
            f"http_status={exc.status_code}, code={exc.code}"
        ) from exc
    except tos.exceptions.TosClientError as exc:
        raise TosAssetError(
            "检查 TOS 对象版本失败：TosClientError"
        ) from exc
    return getattr(head, "etag", None)


def delete_tos_object_if_exists(
    object_key: str,
) -> None:
    """精确删除当前 Bucket 中的单个对象；不存在视为成功。"""

    if not object_key or ".." in Path(object_key).parts:
        raise TosAssetError("非法的 TOS object_key")
    client, bucket = _load_tos_client()
    try:
        client.delete_object(bucket, object_key)
    except tos.exceptions.TosServerError as exc:
        if exc.status_code == 404:
            return
        raise TosAssetError(
            "删除 TOS 对象失败："
            f"http_status={exc.status_code}, code={exc.code}"
        ) from exc
    except tos.exceptions.TosClientError as exc:
        raise TosAssetError(
            "删除 TOS 对象失败：TosClientError"
        ) from exc


def create_presigned_get_url(
    object_key: str,
    *,
    expires_seconds: int = (
        DEFAULT_PRESIGNED_URL_EXPIRES_SECONDS
    ),
) -> str:
    if not object_key:
        raise TosAssetError("object_key 不能为空")

    if not 60 <= expires_seconds <= 7 * 24 * 60 * 60:
        raise TosAssetError(
            "预签名 URL 有效期必须在 60 秒到 7 天之间"
        )

    client, bucket = _load_tos_client()

    try:
        result = client.pre_signed_url(
            tos.HttpMethodType.Http_Method_Get,
            bucket,
            object_key,
            expires=expires_seconds,
        )
    except (
        tos.exceptions.TosClientError,
        tos.exceptions.TosServerError,
    ) as exc:
        raise TosAssetError(
            "生成 TOS 预签名 URL 失败："
            f"{type(exc).__name__}"
        ) from exc

    signed_url = result.signed_url
    if not signed_url:
        raise TosAssetError(
            "TOS SDK 未返回预签名 URL"
        )

    return signed_url
