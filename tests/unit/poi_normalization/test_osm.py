from poi_normalization.adapters.osm import OSMNormalizer


def test_maps_osm_names():
    tags = {
        "name": "Galeri Kandil",
        "name:tr": "Galeri Kandil",
        "alt_name": "Kandil Gallery",
    }

    names = OSMNormalizer._map_names(tags)

    assert any(name.value == "Galeri Kandil" for name in names)
    assert any(name.language == "tr" for name in names)
    assert any(name.name_type == "alternative" for name in names)


def test_maps_osm_categories():
    categories = OSMNormalizer._map_categories(
        {
            "shop": "gift",
            "tourism": "gallery",
        }
    )

    assert len(categories) == 2
    assert any(category.code == "shop=gift" for category in categories)
    assert all(category.scheme == "osm" for category in categories)


def test_maps_osm_address():
    address = OSMNormalizer._map_address(
        {
            "addr:country": "TR",
            "addr:district": "Tuzla",
            "addr:street": "Example Street",
        }
    )

    assert address is not None
    assert address.country == "TR"
    assert address.district == "Tuzla"
    assert address.street == "Example Street"


def test_returns_none_when_address_is_missing():
    assert OSMNormalizer._map_address({}) is None


def test_maps_osm_contacts():
    contacts = OSMNormalizer._map_contacts(
        {
            "phone": "+90 216 000 00 00",
            "website": "https://example.com",
            "contact:instagram": "example",
        }
    )

    assert len(contacts) == 3
    assert any(contact.contact_type == "phone" for contact in contacts)
    assert any(contact.contact_type == "website" for contact in contacts)
    assert any(
        contact.contact_type == "social" and contact.label == "instagram"
        for contact in contacts
    )


from datetime import datetime, timezone
from pathlib import Path

from poi_acquisition.models import CaptureResult


def test_normalizes_osm_xml_file(tmp_path: Path):
    osm_file = tmp_path / "sample.osm"
    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.0" lon="29.0"/>
            <node id="2" lat="40.0" lon="29.1"/>
            <node id="3" lat="40.1" lon="29.1"/>
            <node id="4" lat="40.0" lon="29.0"/>
            <way id="10">
                <nd ref="1"/>
                <nd ref="2"/>
                <nd ref="3"/>
                <nd ref="4"/>
                <tag k="amenity" v="restaurant"/>
                <tag k="name" v="Test Restaurant"/>
            </way>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm_test",
        capture_id="capture_001",
        status="success",
        source_url="https://example.com/sample.osm",
        source_version="test",
        retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test_hash",
        record_count=5,
    )

    records = list(OSMNormalizer().normalize(capture))

    assert len(records) == 5

    way_record = next(
        record for record in records if record.source_record_id == "way/10"
    )

    assert way_record.source_id == "osm_test"
    assert way_record.capture_id == "capture_001"
    assert way_record.source_record_type == "way"
    assert way_record.names[0].value == "Test Restaurant"
    assert way_record.categories[0].code == "amenity=restaurant"
    assert way_record.geometry is not None
    assert way_record.geometry.type == "Polygon"


def test_normalizes_osm_file(tmp_path):
    osm_file = tmp_path / "sample.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.876" lon="29.234">
                <tag k="name" v="Test Mekanı"/>
                <tag k="amenity" v="restaurant"/>
                <tag k="addr:district" v="Tuzla"/>
            </node>
            <node id="2" lat="40.877" lon="29.234"/>
            <node id="3" lat="40.877" lon="29.235"/>
            <node id="4" lat="40.876" lon="29.235"/>
            <way id="10">
                <nd ref="2"/>
                <nd ref="3"/>
                <nd ref="4"/>
                <nd ref="2"/>
                <tag k="building" v="yes"/>
                <tag k="name" v="Test Binası"/>
            </way>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="test-capture",
        status="success",
        source_url="https://example.com/test.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=5,
    )

    records = list(OSMNormalizer().normalize(capture))

    assert len(records) == 5

    node = next(record for record in records if record.source_record_id == "node/1")
    way = next(record for record in records if record.source_record_id == "way/10")

    assert node.names[0].value == "Test Mekanı"
    assert node.address.district == "Tuzla"
    assert node.geometry.type == "Point"
    assert node.categories[0].code == "amenity=restaurant"

    assert way.names[0].value == "Test Binası"
    assert way.geometry.type == "Polygon"

    assert all(record.source_id == "osm" for record in records)
    assert all(record.capture_id == "test-capture" for record in records)
    assert all(
        record.retrieved_at == datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
        for record in records
    )


