from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AlternateName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    value: Annotated[str, Field(min_length=1)]
    kind: Literal["official", "local", "former", "short"] | None = None
    language: str | None = None


class ContactPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    contact_type: Literal[
        "phone",
        "email",
        "website",
        "social",
        "fax",
    ]
    value: Annotated[str, Field(min_length=1)]
    label: str | None = None


class POIAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # 1. Names
    name: str | None = None
    alt_names: list[AlternateName] = Field(default_factory=list)

    # 2. Location and administrative divisions
    latitude: float | None = None
    longitude: float | None = None

    province: str | None = None
    district: str | None = None
    locality: str | None = None
    address: str | None = None

    # 3. Contacts
    contacts: list[ContactPoint] = Field(default_factory=list)

    # 4. Status, categories and description
    status: (
        Literal[
            "active",
            "inactive",
            "application",
            "candidate",
        ]
        | None
    ) = None

    categories: list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    description: str | None = None

    # 5. External identifiers Currently not implemented
    #external_ids: dict[str, str] = Field(default_factory=dict)

    # 6. Source-specific attributes
    source_attributes: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_coordinates(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError(
                "latitude and longitude must either both be set or both be None"
            )

        if self.latitude is not None and self.longitude is not None:
            if not -90 <= self.latitude <= 90:
                raise ValueError("latitude must be between -90 and 90")

            if not -180 <= self.longitude <= 180:
                raise ValueError("longitude must be between -180 and 180")

        return self
