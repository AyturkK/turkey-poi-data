"""Built-in POI quality rules organized by quality dimension."""

from poi_quality.rules.completeness import (
    DEFAULT_COMPLETENESS_RULES,
    check_address_present,
    check_category_present,
    check_contact_present,
    check_geometry_present,
    check_name_present,
)
from poi_quality.rules.consistency import (
    DEFAULT_CONSISTENCY_RULES,
    check_address_internal_consistency,
    check_address_postcode_province_consistency,
    check_address_semantic_resolutions,
    check_timestamps_consistency,
)
from poi_quality.rules.timeliness import (
    DEFAULT_TIMELINESS_RULES,
    check_retrieval_freshness,
    check_source_freshness,
    check_source_updated_present,
)
from poi_quality.rules.validity import (
    DEFAULT_VALIDITY_RULES,
    check_addresses_validity,
    check_contacts_validity,
    check_geometry_expected_bounds,
    check_geometry_validity,
    check_timestamps_validity,
)

__all__ = [
    "DEFAULT_COMPLETENESS_RULES",
    "DEFAULT_CONSISTENCY_RULES",
    "DEFAULT_TIMELINESS_RULES",
    "DEFAULT_VALIDITY_RULES",
    "check_address_internal_consistency",
    "check_address_postcode_province_consistency",
    "check_address_present",
    "check_address_semantic_resolutions",
    "check_addresses_validity",
    "check_category_present",
    "check_contact_present",
    "check_contacts_validity",
    "check_geometry_expected_bounds",
    "check_geometry_present",
    "check_geometry_validity",
    "check_name_present",
    "check_retrieval_freshness",
    "check_source_freshness",
    "check_source_updated_present",
    "check_timestamps_consistency",
    "check_timestamps_validity",
]
