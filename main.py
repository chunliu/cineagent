import asyncio

from veadk import Runner
from domain_models import DirectorPlan
from director_agent import agent


async def main() -> None:
    runner = Runner(
        agent=agent,
        app_name="cineagentv2",
        user_id="learning_user",
    )

    idea = """
    请根据以下 Creative Brief 制定导演方案：

    主题：雨夜的新加坡旧电影院，女孩发现银幕正在播放五分钟后的自己。
    风格：科幻悬疑、冷色调、写实电影感。
    受众：喜欢悬疑短片的年轻观众。
    时长：30 秒。
    画幅：16:9。
    约束：单角色、单场景、不出现血腥画面。
    """

    result = await runner.run(
        idea,
        session_id="step-12-structured-plan-v1",
    )

    plan = DirectorPlan.model_validate_json(result)

    print("\n=== CineAgent 结构化导演方案 ===")
    print(plan.model_dump_json(indent=2))

    print("\n=== 约束检查 ===")
    print("镜头数:", len(plan.shots))
    print(
        "总时长:",
        sum(shot.duration_seconds for shot in plan.shots),
    )
    print(
        "镜头顺序:",
        [shot.shot_id for shot in plan.shots],
    )


if __name__ == "__main__":
    asyncio.run(main())
