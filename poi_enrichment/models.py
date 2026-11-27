"""Schemas for structured POI enrichment results."""

from typing import Literal

from pydantic import BaseModel, Field


class EvidenceClaim(BaseModel):
    field: str = Field(description="The enriched field supported by this evidence.")
    value: str
    evidence: str = Field(description="A short explanation grounded in the source.")
    source_urls: list[str]


class EnrichmentResult(BaseModel):
    match_status: Literal["confirmed", "possible", "ambiguous", "not_found"]
    current_name: str | None = None
    name_change_status: Literal["changed", "unchanged", "uncertain", "unknown"]
    official_website: str | None = None
    menu_url: str | None = None
    menu_status: Literal["found", "not_found", "unavailable", "unclear"]
    food_focus: list[str] = Field(default_factory=list)
    menu_items: list[str] = Field(default_factory=list)
    evidence: list[EvidenceClaim] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
