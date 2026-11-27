"""Download supplemental geographic sources on explicit user request."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poi_dashboard.paths import PROGRESS_PATH, ROOT
from poi_dashboard.schema import OBSERVATION_FIELDS
from poi_acquisition import acquire_source
from poi_sources import get_source, update_source_state

def progress(state: str, stage: str, message: str, **details: object) -> None:
    PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        previous = json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous = {}
    now = datetime.now(timezone.utc).isoformat()
    value = {
        **previous,
        "state": state,
        "operation": details.pop("operation", "source_download"),
        "source_id": details.pop("source_id", ""),
        "stage": stage,
        "message": message,
        "updated_at_utc": now,
        **details,
    }
    if state == "running" and stage == "starting":
        value["started_at_utc"] = now
    temporary = PROGRESS_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(PROGRESS_PATH)


def acquisition_progress(operation: str, source_id: str):
    def report(event: dict) -> None:
        stage = event.get("stage", "downloading")
        details = {
            key: value for key, value in event.items()
            if key not in {"stage", "message", "source_id"}
        }
        progress(
            "running", stage, event.get("message", "Kaynak ediniliyor"),
            operation=operation, source_id=source_id, **details,
        )

    return report


def download_geonames(reuse_existing: bool = False) -> None:
    source_id = "geonames_turkey"
    processed_path = ROOT / "data" / "processed" / "sources" / "geonames_tr.csv"
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    progress("running", "starting", "GeoNames Türkiye indiriliyor", operation="source_download", source_id=source_id)
    capture = acquire_source(
        source_id,
        force=not reuse_existing,
        progress_callback=acquisition_progress("source_download", source_id),
    )
    archive_path = capture.raw_path
    text_path = archive_path.parent / "TR.txt"

    with zipfile.ZipFile(archive_path) as archive:
        member = next((name for name in archive.namelist() if Path(name).name == "TR.txt"), None)
        if not member:
            raise RuntimeError("GeoNames ZIP içinde TR.txt veri dosyası bulunamadı.")
        with archive.open(member) as source, text_path.open("wb") as output:
            while chunk := source.read(1024 * 1024):
                output.write(chunk)

    count = 0
    temporary = processed_path.with_suffix(".csv.tmp")
    with text_path.open("r", encoding="utf-8", newline="") as source, temporary.open(
        "w", encoding="utf-8-sig", newline=""
    ) as output:
        writer = csv.DictWriter(output, fieldnames=OBSERVATION_FIELDS)
        writer.writeheader()
        for row in csv.reader(source, delimiter="\t"):
            if len(row) < 18:
                continue
            record = {
                "geonameid": row[0], "name": row[1], "ascii_name": row[2],
                "alternate_names": row[3], "latitude": row[4], "longitude": row[5],
                "feature_class": row[6], "feature_code": row[7],
                "country_code": row[8], "admin1": row[10], "admin2": row[11],
                "population": row[14], "timezone": row[17], "modified": row[18] if len(row) > 18 else "",
            }
            writer.writerow({
                "source_id": source_id,
                "source_record_id": row[0],
                "name_raw": row[1],
                "category_raw": row[7],
                "description_raw": row[6],
                "address_raw": "",
                "latitude": row[4], "longitude": row[5],
                "opening_time_raw": "", "closing_time_raw": "", "phone_raw": "",
                "quality_flags": "",
                "raw_record_json": json.dumps(record, ensure_ascii=False),
            })
            count += 1
            if count % 10_000 == 0:
                progress("running", "normalizing", f"GeoNames kayıtları hazırlanıyor: {count:,}",
                         operation="source_download", source_id=source_id, rows_written=count)
    temporary.replace(processed_path)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    update_source_state(source_id, {
        "raw_file": archive_path.relative_to(ROOT).as_posix(),
        "extracted_file": text_path.relative_to(ROOT).as_posix(),
        "processed_file": processed_path.relative_to(ROOT).as_posix(),
        "record_count": count,
        "retrieved_at_utc": capture.retrieved_at_utc,
        "source_version": capture.source_version,
        "raw_sha256": capture.raw_sha256,
        "raw_bytes": capture.raw_bytes,
        "resolved_url": capture.source_url,
        "status": "collected",
        "last_attempt_status": "succeeded",
        "last_attempt_at_utc": retrieved_at,
        "last_error": None,
    })
    progress("completed", "completed", f"GeoNames hazır: {count:,} coğrafi kayıt",
             operation="source_download", source_id=source_id, rows_written=count)


def download_overture() -> None:
    import duckdb

    source_id = "overture_places_turkey"
    source = get_source(source_id)
    processed_path = ROOT / source["processed_file"]
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    csv_temp = processed_path.with_suffix(".csv.tmp")
    progress("running", "starting", "Overture ham verisi ediniliyor", operation="overture", source_id=source_id)
    capture = acquire_source(
        source_id,
        force=True,
        progress_callback=acquisition_progress("overture", source_id),
    )

    connection = duckdb.connect()
    stop_heartbeat = threading.Event()

    def refresh_status() -> None:
        while not stop_heartbeat.wait(15):
            progress("running", "normalizing", "Overture yerel Parquet tablosu hazırlanıyor",
                     operation="overture", source_id=source_id)

    heartbeat = threading.Thread(target=refresh_status, daemon=True)
    heartbeat.start()
    try:
        connection.execute("INSTALL spatial")
        connection.execute("LOAD spatial")
        normalized_query = f"""
            SELECT '{source_id}' AS source_id,
                   id AS source_record_id,
                   coalesce(names.primary, '') AS name_raw,
                   coalesce(basic_category, taxonomy.primary, '') AS category_raw,
                   CAST(taxonomy AS VARCHAR) AS description_raw,
                   coalesce(addresses[1].freeform, '') AS address_raw,
                   CAST(ST_Y(geometry) AS VARCHAR) AS latitude,
                   CAST(ST_X(geometry) AS VARCHAR) AS longitude,
                   '' AS opening_time_raw, '' AS closing_time_raw,
                   coalesce(CAST(phones[1] AS VARCHAR), '') AS phone_raw,
                   '' AS quality_flags,
                   to_json(struct_pack(version := version, confidence := confidence,
                       websites := websites, socials := socials, sources := sources)) AS raw_record_json
            FROM read_parquet('{capture.raw_path.as_posix()}')
        """
        connection.execute(
            f"COPY ({normalized_query}) TO '{csv_temp.as_posix()}' (FORMAT CSV, HEADER, DELIMITER ',')"
        )
        row_count = capture.record_count
        if row_count is None:
            row_count = connection.execute(
                f"SELECT count(*) FROM read_parquet('{capture.raw_path.as_posix()}')"
            ).fetchone()[0]
    except Exception:
        csv_temp.unlink(missing_ok=True)
        raise
    finally:
        stop_heartbeat.set()
        heartbeat.join(timeout=2)
        connection.close()

    csv_temp.replace(processed_path)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    update_source_state(source_id, {
        "raw_file": capture.raw_path.relative_to(ROOT).as_posix(),
        "processed_file": processed_path.relative_to(ROOT).as_posix(),
        "resolved_url": capture.source_url,
        "record_count": row_count,
        "source_version": capture.source_version,
        "retrieved_at_utc": capture.retrieved_at_utc,
        "raw_sha256": capture.raw_sha256,
        "raw_bytes": capture.raw_bytes,
        "status": "collected",
        "last_attempt_status": "succeeded",
        "last_attempt_at_utc": retrieved_at,
        "last_error": None,
    })
    progress("completed", "completed", f"Overture Türkiye hazır: {row_count:,} kayıt",
             operation="overture", source_id=source_id, rows_written=row_count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("geonames", "overture"))
    parser.add_argument("--reuse-existing", action="store_true", help="Reuse an already downloaded GeoNames archive")
    args = parser.parse_args()
    source = args.source
    try:
        if source == "geonames":
            download_geonames(reuse_existing=args.reuse_existing)
        else:
            download_overture()
    except Exception as error:
        source_id = {
            "geonames": "geonames_turkey",
            "overture": "overture_places_turkey",
        }[source]
        update_source_state(source_id, {
            "last_attempt_status": "failed",
            "last_error": str(error),
            "last_attempt_at_utc": datetime.now(timezone.utc).isoformat(),
        })
        progress("failed", "failed", "Kaynak işlemi başarısız oldu", operation=source,
                 source_id=source_id, error=str(error))
        raise


if __name__ == "__main__":
    main()
