import struct
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from poi_acquisition.models import CaptureResult
from poi_normalization.adapters.overture import OvertureNormalizer


def _wkb_point(
    lon: float,
    lat: float,
    *,
    endian: str = "<",
    srid: int | None = None,
) -> bytes:
    byte_order = 1 if endian == "<" else 0

    if srid is not None:
        return struct.pack(f"{endian}BIIdd", byte_order, 0x20000001, srid, lon, lat)

    return struct.pack(f"{endian}BIdd", byte_order, 1, lon, lat)


def test_maps_overture_names_primary_common_and_rules():
    names = OvertureNormalizer._map_names(
        {
            "primary": "No22 Residence",
            "common": [("tr", "No22 Rezidans"), ("en", "No22 Residence")],
            "rules": [
                {"variant": "short", "language": "tr", "value": "No22"},
                {"variant": "alternate", "language": None, "value": "Residence 22"},
            ],
        }
    )

    assert len(names) == 5
    assert any(n.value == "No22 Residence" and n.name_type == "primary" for n in names)
    assert any(
        n.value == "No22 Rezidans" and n.language == "tr" and n.name_type == "localized"
        for n in names
    )
    assert any(
        n.value == "No22" and n.language == "tr" and n.name_type == "short"
        for n in names
    )
    assert any(
        n.value == "Residence 22" and n.name_type == "alternative" for n in names
    )


def test_maps_overture_address_without_forcing_ambiguous_admin_fields():
    addresses = OvertureNormalizer._map_addresses(
        [
            {
                "country": "TR",
                "region": "TR-35",
                "locality": "Çeşme",
                "postcode": "35930",
                "freeform": "19/1. Sk. no:38",
            }
        ]
    )

    assert len(addresses) == 1

    address = addresses[0]
    assert address.country == "TR"
    assert address.postal_code == "35930"
    assert address.formatted == "19/1. Sk. no:38"
    assert address.province is None
    assert address.district is None


def test_maps_addresses_with_only_ambiguous_or_empty_fields():
    assert OvertureNormalizer._map_addresses(None) == []
    assert OvertureNormalizer._map_addresses([]) == []

    addresses = OvertureNormalizer._map_addresses(
        [{"region": "TR-35", "locality": "Çeşme", "country": None}]
    )

    assert len(addresses) == 1

    address = addresses[0]
    assert len(address.components) == 2
    assert address.province is None
    assert address.district is None

    assert any(
        component.source_field == "region" and component.value == "TR-35"
        for component in address.components
    )
    assert any(
        component.source_field == "locality" and component.value == "Çeşme"
        for component in address.components
    )


def test_maps_multiple_overture_addresses():
    addresses = OvertureNormalizer._map_addresses(
        [
            {
                "country": "TR",
                "locality": "İzmir",
                "postcode": "35000",
                "freeform": "Birinci adres",
            },
            {
                "country": "TR",
                "locality": "İstanbul",
                "postcode": "34000",
                "freeform": "İkinci adres",
            },
        ]
    )

    assert len(addresses) == 2
    assert addresses[0].formatted == "Birinci adres"
    assert addresses[0].postal_code == "35000"
    assert addresses[1].formatted == "İkinci adres"
    assert addresses[1].postal_code == "34000"


def test_maps_overture_contacts():
    contacts = OvertureNormalizer._map_contacts(
        phones=["+905304987112"],
        websites=["https://example.com"],
        socials=[
            "https://www.facebook.com/112333285288004",
            "https://instagram.com/example_tr",
            "https://x.com/example_tr",
            "https://unknown.example.org/profile",
        ],
    )

    assert len(contacts) == 6
    assert any(
        c.contact_type == "phone" and c.value == "+905304987112" for c in contacts
    )
    assert any(
        c.contact_type == "website" and c.value == "https://example.com"
        for c in contacts
    )
    assert any(c.contact_type == "social" and c.label == "facebook" for c in contacts)
    assert any(c.contact_type == "social" and c.label == "instagram" for c in contacts)
    assert any(c.contact_type == "social" and c.label == "twitter" for c in contacts)
    assert any(
        c.contact_type == "social"
        and c.value == "https://unknown.example.org/profile"
        and c.label is None
        for c in contacts
    )


def test_maps_overture_categories_with_hierarchy_and_alternates():
    categories = OvertureNormalizer._map_categories(
        taxonomy={
            "primary": "grocery_store",
            "hierarchy": ["shopping", "food_and_beverage_store", "grocery_store"],
            "alternates": ["superstore", "grocery_store"],
        },
        basic_category="food_and_beverage_store",
    )

    assert len(categories) == 2
    assert categories[0].scheme == "overture"
    assert categories[0].code == "grocery_store"
    assert categories[0].path == [
        "shopping",
        "food_and_beverage_store",
        "grocery_store",
    ]
    assert categories[1].code == "superstore"
    assert categories[1].path == ["superstore"]


