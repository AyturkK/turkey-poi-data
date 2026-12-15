import csv
import json
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import ABOUT_HTML_PATH, ABOUT_URL, ALL_ROUTES_HTML_PATH, ALL_ROUTES_URL
from .fetch_details import route_detail_path
from .prepare_index import ROUTES_INDEX_PATH, parse_menu_classifications

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

ROUTES_OUTPUT_PATH = PROCESSED_DATA_DIR / "routes.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _strip_noise(container: Tag) -> None:
    """Remove comments, forms, scripts, styles, and promo widgets from content."""
    for tag in container.find_all(["script", "style", "noscript", "form", "svg"]):
        tag.decompose()
    for noise_id in ("comments", "respond"):
        el = container.find(id=noise_id)
        if el is not None:
            el.decompose()


def _select_content_container(soup: BeautifulSoup) -> Tag | None:
    """Select the primary editorial container for WordPress or external route pages."""
    page_content = soup.find("div", class_="page-content")
    if page_content is not None:
        return page_content

    main = soup.find("main")
    if main is not None:
        return main

    article = soup.find("article")
    if article is not None:
        return article

    return soup.body


_BLOCK_TAGS = {"div", "p", "ul", "ol", "li", "h1", "h2", "h3", "h4", "section", "article"}


def _extract_sections(container: Tag) -> list[dict]:
    """Extract clean heading-grouped text blocks from an editorial container."""
    sections: list[dict] = []
    current_heading: str | None = None
    current_parts: list[str] = []

    def _flush() -> None:
        if current_parts:
            sections.append(
                {
                    "heading": current_heading,
                    "text": "\n\n".join(current_parts),
                }
            )

    for el in container.find_all(["h1", "h2", "h3", "h4", "p", "li", "div"]):
        if el.name == "p" and el.find_parent("li") is not None:
            continue
        if el.name == "div" and el.find(_BLOCK_TAGS) is not None:
            continue

        text = _clean_text(el.get_text(" ", strip=True))
        if not text:
            continue

        if el.name in ("h1", "h2", "h3", "h4"):
            _flush()
            current_heading = text
            current_parts = []
        else:
            if not current_parts or current_parts[-1] != text:
                current_parts.append(text)

    _flush()
    return sections


def _extract_images(container: Tag, base_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for img in container.find_all("img", src=True):
        src = img["src"].strip()
        if not src or src.startswith("data:"):
            continue
        full_url = urljoin(base_url, src)
        if full_url not in seen:
            seen.add(full_url)
            urls.append(full_url)
    return urls


def _extract_route_subpages(soup: BeautifulSoup, route_url: str) -> list[dict]:
    """Extract route-specific sidebar subpages (transport, accommodation, maps, etc.)."""
    sidebar = soup.find("aside")
    if sidebar is None:
        return []

    route_host = urlparse(route_url).netloc.lower()
    route_path = urlparse(route_url).path.rstrip("/")
    subpages: list[dict] = []
    seen_urls: set[str] = set()

    for a in sidebar.find_all("a", href=True):
        url = urljoin(route_url, a["href"].strip())
        parsed = urlparse(url)
        if parsed.netloc.lower() != route_host:
            continue
        if not parsed.path.rstrip("/").startswith(route_path + "/"):
            continue

        title = _clean_text(a.get_text(" ", strip=True))
        if not title or url in seen_urls:
            continue

        seen_urls.add(url)
        subpages.append({"title": title, "url": url})

    return subpages


def parse_route_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "lxml")
    detail_url = (index_row.get("detail_url") or "").strip()

    h1 = soup.find("h1")
    page_title = _clean_text(h1.get_text(" ", strip=True)) if h1 else None

    subpages = _extract_route_subpages(soup, detail_url)

    container = _select_content_container(soup)
    if container is None:
        raise ValueError(
            f"Could not find editorial content container for slug '{index_row.get('slug')}'."
        )

    _strip_noise(container)
    sections = _extract_sections(container)
    image_urls = _extract_images(container, detail_url)

    description = "\n\n".join(
        f"{s['heading']}\n{s['text']}" if s["heading"] else s["text"] for s in sections
    ).strip() or None

    themes = json.loads(index_row.get("themes") or "[]")
    activities = json.loads(index_row.get("activities") or "[]")
    recommended_seasons = json.loads(index_row.get("recommended_seasons") or "[]")

    return {
        "slug": (index_row.get("slug") or "").strip(),
        "route_name": (index_row.get("route_name") or "").strip(),
        "page_title": page_title,
        "detail_url": detail_url,
        "is_external": (index_row.get("is_external") or "").strip().lower() == "true",
        "source_classifications": {
            "themes": themes,
            "activities": activities,
            "recommended_seasons": recommended_seasons,
        },
        "sections": sections,
        "description": description,
        "image_urls": image_urls,
        "subpages": subpages,
    }


