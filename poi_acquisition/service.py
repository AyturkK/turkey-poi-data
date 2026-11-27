"""Acquire source artifacts through registered connectors."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from poi_acquisition.connectors.base import ProgressCallback
from poi_acquisition.connectors.http_file import HttpFileConnector
from poi_acquisition.connectors.overture import OverturePlacesConnector
from poi_acquisition.models import CaptureResult
from poi_acquisition.storage import (
    CAPTURE_SCHEMA_VERSION,
    artifact_path,
    create_capture_id,
    find_capture,
    list_captures,
    manifest_path,
    write_manifest,
)
from poi_sources import get_source, update_source_state

ROOT = Path(__file__).resolve().parents[1]
CONNECTORS = {
    "geofabrik_pbf": HttpFileConnector(),
    "direct_csv": HttpFileConnector(),
    "geonames_zip": HttpFileConnector(),
    "overture_s3_parquet": OverturePlacesConnector(),
}


def acquire_source(
    source_id: str,
    *,
    version: str | None = None,
    force: bool = False,
    progress_callback: ProgressCallback = None,
    root: Path = ROOT,
) -> CaptureResult:
    """Acquire and immutably store one source snapshot."""
    root = root.resolve()
    source = get_source(source_id, root)
    connector_id = source["connector_id"]
    try:
        connector = CONNECTORS[connector_id]
    except KeyError as error:
        raise ValueError(f"No acquisition connector registered: {connector_id}") from error

    if not force:
        existing = _latest_capture(source_id, root)
        if (
            existing
            and existing.get("requested_url") == source.get("original_url")
            and (version is None or existing.get("source_version") == version)
        ):
            return _result_from_manifest(existing, root, deduplicated=True)
        existing = _adopt_existing_source(source, version, root)
        if existing:
            return existing

    capture_id = create_capture_id()
    retrieved_at = datetime.now(timezone.utc).isoformat()
    temporary_path = root / "data" / "state" / "acquisition_tmp" / f"{source_id}.part"
    temporary_path.parent.mkdir(parents=True, exist_ok=True)
    if progress_callback:
        progress_callback({"stage": "starting", "source_id": source_id})

    try:
        result = connector.acquire(source, temporary_path, version, progress_callback)
        checksum = _sha256_file(temporary_path)
        source_version = result.source_version or f"sha256:{checksum}"
        existing = find_capture(source_id, source_version, checksum, root)
        artifact = (
            root / existing["raw_file"]
            if existing
            else artifact_path(root, source_id, source_version, checksum, result.file_name)
        )
        artifact.parent.mkdir(parents=True, exist_ok=True)
        deduplicated = existing is not None or artifact.is_file()
        if deduplicated:
            temporary_path.unlink(missing_ok=True)
        else:
            temporary_path.replace(artifact)

        raw_bytes = artifact.stat().st_size
        capture_manifest = {
            "schema_version": CAPTURE_SCHEMA_VERSION,
            "capture_id": capture_id,
            "source_id": source_id,
            "connector_id": connector_id,
            "status": "succeeded",
            "requested_url": source.get("original_url"),
            "resolved_url": result.source_url,
            "source_version": source_version,
            "retrieved_at_utc": retrieved_at,
            "raw_file": artifact.relative_to(root).as_posix(),
            "raw_bytes": raw_bytes,
            "raw_sha256": checksum,
            "record_count": result.record_count,
            "deduplicated": deduplicated,
            "connector_metadata": result.metadata or {},
        }
        capture_path = manifest_path(root, source_id, capture_id)
        write_manifest(capture_path, capture_manifest)
        update_source_state(source_id, {
            "status": "downloaded",
            "raw_file": capture_manifest["raw_file"],
            "raw_sha256": checksum,
            "raw_bytes": raw_bytes,
            "source_version": source_version,
            "retrieved_at_utc": retrieved_at,
            "snapshot_data_time_utc": (
                result.metadata.get("last_modified") if result.metadata else None
            ),
            "requested_url": source.get("original_url"),
            "resolved_url": result.source_url,
            "last_attempt_status": "succeeded",
            "last_attempt_at_utc": retrieved_at,
            "last_error": None,
            **({"record_count": result.record_count} if result.record_count is not None else {}),
        }, root)
        if progress_callback:
            progress_callback({"stage": "completed", "source_id": source_id})
        return _result_from_manifest(capture_manifest, root, deduplicated, capture_path)
    except Exception as error:
        failed_at = datetime.now(timezone.utc).isoformat()
        write_manifest(manifest_path(root, source_id, capture_id), {
            "schema_version": CAPTURE_SCHEMA_VERSION,
            "capture_id": capture_id,
            "source_id": source_id,
            "connector_id": connector_id,
            "status": "failed",
            "requested_url": source.get("original_url"),
            "source_version": version,
            "retrieved_at_utc": failed_at,
            "error": str(error),
        })
        update_source_state(source_id, {
            "last_attempt_status": "failed",
            "last_attempt_at_utc": failed_at,
            "last_error": str(error),
        }, root)
        raise


def _latest_capture(source_id: str, root: Path) -> dict[str, Any] | None:
    return next(
        (
            capture
            for capture in list_captures(source_id, root)
            if capture.get("status") == "succeeded"
            and (root / capture.get("raw_file", "")).is_file()
        ),
        None,
    )


def _adopt_existing_source(
    source: dict[str, Any], version: str | None, root: Path
) -> CaptureResult | None:
    if version and source.get("source_version") != version:
        return None
    if source.get("requested_url") and source["requested_url"] != source.get("original_url"):
        return None
    relative_path = source.get("raw_file")
    if not relative_path:
        return None
    raw_path = root / relative_path
    if not raw_path.is_file():
        return None
    checksum = _sha256_file(raw_path)
    retrieved_at = source.get("retrieved_at_utc") or datetime.fromtimestamp(
        raw_path.stat().st_mtime, timezone.utc
    ).isoformat()
    source_version = source.get("source_version") or f"sha256:{checksum}"
    capture_id = f"imported-{checksum[:16]}"
    existing_manifest_path = manifest_path(root, source["source_id"], capture_id)
    if existing_manifest_path.is_file():
        existing_manifest = json.loads(existing_manifest_path.read_text(encoding="utf-8"))
        if (
            existing_manifest.get("requested_url") == source.get("original_url")
            and existing_manifest.get("source_version") == source_version
            and (root / existing_manifest.get("raw_file", "")).is_file()
        ):
            _link_capture_to_source(source, existing_manifest, root)
            return _result_from_manifest(
                existing_manifest,
                root,
                deduplicated=True,
                capture_path=existing_manifest_path,
            )
        if existing_manifest.get("requested_url") != source.get("original_url"):
            return None
        capture_id = create_capture_id()
        existing_manifest_path = manifest_path(root, source["source_id"], capture_id)
    manifest = {
        "schema_version": CAPTURE_SCHEMA_VERSION,
        "capture_id": capture_id,
        "source_id": source["source_id"],
        "connector_id": source["connector_id"],
        "status": "succeeded",
        "requested_url": source.get("original_url"),
        "resolved_url": source.get("resolved_url") or source.get("original_url"),
        "source_version": source_version,
        "retrieved_at_utc": retrieved_at,
        "raw_file": relative_path,
        "raw_bytes": raw_path.stat().st_size,
        "raw_sha256": checksum,
        "record_count": source.get("record_count"),
        "deduplicated": True,
        "imported_existing_file": True,
        "connector_metadata": {},
    }
    write_manifest(existing_manifest_path, manifest)
    _link_capture_to_source(source, manifest, root)
    return _result_from_manifest(manifest, root, deduplicated=True, capture_path=existing_manifest_path)


def _link_capture_to_source(
    source: dict[str, Any], manifest: dict[str, Any], root: Path
) -> None:
    update_source_state(source["source_id"], {
        "raw_file": manifest["raw_file"],
        "raw_bytes": manifest["raw_bytes"],
        "raw_sha256": manifest["raw_sha256"],
        "source_version": manifest["source_version"],
        "retrieved_at_utc": manifest["retrieved_at_utc"],
        "requested_url": manifest.get("requested_url"),
        "resolved_url": manifest.get("resolved_url"),
    }, root)


def _result_from_manifest(
    manifest: dict[str, Any],
    root: Path,
    deduplicated: bool = False,
    capture_path: Path | None = None,
) -> CaptureResult:
    manifest_relative_path = manifest.get("manifest_path")
    resolved_capture_path = capture_path or (
        root / manifest_relative_path if manifest_relative_path else None
    )
    return CaptureResult(
        source_id=manifest["source_id"],
        capture_id=manifest["capture_id"],
        status=manifest["status"],
        source_url=manifest.get("resolved_url", manifest.get("requested_url", "")),
        source_version=manifest.get("source_version", ""),
        retrieved_at_utc=manifest["retrieved_at_utc"],
        raw_path=root / manifest["raw_file"],
        raw_bytes=manifest["raw_bytes"],
        raw_sha256=manifest["raw_sha256"],
        record_count=manifest.get("record_count"),
        deduplicated=deduplicated or manifest.get("deduplicated", False),
        manifest_path=resolved_capture_path,
        connector_metadata=manifest.get("connector_metadata", {}),
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
