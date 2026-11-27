"""Coordinate snapshot selection, source normalization, and output storage."""

from __future__ import annotations

from poi_normalization.models import NormalizationRequest, NormalizationResult


class NormalizationService:
    """Run the configured normalizer for an acquired source snapshot."""

    def normalize_source(
        self, request: NormalizationRequest
    ) -> NormalizationResult:
        ...
