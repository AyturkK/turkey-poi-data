from datetime import datetime, timedelta, timezone

import pytest

from poi_normalization.models import (
    Address,
    AddressComponent,
    ContactPoint,
    Geometry,
    NormalizedRecord,
    POIName,
    SemanticResolution,
    SourceCategory,
)
from poi_quality.models import TURKEY_GEOGRAPHIC_BOUNDS, QualityContext
from poi_quality.rules.completeness import (
    check_address_present,
    check_category_present,
    check_contact_present,
    check_geometry_present,
    check_name_present,
)
from poi_quality.rules.consistency import (
    _classify_country,
    _values_equivalent,
    check_address_internal_consistency,
    check_address_postcode_province_consistency,
    check_address_semantic_resolutions,
    check_timestamps_consistency,
)
from poi_quality.rules.timeliness import (
    check_retrieval_freshness,
    check_source_freshness,
    check_source_updated_present,
)
from poi_quality.rules.validity import (
    check_addresses_validity,
    check_contacts_validity,
    check_geometry_expected_bounds,
    check_geometry_validity,
    check_timestamps_validity,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def _make_record(**overrides) -> NormalizedRecord:
    defaults = {
        "source_id": "overture_places_turkey",
        "capture_id": "cap-001",
        "source_record_id": "poi-1",
        "source_record_type": "place",
        "names": [POIName(value="Örnek Mekân", name_type="primary")],
        "addresses": [
            Address(
                country="TR",
                province="İzmir",
                district="Çeşme",
                postal_code="35930",
                formatted="Alaçatı Mah. 1. Sk.",
                components=[
                    AddressComponent(source_field="region", value="TR-35"),
                    AddressComponent(source_field="locality", value="Çeşme"),
                ],
                resolutions=[
                    SemanticResolution(
                        status="resolved",
                        source_id="overture_places_turkey",
                        source_field="region",
                        original_value="TR-35",
                        resolved_value="İzmir",
                        concept_type="province",
                        code_system="iso_3166_2_tr",
                        rule="overture.region.iso_3166_2",
                        reference_version="2025",
                    ),
                    SemanticResolution(
                        status="resolved",
                        source_id="overture_places_turkey",
                        source_field="locality",
                        original_value="Çeşme",
                        resolved_value="Çeşme",
                        concept_type="district",
                        code_system="tr_admin_name",
                        rule="overture.locality.district_name",
                        reference_version="2025",
                    ),
                ],
            )
        ],
        "contacts": [
            ContactPoint(contact_type="phone", value="+90 232 712 00 00"),
            ContactPoint(contact_type="website", value="https://example.com"),
        ],
        "categories": [
            SourceCategory(
                scheme="overture",
                code="restaurant",
                label="restaurant",
                path=["food_and_drink", "restaurant"],
            )
        ],
        "geometry": Geometry(type="Point", coordinates=[26.3725, 38.3236]),
        "source_updated_at": NOW - timedelta(days=30),
        "retrieved_at": NOW - timedelta(days=1),
    }
    defaults.update(overrides)
    return NormalizedRecord(**defaults)


# ---------------------------------------------------------------------------
# Completeness
# ---------------------------------------------------------------------------


def test_completeness_rules_on_complete_and_missing_fields():
    ctx = QualityContext(reference_time=NOW)
    full = _make_record()

    assert check_name_present(full, ctx).status == "passed"
    assert check_geometry_present(full, ctx).status == "passed"
    assert check_category_present(full, ctx).status == "passed"
    assert check_address_present(full, ctx).status == "passed"
    assert check_contact_present(full, ctx).status == "passed"

    # Missing name (including whitespace-only names) and geometry -> failed
    no_name = _make_record(names=[POIName(value="   ", name_type="primary")])
    assert check_name_present(no_name, ctx).status == "failed"

    # Works for any name_type (localized, alternative, short, etc.)
    localized_only = _make_record(
        names=[POIName(value="Example Place", language="en", name_type="localized")]
    )
    assert check_name_present(localized_only, ctx).status == "passed"

    no_geom = _make_record(geometry=None)
    assert check_geometry_present(no_geom, ctx).status == "failed"

    # Missing category, address, contact -> warning (not hard failure by default)
    assert check_category_present(_make_record(categories=[]), ctx).status == "warning"
    assert check_address_present(_make_record(addresses=[]), ctx).status == "warning"
    assert (
        check_address_present(_make_record(addresses=[Address()]), ctx).status
        == "warning"
    )
    assert check_contact_present(_make_record(contacts=[]), ctx).status == "warning"

    # Address populated only via AddressComponent still counts as present
    comp_only = _make_record(
        addresses=[
            Address(components=[AddressComponent(source_field="locality", value="Çeşme")])
        ]
    )
    assert check_address_present(comp_only, ctx).status == "passed"


# ---------------------------------------------------------------------------
# Validity: all GeoJSON geometry types, expected bounds, contacts, addresses, dates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "geometry",
    [
        Geometry(type="Point", coordinates=[29.0, 41.0]),
        Geometry(type="Point", coordinates=[29.0, 41.0, 120.5]),
        Geometry(type="Point", coordinates=[29.0, 41.0, 120.5, 5.0]),
        Geometry(type="Point", coordinates=[29.0, 41.0, 120.5, 5.0, -999.0]),
        Geometry(type="MultiPoint", coordinates=[[29.0, 41.0], [29.1, 41.1]]),
        Geometry(type="LineString", coordinates=[[29.0, 41.0], [29.1, 41.1]]),
        Geometry(
            type="MultiLineString",
            coordinates=[
                [[29.0, 41.0], [29.1, 41.1]],
                [[29.2, 41.2], [29.3, 41.3]],
            ],
        ),
        Geometry(
            type="Polygon",
            coordinates=[[[29.0, 41.0], [29.1, 41.0], [29.1, 41.1], [29.0, 41.0]]],
        ),
        # 3D closed polygon ring
        Geometry(
            type="Polygon",
            coordinates=[
                [
                    [29.0, 41.0, 10.0],
                    [29.1, 41.0, 15.0],
                    [29.1, 41.1, 20.0],
                    [29.0, 41.0, 10.0],
                ]
            ],
        ),
        # Polygon with valid closed outer and inner rings
        Geometry(
            type="Polygon",
            coordinates=[
                [[29.0, 40.0], [31.0, 40.0], [31.0, 42.0], [29.0, 42.0], [29.0, 40.0]],
                [[29.5, 40.5], [30.5, 40.5], [30.5, 41.5], [29.5, 41.5], [29.5, 40.5]],
            ],
        ),
        Geometry(
            type="MultiPolygon",
            coordinates=[
                [[[29.0, 41.0], [29.1, 41.0], [29.1, 41.1], [29.0, 41.0]]],
                [[[30.0, 40.0], [30.1, 40.0], [30.1, 40.1], [30.0, 40.0]]],
            ],
        ),
        # Empty GeometryCollection is valid in GeoJSON
        Geometry(type="GeometryCollection", geometries=[]),
        # Single valid member GeometryCollection
        Geometry(
            type="GeometryCollection",
            geometries=[Geometry(type="Point", coordinates=[29.0, 41.0])],
        ),
        # Multiple valid member GeometryCollection
        Geometry(
            type="GeometryCollection",
            geometries=[
                Geometry(type="Point", coordinates=[29.0, 41.0]),
                Geometry(type="LineString", coordinates=[[29.0, 41.0], [29.1, 41.1]]),
            ],
        ),
    ],
)
def test_geometry_validity_passes_all_supported_geojson_types(geometry: Geometry):
    result = check_geometry_validity(_make_record(geometry=geometry), QualityContext())
    assert result.status == "passed"


