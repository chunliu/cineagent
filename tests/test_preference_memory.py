import asyncio

import pytest

import action_service as cineagent
from domain_models import (
    CinematicPreferences,
    GetPreferencesRequest,
    SavePreferencesRequest,
)


class FakePreferenceRunner:
    def __init__(self, *, memory_configured: bool) -> None:
        self.long_term_memory = (
            object() if memory_configured else None
        )
        self.run_calls: list[dict] = []
        self.save_calls: list[dict] = []

    async def run(self, **kwargs) -> str:
        self.run_calls.append(kwargs)
        return "已收到并记录你的影视审美偏好。"

    async def save_session_to_long_term_memory(
        self,
        **kwargs,
    ) -> None:
        self.save_calls.append(kwargs)


class FakePreferenceReaderRunner:
    def __init__(
        self,
        *,
        memory_configured: bool,
        response: str,
    ) -> None:
        self.long_term_memory = (
            object() if memory_configured else None
        )
        self.response = response
        self.run_calls: list[dict] = []

    async def run(self, **kwargs) -> str:
        self.run_calls.append(kwargs)
        return self.response


def make_request() -> SavePreferencesRequest:
    return SavePreferencesRequest(
        action="save_preferences",
        preferences=CinematicPreferences(
            visual_style="写实电影感",
            pacing="慢节奏",
            color_palette="冷蓝色调",
            camera_movement="固定镜头与缓慢推进",
            content_avoidances=["避免血腥画面"],
        ),
    )


def test_save_preferences_explicitly_saves_session(
    monkeypatch,
) -> None:
    fake_runner = FakePreferenceRunner(
        memory_configured=True,
    )
    monkeypatch.setattr(
        cineagent,
        "preference_runner",
        fake_runner,
    )

    response = asyncio.run(
        cineagent.save_preferences(
            make_request(),
            user_id="learning_user",
            session_id="preference-session-1",
        )
    )

    assert response.status == "submitted"
    assert response.session_id == "preference-session-1"
    assert len(fake_runner.run_calls) == 1
    assert len(fake_runner.save_calls) == 1

    run_call = fake_runner.run_calls[0]
    assert run_call["user_id"] == "learning_user"
    assert run_call["session_id"] == "preference-session-1"
    assert "冷蓝色调" in run_call["messages"]
    assert "project_id" not in run_call["messages"]

    assert fake_runner.save_calls == [
        {
            "session_id": "preference-session-1",
            "user_id": "learning_user",
                "app_name": "cineagentv2",
        }
    ]


def test_save_preferences_requires_memory(
    monkeypatch,
) -> None:
    fake_runner = FakePreferenceRunner(
        memory_configured=False,
    )
    monkeypatch.setattr(
        cineagent,
        "preference_runner",
        fake_runner,
    )

    with pytest.raises(
        RuntimeError,
        match="Long-term memory is not configured",
    ):
        asyncio.run(
            cineagent.save_preferences(
                make_request(),
                user_id="learning_user",
                session_id="preference-session-2",
            )
        )

    assert fake_runner.run_calls == []
    assert fake_runner.save_calls == []


def test_get_preferences_returns_structured_memory(
    monkeypatch,
) -> None:
    fake_runner = FakePreferenceReaderRunner(
        memory_configured=True,
        response=(
            '{"preferences":{"visual_style":"写实电影感",'
            '"pacing":"慢节奏","color_palette":"冷蓝色调",'
            '"aspect_ratio":"16:9",'
            '"camera_movement":"固定镜头与缓慢推进",'
            '"content_avoidances":["避免血腥画面"]}}'
        ),
    )
    monkeypatch.setattr(
        cineagent,
        "preference_reader_runner",
        fake_runner,
    )

    response = asyncio.run(
        cineagent.get_preferences(
            GetPreferencesRequest(action="get_preferences"),
            user_id="learning_user",
            session_id="preference-load-session-1",
        )
    )

    assert response.status == "found"
    assert response.preferences is not None
    assert response.preferences.visual_style == "写实电影感"
    assert response.preferences.content_avoidances == ["避免血腥画面"]
    assert fake_runner.run_calls[0]["user_id"] == "learning_user"
    assert fake_runner.run_calls[0]["session_id"] == (
        "preference-load-session-1"
    )


def test_get_preferences_returns_empty_without_relevant_memory(
    monkeypatch,
) -> None:
    fake_runner = FakePreferenceReaderRunner(
        memory_configured=True,
        response='{"preferences":null}',
    )
    monkeypatch.setattr(
        cineagent,
        "preference_reader_runner",
        fake_runner,
    )

    response = asyncio.run(
        cineagent.get_preferences(
            GetPreferencesRequest(action="get_preferences"),
            user_id="new_user",
            session_id="preference-load-session-2",
        )
    )

    assert response.status == "empty"
    assert response.preferences is None


def test_get_preferences_requires_memory(monkeypatch) -> None:
    fake_runner = FakePreferenceReaderRunner(
        memory_configured=False,
        response='{"preferences":null}',
    )
    monkeypatch.setattr(
        cineagent,
        "preference_reader_runner",
        fake_runner,
    )

    with pytest.raises(
        RuntimeError,
        match="Long-term memory is not configured",
    ):
        asyncio.run(
            cineagent.get_preferences(
                GetPreferencesRequest(action="get_preferences"),
                user_id="learning_user",
                session_id="preference-load-session-3",
            )
        )

    assert fake_runner.run_calls == []
