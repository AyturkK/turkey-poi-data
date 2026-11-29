"""Layer-by-layer inspection helpers for poi_normalization.

Allows development tools (such as ``poi_workbench``) to execute selected
normalization layers and inspect genuine intermediate outputs without
duplicating normalization logic or altering production adapter behavior.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

import osmium
from pydantic import Field

from poi_acquisition.models import CaptureResult
from poi_normalization.adapters.osm import CATEGORY_KEYS, OSMNormalizer
from poi_normalization.adapters.overture import (
    PRESERVED_SOURCE_ATTRIBUTE_KEYS,
    OvertureNormalizer,
)
from poi_normalization.models import DataModel, NormalizedRecord
from poi_normalization.normalizers.values import apply_value_normalization
from poi_normalization.semantic.profiles import (
    OSMSemanticProfile,
    OvertureSemanticProfile,
    SemanticProfile,
    apply_semantic_normalization,
    get_semantic_profile,
)

NormalizationLayer = Literal[1, 2, 3, 4]

LAYER_NAMES: dict[NormalizationLayer, str] = {
    1: "schema_mapping",
    2: "structural_normalization",
    3: "value_normalization",
    4: "semantic_normalization",
}


class LayerOutput(DataModel):
    """Output captured after executing one normalization layer."""

    layer: NormalizationLayer
    name: str
    payload: dict[str, Any]


class NormalizationTrace(DataModel):
    """Structured trace of selected normalization layers for one source record."""

    source_id: str
    source_record_id: str
    requested_layers: list[NormalizationLayer]
    layers: list[LayerOutput] = Field(default_factory=list)
    final_record: NormalizedRecord | None = None


def validate_layers(layers: Sequence[int]) -> list[NormalizationLayer]:
    """Validate and sort requested layer numbers."""
    if not layers:
        raise ValueError("At least one normalization layer must be selected.")

    valid_set = {1, 2, 3, 4}
    invalid = [layer for layer in layers if layer not in valid_set]
    if invalid:
        raise ValueError(
            f"Unsupported normalization layer(s): {invalid}. Valid layers are 1, 2, 3, 4."
        )

    ordered: list[NormalizationLayer] = sorted(set(layers))  # type: ignore[assignment]
    if any(layer in {3, 4} for layer in ordered) and 2 not in ordered:
        raise ValueError(
            "Layer 2 (structural_normalization) is required when running layer 3 or 4."
        )
    return ordered


def _extract_overture_schema_mapping(row: dict[str, Any]) -> dict[str, Any]:
    """Summarize Layer 1 (Schema Mapping) field assignments for an Overture row."""
    raw_addresses = OvertureNormalizer._as_list(row.get("addresses"))
    mapped_addresses = []
    for addr in raw_addresses:
        if not isinstance(addr, dict):
            continue
        mapped_addresses.append(
            {
                "direct_fields": {
                    target: addr.get(src)
                    for target, src in (
                        ("country", "country"),
                        ("postal_code", "postcode"),
                        ("formatted", "freeform"),
                    )
                    if addr.get(src) is not None
                },
                "preserved_components": {
                    src: addr.get(src)
                    for src in ("region", "locality")
                    if addr.get(src) is not None
                },
            }
        )

    return {
        "source_record_id": row.get("id"),
        "source_record_type": "place",
        "names": row.get("names"),
        "addresses": mapped_addresses,
        "contacts": {
            "phones": row.get("phones"),
            "websites": row.get("websites"),
            "socials": row.get("socials"),
        },
        "categories": {
            "taxonomy": row.get("taxonomy"),
            "basic_category": row.get("basic_category"),
        },
        "has_geometry": row.get("geometry") is not None,
        "preserved_source_attribute_keys": [
            key
            for key in PRESERVED_SOURCE_ATTRIBUTE_KEYS
            if row.get(key) is not None
        ],
    }


def _extract_osm_schema_mapping(
    source_record_id: str,
    object_type: str,
    tags: dict[str, str],
    has_geometry: bool,
) -> dict[str, Any]:
    """Summarize Layer 1 (Schema Mapping) tag assignments for an OSM entity."""
    name_tags = {
        k: v
        for k, v in tags.items()
        if k in {"name", "official_name", "short_name", "alt_name"}
        or k.startswith("name:")
    }
    direct_addr_keys = {
        "country": "addr:country",
        "province": "addr:province",
        "district": "addr:district",
        "neighborhood": "addr:suburb",
        "street": "addr:street",
        "house_number": "addr:housenumber",
        "postal_code": "addr:postcode",
    }
    direct_addr = {
        target: tags[src] for target, src in direct_addr_keys.items() if src in tags
    }
    component_addr = {k: tags[k] for k in ("addr:city",) if k in tags}
    contact_tags = {
        k: v
        for k, v in tags.items()
        if k in {"phone", "email", "website", "fax", "instagram", "facebook", "twitter"}
        or k.startswith("contact:")
    }
    category_tags = {k: tags[k] for k in sorted(CATEGORY_KEYS) if k in tags}

    return {
        "source_record_id": source_record_id,
        "source_record_type": object_type,
        "name_tags": name_tags,
        "address_mapping": {
            "direct_fields": direct_addr,
            "preserved_components": component_addr,
        },
        "contact_tags": contact_tags,
        "category_tags": category_tags,
        "has_geometry": has_geometry,
        "source_attribute_count": len(tags),
    }


def trace_overture_row(
    row: dict[str, Any],
    capture: CaptureResult,
    *,
    layers: Sequence[int] = (1, 2, 3, 4),
    semantic_profile: SemanticProfile | None = None,
) -> NormalizationTrace:
    """Run selected normalization layers on one raw Overture row and capture outputs."""
    ordered = validate_layers(layers)
    normalizer = OvertureNormalizer(semantic_profile=semantic_profile)
    retrieved_at = normalizer._parse_timestamp(capture.retrieved_at_utc)
    if retrieved_at is None:
        raise ValueError(
            f"Invalid retrieved_at_utc timestamp: {capture.retrieved_at_utc}"
        )

    outputs: list[LayerOutput] = []
    current_record: NormalizedRecord | None = None

    if 1 in ordered:
        outputs.append(
            LayerOutput(
                layer=1,
                name=LAYER_NAMES[1],
                payload=_extract_overture_schema_mapping(row),
            )
        )

    if 2 in ordered:
        current_record = normalizer._build_structural_record(
            row=row,
            capture=capture,
            retrieved_at=retrieved_at,
            clean_values=False,
        )
        outputs.append(
            LayerOutput(
                layer=2,
                name=LAYER_NAMES[2],
                payload=current_record.model_dump(mode="json"),
            )
        )

    if 3 in ordered and current_record is not None:
        current_record = apply_value_normalization(current_record)
        outputs.append(
            LayerOutput(
                layer=3,
                name=LAYER_NAMES[3],
                payload=current_record.model_dump(mode="json"),
            )
        )

    if 4 in ordered and current_record is not None:
        profile = (
            semantic_profile
            or get_semantic_profile(capture.source_id)
            or OvertureSemanticProfile()
        )
        current_record = apply_semantic_normalization(current_record, profile=profile)
        outputs.append(
            LayerOutput(
                layer=4,
                name=LAYER_NAMES[4],
                payload=current_record.model_dump(mode="json"),
            )
        )

    return NormalizationTrace(
        source_id=capture.source_id,
        source_record_id=str(row["id"]),
        requested_layers=ordered,
        layers=outputs,
        final_record=current_record,
    )


def trace_osm_capture(
    capture: CaptureResult,
    *,
    layers: Sequence[int] = (1, 2, 3, 4),
    record_id: str | None = None,
    limit: int | None = None,
    semantic_profile: SemanticProfile | None = None,
) -> list[NormalizationTrace]:
    """Run selected normalization layers on OSM objects in ``capture``."""
    if capture.status != "success":
        raise ValueError(f"Cannot normalize capture with status: {capture.status}")

    ordered = validate_layers(layers)
    raw_path = capture.raw_path.resolve(strict=True)
    retrieved_at = datetime.fromisoformat(
        capture.retrieved_at_utc.replace("Z", "+00:00")
    )
    normalizer = OSMNormalizer(semantic_profile=semantic_profile)
    profile = (
        semantic_profile
        or get_semantic_profile(capture.source_id)
        or OSMSemanticProfile()
    )

    processor = osmium.FileProcessor(str(raw_path)).with_locations().with_areas()
    traces: list[NormalizationTrace] = []

    for obj in processor:
        structural = normalizer._build_structural_record(
            obj=obj,
            capture=capture,
            retrieved_at=retrieved_at,
            clean_values=False,
        )
        if structural is None:
            continue
        if record_id is not None and structural.source_record_id != record_id:
            continue

        outputs: list[LayerOutput] = []
        current_record: NormalizedRecord | None = None

        if 1 in ordered:
            tags = {tag.k: tag.v for tag in obj.tags}
            outputs.append(
                LayerOutput(
                    layer=1,
                    name=LAYER_NAMES[1],
                    payload=_extract_osm_schema_mapping(
                        source_record_id=structural.source_record_id,
                        object_type=structural.source_record_type or "unknown",
                        tags=tags,
                        has_geometry=structural.geometry is not None,
                    ),
                )
            )

        if 2 in ordered:
            current_record = structural
            outputs.append(
                LayerOutput(
                    layer=2,
                    name=LAYER_NAMES[2],
                    payload=current_record.model_dump(mode="json"),
                )
            )

        if 3 in ordered and current_record is not None:
            current_record = apply_value_normalization(current_record)
            outputs.append(
                LayerOutput(
                    layer=3,
                    name=LAYER_NAMES[3],
                    payload=current_record.model_dump(mode="json"),
                )
            )

        if 4 in ordered and current_record is not None:
            current_record = apply_semantic_normalization(
                current_record, profile=profile
            )
            outputs.append(
                LayerOutput(
                    layer=4,
                    name=LAYER_NAMES[4],
                    payload=current_record.model_dump(mode="json"),
                )
            )

        traces.append(
            NormalizationTrace(
                source_id=capture.source_id,
                source_record_id=structural.source_record_id,
                requested_layers=ordered,
                layers=outputs,
                final_record=current_record,
            )
        )
        if limit is not None and len(traces) >= limit:
            break

    return traces
