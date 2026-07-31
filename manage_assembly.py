from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from assembly_workflow import (
    AssemblyWorkflowError,
    refresh_assembly,
    submit_assembly,
)
from project_store import load_project_state
from observability import configure_cli_logging


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage CineAgent Sandbox assembly tasks",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("project_id")

    submit_parser = subparsers.add_parser("submit")
    submit_parser.add_argument("project_id")
    submit_parser.add_argument(
        "--confirm-sandbox-cost",
        action="store_true",
        required=True,
    )
    submit_parser.add_argument("--tool-id")

    refresh_parser = subparsers.add_parser("refresh")
    refresh_parser.add_argument("project_id")
    return parser


def state_summary(project_id: str) -> dict[str, object]:
    state = load_project_state(project_id)
    task = state.assembly_task
    return {
        "project_id": state.project_id,
        "stage": state.stage.value,
        "assembly_task": (
            task.model_dump(mode="json")
            if task is not None
            else None
        ),
        "final_video_ref": state.final_video_ref,
        "last_error": state.last_error,
    }


def _print_summary(project_id: str) -> None:
    print(
        json.dumps(
            state_summary(project_id),
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    load_dotenv(
        dotenv_path=Path(__file__).with_name(".env")
    )
    configure_cli_logging()
    args = build_parser().parse_args()

    try:
        if args.command == "status":
            _print_summary(args.project_id)
            return
        if args.command == "submit":
            submit_assembly(
                args.project_id,
                confirm_sandbox_cost=(
                    args.confirm_sandbox_cost
                ),
                tool_id=args.tool_id,
            )
        elif args.command == "refresh":
            refresh_assembly(args.project_id)
    except AssemblyWorkflowError as exc:
        raise SystemExit(str(exc)) from exc

    _print_summary(args.project_id)


if __name__ == "__main__":
    main()
