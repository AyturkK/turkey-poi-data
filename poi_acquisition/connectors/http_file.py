"""Stream a source file over HTTP without transforming its bytes."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from poi_acquisition.connectors.base import Connector
from poi_acquisition.models import ConnectorResult

USER_AGENT = "TurkeyPOIGraduationProject/0.1 (academic research)"
CHUNK_SIZE = 1024 * 1024


class HttpFileConnector(Connector):
    """Download a complete HTTP(S) file, resuming only with a saved validator."""

    def acquire(self, source, temporary_path, version, progress_callback):
        source_url = source.get("original_url", "")
        if not source_url.startswith(("http://", "https://")):
            raise ValueError(f"Source URL is not HTTP(S): {source_url}")

        temporary_path.parent.mkdir(parents=True, exist_ok=True)
        validator_path = temporary_path.with_suffix(temporary_path.suffix + ".json")
        offset = temporary_path.stat().st_size if temporary_path.is_file() else 0
        previous_validator = self._read_validator(validator_path) if offset else {}
        headers = {"User-Agent": USER_AGENT}
        if offset and previous_validator.get("value"):
            headers["Range"] = f"bytes={offset}-"
            headers["If-Range"] = previous_validator["value"]

        try:
            response = self._open_url(urllib.request.Request(source_url, headers=headers))
        except urllib.error.HTTPError as error:
            if not offset or error.code != 416:
                raise
            error.close()
            temporary_path.unlink(missing_ok=True)
            validator_path.unlink(missing_ok=True)
            offset = 0
            response = self._open_url(
                urllib.request.Request(source_url, headers={"User-Agent": USER_AGENT})
            )
        content_range = response.headers.get("Content-Range", "")
        resumed = bool(
            offset
            and response.status == 206
            and content_range.startswith(f"bytes {offset}-")
        )
        if offset and not resumed and response.status == 206:
            response.close()
            response = self._open_url(
                urllib.request.Request(source_url, headers={"User-Agent": USER_AGENT})
            )
        if offset and not resumed:
            offset = 0

        etag = response.headers.get("ETag")
        last_modified = response.headers.get("Last-Modified")
        resolved_url = response.geturl()
        content_type = response.headers.get("Content-Type")
        validator = etag if etag and not etag.startswith("W/") else last_modified
        if validator:
            validator_path.write_text(
                json.dumps({"value": validator}), encoding="utf-8"
            )

        content_length = int(response.headers.get("Content-Length", "0") or 0)
        expected_bytes = offset + content_length if resumed else content_length
        mode = "ab" if resumed else "wb"
        downloaded = offset
        last_reported = offset
        last_reported_at = time.monotonic()
        with response, temporary_path.open(mode) as output:
            while chunk := response.read(CHUNK_SIZE):
                output.write(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if progress_callback and (
                    downloaded - last_reported >= 5 * CHUNK_SIZE
                    or now - last_reported_at >= 2
                ):
                    progress_callback({
                        "stage": "downloading",
                        "bytes_downloaded": downloaded,
                        "total_bytes": expected_bytes,
                    })
                    last_reported = downloaded
                    last_reported_at = now

        if expected_bytes and temporary_path.stat().st_size != expected_bytes:
            raise RuntimeError(
                f"Download size mismatch: expected {expected_bytes}, "
                f"got {temporary_path.stat().st_size}"
            )

        validator_path.unlink(missing_ok=True)
        path_name = Path(unquote(urlparse(source_url).path)).name
        file_name = path_name or f"{source['source_id']}.bin"
        source_version = version or last_modified
        if source_version:
            source_version = self._normalize_version(source_version)
        return ConnectorResult(
            source_url=resolved_url,
            file_name=file_name,
            source_version=source_version,
            metadata={
                "etag": etag,
                "last_modified": last_modified,
                "content_type": content_type,
            },
        )

    @staticmethod
    def _read_validator(path: Path) -> dict:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _open_url(request: urllib.request.Request):
        for attempt in range(4):
            try:
                return urllib.request.urlopen(request, timeout=60)
            except urllib.error.HTTPError as error:
                retryable = error.code == 429 or error.code in {500, 502, 503, 504}
                if not retryable or attempt == 3:
                    raise
                retry_after = error.headers.get("Retry-After", "")
                error.close()
                try:
                    delay = min(30, max(1, int(retry_after)))
                except ValueError:
                    delay = min(30, 2**attempt)
                time.sleep(delay)
            except urllib.error.URLError:
                if attempt == 3:
                    raise
                time.sleep(min(30, 2**attempt))
        raise RuntimeError("HTTP retry loop exited unexpectedly")

    @staticmethod
    def _normalize_version(value: str) -> str:
        try:
            parsed = datetime.strptime(value, "%a, %d %b %Y %H:%M:%S %Z")
            return parsed.replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            return re.sub(r"\s+", " ", value).strip()
