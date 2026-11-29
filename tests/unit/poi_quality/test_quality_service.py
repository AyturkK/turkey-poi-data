from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path

import pytest
from pydantic import ValidationError

from poi_acquisition.models import CaptureResult
from poi_normalization.adapters.osm import OSMNormalizer
from poi_normalization.models import (
    Address,
    AddressComponent,
    ContactPoint,
    Geometry,
    NormalizedRecord,
    POIName,
    SourceCategory,
)
from poi_quality import (
    DEFAULT_GENERAL_PROFILE,
    QUALITY_DIMENSIONS,
    TURKEY_GEOGRAPHIC_BOUNDS,
    FunctionRule,
    QualityAssessmentService,
    QualityContext,
    QualityProfile,
)
from poi_quality.rules.completeness import (
    check_address_present,
    check_contact_present,
)

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def _sample_record(**overrides) -> NormalizedRecord:
    defaults = {
        "source_id": "overture_places_turkey",
        "capture_id": "cap-001",
        "source_record_id": "rec-1",
        "source_record_type": "place",
        "names": [POIName(value="Test Restoran", name_type="primary")],
        "addresses": [
            Address(
                country="TR",
                province="İzmir",
                district="Çeşme",
                postal_code="35930",
                formatted="Alaçatı",
            )
        ],
        "contacts": [ContactPoint(contact_type="phone", value="+90 232 000 00 00")],
        "categories": [
            SourceCategory(scheme="overture", code="restaurant", label="restaurant")
        ],
        "geometry": Geometry(type="Point", coordinates=[26.3725, 38.3236]),
        "source_updated_at": NOW - timedelta(days=10),
        "retrieved_at": NOW - timedelta(days=1),
    }
    defaults.update(overrides)
    return NormalizedRecord(**defaults)


def test_general_profile_evaluates_all_four_dimensions_on_complete_record():
    service = QualityAssessmentService()
    record = _sample_record()
    ctx = QualityContext(
        reference_time=NOW,
        max_source_age_days=365,
        max_retrieval_age_days=30,
        expected_bounds=TURKEY_GEOGRAPHIC_BOUNDS,
    )

    assessment = service.assess(record, context=ctx)

    assert assessment.source_id == "overture_places_turkey"
    assert assessment.capture_id == "cap-001"
    assert assessment.source_record_id == "rec-1"
    assert assessment.profile_name == "general"
    assert assessment.poi_type is None
    assert not assessment.has_failures
    assert not assessment.has_warnings
    assert set(assessment.dimension_summaries.keys()) == set(QUALITY_DIMENSIONS)

    for dimension in QUALITY_DIMENSIONS:
        dim_results = assessment.results_for_dimension(dimension)
        assert len(dim_results) > 0
        summary = assessment.dimension_summaries[dimension]
        assert (
            summary.passed + summary.warning + summary.failed + summary.not_applicable
            == len(dim_results)
        )


def test_assessment_never_mutates_input_normalized_record():
    service = QualityAssessmentService()
    record = _sample_record(
        names=[],
        geometry=None,
        addresses=[
            Address(
                country="TR",
                province="Ankara",
                district="Çeşme",
                components=[AddressComponent(source_field="region", value="TR-06")],
            )
        ],
        source_updated_at=None,
    )
    before_json = record.model_dump_json()

    assessment = service.assess(
        record,
        context=QualityContext(reference_time=NOW, max_source_age_days=365),
    )

    assert assessment.has_failures
    assert record.model_dump_json() == before_json


def test_type_based_profile_extends_and_overrides_without_changing_general_profile():
    service = QualityAssessmentService()

    restaurant_profile = QualityProfile(
        name="restaurant",
        rules=(
            # Append a restaurant-specific rule (missing contacts -> warning)
            FunctionRule(
                "completeness.contact_present",
                "completeness",
                partial(check_contact_present, missing_status="warning"),
            ),
            # Tighten existing general rule (missing address -> failed for restaurants)
            FunctionRule(
                "completeness.address_present",
                "completeness",
                partial(check_address_present, missing_status="failed"),
            ),
        ),
    )
    service.register_type_profile("restaurant", restaurant_profile)

    no_contact_no_address = _sample_record(addresses=[], contacts=[])

    # General evaluation (no poi_type) is unaffected: address warns, no contact rule.
    general_assessment = service.assess(
        no_contact_no_address,
        context=QualityContext(reference_time=NOW),
    )
    general_by_id = {r.rule_id: r for r in general_assessment.results}
    assert general_assessment.profile_name == "general"
    assert general_by_id["completeness.address_present"].status == "warning"
    assert "completeness.contact_present" not in general_by_id

    # Restaurant evaluation applies tightened address rule + extra contact rule.
    restaurant_assessment = service.assess(
        no_contact_no_address,
        context=QualityContext(poi_type="restaurant", reference_time=NOW),
    )
    rest_by_id = {r.rule_id: r for r in restaurant_assessment.results}
    assert restaurant_assessment.profile_name == "general+restaurant"
    assert restaurant_assessment.poi_type == "restaurant"
    assert rest_by_id["completeness.address_present"].status == "failed"
    assert rest_by_id["completeness.contact_present"].status == "warning"
    # General profile itself remains untouched.
    assert len(DEFAULT_GENERAL_PROFILE.rules) == len(general_assessment.results)

    # Unknown poi_type safely falls back to general rules.
    park_assessment = service.assess(
        no_contact_no_address,
        context=QualityContext(poi_type="park", reference_time=NOW),
    )
    assert park_assessment.profile_name == "general"
    assert park_assessment.poi_type == "park"


