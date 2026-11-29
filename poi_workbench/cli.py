"""Command-line interface for the POI Development Workbench."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from poi_quality import TURKEY_GEOGRAPHIC_BOUNDS, QualityContext
from poi_workbench.inspectors.quality import (
    format_quality_assessments,
    serialize_quality_assessments,
)
from poi_workbench.inspectors.record import (
    format_normalization_traces,
    serialize_normalization_traces,
)
from poi_workbench.runners.normalization import parse_layers, run_normalization
from poi_workbench.runners.quality import run_quality


def _write_json_output(output_path: Path, payload: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _parse_reference_time(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"Invalid --reference-time ISO timestamp: {raw!r}."
        ) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="poi_workbench",
        description="Independent development and inspection workbench for POI pipeline modules.",
    )
    subparsers = parser.add_subparsers(dest="module", required=True)

    # --- normalization ---
    norm_parser = subparsers.add_parser(
        "normalization",
        help="Inspect poi_normalization layer by layer.",
    )
    norm_sub = norm_parser.add_subparsers(dest="action", required=True)
    norm_run = norm_sub.add_parser(
        "run",
        help="Run selected normalization layers on a raw input file.",
    )
    norm_run.add_argument(
        "--source",
        required=True,
        choices=["overture", "osm"],
        help="Raw source adapter to run.",
    )
    norm_run.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to raw input file (.json/.parquet for Overture, .osm/.pbf for OSM).",
    )
    norm_run.add_argument(
        "--layers",
        default="all",
        help="Comma-separated layers to execute (e.g. '1,2', '1,2,3', or 'all').",
    )
    norm_run.add_argument(
        "--source-id",
        default=None,
        help="Optional override for CaptureResult.source_id.",
    )
    norm_run.add_argument(
        "--record-id",
        default=None,
        help="Optional filter for a specific source_record_id (e.g. 'node/101').",
    )
    norm_run.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of records to inspect.",
    )
    norm_run.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to save full JSON inspection output.",
    )

    # --- quality ---
    qual_parser = subparsers.add_parser(
        "quality",
        help="Inspect poi_quality assessments on NormalizedRecord JSON input.",
    )
    qual_sub = qual_parser.add_subparsers(dest="action", required=True)
    qual_run = qual_sub.add_parser(
        "run",
        help="Run QualityAssessmentService on a NormalizedRecord JSON file.",
    )
    qual_run.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to JSON containing a NormalizedRecord, a list of records, or a normalization output file.",
    )
    qual_run.add_argument(
        "--poi-type",
        default=None,
        help="Optional POI type passed into QualityContext.",
    )
    qual_run.add_argument(
        "--reference-time",
        default=None,
        help="Optional ISO-8601 reference timestamp for timeliness evaluation.",
    )
    qual_run.add_argument(
        "--max-source-age-days",
        type=int,
        default=None,
        help="Optional max_source_age_days threshold in QualityContext.",
    )
    qual_run.add_argument(
        "--warn-source-age-days",
        type=int,
        default=None,
        help="Optional warn_source_age_days threshold in QualityContext.",
    )
    qual_run.add_argument(
        "--max-retrieval-age-days",
        type=int,
        default=None,
        help="Optional max_retrieval_age_days threshold in QualityContext.",
    )
    qual_run.add_argument(
        "--turkey-bounds",
        action="store_true",
        help="Check geometry coordinates against TURKEY_GEOGRAPHIC_BOUNDS.",
    )
    qual_run.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to save full JSON assessment output.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.module == "normalization" and args.action == "run":
            layers = parse_layers(args.layers)
            traces = run_normalization(
                source=args.source,
                input_path=args.input,
                layers=layers,
                source_id=args.source_id,
                record_id=args.record_id,
                limit=args.limit,
            )
            print(
                format_normalization_traces(
                    traces, source=args.source, input_path=args.input
                )
            )
            if args.output is not None:
                payload = serialize_normalization_traces(
                    traces, source=args.source, input_path=args.input
                )
                _write_json_output(args.output, payload)
                print(f"\nSaved JSON output to: {args.output}")
            return 0

        if args.module == "quality" and args.action == "run":
            context = QualityContext(
                poi_type=args.poi_type,
                reference_time=_parse_reference_time(args.reference_time),
                max_source_age_days=args.max_source_age_days,
                warn_source_age_days=args.warn_source_age_days,
                max_retrieval_age_days=args.max_retrieval_age_days,
                expected_bounds=TURKEY_GEOGRAPHIC_BOUNDS if args.turkey_bounds else None,
            )
            assessments = run_quality(input_path=args.input, context=context)
            print(format_quality_assessments(assessments, input_path=args.input))
            if args.output is not None:
                payload = serialize_quality_assessments(
                    assessments, input_path=args.input
                )
                _write_json_output(args.output, payload)
                print(f"\nSaved JSON output to: {args.output}")
            return 0
    except (FileNotFoundError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1
