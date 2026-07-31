from __future__ import annotations

import json
import logging
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode


SENSITIVE_FIELD_FRAGMENTS = (
    "api_key",
    "access_key",
    "secret",
    "token",
    "authorization",
    "signed_url",
    "video_url",
    "last_frame_url",
)


def configure_cli_logging() -> None:
    level_name = os.getenv("LOGGING_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(message)s",
    )
    logging.getLogger("tos").setLevel(logging.WARNING)


def _validate_field_name(name: str) -> None:
    normalized = name.lower()
    if any(
        fragment in normalized
        for fragment in SENSITIVE_FIELD_FRAGMENTS
    ):
        raise ValueError(
            f"观测字段名称疑似包含敏感信息：{name}"
        )


def _safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= 1000 else value[:997] + "..."
    if isinstance(value, (list, tuple, set)):
        return [_safe_value(item) for item in value]
    if isinstance(value, dict):
        safe: dict[str, Any] = {}
        for key, item in value.items():
            _validate_field_name(str(key))
            safe[str(key)] = _safe_value(item)
        return safe
    return _safe_value(str(value))


def safe_fields(fields: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, value in fields.items():
        _validate_field_name(name)
        result[name] = _safe_value(value)
    return result


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **safe_fields(fields),
    }
    logger.log(
        level,
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )


@contextmanager
def observed_operation(
    name: str,
    **fields: Any,
) -> Iterator[trace.Span]:
    attributes = safe_fields(fields)
    tracer = trace.get_tracer("cineagent")
    with tracer.start_as_current_span(
        name,
        attributes={
            f"cineagentv2.{key}": (
                value
                if isinstance(value, (bool, int, float, str))
                else json.dumps(value, ensure_ascii=False)
            )
            for key, value in attributes.items()
            if value is not None
        },
    ) as span:
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(
                Status(StatusCode.ERROR, str(exc)[:500])
            )
            raise
        else:
            span.set_status(Status(StatusCode.OK))
