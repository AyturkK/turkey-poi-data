"""Observe NVIDIA tool-calling behavior with offline mock research tools."""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from poi_enrichment.chat import ChatStore
from poi_enrichment.mock_agent import create_poi_chat, run_poi_mock_chat

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HISTORY = PROJECT_ROOT / "data" / "state" / "poi_chats.sqlite3"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="Hasan'ın Yeri")
    parser.add_argument("--url", default="https://mock.example/hasan-yeri")
    parser.add_argument("--model", default=None)
    parser.add_argument("--history", type=Path, default=DEFAULT_HISTORY)
    parser.add_argument("--chat-id", help="Resume an existing chat session.")
    parser.add_argument("--list-chats", action="store_true")
    return parser.parse_args()


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args()
    store = ChatStore(args.history)
    if args.list_chats:
        for chat in store.list_recent():
            print(
                f"{chat['chat_id']}  {chat['status']:<9}  "
                f"{chat['poi_name']}  {chat['updated_at']}"
            )
        return 0

    api_key = os.getenv("NVIDIA_API_KEY")
    model = args.model or os.getenv("NVIDIA_MODEL", "mistralai/mistral-large-4-1t-a52b")
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY must be set in the project .env file.")

    if args.chat_id:
        session = store.get(args.chat_id)
    else:
        poi = {"name": args.name, "website": args.url, "poi_key": "mock:hasan-yeri"}
        session = create_poi_chat(store, poi, model)

    print(f"Chat ID: {session.chat_id}")
    print(f"History: {args.history}")
    client = OpenAI(base_url=NVIDIA_BASE_URL, api_key=api_key)
    try:
        result = run_poi_mock_chat(client, store, session)
    except Exception as error:
        print(f"Failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if result is not None:
        print("Final result:")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
