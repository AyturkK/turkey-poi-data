"""Fetch Wikidata items in Türkiye (P17=Q43 OR bounding box) with POI-relevant properties.

Usage:
    python -m poi_acquisition.sources.wikidata.fetch_items
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from poi_acquisition.sources.wikidata.bbox import WIKIDATA_TURKEY_BBOX, BoundingBox
from poi_acquisition.sources.wikidata.client import (
    TURKEY_QID,
    WikidataSparqlClient,
    extract_qid,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_JSONL = ROOT / "data" / "sources" / "wikidata" / "generated" / "turkey_items.jsonl"
SEPARATOR = "||"


def build_items_query(bbox: BoundingBox = WIKIDATA_TURKEY_BBOX) -> str:
    """Build a single QLever-compatible SPARQL query preserving all values per item."""
    polygon_wkt = bbox.to_wkt_polygon()
    return f"""
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX schema: <http://schema.org/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT
  ?item
  (SAMPLE(?labelTr) AS ?label_tr)
  (SAMPLE(?labelEn) AS ?label_en)
  (SAMPLE(?descTr) AS ?description_tr)
  (SAMPLE(?descEn) AS ?description_en)
  (GROUP_CONCAT(DISTINCT ?altTr; SEPARATOR="{SEPARATOR}") AS ?alt_labels_tr)
  (GROUP_CONCAT(DISTINCT ?altEn; SEPARATOR="{SEPARATOR}") AS ?alt_labels_en)
  (SAMPLE(?dateModified) AS ?date_modified)
  (SAMPLE(?sitelinks) AS ?sitelinks_count)
  (SAMPLE(?trWiki) AS ?wikipedia_tr)
  (SAMPLE(?enWiki) AS ?wikipedia_en)
  (GROUP_CONCAT(DISTINCT STR(?p31); SEPARATOR="{SEPARATOR}") AS ?p31_qids)
  (GROUP_CONCAT(DISTINCT STR(?p17); SEPARATOR="{SEPARATOR}") AS ?p17_qids)
  (GROUP_CONCAT(DISTINCT STR(?coord); SEPARATOR="{SEPARATOR}") AS ?coords)
  (GROUP_CONCAT(DISTINCT STR(?p131); SEPARATOR="{SEPARATOR}") AS ?p131_qids)
  (GROUP_CONCAT(DISTINCT STR(?p276); SEPARATOR="{SEPARATOR}") AS ?p276_qids)
  (GROUP_CONCAT(DISTINCT STR(?p706); SEPARATOR="{SEPARATOR}") AS ?p706_qids)
  (GROUP_CONCAT(DISTINCT STR(?p361); SEPARATOR="{SEPARATOR}") AS ?p361_qids)
  (GROUP_CONCAT(DISTINCT STR(?p1435); SEPARATOR="{SEPARATOR}") AS ?heritage_qids)
  (GROUP_CONCAT(DISTINCT ?whsId; SEPARATOR="{SEPARATOR}") AS ?world_heritage_ids)
  (GROUP_CONCAT(DISTINCT ?streetAddress; SEPARATOR="{SEPARATOR}") AS ?street_addresses)
  (GROUP_CONCAT(DISTINCT ?postalCode; SEPARATOR="{SEPARATOR}") AS ?postal_codes)
  (GROUP_CONCAT(DISTINCT STR(?elevation); SEPARATOR="{SEPARATOR}") AS ?elevations_m)
  (GROUP_CONCAT(DISTINCT STR(?website); SEPARATOR="{SEPARATOR}") AS ?websites)
  (GROUP_CONCAT(DISTINCT ?phone; SEPARATOR="{SEPARATOR}") AS ?phones)
  (GROUP_CONCAT(DISTINCT ?email; SEPARATOR="{SEPARATOR}") AS ?emails)
  (GROUP_CONCAT(DISTINCT ?instagramVal; SEPARATOR="{SEPARATOR}") AS ?instagrams)
  (GROUP_CONCAT(DISTINCT ?twitterVal; SEPARATOR="{SEPARATOR}") AS ?twitters)
  (GROUP_CONCAT(DISTINCT ?facebookVal; SEPARATOR="{SEPARATOR}") AS ?facebooks)
  (GROUP_CONCAT(DISTINCT ?osmNode; SEPARATOR="{SEPARATOR}") AS ?osm_node_ids)
  (GROUP_CONCAT(DISTINCT ?osmWay; SEPARATOR="{SEPARATOR}") AS ?osm_way_ids)
  (GROUP_CONCAT(DISTINCT ?osmRelation; SEPARATOR="{SEPARATOR}") AS ?osm_relation_ids)
  (GROUP_CONCAT(DISTINCT ?geonamesId; SEPARATOR="{SEPARATOR}") AS ?geonames_ids)
  (GROUP_CONCAT(DISTINCT ?googleMapsId; SEPARATOR="{SEPARATOR}") AS ?google_maps_ids)
  (GROUP_CONCAT(DISTINCT ?tripadvisorId; SEPARATOR="{SEPARATOR}") AS ?tripadvisor_ids)
  (GROUP_CONCAT(DISTINCT ?foursquareId; SEPARATOR="{SEPARATOR}") AS ?foursquare_ids)
  (GROUP_CONCAT(DISTINCT STR(?inceptionVal); SEPARATOR="{SEPARATOR}") AS ?inceptions)
  (GROUP_CONCAT(DISTINCT STR(?dissolvedVal); SEPARATOR="{SEPARATOR}") AS ?dissolved_dates)
  (GROUP_CONCAT(DISTINCT STR(?conservation); SEPARATOR="{SEPARATOR}") AS ?conservation_qids)
  (GROUP_CONCAT(DISTINCT STR(?archStyle); SEPARATOR="{SEPARATOR}") AS ?architectural_style_qids)
  (GROUP_CONCAT(DISTINCT STR(?architect); SEPARATOR="{SEPARATOR}") AS ?architect_qids)
  (GROUP_CONCAT(DISTINCT STR(?timePeriod); SEPARATOR="{SEPARATOR}") AS ?time_period_qids)
  (GROUP_CONCAT(DISTINCT STR(?culture); SEPARATOR="{SEPARATOR}") AS ?culture_qids)
  (GROUP_CONCAT(DISTINCT STR(?religion); SEPARATOR="{SEPARATOR}") AS ?religion_qids)
  (GROUP_CONCAT(DISTINCT STR(?operator); SEPARATOR="{SEPARATOR}") AS ?operator_qids)
  (GROUP_CONCAT(DISTINCT STR(?cuisine); SEPARATOR="{SEPARATOR}") AS ?cuisine_qids)
  (GROUP_CONCAT(DISTINCT STR(?visitors); SEPARATOR="{SEPARATOR}") AS ?visitors_per_year)
  (GROUP_CONCAT(DISTINCT STR(?wheelchair); SEPARATOR="{SEPARATOR}") AS ?wheelchair_qids)
  (GROUP_CONCAT(DISTINCT STR(?image); SEPARATOR="{SEPARATOR}") AS ?image_urls)
  (GROUP_CONCAT(DISTINCT ?commonsCat; SEPARATOR="{SEPARATOR}") AS ?commons_categories)