@pytest.mark.parametrize(
    "invalid_geometry",
    [
        Geometry(type="Point", coordinates=[181.0, 41.0]),
        Geometry(type="Point", coordinates=[29.0, -91.0]),
        Geometry(type="Point", coordinates=[float("nan"), 41.0]),
        # Invalid 3rd ordinate (non-numeric / boolean / NaN / inf)
        Geometry(type="Point", coordinates=[29.0, 41.0, "100"]),
        Geometry(type="Point", coordinates=[29.0, 41.0, True]),
        Geometry(type="Point", coordinates=[29.0, 41.0, float("nan")]),
        # Invalid 4th and 5th ordinates (NaN / +inf / -inf)
        Geometry(type="Point", coordinates=[29.0, 41.0, 100.0, float("nan")]),
        Geometry(type="Point", coordinates=[29.0, 41.0, 100.0, float("inf")]),
        Geometry(type="Point", coordinates=[29.0, 41.0, 100.0, 5.0, float("-inf")]),
        Geometry(type="Point", coordinates=[29.0]),
        Geometry(type="MultiPoint", coordinates=[]),
        Geometry(type="LineString", coordinates=[[29.0, 41.0]]),
        Geometry(type="MultiLineString", coordinates=[]),
        # Unclosed 2D polygon ring
        Geometry(
            type="Polygon",
            coordinates=[[[29.0, 41.0], [29.1, 41.0], [29.1, 41.1], [29.0, 41.1]]],
        ),
        # Unclosed 3D polygon ring (first and last differ on 3rd ordinate)
        Geometry(
            type="Polygon",
            coordinates=[
                [
                    [29.0, 41.0, 10.0],
                    [29.1, 41.0, 15.0],
                    [29.1, 41.1, 20.0],
                    [29.0, 41.0, 20.0],
                ]
            ],
        ),
        # Inconsistent coordinate dimensions inside the same polygon ring
        Geometry(
            type="Polygon",
            coordinates=[
                [
                    [29.0, 41.0, 10.0],
                    [29.1, 41.0],
                    [29.1, 41.1, 10.0],
                    [29.0, 41.0, 10.0],
                ]
            ],
        ),
        # Valid outer ring with unclosed inner ring
        Geometry(
            type="Polygon",
            coordinates=[
                [[29.0, 40.0], [31.0, 40.0], [31.0, 42.0], [29.0, 42.0], [29.0, 40.0]],
                [[29.5, 40.5], [30.5, 40.5], [30.5, 41.5], [29.5, 41.5]],
            ],
        ),
        # Valid outer ring with dimension-mismatched inner ring
        Geometry(
            type="Polygon",
            coordinates=[
                [[29.0, 40.0], [31.0, 40.0], [31.0, 42.0], [29.0, 42.0], [29.0, 40.0]],
                [
                    [29.5, 40.5, 5.0],
                    [30.5, 40.5],
                    [30.5, 41.5, 5.0],
                    [29.5, 40.5, 5.0],
                ],
            ],
        ),
        # Ring with fewer than 4 positions
        Geometry(type="Polygon", coordinates=[[[29.0, 41.0], [29.1, 41.0], [29.0, 41.0]]]),
        Geometry(type="MultiPolygon", coordinates=[]),
        # Missing geometries field on GeometryCollection
        Geometry(type="GeometryCollection", geometries=None),
        # Non-list geometries field on GeometryCollection (bypassing Pydantic validator)
        Geometry.model_construct(type="GeometryCollection", geometries="invalid"),
        # Invalid member inside GeometryCollection
        Geometry(
            type="GeometryCollection",
            geometries=[Geometry(type="Point", coordinates=[200.0, 40.0])],
        ),
        # Nested GeometryCollection containing invalid geometry
        Geometry(
            type="GeometryCollection",
            geometries=[
                Geometry(
                    type="GeometryCollection",
                    geometries=[
                        Geometry(type="Point", coordinates=[29.0, 41.0, 10.0, float("nan")])
                    ],
                )
            ],
        ),
    ],
)
def test_geometry_validity_fails_invalid_structures_and_coordinates(
    invalid_geometry: Geometry,
):
    result = check_geometry_validity(
        _make_record(geometry=invalid_geometry), QualityContext()
    )
    assert result.status == "failed"
    assert result.details["issues"]


