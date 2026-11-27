"""Capture the selected full Overture Places records for Türkiye."""

from __future__ import annotations

import re
import threading

from poi_acquisition.connectors.base import Connector
from poi_acquisition.models import ConnectorResult


class OverturePlacesConnector(Connector):
    """Export all source fields for Turkish-address Places to raw Parquet."""

    def acquire(self, source, temporary_path, version, progress_callback):
        import duckdb

        source_url = source["original_url"]
        source_version = version or self._version_from_url(source_url)
        if not source_version:
            raise ValueError("An Overture release is required in the source URL or request.")
        if version:
            if not re.fullmatch(r"[A-Za-z0-9._-]+", version):
                raise ValueError("Overture version may contain only letters, numbers, dots, underscores, and hyphens.")
            source_url = self._url_for_version(source_url, version)

        temporary_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.unlink(missing_ok=True)
        connection = duckdb.connect()
        stop_heartbeat = threading.Event()

        def refresh_progress() -> None:
            while not stop_heartbeat.wait(15):
                if progress_callback:
                    progress_callback({"stage": "querying", "message": "Overture verisi taranıyor"})

        heartbeat = threading.Thread(target=refresh_progress, daemon=True)
        heartbeat.start()
        try:
            connection.execute("INSTALL httpfs")
            connection.execute("LOAD httpfs")
            connection.execute("SET s3_region='us-west-2'")
            if progress_callback:
                progress_callback({"stage": "querying", "message": "Overture verisi taranıyor"})
            escaped_url = source_url.replace("'", "''")
            escaped_path = temporary_path.as_posix().replace("'", "''")
            query = f"""
                COPY (
                    SELECT *
                    FROM read_parquet('{escaped_url}', hive_partitioning=1)
                    WHERE addresses[1].country = 'TR'
                ) TO '{escaped_path}'
                (FORMAT PARQUET, COMPRESSION ZSTD)
            """
            connection.execute(query)
            record_count = connection.execute(
                f"SELECT count(*) FROM read_parquet('{temporary_path.as_posix()}')"
            ).fetchone()[0]
        finally:
            stop_heartbeat.set()
            heartbeat.join(timeout=2)
            connection.close()

        return ConnectorResult(
            source_url=source_url,
            file_name="places_tr.parquet",
            source_version=source_version,
            record_count=record_count,
            metadata={"selection": "addresses[1].country = 'TR'", "fields": "all"},
        )

    @staticmethod
    def _version_from_url(source_url: str) -> str | None:
        match = re.search(r"/release/([^/]+)/", source_url)
        return match.group(1) if match else None

    @staticmethod
    def _url_for_version(source_url: str, version: str) -> str:
        return re.sub(r"/release/[^/]+/", f"/release/{version}/", source_url)
