import struct
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from poi_acquisition.models import CaptureResult
from poi_normalization.adapters.osm import OSMNormalizer
from poi_normalization.adapters.overture import OvertureNormalizer
from poi_normalization.models import (
    Address,
    AddressComponent,
    NormalizedRecord,
    SemanticResolution,
)
from poi_normalization.normalizers.values import normalize_whitespace
from poi_normalization.reference_data.turkey_admin_units import TURKEY_ADMIN_METADATA
from poi_normalization.semantic.profiles import (
    OSMSemanticProfile,
    OvertureSemanticProfile,
    apply_semantic_normalization,
    get_semantic_profile,
    register_semantic_profile,
)
from poi_normalization.semantic.resolvers import (
    ISO_3166_2_TR_SYSTEM,
    PLATE_CODE_SYSTEM,
    TURKEY_ADMIN_NAME_SYSTEM,
    resolve_district_by_name,
    resolve_province_by_iso_code,
    resolve_province_by_name,
    resolve_province_by_plate_code,
)


def _wkb_point(lon: float, lat: float) -> bytes:
    return struct.pack("<BIdd", 1, 1, lon, lat)


# ---------------------------------------------------------------------------
# Layer 3: Form / whitespace normalization
# ---------------------------------------------------------------------------


def test_normalize_whitespace_preserves_case_and_meaning():
    assert normalize_whitespace("  İzmir  ") == "İzmir"
    assert normalize_whitespace("İZMİR") == "İZMİR"
    assert normalize_whitespace("  35  ") == "35"
    assert normalize_whitespace("\tTR-35\n") == "TR-35"
    assert normalize_whitespace("Alaçatı   Çeşme") == "Alaçatı Çeşme"
    assert normalize_whitespace("   ") == ""

    with pytest.raises(TypeError):
        normalize_whitespace(35)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Layer 4: Source-independent shared resolvers
# ---------------------------------------------------------------------------


def test_resolve_province_by_plate_code():
    res = resolve_province_by_plate_code("35")
    assert res.status == "resolved"
    assert res.resolved_value == "İzmir"
    assert res.original_value == "35"
    assert res.concept_type == "province"
    assert res.code_system == PLATE_CODE_SYSTEM
    assert res.reference_version == TURKEY_ADMIN_METADATA["dataset_version"]

    assert resolve_province_by_plate_code("  01  ").resolved_value == "Adana"
    assert resolve_province_by_plate_code("81").resolved_value == "Düzce"

    # Unknown two-digit codes
    unknown = resolve_province_by_plate_code("82")
    assert unknown.status == "unresolved"
    assert unknown.reason == "unknown_value"
    assert unknown.resolved_value is None

    # Must NOT accept ISO 3166-2 codes or arbitrary strings
    iso_rejected = resolve_province_by_plate_code("TR-35")
    assert iso_rejected.status == "unresolved"
    assert iso_rejected.reason == "unsupported_representation"

    assert resolve_province_by_plate_code("1").reason == "unsupported_representation"
    assert resolve_province_by_plate_code("İzmir").reason == "unsupported_representation"
    assert resolve_province_by_plate_code("").reason == "unsupported_representation"

    with pytest.raises(TypeError):
        resolve_province_by_plate_code(35)  # type: ignore[arg-type]


def test_resolve_province_by_iso_code():
    res = resolve_province_by_iso_code("TR-35")
    assert res.status == "resolved"
    assert res.resolved_value == "İzmir"
    assert res.concept_type == "province"
    assert res.code_system == ISO_3166_2_TR_SYSTEM
    assert res.reference_version == TURKEY_ADMIN_METADATA["dataset_version"]

    assert resolve_province_by_iso_code("tr-01").resolved_value == "Adana"
    assert resolve_province_by_iso_code("  TR-81  ").resolved_value == "Düzce"

    unknown = resolve_province_by_iso_code("TR-99")
    assert unknown.status == "unresolved"
    assert unknown.reason == "unknown_value"

    # Must NOT accept bare plate codes or foreign ISO codes
    plate_rejected = resolve_province_by_iso_code("35")
    assert plate_rejected.status == "unresolved"
    assert plate_rejected.reason == "unsupported_representation"

    foreign_rejected = resolve_province_by_iso_code("DE-35")
    assert foreign_rejected.status == "unresolved"
    assert foreign_rejected.reason == "unsupported_representation"

    with pytest.raises(TypeError):
        resolve_province_by_iso_code(None)  # type: ignore[arg-type]