def test_empty_geometry_collection_bounds_check_is_not_applicable():
    empty_gc = _make_record(geometry=Geometry(type="GeometryCollection", geometries=[]))
    tr_ctx = QualityContext(expected_bounds=TURKEY_GEOGRAPHIC_BOUNDS)
    assert check_geometry_validity(empty_gc, tr_ctx).status == "passed"
    assert check_geometry_expected_bounds(empty_gc, tr_ctx).status == "not_applicable"


def test_geometry_validity_not_applicable_when_geometry_missing():
    result = check_geometry_validity(_make_record(geometry=None), QualityContext())
    assert result.status == "not_applicable"


def test_geometry_expected_bounds_separated_from_wgs84_validity():
    # Valid WGS84 coordinate in Paris — passes WGS84 validity, warns on Türkiye bounds.
    paris_record = _make_record(geometry=Geometry(type="Point", coordinates=[2.3522, 48.8566]))

    assert check_geometry_validity(paris_record, QualityContext()).status == "passed"
    assert check_geometry_expected_bounds(paris_record, QualityContext()).status == "not_applicable"

    tr_ctx = QualityContext(expected_bounds=TURKEY_GEOGRAPHIC_BOUNDS)
    bounds_res = check_geometry_expected_bounds(paris_record, tr_ctx)
    assert bounds_res.status == "warning"
    assert bounds_res.details["outside_count"] == 1

    # Polygon inside Türkiye passes bounds check too
    tr_poly = _make_record(
        geometry=Geometry(
            type="Polygon",
            coordinates=[[[29.0, 41.0], [29.1, 41.0], [29.1, 41.1], [29.0, 41.0]]],
        )
    )
    assert check_geometry_expected_bounds(tr_poly, tr_ctx).status == "passed"


