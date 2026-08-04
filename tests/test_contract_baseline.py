import json
from pathlib import Path

import app as runtime_app
from domain_models import ProjectStage, ProjectState
from runtime_actions import RuntimeActionResponse, SafeProjectSummary


CONTRACT_PATH = (
    Path(__file__).resolve().parents[1]
    / "contracts"
    / "runtime-action-v1.json"
)


def _contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def test_runtime_endpoint_contract_is_stable() -> None:
    actual = {
        getattr(route, "path", "")
        for route in runtime_app.app.router.routes
    }
    expected = set(_contract()["standard_endpoints"])

    assert expected <= actual


def test_public_response_and_state_fields_match_v1() -> None:
    contract = _contract()

    assert sorted(RuntimeActionResponse.model_fields) == (
        contract["runtime_action_response_fields"]
    )
    assert sorted(SafeProjectSummary.model_fields) == (
        contract["safe_project_summary_fields"]
    )
    assert sorted(ProjectState.model_fields) == (
        contract["project_state_fields"]
    )


def test_project_stage_values_match_v1() -> None:
    assert sorted(stage.value for stage in ProjectStage) == (
        _contract()["project_stages"]
    )


def test_web_action_allowlist_matches_runtime_contract() -> None:
    web_actions = (
        Path(__file__).resolve().parents[1]
        / "web"
        / "server"
        / "actions.js"
    ).read_text(encoding="utf-8")
    contract = _contract()

    # Evaluation is intentionally Runtime-only and has no browser action.
    for action in contract["business_actions"]:
        if action == "evaluate_director_plan":
            continue
        assert f"{action}:" in web_actions
