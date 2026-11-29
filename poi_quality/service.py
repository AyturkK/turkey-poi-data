"""Profile composition and orchestration service for POI quality assessment."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from poi_normalization.models import NormalizedRecord
from poi_normalization.normalizers.values import normalize_lookup_key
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


def _normalize_poi_type_key(poi_type: str) -> str:
    """Normalize a POI type identifier into a consistent lookup key."""
    if not isinstance(poi_type, str):
        raise TypeError(f"Expected str for poi_type, got {type(poi_type).__name__}")
    normalized = normalize_lookup_key(poi_type)
    if not normalized:
        raise ValueError("poi_type must be a non-empty string.")
    return normalized


@dataclass(frozen=True)
class QualityProfile:
    """Named collection of unique quality rules for general or POI-type evaluation."""

    name: str
    rules: tuple[QualityRule, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("QualityProfile.name must be a non-empty string.")

        seen_ids: set[str] = set()
        duplicates: list[str] = []
        for rule in self.rules:
            if rule.rule_id in seen_ids:
                duplicates.append(rule.rule_id)
            else:
                seen_ids.add(rule.rule_id)

        if duplicates:
            dup_list = ", ".join(sorted(set(duplicates)))
            raise ValueError(
                f"QualityProfile {self.name!r} contains duplicate rule_id(s): {dup_list}."
            )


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
        self._type_profiles: dict[str, QualityProfile] = {}

        if type_profiles is not None:
            for raw_poi_type, profile in type_profiles.items():
                self.register_type_profile(raw_poi_type, profile)

    def register_type_profile(
        self,
        poi_type: str,
        profile: QualityProfile,
        *,
        replace: bool = False,
    ) -> None:
        """Register a POI-type-specific quality profile under a normalized key.

        Raises:
            TypeError: If ``poi_type`` is not a ``str``.
            ValueError: If ``poi_type`` is empty/whitespace or collides with an
                already-registered normalized key when ``replace`` is ``False``.
        """
        normalized_key = _normalize_poi_type_key(poi_type)
        if not replace and normalized_key in self._type_profiles:
            raise ValueError(
                f"A profile is already registered for POI type {normalized_key!r} "
                f"(received key {poi_type!r}). Pass replace=True to override."
            )
        self._type_profiles[normalized_key] = profile

    def get_type_profile(self, poi_type: str) -> QualityProfile | None:
        """Return the registered profile for ``poi_type`` (normalized), or ``None``."""
        if not isinstance(poi_type, str):
            raise TypeError(f"Expected str for poi_type, got {type(poi_type).__name__}")
        normalized_key = normalize_lookup_key(poi_type)
        if not normalized_key:
            return None
        return self._type_profiles.get(normalized_key)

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
            type_profile = self.get_type_profile(effective_context.poi_type)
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
        """Stream quality assessments using one shared reference_time for the batch."""
        base_context = context if context is not None else QualityContext()
        batch_reference_time = base_context.reference_time or datetime.now(timezone.utc)
        batch_context = base_context.model_copy(
            update={"reference_time": batch_reference_time}
        )
        for record in records:
            yield self.assess(record, context=batch_context)