def test_contacts_and_addresses_validity():
    ctx = QualityContext()

    assert check_contacts_validity(_make_record(contacts=[]), ctx).status == "not_applicable"
    assert check_contacts_validity(_make_record(), ctx).status == "passed"

    # Social handles (OSM style) and social URLs (Overture style) both pass
    socials_ok = _make_record(
        contacts=[
            ContactPoint(contact_type="social", value="example_tr", label="instagram"),
            ContactPoint(
                contact_type="social",
                value="https://www.facebook.com/12345",
                label="facebook",
            ),
            ContactPoint(contact_type="email", value="info@example.com"),
        ]
    )
    assert check_contacts_validity(socials_ok, ctx).status == "passed"

    bad_contacts = _make_record(
        contacts=[
            ContactPoint(contact_type="email", value="not-an-email"),
            ContactPoint(contact_type="website", value="example.com"),
            ContactPoint(contact_type="phone", value="abc"),
        ]
    )
    bad_res = check_contacts_validity(bad_contacts, ctx)
    assert bad_res.status == "failed"
    assert len(bad_res.fields) == 3

    # Address format validation
    assert check_addresses_validity(_make_record(addresses=[]), ctx).status == "not_applicable"
    assert check_addresses_validity(_make_record(), ctx).status == "passed"
    assert (
        check_addresses_validity(_make_record(addresses=[Address()]), ctx).status
        == "warning"
    )
    bad_addr = _make_record(
        addresses=[Address(country="TR", postal_code="3593")]  # invalid 4-digit TR postcode
    )
    assert check_addresses_validity(bad_addr, ctx).status == "failed"

    noisy_country = _make_record(
        addresses=[Address(country="yalı mah dere2 no58a")]
    )
    assert check_addresses_validity(noisy_country, ctx).status == "failed"


def test_timestamps_validity():
    ctx = QualityContext(reference_time=NOW)
    assert check_timestamps_validity(_make_record(), ctx).status == "passed"

    future_updated = _make_record(source_updated_at=NOW + timedelta(days=5))
    assert check_timestamps_validity(future_updated, ctx).status == "failed"

    epoch_zero = _make_record(
        source_updated_at=datetime(1970, 1, 1, tzinfo=timezone.utc)
    )
    assert check_timestamps_validity(epoch_zero, ctx).status == "failed"

    naive_dt = _make_record(retrieved_at=datetime(2026, 11, 28, 12, 0))
    assert check_timestamps_validity(naive_dt, ctx).status == "warning"


# ---------------------------------------------------------------------------
# Consistency: contradictions vs unresolved ambiguity, postcodes, timestamps
# ---------------------------------------------------------------------------


