"""Versioned raw artifact and acquisition manifest storage."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CAPTURE_SCHEMA_VERSION = 1


def create_capture_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{timestamp}-{uuid.uuid4().hex[:8]}"


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def artifact_path(
    root: Path, source_id: str, source_version: str, checksum: str, file_name: str
) -> Path:
    version_directory = _safe_segment(source_version, fallback="unversioned")
    artifact_name = f"{checksum}{Path(file_name).suffix}"
    return root / "data" / "raw" / "sources" / source_id / version_directory / artifact_name


def manifest_path(root: Path, source_id: str, capture_id: str) -> Path:
    return root / "data" / "acquisitions" / source_id / f"{capture_id}.json"


def list_captures(source_id: str | None = None, root: Path | None = None) -> list[dict[str, Any]]:
    if root is None:
        from poi_acquisition.service import ROOT

        root = ROOT
    if source_id and not re.fullmatch(r"[a-z0-9][a-z0-9_]*", source_id):
        raise ValueError("source_id must contain lowercase letters, numbers, and underscores")
    base_path = root / "data" / "acquisitions"
    paths = (
        sorted((base_path / source_id).glob("*.json"))
        if source_id
        else sorted(base_path.glob("*/*.json"))
    )
    captures = []
    for path in paths:
        capture = json.loads(path.read_text(encoding="utf-8"))
        capture["manifest_path"] = path.relative_to(root).as_posix()
        captures.append(capture)
    return sorted(captures, key=lambda item: item.get("retrieved_at_utc", ""), reverse=True)


def find_capture(
    source_id: str, source_version: str | None, checksum: str, root: Path
) -> dict[str, Any] | None:
    for capture in list_captures(source_id, root):
        if capture.get("raw_sha256") != checksum:
            continue
        if source_version and capture.get("source_version") != source_version:
            continue
        if not (root / capture.get("raw_file", "")).is_file():
            continue
        return capture
    return None


def _safe_segment(value: str, fallback: str) -> str:
    segment = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return segment[:80] or fallback
