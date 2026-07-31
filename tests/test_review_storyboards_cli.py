import pytest

from review_storyboards import build_parser


def test_regeneration_requires_cost_confirmation() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(
            [
                "regenerate-rejected",
                "cine_storyboard_test",
            ]
        )

    assert exc_info.value.code == 2

    args = parser.parse_args(
        [
            "regenerate-rejected",
            "cine_storyboard_test",
            "--confirm-cost",
        ]
    )

    assert args.command == "regenerate-rejected"
    assert args.project_id == "cine_storyboard_test"
    assert args.confirm_cost is True
