import pytest
from pydantic import ValidationError

from domain_models import (
    ApprovalStatus,
    AssemblyTaskError,
    AssemblyTaskRecord,
    AssemblyTaskStatus,
    CinematicPreferences,
    CreativeBrief,
    CreateProjectRequest,
    DirectorPlan,
    ProjectStage,
    ProjectState,
    ReviewDecision,
    SavePreferencesRequest,
    Shot,
    StoredArtifactRef,
    StoryboardReview,
    StoryboardArtifactRef,
    SupportedLocale,
    VideoTaskError,
    VideoTaskRecord,
    VideoTaskStatus,
)


def make_brief() -> CreativeBrief:
    return CreativeBrief(
        theme="雨夜旧电影院中的未来银幕",
        style="科幻悬疑、冷色调、写实电影感",
        audience="喜欢悬疑短片的年轻观众",
        constraints=["不出现血腥画面"],
    )


def make_shot(
    shot_id: str,
    duration_seconds: int,
    *,
    location_id: str = "old_cinema",
    character_id: str = "girl",
) -> Shot:
    return Shot(
        shot_id=shot_id,
        duration_seconds=duration_seconds,
        location_id=location_id,
        scene_description="雨夜中废弃的新加坡旧电影院放映厅",
        character_id=character_id,
        character_description="穿透明雨衣、手持耳机的年轻女孩",
        action="女孩发现银幕正在播放五分钟后的自己",
        shot_size="中景",
        camera_angle="平视",
        camera_movement="缓慢向前推进",
        lighting="冷蓝色银幕光与微弱的走道灯",
        continuity_notes="保持雨衣、耳机和银幕画面的位置一致",
        storyboard_prompt=(
            "电影故事板，雨夜废弃电影院，女孩望向发光银幕，"
            "冷蓝色调，16:9"
        ),
        video_prompt=(
            "写实电影镜头，镜头缓慢推进，女孩发现银幕中的未来画面，"
            "冷蓝色灯光，16:9"
        ),
    )


def make_valid_plan() -> DirectorPlan:
    return DirectorPlan(
        synopsis=(
            "雨夜，女孩独自进入一座废弃电影院，发现银幕正在播放"
            "五分钟后的自己，而未来画面中的危险正逐渐逼近。"
        ),
        shots=[
            make_shot("shot_1", 8),
            make_shot("shot_2", 10),
            make_shot("shot_3", 12),
        ],
    )


def test_valid_three_shot_plan() -> None:
    plan = make_valid_plan()

    assert len(plan.shots) == 3
    assert sum(shot.duration_seconds for shot in plan.shots) == 30
    assert [shot.shot_id for shot in plan.shots] == [
        "shot_1",
        "shot_2",
        "shot_3",
    ]


def test_plan_rejects_wrong_shot_count() -> None:
    with pytest.raises(ValidationError):
        DirectorPlan(
            synopsis=make_valid_plan().synopsis,
            shots=[
                make_shot("shot_1", 15),
                make_shot("shot_2", 15),
            ],
        )


def test_plan_rejects_wrong_total_duration() -> None:
    with pytest.raises(
        ValidationError,
        match="三个镜头总时长必须为 30 秒",
    ):
        DirectorPlan(
            synopsis=make_valid_plan().synopsis,
            shots=[
                make_shot("shot_1", 8),
                make_shot("shot_2", 10),
                make_shot("shot_3", 10),
            ],
        )


def test_plan_rejects_wrong_shot_order() -> None:
    with pytest.raises(
        ValidationError,
        match="shot_id 必须依次为",
    ):
        DirectorPlan(
            synopsis=make_valid_plan().synopsis,
            shots=[
                make_shot("shot_2", 8),
                make_shot("shot_1", 10),
                make_shot("shot_3", 12),
            ],
        )


def test_plan_rejects_multiple_locations() -> None:
    with pytest.raises(
        ValidationError,
        match="同一个 location_id",
    ):
        DirectorPlan(
            synopsis=make_valid_plan().synopsis,
            shots=[
                make_shot("shot_1", 8),
                make_shot(
                    "shot_2",
                    10,
                    location_id="cinema_corridor",
                ),
                make_shot("shot_3", 12),
            ],
        )


