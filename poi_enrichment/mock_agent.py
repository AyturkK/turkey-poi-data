"""POI-specific setup for observing the reusable chat engine."""

import json
from collections.abc import Callable
from typing import Any

from openai import OpenAI

from poi_enrichment.chat import ChatRunner, ChatSession, ChatStore, ToolResult
from poi_enrichment.mock_tools import TOOL_DEFINITIONS, execute_mock_tool

SYSTEM_PROMPT = """Research the supplied food business using the available tools, then call submit_enrichment.
Inspect the business identity. Fetch page content directly when a URL is available. If page content contains useful links, decide whether to fetch those URLs with fetch_url_content. Do not invent facts or URLs. Base menu items and food focus on page content, cite evidence with exact tool-returned URLs, and state uncertainty clearly. Tool responses are mock data for behavior observation."""


def create_poi_chat(
    store: ChatStore,
    poi: dict[str, object],
    model: str,
) -> ChatSession:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(poi, ensure_ascii=False, indent=2)},
    ]
    return store.create(
        messages=messages,
        title=str(poi.get("name") or "POI research"),
        model=model,
        provider="nvidia_nim",
        metadata={"task_type": "poi_enrichment", "poi_key": poi.get("poi_key")},
    )


def run_poi_mock_chat(
    client: OpenAI,
    store: ChatStore,
    session: ChatSession,
    on_event: Callable[[str], None] = print,
) -> Any:
    def handle_tool(name: str, arguments: dict[str, Any]) -> ToolResult:
        result = execute_mock_tool(name, arguments)
        if name == "submit_enrichment":
            return ToolResult(content=result, is_final=True)
        return ToolResult(content=result)

    runner = ChatRunner(
        client=client,
        store=store,
        tools=TOOL_DEFINITIONS,
        tool_handler=handle_tool,
    )
    return runner.run(session, on_event=on_event)
