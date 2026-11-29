"""Validity quality rules for geometry, addresses, contacts, and timestamps."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from poi_normalization.models import ContactPoint, Geometry, NormalizedRecord
from poi_normalization.normalizers.values import normalize_lookup_key
from poi_quality.models import QualityContext, RuleResult
from poi_quality.protocols import FunctionRule, QualityRule

_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHONE_ALLOWED_PATTERN = re.compile(r"^[0-9+\-(). /;]+$")
_TR_POSTAL_CODE_PATTERN = re.compile(r"^[0-9]{5}$")
_GENERIC_POSTAL_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 -]{1,14}[A-Za-z0-9]$")
_COUNTRY_ALPHA_PATTERN = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿİıŞşĞğÇçÖöÜü .-]{2,60}$")
_TURKEY_COUNTRY_KEYS = frozenset({"tr", "turkey", "turkiye"})
_EPOCH_ZERO_UTC = datetime(1970, 1, 1, tzinfo=timezone.utc)
_FUTURE_CLOCK_SKEW = timedelta(days=1)


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _validate_position(position: Any) -> list[str]:
    if not isinstance(position, (list, tuple)) or len(position) < 2:
        return ["Position must contain at least [longitude, latitude]."]

    issues: list[str] = []
    
    lon, lat = position[0], position[1]
    if not (_is_finite_number(lon) and _is_finite_number(lat)):
        issues.append(f"Position contains non-finite or non-numeric coordinates: {position!r}.")
        
        for idx, ordinate in enumerate(position[2:], start=2):
            if not _is_finite_number(ordinate):
                issues.append(
                    f"Position ordinate[{idx}] is not a finite number: {ordinate!r}."
                )

        return issues

    if not (-180.0 <= float(lon) <= 180.0):
        issues.append(f"Longitude {lon} is out of valid range [-180, 180].")
    if not (-90.0 <= float(lat) <= 90.0):
        issues.append(f"Latitude {lat} is out of valid range [-90, 90].")
    for idx, ordinate in enumerate(position[2:], start=2):
        if not _is_finite_number(ordinate):
            issues.append(
                f"Position ordinate[{idx}] is not a finite number: {ordinate!r}."
            )
    return issues


def _validate_line_coords(coords: Any, *, min_points: int = 2) -> list[str]:
    if not isinstance(coords, list) or len(coords) < min_points:
        return [f"Line requires at least {min_points} positions."]
    issues: list[str] = []
    for pos in coords:
        issues.extend(_validate_position(pos))
    return issues


def _validate_polygon_coords(rings: Any) -> list[str]:
    if not isinstance(rings, list) or not rings:
        return ["Polygon requires at least one linear ring."]
    issues: list[str] = []
    for ring_index, ring in enumerate(rings):
        if not isinstance(ring, list) or len(ring) < 4:
            issues.append(f"Polygon ring[{ring_index}] requires at least 4 positions.")
            continue
        ring_pos_issues: list[str] = []
        for pos in ring:
            ring_pos_issues.extend(_validate_position(pos))
        issues.extend(ring_pos_issues)
        if ring_pos_issues:
            continue

        dimensions = {len(pos) for pos in ring}
        if len(dimensions) > 1:
            issues.append(
                f"Polygon ring[{ring_index}] has inconsistent coordinate dimensions: "
                f"{sorted(dimensions)}."
            )
            continue

        first_pos = [float(ordinate) for ordinate in ring[0]]
        last_pos = [float(ordinate) for ordinate in ring[-1]]
        if first_pos != last_pos:
            issues.append(
                f"Polygon ring[{ring_index}] is not closed (first and last positions differ)."
            )
    return issues


def _validate_geometry(geometry: Geometry) -> list[str]:
    gtype = geometry.type
    coords = geometry.coordinates

    if gtype == "Point":
        return _validate_position(coords)

    if gtype == "MultiPoint":
        if not isinstance(coords, list) or not coords:
            return ["MultiPoint requires at least one position."]
        issues: list[str] = []
        for pos in coords:
            issues.extend(_validate_position(pos))
        return issues

    if gtype == "LineString":
        return _validate_line_coords(coords, min_points=2)

    if gtype == "MultiLineString":
        if not isinstance(coords, list) or not coords:
            return ["MultiLineString requires at least one LineString."]
        issues = []
        for line in coords:
            issues.extend(_validate_line_coords(line, min_points=2))
        return issues

    if gtype == "Polygon":
        return _validate_polygon_coords(coords)

    if gtype == "MultiPolygon":
        if not isinstance(coords, list) or not coords:
            return ["MultiPolygon requires at least one Polygon."]
        issues = []
        for polygon in coords:
            issues.extend(_validate_polygon_coords(polygon))
        return issues

    if gtype == "GeometryCollection":
        if not isinstance(geometry.geometries, list):
            return ["GeometryCollection requires a list of geometries."]
        issues = []
        for member in geometry.geometries:
            if not isinstance(member, Geometry):
                issues.append(
                    f"GeometryCollection member is not a Geometry: {member!r}."
                )
                continue
            issues.extend(_validate_geometry(member))
        return issues

    return [f"Unsupported geometry type: {gtype!r}."]


def _iter_valid_positions(geometry: Geometry) -> list[tuple[float, float]]:
    """Extract all finite (lon, lat) positions from any GeoJSON geometry type."""
    positions: list[tuple[float, float]] = []

    def _collect_from_coords(node: Any, depth: int) -> None:
        if depth == 0:
            if (
                isinstance(node, (list, tuple))
                and len(node) >= 2
                and _is_finite_number(node[0])
                and _is_finite_number(node[1])
            ):
                positions.append((float(node[0]), float(node[1])))
            return
        if isinstance(node, list):
            for child in node:
                _collect_from_coords(child, depth - 1)

    depth_by_type = {
        "Point": 0,
        "MultiPoint": 1,
        "LineString": 1,
        "MultiLineString": 2,
        "Polygon": 2,
        "MultiPolygon": 3,
    }
    if geometry.type == "GeometryCollection":
        for member in geometry.geometries or ():
            positions.extend(_iter_valid_positions(member))
    else:
        _collect_from_coords(geometry.coordinates, depth_by_type[geometry.type])

    return positions


def check_geometry_validity(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Validate GeoJSON structure and WGS84 coordinate bounds for any geometry type."""
    del context
    if record.geometry is None:
        return RuleResult(
            rule_id="validity.geometry_structure",
            dimension="validity",
            status="not_applicable",
            message="Geometry is absent; structural validity check is not applicable.",
            fields=["geometry"],
        )

    issues = _validate_geometry(record.geometry)
    if issues:
        return RuleResult(
            rule_id="validity.geometry_structure",
            dimension="validity",
            status="failed",
            message=f"Geometry ({record.geometry.type}) failed structural/coordinate validation.",
            fields=["geometry"],
            details={
                "geometry_type": record.geometry.type,
                "issues": issues,
            },
        )

    return RuleResult(
        rule_id="validity.geometry_structure",
        dimension="validity",
        status="passed",
        message=f"Geometry ({record.geometry.type}) has valid GeoJSON structure and WGS84 coordinates.",
        fields=["geometry"],
        details={"geometry_type": record.geometry.type},
    )


