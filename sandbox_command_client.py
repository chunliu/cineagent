"""Small compatibility client for AgentKit asynchronous Sandbox commands.

AgentKit SDK 0.8.0 exposes Tool and Session management, but does not yet ship
typed wrappers for AsyncExecCommand and ViewAsyncCommand.  This module uses the
SDK's credential resolution and SigV4 signer while keeping the missing API
surface local and replaceable.
"""

from __future__ import annotations

import json
import os
import time
from enum import StrEnum
from typing import Any, Callable

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from agentkit.auth._sigv4 import sign_headers
from agentkit.platform import CloudProvider, VolcConfiguration
from agentkit.sdk.tools.client import AgentkitToolsClient
from agentkit.sdk.tools import types as tools_types


API_VERSION = "2025-10-30"


class SandboxCommandError(RuntimeError):
    """AgentKit rejected an asynchronous Sandbox command request."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code


class AsyncCommandStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


class AsyncCommandResult(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore",
    )

    tool_id: str = Field(alias="ToolId", min_length=1)
    user_session_id: str | None = Field(
        default=None,
        alias="UserSessionId",
    )
    session_id: str | None = Field(default=None, alias="SessionId")
    task_id: str = Field(alias="TaskId", min_length=1)
    status: AsyncCommandStatus = Field(alias="Status")
    command: str | None = Field(default=None, alias="Command")
    exec_dir: str | None = Field(default=None, alias="ExecDir")
    output: str | None = Field(default=None, alias="Output")
    exit_code: int | None = Field(default=None, alias="ExitCode")

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.lower()
            aliases = {
                "completed": AsyncCommandStatus.SUCCEEDED.value,
            }
            return aliases.get(normalized, normalized)
        return value

    @model_validator(mode="after")
    def normalize_nonzero_completion(self) -> "AsyncCommandResult":
        if (
            self.status is AsyncCommandStatus.SUCCEEDED
            and self.exit_code not in {None, 0}
        ):
            self.status = AsyncCommandStatus.FAILED
        return self


class SandboxCommandClient:
    """Signed client for AsyncExecCommand and ViewAsyncCommand."""

    def __init__(
        self,
        *,
        region: str = "cn-beijing",
        endpoint: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        session_token: str | None = None,
        timeout_seconds: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        configuration = VolcConfiguration(
            region=region,
            access_key=access_key,
            secret_key=secret_key,
            session_token=session_token,
        )
        credentials = configuration.get_service_credentials("agentkit")

        self.region = region
        self.access_key = credentials.access_key
        self.secret_key = credentials.secret_key
        self.session_token = (
            session_token
            or credentials.session_token
        )

        provider = configuration.provider
        default_host = (
            f"agentkit.{region}.bytepluses.com"
            if provider is CloudProvider.BYTEPLUS
            else f"agentkit.{region}.volces.com"
        )
        configured_endpoint = (
            endpoint
            or os.getenv("AGENTKIT_ASYNC_COMMAND_ENDPOINT")
            or f"https://{default_host}"
        )
        parsed_endpoint = httpx.URL(configured_endpoint)
        if parsed_endpoint.scheme != "https" or not parsed_endpoint.host:
            raise ValueError("异步命令 endpoint 必须是有效的 HTTPS 地址")

        self.endpoint = str(parsed_endpoint).rstrip("/")
        self.host = parsed_endpoint.host
        self._owns_http_client = http_client is None
        self.http_client = http_client or httpx.Client(
            timeout=timeout_seconds
        )
        self.tools_client = AgentkitToolsClient(
            access_key=self.access_key,
            secret_key=self.secret_key,
            region=self.region,
            session_token=self.session_token or "",
        )

    def close(self) -> None:
        if self._owns_http_client:
            self.http_client.close()

    def __enter__(self) -> "SandboxCommandClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _call(self, action: str, body: dict[str, Any]) -> dict[str, Any]:
        query = {"Action": action, "Version": API_VERSION}
        payload = json.dumps(
            body,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        headers = sign_headers(
            "POST",
            self.host,
            query,
            payload,
            access_key=self.access_key,
            secret_key=self.secret_key,
            service="agentkit",
            region=self.region,
            session_token=self.session_token,
        )

        try:
            response = self.http_client.post(
                self.endpoint,
                params=query,
                content=payload,
                headers=headers,
            )
        except httpx.RequestError as exc:
            raise SandboxCommandError(
                f"{action} 网络请求失败"
            ) from exc

        try:
            response_data = response.json()
        except ValueError as exc:
            raise SandboxCommandError(
                f"{action} 返回了无效 JSON"
            ) from exc

        metadata = response_data.get("ResponseMetadata") or {}
        error = metadata.get("Error")
        if error:
            code = str(error.get("Code") or "UnknownError")
            message = str(error.get("Message") or "Unknown error")
            raise SandboxCommandError(
                f"{action} 失败：{code}: {message}",
                error_code=code,
            )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SandboxCommandError(
                f"{action} HTTP 请求失败：{response.status_code}",
                error_code=f"HTTP_{response.status_code}",
            ) from exc

        result = response_data.get("Result")
        if not isinstance(result, dict):
            raise SandboxCommandError(f"{action} 响应缺少 Result")
        return result

    @staticmethod
    def _normalized_bucket_path(value: str) -> str:
        path = value.strip()
        if not path:
            raise ValueError("bucket_path 不能为空")
        if not path.startswith("/"):
            path = f"/{path}"
        return f"{path.rstrip('/')}/"

    def ensure_tos_session(
        self,
        *,
        tool_id: str,
        user_session_id: str,
        bucket_name: str,
        bucket_path: str,
        local_mount_path: str = "/home/gem/workspace",
        ttl_seconds: int = 3600,
    ) -> str:
        """Create or validate a project-scoped Sandbox session TOS mount."""
        if not tool_id.strip():
            raise ValueError("tool_id 不能为空")
        if not user_session_id.strip():
            raise ValueError("user_session_id 不能为空")
        if not bucket_name.strip():
            raise ValueError("bucket_name 不能为空")
        if not local_mount_path.startswith("/"):
            raise ValueError("local_mount_path 必须是绝对路径")
        if not 60 <= ttl_seconds <= 86400:
            raise ValueError("ttl_seconds 必须在 60 到 86400 之间")

        normalized_path = self._normalized_bucket_path(bucket_path)
        response = self.tools_client.list_sessions(
            tools_types.ListSessionsRequest(
                tool_id=tool_id,
                max_results=10,
                filters=[
                    tools_types.FiltersItemForListSessions(
                        name="UserSessionId",
                        values=[user_session_id],
                    )
                ],
            )
        )
        for session in response.session_infos or []:
            if session.user_session_id != user_session_id:
                continue
            status = (session.status or "").strip().lower()
            if status not in {"ready", "running", "creating"}:
                continue
            mounts = session.tos_mount_points or []
            expected = any(
                mount.bucket_name == bucket_name
                and self._normalized_bucket_path(
                    mount.bucket_path or ""
                )
                == normalized_path
                and mount.local_mount_path == local_mount_path
                for mount in mounts
            )
            if not expected:
                raise SandboxCommandError(
                    "同名 Sandbox 会话已存在，但没有挂载当前项目的 "
                    "TOS 路径；请升级会话布局版本"
                )
            if not session.session_id:
                raise SandboxCommandError(
                    "Sandbox 会话响应缺少 SessionId"
                )
            return session.session_id

        created = self.tools_client.create_session(
            tools_types.CreateSessionRequest(
                tool_id=tool_id,
                ttl=ttl_seconds,
                ttl_unit="second",
                user_session_id=user_session_id,
                tos_mount_points=[
                    tools_types.TosMountPointsItemForCreateSession(
                        bucket_name=bucket_name,
                        bucket_path=normalized_path,
                        local_mount_path=local_mount_path,
                    )
                ],
            )
        )
        if not created.session_id:
            raise SandboxCommandError(
                "CreateSession 响应缺少 SessionId"
            )
        return created.session_id

    def submit(
        self,
        *,
        tool_id: str,
        user_session_id: str,
        command: str,
        task_id: str | None = None,
        exec_dir: str | None = None,
        ttl_seconds: int = 3600,
    ) -> AsyncCommandResult:
        if not tool_id.strip():
            raise ValueError("tool_id 不能为空")
        if not user_session_id.strip():
            raise ValueError("user_session_id 不能为空")
        if not command.strip():
            raise ValueError("command 不能为空")
        if not 60 <= ttl_seconds <= 86400:
            raise ValueError("ttl_seconds 必须在 60 到 86400 之间")

        body: dict[str, Any] = {
            "ToolId": tool_id,
            "UserSessionId": user_session_id,
            "Command": command,
            "Ttl": ttl_seconds,
        }
        if task_id:
            body["TaskId"] = task_id
        if exec_dir:
            body["ExecDir"] = exec_dir

        return AsyncCommandResult.model_validate(
            self._call("AsyncExecCommand", body)
        )

    def view(
        self,
        *,
        tool_id: str,
        user_session_id: str,
        task_id: str,
        ttl_seconds: int = 3600,
    ) -> AsyncCommandResult:
        if not task_id.strip():
            raise ValueError("task_id 不能为空")

        return AsyncCommandResult.model_validate(
            self._call(
                "ViewAsyncCommand",
                {
                    "ToolId": tool_id,
                    "UserSessionId": user_session_id,
                    "TaskId": task_id,
                    "Ttl": ttl_seconds,
                },
            )
        )

    def wait(
        self,
        *,
        tool_id: str,
        user_session_id: str,
        task_id: str,
        timeout_seconds: float = 600.0,
        poll_interval_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> AsyncCommandResult:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds 必须大于 0")
        if poll_interval_seconds < 0:
            raise ValueError("poll_interval_seconds 不能小于 0")

        deadline = monotonic() + timeout_seconds
        while True:
            result = self.view(
                tool_id=tool_id,
                user_session_id=user_session_id,
                task_id=task_id,
            )
            if result.status is not AsyncCommandStatus.RUNNING:
                return result
            if monotonic() >= deadline:
                raise TimeoutError(
                    f"等待 Sandbox 异步任务超时：{task_id}"
                )
            sleep(poll_interval_seconds)