def _parse_concept_page(html: str, concept_id: str, concept_name: str, source_url: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    container = _select_content_container(soup)
    if container is None:
        raise ValueError(f"Could not find content container for concept '{concept_id}'.")

    _strip_noise(container)
    sections = _extract_sections(container)
    text = "\n\n".join(
        f"{s['heading']}\n{s['text']}" if s["heading"] else s["text"] for s in sections
    ).strip()

    return {
        "record_type": "concept",
        "concept_id": concept_id,
        "concept_name": concept_name,
        "source_url": source_url,
        "sections": sections,
        "text": text,
    }


def prepare_concepts_and_groups() -> int:
    if not ALL_ROUTES_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{ALL_ROUTES_HTML_PATH} does not exist. Please run fetch.py first."
        )
    if not ABOUT_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{ABOUT_HTML_PATH} does not exist. Please run fetch.py first."
        )

    all_routes_html = ALL_ROUTES_HTML_PATH.read_text(encoding="utf-8")
    about_html = ABOUT_HTML_PATH.read_text(encoding="utf-8")

    records: list[dict] = [
        _parse_concept_page(
            all_routes_html,
            concept_id="cultural_walking_routes_overview",
            concept_name="Türkiye’deki Kültürel Yürüyüş Rotaları",
            source_url=ALL_ROUTES_URL,
        ),
        _parse_concept_page(
            about_html,
            concept_id="cultural_route_definition",
            concept_name="Kültür Rotası Tanımı ve Kültür Rotaları Derneği",
            source_url=ABOUT_URL,
        ),
    ]

    for group in parse_menu_classifications(all_routes_html):
        records.append(
            {
                "record_type": "source_classification_group",
                "source_url": ALL_ROUTES_URL,
                "group_axis": group["group_axis"],
                "group_name": group["group_name"],
                "member_routes": group["member_routes"],
            }
        )

    with open(CONCEPTS_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    return len(records)


def prepare_routes() -> tuple[int, list[str]]:
    if not ROUTES_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{ROUTES_INDEX_PATH} does not exist. Please run prepare_index.py first."
        )

    records: list[dict] = []
    errors: list[str] = []

    with open(ROUTES_INDEX_PATH, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            slug = (row.get("slug") or "").strip()
            html_path = route_detail_path(slug)
            if not html_path.is_file():
                errors.append(f"Missing detail HTML for slug '{slug}': {html_path}")
                continue

            try:
                html = html_path.read_text(encoding="utf-8")
                records.append(parse_route_detail_html(html, row))
            except (OSError, ValueError) as e:
                errors.append(f"Error parsing '{html_path}': {e}")

    if not records:
        raise ValueError("No culture route records were parsed from detail pages.")

    with open(ROUTES_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    return len(records), errors


def prepare() -> tuple[int, int, list[str]]:
    routes_count, errors = prepare_routes()
    concepts_count = prepare_concepts_and_groups()
    meta_path = PROCESSED_DATA_DIR / "routes.meta.json"
    write_metadata(
        meta_path,
        DatasetMetadata(
            source_id="culture_routes_turkey",
            source_url="https://cultureroutesinturkey.com/tr/tum-rotalar/",
            retrieved_at=infer_retrieved_at(
                (DATA_DIR / "generated" / "downloads").rglob("*")
            ),
            prepared_at=utc_now(),
        ),
    )
    return routes_count, concepts_count, errors


if __name__ == "__main__":
    print(f"Preparing Culture Routes Turkey datasets to '{PROCESSED_DATA_DIR}'...")
    routes_count, concepts_count, errors = prepare()
    for error in errors:
        print(error)
    print(
        f"Saved {routes_count} routes to '{ROUTES_OUTPUT_PATH}' ({len(errors)} error(s))."
    )
    print(
        f"Saved {concepts_count} concept/group records to '{CONCEPTS_OUTPUT_PATH}'."
    )
