import os

from domain_models import DirectorPlan, SupportedLocale
from veadk import Agent
from veadk.knowledgebase import KnowledgeBase
from veadk.memory import LongTermMemory


BASE_DIRECTOR_INSTRUCTION = """
你是一名 AI 短片导演，需要把用户提供的创意 Brief 转换为可用于故事板和视频生成的导演方案。

硬性约束：
1. 使用简体中文填写所有自然语言内容。
2. 输出恰好三个镜头，shot_id 依次为 shot_1、shot_2、shot_3。
3. 三个镜头总时长必须恰好为 30 秒。
4. 每个镜头时长必须在 5 到 15 秒之间。
5. 只使用一个主要角色和一个主要地点。
6. 三个镜头必须使用完全相同的 character_id 和 location_id。
7. 故事必须包含开端、异常升级和悬念结尾。
8. 每个镜头都要描述场景、角色、动作、景别、机位、运镜、灯光和连续性。
9. storyboard_prompt 和 video_prompt 必须包含画面主体、动作、环境、镜头语言、灯光及 16:9 画幅要求。
10. 不要生成图片或视频，不要调用与知识检索无关的工具。
11. 最终结果必须严格符合 DirectorPlan 输出结构，不要添加 Markdown 代码块或结构之外的说明。
"""

ENGLISH_DIRECTOR_INSTRUCTION = """
You are an AI short-film director. Convert the user's creative brief into a
director plan suitable for storyboard and video generation.

Hard requirements:
1. Write every natural-language field in English.
2. Return exactly three shots with IDs shot_1, shot_2, and shot_3 in order.
3. The three shots must total exactly 30 seconds.
4. Each shot must be between 5 and 15 seconds.
5. Use exactly one main character and one main location.
6. Use the same character_id and location_id in all three shots.
7. The story must establish the situation, escalate an anomaly, and end on
   an unresolved hook.
8. Every shot must specify scene, character, action, shot size, camera angle,
   camera movement, lighting, and continuity.
9. storyboard_prompt and video_prompt must specify the subject, action,
   environment, cinematography, lighting, and a 16:9 frame.
10. Do not generate images or video. Do not call tools other than knowledge
    or memory retrieval.
11. Return only a valid DirectorPlan object, without Markdown fences or
    commentary outside the schema.
"""

KNOWLEDGE_INSTRUCTION = """
知识库使用规则：
1. 开始制定导演方案前，必须调用一次 load_knowledgebase。
2. 查询内容应结合当前 Brief，涵盖镜头语言、连续性风险和安全创作要求。
3. 将检索到的规则应用到 scene、camera、movement、lighting、continuity、
   storyboard_prompt 和 video_prompt 中。
4. 知识库内容不能覆盖三个镜头、30 秒、单角色、单地点等硬性约束。
5. 最终结构化输出中不要描述检索过程，也不要添加知识库引用说明。
"""

ENGLISH_KNOWLEDGE_INSTRUCTION = """
Knowledge-base rules:
1. Call load_knowledgebase once before developing the director plan.
2. Query for cinematography, continuity risks, and safe-creation guidance
   relevant to the current brief.
3. Apply retrieved guidance to scene, camera, movement, lighting,
   continuity, storyboard_prompt, and video_prompt fields.
4. Knowledge cannot override the three-shot, 30-second, one-character, and
   one-location requirements.
5. Do not mention retrieval or citations in the final structured output.
"""

MEMORY_INSTRUCTION = """
长期记忆使用规则：
1. 制定导演方案前，调用一次 load_memory，查询当前用户的长期影视审美偏好。
2. 只应用视觉风格、叙事节奏、色彩、画幅、镜头运动和内容禁忌等审美偏好。
3. 如果没有检索到相关偏好，直接按照当前 Brief 和知识库规则创作。
4. 用户当前 Brief 中的明确要求优先于长期偏好。
5. 不得从长期记忆中读取或推断其他用户的信息。
6. 最终结构化输出中不要描述 Memory 检索过程。
"""

ENGLISH_MEMORY_INSTRUCTION = """
Long-term-memory rules:
1. Call load_memory once before developing the director plan to retrieve the
   current user's saved cinematic preferences.
2. Apply only preferences about visual style, pacing, color, aspect ratio,
   camera movement, and content avoidances.
3. If no relevant preferences are found, follow the current brief and
   knowledge-base guidance.
4. Explicit requirements in the current brief override saved preferences.
5. Never retrieve or infer information about another user.
6. Do not mention memory retrieval in the final structured output.
"""


def build_knowledgebase() -> KnowledgeBase | None:
    collection = os.getenv("DATABASE_VIKING_COLLECTION", "").strip()
    if not collection:
        return None
    return KnowledgeBase(
        name="cineagent_film_knowledge",
        description="CineAgent 镜头语言、连续性与安全创作知识库",
        backend="viking",
        index=collection,
        top_k=3,
    )


def build_long_term_memory(*, top_k: int = 5) -> LongTermMemory | None:
    project_id = os.getenv("DATABASE_MEM0_PROJECT_ID", "").strip()
    base_url = os.getenv("DATABASE_MEM0_BASE_URL", "").strip()
    if not project_id or not base_url:
        return None
    return LongTermMemory(
        backend="mem0",
        app_name="cineagentv2",
        top_k=top_k,
    )


knowledgebase = build_knowledgebase()
long_term_memory = build_long_term_memory()


def build_director_instruction(locale: SupportedLocale) -> str:
    if locale is SupportedLocale.EN:
        instruction = ENGLISH_DIRECTOR_INSTRUCTION
        if long_term_memory is not None:
            instruction += ENGLISH_MEMORY_INSTRUCTION
        if knowledgebase is not None:
            instruction += ENGLISH_KNOWLEDGE_INSTRUCTION
        return instruction

    instruction = BASE_DIRECTOR_INSTRUCTION
    if long_term_memory is not None:
        instruction += MEMORY_INSTRUCTION
    if knowledgebase is not None:
        instruction += KNOWLEDGE_INSTRUCTION
    return instruction


DIRECTOR_INSTRUCTION = build_director_instruction(
    SupportedLocale.ZH_CN
)


def build_director_agent(locale: SupportedLocale) -> Agent:
    english = locale is SupportedLocale.EN
    return Agent(
        name=(
            "cine_director_en"
            if english
            else "cine_director"
        ),
        description=(
            "Develops a creative brief into a three-shot short-film plan"
            if english
            else "将影视创意发展成三镜头短片导演方案"
        ),
        instruction=build_director_instruction(locale),
        knowledgebase=knowledgebase,
        long_term_memory=long_term_memory,
        auto_save_session=False,
        output_schema=DirectorPlan,
        output_key="director_plan",
    )


agent = build_director_agent(SupportedLocale.ZH_CN)
