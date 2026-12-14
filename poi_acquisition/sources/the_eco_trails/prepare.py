from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    CONCEPT_PAGES_JSON_PATH,
    CYCLING_GPX_PATH,
    CYCLING_GPX_URL,
    DOWNLOAD_METADATA_PATH,
    HIKING_GPX_PATH,
    HIKING_GPX_URL,
    ROUTES_JSON_PATH,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
ROUTES_OUTPUT_PATH = PROCESSED_DATA_DIR / "routes.jsonl"
WAYPOINTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "waypoints.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "routes.meta.json"

# Matches leading route codes such as C1, C10a, M4, N2b, D1, K3, O4.
_ROUTE_CODE_RE = re.compile(
    r"^(?:\*[^*]+\*\s*)*([A-Za-z]\d+[a-z]?)(?=[\s:\-–—]|$)"
)
_DISTANCE_KM_RE = re.compile(r"\(?\b(\d+(?:[.,]\d+)?)\s*km\b\)?", re.IGNORECASE)


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _extract_route_code(name: str) -> str | None:
    match = _ROUTE_CODE_RE.match(name.strip())
    if not match:
        return None
    raw = match.group(1)
    # Normalize leading letter uppercase and optional suffix lowercase (e.g. C10a).
    return raw[0].upper() + raw[1:].lower()


def _extract_distance_km(name: str) -> float | None:
    match = _DISTANCE_KM_RE.search(name)
    if not match:
        return None
    return float(match.group(1).replace(",", "."))


def _extract_wp_class_value(class_list: list[str], prefix: str) -> str | None:
    for cls in class_list:
        if cls.startswith(prefix):
            return cls[len(prefix) :]
    return None


def _normalize_wp_gmt(raw_gmt: str | None) -> str | None:
    if not raw_gmt:
        return None
    cleaned = raw_gmt.strip()
    if cleaned.endswith("Z"):
        return cleaned
    return f"{cleaned}Z"


