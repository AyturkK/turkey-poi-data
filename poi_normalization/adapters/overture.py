"""Normalizer adapter for Overture Places Parquet captures."""

from __future__ import annotations

import math
import struct
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import pyarrow.parquet as pq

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
    OvertureSemanticProfile,
    SemanticProfile,
    apply_semantic_normalization,
    get_semantic_profile,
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

    Maps Overture fields into the shared data model (Stages 1–2) and delegates
    source-specific administrative address interpretation (Stage 4) to the
    configured semantic profile while preserving original components and
    ``source_attributes``.
    """

    def __init__(
        self,
        batch_size: int = 10_000,
        semantic_profile: SemanticProfile | None = None,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be a positive integer.")
        self.batch_size = batch_size
        self._semantic_profile = semantic_profile
        self._default_semantic_profile = OvertureSemanticProfile()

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

    def _build_structural_record(
        self,
        row: dict[str, Any],
        capture: CaptureResult,
        retrieved_at: datetime,
        *,
        clean_values: bool = True,
    ) -> NormalizedRecord:
        return NormalizedRecord(
            source_id=capture.source_id,
            capture_id=capture.capture_id,
            source_record_id=str(row["id"]),
            source_record_type="place",
            names=self._map_names(row.get("names"), clean_values=clean_values),
            addresses=self._map_addresses(
                row.get("addresses"), clean_values=clean_values
            ),
            contacts=self._map_contacts(
                phones=row.get("phones"),
                websites=row.get("websites"),
                socials=row.get("socials"),
                clean_values=clean_values,
            ),
            categories=self._map_categories(
                taxonomy=row.get("taxonomy"),
                basic_category=row.get("basic_category"),
                clean_values=clean_values,
            ),
            geometry=self._map_geometry(row.get("geometry")),
            source_updated_at=self._map_source_updated_at(row.get("sources")),
            retrieved_at=retrieved_at,
            source_attributes=self._map_source_attributes(row),
        )

    def _normalize_row(
        self,
        row: dict[str, Any],
        capture: CaptureResult,
        retrieved_at: datetime,
    ) -> NormalizedRecord:
        record = self._build_structural_record(
            row=row,
            capture=capture,
            retrieved_at=retrieved_at,
            clean_values=True,
        )

        if not record.addresses:
            return record

        profile = (
            self._semantic_profile
            or get_semantic_profile(capture.source_id)
            or self._default_semantic_profile
        )
        return apply_semantic_normalization(record, profile=profile)

    @classmethod
    def _map_names(
        cls,
        names_data: Mapping[str, Any] | None,
        *,
        clean_values: bool = True,
    ) -> list[POIName]:
        if not isinstance(names_data, Mapping):
            return []

        names: list[POIName] = []
        clean = normalize_whitespace if clean_values else (lambda v: v)

        primary = names_data.get("primary")
        if isinstance(primary, str) and primary.strip():
            names.append(POIName(value=clean(primary), name_type="primary"))

        common = names_data.get("common")
        if isinstance(common, Mapping):
            common_items: Iterable[Any] = common.items()
        else:
            common_items = cls._as_list(common)

        for item in common_items:
            pair = cls._as_list(item)
            if len(pair) != 2:
                continue
            language, value = pair
            if isinstance(value, str) and value.strip():
                names.append(
                    POIName(
                        value=clean(value),
                        language=(
                            language.strip() if clean_values else language
                        )
                        if isinstance(language, str) and language.strip()
                        else None,
                        name_type="localized",
                    )
                )

        for rule in cls._as_list(names_data.get("rules")):
            if not isinstance(rule, Mapping):
                continue
            value = rule.get("value")
            if not isinstance(value, str) or not value.strip():
                continue
            language = rule.get("language")
            variant = rule.get("variant")
            name_type = NAME_VARIANT_MAP.get(variant, variant or "alternative")
            names.append(
                POIName(
                    value=clean(value),
                    language=(language.strip() if clean_values else language)
                    if isinstance(language, str) and language.strip()
                    else None,
                    name_type=name_type,
                )
            )

        return names

    @classmethod
    def _map_single_address(
        cls,
        address_data: Mapping[str, Any],
        *,
        clean_values: bool = True,
    ) -> Address | None:
        if not isinstance(address_data, Mapping):
            return None

        clean = normalize_whitespace if clean_values else (lambda v: v)

        # Map fields whose meanings are unambiguous.
        field_map = {
            "country": "country",
            "postal_code": "postcode",
            "formatted": "freeform",
        }

        values = {
            target_field: clean(address_data[source_field])
            for target_field, source_field in field_map.items()
            if isinstance(address_data.get(source_field), str)
            and address_data[source_field].strip()
        }

        # Preserve ambiguous administrative fields without assigning
        # province or district semantics prematurely.
        components = [
            AddressComponent(
                source_field=source_field,
                value=clean(address_data[source_field]),
            )
            for source_field in ("locality", "region")
            if isinstance(address_data.get(source_field), str)
            and address_data[source_field].strip()
        ]

        if not values and not components:
            return None

        return Address(**values, components=components)

    @classmethod
    def _map_addresses(
        cls,
        addresses: Any,
        *,
        clean_values: bool = True,
    ) -> list[Address]:
        normalized_addresses = []

        for address_data in cls._as_list(addresses):
            if not isinstance(address_data, Mapping):
                continue

            address = cls._map_single_address(address_data, clean_values=clean_values)

            if address is not None:
                normalized_addresses.append(address)

        return normalized_addresses

    @classmethod
    def _map_contacts(
        cls,
        phones: Iterable[str] | None,
        websites: Iterable[str] | None,
        socials: Iterable[str] | None,
        *,
        clean_values: bool = True,
    ) -> list[ContactPoint]:
        contacts: list[ContactPoint] = []
        trim = (lambda v: v.strip()) if clean_values else (lambda v: v)

        for value in cls._as_list(phones):
            if isinstance(value, str) and value.strip():
                contacts.append(ContactPoint(contact_type="phone", value=trim(value)))

        for value in cls._as_list(websites):
            if isinstance(value, str) and value.strip():
                contacts.append(
                    ContactPoint(contact_type="website", value=trim(value))
                )

        for value in cls._as_list(socials):
            if isinstance(value, str) and value.strip():
                contacts.append(
                    ContactPoint(
                        contact_type="social",
                        value=trim(value),
                        label=cls._infer_social_label(value.strip()),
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

    @classmethod
    def _map_categories(
        cls,
        taxonomy: Mapping[str, Any] | None,
        basic_category: str | None,
        *,
        clean_values: bool = True,
    ) -> list[SourceCategory]:
        categories: list[SourceCategory] = []
        seen_codes: set[str] = set()
        clean = normalize_whitespace if clean_values else (lambda v: v)

        if isinstance(taxonomy, Mapping):
            primary = taxonomy.get("primary")
            raw_hierarchy = cls._as_list(taxonomy.get("hierarchy"))
            hierarchy = [
                clean(item)
                for item in raw_hierarchy
                if isinstance(item, str) and item.strip()
            ]

            if isinstance(primary, str) and primary.strip():
                code = clean(primary)
                categories.append(
                    SourceCategory(
                        scheme="overture",
                        code=code,
                        label=code,
                        path=hierarchy or [code],
                    )
                )
                seen_codes.add(primary.strip())

            for alt in cls._as_list(taxonomy.get("alternates")):
                if (
                    isinstance(alt, str)
                    and alt.strip()
                    and alt.strip() not in seen_codes
                ):
                    code = clean(alt)
                    categories.append(
                        SourceCategory(
                            scheme="overture",
                            code=code,
                            label=code,
                            path=[code],
                        )
                    )
                    seen_codes.add(alt.strip())

        if (
            not categories
            and isinstance(basic_category, str)
            and basic_category.strip()
        ):
            code = clean(basic_category)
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
        cls, sources: Iterable[Mapping[str, Any]] | None
    ) -> datetime | None:
        fallback_timestamps: list[datetime] = []

        for source in cls._as_list(sources):
            if not isinstance(source, Mapping):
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

    @classmethod
    def _map_source_attributes(cls, row: Mapping[str, Any]) -> dict[str, Any]:
        return {
            key: cls._to_plain_python(row[key])
            for key in PRESERVED_SOURCE_ATTRIBUTE_KEYS
            if row.get(key) is not None
        }

    @staticmethod
    def _as_list(value: Any) -> list[Any]:
        if value is None or isinstance(value, (str, bytes, bytearray, Mapping)):
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, Iterable):
            return list(value)
        return []

    @classmethod
    def _to_plain_python(cls, value: Any) -> Any:
        if hasattr(value, "tolist") and not isinstance(value, (str, bytes, bytearray)):
            value = value.tolist()
        if isinstance(value, list):
            return [cls._to_plain_python(item) for item in value]
        if isinstance(value, Mapping):
            return {k: cls._to_plain_python(v) for k, v in value.items()}
        return value

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None

        try:
            return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
