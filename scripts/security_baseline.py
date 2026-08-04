#!/usr/bin/env python3
"""Fail closed when the repository contains common release-safety hazards."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DEPENDENCIES = {
    "agentkit-sdk-python": "0.8.1",
    "joserfc": "1.7.4",
    "veadk-python": "1.0.9",
}
FORBIDDEN_TRACKED_PATHS = {
    ".env",
    "agentkit.yaml",
    "docs/deployment-record.md",
    "docs/e2e-validation.md",
    "web/.env.local",
}
SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Volcengine access key": re.compile(r"\bAKLT[A-Za-z0-9]{12,}\b"),
    "populated runtime API key": re.compile(
        r"(?im)^\s*runtime_apikey\s*:\s*['\"]?[^'\"\s#]{12,}"
    ),
    "long bearer token": re.compile(
        r"(?i)\bAuthorization\s*:\s*Bearer\s+[A-Za-z0-9._~-]{24,}"
    ),
}


def _git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout


def _tracked_files() -> list[str]:
    return [
        item.decode("utf-8")
        for item in _git("ls-files", "-z").split(b"\0")
        if item
    ]


def _is_forbidden_tracked(path: str) -> bool:
    if path in FORBIDDEN_TRACKED_PATHS:
        return True
    name = Path(path).name
    if name.startswith(".env.") and name != ".env.example":
        return True
    return path.startswith("docs/_private/")


def _scan_text(label: str, text: str) -> list[str]:
    return [
        f"{label}: detected {name}"
        for name, pattern in SECRET_PATTERNS.items()
        if pattern.search(text)
    ]


def _scan_tracked_files(paths: list[str]) -> list[str]:
    findings: list[str] = []
    for relative in paths:
        path = ROOT / relative
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        findings.extend(_scan_text(relative, text))
    return findings


def _scan_extra_paths(paths: list[str]) -> list[str]:
    findings: list[str] = []
    for raw_path in paths:
        path = (ROOT / raw_path).resolve()
        candidates = path.rglob("*") if path.is_dir() else [path]
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                text = candidate.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            try:
                label = str(candidate.relative_to(ROOT))
            except ValueError:
                label = str(candidate)
            findings.extend(_scan_text(label, text))
    return findings


def _dependency_findings() -> list[str]:
    findings: list[str] = []
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    dependencies = project["project"]["dependencies"]
    requirements = (ROOT / "requirements.txt").read_text().splitlines()
    lock = (ROOT / "uv.lock").read_text()

    for package, version in EXPECTED_DEPENDENCIES.items():
        exact = f"{package}=={version}"
        if exact not in dependencies:
            findings.append(f"pyproject.toml: expected {exact}")
        if exact not in requirements:
            findings.append(f"requirements.txt: expected {exact}")
        lock_pattern = re.compile(
            rf'name = "{re.escape(package)}"\nversion = "{re.escape(version)}"'
        )
        if not lock_pattern.search(lock):
            findings.append(f"uv.lock: expected {package} {version}")
    return findings


def _history_findings() -> list[str]:
    """Scan textual patches without printing any matched secret value."""
    history = _git("log", "--all", "--format=commit:%H", "-p").decode(
        "utf-8", errors="ignore"
    )
    findings: list[str] = []
    current_commit = "unknown"
    chunks = re.split(r"(?m)^commit:([0-9a-f]{40})$", history)
    for index in range(1, len(chunks), 2):
        current_commit = chunks[index]
        patch = chunks[index + 1]
        matched = [
            name
            for name, pattern in SECRET_PATTERNS.items()
            if pattern.search(patch)
        ]
        for name in matched:
            findings.append(
                f"git history {current_commit[:12]}: detected {name}"
            )
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate CineAgent public-release security baseline."
    )
    parser.add_argument(
        "--include-history",
        action="store_true",
        help="also inspect Git patches for high-confidence secret patterns",
    )
    parser.add_argument(
        "--scan-path",
        action="append",
        default=[],
        help="also scan a generated file or directory; may be repeated",
    )
    args = parser.parse_args()

    tracked = _tracked_files()
    findings = [
        f"tracked forbidden path: {path}"
        for path in tracked
        if _is_forbidden_tracked(path)
    ]
    findings.extend(_scan_tracked_files(tracked))
    findings.extend(_scan_extra_paths(args.scan_path))
    findings.extend(_dependency_findings())
    if args.include_history:
        findings.extend(_history_findings())

    if findings:
        print("Security baseline failed:", file=sys.stderr)
        for finding in sorted(set(findings)):
            print(f"- {finding}", file=sys.stderr)
        return 1

    scope = "tracked files and Git history" if args.include_history else "tracked files"
    print(f"Security baseline passed: {scope}; dependency pins verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
