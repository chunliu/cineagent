from __future__ import annotations

from typing import Literal

from pydantic import Field

from domain_models import (
    ApprovalStatus,
    AssemblyTaskStatus,
    CreativeBrief,
    DirectorPlan,
    ProjectStage,
    ProjectState,
    StrictModel,
    SupportedLocale,
    VideoTaskStatus,
)
from project_store import load_project_state
from project_store import list_project_states_for_user


class RuntimeActionError(RuntimeError):
    """Runtime Action 请求无法安全执行。"""


class ProjectAccessError(RuntimeActionError):
    """调用用户不是项目所有者。"""


class ProjectConflictError(RuntimeActionError):
    """项目 ID 已经存在。"""


class SafeVideoTaskSummary(StrictModel):
    task_id: str
    model: str
    status: VideoTaskStatus
    video_url_available: bool
    last_frame_url_available: bool
    error_code: str | None = None


class SafeStoryboardSummary(StrictModel):
    sha256: str | None
    size_bytes: int | None
    content_type: str | None


class SafeAssemblySummary(StrictModel):
    task_id: str
    status: AssemblyTaskStatus
    output_available: bool
    error_code: str | None = None


class SafeArchiveTaskSummary(StrictModel):
    task_id: str
    status: AssemblyTaskStatus
    error_code: str | None = None


class SafeProjectSummary(StrictModel):
    project_id: str
    content_locale: SupportedLocale
    stage: ProjectStage
    approval_status: ApprovalStatus
    brief: CreativeBrief
    plan: DirectorPlan | None
    shot_count: int = Field(ge=0, le=3)
    storyboards: dict[str, SafeStoryboardSummary]
    approved_shot_ids: list[str]
    review_decisions: dict[str, str]
    video_tasks: dict[str, SafeVideoTaskSummary]
    archive_tasks: dict[str, SafeArchiveTaskSummary]
    archived_clip_shot_ids: list[str]
    archived_last_frame_shot_ids: list[str]
    assembly: SafeAssemblySummary | None
    last_error_available: bool


RuntimeProjectAction = Literal[
    "create_project",
    "get_project",
    "generate_storyboards",
    "review_storyboard",
    "regenerate_rejected_storyboards",
    "submit_video_task",
    "refresh_video_task",
    "retry_video_task",
    "archive_video_artifacts",
    "refresh_video_artifacts",
    "submit_assembly",
    "refresh_assembly",
    "retry_assembly",
    "build_report",
]


class RuntimeActionResponse(StrictModel):
    ok: Literal[True] = True
    action: RuntimeProjectAction
    project_id: str
    stage: ProjectStage
    approval_status: ApprovalStatus
    allowed_actions: list[str]
    project: SafeProjectSummary


class ProjectListItem(StrictModel):
    project_id: str
    content_locale: SupportedLocale
    theme: str
    stage: ProjectStage
    approval_status: ApprovalStatus
    shot_count: int = Field(ge=0, le=3)
    state_version: int = Field(ge=0)
    allowed_actions: list[str]


class ListProjectsResponse(StrictModel):
    ok: Literal[True] = True
    action: Literal["list_projects"] = "list_projects"
    projects: list[ProjectListItem]
    next_cursor: str | None = None


def ensure_project_access(
    state: ProjectState,
    user_id: str,
) -> None:
    if state.owner_user_id is None:
        raise ProjectAccessError(
            "项目缺少 owner_user_id，不能通过 Runtime Action "
            "访问；请先执行显式所有权迁移"
        )
    if state.owner_user_id != user_id:
        raise ProjectAccessError("当前用户无权访问该项目")


