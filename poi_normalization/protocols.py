"""Interfaces implemented by source-specific normalizers and output stores."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Protocol

from poi_acquisition.models import CaptureResult
from poi_normalization.models import NormalizedRecord


class SourceNormalizer(Protocol):
    """Convert one acquired source snapshot into shared records."""

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        ...


class NormalizedDatasetStore(Protocol):
    """Persist normalized records and their provenance metadata."""

    def write(
        self,
        records: Iterable[NormalizedRecord],
        output_path: Path,
    ) -> int:
        ...
