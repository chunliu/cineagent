from enum import StrEnum
from typing import Literal
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator

PROJECT_ID_PATTERN = r"^cine_[a-z0-9][a-z0-9_-]{2,63}$"

class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class SupportedLocale(StrEnum):
    ZH_CN = "zh-CN"
    EN = "en"


class LocalizedActionRequest(StrictModel):
    response_locale: SupportedLocale = SupportedLocale.ZH_CN


class ProjectStage(StrEnum):
    BRIEF_RECEIVED = "brief_received"
    PLAN_READY = "plan_ready"
    STORYBOARDS_READY = "storyboards_ready"
    STORYBOARDS_APPROVED = "storyboards_approved"
    VIDEOS_SUBMITTED = "videos_submitted"
    VIDEOS_READY = "videos_ready"
    ASSEMBLED = "assembled"
    FAILED = "failed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    PARTIAL = "partial"
    APPROVED = "approved"
    REJECTED = "rejected"

class ReviewDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class VideoTaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AssemblyTaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class VideoTaskError(StrictModel):
    code: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=1000)


class VideoTaskRecord(StrictModel):
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    task_id: str = Field(min_length=3, max_length=200)
    model: str = Field(min_length=3, max_length=200)

    status: VideoTaskStatus = VideoTaskStatus.QUEUED

    submitted_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    video_url: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
    )
    last_frame_url: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
    )
    error: VideoTaskError | None = None

    @model_validator(mode="after")
    def validate_task_lifecycle(self) -> "VideoTaskRecord":
        if self.updated_at < self.submitted_at:
            raise ValueError(
                "updated_at 不能早于 submitted_at"
            )

        if (
            self.status is VideoTaskStatus.SUCCEEDED
            and not self.video_url
        ):
            raise ValueError(
                "成功的视频任务必须包含 video_url"
            )

        if (
            self.status is VideoTaskStatus.FAILED
            and self.error is None
        ):
            raise ValueError(
                "失败的视频任务必须包含 error"
            )

        if (
            self.status is not VideoTaskStatus.FAILED
            and self.error is not None
        ):
            raise ValueError(
                "只有失败的视频任务可以包含 error"
            )

        if (
            self.status is not VideoTaskStatus.SUCCEEDED
            and (
                self.video_url is not None
                or self.last_frame_url is not None
            )
        ):
            raise ValueError(
                "只有成功的视频任务可以包含输出 URL"
            )

        return self


class StoredArtifactRef(StrictModel):
    local_path: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )
    tos_uri: str = Field(
        pattern=r"^tos://[^/]+/.+",
        max_length=3000,
    )
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(gt=0)
    content_type: str = Field(min_length=3, max_length=100)


class StoryboardArtifactRef(StrictModel):
    local_path: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )
    tos_uri: str | None = Field(
        default=None,
        pattern=r"^tos://[^/]+/.+",
        max_length=3000,
    )
    sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    size_bytes: int | None = Field(default=None, gt=0)
    content_type: str | None = Field(
        default=None,
        min_length=3,
        max_length=100,
    )

    @model_validator(mode="after")
    def validate_storage_locations(
        self,
    ) -> "StoryboardArtifactRef":
        if self.local_path is None and self.tos_uri is None:
            raise ValueError(
                "故事板至少需要 local_path 或 tos_uri"
            )

        remote_values = (
            self.tos_uri,
            self.sha256,
            self.size_bytes,
            self.content_type,
        )
        has_any_remote = any(
            value is not None for value in remote_values
        )
        has_all_remote = all(
            value is not None for value in remote_values
        )
        if has_any_remote and not has_all_remote:
            raise ValueError(
                "TOS 故事板必须包含 URI、SHA-256、"
                "大小和 content_type"
            )
        return self


class AssemblyTaskError(StrictModel):
    code: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)


