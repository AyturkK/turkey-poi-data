"""Normalizer adapter for OpenStreetMap captures."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

import osmium
from osmium.osm.types import OSMEntity

from poi_acquisition.models import CaptureResult
from poi_normalization.models import (
    Address,
    AddressComponent,
    ContactPoint,
    Geometry,
    NormalizedRecord,
    POIName,
    SourceCategory,
)
from poi_normalization.normalizers.values import normalize_whitespace
from poi_normalization.semantic.profiles import (
    OSMSemanticProfile,
    SemanticProfile,
    apply_semantic_normalization,
    get_semantic_profile,
)

CATEGORY_KEYS = {
    "amenity",
    "shop",
    "tourism",
    "leisure",
    "historic",
    "natural",
    "man_made",
    "place",
    "building",
    "craft",
    "office",
    "healthcare",
    "sport",
    "railway",
    "highway",
    "waterway",
    "landuse",
}

AREA_KEYS = {
    "building",
    "landuse",
    "leisure",
    "amenity",
    "shop",
    "tourism",
    "historic",
    "craft",
    "office",
    "healthcare",
}

LINEAR_NATURAL_VALUES = {"coastline", "cliff", "ridge"}

LINEAR_HIGHWAY_VALUES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "service",
    "footway",
    "path",
    "track",
    "cycleway",
}

LANGUAGE_TAG_PATTERN = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")

# PyOsmium represents an absent OSM timestamp as the Unix epoch (1970-01-01 UTC).
OSM_EMPTY_TIMESTAMP = datetime(1970, 1, 1, tzinfo=timezone.utc)


class OSMNormalizer:
    """Convert OSM objects into normalized source observations."""

    def __init__(self, semantic_profile: SemanticProfile | None = None) -> None:
        self._semantic_profile = semantic_profile
        self._default_semantic_profile = OSMSemanticProfile()

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        if capture.status != "success":
            raise ValueError(f"Cannot normalize capture with status: {capture.status}")

        raw_path = capture.raw_path.resolve(strict=True)

        retrieved_at = datetime.fromisoformat(
            capture.retrieved_at_utc.replace("Z", "+00:00")
        )

        processor = osmium.FileProcessor(str(raw_path)).with_locations().with_areas()

        pending_relations: dict[str, NormalizedRecord] = {}
        processed_area_relations: set[str] = set()

        for obj in processor:
            is_relation_area = obj.is_area() and not obj.from_way()

            if is_relation_area:
                relation_id = f"relation/{obj.orig_id()}"

                record = self._normalize_object(
                    obj=obj,
                    capture=capture,
                    retrieved_at=retrieved_at,
                )

                pending_relations.pop(relation_id, None)
                processed_area_relations.add(relation_id)

                if record is not None:
                    yield record

                continue

            record = self._normalize_object(
                obj=obj,
                capture=capture,
                retrieved_at=retrieved_at,
            )

            if record is None:
                continue

            if obj.is_relation():
                relation_id = f"relation/{obj.id}"
                tags = {tag.k: tag.v for tag in obj.tags}

                if tags.get("type") == "multipolygon":
                    if relation_id not in processed_area_relations:
                        pending_relations[relation_id] = record

                    continue

            yield record

        # Preserve multipolygon relations for which PyOsmium
        # could not construct an Area.
        yield from pending_relations.values()

    def _build_structural_record(
        self,
        obj: OSMEntity,
        capture: CaptureResult,
        retrieved_at: datetime,
        *,
        clean_values: bool = True,
    ) -> NormalizedRecord | None:
        is_area = obj.is_area()

        if is_area:
            # Closed ways are already handled as regular Way objects.
            if obj.from_way():
                return None

            object_type = "relation"
            source_record_id = f"relation/{obj.orig_id()}"

        elif obj.is_node():
            object_type = "node"
            source_record_id = f"node/{obj.id}"

        elif obj.is_way():
            object_type = "way"
            source_record_id = f"way/{obj.id}"

        elif obj.is_relation():
            object_type = "relation"
            source_record_id = f"relation/{obj.id}"

        else:
            return None

        tags = {tag.k: tag.v for tag in obj.tags}

        names = self._map_names(tags, clean_values=clean_values)
        address = self._map_address(tags, clean_values=clean_values)
        contacts = self._map_contacts(tags, clean_values=clean_values)
        categories = self._map_categories(tags, clean_values=clean_values)

        geometry = (
            self._map_area_geometry(obj)
            if is_area
            else self._map_geometry(obj, object_type, tags)
        )

        raw_timestamp = getattr(obj, "timestamp", None)
        source_updated_at = (
            None
            if raw_timestamp is None or raw_timestamp == OSM_EMPTY_TIMESTAMP
            else raw_timestamp
        )

        return NormalizedRecord(
            source_id=capture.source_id,
            capture_id=capture.capture_id,
            source_record_id=source_record_id,
            source_record_type=object_type,
            names=names,
            addresses=[address] if address is not None else [],
            contacts=contacts,
            categories=categories,
            geometry=geometry,
            source_updated_at=source_updated_at,
            retrieved_at=retrieved_at,
            source_attributes=tags,
        )

    def _normalize_object(
        self,
        obj: OSMEntity,
        capture: CaptureResult,
        retrieved_at: datetime,
    ) -> NormalizedRecord | None:
        record = self._build_structural_record(
            obj=obj,
            capture=capture,
            retrieved_at=retrieved_at,
            clean_values=True,
        )
        if record is None or not record.addresses:
            return record

        profile = (
            self._semantic_profile
            or get_semantic_profile(capture.source_id)
            or self._default_semantic_profile
        )
        return apply_semantic_normalization(record, profile=profile)

    @staticmethod
    def _map_names(
        tags: dict[str, str], *, clean_values: bool = True
    ) -> list[POIName]:
        names = []
        clean = normalize_whitespace if clean_values else (lambda v: v)

        for key, value in tags.items():
            if not value:
                continue

            if key in {"name", "official_name", "short_name", "alt_name"}:
                name_type = {
                    "name": "primary",
                    "official_name": "official",
                    "short_name": "short",
                    "alt_name": "alternative",
                }[key]

                for name in value.split(";"):
                    if name.strip():
                        names.append(POIName(value=clean(name), name_type=name_type))

            elif key.startswith("name:"):
                language = key.split(":", 1)[1]

                if value.strip() and LANGUAGE_TAG_PATTERN.fullmatch(language):
                    names.append(
                        POIName(
                            value=clean(value),
                            language=language,
                            name_type="localized",
                        )
                    )

        return names

    @staticmethod
    def _map_address(
        tags: dict[str, str], *, clean_values: bool = True
    ) -> Address | None:
        clean = normalize_whitespace if clean_values else (lambda v: v)
        address_fields = {
            "country": "addr:country",
            "province": "addr:province",
            "district": "addr:district",
            "neighborhood": "addr:suburb",
            "street": "addr:street",
            "house_number": "addr:housenumber",
            "postal_code": "addr:postcode",
        }

        values = {
            field: clean(raw)
            for field, key in address_fields.items()
            if (raw := tags.get(key)) and raw.strip()
        }

        # Preserve ambiguous administrative tags without assigning
        # province or district semantics prematurely.
        components = [
            AddressComponent(
                source_field=key,
                value=clean(raw),
            )
            for key in ("addr:city",)
            if (raw := tags.get(key)) and raw.strip()
        ]

        if not values and not components:
            return None

        return Address(**values, components=components)

    @staticmethod
    def _map_contacts(
        tags: dict[str, str], *, clean_values: bool = True
    ) -> list[ContactPoint]:
        trim = (lambda v: v.strip()) if clean_values else (lambda v: v)
        contact_fields = {
            "phone": "phone",
            "email": "email",
            "website": "website",
            "fax": "fax",
        }

        contacts = []

        for contact_type, key in contact_fields.items():
            raw_value = tags.get(key) or tags.get(f"contact:{key}")

            if raw_value and raw_value.strip():
                contacts.append(
                    ContactPoint(
                        contact_type=contact_type,
                        value=trim(raw_value),
                    )
                )

        social_fields = {
            "instagram": "instagram",
            "facebook": "facebook",
            "twitter": "twitter",
        }

        for key, label in social_fields.items():
            raw_value = tags.get(f"contact:{key}") or tags.get(key)

            if raw_value and raw_value.strip():
                contacts.append(
                    ContactPoint(
                        contact_type="social",
                        value=trim(raw_value),
                        label=label,
                    )
                )

        return contacts

    @staticmethod
    def _map_categories(
        tags: dict[str, str], *, clean_values: bool = True
    ) -> list[SourceCategory]:
        clean = normalize_whitespace if clean_values else (lambda v: v)
        categories = []
        for key in sorted(CATEGORY_KEYS):
            raw_value = tags.get(key)
            if raw_value and raw_value.strip():
                val = clean(raw_value)
                categories.append(
                    SourceCategory(
                        scheme="osm",
                        code=f"{key}={val}",
                        label=val,
                        path=[key, val],
                    )
                )
        return categories

    @staticmethod
    def _map_geometry(
        obj: Any,
        object_type: str,
        tags: dict[str, str],
    ) -> Geometry | None:
        if object_type == "node":
            if not obj.location.valid():
                return None

            return Geometry(
                type="Point",
                coordinates=[obj.location.lon, obj.location.lat],
            )

        if object_type == "way":
            coordinates = []

            for node in obj.nodes:
                if not node.location.valid():
                    return None

                coordinates.append([node.location.lon, node.location.lat])

            if len(coordinates) < 2:
                return None

            is_closed = coordinates[0] == coordinates[-1]

            is_area = tags.get("area") == "yes" or (
                tags.get("area") != "no"
                and any(tags.get(key) for key in AREA_KEYS)
                and not (
                    tags.get("natural") in LINEAR_NATURAL_VALUES
                    or tags.get("highway") in LINEAR_HIGHWAY_VALUES
                    or tags.get("waterway")
                )
            )

            if is_closed and is_area:
                return Geometry(
                    type="Polygon",
                    coordinates=[coordinates],
                )

            return Geometry(
                type="LineString",
                coordinates=coordinates,
            )

        return None

    @staticmethod
    def _map_area_geometry(area: Any) -> Geometry | None:
        polygons = []

        for outer in area.outer_rings():
            outer_coordinates = []

            for node in outer:
                if not node.location.valid():
                    return None

                outer_coordinates.append([node.lon, node.lat])

            if len(outer_coordinates) < 4:
                return None

            rings = [outer_coordinates]

            for inner in area.inner_rings(outer):
                inner_coordinates = []

                for node in inner:
                    if not node.location.valid():
                        return None

                    inner_coordinates.append([node.lon, node.lat])

                if len(inner_coordinates) < 4:
                    return None

                rings.append(inner_coordinates)

            polygons.append(rings)

        if not polygons:
            return None

        if len(polygons) == 1:
            return Geometry(
                type="Polygon",
                coordinates=polygons[0],
            )

        return Geometry(
            type="MultiPolygon",
            coordinates=polygons,
        )
