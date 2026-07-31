import json
from types import SimpleNamespace

import httpx
import pytest

from sandbox_command_client import (
    AsyncCommandStatus,
    SandboxCommandClient,
    SandboxCommandError,
)


def _client(handler) -> SandboxCommandClient:
    transport = httpx.MockTransport(handler)
    return SandboxCommandClient(
        region="cn-beijing",
        endpoint="https://agentkit.cn-beijing.volces.com",
        access_key="test-access-key",
        secret_key="test-secret-key",
        session_token="test-session-token",
        http_client=httpx.Client(transport=transport),
    )


def test_submit_signs_and_parses_async_command() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["Action"] == "AsyncExecCommand"
        assert request.url.params["Version"] == "2025-10-30"
        assert request.headers["x-security-token"] == "test-session-token"
        assert request.headers["authorization"].startswith("HMAC-SHA256 ")

        body = json.loads(request.content)
        assert body == {
            "ToolId": "t-test",
            "UserSessionId": "cineagent-media-cine-test",
            "Command": "python3 /tmp/worker.py --help",
            "Ttl": 3600,
            "TaskId": "task-cine-test",
            "ExecDir": "/home/gem/workspace",
        }
        return httpx.Response(
            200,
            json={
                "ResponseMetadata": {},
                "Result": {
                    "ToolId": "t-test",
                    "UserSessionId": "cineagent-media-cine-test",
                    "SessionId": "s-test",
                    "TaskId": "task-cine-test",
                    "Status": "running",
                    "Command": body["Command"],
                    "ExecDir": body["ExecDir"],
                },
            },
        )

    with _client(handler) as client:
        result = client.submit(
            tool_id="t-test",
            user_session_id="cineagent-media-cine-test",
            command="python3 /tmp/worker.py --help",
            task_id="task-cine-test",
            exec_dir="/home/gem/workspace",
        )

    assert result.status is AsyncCommandStatus.RUNNING
    assert result.task_id == "task-cine-test"
    assert result.session_id == "s-test"


def test_view_surfaces_openapi_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "ResponseMetadata": {
                    "Error": {
                        "Code": "InvalidParameter.TaskId",
                        "Message": "task not found",
                    }
                }
            },
        )

    with _client(handler) as client:
        with pytest.raises(
            SandboxCommandError,
            match="InvalidParameter.TaskId",
        ) as error:
            client.view(
                tool_id="t-test",
                user_session_id="session-test",
                task_id="missing-task",
            )

    assert error.value.error_code == "InvalidParameter.TaskId"


def test_view_surfaces_openapi_error_from_http_400() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "ResponseMetadata": {
                    "Error": {
                        "Code": "OperationFailed",
                        "Message": (
                            "Execute operation in sandbox fail: "
                            "404: Session missing-task not found"
                        ),
                    }
                }
            },
        )

    with _client(handler) as client:
        with pytest.raises(
            SandboxCommandError,
            match="Session missing-task not found",
        ) as error:
            client.view(
                tool_id="t-test",
                user_session_id="session-test",
                task_id="missing-task",
            )

    assert error.value.error_code == "OperationFailed"


def test_wait_polls_until_succeeded() -> None:
    responses = iter(
        [
            {
                "ToolId": "t-test",
                "TaskId": "task-test",
                "Status": "Running",
            },
            {
                "ToolId": "t-test",
                "TaskId": "task-test",
                "Status": "completed",
                "Output": "done\n",
                "ExitCode": 0,
            },
        ]
    )

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "ResponseMetadata": {},
                "Result": next(responses),
            },
        )

    with _client(handler) as client:
        result = client.wait(
            tool_id="t-test",
            user_session_id="session-test",
            task_id="task-test",
            poll_interval_seconds=0,
            sleep=lambda _: None,
        )

    assert result.status is AsyncCommandStatus.SUCCEEDED
    assert result.output == "done\n"
    assert result.exit_code == 0


def test_submit_validates_ttl_before_request() -> None:
    def unexpected(_: httpx.Request) -> httpx.Response:
        raise AssertionError("HTTP request should not be sent")

    with _client(unexpected) as client:
        with pytest.raises(ValueError, match="ttl_seconds"):
            client.submit(
                tool_id="t-test",
                user_session_id="session-test",
                command="true",
                ttl_seconds=59,
            )


def test_ensure_tos_session_creates_project_mount() -> None:
    class FakeToolsClient:
        def __init__(self) -> None:
            self.request = None

        def list_sessions(self, _request):
            return SimpleNamespace(session_infos=[])

        def create_session(self, request):
            self.request = request
            return SimpleNamespace(session_id="s-project")

    def unexpected(_: httpx.Request) -> httpx.Response:
        raise AssertionError("Async HTTP request should not be sent")

    with _client(unexpected) as client:
        fake = FakeToolsClient()
        client.tools_client = fake
        session_id = client.ensure_tos_session(
            tool_id="t-test",
            user_session_id="cineagent-media-cine-test-tos-v1",
            bucket_name="cineagent-test-content",
            bucket_path="cineagent/projects/cine_test/",
        )

    assert session_id == "s-project"
    mount = fake.request.tos_mount_points[0]
    assert mount.bucket_name == "cineagent-test-content"
    assert mount.bucket_path == "/cineagent/projects/cine_test/"
    assert mount.local_mount_path == "/home/gem/workspace"


def test_ensure_tos_session_rejects_wrong_existing_mount() -> None:
    class FakeToolsClient:
        def list_sessions(self, _request):
            return SimpleNamespace(
                session_infos=[
                    SimpleNamespace(
                        user_session_id=(
                            "cineagent-media-cine-test-tos-v1"
                        ),
                        status="Ready",
                        session_id="s-wrong",
                        tos_mount_points=[
                            SimpleNamespace(
                                bucket_name="cineagent-test-content",
                                bucket_path="/sandbox-session/wrong/",
                                local_mount_path="/home/gem/workspace",
                            )
                        ],
                    )
                ]
            )

    def unexpected(_: httpx.Request) -> httpx.Response:
        raise AssertionError("Async HTTP request should not be sent")

    with _client(unexpected) as client:
        client.tools_client = FakeToolsClient()
        with pytest.raises(
            SandboxCommandError,
            match="没有挂载当前项目",
        ):
            client.ensure_tos_session(
                tool_id="t-test",
                user_session_id=(
                    "cineagent-media-cine-test-tos-v1"
                ),
                bucket_name="cineagent-test-content",
                bucket_path="/cineagent/projects/cine_test/",
            )


def test_completed_with_nonzero_exit_code_is_failed() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "ResponseMetadata": {},
                "Result": {
                    "ToolId": "t-test",
                    "TaskId": "task-test",
                    "Status": "completed",
                    "Output": "ffmpeg failed",
                    "ExitCode": 1,
                },
            },
        )

    with _client(handler) as client:
        result = client.view(
            tool_id="t-test",
            user_session_id="session-test",
            task_id="task-test",
        )

    assert result.status is AsyncCommandStatus.FAILED
