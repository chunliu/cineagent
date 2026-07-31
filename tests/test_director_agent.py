import director_agent
from domain_models import DirectorPlan, SupportedLocale


def test_director_agent_uses_structured_output() -> None:
    assert director_agent.agent.output_schema is DirectorPlan
    assert director_agent.agent.output_key == "director_plan"


def test_build_knowledgebase_returns_none_without_collection(
    monkeypatch,
) -> None:
    monkeypatch.delenv(
        "DATABASE_VIKING_COLLECTION",
        raising=False,
    )

    assert director_agent.build_knowledgebase() is None


def test_build_knowledgebase_uses_viking_configuration(
    monkeypatch,
) -> None:
    captured: dict = {}

    def fake_knowledgebase(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setenv(
        "DATABASE_VIKING_COLLECTION",
        "cineagent_film_knowledge",
    )
    monkeypatch.setattr(
        director_agent,
        "KnowledgeBase",
        fake_knowledgebase,
    )

    result = director_agent.build_knowledgebase()

    assert result is not None
    assert captured == {
        "name": "cineagent_film_knowledge",
        "description": (
            "CineAgent 镜头语言、连续性与安全创作知识库"
        ),
        "backend": "viking",
        "index": "cineagent_film_knowledge",
        "top_k": 3,
    }


def test_build_long_term_memory_accepts_custom_retrieval_window(
    monkeypatch,
) -> None:
    captured: dict = {}

    monkeypatch.setenv("DATABASE_MEM0_PROJECT_ID", "mp-test")
    monkeypatch.setenv(
        "DATABASE_MEM0_BASE_URL",
        "https://mem0.example.com",
    )
    monkeypatch.setattr(
        director_agent,
        "LongTermMemory",
        lambda **kwargs: captured.update(kwargs) or object(),
    )

    assert director_agent.build_long_term_memory(top_k=20) is not None
    assert captured["top_k"] == 20


def test_knowledge_instruction_is_conditional() -> None:
    assert "load_knowledgebase" not in (
        director_agent.BASE_DIRECTOR_INSTRUCTION
    )
    assert "load_knowledgebase" in (
        director_agent.KNOWLEDGE_INSTRUCTION
    )


def test_build_long_term_memory_returns_none_without_config(
    monkeypatch,
) -> None:
    monkeypatch.delenv(
        "DATABASE_MEM0_PROJECT_ID",
        raising=False,
    )
    monkeypatch.delenv(
        "DATABASE_MEM0_BASE_URL",
        raising=False,
    )

    assert director_agent.build_long_term_memory() is None


def test_build_long_term_memory_uses_mem0(
    monkeypatch,
) -> None:
    captured: dict = {}

    def fake_long_term_memory(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setenv(
        "DATABASE_MEM0_PROJECT_ID",
        "mp-test",
    )
    monkeypatch.setenv(
        "DATABASE_MEM0_BASE_URL",
        "https://mem0.example.com",
    )
    monkeypatch.setattr(
        director_agent,
        "LongTermMemory",
        fake_long_term_memory,
    )

    result = director_agent.build_long_term_memory()

    assert result is not None
    assert captured == {
        "backend": "mem0",
        "app_name": "cineagentv2",
        "top_k": 5,
    }


def test_memory_instruction_is_conditional() -> None:
    assert "load_memory" not in (
        director_agent.BASE_DIRECTOR_INSTRUCTION
    )
    assert "load_memory" in (
        director_agent.MEMORY_INSTRUCTION
    )


def test_english_director_instruction_is_language_isolated() -> None:
    instruction = director_agent.build_director_instruction(
        SupportedLocale.EN
    )

    assert "Write every natural-language field in English." in instruction
    assert "使用简体中文填写所有自然语言内容" not in instruction
