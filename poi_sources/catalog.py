"""Read source definitions and collection state through one small API."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_SCHEMA_VERSION = 1
STATE_SCHEMA_VERSION = 1

REQUIRED_DEFINITION_FIELDS = (
    "source_id",
    "title",
    "publisher",
    "source_type",
    "connector_id",
    "coverage",
    "role",
    "priority_tier",
    "reliability_tier",
    "reliability_notes",
    "update_frequency",
    "versioning_strategy",
    "source_page",
    "original_url",
    "license",
    "raw_file",
    "processed_file",
)
OPTIONAL_DEFINITION_FIELDS = {"license_url", "notes"}
SOURCE_STATE_FIELDS = {
    "status", "raw_file", "processed_file", "extracted_file", "geometry_file",
    "record_count", "source_version", "data_period", "snapshot_data_time_utc",
    "retrieved_at_utc", "raw_sha256", "raw_bytes", "geometry_count",
    "geometry_errors", "exported_at_utc", "last_attempt_status",
    "last_attempt_at_utc", "last_error", "matching_status", "portal_updated_at",
    "requested_url", "resolved_url", "processed_sha256",
}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _load_definitions(root: Path) -> list[dict[str, Any]]:
    registry = _read_json(root / "data" / "source_registry.json")
    if registry.get("schema_version") != REGISTRY_SCHEMA_VERSION:
        raise ValueError("Unsupported source registry schema version")
    definitions = registry.get("sources", [])
    if not isinstance(definitions, list):
        raise ValueError("Source registry field 'sources' must be a list")

    seen_ids: set[str] = set()
    for definition in definitions:
        _validate_definition(definition)
        source_id = definition["source_id"]
        if source_id in seen_ids:
            raise ValueError(f"Duplicate source_id in source registry: {source_id}")
        seen_ids.add(source_id)
    return definitions


def _validate_definition(definition: dict[str, Any]) -> None:
    if not isinstance(definition, dict):
        raise ValueError("Each source definition must be a JSON object")
    missing = [field for field in REQUIRED_DEFINITION_FIELDS if not definition.get(field)]
    if missing:
        source_id = definition.get("source_id", "<unknown>")
        raise ValueError(f"Source {source_id} is missing required fields: {', '.join(missing)}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_]*", definition["source_id"]):
        raise ValueError("source_id must contain lowercase letters, numbers, and underscores")
    unknown = set(definition) - set(REQUIRED_DEFINITION_FIELDS) - OPTIONAL_DEFINITION_FIELDS
    if unknown:
        raise ValueError(f"Source definition has unsupported fields: {', '.join(sorted(unknown))}")
    if definition["priority_tier"] not in {"detailed", "baseline", "reference"}:
        raise ValueError("priority_tier must be detailed, baseline, or reference")
    if definition["reliability_tier"] not in {"not_assessed", "high", "medium", "low"}:
        raise ValueError("reliability_tier must be not_assessed, high, medium, or low")


def _validate_state(state: dict[str, Any]) -> None:
    if not isinstance(state, dict):
        raise ValueError("Each source state must be a JSON object")
    unknown = set(state) - SOURCE_STATE_FIELDS
    if unknown:
        raise ValueError(f"Source state has unsupported fields: {', '.join(sorted(unknown))}")
    if state.get("status") not in {None, "planned", "downloaded", "collected", "inactive"}:
        raise ValueError("status must be planned, downloaded, collected, or inactive")
    for field in ("record_count", "raw_bytes", "geometry_count", "geometry_errors"):
        value = state.get(field)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"{field} must be a non-negative integer")
    checksum = state.get("raw_sha256")
    if checksum is not None and (
        not isinstance(checksum, str)
        or len(checksum) != 64
        or any(character not in "0123456789abcdefABCDEF" for character in checksum)
    ):
        raise ValueError("raw_sha256 must be a 64-character hexadecimal digest")
    attempt_status = state.get("last_attempt_status")
    if attempt_status not in {None, "succeeded", "failed"}:
        raise ValueError("last_attempt_status must be succeeded or failed")


def _load_states(root: Path) -> dict[str, dict[str, Any]]:
    state_path = root / "data" / "source_state.json"
    if not state_path.is_file():
        return {}
    state_document = _read_json(state_path)
    if state_document.get("schema_version") != STATE_SCHEMA_VERSION:
        raise ValueError("Unsupported source state schema version")
    states = state_document.get("sources", {})
    if not isinstance(states, dict):
        raise ValueError("Source state field 'sources' must be an object")
    for state in states.values():
        _validate_state(state)
    return states


def _file_metadata(root: Path, relative_path: str | None) -> dict[str, Any] | None:
    if not relative_path:
        return None
    path = root / relative_path
    metadata: dict[str, Any] = {"path": relative_path, "exists": path.is_file()}
    if path.is_file():
        metadata["size_bytes"] = path.stat().st_size
    return metadata


def list_sources(root: Path = ROOT) -> list[dict[str, Any]]:
    """Return source definitions combined with latest state and local file metadata."""
    root = root.resolve()
    definitions = _load_definitions(root)
    states = _load_states(root)
    known_ids = {definition["source_id"] for definition in definitions}
    unknown_states = set(states) - known_ids
    if unknown_states:
        raise ValueError(f"State exists for unknown sources: {', '.join(sorted(unknown_states))}")
    sources = []
    for definition in definitions:
        source = {**definition, **states.get(definition["source_id"], {})}
        source["files"] = {
            field.removesuffix("_file"): _file_metadata(root, source.get(field))
            for field in ("raw_file", "processed_file", "extracted_file", "geometry_file")
        }
        sources.append(source)
    return sources


def get_source(source_id: str, root: Path = ROOT) -> dict[str, Any]:
    """Get one source by its stable identifier."""
    for source in list_sources(root):
        if source["source_id"] == source_id:
            return source
    raise KeyError(f"Unknown source_id: {source_id}")


def register_source(definition: dict[str, Any], root: Path = ROOT) -> None:
    """Add a validated source definition to the catalog."""
    root = root.resolve()
    _validate_definition(definition)
    registry_path = root / "data" / "source_registry.json"
    registry = _read_json(registry_path)
    registry.setdefault("schema_version", REGISTRY_SCHEMA_VERSION)
    definitions = registry.setdefault("sources", [])
    if any(item.get("source_id") == definition["source_id"] for item in definitions):
        raise ValueError(f"Source already exists: {definition['source_id']}")
    definitions.append(definition)
    _write_json(registry_path, registry)


def update_source_definition(
    source_id: str, updates: dict[str, Any], root: Path = ROOT
) -> None:
    """Update catalog metadata while preserving the source's stable identifier."""
    root = root.resolve()
    registry_path = root / "data" / "source_registry.json"
    registry = _read_json(registry_path)
    registry.setdefault("schema_version", REGISTRY_SCHEMA_VERSION)
    for definition in registry.get("sources", []):
        if definition.get("source_id") == source_id:
            updated_definition = {**definition, **updates, "source_id": source_id}
            _validate_definition(updated_definition)
            definition.update(updated_definition)
            _write_json(registry_path, registry)
            return
    raise KeyError(f"Unknown source_id: {source_id}")


def update_source_state(source_id: str, updates: dict[str, Any], root: Path = ROOT) -> None:
    """Atomically update collection metadata without changing its definition."""
    root = root.resolve()
    known_ids = {source["source_id"] for source in _load_definitions(root)}
    if source_id not in known_ids:
        raise KeyError(f"Unknown source_id: {source_id}")
    unknown = set(updates) - SOURCE_STATE_FIELDS
    if unknown:
        raise ValueError(f"Source state has unsupported fields: {', '.join(sorted(unknown))}")
    current_state = _load_states(root).get(source_id, {})
    _validate_state({**current_state, **updates})

    state_path = root / "data" / "source_state.json"
    state_document = _read_json(state_path)
    schema_version = state_document.setdefault("schema_version", STATE_SCHEMA_VERSION)
    if schema_version != STATE_SCHEMA_VERSION:
        raise ValueError("Unsupported source state schema version")
    states = state_document.setdefault("sources", {})
    if not isinstance(states, dict):
        raise ValueError("Source state field 'sources' must be an object")
    states[source_id] = {**states.get(source_id, {}), **updates}
    _write_json(state_path, state_document)