def check_geometry_expected_bounds(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check whether valid geometry coordinates lie within configured expected bounds."""
    if record.geometry is None or context.expected_bounds is None:
        return RuleResult(
            rule_id="validity.geometry_expected_bounds",
            dimension="validity",
            status="not_applicable",
            message="Geometry or expected_bounds is absent; bounds check is not applicable.",
            fields=["geometry"],
        )

    if _validate_geometry(record.geometry):
        return RuleResult(
            rule_id="validity.geometry_expected_bounds",
            dimension="validity",
            status="not_applicable",
            message="Geometry is structurally invalid; expected bounds check is skipped.",
            fields=["geometry"],
        )

    positions = _iter_valid_positions(record.geometry)
    if not positions:
        return RuleResult(
            rule_id="validity.geometry_expected_bounds",
            dimension="validity",
            status="not_applicable",
            message="Geometry contains no positions to check against expected bounds.",
            fields=["geometry"],
        )

    min_lon, min_lat, max_lon, max_lat = context.expected_bounds
    outside_count = sum(
        1
        for lon, lat in positions
        if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat)
    )
    if outside_count:
        return RuleResult(
            rule_id="validity.geometry_expected_bounds",
            dimension="validity",
            status="warning",
            message=(
                f"{outside_count} of {len(positions)} geometry position(s) fall "
                "outside configured expected_bounds."
            ),
            fields=["geometry"],
            details={
                "outside_count": outside_count,
                "position_count": len(positions),
                "expected_bounds": list(context.expected_bounds),
            },
        )

    return RuleResult(
        rule_id="validity.geometry_expected_bounds",
        dimension="validity",
        status="passed",
        message="All geometry positions fall within configured expected_bounds.",
        fields=["geometry"],
        details={"position_count": len(positions)},
    )


def _validate_contact(contact: ContactPoint) -> str | None:
    value = contact.value.strip()
    if not value:
        return f"Empty {contact.contact_type} contact value."

    if contact.contact_type == "email":
        if not _EMAIL_PATTERN.fullmatch(value):
            return f"Invalid email format: {value!r}."
        return None

    if contact.contact_type == "website":
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or "." not in parsed.hostname:
            return f"Invalid website URL: {value!r}."
        return None

    if contact.contact_type in {"phone", "fax"}:
        if not _PHONE_ALLOWED_PATTERN.fullmatch(value):
            return f"Invalid characters in {contact.contact_type}: {value!r}."
        # Support OSM semicolon-separated numbers by validating each segment.
        segments = [seg.strip() for seg in value.split(";") if seg.strip()]
        if not segments:
            return f"Empty {contact.contact_type} value."
        for segment in segments:
            digits = sum(ch.isdigit() for ch in segment)
            if not (7 <= digits <= 15):
                return (
                    f"Unexpected digit count ({digits}) in {contact.contact_type}: "
                    f"{segment!r}."
                )
        return None

    if contact.contact_type == "social":
        if "://" in value:
            parsed = urlparse(value)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                return f"Invalid social URL: {value!r}."
        elif any(ch.isspace() for ch in value):
            return f"Invalid social handle containing whitespace: {value!r}."
        return None

    return None


def check_contacts_validity(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check basic format validity of contact points."""
    del context
    if not record.contacts:
        return RuleResult(
            rule_id="validity.contacts_format",
            dimension="validity",
            status="not_applicable",
            message="Record has no contacts; contact format validation is not applicable.",
            fields=["contacts"],
        )

    issues: list[str] = []
    affected_fields: list[str] = []
    for index, contact in enumerate(record.contacts):
        error = _validate_contact(contact)
        if error is not None:
            issues.append(error)
            affected_fields.append(f"contacts[{index}]")

    if issues:
        return RuleResult(
            rule_id="validity.contacts_format",
            dimension="validity",
            status="failed",
            message=f"{len(issues)} contact point(s) failed format validation.",
            fields=affected_fields,
            details={"issues": issues},
        )

    return RuleResult(
        rule_id="validity.contacts_format",
        dimension="validity",
        status="passed",
        message="All contact points passed basic format validation.",
        fields=["contacts"],
        details={"contact_count": len(record.contacts)},
    )


def check_addresses_validity(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check basic format validity of populated address fields."""
    del context
    if not record.addresses:
        return RuleResult(
            rule_id="validity.address_format",
            dimension="validity",
            status="not_applicable",
            message="Record has no addresses; address format validation is not applicable.",
            fields=["addresses"],
        )

    failures: list[str] = []
    warnings: list[str] = []
    affected_fields: list[str] = []

    for index, address in enumerate(record.addresses):
        prefix = f"addresses[{index}]"
        has_any_content = False

        if address.country is not None:
            has_any_content = True
            country = address.country.strip()
            if not country or not _COUNTRY_ALPHA_PATTERN.fullmatch(country):
                failures.append(f"{prefix}.country has invalid format: {address.country!r}.")
                affected_fields.append(f"{prefix}.country")

        if address.postal_code is not None:
            has_any_content = True
            postcode = address.postal_code.strip()
            country_key = (
                normalize_lookup_key(address.country)
                if address.country is not None
                else ""
            )
            if country_key in _TURKEY_COUNTRY_KEYS:
                if not _TR_POSTAL_CODE_PATTERN.fullmatch(postcode):
                    failures.append(
                        f"{prefix}.postal_code is not a valid 5-digit TR postal code: "
                        f"{address.postal_code!r}."
                    )
                    affected_fields.append(f"{prefix}.postal_code")
            elif not _GENERIC_POSTAL_CODE_PATTERN.fullmatch(postcode):
                failures.append(
                    f"{prefix}.postal_code has invalid format: {address.postal_code!r}."
                )
                affected_fields.append(f"{prefix}.postal_code")

        for field_name in (
            "province",
            "district",
            "neighborhood",
            "street",
            "house_number",
            "formatted",
        ):
            value = getattr(address, field_name)
            if isinstance(value, str) and value.strip():
                has_any_content = True

        if any(component.value.strip() for component in address.components):
            has_any_content = True

        if not has_any_content:
            warnings.append(f"{prefix} is empty (no populated fields or components).")
            affected_fields.append(prefix)

    if failures:
        return RuleResult(
            rule_id="validity.address_format",
            dimension="validity",
            status="failed",
            message=f"{len(failures)} address format error(s) detected.",
            fields=affected_fields,
            details={"failures": failures, "warnings": warnings},
        )

    if warnings:
        return RuleResult(
            rule_id="validity.address_format",
            dimension="validity",
            status="warning",
            message=f"{len(warnings)} empty address entry/entries detected.",
            fields=affected_fields,
            details={"warnings": warnings},
        )

    return RuleResult(
        rule_id="validity.address_format",
        dimension="validity",
        status="passed",
        message="All addresses passed basic format validation.",
        fields=["addresses"],
        details={"address_count": len(record.addresses)},
    )


def _normalize_to_utc(dt: datetime) -> datetime | None:
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def check_timestamps_validity(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Validate that record timestamps are timezone-aware and not implausible."""
    reference_time = context.reference_time or datetime.now(timezone.utc)
    ref_utc = _normalize_to_utc(reference_time) or reference_time.replace(
        tzinfo=timezone.utc
    )

    failures: list[str] = []
    warnings: list[str] = []
    affected_fields: list[str] = []

    retrieved_utc = _normalize_to_utc(record.retrieved_at)
    if retrieved_utc is None:
        warnings.append("retrieved_at is timezone-naive.")
        affected_fields.append("retrieved_at")
    elif retrieved_utc > ref_utc + _FUTURE_CLOCK_SKEW:
        failures.append("retrieved_at is in the future relative to reference_time.")
        affected_fields.append("retrieved_at")

    if record.source_updated_at is not None:
        updated_utc = _normalize_to_utc(record.source_updated_at)
        if updated_utc is None:
            warnings.append("source_updated_at is timezone-naive.")
            affected_fields.append("source_updated_at")
        else:
            if updated_utc <= _EPOCH_ZERO_UTC:
                failures.append("source_updated_at is at or before Unix epoch zero.")
                affected_fields.append("source_updated_at")
            elif updated_utc > ref_utc + _FUTURE_CLOCK_SKEW:
                failures.append(
                    "source_updated_at is in the future relative to reference_time."
                )
                affected_fields.append("source_updated_at")

    if failures:
        return RuleResult(
            rule_id="validity.timestamps_valid",
            dimension="validity",
            status="failed",
            message="One or more record timestamps are implausible.",
            fields=affected_fields,
            details={"failures": failures, "warnings": warnings},
        )

    if warnings:
        return RuleResult(
            rule_id="validity.timestamps_valid",
            dimension="validity",
            status="warning",
            message="One or more record timestamps lack timezone information.",
            fields=affected_fields,
            details={"warnings": warnings},
        )

    return RuleResult(
        rule_id="validity.timestamps_valid",
        dimension="validity",
        status="passed",
        message="Record timestamps are valid.",
        fields=["retrieved_at"]
        + (["source_updated_at"] if record.source_updated_at is not None else []),
    )


DEFAULT_VALIDITY_RULES: tuple[QualityRule, ...] = (
    FunctionRule("validity.geometry_structure", "validity", check_geometry_validity),
    FunctionRule(
        "validity.geometry_expected_bounds",
        "validity",
        check_geometry_expected_bounds,
    ),
    FunctionRule("validity.contacts_format", "validity", check_contacts_validity),
    FunctionRule("validity.address_format", "validity", check_addresses_validity),
    FunctionRule("validity.timestamps_valid", "validity", check_timestamps_validity),
)
