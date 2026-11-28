"""Source-independent semantic resolvers for Türkiye administrative units.

Each resolver targets one explicit coding system or concept and returns a
traceable :class:`poi_normalization.models.SemanticResolution`. Callers
(source semantic profiles) are responsible for deciding which coding system
applies to a given source field; these functions never inspect source IDs or
guess across coding systems.
"""

from __future__ import annotations

import re
from collections import defaultdict
from functools import lru_cache

from poi_normalization.models import SemanticResolution
from poi_normalization.normalizers.values import (
    normalize_lookup_key,
    normalize_whitespace,
)
from poi_normalization.reference_data.turkey_admin_units import (
    TURKEY_ADMIN_METADATA,
    TURKEY_ADMIN_UNITS,
    TURKEY_PROVINCE_CODES,
    AdminUnit,
)

PLATE_CODE_SYSTEM = "tr_plate_code"
ISO_3166_2_TR_SYSTEM = "iso_3166_2_tr"
TURKEY_ADMIN_NAME_SYSTEM = "tr_admin_name"

_PLATE_CODE_PATTERN = re.compile(r"^[0-9]{2}$")
_ISO_3166_2_TR_PATTERN = re.compile(r"^[Tt][Rr]-([0-9]{2})$")


def _reference_version() -> str:
    return str(TURKEY_ADMIN_METADATA["dataset_version"])


@lru_cache(maxsize=1)
def _get_admin_name_indexes() -> tuple[
    dict[str, tuple[AdminUnit, ...]],
    dict[str, tuple[AdminUnit, ...]],
]:
    provinces_by_key: dict[str, list[AdminUnit]] = defaultdict(list)
    districts_by_key: dict[str, list[AdminUnit]] = defaultdict(list)

    for unit in TURKEY_ADMIN_UNITS:
        key = normalize_lookup_key(unit.name)
        if unit.unit_type == "province":
            provinces_by_key[key].append(unit)
        else:
            districts_by_key[key].append(unit)

    return (
        {key: tuple(items) for key, items in provinces_by_key.items()},
        {key: tuple(items) for key, items in districts_by_key.items()},
    )


def resolve_province_by_plate_code(value: str) -> SemanticResolution:
    """Resolve a two-digit zero-padded Türkiye province plate code (``'01'``–``'81'``).

    Does not accept ISO 3166-2 strings such as ``'TR-35'``; use
    :func:`resolve_province_by_iso_code` for ISO codes.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    cleaned = normalize_whitespace(value)
    version = _reference_version()

    if not _PLATE_CODE_PATTERN.fullmatch(cleaned):
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unsupported_representation",
            code_system=PLATE_CODE_SYSTEM,
            reference_version=version,
        )

    province_name = TURKEY_PROVINCE_CODES.get(cleaned)
    if province_name is None:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unknown_value",
            code_system=PLATE_CODE_SYSTEM,
            reference_version=version,
        )

    return SemanticResolution(
        status="resolved",
        original_value=value,
        resolved_value=province_name,
        concept_type="province",
        code_system=PLATE_CODE_SYSTEM,
        reference_version=version,
    )


def resolve_province_by_iso_code(value: str) -> SemanticResolution:
    """Resolve an ISO 3166-2:TR province code (``'TR-01'``–``'TR-81'``).

    Does not accept bare two-digit plate codes such as ``'35'``; use
    :func:`resolve_province_by_plate_code` for plate codes.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    cleaned = normalize_whitespace(value)
    version = _reference_version()

    match = _ISO_3166_2_TR_PATTERN.fullmatch(cleaned)
    if match is None:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unsupported_representation",
            code_system=ISO_3166_2_TR_SYSTEM,
            reference_version=version,
        )

    province_name = TURKEY_PROVINCE_CODES.get(match.group(1))
    if province_name is None:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unknown_value",
            code_system=ISO_3166_2_TR_SYSTEM,
            reference_version=version,
        )

    return SemanticResolution(
        status="resolved",
        original_value=value,
        resolved_value=province_name,
        concept_type="province",
        code_system=ISO_3166_2_TR_SYSTEM,
        reference_version=version,
    )


def resolve_province_by_name(value: str) -> SemanticResolution:
    """Resolve a Türkiye province name variant to its canonical reference name.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    version = _reference_version()
    lookup_key = normalize_lookup_key(value)
    if not lookup_key:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unsupported_representation",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    provinces_by_key, _ = _get_admin_name_indexes()
    matches = provinces_by_key.get(lookup_key, ())

    if not matches:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="unknown_value",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    if len(matches) > 1:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="province",
            reason="ambiguous_value",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    return SemanticResolution(
        status="resolved",
        original_value=value,
        resolved_value=matches[0].name,
        concept_type="province",
        code_system=TURKEY_ADMIN_NAME_SYSTEM,
        reference_version=version,
    )


def resolve_district_by_name(
    value: str,
    *,
    province: str | None = None,
) -> SemanticResolution:
    """Resolve a Türkiye district name variant to its canonical reference name.

    When ``province`` is omitted, returns ``status="unresolved"`` with
    ``reason="ambiguous_value"`` if the district name exists in more than one
    province (for example ``'Edremit'`` or ``'Merkez'``). When ``province`` is
    provided, disambiguates within that province only.

    Raises:
        TypeError: If ``value`` is not a ``str`` or ``province`` is neither
            ``str`` nor ``None``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    if province is not None and not isinstance(province, str):
        raise TypeError(
            f"Expected str or None for province, got {type(province).__name__}"
        )

    version = _reference_version()
    lookup_key = normalize_lookup_key(value)
    if not lookup_key:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="district",
            reason="unsupported_representation",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    _, districts_by_key = _get_admin_name_indexes()
    matches = districts_by_key.get(lookup_key, ())

    if province is not None:
        province_resolution = resolve_province_by_name(province)
        if province_resolution.status != "resolved":
            return SemanticResolution(
                status="unresolved",
                original_value=value,
                concept_type="district",
                reason="missing_context",
                code_system=TURKEY_ADMIN_NAME_SYSTEM,
                reference_version=version,
            )
        canonical_province = province_resolution.resolved_value
        matches = tuple(unit for unit in matches if unit.province == canonical_province)

    if not matches:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="district",
            reason="unknown_value",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    if len(matches) > 1:
        return SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="district",
            reason="ambiguous_value",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version=version,
        )

    return SemanticResolution(
        status="resolved",
        original_value=value,
        resolved_value=matches[0].name,
        concept_type="district",
        code_system=TURKEY_ADMIN_NAME_SYSTEM,
        reference_version=version,
    )


def get_provinces_for_district(value: str) -> tuple[str, ...]:
    """Return canonical parent provinces containing a district matching ``value``.

    Returns an empty tuple when ``value`` is empty or does not match any
    district in the Türkiye reference dataset.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    lookup_key = normalize_lookup_key(value)
    if not lookup_key:
        return ()

    _, districts_by_key = _get_admin_name_indexes()
    return tuple(unit.province for unit in districts_by_key.get(lookup_key, ()))
