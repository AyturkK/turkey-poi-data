"""Data models shared by acquisition connectors and callers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict


class DataModel(BaseModel):
    """Base model for acquisition data contracts."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )


class ConnectorResult(DataModel):
    """Metadata returned by a source-specific connector."""

    source_url: str
    file_name: str
    source_version: str | None = None
    record_count: int | None = None
    metadata: dict[str, Any] | None = None


class CaptureResult(DataModel):
    """A completed acquisition event and its immutable raw artifact."""

    source_id: str
    capture_id: str
    status: str
    source_url: str
    source_version: str
    retrieved_at_utc: str
    raw_path: Path
    raw_bytes: int
    raw_sha256: str
    record_count: int | None
    deduplicated: bool = False
    manifest_path: Path | None = None
    connector_metadata: dict[str, Any] | None = None
