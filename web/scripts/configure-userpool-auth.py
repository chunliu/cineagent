"""Resolve a Volcengine UserPool client and configure CineAgent Web OIDC.

The operator supplies the same two identity identifiers used by veADK Studio.
The client secret and issuer are resolved through the Identity control plane and
written to an ignored local environment file without printing either value.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import volcenginesdkcore
import volcenginesdkid


WEB_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = WEB_ROOT / ".env.local"
VEFAAS_CONFIG = WEB_ROOT / ".vefaas" / "config.json"
MANAGED_KEYS = {
    "AGENTKIT_RUNTIME_AUTH_MODE",
    "CINEAGENT_OIDC_ALLOWED_CLIENT_ID",
    "CINEAGENT_OIDC_CLIENT_ID",
    "CINEAGENT_OIDC_CLIENT_SECRET",
    "CINEAGENT_OIDC_ISSUER",
    "CINEAGENT_OIDC_REDIRECT_URI",
    "CINEAGENT_OIDC_SCOPES",
    "CINEAGENT_OIDC_USER_POOL_ID",
    "CINEAGENT_PUBLIC_BASE_URL",
}
DEPRECATED_KEYS = {
    "CINEAGENT_UI_PASSWORD_HASH",
    "CINEAGENT_UI_USER_ID",
}


def _parse_env(path: Path) -> tuple[list[str], dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    values: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        values[key.strip()] = value
    return lines, values


def _normalize_base_url(value: str) -> str:
    normalized = value.rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("public base URL must be an absolute HTTPS URL")
    return normalized


def _vefaas_system_url() -> str:
    if not VEFAAS_CONFIG.exists():
        return ""
    try:
        config = json.loads(VEFAAS_CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(config.get("triggers", {}).get("system_url") or "")


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _credentials_from_environment() -> tuple[str, str, str]:
    access_key = os.getenv("VOLCENGINE_ACCESS_KEY", "")
    secret_key = os.getenv("VOLCENGINE_SECRET_KEY", "")
    session_token = os.getenv("VOLCENGINE_SESSION_TOKEN", "")
    if not access_key or not secret_key:
        raise SystemExit(
            "Missing VOLCENGINE_ACCESS_KEY or VOLCENGINE_SECRET_KEY in the "
            "process environment."
        )
    return access_key, secret_key, session_token


def _identity_api(region: str) -> volcenginesdkid.IDApi:
    access_key, secret_key, session_token = _credentials_from_environment()
    configuration = volcenginesdkcore.Configuration()
    configuration.region = region
    configuration.ak = access_key
    configuration.sk = secret_key
    configuration.session_token = session_token
    configuration.logger = {}
    return volcenginesdkid.IDApi(volcenginesdkcore.ApiClient(configuration))


def _append_once(values: list[str] | None, value: str) -> list[str]:
    result = list(values or [])
    if value not in result:
        result.append(value)
    return result


def _load_identity_configuration(
    api: volcenginesdkid.IDApi,
    user_pool_id: str,
    client_id: str,
) -> tuple[str, str, str, object]:
    pool = api.get_user_pool(
        volcenginesdkid.GetUserPoolRequest(user_pool_uid=user_pool_id)
    )
    client = api.get_user_pool_client(
        volcenginesdkid.GetUserPoolClientRequest(
            user_pool_uid=pool.uid,
            client_uid=client_id,
        )
    )
    return pool.uid, pool.domain, client.uid, client


def _register_callback(
    api: volcenginesdkid.IDApi,
    user_pool_id: str,
    client: object,
    callback_url: str,
    web_origin: str,
) -> None:
    callbacks = _append_once(client.allowed_callback_urls, callback_url)
    origins = _append_once(client.allowed_web_origins, web_origin)
    if (
        callbacks == list(client.allowed_callback_urls or [])
        and origins == list(client.allowed_web_origins or [])
    ):
        return
    api.update_user_pool_client(
        volcenginesdkid.UpdateUserPoolClientRequest(
            user_pool_uid=user_pool_id,
            client_uid=client.uid,
            name=client.name,
            description=client.description,
            allowed_callback_urls=callbacks,
            allowed_logout_urls=client.allowed_logout_urls,
            allowed_web_origins=origins,
            allowed_cors=client.allowed_cors,
            id_token=client.id_token,
            refresh_token=client.refresh_token,
            dismiss_login_page_enabled=client.dismiss_login_page_enabled,
            skip_consent_enabled=client.skip_consent_enabled,
        )
    )


def _write_env(path: Path, original_lines: list[str], values: dict[str, str]) -> None:
    retained = []
    for line in original_lines:
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped else None
        if key not in MANAGED_KEYS and key not in DEPRECATED_KEYS:
            retained.append(line)
    if retained and retained[-1].strip():
        retained.append("")
    retained.append("# Managed by configure-userpool-auth.py")
    for key in sorted(MANAGED_KEYS):
        retained.append(f"{key}={_quote(values[key])}")
    retained.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(retained))
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if temporary.exists():
            temporary.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Configure CineAgent Web UserPool OIDC authentication."
    )
    parser.add_argument("--user-pool-id", required=True)
    parser.add_argument("--allowed-client-id", required=True)
    parser.add_argument("--region", default="cn-beijing")
    parser.add_argument(
        "--base-url",
        help=(
            "Public veFaaS application URL. If omitted, read "
            "CINEAGENT_PUBLIC_BASE_URL from the env file or the deployed "
            ".vefaas/config.json trigger."
        ),
    )
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    args = parser.parse_args()

    env_file = args.env_file.expanduser().resolve()
    original_lines, existing = _parse_env(env_file)
    base_url = _normalize_base_url(
        args.base_url
        or existing.get("CINEAGENT_PUBLIC_BASE_URL", "")
        or _vefaas_system_url()
    )
    callback_url = f"{base_url}/api/auth/callback"

    api = _identity_api(args.region)
    resolved_pool_id, domain, resolved_client_id, client = (
        _load_identity_configuration(
            api,
            args.user_pool_id,
            args.allowed_client_id,
        )
    )

    _register_callback(
        api,
        resolved_pool_id,
        client,
        callback_url,
        base_url,
    )

    managed = {
        "AGENTKIT_RUNTIME_AUTH_MODE": "custom_jwt",
        "CINEAGENT_OIDC_ALLOWED_CLIENT_ID": resolved_client_id,
        "CINEAGENT_OIDC_CLIENT_ID": resolved_client_id,
        "CINEAGENT_OIDC_CLIENT_SECRET": client.client_secret or "",
        "CINEAGENT_OIDC_ISSUER": (
            domain if domain.startswith("https://") else f"https://{domain}"
        ).rstrip("/"),
        "CINEAGENT_OIDC_REDIRECT_URI": callback_url,
        "CINEAGENT_OIDC_SCOPES": "openid profile email",
        "CINEAGENT_OIDC_USER_POOL_ID": resolved_pool_id,
        "CINEAGENT_PUBLIC_BASE_URL": base_url,
    }
    _write_env(env_file, original_lines, managed)

    print("UserPool OIDC configuration completed.")
    print(f"Environment file: {env_file}")
    print(f"UserPool ID: {resolved_pool_id}")
    print(f"Allowed client ID: {resolved_client_id}")
    print(f"Callback URL: {callback_url}")
    print("The client secret was written to the protected env file and was not printed.")


if __name__ == "__main__":
    main()
