"""Runner for independent poi_quality assessment inspection."""

from __future__ import annotations

import json
from pathlib import Path

from poi_normalization.models import NormalizedRecord
from poi_quality import (
    QualityAssessment,
    QualityAssessmentService,
    QualityContext,
)


def load_normalized_records(input_path: Path) -> list[NormalizedRecord]:
    """Load one or more NormalizedRecord instances from a JSON file.

    Accepts:
    - a single ``NormalizedRecord`` JSON object,
    - a JSON array of ``NormalizedRecord`` objects, or
    - a workbench normalization output JSON file containing ``traces`` with
      ``final_record`` entries.
    """
    resolved = input_path.resolve(strict=True)
    payload = json.loads(resolved.read_text(encoding="utf-8"))

    if isinstance(payload, list):
        return [NormalizedRecord.model_validate(item) for item in payload]

    if isinstance(payload, dict):
        if "traces" in payload and isinstance(payload["traces"], list):
            records = [
                NormalizedRecord.model_validate(trace["final_record"])
                for trace in payload["traces"]
                if isinstance(trace, dict) and trace.get("final_record") is not None
            ]
            if not records:
                raise ValueError(
                    "Normalization output JSON contains no final_record entries to assess."
                )
            return records
        return [NormalizedRecord.model_validate(payload)]

    raise ValueError(
        "Quality input JSON must contain a NormalizedRecord object or a list of records."
    )


def run_quality(
    *,
    input_path: Path,
    context: QualityContext | None = None,
    service: QualityAssessmentService | None = None,
) -> list[QualityAssessment]:
    """Run QualityAssessmentService on NormalizedRecord(s) loaded from JSON."""
    records = load_normalized_records(input_path)
    active_service = service if service is not None else QualityAssessmentService()
    return list(active_service.assess_many(records, context=context))