WHERE {{
  {{
    SELECT DISTINCT ?item WHERE {{
      {{
        ?item wdt:P17 wd:{TURKEY_QID} .
      }}
      UNION
      {{
        ?item wdt:P625 ?boxCoord .
        FILTER(geof:sfIntersects(?boxCoord, "{polygon_wkt}"^^geo:wktLiteral))
      }}
    }}
  }}
  OPTIONAL {{ ?item rdfs:label ?labelTr . FILTER(LANG(?labelTr) = "tr") }}
  OPTIONAL {{ ?item rdfs:label ?labelEn . FILTER(LANG(?labelEn) = "en") }}
  OPTIONAL {{ ?item schema:description ?descTr . FILTER(LANG(?descTr) = "tr") }}
  OPTIONAL {{ ?item schema:description ?descEn . FILTER(LANG(?descEn) = "en") }}
  OPTIONAL {{ ?item skos:altLabel ?altTr . FILTER(LANG(?altTr) = "tr") }}
  OPTIONAL {{ ?item skos:altLabel ?altEn . FILTER(LANG(?altEn) = "en") }}
  OPTIONAL {{ ?item schema:dateModified ?dateModified . }}
  OPTIONAL {{ ?item wikibase:sitelinks ?sitelinks . }}
  OPTIONAL {{
    ?trWiki schema:about ?item ;
            schema:isPartOf <https://tr.wikipedia.org/> .
  }}
  OPTIONAL {{
    ?enWiki schema:about ?item ;
            schema:isPartOf <https://en.wikipedia.org/> .
  }}
  OPTIONAL {{ ?item wdt:P31 ?p31 . }}
  OPTIONAL {{ ?item wdt:P17 ?p17 . }}
  OPTIONAL {{ ?item wdt:P625 ?coord . }}
  OPTIONAL {{ ?item wdt:P131 ?p131 . }}
  OPTIONAL {{ ?item wdt:P276 ?p276 . }}
  OPTIONAL {{ ?item wdt:P706 ?p706 . }}
  OPTIONAL {{ ?item wdt:P361 ?p361 . }}
  OPTIONAL {{ ?item wdt:P1435 ?p1435 . }}
  OPTIONAL {{ ?item wdt:P757 ?whsId . }}
  OPTIONAL {{ ?item wdt:P6375 ?streetAddress . }}
  OPTIONAL {{ ?item wdt:P281 ?postalCode . }}
  OPTIONAL {{ ?item wdt:P2044 ?elevation . }}
  OPTIONAL {{ ?item wdt:P856 ?website . }}
  OPTIONAL {{ ?item wdt:P1329 ?phone . }}
  OPTIONAL {{ ?item wdt:P968 ?email . }}
  OPTIONAL {{ ?item wdt:P2003 ?instagramVal . }}
  OPTIONAL {{ ?item wdt:P2002 ?twitterVal . }}
  OPTIONAL {{ ?item wdt:P2013 ?facebookVal . }}
  OPTIONAL {{ ?item wdt:P11693 ?osmNode . }}
  OPTIONAL {{ ?item wdt:P10689 ?osmWay . }}
  OPTIONAL {{ ?item wdt:P402 ?osmRelation . }}
  OPTIONAL {{ ?item wdt:P1566 ?geonamesId . }}
  OPTIONAL {{ ?item wdt:P3749 ?googleMapsId . }}
  OPTIONAL {{ ?item wdt:P3134 ?tripadvisorId . }}
  OPTIONAL {{ ?item wdt:P1968 ?foursquareId . }}
  OPTIONAL {{ ?item wdt:P571 ?inceptionVal . }}
  OPTIONAL {{ ?item wdt:P576 ?dissolvedVal . }}
  OPTIONAL {{ ?item wdt:P5816 ?conservation . }}
  OPTIONAL {{ ?item wdt:P149 ?archStyle . }}
  OPTIONAL {{ ?item wdt:P84 ?architect . }}
  OPTIONAL {{ ?item wdt:P2348 ?timePeriod . }}
  OPTIONAL {{ ?item wdt:P2596 ?culture . }}
  OPTIONAL {{ ?item wdt:P140 ?religion . }}
  OPTIONAL {{ ?item wdt:P137 ?operator . }}
  OPTIONAL {{ ?item wdt:P2012 ?cuisine . }}
  OPTIONAL {{ ?item wdt:P1174 ?visitors . }}
  OPTIONAL {{ ?item wdt:P2846 ?wheelchair . }}
  OPTIONAL {{ ?item wdt:P18 ?image . }}
  OPTIONAL {{ ?item wdt:P373 ?commonsCat . }}
}}
GROUP BY ?item
""".strip()


def _val(row: dict[str, dict[str, Any]], key: str) -> str | None:
    value = row.get(key, {}).get("value")
    return value if value else None


def _split_list(row: dict[str, dict[str, Any]], key: str) -> list[str]:
    raw = _val(row, key)
    if not raw:
        return []
    return [part for part in raw.split(SEPARATOR) if part]


def _split_qids(row: dict[str, dict[str, Any]], key: str) -> list[str]:
    qids = [extract_qid(uri) for uri in _split_list(row, key)]
    return [qid for qid in qids if qid]


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _split_ints(row: dict[str, dict[str, Any]], key: str) -> list[int]:
    values = [_int_or_none(part) for part in _split_list(row, key)]
    return [value for value in values if value is not None]


def _split_floats(row: dict[str, dict[str, Any]], key: str) -> list[float]:
    result: list[float] = []
    for part in _split_list(row, key):
        try:
            result.append(float(part))
        except ValueError:
            continue
    return result


def parse_item_row(row: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Convert one SPARQL binding row into a structured JSON-serializable dict."""
    qid = extract_qid(_val(row, "item") or "")
    if not qid:
        return None

    return {
        "qid": qid,
        "label_tr": _val(row, "label_tr"),
        "label_en": _val(row, "label_en"),
        "description_tr": _val(row, "description_tr"),
        "description_en": _val(row, "description_en"),
        "alt_labels_tr": _split_list(row, "alt_labels_tr"),
        "alt_labels_en": _split_list(row, "alt_labels_en"),
        "date_modified": _val(row, "date_modified"),
        "sitelinks_count": _int_or_none(_val(row, "sitelinks_count")),
        "wikipedia_tr": _val(row, "wikipedia_tr"),
        "wikipedia_en": _val(row, "wikipedia_en"),
        "p31_qids": _split_qids(row, "p31_qids"),
        "p17_qids": _split_qids(row, "p17_qids"),
        "coords_wkt": _split_list(row, "coords"),
        "p131_qids": _split_qids(row, "p131_qids"),
        "p276_qids": _split_qids(row, "p276_qids"),
        "p706_qids": _split_qids(row, "p706_qids"),
        "p361_qids": _split_qids(row, "p361_qids"),
        "heritage_qids": _split_qids(row, "heritage_qids"),
        "world_heritage_ids": _split_list(row, "world_heritage_ids"),
        "street_addresses": _split_list(row, "street_addresses"),
        "postal_codes": _split_list(row, "postal_codes"),
        "elevations_m": _split_floats(row, "elevations_m"),
        "websites": _split_list(row, "websites"),
        "phones": _split_list(row, "phones"),
        "emails": _split_list(row, "emails"),
        "instagrams": _split_list(row, "instagrams"),
        "twitters": _split_list(row, "twitters"),
        "facebooks": _split_list(row, "facebooks"),
        "osm_node_ids": _split_list(row, "osm_node_ids"),
        "osm_way_ids": _split_list(row, "osm_way_ids"),
        "osm_relation_ids": _split_list(row, "osm_relation_ids"),
        "geonames_ids": _split_list(row, "geonames_ids"),
        "google_maps_ids": _split_list(row, "google_maps_ids"),
        "tripadvisor_ids": _split_list(row, "tripadvisor_ids"),
        "foursquare_ids": _split_list(row, "foursquare_ids"),
        "inceptions": _split_list(row, "inceptions"),
        "dissolved_dates": _split_list(row, "dissolved_dates"),
        "conservation_qids": _split_qids(row, "conservation_qids"),
        "architectural_style_qids": _split_qids(row, "architectural_style_qids"),
        "architect_qids": _split_qids(row, "architect_qids"),
        "time_period_qids": _split_qids(row, "time_period_qids"),
        "culture_qids": _split_qids(row, "culture_qids"),
        "religion_qids": _split_qids(row, "religion_qids"),
        "operator_qids": _split_qids(row, "operator_qids"),
        "cuisine_qids": _split_qids(row, "cuisine_qids"),
        "visitors_per_year": _split_ints(row, "visitors_per_year"),
        "wheelchair_qids": _split_qids(row, "wheelchair_qids"),
        "image_urls": _split_list(row, "image_urls"),
        "commons_categories": _split_list(row, "commons_categories"),
    }


