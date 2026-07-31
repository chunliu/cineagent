from __future__ import annotations

from typing import Any

from domain_models import SupportedLocale


MESSAGES: dict[str, dict[SupportedLocale, str]] = {
    "INVALID_HEADER": {
        SupportedLocale.ZH_CN: "缺少或无效的请求头：{name}",
        SupportedLocale.EN: "Missing or invalid request header: {name}",
    },
    "PROJECT_FORBIDDEN": {
        SupportedLocale.ZH_CN: "当前用户无权访问该项目",
        SupportedLocale.EN: "You do not have access to this project.",
    },
    "PROJECT_NOT_FOUND": {
        SupportedLocale.ZH_CN: "项目不存在",
        SupportedLocale.EN: "Project not found.",
    },
    "PROJECT_CONFLICT": {
        SupportedLocale.ZH_CN: "项目 ID 已存在",
        SupportedLocale.EN: "The project ID already exists.",
    },
    "VALIDATION_ERROR": {
        SupportedLocale.ZH_CN: "请求参数校验失败：{location}",
        SupportedLocale.EN: "Request validation failed: {location}",
    },
    "WORKFLOW_CONFLICT": {
        SupportedLocale.ZH_CN: (
            "当前项目阶段、任务状态或外部产物不允许执行该操作；"
            "请先调用 get_project 查看 allowed_actions"
        ),
        SupportedLocale.EN: (
            "This action is not allowed for the current project stage, "
            "task state, or external assets. Call get_project and check "
            "allowed_actions first."
        ),
    },
    "BAD_REQUEST": {
        SupportedLocale.ZH_CN: "请求无法执行",
        SupportedLocale.EN: "The request could not be completed.",
    },
}


def coerce_locale(value: Any) -> SupportedLocale:
    try:
        return SupportedLocale(value)
    except (TypeError, ValueError):
        return SupportedLocale.ZH_CN


def message(
    code: str,
    locale: SupportedLocale,
    **values: str,
) -> str:
    template = MESSAGES[code][locale]
    return template.format(**values)


def error_detail(
    code: str,
    locale: SupportedLocale,
    **values: str,
) -> dict[str, str]:
    return {
        "code": code,
        "message": message(code, locale, **values),
    }
