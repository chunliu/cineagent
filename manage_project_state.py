from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from project_store import (
    STATE_BACKEND_ENV,
    load_project_state,
    project_state_object_key,
    save_project_state,
)
from storyboard_assets import ensure_remote_storyboard


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage durable CineAgent ProjectState",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )
    migrate = subparsers.add_parser("migrate-to-tos")
    migrate.add_argument("project_id")
    migrate.add_argument("--owner-user-id", required=True)
    storyboards = subparsers.add_parser(
        "publish-storyboard-refs"
    )
    storyboards.add_argument("project_id")
    storyboards.add_argument("--owner-user-id", required=True)
    return parser


def migrate_to_tos(
    project_id: str,
    owner_user_id: str,
) -> dict[str, object]:
    original_backend = os.getenv(STATE_BACKEND_ENV)
    try:
        os.environ[STATE_BACKEND_ENV] = "local"
        state = load_project_state(project_id)
        if (
            state.owner_user_id is not None
            and state.owner_user_id != owner_user_id
        ):
            raise RuntimeError(
                "项目已有不同 owner_user_id，拒绝迁移"
            )

        state.owner_user_id = owner_user_id
        state.state_version = 0
        os.environ[STATE_BACKEND_ENV] = "tos"
        save_project_state(state)
        restored = load_project_state(project_id)
        return {
            "project_id": restored.project_id,
            "owner_user_id": restored.owner_user_id,
            "stage": restored.stage.value,
            "state_version": restored.state_version,
            "state_tos_object_key": (
                project_state_object_key(project_id)
            ),
        }
    finally:
        if original_backend is None:
            os.environ.pop(STATE_BACKEND_ENV, None)
        else:
            os.environ[STATE_BACKEND_ENV] = original_backend


def publish_storyboard_refs(
    project_id: str,
    owner_user_id: str,
) -> dict[str, object]:
    original_backend = os.getenv(STATE_BACKEND_ENV)
    try:
        os.environ[STATE_BACKEND_ENV] = "tos"
        state = load_project_state(project_id)
        if state.owner_user_id != owner_user_id:
            raise RuntimeError(
                "owner_user_id 与项目所有者不一致"
            )
        for shot_id, artifact in list(
            state.storyboard_refs.items()
        ):
            state.storyboard_refs[shot_id] = (
                ensure_remote_storyboard(
                    project_id,
                    shot_id,
                    artifact,
                )
            )
        save_project_state(state)
        return {
            "project_id": state.project_id,
            "state_version": state.state_version,
            "remote_storyboard_shot_ids": sorted(
                shot_id
                for shot_id, artifact
                in state.storyboard_refs.items()
                if artifact.tos_uri is not None
            ),
        }
    finally:
        if original_backend is None:
            os.environ.pop(STATE_BACKEND_ENV, None)
        else:
            os.environ[STATE_BACKEND_ENV] = original_backend


def main() -> None:
    load_dotenv(
        dotenv_path=Path(__file__).with_name(".env")
    )
    args = build_parser().parse_args()
    if args.command == "migrate-to-tos":
        try:
            result = migrate_to_tos(
                args.project_id,
                args.owner_user_id,
            )
        except Exception as exc:
            raise SystemExit(
                f"项目状态迁移失败：{exc}"
            ) from exc
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "publish-storyboard-refs":
        try:
            result = publish_storyboard_refs(
                args.project_id,
                args.owner_user_id,
            )
        except Exception as exc:
            raise SystemExit(
                f"故事板引用迁移失败：{exc}"
            ) from exc
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
