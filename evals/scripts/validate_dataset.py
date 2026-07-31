from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from evals.evaluators.hard_constraints import (
    evaluate as evaluate_hard_constraints,
)
from evals.evaluators.output_hygiene import (
    evaluate as evaluate_output_hygiene,
)
from evals.io import load_records

DEFAULT_DATASET = Path(
    "evals/datasets/director_plan_v1.jsonl"
)
_SECRET_PATTERN = re.compile(
    r"(x-tos-signature|x-tos-credential|"
    r"x-tos-security-token|bearer\s+[a-z0-9._-]+|"
    r"(?:api|access|secret)[_-]?key\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def validate(
    path: Path,
    *,
    require_output: bool,
) -> dict:
    records = load_records(path)
    errors: list[str] = []
    sample_ids = [record.sample_id for record in records]
    duplicates = sorted(
        sample_id
        for sample_id, count in Counter(
            sample_ids
        ).items()
        if count > 1
    )
    if duplicates:
        errors.append(f"duplicate sample IDs: {duplicates}")

    locales = Counter(record.locale for record in records)
    scenarios = Counter(
        record.scenario_type for record in records
    )
    if len(records) != 20:
        errors.append(f"expected 20 records, got {len(records)}")
    if locales != {"zh-CN": 10, "en": 10}:
        errors.append(f"unexpected locale counts: {locales}")
    if set(scenarios.values()) != {4} or len(scenarios) != 5:
        errors.append(
            f"unexpected scenario counts: {scenarios}"
        )

    outputs = 0
    for record in records:
        if record.collection_error:
            errors.append(
                f"{record.sample_id}: collection_error="
                f"{record.collection_error}"
            )
        if record.actual_output is None:
            if require_output:
                errors.append(
                    f"{record.sample_id}: missing actual_output"
                )
            continue
        outputs += 1
        actual = record.actual_output.model_dump(mode="json")
        hard = evaluate_hard_constraints(
            actual,
            record.reference_output.model_dump(
                mode="json"
            ),
        )
        hygiene = evaluate_output_hygiene(
            actual,
            record.locale,
        )
        if not hard["passed"]:
            errors.append(
                f"{record.sample_id}: {hard['reason']}"
            )
        if not hygiene["passed"]:
            errors.append(
                f"{record.sample_id}: {hygiene['reason']}"
            )

    serialized = path.read_text(encoding="utf-8")
    if _SECRET_PATTERN.search(serialized):
        errors.append(
            "dataset contains a credential or signed URL pattern"
        )

    return {
        "valid": not errors,
        "records": len(records),
        "outputs": outputs,
        "locales": dict(locales),
        "scenarios": dict(scenarios),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a CineAgent evaluation JSONL file"
    )
    parser.add_argument(
        "path",
        type=Path,
        nargs="?",
        default=DEFAULT_DATASET,
    )
    parser.add_argument(
        "--require-output",
        action="store_true",
    )
    args = parser.parse_args()
    result = validate(
        args.path,
        require_output=args.require_output,
    )
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
