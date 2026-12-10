"""Discover Wikidata P31 classes in Türkiye (P17=Q43 OR bounding box) in a single SPARQL query.

Usage:
    python -m poi_acquisition.sources.wikidata.discover_classes
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from poi_acquisition.sources.wikidata.bbox import WIKIDATA_TURKEY_BBOX, BoundingBox
from poi_acquisition.sources.wikidata.client import (
    TURKEY_QID,
    WikidataSparqlClient,
    extract_qid,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_CSV = ROOT / "data" / "sources" / "wikidata" / "generated" / "discovered_classes.csv"


def build_discovery_query(bbox: BoundingBox = WIKIDATA_TURKEY_BBOX) -> str:
    """Build a QLever-compatible SPARQL query for distinct P31 classes (P17=Q43 OR inside bbox)."""
    polygon_wkt = bbox.to_wkt_polygon()
    return f"""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX schema: <http://schema.org/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT ?cls ?labelEn ?labelTr ?descEn ?descTr WHERE {{
  {{
    SELECT DISTINCT ?cls WHERE {{
      {{
        ?item wdt:P17 wd:{TURKEY_QID} .
      }}
      UNION
      {{
        ?item wdt:P625 ?coord .
        FILTER(geof:sfIntersects(?coord, "{polygon_wkt}"^^geo:wktLiteral))
      }}
      ?item wdt:P31 ?cls .
    }}
  }}
  OPTIONAL {{ ?cls rdfs:label ?labelEn . FILTER(LANG(?labelEn) = "en") }}
  OPTIONAL {{ ?cls rdfs:label ?labelTr . FILTER(LANG(?labelTr) = "tr") }}
  OPTIONAL {{ ?cls schema:description ?descEn . FILTER(LANG(?descEn) = "en") }}
  OPTIONAL {{ ?cls schema:description ?descTr . FILTER(LANG(?descTr) = "tr") }}
}}
""".strip()


def discover_classes(
    *,
    output_csv: Path = DEFAULT_OUTPUT_CSV,
    bbox: BoundingBox = WIKIDATA_TURKEY_BBOX,
) -> Path:
    """Run a single SPARQL query to discover all P31 classes and write CSV + metadata."""
    sparql = build_discovery_query(bbox)
    with WikidataSparqlClient() as client:
        print("[discover] querying Wikidata P31 classes...", flush=True)
        bindings = client.query(sparql)

    by_qid: dict[str, dict[str, str]] = {}
    for row in bindings:
        qid = extract_qid(row.get("cls", {}).get("value", ""))
        if not qid:
            continue
        by_qid[qid] = {
            "qid": qid,
            "label_en": row.get("labelEn", {}).get("value", ""),
            "label_tr": row.get("labelTr", {}).get("value", ""),
            "description_en": row.get("descEn", {}).get("value", ""),
            "description_tr": row.get("descTr", {}).get("value", ""),
        }

    rows = [by_qid[qid] for qid in sorted(by_qid)]

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_csv = output_csv.with_suffix(".csv.tmp")
    fieldnames = ["qid", "label_en", "label_tr", "description_en", "description_tr"]
    with tmp_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    tmp_csv.replace(output_csv)

    meta_path = output_csv.with_suffix(".meta.json")
    meta_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "country_qid": TURKEY_QID,
        "bbox": bbox.as_dict(),
        "total_classes": len(rows),
        "sparql": sparql,
    }
    tmp_meta = meta_path.with_suffix(".json.tmp")
    tmp_meta.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_meta.replace(meta_path)

    print(f"[done] wrote {len(rows)} classes to {output_csv}", flush=True)
    return output_csv


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_CSV,
        help=f"Output CSV path (default: {DEFAULT_OUTPUT_CSV})",
    )
    args = parser.parse_args()
    discover_classes(output_csv=args.output)


if __name__ == "__main__":
    main()
