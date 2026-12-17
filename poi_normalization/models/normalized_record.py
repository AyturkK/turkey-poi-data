from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")

# TODO: Maybe force NormalizedRecord to use Non empty strings
NonEmptyStr = Annotated[str, Field(min_length=1)]


class NormalizedRecord(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_id: str  # "{dataset_key}:{source_record_id}"
    dataset_key: str  # SourcesManifest anahtarı (ör. "ktb_kultur_portali/places")
    source_record_id: str  # Kaynaktaki orijinal ID (yoksa deterministik hash)

    retrieved_from: str | None = None  # Tekil kaydın çekildiği spesifik

    record_updated_at: str | None = None  # Varsa sadece o kayda özel tarih
    record_updated_at_source: str | None = None

    data: T  # POIAttributes (ileride ConceptAttributes vb.)

    @model_validator(mode="before")
    @classmethod
    def populate_record_id(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values

        if "dataset_key" not in values or "source_record_id" not in values:
            return values
        
        expected = f"{str(values['dataset_key']).strip()}:{str(values['source_record_id']).strip()}"

        existing = values.get("record_id")

        if existing is not None and existing != expected:
            raise ValueError(f"record_id must be {expected!r}, got {existing!r}")

        values["record_id"] = expected
        return values
