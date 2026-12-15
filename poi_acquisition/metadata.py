"""Minimal, reusable provenance and freshness metadata contracts for POI sources."""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RecordUpdateInfo(BaseModel):
    """Sparse per-record update metadata stored only when a record has its own date."""

    model_config = ConfigDict(extra="forbid")

    record_updated_at: str | None = None
    record_updated_at_source: str | None = None


class DatasetMetadata(BaseModel):
    """Sidecar metadata for a source dataset and optional sparse per-record dates.

    Dataset-level fields are stored once for the entire file instead of being
    repeated on every data row. Per-record update dates are stored sparsely in
    ``records`` keyed by record identifier only when available.
    """

    model_config = ConfigDict(extra="forbid")

    source_id: str
    source_url: str | None = None
    retrieved_at: datetime | None = None
    prepared_at: datetime | None = None
    dataset_updated_at: str | None = None
    dataset_updated_at_source: str | None = None
    record_updated_at_field: str | None = None
    record_updated_at_field_source: str | None = None
    sensitive_file: str | None = None
    sensitive_fields: list[str] = Field(default_factory=list)
    records: dict[str, RecordUpdateInfo] = Field(default_factory=dict)


class ResolvedRecordMetadata(BaseModel):
    """Combined provenance and temporal view resolved on demand for one record.

    Dataset-level and record-level update dates are kept strictly separate so
    downstream matching and fusion stages can evaluate them independently.
    """

    model_config = ConfigDict(extra="forbid")

    source_id: str
    retrieved_at: datetime | None = None
    prepared_at: datetime | None = None
    dataset_updated_at: str | None = None
    dataset_updated_at_source: str | None = None
    record_updated_at: str | None = None
    record_updated_at_source: str | None = None


def utc_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


def infer_retrieved_at(paths: Iterable[Path]) -> datetime | None:
    """Infer UTC retrieval timestamp from the newest existing file's mtime."""
    mtimes = [p.stat().st_mtime for p in paths if p.is_file()]
    if not mtimes:
        return None
    return datetime.fromtimestamp(max(mtimes), tz=timezone.utc)


def parse_http_datetime(header_value: str | None) -> str | None:
    """Parse an HTTP date header (e.g. Last-Modified) into an ISO-8601 UTC string."""
    if not header_value or not header_value.strip():
        return None
    try:
        parsed = parsedate_to_datetime(header_value.strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def resolve_record_metadata(
    dataset_metadata: DatasetMetadata,
    record_key: str | None = None,
    record: dict[str, Any] | None = None,
) -> ResolvedRecordMetadata:
    """Resolve temporal metadata for one record without conflating date levels."""
    record_info = (
        dataset_metadata.records.get(record_key) if record_key is not None else None
    )
    record_updated_at: str | None = None
    record_updated_at_source: str | None = None

    if record_info is not None and record_info.record_updated_at is not None:
        record_updated_at = record_info.record_updated_at
        record_updated_at_source = record_info.record_updated_at_source
    elif record is not None and dataset_metadata.record_updated_at_field:
        raw_val = record.get(dataset_metadata.record_updated_at_field)
        if raw_val is not None and str(raw_val).strip():
            record_updated_at = str(raw_val).strip()
            record_updated_at_source = (
                dataset_metadata.record_updated_at_field_source
                or f"record_field:{dataset_metadata.record_updated_at_field}"
            )

    return ResolvedRecordMetadata(
        source_id=dataset_metadata.source_id,
        retrieved_at=dataset_metadata.retrieved_at,
        prepared_at=dataset_metadata.prepared_at,
        dataset_updated_at=dataset_metadata.dataset_updated_at,
        dataset_updated_at_source=dataset_metadata.dataset_updated_at_source,
        record_updated_at=record_updated_at,
        record_updated_at_source=record_updated_at_source,
    )


def write_metadata(path: Path, metadata: DatasetMetadata) -> None:
    """Write dataset metadata to disk atomically as UTF-8 JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_text(
            json.dumps(metadata.model_dump(mode="json"), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def read_metadata(path: Path) -> DatasetMetadata:
    """Read and validate dataset metadata from a JSON sidecar file."""
    if not path.is_file():
        raise FileNotFoundError(f"Metadata file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Expected a JSON object in metadata file: {path}")
    return DatasetMetadata.model_validate(data)
