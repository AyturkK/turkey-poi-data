"""Internal consistency quality rules for normalized POI observations."""

from __future__ import annotations

import re
from datetime import timezone
from typing import Literal

from poi_normalization.models import Address, NormalizedRecord
from poi_normalization.normalizers.values import normalize_lookup_key
from poi_normalization.reference_data.turkey_admin_units import TURKEY_PROVINCE_CODES
from poi_normalization.semantic.resolvers import (
    get_provinces_for_district,
    resolve_district_by_name,
    resolve_province_by_iso_code,
    resolve_province_by_name,
    resolve_province_by_plate_code,
)
from poi_quality.models import QualityContext, RuleResult
from poi_quality.protocols import FunctionRule, QualityRule

CountryClassification = Literal["turkey", "foreign", "unknown", "missing"]

_TR_POSTAL_CODE_PATTERN = re.compile(r"^[0-9]{5}$")
_TURKEY_PUNCTUATED_ABBR_PATTERN = re.compile(r"^t\.\s*c\.?$")

_TURKEY_COUNTRY_KEYS = frozenset(
    {
        "tr",
        "tur",
        "792",
        "turkey",
        "turkiye",
        "turkiye cumhuriyeti",
        "republic of turkey",
        "republic of turkiye",
        "turkei",
        "turquie",
        "turquia",
        "turchia",
        "turkije",
        "turcja",
    }
)

# Official ISO 3166-1 alpha-2 codes excluding "tr" (Türkiye).
# Non-ISO 2-letter strings (e.g. "xx", "zz", "ab") are intentionally excluded
# so unknown/placeholder codes classify as "unknown" rather than "foreign".
_FOREIGN_ISO_ALPHA2_CODES = frozenset(
    {
        "ad", "ae", "af", "ag", "ai", "al", "am", "ao", "aq", "ar", "as", "at", "au", "aw", "ax", "az",
        "ba", "bb", "bd", "be", "bf", "bg", "bh", "bi", "bj", "bl", "bm", "bn", "bo", "bq", "br", "bs", "bt", "bv", "bw", "by", "bz",
        "ca", "cc", "cd", "cf", "cg", "ch", "ci", "ck", "cl", "cm", "cn", "co", "cr", "cu", "cv", "cw", "cx", "cy", "cz",
        "de", "dj", "dk", "dm", "do", "dz", "ec", "ee", "eg", "eh", "er", "es", "et", "fi", "fj", "fk", "fm", "fo", "fr",
        "ga", "gb", "gd", "ge", "gf", "gg", "gh", "gi", "gl", "gm", "gn", "gp", "gq", "gr", "gs", "gt", "gu", "gw", "gy",
        "hk", "hm", "hn", "hr", "ht", "hu", "id", "ie", "il", "im", "in", "io", "iq", "ir", "is", "it", "je", "jm", "jo", "jp",
        "ke", "kg", "kh", "ki", "km", "kn", "kp", "kr", "kw", "ky", "kz", "la", "lb", "lc", "li", "lk", "lr", "ls", "lt", "lu", "lv", "ly",
        "ma", "mc", "md", "me", "mf", "mg", "mh", "mk", "ml", "mm", "mn", "mo", "mp", "mq", "mr", "ms", "mt", "mu", "mv", "mw", "mx", "my", "mz",
        "na", "nc", "ne", "nf", "ng", "ni", "nl", "no", "np", "nr", "nu", "nz", "om",
        "pa", "pe", "pf", "pg", "ph", "pk", "pl", "pm", "pn", "pr", "ps", "pt", "pw", "py", "qa", "re", "ro", "rs", "ru", "rw",
        "sa", "sb", "sc", "sd", "se", "sg", "sh", "si", "sj", "sk", "sl", "sm", "sn", "so", "sr", "ss", "st", "sv", "sx", "sy", "sz",
        "tc", "td", "tf", "tg", "th", "tj", "tk", "tl", "tm", "tn", "to", "tt", "tv", "tw", "tz",
        "ua", "ug", "um", "us", "uy", "uz", "va", "vc", "ve", "vg", "vi", "vn", "vu", "wf", "ws", "ye", "yt", "za", "zm", "zw",
    }
)

