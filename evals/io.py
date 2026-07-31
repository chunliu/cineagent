from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from evals.models import DirectorPlanEvalRecord


def load_records(
    path: str | Path,
) -> list[DirectorPlanEvalRecord]:
    source = Path(path)
    records: list[DirectorPlanEvalRecord] = []
    for line_number, raw_line in enumerate(
        source.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not raw_line.strip():
            continue
        try:
            payload = json.loads(raw_line)
            records.append(
                DirectorPlanEvalRecord.model_validate(payload)
            )
        except Exception as exc:
            raise ValueError(
                f"{source}:{line_number}: {exc}"
            ) from exc
    return records


def write_records(
    path: str | Path,
    records: Iterable[DirectorPlanEvalRecord],
) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(
                    record.model_dump_json(exclude_none=True)
                )
                handle.write("\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