def fetch_items(
    *,
    output_jsonl: Path = DEFAULT_OUTPUT_JSONL,
    bbox: BoundingBox = WIKIDATA_TURKEY_BBOX,
    timeout_seconds: int = 300,
) -> Path:
    """Run the single QLever query and save parsed items as JSONL + metadata JSON."""
    sparql = build_items_query(bbox)
    with WikidataSparqlClient(timeout_seconds=timeout_seconds) as client:
        print("[fetch_items] querying Wikidata items...", flush=True)
        bindings = client.query(sparql)

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    tmp_jsonl = output_jsonl.with_suffix(".jsonl.tmp")
    written = 0
    with tmp_jsonl.open("w", encoding="utf-8") as handle:
        for row in bindings:
            record = parse_item_row(row)
            if record is None:
                continue
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1
    tmp_jsonl.replace(output_jsonl)

    meta_path = output_jsonl.with_suffix(".meta.json")
    meta_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "country_qid": TURKEY_QID,
        "bbox": bbox.as_dict(),
        "total_items": written,
        "sparql": sparql,
    }
    tmp_meta = meta_path.with_suffix(".json.tmp")
    tmp_meta.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_meta.replace(meta_path)

    print(f"[done] wrote {written} items to {output_jsonl}", flush=True)
    return output_jsonl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_JSONL,
        help=f"Output JSONL path (default: {DEFAULT_OUTPUT_JSONL})",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="HTTP timeout in seconds (default: 300)",
    )
    args = parser.parse_args()
    fetch_items(output_jsonl=args.output, timeout_seconds=args.timeout)


if __name__ == "__main__":
    main()
