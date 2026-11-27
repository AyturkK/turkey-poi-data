"""Normalizer adapter for OpenStreetMap PBF captures."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Any

import osmium

from poi_acquisition.models import CaptureResult
from poi_normalization.models import (
    Address,
    ContactPoint,
    Geometry,
    NormalizedRecord,
    POIName,
    SourceCategory,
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


class OSMNormalizer:
    """Convert OSM objects into normalized source observations."""

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        if capture.status != "success":
            raise ValueError(f"Cannot normalize capture with status: {capture.status}")

        raw_path = capture.raw_path.resolve(strict=True)

        print(f"OSM file path: {raw_path}")
        print(f"File exists: {raw_path.is_file()}")
        print(f"File size: {raw_path.stat().st_size:,} bytes")

        retrieved_at = datetime.fromisoformat(
            capture.retrieved_at_utc.replace("Z", "+00:00")
        )

        processor = osmium.FileProcessor(str(raw_path)).with_locations()

        for obj in processor:
            record = self._normalize_object(
                obj=obj,
                capture=capture,
                retrieved_at=retrieved_at,
            )

            if record is not None:
                yield record

    def _normalize_object(
        self,
        obj: Any,
        capture: CaptureResult,
        retrieved_at: datetime,
    ) -> NormalizedRecord | None:
        object_type = obj.__class__.__name__.lower()

        if object_type not in {"node", "way", "relation"}:
            return None

        tags = {tag.k: tag.v for tag in obj.tags}

        names = self._map_names(tags)
        address = self._map_address(tags)
        contacts = self._map_contacts(tags)
        categories = self._map_categories(tags)
        geometry = self._map_geometry(obj, object_type, tags)

        return NormalizedRecord(
            source_id=capture.source_id,
            capture_id=capture.capture_id,
            source_record_id=f"{object_type}/{obj.id}",
            source_record_type=object_type,
            names=names,
            address=address,
            contacts=contacts,
            categories=categories,
            geometry=geometry,
            retrieved_at=retrieved_at,
            source_attributes=tags,
        )

    @staticmethod
    def _map_names(tags: dict[str, str]) -> list[POIName]:
        names = []

        for key, value in tags.items():
            if not value:
                continue

            if key in {"name", "official_name", "short_name", "alt_name"}:
                name_type = {
                    "name": "official",
                    "official_name": "official",
                    "short_name": "short",
                    "alt_name": "alternative",
                }[key]

                for name in value.split(";"):
                    names.append(POIName(value=name.strip(), name_type=name_type))

            elif key.startswith("name:"):
                language = key.split(":", 1)[1]
                names.append(
                    POIName(value=value, language=language, name_type="localized")
                )

        return names

    @staticmethod
    def _map_address(tags: dict[str, str]) -> Address | None:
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
            field: tags[key] for field, key in address_fields.items() if tags.get(key)
        }

        if not values:
            return None

        return Address(**values)

    @staticmethod
    def _map_contacts(tags: dict[str, str]) -> list[ContactPoint]:
        contact_fields = {
            "phone": "phone",
            "email": "email",
            "website": "website",
            "fax": "fax",
        }

        contacts = []

        for contact_type, key in contact_fields.items():
            value = tags.get(key) or tags.get(f"contact:{key}")

            if value:
                contacts.append(ContactPoint(contact_type=contact_type, value=value))

        social_fields = {
            "instagram": "instagram",
            "facebook": "facebook",
            "twitter": "twitter",
        }

        for key, label in social_fields.items():
            value = tags.get(f"contact:{key}") or tags.get(key)

            if value:
                contacts.append(
                    ContactPoint(
                        contact_type="social",
                        value=value,
                        label=label,
                    )
                )

        return contacts

    @staticmethod
    def _map_categories(tags: dict[str, str]) -> list[SourceCategory]:
        return [
            SourceCategory(
                scheme="osm",
                code=f"{key}={tags[key]}",
                label=tags[key],
                path=[key, tags[key]],
            )
            for key in CATEGORY_KEYS
            if tags.get(key)
        ]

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

        # Relation geometries are not assembled in this first version.
        return None