def test_maps_overture_categories_falls_back_to_basic_category():
    categories = OvertureNormalizer._map_categories(
        taxonomy=None,
        basic_category="cafe",
    )

    assert len(categories) == 1
    assert categories[0].scheme == "overture"
    assert categories[0].code == "cafe"
    assert categories[0].path == ["cafe"]


def test_maps_wkb_point_geometries_and_handles_invalid_values():
    le_geom = OvertureNormalizer._map_geometry(_wkb_point(26.3725, 38.3236, endian="<"))
    assert le_geom is not None
    assert le_geom.type == "Point"
    assert le_geom.coordinates == pytest.approx([26.3725, 38.3236])

    be_geom = OvertureNormalizer._map_geometry(_wkb_point(29.028, 40.991, endian=">"))
    assert be_geom is not None
    assert be_geom.coordinates == pytest.approx([29.028, 40.991])

    ewkb_geom = OvertureNormalizer._map_geometry(_wkb_point(29.0, 41.0, srid=4326))
    assert ewkb_geom is not None
    assert ewkb_geom.coordinates == pytest.approx([29.0, 41.0])

    assert OvertureNormalizer._map_geometry(None) is None
    assert OvertureNormalizer._map_geometry(b"\x01\x01\x00\x00") is None
    assert OvertureNormalizer._map_geometry(_wkb_point(200.0, 40.0)) is None
    assert OvertureNormalizer._map_geometry(_wkb_point(float("nan"), 40.0)) is None


def test_maps_source_updated_at_prefers_primary_source():
    updated = OvertureNormalizer._map_source_updated_at(
        [
            {
                "property": "/properties/confidence",
                "update_time": "2026-11-11T15:48:27Z",
            },
            {"property": "", "update_time": "2026-11-02T00:00:00.000Z"},
        ]
    )

    assert updated == datetime(2026, 11, 2, 0, 0, tzinfo=timezone.utc)


def test_normalizes_overture_parquet_file(tmp_path: Path):
    parquet_file = tmp_path / "places_sample.parquet"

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

    rows = [
        {
            "id": "overture-1",
            "version": 9,
            "names": {
                "primary": "Godik Cafe",
                "common": [("tr", "Godik Kafe")],
                "rules": [],
            },
            "basic_category": "cafe",
            "taxonomy": {
                "primary": "cafe",
                "hierarchy": ["food_and_drink", "casual_eatery", "cafe"],
                "alternates": None,
            },
            "confidence": 0.85,
            "addresses": [
                {
                    "freeform": "43. Sokak 12B",
                    "locality": "Çeşme",
                    "postcode": "35930",
                    "region": "TR-35",
                    "country": "TR",
                }
            ],
            "phones": ["+905304987112"],
            "websites": ["https://godikcafe.example"],
            "socials": ["https://www.facebook.com/226340364181452"],
            "sources": [
                {
                    "property": "",
                    "dataset": "meta",
                    "update_time": "2026-11-02T00:00:00.000Z",
                }
            ],
            "geometry": _wkb_point(26.3725, 38.3236),
        },
        {
            "id": "overture-2",
            "version": 3,
            "names": {
                "primary": "Eksik Geometri Mekanı",
                "common": None,
                "rules": None,
            },
            "basic_category": "restaurant",
            "taxonomy": None,
            "confidence": 0.4,
            "addresses": None,
            "phones": None,
            "websites": None,
            "socials": None,
            "sources": None,
            "geometry": None,
        },
    ]

    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, parquet_file)

    capture = CaptureResult(
        source_id="overture_places_turkey",
        capture_id="capture-overture-001",
        status="success",
        source_url="s3://overturemaps-us-west-2/release/2026-11-18.0/theme=places/type=place/*",
        source_version="2026-11-18.0",
        retrieved_at_utc="2026-11-23T22:49:03Z",
        raw_path=parquet_file,
        raw_bytes=parquet_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=2,
    )

    records = list(OvertureNormalizer(batch_size=1).normalize(capture))

    assert len(records) == 2

    first = records[0]
    assert first.source_id == "overture_places_turkey"
    assert first.capture_id == "capture-overture-001"
    assert first.source_record_id == "overture-1"
    assert first.source_record_type == "place"
    assert [n.value for n in first.names] == ["Godik Cafe", "Godik Kafe"]

    assert len(first.addresses) == 1
    address = first.addresses[0]
    assert address.country == "TR"
    assert address.postal_code == "35930"
    assert address.formatted == "43. Sokak 12B"
    assert address.province == "İzmir"
    assert address.district == "Çeşme"
    assert len(address.components) == 2
    assert any(
        c.source_field == "region" and c.value == "TR-35" for c in address.components
    )
    assert any(
        c.source_field == "locality" and c.value == "Çeşme" for c in address.components
    )
    assert any(
        r.source_field == "region"
        and r.status == "resolved"
        and r.original_value == "TR-35"
        and r.resolved_value == "İzmir"
        and r.code_system == "iso_3166_2_tr"
        for r in address.resolutions
    )
    assert any(
        r.source_field == "locality"
        and r.status == "resolved"
        and r.original_value == "Çeşme"
        and r.resolved_value == "Çeşme"
        for r in address.resolutions
    )

    assert first.source_attributes["addresses"][0]["region"] == "TR-35"
    assert first.source_attributes["addresses"][0]["locality"] == "Çeşme"
    assert first.source_attributes["confidence"] == 0.85
    assert first.categories[0].code == "cafe"
    assert first.categories[0].path == ["food_and_drink", "casual_eatery", "cafe"]
    assert first.geometry is not None
    assert first.geometry.type == "Point"
    assert first.geometry.coordinates == pytest.approx([26.3725, 38.3236])
    assert first.source_updated_at == datetime(2026, 11, 2, 0, 0, tzinfo=timezone.utc)
    assert first.retrieved_at == datetime(2026, 11, 23, 22, 49, 3, tzinfo=timezone.utc)

    second = records[1]
    assert second.source_record_id == "overture-2"
    assert second.geometry is None
    assert second.addresses == []
    assert second.categories[0].code == "restaurant"


