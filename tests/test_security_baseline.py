import json

from scripts.security_baseline import (
    EXPECTED_DEPENDENCIES,
    ROOT,
    _dependency_findings,
    _is_forbidden_tracked,
    _scan_text,
)
from scripts.verify_apig_timeout import select_named_route, verify_route_payload


def test_stable_dependencies_are_exactly_pinned() -> None:
    assert EXPECTED_DEPENDENCIES == {
        "agentkit-sdk-python": "0.8.1",
        "joserfc": "1.7.4",
        "veadk-python": "1.0.9",
    }
    assert _dependency_findings() == []


def test_private_deployment_paths_are_forbidden() -> None:
    assert _is_forbidden_tracked("agentkit.yaml") is True
    assert _is_forbidden_tracked("web/.env.local") is True
    assert _is_forbidden_tracked("docs/_private/runtime.md") is True
    assert _is_forbidden_tracked(".env.example") is False


def test_secret_scanner_reports_labels_without_values() -> None:
    secret = "AKLT" + "A" * 20
    findings = _scan_text("fixture", f"key={secret}")

    assert findings == ["fixture: detected Volcengine access key"]
    assert secret not in json.dumps(findings)


def test_apig_timeout_guard_accepts_only_explicit_false() -> None:
    safe = {
        "Result": {
            "AdvancedSetting": {
                "TimeoutSetting": {
                    "Enable": False,
                    "Timeout": 300,
                }
            }
        }
    }
    enabled = {
        "AdvancedSetting": {
            "TimeoutSetting": {"Enable": True, "Timeout": 300}
        }
    }

    assert verify_route_payload(safe) == []
    assert verify_route_payload(enabled) == [
        "TimeoutSetting #1 must set Enable=false"
    ]
    assert verify_route_payload({})


def test_apig_timeout_guard_selects_exact_named_route() -> None:
    payload = {
        "data": {
            "routes": [
                {"name": "other", "AdvancedSetting": {"TimeoutSetting": {}}},
                {
                    "name": "cineagent-web",
                    "AdvancedSetting": {
                        "TimeoutSetting": {"Enable": False, "Timeout": 300}
                    },
                },
            ]
        }
    }

    route = select_named_route(payload, "cineagent-web")

    assert route["name"] == "cineagent-web"
    assert verify_route_payload(route) == []


def test_apig_timeout_guard_rejects_missing_named_route() -> None:
    payload = {"data": {"routes": []}}

    try:
        select_named_route(payload, "cineagent-web")
    except ValueError as exc:
        assert "found 0" in str(exc)
    else:
        raise AssertionError("missing route must fail closed")


def test_public_runtime_template_requires_custom_jwt() -> None:
    template = (ROOT / "agentkit.example.yaml").read_text(encoding="utf-8")
    web_env = (ROOT / "web/.env.example").read_text(encoding="utf-8")

    assert "runtime_auth_type: custom_jwt" in template
    assert "runtime_jwt_discovery_url:" in template
    assert "CINEAGENT_RUNTIME_IDENTITY_MODE: oidc_jwt" in template
    assert "AGENTKIT_RUNTIME_AUTH_MODE=custom_jwt" in web_env