def test_resolve_province_by_name():
    res = resolve_province_by_name("İZMİR")
    assert res.status == "resolved"
    assert res.resolved_value == "İzmir"
    assert res.original_value == "İZMİR"
    assert res.concept_type == "province"
    assert res.code_system == TURKEY_ADMIN_NAME_SYSTEM

    assert resolve_province_by_name("izmir").resolved_value == "İzmir"
    assert resolve_province_by_name("ADIYAMAN").resolved_value == "Adıyaman"

    # Codes must NOT be silently resolved by the name resolver
    assert resolve_province_by_name("35").reason == "unknown_value"
    assert resolve_province_by_name("TR-35").reason == "unknown_value"
    assert resolve_province_by_name("Atlantis").reason == "unknown_value"
    assert resolve_province_by_name("   ").reason == "unsupported_representation"


def test_resolve_district_by_name_and_ambiguity():
    res = resolve_district_by_name("cesme")
    assert res.status == "resolved"
    assert res.resolved_value == "Çeşme"
    assert res.concept_type == "district"
    assert res.code_system == TURKEY_ADMIN_NAME_SYSTEM

    # Multi-province district without province context -> ambiguous_value
    ambiguous = resolve_district_by_name("Edremit")
    assert ambiguous.status == "unresolved"
    assert ambiguous.reason == "ambiguous_value"
    assert ambiguous.resolved_value is None

    # Disambiguated when province context is explicitly supplied
    disambiguated = resolve_district_by_name("edremit", province="Balıkesir")
    assert disambiguated.status == "resolved"
    assert disambiguated.resolved_value == "Edremit"

    # Contradictory province context -> unknown_value (never forced)
    mismatch = resolve_district_by_name("Çeşme", province="Ankara")
    assert mismatch.status == "unresolved"
    assert mismatch.reason == "unknown_value"

    # Invalid province context -> missing_context
    bad_ctx = resolve_district_by_name("Edremit", province="Atlantis")
    assert bad_ctx.status == "unresolved"
    assert bad_ctx.reason == "missing_context"

    with pytest.raises(TypeError):
        resolve_district_by_name("Çeşme", province=35)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Layer 4: Source-specific profiles and registry
# ---------------------------------------------------------------------------


def test_overture_profile_resolves_verified_representations():
    profile = OvertureSemanticProfile()

    # 1. ISO 3166-2 region + unique district locality
    addr_iso = profile.normalize_address(
        Address(
            country="TR",
            postal_code="35930",
            formatted="43. Sokak 12B",
            components=[
                AddressComponent(source_field="region", value="TR-35"),
                AddressComponent(source_field="locality", value="ÇEŞME"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert addr_iso.province == "İzmir"
    assert addr_iso.district == "Çeşme"
    assert addr_iso.postal_code == "35930"
    assert addr_iso.formatted == "43. Sokak 12B"
    region_res = next(r for r in addr_iso.resolutions if r.source_field == "region")
    assert region_res.code_system == ISO_3166_2_TR_SYSTEM
    assert region_res.rule == "overture.region.iso_3166_2"
    assert region_res.original_value == "TR-35"

    # 2. Plate code region + multi-province district disambiguated by region
    addr_plate = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="10"),
                AddressComponent(source_field="locality", value="Edremit"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert addr_plate.province == "Balıkesir"
    assert addr_plate.district == "Edremit"
    plate_res = next(r for r in addr_plate.resolutions if r.source_field == "region")
    assert plate_res.code_system == PLATE_CODE_SYSTEM
    assert plate_res.rule == "overture.region.plate_code"

    # 3. Province name region + repeated province in locality (must not set district)
    addr_name = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="İZMİR"),
                AddressComponent(source_field="locality", value="İzmir"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert addr_name.province == "İzmir"
    assert addr_name.district is None

    # 4. Region absent + province name in locality (real Avis case)
    addr_loc_prov = profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="locality", value="IZMIR")],
        ),
        source_id="overture_places_turkey",
    )
    assert addr_loc_prov.province == "İzmir"
    assert addr_loc_prov.district is None

    # 5. Region absent + ambiguous district in locality (must stay unresolved)
    addr_amb = profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="locality", value="Edremit")],
        ),
        source_id="overture_places_turkey",
    )
    assert addr_amb.province is None
    assert addr_amb.district is None
    assert addr_amb.resolutions[0].status == "unresolved"
    assert addr_amb.resolutions[0].reason == "ambiguous_value"