# Common foreign ISO alpha-3 codes and spelled-out country names (focusing on
# neighbors and frequently encountered datasets without an external dependency).
_FOREIGN_COUNTRY_KEYS = frozenset(
    {
        "uk",
        "arm",
        "armenia",
        "aus",
        "australia",
        "aut",
        "austria",
        "aze",
        "azerbaijan",
        "bel",
        "belgium",
        "bgr",
        "bulgaria",
        "bra",
        "brazil",
        "can",
        "canada",
        "che",
        "switzerland",
        "chn",
        "china",
        "cyp",
        "cyprus",
        "deu",
        "germany",
        "deutschland",
        "dnk",
        "denmark",
        "esp",
        "spain",
        "fin",
        "finland",
        "fra",
        "france",
        "gbr",
        "united kingdom",
        "great britain",
        "geo",
        "georgia",
        "grc",
        "greece",
        "hellas",
        "ind",
        "india",
        "irn",
        "iran",
        "irq",
        "iraq",
        "ita",
        "italy",
        "jpn",
        "japan",
        "kor",
        "south korea",
        "mex",
        "mexico",
        "nld",
        "netherlands",
        "nor",
        "norway",
        "pol",
        "poland",
        "prt",
        "portugal",
        "rou",
        "romania",
        "rus",
        "russia",
        "swe",
        "sweden",
        "syr",
        "syria",
        "ukr",
        "ukraine",
        "usa",
        "united states",
        "united states of america",
    }
)


def _classify_country(country: str | None) -> CountryClassification:
    """Classify a raw country value as Türkiye, explicitly foreign, unknown, or missing."""
    if country is None:
        return "missing"

    raw_key = normalize_lookup_key(country)
    if not raw_key:
        return "missing"

    # Distinguish the punctuated Turkish abbreviation ("T.C.", "T.C") before
    # stripping dots so ISO 3166-1 alpha-2 "TC" (Turks and Caicos Islands)
    # remains classified as foreign.
    if _TURKEY_PUNCTUATED_ABBR_PATTERN.fullmatch(raw_key):
        return "turkey"

    key = " ".join(raw_key.replace(".", "").split())
    if not key:
        return "missing"

    if key in _TURKEY_COUNTRY_KEYS:
        return "turkey"

    if key in _FOREIGN_ISO_ALPHA2_CODES or key in _FOREIGN_COUNTRY_KEYS:
        return "foreign"

    return "unknown"


def _is_explicitly_foreign(country: str | None) -> bool:
    return _classify_country(country) == "foreign"


def _values_equivalent(left: str, right: str) -> bool:
    """Compare two administrative values via the project's Turkish-aware lookup key."""
    left_key = normalize_lookup_key(left)
    right_key = normalize_lookup_key(right)
    if not left_key or not right_key:
        return False
    return left_key == right_key


def _resolve_component_province_candidate(source_field: str, value: str) -> str | None:
    """Resolve an administrative component to a canonical province when verifiable."""
    if source_field == "region":
        for resolver in (
            resolve_province_by_iso_code,
            resolve_province_by_plate_code,
            resolve_province_by_name,
        ):
            res = resolver(value)
            if res.status == "resolved":
                return res.resolved_value
        return None

    if source_field in {"addr:province", "addr:city", "locality"}:
        res = resolve_province_by_name(value)
        if res.status == "resolved":
            return res.resolved_value
    return None


