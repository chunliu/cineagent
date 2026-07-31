# Copyright (c) 2025 Beijing Volcano Engine Technology Co., Ltd. and/or its affiliates.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

'''
**AgentKit Wrapper for User-Defined Agent**

This file wraps your Agent definition (director_agent.py) to make it deployable with AgentKit.

Your Agent is imported from: director_agent
Agent variable: agent
'''
import logging
from typing import Any

# Import user's Agent definition
from director_agent import agent, build_director_agent
from preference_agent import (
    build_preference_agent,
    preference_agent,
)
from preference_reader_agent import (
    build_preference_reader_agent,
    preference_reader_agent,
)

from veadk import Runner
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from domain_models import (
    ArchiveVideoArtifactsRequest,
    BuildReportRequest,
    CreateProjectRequest,
    DirectorPlan,
    EvaluateDirectorPlanRequest,
    EvaluateDirectorPlanResponse,
    GenerateStoryboardsRequest,
    GetPreferencesRequest,
    GetPreferencesResponse,
    GetFinalVideoDownloadRequest,
    GetProjectAssetDownloadRequest,
    GetProjectRequest,
    ProjectStage,
    ProjectState,
    PreferenceMemorySnapshot,
    RefreshAssemblyRequest,
    RefreshVideoArtifactsRequest,
    RefreshVideoTaskRequest,
    ListProjectsRequest,
    RegenerateRejectedStoryboardsRequest,
    ReviewStoryboardActionRequest,
    RetryAssemblyRequest,
    RetryVideoTaskRequest,
    SavePreferencesRequest,
    SavePreferencesResponse,
    SubmitAssemblyRequest,
    SubmitVideoTaskRequest,
    SupportedLocale,
)
from project_store import (
    ProjectStoreError,
    load_project_state,
    save_project_state,
    uses_tos_state_backend,
)
from observability import log_event, observed_operation
from runtime_actions import (
    ProjectAccessError,
    ProjectConflictError,
    build_action_response,
    get_owned_project,
    list_owned_projects,
)
from assembly_workflow import (
    AssemblyWorkflowError,
    refresh_assembly,
    retry_failed_assembly,
    submit_assembly,
)
from delivery import (
    DeliveryError,
    build_and_publish_reports,
    create_final_video_download,
    create_project_asset_download,
)
from project_manifest import ProjectManifestError
from project_evaluation import ProjectEvaluationError
from storyboard_regeneration import (
    RejectedStoryboardRegenerationError,
    regenerate_rejected_storyboards,
)
from storyboard_review import (
    StoryboardReviewError,
    review_storyboard,
)
from storyboard_workflow import (
    StoryboardWorkflowError,
    generate_project_storyboards,
)
from storyboard_assets import (
    StoryboardAssetError,
    verify_storyboard_artifact,
)
from video_archive_workflow import (
    VideoArchiveWorkflowError,
    refresh_video_archive,
    submit_video_archive,
)
from video_workflow import (
    VideoWorkflowError,
    refresh_project_video_task,
    retry_failed_project_video_task,
    submit_project_video_task,
)
from runtime_i18n import coerce_locale, error_detail

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


# Use user's Agent
runner = Runner(agent=agent, app_name="cineagentv2")
preference_runner = Runner(
    agent=preference_agent,
    app_name="cineagentv2",
)
preference_reader_runner = Runner(
    agent=preference_reader_agent,
    app_name="cineagentv2",
)
_english_runner: Runner | None = None
_english_preference_runner: Runner | None = None
_english_preference_reader_runner: Runner | None = None


def get_director_runner(locale: SupportedLocale) -> Runner:
    global _english_runner
    if locale is SupportedLocale.ZH_CN:
        return runner
    if _english_runner is None:
        _english_runner = Runner(
            agent=build_director_agent(locale),
            app_name="cineagentv2",
        )
    return _english_runner


