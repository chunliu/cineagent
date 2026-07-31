from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from project_store import load_project_state
from video_archive_workflow import (
    VideoArchiveWorkflowError,
    refresh_video_archive,
    submit_video_archive,
)
from video_workflow import (
    VideoWorkflowError,
    prepare_project_video_submission,
    publish_project_storyboard,
    refresh_project_video_task,
    submit_project_video_task,
)


SHOT_CHOICES = ["shot_1", "shot_2", "shot_3"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage real CineAgent video tasks",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    status_parser = subparsers.add_parser(
        "status",
        help="查看视频任务状态",
    )
    status_parser.add_argument("project_id")

    publish_parser = subparsers.add_parser(
        "publish-storyboard",
        help="将故事板发布到私有 TOS，不产生视频费用",
    )
    publish_parser.add_argument("project_id")
    publish_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )

    preview_parser = subparsers.add_parser(
        "preview-submit",
        help="检查真实视频提交参数，但不调用视频模型",
    )
    preview_parser.add_argument("project_id")
    preview_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )

    submit_parser = subparsers.add_parser(
        "submit-one",
        help="提交一个真实视频生成任务",
    )
    submit_parser.add_argument("project_id")
    submit_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )
    submit_parser.add_argument(
        "--confirm-cost",
        action="store_true",
        required=True,
        help="确认本次调用会产生视频生成费用",
    )

    refresh_parser = subparsers.add_parser(
        "refresh-one",
        help="查询一个真实视频任务并保存状态",
    )
    refresh_parser.add_argument("project_id")
    refresh_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )

    archive_parser = subparsers.add_parser(
        "archive-one",
        help="提交 Sandbox 下载、校验和归档任务",
    )
    archive_parser.add_argument("project_id")
    archive_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )
    archive_parser.add_argument(
        "--confirm-sandbox-cost",
        action="store_true",
        required=True,
    )
    refresh_archive_parser = subparsers.add_parser(
        "refresh-archive",
        help="查询 Sandbox 归档任务并保存结果",
    )
    refresh_archive_parser.add_argument("project_id")
    refresh_archive_parser.add_argument(
        "shot_id",
        choices=SHOT_CHOICES,
    )

    return parser


def _state_summary(project_id: str) -> dict[str, object]:
    state = load_project_state(project_id)
    tasks = {
        shot_id: {
            "task_id": task.task_id,
            "model": task.model,
            "status": task.status.value,
            "submitted_at": (
                task.submitted_at.isoformat()
            ),
            "updated_at": task.updated_at.isoformat(),
            "video_url_available": bool(task.video_url),
            "last_frame_url_available": bool(
                task.last_frame_url
            ),
            "error": (
                task.error.model_dump(mode="json")
                if task.error
                else None
            ),
        }
        for shot_id, task in sorted(
            state.video_tasks.items()
        )
    }

    return {
        "project_id": state.project_id,
        "stage": state.stage.value,
        "approval_status": (
            state.approval_status.value
        ),
        "video_tasks": tasks,
        "archive_tasks": {
            shot_id: task.model_dump(mode="json")
            for shot_id, task in sorted(
                state.archive_tasks.items()
            )
        },
        "clip_artifacts": {
            shot_id: artifact.model_dump(mode="json")
            for shot_id, artifact in sorted(
                state.clip_refs.items()
            )
        },
        "last_frame_artifacts": {
            shot_id: artifact.model_dump(mode="json")
            for shot_id, artifact in sorted(
                state.last_frame_refs.items()
            )
        },
        "last_error": state.last_error,
    }


def _print_json(value: object) -> None:
    print(
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    load_dotenv(
        dotenv_path=Path(__file__).with_name(".env")
    )
    args = build_parser().parse_args()

    try:
        if args.command == "status":
            _print_json(_state_summary(args.project_id))
            return

        if args.command == "publish-storyboard":
            asset = publish_project_storyboard(
                args.project_id,
                args.shot_id,
            )
            _print_json(
                {
                    "bucket": asset.bucket,
                    "object_key": asset.key,
                    "sha256": asset.sha256,
                    "size_bytes": asset.size_bytes,
                    "reused": asset.reused,
                    "video_cost_incurred": False,
                }
            )
            return

        if args.command == "preview-submit":
            preview = prepare_project_video_submission(
                args.project_id,
                args.shot_id,
            )
            _print_json(
                {
                    "project_id": preview.project_id,
                    "shot_id": preview.shot_id,
                    "model": preview.model,
                    "mode": preview.mode,
                    "duration_seconds": (
                        preview.duration_seconds
                    ),
                    "aspect_ratio": (
                        preview.aspect_ratio
                    ),
                    "previous_shot_id": (
                        preview.previous_shot_id
                    ),
                    "inputs": [
                        {
                            "role": item.role,
                            "source": item.source,
                            "bucket": item.bucket,
                            "object_key": item.object_key,
                            "sha256": item.sha256,
                            "size_bytes": item.size_bytes,
                        }
                        for item in preview.inputs
                    ],
                    "sequence_gate_passed": True,
                    "duplicate_task_gate_passed": True,
                    "video_api_called": False,
                    "video_cost_incurred": False,
                }
            )
            return

        if args.command == "submit-one":
            submit_project_video_task(
                args.project_id,
                args.shot_id,
                confirm_cost=args.confirm_cost,
            )
        elif args.command == "refresh-one":
            refresh_project_video_task(
                args.project_id,
                args.shot_id,
            )
        elif args.command == "archive-one":
            submit_video_archive(
                args.project_id,
                args.shot_id,
                confirm_sandbox_cost=(
                    args.confirm_sandbox_cost
                ),
            )
        elif args.command == "refresh-archive":
            refresh_video_archive(
                args.project_id,
                args.shot_id,
            )

        _print_json(_state_summary(args.project_id))
    except (
        VideoWorkflowError,
        VideoArchiveWorkflowError,
    ) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
