"""Storage interfaces for versioned normalized artifacts."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from poi_normalization.models import NormalizationResult, NormalizedRecord


class ProcessedDatasetStore:
    """Write normalized records and a manifest linked to the source capture."""

    def write_dataset(
        self,
        records: Iterable[NormalizedRecord],
        output_path: Path,
        source_id: str,
        capture_id: str,
    ) -> NormalizationResult:
        ...
