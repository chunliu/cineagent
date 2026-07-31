from __future__ import annotations

import json
import re
from typing import Any

from domain_models import DirectorPlan

_CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")
_URL_PATTERN = re.compile(r"https?://", re.IGNORECASE)
_FORBIDDEN_PATTERNS = {
    "markdown_fence": re.compile(r"```"),
    "credential_name": re.compile(
        r"(api[_ -]?key|access[_ -]?key|secret[_ -]?key|"
        r"authorization\s*:|bearer\s+)",
        re.IGNORECASE,
    ),
    "signed_url": re.compile(
        r"(x-tos-signature|x-tos-credential|"
        r"x-tos-security-token|signature=|token=)",
        re.IGNORECASE,
    ),
    "retrieval_process": re.compile(
        r"(load_knowledgebase|load_memory|知识库检索|"
        r"记忆检索|memory retrieval|knowledge retrieval)",
        re.IGNORECASE,
    ),
}


def _natural_language_values(plan: DirectorPlan) -> list[str]:
    values = [plan.synopsis]
    for shot in plan.shots:
        values.extend(
            [
                shot.scene_description,
                shot.character_description,
                shot.action,
                shot.shot_size,
                shot.camera_angle,
                shot.camera_movement,
                shot.lighting,
                shot.continuity_notes,
                shot.storyboard_prompt,
                shot.video_prompt,
            ]
        )
    return values


def evaluate(
    actual_output: dict[str, Any],
    locale: str,
) -> dict[str, Any]:
    try:
        plan = DirectorPlan.model_validate(
            actual_output.get("plan", actual_output)
        )
    except Exception as exc:
        return {
            "passed": False,
            "score": 0.0,
            "reason": f"DirectorPlan validation failed: {exc}",
        }

    serialized = json.dumps(
        actual_output,
        ensure_ascii=False,
    )
    failures = [
        name
        for name, pattern in _FORBIDDEN_PATTERNS.items()
        if pattern.search(serialized)
    ]
    if _URL_PATTERN.search(serialized):
        failures.append("url")

    language_values = _natural_language_values(plan)
    if locale == "en":
        if any(
            _CJK_PATTERN.search(value)
            for value in language_values
        ):
            failures.append("english_output_contains_cjk")
    elif not all(
        _CJK_PATTERN.search(value)
        for value in language_values
    ):
        failures.append("chinese_output_missing_cjk")

    passed = not failures
    return {
        "passed": passed,
        "score": 1.0 if passed else 0.0,
        "reason": (
            "Output hygiene and locale checks passed."
            if passed
            else "Failed checks: " + ", ".join(failures)
        ),
    }
