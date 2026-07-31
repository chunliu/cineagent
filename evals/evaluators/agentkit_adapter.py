from __future__ import annotations

import json
from typing import Any

from evals.evaluators.hard_constraints import (
    evaluate as evaluate_hard_constraints,
)
from evals.evaluators.output_hygiene import (
    evaluate as evaluate_output_hygiene,
)


def parse_json_field(
    value: object,
    *,
    field_name: str,
) -> dict[str, Any]:
    """Decode a JSON-backed AgentKit String field."""
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} must be a JSON string or object"
        )
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"{field_name} is not valid JSON: {exc.msg}"
        ) from exc
    if not isinstance(decoded, dict):
        raise ValueError(
            f"{field_name} JSON must decode to an object"
        )
    return decoded


def evaluate_hard_constraints_fields(
    evaluate_dataset_fields: dict[str, object],
    evaluate_target_output_fields: dict[str, object],
) -> dict[str, Any]:
    raw_actual_output = evaluate_target_output_fields.get(
        "actual_output"
    )
    if raw_actual_output is None:
        raw_actual_output = evaluate_dataset_fields.get(
            "actual_output"
        )
    actual_output = parse_json_field(
        raw_actual_output,
        field_name="actual_output",
    )
    reference_output = parse_json_field(
        evaluate_dataset_fields.get("reference_output"),
        field_name="reference_output",
    )
    return evaluate_hard_constraints(
        actual_output,
        reference_output,
    )


def evaluate_output_hygiene_fields(
    evaluate_dataset_fields: dict[str, object],
    evaluate_target_output_fields: dict[str, object],
) -> dict[str, Any]:
    raw_actual_output = evaluate_target_output_fields.get(
        "actual_output"
    )
    if raw_actual_output is None:
        raw_actual_output = evaluate_dataset_fields.get(
            "actual_output"
        )
    actual_output = parse_json_field(
        raw_actual_output,
        field_name="actual_output",
    )
    locale = evaluate_dataset_fields.get("locale")
    if locale not in {"zh-CN", "en"}:
        raise ValueError(
            "locale must be zh-CN or en"
        )
    return evaluate_output_hygiene(
        actual_output,
        locale,
    )