def test_rejects_non_success_capture(tmp_path: Path):
    dummy_file = tmp_path / "dummy.parquet"
    dummy_file.write_bytes(b"")

    capture = CaptureResult(
        source_id="overture_places_turkey",
        capture_id="failed-capture",
        status="failed",
        source_url="https://example.com/places.parquet",
        source_version="2026-11-18.0",
        retrieved_at_utc="2026-11-23T22:49:03Z",
        raw_path=dummy_file,
        raw_bytes=0,
        raw_sha256="test-hash",
        record_count=0,
    )

    with pytest.raises(ValueError, match="Cannot normalize capture with status"):
        list(OvertureNormalizer().normalize(capture))


def test_normalizes_row_with_numpy_array_fields(tmp_path: Path):
    import numpy as np

    dummy_file = tmp_path / "dummy.parquet"
    dummy_file.write_bytes(b"")

    capture = CaptureResult(
        source_id="overture_places_turkey",
        capture_id="capture-overture-001",
        status="success",
        source_url="https://example.com/places.parquet",
        source_version="2026-11-18.0",
        retrieved_at_utc="2026-11-28T05:49:47Z",
        raw_path=dummy_file,
        raw_bytes=0,
        raw_sha256="test-hash",
        record_count=1,
    )

    row = {
        "id": "a049139d-dbf3-43ad-8455-4355b61980f3",
        "version": 3,
        "names": {
            "primary": "Avis",
            "common": None,
            "rules": np.array(
                [
                    {
                        "variant": "official",
                        "language": None,
                        "value": "Avis Car Rental",
                    }
                ],
                dtype=object,
            ),
        },
        "basic_category": "rental_service",
        "taxonomy": {
            "primary": "car_rental_service",
            "hierarchy": np.array(
                [
                    "services_and_business",
                    "rental_service",
                    "vehicle_rental_service",
                    "car_rental_service",
                ],
                dtype=object,
            ),
            "alternates": None,
        },
        "confidence": 0.8438994944095612,
        "addresses": np.array(
            [
                {
                    "freeform": "Musalla Mah. 1065. SK.",
                    "locality": "IZMIR",
                    "postcode": "35930",
                    "region": None,
                    "country": "TR",
                }
            ],
            dtype=object,
        ),
        "phones": None,
        "websites": np.array(
            ["https://www.avis.com/en/locations/eur/tr/izmir/cesm"],
            dtype=object,
        ),
        "socials": None,
        "sources": np.array(
            [
                {
                    "property": "",
                    "dataset": "AllThePlaces",
                    "update_time": "2026-11-07T09:11:21.000Z",
                }
            ],
            dtype=object,
        ),
        "geometry": _wkb_point(26.30444444, 38.31638889),
    }

    record = OvertureNormalizer()._normalize_row(
        row=row,
        capture=capture,
        retrieved_at=datetime(2026, 11, 28, 5, 49, 47, tzinfo=timezone.utc),
    )

    assert [n.value for n in record.names] == ["Avis", "Avis Car Rental"]
    assert record.names[0].name_type == "primary"
    assert record.names[1].name_type == "official"

    assert len(record.addresses) == 1
    address = record.addresses[0]
    assert address.country == "TR"
    assert address.postal_code == "35930"
    assert address.formatted == "Musalla Mah. 1065. SK."
    assert len(address.components) == 1
    assert address.components[0].source_field == "locality"
    assert address.components[0].value == "IZMIR"

    assert record.source_updated_at == datetime(
        2026, 11, 7, 9, 11, 21, tzinfo=timezone.utc
    )
    assert isinstance(record.source_attributes["addresses"], list)
    assert isinstance(record.source_attributes["sources"], list)
    assert record.model_dump_json()
