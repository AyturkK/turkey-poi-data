"""Profile composition and orchestration service for POI quality assessment."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from poi_normalization.models import NormalizedRecord
from poi_quality.models import (
    QUALITY_DIMENSIONS,
    DimensionSummary,
    QualityAssessment,
    QualityContext,
    QualityDimension,
    RuleResult,
)
from poi_quality.protocols import QualityRule
from poi_quality.rules import (
    DEFAULT_COMPLETENESS_RULES,
    DEFAULT_CONSISTENCY_RULES,
    DEFAULT_TIMELINESS_RULES,
    DEFAULT_VALIDITY_RULES,
)


@dataclass(frozen=True)
class QualityProfile:
    """Named collection of quality rules for general or POI-type evaluation."""

    name: str
    rules: tuple[QualityRule, ...]
    poi_type: str | None = None


DEFAULT_GENERAL_PROFILE = QualityProfile(
    name="general",
    rules=(
        *DEFAULT_COMPLETENESS_RULES,
        *DEFAULT_VALIDITY_RULES,
        *DEFAULT_CONSISTENCY_RULES,
        *DEFAULT_TIMELINESS_RULES,
    ),
)


def _merge_rules(
    base_rules: tuple[QualityRule, ...],
    extra_rules: tuple[QualityRule, ...],
) -> list[QualityRule]:
    """Combine general and type-specific rules, preserving order.

    If a type-specific rule uses the same ``rule_id`` as a general rule, the
    type-specific rule overrides it in place; otherwise it is appended.
    """
    merged: list[QualityRule] = list(base_rules)
    index_by_id = {rule.rule_id: idx for idx, rule in enumerate(merged)}

    for rule in extra_rules:
        if rule.rule_id in index_by_id:
            merged[index_by_id[rule.rule_id]] = rule
        else:
            index_by_id[rule.rule_id] = len(merged)
            merged.append(rule)

    return merged


def _summarize_dimensions(
    results: list[RuleResult],
) -> dict[QualityDimension, DimensionSummary]:
    counts: dict[QualityDimension, dict[str, int]] = {
        dimension: {"passed": 0, "warning": 0, "failed": 0, "not_applicable": 0}
        for dimension in QUALITY_DIMENSIONS
    }
    for result in results:
        counts[result.dimension][result.status] += 1

    return {
        dimension: DimensionSummary(dimension=dimension, **dim_counts)
        for dimension, dim_counts in counts.items()
    }


class QualityAssessmentService:
    """Evaluate NormalizedRecord instances without mutating input data.

    Runs the general quality profile by default. Optional POI-type profiles can
    be registered externally (e.g. ``"restaurant"``, ``"museum"``, ``"park"``)
    and selected via ``QualityContext.poi_type`` without modifying general rules
    or coupling ``poi_quality`` to any taxonomy module.
    """

    def __init__(
        self,
        general_profile: QualityProfile = DEFAULT_GENERAL_PROFILE,
        type_profiles: Mapping[str, QualityProfile] | None = None,
    ) -> None:
        self._general_profile = general_profile
        self._type_profiles: dict[str, QualityProfile] = (
            dict(type_profiles) if type_profiles is not None else {}
        )

    def register_type_profile(self, poi_type: str, profile: QualityProfile) -> None:
        """Register or replace a POI-type-specific quality profile."""
        if not isinstance(poi_type, str) or not poi_type.strip():
            raise ValueError("poi_type must be a non-empty string.")
        self._type_profiles[poi_type.strip()] = profile

    def get_type_profile(self, poi_type: str) -> QualityProfile | None:
        """Return the registered profile for ``poi_type``, or ``None``."""
        return self._type_profiles.get(poi_type)

    def assess(
        self,
        record: NormalizedRecord,
        *,
        context: QualityContext | None = None,
    ) -> QualityAssessment:
        """Assess one NormalizedRecord and return structured per-rule results."""
        active_context = context if context is not None else QualityContext()
        evaluated_at = active_context.reference_time or datetime.now(timezone.utc)
        effective_context = active_context.model_copy(
            update={"reference_time": evaluated_at}
        )

        rules: list[QualityRule] = list(self._general_profile.rules)
        profile_name = self._general_profile.name

        if effective_context.poi_type is not None:
            type_profile = self._type_profiles.get(effective_context.poi_type)
            if type_profile is not None:
                rules = _merge_rules(self._general_profile.rules, type_profile.rules)
                profile_name = f"{self._general_profile.name}+{type_profile.name}"

        results = [rule.evaluate(record, effective_context) for rule in rules]

        return QualityAssessment(
            source_id=record.source_id,
            capture_id=record.capture_id,
            source_record_id=record.source_record_id,
            profile_name=profile_name,
            poi_type=effective_context.poi_type,
            evaluated_at=evaluated_at,
            results=results,
            dimension_summaries=_summarize_dimensions(results),
        )

    def assess_many(
        self,
        records: Iterable[NormalizedRecord],
        *,
        context: QualityContext | None = None,
    ) -> Iterator[QualityAssessment]:
        """Stream quality assessments over an iterable of NormalizedRecords."""
        for record in records:
            yield self.assess(record, context=context)
