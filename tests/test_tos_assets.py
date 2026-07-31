import pytest
from types import SimpleNamespace

import tos_assets
from tos_assets import (
    TosAssetError,
    build_generated_artifact_object_key,
    build_storyboard_object_key,
    build_worker_object_key,
    parse_tos_uri,
    verify_tos_object,
)


CONTENT_SHA256 = "a" * 64


def test_build_storyboard_object_key() -> None:
    key = build_storyboard_object_key(
        "cine_botanic_reflection",
        "shot_2",
        CONTENT_SHA256,
        ".JPEG",
    )

    assert key == (
        "cineagentv2/projects/cine_botanic_reflection/"
        "storyboards/shot_2-aaaaaaaaaaaaaaaa.jpeg"
    )


def test_storyboard_object_key_rejects_invalid_input() -> None:
    with pytest.raises(
        TosAssetError,
        match="非法 project_id",
    ):
        build_storyboard_object_key(
            "../escape",
            "shot_1",
            CONTENT_SHA256,
            ".jpeg",
        )

    with pytest.raises(
        TosAssetError,
        match="不支持的故事板文件格式",
    ):
        build_storyboard_object_key(
            "cine_valid_project",
            "shot_1",
            CONTENT_SHA256,
            ".svg",
        )


def test_build_generated_artifact_object_key() -> None:
    key = build_generated_artifact_object_key(
        "cine_botanic_reflection",
        "shot_1",
        CONTENT_SHA256,
        ".MP4",
        "clips",
    )

    assert key == (
        "cineagentv2/projects/cine_botanic_reflection/"
        "clips/shot_1-aaaaaaaaaaaaaaaa.mp4"
    )


def test_parse_tos_uri() -> None:
    bucket, key = parse_tos_uri(
        "tos://cineagent-test-content/"
        "cineagent/projects/test/shot_1.jpg"
    )

    assert bucket == "cineagent-test-content"
    assert key == "cineagent/projects/test/shot_1.jpg"

    with pytest.raises(
        TosAssetError,
        match="非法 TOS URI",
    ):
        parse_tos_uri("https://example.com/file.jpg")


def test_build_worker_object_key() -> None:
    key = build_worker_object_key(
        "cine_botanic_reflection",
        CONTENT_SHA256,
    )

    assert key == (
        "cineagentv2/projects/cine_botanic_reflection/"
        "worker/sandbox_media_worker-aaaaaaaaaaaaaaaa.py"
    )


def test_load_tos_client_uses_runtime_credentials(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_client(
        access_key,
        secret_key,
        endpoint,
        region,
        *,
        security_token,
    ):
        captured.update(
            access_key=access_key,
            secret_key=secret_key,
            endpoint=endpoint,
            region=region,
            security_token=security_token,
        )
        return object()

    for name in (
        "TOS_ACCESS_KEY",
        "TOS_SECRET_KEY",
        "TOS_SECURITY_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VOLCENGINE_ACCESS_KEY", "runtime-ak")
    monkeypatch.setenv("VOLCENGINE_SECRET_KEY", "runtime-sk")
    monkeypatch.setenv(
        "VOLCENGINE_SESSION_TOKEN",
        "runtime-token",
    )
    monkeypatch.setenv("TOS_ENDPOINT", "tos.example.test")
    monkeypatch.setenv("TOS_REGION", "cn-beijing")
    monkeypatch.setenv("TOS_BUCKET", "cineagent-test-content")
    monkeypatch.setattr(tos_assets.tos, "TosClientV2", fake_client)

    client, bucket = tos_assets._load_tos_client()

    assert client is not None
    assert bucket == "cineagent-test-content"
    assert captured == {
        "access_key": "runtime-ak",
        "secret_key": "runtime-sk",
        "endpoint": "tos.example.test",
        "region": "cn-beijing",
        "security_token": "runtime-token",
    }


def test_load_tos_client_uses_runtime_role(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_provider(role_name):
        captured["role_name"] = role_name
        return "role-provider"

    def fake_client(
        *,
        endpoint,
        region,
        credentials_provider,
    ):
        captured.update(
            endpoint=endpoint,
            region=region,
            credentials_provider=credentials_provider,
        )
        return object()

    for name in (
        "TOS_ACCESS_KEY",
        "TOS_SECRET_KEY",
        "TOS_SECURITY_TOKEN",
        "VOLCENGINE_ACCESS_KEY",
        "VOLCENGINE_SECRET_KEY",
        "VOLCENGINE_SESSION_TOKEN",
        "VOLCENGINE_SECURITY_TOKEN",
        "TOS_ROLE_NAME",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(
        "RUNTIME_IAM_ROLE_TRN",
        "trn:iam::1234567890:role/"
        "AgentKit_Runtime_Default_ServiceRole_1mm7otb",
    )
    monkeypatch.setenv("TOS_ENDPOINT", "tos.example.test")
    monkeypatch.setenv("TOS_REGION", "cn-beijing")
    monkeypatch.setenv("TOS_BUCKET", "cineagent-test-content")
    monkeypatch.setattr(
        tos_assets.tos,
        "EcsCredentialsProvider",
        fake_provider,
    )
    monkeypatch.setattr(tos_assets.tos, "TosClientV2", fake_client)

    client, bucket = tos_assets._load_tos_client()

    assert client is not None
    assert bucket == "cineagent-test-content"
    assert captured == {
        "role_name": "AgentKit_Runtime_Default_ServiceRole_1mm7otb",
        "endpoint": "tos.example.test",
        "region": "cn-beijing",
        "credentials_provider": "role-provider",
    }


def test_verify_legacy_content_addressed_object(
    monkeypatch,
) -> None:
    client = SimpleNamespace(
        head_object=lambda bucket, key: SimpleNamespace(
            content_length=123,
            meta={},
        )
    )
    monkeypatch.setattr(
        tos_assets,
        "_load_tos_client",
        lambda: (client, "cineagent-test-content"),
    )

    verify_tos_object(
        "cineagent-test-content",
        "cineagent/projects/cine_demo/clips/"
        "shot_1-aaaaaaaaaaaaaaaa.mp4",
        expected_sha256=CONTENT_SHA256,
        expected_size_bytes=123,
    )