def test_osm_profile_resolves_verified_tags_and_preserves_unrecognized_values():
    profile = OSMSemanticProfile()

    # Province uppercase + addr:city matching + district lowercase
    addr = profile.normalize_address(
        Address(
            country="TR",
            province="HATAY",
            district="antakya",
            street="Atatürk Caddesi",
            components=[AddressComponent(source_field="addr:city", value="Hatay")],
        ),
        source_id="osm_geofabrik_turkey",
    )
    assert addr.province == "Hatay"
    assert addr.district == "Antakya"
    assert addr.street == "Atatürk Caddesi"
    assert any(
        r.source_field == "addr:province"
        and r.original_value == "HATAY"
        and r.resolved_value == "Hatay"
        and r.code_system == TURKEY_ADMIN_NAME_SYSTEM
        for r in addr.resolutions
    )

    # OSM addr:province does NOT interpret numeric codes as plate codes
    addr_num = profile.normalize_address(
        Address(country="TR", province="35"),
        source_id="osm_geofabrik_turkey",
    )
    assert addr_num.province == "35"  # preserved untouched
    assert addr_num.resolutions[0].status == "unresolved"
    assert addr_num.resolutions[0].reason == "unknown_value"

    # addr:city as province disambiguates addr:district="Merkez"
    addr_merkez = profile.normalize_address(
        Address(
            district="Merkez",
            components=[AddressComponent(source_field="addr:city", value="BOLU")],
        ),
        source_id="osm_geofabrik_turkey",
    )
    assert addr_merkez.province == "Bolu"
    assert addr_merkez.district == "Merkez"
    assert all(r.status == "resolved" for r in addr_merkez.resolutions)


def test_profiles_do_not_guess_unknown_fields_or_foreign_countries():
    overture_profile = OvertureSemanticProfile()
    osm_profile = OSMSemanticProfile()

    unknown_comp = overture_profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="custom_code", value="35")],
        ),
        source_id="overture_places_turkey",
    )
    assert unknown_comp.province is None
    assert unknown_comp.resolutions[0].status == "unresolved"
    assert unknown_comp.resolutions[0].reason == "unsupported_representation"

    foreign_overture = overture_profile.normalize_address(
        Address(
            country="DE",
            components=[AddressComponent(source_field="region", value="35")],
        ),
        source_id="overture_places_turkey",
    )
    assert foreign_overture.province is None
    assert foreign_overture.resolutions[0].reason == "missing_context"

    foreign_osm = osm_profile.normalize_address(
        Address(
            country="IQ",
            components=[AddressComponent(source_field="addr:city", value="İzmir")],
        ),
        source_id="osm_geofabrik_turkey",
    )
    assert foreign_osm.province is None
    assert foreign_osm.resolutions[0].reason == "missing_context"


def test_registry_lookup_custom_profile_and_unknown_source_safety():
    assert get_semantic_profile("osm_geofabrik_turkey") is not None
    assert get_semantic_profile("overture_places_turkey") is not None
    assert get_semantic_profile("unknown_provider_xyz") is None

    record = NormalizedRecord(
        source_id="unknown_provider_xyz",
        capture_id="cap-1",
        source_record_id="rec-1",
        addresses=[
            Address(
                country="TR",
                components=[AddressComponent(source_field="region", value="TR-35")],
            )
        ],
        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
    )

    unchanged = apply_semantic_normalization(record)
    assert unchanged == record
    assert unchanged is not record
    assert unchanged.addresses[0].province is None

    # Registering a custom source profile that reuses shared resolvers
    class _MunicipalProfile:
        def normalize_address(self, address: Address, *, source_id: str) -> Address:
            resolutions = []
            province = address.province
            for comp in address.components:
                if comp.source_field == "il_kodu":
                    res = resolve_province_by_plate_code(comp.value).model_copy(
                        update={
                            "source_id": source_id,
                            "source_field": "il_kodu",
                            "rule": "municipal.il_kodu",
                        }
                    )
                    resolutions.append(res)
                    if res.status == "resolved":
                        province = res.resolved_value
            return address.model_copy(
                update={"province": province, "resolutions": resolutions}
            )

    register_semantic_profile("test_municipal_source", _MunicipalProfile())
    municipal_rec = NormalizedRecord(
        source_id="test_municipal_source",
        capture_id="cap-2",
        source_record_id="m-1",
        addresses=[
            Address(
                country="TR",
                components=[AddressComponent(source_field="il_kodu", value="34")],
            )
        ],
        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
    )
    resolved_rec = apply_semantic_normalization(municipal_rec)
    assert resolved_rec.addresses[0].province == "İstanbul"
    assert resolved_rec.addresses[0].resolutions[0].rule == "municipal.il_kodu"


