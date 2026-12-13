"""Unit tests for sidecar source provenance and freshness metadata utilities."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from poi_acquisition.metadata import (
    DatasetMetadata,
    RecordUpdateInfo,
    parse_http_datetime,
    read_metadata,
    resolve_record_metadata,
    write_metadata,
)
from poi_acquisition.sources.tursab_ski_centers.prepare import parse_ski_centers_html


def test_dataset_metadata_roundtrip_preserves_null_update_dates(tmp_path: Path) -> None:
    retrieved = datetime(2026, 12, 12, 18, 30, 0, tzinfo=timezone.utc)
    prepared = datetime(2026, 12, 12, 18, 31, 0, tzinfo=timezone.utc)
    meta = DatasetMetadata(
        source_id="tursab_ski_centers",
        source_url="https://www.tursab.org.tr/istatistikler-icerik/dagcilik-ve-kayak",
        retrieved_at=retrieved,
        prepared_at=prepared,
        dataset_updated_at=None,
        dataset_updated_at_source=None,
    )
    meta_path = tmp_path / "ski_centers.meta.json"
    write_metadata(meta_path, meta)

    loaded = read_metadata(meta_path)
    assert loaded == meta
    assert loaded.dataset_updated_at is None
    assert loaded.dataset_updated_at_source is None
    assert loaded.sensitive_file is None
    assert loaded.sensitive_fields == []
    assert loaded.records == {}


def test_dataset_metadata_tracks_sensitive_sidecar_declaration(tmp_path: Path) -> None:
    meta = DatasetMetadata(
        source_id="tssf_diving_centers",
        sensitive_file="diving_centers.sensitive.jsonl",
        sensitive_fields=["authorized_person", "mobile", "guides", "instructors"],
    )
    meta_path = tmp_path / "diving_centers.meta.json"
    write_metadata(meta_path, meta)

    loaded = read_metadata(meta_path)
    assert loaded.sensitive_file == "diving_centers.sensitive.jsonl"
    assert loaded.sensitive_fields == [
        "authorized_person",
        "mobile",
        "guides",
        "instructors",
    ]


def test_resolve_record_metadata_supports_native_record_date_field() -> None:
    dataset_meta = DatasetMetadata(
        source_id="wikidata",
        dataset_updated_at="2026-12-09",
        dataset_updated_at_source="sparql_dump_date",
        record_updated_at_field="date_modified",
        record_updated_at_field_source="wikidata_schema_dateModified",
    )
    row_with_date = {"qid": "Q123", "date_modified": "2024-03-18T10:00:00Z"}
    row_without_date = {"qid": "Q456", "date_modified": None}

    resolved_1 = resolve_record_metadata(dataset_meta, "Q123", record=row_with_date)
    assert resolved_1.record_updated_at == "2024-03-18T10:00:00Z"
    assert resolved_1.record_updated_at_source == "wikidata_schema_dateModified"
    assert resolved_1.dataset_updated_at == "2026-12-09"

    resolved_2 = resolve_record_metadata(dataset_meta, "Q456", record=row_without_date)
    assert resolved_2.record_updated_at is None
    assert resolved_2.record_updated_at_source is None
    assert resolved_2.dataset_updated_at == "2026-12-09"


def test_sparse_record_metadata_keeps_dataset_and_record_dates_separate() -> None:
    dataset_meta = DatasetMetadata(
        source_id="example_source",
        source_url="https://example.com/data.xlsx",
        retrieved_at=datetime(2026, 12, 12, 18, 30, 0, tzinfo=timezone.utc),
        prepared_at=datetime(2026, 12, 12, 18, 35, 0, tzinfo=timezone.utc),
        dataset_updated_at="2025",
        dataset_updated_at_source="website_notice",
        records={
            "row_a": RecordUpdateInfo(
                record_updated_at="2023",
                record_updated_at_source="website_detail_note",
            ),
            "row_b": RecordUpdateInfo(
                record_updated_at="2023",
                record_updated_at_source="website_detail_note",
            ),
        },
    )

    # Row with its own update date keeps both dates distinct.
    resolved_a = resolve_record_metadata(dataset_meta, "row_a")
    assert resolved_a.record_updated_at == "2023"
    assert resolved_a.record_updated_at_source == "website_detail_note"
    assert resolved_a.dataset_updated_at == "2025"
    assert resolved_a.dataset_updated_at_source == "website_notice"
    assert resolved_a.retrieved_at == dataset_meta.retrieved_at

    # Row without a record-level override does NOT inherit dataset_updated_at as record_updated_at.
    resolved_c = resolve_record_metadata(dataset_meta, "row_c")
    assert resolved_c.record_updated_at is None
    assert resolved_c.record_updated_at_source is None
    assert resolved_c.dataset_updated_at == "2025"
    assert resolved_c.dataset_updated_at_source == "website_notice"


def test_parse_http_datetime() -> None:
    assert (
        parse_http_datetime("Sat, 12 Dec 2026 18:16:44 GMT")
        == "2026-12-12T18:16:44+00:00"
    )
    assert parse_http_datetime(None) is None
    assert parse_http_datetime("not-a-date") is None


def test_tursab_parser_keeps_data_rows_free_of_embedded_metadata() -> None:
    sample_html = """
    <html><body><table>
      <tr><td colspan="4">KAR TURİZMİ TESİSLERİ</td></tr>
      <tr><td>Kayak Merkezi</td><td>Mevcut yatak</td><td>Mekanik tesis</td><td>Kapasite</td></tr>
      <tr><td>Bolu Kartalkaya</td><td>1223</td><td>9 lift</td><td>4750 kişi /saat</td></tr>
    </table></body></html>
    """
    records = parse_ski_centers_html(sample_html)
    assert len(records) == 1
    record = records[0]
    assert record["raw_name"] == "Bolu Kartalkaya"
    assert record["province"] == "Bolu"
    assert record["ski_center_name"] == "Kartalkaya"
    assert record["bed_capacity"] == 1223
    assert "metadata" not in record