def _resolve_component_district_provinces(
    source_field: str, value: str
) -> tuple[str | None, tuple[str, ...]]:
    """Return (unique_district_name_or_None, valid_parent_provinces) for a component."""
    if source_field not in {"locality", "addr:district", "addr:city"}:
        return None, ()
    provinces = get_provinces_for_district(value)
    if not provinces:
        return None, ()
    res = resolve_district_by_name(value)
    unique_name = res.resolved_value if res.status == "resolved" else None
    return unique_name, provinces


def _check_single_address_contradictions(
    address: Address,
    index: int,
) -> tuple[bool, list[str], list[str]]:
    """Return (was_applicable, issues, affected_fields) for one address."""
    if _is_explicitly_foreign(address.country):
        return False, [], []

    prefix = f"addresses[{index}]"
    resolved_provinces: set[str] = set()
    resolved_unique_districts: set[str] = set()
    district_province_constraints: list[tuple[str, str, tuple[str, ...]]] = []
    evidence_count = 0

    if address.province is not None:
        prov_res = resolve_province_by_name(address.province)
        if prov_res.status == "resolved" and prov_res.resolved_value is not None:
            resolved_provinces.add(prov_res.resolved_value)
            evidence_count += 1

    if address.district is not None:
        provs = get_provinces_for_district(address.district)
        if provs:
            evidence_count += 1
            district_province_constraints.append(
                (f"{prefix}.district", address.district, provs)
            )
            dist_res = resolve_district_by_name(address.district)
            if dist_res.status == "resolved" and dist_res.resolved_value is not None:
                resolved_unique_districts.add(dist_res.resolved_value)

    for comp_idx, component in enumerate(address.components):
        comp_path = f"{prefix}.components[{comp_idx}]"
        prov_candidate = _resolve_component_province_candidate(
            component.source_field, component.value
        )
        if prov_candidate is not None:
            resolved_provinces.add(prov_candidate)
            evidence_count += 1

        unique_dist, dist_provs = _resolve_component_district_provinces(
            component.source_field, component.value
        )
        if dist_provs:
            evidence_count += 1
            district_province_constraints.append(
                (comp_path, component.value, dist_provs)
            )
            if unique_dist is not None:
                resolved_unique_districts.add(unique_dist)

    if evidence_count < 2:
        return False, [], []

    issues: list[str] = []
    fields: list[str] = []

    if len(resolved_provinces) > 1:
        issues.append(
            f"{prefix} contains conflicting provinces: {sorted(resolved_provinces)}."
        )
        fields.append(prefix)

    if len(resolved_unique_districts) > 1:
        issues.append(
            f"{prefix} contains conflicting districts: {sorted(resolved_unique_districts)}."
        )
        fields.append(prefix)

    if len(resolved_provinces) == 1:
        sole_province = next(iter(resolved_provinces))
        for field_path, dist_value, valid_provinces in district_province_constraints:
            if sole_province not in valid_provinces:
                issues.append(
                    f"{field_path} ({dist_value!r}) does not belong to province "
                    f"{sole_province!r} (valid provinces: {list(valid_provinces)})."
                )
                fields.append(field_path)

    return True, issues, fields


