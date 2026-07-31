import asyncio
from pathlib import Path

import pytest

import storyboard_tool
from domain_models import (
    CreativeBrief,
    DirectorPlan,
    SupportedLocale,
)
from storyboard_tool import (
    StoryboardToolError,
    build_storyboard_prompt,
    generate_storyboard,
)


def test_prompt_contains_continuity_constraints(
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> None:
    prompt = build_storyboard_prompt(
        sample_plan.shots[1],
        sample_brief,
        sample_plan.shots[0],
    )

    assert "单张完整画面" in prompt
    assert "16:9" in prompt
    assert "固定角色外观" in prompt
    assert "透明雨衣" in prompt
    assert "同一角色、服装、道具和场景" in prompt
    assert "shot_2" in prompt


def test_revision_feedback_has_high_priority(
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> None:
    feedback = (
        "水中形象必须是贴合水面的倒置光学倒影，"
        "不能像第二个实体人物站在水中。"
    )

    prompt = build_storyboard_prompt(
        sample_plan.shots[1],
        sample_brief,
        sample_plan.shots[0],
        revision_feedback=feedback,
    )

    assert "本次人工审核反馈" in prompt
    assert "优先级高于原始导演提示词" in prompt
    assert feedback in prompt

    # 人工反馈必须出现在原始导演提示词之后。
    assert prompt.index(feedback) > prompt.index(
        "导演提示词："
    )


def test_prompt_supports_english(
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> None:
    prompt = build_storyboard_prompt(
        sample_plan.shots[1],
        sample_brief,
        sample_plan.shots[0],
        revision_feedback=(
            "Keep the reflection inside the water."
        ),
        content_locale=SupportedLocale.EN,
    )

    assert "Generate one cinematic storyboard frame." in prompt
    assert "Human review feedback for this revision:" in prompt
    assert "生成一张电影故事板画面" not in prompt


def test_generate_storyboard_is_idempotent(
    tmp_path: Path,
    monkeypatch,
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> None:
    calls = {
        "generate": 0,
        "download": 0,
    }

    monkeypatch.setenv(
        "CINEAGENT_ARTIFACT_ROOT",
        str(tmp_path / "artifacts"),
    )
    monkeypatch.setenv(
        "MODEL_AGENT_API_KEY",
        "unit-test-key",
    )
    monkeypatch.setenv(
        "MODEL_IMAGE_NAME",
        "unit-test-image-model",
    )

    async def fake_request_image_url(**kwargs) -> str:
        calls["generate"] += 1

        assert kwargs["api_key"] == "unit-test-key"
        assert kwargs["model"] == "unit-test-image-model"
        assert "16:9" in kwargs["prompt"]

        return "https://example.com/storyboard.jpeg"

    async def fake_download_image(
        image_url: str,
        target_path: Path,
    ) -> None:
        calls["download"] += 1
        assert image_url.startswith("https://")

        target_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        target_path.write_bytes(b"fake-image")

    monkeypatch.setattr(
        storyboard_tool,
        "_request_image_url",
        fake_request_image_url,
    )
    monkeypatch.setattr(
        storyboard_tool,
        "_download_image",
        fake_download_image,
    )

    shot = sample_plan.shots[0]

    first = asyncio.run(
        generate_storyboard(
            project_id="cine_storyboard_test",
            shot=shot.model_dump(mode="json"),
            brief=sample_brief.model_dump(mode="json"),
            continuity_anchor=(
                shot.model_dump(mode="json")
            ),
            revision_id="review-abc123",
        )
    )

    second = asyncio.run(
        generate_storyboard(
            project_id="cine_storyboard_test",
            shot=shot.model_dump(mode="json"),
            brief=sample_brief.model_dump(mode="json"),
            continuity_anchor=(
                shot.model_dump(mode="json")
            ),
            revision_id="review-abc123",
        )
    )

    assert first["status"] == "succeeded"
    assert second["status"] == "skipped"
    assert calls == {
        "generate": 1,
        "download": 1,
    }
    assert Path(first["artifact_ref"]).is_file()
    assert first["artifact_ref"].endswith(
        "shot_1--review-abc123.jpeg"
    )


def test_generate_storyboard_rejects_invalid_revision_id(
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> None:
    shot = sample_plan.shots[0]

    with pytest.raises(
        StoryboardToolError,
        match="非法 revision_id",
    ):
        asyncio.run(
            generate_storyboard(
                project_id="cine_storyboard_test",
                shot=shot.model_dump(mode="json"),
                brief=sample_brief.model_dump(
                    mode="json"
                ),
                continuity_anchor=(
                    shot.model_dump(mode="json")
                ),
                revision_id="../outside",
            )
        )
