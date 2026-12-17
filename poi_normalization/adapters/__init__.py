"""Source-specific normalizer adapters."""

from .base import BasePOIAdapter
from .mock_hotels import MockHotelsAdapter, MockHotelsReader, MockHotelsRunner

__all__ = [
    "BasePOIAdapter",
    "MockHotelsAdapter",
    "MockHotelsReader",
    "MockHotelsRunner",
]
