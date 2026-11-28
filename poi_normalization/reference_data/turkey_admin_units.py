"""Reference data for Türkiye's provinces (il) and districts (ilçe).

Data provenance:
- Data provider: TurkiyeAPI (ubeydeozdmr/turkiye-api), an independent
  community-maintained data/API project (not directly published by a
  government authority).
- Upstream sources reported by TurkiyeAPI (README): TÜİK MEDAS, PTT Kargo
  postal code data, T.C. MSB Harita Genel Müdürlüğü area data, Türk Telekom
  phone area code data, and OpenStreetMap admin_centre coordinates.
- License: MIT License
  (https://github.com/ubeydeozdmr/turkiye-api/blob/main/LICENSE).
- Dataset version: 2025; source last updated: 2026-05-21; accessed: 2026-11-28.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, NamedTuple

_DATA_PATH = Path(__file__).with_name("turkey_admin_units.json")


class AdminUnit(NamedTuple):
    """A Turkish administrative unit entry linked to its parent province."""

    name: str
    unit_type: Literal["province", "district"]
    province: str


def _load_reference_data(
    data_path: Path = _DATA_PATH,
) -> tuple[
    dict[str, Any],
    tuple[str, ...],
    dict[str, str],
    dict[str, tuple[str, ...]],
    tuple[AdminUnit, ...],
]:
    raw = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "metadata" not in raw or "provinces" not in raw:
        raise ValueError(
            "Reference data JSON must be an object with 'metadata' and 'provinces'."
        )

    metadata = raw["metadata"]
    raw_provinces = raw["provinces"]
    if (
        not isinstance(metadata, dict)
        or not isinstance(raw_provinces, list)
        or not raw_provinces
    ):
        raise ValueError(
            "Reference data 'metadata' must be a dict and 'provinces' "
            "must be a non-empty list."
        )

    provinces: list[str] = []
    province_codes: dict[str, str] = {}
    districts_by_province: dict[str, tuple[str, ...]] = {}
    units: list[AdminUnit] = []
    total_districts = 0

    for province_entry in raw_provinces:
        if not isinstance(province_entry, dict) or "name" not in province_entry:
            raise ValueError(
                f"Each province entry must be a dict with a 'name': {province_entry!r}"
            )

        province_code = province_entry.get("code")
        if (
            not isinstance(province_code, str)
            or len(province_code) != 2
            or not province_code.isascii()
            or not province_code.isdigit()
            or not 1 <= int(province_code) <= 81
        ):
            raise ValueError(
                f"Invalid province code in reference data: {province_code!r}"
            )
        if province_code in province_codes:
            raise ValueError(
                f"Duplicate province code in reference data: {province_code!r}"
            )

        province_name = province_entry.get("name")
        if (
            not isinstance(province_name, str)
            or not province_name.strip()
            or province_name != province_name.strip()
        ):
            raise ValueError(
                f"Invalid province name for code {province_code!r}: {province_name!r}"
            )
        if province_name in districts_by_province:
            raise ValueError(
                f"Duplicate province name in reference data: {province_name!r}"
            )

        raw_districts = province_entry.get("districts")
        if not isinstance(raw_districts, list) or not raw_districts:
            raise ValueError(
                f"Districts for province {province_name!r} must be a non-empty list."
            )

        seen_districts: set[str] = set()
        validated_districts: list[str] = []
        for district_name in raw_districts:
            if not isinstance(district_name, str) or not district_name.strip() or district_name != district_name.strip():
                raise ValueError(
                    f"Invalid district name in province {province_name!r}: "
                    f"{district_name!r}"
                )
            if district_name in seen_districts:
                raise ValueError(
                    f"Duplicate district name {district_name!r} "
                    f"in province {province_name!r}"
                )
            seen_districts.add(district_name)
            validated_districts.append(district_name)

        district_names = tuple(validated_districts)
        provinces.append(province_name)
        province_codes[province_code] = province_name
        districts_by_province[province_name] = district_names
        total_districts += len(district_names)

        units.append(
            AdminUnit(
                name=province_name,
                unit_type="province",
                province=province_name,
            )
        )
        for district_name in district_names:
            units.append(
                AdminUnit(
                    name=district_name,
                    unit_type="district",
                    province=province_name,
                )
            )

    expected_provinces = metadata.get("province_count")
    if (
        isinstance(expected_provinces, bool)
        or not isinstance(expected_provinces, int)
        or expected_provinces != len(provinces)
    ):
        raise ValueError(
            f"Metadata province_count ({expected_provinces!r}) does not match "
            f"loaded province count ({len(provinces)})."
        )

    expected_districts = metadata.get("district_count")
    if (
        isinstance(expected_districts, bool)
        or not isinstance(expected_districts, int)
        or expected_districts != total_districts
    ):
        raise ValueError(
            f"Metadata district_count ({expected_districts!r}) does not match "
            f"loaded district count ({total_districts})."
        )

    return (
        metadata,
        tuple(provinces),
        province_codes,
        districts_by_province,
        tuple(units),
    )


(
    TURKEY_ADMIN_METADATA,
    TURKEY_PROVINCES,
    TURKEY_PROVINCE_CODES,
    TURKEY_DISTRICTS_BY_PROVINCE,
    TURKEY_ADMIN_UNITS,
) = _load_reference_data()
