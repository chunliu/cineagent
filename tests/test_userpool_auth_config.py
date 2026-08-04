from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


SCRIPT_PATH = (
    Path(__file__).parents[1]
    / "web"
    / "scripts"
    / "configure-userpool-auth.py"
)
SPEC = importlib.util.spec_from_file_location(
    "configure_userpool_auth",
    SCRIPT_PATH,
)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_credentials_are_read_from_process_environment(monkeypatch):
    monkeypatch.setenv("VOLCENGINE_ACCESS_KEY", "test-ak")
    monkeypatch.setenv("VOLCENGINE_SECRET_KEY", "test-sk")
    monkeypatch.setenv("VOLCENGINE_SESSION_TOKEN", "test-token")

    assert MODULE._credentials_from_environment() == (
        "test-ak",
        "test-sk",
        "test-token",
    )


def test_missing_credentials_fail_before_control_plane_call(monkeypatch):
    monkeypatch.delenv("VOLCENGINE_ACCESS_KEY", raising=False)
    monkeypatch.delenv("VOLCENGINE_SECRET_KEY", raising=False)

    with pytest.raises(SystemExit, match="Missing VOLCENGINE_ACCESS_KEY"):
        MODULE._credentials_from_environment()


def test_callback_registration_values_are_idempotent():
    callback = "https://web.example/api/auth/callback"
    assert MODULE._append_once([callback], callback) == [callback]
    assert MODULE._append_once([], callback) == [callback]


def test_runtime_auth_mode_is_managed_as_custom_jwt(tmp_path):
    env_file = tmp_path / ".env.local"
    values = {key: "placeholder" for key in MODULE.MANAGED_KEYS}
    values["AGENTKIT_RUNTIME_AUTH_MODE"] = "custom_jwt"

    MODULE._write_env(env_file, [], values)

    content = env_file.read_text(encoding="utf-8")
    assert 'AGENTKIT_RUNTIME_AUTH_MODE="custom_jwt"' in content
    assert env_file.stat().st_mode & 0o777 == 0o600
