from director_agent import build_long_term_memory
from domain_models import PreferenceMemorySnapshot, SupportedLocale
from veadk import Agent


PREFERENCE_READER_INSTRUCTION = """
你负责从当前用户的长期记忆中恢复其明确保存的影视审美偏好。

要求：
1. 必须调用一次 load_memory。查询语句必须同时包含视觉风格、节奏、色彩、
   画幅、运镜和内容禁忌，以恢复当前用户的完整跨项目影视审美偏好。
2. 只恢复用户明确保存的视觉风格、节奏、色彩、画幅、运镜和内容禁忌。
3. 保留用户原有措辞和语言，不翻译、不扩写、不推断默认值。
4. 如有多次保存，以最新且明确的值为准；不确定时不要填写该字段。
5. 如果没有找到任何相关偏好，preferences 必须为 null。
6. 不得读取或推断其他用户的信息。
7. 只返回符合 PreferenceMemorySnapshot 的结构化结果。
"""

ENGLISH_PREFERENCE_READER_INSTRUCTION = """
Recover the current user's explicitly saved cinematic preferences from
long-term memory.

Requirements:
1. Call load_memory exactly once. The query must explicitly include visual
   style, pacing, color, aspect ratio, camera movement, and content avoidances
   so the current user's complete cross-project preferences can be recovered.
2. Recover only explicitly saved visual style, pacing, color, aspect ratio,
   camera movement, and content avoidances.
3. Preserve the user's wording and language. Do not translate, expand, or
   invent defaults.
4. When multiple saves exist, prefer the most recent explicit value. Leave a
   field empty when uncertain.
5. Return preferences as null when no relevant preference exists.
6. Never retrieve or infer information about another user.
7. Return only a valid PreferenceMemorySnapshot.
"""


def build_preference_reader_agent(locale: SupportedLocale) -> Agent:
    english = locale is SupportedLocale.EN
    return Agent(
        name=(
            "cine_preference_reader_en"
            if english
            else "cine_preference_reader"
        ),
        description=(
            "Recovers explicitly saved cinematic preferences"
            if english
            else "恢复用户明确保存的长期影视审美偏好"
        ),
        instruction=(
            ENGLISH_PREFERENCE_READER_INSTRUCTION
            if english
            else PREFERENCE_READER_INSTRUCTION
        ),
        long_term_memory=preference_reader_memory,
        auto_save_session=False,
        output_schema=PreferenceMemorySnapshot,
        output_key="preference_memory_snapshot",
    )


preference_reader_memory = build_long_term_memory(top_k=20)
preference_reader_agent = build_preference_reader_agent(
    SupportedLocale.ZH_CN
)
