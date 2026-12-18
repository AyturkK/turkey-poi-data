import unicodedata
from typing import Any


def clean_text(value: Any) -> str | None:
    if value is None:
        return None

    if isinstance(value, bool):
        raise TypeError("Boolean values are not valid text input.")
    
    normalized = unicodedata.normalize("NFC", str(value))
    
    cleaned = " ".join(normalized.split())
    
    return cleaned or None
