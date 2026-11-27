"""Normalizer adapter for Overture Places Parquet captures."""

from collections.abc import Iterator

from poi_acquisition.models import CaptureResult
from poi_normalization.models import NormalizedRecord


class OvertureNormalizer:
    """Map Overture place attributes into shared POI observations."""

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        ...
