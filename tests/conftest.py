import pytest

from domain_models import (
    CreativeBrief,
    DirectorPlan,
    ProjectStage,
    ProjectState,
    Shot,
)


@pytest.fixture
def sample_brief() -> CreativeBrief:
    return CreativeBrief(
        theme="雨夜旧电影院中的未来银幕",
        style="科幻悬疑、冷色调、写实电影感",
        audience="喜欢悬疑短片的年轻观众",
        constraints=[
            "不出现血腥画面",
            "保持单角色和单场景",
        ],
    )


@pytest.fixture
def sample_plan() -> DirectorPlan:
    common = {
        "location_id": "old_cinema",
        "scene_description": (
            "雨夜中废弃的新加坡旧电影院放映厅"
        ),
        "character_id": "girl",
        "character_description": (
            "穿透明雨衣、手持耳机的年轻女孩"
        ),
        "shot_size": "中景",
        "camera_angle": "平视",
        "camera_movement": "缓慢向前推进",
        "lighting": "冷蓝色银幕光与微弱走道灯",
        "continuity_notes": (
            "保持雨衣、耳机、座椅和银幕位置一致"
        ),
    }

    return DirectorPlan(
        synopsis=(
            "雨夜，女孩独自进入一座废弃电影院，"
            "发现银幕正在播放五分钟后的自己，"
            "而未来画面中的危险正逐渐逼近。"
        ),
        shots=[
            Shot(
                **common,
                shot_id="shot_1",
                duration_seconds=8,
                action="女孩进入放映厅并望向银幕",
                storyboard_prompt=(
                    "女孩站在空荡放映厅入口，"
                    "银幕发出冷蓝色光"
                ),
                video_prompt=(
                    "镜头跟随女孩进入放映厅，"
                    "银幕突然亮起"
                ),
            ),
            Shot(
                **common,
                shot_id="shot_2",
                duration_seconds=10,
                action="女孩发现银幕中的未来画面",
                storyboard_prompt=(
                    "女孩凝视银幕，银幕中出现未来的自己"
                ),
                video_prompt=(
                    "镜头缓慢推进，银幕显示未来画面"
                ),
            ),
            Shot(
                **common,
                shot_id="shot_3",
                duration_seconds=12,
                action="女孩听到身后座椅回弹声",
                storyboard_prompt=(
                    "女孩紧张回头，最后一排笼罩在阴影中"
                ),
                video_prompt=(
                    "女孩猛然回头，最后一排座椅轻微回弹"
                ),
            ),
        ],
    )


@pytest.fixture
def planned_state(
    sample_brief: CreativeBrief,
    sample_plan: DirectorPlan,
) -> ProjectState:
    return ProjectState(
        project_id="cine_storyboard_test",
        stage=ProjectStage.PLAN_READY,
        brief=sample_brief,
        plan=sample_plan,
    )