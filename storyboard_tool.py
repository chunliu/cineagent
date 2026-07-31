from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict

from domain_models import (
    PROJECT_ID_PATTERN,
    CreativeBrief,
    Shot,
    SupportedLocale,
)


DEFAULT_IMAGE_MODEL = "doubao-seedream-5-0-260128"
DEFAULT_IMAGE_API_BASE = (
    "https://ark.cn-beijing.volces.com/api/v3/"
)
DEFAULT_ARTIFACT_ROOT = "artifacts"


class StoryboardToolError(RuntimeError):
    """故事板生成或下载失败。"""


class StoryboardResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["succeeded", "skipped"]
    shot_id: str
    artifact_ref: str
    model: str


def build_storyboard_prompt(
    shot: Shot,
    brief: CreativeBrief,
    continuity_anchor: Shot,
    revision_feedback: str | None = None,
    content_locale: SupportedLocale = SupportedLocale.ZH_CN,
) -> str:
    """把结构化镜头定义转换成稳定的生图提示词。"""

    chinese_parts = [
        "生成一张电影故事板画面。",
        "必须是单张完整画面，不是拼贴、组图、漫画格或分屏。",
        "不要生成字幕、标题、文字、Logo、水印或画框。",
        "画幅为 16:9，写实电影感，高质量电影预可视化。",
        "",
        "项目统一要求：",
        f"- 主题：{brief.theme}",
        f"- 视觉风格：{brief.style}",
        f"- 目标观众：{brief.audience}",
        (
            "- 安全与创作约束："
            + (
                "；".join(brief.constraints)
                if brief.constraints
                else "无额外约束"
            )
        ),
        "",
        "跨镜头连续性锚点：",
        (
            "- 固定角色外观："
            f"{continuity_anchor.character_description}"
        ),
        (
            "- 固定场景布局："
            f"{continuity_anchor.scene_description}"
        ),
        "- 所有镜头必须保持同一角色、服装、道具和场景。",
        "",
        f"当前镜头 ID：{shot.shot_id}",
        f"场景：{shot.scene_description}",
        f"角色：{shot.character_description}",
        f"动作：{shot.action}",
        f"景别：{shot.shot_size}",
        f"机位：{shot.camera_angle}",
        f"运镜意图：{shot.camera_movement}",
        f"灯光：{shot.lighting}",
        f"连续性要求：{shot.continuity_notes}",
        f"导演提示词：{shot.storyboard_prompt}",
    ]
    english_parts = [
        "Generate one cinematic storyboard frame.",
        (
            "It must be one complete frame, not a collage, contact sheet, "
            "comic layout, or split screen."
        ),
        "Do not add captions, titles, text, logos, watermarks, or borders.",
        (
            "Use a 16:9 frame, cinematic realism, and high-quality film "
            "previsualization."
        ),
        "",
        "Project requirements:",
        f"- Theme: {brief.theme}",
        f"- Visual style: {brief.style}",
        f"- Target audience: {brief.audience}",
        (
            "- Safety and creative constraints: "
            + (
                "; ".join(brief.constraints)
                if brief.constraints
                else "No additional constraints"
            )
        ),
        "",
        "Cross-shot continuity anchor:",
        (
            "- Fixed character appearance: "
            f"{continuity_anchor.character_description}"
        ),
        (
            "- Fixed location layout: "
            f"{continuity_anchor.scene_description}"
        ),
        (
            "- Preserve the same character, wardrobe, props, and "
            "location across every shot."
        ),
        "",
        f"Current shot ID: {shot.shot_id}",
        f"Scene: {shot.scene_description}",
        f"Character: {shot.character_description}",
        f"Action: {shot.action}",
        f"Shot size: {shot.shot_size}",
        f"Camera angle: {shot.camera_angle}",
        f"Camera movement intent: {shot.camera_movement}",
        f"Lighting: {shot.lighting}",
        f"Continuity requirements: {shot.continuity_notes}",
        f"Director prompt: {shot.storyboard_prompt}",
    ]
    prompt_parts = (
        english_parts
        if content_locale is SupportedLocale.EN
        else chinese_parts
    )

    normalized_feedback = (
        revision_feedback.strip()
        if revision_feedback
        else None
    )

    if normalized_feedback:
        prompt_parts.extend(
            (
                [
                    "",
                    "Human review feedback for this revision:",
                    (
                        "These changes override the original director "
                        "prompt and must be clearly corrected:"
                    ),
                    normalized_feedback,
                ]
                if content_locale is SupportedLocale.EN
                else [
                    "",
                    "本次人工审核反馈：",
                    (
                        "下面的修改要求优先级高于原始导演提示词，"
                        "必须在新故事板中明确修正："
                    ),
                    normalized_feedback,
                ]
            )
        )

    return "\n".join(prompt_parts)


def _load_image_settings() -> tuple[str, str, str]:
    api_key = (
        os.getenv("MODEL_IMAGE_API_KEY")
        or os.getenv("MODEL_AGENT_API_KEY")
    )
    if not api_key:
        raise StoryboardToolError(
            "未配置 MODEL_IMAGE_API_KEY 或 "
            "MODEL_AGENT_API_KEY"
        )

    model = os.getenv(
        "MODEL_IMAGE_NAME",
        DEFAULT_IMAGE_MODEL,
    )
    api_base = os.getenv(
        "MODEL_IMAGE_API_BASE",
        DEFAULT_IMAGE_API_BASE,
    ).rstrip("/")

    return api_key, model, api_base


