"""NVIDIA tool-calling agent for Tavily-backed POI research."""

import json

from openai import OpenAI

from poi_enrichment.models import EnrichmentResult
from poi_enrichment.tavily import MAX_CONTENT_LENGTH, TavilyCache

MAX_TOOL_ROUNDS = 8
MAX_SEARCH_CALLS = 3
MAX_EXTRACT_CALLS = 3
MAX_SEARCH_RESULTS = 5
MAX_EXTRACT_URLS = 3


def tool_definitions() -> list[dict[str, object]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "tavily_search",
                "description": "Search the web for a business, current name, official site, or menu. Uses the cached response by default. Set force_refresh=true only if a fresh result is genuinely needed.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "force_refresh": {"type": "boolean", "description": "Bypass the cache and spend a Tavily request."},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "tavily_extract",
                "description": "Extract page text from a URL already supplied in the POI or search results. Uses the cached response by default. Set force_refresh=true only if a fresh result is genuinely needed.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "urls": {"type": "array", "items": {"type": "string"}},
                        "force_refresh": {"type": "boolean", "description": "Bypass the cache and spend a Tavily request."},
                    },
                    "required": ["urls"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "submit_enrichment",
                "description": "Submit the final structured POI enrichment after research is complete.",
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
                        "evidence": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "field": {"type": "string"},
                                    "value": {"type": "string"},
                                    "evidence": {"type": "string"},
                                    "source_urls": {"type": "array", "items": {"type": "string"}},
                                },
                                "required": ["field", "value", "evidence", "source_urls"],
                                "additionalProperties": False,
                            },
                        },
                        "unresolved_questions": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [
                        "match_status", "current_name", "name_change_status", "official_website",
                        "menu_url", "menu_status", "food_focus", "menu_items", "evidence",
                        "unresolved_questions",
                    ],
                    "additionalProperties": False,
                },
            },
        },
    ]


def trim_tool_result(payload: dict[str, object]) -> dict[str, object]:
    results = payload.get("results", [])
    if isinstance(results, list):
        payload["results"] = [
            {
                **{key: value for key, value in item.items() if key not in {"content", "raw_content"}},
                "content": str(item.get("content") or item.get("raw_content") or "")[:MAX_CONTENT_LENGTH],
            }
            for item in results
            if isinstance(item, dict)
        ]
    return payload


def execute_tool(
    name: str,
    arguments: dict[str, object],
    tavily_cache: TavilyCache,
    tavily_key: str,
    allowed_urls: set[str],
    collected_sources: dict[str, dict[str, object]],
    search_queries: list[str],
    tool_usage: dict[str, int],
    tavily_calls: list[dict[str, object]],
) -> dict[str, object]:
    force_refresh = bool(arguments.get("force_refresh", False))
    if name == "tavily_search":
        query = str(arguments["query"]).strip()
        endpoint = "search"
        request_payload: dict[str, object] = {
            "query": query,
            "search_depth": "basic",
            "max_results": MAX_SEARCH_RESULTS,
            "country": "turkey",
            "language": "tr",
        }
        limit = MAX_SEARCH_CALLS
        usage_key = "search"
    elif name == "tavily_extract":
        urls = [str(url) for url in arguments.get("urls", [])]
        if not urls:
            return {"error": "Provide at least one URL from the POI or search results."}
        unknown_urls = set(urls) - allowed_urls
        if unknown_urls:
            raise ValueError(
                f"Extraction requested for URLs not found in the POI or search results: {sorted(unknown_urls)}"
            )
        endpoint = "extract"
        request_payload = {"urls": urls[:MAX_EXTRACT_URLS], "extract_depth": "basic"}
        limit = MAX_EXTRACT_CALLS
        usage_key = "extract"
    else:
        raise ValueError(f"Unsupported tool call: {name}")

    cache_hit = not force_refresh and tavily_cache.has_cached(endpoint, request_payload)
    if not cache_hit and tool_usage[usage_key] >= limit:
        return {"error": f"Per-POI {usage_key} request limit reached. Use cached evidence or submit the result."}
    if not cache_hit:
        tool_usage[usage_key] += 1
    if endpoint == "search":
        search_queries.append(query)

    result = tavily_cache.request(tavily_key, endpoint, request_payload, force_refresh)
    tavily_calls.append({
        "endpoint": endpoint,
        "request": request_payload,
        "cache": result["cache"],
        "error": result.get("error"),
    })
    payload = trim_tool_result(result["response"])
    results = payload.get("results", [])
    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict) and item.get("url"):
                url = str(item["url"])
                allowed_urls.add(url)
                collected_sources[url] = {
                    "url": url,
                    "title": item.get("title", ""),
                    "content": item.get("content", ""),
                    "score": item.get("score"),
                    "source_type": "extracted_page" if endpoint == "extract" else "search_result",
                }
    return result


def research_poi(
    client: OpenAI,
    tavily_cache: TavilyCache,
    model: str,
    tavily_key: str,
    poi: dict[str, str | None],
) -> tuple[EnrichmentResult, list[str], list[dict[str, object]], list[dict[str, object]]]:
    system_prompt = """Research a food business in Türkiye using tavily_search and tavily_extract, then call submit_enrichment.
Search for identity and current name changes, then find the official website and menu. Extract pages that provide evidence, including delivery-platform pages when useful. Search snippets alone are insufficient evidence for menu items. Do not guess, invent URLs, or merge similarly named businesses. A name change must be supported by evidence connecting both names to the same business. Leave unknown facts empty and mark uncertainty clearly. Cite each factual or inferred field with source_urls that exactly match URLs returned by the tools. Food focus must be an inference from actual menu items, not just the venue's existing category. The Tavily tools return cache status and timestamps: use cached results by default, and set force_refresh=true only when a cached response is stale for this POI or lacks evidence needed to resolve a specific uncertainty. Do not refresh merely to confirm a usable cached result. A changed query naturally creates a new cache entry. Submit the final result only through submit_enrichment."""
    messages: list[dict[str, object]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(poi, ensure_ascii=False, indent=2)},
    ]
    allowed_urls = {str(poi[key]) for key in ("website", "menu_url") if poi.get(key)}
    collected_sources: dict[str, dict[str, object]] = {}
    search_queries: list[str] = []
    tool_usage = {"search": 0, "extract": 0}
    tavily_calls: list[dict[str, object]] = []
    tools = tool_definitions()

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            parallel_tool_calls=False,
            temperature=0.1,
            max_tokens=4096,
        )
        message = response.choices[0].message
        messages.append(message.model_dump(exclude_none=True))
        tool_calls = message.tool_calls or []
        if not tool_calls:
            raise ValueError("The model returned no tool call; expected research tools or submit_enrichment.")

        for tool_call in tool_calls:
            name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments or "{}")
            if name == "submit_enrichment":
                result = EnrichmentResult.model_validate(arguments)
                used_urls = {url for claim in result.evidence for url in claim.source_urls}
                unknown_urls = used_urls - allowed_urls
                if unknown_urls:
                    raise ValueError(f"The model cited URLs not returned by Tavily: {sorted(unknown_urls)}")
                return result, search_queries, list(collected_sources.values()), tavily_calls

            tool_result = execute_tool(
                name, arguments, tavily_cache, tavily_key, allowed_urls,
                collected_sources, search_queries, tool_usage, tavily_calls,
            )
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": json.dumps(tool_result, ensure_ascii=False),
            })

    raise RuntimeError(f"Research exceeded the {MAX_TOOL_ROUNDS}-round tool-call limit.")