def test_normalizes_multipolygon_relation_with_inner_ring(tmp_path):
    osm_file = tmp_path / "multipolygon.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.0" lon="29.0"/>
            <node id="2" lat="40.0" lon="33.0"/>
            <node id="3" lat="44.0" lon="33.0"/>
            <node id="4" lat="44.0" lon="29.0"/>

            <node id="5" lat="41.0" lon="30.0"/>
            <node id="6" lat="41.0" lon="32.0"/>
            <node id="7" lat="43.0" lon="32.0"/>
            <node id="8" lat="43.0" lon="30.0"/>

            <way id="100">
                <nd ref="1"/>
                <nd ref="2"/>
                <nd ref="3"/>
                <nd ref="4"/>
                <nd ref="1"/>
            </way>

            <way id="101">
                <nd ref="5"/>
                <nd ref="6"/>
                <nd ref="7"/>
                <nd ref="8"/>
                <nd ref="5"/>
            </way>

            <relation id="200">
                <member type="way" ref="100" role="outer"/>
                <member type="way" ref="101" role="inner"/>
                <tag k="type" v="multipolygon"/>
                <tag k="leisure" v="park"/>
                <tag k="name" v="Test Parkı"/>
            </relation>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="multipolygon-test",
        status="success",
        source_url="https://example.com/multipolygon.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=17,
    )

    records = list(OSMNormalizer().normalize(capture))

    relation_records = [
        record for record in records if record.source_record_id == "relation/200"
    ]

    assert len(relation_records) == 1

    relation = relation_records[0]

    assert relation.source_record_type == "relation"
    assert relation.names[0].value == "Test Parkı"

    assert relation.geometry is not None
    assert relation.geometry.type == "Polygon"

    # One outer ring and one inner ring.
    assert len(relation.geometry.coordinates) == 2

    outer_ring, inner_ring = relation.geometry.coordinates

    # Both rings must be closed.
    assert outer_ring[0] == outer_ring[-1]
    assert inner_ring[0] == inner_ring[-1]

    # The original Relation must not be emitted separately.
    assert sum(record.source_record_id == "relation/200" for record in records) == 1


def test_normalizes_multipolygon_relation_with_multiple_outer_rings(tmp_path):
    osm_file = tmp_path / "multi_outer.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.0" lon="29.0"/>
            <node id="2" lat="40.0" lon="30.0"/>
            <node id="3" lat="41.0" lon="30.0"/>
            <node id="4" lat="41.0" lon="29.0"/>

            <node id="5" lat="40.0" lon="32.0"/>
            <node id="6" lat="40.0" lon="33.0"/>
            <node id="7" lat="41.0" lon="33.0"/>
            <node id="8" lat="41.0" lon="32.0"/>

            <way id="100">
                <nd ref="1"/>
                <nd ref="2"/>
                <nd ref="3"/>
                <nd ref="4"/>
                <nd ref="1"/>
            </way>

            <way id="101">
                <nd ref="5"/>
                <nd ref="6"/>
                <nd ref="7"/>
                <nd ref="8"/>
                <nd ref="5"/>
            </way>

            <relation id="200">
                <member type="way" ref="100" role="outer"/>
                <member type="way" ref="101" role="outer"/>
                <tag k="type" v="multipolygon"/>
                <tag k="leisure" v="park"/>
                <tag k="name" v="Çok Parçalı Park"/>
            </relation>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="multi-outer-test",
        status="success",
        source_url="https://example.com/multi_outer.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=11,
    )

    records = list(OSMNormalizer().normalize(capture))

    relation_records = [
        record for record in records if record.source_record_id == "relation/200"
    ]

    assert len(relation_records) == 1

    relation = relation_records[0]

    assert relation.geometry is not None
    assert relation.geometry.type == "MultiPolygon"

    # Two independent outer polygons.
    assert len(relation.geometry.coordinates) == 2

    for polygon in relation.geometry.coordinates:
        assert len(polygon) == 1
        outer_ring = polygon[0]
        assert outer_ring[0] == outer_ring[-1]


