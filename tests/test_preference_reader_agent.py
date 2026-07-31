import preference_reader_agent
from domain_models import PreferenceMemorySnapshot, SupportedLocale


def test_preference_reader_uses_structured_output() -> None:
    assert (
        preference_reader_agent.preference_reader_agent.output_schema
        is PreferenceMemorySnapshot
    )
    assert (
        preference_reader_agent.preference_reader_agent.auto_save_session
        is False
    )
    if preference_reader_agent.preference_reader_memory is not None:
        assert preference_reader_agent.preference_reader_memory.top_k == 20


def test_preference_reader_preserves_language_and_avoids_defaults() -> None:
    chinese = preference_reader_agent.build_preference_reader_agent(
        SupportedLocale.ZH_CN
    )
    english = preference_reader_agent.build_preference_reader_agent(
        SupportedLocale.EN
    )

    assert "不推断默认值" in chinese.instruction
    assert "内容禁忌" in chinese.instruction
    assert "Do not translate" in english.instruction
