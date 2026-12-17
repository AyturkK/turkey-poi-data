from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Any

from poi_acquisition.metadata import DatasetMetadata, resolve_record_metadata

from ..models.normalized_record import NormalizedRecord
from ..models.poi_attributes import POIAttributes


class BasePOIAdapter(ABC):
    def __init__(
        self,
        dataset_key: str,
        metadata: DatasetMetadata | None = None,
    ) -> None:
        self.dataset_key = dataset_key
        self.metadata = metadata

    @abstractmethod
    def normalize_row(
        self, row: dict[str, Any]
    ) -> NormalizedRecord[POIAttributes] | None:
        """Tek bir ham dict satırını doğrudan NormalizedRecord'a çevirir."""
        ...

    def normalize(self, rows: Iterable[dict[str, Any]]) -> list[NormalizedRecord[POIAttributes]]:
        return [
            record
            for row in rows
            if (record := self.normalize_row(row)) is not None
        ]
    
    def make_record(
        self,
        *,
        source_record_id: str,
        data: POIAttributes,
        raw_row: dict[str, Any] | None = None,
        retrieved_from: str | None = None,
        record_updated_at: str | None = None,
        record_updated_at_source: str | None = None,
    ) -> NormalizedRecord[POIAttributes]:
        """Alt sınıfların zarf sararken ve .meta.json tarihini çözerken kullandığı yardımcı."""
        if record_updated_at is None and self.metadata is not None:
            resolved = resolve_record_metadata(
                self.metadata, source_record_id, record=raw_row
            )
            record_updated_at = resolved.record_updated_at
            record_updated_at_source = resolved.record_updated_at_source

        return NormalizedRecord(
            dataset_key=self.dataset_key,
            source_record_id=source_record_id,
            retrieved_from=retrieved_from,
            record_updated_at=record_updated_at,
            record_updated_at_source=record_updated_at_source,
            data=data,
        )