import json
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from ._paths import DATA_DIR
from .fetch import ALL_ROUTES_HTML_PATH, BASE_URL

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
ROUTES_INDEX_PATH = PROCESSED_DATA_DIR / "routes_index.csv"

CLASSIFICATION_AXES: dict[str, str] = {
    "Uluslararası Rotalar": "theme",
    "Kıyı Rotaları": "theme",
    "Doğa Rotaları": "theme",
    "Tarihi Rotalar": "theme",
    "Bisiklet Rotaları": "activity",
    "At Binme Rotaları": "activity",
    "Bahar İçin Önerilir": "recommended_season",
    "Sonbahar İçin Önerilenler": "recommended_season",
    "Yaz İçin Önerilenler": "recommended_season",
}


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _normalize_url(href: str) -> str:
    url = urljoin(BASE_URL, href.strip())
    parsed = urlparse(url)
    path = parsed.path or "/"
    if not path.endswith("/"):
        path += "/"
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _derive_slug(url: str) -> str:
    parsed = urlparse(url)
    parts = [p for p in PurePosixPath(parsed.path).parts if p not in ("/", "tr")]
    if parts:
        return parts[-1]
    # External root URL such as https://lycian-way.com/
    host = parsed.netloc.lower().removeprefix("www.")
    return host.split(".")[0]


def _is_external(url: str) -> bool:
    return urlparse(url).netloc.lower() != urlparse(BASE_URL).netloc.lower()


def parse_menu_classifications(html: str) -> list[dict]:
    """Extract source-native route groups from the site navigation menu."""
    soup = BeautifulSoup(html, "lxml")
    nav = soup.find("nav") or soup.body
    groups: list[dict] = []
    seen_groups: set[str] = set()

    for li in nav.find_all("li", class_="menu-item-has-children"):
        parent_link = li.find("a", recursive=False)
        sub_menu = li.find("ul")
        if parent_link is None or sub_menu is None:
            continue

        group_name = _clean_text(parent_link.get_text(" ", strip=True))
        axis = CLASSIFICATION_AXES.get(group_name)
        if axis is None or group_name in seen_groups:
            continue
        seen_groups.add(group_name)

        members: list[dict] = []
        seen_urls: set[str] = set()
        for child_li in sub_menu.find_all("li", recursive=False):
            child_link = child_li.find("a", href=True)
            if child_link is None:
                continue
            url = _normalize_url(child_link["href"])
            if url in seen_urls:
                continue
            seen_urls.add(url)
            members.append(
                {
                    "slug": _derive_slug(url),
                    "route_name": _clean_text(child_link.get_text(" ", strip=True)),
                    "detail_url": url,
                }
            )

        groups.append(
            {
                "group_axis": axis,
                "group_name": group_name,
                "member_routes": members,
            }
        )

    return groups


def parse_routes_index_html(html: str) -> list[dict]:
    """Extract all 24 routes with their source-native classification tags."""
    soup = BeautifulSoup(html, "lxml")
    routes_by_url: dict[str, dict] = {}

    def _register_route(name: str, href: str) -> None:
        url = _normalize_url(href)
        if url not in routes_by_url:
            routes_by_url[url] = {
                "slug": _derive_slug(url),
                "route_name": name,
                "detail_url": url,
                "is_external": _is_external(url),
                "themes": [],
                "activities": [],
                "recommended_seasons": [],
            }

    # Primary complete route list is in the sidebar ("All Routes").
    sidebar = soup.find("aside")
    if sidebar is not None:
        for a in sidebar.find_all("a", href=True):
            name = _clean_text(a.get_text(" ", strip=True))
            if name:
                _register_route(name, a["href"])

    # Also merge from navigation menu groups so no route is missed and all tags attach.
    groups = parse_menu_classifications(html)
    axis_to_field = {
        "theme": "themes",
        "activity": "activities",
        "recommended_season": "recommended_seasons",
    }
    for group in groups:
        field = axis_to_field[group["group_axis"]]
        group_name = group["group_name"]
        for member in group["member_routes"]:
            _register_route(member["route_name"], member["detail_url"])
            tags = routes_by_url[member["detail_url"]][field]
            if group_name not in tags:
                tags.append(group_name)

    if not routes_by_url:
        raise ValueError("No culture routes were parsed from overview HTML.")

    records = []
    for rec in routes_by_url.values():
        records.append(
            {
                "slug": rec["slug"],
                "route_name": rec["route_name"],
                "detail_url": rec["detail_url"],
                "is_external": rec["is_external"],
                "themes": json.dumps(rec["themes"], ensure_ascii=False),
                "activities": json.dumps(rec["activities"], ensure_ascii=False),
                "recommended_seasons": json.dumps(
                    rec["recommended_seasons"], ensure_ascii=False
                ),
            }
        )

    return records


def prepare_index() -> pd.DataFrame:
    if not ALL_ROUTES_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{ALL_ROUTES_HTML_PATH} does not exist. Please run fetch.py first."
        )

    html = ALL_ROUTES_HTML_PATH.read_text(encoding="utf-8")
    df = pd.DataFrame(parse_routes_index_html(html))
    df.to_csv(ROUTES_INDEX_PATH, index=False, encoding="utf-8-sig")
    return df


if __name__ == "__main__":
    print(f"Preparing Culture Routes Turkey index to '{ROUTES_INDEX_PATH}'...")
    df = prepare_index()
    print(f"Saved {len(df)} routes to '{ROUTES_INDEX_PATH}'.")
