"""Normalize Tuzla municipal social facilities into source observations."""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poi_dashboard.schema import OBSERVATION_FIELDS
from poi_sources import get_source, update_source_state

SOURCE_ID = "tuzla_social_facilities"
OUTPUT_FILE = ROOT / "data" / "processed" / "sources" / "tuzla_social_facilities.csv"


def parse_coordinate(
    value: str | None, minimum: float, maximum: float
) -> tuple[str, bool]:
    try:
        coordinate = float(value)
    except (TypeError, ValueError):
        return "", False
    if not minimum <= coordinate <= maximum:
        return "", False
    return str(coordinate), True


def main() -> None:
    source = get_source(SOURCE_ID)
    source_file = ROOT / source["raw_file"]
    if not source_file.is_file():
        raise FileNotFoundError(f"Source CSV not found: {source_file}")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT_FILE.with_suffix(".csv.tmp")
    count = 0

    try:
        with source_file.open("r", encoding="utf-8-sig", newline="") as raw_source:
            reader = csv.DictReader(raw_source)
            with temporary.open("w", encoding="utf-8-sig", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=OBSERVATION_FIELDS)
                writer.writeheader()

                for row_number, row in enumerate(reader, start=1):
                    name = (row.get("SOSYAL TESISLER") or "").strip()
                    latitude, valid_latitude = parse_coordinate(row.get("ENLEM"), -90, 90)
                    longitude, valid_longitude = parse_coordinate(row.get("BOYLAM"), -180, 180)
                    flags = []
                    if not name:
                        flags.append("missing_name")
                    if not valid_latitude:
                        flags.append("invalid_latitude")
                    if not valid_longitude:
                        flags.append("invalid_longitude")

                    writer.writerow({
                        "source_id": SOURCE_ID,
                        "source_record_id": f"row-{row_number:04d}",
                        "name_raw": name,
                        "category_raw": (row.get("HIZMET KONUSU") or "").strip(),
                        "description_raw": (row.get("ANA ICERIK") or "").strip(),
                        "address_raw": (row.get("ACIK ADRES ") or "").strip(),
                        "latitude": latitude,
                        "longitude": longitude,
                        "opening_time_raw": (row.get("ACILIS SAATI") or "").strip(),
                        "closing_time_raw": (row.get("KAPANIS SAATI") or "").strip(),
                        "phone_raw": (row.get("TELEFON NUMARALARI") or "").strip(),
                        "quality_flags": ";".join(flags),
                        "raw_record_json": json.dumps(row, ensure_ascii=False, sort_keys=True),
                    })
                    count += 1
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    temporary.replace(OUTPUT_FILE)
    update_source_state(SOURCE_ID, {
        "processed_file": OUTPUT_FILE.relative_to(ROOT).as_posix(),
        "record_count": count,
        "status": "collected",
        "last_attempt_status": "succeeded",
        "last_attempt_at_utc": datetime.now(timezone.utc).isoformat(),
        "last_error": None,
    })
    print(f"Normalized {count:,} source observations to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