def get_preference_runner(locale: SupportedLocale) -> Runner:
    global _english_preference_runner
    if locale is SupportedLocale.ZH_CN:
        return preference_runner
    if _english_preference_runner is None:
        _english_preference_runner = Runner(
            agent=build_preference_agent(locale),
            app_name="cineagentv2",
        )
    return _english_preference_runner


def get_preference_reader_runner(locale: SupportedLocale) -> Runner:
    global _english_preference_reader_runner
    if locale is SupportedLocale.ZH_CN:
        return preference_reader_runner
    if _english_preference_reader_runner is None:
        _english_preference_reader_runner = Runner(
            agent=build_preference_reader_agent(locale),
            app_name="cineagentv2",
        )
    return _english_preference_reader_runner


async def get_preferences(
    request: GetPreferencesRequest,
    *,
    user_id: str,
    session_id: str,
) -> GetPreferencesResponse:
    locale = request.content_locale or request.response_locale
    selected_runner = get_preference_reader_runner(locale)
    if getattr(selected_runner, "long_term_memory", None) is None:
        raise RuntimeError("Long-term memory is not configured")

    prompt = (
        "Recover my explicitly saved cross-project cinematic preferences."
        if locale is SupportedLocale.EN
        else "恢复我明确保存的跨项目影视审美偏好。"
    )
    with observed_operation(
        "cineagentv2.preference.load",
        user_id=user_id,
        session_id=session_id,
    ):
        response = await selected_runner.run(
            messages=prompt,
            user_id=user_id,
            session_id=session_id,
        )
        snapshot = PreferenceMemorySnapshot.model_validate_json(response)

    log_event(
        logger,
        "preference.load.completed",
        user_id=user_id,
        session_id=session_id,
        found=snapshot.preferences is not None,
    )
    return GetPreferencesResponse(
        status=("found" if snapshot.preferences is not None else "empty"),
        preferences=snapshot.preferences,
        session_id=session_id,
    )


async def save_preferences(
    request: SavePreferencesRequest,
    *,
    user_id: str,
    session_id: str,
) -> SavePreferencesResponse:
    locale = request.content_locale or request.response_locale
    selected_runner = get_preference_runner(locale)
    if getattr(selected_runner, "long_term_memory", None) is None:
        raise RuntimeError("Long-term memory is not configured")

    prompt_prefix = (
        (
            "The user explicitly asked to save the following "
            "cross-project cinematic preferences. Only acknowledge "
            "them; do not add or infer anything:\n"
        )
        if locale is SupportedLocale.EN
        else (
            "用户明确要求保存以下跨项目影视审美偏好。"
            "只确认收到这些偏好，不要补充或推断：\n"
        )
    )
    preference_prompt = prompt_prefix + (
        request.preferences.model_dump_json(
            indent=2,
            exclude_none=True,
        )
    )

    with observed_operation(
        "cineagentv2.preference.save",
        user_id=user_id,
        session_id=session_id,
    ):
        await selected_runner.run(
            messages=preference_prompt,
            user_id=user_id,
            session_id=session_id,
        )

        await selected_runner.save_session_to_long_term_memory(
            session_id=session_id,
            user_id=user_id,
            app_name="cineagentv2",
        )

    log_event(
        logger,
        "preference.save.submitted",
        user_id=user_id,
        session_id=session_id,
    )

    return SavePreferencesResponse(
        session_id=session_id,
    )


async def create_project(
    request: CreateProjectRequest,
    *,
    user_id: str,
    session_id: str,
) -> ProjectState:
    try:
        load_project_state(request.project_id)
    except FileNotFoundError:
        pass
    else:
        raise ProjectConflictError(
            f"project_id 已存在：{request.project_id}"
        )

    selected_runner = get_director_runner(
        request.content_locale
    )
    prompt = build_director_prompt(request)

    log_event(
        logger,
        "director.plan.started",
        project_id=request.project_id,
        user_id=user_id,
        session_id=session_id,
        content_locale=request.content_locale.value,
        prompt_chars=len(prompt),
    )

    with observed_operation(
        "cineagentv2.director.plan",
        project_id=request.project_id,
        user_id=user_id,
        session_id=session_id,
        content_locale=request.content_locale.value,
    ):
        plan = await _generate_director_plan(
            selected_runner=selected_runner,
            prompt=prompt,
            user_id=user_id,
            session_id=session_id,
        )

        state = ProjectState(
            project_id=request.project_id,
            owner_user_id=user_id,
            content_locale=request.content_locale,
            stage=ProjectStage.PLAN_READY,
            brief=request.brief,
            plan=plan,
        )
        save_project_state(state)

        # 保持完成日志位于自定义 Span 内，确保 Trace 关联。
        log_event(
            logger,
            "director.plan.completed",
            project_id=state.project_id,
            user_id=user_id,
            session_id=session_id,
            stage=state.stage.value,
            content_locale=state.content_locale.value,
            shots=len(plan.shots),
        )

    return state


