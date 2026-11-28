import json
import unicodedata
from pathlib import Path

import pytest

from poi_normalization.normalizers.values import (
    normalize_lookup_key,
    resolve_turkey_admin_unit,
    resolve_turkey_province_code,
)
from poi_normalization.reference_data.turkey_admin_units import (
    TURKEY_ADMIN_METADATA,
    TURKEY_ADMIN_UNITS,
    TURKEY_DISTRICTS_BY_PROVINCE,
    TURKEY_PROVINCE_CODES,
    TURKEY_PROVINCES,
    _load_reference_data,
)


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


@pytest.mark.parametrize("raw_value", ["IZMIR", "İZMİR", "izmir", " İzmir "])
def test_resolves_izmir_variants_to_canonical_name(raw_value):
    assert resolve_turkey_admin_unit(raw_value) == "İzmir"
    assert resolve_turkey_admin_unit(raw_value, unit_type="province") == "İzmir"


@pytest.mark.parametrize("raw_value", ["ÇEŞME", "cesme", "Çeşme", "  CESME  "])
def test_resolves_cesme_variants_to_canonical_name(raw_value):
    assert resolve_turkey_admin_unit(raw_value) == "Çeşme"
    assert resolve_turkey_admin_unit(raw_value, unit_type="district") == "Çeşme"


def test_respects_province_and_district_unit_type_filters():
    assert resolve_turkey_admin_unit("İzmir", unit_type="province") == "İzmir"
    assert resolve_turkey_admin_unit("İzmir", unit_type="district") is None

    assert resolve_turkey_admin_unit("Çeşme", unit_type="district") == "Çeşme"
    assert resolve_turkey_admin_unit("Çeşme", unit_type="province") is None

    assert resolve_turkey_admin_unit("Kadıköy", unit_type="district") == "Kadıköy"
    assert resolve_turkey_admin_unit("Kadıköy", unit_type="province") is None


@pytest.mark.parametrize(
    "ambiguous_district",
    ["Edremit", "EDREMİT", "Kemalpaşa", "Yenişehir", "Gölbaşı", "Merkez"],
)
def test_returns_none_for_ambiguous_same_named_districts(ambiguous_district):
    assert resolve_turkey_admin_unit(ambiguous_district) is None
    assert resolve_turkey_admin_unit(ambiguous_district, unit_type="district") is None


@pytest.mark.parametrize("unknown_value", ["TR-35", "Atlantis", "35", "Bilinmeyen"])
def test_returns_none_for_unknown_admin_unit(unknown_value):
    assert resolve_turkey_admin_unit(unknown_value) is None
    assert resolve_turkey_admin_unit(unknown_value, unit_type="province") is None
    assert resolve_turkey_admin_unit(unknown_value, unit_type="district") is None


@pytest.mark.parametrize("empty_value", ["", "   ", "\t\n"])
def test_returns_none_for_empty_admin_unit(empty_value):
    assert resolve_turkey_admin_unit(empty_value) is None
    assert resolve_turkey_admin_unit(empty_value, unit_type="province") is None
    assert resolve_turkey_admin_unit(empty_value, unit_type="district") is None


@pytest.mark.parametrize("invalid_unit_type", ["city", "country", "PROVINCE", ""])
def test_rejects_unsupported_unit_type(invalid_unit_type):
    with pytest.raises(ValueError, match="Unsupported unit_type"):
        resolve_turkey_admin_unit("İzmir", unit_type=invalid_unit_type)


@pytest.mark.parametrize("invalid_unit_type", [123, ["province"]])
def test_rejects_non_string_unit_type(invalid_unit_type):
    with pytest.raises(TypeError):
        resolve_turkey_admin_unit("İzmir", unit_type=invalid_unit_type)


@pytest.mark.parametrize(
    "invalid_value",
    [None, 35, 3.14, ["İzmir"], {"province": "İzmir"}, b"izmir"],
)
def test_resolve_rejects_non_string_value(invalid_value):
    with pytest.raises(TypeError):
        resolve_turkey_admin_unit(invalid_value)


def test_reference_data_covers_all_81_provinces():
    assert len(TURKEY_PROVINCES) == 81
    assert len(set(TURKEY_PROVINCES)) == 81
    assert len(TURKEY_DISTRICTS_BY_PROVINCE) == 81
    assert {"Adana", "Ankara", "İstanbul", "İzmir", "Düzce"}.issubset(
        set(TURKEY_PROVINCES)
    )


