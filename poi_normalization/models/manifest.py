from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DatasetSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    dataset_key: str
    source_id: str
    source_url: str | None = None

    file_path: str
    file_sha256: str

    meta_path: str
    meta_sha256: str

    input_record_count: int = Field(ge=0)
    emitted_record_count: int = Field(ge=0)

    retrieved_at: datetime | None = None
    prepared_at: datetime | None = None

    dataset_updated_at: str | None = None
    dataset_updated_at_source: str | None = None


class SourcesManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: int = 1
    generated_at: datetime
    datasets: dict[str, DatasetSnapshot] = Field(default_factory=dict)


class ResolvedProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_id: str
    dataset_key: str
    source_id: str
    source_record_id: str | None = None

    retrieved_from: str | None = None

    record_updated_at: str | None = None
    record_updated_at_source: str | None = None

    dataset_updated_at: str | None = None
    dataset_updated_at_source: str | None = None

    retrieved_at: datetime | None = None
    prepared_at: datetime | None = None
