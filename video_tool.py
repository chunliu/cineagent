from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx

from domain_models import (
    Shot,
    SupportedLocale,
    VideoTaskError,
    VideoTaskRecord,
    VideoTaskStatus,
    utc_now,
)


DEFAULT_VIDEO_API_BASE = (
    "https://ark.cn-beijing.volces.com/api/v3/"
)


class VideoToolError(RuntimeError):
    """方舟视频任务提交或查询失败。"""


def _load_video_settings() -> tuple[str, str, str]:
    api_key = (
        os.getenv("MODEL_VIDEO_API_KEY")
        or os.getenv("MODEL_AGENT_API_KEY")
    )
    if not api_key:
        raise VideoToolError(
            "未配置 MODEL_VIDEO_API_KEY 或 "
            "MODEL_AGENT_API_KEY"
        )

    model = os.getenv("MODEL_VIDEO_NAME")
    if not model:
        raise VideoToolError(
            "未配置 MODEL_VIDEO_NAME"
        )

    api_base = os.getenv(
        "MODEL_VIDEO_API_BASE",
        DEFAULT_VIDEO_API_BASE,
    ).rstrip("/")

    return api_key, model, api_base


def get_video_model_name() -> str:
    _api_key, model, _api_base = _load_video_settings()
    return model


def build_video_prompt(
    shot: Shot,
    *,
    first_last_frame_mode: bool = False,
    content_locale: SupportedLocale = SupportedLocale.ZH_CN,
) -> str:
    base_prompt = (
        f"{shot.video_prompt.strip()} "
        f"--ratio 16:9 --dur {shot.duration_seconds}"
    )

    if not first_last_frame_mode:
        return base_prompt

    continuity = (
        (
            "Image 1 is the actual last frame of the previous shot and "
            "must be reproduced exactly as this shot's opening frame. "
            "Image 2 is the approved target storyboard; the ending must "
            "converge naturally on its composition, character position, "
            "and lighting. Preserve the same character, wardrobe, "
            "location, props, light direction, and spatial relationships. "
            "Do not introduce jumps, flicker, or extra people."
        )
        if content_locale is SupportedLocale.EN
        else (
            "图片1是上一镜头的真实尾帧，必须作为本镜头"
            "完全一致的起始画面；图片2是已批准的本镜头"
            "目标故事板，视频末尾应自然收敛到图片2的"
            "构图、角色位置和光线。保持同一角色、服装、"
            "场景、道具、光线方向与空间关系，两个镜头之间"
            "不得跳变、闪烁或出现额外人物。"
        )
    )
    return f"{continuity}\n{base_prompt}"


def build_submit_payload(
    shot: Shot,
    model: str,
    first_frame_url: str,
    last_frame_url: str | None = None,
    content_locale: SupportedLocale = SupportedLocale.ZH_CN,
) -> dict[str, Any]:
    if not first_frame_url.startswith(
        ("https://", "http://")
    ):
        raise VideoToolError(
            "first_frame_url 必须是 HTTP(S) URL"
        )

    if (
        last_frame_url is not None
        and not last_frame_url.startswith(
            ("https://", "http://")
        )
    ):
        raise VideoToolError(
            "last_frame_url 必须是 HTTP(S) URL"
        )

    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": build_video_prompt(
                shot,
                first_last_frame_mode=(
                    last_frame_url is not None
                ),
                content_locale=content_locale,
            ),
        },
        {
            "type": "image_url",
            "image_url": {
                "url": first_frame_url,
            },
            "role": "first_frame",
        },
    ]
    if last_frame_url is not None:
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": last_frame_url,
                },
                "role": "last_frame",
            }
        )

    return {
        "model": model,
        "content": content,
        "return_last_frame": True,
    }


def _extract_api_error(
    payload: Any,
    status_code: int,
) -> VideoToolError:
    code = "UnknownError"
    message = "视频任务请求失败"

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or code)
            message = str(
                error.get("message") or message
            )
        elif error is not None:
            message = str(error)

    return VideoToolError(
        "方舟视频任务请求失败："
        f"http_status={status_code}, "
        f"code={code}, message={message}"
    )


def _response_json(response: httpx.Response) -> Any:
    try:
        payload = response.json()
    except ValueError as exc:
        raise VideoToolError(
            "方舟视频接口返回了非 JSON 响应："
            f"http_status={response.status_code}"
        ) from exc

    if response.status_code >= 400:
        raise _extract_api_error(
            payload,
            response.status_code,
        )

    return payload


