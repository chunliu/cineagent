import os
import re
from pathlib import Path
from uuid import uuid4

from domain_models import PROJECT_ID_PATTERN, ProjectState
from tos_assets import (
    TosAssetError,
    get_tos_object_etag_if_exists,
    list_tos_object_keys,
    read_tos_json_object_if_exists,
    write_tos_json_object,
)


DEFAULT_STATE_DIR = Path("local_state")
STATE_BACKEND_ENV = "CINEAGENT_STATE_BACKEND"
REMOTE_STATE_MAX_BYTES = 1024 * 1024


class ProjectStoreError(RuntimeError):
    """项目状态无法从配置的持久层读取或写入。"""


def _state_backend() -> str:
    backend = os.getenv(STATE_BACKEND_ENV, "local").strip().lower()
    if backend not in {"local", "tos"}:
        raise ProjectStoreError(
            f"{STATE_BACKEND_ENV} 只支持 local 或 tos"
        )
    return backend


def uses_tos_state_backend() -> bool:
    return _state_backend() == "tos"


def project_state_object_key(project_id: str) -> str:
    if re.fullmatch(PROJECT_ID_PATTERN, project_id) is None:
        raise ValueError(f"非法 project_id: {project_id!r}")
    return (
        f"cineagentv2/projects/{project_id}/state/project.json"
    )


def _state_path(
    project_id: str,
    state_dir: str | Path,
) -> Path:
    if re.fullmatch(PROJECT_ID_PATTERN, project_id) is None:
        raise ValueError(f"非法 project_id: {project_id!r}")

    return Path(state_dir) / f"{project_id}.json"


def _write_local_state(
    state: ProjectState,
    state_dir: str | Path,
) -> Path:
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)

    target_path = _state_path(state.project_id, directory)
    temporary_path = directory / (
        f".{state.project_id}.{uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_text(
            state.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(target_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return target_path


def save_project_state(
    state: ProjectState,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> Path:
    validated_state = ProjectState.model_validate(
        state.model_dump(mode="python")
    )

    if _state_backend() == "tos":
        object_key = project_state_object_key(
            validated_state.project_id
        )
        current_etag = get_tos_object_etag_if_exists(
            object_key
        )
        remote_payload = read_tos_json_object_if_exists(
            object_key,
            max_bytes=REMOTE_STATE_MAX_BYTES,
        )
        if (
            current_etag is None
            and remote_payload is not None
        ) or (
            current_etag is not None
            and remote_payload is None
        ):
            raise ProjectStoreError(
                "项目状态在保存前发生并发变化，请重新读取"
            )

        if remote_payload is None:
            if validated_state.state_version != 0:
                raise ProjectStoreError(
                    "远端项目状态缺失，拒绝覆盖式重建"
                )
            next_version = 1
        else:
            remote_state = ProjectState.model_validate(
                remote_payload
            )
            if (
                remote_state.state_version
                != validated_state.state_version
            ):
                raise ProjectStoreError(
                    "项目状态版本冲突，请重新读取后重试"
                )
            next_version = remote_state.state_version + 1

        validated_state = validated_state.model_copy(
            update={"state_version": next_version}
        )
        try:
            write_tos_json_object(
                object_key,
                validated_state.model_dump(mode="json"),
                max_bytes=REMOTE_STATE_MAX_BYTES,
                metadata={
                    "cineagent-project-id": (
                        validated_state.project_id
                    ),
                },
                if_match=current_etag,
                forbid_overwrite=(
                    True if current_etag is None else None
                ),
            )
        except TosAssetError as exc:
            raise ProjectStoreError(
                "项目状态在保存时发生并发变化，请重新读取"
            ) from exc
        state.state_version = next_version

    # 同一文件系统内 replace 是原子操作，避免留下半写入 JSON。
    return _write_local_state(validated_state, state_dir)


def load_project_state(
    project_id: str,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> ProjectState:
    if _state_backend() == "tos":
        payload = read_tos_json_object_if_exists(
            project_state_object_key(project_id),
            max_bytes=REMOTE_STATE_MAX_BYTES,
        )
        if payload is not None:
            state = ProjectState.model_validate(payload)
            # 用远端事实来源刷新当前容器的本地缓存。
            _write_local_state(state, state_dir)
            return state

    state_path = _state_path(project_id, state_dir)
    content = state_path.read_text(encoding="utf-8")
    return ProjectState.model_validate_json(content)


def list_project_states_for_user(
    user_id: str,
    *,
    limit: int = 50,
    cursor: str | None = None,
    state_dir: str | Path = DEFAULT_STATE_DIR,
) -> tuple[list[ProjectState], str | None]:
    """列出当前用户拥有的项目，不暴露其他用户的项目 ID。"""

    if not user_id or len(user_id) > 128:
        raise ValueError("无效的 user_id")
    if not 1 <= limit <= 100:
        raise ValueError("limit 必须在 1 到 100 之间")

    if _state_backend() == "local":
        candidates = sorted(Path(state_dir).glob("*.json"))
        start = int(cursor or "0")
        if start < 0:
            raise ValueError("无效的 cursor")
        owned: list[ProjectState] = []
        position = start
        while position < len(candidates) and len(owned) < limit:
            state = ProjectState.model_validate_json(
                candidates[position].read_text(encoding="utf-8")
            )
            position += 1
            if state.owner_user_id == user_id:
                owned.append(state)
        return owned, (
            str(position) if position < len(candidates) else None
        )

    token = cursor
    owned = []
    pages_scanned = 0
    state_key_pattern = re.compile(
        r"^cineagentv2/projects/"
        rf"({PROJECT_ID_PATTERN[1:-1]})/state/project\.json$"
    )
    while len(owned) < limit and pages_scanned < 20:
        keys, next_token = list_tos_object_keys(
            prefix="cineagentv2/projects/",
            continuation_token=token,
            # 每页最多读取“剩余结果数”个对象。这样当本页
            # 填满结果时，TOS continuation token 一定指向
            # 所有已检查对象之后，不会跳过同页中的项目。
            max_keys=limit - len(owned),
        )
        pages_scanned += 1
        for object_key in keys:
            if state_key_pattern.fullmatch(object_key) is None:
                continue
            payload = read_tos_json_object_if_exists(
                object_key,
                max_bytes=REMOTE_STATE_MAX_BYTES,
            )
            if payload is None:
                continue
            state = ProjectState.model_validate(payload)
            if state.owner_user_id == user_id:
                owned.append(state)
                if len(owned) == limit:
                    break
        token = next_token
        if token is None:
            break
    return owned, token