def _parse_gpx(
    gpx_path: Path,
    *,
    activity_type: str,
    source_url: str,
) -> tuple[str | None, list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a GPX file into (metadata_time, tracks, waypoints)."""
    root = ET.parse(gpx_path).getroot()
    ns_uri = root.tag.split("}")[0].strip("{") if "}" in root.tag else ""
    ns = {"gpx": ns_uri} if ns_uri else {}
    pref = "gpx:" if ns else ""

    metadata_time = root.findtext(f"{pref}metadata/{pref}time", default=None, namespaces=ns)
    if metadata_time:
        metadata_time = metadata_time.strip()

    tracks: list[dict[str, Any]] = []
    for trk in root.findall(f"{pref}trk", ns):
        raw_name = _clean_text(trk.findtext(f"{pref}name", default="", namespaces=ns))
        if not raw_name:
            continue

        pts: list[tuple[float, float]] = []
        for pt in trk.findall(f".//{pref}trkpt", ns):
            lat_str = pt.attrib.get("lat")
            lon_str = pt.attrib.get("lon")
            if lat_str is not None and lon_str is not None:
                pts.append((float(lat_str), float(lon_str)))

        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        lowered = raw_name.lower()

        tracks.append(
            {
                "name": raw_name,
                "route_code": _extract_route_code(raw_name),
                "activity_type": activity_type,
                "distance_km": _extract_distance_km(raw_name),
                "is_closed": "kapali" in lowered or "kapalı" in lowered or "closed" in lowered,
                "is_unwaymarked": "işaretsiz" in lowered or "isaretsiz" in lowered or "unwaymarked" in lowered,
                "track_point_count": len(pts),
                "start_lat": pts[0][0] if pts else None,
                "start_lon": pts[0][1] if pts else None,
                "end_lat": pts[-1][0] if pts else None,
                "end_lon": pts[-1][1] if pts else None,
                "bbox": (
                    [min(lons), min(lats), max(lons), max(lats)]
                    if pts
                    else None
                ),
                "gpx_updated_at": metadata_time,
                "gpx_source_url": source_url,
            }
        )

    waypoints: list[dict[str, Any]] = []
    for wpt in root.findall(f"{pref}wpt", ns):
        lat_str = wpt.attrib.get("lat")
        lon_str = wpt.attrib.get("lon")
        if lat_str is None or lon_str is None:
            continue

        raw_name = _clean_text(wpt.findtext(f"{pref}name", default="", namespaces=ns))
        ele_text = wpt.findtext(f"{pref}ele", default=None, namespaces=ns)
        desc_text = _clean_text(wpt.findtext(f"{pref}desc", default="", namespaces=ns))
        sym_text = _clean_text(wpt.findtext(f"{pref}sym", default="", namespaces=ns))

        waypoints.append(
            {
                "name": raw_name,
                "route_code": _extract_route_code(raw_name),
                "activity_type": activity_type,
                "latitude": float(lat_str),
                "longitude": float(lon_str),
                "elevation_m": float(ele_text) if ele_text else None,
                "symbol": sym_text or None,
                "description": desc_text or None,
                "updated_at": metadata_time,
                "source_url": source_url,
            }
        )

    return metadata_time, tracks, waypoints


def _parse_wp_routes(routes_json_path: Path) -> list[dict[str, Any]]:
    raw_items = json.loads(routes_json_path.read_text(encoding="utf-8"))
    parsed: list[dict[str, Any]] = []

    for item in raw_items:
        title = _clean_text(item.get("title", {}).get("rendered", ""))
        class_list = item.get("class_list") or []
        route_type_slug = _extract_wp_class_value(class_list, "cmmrm_route_type-")
        activity_type = (
            "cycling"
            if route_type_slug and "bisiklet" in route_type_slug
            else "hiking"
            if route_type_slug and "yuruyus" in route_type_slug
            else None
        )

        excerpt_html = item.get("excerpt", {}).get("rendered", "")
        excerpt_text = _clean_text(
            BeautifulSoup(excerpt_html, "html.parser").get_text(" ", strip=True)
        )

        parsed.append(
            {
                "wp_id": item.get("id"),
                "slug": item.get("slug"),
                "name": title,
                "route_code": _extract_route_code(title),
                "activity_type": activity_type,
                "route_category": _extract_wp_class_value(class_list, "cmmrm_category-"),
                "difficulty": _extract_wp_class_value(class_list, "cmmrm_route_difficulty-"),
                "open_status": _extract_wp_class_value(
                    class_list, "cmmrm_route_open_closed-"
                ),
                "distance_km": _extract_distance_km(title),
                "excerpt": excerpt_text or None,
                "updated_at": _normalize_wp_gmt(item.get("modified_gmt")),
                "source_url": item.get("link"),
            }
        )

    return parsed


def _merge_routes(
    wp_routes: list[dict[str, Any]],
    gpx_tracks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine WordPress cmmrm_route records with GPX track geometry summaries."""
    wp_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for wp in wp_routes:
        if wp["route_code"] and wp["activity_type"]:
            wp_by_key[(wp["activity_type"], wp["route_code"])] = wp

    merged: list[dict[str, Any]] = []
    matched_wp_ids: set[int] = set()

    for trk in gpx_tracks:
        key = (
            (trk["activity_type"], trk["route_code"])
            if trk["route_code"]
            else None
        )
        wp = wp_by_key.get(key) if key else None
        if wp is not None and wp.get("wp_id") is not None:
            matched_wp_ids.add(wp["wp_id"])

        updated_at = trk["gpx_updated_at"]
        if wp and wp["updated_at"]:
            updated_at = (
                max(updated_at, wp["updated_at"]) if updated_at else wp["updated_at"]
            )

        merged.append(
            {
                "name": trk["name"],
                "route_code": trk["route_code"],
                "activity_type": trk["activity_type"],
                "route_category": wp["route_category"] if wp else None,
                "difficulty": wp["difficulty"] if wp else None,
                "open_status": wp["open_status"] if wp else None,
                "is_closed": trk["is_closed"],
                "is_unwaymarked": trk["is_unwaymarked"],
                "distance_km": trk["distance_km"]
                if trk["distance_km"] is not None
                else (wp["distance_km"] if wp else None),
                "track_point_count": trk["track_point_count"],
                "start_lat": trk["start_lat"],
                "start_lon": trk["start_lon"],
                "end_lat": trk["end_lat"],
                "end_lon": trk["end_lon"],
                "bbox": trk["bbox"],
                "wp_id": wp["wp_id"] if wp else None,
                "wp_title": wp["name"] if wp else None,
                "excerpt": wp["excerpt"] if wp else None,
                "updated_at": updated_at,
                "source_url": wp["source_url"] if wp else trk["gpx_source_url"],
                "gpx_source_url": trk["gpx_source_url"],
            }
        )

    # Preserve any WordPress route that had no matching GPX track.
    for wp in wp_routes:
        if wp.get("wp_id") in matched_wp_ids:
            continue
        merged.append(
            {
                "name": wp["name"],
                "route_code": wp["route_code"],
                "activity_type": wp["activity_type"],
                "route_category": wp["route_category"],
                "difficulty": wp["difficulty"],
                "open_status": wp["open_status"],
                "is_closed": False,
                "is_unwaymarked": False,
                "distance_km": wp["distance_km"],
                "track_point_count": 0,
                "start_lat": None,
                "start_lon": None,
                "end_lat": None,
                "end_lon": None,
                "bbox": None,
                "wp_id": wp["wp_id"],
                "wp_title": wp["name"],
                "excerpt": wp["excerpt"],
                "updated_at": wp["updated_at"],
                "source_url": wp["source_url"],
                "gpx_source_url": None,
            }
        )

    return merged


def _parse_concept_pages(concept_pages_path: Path) -> list[dict[str, Any]]:
    raw_pages = json.loads(concept_pages_path.read_text(encoding="utf-8"))
    concepts: list[dict[str, Any]] = []

    for page in raw_pages:
        title = _clean_text(page.get("title", {}).get("rendered", ""))
        content_html = page.get("content", {}).get("rendered", "")
        soup = BeautifulSoup(content_html, "html.parser")
        paragraphs = [
            _clean_text(el.get_text(" ", strip=True))
            for el in soup.find_all(["h2", "h3", "h4", "p", "li"])
            if el.get_text(strip=True)
        ]
        # Remove consecutive duplicates caused by nested tags.
        deduped: list[str] = []
        for text in paragraphs:
            if not deduped or text != deduped[-1]:
                deduped.append(text)

        concepts.append(
            {
                "record_type": "regional_value",
                "wp_id": page.get("id"),
                "slug": page.get("slug"),
                "name": title,
                "description": "\n\n".join(deduped),
                "updated_at": _normalize_wp_gmt(page.get("modified_gmt")),
                "source_url": page.get("link"),
            }
        )

    return concepts


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(temp_path, "w", encoding="utf-8") as out:
            out.writelines(
                json.dumps(record, ensure_ascii=False) + "\n"
                for record in records
            )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def prepare() -> tuple[int, int, int]:
    """Prepare EcoTrails routes, waypoints, and regional concepts offline."""
    required = [
        ROUTES_JSON_PATH,
        CONCEPT_PAGES_JSON_PATH,
        HIKING_GPX_PATH,
        CYCLING_GPX_PATH,
        DOWNLOAD_METADATA_PATH,
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "Missing downloaded EcoTrails file(s). Please run fetch.py first: "
            + ", ".join(missing)
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)

    hiking_time, hiking_tracks, hiking_wpts = _parse_gpx(
        HIKING_GPX_PATH,
        activity_type="hiking",
        source_url=HIKING_GPX_URL,
    )
    cycling_time, cycling_tracks, cycling_wpts = _parse_gpx(
        CYCLING_GPX_PATH,
        activity_type="cycling",
        source_url=CYCLING_GPX_URL,
    )
    wp_routes = _parse_wp_routes(ROUTES_JSON_PATH)

    routes = _merge_routes(wp_routes, hiking_tracks + cycling_tracks)
    waypoints = hiking_wpts + cycling_wpts
    concepts = _parse_concept_pages(CONCEPT_PAGES_JSON_PATH)

    _write_jsonl(ROUTES_OUTPUT_PATH, routes)
    _write_jsonl(WAYPOINTS_OUTPUT_PATH, waypoints)
    _write_jsonl(CONCEPTS_OUTPUT_PATH, concepts)

    all_timestamps = [
        ts
        for ts in [
            hiking_time,
            cycling_time,
            *(r["updated_at"] for r in routes),
        ]
        if ts
    ]
    dataset_updated_at = max(all_timestamps) if all_timestamps else None

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": dataset_updated_at,
            "dataset_updated_at_source": (
                "max_gpx_and_wp_modified" if dataset_updated_at else None
            ),
            "record_updated_at_field": "updated_at",
            "record_updated_at_field_source": "wp_modified_gmt_or_gpx_metadata_time",
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(routes), len(waypoints), len(concepts)


if __name__ == "__main__":
    print(f"Preparing The Eco Trails dataset to '{PROCESSED_DATA_DIR}'...")
    routes_count, waypoints_count, concepts_count = prepare()
    print(f"Saved {routes_count} routes to '{ROUTES_OUTPUT_PATH}'.")
    print(f"Saved {waypoints_count} waypoints to '{WAYPOINTS_OUTPUT_PATH}'.")
    print(f"Saved {concepts_count} concept records to '{CONCEPTS_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
