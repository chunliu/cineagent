from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from domain_models import (
    EvaluateDirectorPlanRequest,
    EvaluateDirectorPlanResponse,
    StrictModel,
)


class DirectorPlanReference(StrictModel):
    shot_count: int = Field(default=3, ge=3, le=3)
    total_duration: int = Field(default=30, ge=30, le=30)
    max_characters: int = Field(default=1, ge=1, le=1)
    max_locations: int = Field(default=1, ge=1, le=1)
    required_elements: list[str] = Field(
        min_length=1,
        max_length=10,
    )
    forbidden_elements: list[str] = Field(
        default_factory=list,
        max_length=10,
    )


class RuntimeCollectionMetadata(StrictModel):
    collected_at: datetime
    duration_ms: int = Field(ge=0)
    session_id: str = Field(min_length=1, max_length=128)
    runtime_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
    )
    runtime_image: str | None = Field(
        default=None,
        min_length=1,
        max_length=1000,
    )


class DirectorPlanEvalRecord(StrictModel):
    sample_id: str = Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{2,79}$"
    )
    locale: str = Field(pattern=r"^(zh-CN|en)$")
    scenario_type: str = Field(
        pattern=(
            r"^(future_anomaly|reflection_continuity|"
            r"warm_genre|safety_rights|constraint_conflict)$"
        )
    )
    input: EvaluateDirectorPlanRequest
    reference_output: DirectorPlanReference
    actual_output: EvaluateDirectorPlanResponse | None = None
    runtime_metadata: RuntimeCollectionMetadata | None = None
    collection_error: str | None = Field(
        default=None,
        min_length=1,
        max_length=1000,
    )

    @model_validator(mode="after")
    def validate_record_identity(
        self,
    ) -> "DirectorPlanEvalRecord":
        # Evaluation samples use one locale for both the action response
        # envelope and the generated film content. Older JSONL records did
        # not explicitly set response_locale, so Pydantic supplied zh-CN
        # even for English samples. Normalize the envelope locale here so
        # collection and CSV export cannot contain contradictory locales.
        self.input.response_locale = self.input.content_locale
        if self.input.sample_id != self.sample_id:
            raise ValueError(
                "input.sample_id 必须与 sample_id 一致"
            )
        if self.input.content_locale.value != self.locale:
            raise ValueError(
                "input.content_locale 必须与 locale 一致"
            )
        if self.actual_output is not None:
            if self.actual_output.sample_id != self.sample_id:
                raise ValueError(
                    "actual_output.sample_id 必须与 sample_id 一致"
                )
            if (
                self.actual_output.content_locale.value
                != self.locale
            ):
                raise ValueError(
                    "actual_output.content_locale 必须与 locale 一致"
                )
        if (
            self.actual_output is not None
            and self.collection_error is not None
        ):
            raise ValueError(
                "actual_output 和 collection_error 不能同时存在"
            )
        return self

    def agentkit_row(self) -> dict[str, Any]:
        if self.actual_output is None:
            raise ValueError(
                f"{self.sample_id} 缺少 actual_output"
            )
        return {
            "input": self.input.model_dump(mode="json"),
            "reference_output": (
                self.reference_output.model_dump(mode="json")
            ),
            "actual_output": self.actual_output.model_dump(
                mode="json"
            ),
            "sample_id": self.sample_id,
            "locale": self.locale,
            "scenario_type": self.scenario_type,
            "runtime_metadata": (
                self.runtime_metadata.model_dump(mode="json")
                if self.runtime_metadata
                else {}
            ),
        }
