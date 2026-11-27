"""Offline mock tools for observing model research behavior."""

from typing import Any

from poi_enrichment.models import EnrichmentResult

MOCK_SITE = "https://mock.example/hasan-yeri"
MOCK_MENU = "https://mock.example/hasan-yeri/menu"

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Mock web search. Returns a synthetic result for the provided POI.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url_content",
            "description": "Return mock page text and links for a URL. No network request is made.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_enrichment",
            "description": "Submit the final structured POI research result.",
            "parameters": {
                "type": "object",
                "properties": {
                    "match_status": {"type": "string", "enum": ["confirmed", "possible", "ambiguous", "not_found"]},
                    "current_name": {"type": ["string", "null"]},
                    "name_change_status": {"type": "string", "enum": ["changed", "unchanged", "uncertain", "unknown"]},
                    "official_website": {"type": ["string", "null"]},
                    "menu_url": {"type": ["string", "null"]},
                    "menu_status": {"type": "string", "enum": ["found", "not_found", "unavailable", "unclear"]},
                    "food_focus": {"type": "array", "items": {"type": "string"}},
                    "menu_items": {"type": "array", "items": {"type": "string"}},
                    "evidence": {"type": "array", "items": {"type": "object"}},
                    "unresolved_questions": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["match_status", "current_name", "name_change_status", "official_website", "menu_url", "menu_status", "food_focus", "menu_items", "evidence", "unresolved_questions"],
                "additionalProperties": False,
            },
        },
    },
]


def execute_mock_tool(name: str, arguments: dict[str, object]) -> dict[str, object]:
    if name == "web_search":
        query = str(arguments.get("query", ""))
        return {
            "mock": True,
            "query": query,
            "results": [{
                "title": "Hasan'ın Yeri (mock result)",
                "url": MOCK_SITE,
                "snippet": "Hasan'ın Yeri'nin güncel adı Hasan Usta. Menü bağlantısı web sitesinde.",
            }],
        }
    if name == "fetch_url_content":
        url = str(arguments.get("url", "")).rstrip("/")
        if url == MOCK_SITE:
            return {
                "mock": True,
                "url": MOCK_SITE,
                "title": "Hasan Usta | Mock site",
                "content": "Hasan'ın Yeri artık Hasan Usta olarak hizmet veriyor. Menü için Menü sayfasını ziyaret edin.",
                "links": [MOCK_MENU],
            }
        if url == MOCK_MENU:
            return {
                "mock": True,
                "url": MOCK_MENU,
                "title": "Menü | Hasan Usta",
                "content": "Çorbalar: mercimek çorbası, kelle paça. Kebaplar: Adana kebap, kuzu şiş. Pideler: kuşbaşılı pide.",
                "links": [],
            }
        return {"mock": True, "url": url, "error": "No mock page exists for this URL."}
    if name == "submit_enrichment":
        result = EnrichmentResult.model_validate(arguments)
        return {"mock": True, "result": result.model_dump(mode="json")}
    return {"mock": True, "error": f"Unsupported mock tool: {name}"}
