from director_agent import long_term_memory
from domain_models import SupportedLocale
from veadk import Agent


PREFERENCE_INSTRUCTION = """
你负责接收用户明确提交的长期影视审美偏好。

要求：
1. 只确认收到的偏好，不创建剧本或镜头方案。
2. 不扩写、猜测或添加用户没有表达的偏好。
3. 不调用 load_memory 或其他工具。
4. 不在回复中包含项目状态、素材路径、任务 ID 或凭证。
5. 使用一句简短中文确认已收到偏好。
"""

ENGLISH_PREFERENCE_INSTRUCTION = """
You receive cinematic preferences explicitly submitted by the user.

Requirements:
1. Only acknowledge the submitted preferences. Do not create a script or
   shot plan.
2. Do not expand, infer, or add preferences the user did not state.
3. Do not call load_memory or any other tool.
4. Do not include project state, asset paths, task IDs, or credentials.
5. Confirm receipt in one short English sentence.
"""


def build_preference_agent(locale: SupportedLocale) -> Agent:
    english = locale is SupportedLocale.EN
    return Agent(
        name=(
            "cine_preference_recorder_en"
            if english
            else "cine_preference_recorder"
        ),
        description=(
            "Records explicitly submitted cross-project cinematic preferences"
            if english
            else "确认用户明确提交的跨项目影视审美偏好"
        ),
        instruction=(
            ENGLISH_PREFERENCE_INSTRUCTION
            if english
            else PREFERENCE_INSTRUCTION
        ),
        long_term_memory=long_term_memory,
        auto_save_session=False,
    )


preference_agent = build_preference_agent(
    SupportedLocale.ZH_CN
)
