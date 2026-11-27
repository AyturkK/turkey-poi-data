"""Command-line entry point for POI web enrichment."""

import argparse
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from poi_enrichment.agent import research_poi
from poi_enrichment.input_data import append_record, completed_keys, read_input
from poi_enrichment.tavily import TavilyCache

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "_scratch" / "menu_pilot_review.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "processed" / "web_enrichment.jsonl"
DEFAULT_CACHE = PROJECT_ROOT / "data" / "state" / "tavily_cache.sqlite3"
DEFAULT_MODEL = "moonshotai/kimi-k2.5"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--model", default=None)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--delay", type=float, default=1.0)
    return parser.parse_args()


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args()
    nvidia_key = os.getenv("NVIDIA_API_KEY")
    tavily_key = os.getenv("TAVILY_API_KEY")
    model = args.model or os.getenv("NVIDIA_MODEL", DEFAULT_MODEL)
    if not nvidia_key or not tavily_key:
        raise RuntimeError("NVIDIA_API_KEY and TAVILY_API_KEY must be set in the project .env file.")
    if args.limit < 1 or args.delay < 0:
        raise ValueError("--limit must be positive and --delay cannot be negative.")
    if not args.input.is_file():
        raise FileNotFoundError(f"Input CSV not found: {args.input}")

    client = OpenAI(base_url=NVIDIA_BASE_URL, api_key=nvidia_key)
    tavily_cache = TavilyCache(args.cache)
    done = completed_keys(args.output)
    pending = [poi for poi in read_input(args.input) if poi["poi_key"] not in done]
    selected = pending[:args.limit]
    if not selected:
        print("No unprocessed POIs found.")
        return 0

    print(f"Processing {len(selected)} POIs with {model}; output: {args.output}")
    failed = False
    for index, poi in enumerate(selected, start=1):
        try:
            result, queries, sources, tavily_calls = research_poi(
                client, tavily_cache, model, tavily_key, poi
            )
            record = {
                "status": "completed",
                "checked_at": datetime.now(UTC).isoformat(),
                "provider": "nvidia_nim",
                "model": model,
                "search_provider": "tavily",
                "poi": poi,
                "search_queries": queries,
                "tavily_calls": tavily_calls,
                "sources": sources,
                "result": result.model_dump(mode="json"),
            }
        except Exception as error:
            append_record(args.output, {
                "status": "failed",
                "checked_at": datetime.now(UTC).isoformat(),
                "provider": "nvidia_nim",
                "model": model,
                "search_provider": "tavily",
                "poi": poi,
                "error": f"{type(error).__name__}: {error}",
            })
            print(f"[{index}/{len(selected)}] Failed: {poi['poi_key']}: {error}", file=sys.stderr)
            failed = True
            break

        append_record(args.output, record)
        print(f"[{index}/{len(selected)}] Completed: {poi['name']}")
        if index < len(selected) and args.delay:
            time.sleep(args.delay)

    return 1 if failed else 0