def test_preserves_node_record_without_valid_location(tmp_path):
    osm_file = tmp_path / "invalid_node.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1">
                <tag k="name" v="Konumu Eksik Mekan"/>
                <tag k="amenity" v="restaurant"/>
            </node>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="invalid-node-test",
        status="success",
        source_url="https://example.com/invalid_node.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=1,
    )

    records = list(OSMNormalizer().normalize(capture))

    assert len(records) == 1

    record = records[0]

    assert record.source_record_id == "node/1"
    assert record.geometry is None
    assert record.names[0].value == "Konumu Eksik Mekan"
    assert any(category.code == "amenity=restaurant" for category in record.categories)


def test_preserves_way_record_with_missing_node_location(tmp_path):
    osm_file = tmp_path / "invalid_way.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.0" lon="29.0"/>
            <node id="2"/>
            <node id="3" lat="41.0" lon="30.0"/>

            <way id="100">
                <nd ref="1"/>
                <nd ref="2"/>
                <nd ref="3"/>
                <tag k="name" v="Eksik Konumlu Yol"/>
                <tag k="highway" v="residential"/>
            </way>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="invalid-way-test",
        status="success",
        source_url="https://example.com/invalid_way.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=4,
    )

    records = list(OSMNormalizer().normalize(capture))

    way_records = [record for record in records if record.source_record_id == "way/100"]

    assert len(way_records) == 1

    way = way_records[0]

    assert way.geometry is None
    assert way.names[0].value == "Eksik Konumlu Yol"
    assert any(category.code == "highway=residential" for category in way.categories)


def test_preserves_relation_record_when_geometry_is_incomplete(tmp_path):
    osm_file = tmp_path / "incomplete_relation.osm"

    osm_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test">
            <node id="1" lat="40.0" lon="29.0"/>
            <node id="2" lat="40.0" lon="30.0"/>
            <node id="3" lat="41.0" lon="30.0"/>

            <way id="100">
                <nd ref="1"/>
                <nd ref="2"/>
                <nd ref="3"/>
                <nd ref="1"/>
            </way>

            <relation id="200">
                <member type="way" ref="100" role="outer"/>
                <member type="way" ref="999" role="outer"/>
                <tag k="type" v="multipolygon"/>
                <tag k="leisure" v="park"/>
                <tag k="name" v="Eksik Geometrili Park"/>
            </relation>
        </osm>
        """,
        encoding="utf-8",
    )

    capture = CaptureResult(
        source_id="osm",
        capture_id="incomplete-relation-test",
        status="success",
        source_url="https://example.com/incomplete_relation.osm",
        source_version="test",
        retrieved_at_utc="2026-11-27T10:00:00Z",
        raw_path=osm_file,
        raw_bytes=osm_file.stat().st_size,
        raw_sha256="test-hash",
        record_count=6,
    )

    records = list(OSMNormalizer().normalize(capture))

    relation_records = [
        record for record in records if record.source_record_id == "relation/200"
    ]

    assert len(relation_records) == 1

    relation = relation_records[0]

    assert relation.geometry is None
    assert relation.names[0].value == "Eksik Geometrili Park"
    assert any(category.code == "leisure=park" for category in relation.categories)
