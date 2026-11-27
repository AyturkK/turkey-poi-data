"""Tavily API access and persistent response cache."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Iterator

import requests

TAVILY_BASE_URL = "https://api.tavily.com"
MAX_CONTENT_LENGTH = 12_000


class TavilyCache:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS tavily_responses (
                    response_id INTEGER PRIMARY KEY,
                    cache_key TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    requested_at_utc TEXT NOT NULL,
                    responded_at_utc TEXT NOT NULL,
                    http_status INTEGER,
                    response_json TEXT,
                    response_text TEXT,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_tavily_responses_cache_key
                    ON tavily_responses (cache_key, response_id DESC);
                CREATE TABLE IF NOT EXISTS tavily_cache_latest (
                    cache_key TEXT PRIMARY KEY,
                    response_id INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tavily_tool_calls (
                    call_id INTEGER PRIMARY KEY,
                    cache_key TEXT NOT NULL,
                    tool_requested_at_utc TEXT NOT NULL,
                    tool_returned_at_utc TEXT NOT NULL,
                    cache_status TEXT NOT NULL,
                    force_refresh INTEGER NOT NULL,
                    response_id INTEGER,
                    error TEXT
                );
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def make_cache_key(endpoint: str, payload: dict[str, object]) -> tuple[str, str]:
        request_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        cache_key = sha256(f"{endpoint}\n{request_json}".encode("utf-8")).hexdigest()
        return cache_key, request_json

    def has_cached(self, endpoint: str, payload: dict[str, object]) -> bool:
        cache_key, _ = self.make_cache_key(endpoint, payload)
        return self.read_cached(cache_key) is not None

    def request(
        self,
        api_key: str,
        endpoint: str,
        payload: dict[str, object],
        force_refresh: bool = False,
    ) -> dict[str, object]:
        cache_key, request_json = self.make_cache_key(endpoint, payload)
        tool_requested_at = datetime.now(UTC).isoformat()

        if not force_refresh:
            cached = self.read_cached(cache_key)
            if cached:
                return self.build_result(
                    cache_key, endpoint, payload, "hit", force_refresh,
                    tool_requested_at, cached,
                )

        request_started_at = datetime.now(UTC).isoformat()
        try:
            response = requests.post(
                f"{TAVILY_BASE_URL}/{endpoint}",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
                timeout=60,
            )
        except requests.RequestException as error:
            response_received_at = datetime.now(UTC).isoformat()
            response_id = self.save_response(
                cache_key, endpoint, request_json, request_started_at,
                response_received_at, None, None, "", str(error), cache_latest=False,
            )
            self.save_tool_call(cache_key, tool_requested_at, response_received_at,
                                "network_error", force_refresh, response_id, str(error))
            raise

        response_received_at = datetime.now(UTC).isoformat()
        response_text = response.text
        try:
            response_body = response.json()
            response_json = json.dumps(response_body, ensure_ascii=False)
        except requests.JSONDecodeError:
            response_body = {"raw_text": response_text[:MAX_CONTENT_LENGTH]}
            response_json = None

        http_error = None if response.ok else f"HTTP {response.status_code}"
        response_id = self.save_response(
            cache_key, endpoint, request_json, request_started_at,
            response_received_at, response.status_code, response_json,
            response_text, http_error, cache_latest=response.ok and response_json is not None,
        )
        cache_status = "refreshed" if force_refresh else "miss"
        if http_error:
            cache_status = "http_error"
        return self.build_result(
            cache_key, endpoint, payload, cache_status, force_refresh,
            tool_requested_at,
            {
                "response_id": response_id,
                "requested_at_utc": request_started_at,
                "responded_at_utc": response_received_at,
                "http_status": response.status_code,
                "response": response_body,
                "error": http_error,
            },
        )

    def read_cached(self, cache_key: str) -> dict[str, object] | None:
        with self.connect() as connection:
            row = connection.execute("""
                SELECT response.response_id, response.requested_at_utc,
                       response.responded_at_utc, response.http_status,
                       response.response_json, response.error
                FROM tavily_cache_latest AS latest
                JOIN tavily_responses AS response USING (response_id)
                WHERE latest.cache_key = ?
            """, (cache_key,)).fetchone()
        if row is None:
            return None
        return {
            "response_id": row[0],
            "requested_at_utc": row[1],
            "responded_at_utc": row[2],
            "http_status": row[3],
            "response": json.loads(row[4]),
            "error": row[5],
        }

    def save_response(
        self,
        cache_key: str,
        endpoint: str,
        request_json: str,
        requested_at: str,
        responded_at: str,
        http_status: int | None,
        response_json: str | None,
        response_text: str,
        error: str | None,
        cache_latest: bool,
    ) -> int:
        with self.connect() as connection:
            cursor = connection.execute("""
                INSERT INTO tavily_responses (
                    cache_key, endpoint, request_json, requested_at_utc,
                    responded_at_utc, http_status, response_json, response_text, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (cache_key, endpoint, request_json, requested_at, responded_at,
                  http_status, response_json, response_text, error))
            response_id = cursor.lastrowid
            if cache_latest:
                connection.execute("""
                    INSERT INTO tavily_cache_latest (cache_key, response_id)
                    VALUES (?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET response_id = excluded.response_id
                """, (cache_key, response_id))
        return int(response_id)

    def save_tool_call(
        self,
        cache_key: str,
        requested_at: str,
        returned_at: str,
        cache_status: str,
        force_refresh: bool,
        response_id: int | None,
        error: str | None,
    ) -> None:
        with self.connect() as connection:
            connection.execute("""
                INSERT INTO tavily_tool_calls (
                    cache_key, tool_requested_at_utc, tool_returned_at_utc,
                    cache_status, force_refresh, response_id, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (cache_key, requested_at, returned_at, cache_status,
                  int(force_refresh), response_id, error))

    def build_result(
        self,
        cache_key: str,
        endpoint: str,
        payload: dict[str, object],
        cache_status: str,
        force_refresh: bool,
        tool_requested_at: str,
        cached: dict[str, object],
    ) -> dict[str, object]:
        tool_returned_at = datetime.now(UTC).isoformat()
        self.save_tool_call(
            cache_key, tool_requested_at, tool_returned_at, cache_status,
            force_refresh, cached["response_id"], cached.get("error"),
        )
        return {
            "request": {"endpoint": endpoint, "body": payload},
            "cache": {
                "status": cache_status,
                "force_refresh": force_refresh,
                "tool_requested_at_utc": tool_requested_at,
                "tool_returned_at_utc": tool_returned_at,
                "upstream_requested_at_utc": cached["requested_at_utc"],
                "upstream_responded_at_utc": cached["responded_at_utc"],
                "http_status": cached["http_status"],
                "response_id": cached["response_id"],
            },
            "response": cached["response"],
            "error": cached.get("error"),
        }
