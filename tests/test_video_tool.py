from datetime import datetime, timezone

import pytest

from domain_models import (
    Shot,
    SupportedLocale,
    VideoTaskRecord,
    VideoTaskStatus,
)
from video_tool import (
    VideoToolError,
    build_submit_payload,
    parse_video_task_response,
)


def make_shot() -> Shot:
    return Shot(
        shot_id="shot_1",
        duration_seconds=10,
        location_id="garden_pool",
        scene_description="凌晨植物园中的睡莲池",
        character_id="girl_01",
        character_description="穿米白色连衣裙的黑发女孩",
        action="女孩站在池边低头观察水面倒影",
        shot_size="全景",
        camera_angle="平视",
        camera_movement="固定镜头",
        lighting="冷蓝色月光从左上方照射",
        continuity_notes="角色服装与场景保持一致",
        storyboard_prompt=(
            "电影故事板，女孩站在睡莲池边观察倒影"
        ),
        video_prompt=(
            "固定全景，女孩缓步走到池边并低头观察水面"
        ),
    )


def make_task() -> VideoTaskRecord:
    timestamp = datetime(
        2026,
        7,
        28,
        8,
        0,
        tzinfo=timezone.utc,
    )
    return VideoTaskRecord(
        shot_id="shot_1",
        task_id="cgt-test-001",
        model="doubao-seedance-test",
        submitted_at=timestamp,
        updated_at=timestamp,
    )


def test_build_submit_payload_uses_storyboard() -> None:
    payload = build_submit_payload(
        make_shot(),
        "doubao-seedance-test",
        "https://example.com/storyboard.jpeg?signed=1",
    )

    assert payload["model"] == "doubao-seedance-test"
    assert payload["return_last_frame"] is True
    assert payload["content"][0]["type"] == "text"
    assert "--ratio 16:9 --dur 10" in (
        payload["content"][0]["text"]
    )
    assert payload["content"][1] == {
        "type": "image_url",
        "image_url": {
            "url": (
                "https://example.com/"
                "storyboard.jpeg?signed=1"
            )
        },
        "role": "first_frame",
    }


def test_build_first_last_frame_payload() -> None:
    payload = build_submit_payload(
        make_shot(),
        "doubao-seedance-test",
        "https://example.com/previous-frame.jpg",
        "https://example.com/current-storyboard.jpeg",
    )

    assert [
        item.get("role")
        for item in payload["content"][1:]
    ] == ["first_frame", "last_frame"]
    assert (
        "图片1是上一镜头的真实尾帧"
        in payload["content"][0]["text"]
    )
    assert (
        payload["content"][1]["image_url"]["url"]
        == "https://example.com/previous-frame.jpg"
    )
    assert (
        payload["content"][2]["image_url"]["url"]
        == "https://example.com/current-storyboard.jpeg"
    )


def test_build_first_last_frame_payload_in_english() -> None:
    payload = build_submit_payload(
        make_shot(),
        "doubao-seedance-test",
        "https://example.com/previous-frame.jpg",
        "https://example.com/current-storyboard.jpeg",
        SupportedLocale.EN,
    )

    prompt = payload["content"][0]["text"]
    assert "actual last frame of the previous shot" in prompt
    assert "图片1是上一镜头" not in prompt


def test_parse_succeeded_video_task() -> None:
    task = parse_video_task_response(
        make_task(),
        {
            "id": "cgt-test-001",
            "model": "doubao-seedance-real",
            "status": "succeeded",
            "created_at": "1785225600",
            "updated_at": 1785225660,
            "content": {
                "video_url": "https://example.com/video.mp4",
                "last_frame_url": (
                    "https://example.com/last-frame.png"
                ),
            },
        },
    )

    assert task.status is VideoTaskStatus.SUCCEEDED
    assert task.model == "doubao-seedance-real"
    assert task.video_url == "https://example.com/video.mp4"
    assert task.last_frame_url is not None


def test_parse_failed_video_task() -> None:
    task = parse_video_task_response(
        make_task(),
        {
            "id": "cgt-test-001",
            "status": "failed",
            "error": {
                "code": "InputImageSensitiveContentDetected",
                "message": "input image rejected",
            },
        },
    )

    assert task.status is VideoTaskStatus.FAILED
    assert task.error is not None
    assert (
        task.error.code
        == "InputImageSensitiveContentDetected"
    )
    assert task.video_url is None


def test_parse_rejects_mismatched_task_id() -> None:
    with pytest.raises(
        VideoToolError,
        match="task_id 与本地记录不一致",
    ):
        parse_video_task_response(
            make_task(),
            {
                "id": "cgt-other",
                "status": "queued",
            },
        )
