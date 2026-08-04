"""Runtime identity verification and tenant binding for UserPool JWTs."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from fastapi import Request
from joserfc import jwt
from joserfc.jwk import KeySet
from joserfc.jwt import JWTClaimsRegistry


class RuntimeIdentityError(ValueError):
    """Raised when inbound Runtime identity cannot be trusted."""


@dataclass(frozen=True)
class RuntimeIdentity:
    issuer: str
    subject: str
    user_id: str
    claims: dict[str, Any]


_oidc_cache: tuple[float, str, str, KeySet] | None = None


def runtime_user_id(issuer: str, subject: str) -> str:
    """Match the Web BFF's stable, non-reversible tenant identifier."""
    if not issuer or not subject:
        raise RuntimeIdentityError("JWT issuer and subject are required")
    digest = hashlib.sha256(
        f"{issuer}\0{subject}".encode("utf-8")
    ).hexdigest()
    return f"user_{digest[:32]}"


def identity_mode() -> str:
    mode = os.getenv(
        "CINEAGENT_RUNTIME_IDENTITY_MODE", "trusted_headers"
    ).strip()
    if mode not in {"trusted_headers", "oidc_jwt"}:
        raise RuntimeIdentityError(
            "CINEAGENT_RUNTIME_IDENTITY_MODE must be trusted_headers or oidc_jwt"
        )
    return mode


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeIdentityError(
            f"Runtime identity environment is missing {name}"
        )
    return value


def _https_url(value: str, label: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RuntimeIdentityError(f"{label} must be an HTTPS URL")
    return value


def _fetch_json(url: str) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CineAgent-Runtime-Identity/1"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        raw = response.read(1_048_577)
    if len(raw) > 1_048_576:
        raise RuntimeIdentityError("OIDC metadata response is too large")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise RuntimeIdentityError("OIDC metadata must be a JSON object")
    return value


def _load_oidc_material() -> tuple[str, str, KeySet]:
    global _oidc_cache

    issuer = _required_env("CINEAGENT_OIDC_ISSUER").rstrip("/")
    client_id = _required_env("CINEAGENT_OIDC_CLIENT_ID")
    discovery_url = os.getenv(
        "CINEAGENT_OIDC_DISCOVERY_URL",
        f"{issuer}/.well-known/openid-configuration",
    ).strip()
    _https_url(discovery_url, "OIDC discovery URL")

    now = time.monotonic()
    if (
        _oidc_cache is not None
        and _oidc_cache[0] > now
        and _oidc_cache[1] == issuer
        and _oidc_cache[2] == client_id
    ):
        return issuer, client_id, _oidc_cache[3]

    try:
        discovery = _fetch_json(discovery_url)
        discovered_issuer = str(discovery.get("issuer", "")).rstrip("/")
        if discovered_issuer != issuer:
            raise RuntimeIdentityError("OIDC discovery issuer mismatch")
        jwks_uri = _https_url(
            str(discovery.get("jwks_uri", "")), "JWKS URL"
        )
        key_set = KeySet.import_key_set(_fetch_json(jwks_uri))
    except RuntimeIdentityError:
        raise
    except Exception as exc:
        raise RuntimeIdentityError("OIDC metadata is unavailable") from exc
    _oidc_cache = (now + 3600, issuer, client_id, key_set)
    return issuer, client_id, key_set


def validate_runtime_token(
    token: str,
    *,
    issuer: str,
    client_id: str,
    key_set: KeySet,
    now: int | None = None,
) -> RuntimeIdentity:
    if len(token) > 4096 or token.count(".") != 2:
        raise RuntimeIdentityError("Invalid bearer token format")
    try:
        decoded = jwt.decode(token, key_set, algorithms=["RS256"])
        JWTClaimsRegistry(
            now=now,
            leeway=60,
            iss={"essential": True, "value": issuer},
            aud={"essential": True, "value": client_id},
            sub={"essential": True},
            exp={"essential": True},
        ).validate(decoded.claims)
    except Exception as exc:
        raise RuntimeIdentityError("JWT validation failed") from exc

    subject = decoded.claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise RuntimeIdentityError("JWT subject is invalid")
    claims = dict(decoded.claims)
    return RuntimeIdentity(
        issuer=issuer,
        subject=subject,
        user_id=runtime_user_id(issuer, subject),
        claims=claims,
    )


async def authenticate_request(request: Request) -> RuntimeIdentity:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise RuntimeIdentityError("Bearer token is required")
    issuer, client_id, key_set = await asyncio.to_thread(_load_oidc_material)
    try:
        return validate_runtime_token(
            token,
            issuer=issuer,
            client_id=client_id,
            key_set=key_set,
        )
    except RuntimeIdentityError:
        # Retry once with fresh keys so UserPool signing-key rotation does not
        # create an hour-long outage. The platform gateway has already
        # authenticated public traffic before it reaches this middleware.
        reset_oidc_cache()
        issuer, client_id, key_set = await asyncio.to_thread(
            _load_oidc_material
        )
        return validate_runtime_token(
            token,
            issuer=issuer,
            client_id=client_id,
            key_set=key_set,
        )


def reset_oidc_cache() -> None:
    global _oidc_cache
    _oidc_cache = None