class AssemblyTaskRecord(StrictModel):
    tool_id: str = Field(min_length=1, max_length=200)
    user_session_id: str = Field(min_length=1, max_length=200)
    task_id: str = Field(min_length=1, max_length=200)
    worker_path: str = Field(
        pattern=r"^worker/[a-zA-Z0-9._-]+\.py$",
        max_length=500,
    )
    status: AssemblyTaskStatus = AssemblyTaskStatus.QUEUED
    submitted_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    output_path: str | None = Field(
        default=None,
        pattern=r"^final/[a-zA-Z0-9._-]+\.mp4$",
        max_length=500,
    )
    manifest_path: str | None = Field(
        default=None,
        pattern=r"^final/[a-zA-Z0-9._-]+\.json$",
        max_length=500,
    )
    output_sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
    )
    output_size_bytes: int | None = Field(default=None, gt=0)
    error: AssemblyTaskError | None = None

    @model_validator(mode="after")
    def validate_task_lifecycle(self) -> "AssemblyTaskRecord":
        if self.updated_at < self.submitted_at:
            raise ValueError(
                "assembly_task.updated_at 不能早于 submitted_at"
            )

        output_values = (
            self.output_path,
            self.manifest_path,
            self.output_sha256,
            self.output_size_bytes,
        )
        has_all_output = all(value is not None for value in output_values)
        has_any_output = any(value is not None for value in output_values)

        if (
            self.status is AssemblyTaskStatus.SUCCEEDED
            and not has_all_output
        ):
            raise ValueError(
                "成功的拼接任务必须包含完整输出信息"
            )
        if (
            self.status is not AssemblyTaskStatus.SUCCEEDED
            and has_any_output
        ):
            raise ValueError(
                "只有成功的拼接任务可以包含输出信息"
            )
        if (
            self.status is AssemblyTaskStatus.FAILED
            and self.error is None
        ):
            raise ValueError("失败的拼接任务必须包含 error")
        if (
            self.status is not AssemblyTaskStatus.FAILED
            and self.error is not None
        ):
            raise ValueError(
                "只有失败的拼接任务可以包含 error"
            )

        return self


class VideoArchiveTaskRecord(StrictModel):
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    tool_id: str = Field(min_length=1, max_length=200)
    user_session_id: str = Field(min_length=1, max_length=200)
    task_id: str = Field(min_length=1, max_length=200)
    worker_path: str = Field(
        pattern=r"^worker/[a-zA-Z0-9._-]+\.py$",
        max_length=500,
    )
    job_path: str = Field(
        pattern=(
            r"^archive-jobs/"
            r"shot_[1-3]-[a-zA-Z0-9._-]+\.json$"
        ),
        max_length=500,
    )
    status: AssemblyTaskStatus = AssemblyTaskStatus.QUEUED
    submitted_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    error: AssemblyTaskError | None = None

    @model_validator(mode="after")
    def validate_task_lifecycle(
        self,
    ) -> "VideoArchiveTaskRecord":
        if self.updated_at < self.submitted_at:
            raise ValueError(
                "archive_task.updated_at 不能早于 submitted_at"
            )
        if (
            self.status is AssemblyTaskStatus.FAILED
            and self.error is None
        ):
            raise ValueError("失败的归档任务必须包含 error")
        if (
            self.status is not AssemblyTaskStatus.FAILED
            and self.error is not None
        ):
            raise ValueError(
                "只有失败的归档任务可以包含 error"
            )
        return self


class StoryboardReview(StrictModel):
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    decision: ReviewDecision
    reviewer_id: str = Field(min_length=1, max_length=100)
    reason: str | None = Field(
        default=None,
        min_length=3,
        max_length=1000,
    )
    reviewed_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_rejection_reason(
        self,
    ) -> "StoryboardReview":
        if (
            self.decision is ReviewDecision.REJECTED
            and not self.reason
        ):
            raise ValueError("驳回故事板时必须填写原因")

        return self

class CreativeBrief(StrictModel):
    theme: str = Field(min_length=3, max_length=400)
    style: str = Field(min_length=2, max_length=200)
    audience: str = Field(min_length=2, max_length=200)

    duration_seconds: Literal[30] = 30
    aspect_ratio: Literal["16:9"] = "16:9"
    max_characters: Literal[1] = 1
    max_locations: Literal[1] = 1

    constraints: list[str] = Field(default_factory=list, max_length=10)

class CreateProjectRequest(LocalizedActionRequest):
    action: Literal["create_project"] | None = None
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    content_locale: SupportedLocale = SupportedLocale.ZH_CN
    brief: CreativeBrief


class EvaluateDirectorPlanRequest(LocalizedActionRequest):
    action: Literal["evaluate_director_plan"]
    sample_id: str = Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{2,79}$"
    )
    content_locale: SupportedLocale = SupportedLocale.ZH_CN
    brief: CreativeBrief


