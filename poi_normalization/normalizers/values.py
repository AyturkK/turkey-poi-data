"""Value normalization helpers for cross-source text comparison."""

from __future__ import annotations

import unicodedata

_TURKISH_CASE_MAP = str.maketrans({"İ": "i", "I": "ı"})


def normalize_lookup_key(value: str) -> str:
    """Return a normalized, accent- and case-folded lookup key for matching.

    Normalizes Unicode representation, handles Turkish dotted/dotless I
    variants explicitly, removes combining diacritical marks, trims surrounding
    whitespace, and collapses internal whitespace runs into a single space.

    Raises:
        TypeError: If ``value`` is not a ``str``.
    """
    if not isinstance(value, str):
        raise TypeError(f"Expected str, got {type(value).__name__}")

    normalized = unicodedata.normalize("NFKC", value)
    normalized = normalized.translate(_TURKISH_CASE_MAP).casefold()
    normalized = unicodedata.normalize("NFKD", normalized)
    normalized = "".join(
        char for char in normalized if unicodedata.category(char) != "Mn"
    )
    normalized = normalized.replace("ı", "i")
    return " ".join(normalized.split())