def _extract_api_error(
    payload: Any,
    status_code: int,
) -> StoryboardToolError:
    error_code = "UnknownError"
    error_message = "图片生成请求失败"

    if isinstance(payload, dict):
        error = payload.get("error")

        if isinstance(error, dict):
            error_code = str(
                error.get("code") or error_code
            )
            error_message = str(
                error.get("message") or error_message
            )
        elif error is not None:
            error_message = str(error)

    return StoryboardToolError(
        "方舟图片生成失败："
        f"http_status={status_code}, "
        f"code={error_code}, "
        f"message={error_message}"
    )


async def _request_image_url(
    *,
    api_key: str,
    model: str,
    api_base: str,
    prompt: str,
) -> str:
    """执行一次真实图片生成请求，不自动重试。"""

    request_body = {
        "model": model,
        "prompt": prompt,
        "size": "2560x1440",
        "response_format": "url",
        "watermark": False,
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Client-Request-Id": (
            f"cineagent-storyboard-{uuid4().hex}"
        ),
    }

    timeout = httpx.Timeout(
        timeout=600.0,
        connect=10.0,
    )

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{api_base}/images/generations",
            headers=headers,
            json=request_body,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise StoryboardToolError(
            "方舟图片生成接口返回了非 JSON 响应："
            f"http_status={response.status_code}"
        ) from exc

    if response.status_code >= 400:
        raise _extract_api_error(
            payload,
            response.status_code,
        )

    if not isinstance(payload, dict):
        raise StoryboardToolError(
            "方舟图片生成响应格式无效"
        )

    data = payload.get("data")
    if not isinstance(data, list) or not data:
        raise StoryboardToolError(
            "方舟图片生成响应中没有 data"
        )

    first_image = data[0]
    if not isinstance(first_image, dict):
        raise StoryboardToolError(
            "方舟图片生成响应中的图片记录无效"
        )

    image_url = first_image.get("url")
    if not isinstance(image_url, str) or not image_url:
        raise StoryboardToolError(
            "方舟图片生成响应中没有可下载的 URL"
        )

    return image_url


async def _download_image(
    image_url: str,
    target_path: Path,
) -> None:
    """下载临时 URL，并通过原子替换保存图片。"""

    target_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = target_path.parent / (
        f".{target_path.name}.{uuid4().hex}.tmp"
    )

    timeout = httpx.Timeout(
        timeout=120.0,
        connect=10.0,
    )

    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
        ) as client:
            response = await client.get(image_url)

        response.raise_for_status()

        content_type = response.headers.get(
            "content-type",
            "",
        ).lower()

        if content_type and not content_type.startswith(
            "image/"
        ):
            raise StoryboardToolError(
                "故事板下载结果不是图片："
                f"content_type={content_type}"
            )

        if not response.content:
            raise StoryboardToolError(
                "故事板下载结果为空"
            )

        temporary_path.write_bytes(response.content)
        temporary_path.replace(target_path)
    except httpx.HTTPError as exc:
        raise StoryboardToolError(
            f"故事板图片下载失败：{exc}"
        ) from exc
    finally:
        temporary_path.unlink(missing_ok=True)


async def generate_storyboard(
    project_id: str,
    shot: dict[str, Any],
    brief: dict[str, Any],
    continuity_anchor: dict[str, Any],
    revision_feedback: str | None = None,
    revision_id: str | None = None,
    force: bool = False,
    content_locale: SupportedLocale = SupportedLocale.ZH_CN,
) -> dict[str, Any]:
    """为一个镜头生成真实故事板。

    该函数采用 JSON 兼容的参数和返回值，可作为 veADK
    Function Tool 注册，也可由确定性工作流直接调用。
    """

    if re.fullmatch(
        PROJECT_ID_PATTERN,
        project_id,
    ) is None:
        raise StoryboardToolError(
            f"非法 project_id: {project_id!r}"
        )

    validated_shot = Shot.model_validate(shot)
    validated_brief = CreativeBrief.model_validate(brief)
    validated_anchor = Shot.model_validate(
        continuity_anchor
    )

    artifact_root = Path(
        os.getenv(
            "CINEAGENT_ARTIFACT_ROOT",
            DEFAULT_ARTIFACT_ROOT,
        )
    )

    normalized_revision_id = (
        revision_id.strip()
        if revision_id
        else None
    )

    if normalized_revision_id is not None:
        if re.fullmatch(
            r"[a-z0-9][a-z0-9_-]{0,63}",
            normalized_revision_id,
        ) is None:
            raise StoryboardToolError(
                f"非法 revision_id: {revision_id!r}"
            )

        filename = (
            f"{validated_shot.shot_id}"
            f"--{normalized_revision_id}.jpeg"
        )
    else:
        filename = f"{validated_shot.shot_id}.jpeg"

    target_path = (
        artifact_root
        / project_id
        / "storyboards"
        / filename
    )

    # 幂等保护：已有文件时不再次调用付费模型。
    if target_path.is_file() and not force:
        _, model, _ = _load_image_settings()

        return StoryboardResult(
            status="skipped",
            shot_id=validated_shot.shot_id,
            artifact_ref=str(target_path),
            model=model,
        ).model_dump(mode="json")

    api_key, model, api_base = _load_image_settings()

    prompt = build_storyboard_prompt(
        validated_shot,
        validated_brief,
        validated_anchor,
        revision_feedback=revision_feedback,
        content_locale=content_locale,
    )

    image_url = await _request_image_url(
        api_key=api_key,
        model=model,
        api_base=api_base,
        prompt=prompt,
    )

    # URL 可能过期，所以必须立即下载。
    await _download_image(
        image_url,
        target_path,
    )

    return StoryboardResult(
        status="succeeded",
        shot_id=validated_shot.shot_id,
        artifact_ref=str(target_path),
        model=model,
    ).model_dump(mode="json")