# ---------------------------------------------------------------------------
# Data preservation, immutability, and idempotency
# ---------------------------------------------------------------------------


def test_semantic_normalization_preserves_input_and_is_idempotent():
    original_address = Address(
        country="TR",
        postal_code="35930",
        street="Kemalpaşa Caddesi",
        house_number="12",
        components=[
            AddressComponent(source_field="region", value="TR-35"),
            AddressComponent(source_field="locality", value="cesme"),
        ],
    )
    original_record = NormalizedRecord(
        source_id="overture_places_turkey",
        capture_id="cap-idempotent",
        source_record_id="ov-1",
        addresses=[original_address],
        retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
        source_attributes={"addresses": [{"region": "TR-35", "locality": "cesme"}]},
    )

    first_pass = apply_semantic_normalization(original_record)
    second_pass = apply_semantic_normalization(first_pass)

    # Original record and address were NOT mutated in place.
    assert original_record.addresses[0].province is None
    assert original_record.addresses[0].district is None
    assert original_record.addresses[0].resolutions == []

    # Resolved fields and other fields are preserved.
    addr = first_pass.addresses[0]
    assert addr.province == "İzmir"
    assert addr.district == "Çeşme"
    assert addr.postal_code == "35930"
    assert addr.street == "Kemalpaşa Caddesi"
    assert addr.house_number == "12"
    assert [c.value for c in addr.components] == ["TR-35", "cesme"]
    assert first_pass.source_attributes["addresses"][0]["region"] == "TR-35"

    # Re-applying is strictly idempotent (no duplicate resolutions or altered provenance).
    assert second_pass == first_pass


# ---------------------------------------------------------------------------
# Cross-source integration: OSM + Overture produce identical canonical admin units
# ---------------------------------------------------------------------------


