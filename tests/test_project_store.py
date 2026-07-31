from pathlib import Path

import pytest
from pydantic import ValidationError

from domain_models import CreativeBrief, ProjectState
import project_store
from project_store import (
    list_project_states_for_user,
    load_project_state,
    project_state_object_key,
    save_project_state,
)


def make_state() -> ProjectState:
    return ProjectState(
        project_id="cine_test_project",
        brief=CreativeBrief(
            theme="雨夜旧电影院中的未来银幕",
            style="科幻悬疑、冷色调、写实电影感",
            audience="喜欢悬疑短片的年轻观众",
            constraints=["不出现血腥画面"],
        ),
    )


def test_save_and_load_project_state(
    tmp_path: Path,
) -> None:
    original = make_state()

    saved_path = save_project_state(
        original,
        state_dir=tmp_path,
    )
    restored = load_project_state(
        original.project_id,
        state_dir=tmp_path,
    )

    assert saved_path == tmp_path / "cine_test_project.json"
    assert restored == original
    assert list(tmp_path.glob("*.tmp")) == []


def test_load_rejects_invalid_project_id(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="非法 project_id"):
        load_project_state(
            "../outside",
            state_dir=tmp_path,
        )


def test_load_missing_project(
    tmp_path: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        load_project_state(
            "cine_missing_project",
            state_dir=tmp_path,
        )


def test_load_revalidates_stored_data(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "cine_broken_project.json"
    state_path.write_text(
        '{"project_id": "cine_broken_project"}',
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_project_state(
            "cine_broken_project",
            state_dir=tmp_path,
        )


def test_tos_backend_restores_deleted_local_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    remote: dict[str, dict] = {}

    def fake_write(
        object_key: str,
        payload: dict,
        **_: object,
    ) -> None:
        remote[object_key] = payload

    def fake_read(
        object_key: str,
        **_: object,
    ) -> dict | None:
        return remote.get(object_key)

    monkeypatch.setenv(
        project_store.STATE_BACKEND_ENV,
        "tos",
    )
    monkeypatch.setattr(
        project_store,
        "write_tos_json_object",
        fake_write,
    )
    monkeypatch.setattr(
        project_store,
        "read_tos_json_object_if_exists",
        fake_read,
    )
    monkeypatch.setattr(
        project_store,
        "get_tos_object_etag_if_exists",
        lambda object_key: (
            "etag-current"
            if object_key in remote
            else None
        ),
    )

    state = make_state().model_copy(
        update={"owner_user_id": "learning_user"}
    )
    local_path = save_project_state(
        state,
        state_dir=tmp_path,
    )
    object_key = project_state_object_key(state.project_id)

    assert object_key in remote
    local_path.unlink()

    restored = load_project_state(
        state.project_id,
        state_dir=tmp_path,
    )

    assert restored == state
    assert local_path.is_file()


def test_tos_backend_prefers_remote_state(
    tmp_path: Path,
    monkeypatch,
) -> None:
    local_state = make_state()
    save_project_state(local_state, state_dir=tmp_path)

    remote_state = local_state.model_copy(
        update={"owner_user_id": "learning_user"}
    )
    monkeypatch.setenv(
        project_store.STATE_BACKEND_ENV,
        "tos",
    )
    monkeypatch.setattr(
        project_store,
        "read_tos_json_object_if_exists",
        lambda *_args, **_kwargs: remote_state.model_dump(
            mode="json"
        ),
    )

    restored = load_project_state(
        remote_state.project_id,
        state_dir=tmp_path,
    )

    assert restored.owner_user_id == "learning_user"


def test_tos_backend_rejects_stale_state_version(
    tmp_path: Path,
    monkeypatch,
) -> None:
    remote_state = make_state().model_copy(
        update={"state_version": 2}
    )
    stale_state = make_state().model_copy(
        update={"state_version": 1}
    )
    monkeypatch.setenv(
        project_store.STATE_BACKEND_ENV,
        "tos",
    )
    monkeypatch.setattr(
        project_store,
        "get_tos_object_etag_if_exists",
        lambda _object_key: "etag-current",
    )
    monkeypatch.setattr(
        project_store,
        "read_tos_json_object_if_exists",
        lambda *_args, **_kwargs: remote_state.model_dump(
            mode="json"
        ),
    )

    with pytest.raises(
        project_store.ProjectStoreError,
        match="版本冲突",
    ):
        save_project_state(
            stale_state,
            state_dir=tmp_path,
        )


def test_rejects_unknown_state_backend(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        project_store.STATE_BACKEND_ENV,
        "unknown",
    )

    with pytest.raises(
        project_store.ProjectStoreError,
        match="只支持 local 或 tos",
    ):
        load_project_state(
            "cine_test_project",
            state_dir=tmp_path,
        )


def test_list_local_projects_filters_owner_and_paginates(
    tmp_path: Path,
) -> None:
    for project_id, owner in [
        ("cine_a_project", "another_user"),
        ("cine_b_project", "learning_user"),
        ("cine_c_project", "learning_user"),
    ]:
        state = make_state().model_copy(
            update={
                "project_id": project_id,
                "owner_user_id": owner,
            }
        )
        save_project_state(state, state_dir=tmp_path)

    first, cursor = list_project_states_for_user(
        "learning_user",
        limit=1,
        state_dir=tmp_path,
    )
    second, final_cursor = list_project_states_for_user(
        "learning_user",
        limit=1,
        cursor=cursor,
        state_dir=tmp_path,
    )

    assert [state.project_id for state in first] == [
        "cine_b_project"
    ]
    assert [state.project_id for state in second] == [
        "cine_c_project"
    ]
    assert final_cursor is None


def test_list_tos_projects_keeps_continuation_at_page_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    states = {
        "cine_other_project": make_state().model_copy(
            update={
                "project_id": "cine_other_project",
                "owner_user_id": "another_user",
            }
        ),
        "cine_owned_one": make_state().model_copy(
            update={
                "project_id": "cine_owned_one",
                "owner_user_id": "learning_user",
            }
        ),
        "cine_owned_two": make_state().model_copy(
            update={
                "project_id": "cine_owned_two",
                "owner_user_id": "learning_user",
            }
        ),
    }
    keys = {
        project_state_object_key(project_id): state
        for project_id, state in states.items()
    }
    calls: list[tuple[str | None, int]] = []

    def fake_list(
        *,
        prefix: str,
        continuation_token: str | None,
        max_keys: int,
    ) -> tuple[list[str], str | None]:
        assert prefix == "cineagentv2/projects/"
        calls.append((continuation_token, max_keys))
        if continuation_token is None:
            return [
                project_state_object_key("cine_other_project"),
                project_state_object_key("cine_owned_one"),
            ], "page-2"
        return [
            project_state_object_key("cine_owned_two")
        ], "page-3"

    monkeypatch.setenv(
        project_store.STATE_BACKEND_ENV,
        "tos",
    )
    monkeypatch.setattr(
        project_store,
        "list_tos_object_keys",
        fake_list,
    )
    monkeypatch.setattr(
        project_store,
        "read_tos_json_object_if_exists",
        lambda key, **_kwargs: keys[key].model_dump(mode="json"),
    )

    listed, cursor = list_project_states_for_user(
        "learning_user",
        limit=2,
        state_dir=tmp_path,
    )

    assert [state.project_id for state in listed] == [
        "cine_owned_one",
        "cine_owned_two",
    ]
    assert cursor == "page-3"
    assert calls == [(None, 2), ("page-2", 1)]
