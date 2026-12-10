"""WGS84 bounding box utilities for Wikidata GeoSPARQL (QLever) queries."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned WGS84 bounding box (EPSG:4326) for Wikidata GeoSPARQL queries."""

    west: float
    south: float
    east: float
    north: float

    def __post_init__(self) -> None:
        if self.west >= self.east:
            raise ValueError(f"west ({self.west}) must be less than east ({self.east}).")
        if self.south >= self.north:
            raise ValueError(f"south ({self.south}) must be less than north ({self.north}).")

    def split(self, max_lon_span: float, max_lat_span: float) -> list[BoundingBox]:
        """Split this box into a deterministic grid of equal-sized tiles."""
        if max_lon_span <= 0 or max_lat_span <= 0:
            raise ValueError("Tile spans must be positive.")

        lon_steps = max(1, math.ceil((self.east - self.west) / max_lon_span))
        lat_steps = max(1, math.ceil((self.north - self.south) / max_lat_span))
        lon_edges = self._grid_edges(self.west, self.east, lon_steps)
        lat_edges = self._grid_edges(self.south, self.north, lat_steps)

        return [
            BoundingBox(
                west=lon_edges[lon_idx],
                south=lat_edges[lat_idx],
                east=lon_edges[lon_idx + 1],
                north=lat_edges[lat_idx + 1],
            )
            for lat_idx in range(lat_steps)
            for lon_idx in range(lon_steps)
        ]

    def to_wkt_polygon(self) -> str:
        """Return a closed WKT POLYGON in (lon lat) order for GeoSPARQL filters."""
        return (
            f"POLYGON(({self.west} {self.south}, {self.east} {self.south}, "
            f"{self.east} {self.north}, {self.west} {self.north}, "
            f"{self.west} {self.south}))"
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "west": self.west,
            "south": self.south,
            "east": self.east,
            "north": self.north,
        }

    @staticmethod
    def _grid_edges(start: float, end: float, steps: int) -> list[float]:
        step = (end - start) / steps
        return [
            start if idx == 0 else end if idx == steps else round(start + idx * step, 6)
            for idx in range(steps + 1)
        ]


# Intentionally padded WGS84 search box for Wikidata queries covering Türkiye.
# Downstream polygon filtering removes out-of-border records.
WIKIDATA_TURKEY_BBOX = BoundingBox(west=25.5, south=35.5, east=45.0, north=42.5)