def allowed_project_actions(
    state: ProjectState,
) -> list[str]:
    actions = ["get_project"]
    if state.storyboard_refs or state.stage is ProjectStage.ASSEMBLED:
        actions.append("get_project_asset_download")

    if state.stage is ProjectStage.PLAN_READY:
        actions.append("generate_storyboards")
        return actions

    if state.stage is ProjectStage.STORYBOARDS_READY:
        actions.append("generate_storyboards")
        actions.append("review_storyboard")
        if any(
            review.decision.value == "rejected"
            for review in state.storyboard_reviews.values()
        ):
            actions.append("regenerate_rejected_storyboards")
        return actions

    if state.stage in {
        ProjectStage.STORYBOARDS_APPROVED,
        ProjectStage.VIDEOS_SUBMITTED,
    }:
        tasks = state.video_tasks
        if any(
            task.status
            in {
                VideoTaskStatus.QUEUED,
                VideoTaskStatus.RUNNING,
            }
            for task in tasks.values()
        ):
            actions.append("refresh_video_task")

        if any(
            task.status is VideoTaskStatus.FAILED
            for task in tasks.values()
        ):
            actions.append("retry_video_task")

        missing_archive_shot_ids = [
            shot_id
            for shot_id, task in tasks.items()
            if task.status is VideoTaskStatus.SUCCEEDED
            and (
                shot_id not in state.clip_refs
                or shot_id not in state.last_frame_refs
            )
        ]
        if any(
            (
                state.archive_tasks.get(shot_id) is None
                or state.archive_tasks[shot_id].status
                is AssemblyTaskStatus.FAILED
            )
            for shot_id in missing_archive_shot_ids
        ):
            actions.append("archive_video_artifacts")
        if any(
            state.archive_tasks.get(shot_id) is not None
            and state.archive_tasks[shot_id].status
            in {
                AssemblyTaskStatus.QUEUED,
                AssemblyTaskStatus.RUNNING,
                AssemblyTaskStatus.UNKNOWN,
            }
            for shot_id in missing_archive_shot_ids
        ):
            actions.append("refresh_video_artifacts")

        if state.plan is not None:
            missing_positions = [
                index
                for index, shot in enumerate(state.plan.shots)
                if shot.shot_id not in tasks
            ]
            if missing_positions:
                next_position = missing_positions[0]
                previous_shots_ready = all(
                    (
                        previous.shot_id in tasks
                        and tasks[previous.shot_id].status
                        is VideoTaskStatus.SUCCEEDED
                        and previous.shot_id in state.clip_refs
                        and previous.shot_id
                        in state.last_frame_refs
                    )
                    for previous in state.plan.shots[
                        :next_position
                    ]
                )
                if previous_shots_ready:
                    actions.append("submit_video_task")
        return actions

    if state.stage is ProjectStage.VIDEOS_READY:
        if state.assembly_task is None:
            actions.append("submit_assembly")
        elif (
            state.assembly_task.status
            is AssemblyTaskStatus.FAILED
        ):
            actions.append("retry_assembly")
        elif state.assembly_task.status in {
            AssemblyTaskStatus.QUEUED,
            AssemblyTaskStatus.RUNNING,
            AssemblyTaskStatus.UNKNOWN,
        }:
            actions.append("refresh_assembly")
        return actions

    if state.stage is ProjectStage.ASSEMBLED:
        actions.append("build_report")
        actions.append("get_final_video_download")

    return actions


def safe_project_summary(
    state: ProjectState,
) -> SafeProjectSummary:
    return SafeProjectSummary(
        project_id=state.project_id,
        content_locale=state.content_locale,
        stage=state.stage,
        approval_status=state.approval_status,
        brief=state.brief,
        plan=state.plan,
        shot_count=(
            len(state.plan.shots)
            if state.plan is not None
            else 0
        ),
        storyboards={
            shot_id: SafeStoryboardSummary(
                sha256=artifact.sha256,
                size_bytes=artifact.size_bytes,
                content_type=artifact.content_type,
            )
            for shot_id, artifact in sorted(
                state.storyboard_refs.items()
            )
        },
        approved_shot_ids=list(state.approved_shot_ids),
        review_decisions={
            shot_id: review.decision.value
            for shot_id, review in sorted(
                state.storyboard_reviews.items()
            )
        },
        video_tasks={
            shot_id: SafeVideoTaskSummary(
                task_id=task.task_id,
                model=task.model,
                status=task.status,
                video_url_available=bool(task.video_url),
                last_frame_url_available=bool(
                    task.last_frame_url
                ),
                error_code=(
                    task.error.code if task.error else None
                ),
            )
            for shot_id, task in sorted(
                state.video_tasks.items()
            )
        },
        archive_tasks={
            shot_id: SafeArchiveTaskSummary(
                task_id=task.task_id,
                status=task.status,
                error_code=(
                    task.error.code if task.error else None
                ),
            )
            for shot_id, task in sorted(
                state.archive_tasks.items()
            )
        },
        archived_clip_shot_ids=sorted(state.clip_refs),
        archived_last_frame_shot_ids=sorted(
            state.last_frame_refs
        ),
        assembly=(
            SafeAssemblySummary(
                task_id=state.assembly_task.task_id,
                status=state.assembly_task.status,
                output_available=bool(
                    state.assembly_task.output_path
                ),
                error_code=(
                    state.assembly_task.error.code
                    if state.assembly_task.error
                    else None
                ),
            )
            if state.assembly_task is not None
            else None
        ),
        last_error_available=state.last_error is not None,
    )


def build_action_response(
    action: RuntimeProjectAction,
    state: ProjectState,
) -> RuntimeActionResponse:
    return RuntimeActionResponse(
        action=action,
        project_id=state.project_id,
        stage=state.stage,
        approval_status=state.approval_status,
        allowed_actions=allowed_project_actions(state),
        project=safe_project_summary(state),
    )


def get_owned_project(
    project_id: str,
    *,
    user_id: str,
) -> ProjectState:
    state = load_project_state(project_id)
    ensure_project_access(state, user_id)
    return state


def list_owned_projects(
    *,
    user_id: str,
    limit: int,
    cursor: str | None,
) -> ListProjectsResponse:
    states, next_cursor = list_project_states_for_user(
        user_id,
        limit=limit,
        cursor=cursor,
    )
    return ListProjectsResponse(
        projects=[
            ProjectListItem(
                project_id=state.project_id,
                content_locale=state.content_locale,
                theme=state.brief.theme,
                stage=state.stage,
                approval_status=state.approval_status,
                shot_count=(
                    len(state.plan.shots)
                    if state.plan is not None
                    else 0
                ),
                state_version=state.state_version,
                allowed_actions=allowed_project_actions(state),
            )
            for state in states
        ],
        next_cursor=next_cursor,
    )
