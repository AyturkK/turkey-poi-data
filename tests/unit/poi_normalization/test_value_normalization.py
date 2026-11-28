import unicodedata

import pytest

from poi_normalization.normalizers.values import normalize_lookup_key


def test_izmir_variants_produce_same_lookup_key():
    variants = ["IZMIR", "İZMİR", "İzmir", " izmir "]
    keys = [normalize_lookup_key(variant) for variant in variants]

    assert len(set(keys)) == 1
    assert keys[0] == "izmir"


def test_handles_turkish_dotted_and_dotless_i_characters():
    assert normalize_lookup_key("I") == "i"
    assert normalize_lookup_key("İ") == "i"
    assert normalize_lookup_key("ı") == "i"
    assert normalize_lookup_key("i") == "i"

    # Guard against Python's default lower/casefold leaving a combining dot (U+0307).
    assert "\u0307" not in normalize_lookup_key("İZMİR")

    igdir_variants = ["IĞDIR", "Iğdır", "ığdır", "İğdır", "igdir"]
    assert {normalize_lookup_key(v) for v in igdir_variants} == {"igdir"}

    diyarbakir_variants = ["DİYARBAKIR", "DIYARBAKIR", "Diyarbakır", "diyarbakir"]
    assert {normalize_lookup_key(v) for v in diyarbakir_variants} == {"diyarbakir"}


def test_composed_and_decomposed_unicode_produce_same_lookup_key():
    composed_izmir = unicodedata.normalize("NFC", "İzmir")
    decomposed_izmir = unicodedata.normalize("NFD", "İzmir")
    assert composed_izmir != decomposed_izmir
    assert normalize_lookup_key(composed_izmir) == normalize_lookup_key(
        decomposed_izmir
    )

    composed_cesme = unicodedata.normalize("NFC", "Çeşme")
    decomposed_cesme = unicodedata.normalize("NFD", "Çeşme")
    assert composed_cesme != decomposed_cesme
    assert normalize_lookup_key(composed_cesme) == "cesme"
    assert normalize_lookup_key(decomposed_cesme) == "cesme"

    composed_kagithane = unicodedata.normalize("NFC", "Kâğıthane")
    decomposed_kagithane = unicodedata.normalize("NFD", "Kâğıthane")
    assert normalize_lookup_key(composed_kagithane) == "kagithane"
    assert normalize_lookup_key(decomposed_kagithane) == "kagithane"

    # Pre-lowercased Python output for 'İ' ('i' + U+0307) should still match.
    assert normalize_lookup_key("i\u0307zmir") == "izmir"


def test_collapses_multiple_consecutive_whitespaces():
    assert normalize_lookup_key("Kadıköy   İstanbul") == "kadikoy istanbul"
    assert normalize_lookup_key("Alaçatı\t\tÇeşme\n  İzmir") == "alacati cesme izmir"
    assert normalize_lookup_key("A\u00a0\u00a0B") == "a b"


def test_strips_leading_and_trailing_whitespace():
    assert normalize_lookup_key("   Çeşme   ") == "cesme"
    assert normalize_lookup_key("\t\n  İzmir \r\n") == "izmir"


def test_empty_string_returns_empty_string():
    assert normalize_lookup_key("") == ""


def test_whitespace_only_string_returns_empty_string():
    assert normalize_lookup_key("     ") == ""
    assert normalize_lookup_key("\t\n\r \u00a0 ") == ""


def test_does_not_mutate_input_and_is_deterministic():
    original = "  İZMİR   Çeşme  "
    snapshot = str(original)

    first = normalize_lookup_key(original)
    second = normalize_lookup_key(original)

    assert original == snapshot
    assert first == second == "izmir cesme"


@pytest.mark.parametrize(
    "invalid_value",
    [None, 123, 3.14, ["İzmir"], {"city": "İzmir"}, b"izmir"],
)
def test_rejects_non_string_inputs(invalid_value):
    with pytest.raises(TypeError):
        normalize_lookup_key(invalid_value)
