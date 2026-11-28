"""Normalizer adapter for Overture Places Parquet captures."""

from __future__ import annotations

import math
import struct
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import pyarrow.parquet as pq

from poi_acquisition.models import CaptureResult
from poi_normalization.models import (
    Address,
    ContactPoint,
    Geometry,
    NormalizedRecord,
    POIName,
    SourceCategory,
)

WKB_POINT_TYPE = 1
WKB_POINT_Z_TYPE = 1001
EWKB_Z_FLAG = 0x80000000
EWKB_M_FLAG = 0x40000000
EWKB_SRID_FLAG = 0x20000000

NAME_VARIANT_MAP = {
    "official": "official",
    "short": "short",
    "alternate": "alternative",
    "common": "common",
}

SOCIAL_DOMAIN_LABELS = {
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "instagram.com": "instagram",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "linkedin.com": "linkedin",
    "tiktok.com": "tiktok",
}

PRESERVED_SOURCE_ATTRIBUTE_KEYS = (
    "version",
    "confidence",
    "basic_category",
    "addresses",
    "sources",
)


class OvertureNormalizer:
    """Convert Overture Places Parquet rows into normalized source observations.

    This adapter handles Stage 1 (Schema Mapping) and Stage 2 (Structural
    Normalization) only. Ambiguous administrative address fields such as
    ``region`` and ``locality`` are preserved in ``source_attributes`` for
    source-independent value and semantic normalization.
    """

    def __init__(self, batch_size: int = 10_000) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be a positive integer.")
        self.batch_size = batch_size

    def normalize(self, capture: CaptureResult) -> Iterator[NormalizedRecord]:
        if capture.status != "success":
            raise ValueError(f"Cannot normalize capture with status: {capture.status}")

        raw_path = capture.raw_path.resolve(strict=True)
        retrieved_at = self._parse_timestamp(capture.retrieved_at_utc)
        if retrieved_at is None:
            raise ValueError(
                f"Invalid retrieved_at_utc timestamp: {capture.retrieved_at_utc}"
            )

        parquet_file = pq.ParquetFile(raw_path)

        for batch in parquet_file.iter_batches(batch_size=self.batch_size):
            for row in batch.to_pylist():
                yield self._normalize_row(
                    row=row,
                    capture=capture,
                    retrieved_at=retrieved_at,
                )

    def _normalize_row(
        self,
        row: dict[str, Any],
        capture: CaptureResult,
        retrieved_at: datetime,
    ) -> NormalizedRecord:
        return NormalizedRecord(
            source_id=capture.source_id,
            capture_id=capture.capture_id,
            source_record_id=str(row["id"]),
            source_record_type="place",
            names=self._map_names(row.get("names")),
            address=self._map_address(row.get("addresses")),
            contacts=self._map_contacts(
                phones=row.get("phones"),
                websites=row.get("websites"),
                socials=row.get("socials"),
            ),
            categories=self._map_categories(
                taxonomy=row.get("taxonomy"),
                basic_category=row.get("basic_category"),
            ),
            geometry=self._map_geometry(row.get("geometry")),
            source_updated_at=self._map_source_updated_at(row.get("sources")),
            retrieved_at=retrieved_at,
            source_attributes=self._map_source_attributes(row),
        )

    @staticmethod
    def _map_names(names_data: dict[str, Any] | None) -> list[POIName]:
        if not isinstance(names_data, dict):
            return []

        names: list[POIName] = []

        primary = names_data.get("primary")
        if isinstance(primary, str) and primary.strip():
            names.append(POIName(value=primary.strip(), name_type="official"))

        common = names_data.get("common")
        if isinstance(common, dict):
            common_items = common.items()
        elif isinstance(common, list):
            common_items = common
        else:
            common_items = ()

        for item in common_items:
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                continue
            language, value = item
            if isinstance(value, str) and value.strip():
                names.append(
                    POIName(
                        value=value.strip(),
                        language=language.strip()
                        if isinstance(language, str) and language.strip()
                        else None,
                        name_type="localized",
                    )
                )

        rules = names_data.get("rules")
        if isinstance(rules, list):
            for rule in rules:
                if not isinstance(rule, dict):
                    continue
                value = rule.get("value")
                if not isinstance(value, str) or not value.strip():
                    continue
                language = rule.get("language")
                variant = rule.get("variant")
                name_type = NAME_VARIANT_MAP.get(variant, variant or "alternative")
                names.append(
                    POIName(
                        value=value.strip(),
                        language=language.strip()
                        if isinstance(language, str) and language.strip()
                        else None,
                        name_type=name_type,
                    )
                )

        return names

    @staticmethod
    def _map_address(addresses: list[dict[str, Any]] | None) -> Address | None:
        if not isinstance(addresses, list) or not addresses:
            return None

        primary = addresses[0]
        if not isinstance(primary, dict):
            return None

        # Only map unambiguous fields here; region and locality do not always
        # align with Türkiye's province/district hierarchy and remain in
        # source_attributes for downstream value/semantic normalization.
        field_map = {
            "country": "country",
            "postal_code": "postcode",
            "formatted": "freeform",
        }

        values = {
            target_field: primary[source_field].strip()
            for target_field, source_field in field_map.items()
            if isinstance(primary.get(source_field), str)
            and primary[source_field].strip()
        }

        if not values:
            return None

        return Address(**values)

    @classmethod
    def _map_contacts(
        cls,
        phones: list[str] | None,
        websites: list[str] | None,
        socials: list[str] | None,
    ) -> list[ContactPoint]:
        contacts: list[ContactPoint] = []

        for value in phones or ():
            if isinstance(value, str) and value.strip():
                contacts.append(ContactPoint(contact_type="phone", value=value.strip()))

        for value in websites or ():
            if isinstance(value, str) and value.strip():
                contacts.append(
                    ContactPoint(contact_type="website", value=value.strip())
                )

        for value in socials or ():
            if isinstance(value, str) and value.strip():
                cleaned = value.strip()
                contacts.append(
                    ContactPoint(
                        contact_type="social",
                        value=cleaned,
                        label=cls._infer_social_label(cleaned),
                    )
                )

        return contacts

    @staticmethod
    def _infer_social_label(url: str) -> str | None:
        hostname = (urlparse(url).hostname or "").lower()
        if not hostname:
            return None

        for domain, label in SOCIAL_DOMAIN_LABELS.items():
            if hostname == domain or hostname.endswith(f".{domain}"):
                return label

        return None

    @staticmethod
    def _map_categories(
        taxonomy: dict[str, Any] | None,
        basic_category: str | None,
    ) -> list[SourceCategory]:
        categories: list[SourceCategory] = []
        seen_codes: set[str] = set()

        if isinstance(taxonomy, dict):
            primary = taxonomy.get("primary")
            raw_hierarchy = taxonomy.get("hierarchy") or []
            hierarchy = [
                item.strip()
                for item in raw_hierarchy
                if isinstance(item, str) and item.strip()
            ]

            if isinstance(primary, str) and primary.strip():
                code = primary.strip()
                categories.append(
                    SourceCategory(
                        scheme="overture",
                        code=code,
                        label=code,
                        path=hierarchy or [code],
                    )
                )
                seen_codes.add(code)

            alternates = taxonomy.get("alternates") or []
            for alt in alternates:
                if isinstance(alt, str) and alt.strip():
                    code = alt.strip()
                    if code not in seen_codes:
                        categories.append(
                            SourceCategory(
                                scheme="overture",
                                code=code,
                                label=code,
                                path=[code],
                            )
                        )
                        seen_codes.add(code)

        if (
            not categories
            and isinstance(basic_category, str)
            and basic_category.strip()
        ):
            code = basic_category.strip()
            categories.append(
                SourceCategory(
                    scheme="overture",
                    code=code,
                    label=code,
                    path=[code],
                )
            )

        return categories

    @staticmethod
    def _map_geometry(
        raw_geometry: bytes | bytearray | memoryview | None,
    ) -> Geometry | None:
        if raw_geometry is None:
            return None

        data = bytes(raw_geometry)
        if len(data) < 21:
            return None

        byte_order = data[0]
        if byte_order == 1:
            endian = "<"
        elif byte_order == 0:
            endian = ">"
        else:
            return None

        (wkb_type,) = struct.unpack_from(f"{endian}I", data, 1)
        offset = 5

        if wkb_type & EWKB_SRID_FLAG:
            if len(data) < offset + 4:
                return None
            offset += 4

        base_type = wkb_type & ~(EWKB_Z_FLAG | EWKB_M_FLAG | EWKB_SRID_FLAG)
        if base_type not in {WKB_POINT_TYPE, WKB_POINT_Z_TYPE}:
            return None

        if len(data) < offset + 16:
            return None

        lon, lat = struct.unpack_from(f"{endian}dd", data, offset)

        if not (math.isfinite(lon) and math.isfinite(lat)):
            return None

        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            return None

        return Geometry(type="Point", coordinates=[lon, lat])

    @classmethod
    def _map_source_updated_at(
        cls, sources: list[dict[str, Any]] | None
    ) -> datetime | None:
        if not isinstance(sources, list):
            return None

        fallback_timestamps: list[datetime] = []

        for source in sources:
            if not isinstance(source, dict):
                continue
            parsed = cls._parse_timestamp(source.get("update_time"))
            if parsed is None:
                continue
            if source.get("property") == "":
                return parsed
            fallback_timestamps.append(parsed)

        if not fallback_timestamps:
            return None

        return max(fallback_timestamps)

    @staticmethod
    def _map_source_attributes(row: dict[str, Any]) -> dict[str, Any]:
        return {
            key: row[key]
            for key in PRESERVED_SOURCE_ATTRIBUTE_KEYS
            if row.get(key) is not None
        }

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None

        try:
            return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
