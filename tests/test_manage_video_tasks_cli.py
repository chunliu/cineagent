import pytest

from manage_video_tasks import build_parser


def test_submit_one_requires_cost_confirmation() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "submit-one",
                "cine_botanic_reflection",
                "shot_1",
            ]
        )

    args = parser.parse_args(
        [
            "submit-one",
            "cine_botanic_reflection",
            "shot_1",
            "--confirm-cost",
        ]
    )

    assert args.confirm_cost is True


def test_archive_one_requires_sandbox_confirmation() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(
            [
                "archive-one",
                "cine_botanic_reflection",
                "shot_1",
            ]
        )

    args = build_parser().parse_args(
        [
            "archive-one",
            "cine_botanic_reflection",
            "shot_1",
            "--confirm-sandbox-cost",
        ]
    )

    assert args.command == "archive-one"
    assert args.confirm_sandbox_cost is True


def test_preview_submit_is_zero_cost_command() -> None:
    args = build_parser().parse_args(
        [
            "preview-submit",
            "cine_botanic_reflection",
            "shot_2",
        ]
    )

    assert args.command == "preview-submit"
    assert not hasattr(args, "confirm_cost")
