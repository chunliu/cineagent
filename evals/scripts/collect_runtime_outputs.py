from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from domain_models import EvaluateDirectorPlanResponse
from evals.io import load_records, write_records
from evals.models import (
    DirectorPlanEvalRecord,
    RuntimeCollectionMetadata,
)

DEFAULT_DATASET = Path(
    "evals/datasets/director_plan_v1.jsonl"
)
DEFAULT_OUTPUT = Path(
    "evals/results/director_plan_v2-baseline.jsonl"
)
_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)
_SECRET_PATTERN = re.compile(
    r"(bearer\s+|api[_ -]?key|access[_ -]?key|"
    r"secret[_ -]?key|token=|signature=)",
    re.IGNORECASE,
)


class RuntimeInvocationError(RuntimeError):
    """A safe, redacted Runtime collection failure."""


def _runtime_url(endpoint: str) -> str:
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(
            "AGENTKIT_RUNTIME_ENDPOINT 必须是 HTTPS URL"
        )
    path = parsed.path.rstrip("/") + "/actions/invoke"
    return urlunsplit(
        (parsed.scheme, parsed.netloc, path, "", "")
    )


def _safe_error_message(value: object) -> str:
    text = str(value)[:1000]
    text = _URL_PATTERN.sub("[redacted-url]", text)
    text = _SECRET_PATTERN.sub("[redacted]", text)
    return text


def _decode_response(response: httpx.Response) -> dict[str, Any]:
    try:
        body: object = response.json()
        if isinstance(body, str):
            body = json.loads(body)
    except Exception as exc:
        raise RuntimeInvocationError(
            f"Runtime 返回非 JSON 响应，HTTP {response.status_code}"
        ) from exc

    if not response.is_success:
        detail = (
            body.get("detail")
            if isinstance(body, dict)
            else None
        )
        raise RuntimeInvocationError(
            _safe_error_message(
                f"Runtime HTTP {response.status_code}: {detail}"
            )
        )
    if not isinstance(body, dict):
        raise RuntimeInvocationError(
            "Runtime 响应不是 JSON Object"
        )
    return body


def invoke_record(
    client: httpx.Client,
    record: DirectorPlanEvalRecord,
    *,
    runtime_url: str,
    api_key: str,
    user_id: str,
    runtime_id: str | None,
    runtime_image: str | None,
) -> DirectorPlanEvalRecord:
    suffix = secrets.token_hex(4)
    session_id = (
        f"eval-v1-{record.sample_id}-{suffix}"
    )[:128]
    started = time.monotonic()
    collected_at = datetime.now(timezone.utc)
    metadata: RuntimeCollectionMetadata | None = None

    try:
        response = client.post(
            runtime_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "user_id": user_id,
                "session_id": session_id,
            },
            json=record.input.model_dump(mode="json"),
        )
        body = _decode_response(response)
        actual = EvaluateDirectorPlanResponse.model_validate(
            body
        )
        metadata = RuntimeCollectionMetadata(
            collected_at=collected_at,
            duration_ms=round(
                (time.monotonic() - started) * 1000
            ),
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_image=runtime_image,
        )
        return DirectorPlanEvalRecord.model_validate(
            {
                **record.model_dump(mode="python"),
                "actual_output": actual,
                "runtime_metadata": metadata,
                "collection_error": None,
            }
        )
    except Exception as exc:
        metadata = RuntimeCollectionMetadata(
            collected_at=collected_at,
            duration_ms=round(
                (time.monotonic() - started) * 1000
            ),
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_image=runtime_image,
        )
        return DirectorPlanEvalRecord.model_validate(
            {
                **record.model_dump(mode="python"),
                "actual_output": None,
                "runtime_metadata": metadata,
                "collection_error": _safe_error_message(exc),
            }
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Collect stateless DirectorPlan outputs from "
            "the deployed CineAgent Runtime"
        )
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
    )
    parser.add_argument(
        "--sample-id",
        action="append",
        default=[],
        help=(
            "Collect only this sample ID; repeat the option "
            "to select multiple samples"
        ),
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=240.0,
    )
    parser.add_argument(
        "--user-id",
        default="cineagent_eval_v2",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    endpoint = os.getenv(
        "AGENTKIT_RUNTIME_ENDPOINT",
        "",
    ).strip()
    api_key = os.getenv(
        "AGENTKIT_RUNTIME_API_KEY",
        "",
    ).strip()
    if not endpoint or not api_key:
        raise SystemExit(
            "需要配置 AGENTKIT_RUNTIME_ENDPOINT 和 "
            "AGENTKIT_RUNTIME_API_KEY"
        )
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit 必须大于 0")
    if not args.user_id or len(args.user_id) > 128:
        raise SystemExit("--user-id 长度必须为 1 到 128")

    source_records = load_records(args.dataset)
    existing: dict[str, DirectorPlanEvalRecord] = {}
    if args.output.exists() and not args.overwrite:
        existing = {
            record.sample_id: record
            for record in load_records(args.output)
        }

    records = [
        existing.get(record.sample_id, record)
        for record in source_records
    ]
    requested = set(args.sample_id)
    known = {record.sample_id for record in records}
    unknown = sorted(requested - known)
    if unknown:
        raise SystemExit(
            "未知 sample_id：" + ", ".join(unknown)
        )
    remaining = [
        index
        for index, record in enumerate(records)
        if (
            record.actual_output is None
            and (
                not requested
                or record.sample_id in requested
            )
        )
    ]
    if args.limit is not None:
        remaining = remaining[: args.limit]

    url = _runtime_url(endpoint)
    runtime_id = os.getenv("AGENTKIT_RUNTIME_ID") or None
    runtime_image = (
        os.getenv("CINEAGENT_RUNTIME_IMAGE") or None
    )
    with httpx.Client(
        timeout=httpx.Timeout(args.timeout_seconds)
    ) as client:
        for index in remaining:
            result = invoke_record(
                client,
                records[index],
                runtime_url=url,
                api_key=api_key,
                user_id=args.user_id,
                runtime_id=runtime_id,
                runtime_image=runtime_image,
            )
            records[index] = result
            write_records(args.output, records)
            metadata = result.runtime_metadata
            status = (
                "ok"
                if result.actual_output is not None
                else "error"
            )
            print(
                f"{result.sample_id}: {status}, "
                f"{metadata.duration_ms if metadata else 0} ms"
            )

    failures = [
        record.sample_id
        for record in records
        if record.collection_error
    ]
    completed = sum(
        record.actual_output is not None
        for record in records
    )
    print(
        json.dumps(
            {
                "records": len(records),
                "completed": completed,
                "failed": len(failures),
                "failed_sample_ids": failures,
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
