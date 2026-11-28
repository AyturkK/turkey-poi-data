"""Value normalization helpers for cross-source text comparison."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from functools import lru_cache

from poi_normalization.reference_data.turkey_admin_units import (
    TURKEY_ADMIN_UNITS,
    TURKEY_PROVINCE_CODES,
    AdminUnit,
)

_TURKISH_CASE_MAP = str.maketrans({"İ": "i", "I": "ı"})
_SUPPORTED_ADMIN_UNIT_TYPES = frozenset({"province", "district"})
_TURKEY_PROVINCE_CODE_PATTERN = re.compile(r"(?:[Tt][Rr]-)?([0-9]{2})")


def _is_latin_letter(char: str) -> bool:
    """Return True if ``char`` is a Unicode Latin letter."""
    return unicodedata.category(char).startswith("L") and "LATIN" in unicodedata.name(
        char, ""
    )


def _strip_latin_combining_marks(text: str) -> str:
    """Remove combining nonspacing marks attached to Latin letters only.

    Non-Latin combining marks (such as Arabic/Hebrew vowel or consonant marks,
    Devanagari matras/virama, Japanese voiced sound marks, or Cyrillic breve)
    are preserved and canonically recomposed to NFC.
    """
    result: list[str] = []
    in_latin_cluster = False

    for char in unicodedata.normalize("NFD", text):
        if unicodedata.category(char) == "Mn":
            if in_latin_cluster:
                continue
            result.append(char)
        else:
            in_latin_cluster = _is_latin_letter(char)
            result.append(char)

    return unicodedata.normalize("NFC", "".join(result))


def normalize_whitespace(value: str) -> str:
    """Return a form-normalized string with trimmed and collapsed whitespace.

    Applies Unicode NFKC normalization, strips leading and trailing whitespace,
    and collapses internal whitespace runs into a single space without altering
    letter case, accents, or semantic meaning.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str, got {type(value).__name__}")

    return " ".join(unicodedata.normalize("NFKC", value).split())


def normalize_lookup_key(value: str) -> str:
    """Return a normalized lookup key for cross-source text comparison.

    Normalizes Unicode representation, handles Turkish dotted/dotless I
    variants explicitly, removes combining diacritical marks on Latin letters
    while preserving meaningful combining marks in non-Latin scripts, trims
    surrounding whitespace, and collapses internal whitespace runs into a
    single space.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str, got {type(value).__name__}")

    normalized = unicodedata.normalize("NFKC", value)
    normalized = normalized.translate(_TURKISH_CASE_MAP).casefold()
    normalized = _strip_latin_combining_marks(normalized)
    normalized = normalized.replace("ı", "i")
    return " ".join(normalized.split())


def resolve_turkey_province_code(value: str) -> str | None:
    """Resolve a zero-padded Türkiye province code (e.g. ``'35'`` or ``'TR-35'``).

    Accepts two-digit zero-padded Turkish province codes with an optional
    case-insensitive ``TR-`` prefix and surrounding whitespace. Returns the
    canonical province name if valid, otherwise ``None``.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    cleaned = value.strip()
    match = _TURKEY_PROVINCE_CODE_PATTERN.fullmatch(cleaned)
    if match is None:
        return None

    return TURKEY_PROVINCE_CODES.get(match.group(1))


@lru_cache(maxsize=1)
def _get_turkey_admin_index() -> dict[str | None, dict[str, tuple[AdminUnit, ...]]]:
    by_all: dict[str, list[AdminUnit]] = defaultdict(list)
    by_province: dict[str, list[AdminUnit]] = defaultdict(list)
    by_district: dict[str, list[AdminUnit]] = defaultdict(list)

    for unit in TURKEY_ADMIN_UNITS:
        key = normalize_lookup_key(unit.name)
        by_all[key].append(unit)
        if unit.unit_type == "province":
            by_province[key].append(unit)
        else:
            by_district[key].append(unit)

    return {
        None: {k: tuple(v) for k, v in by_all.items()},
        "province": {k: tuple(v) for k, v in by_province.items()},
        "district": {k: tuple(v) for k, v in by_district.items()},
    }


def resolve_turkey_admin_unit(
    value: str,
    unit_type: str | None = None,
) -> str | None:
    """Resolve a Turkish province or district name to its canonical spelling.

    Uses ``normalize_lookup_key`` to compare ``value`` against the reference
    dataset of Türkiye's provinces and districts. Returns ``None`` when the
    input is empty, does not match any reference unit, or matches multiple
    distinct administrative units ambiguously.

    Args:
        value: Raw administrative unit name to resolve.
        unit_type: Optional unit filter (``"province"``, ``"district"``, or
            ``None`` to search both).

    Raises:
        TypeError: If ``value`` is not a ``str`` or ``unit_type`` is neither
            ``str`` nor ``None``.
        ValueError: If ``unit_type`` is not one of ``"province"`` or
            ``"district"``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str for value, got {type(value).__name__}")

    if unit_type is not None:
        if not isinstance(unit_type, str):
            raise TypeError(
                f"Expected str or None for unit_type, got {type(unit_type).__name__}"
            )
        if unit_type not in _SUPPORTED_ADMIN_UNIT_TYPES:
            raise ValueError(
                f"Unsupported unit_type: {unit_type!r}. "
                "Expected 'province', 'district', or None."
            )

    lookup_key = normalize_lookup_key(value)
    if not lookup_key:
        return None

    matches = _get_turkey_admin_index()[unit_type].get(lookup_key, ())
    if len(matches) != 1:
        return None

    return matches[0].name
