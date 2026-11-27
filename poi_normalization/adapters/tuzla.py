"""Normalizer adapter for Tuzla municipal CSV captures."""

from collections.abc import Iterator

from poi_acquisition.models import CaptureResult
from poi_normalization.models import NormalizedRecord


class TuzlaFacilitiesNormalizer:
    """Map municipal social-facility rows into shared POI observations."""

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        ...
