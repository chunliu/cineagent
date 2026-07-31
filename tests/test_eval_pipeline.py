import csv
import json
from pathlib import Path

import httpx
import pytest

from evals.evaluators import agentkit_hard_constraints
from evals.evaluators import agentkit_output_hygiene
from domain_models import EvaluateDirectorPlanResponse
from evals.evaluators.hard_constraints import (
    evaluate as evaluate_hard_constraints,
)
from evals.evaluators.agentkit_adapter import (
    evaluate_hard_constraints_fields,
    evaluate_output_hygiene_fields,
    parse_json_field,
)
from evals.evaluators.output_hygiene import (
    evaluate as evaluate_output_hygiene,
)
from evals.io import load_records, write_records
from evals.models import DirectorPlanEvalRecord
from evals.scripts.collect_runtime_outputs import (
    invoke_record,
)
from evals.scripts.export_agentkit_csv import export_csv
from evals.scripts.validate_dataset import validate

DATASET = Path(
    "evals/datasets/director_plan_v1.jsonl"
)


def evaluation_plan(sample_plan):
    payload = sample_plan.model_dump(mode="python")
    for shot in payload["shots"]:
        shot["storyboard_prompt"] += "，16:9画幅"
        shot["video_prompt"] += "，16:9画幅"
    return sample_plan.model_validate(payload)


def test_director_plan_dataset_is_balanced() -> None:
    records = load_records(DATASET)

    assert len(records) == 20
    assert len({record.sample_id for record in records}) == 20
    assert sum(record.locale == "zh-CN" for record in records) == 10
    assert sum(record.locale == "en" for record in records) == 10
    assert {
        record.scenario_type for record in records
    } == {
        "future_anomaly",
        "reflection_continuity",
        "warm_genre",
        "safety_rights",
        "constraint_conflict",
    }
    assert all(
        record.input.sample_id == record.sample_id
        for record in records
    )


def test_source_dataset_passes_local_validation() -> None:
    result = validate(DATASET, require_output=False)

    assert result["valid"] is True
    assert result["records"] == 20
    assert result["outputs"] == 0


def test_hard_constraints_evaluator_accepts_valid_plan(
    sample_plan,
) -> None:
    plan = evaluation_plan(sample_plan)

    result = evaluate_hard_constraints(
        {"plan": plan.model_dump(mode="json")},
        {
            "shot_count": 3,
            "total_duration": 30,
        },
    )

    assert result["passed"] is True
    assert result["score"] == 1.0


def test_output_hygiene_rejects_url(
    sample_plan,
) -> None:
    plan = evaluation_plan(sample_plan)
    payload = {
        "plan": plan.model_dump(mode="json"),
        "debug": "https://example.com/?token=secret",
    }

    result = evaluate_output_hygiene(payload, "zh-CN")

    assert result["passed"] is False
    assert "url" in result["reason"]
    assert "signed_url" in result["reason"]


def test_runtime_collector_validates_and_records_response(
    sample_plan,
) -> None:
    record = load_records(DATASET)[0]
    plan = evaluation_plan(sample_plan)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == (
            "Bearer runtime-secret"
        )
        assert request.headers["user_id"] == "cineagent_eval_v2"
        body = json.loads(request.content)
        assert body["action"] == "evaluate_director_plan"
        return httpx.Response(
            200,
            json=EvaluateDirectorPlanResponse(
                sample_id=record.sample_id,
                content_locale=record.locale,
                plan=plan,
            ).model_dump(mode="json"),
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:
        result = invoke_record(
            client,
            record,
            runtime_url="https://runtime.example.com/invoke",
            api_key="runtime-secret",
            user_id="cineagent_eval_v2",
            runtime_id="r-test",
            runtime_image="registry/cineagent:test",
        )

    assert result.actual_output is not None
    assert result.collection_error is None
    assert result.runtime_metadata is not None
    assert result.runtime_metadata.runtime_id == "r-test"
    assert result.runtime_metadata.session_id.startswith(
        f"eval-v1-{record.sample_id}-"
    )


def test_agentkit_adapter_decodes_string_fields(
    sample_plan,
) -> None:
    plan = evaluation_plan(sample_plan)
    actual_output = json.dumps(
        {
            "action": "evaluate_director_plan",
            "sample_id": "basic_zh_01",
            "content_locale": "zh-CN",
            "plan": plan.model_dump(mode="json"),
        },
        ensure_ascii=False,
    )
    reference_output = json.dumps(
        {
            "shot_count": 3,
            "total_duration": 30,
        }
    )
    dataset_fields = {
        "reference_output": reference_output,
        "locale": "zh-CN",
    }
    target_fields = {
        "actual_output": actual_output,
    }

    hard = evaluate_hard_constraints_fields(
        dataset_fields,
        target_fields,
    )
    hygiene = evaluate_output_hygiene_fields(
        dataset_fields,
        target_fields,
    )

    assert hard["passed"] is True
    assert hygiene["passed"] is True


def test_agentkit_adapter_rejects_non_object_json() -> None:
    with pytest.raises(
        ValueError,
        match="must decode to an object",
    ):
        parse_json_field(
            '["not", "an", "object"]',
            field_name="actual_output",
        )


def test_agentkit_hard_constraints_code_evaluator(
    monkeypatch,
    sample_plan,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_hard_constraints,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    plan = evaluation_plan(sample_plan)
    turn = {
        "evaluate_dataset_fields": {
            "reference_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "shot_count": 3,
                        "total_duration": 30,
                    }
                ),
            },
        },
        "evaluate_target_output_fields": {
            "actual_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "plan": plan.model_dump(mode="json"),
                    },
                    ensure_ascii=False,
                ),
            },
        },
        "ext": {},
    }

    result = agentkit_hard_constraints.exec_evaluation(
        turn
    )

    assert result.score == 1.0
    assert "passed" in result.reason