def test_plan_rejects_multiple_characters() -> None:
    with pytest.raises(
        ValidationError,
        match="同一个 character_id",
    ):
        DirectorPlan(
            synopsis=make_valid_plan().synopsis,
            shots=[
                make_shot("shot_1", 8),
                make_shot(
                    "shot_2",
                    10,
                    character_id="mysterious_man",
                ),
                make_shot("shot_3", 12),
            ],
        )


def test_brief_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        CreativeBrief(
            theme="雨夜旧电影院中的未来银幕",
            style="科幻悬疑",
            audience="年轻观众",
            unexpected_field="不应被静默接受", # type: ignore
        )


def test_legacy_project_state_defaults_to_chinese() -> None:
    state = ProjectState(
        project_id="cine_legacy_locale",
        brief=make_brief(),
    )
    payload = state.model_dump(mode="json")
    payload.pop("content_locale")

    restored = ProjectState.model_validate(payload)

    assert restored.content_locale is SupportedLocale.ZH_CN


def test_english_plan_accepts_bounded_verbose_lighting() -> None:
    plan = make_valid_plan()
    verbose_lighting = (
        "Soft predawn skylight filters through the conservatory glass, "
        "creating a cool cyan ambient wash while one restrained warm "
        "practical light shapes the subject from camera left; reflections "
        "remain dimmer than the real figure and preserve the same direction "
        "of light across the full sequence."
    )
    payload = plan.model_dump(mode="python")
    for shot in payload["shots"]:
        shot["lighting"] = verbose_lighting

    validated = DirectorPlan.model_validate(payload)

    assert validated.shots[0].lighting == verbose_lighting


def test_create_project_request_supports_action_and_legacy() -> None:
    explicit = CreateProjectRequest(
        action="create_project",
        project_id="cine_explicit_create",
        brief=make_brief(),
    )
    legacy = CreateProjectRequest(
        project_id="cine_legacy_create",
        brief=make_brief(),
    )

    assert explicit.action == "create_project"
    assert legacy.action is None


def test_valid_cinematic_preferences() -> None:
    preferences = CinematicPreferences(
        visual_style="写实电影感",
        pacing="慢节奏",
        color_palette="冷蓝色调",
        camera_movement="以固定镜头和缓慢推进为主",
        content_avoidances=["避免血腥画面"],
    )

    assert preferences.pacing == "慢节奏"
    assert preferences.content_avoidances == ["避免血腥画面"]


def test_cinematic_preferences_reject_empty_input() -> None:
    with pytest.raises(
        ValidationError,
        match="至少需要提供一项影视审美偏好",
    ):
        CinematicPreferences()


def test_save_preferences_rejects_project_fields() -> None:
    with pytest.raises(ValidationError):
        SavePreferencesRequest(
            action="save_preferences",
            preferences=CinematicPreferences(
                visual_style="写实电影感",
            ),
            project_id="cine_should_not_be_saved",  # type: ignore
        )


def test_project_state_defaults() -> None:
    state = ProjectState(
        project_id="cine_test_project",
        brief=make_brief(),
    )

    assert state.stage is ProjectStage.BRIEF_RECEIVED
    assert state.plan is None
    assert state.approved_shot_ids == []
    assert state.video_tasks == {}
    assert state.final_video_ref is None


def test_project_state_migrates_legacy_storyboard_paths() -> None:
    state = ProjectState(
        project_id="cine_legacy_storyboard",
        brief=make_brief(),
        storyboard_refs={
            "shot_1": "artifacts/shot_1.jpeg",
        },
    )

    assert state.storyboard_refs["shot_1"] == (
        StoryboardArtifactRef(
            local_path="artifacts/shot_1.jpeg"
        )
    )

def test_plan_ready_stage_requires_plan() -> None:
    with pytest.raises(
        ValidationError,
        match="必须包含导演方案",
    ):
        ProjectState(
            project_id="cine_invalid_state",
            stage=ProjectStage.PLAN_READY,
            brief=make_brief(),
        )

