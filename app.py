"""CineAgent v2 Runtime entry point."""

from __future__ import annotations

import os

from fastapi import Request
from veadk.memory.short_term_memory import ShortTermMemory

from agentkit.apps import AgentkitAgentServerApp

from action_service import invoke_action
from agent_server import root_agent


session_db_url = os.getenv(
    "CINEAGENT_SESSION_DB_URL",
    "",
).strip()
short_term_memory = (
    ShortTermMemory(db_url=session_db_url)
    if session_db_url
    else ShortTermMemory(backend="local")
)

agent_server = AgentkitAgentServerApp(
    agent=root_agent,
    short_term_memory=short_term_memory,
)
app = agent_server.app


@app.post("/actions/invoke")
async def invoke_business_action(request: Request):
    payload = await request.json()
    return await invoke_action(
        payload,
        {
            "user_id": request.headers.get("user_id", ""),
            "session_id": request.headers.get("session_id", ""),
        },
    )


# AgentkitAgentServerApp mounts A2A at "/", so custom routes registered after
# construction must be moved ahead of that catch-all mount.
for index, route in enumerate(app.router.routes):
    if (
        getattr(route, "path", None) == "/actions/invoke"
        and "POST" in getattr(route, "methods", set())
    ):
        app.router.routes.insert(0, app.router.routes.pop(index))
        break


if __name__ == "__main__":
    agent_server.run(host="0.0.0.0", port=8000)
