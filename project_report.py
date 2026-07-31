from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from dotenv import load_dotenv

from project_evaluation import (
    ProjectEvaluationError,
    write_evaluation_report,
)
from project_manifest import (
    ProjectManifestError,
    write_project_manifest,
)
from observability import (
    configure_cli_logging,
    log_event,
    observed_operation,
)


logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build CineAgent project manifest and evaluation",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )
    build_parser = subparsers.add_parser("build")
    build_parser.add_argument("project_id")
    return parser


def main() -> None:
    load_dotenv(
        dotenv_path=Path(__file__).with_name(".env")
    )
    configure_cli_logging()
    args = build_parser().parse_args()

    try:
        with observed_operation(
            "cineagentv2.report.build",
            project_id=args.project_id,
        ):
            manifest, manifest_path = write_project_manifest(
                args.project_id,
            )
            evaluation, evaluation_path = (
                write_evaluation_report(
                    args.project_id,
                    manifest,
                )
            )
    except (
        ProjectManifestError,
        ProjectEvaluationError,
    ) as exc:
        raise SystemExit(str(exc)) from exc

    log_event(
        logger,
        "report.build.completed",
        project_id=args.project_id,
        overall_status=evaluation["overall_status"],
        passed=evaluation["passed"],
        failed=evaluation["failed"],
    )

    print(
        json.dumps(
            {
                "project_id": args.project_id,
                "manifest_path": str(manifest_path),
                "evaluation_path": str(evaluation_path),
                "overall_status": evaluation[
                    "overall_status"
                ],
                "passed": evaluation["passed"],
                "failed": evaluation["failed"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
