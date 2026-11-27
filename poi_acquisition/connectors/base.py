"""Connector protocol and progress callback type."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from poi_acquisition.models import ConnectorResult

ProgressCallback = Callable[[dict[str, Any]], None] | None


class Connector(Protocol):
    def acquire(
        self,
        source: dict[str, Any],
        temporary_path: Path,
        version: str | None,
        progress_callback: ProgressCallback,
    ) -> ConnectorResult:
        """Write the original source artifact to a temporary path."""
