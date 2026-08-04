from cryptography.hazmat.primitives.asymmetric import rsa
import pytest
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from runtime_identity import (
    RuntimeIdentityError,
    runtime_user_id,
    validate_runtime_token,
)


ISSUER = "https://identity.example"
CLIENT_ID = "cineagent-client"


def _signed_token(**overrides):
    private_key = RSAKey.import_key(
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
        {"kid": "identity-key-1"},
    )
    claims = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "organization-user-1",
        "iat": 900,
        "exp": 2000,
        **overrides,
    }
    token = jwt.encode(
        {"alg": "RS256", "kid": "identity-key-1"},
        claims,
        private_key,
        algorithms=["RS256"],
    )
    public_keys = KeySet.import_key_set(
        {"keys": [private_key.as_dict(private=False)]}
    )
    return token, public_keys


def test_runtime_identity_matches_web_tenant_derivation() -> None:
    token, key_set = _signed_token()

    identity = validate_runtime_token(
        token,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        key_set=key_set,
        now=1000,
    )

    assert identity.user_id == runtime_user_id(
        ISSUER, "organization-user-1"
    )
    assert identity.user_id.startswith("user_")
    assert len(identity.user_id) == 37


@pytest.mark.parametrize(
    ("overrides", "issuer", "client_id"),
    [
        ({"exp": 950}, ISSUER, CLIENT_ID),
        ({}, "https://attacker.example", CLIENT_ID),
        ({}, ISSUER, "other-client"),
    ],
)
def test_runtime_identity_rejects_expired_or_wrong_tenant_tokens(
    overrides,
    issuer,
    client_id,
) -> None:
    token, key_set = _signed_token(**overrides)

    with pytest.raises(RuntimeIdentityError, match="JWT validation failed"):
        validate_runtime_token(
            token,
            issuer=issuer,
            client_id=client_id,
            key_set=key_set,
            now=1100,
        )


def test_runtime_identity_rejects_non_jwt_bearer() -> None:
    _, key_set = _signed_token()

    with pytest.raises(RuntimeIdentityError, match="format"):
        validate_runtime_token(
            "opaque-token",
            issuer=ISSUER,
            client_id=CLIENT_ID,
            key_set=key_set,
            now=1000,
        )