def test_storyboards_ready_requires_all_refs() -> None:
    with pytest.raises(
        ValidationError,
        match="故事板引用必须完整覆盖全部镜头",
    ):
        ProjectState(
            project_id="cine_incomplete_storyboards",
            stage=ProjectStage.STORYBOARDS_READY,
            brief=make_brief(),
            plan=make_valid_plan(),
            storyboard_refs={
                "shot_1": "artifacts/shot_1.jpeg",
            },
        )

def make_storyboard_refs() -> dict[str, str]:
    return {
        "shot_1": "artifacts/shot_1.jpeg",
        "shot_2": "artifacts/shot_2.jpeg",
        "shot_3": "artifacts/shot_3.jpeg",
    }


def make_approved_reviews() -> dict[str, StoryboardReview]:
    return {
        shot_id: StoryboardReview(
            shot_id=shot_id,
            decision=ReviewDecision.APPROVED,
            reviewer_id="learning_user",
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }


def make_video_task(
    shot_id: str,
    *,
    status: VideoTaskStatus = VideoTaskStatus.QUEUED,
) -> VideoTaskRecord:
    task_data = {
        "shot_id": shot_id,
        "task_id": f"cgt-{shot_id}",
        "model": "doubao-seedance-test",
        "status": status,
    }

    if status is VideoTaskStatus.SUCCEEDED:
        task_data["video_url"] = (
            f"https://example.com/{shot_id}.mp4"
        )

    return VideoTaskRecord.model_validate(task_data)


def make_approved_state_data() -> dict[str, object]:
    return {
        "project_id": "cine_video_project",
        "stage": ProjectStage.STORYBOARDS_APPROVED,
        "brief": make_brief(),
        "plan": make_valid_plan(),
        "storyboard_refs": make_storyboard_refs(),
        "approval_status": ApprovalStatus.APPROVED,
        "approved_shot_ids": [
            "shot_1",
            "shot_2",
            "shot_3",
        ],
        "storyboard_reviews": make_approved_reviews(),
    }


def make_stored_artifact(
    shot_id: str,
    suffix: str,
    content_type: str,
) -> StoredArtifactRef:
    return StoredArtifactRef(
        local_path=f"artifacts/{shot_id}{suffix}",
        tos_uri=(
            "tos://cineagent-test-content/"
            f"cineagent/projects/test/{shot_id}{suffix}"
        ),
        sha256="a" * 64,
        size_bytes=1024,
        content_type=content_type,
    )


def test_rejected_review_requires_reason() -> None:
    with pytest.raises(
        ValidationError,
        match="驳回故事板时必须填写原因",
    ):
        StoryboardReview(
            shot_id="shot_2",
            decision=ReviewDecision.REJECTED,
            reviewer_id="learning_user",
        )


def test_partial_storyboard_review_state() -> None:
    state = ProjectState(
        project_id="cine_partial_review",
        stage=ProjectStage.STORYBOARDS_READY,
        brief=make_brief(),
        plan=make_valid_plan(),
        storyboard_refs=make_storyboard_refs(),
        approval_status=ApprovalStatus.PARTIAL,
        approved_shot_ids=["shot_1"],
        storyboard_reviews={
            "shot_1": StoryboardReview(
                shot_id="shot_1",
                decision=ReviewDecision.APPROVED,
                reviewer_id="learning_user",
            ),
            "shot_2": StoryboardReview(
                shot_id="shot_2",
                decision=ReviewDecision.REJECTED,
                reviewer_id="learning_user",
                reason="水中倒影看起来像第二个实体人物",
            ),
        },
    )

    assert state.approval_status is ApprovalStatus.PARTIAL
    assert state.approved_shot_ids == ["shot_1"]


def test_rejects_inconsistent_approved_shot_ids() -> None:
    with pytest.raises(
        ValidationError,
        match="approved_shot_ids 与故事板审核记录不一致",
    ):
        ProjectState(
            project_id="cine_inconsistent_review",
            stage=ProjectStage.STORYBOARDS_READY,
            brief=make_brief(),
            plan=make_valid_plan(),
            storyboard_refs=make_storyboard_refs(),
            approval_status=ApprovalStatus.PARTIAL,
            approved_shot_ids=[],
            storyboard_reviews={
                "shot_1": StoryboardReview(
                    shot_id="shot_1",
                    decision=ReviewDecision.APPROVED,
                    reviewer_id="learning_user",
                ),
            },
        )


def test_approved_stage_requires_all_shots_approved() -> None:
    with pytest.raises(
        ValidationError,
        match="要求所有故事板均已批准",
    ):
        ProjectState(
            project_id="cine_invalid_approval_gate",
            stage=ProjectStage.STORYBOARDS_APPROVED,
            brief=make_brief(),
            plan=make_valid_plan(),
            storyboard_refs=make_storyboard_refs(),
            approval_status=ApprovalStatus.PARTIAL,
            approved_shot_ids=["shot_1"],
            storyboard_reviews={
                "shot_1": StoryboardReview(
                    shot_id="shot_1",
                    decision=ReviewDecision.APPROVED,
                    reviewer_id="learning_user",
                ),
                "shot_2": StoryboardReview(
                    shot_id="shot_2",
                    decision=ReviewDecision.REJECTED,
                    reviewer_id="learning_user",
                    reason="倒影的空间关系不正确",
                ),
            },
        )


def test_valid_queued_video_task() -> None:
    task = VideoTaskRecord(
        shot_id="shot_1",
        task_id="cgt-test-001",
        model="doubao-seedance-test",
    )

    assert task.status is VideoTaskStatus.QUEUED
    assert task.video_url is None
    assert task.error is None


def test_succeeded_video_task_requires_video_url() -> None:
    with pytest.raises(
        ValidationError,
        match="必须包含 video_url",
    ):
        VideoTaskRecord(
            shot_id="shot_1",
            task_id="cgt-test-001",
            model="doubao-seedance-test",
            status=VideoTaskStatus.SUCCEEDED,
        )


def test_failed_video_task_requires_error() -> None:
    with pytest.raises(
        ValidationError,
        match="必须包含 error",
    ):
        VideoTaskRecord(
            shot_id="shot_2",
            task_id="cgt-test-002",
            model="doubao-seedance-test",
            status=VideoTaskStatus.FAILED,
        )


def test_failed_video_task_with_error() -> None:
    task = VideoTaskRecord(
        shot_id="shot_3",
        task_id="cgt-test-003",
        model="doubao-seedance-test",
        status=VideoTaskStatus.FAILED,
        error=VideoTaskError(
            code="OutputVideoSensitiveContentDetected",
            message="生成结果未通过内容安全检查",
        ),
    )

    assert task.error is not None
    assert (
        task.error.code
        == "OutputVideoSensitiveContentDetected"
    )


def test_succeeded_assembly_task_requires_output_manifest() -> None:
    with pytest.raises(
        ValidationError,
        match="完整输出信息",
    ):
        AssemblyTaskRecord(
            tool_id="t-test",
            user_session_id="cineagent-media-cine-test",
            task_id="task-test",
            worker_path="worker/sandbox_media_worker-test.py",
            status=AssemblyTaskStatus.SUCCEEDED,
        )


def test_failed_assembly_task_requires_error() -> None:
    task = AssemblyTaskRecord(
        tool_id="t-test",
        user_session_id="cineagent-media-cine-test",
        task_id="task-test",
        worker_path="worker/sandbox_media_worker-test.py",
        status=AssemblyTaskStatus.FAILED,
        error=AssemblyTaskError(
            code="SandboxCommandFailed",
            message="FFmpeg exited with code 1",
        ),
    )

    assert task.error is not None


def test_migrates_empty_legacy_video_task_ids() -> None:
    legacy_state = make_approved_state_data()
    legacy_state["video_task_ids"] = {}

    state = ProjectState.model_validate(legacy_state)

    assert state.video_tasks == {}
    assert "video_task_ids" not in state.model_dump()


def test_storyboards_approved_allows_partial_submission() -> None:
    state_data = make_approved_state_data()
    state_data["video_tasks"] = {
        "shot_1": make_video_task("shot_1"),
    }

    state = ProjectState.model_validate(state_data)

    assert state.stage is ProjectStage.STORYBOARDS_APPROVED
    assert set(state.video_tasks) == {"shot_1"}


def test_video_tasks_require_all_storyboards_approved() -> None:
    with pytest.raises(
        ValidationError,
        match="提交视频任务前必须批准全部故事板",
    ):
        ProjectState(
            project_id="cine_unapproved_video",
            stage=ProjectStage.STORYBOARDS_READY,
            brief=make_brief(),
            plan=make_valid_plan(),
            storyboard_refs=make_storyboard_refs(),
            approval_status=ApprovalStatus.PARTIAL,
            approved_shot_ids=["shot_1"],
            storyboard_reviews={
                "shot_1": StoryboardReview(
                    shot_id="shot_1",
                    decision=ReviewDecision.APPROVED,
                    reviewer_id="learning_user",
                ),
                "shot_2": StoryboardReview(
                    shot_id="shot_2",
                    decision=ReviewDecision.REJECTED,
                    reviewer_id="learning_user",
                    reason="需要修正倒影空间关系",
                ),
            },
            video_tasks={
                "shot_1": make_video_task("shot_1"),
            },
        )


def test_videos_submitted_requires_all_tasks() -> None:
    state_data = make_approved_state_data()
    state_data["stage"] = ProjectStage.VIDEOS_SUBMITTED
    state_data["video_tasks"] = {
        "shot_1": make_video_task("shot_1"),
    }

    with pytest.raises(
        ValidationError,
        match="视频任务必须完整覆盖全部镜头",
    ):
        ProjectState.model_validate(state_data)


def test_videos_ready_requires_successful_tasks_and_clips() -> None:
    state_data = make_approved_state_data()
    state_data["stage"] = ProjectStage.VIDEOS_READY
    state_data["video_tasks"] = {
        shot_id: make_video_task(
            shot_id,
            status=VideoTaskStatus.SUCCEEDED,
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }
    state_data["clip_refs"] = {
        shot_id: make_stored_artifact(
            shot_id,
            ".mp4",
            "video/mp4",
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }
    state_data["last_frame_refs"] = {
        shot_id: make_stored_artifact(
            shot_id,
            ".png",
            "image/png",
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }

    state = ProjectState.model_validate(state_data)
    assert state.stage is ProjectStage.VIDEOS_READY

    unfinished_data = dict(state_data)
    unfinished_data["video_tasks"] = {
        **state_data["video_tasks"],
        "shot_2": make_video_task(
            "shot_2",
            status=VideoTaskStatus.RUNNING,
        ),
    }
    unfinished_data["clip_refs"] = {}
    unfinished_data["last_frame_refs"] = {}

    with pytest.raises(
        ValidationError,
        match="全部视频任务成功",
    ):
        ProjectState.model_validate(unfinished_data)

    missing_clip_data = dict(state_data)
    missing_clip_data["clip_refs"] = {
        "shot_1": make_stored_artifact(
            "shot_1",
            ".mp4",
            "video/mp4",
        ),
        "shot_2": make_stored_artifact(
            "shot_2",
            ".mp4",
            "video/mp4",
        ),
    }

    with pytest.raises(
        ValidationError,
        match="视频片段引用必须完整覆盖全部镜头",
    ):
        ProjectState.model_validate(missing_clip_data)


def test_assembled_requires_final_video_ref() -> None:
    state_data = make_approved_state_data()
    state_data["stage"] = ProjectStage.ASSEMBLED
    state_data["video_tasks"] = {
        shot_id: make_video_task(
            shot_id,
            status=VideoTaskStatus.SUCCEEDED,
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }
    state_data["clip_refs"] = {
        shot_id: make_stored_artifact(
            shot_id,
            ".mp4",
            "video/mp4",
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }
    state_data["last_frame_refs"] = {
        shot_id: make_stored_artifact(
            shot_id,
            ".png",
            "image/png",
        )
        for shot_id in ("shot_1", "shot_2", "shot_3")
    }

    with pytest.raises(
        ValidationError,
        match="必须包含 final_video_ref",
    ):
        ProjectState.model_validate(state_data)