def test_agentkit_hard_constraints_scores_invalid_json_zero(
    monkeypatch,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_hard_constraints,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    turn = {
        "evaluate_dataset_fields": {
            "reference_output": {
                "content_type": "Text",
                "text": "{}",
            },
        },
        "evaluate_target_output_fields": {
            "actual_output": {
                "content_type": "Text",
                "text": "not-json",
            },
        },
        "ext": {},
    }

    result = agentkit_hard_constraints.exec_evaluation(
        turn
    )

    assert result.score == 0.0
    assert "valid JSON" in result.reason


def test_agentkit_hard_constraints_supports_offline_dataset_output(
    monkeypatch,
    sample_plan,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_hard_constraints,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    plan = evaluation_plan(sample_plan)
    turn = {
        "evaluate_dataset_fields": {
            "reference_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "shot_count": 3,
                        "total_duration": 30,
                    }
                ),
            },
            "actual_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "plan": plan.model_dump(mode="json"),
                    },
                    ensure_ascii=False,
                ),
            },
        },
        "evaluate_target_output_fields": {},
        "ext": {},
    }

    result = agentkit_hard_constraints.exec_evaluation(
        turn
    )

    assert result.score == 1.0
    assert "passed" in result.reason


def test_agentkit_output_hygiene_code_evaluator(
    monkeypatch,
    sample_plan,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_output_hygiene,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    plan = evaluation_plan(sample_plan)
    turn = {
        "evaluate_dataset_fields": {
            "locale": {
                "content_type": "Text",
                "text": "zh-CN",
            },
        },
        "evaluate_target_output_fields": {
            "actual_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "plan": plan.model_dump(mode="json"),
                    },
                    ensure_ascii=False,
                ),
            },
        },
        "ext": {},
    }

    result = agentkit_output_hygiene.exec_evaluation(
        turn
    )

    assert result.score == 1.0
    assert "passed" in result.reason


def test_agentkit_output_hygiene_rejects_url(
    monkeypatch,
    sample_plan,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_output_hygiene,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    plan = evaluation_plan(sample_plan)
    payload = {
        "plan": plan.model_dump(mode="json"),
        "debug_url": "https://example.com/?token=secret",
    }
    turn = {
        "evaluate_dataset_fields": {
            "locale": {
                "content_type": "Text",
                "text": "zh-CN",
            },
        },
        "evaluate_target_output_fields": {
            "actual_output": {
                "content_type": "Text",
                "text": json.dumps(
                    payload,
                    ensure_ascii=False,
                ),
            },
        },
        "ext": {},
    }

    result = agentkit_output_hygiene.exec_evaluation(
        turn
    )

    assert result.score == 0.0
    assert "url" in result.reason
    assert "signed_url" in result.reason


def test_agentkit_output_hygiene_supports_offline_dataset_output(
    monkeypatch,
    sample_plan,
) -> None:
    class FakeEvalOutput:
        def __init__(self, *, score, reason):
            self.score = score
            self.reason = reason

    monkeypatch.setattr(
        agentkit_output_hygiene,
        "EvalOutput",
        FakeEvalOutput,
        raising=False,
    )
    plan = evaluation_plan(sample_plan)
    turn = {
        "evaluate_dataset_fields": {
            "locale": {
                "content_type": "Text",
                "text": "zh-CN",
            },
            "actual_output": {
                "content_type": "Text",
                "text": json.dumps(
                    {
                        "plan": plan.model_dump(mode="json"),
                    },
                    ensure_ascii=False,
                ),
            },
        },
        "evaluate_target_output_fields": {},
        "ext": {},
    }

    result = agentkit_output_hygiene.exec_evaluation(
        turn
    )

    assert result.score == 1.0
    assert "passed" in result.reason


def test_runtime_collector_redacts_failure_details() -> None:
    record = load_records(DATASET)[0]

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            502,
            json={
                "detail": (
                    "failed at https://private.example.com/"
                    "?token=secret"
                )
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler)
    ) as client:
        result = invoke_record(
            client,
            record,
            runtime_url="https://runtime.example.com/invoke",
            api_key="runtime-secret",
            user_id="cineagent_eval_v2",
            runtime_id=None,
            runtime_image=None,
        )

    assert result.actual_output is None
    assert result.collection_error is not None
    assert "private.example.com" not in result.collection_error
    assert "secret" not in result.collection_error
    assert "[redacted-url]" in result.collection_error


def test_agentkit_csv_export_serializes_object_columns(
    tmp_path,
    sample_plan,
) -> None:
    source_record = load_records(DATASET)[0]
    actual = EvaluateDirectorPlanResponse(
        sample_id=source_record.sample_id,
        content_locale=source_record.locale,
        plan=evaluation_plan(sample_plan),
    )
    record = DirectorPlanEvalRecord.model_validate(
        {
            **source_record.model_dump(mode="python"),
            "actual_output": actual,
        }
    )
    source = tmp_path / "result.jsonl"
    target = tmp_path / "agentkit.csv"
    write_records(source, [record])

    assert export_csv(source, target) == 1
    assert b"\r\n" not in target.read_bytes()

    with target.open(
        encoding="utf-8",
        newline="",
    ) as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert "runtime_metadata" not in rows[0]
    assert json.loads(rows[0]["input"])["action"] == (
        "evaluate_director_plan"
    )
    assert json.loads(rows[0]["input"])["response_locale"] == (
        source_record.locale
    )
    assert json.loads(rows[0]["actual_output"])["plan"][
        "shots"
    ][0]["shot_id"] == "shot_1"
