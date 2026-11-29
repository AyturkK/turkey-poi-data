"""Completeness quality rules for normalized POI observations."""

from __future__ import annotations

from poi_normalization.models import Address, NormalizedRecord
from poi_quality.models import QualityContext, RuleResult, RuleStatus
from poi_quality.protocols import FunctionRule, QualityRule

_ADDRESS_TEXT_FIELDS = (
    "country",
    "province",
    "district",
    "neighborhood",
    "street",
    "house_number",
    "postal_code",
    "formatted",
)


def _has_address_content(address: Address) -> bool:
    for field_name in _ADDRESS_TEXT_FIELDS:
        value = getattr(address, field_name)
        if isinstance(value, str) and value.strip():
            return True
    return any(component.value.strip() for component in address.components)


def check_name_present(
    record: NormalizedRecord,
    context: QualityContext,
    *,
    missing_status: RuleStatus = "failed",
) -> RuleResult:
    """Check whether the record has at least one usable POI name."""
    del context
    usable_names = [name for name in record.names if name.value.strip()]
    if not usable_names:
        return RuleResult(
            rule_id="completeness.name_present",
            dimension="completeness",
            status=missing_status,
            message="Record has no usable POI name.",
            fields=["names"],
        )

    return RuleResult(
        rule_id="completeness.name_present",
        dimension="completeness",
        status="passed",
        message="Record contains at least one usable POI name.",
        fields=["names"],
        details={
            "name_count": len(usable_names),
            "name_types": sorted({name.name_type for name in usable_names}),
        },
    )


def check_geometry_present(
    record: NormalizedRecord,
    context: QualityContext,
    *,
    missing_status: RuleStatus = "failed",
) -> RuleResult:
    """Check whether the record has a geometry."""
    del context
    if record.geometry is None:
        return RuleResult(
            rule_id="completeness.geometry_present",
            dimension="completeness",
            status=missing_status,
            message="Record has no geometry.",
            fields=["geometry"],
        )

    return RuleResult(
        rule_id="completeness.geometry_present",
        dimension="completeness",
        status="passed",
        message="Record contains a geometry.",
        fields=["geometry"],
        details={"geometry_type": record.geometry.type},
    )


def check_category_present(
    record: NormalizedRecord,
    context: QualityContext,
    *,
    missing_status: RuleStatus = "warning",
) -> RuleResult:
    """Check whether the record has at least one source category."""
    del context
    usable_categories = [
        category
        for category in record.categories
        if category.label.strip() or (category.code and category.code.strip())
    ]
    if not usable_categories:
        return RuleResult(
            rule_id="completeness.category_present",
            dimension="completeness",
            status=missing_status,
            message="Record has no source category.",
            fields=["categories"],
        )

    return RuleResult(
        rule_id="completeness.category_present",
        dimension="completeness",
        status="passed",
        message="Record contains at least one source category.",
        fields=["categories"],
        details={"category_count": len(usable_categories)},
    )


def check_address_present(
    record: NormalizedRecord,
    context: QualityContext,
    *,
    missing_status: RuleStatus = "warning",
) -> RuleResult:
    """Check whether the record has at least one non-empty address."""
    del context
    populated_addresses = [
        address for address in record.addresses if _has_address_content(address)
    ]
    if not populated_addresses:
        return RuleResult(
            rule_id="completeness.address_present",
            dimension="completeness",
            status=missing_status,
            message="Record has no populated address information.",
            fields=["addresses"],
        )

    return RuleResult(
        rule_id="completeness.address_present",
        dimension="completeness",
        status="passed",
        message="Record contains populated address information.",
        fields=["addresses"],
        details={"address_count": len(populated_addresses)},
    )


def check_contact_present(
    record: NormalizedRecord,
    context: QualityContext,
    *,
    missing_status: RuleStatus = "warning",
) -> RuleResult:
    """Check whether the record has at least one usable contact point.

    Intended primarily for POI-type profiles (such as restaurants, hotels, or
    social facilities) where contact details are expected, rather than every
    geographic POI in general.
    """
    del context
    usable_contacts = [contact for contact in record.contacts if contact.value.strip()]
    if not usable_contacts:
        return RuleResult(
            rule_id="completeness.contact_present",
            dimension="completeness",
            status=missing_status,
            message="Record has no contact information.",
            fields=["contacts"],
        )

    return RuleResult(
        rule_id="completeness.contact_present",
        dimension="completeness",
        status="passed",
        message="Record contains at least one contact point.",
        fields=["contacts"],
        details={
            "contact_count": len(usable_contacts),
            "contact_types": sorted({c.contact_type for c in usable_contacts}),
        },
    )


DEFAULT_COMPLETENESS_RULES: tuple[QualityRule, ...] = (
    FunctionRule("completeness.name_present", "completeness", check_name_present),
    FunctionRule("completeness.geometry_present", "completeness", check_geometry_present),
    FunctionRule("completeness.category_present", "completeness", check_category_present),
    FunctionRule("completeness.address_present", "completeness", check_address_present),
)
