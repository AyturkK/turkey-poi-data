"""Formatting and JSON serialization for quality inspection assessments."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from poi_quality.models import QUALITY_DIMENSIONS, QualityAssessment

_STATUS_BADGES = {
    "passed": "PASSED ",
    "warning": "WARNING",
    "failed": "FAILED ",
    "not_applicable": "N/A    ",
}


def format_quality_assessments(
    assessments: Sequence[QualityAssessment],
    *,
    input_path: Path,
) -> str:
    """Format one or more QualityAssessment results for terminal inspection."""
    lines: list[str] = [
        "=== POI Quality Inspection ===",
        f"Input   : {input_path}",
        f"Records : {len(assessments)}",
    ]

    if not assessments:
        lines.append("No records assessed.")
        return "\n".join(lines)

    for idx, assessment in enumerate(assessments, start=1):
        lines.extend(
            [
                "",
                f"--- Record {idx}: {assessment.source_id} / {assessment.source_record_id} ---",
                f"Capture      : {assessment.capture_id}",
                f"Profile      : {assessment.profile_name}",
                f"POI Type     : {assessment.poi_type or '<unspecified>'}",
                f"Evaluated At : {assessment.evaluated_at.isoformat()}",
                "  Dimension Summaries:",
            ]
        )

        for dimension in QUALITY_DIMENSIONS:
            summary = assessment.dimension_summaries[dimension]
            lines.append(
                f"    {dimension:13s} | "
                f"passed={summary.passed}  warning={summary.warning}  "
                f"failed={summary.failed}  not_applicable={summary.not_applicable}"
            )

        lines.append("  Rule Results:")
        for dimension in QUALITY_DIMENSIONS:
            dim_results = assessment.results_for_dimension(dimension)
            if not dim_results:
                continue
            lines.append(f"    [{dimension}]")
            for result in dim_results:
                badge = _STATUS_BADGES[result.status]
                fields_part = (
                    f" fields={result.fields}" if result.fields else ""
                )
                lines.append(
                    f"      [{badge}] {result.rule_id}: {result.message}{fields_part}"
                )
                if result.details:
                    lines.append(f"               details={result.details}")

    return "\n".join(lines)


def serialize_quality_assessments(
    assessments: Sequence[QualityAssessment],
    *,
    input_path: Path,
) -> dict[str, Any]:
    """Serialize QualityAssessment results to a JSON-compatible dictionary."""
    return {
        "workbench": "quality",
        "input": str(input_path),
        "record_count": len(assessments),
        "assessments": [
            assessment.model_dump(mode="json") for assessment in assessments
        ],
    }