def submit_video_task(
    shot: Shot,
    first_frame_url: str,
    last_frame_url: str | None = None,
    content_locale: SupportedLocale = SupportedLocale.ZH_CN,
) -> VideoTaskRecord:
    """提交一次真实视频生成任务，不自动重试。"""

    api_key, model, api_base = _load_video_settings()
    request_body = build_submit_payload(
        shot,
        model,
        first_frame_url,
        last_frame_url,
        content_locale,
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Client-Request-Id": (
            f"cineagent-video-{uuid4().hex}"
        ),
    }

    try:
        response = httpx.post(
            f"{api_base}/contents/generations/tasks",
            headers=headers,
            json=request_body,
            timeout=httpx.Timeout(
                timeout=60.0,
                connect=10.0,
            ),
        )
    except httpx.HTTPError as exc:
        raise VideoToolError(
            "提交视频任务时网络请求失败；"
            "结果可能不确定，请先在方舟控制台核对，"
            "不要直接重试"
        ) from exc

    payload = _response_json(response)
    if not isinstance(payload, dict):
        raise VideoToolError(
            "方舟视频任务响应格式无效"
        )

    task_id = payload.get("id")
    if not isinstance(task_id, str) or not task_id:
        raise VideoToolError(
            "方舟视频任务响应中没有 id"
        )

    now = utc_now()
    return VideoTaskRecord(
        shot_id=shot.shot_id,
        task_id=task_id,
        model=model,
        status=VideoTaskStatus.QUEUED,
        submitted_at=now,
        updated_at=now,
    )


def _parse_timestamp(
    value: Any,
    fallback: datetime,
) -> datetime:
    if isinstance(value, bool):
        return fallback

    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(
            value,
            tz=timezone.utc,
        )

    if isinstance(value, str) and value.isdigit():
        return datetime.fromtimestamp(
            int(value),
            tz=timezone.utc,
        )

    return fallback


def parse_video_task_response(
    task: VideoTaskRecord,
    payload: Any,
) -> VideoTaskRecord:
    if not isinstance(payload, dict):
        raise VideoToolError(
            "方舟视频任务查询响应格式无效"
        )

    returned_task_id = payload.get("id")
    if returned_task_id != task.task_id:
        raise VideoToolError(
            "查询响应中的 task_id 与本地记录不一致"
        )

    raw_status = payload.get("status")
    try:
        status = VideoTaskStatus(raw_status)
    except (TypeError, ValueError) as exc:
        raise VideoToolError(
            f"未知的视频任务状态: {raw_status!r}"
        ) from exc

    content = payload.get("content")
    if not isinstance(content, dict):
        content = {}

    raw_error = payload.get("error")
    error: VideoTaskError | None = None
    if status is VideoTaskStatus.FAILED:
        if not isinstance(raw_error, dict):
            raise VideoToolError(
                "失败的视频任务响应中没有 error"
            )
        error = VideoTaskError(
            code=str(
                raw_error.get("code") or "UnknownError"
            ),
            message=str(
                raw_error.get("message")
                or "视频生成任务失败"
            ),
        )

    video_url = content.get("video_url")
    last_frame_url = content.get("last_frame_url")

    if video_url is not None and not isinstance(
        video_url,
        str,
    ):
        raise VideoToolError("video_url 格式无效")

    if last_frame_url is not None and not isinstance(
        last_frame_url,
        str,
    ):
        raise VideoToolError("last_frame_url 格式无效")

    if status is not VideoTaskStatus.SUCCEEDED:
        video_url = None
        last_frame_url = None

    submitted_at = _parse_timestamp(
        payload.get("created_at"),
        task.submitted_at,
    )
    updated_at = _parse_timestamp(
        payload.get("updated_at"),
        max(task.updated_at, submitted_at),
    )

    if updated_at < submitted_at:
        updated_at = submitted_at

    model = payload.get("model")
    if not isinstance(model, str) or not model:
        model = task.model

    return VideoTaskRecord(
        shot_id=task.shot_id,
        task_id=task.task_id,
        model=model,
        status=status,
        submitted_at=submitted_at,
        updated_at=updated_at,
        video_url=video_url,
        last_frame_url=last_frame_url,
        error=error,
    )


def get_video_task(
    task: VideoTaskRecord,
) -> VideoTaskRecord:
    """查询一次真实任务状态，不轮询、不自动重试。"""

    api_key, _model, api_base = _load_video_settings()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        response = httpx.get(
            (
                f"{api_base}/contents/generations/tasks/"
                f"{task.task_id}"
            ),
            headers=headers,
            timeout=httpx.Timeout(
                timeout=30.0,
                connect=10.0,
            ),
        )
    except httpx.HTTPError as exc:
        raise VideoToolError(
            "查询视频任务时网络请求失败"
        ) from exc

    payload = _response_json(response)
    return parse_video_task_response(task, payload)