def build_director_prompt(
    request: CreateProjectRequest | EvaluateDirectorPlanRequest,
) -> str:
    prefix = (
        (
            "Create a director plan from this validated "
            "CreativeBrief. Write all creative fields in English:\n"
        )
        if request.content_locale is SupportedLocale.EN
        else "请根据以下经过校验的 CreativeBrief 制定导演方案：\n"
    )
    return prefix + request.brief.model_dump_json(indent=2)


async def _generate_director_plan(
    *,
    selected_runner,
    prompt: str,
    user_id: str,
    session_id: str,
) -> DirectorPlan:
    """Generate a plan with one bounded structured-output repair attempt."""

    current_prompt = prompt
    last_error: ValidationError | None = None
    for attempt in range(2):
        try:
            response = await selected_runner.run(
                messages=current_prompt,
                user_id=user_id,
                session_id=session_id,
            )
            return DirectorPlan.model_validate_json(response)
        except ValidationError as exc:
            last_error = exc
            if attempt == 1:
                raise
            missing_locations = [
                ".".join(str(item) for item in error["loc"])
                for error in exc.errors(
                    include_url=False,
                    include_input=False,
                )
            ]
            current_prompt = (
                prompt
                + "\n\nYour previous structured response failed schema "
                "validation. Regenerate the complete director plan from "
                "scratch. Every one of the three shots must include every "
                "required field, including scene_description, "
                "character_description, action, camera fields, lighting, "
                "continuity_notes, storyboard_prompt, and video_prompt. "
                "Validation locations: "
                + ", ".join(missing_locations[:8])
            )

    assert last_error is not None
    raise last_error


async def evaluate_director_plan(
    request: EvaluateDirectorPlanRequest,
    *,
    user_id: str,
    session_id: str,
) -> EvaluateDirectorPlanResponse:
    selected_runner = get_director_runner(
        request.content_locale
    )
    prompt = build_director_prompt(request)

    log_event(
        logger,
        "director.eval.started",
        sample_id=request.sample_id,
        user_id=user_id,
        session_id=session_id,
        content_locale=request.content_locale.value,
        prompt_chars=len(prompt),
    )

    with observed_operation(
        "cineagentv2.eval.director_plan",
        sample_id=request.sample_id,
        user_id=user_id,
        session_id=session_id,
        content_locale=request.content_locale.value,
    ):
        plan = await _generate_director_plan(
            selected_runner=selected_runner,
            prompt=prompt,
            user_id=user_id,
            session_id=session_id,
        )
        total_duration = sum(
            shot.duration_seconds for shot in plan.shots
        )
        log_event(
            logger,
            "director.eval.completed",
            sample_id=request.sample_id,
            user_id=user_id,
            session_id=session_id,
            content_locale=request.content_locale.value,
            shots=len(plan.shots),
            total_duration=total_duration,
        )

    return EvaluateDirectorPlanResponse(
        sample_id=request.sample_id,
        content_locale=request.content_locale,
        plan=plan,
    )