def check_address_internal_consistency(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Detect verifiable contradictions across fields and components within an address.

    Ambiguous or unrecognized values alone are never flagged as contradictions.
    """
    del context
    if not record.addresses:
        return RuleResult(
            rule_id="consistency.address_internal",
            dimension="consistency",
            status="not_applicable",
            message="Record has no addresses; internal address consistency is not applicable.",
            fields=["addresses"],
        )

    any_applicable = False
    all_issues: list[str] = []
    affected_fields: list[str] = []

    for index, address in enumerate(record.addresses):
        applicable, issues, fields = _check_single_address_contradictions(address, index)
        if applicable:
            any_applicable = True
            all_issues.extend(issues)
            affected_fields.extend(fields)

    if not any_applicable:
        return RuleResult(
            rule_id="consistency.address_internal",
            dimension="consistency",
            status="not_applicable",
            message="No address has multiple verifiable administrative values to cross-check.",
            fields=["addresses"],
        )

    if all_issues:
        return RuleResult(
            rule_id="consistency.address_internal",
            dimension="consistency",
            status="failed",
            message=f"{len(all_issues)} internal address contradiction(s) detected.",
            fields=affected_fields,
            details={"issues": all_issues},
        )

    return RuleResult(
        rule_id="consistency.address_internal",
        dimension="consistency",
        status="passed",
        message="All verifiable administrative values within addresses are mutually consistent.",
        fields=["addresses"],
    )


def check_address_semantic_resolutions(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check consistency between Address fields and their SemanticResolution records.

    Distinguishes true field-vs-resolution contradictions (``failed``) from
    unresolved or ambiguous semantic values (``warning``).
    """
    del context
    all_resolutions = [
        (addr_idx, address, res_idx, resolution)
        for addr_idx, address in enumerate(record.addresses)
        for res_idx, resolution in enumerate(address.resolutions)
    ]
    if not all_resolutions:
        return RuleResult(
            rule_id="consistency.address_semantic_resolutions",
            dimension="consistency",
            status="not_applicable",
            message="Record has no semantic resolutions to check.",
            fields=["addresses"],
        )

    failures: list[str] = []
    warnings: list[str] = []
    affected_fields: list[str] = []

    for addr_idx, address, res_idx, resolution in all_resolutions:
        res_path = f"addresses[{addr_idx}].resolutions[{res_idx}]"
        if resolution.status == "resolved" and resolution.resolved_value is not None:
            if (
                resolution.concept_type == "province"
                and address.province is not None
                and not _values_equivalent(resolution.resolved_value, address.province)
            ):
                failures.append(
                    f"{res_path} resolved province to {resolution.resolved_value!r}, "
                    f"which disagrees with addresses[{addr_idx}].province "
                    f"({address.province!r})."
                )
                affected_fields.append(res_path)
            elif (
                resolution.concept_type == "district"
                and address.district is not None
                and not _values_equivalent(resolution.resolved_value, address.district)
            ):
                failures.append(
                    f"{res_path} resolved district to {resolution.resolved_value!r}, "
                    f"which disagrees with addresses[{addr_idx}].district "
                    f"({address.district!r})."
                )
                affected_fields.append(res_path)
        elif resolution.status != "resolved":
            warnings.append(
                f"{res_path} ({resolution.source_field}={resolution.original_value!r}) "
                f"is unresolved (reason={resolution.reason!r})."
            )
            affected_fields.append(res_path)

    if failures:
        return RuleResult(
            rule_id="consistency.address_semantic_resolutions",
            dimension="consistency",
            status="failed",
            message=f"{len(failures)} contradiction(s) between Address fields and semantic resolutions.",
            fields=affected_fields,
            details={"failures": failures, "warnings": warnings},
        )

    if warnings:
        return RuleResult(
            rule_id="consistency.address_semantic_resolutions",
            dimension="consistency",
            status="warning",
            message=(
                f"{len(warnings)} semantic resolution(s) remain unresolved or ambiguous "
                "(not classified as a contradiction)."
            ),
            fields=affected_fields,
            details={"warnings": warnings},
        )

    return RuleResult(
        rule_id="consistency.address_semantic_resolutions",
        dimension="consistency",
        status="passed",
        message="All semantic resolutions are resolved and consistent with address fields.",
        fields=["addresses"],
        details={"resolution_count": len(all_resolutions)},
    )


def check_address_postcode_province_consistency(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Check whether a 5-digit Turkish postal code prefix matches the resolved province."""
    del context
    if not record.addresses:
        return RuleResult(
            rule_id="consistency.address_postcode_province",
            dimension="consistency",
            status="not_applicable",
            message="Record has no addresses; postcode-province check is not applicable.",
            fields=["addresses"],
        )

    checked = 0
    mismatches: list[str] = []
    affected_fields: list[str] = []

    for index, address in enumerate(record.addresses):
        if _is_explicitly_foreign(address.country):
            continue
        if address.postal_code is None or address.province is None:
            continue
        postcode = address.postal_code.strip()
        if not _TR_POSTAL_CODE_PATTERN.fullmatch(postcode):
            continue
        expected_province = TURKEY_PROVINCE_CODES.get(postcode[:2])
        prov_res = resolve_province_by_name(address.province)
        if expected_province is None or prov_res.status != "resolved":
            continue

        checked += 1
        if prov_res.resolved_value != expected_province:
            mismatches.append(
                f"addresses[{index}] postal_code {postcode!r} implies {expected_province!r}, "
                f"but province is {prov_res.resolved_value!r}."
            )
            affected_fields.extend(
                [f"addresses[{index}].postal_code", f"addresses[{index}].province"]
            )

    if checked == 0:
        return RuleResult(
            rule_id="consistency.address_postcode_province",
            dimension="consistency",
            status="not_applicable",
            message="No address has both a 5-digit TR postal code and a resolved province.",
            fields=["addresses"],
        )

    if mismatches:
        return RuleResult(
            rule_id="consistency.address_postcode_province",
            dimension="consistency",
            status="warning",
            message=f"{len(mismatches)} postal-code vs province mismatch(es) detected.",
            fields=affected_fields,
            details={"mismatches": mismatches},
        )

    return RuleResult(
        rule_id="consistency.address_postcode_province",
        dimension="consistency",
        status="passed",
        message="Postal code prefixes are consistent with resolved provinces.",
        fields=["addresses"],
        details={"checked_count": checked},
    )


def check_timestamps_consistency(
    record: NormalizedRecord,
    context: QualityContext,
) -> RuleResult:
    """Verify that source_updated_at does not occur after retrieved_at."""
    del context
    if record.source_updated_at is None:
        return RuleResult(
            rule_id="consistency.timestamps_order",
            dimension="consistency",
            status="not_applicable",
            message="source_updated_at is absent; timestamp ordering check is not applicable.",
            fields=["source_updated_at", "retrieved_at"],
        )

    if (record.source_updated_at.tzinfo is None) != (record.retrieved_at.tzinfo is None):
        return RuleResult(
            rule_id="consistency.timestamps_order",
            dimension="consistency",
            status="warning",
            message="Cannot reliably compare timezone-aware and timezone-naive timestamps.",
            fields=["source_updated_at", "retrieved_at"],
        )

    updated = (
        record.source_updated_at.astimezone(timezone.utc)
        if record.source_updated_at.tzinfo is not None
        else record.source_updated_at
    )
    retrieved = (
        record.retrieved_at.astimezone(timezone.utc)
        if record.retrieved_at.tzinfo is not None
        else record.retrieved_at
    )

    if updated > retrieved:
        return RuleResult(
            rule_id="consistency.timestamps_order",
            dimension="consistency",
            status="failed",
            message="source_updated_at is later than retrieved_at.",
            fields=["source_updated_at", "retrieved_at"],
            details={
                "source_updated_at": record.source_updated_at.isoformat(),
                "retrieved_at": record.retrieved_at.isoformat(),
            },
        )

    return RuleResult(
        rule_id="consistency.timestamps_order",
        dimension="consistency",
        status="passed",
        message="source_updated_at precedes or equals retrieved_at.",
        fields=["source_updated_at", "retrieved_at"],
    )


DEFAULT_CONSISTENCY_RULES: tuple[QualityRule, ...] = (
    FunctionRule(
        "consistency.address_internal",
        "consistency",
        check_address_internal_consistency,
    ),
    FunctionRule(
        "consistency.address_semantic_resolutions",
        "consistency",
        check_address_semantic_resolutions,
    ),
    FunctionRule(
        "consistency.address_postcode_province",
        "consistency",
        check_address_postcode_province_consistency,
    ),
    FunctionRule(
        "consistency.timestamps_order",
        "consistency",
        check_timestamps_consistency,
    ),
)