class GetProjectRequest(LocalizedActionRequest):
    action: Literal["get_project"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)


class ListProjectsRequest(LocalizedActionRequest):
    action: Literal["list_projects"]
    limit: int = Field(default=50, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=2048)


class GetProjectAssetDownloadRequest(LocalizedActionRequest):
    action: Literal["get_project_asset_download"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    asset_type: Literal["storyboard", "manifest", "evaluation"]
    shot_id: str | None = Field(
        default=None,
        pattern=r"^shot_[1-3]$",
    )
    expires_seconds: int = Field(default=900, ge=60, le=3600)

    @model_validator(mode="after")
    def validate_asset_selector(
        self,
    ) -> "GetProjectAssetDownloadRequest":
        if self.asset_type == "storyboard" and self.shot_id is None:
            raise ValueError("storyboard 资源必须提供 shot_id")
        if self.asset_type != "storyboard" and self.shot_id is not None:
            raise ValueError("报告资源不能提供 shot_id")
        return self


class GenerateStoryboardsRequest(LocalizedActionRequest):
    action: Literal["generate_storyboards"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    confirm_cost: Literal[True]
    force: bool = False


class ReviewStoryboardActionRequest(LocalizedActionRequest):
    action: Literal["review_storyboard"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    decision: ReviewDecision
    reason: str | None = Field(
        default=None,
        min_length=3,
        max_length=1000,
    )

    @model_validator(mode="after")
    def validate_review_reason(
        self,
    ) -> "ReviewStoryboardActionRequest":
        if (
            self.decision is ReviewDecision.REJECTED
            and not self.reason
        ):
            raise ValueError("驳回故事板时必须填写 reason")
        return self


class RegenerateRejectedStoryboardsRequest(LocalizedActionRequest):
    action: Literal["regenerate_rejected_storyboards"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    confirm_cost: Literal[True]


class SubmitVideoTaskRequest(LocalizedActionRequest):
    action: Literal["submit_video_task"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    confirm_cost: Literal[True]


class RefreshVideoTaskRequest(LocalizedActionRequest):
    action: Literal["refresh_video_task"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")


class RetryVideoTaskRequest(LocalizedActionRequest):
    action: Literal["retry_video_task"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    confirm_cost: Literal[True]


class ArchiveVideoArtifactsRequest(LocalizedActionRequest):
    action: Literal["archive_video_artifacts"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    confirm_sandbox_cost: Literal[True]


class RefreshVideoArtifactsRequest(LocalizedActionRequest):
    action: Literal["refresh_video_artifacts"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    shot_id: str = Field(pattern=r"^shot_[1-3]$")


class SubmitAssemblyRequest(LocalizedActionRequest):
    action: Literal["submit_assembly"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    confirm_sandbox_cost: Literal[True]


class RefreshAssemblyRequest(LocalizedActionRequest):
    action: Literal["refresh_assembly"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)


class RetryAssemblyRequest(LocalizedActionRequest):
    action: Literal["retry_assembly"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    confirm_sandbox_cost: Literal[True]


class BuildReportRequest(LocalizedActionRequest):
    action: Literal["build_report"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)


class GetFinalVideoDownloadRequest(LocalizedActionRequest):
    action: Literal["get_final_video_download"]
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    expires_seconds: int = Field(default=900, ge=60, le=3600)


class CinematicPreferences(StrictModel):
    visual_style: str | None = Field(
        default=None,
        min_length=2,
        max_length=200,
    )
    pacing: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    color_palette: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    aspect_ratio: str | None = Field(
        default=None,
        min_length=2,
        max_length=20,
    )
    camera_movement: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    content_avoidances: list[str] = Field(
        default_factory=list,
        max_length=10,
    )

    @model_validator(mode="after")
    def require_at_least_one_preference(
        self,
    ) -> "CinematicPreferences":
        scalar_values = (
            self.visual_style,
            self.pacing,
            self.color_palette,
            self.aspect_ratio,
            self.camera_movement,
        )

        if not any(scalar_values) and not self.content_avoidances:
            raise ValueError("至少需要提供一项影视审美偏好")

        return self


class SavePreferencesRequest(LocalizedActionRequest):
    action: Literal["save_preferences"]
    content_locale: SupportedLocale | None = None
    preferences: CinematicPreferences


class SavePreferencesResponse(StrictModel):
    action: Literal["save_preferences"] = "save_preferences"
    status: Literal["submitted"] = "submitted"
    session_id: str = Field(min_length=1, max_length=128)


class PreferenceMemorySnapshot(StrictModel):
    preferences: CinematicPreferences | None = None


class GetPreferencesRequest(LocalizedActionRequest):
    action: Literal["get_preferences"]
    content_locale: SupportedLocale | None = None


class GetPreferencesResponse(StrictModel):
    action: Literal["get_preferences"] = "get_preferences"
    status: Literal["found", "empty"]
    preferences: CinematicPreferences | None = None
    session_id: str = Field(min_length=1, max_length=128)


class Shot(StrictModel):
    shot_id: str = Field(pattern=r"^shot_[1-3]$")
    duration_seconds: int = Field(ge=5, le=15)

    location_id: str = Field(min_length=1, max_length=100)
    scene_description: str = Field(min_length=5, max_length=2000)

    character_id: str = Field(min_length=1, max_length=100)
    character_description: str = Field(min_length=5, max_length=2000)

    action: str = Field(min_length=3, max_length=2000)
    shot_size: str = Field(min_length=1, max_length=300)
    camera_angle: str = Field(min_length=1, max_length=300)
    camera_movement: str = Field(min_length=1, max_length=600)
    lighting: str = Field(min_length=2, max_length=2000)
    continuity_notes: str = Field(min_length=2, max_length=2000)

    storyboard_prompt: str = Field(min_length=10, max_length=4000)
    video_prompt: str = Field(min_length=10, max_length=4000)


class DirectorPlan(StrictModel):
    synopsis: str = Field(min_length=30, max_length=2000)
    shots: list[Shot] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def validate_three_shot_plan(self) -> "DirectorPlan":
        expected_ids = ["shot_1", "shot_2", "shot_3"]
        actual_ids = [shot.shot_id for shot in self.shots]

        if actual_ids != expected_ids:
            raise ValueError(
                f"shot_id 必须依次为 {expected_ids}"
            )

        total_duration = sum(
            shot.duration_seconds for shot in self.shots
        )
        if total_duration != 30:
            raise ValueError(
                f"三个镜头总时长必须为 30 秒，当前为 {total_duration} 秒"
            )

        if len({shot.location_id for shot in self.shots}) != 1:
            raise ValueError("三个镜头必须使用同一个 location_id")

        if len({shot.character_id for shot in self.shots}) != 1:
            raise ValueError("三个镜头必须使用同一个 character_id")

        return self


class EvaluateDirectorPlanResponse(StrictModel):
    action: Literal[
        "evaluate_director_plan"
    ] = "evaluate_director_plan"
    sample_id: str = Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{2,79}$"
    )
    content_locale: SupportedLocale
    plan: DirectorPlan


class ProjectState(StrictModel):
    project_id: str = Field(pattern=PROJECT_ID_PATTERN)
    state_version: int = Field(default=0, ge=0)
    content_locale: SupportedLocale = SupportedLocale.ZH_CN
    owner_user_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
    )
    stage: ProjectStage = ProjectStage.BRIEF_RECEIVED
    brief: CreativeBrief
    plan: DirectorPlan | None = None

    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    approved_shot_ids: list[str] = Field(default_factory=list)
    storyboard_reviews: dict[
        str,
        StoryboardReview,
    ] = Field(default_factory=dict)

    storyboard_refs: dict[
        str,
        StoryboardArtifactRef,
    ] = Field(default_factory=dict)
    video_tasks: dict[
        str,
        VideoTaskRecord,
    ] = Field(default_factory=dict)
    archive_tasks: dict[
        str,
        VideoArchiveTaskRecord,
    ] = Field(default_factory=dict)
    clip_refs: dict[
        str,
        StoredArtifactRef,
    ] = Field(default_factory=dict)
    last_frame_refs: dict[
        str,
        StoredArtifactRef,
    ] = Field(default_factory=dict)

    assembly_task: AssemblyTaskRecord | None = None
    final_video_ref: str | None = None
    last_error: str | None = None

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_fields(
        cls,
        data: object,
    ) -> object:
        if not isinstance(data, dict):
            return data

        migrated = dict(data)

        if "video_task_ids" in migrated:
            legacy_task_ids = migrated["video_task_ids"]
            if legacy_task_ids:
                raise ValueError(
                    "无法自动迁移非空 video_task_ids，"
                    "请先执行显式数据迁移"
                )
            migrated.pop("video_task_ids")
            migrated.setdefault("video_tasks", {})

        storyboard_refs = migrated.get("storyboard_refs")
        if isinstance(storyboard_refs, dict):
            migrated["storyboard_refs"] = {
                shot_id: (
                    {"local_path": value}
                    if isinstance(value, str)
                    else value
                )
                for shot_id, value in storyboard_refs.items()
            }

        return migrated

    @model_validator(mode="after")
    def validate_stage_requirements(self) -> "ProjectState":
        plan_required_stages = {
            ProjectStage.PLAN_READY,
            ProjectStage.STORYBOARDS_READY,
            ProjectStage.STORYBOARDS_APPROVED,
            ProjectStage.VIDEOS_SUBMITTED,
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        storyboard_required_stages = {
            ProjectStage.STORYBOARDS_READY,
            ProjectStage.STORYBOARDS_APPROVED,
            ProjectStage.VIDEOS_SUBMITTED,
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        approval_required_stages = {
            ProjectStage.STORYBOARDS_APPROVED,
            ProjectStage.VIDEOS_SUBMITTED,
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        video_tasks_required_stages = {
            ProjectStage.VIDEOS_SUBMITTED,
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        video_outputs_required_stages = {
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        video_task_allowed_stages = {
            ProjectStage.STORYBOARDS_APPROVED,
            ProjectStage.VIDEOS_SUBMITTED,
            ProjectStage.VIDEOS_READY,
            ProjectStage.ASSEMBLED,
        }

        if self.stage in plan_required_stages and self.plan is None:
            raise ValueError(
                f"项目阶段 {self.stage.value} 必须包含导演方案"
            )

        if self.plan is None:
            if self.storyboard_reviews:
                raise ValueError(
                    "没有导演方案时不能包含故事板审核记录"
                )

            if self.approved_shot_ids:
                raise ValueError(
                    "没有导演方案时不能包含已批准镜头"
                )

            if self.approval_status is not ApprovalStatus.PENDING:
                raise ValueError(
                    "没有导演方案时审批状态必须为 pending"
                )

            if self.video_tasks:
                raise ValueError(
                    "没有导演方案时不能包含视频任务"
                )

            if self.archive_tasks:
                raise ValueError(
                    "没有导演方案时不能包含视频归档任务"
                )

            if self.clip_refs:
                raise ValueError(
                    "没有导演方案时不能包含视频片段"
                )

            if self.last_frame_refs:
                raise ValueError(
                    "没有导演方案时不能包含视频尾帧"
                )

            if self.final_video_ref is not None:
                raise ValueError(
                    "没有导演方案时不能包含最终视频"
                )

            if self.assembly_task is not None:
                raise ValueError(
                    "没有导演方案时不能包含拼接任务"
                )

            return self

        expected_shot_ids = {
            shot.shot_id for shot in self.plan.shots
        }

        unknown_storyboard_ids = (
            set(self.storyboard_refs) - expected_shot_ids
        )
        if unknown_storyboard_ids:
            raise ValueError(
                "storyboard_refs 包含未知镜头："
                f"{sorted(unknown_storyboard_ids)}"
            )

        if self.stage in storyboard_required_stages:
            actual_storyboard_ids = set(
                self.storyboard_refs
            )

            if actual_storyboard_ids != expected_shot_ids:
                missing = sorted(
                    expected_shot_ids
                    - actual_storyboard_ids
                )
                extra = sorted(
                    actual_storyboard_ids
                    - expected_shot_ids
                )
                raise ValueError(
                    "故事板引用必须完整覆盖全部镜头；"
                    f"missing={missing}, extra={extra}"
                )

        review_ids = set(self.storyboard_reviews)
        unknown_review_ids = (
            review_ids - expected_shot_ids
        )
        if unknown_review_ids:
            raise ValueError(
                "storyboard_reviews 包含未知镜头："
                f"{sorted(unknown_review_ids)}"
            )

        for shot_id, review in self.storyboard_reviews.items():
            if review.shot_id != shot_id:
                raise ValueError(
                    "故事板审核记录的 key 与 shot_id "
                    f"不一致：key={shot_id}, "
                    f"review.shot_id={review.shot_id}"
                )

        approved_from_reviews = sorted(
            shot_id
            for shot_id, review
            in self.storyboard_reviews.items()
            if review.decision is ReviewDecision.APPROVED
        )

        if sorted(self.approved_shot_ids) != approved_from_reviews:
            raise ValueError(
                "approved_shot_ids 与故事板审核记录不一致"
            )

        if not self.storyboard_reviews:
            expected_approval_status = ApprovalStatus.PENDING
        elif (
            set(approved_from_reviews)
            == expected_shot_ids
        ):
            expected_approval_status = ApprovalStatus.APPROVED
        elif (
            review_ids == expected_shot_ids
            and all(
                review.decision
                is ReviewDecision.REJECTED
                for review in self.storyboard_reviews.values()
            )
        ):
            expected_approval_status = ApprovalStatus.REJECTED
        else:
            expected_approval_status = ApprovalStatus.PARTIAL

        if self.approval_status is not expected_approval_status:
            raise ValueError(
                "approval_status 与逐镜头审核记录不一致；"
                f"expected={expected_approval_status.value}, "
                f"actual={self.approval_status.value}"
            )

        if (
            self.stage in approval_required_stages
            and self.approval_status
            is not ApprovalStatus.APPROVED
        ):
            raise ValueError(
                f"项目阶段 {self.stage.value} "
                "要求所有故事板均已批准"
            )

        if (
            self.approval_status is ApprovalStatus.APPROVED
            and self.stage is ProjectStage.STORYBOARDS_READY
        ):
            raise ValueError(
                "全部故事板批准后，项目阶段必须推进到 "
                "storyboards_approved"
            )

        video_task_shot_ids = set(self.video_tasks)
        unknown_video_task_ids = (
            video_task_shot_ids - expected_shot_ids
        )
        if unknown_video_task_ids:
            raise ValueError(
                "video_tasks 包含未知镜头："
                f"{sorted(unknown_video_task_ids)}"
            )

        for shot_id, task in self.video_tasks.items():
            if task.shot_id != shot_id:
                raise ValueError(
                    "视频任务记录的 key 与 shot_id "
                    f"不一致：key={shot_id}, "
                    f"task.shot_id={task.shot_id}"
                )

        archive_task_shot_ids = set(self.archive_tasks)
        unknown_archive_task_ids = (
            archive_task_shot_ids - expected_shot_ids
        )
        if unknown_archive_task_ids:
            raise ValueError(
                "archive_tasks 包含未知镜头："
                f"{sorted(unknown_archive_task_ids)}"
            )
        for shot_id, task in self.archive_tasks.items():
            if task.shot_id != shot_id:
                raise ValueError(
                    "视频归档任务记录的 key 与 shot_id "
                    f"不一致：key={shot_id}, "
                    f"task.shot_id={task.shot_id}"
                )
            video_task = self.video_tasks.get(shot_id)
            if (
                video_task is None
                or video_task.status
                is not VideoTaskStatus.SUCCEEDED
            ):
                raise ValueError(
                    "只有成功的视频任务才能创建归档任务："
                    f"shot_id={shot_id}"
                )

        if (
            self.video_tasks
            and self.approval_status
            is not ApprovalStatus.APPROVED
        ):
            raise ValueError(
                "提交视频任务前必须批准全部故事板"
            )

        if (
            self.video_tasks
            and self.stage not in video_task_allowed_stages
        ):
            raise ValueError(
                f"项目阶段 {self.stage.value} "
                "不能包含视频任务"
            )

        if self.stage in video_tasks_required_stages:
            if video_task_shot_ids != expected_shot_ids:
                missing = sorted(
                    expected_shot_ids
                    - video_task_shot_ids
                )
                extra = sorted(
                    video_task_shot_ids
                    - expected_shot_ids
                )
                raise ValueError(
                    "视频任务必须完整覆盖全部镜头；"
                    f"missing={missing}, extra={extra}"
                )

        if (
            self.stage is ProjectStage.STORYBOARDS_APPROVED
            and video_task_shot_ids == expected_shot_ids
        ):
            raise ValueError(
                "全部视频任务提交后，项目阶段必须推进到 "
                "videos_submitted"
            )

        clip_shot_ids = set(self.clip_refs)
        unknown_clip_ids = clip_shot_ids - expected_shot_ids
        if unknown_clip_ids:
            raise ValueError(
                "clip_refs 包含未知镜头："
                f"{sorted(unknown_clip_ids)}"
            )

        for shot_id in clip_shot_ids:
            task = self.video_tasks.get(shot_id)
            if (
                task is None
                or task.status
                is not VideoTaskStatus.SUCCEEDED
            ):
                raise ValueError(
                    "只有成功的视频任务才能包含片段引用："
                    f"shot_id={shot_id}"
                )

        last_frame_shot_ids = set(self.last_frame_refs)
        unknown_last_frame_ids = (
            last_frame_shot_ids - expected_shot_ids
        )
        if unknown_last_frame_ids:
            raise ValueError(
                "last_frame_refs 包含未知镜头："
                f"{sorted(unknown_last_frame_ids)}"
            )

        for shot_id in last_frame_shot_ids:
            task = self.video_tasks.get(shot_id)
            if (
                task is None
                or task.status
                is not VideoTaskStatus.SUCCEEDED
            ):
                raise ValueError(
                    "只有成功的视频任务才能包含尾帧引用："
                    f"shot_id={shot_id}"
                )

        if self.stage in video_outputs_required_stages:
            unfinished_shot_ids = sorted(
                shot_id
                for shot_id, task in self.video_tasks.items()
                if task.status
                is not VideoTaskStatus.SUCCEEDED
            )
            if unfinished_shot_ids:
                raise ValueError(
                    "videos_ready 及后续阶段要求"
                    "全部视频任务成功；"
                    f"unfinished={unfinished_shot_ids}"
                )

            if clip_shot_ids != expected_shot_ids:
                missing = sorted(
                    expected_shot_ids - clip_shot_ids
                )
                extra = sorted(
                    clip_shot_ids - expected_shot_ids
                )
                raise ValueError(
                    "视频片段引用必须完整覆盖全部镜头；"
                    f"missing={missing}, extra={extra}"
                )

            if last_frame_shot_ids != expected_shot_ids:
                missing = sorted(
                    expected_shot_ids
                    - last_frame_shot_ids
                )
                extra = sorted(
                    last_frame_shot_ids
                    - expected_shot_ids
                )
                raise ValueError(
                    "视频尾帧引用必须完整覆盖全部镜头；"
                    f"missing={missing}, extra={extra}"
                )

        all_video_tasks_succeeded = (
            video_task_shot_ids == expected_shot_ids
            and all(
                task.status
                is VideoTaskStatus.SUCCEEDED
                for task in self.video_tasks.values()
            )
        )
        if (
            self.stage is ProjectStage.VIDEOS_SUBMITTED
            and all_video_tasks_succeeded
            and clip_shot_ids == expected_shot_ids
            and last_frame_shot_ids == expected_shot_ids
        ):
            raise ValueError(
                "全部视频片段就绪后，项目阶段必须推进到 "
                "videos_ready"
            )

        if (
            self.stage is ProjectStage.ASSEMBLED
            and self.final_video_ref is None
        ):
            raise ValueError(
                "assembled 阶段必须包含 final_video_ref"
            )

        if (
            self.stage is not ProjectStage.ASSEMBLED
            and self.final_video_ref is not None
        ):
            raise ValueError(
                "只有 assembled 阶段可以包含 "
                "final_video_ref"
            )

        if (
            self.assembly_task is not None
            and self.stage not in {
                ProjectStage.VIDEOS_READY,
                ProjectStage.ASSEMBLED,
            }
        ):
            raise ValueError(
                "只有 videos_ready 或 assembled 阶段"
                "可以包含拼接任务"
            )

        if self.stage is ProjectStage.ASSEMBLED:
            if self.assembly_task is None:
                raise ValueError(
                    "assembled 阶段必须包含 assembly_task"
                )
            if (
                self.assembly_task.status
                is not AssemblyTaskStatus.SUCCEEDED
            ):
                raise ValueError(
                    "assembled 阶段要求拼接任务成功"
                )

        if (
            self.stage is ProjectStage.VIDEOS_READY
            and self.assembly_task is not None
            and self.assembly_task.status
            is AssemblyTaskStatus.SUCCEEDED
        ):
            raise ValueError(
                "拼接任务成功后必须推进到 assembled 阶段"
            )

        return self
