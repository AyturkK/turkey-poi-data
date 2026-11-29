"""Timeliness quality rules for source update and retrieval freshness."""

from __future__ import annotations

from datetime import datetime, timezone

from poi_normalization.models import NormalizedRecord
from poi_quality.models import QualityContext, RuleResult
from poi_quality.protocols import FunctionRule, QualityRule


def _age_days(timestamp: datetime, reference_time: datetime) -> float | None:
    if (timestamp.tzinfo is None) != (reference_time.tzinfo is None):
        return None
    ts = (
        timestamp.astimezone(timezone.utc)
        if timestamp.tzinfo is not None
        else timestamp
    )
    ref = (
        reference_time.astimezone(timezone.utc)
        if reference_time.tzinfo is not None
        else reference_time
    )
    return (ref - ts).total_seconds() / 86_400.0


def check_source_updated_present(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check whether the source provided a last-update timestamp.

    Explicitly separates missing update metadata (``warning``) from verified
    stale source data evaluated by :func:`check_source_freshness`.
    """
    del context
    if record.source_updated_at is None:
        return RuleResult(
            rule_id="timeliness.source_updated_present",
            dimension="timeliness",
            status="warning",
            message="source_updated_at is missing; upstream freshness cannot be verified.",
            fields=["source_updated_at"],
        )

    return RuleResult(
        rule_id="timeliness.source_updated_present",
        dimension="timeliness",
        status="passed",
        message="source_updated_at timestamp is present.",
        fields=["source_updated_at"],
        details={"source_updated_at": record.source_updated_at.isoformat()},
    )


def check_source_freshness(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Evaluate upstream source data age against configured context thresholds."""
    if record.source_updated_at is None:
        return RuleResult(
            rule_id="timeliness.source_freshness",
            dimension="timeliness",
            status="not_applicable",
            message="source_updated_at is missing; source freshness check is not applicable.",
            fields=["source_updated_at"],
        )

    if context.max_source_age_days is None and context.warn_source_age_days is None:
        return RuleResult(
            rule_id="timeliness.source_freshness",
            dimension="timeliness",
            status="not_applicable",
            message="No source age thresholds configured in QualityContext.",
            fields=["source_updated_at"],
        )

    reference_time = context.reference_time or datetime.now(timezone.utc)
    age = _age_days(record.source_updated_at, reference_time)
    if age is None:
        return RuleResult(
            rule_id="timeliness.source_freshness",
            dimension="timeliness",
            status="not_applicable",
            message="Cannot compute source age due to timezone-naive timestamp.",
            fields=["source_updated_at"],
        )

    rounded_age = round(age, 2)
    details = {
        "age_days": rounded_age,
        "max_source_age_days": context.max_source_age_days,
        "warn_source_age_days": context.warn_source_age_days,
    }

    if context.max_source_age_days is not None and age > context.max_source_age_days:
        return RuleResult(
            rule_id="timeliness.source_freshness",
            dimension="timeliness",
            status="failed",
            message=(
                f"Source data age ({rounded_age} days) exceeds max_source_age_days "
                f"({context.max_source_age_days} days)."
            ),
            fields=["source_updated_at"],
            details=details,
        )

    if context.warn_source_age_days is not None and age > context.warn_source_age_days:
        return RuleResult(
            rule_id="timeliness.source_freshness",
            dimension="timeliness",
            status="warning",
            message=(
                f"Source data age ({rounded_age} days) exceeds warn_source_age_days "
                f"({context.warn_source_age_days} days)."
            ),
            fields=["source_updated_at"],
            details=details,
        )

    return RuleResult(
        rule_id="timeliness.source_freshness",
        dimension="timeliness",
        status="passed",
        message=f"Source data age ({rounded_age} days) is within configured thresholds.",
        fields=["source_updated_at"],
        details=details,
    )


def check_retrieval_freshness(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Evaluate how recently the capture was retrieved against configured threshold."""
    if context.max_retrieval_age_days is None:
        return RuleResult(
            rule_id="timeliness.retrieval_freshness",
            dimension="timeliness",
            status="not_applicable",
            message="No max_retrieval_age_days threshold configured in QualityContext.",
            fields=["retrieved_at"],
        )

    reference_time = context.reference_time or datetime.now(timezone.utc)
    age = _age_days(record.retrieved_at, reference_time)
    if age is None:
        return RuleResult(
            rule_id="timeliness.retrieval_freshness",
            dimension="timeliness",
            status="not_applicable",
            message="Cannot compute retrieval age due to timezone-naive timestamp.",
            fields=["retrieved_at"],
        )

    rounded_age = round(age, 2)
    details = {
        "retrieval_age_days": rounded_age,
        "max_retrieval_age_days": context.max_retrieval_age_days,
    }

    if age > context.max_retrieval_age_days:
        return RuleResult(
            rule_id="timeliness.retrieval_freshness",
            dimension="timeliness",
            status="warning",
            message=(
                f"Capture retrieval age ({rounded_age} days) exceeds "
                f"max_retrieval_age_days ({context.max_retrieval_age_days} days)."
            ),
            fields=["retrieved_at"],
            details=details,
        )

    return RuleResult(
        rule_id="timeliness.retrieval_freshness",
        dimension="timeliness",
        status="passed",
        message=(
            f"Capture retrieval age ({rounded_age} days) is within "
            f"max_retrieval_age_days ({context.max_retrieval_age_days} days)."
        ),
        fields=["retrieved_at"],
        details=details,
    )


DEFAULT_TIMELINESS_RULES: tuple[QualityRule, ...] = (
    FunctionRule(
        "timeliness.source_updated_present",
        "timeliness",
        check_source_updated_present,
    ),
    FunctionRule(
        "timeliness.source_freshness",
        "timeliness",
        check_source_freshness,
    ),
    FunctionRule(
        "timeliness.retrieval_freshness",
        "timeliness",
        check_retrieval_freshness,
    ),
)