def test_address_internal_consistency_detects_real_contradictions_only():
    ctx = QualityContext()

    # Valid Izmir + Cesme -> passed
    assert check_address_internal_consistency(_make_record(), ctx).status == "passed"

    # Missing address -> not_applicable
    assert (
        check_address_internal_consistency(_make_record(addresses=[]), ctx).status
        == "not_applicable"
    )

    # Province/district contradiction (Ankara + Çeşme) -> failed
    contradiction = _make_record(
        addresses=[
            Address(
                country="TR",
                province="Ankara",
                district="Çeşme",
            )
        ]
    )
    res = check_address_internal_consistency(contradiction, ctx)
    assert res.status == "failed"

    # Multi-component contradiction (TR-35 and TR-06 on same address) -> failed
    multi_comp_conflict = _make_record(
        addresses=[
            Address(
                country="TR",
                components=[
                    AddressComponent(source_field="region", value="TR-35"),
                    AddressComponent(source_field="region", value="TR-06"),
                ],
            )
        ]
    )
    assert (
        check_address_internal_consistency(multi_comp_conflict, ctx).status == "failed"
    )

    # Single ambiguous component (Edremit without province) is NOT a contradiction!
    ambiguous_only = _make_record(
        addresses=[
            Address(
                country="TR",
                components=[AddressComponent(source_field="locality", value="Edremit")],
            )
        ]
    )
    assert (
        check_address_internal_consistency(ambiguous_only, ctx).status
        == "not_applicable"
    )


def test_semantic_resolution_consistency_separates_unresolved_from_contradiction():
    ctx = QualityContext()

    assert check_address_semantic_resolutions(_make_record(), ctx).status == "passed"
    assert (
        check_address_semantic_resolutions(
            _make_record(addresses=[Address(country="TR")]), ctx
        ).status
        == "not_applicable"
    )

    # Unresolved/ambiguous SemanticResolution -> warning (NOT failed!)
    unresolved_rec = _make_record(
        addresses=[
            Address(
                country="TR",
                components=[AddressComponent(source_field="locality", value="Edremit")],
                resolutions=[
                    SemanticResolution(
                        status="unresolved",
                        source_id="overture_places_turkey",
                        source_field="locality",
                        original_value="Edremit",
                        concept_type="district",
                        reason="ambiguous_value",
                        rule="overture.locality.district_name",
                    )
                ],
            )
        ]
    )
    res_warn = check_address_semantic_resolutions(unresolved_rec, ctx)
    assert res_warn.status == "warning"

    # Resolved resolution disagreeing with Address.province -> failed!
    mismatched_rec = _make_record(
        addresses=[
            Address(
                country="TR",
                province="Ankara",
                resolutions=[
                    SemanticResolution(
                        status="resolved",
                        source_id="overture_places_turkey",
                        source_field="region",
                        original_value="TR-35",
                        resolved_value="İzmir",
                        concept_type="province",
                        rule="overture.region.iso_3166_2",
                    )
                ],
            )
        ]
    )
    res_fail = check_address_semantic_resolutions(mismatched_rec, ctx)
    assert res_fail.status == "failed"
    assert res_fail.details["failures"]

    # Resolved resolution disagreeing with Address.district -> failed!
    mismatched_dist = _make_record(
        addresses=[
            Address(
                country="TR",
                province="İzmir",
                district="Urla",
                resolutions=[
                    SemanticResolution(
                        status="resolved",
                        source_id="overture_places_turkey",
                        source_field="locality",
                        original_value="Çeşme",
                        resolved_value="Çeşme",
                        concept_type="district",
                        rule="overture.locality.district_name",
                    )
                ],
            )
        ]
    )
    res_dist_fail = check_address_semantic_resolutions(mismatched_dist, ctx)
    assert res_dist_fail.status == "failed"
    assert res_dist_fail.details["failures"]

    # Missing Address.province / Address.district retains existing passed behavior
    missing_target_field = _make_record(
        addresses=[
            Address(
                country="TR",
                province=None,
                district=None,
                resolutions=[
                    SemanticResolution(
                        status="resolved",
                        source_id="overture_places_turkey",
                        source_field="region",
                        original_value="TR-35",
                        resolved_value="İzmir",
                        concept_type="province",
                        rule="overture.region.iso_3166_2",
                    )
                ],
            )
        ]
    )
    assert check_address_semantic_resolutions(missing_target_field, ctx).status == "passed"


