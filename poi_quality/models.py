"""Data contracts for POI data quality assessment."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

QualityDimension = Literal[
    "completeness",
    "validity",
    "consistency",
    "timeliness",
]

RuleStatus = Literal[
    "passed",
    "warning",
    "failed",
    "not_applicable",
]

QUALITY_DIMENSIONS: tuple[QualityDimension, ...] = (
    "completeness",
    "validity",
    "consistency",
    "timeliness",
)

# Optional geographic bounding box for Türkiye (min_lon, min_lat, max_lon, max_lat).
# Callers may pass this explicitly via QualityContext.expected_bounds when
# evaluating Türkiye-scoped datasets; general WGS84 validity does not depend on it.
TURKEY_GEOGRAPHIC_BOUNDS: tuple[float, float, float, float] = (25.5, 35.8, 44.9, 42.2)


class QualityModel(BaseModel):
    """Base model for quality assessment data contracts."""

    model_config = ConfigDict(extra="forbid")


class QualityContext(QualityModel):
    """External context and configurable thresholds for quality evaluation."""

    poi_type: str | None = None
    reference_time: datetime | None = None
    max_source_age_days: int | None = None
    warn_source_age_days: int | None = None
    max_retrieval_age_days: int | None = None
    expected_bounds: tuple[float, float, float, float] | None = None

    @field_validator("max_source_age_days", "warn_source_age_days", "max_retrieval_age_days")
    @classmethod
    def validate_non_negative_days(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("Age thresholds must be non-negative.")
        return value

    @field_validator("expected_bounds")
    @classmethod
    def validate_bounds(
        cls, value: tuple[float, float, float, float] | None
    ) -> tuple[float, float, float, float] | None:
        if value is None:
            return None
        min_lon, min_lat, max_lon, max_lat = value
        if not all(math.isfinite(coord) for coord in value):
            raise ValueError(
                "expected_bounds coordinates must be finite numbers (no NaN or inf)."
            )
        if not (-180.0 <= min_lon <= 180.0 and -180.0 <= max_lon <= 180.0):
            raise ValueError(
                "expected_bounds longitude values must be within [-180, 180]."
            )
        if not (-90.0 <= min_lat <= 90.0 and -90.0 <= max_lat <= 90.0):
            raise ValueError(
                "expected_bounds latitude values must be within [-90, 90]."
            )
        if min_lon >= max_lon or min_lat >= max_lat:
            raise ValueError(
                "expected_bounds must satisfy min_lon < max_lon and min_lat < max_lat."
            )
        return value


class RuleResult(QualityModel):
    """Outcome of evaluating one quality rule against one NormalizedRecord.

    Status semantics:
    - ``passed``: Rule applied and the record met the requirement.
    - ``warning``: Rule applied; a non-critical gap, soft anomaly, or
      unresolved ambiguity was observed.
    - ``failed``: Rule applied and a core structural, logical, or validity
      requirement was violated.
    - ``not_applicable``: Required input field or context was absent, so the
      rule was not penalized.
    """

    rule_id: str
    dimension: QualityDimension
    status: RuleStatus
    message: str
    fields: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class DimensionSummary(QualityModel):
    """Per-dimension count of rule outcomes."""

    dimension: QualityDimension
    passed: int = 0
    warning: int = 0
    failed: int = 0
    not_applicable: int = 0


class QualityAssessment(QualityModel):
    """Structured quality assessment result for one NormalizedRecord."""

    source_id: str
    capture_id: str
    source_record_id: str
    profile_name: str
    poi_type: str | None = None
    evaluated_at: datetime
    results: list[RuleResult] = Field(default_factory=list)
    dimension_summaries: dict[QualityDimension, DimensionSummary] = Field(
        default_factory=dict
    )

    @property
    def has_failures(self) -> bool:
        return any(result.status == "failed" for result in self.results)

    @property
    def has_warnings(self) -> bool:
        return any(result.status == "warning" for result in self.results)

    def results_for_dimension(self, dimension: QualityDimension) -> list[RuleResult]:
        return [result for result in self.results if result.dimension == dimension]
