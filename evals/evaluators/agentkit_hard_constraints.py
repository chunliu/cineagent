def exec_evaluation(turn):
    """AgentKit Code Evaluator: CineAgent hard constraints."""
    import json

    required_shot_text_fields = (
        "shot_id",
        "location_id",
        "scene_description",
        "character_id",
        "character_description",
        "action",
        "shot_size",
        "camera_angle",
        "camera_movement",
        "lighting",
        "continuity_notes",
        "storyboard_prompt",
        "video_prompt",
    )

    def fail(reason):
        return EvalOutput(score=0.0, reason=reason)

    def read_text(fields, field_name):
        if not isinstance(fields, dict):
            return None
        value = fields.get(field_name)
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            text = value.get("text")
            if isinstance(text, str):
                return text
        return None

    if not isinstance(turn, dict):
        return fail(
            "Missing actual_output or reference_output text field."
        )
    dataset_fields = turn.get("evaluate_dataset_fields", {})
    target_fields = turn.get(
        "evaluate_target_output_fields",
        {},
    )
    actual_text = read_text(target_fields, "actual_output")
    if actual_text is None:
        actual_text = read_text(
            dataset_fields,
            "actual_output",
        )
    reference_text = read_text(
        dataset_fields,
        "reference_output",
    )
    if actual_text is None or reference_text is None:
        return fail(
            "Missing actual_output or reference_output text field."
        )

    try:
        actual_output = json.loads(actual_text)
        reference_output = json.loads(reference_text)
    except (TypeError, json.JSONDecodeError):
        return fail(
            "actual_output or reference_output is not valid JSON."
        )

    if not isinstance(actual_output, dict):
        return fail("actual_output JSON must be an object.")
    if not isinstance(reference_output, dict):
        return fail("reference_output JSON must be an object.")

    plan = actual_output.get("plan", actual_output)
    if not isinstance(plan, dict):
        return fail("DirectorPlan must be an object.")
    if not isinstance(plan.get("synopsis"), str):
        return fail("DirectorPlan synopsis must be a string.")
    if not plan["synopsis"].strip():
        return fail("DirectorPlan synopsis must not be empty.")

    shots = plan.get("shots")
    if not isinstance(shots, list):
        return fail("DirectorPlan shots must be an array.")

    expected_shots = reference_output.get("shot_count", 3)
    expected_duration = reference_output.get(
        "total_duration",
        30,
    )
    reasons = []
    if len(shots) != expected_shots:
        reasons.append(
            "shot_count="
            + str(len(shots))
            + ", expected="
            + str(expected_shots)
        )

    actual_duration = 0
    shot_ids = []
    for index, shot in enumerate(shots, start=1):
        label = "shot_" + str(index)
        if not isinstance(shot, dict):
            reasons.append(label + " must be an object")
            continue

        duration = shot.get("duration_seconds")
        if (
            not isinstance(duration, int)
            or isinstance(duration, bool)
            or duration <= 0
        ):
            reasons.append(
                label + " duration_seconds must be a positive int"
            )
        else:
            actual_duration += duration

        for field in required_shot_text_fields:
            value = shot.get(field)
            if not isinstance(value, str) or not value.strip():
                reasons.append(
                    label + " missing non-empty " + field
                )

        shot_id = shot.get("shot_id")
        if isinstance(shot_id, str):
            shot_ids.append(shot_id)

        for prompt_field in (
            "storyboard_prompt",
            "video_prompt",
        ):
            value = shot.get(prompt_field)
            if isinstance(value, str) and "16:9" not in value:
                reasons.append(
                    label + " missing 16:9 in " + prompt_field
                )

    if actual_duration != expected_duration:
        reasons.append(
            "duration="
            + str(actual_duration)
            + ", expected="
            + str(expected_duration)
        )

    expected_ids = [
        "shot_" + str(index)
        for index in range(1, expected_shots + 1)
    ]
    if shot_ids != expected_ids:
        reasons.append(
            "shot_ids="
            + str(shot_ids)
            + ", expected="
            + str(expected_ids)
        )

    if reasons:
        return fail("; ".join(reasons[:12]))
    return EvalOutput(
        score=1.0,
        reason="All CineAgent DirectorPlan hard constraints passed.",
    )
