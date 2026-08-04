#!/usr/bin/env python3
"""Verify that an exported APIG Route disables custom route timeout."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _timeout_settings(value: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(value, dict):
        setting = value.get("TimeoutSetting")
        if isinstance(setting, dict):
            found.append(setting)
        for child in value.values():
            found.extend(_timeout_settings(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_timeout_settings(child))
    return found


def verify_route_payload(payload: Any) -> list[str]:
    settings = _timeout_settings(payload)
    if not settings:
        return [
            "Route JSON does not contain AdvancedSetting.TimeoutSetting; "
            "refusing to assume a safe default"
        ]

    errors: list[str] = []
    for index, setting in enumerate(settings, start=1):
        if setting.get("Enable") is not False:
            errors.append(
                f"TimeoutSetting #{index} must set Enable=false"
            )
    return errors


def select_named_route(payload: Any, route_name: str) -> Any:
    """Return one route from common APIG list response shapes."""
    candidates: Any = payload
    if isinstance(payload, dict):
        data = payload.get("data", payload.get("Data", payload))
        if isinstance(data, dict):
            candidates = data.get("routes", data.get("Routes", data))

    if not isinstance(candidates, list):
        raise ValueError("Route list JSON does not contain data.routes")

    matches = [
        route
        for route in candidates
        if isinstance(route, dict)
        and route.get("name", route.get("Name")) == route_name
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one route named {route_name!r}, found {len(matches)}"
        )
    return matches[0]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Fail unless APIG Route JSON explicitly disables its custom timeout."
        )
    )
    parser.add_argument(
        "json_file",
        nargs="?",
        help="route JSON file; omit to read JSON from stdin",
    )
    parser.add_argument(
        "--route-name",
        help="select exactly one named route from a data.routes list response",
    )
    args = parser.parse_args()

    try:
        raw = (
            Path(args.json_file).read_text(encoding="utf-8")
            if args.json_file
            else sys.stdin.read()
        )
        payload = json.loads(raw)
        if args.route_name:
            payload = select_named_route(payload, args.route_name)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"APIG timeout verification failed: invalid JSON: {exc}", file=sys.stderr)
        return 2

    errors = verify_route_payload(payload)
    if errors:
        for error in errors:
            print(f"APIG timeout verification failed: {error}", file=sys.stderr)
        return 1

    print("APIG timeout verification passed: custom route timeout is disabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
