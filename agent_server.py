"""CineAgent v2 standard AgentKit Agent Server definition."""

from __future__ import annotations

import json
import os
from typing import Any

from google.genai import types
from veadk import Agent

from action_service import invoke_action
from agent_tools import execute_cineagent_action


ROOT_INSTRUCTION = """
You are CineAgent v2, a bilingual AI short-film production coordinator.

Use execute_cineagent_action for every business operation. Never invent
project state, task completion, media URLs, approvals, or allowed actions.
The Agent Server session supplies user identity; never ask for or pass
user_id, session_id, authorization headers, or Runtime endpoints.

Supported workflow:
1. create_project or evaluate_director_plan;
2. generate_storyboards;
3. review_storyboard for each shot and regenerate rejected storyboards;
4. submit, refresh, or retry each video task;
5. archive and refresh each completed video artifact in Sandbox;
6. submit, refresh, or retry final assembly;
7. build reports and request asset/final-video downloads.

Read project state before deciding the next step. Treat allowed_actions from
the ActionService as authoritative. Never skip approval gates. Paid image,
video, archive, and assembly actions require native tool confirmation. Return
tool results faithfully and use the response language requested by the user.

When calling the tool, pass action-specific fields as a JSON object string in
arguments_json. Do not put the action name inside arguments_json.
"""


def _latest_user_text(context: Any) -> str | None:
    for event in reversed(context.session.events):
        if event.author != "user" or not event.content:
            continue
        parts = event.content.parts or []
        for part in reversed(parts):
            if isinstance(part.text, str) and part.text.strip():
                return part.text.strip()
    return None


async def _deterministic_evaluation(
    callback_context: Any,
) -> types.Content | None:
    """Bypass the coordinator LLM for the side-effect-free evaluation API."""
    text = _latest_user_text(callback_context)
    if text is None:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("action") != "evaluate_director_plan"
    ):
        return None

    response = await invoke_action(
        payload,
        {
            "user_id": callback_context.user_id,
            "session_id": callback_context.session.id,
        },
    )
    if not isinstance(response, dict):
        raise TypeError(
            "evaluate_director_plan must return a JSON object"
        )
    return types.Content(
        role="model",
        parts=[
            types.Part(
                text=json.dumps(
                    response,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
        ],
    )


root_agent = Agent(
    name="cineagentv2",
    description=(
        "Bilingual AI short-film production coordinator with approval-gated "
        "storyboard, video, Sandbox assembly, and delivery workflows."
    ),
    instruction=ROOT_INSTRUCTION,
    model_name=os.getenv(
        "MODEL_AGENT_NAME",
        "doubao-seed-2-1-turbo-260628",
    ),
    tools=[execute_cineagent_action],
    before_agent_callback=_deterministic_evaluation,
)