def test_reference_data_structural_integrity():
    assert TURKEY_ADMIN_METADATA["source"]
    assert TURKEY_ADMIN_METADATA["license"]
    assert TURKEY_ADMIN_METADATA["accessed_at"]
    assert TURKEY_ADMIN_METADATA["province_count"] == len(TURKEY_PROVINCES) == 81

    total_districts = sum(
        len(districts) for districts in TURKEY_DISTRICTS_BY_PROVINCE.values()
    )
    assert TURKEY_ADMIN_METADATA["district_count"] == total_districts == 973
    assert len(TURKEY_ADMIN_UNITS) == len(TURKEY_PROVINCES) + total_districts

    # Every province must have at least one non-empty, unique district name.
    for province, districts in TURKEY_DISTRICTS_BY_PROVINCE.items():
        assert province == province.strip() and province
        assert len(districts) > 0
        assert len(districts) == len(set(districts))
        assert all(d == d.strip() and d for d in districts)

    # Same-named districts must remain linked to distinct parent provinces.
    edremit_provinces = {
        unit.province
        for unit in TURKEY_ADMIN_UNITS
        if unit.unit_type == "district" and unit.name == "Edremit"
    }
    assert edremit_provinces == {"Balıkesir", "Van"}


def test_reference_data_province_codes_integrity():
    expected_codes = {f"{number:02d}" for number in range(1, 82)}

    assert len(TURKEY_PROVINCE_CODES) == 81
    assert set(TURKEY_PROVINCE_CODES.keys()) == expected_codes
    assert all(
        isinstance(code, str) and len(code) == 2 and code.isascii() and code.isdigit()
        for code in TURKEY_PROVINCE_CODES
    )
    assert all(
        isinstance(name, str) and name == name.strip() and name
        for name in TURKEY_PROVINCE_CODES.values()
    )
    assert set(TURKEY_PROVINCE_CODES.values()) == set(TURKEY_PROVINCES)
    assert TURKEY_PROVINCE_CODES["01"] == "Adana"
    assert TURKEY_PROVINCE_CODES["06"] == "Ankara"
    assert TURKEY_PROVINCE_CODES["34"] == "İstanbul"
    assert TURKEY_PROVINCE_CODES["35"] == "İzmir"
    assert TURKEY_PROVINCE_CODES["81"] == "Düzce"


@pytest.mark.parametrize(
    ("raw_code", "expected"),
    [
        ("35", "İzmir"),
        ("TR-35", "İzmir"),
        ("tr-35", "İzmir"),
        ("Tr-35", "İzmir"),
        ("01", "Adana"),
        ("TR-01", "Adana"),
        ("81", "Düzce"),
        ("TR-81", "Düzce"),
        ("  35  ", "İzmir"),
        ("\tTR-06\n", "Ankara"),
    ],
)
def test_resolves_valid_turkey_province_codes(raw_code, expected):
    assert resolve_turkey_province_code(raw_code) == expected


@pytest.mark.parametrize(
    "invalid_code",
    [
        "00",
        "TR-00",
        "82",
        "TR-82",
        "TR-99",
        "1",
        "TR-1",
        "DE-35",
        "US-01",
        "TR35",
        "Atlantis",
        "İzmir",
        "",
        "   ",
        "٣٥",
    ],
)
def test_returns_none_for_invalid_turkey_province_codes(invalid_code):
    assert resolve_turkey_province_code(invalid_code) is None


@pytest.mark.parametrize(
    "invalid_value",
    [None, 35, 1, 3.14, ["35"], {"code": "35"}, b"35"],
)
def test_province_code_rejects_non_string_inputs(invalid_value):
    with pytest.raises(TypeError):
        resolve_turkey_province_code(invalid_value)


def test_strips_latin_diacritics_while_preserving_non_latin_combining_marks():
    # Latin diacritics are stripped for lookup matching.
    assert normalize_lookup_key("Café Naïve Résumé") == "cafe naive resume"
    assert normalize_lookup_key("Çeşme Kâğıthane") == "cesme kagithane"

    # Arabic combining marks (shadda U+0651, vowel marks, hamza) are preserved.
    arabic_with_marks = "مُحَمَّد"
    assert normalize_lookup_key(arabic_with_marks) == arabic_with_marks
    assert "\u0651" in normalize_lookup_key(arabic_with_marks)

    arabic_hamza_nfc = unicodedata.normalize("NFC", "أحمد")
    arabic_hamza_nfd = unicodedata.normalize("NFD", "أحمد")
    assert arabic_hamza_nfc != arabic_hamza_nfd
    assert normalize_lookup_key(arabic_hamza_nfc) == arabic_hamza_nfc
    assert normalize_lookup_key(arabic_hamza_nfd) == arabic_hamza_nfc

    # Hebrew niqqud / shin dot (U+05C1) is preserved and NFC/NFD match.
    hebrew_nfc = unicodedata.normalize("NFC", "שָׁלוֹם")
    hebrew_nfd = unicodedata.normalize("NFD", "שָׁלוֹם")
    assert normalize_lookup_key(hebrew_nfc) == hebrew_nfc
    assert normalize_lookup_key(hebrew_nfd) == hebrew_nfc
    assert "\u05c1" in normalize_lookup_key(hebrew_nfc)

    # Cyrillic combining breve (U+0306) on 'й' is preserved, unlike Latin 'ğ'.
    cyrillic_nfc = unicodedata.normalize("NFC", "Йошкар")
    cyrillic_nfd = unicodedata.normalize("NFD", "Йошкар")
    assert normalize_lookup_key(cyrillic_nfc) == "йошкар"
    assert normalize_lookup_key(cyrillic_nfd) == "йошкар"

    # Japanese Katakana voiced sound mark (U+3099) is preserved and recomposed.
    assert normalize_lookup_key("ガ") == "ガ"
    assert normalize_lookup_key("カ\u3099") == "ガ"
    assert normalize_lookup_key("ガ") != normalize_lookup_key("カ")

    # Devanagari virama (U+094D) and vowel sign (U+0947) are preserved.
    devanagari = "नमस्ते"
    assert normalize_lookup_key(devanagari) == devanagari

    # Mixed Latin + non-Latin strings strip Latin marks while keeping non-Latin marks.
    assert normalize_lookup_key("İstanbul / إسطنبول / Café") == "istanbul / إسطنبول / cafe"


