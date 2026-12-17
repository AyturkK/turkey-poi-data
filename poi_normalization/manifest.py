"""Lockfile manifest persistence, provenance resolution, and staleness detection."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from poi_acquisition.metadata import DatasetMetadata
from poi_normalization.models import (
    DatasetSnapshot,
    NormalizedRecord,
    ResolvedProvenance,
    SourcesManifest,
)


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def build_dataset_snapshot(
    dataset_key: str,
    file_path: Path,
    meta_path: Path,
    project_root: Path,
    input_record_count: int,
    emitted_record_count: int,
) -> tuple[DatasetSnapshot, DatasetMetadata]:
    """Build one manifest snapshot entry from a source data file and its meta.json."""

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = DatasetMetadata.model_validate(json.load(f))

    snapshot = DatasetSnapshot(
        dataset_key=dataset_key,
        source_id=meta.source_id,
        source_url=meta.source_url,
        file_path=file_path.resolve().relative_to(project_root.resolve()).as_posix(),
        file_sha256=compute_sha256(file_path),
        meta_path=meta_path.resolve().relative_to(project_root.resolve()).as_posix(),
        meta_sha256=compute_sha256(meta_path),
        input_record_count=input_record_count,
        emitted_record_count=emitted_record_count,
        retrieved_at=meta.retrieved_at,
        prepared_at=meta.prepared_at,
        dataset_updated_at=meta.dataset_updated_at,
        dataset_updated_at_source=meta.dataset_updated_at_source,
    )

    return snapshot, meta


def write_manifest(path: Path, manifest: SourcesManifest) -> None:
    """Atomically write a SourcesManifest lockfile to disk."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")

    try:
        temp_path.write_text(
            json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def read_manifest(path: Path) -> SourcesManifest:
    """Read and validate a SourcesManifest lockfile from disk."""

    if not path.is_file():
        raise FileNotFoundError(f"Sources manifest not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise TypeError(f"Expected JSON object in manifest file: {path}")

    return SourcesManifest.model_validate(data)


def resolve_provenance(
    record: NormalizedRecord[Any], manifest: SourcesManifest
) -> ResolvedProvenance:
    """Resolve full provenance and effective freshness date for one NormalizedPOI."""

    entry = manifest.datasets.get(record.dataset_key)
    if entry is None:
        raise KeyError(f"Dataset key not found in manifest: {record.dataset_key}")

    return ResolvedProvenance(
        record_id=record.record_id,
        dataset_key=record.dataset_key,
        source_record_id=record.source_record_id,
        retrieved_from=record.retrieved_from,
        record_updated_at=record.record_updated_at,
        record_updated_at_source=record.record_updated_at_source,
        
        source_id=entry.source_id,
        dataset_updated_at=entry.dataset_updated_at,
        dataset_updated_at_source=entry.dataset_updated_at_source,
        retrieved_at=entry.retrieved_at,
        prepared_at=entry.prepared_at,
    )

def check_staleness(
    manifest: SourcesManifest,
    project_root: Path,
) -> dict[str, list[str]]:
    """Compare lockfile SHA-256 hashes against current files on disk."""
    stale: dict[str, list[str]] = defaultdict(list)
    root = project_root.resolve()

    for dataset_key, entry in manifest.datasets.items():
        current_path = (root / entry.file_path).resolve()

        if not current_path.is_relative_to(root):
            stale[dataset_key].append("invalid_file_path")
        elif not current_path.is_file():
            stale[dataset_key].append("missing_file")
        else:
            current_hash = compute_sha256(current_path)
            if current_hash != entry.file_sha256:
                stale[dataset_key].append("modified_sha256")

        meta_path = (root / entry.meta_path).resolve()

        if not meta_path.is_relative_to(root):
            stale[dataset_key].append("invalid_meta_path")
        elif not meta_path.is_file():
            stale[dataset_key].append("missing_meta")
        else:
            current_meta_hash = compute_sha256(meta_path)
            if current_meta_hash != entry.meta_sha256:
                stale[dataset_key].append("modified_meta_sha256")

    return dict(stale)
