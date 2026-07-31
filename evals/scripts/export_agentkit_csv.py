from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from evals.io import load_records

DEFAULT_INPUT = Path(
    "evals/results/director_plan_v1-baseline.jsonl"
)
DEFAULT_OUTPUT = Path(
    "evals/results/director_plan_v1-agentkit.csv"
)
FIELD_NAMES = [
    "input",
    "reference_output",
    "actual_output",
    "sample_id",
    "locale",
    "scenario_type",
]


def export_csv(source: Path, target: Path) -> int:
    records = load_records(source)
    rows = [record.agentkit_row() for record in records]
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    try:
        with temporary.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=FIELD_NAMES,
                lineterminator="\n",
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        field: (
                            json.dumps(
                                row[field],
                                ensure_ascii=False,
                                separators=(",", ":"),
                            )
                            if isinstance(
                                row[field],
                                (dict, list),
                            )
                            else row[field]
                        )
                        for field in FIELD_NAMES
                    }
                )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export collected CineAgent evaluations as "
            "an AgentKit-compatible UTF-8 CSV"
        )
    )
    parser.add_argument(
        "source",
        type=Path,
        nargs="?",
        default=DEFAULT_INPUT,
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
    )
    args = parser.parse_args()
    count = export_csv(args.source, args.output)
    print(
        json.dumps(
            {
                "records": count,
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
