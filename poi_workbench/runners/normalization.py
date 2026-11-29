"""Runner for layer-by-layer inspection of poi_normalization."""

from __future__ import annotations

import json
import math
from numbers import Real
import struct
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from poi_acquisition.models import CaptureResult
from poi_normalization.inspection import (
    NormalizationLayer,
    NormalizationTrace,
    trace_osm_capture,
    trace_overture_row,
    validate_layers,
)

DEFAULT_SOURCE_IDS: dict[str, str] = {
    "overture": "overture_places_turkey",
    "osm": "osm_geofabrik_turkey",
}


def parse_layers(raw_layers: str) -> list[NormalizationLayer]:
    """Parse a CLI ``--layers`` specification such as ``'all'`` or ``'1,2'``."""
    cleaned = raw_layers.strip().lower()
    if cleaned == "all":
        return [1, 2, 3, 4]

    parts = [part.strip() for part in cleaned.split(",") if part.strip()]
    if not parts:
        raise ValueError(
            "Layer specification cannot be empty. Use 'all' or e.g. '1,2'."
        )

    parsed: list[int] = []
    for part in parts:
        if not part.isdigit():
            raise ValueError(
                f"Invalid layer value {part!r}. Expected integers 1..4 or 'all'."
            )
        parsed.append(int(part))

    return validate_layers(parsed)


def _encode_fixture_geometry(geometry: Any) -> Any:
    """Convert a GeoJSON Point fixture into 2D WKB for OvertureNormalizer."""

    if geometry is None or isinstance(geometry, (bytes, bytearray, memoryview)):
        return geometry

    if isinstance(geometry, str):
        try:
            return bytes.fromhex(geometry)
        except ValueError as exc:
            raise ValueError("Invalid hex-encoded WKB geometry.") from exc

    if not isinstance(geometry, Mapping):
        raise TypeError("JSON geometry must be a GeoJSON geometry object.")

    geometry_type = geometry.get("type")

    if geometry_type != "Point":
        raise ValueError(
            f"Unsupported fixture geometry type: {geometry_type!r}. "
            "Only Point is currently supported."
        )

    coordinates = geometry.get("coordinates")

    if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 2:
        raise ValueError(
            "Point geometry must contain exactly two coordinates (longitude, latitude)."
        )

    if any(
        isinstance(value, bool) or not isinstance(value, Real) for value in coordinates
    ):
        raise ValueError("Point coordinates must be numeric.")

    longitude, latitude = map(float, coordinates)

    if not math.isfinite(longitude) or not math.isfinite(latitude):
        raise ValueError("Point coordinates must be finite.")

    return struct.pack("<BIdd", 1, 1, longitude, latitude)


def _load_overture_rows(
    input_path: Path,
    *,
    record_id: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    suffix = input_path.suffix.lower()
    rows: list[dict[str, Any]] = []

    if suffix == ".parquet":
        parquet_file = pq.ParquetFile(input_path)
        for batch in parquet_file.iter_batches(batch_size=1_000):
            for row in batch.to_pylist():
                if record_id is not None and str(row.get("id")) != record_id:
                    continue
                rows.append(row)
                if limit is not None and len(rows) >= limit:
                    return rows
        return rows

    if suffix == ".json":
        payload = json.loads(input_path.read_text(encoding="utf-8"))
        raw_items = payload if isinstance(payload, list) else [payload]
        for item in raw_items:
            if not isinstance(item, dict):
                raise TypeError(
                    "Overture JSON input must contain an object or list of objects."
                )
            row = dict(item)
            if "geometry" in row:
                row["geometry"] = _encode_fixture_geometry(row["geometry"])
            if record_id is not None and str(row.get("id")) != record_id:
                continue
            rows.append(row)
            if limit is not None and len(rows) >= limit:
                break
        return rows

    raise ValueError(
        f"Unsupported Overture input format {suffix!r}. Expected '.json' or '.parquet'."
    )


def _build_capture(input_path: Path, *, source_id: str) -> CaptureResult:
    resolved = input_path.resolve(strict=True)
    return CaptureResult(
        source_id=source_id,
        capture_id="workbench-inspection",
        status="success",
        source_url=resolved.as_uri(),
        source_version="workbench",
        retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
        raw_path=resolved,
        raw_bytes=resolved.stat().st_size,
        raw_sha256="workbench",
        record_count=None,
    )


def run_normalization(
    *,
    source: str,
    input_path: Path,
    layers: Sequence[int] = (1, 2, 3, 4),
    source_id: str | None = None,
    record_id: str | None = None,
    limit: int | None = None,
) -> list[NormalizationTrace]:
    """Execute selected normalization layers on ``input_path`` via poi_normalization."""
    normalized_source = source.strip().lower()
    if normalized_source not in DEFAULT_SOURCE_IDS:
        supported = ", ".join(sorted(DEFAULT_SOURCE_IDS))
        raise ValueError(
            f"Unsupported source {source!r}. Supported sources: {supported}."
        )

    if limit is not None and limit <= 0:
        raise ValueError("limit must be a positive integer.")

    resolved_path = input_path.resolve(strict=True)
    effective_source_id = source_id or DEFAULT_SOURCE_IDS[normalized_source]
    ordered_layers = validate_layers(layers)
    capture = _build_capture(resolved_path, source_id=effective_source_id)

    if normalized_source == "overture":
        rows = _load_overture_rows(resolved_path, record_id=record_id, limit=limit)
        return [trace_overture_row(row, capture, layers=ordered_layers) for row in rows]

    return trace_osm_capture(
        capture,
        layers=ordered_layers,
        record_id=record_id,
        limit=limit,
    )
