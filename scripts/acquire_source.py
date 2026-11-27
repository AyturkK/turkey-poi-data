"""Acquire one configured source without transforming its raw data."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poi_acquisition import acquire_source
from poi_dashboard.paths import PROGRESS_PATH
from poi_sources import list_sources


def write_progress(state: str, source_id: str, stage: str, message: str, **details) -> None:
    PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    progress = {
        "state": state,
        "operation": "acquisition",
        "source_id": source_id,
        "stage": stage,
        "message": message,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        **details,
    }
    if state == "running" and stage == "starting":
        progress["started_at_utc"] = progress["updated_at_utc"]
    temporary_path = PROGRESS_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_path.replace(PROGRESS_PATH)


def report_progress(source_id: str, event: dict) -> None:
    stage = event.get("stage", "acquiring")
    details = {
        key: value for key, value in event.items()
        if key not in {"stage", "message", "source_id"}
    }
    write_progress("running", source_id, stage, event.get("message", "Source acquisition is running."), **details)


def main() -> None:
    source_ids = [source["source_id"] for source in list_sources()]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_id", choices=source_ids)
    parser.add_argument("--version", help="Request a specific upstream version or release")
    parser.add_argument("--force", action="store_true", help="Fetch even if a capture already exists")
    args = parser.parse_args()
    write_progress("running", args.source_id, "starting", "Source acquisition started.")
    try:
        capture = acquire_source(
            args.source_id,
            version=args.version,
            force=args.force,
            progress_callback=lambda event: report_progress(args.source_id, event),
        )
    except Exception as error:
        write_progress("failed", args.source_id, "failed", "Source acquisition failed.", error=str(error))
        raise
    write_progress("completed", args.source_id, "completed", "Source acquisition completed.")
    print(
        json.dumps(
            capture.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