def test_all_81_province_codes_resolve_to_matching_province_names():
    assert len(TURKEY_PROVINCE_CODES) == 81
    for code, expected_province in TURKEY_PROVINCE_CODES.items():
        assert expected_province in TURKEY_PROVINCES
        assert resolve_turkey_province_code(code) == expected_province
        assert resolve_turkey_province_code(f"TR-{code}") == expected_province
        assert resolve_turkey_province_code(f"tr-{code}") == expected_province


def test_admin_units_preserve_parent_province_relationships():
    province_units = [u for u in TURKEY_ADMIN_UNITS if u.unit_type == "province"]
    district_units = [u for u in TURKEY_ADMIN_UNITS if u.unit_type == "district"]

    assert len(province_units) == 81
    assert len(district_units) == 973

    for unit in province_units:
        assert unit.name == unit.province
        assert unit.province in TURKEY_DISTRICTS_BY_PROVINCE

    for unit in district_units:
        assert unit.province in TURKEY_DISTRICTS_BY_PROVINCE
        assert unit.name in TURKEY_DISTRICTS_BY_PROVINCE[unit.province]

    # Multiple same-named districts must remain linked to distinct parent provinces.
    expected_shared = {
        "Edremit": {"Balıkesir", "Van"},
        "Kemalpaşa": {"Artvin", "İzmir"},
        "Yenişehir": {"Bursa", "Diyarbakır", "Mersin"},
        "Gölbaşı": {"Adıyaman", "Ankara"},
    }
    for district_name, expected_provinces in expected_shared.items():
        linked_provinces = {
            unit.province
            for unit in district_units
            if unit.name == district_name
        }
        assert linked_provinces == expected_provinces


def _write_mock_reference(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "mock_admin_units.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_loader_rejects_duplicate_province_code(tmp_path: Path):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 2, "district_count": 2},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": ["Çeşme"]},
                {"code": "35", "name": "Ankara", "districts": ["Çankaya"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="Duplicate province code"):
        _load_reference_data(path)


def test_loader_rejects_duplicate_province_name(tmp_path: Path):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 2, "district_count": 2},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": ["Çeşme"]},
                {"code": "36", "name": "İzmir", "districts": ["Karşıyaka"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="Duplicate province name"):
        _load_reference_data(path)


def test_loader_rejects_duplicate_district_name_in_province(tmp_path: Path):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 1, "district_count": 2},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": ["Çeşme", "Çeşme"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="Duplicate district name"):
        _load_reference_data(path)


@pytest.mark.parametrize("bad_code", [35, None, "1", "350", "٣٥", "AB"])
def test_loader_rejects_invalid_province_code(tmp_path: Path, bad_code):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 1, "district_count": 1},
            "provinces": [
                {"code": bad_code, "name": "İzmir", "districts": ["Çeşme"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="Invalid province code"):
        _load_reference_data(path)


@pytest.mark.parametrize("bad_districts", ["Çeşme", None, {}, []])
def test_loader_rejects_non_list_or_empty_districts(tmp_path: Path, bad_districts):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 1, "district_count": 0},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": bad_districts},
            ],
        },
    )
    with pytest.raises(ValueError, match="non-empty list"):
        _load_reference_data(path)


@pytest.mark.parametrize("bad_district", ["", "   ", 123, None])
def test_loader_rejects_empty_or_non_string_district_name(tmp_path: Path, bad_district):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 1, "district_count": 1},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": [bad_district]},
            ],
        },
    )
    with pytest.raises(ValueError, match="Invalid district name"):
        _load_reference_data(path)


def test_loader_rejects_metadata_province_count_mismatch(tmp_path: Path):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 2, "district_count": 1},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": ["Çeşme"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="province_count"):
        _load_reference_data(path)


def test_loader_rejects_metadata_district_count_mismatch(tmp_path: Path):
    path = _write_mock_reference(
        tmp_path,
        {
            "metadata": {"province_count": 1, "district_count": 5},
            "provinces": [
                {"code": "35", "name": "İzmir", "districts": ["Çeşme"]},
            ],
        },
    )
    with pytest.raises(ValueError, match="district_count"):
        _load_reference_data(path)
