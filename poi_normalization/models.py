"""Shared data contracts for normalized source observations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DataModel(BaseModel):
    """Base model for normalized data contracts."""

    model_config = ConfigDict(extra="forbid")


class AddressComponent(DataModel):
    """An address component whose administrative meaning is not yet resolved."""

    source_field: str
    value: str
    component_type: str | None = None


class SemanticResolution(DataModel):
    """Traceable outcome of a semantic normalization step on one source field."""

    status: Literal["resolved", "unresolved"]
    source_id: str | None = None
    source_field: str | None = None
    original_value: str
    resolved_value: str | None = None
    concept_type: Literal["province", "district"] | None = None
    reason: (
        Literal[
            "unknown_value",
            "ambiguous_value",
            "unsupported_representation",
            "missing_context",
        ]
        | None
    ) = None
    code_system: str | None = None
    rule: str | None = None
    reference_version: str | None = None


class POIName(DataModel):
    value: str
    language: str | None = None
    name_type: str = "official"


class Address(DataModel):
    country: str | None = None
    province: str | None = None
    district: str | None = None
    neighborhood: str | None = None
    street: str | None = None
    house_number: str | None = None
    postal_code: str | None = None
    formatted: str | None = None
    components: list[AddressComponent] = Field(default_factory=list)
    resolutions: list[SemanticResolution] = Field(default_factory=list)


class ContactPoint(DataModel):
    contact_type: Literal["phone", "email", "website", "social", "fax"]
    value: str
    label: str | None = None


class SourceCategory(DataModel):
    """A category assigned by the original data source."""

    scheme: str
    label: str
    code: str | None = None
    path: list[str] = Field(default_factory=list)


class Geometry(DataModel):
    """GeoJSON geometry with support for point, line and area features."""

    type: Literal[
        "Point",
        "MultiPoint",
        "LineString",
        "MultiLineString",
        "Polygon",
        "MultiPolygon",
        "GeometryCollection",
    ]
    coordinates: list[Any] | None = None
    geometries: list[Geometry] | None = None

    @field_validator("coordinates")
    @classmethod
    def validate_geometry_coordinates(
        cls, value: list[Any] | None, info: Any
    ) -> list[Any] | None:
        geometry_type = info.data.get("type")

        if geometry_type == "GeometryCollection":
            if value is not None:
                raise ValueError(
                    "GeometryCollection must use geometries, not coordinates."
                )
        elif value is None:
            raise ValueError(f"{geometry_type} requires coordinates.")

        return value


class NormalizedRecord(DataModel):
    """One source-specific observation of a real-world place or geographic entity."""

    source_id: str
    capture_id: str
    source_record_id: str
    source_record_type: str | None = None

    names: list[POIName] = Field(default_factory=list)
    addresses: list[Address] = Field(default_factory=list)
    contacts: list[ContactPoint] = Field(default_factory=list)
    categories: list[SourceCategory] = Field(default_factory=list)
    geometry: Geometry | None = None

    source_updated_at: datetime | None = None
    retrieved_at: datetime

    source_attributes: dict[str, Any] = Field(default_factory=dict)
