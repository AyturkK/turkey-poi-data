"""Lean administrative unit resolution, coordinate validation, and stable ID helpers."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache

from poi_normalization.normalizers.values import (
    normalize_lookup_key,
    normalize_whitespace,
    resolve_turkey_admin_unit,
    resolve_turkey_province_code,
)
from poi_normalization.reference_data.turkey_admin_units import (
    TURKEY_DISTRICTS_BY_PROVINCE,
)

# Generous WGS84 bounding box for Türkiye (min_lat, max_lat, min_lon, max_lon).
TURKEY_LAT_BOUNDS = (35.5, 42.5)
TURKEY_LON_BOUNDS = (25.5, 45.2)

_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


@lru_cache(maxsize=1)
def _districts_index_by_province() -> dict[str, dict[str, str]]:
    """Map canonical province -> {normalized_district_key: canonical_district_name}."""
    index: dict[str, dict[str, str]] = {}
    for province, districts in TURKEY_DISTRICTS_BY_PROVINCE.items():
        index[province] = {normalize_lookup_key(d): d for d in districts}
    return index


def resolve_province(raw_province: str | None) -> str | None:
    """Resolve a raw province string, plate code ('35'), or ISO code ('TR-35')."""
    if not raw_province:
        return None
    cleaned = normalize_whitespace(raw_province)
    if not cleaned:
        return None

    by_code = resolve_turkey_province_code(cleaned)
    if by_code is not None:
        return by_code

    return resolve_turkey_admin_unit(cleaned, unit_type="province")


def resolve_district(
    raw_district: str | None,
    *,
    province: str | None = None,
) -> str | None:
    """Resolve a raw Turkish district name, using parent province to disambiguate."""
    if not raw_district:
        return None
    cleaned = normalize_whitespace(raw_district)
    if not cleaned:
        return None

    key = normalize_lookup_key(cleaned)
    if not key:
        return None

    if province is not None:
        prov_districts = _districts_index_by_province().get(province, {})
        if key in prov_districts:
            return prov_districts[key]
        # Handle "Merkez" in provinces that have a literal "Merkez" district.
        if key == "merkez" and "merkez" in prov_districts:
            return prov_districts["merkez"]
        return None

    return resolve_turkey_admin_unit(cleaned, unit_type="district")


def resolve_admin_location(
    raw_province: str | None = None,
    raw_district: str | None = None,
    location_hint: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve canonical (province, district) from explicit fields or a combined string.

    Handles common Turkish patterns such as:
    - ``raw_province='AYDIN', raw_district='KUŞADASI'`` -> ``('Aydın', 'Kuşadası')``
    - ``raw_province='TR-06'`` -> ``('Ankara', None)``
    - ``location_hint='Akşehir/Konya'`` -> ``('Konya', 'Akşehir')``
    - ``location_hint='İzmir, Selçuk'`` -> ``('İzmir', 'Selçuk')``
    """
    province = resolve_province(raw_province)
    district = resolve_district(raw_district, province=province)

    # If only district was provided and is unambiguous nationally, infer its province.
    if province is None and district is not None:
        for prov_name, d_map in _districts_index_by_province().items():
            if normalize_lookup_key(district) in d_map:
                province = prov_name
                break

    if (province is None or district is None) and location_hint:
        tokens = [
            normalize_whitespace(tok)
            for tok in re.split(r"[/,\-–—()]+", location_hint)
            if tok and tok.strip()
        ]
        # Pass 1: find province if missing (prefer right-most token like "Seyhan/Adana").
        if province is None:
            for tok in reversed(tokens):
                found = resolve_province(tok)
                if found is not None:
                    province = found
                    break
        # Pass 2: find district using resolved province.
        if district is None:
            for tok in reversed(tokens):
                if province and normalize_lookup_key(tok) == normalize_lookup_key(
                    province
                ):
                    continue
                found_d = resolve_district(tok, province=province)
                if found_d is not None:
                    district = found_d
                    break

    return province, district


def validate_turkey_coords(
    lat: float | str | None,
    lon: float | str | None,
) -> tuple[float | None, float | None]:
    """Parse and validate coordinates within Türkiye's geographic bounding box."""
    if lat is None or lon is None or lat == "" or lon == "":
        return None, None
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return None, None

    if not (
        TURKEY_LAT_BOUNDS[0] <= lat_f <= TURKEY_LAT_BOUNDS[1]
        and TURKEY_LON_BOUNDS[0] <= lon_f <= TURKEY_LON_BOUNDS[1]
    ):
        return None, None

    return lat_f, lon_f


def make_stable_record_id(*parts: str | None) -> str:
    """Create a deterministic, human-readable + hash-suffixed record ID when no native ID exists."""
    cleaned = [normalize_lookup_key(p) for p in parts if p and p.strip()]
    joined = "|".join(cleaned)
    slug = _SLUG_NON_ALNUM_RE.sub("_", "_".join(cleaned)).strip("_")[:48] or "item"
    short_hash = hashlib.sha1(joined.encode("utf-8")).hexdigest()[:8]
    return f"{slug}_{short_hash}"