@pytest.mark.parametrize(
    ("concept_type", "address_field_value", "resolved_value"),
    [
        ("province", "İZMİR", "İzmir"),
        ("province", "IZMIR", "İzmir"),
        ("province", " izmir ", "İzmir"),
        ("province", "I\u0307zmir", "İzmir"),
        ("province", "IGDIR", "Iğdır"),
        ("district", "CESME", "Çeşme"),
        ("district", "ÇEŞME", "Çeşme"),
        ("district", "kagithane", "Kâğıthane"),
    ],
)
def test_semantic_resolution_comparison_treats_equivalent_variants_as_consistent(
    concept_type: str, address_field_value: str, resolved_value: str
):
    address_kwargs = {
        "country": "TR",
        concept_type: address_field_value,
        "resolutions": [
            SemanticResolution(
                status="resolved",
                source_id="osm_geofabrik_turkey",
                source_field=f"addr:{concept_type}",
                original_value=address_field_value,
                resolved_value=resolved_value,
                concept_type=concept_type,  # type: ignore[arg-type]
                rule="test.rule",
            )
        ],
    }
    record = _make_record(addresses=[Address(**address_kwargs)])
    before_json = record.model_dump_json()

    result = check_address_semantic_resolutions(record, QualityContext())

    assert result.status == "passed"
    assert record.model_dump_json() == before_json


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("", ""),
        ("   ", "   "),
        ("\t\n", "  "),
        ("", "İzmir"),
        ("İzmir", "   "),
    ],
)
def test_values_equivalent_rejects_empty_and_whitespace_only_values(
    left: str, right: str
):
    assert _values_equivalent(left, right) is False


@pytest.mark.parametrize(
    ("country_value", "expected_class"),
    [
        # Türkiye representations
        ("TR", "turkey"),
        ("tr", "turkey"),
        ("TUR", "turkey"),
        ("792", "turkey"),
        ("Turkey", "turkey"),
        ("Türkiye", "turkey"),
        ("TÜRKİYE", "turkey"),
        ("Türkiye Cumhuriyeti", "turkey"),
        ("Republic of Türkiye", "turkey"),
        ("Republic of Turkey", "turkey"),
        ("T.C.", "turkey"),
        ("T.C", "turkey"),
        ("Türkei", "turkey"),
        # Explicitly foreign countries
        ("TC", "foreign"),
        ("tc", "foreign"),
        ("DE", "foreign"),
        ("GR", "foreign"),
        ("IQ", "foreign"),
        ("US", "foreign"),
        ("USA", "foreign"),
        ("U.S.A.", "foreign"),
        ("Germany", "foreign"),
        ("Deutschland", "foreign"),
        ("Greece", "foreign"),
        ("France", "foreign"),
        # Unknown / unrecognized values (must NOT be classified as explicitly foreign)
        ("Unknown", "unknown"),
        ("Atlantis", "unknown"),
        ("ZZ", "unknown"),
        ("XX", "unknown"),
        ("yalı mah dere2 no58a", "unknown"),
        ("N/A", "unknown"),
        # Missing / empty values
        (None, "missing"),
        ("", "missing"),
        ("   ", "missing"),
    ],
)
def test_country_classification_distinguishes_turkey_foreign_unknown_and_missing(
    country_value: str | None, expected_class: str
):
    assert _classify_country(country_value) == expected_class


def test_country_interpretation_in_address_consistency_rules():
    ctx = QualityContext()

    # Unambiguous Türkiye representations (e.g. TUR, Türkiye Cumhuriyeti) are evaluated
    tur_conflict = _make_record(
        addresses=[
            Address(country="TUR", province="Ankara", district="Çeşme"),
        ]
    )
    assert check_address_internal_consistency(tur_conflict, ctx).status == "failed"

    tr_rep_postcode = _make_record(
        addresses=[
            Address(
                country="Republic of Türkiye",
                province="İzmir",
                postal_code="35930",
            )
        ]
    )
    assert (
        check_address_postcode_province_consistency(tr_rep_postcode, ctx).status
        == "passed"
    )

    # Explicitly foreign country skips Türkiye-specific consistency checks
    foreign_addr = _make_record(
        addresses=[
            Address(
                country="DE",
                province="Ankara",
                district="Çeşme",
                postal_code="35930",
            )
        ]
    )
    assert (
        check_address_internal_consistency(foreign_addr, ctx).status == "not_applicable"
    )
    assert (
        check_address_postcode_province_consistency(foreign_addr, ctx).status
        == "not_applicable"
    )

    # Unknown/unrecognized country is NOT falsely treated as explicitly foreign
    unknown_country_valid = _make_record(
        addresses=[
            Address(
                country="Unknown",
                province="İzmir",
                district="Çeşme",
                postal_code="35930",
            )
        ]
    )
    assert (
        check_address_internal_consistency(unknown_country_valid, ctx).status
        == "passed"
    )
    assert (
        check_address_postcode_province_consistency(unknown_country_valid, ctx).status
        == "passed"
    )

    # Unknown country with non-Turkish values does not produce a false contradiction
    unknown_country_non_tr = _make_record(
        addresses=[
            Address(
                country="Atlantis",
                province="Atlantis Province",
                district="Atlantis District",
                postal_code="99999",
            )
        ]
    )
    assert (
        check_address_internal_consistency(unknown_country_non_tr, ctx).status
        == "not_applicable"
    )
    assert (
        check_address_postcode_province_consistency(unknown_country_non_tr, ctx).status
        == "not_applicable"
    )

    # Missing / empty country behaves consistently without false contradictions
    empty_country = _make_record(
        addresses=[
            Address(country="  ", province="İzmir", district="Çeşme", postal_code="35930")
        ]
    )
    assert check_address_internal_consistency(empty_country, ctx).status == "passed"
    assert (
        check_address_postcode_province_consistency(empty_country, ctx).status
        == "passed"
    )


