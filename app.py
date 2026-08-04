"""CineAgent v2 Runtime entry point."""

from __future__ import annotations

import os
import re
from urllib.parse import unquote

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from veadk.memory.short_term_memory import ShortTermMemory

from agentkit.apps import AgentkitAgentServerApp

from action_service import invoke_action
from agent_server import root_agent
from runtime_identity import (
    RuntimeIdentityError,
    authenticate_request,
    identity_mode,
)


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


_USER_PATH = re.compile(r"/users/([^/]+)(?:/|$)")
_IDENTITY_EXEMPT_PATHS = {"/health", "/version"}


@app.middleware("http")
async def bind_runtime_identity(request: Request, call_next):
    """Bind every protected Runtime request to its verified JWT subject."""
    if (
        identity_mode() != "oidc_jwt"
        or request.url.path in _IDENTITY_EXEMPT_PATHS
    ):
        return await call_next(request)

    try:
        identity = await authenticate_request(request)
    except RuntimeIdentityError:
        return JSONResponse(
            status_code=401,
            content={"detail": "Runtime identity is invalid or expired"},
        )

    match = _USER_PATH.search(request.url.path)
    if match and unquote(match.group(1)) != identity.user_id:
        return JSONResponse(
            status_code=403,
            content={"detail": "Runtime user identity mismatch"},
        )

    if request.url.path in {"/run", "/run_sse"}:
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        if (
            not isinstance(payload, dict)
            or payload.get("userId") != identity.user_id
        ):
            return JSONResponse(
                status_code=403,
                content={"detail": "Runtime user identity mismatch"},
            )

    request.state.authenticated_user_id = identity.user_id
    headers = MutableHeaders(scope=request.scope)
    headers["user_id"] = identity.user_id
    return await call_next(request)


@app.post("/actions/invoke")
async def invoke_business_action(request: Request):
    payload = await request.json()
    return await invoke_action(
        payload,
        {
            "user_id": getattr(
                request.state,
                "authenticated_user_id",
                request.headers.get("user_id", ""),
            ),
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