async def dispatch_action(
    payload: dict,
    headers: dict,
) -> dict | JSONResponse:
    user_id = headers["user_id"]
    session_id = headers["session_id"]

    if payload.get("action") == "save_preferences":
        request = SavePreferencesRequest.model_validate(payload)
        response = await save_preferences(
            request,
            user_id=user_id,
            session_id=session_id,
        )
        return response.model_dump(mode="json")

    if payload.get("action") == "get_preferences":
        request = GetPreferencesRequest.model_validate(payload)
        response = await get_preferences(
            request,
            user_id=user_id,
            session_id=session_id,
        )
        return response.model_dump(mode="json")

    if payload.get("action") == "evaluate_director_plan":
        request = EvaluateDirectorPlanRequest.model_validate(
            payload
        )
        response = await evaluate_director_plan(
            request,
            user_id=user_id,
            session_id=session_id,
        )
        return response.model_dump(mode="json")

    if payload.get("action") == "list_projects":
        request = ListProjectsRequest.model_validate(payload)
        with observed_operation(
            "cineagentv2.projects.list",
            user_id=user_id,
            session_id=session_id,
        ):
            response = list_owned_projects(
                user_id=user_id,
                limit=request.limit,
                cursor=request.cursor,
            )
        return response.model_dump(mode="json")

    if payload.get("action") == "get_project":
        request = GetProjectRequest.model_validate(payload)
        with observed_operation(
            "cineagentv2.project.get",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = get_owned_project(
                request.project_id,
                user_id=user_id,
            )
            response = build_action_response(
                "get_project",
                state,
            )
            log_event(
                logger,
                "project.get.completed",
                project_id=state.project_id,
                user_id=user_id,
                session_id=session_id,
                stage=state.stage.value,
            )
        return response.model_dump(mode="json")

    if payload.get("action") == "generate_storyboards":
        request = GenerateStoryboardsRequest.model_validate(
            payload
        )
        get_owned_project(
            request.project_id,
            user_id=user_id,
        )
        log_event(
            logger,
            "storyboards.action.started",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
            force=request.force,
        )
        with observed_operation(
            "cineagentv2.storyboards.generate",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
            force=request.force,
        ):
            state = await generate_project_storyboards(
                request.project_id,
                force=request.force,
            )
            log_event(
                logger,
                "storyboards.action.completed",
                project_id=state.project_id,
                user_id=user_id,
                session_id=session_id,
                stage=state.stage.value,
                storyboard_count=len(
                    state.storyboard_refs
                ),
            )
        return build_action_response(
            "generate_storyboards",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "review_storyboard":
        request = ReviewStoryboardActionRequest.model_validate(
            payload
        )
        owned_state = get_owned_project(
            request.project_id,
            user_id=user_id,
        )
        artifact = owned_state.storyboard_refs.get(
            request.shot_id
        )
        if artifact is None:
            raise StoryboardAssetError(
                f"{request.shot_id} 没有故事板"
            )
        if (
            uses_tos_state_backend()
            and artifact.tos_uri is None
        ):
            raise StoryboardAssetError(
                f"{request.shot_id} 没有 TOS 持久引用"
            )
        verify_storyboard_artifact(artifact)
        with observed_operation(
            "cineagentv2.storyboard.review",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
            decision=request.decision.value,
        ):
            state = review_storyboard(
                request.project_id,
                request.shot_id,
                request.decision,
                user_id,
                reason=request.reason,
            )
            log_event(
                logger,
                "storyboard.review.completed",
                project_id=state.project_id,
                shot_id=request.shot_id,
                user_id=user_id,
                session_id=session_id,
                decision=request.decision.value,
                approval_status=(
                    state.approval_status.value
                ),
                stage=state.stage.value,
            )
        return build_action_response(
            "review_storyboard",
            state,
        ).model_dump(mode="json")

    if (
        payload.get("action")
        == "regenerate_rejected_storyboards"
    ):
        request = (
            RegenerateRejectedStoryboardsRequest.model_validate(
                payload
            )
        )
        get_owned_project(
            request.project_id,
            user_id=user_id,
        )
        log_event(
            logger,
            "storyboards.regenerate.started",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        )
        with observed_operation(
            "cineagentv2.storyboards.regenerate",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = await regenerate_rejected_storyboards(
                request.project_id,
            )
            log_event(
                logger,
                "storyboards.regenerate.completed",
                project_id=state.project_id,
                user_id=user_id,
                session_id=session_id,
                stage=state.stage.value,
                storyboard_count=len(
                    state.storyboard_refs
                ),
                approval_status=(
                    state.approval_status.value
                ),
            )
        return build_action_response(
            "regenerate_rejected_storyboards",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "submit_video_task":
        request = SubmitVideoTaskRequest.model_validate(payload)
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.video.action.submit",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = submit_project_video_task(
                request.project_id,
                request.shot_id,
                confirm_cost=request.confirm_cost,
            )
        return build_action_response(
            "submit_video_task",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "refresh_video_task":
        request = RefreshVideoTaskRequest.model_validate(
            payload
        )
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.video.action.refresh",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = refresh_project_video_task(
                request.project_id,
                request.shot_id,
            )
        return build_action_response(
            "refresh_video_task",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "retry_video_task":
        request = RetryVideoTaskRequest.model_validate(payload)
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.video.action.retry",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = retry_failed_project_video_task(
                request.project_id,
                request.shot_id,
                confirm_cost=request.confirm_cost,
            )
        return build_action_response(
            "retry_video_task",
            state,
        ).model_dump(mode="json")

    if (
        payload.get("action")
        == "archive_video_artifacts"
    ):
        request = ArchiveVideoArtifactsRequest.model_validate(
            payload
        )
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.video.action.archive",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = submit_video_archive(
                request.project_id,
                request.shot_id,
                confirm_sandbox_cost=(
                    request.confirm_sandbox_cost
                ),
            )
        return build_action_response(
            "archive_video_artifacts",
            state,
        ).model_dump(mode="json")

    if (
        payload.get("action")
        == "refresh_video_artifacts"
    ):
        request = RefreshVideoArtifactsRequest.model_validate(
            payload
        )
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.video.action.archive_refresh",
            project_id=request.project_id,
            shot_id=request.shot_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = refresh_video_archive(
                request.project_id,
                request.shot_id,
            )
        return build_action_response(
            "refresh_video_artifacts",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "submit_assembly":
        request = SubmitAssemblyRequest.model_validate(payload)
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.assembly.action.submit",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = submit_assembly(
                request.project_id,
                confirm_sandbox_cost=(
                    request.confirm_sandbox_cost
                ),
            )
        return build_action_response(
            "submit_assembly",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "refresh_assembly":
        request = RefreshAssemblyRequest.model_validate(payload)
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.assembly.action.refresh",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = refresh_assembly(request.project_id)
        return build_action_response(
            "refresh_assembly",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "retry_assembly":
        request = RetryAssemblyRequest.model_validate(payload)
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.assembly.action.retry",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            state = retry_failed_assembly(
                request.project_id,
                confirm_sandbox_cost=(
                    request.confirm_sandbox_cost
                ),
            )
        return build_action_response(
            "retry_assembly",
            state,
        ).model_dump(mode="json")

    if payload.get("action") == "build_report":
        request = BuildReportRequest.model_validate(payload)
        state = get_owned_project(
            request.project_id,
            user_id=user_id,
        )
        with observed_operation(
            "cineagentv2.delivery.report",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            report = build_and_publish_reports(
                request.project_id
            )
            log_event(
                logger,
                "delivery.report.completed",
                project_id=request.project_id,
                user_id=user_id,
                session_id=session_id,
                overall_status=report.overall_status,
                passed=report.passed,
                failed=report.failed,
            )
        response = build_action_response(
            "build_report",
            state,
        ).model_dump(mode="json")
        response["delivery"] = {
            "overall_status": report.overall_status,
            "passed": report.passed,
            "failed": report.failed,
        }
        return response

    if (
        payload.get("action")
        == "get_final_video_download"
    ):
        request = (
            GetFinalVideoDownloadRequest.model_validate(
                payload
            )
        )
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.delivery.download",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
        ):
            download = create_final_video_download(
                request.project_id,
                expires_seconds=request.expires_seconds,
            )
            log_event(
                logger,
                "delivery.download.created",
                project_id=request.project_id,
                user_id=user_id,
                session_id=session_id,
                expires_seconds=request.expires_seconds,
            )
        # 返回 Response 可避免 AgentKit 将临时签名 URL 写入
        # invocation output span；URL 仅交付给已鉴权的项目所有者。
        return JSONResponse(
            {
                "ok": True,
                "action": "get_final_video_download",
                "project_id": download.project_id,
                "download_url": download.download_url,
                "expires_at": download.expires_at.isoformat(),
            }
        )

    if (
        payload.get("action")
        == "get_project_asset_download"
    ):
        request = GetProjectAssetDownloadRequest.model_validate(
            payload
        )
        get_owned_project(request.project_id, user_id=user_id)
        with observed_operation(
            "cineagentv2.delivery.asset_download",
            project_id=request.project_id,
            user_id=user_id,
            session_id=session_id,
            asset_type=request.asset_type,
            shot_id=request.shot_id or "",
        ):
            download = create_project_asset_download(
                request.project_id,
                asset_type=request.asset_type,
                shot_id=request.shot_id,
                expires_seconds=request.expires_seconds,
            )
        return JSONResponse(
            {
                "ok": True,
                "action": "get_project_asset_download",
                "project_id": download.project_id,
                "asset_type": download.asset_type,
                "shot_id": download.shot_id,
                "download_url": download.download_url,
                "expires_at": download.expires_at.isoformat(),
                "content_type": download.content_type,
            }
        )

    action = payload.get("action")
    if action not in {None, "create_project"}:
        raise ValueError(f"不支持的 action：{action}")

    request = CreateProjectRequest.model_validate(payload)
    state = await create_project(
        request,
        user_id=user_id,
        session_id=session_id,
    )

    if action == "create_project":
        return build_action_response(
            "create_project",
            state,
        ).model_dump(mode="json")

    # 兼容已有的无 action 请求和完整 ProjectState 响应。
    return state.model_dump(mode="json")


async def invoke_action(
    payload: dict,
    headers: dict,
) -> dict | JSONResponse:
    response_locale = coerce_locale(
        payload.get("response_locale")
        if isinstance(payload, dict)
        else None
    )
    for header_name in ("user_id", "session_id"):
        value = headers.get(header_name)
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > 128
        ):
            raise HTTPException(
                status_code=400,
                detail=error_detail(
                    "INVALID_HEADER",
                    response_locale,
                    name=header_name,
                ),
            )

    try:
        return await dispatch_action(payload, headers)
    except HTTPException:
        raise
    except ProjectAccessError as exc:
        raise HTTPException(
            status_code=403,
            detail=error_detail(
                "PROJECT_FORBIDDEN",
                response_locale,
            ),
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=error_detail(
                "PROJECT_NOT_FOUND",
                response_locale,
            ),
        ) from exc
    except ProjectConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail=error_detail(
                "PROJECT_CONFLICT",
                response_locale,
            ),
        ) from exc
    except ValidationError as exc:
        first_error = exc.errors(
            include_url=False,
            include_input=False,
        )[0]
        location = ".".join(
            str(item) for item in first_error["loc"]
        )
        raise HTTPException(
            status_code=422,
            detail=error_detail(
                "VALIDATION_ERROR",
                response_locale,
                location=location or "request",
            ),
        ) from exc
    except (
        StoryboardWorkflowError,
        StoryboardReviewError,
        RejectedStoryboardRegenerationError,
        StoryboardAssetError,
        VideoWorkflowError,
        VideoArchiveWorkflowError,
        AssemblyWorkflowError,
        DeliveryError,
        ProjectManifestError,
        ProjectEvaluationError,
        ProjectStoreError,
    ) as exc:
        logger.exception(
            "CineAgent workflow action failed: %s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=409,
            detail=error_detail(
                "WORKFLOW_CONFLICT",
                response_locale,
            ),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=error_detail(
                "BAD_REQUEST",
                response_locale,
            ),
        ) from exc