def test_postcode_province_and_timestamp_order_consistency():
    ctx = QualityContext()

    assert (
        check_address_postcode_province_consistency(_make_record(), ctx).status
        == "passed"
    )

    mismatch = _make_record(
        addresses=[Address(country="TR", province="Ankara", postal_code="35930")]
    )
    assert (
        check_address_postcode_province_consistency(mismatch, ctx).status == "warning"
    )

    # Timestamps order
    assert check_timestamps_consistency(_make_record(), ctx).status == "passed"
    assert (
        check_timestamps_consistency(_make_record(source_updated_at=None), ctx).status
        == "not_applicable"
    )
    impossible = _make_record(
        source_updated_at=NOW,
        retrieved_at=NOW - timedelta(days=2),
    )
    assert check_timestamps_consistency(impossible, ctx).status == "failed"


# ---------------------------------------------------------------------------
# Timeliness: missing vs stale, configurable thresholds
# ---------------------------------------------------------------------------


def test_timeliness_distinguishes_missing_timestamp_from_stale_data():
    ctx_with_thresholds = QualityContext(
        reference_time=NOW,
        warn_source_age_days=180,
        max_source_age_days=365,
        max_retrieval_age_days=30,
    )

    # Fresh record -> all pass
    fresh = _make_record(
        source_updated_at=NOW - timedelta(days=20),
        retrieved_at=NOW - timedelta(days=5),
    )
    assert check_source_updated_present(fresh, ctx_with_thresholds).status == "passed"
    assert check_source_freshness(fresh, ctx_with_thresholds).status == "passed"
    assert check_retrieval_freshness(fresh, ctx_with_thresholds).status == "passed"

    # Missing source_updated_at -> present warns, freshness is not_applicable (not stale!)
    missing_ts = _make_record(source_updated_at=None)
    assert (
        check_source_updated_present(missing_ts, ctx_with_thresholds).status
        == "warning"
    )
    assert (
        check_source_freshness(missing_ts, ctx_with_thresholds).status
        == "not_applicable"
    )

    # Aging record (between warn and max) -> warning
    aging = _make_record(source_updated_at=NOW - timedelta(days=220))
    assert check_source_freshness(aging, ctx_with_thresholds).status == "warning"

    # Stale record (> max_source_age_days) -> failed
    stale = _make_record(source_updated_at=NOW - timedelta(days=500))
    stale_res = check_source_freshness(stale, ctx_with_thresholds)
    assert stale_res.status == "failed"
    assert stale_res.details["age_days"] == pytest.approx(500.0)

    # Old capture retrieval -> warning
    old_capture = _make_record(retrieved_at=NOW - timedelta(days=45))
    assert (
        check_retrieval_freshness(old_capture, ctx_with_thresholds).status == "warning"
    )

    # No configured thresholds -> freshness checks are not_applicable (no arbitrary defaults)
    unconfigured_ctx = QualityContext(reference_time=NOW)
    assert check_source_freshness(stale, unconfigured_ctx).status == "not_applicable"
    assert (
        check_retrieval_freshness(old_capture, unconfigured_ctx).status
        == "not_applicable"
    )