def test_assess_many_works_across_different_sources_including_osm_pipeline(
    tmp_path: Path,
):
    osm_file = tmp_path / "sample.osm"
    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="38.3236" lon="26.3725" timestamp="2026-10-01T10:00:00Z">
                <tag k="name" v="Alaçatı Kahvecisi"/>
                <tag k="amenity" v="cafe"/>
                <tag k="addr:country" v="TR"/>
                <tag k="addr:city" v="İzmir"/>
                <tag k="addr:district" v="Çeşme"/>
            </node>
            <node id="2" lat="38.3237" lon="26.3726">
                <tag k="amenity" v="bench"/>
            </node>
        </osm>
        """,
        encoding="utf-8",
    )
    capture = CaptureResult(
        source_id="osm_geofabrik_turkey",
        capture_id="osm-cap-1",
        status="success",
        source_url="https://example.com/sample.osm",
        source_version="2026-10-01",
        retrieved_at_utc="2026-11-28T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="hash",
        record_count=2,
    )

    osm_records = list(OSMNormalizer().normalize(capture))
    municipal_record = _sample_record(
        source_id="tuzla_social_facilities",
        source_record_id="tuzla-1",
        names=[
            POIName(value="Tuzla Belediyesi Şelale Sosyal Tesisi", name_type="primary")
        ],
        addresses=[Address(country="TR", province="İstanbul", district="Tuzla")],
        geometry=Geometry(type="Point", coordinates=[29.3005, 40.8162]),
        source_updated_at=None,
    )

    service = QualityAssessmentService()
    assessments = list(
        service.assess_many(
            [*osm_records, municipal_record],
            context=QualityContext(
                reference_time=NOW,
                max_source_age_days=365,
                expected_bounds=TURKEY_GEOGRAPHIC_BOUNDS,
            ),
        )
    )

    assert len(assessments) == 3

    cafe_assessment = next(a for a in assessments if a.source_record_id == "node/1")
    assert not cafe_assessment.has_failures
    assert not cafe_assessment.has_warnings

    bench_assessment = next(a for a in assessments if a.source_record_id == "node/2")
    bench_by_id = {r.rule_id: r for r in bench_assessment.results}
    assert bench_by_id["completeness.name_present"].status == "failed"
    assert bench_by_id["timeliness.source_updated_present"].status == "warning"
    assert bench_by_id["timeliness.source_freshness"].status == "not_applicable"

    tuzla_assessment = next(a for a in assessments if a.source_record_id == "tuzla-1")
    assert tuzla_assessment.source_id == "tuzla_social_facilities"
    assert not tuzla_assessment.has_failures
    assert tuzla_assessment.has_warnings  # missing source_updated_at


# ---------------------------------------------------------------------------
# Stage 3: QualityContext bounds, POI type key normalization, duplicate rules,
# and batch reference_time consistency
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "valid_bounds",
    [
        TURKEY_GEOGRAPHIC_BOUNDS,
        (-180.0, -90.0, 180.0, 90.0),
        (26.0, 38.0, 27.5, 39.2),
    ],
)
def test_quality_context_accepts_valid_expected_bounds(valid_bounds):
    ctx = QualityContext(expected_bounds=valid_bounds)
    assert ctx.expected_bounds == valid_bounds


@pytest.mark.parametrize(
    "invalid_bounds",
    [
        # Non-finite values
        (float("nan"), 35.0, 44.0, 42.0),
        (25.0, float("nan"), 44.0, 42.0),
        (-float("inf"), 35.0, 44.0, 42.0),
        (25.0, 35.0, float("inf"), 42.0),
        (25.0, -float("inf"), 44.0, float("inf")),
        # Out-of-range WGS84 longitudes / latitudes
        (-181.0, 35.0, 44.0, 42.0),
        (25.0, 35.0, 181.0, 42.0),
        (25.0, -91.0, 44.0, 42.0),
        (25.0, 35.0, 44.0, 91.0),
        # Inverted (min > max) and degenerate zero-width / zero-height (min == max)
        (44.0, 35.0, 25.0, 42.0),
        (25.0, 42.0, 44.0, 35.0),
        (29.0, 35.0, 29.0, 42.0),
        (25.0, 41.0, 44.0, 41.0),
    ],
)
def test_quality_context_rejects_invalid_expected_bounds(invalid_bounds):
    with pytest.raises(ValidationError):
        QualityContext(expected_bounds=invalid_bounds)


def test_poi_type_keys_are_normalized_consistently_across_service_api():
    restaurant_profile = QualityProfile(
        name="restaurant",
        rules=(
            FunctionRule(
                "completeness.contact_present",
                "completeness",
                partial(check_contact_present, missing_status="warning"),
            ),
        ),
    )

    # Passed via constructor with mixed casing and whitespace
    service = QualityAssessmentService(
        type_profiles={"  Restaurant  ": restaurant_profile}
    )

    assert service.get_type_profile("restaurant") == restaurant_profile
    assert service.get_type_profile("RESTAURANT") == restaurant_profile
    assert service.get_type_profile(" Restaurant ") == restaurant_profile
    assert service.get_type_profile("   ") is None

    record = _sample_record(contacts=[])
    for variant in ("restaurant", "RESTAURANT", "  Restaurant  "):
        assessment = service.assess(
            record,
            context=QualityContext(poi_type=variant, reference_time=NOW),
        )
        assert assessment.profile_name == "general+restaurant"
        by_id = {r.rule_id: r for r in assessment.results}
        assert by_id["completeness.contact_present"].status == "warning"

    # Registered later via register_type_profile uses the exact same normalization
    museum_profile = QualityProfile(
        name="museum",
        rules=(
            FunctionRule(
                "completeness.contact_present",
                "completeness",
                partial(check_contact_present, missing_status="warning"),
            ),
        ),
    )
    service.register_type_profile("Tarihî Müze", museum_profile)
    assert service.get_type_profile("Tarihî Müze") == museum_profile
    assert service.get_type_profile("tarihi muze") == museum_profile
    assert service.get_type_profile("TARİHİ MÜZE") == museum_profile


def test_poi_type_key_collisions_raise_clear_error():
    profile_a = QualityProfile(name="food_a", rules=())
    profile_b = QualityProfile(name="food_b", rules=())

    # Collision inside constructor type_profiles
    with pytest.raises(ValueError, match="already registered"):
        QualityAssessmentService(
            type_profiles={"Restaurant": profile_a, "  restaurant  ": profile_b}
        )

    # Collision when registering a normalized duplicate via register_type_profile
    service = QualityAssessmentService(type_profiles={"Restaurant": profile_a})
    with pytest.raises(ValueError, match="already registered"):
        service.register_type_profile("RESTAURANT", profile_b)

    # Explicit replace=True is still supported when intentional
    service.register_type_profile("RESTAURANT", profile_b, replace=True)
    assert service.get_type_profile("restaurant") == profile_b

    # Empty / whitespace-only POI type key rejected
    with pytest.raises(ValueError, match="non-empty"):
        service.register_type_profile("   ", profile_a)


def test_quality_profile_rejects_duplicate_rule_ids_within_same_profile():
    rule_1 = FunctionRule(
        "completeness.contact_present",
        "completeness",
        partial(check_contact_present, missing_status="warning"),
    )
    rule_2 = FunctionRule(
        "completeness.contact_present",
        "completeness",
        partial(check_contact_present, missing_status="failed"),
    )

    with pytest.raises(ValueError, match="duplicate rule_id"):
        QualityProfile(name="broken_profile", rules=(rule_1, rule_2))


def test_assess_many_uses_single_shared_reference_time_for_entire_batch(monkeypatch):
    import poi_quality.service as service_module

    # Simulate a ticking clock that tracks calls and advances 10s per call.
    now_calls = 0
    tick_times = iter(
        [
            datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc),
            datetime(2026, 11, 29, 12, 0, 10, tzinfo=timezone.utc),
            datetime(2026, 11, 29, 12, 0, 20, tzinfo=timezone.utc),
        ]
    )

    class _TickingDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            nonlocal now_calls
            now_calls += 1
            return next(tick_times)

    monkeypatch.setattr(service_module, "datetime", _TickingDateTime)

    service = QualityAssessmentService()
    records = [
        _sample_record(source_record_id="r1"),
        _sample_record(source_record_id="r2"),
        _sample_record(source_record_id="r3"),
    ]

    # Lazy iterator: reference_time is not evaluated until consumption begins.
    stream = service.assess_many(records)
    assert now_calls == 0

    assessments = list(stream)
    assert now_calls == 1
    assert len(assessments) == 3
    evaluated_times = {a.evaluated_at for a in assessments}
    assert evaluated_times == {datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)}

    # With explicit reference_time, that exact caller timestamp is used for all records.
    explicit_time = datetime(2026, 11, 25, 8, 30, 0, tzinfo=timezone.utc)
    explicit_assessments = list(
        service.assess_many(
            records,
            context=QualityContext(reference_time=explicit_time),
        )
    )
    assert {a.evaluated_at for a in explicit_assessments} == {explicit_time}
