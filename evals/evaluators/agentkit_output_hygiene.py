def exec_evaluation(turn):
    """AgentKit Code Evaluator: output hygiene and locale."""
    import json

    forbidden_terms = {
        "markdown_fence": ("```",),
        "credential_name": (
            "api_key",
            "api-key",
            "api key",
            "apikey",
            "access_key",
            "access-key",
            "access key",
            "accesskey",
            "secret_key",
            "secret-key",
            "secret key",
            "secretkey",
            "authorization:",
            '"authorization":',
            "bearer ",
        ),
        "signed_url": (
            "x-tos-signature",
            "x-tos-credential",
            "x-tos-security-token",
            "signature=",
            "token=",
        ),
        "retrieval_process": (
            "load_knowledgebase",
            "load_memory",
            "知识库检索",
            "记忆检索",
            "memory retrieval",
            "knowledge retrieval",
        ),
    }
    natural_language_fields = (
        "scene_description",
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

    def contains_cjk(value):
        return any(
            0x3400 <= ord(character) <= 0x9FFF
            for character in value
        )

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
            "Missing actual_output text or locale text field."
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
    locale = read_text(dataset_fields, "locale")
    if actual_text is None or locale is None:
        return fail(
            "Missing actual_output text or locale text field."
        )
    locale = locale.strip()

    if locale not in ("zh-CN", "en"):
        return fail("locale must be zh-CN or en.")

    try:
        actual_output = json.loads(actual_text)
    except (TypeError, json.JSONDecodeError):
        return fail("actual_output is not valid JSON.")
    if not isinstance(actual_output, dict):
        return fail("actual_output JSON must be an object.")

    serialized = json.dumps(
        actual_output,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    normalized = serialized.lower()
    failures = [
        name
        for name, terms in forbidden_terms.items()
        if any(term in normalized for term in terms)
    ]
    if "http://" in normalized or "https://" in normalized:
        failures.append("url")

    plan = actual_output.get("plan", actual_output)
    if not isinstance(plan, dict):
        failures.append("invalid_plan")
        language_values = []
    else:
        synopsis = plan.get("synopsis")
        shots = plan.get("shots")
        language_values = (
            [synopsis]
            if isinstance(synopsis, str)
            else []
        )
        if not isinstance(synopsis, str) or not synopsis.strip():
            failures.append("missing_synopsis")
        if not isinstance(shots, list):
            failures.append("invalid_shots")
        else:
            for shot in shots:
                if not isinstance(shot, dict):
                    failures.append("invalid_shot")
                    continue
                for field in natural_language_fields:
                    value = shot.get(field)
                    if isinstance(value, str):
                        language_values.append(value)
                    else:
                        failures.append(
                            "missing_language_field:" + field
                        )

    if locale == "en":
        if any(
            contains_cjk(value)
            for value in language_values
        ):
            failures.append("english_output_contains_cjk")
    elif not language_values or not all(
        contains_cjk(value)
        for value in language_values
    ):
        failures.append("chinese_output_missing_cjk")

    failures = list(dict.fromkeys(failures))
    if failures:
        return fail(
            "Failed checks: " + ", ".join(failures[:12])
        )
    return EvalOutput(
        score=1.0,
        reason="Output hygiene and locale checks passed.",
    )