def test_osm_and_overture_resolve_equivalent_addresses_to_same_canonical_units(
    tmp_path: Path,
):
    osm_file = tmp_path / "cesme.osm"
    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="101" lat="38.3236" lon="26.3725" timestamp="2026-10-01T10:00:00Z">
                <tag k="name" v="Örnek Restoran"/>
                <tag k="amenity" v="restaurant"/>
                <tag k="addr:country" v="TR"/>
                <tag k="addr:city" v="İZMİR"/>
                <tag k="addr:district" v="cesme"/>
            </node>
        </osm>
        """,
        encoding="utf-8",
    )
    osm_capture = CaptureResult(
        source_id="osm_geofabrik_turkey",
        capture_id="osm-cap-1",
        status="success",
        source_url="https://example.com/cesme.osm",
        source_version="2026-10-01",
        retrieved_at_utc="2026-11-28T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="osm-hash",
        record_count=1,
    )

    parquet_file = tmp_path / "cesme.parquet"
    schema = pa.schema(
        [
            ("id", pa.string()),
            ("version", pa.int32()),
            (
                "names",
                pa.struct(
                    [
                        ("primary", pa.string()),
                        ("common", pa.map_(pa.string(), pa.string())),
                        (
                            "rules",
                            pa.list_(
                                pa.struct(
                                    [
                                        ("variant", pa.string()),
                                        ("language", pa.string()),
                                        ("value", pa.string()),
                                    ]
                                )
                            ),
                        ),
                    ]
                ),
            ),
            ("basic_category", pa.string()),
            (
                "taxonomy",
                pa.struct(
                    [
                        ("primary", pa.string()),
                        ("hierarchy", pa.list_(pa.string())),
                        ("alternates", pa.list_(pa.string())),
                    ]
                ),
            ),
            ("confidence", pa.float64()),
            (
                "addresses",
                pa.list_(
                    pa.struct(
                        [
                            ("freeform", pa.string()),
                            ("locality", pa.string()),
                            ("postcode", pa.string()),
                            ("region", pa.string()),
                            ("country", pa.string()),
                        ]
                    )
                ),
            ),
            ("phones", pa.list_(pa.string())),
            ("websites", pa.list_(pa.string())),
            ("socials", pa.list_(pa.string())),
            (
                "sources",
                pa.list_(
                    pa.struct(
                        [
                            ("property", pa.string()),
                            ("dataset", pa.string()),
                            ("update_time", pa.string()),
                        ]
                    )
                ),
            ),
            ("geometry", pa.binary()),
        ]
    )
    table = pa.Table.from_pylist(
        [
            {
                "id": "ov-cesme-1",
                "version": 1,
                "names": {"primary": "Örnek Restoran", "common": None, "rules": None},
                "basic_category": "restaurant",
                "taxonomy": {
                    "primary": "restaurant",
                    "hierarchy": ["food_and_drink", "restaurant"],
                    "alternates": None,
                },
                "confidence": 0.9,
                "addresses": [
                    {
                        "freeform": "Alaçatı",
                        "locality": "ÇEŞME",
                        "postcode": "35930",
                        "region": "TR-35",
                        "country": "TR",
                    }
                ],
                "phones": None,
                "websites": None,
                "socials": None,
                "sources": [
                    {
                        "property": "",
                        "dataset": "meta",
                        "update_time": "2026-10-01T10:00:00Z",
                    }
                ],
                "geometry": _wkb_point(26.3725, 38.3236),
            }
        ],
        schema=schema,
    )
    pq.write_table(table, parquet_file)
    overture_capture = CaptureResult(
        source_id="overture_places_turkey",
        capture_id="ov-cap-1",
        status="success",
        source_url="https://example.com/cesme.parquet",
        source_version="2026-11-18.0",
        retrieved_at_utc="2026-11-28T10:00:00Z",
        raw_path=parquet_file,
        raw_bytes=parquet_file.stat().st_size,
        raw_sha256="ov-hash",
        record_count=1,
    )

    osm_record = next(iter(OSMNormalizer().normalize(osm_capture)))
    overture_record = next(iter(OvertureNormalizer().normalize(overture_capture)))

    # Both sources converge to the exact same canonical province and district.
    assert osm_record.addresses[0].province == "İzmir"
    assert overture_record.addresses[0].province == "İzmir"
    assert osm_record.addresses[0].district == "Çeşme"
    assert overture_record.addresses[0].district == "Çeşme"

    # Yet each keeps its own original values and resolution provenance.
    osm_prov_res = next(
        r for r in osm_record.addresses[0].resolutions if r.source_field == "addr:city"
    )
    ov_prov_res = next(
        r for r in overture_record.addresses[0].resolutions if r.source_field == "region"
    )
    assert osm_prov_res.source_id == "osm_geofabrik_turkey"
    assert osm_prov_res.original_value == "İZMİR"
    assert osm_prov_res.code_system == TURKEY_ADMIN_NAME_SYSTEM

    assert ov_prov_res.source_id == "overture_places_turkey"
    assert ov_prov_res.original_value == "TR-35"
    assert ov_prov_res.code_system == ISO_3166_2_TR_SYSTEM


# ---------------------------------------------------------------------------
# Review coverage: unverified codes, country context, multi-components,
# stale/external resolutions, conflicts, idempotency, and Layer 3 form cleanup
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_region", "expected_reason", "expected_code_system"),
    [
        ("82", "unknown_value", PLATE_CODE_SYSTEM),
        ("TR-82", "unknown_value", ISO_3166_2_TR_SYSTEM),
        ("DE-35", "unsupported_representation", ISO_3166_2_TR_SYSTEM),
        ("6", "unsupported_representation", PLATE_CODE_SYSTEM),
        ("035", "unsupported_representation", PLATE_CODE_SYSTEM),
        ("Atlantis", "unknown_value", TURKEY_ADMIN_NAME_SYSTEM),
    ],
)
def test_overture_region_classifies_unknown_vs_unsupported_representations(
    raw_region: str, expected_reason: str, expected_code_system: str
):
    profile = OvertureSemanticProfile()
    addr = profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="region", value=raw_region)],
        ),
        source_id="overture_places_turkey",
    )

    assert addr.province is None
    assert len(addr.components) == 1
    assert addr.components[0].value == raw_region
    assert len(addr.resolutions) == 1
    assert addr.resolutions[0].status == "unresolved"
    assert addr.resolutions[0].reason == expected_reason
    assert addr.resolutions[0].code_system == expected_code_system


def test_overture_locality_evaluates_both_district_and_province(monkeypatch):
    import poi_normalization.semantic.profiles as profiles_module

    profile = OvertureSemanticProfile()

    # Case 1: District is ambiguous, but province resolves unambiguously -> prefer province.
    monkeypatch.setattr(
        profiles_module,
        "resolve_district_by_name",
        lambda value, province=None: SemanticResolution(
            status="unresolved",
            original_value=value,
            concept_type="district",
            reason="ambiguous_value",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version="2025",
        ),
    )
    monkeypatch.setattr(
        profiles_module,
        "resolve_province_by_name",
        lambda value: SemanticResolution(
            status="resolved",
            original_value=value,
            resolved_value="Örnek İl",
            concept_type="province",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version="2025",
        ),
    )

    resolved_prov = profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="locality", value="Örnek")],
        ),
        source_id="overture_places_turkey",
    )
    assert resolved_prov.province == "Örnek İl"
    assert resolved_prov.district is None
    assert resolved_prov.components[0].value == "Örnek"
    assert resolved_prov.resolutions[0].status == "resolved"
    assert resolved_prov.resolutions[0].concept_type == "province"
    assert resolved_prov.resolutions[0].rule == "overture.locality.province_name"

    # Case 2: Both district and province resolve simultaneously -> keep ambiguous.
    monkeypatch.setattr(
        profiles_module,
        "resolve_district_by_name",
        lambda value, province=None: SemanticResolution(
            status="resolved",
            original_value=value,
            resolved_value="Örnek İlçe",
            concept_type="district",
            code_system=TURKEY_ADMIN_NAME_SYSTEM,
            reference_version="2025",
        ),
    )

    both_valid = profile.normalize_address(
        Address(
            country="TR",
            components=[AddressComponent(source_field="locality", value="Örnek")],
        ),
        source_id="overture_places_turkey",
    )
    assert both_valid.province is None
    assert both_valid.district is None
    assert both_valid.components[0].value == "Örnek"
    assert both_valid.resolutions[0].status == "unresolved"
    assert both_valid.resolutions[0].reason == "ambiguous_value"
    assert both_valid.resolutions[0].rule == "overture.locality.ambiguous"


def test_country_none_does_not_assume_turkey_for_unscoped_sources():
    overture_profile = OvertureSemanticProfile()
    osm_profile = OSMSemanticProfile()

    # Unscoped generic source_id with country=None -> MUST NOT assume Türkiye
    ov_unscoped = overture_profile.normalize_address(
        Address(
            country=None,
            components=[
                AddressComponent(source_field="region", value="TR-35"),
                AddressComponent(source_field="locality", value="Çeşme"),
            ],
        ),
        source_id="overture",
    )
    assert ov_unscoped.province is None
    assert ov_unscoped.district is None
    assert len(ov_unscoped.resolutions) == 2
    assert all(
        r.status == "unresolved" and r.reason == "missing_context"
        for r in ov_unscoped.resolutions
    )

    osm_unscoped = osm_profile.normalize_address(
        Address(
            country=None,
            components=[AddressComponent(source_field="addr:city", value="İstanbul")],
        ),
        source_id="osm",
    )
    assert osm_unscoped.province is None
    assert osm_unscoped.resolutions[0].status == "unresolved"
    assert osm_unscoped.resolutions[0].reason == "missing_context"

    # Türkiye-scoped source_id with country=None -> uses explicit capture scope
    ov_scoped = overture_profile.normalize_address(
        Address(
            country=None,
            components=[AddressComponent(source_field="region", value="TR-35")],
        ),
        source_id="overture_places_turkey",
    )
    assert ov_scoped.province == "İzmir"

    # Explicit foreign country overrides even a Türkiye-scoped source_id
    ov_foreign_scoped = overture_profile.normalize_address(
        Address(
            country="GR",
            components=[AddressComponent(source_field="region", value="TR-35")],
        ),
        source_id="overture_places_turkey",
    )
    assert ov_foreign_scoped.province is None
    assert ov_foreign_scoped.resolutions[0].reason == "missing_context"


def test_multiple_components_with_same_source_field_are_all_preserved():
    profile = OvertureSemanticProfile()

    # Two agreeing region components: both recorded, province resolved.
    agreeing = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="TR-35"),
                AddressComponent(source_field="region", value="İZMİR"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert agreeing.province == "İzmir"
    assert len(agreeing.resolutions) == 2
    assert [r.original_value for r in agreeing.resolutions] == ["TR-35", "İZMİR"]
    assert all(r.status == "resolved" for r in agreeing.resolutions)

    # Two conflicting region components: both recorded as ambiguous, province=None.
    conflicting_regions = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="TR-35"),
                AddressComponent(source_field="region", value="TR-06"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert conflicting_regions.province is None
    assert len(conflicting_regions.resolutions) == 2
    assert [r.original_value for r in conflicting_regions.resolutions] == [
        "TR-35",
        "TR-06",
    ]
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in conflicting_regions.resolutions
    )

    # Two conflicting locality components: both recorded as ambiguous, district=None.
    conflicting_localities = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="locality", value="Çeşme"),
                AddressComponent(source_field="locality", value="Urla"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert conflicting_localities.district is None
    assert len(conflicting_localities.resolutions) == 2
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in conflicting_localities.resolutions
    )


def test_reprocessing_refreshes_stale_managed_resolutions_and_keeps_external():
    profile = OvertureSemanticProfile()
    external = SemanticResolution(
        status="resolved",
        source_id="external_geocoder",
        source_field="postcode",
        original_value="35930",
        resolved_value="İzmir",
        concept_type="province",
        rule="external.postcode_lookup",
    )
    stale_managed = SemanticResolution(
        status="resolved",
        source_id="overture_places_turkey",
        source_field="region",
        original_value="TR-06",
        resolved_value="Ankara",
        concept_type="province",
        code_system=ISO_3166_2_TR_SYSTEM,
        rule="overture.region.iso_3166_2",
    )

    address = Address(
        country="TR",
        province="Ankara",  # stale value from earlier run
        components=[AddressComponent(source_field="region", value="TR-35")],
        resolutions=[external, stale_managed],
    )

    updated = profile.normalize_address(address, source_id="overture_places_turkey")

    # Stale managed value replaced; canonical province matches fresh resolution.
    assert updated.province == "İzmir"
    assert len(updated.resolutions) == 2
    assert updated.resolutions[0] == external
    assert updated.resolutions[1].original_value == "TR-35"
    assert updated.resolutions[1].resolved_value == "İzmir"
    assert updated.resolutions[1].status == "resolved"

    # Reprocessing again is strictly idempotent.
    reprocessed = profile.normalize_address(updated, source_id="overture_places_turkey")
    assert reprocessed == updated


def test_osm_province_and_city_conflict_is_unresolved_and_idempotent():
    profile = OSMSemanticProfile()

    # Direct conflict between addr:province ("İzmir") and addr:city ("Ankara")
    addr = Address(
        country="TR",
        province="İzmir",
        components=[AddressComponent(source_field="addr:city", value="Ankara")],
    )
    first = profile.normalize_address(addr, source_id="osm_geofabrik_turkey")

    assert first.province is None
    assert len(first.resolutions) == 2
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in first.resolutions
    )
    # Both raw values remain preserved in components for auditability and idempotency.
    assert {c.source_field: c.value for c in first.components} == {
        "addr:city": "Ankara",
        "addr:province": "İzmir",
    }

    second = profile.normalize_address(first, source_id="osm_geofabrik_turkey")
    assert second == first

    # Province vs district conflict in OSM (Ankara + Çeşme)
    dist_conflict = profile.normalize_address(
        Address(
            country="TR",
            province="Ankara",
            district="Çeşme",
        ),
        source_id="osm_geofabrik_turkey",
    )
    assert dist_conflict.province is None
    assert dist_conflict.district is None
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in dist_conflict.resolutions
    )
    assert (
        profile.normalize_address(dist_conflict, source_id="osm_geofabrik_turkey")
        == dist_conflict
    )


def test_overture_region_and_locality_conflicts_are_unresolved_and_idempotent():
    profile = OvertureSemanticProfile()

    # 1. Province-vs-province conflict: region=TR-35 (İzmir) vs locality=Ankara
    prov_conflict = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="TR-35"),
                AddressComponent(source_field="locality", value="Ankara"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert prov_conflict.province is None
    assert prov_conflict.district is None
    assert len(prov_conflict.resolutions) == 2
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in prov_conflict.resolutions
    )
    assert (
        profile.normalize_address(prov_conflict, source_id="overture_places_turkey")
        == prov_conflict
    )

    # 2. Province-vs-district conflict: region=TR-06 (Ankara) vs locality=Çeşme (İzmir)
    dist_conflict = profile.normalize_address(
        Address(
            country="TR",
            components=[
                AddressComponent(source_field="region", value="TR-06"),
                AddressComponent(source_field="locality", value="Çeşme"),
            ],
        ),
        source_id="overture_places_turkey",
    )
    assert dist_conflict.province is None
    assert dist_conflict.district is None
    assert len(dist_conflict.resolutions) == 2
    assert all(
        r.status == "unresolved" and r.reason == "ambiguous_value"
        for r in dist_conflict.resolutions
    )
    assert [c.value for c in dist_conflict.components] == ["TR-06", "Çeşme"]
    assert (
        profile.normalize_address(dist_conflict, source_id="overture_places_turkey")
        == dist_conflict
    )


def test_layer3_whitespace_normalization_preserves_raw_source_attributes(tmp_path: Path):
    osm_file = tmp_path / "whitespace.osm"
    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="38.32" lon="26.37">
                <tag k="name" v="  Örnek   Restoran  "/>
                <tag k="addr:country" v="TR"/>
                <tag k="addr:street" v="  Atatürk   Caddesi  "/>
                <tag k="addr:province" v="  HATAY  "/>
            </node>
        </osm>
        """,
        encoding="utf-8",
    )
    capture = CaptureResult(
        source_id="osm_geofabrik_turkey",
        capture_id="ws-1",
        status="success",
        source_url="https://example.com/ws.osm",
        source_version="test",
        retrieved_at_utc="2026-11-28T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="hash",
        record_count=1,
    )

    record = next(iter(OSMNormalizer().normalize(capture)))

    # Shared model fields are whitespace-normalized without losing display casing.
    assert record.names[0].value == "Örnek Restoran"
    assert record.addresses[0].street == "Atatürk Caddesi"
    assert record.addresses[0].province == "Hatay"

    # Raw source_attributes remain completely untouched.
    assert record.source_attributes["name"] == "  Örnek   Restoran  "
    assert record.source_attributes["addr:street"] == "  Atatürk   Caddesi  "
    assert record.source_attributes["addr:province"] == "  HATAY  "

    # Idempotency preserves original_value="HATAY" in OSM resolution provenance.
    reprocessed = apply_semantic_normalization(record)
    assert reprocessed == record
    prov_res = next(
        r for r in reprocessed.addresses[0].resolutions if r.source_field == "addr:province"
    )
    assert prov_res.original_value == "HATAY"
    assert prov_res.resolved_value == "Hatay"


