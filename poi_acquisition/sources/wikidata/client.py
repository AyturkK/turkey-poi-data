"""Shared Wikidata SPARQL client and entity helpers."""

from __future__ import annotations

import time
from typing import Any

import requests

WIKIDATA_SPARQL_ENDPOINT = "https://query-next.wikidata.org/sparql"
USER_AGENT = "TurkeyPOIGraduationProject/0.1 (academic research; contact: graduation-project)"
TURKEY_QID = "Q43"
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def extract_qid(entity_uri: str) -> str | None:
    """Extract 'Q123' from a Wikidata entity URI like 'http://www.wikidata.org/entity/Q123'."""
    if not entity_uri:
        return None
    tail = entity_uri.rsplit("/", 1)[-1]
    if len(tail) > 1 and tail[0] == "Q" and tail[1:].isdigit():
        return tail
    return None


class WikidataSparqlClient:
    """Polite SPARQL client with rate limiting and retry/backoff for WDQS."""

    def __init__(
        self,
        *,
        endpoint: str = WIKIDATA_SPARQL_ENDPOINT,
        user_agent: str = USER_AGENT,
        timeout_seconds: int = 90,
        min_interval_seconds: float = 1.0,
        max_retries: int = 4,
    ) -> None:
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds
        self.min_interval_seconds = min_interval_seconds
        self.max_retries = max_retries
        self._last_request_at = 0.0
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": user_agent,
            "Accept": "application/sparql-results+json",
        })

    def query(self, sparql: str) -> list[dict[str, dict[str, Any]]]:
        """Execute a SPARQL SELECT query and return result bindings."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._wait_for_rate_limit()
            try:
                response = self._session.post(
                    self.endpoint,
                    data={"query": sparql},
                    timeout=self.timeout_seconds,
                )
            except requests.RequestException as error:
                last_error = error
                if attempt == self.max_retries - 1:
                    raise
                time.sleep(min(30.0, float(2**attempt)))
                continue

            if response.status_code == 200:
                payload = response.json()
                return payload.get("results", {}).get("bindings", [])

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < self.max_retries - 1:
                delay = self._retry_delay(response, attempt)
                time.sleep(delay)
                continue

            snippet = response.text[:300].strip()
            raise RuntimeError(
                f"Wikidata SPARQL request failed with HTTP {response.status_code}: {snippet}"
            )

        raise RuntimeError(f"Wikidata SPARQL query failed after {self.max_retries} attempts") from last_error

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> WikidataSparqlClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _wait_for_rate_limit(self) -> None:
        if self.min_interval_seconds <= 0:
            return
        elapsed = time.monotonic() - self._last_request_at
        if self._last_request_at > 0 and elapsed < self.min_interval_seconds:
            time.sleep(self.min_interval_seconds - elapsed)
        self._last_request_at = time.monotonic()

    @staticmethod
    def _retry_delay(response: requests.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After", "").strip()
        if retry_after.isdigit():
            return min(60.0, max(1.0, float(retry_after)))
        return min(30.0, float(2 ** (attempt + 1)))
