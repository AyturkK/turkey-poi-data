"""Download the Geofabrik Turkey extract and export tagged POI candidates."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

import osmium

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poi_dashboard.paths import (
    DATA_DIR,
    POI_GEOMETRY_PATH,
    POI_PATH,
    PROCESSED_DIR,
    PROGRESS_PATH,
    ROOT,
)
from poi_dashboard.schema import POI_FIELDS, POI_KEYS
from poi_acquisition import acquire_source
from poi_sources import get_source, update_source_state

MANIFEST_PATH = DATA_DIR / "manifest.json"
BASE_POI_KEYS = tuple(key for key in POI_KEYS if key != "natural")
NATURAL_UNNAMED_VALUES = frozenset({
    "bay", "beach", "cave_entrance", "cape", "cliff", "dune", "glacier",
    "geyser", "hot_spring", "island", "peak", "peninsula", "reef", "ridge",
    "saddle", "spring", "valley", "volcano", "waterfall",
})
NATURAL_NAME_KEYS = ("name", "official_name", "alt_name", "loc_name")


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {}


def save_manifest(manifest: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = MANIFEST_PATH.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.replace(MANIFEST_PATH)


def write_progress(state: str, operation: str, stage: str, message: str, **details) -> None:
    PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        previous = json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous = {}
    progress = {
        **previous,
        "state": state,
        "operation": operation,
        "stage": stage,
        "message": message,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        **details,
    }
    is_new_run = stage == "checking" or (stage == "scanning" and details.get("rows_written") == 0)
    if state == "running" and (previous.get("operation") != operation or is_new_run):
        progress["started_at_utc"] = progress["updated_at_utc"]
        progress.pop("error", None)
    temporary = PROGRESS_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(PROGRESS_PATH)


def record_source(manifest: dict, source: dict) -> None:
    manifest.update({
        "source": "OpenStreetMap via Geofabrik",
        "url": source.get("resolved_url") or source["original_url"],
        "source_version": source.get("source_version"),
        "file_modified_at_utc": source.get("snapshot_data_time_utc"),
        "raw_file": source["raw_file"],
        "raw_bytes": source.get("raw_bytes"),
        "sha256": source.get("raw_sha256"),
        "downloaded_at_utc": source.get("retrieved_at_utc"),
        "license": source["license"],
    })


def download(force: bool = False) -> None:
    def report_progress(event: dict) -> None:
        stage = event.get("stage", "downloading")
        write_progress(
            "running", "download", stage,
            event.get("message", "PBF ediniliyor"),
            **{key: value for key, value in event.items() if key not in {"stage", "message"}},
        )

    write_progress("running", "download", "checking", "PBF kaynağı kontrol ediliyor")
    previous_manifest = load_manifest()
    capture = acquire_source(
        "osm_geofabrik_turkey", force=force, progress_callback=report_progress
    )
    if previous_manifest.get("sha256") != capture.raw_sha256:
        for key in (
            "poi_csv", "poi_rows", "poi_geometry", "poi_geometry_rows",
            "poi_geometry_errors", "poi_geometry_error_samples",
            "exported_at_utc", "poi_keys", "natural_poi_policy",
        ):
            previous_manifest.pop(key, None)
    record_source(previous_manifest, get_source("osm_geofabrik_turkey"))
    save_manifest(previous_manifest)
    write_progress("completed", "download", "completed", "PBF hazır")
    print(f"Saved {capture.raw_path}")


def export_pois() -> None:
    source = get_source("osm_geofabrik_turkey")
    pbf_path = ROOT / source["raw_file"]
    if not pbf_path.is_file():
        raise FileNotFoundError(f"PBF not found: {pbf_path}. Run the download command first.")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    temporary_csv = POI_PATH.with_suffix(".csv.tmp")
    temporary_geometry = POI_GEOMETRY_PATH.with_name(POI_GEOMETRY_PATH.name + ".tmp")
    write_progress(
        "running", "export", "scanning", "POI ve geometri adayları taranıyor",
        rows_written=0, geometries_written=0, geometry_errors=0,
    )
    processor = (
        osmium.FileProcessor(str(pbf_path))
        .with_locations("flex_mem")
        .with_areas(osmium.filter.KeyFilter(*POI_KEYS))
        .with_filter(osmium.filter.KeyFilter(*POI_KEYS))
    )

    count = 0
    geometry_count = 0
    geometry_error_count = 0
    geometry_error_samples: list[dict[str, str]] = []
    geometry_factory = osmium.geom.GeoJSONFactory()
    last_reported = time.monotonic()
    try:
        with ExitStack() as stack:
            output = stack.enter_context(
                temporary_csv.open("w", newline="", encoding="utf-8-sig")
            )
            geometry_output = stack.enter_context(
                gzip.open(temporary_geometry, "wt", encoding="utf-8", newline="\n")
            )
            writer = csv.DictWriter(output, fieldnames=POI_FIELDS)
            writer.writeheader()
            for obj in processor:
                tags = {tag.k: tag.v for tag in obj.tags}
                if obj.is_area():
                    if is_poi_candidate(tags):
                        osm_type = "way" if obj.from_way() else "relation"
                        osm_id = obj.orig_id()
                        try:
                            geometry = geometry_for_area(obj, geometry_factory)
                        except (RuntimeError, ValueError, osmium.InvalidLocationError) as error:
                            geometry_error_count += 1
                            if len(geometry_error_samples) < 10:
                                geometry_error_samples.append({
                                    "source_record_id": f"{osm_type}/{osm_id}",
                                    "error": str(error),
                                })
                            geometry = None
                        if geometry is not None:
                            write_geometry(geometry_output, osm_type, osm_id, geometry)
                            geometry_count += 1
                elif is_poi_candidate(tags):
                    osm_type = "node" if obj.is_node() else "way" if obj.is_way() else "relation"
                    osm_id = obj.id
                    latitude = obj.location.lat if obj.is_node() and obj.location.valid() else ""
                    longitude = obj.location.lon if obj.is_node() and obj.location.valid() else ""
                    writer.writerow({
                        "osm_type": osm_type,
                        "osm_id": osm_id,
                        "name": tags.get("name", ""),
                        "name:tr": tags.get("name:tr", ""),
                        "lat": latitude,
                        "lon": longitude,
                        "tags_json": json.dumps(tags, ensure_ascii=False, sort_keys=True),
                    })
                    count += 1

                    try:
                        geometry = geometry_for_object(obj, tags, geometry_factory)
                    except (RuntimeError, ValueError, osmium.InvalidLocationError) as error:
                        geometry_error_count += 1
                        if len(geometry_error_samples) < 10:
                            geometry_error_samples.append({
                                "source_record_id": f"{osm_type}/{osm_id}",
                                "error": str(error),
                            })
                        geometry = None
                    if geometry is not None:
                        write_geometry(geometry_output, osm_type, osm_id, geometry)
                        geometry_count += 1

                now = time.monotonic()
                if now - last_reported >= 2:
                    write_progress(
                        "running", "export", "scanning", "POI ve geometriler taranıyor",
                        rows_written=count, geometries_written=geometry_count,
                        geometry_errors=geometry_error_count,
                    )
                    last_reported = now
    except Exception:
        temporary_csv.unlink(missing_ok=True)
        temporary_geometry.unlink(missing_ok=True)
        raise

    temporary_geometry.replace(POI_GEOMETRY_PATH)
    temporary_csv.replace(POI_PATH)
    manifest = load_manifest()
    source = get_source("osm_geofabrik_turkey")
    record_source(manifest, source)
    manifest.update({
        "poi_csv": POI_PATH.relative_to(ROOT).as_posix(),
        "poi_rows": count,
        "poi_geometry": POI_GEOMETRY_PATH.relative_to(ROOT).as_posix(),
        "poi_geometry_rows": geometry_count,
        "poi_geometry_errors": geometry_error_count,
        "poi_geometry_error_samples": geometry_error_samples,
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "poi_keys": list(POI_KEYS),
        "natural_poi_policy": {
            "include_named_features": True,
            "include_unnamed_values": sorted(NATURAL_UNNAMED_VALUES),
        },
    })
    save_manifest(manifest)
    update_source_state("osm_geofabrik_turkey", {
        "status": "collected",
        "raw_file": manifest["raw_file"],
        "processed_file": manifest["poi_csv"],
        "geometry_file": manifest["poi_geometry"],
        "record_count": count,
        "geometry_count": geometry_count,
        "geometry_errors": geometry_error_count,
        "raw_bytes": manifest["raw_bytes"],
        "raw_sha256": manifest["sha256"],
        "snapshot_data_time_utc": manifest["file_modified_at_utc"],
        "retrieved_at_utc": manifest["downloaded_at_utc"],
        "source_version": source.get("source_version"),
        "exported_at_utc": manifest["exported_at_utc"],
        "last_attempt_status": "succeeded",
        "last_attempt_at_utc": manifest["exported_at_utc"],
        "last_error": None,
    })
    write_progress(
        "completed", "export", "completed", "POI ve geometriler dışa aktarıldı",
        rows_written=count, geometries_written=geometry_count,
        geometry_errors=geometry_error_count,
    )
    print(f"Exported {count:,} POI candidates to {POI_PATH}")
    print(f"Exported {geometry_count:,} geometries to {POI_GEOMETRY_PATH}")
    if geometry_error_count:
        print(f"Skipped {geometry_error_count:,} invalid geometries.")
        for sample in geometry_error_samples:
            print(f"  {sample['source_record_id']}: {sample['error']}")


def is_poi_candidate(tags: dict[str, str]) -> bool:
    if any(key in tags for key in BASE_POI_KEYS):
        return True

    natural_value = tags.get("natural", "")
    has_name = any(tags.get(key) for key in NATURAL_NAME_KEYS) or any(
        key.startswith("name:") and value for key, value in tags.items()
    )
    return bool(natural_value) and (has_name or natural_value in NATURAL_UNNAMED_VALUES)


def geometry_for_object(
    obj: osmium.osm.OSMObject,
    tags: dict[str, str],
    factory: osmium.geom.GeoJSONFactory,
) -> dict[str, object] | None:
    if obj.is_way() and (not obj.is_closed() or tags.get("area") == "no"):
        if not all(node.location.valid() for node in obj.nodes):
            return None
        return json.loads(factory.create_linestring(obj.nodes))
    return None


def geometry_for_area(
    area: osmium.osm.Area,
    factory: osmium.geom.GeoJSONFactory,
) -> dict[str, object] | None:
    for outer in area.outer_rings():
        if any(not node.location.valid() for node in outer):
            return None
        if any(
            not node.location.valid()
            for inner in area.inner_rings(outer)
            for node in inner
        ):
            return None
    return json.loads(factory.create_multipolygon(area))


def write_geometry(
    output: TextIO,
    osm_type: str,
    osm_id: int,
    geometry: dict[str, object],
) -> None:
    feature = {
        "type": "Feature",
        "id": f"{osm_type}/{osm_id}",
        "geometry": geometry,
        "properties": {
            "osm_type": osm_type,
            "osm_id": osm_id,
            "source_record_id": f"{osm_type}/{osm_id}",
        },
    }
    output.write(json.dumps(feature, ensure_ascii=False, separators=(",", ":")) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    download_parser = commands.add_parser("download", help="Download the Turkey PBF extract")
    download_parser.add_argument(
        "--force", action="store_true", help="Fetch a fresh copy even if a PBF exists"
    )
    commands.add_parser("export", help="Export POI candidates from the downloaded PBF")
    args = parser.parse_args()

    try:
        if args.command == "download":
            download(args.force)
        else:
            export_pois()
    except Exception as error:
        update_source_state("osm_geofabrik_turkey", {
            "last_attempt_status": "failed",
            "last_error": str(error),
            "last_attempt_at_utc": datetime.now(timezone.utc).isoformat(),
        })
        write_progress("failed", args.command, "failed", "İşlem başarısız oldu", error=str(error))
        raise


if __name__ == "__main__":
    main()