def test_layer3_safely_trims_contacts_and_normalizes_categories():
    # Contacts: trim leading/trailing whitespace only; keep phone/email/URL structure intact.
    osm_contacts = OSMNormalizer._map_contacts(
        {
            "phone": "  +90 216 000 00 00  ",
            "email": "  Info@Example.COM  ",
            "website": "  https://example.com/a?x=1&y=2  ",
            "contact:instagram": "  example_tr  ",
        }
    )
    by_type = {c.contact_type: c for c in osm_contacts}
    assert by_type["phone"].value == "+90 216 000 00 00"
    assert by_type["email"].value == "Info@Example.COM"
    assert by_type["website"].value == "https://example.com/a?x=1&y=2"
    assert by_type["social"].value == "example_tr"
    assert by_type["social"].label == "instagram"

    # Categories: normalize whitespace in labels and paths.
    osm_cats = OSMNormalizer._map_categories({"amenity": "  fast   food  "})
    assert osm_cats[0].label == "fast food"
    assert osm_cats[0].code == "amenity=fast food"
    assert osm_cats[0].path == ["amenity", "fast food"]

    ov_cats = OvertureNormalizer._map_categories(
        taxonomy={
            "primary": "  coffee_shop  ",
            "hierarchy": [" food_and_drink ", "  coffee_shop  "],
            "alternates": ["  cafe  "],
        },
        basic_category=None,
    )
    assert ov_cats[0].label == "coffee_shop"
    assert ov_cats[0].path == ["food_and_drink", "coffee_shop"]
    assert ov_cats[1].label == "cafe"
