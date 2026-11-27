"""Normalizer adapter for GeoNames archive captures."""

from collections.abc import Iterator

from poi_acquisition.models import CaptureResult
from poi_normalization.models import NormalizedRecord


class GeoNamesNormalizer:
    """Map GeoNames records and alternate names into shared observations."""

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        ...
