"""Layer 4 semantic normalization resolvers, profiles, and registry."""

from poi_normalization.semantic.profiles import (
    TURKEY_SCOPED_SOURCE_IDS,
    OSMSemanticProfile,
    OvertureSemanticProfile,
    SemanticProfile,
    apply_semantic_normalization,
    get_semantic_profile,
    register_semantic_profile,
)
from poi_normalization.semantic.resolvers import (
    ISO_3166_2_TR_SYSTEM,
    PLATE_CODE_SYSTEM,
    TURKEY_ADMIN_NAME_SYSTEM,
    get_provinces_for_district,
    resolve_district_by_name,
    resolve_province_by_iso_code,
    resolve_province_by_name,
    resolve_province_by_plate_code,
)

__all__ = [
    "ISO_3166_2_TR_SYSTEM",
    "PLATE_CODE_SYSTEM",
    "TURKEY_ADMIN_NAME_SYSTEM",
    "TURKEY_SCOPED_SOURCE_IDS",
    "OSMSemanticProfile",
    "OvertureSemanticProfile",
    "SemanticProfile",
    "apply_semantic_normalization",
    "get_provinces_for_district",
    "get_semantic_profile",
    "register_semantic_profile",
    "resolve_district_by_name",
    "resolve_province_by_iso_code",
    "resolve_province_by_name",
    "resolve_province_by_plate_code",
]
