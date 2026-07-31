from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from domain_models import ReviewDecision
from project_store import load_project_state
from storyboard_regeneration import (
    RejectedStoryboardRegenerationError,
    regenerate_rejected_storyboards,
)
from storyboard_review import (
    StoryboardReviewError,
    review_storyboard,
)


def add_common_review_arguments(
    parser: argparse.ArgumentParser,
) -> None:
    parser.add_argument("project_id")
    parser.add_argument(
        "shot_id",
        choices=["shot_1", "shot_2", "shot_3"],
    )
    parser.add_argument(
        "--reviewer",
        required=True,
        help="执行人工审核的用户 ID",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Review CineAgent storyboards",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    status_parser = subparsers.add_parser(
        "status",
        help="查看故事板审核状态",
    )
    status_parser.add_argument("project_id")

    approve_parser = subparsers.add_parser(
        "approve",
        help="批准一个故事板",
    )
    add_common_review_arguments(approve_parser)

    reject_parser = subparsers.add_parser(
        "reject",
        help="驳回一个故事板",
    )
    add_common_review_arguments(reject_parser)
    reject_parser.add_argument(
        "--reason",
        required=True,
        help="驳回原因及修改要求",
    )

    regenerate_parser = subparsers.add_parser(
        "regenerate-rejected",
        help="真实重生成所有被驳回的故事板",
    )
    regenerate_parser.add_argument("project_id")
    regenerate_parser.add_argument(
        "--confirm-cost",
        action="store_true",
        required=True,
        help="确认本次操作会调用真实图片模型并产生费用",
    )

    return parser


def parse_args() -> argparse.Namespace:
    return build_parser().parse_args()


def print_state(project_id: str) -> None:
    state = load_project_state(project_id)

    reviews = {
        shot_id: review.model_dump(mode="json")
        for shot_id, review
        in sorted(state.storyboard_reviews.items())
    }

    summary = {
        "project_id": state.project_id,
        "stage": state.stage.value,
        "approval_status": (
            state.approval_status.value
        ),
        "approved_shot_ids": (
            state.approved_shot_ids
        ),
        "storyboard_refs": {
            shot_id: ref.model_dump(mode="json")
            for shot_id, ref in sorted(
                state.storyboard_refs.items()
            )
        },
        "reviews": reviews,
        "last_error": state.last_error,
    }

    print(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    load_dotenv(
        dotenv_path=Path(__file__).with_name(".env")
    )

    args = parse_args()

    try:
        if args.command == "status":
            print_state(args.project_id)
            return

        if args.command == "regenerate-rejected":
            asyncio.run(
                regenerate_rejected_storyboards(
                    args.project_id
                )
            )
            print_state(args.project_id)
            return

        if args.command == "approve":
            review_storyboard(
                project_id=args.project_id,
                shot_id=args.shot_id,
                decision=ReviewDecision.APPROVED,
                reviewer_id=args.reviewer,
            )
        elif args.command == "reject":
            review_storyboard(
                project_id=args.project_id,
                shot_id=args.shot_id,
                decision=ReviewDecision.REJECTED,
                reviewer_id=args.reviewer,
                reason=args.reason,
            )

        print_state(args.project_id)
    except (
        StoryboardReviewError,
        RejectedStoryboardRegenerationError,
    ) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
