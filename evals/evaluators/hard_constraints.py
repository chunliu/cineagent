from __future__ import annotations

from typing import Any

from domain_models import DirectorPlan


def evaluate(
    actual_output: dict[str, Any],
    reference_output: dict[str, Any],
) -> dict[str, Any]:
    reasons: list[str] = []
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

    expected_shots = reference_output.get("shot_count", 3)
    expected_duration = reference_output.get(
        "total_duration",
        30,
    )
    actual_duration = sum(
        shot.duration_seconds for shot in plan.shots
    )
    if len(plan.shots) != expected_shots:
        reasons.append(
            f"shot_count={len(plan.shots)}, "
            f"expected={expected_shots}"
        )
    if actual_duration != expected_duration:
        reasons.append(
            f"duration={actual_duration}, "
            f"expected={expected_duration}"
        )

    for shot in plan.shots:
        missing_ratio = [
            field
            for field, value in (
                ("storyboard_prompt", shot.storyboard_prompt),
                ("video_prompt", shot.video_prompt),
            )
            if "16:9" not in value
        ]
        if missing_ratio:
            reasons.append(
                f"{shot.shot_id} missing 16:9 in "
                + ", ".join(missing_ratio)
            )

    passed = not reasons
    return {
        "passed": passed,
        "score": 1.0 if passed else 0.0,
        "reason": (
            "All DirectorPlan hard constraints passed."
            if passed
            else "; ".join(reasons)
        ),
    }
