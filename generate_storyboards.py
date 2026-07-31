from __future__ import annotations

import argparse
import asyncio
import json
import logging

from dotenv import load_dotenv

from project_store import load_project_state
from storyboard_tool import generate_storyboard
from storyboard_workflow import (
    StoryboardWorkflowError,
    generate_project_storyboards,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate CineAgent storyboards",
    )
    parser.add_argument(
        "project_id",
        help="例如 cine_botanic_reflection",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="只为 shot_1 执行一次真实付费冒烟测试",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="重新生成并覆盖已有故事板，会产生新费用",
    )
    return parser.parse_args()


async def run_smoke_test(
    project_id: str,
    force: bool,
) -> dict:
    state = load_project_state(project_id)

    if state.plan is None:
        raise StoryboardWorkflowError(
            "项目没有 DirectorPlan"
        )

    shot = state.plan.shots[0]
    continuity_anchor = state.plan.shots[0]

    return await generate_storyboard(
        project_id=state.project_id,
        shot=shot.model_dump(mode="json"),
        brief=state.brief.model_dump(mode="json"),
        continuity_anchor=(
            continuity_anchor.model_dump(mode="json")
        ),
        force=force,
    )


async def async_main() -> None:
    args = parse_args()

    if args.smoke:
        result = await run_smoke_test(
            args.project_id,
            args.force,
        )
        print(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    state = await generate_project_storyboards(
        args.project_id,
        force=args.force,
    )

    summary = {
        "project_id": state.project_id,
        "stage": state.stage.value,
        "approval_status": (
            state.approval_status.value
        ),
        "storyboard_refs": {
            shot_id: ref.model_dump(mode="json")
            for shot_id, ref in sorted(
                state.storyboard_refs.items()
            )
        },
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
    load_dotenv()

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | "
            "%(name)s | %(message)s"
        ),
    )

    try:
        asyncio.run(async_main())
    except StoryboardWorkflowError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
