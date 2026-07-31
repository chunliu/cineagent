"""Agent Server tools for the CineAgent v2 business action service."""

from __future__ import annotations

import json
from typing import Any

from google.adk.tools import ToolContext
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from action_service import invoke_action


SUPPORTED_ACTIONS = frozenset(
    {
        "archive_video_artifacts",
        "build_report",
        "create_project",
        "evaluate_director_plan",
        "generate_storyboards",
        "get_final_video_download",
        "get_preferences",
        "get_project",
        "get_project_asset_download",
        "list_projects",
        "refresh_assembly",
        "refresh_video_artifacts",
        "refresh_video_task",
        "regenerate_rejected_storyboards",
        "retry_assembly",
        "retry_video_task",
        "review_storyboard",
        "save_preferences",
        "submit_assembly",
        "submit_video_task",
    }
)

PAID_ACTION_CONFIRMATION_FIELDS = {
    "archive_video_artifacts": "confirm_sandbox_cost",
    "generate_storyboards": "confirm_cost",
    "regenerate_rejected_storyboards": "confirm_cost",
    "retry_assembly": "confirm_sandbox_cost",
    "retry_video_task": "confirm_cost",
    "submit_assembly": "confirm_sandbox_cost",
    "submit_video_task": "confirm_cost",
}

_FORBIDDEN_ARGUMENT_KEYS = frozenset(
    {
        "action",
        "authorization",
        "runtime_endpoint",
        "session_id",
        "user_id",
    }
)


def _confirmation_payload(
    action: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    return {
        "action": action,
        "arguments": arguments,
    }


def _tool_headers(tool_context: ToolContext) -> dict[str, str]:
    session_id = tool_context.session.id
    if not session_id:
        raise ValueError("Agent Server session_id is required")
    return {
        "user_id": tool_context.user_id,
        "session_id": session_id,
    }


async def execute_cineagent_action(
    action: str,
    arguments_json: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Execute one CineAgent business action for the current session user.

    Args:
        action: One supported CineAgent action name.
        arguments_json: JSON object containing only action-specific fields.
            Never include action, user_id, session_id, Runtime endpoint, or
            authorization data.
        tool_context: Injected Agent Server context. Do not ask the user for it.

    Returns:
        The structured action response. Paid image, video, archive, and
        assembly actions first request native tool confirmation.
    """
    if action not in SUPPORTED_ACTIONS:
        return {
            "ok": False,
            "error": {
                "code": "UNSUPPORTED_ACTION",
                "message": f"Unsupported CineAgent action: {action}",
            },
        }

    try:
        arguments = json.loads(arguments_json or "{}")
    except json.JSONDecodeError:
        return {
            "ok": False,
            "error": {
                "code": "INVALID_ARGUMENTS_JSON",
                "message": "arguments_json must be a JSON object",
            },
        }
    if not isinstance(arguments, dict):
        return {
            "ok": False,
            "error": {
                "code": "INVALID_ARGUMENTS_JSON",
                "message": "arguments_json must decode to an object",
            },
        }

    forbidden = sorted(_FORBIDDEN_ARGUMENT_KEYS.intersection(arguments))
    if forbidden:
        return {
            "ok": False,
            "error": {
                "code": "FORBIDDEN_ARGUMENT",
                "message": (
                    "Identity and transport fields are managed by the "
                    f"Agent Server: {', '.join(forbidden)}"
                ),
            },
        }

    confirmation_field = PAID_ACTION_CONFIRMATION_FIELDS.get(action)
    if confirmation_field:
        expected = _confirmation_payload(action, arguments)
        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            tool_context.request_confirmation(
                hint=(
                    "This action may incur model or Sandbox cost. "
                    "Confirm this exact CineAgent action to continue."
                ),
                payload=expected,
            )
            return {
                "ok": False,
                "status": "confirmation_required",
                "action": action,
            }
        if not confirmation.confirmed:
            return {
                "ok": False,
                "status": "confirmation_rejected",
                "action": action,
            }
        if confirmation.payload != expected:
            return {
                "ok": False,
                "error": {
                    "code": "CONFIRMATION_MISMATCH",
                    "message": (
                        "Confirmation does not match the requested action"
                    ),
                },
            }
        arguments[confirmation_field] = True

    payload = {"action": action, **arguments}
    try:
        response = await invoke_action(
            payload,
            _tool_headers(tool_context),
        )
    except HTTPException as exc:
        return {
            "ok": False,
            "error": {
                "code": f"HTTP_{exc.status_code}",
                "message": exc.detail,
            },
        }

    if isinstance(response, JSONResponse):
        return json.loads(response.body.decode("utf-8"))
    return response
