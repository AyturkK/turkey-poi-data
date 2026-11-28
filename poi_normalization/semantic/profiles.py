"""Source-specific semantic normalization profiles and profile registry.

Profiles interpret source-specific address fields and dispatch to the
source-independent resolvers in :mod:`poi_normalization.semantic.resolvers`.
"""

from __future__ import annotations

import re
from typing import Protocol

from poi_normalization.models import (
    Address,
    AddressComponent,
    NormalizedRecord,
    SemanticResolution,
)
from poi_normalization.normalizers.values import (
    normalize_lookup_key,
    normalize_whitespace,
)
from poi_normalization.reference_data.turkey_admin_units import TURKEY_ADMIN_METADATA
from poi_normalization.semantic.resolvers import (
    get_provinces_for_district,
    resolve_district_by_name,
    resolve_province_by_iso_code,
    resolve_province_by_name,
    resolve_province_by_plate_code,
)

_TURKEY_COUNTRY_KEYS = frozenset({"tr", "turkey", "turkiye"})
_ISO_3166_2_TR_SHAPE = re.compile(r"^[Tt][Rr]-[0-9]{2}$")
_ISO_SUBDIVISION_CODE_SHAPE = re.compile(r"^[A-Za-z]{2}-[A-Za-z0-9]{1,3}$")
_PLATE_CODE_SHAPE = re.compile(r"^[0-9]{2}$")
_NUMERIC_CODE_SHAPE = re.compile(r"^[0-9]+$")

# Sources whose capture scope is explicitly restricted to Türkiye in
# data/source_registry.json (coverage = Türkiye). Generic/unscoped sources
# (e.g. "osm", "overture") are NOT included and require explicit country context.
TURKEY_SCOPED_SOURCE_IDS: frozenset[str] = frozenset(
    {
        "osm_geofabrik_turkey",
        "overture_places_turkey",
    }
)


class SemanticProfile(Protocol):
    """Interpret source-specific address fields into canonical administrative units."""

    def normalize_address(self, address: Address, *, source_id: str) -> Address:
        ...


def _has_turkey_context(country: str | None, *, source_id: str) -> bool:
    """Return True only when Türkiye context is explicitly established.

    - An explicit country value on the address always takes precedence:
      Türkiye values return True; foreign country values return False even for
      Türkiye-scoped captures (e.g. border POIs in OSM).
    - When ``country`` is missing or blank, returns True only if ``source_id``
      is explicitly known to be Türkiye-scoped.
    """
    if country is not None:
        key = normalize_lookup_key(country)
        if key:
            return key in _TURKEY_COUNTRY_KEYS

    return source_id in TURKEY_SCOPED_SOURCE_IDS


def _with_provenance(
    resolution: SemanticResolution,
    *,
    source_id: str,
    source_field: str,
    rule: str,
) -> SemanticResolution:
    return resolution.model_copy(
        update={
            "source_id": source_id,
            "source_field": source_field,
            "rule": rule,
        }
    )


def _reference_version() -> str:
    return str(TURKEY_ADMIN_METADATA["dataset_version"])


def _mark_ambiguous(resolution: SemanticResolution) -> SemanticResolution:
    return resolution.model_copy(
        update={
            "status": "unresolved",
            "resolved_value": None,
            "reason": "ambiguous_value",
        }
    )


def _partition_resolutions(
    resolutions: list[SemanticResolution],
    *,
    managed_prefix: str,
) -> tuple[list[SemanticResolution], list[SemanticResolution]]:
    """Split existing resolutions into (preserved_external, previous_managed)."""
    external: list[SemanticResolution] = []
    managed: list[SemanticResolution] = []
    for res in resolutions:
        if res.rule is not None and res.rule.startswith(managed_prefix):
            managed.append(res)
        else:
            external.append(res.model_copy())
    return external, managed


def _carry_original_value(
    fresh: SemanticResolution,
    previous_managed: list[SemanticResolution],
) -> SemanticResolution:
    """Preserve earlier ``original_value`` when re-evaluating an already-canonical field.

    Only applies when the fresh resolution succeeded with the same resolved value
    as a prior managed resolution for the same ``(source_id, source_field, rule)``
    and the current input equals that previously resolved canonical value.
    """
    if fresh.status != "resolved" or fresh.resolved_value is None:
        return fresh

    for prev in previous_managed:
        if (
            prev.status == "resolved"
            and prev.source_id == fresh.source_id
            and prev.source_field == fresh.source_field
            and prev.rule == fresh.rule
            and prev.resolved_value == fresh.original_value == fresh.resolved_value
        ):
            return fresh.model_copy(update={"original_value": prev.original_value})

    return fresh


class OvertureSemanticProfile:
    """Semantic normalization profile for Overture Places Türkiye addresses.

    Observed representations verified on ``data/raw/sources/overture/2026-11-18.0/
    places_tr.parquet`` (field ``addresses[1].region``; reproducible via
    ``scripts/verify_overture_region_codes.py``):
    - ``region``: ISO 3166-2:TR codes (e.g. ``TR-35``; official Overture
      ``RegionCode`` schema), bare two-digit Türkiye plate/subdivision codes
      from upstream ``meta`` records (11,596 rows across 10 codes ``01``–``42``
      including ``35``, with 10,933 / 10,962 [99.74%] matching the 5-digit
      Turkish postcode prefix), and Turkish province names (e.g. ``İZMİR``).
    - ``locality``: district names (e.g. ``Çeşme``) or province names (e.g.
      ``IZMIR``).

    Unverified code formats (such as single-digit numbers ``6``, three-digit
    numbers ``035``, or foreign ISO prefixes ``DE-35``) are classified as
    ``unsupported_representation`` and preserved in raw components.
    """

    _MANAGED_RULE_PREFIX = "overture."

    def normalize_address(self, address: Address, *, source_id: str) -> Address:
        external_resolutions, _ = _partition_resolutions(
            address.resolutions,
            managed_prefix=self._MANAGED_RULE_PREFIX,
        )
        managed_resolutions: list[SemanticResolution] = []

        if not _has_turkey_context(address.country, source_id=source_id):
            for component in address.components:
                managed_resolutions.append(
                    SemanticResolution(
                        status="unresolved",
                        source_id=source_id,
                        source_field=component.source_field,
                        original_value=component.value,
                        reason="missing_context",
                        rule="overture.country_context",
                        reference_version=_reference_version(),
                    )
                )
            return address.model_copy(
                update={
                    "components": [c.model_copy() for c in address.components],
                    "resolutions": external_resolutions + managed_resolutions,
                }
            )

        # Evaluate every component independently first so conflicts across
        # multiple components (including duplicate source_field entries) are
        # detected before committing canonical province/district values.
        region_indices: list[int] = []
        locality_indices: list[int] = []

        # Pass 1: evaluate `region` components (order preserved via managed_resolutions).
        for component in address.components:
            if component.source_field == "region":
                res = self._resolve_region(component.value, source_id=source_id)
                region_indices.append(len(managed_resolutions))
                managed_resolutions.append(res)
            elif component.source_field == "locality":
                # Placeholder evaluated once province consensus from `region` is known.
                locality_indices.append(len(managed_resolutions))
                managed_resolutions.append(
                    SemanticResolution(
                        status="unresolved",
                        source_id=source_id,
                        source_field="locality",
                        original_value=component.value,
                        reason="unknown_value",
                        rule="overture.locality.pending",
                        reference_version=_reference_version(),
                    )
                )
            else:
                managed_resolutions.append(
                    SemanticResolution(
                        status="unresolved",
                        source_id=source_id,
                        source_field=component.source_field,
                        original_value=component.value,
                        reason="unsupported_representation",
                        rule="overture.unknown_field",
                        reference_version=_reference_version(),
                    )
                )

        # Determine province consensus from `region` components.
        region_resolved_indices = [
            idx
            for idx in region_indices
            if managed_resolutions[idx].status == "resolved"
        ]
        region_provinces = {
            managed_resolutions[idx].resolved_value for idx in region_resolved_indices
        }

        province_conflict = len(region_provinces) > 1
        candidate_province: str | None = (
            next(iter(region_provinces)) if len(region_provinces) == 1 else None
        )

        # Pass 2: evaluate `locality` components using candidate_province (if unambiguous).
        locality_components = [
            c for c in address.components if c.source_field == "locality"
        ]
        province_indices = list(region_resolved_indices)
        district_indices: list[int] = []

        for idx, component in zip(locality_indices, locality_components, strict=True):
            res = self._resolve_locality(
                component.value,
                source_id=source_id,
                current_province=candidate_province,
            )
            managed_resolutions[idx] = res

            if res.status == "resolved":
                if res.concept_type == "province":
                    province_indices.append(idx)
                elif res.concept_type == "district":
                    district_indices.append(idx)
            elif (
                candidate_province is not None
                and res.concept_type == "district"
                and res.reason == "unknown_value"
            ):
                # Check whether `locality` is a valid Turkish district that only
                # exists in province(s) OTHER than `candidate_province`.
                valid_provinces = get_provinces_for_district(component.value)
                if valid_provinces and candidate_province not in valid_provinces:
                    province_conflict = True
                    managed_resolutions[idx] = _mark_ambiguous(res)

        # Check province consensus across `region` and province-valued `locality`.
        all_provinces = {
            managed_resolutions[idx].resolved_value
            for idx in province_indices
            if managed_resolutions[idx].status == "resolved"
        }
        if province_conflict or len(all_provinces) > 1:
            for idx in province_indices:
                managed_resolutions[idx] = _mark_ambiguous(managed_resolutions[idx])
            final_province = None
        elif len(all_provinces) == 1:
            final_province = next(iter(all_provinces))
        else:
            final_province = None

        # Check district consensus across `locality` components.
        all_districts = {
            managed_resolutions[idx].resolved_value
            for idx in district_indices
            if managed_resolutions[idx].status == "resolved"
        }
        if province_conflict or len(all_districts) > 1:
            for idx in district_indices:
                managed_resolutions[idx] = _mark_ambiguous(managed_resolutions[idx])
            final_district = None
        elif len(all_districts) == 1:
            final_district = next(iter(all_districts))
        else:
            final_district = None

        return address.model_copy(
            update={
                "province": final_province,
                "district": final_district,
                "components": [c.model_copy() for c in address.components],
                "resolutions": external_resolutions + managed_resolutions,
            }
        )

    @staticmethod
    def _resolve_region(value: str, *, source_id: str) -> SemanticResolution:
        cleaned = normalize_whitespace(value)

        if _ISO_3166_2_TR_SHAPE.fullmatch(cleaned) or _ISO_SUBDIVISION_CODE_SHAPE.fullmatch(
            cleaned
        ):
            raw_res = resolve_province_by_iso_code(value)
            return _with_provenance(
                raw_res,
                source_id=source_id,
                source_field="region",
                rule="overture.region.iso_3166_2",
            )

        if _PLATE_CODE_SHAPE.fullmatch(cleaned) or _NUMERIC_CODE_SHAPE.fullmatch(
            cleaned
        ):
            raw_res = resolve_province_by_plate_code(value)
            return _with_provenance(
                raw_res,
                source_id=source_id,
                source_field="region",
                rule="overture.region.plate_code",
            )

        raw_res = resolve_province_by_name(value)
        return _with_provenance(
            raw_res,
            source_id=source_id,
            source_field="region",
            rule="overture.region.province_name",
        )

    @staticmethod
    def _resolve_locality(
        value: str,
        *,
        source_id: str,
        current_province: str | None,
    ) -> SemanticResolution:
        district_res = resolve_district_by_name(value, province=current_province)
        province_res = resolve_province_by_name(value)

        district_ok = district_res.status == "resolved"
        province_ok = province_res.status == "resolved"

        # If both district and province interpretations resolve, keep ambiguous.
        if district_ok and province_ok:
            return SemanticResolution(
                status="unresolved",
                source_id=source_id,
                source_field="locality",
                original_value=value,
                reason="ambiguous_value",
                code_system=district_res.code_system,
                rule="overture.locality.ambiguous",
                reference_version=district_res.reference_version,
            )

        # Prefer whichever interpretation resolved unambiguously.
        if district_ok:
            return _with_provenance(
                district_res,
                source_id=source_id,
                source_field="locality",
                rule="overture.locality.district_name",
            )

        if province_ok:
            return _with_provenance(
                province_res,
                source_id=source_id,
                source_field="locality",
                rule="overture.locality.province_name",
            )

        # Neither resolved: preserve ambiguity reason if either candidate was ambiguous.
        if district_res.reason == "ambiguous_value":
            return _with_provenance(
                district_res,
                source_id=source_id,
                source_field="locality",
                rule="overture.locality.district_name",
            )

        if province_res.reason == "ambiguous_value":
            return _with_provenance(
                province_res,
                source_id=source_id,
                source_field="locality",
                rule="overture.locality.province_name",
            )

        return _with_provenance(
            district_res,
            source_id=source_id,
            source_field="locality",
            rule="overture.locality.district_name",
        )


class OSMSemanticProfile:
    """Semantic normalization profile for OpenStreetMap Türkiye addresses.

    Observed representations verified in ``turkey-latest.osm.pbf``:
    - ``addr:province`` carries Turkish province name variants (e.g. ``HATAY``).
    - ``addr:city`` carries either a province name (most common) or a district name.
    - ``addr:district`` carries Turkish district name variants (e.g. ``Tuzla``,
      ``Merkez``).
    """

    _MANAGED_RULE_PREFIX = "osm."

    def normalize_address(self, address: Address, *, source_id: str) -> Address:
        external_resolutions, previous_managed = _partition_resolutions(
            address.resolutions,
            managed_prefix=self._MANAGED_RULE_PREFIX,
        )
        managed_resolutions: list[SemanticResolution] = []

        if not _has_turkey_context(address.country, source_id=source_id):
            for field_name, field_value in (
                ("addr:province", address.province),
                ("addr:district", address.district),
            ):
                if field_value is not None:
                    managed_resolutions.append(
                        SemanticResolution(
                            status="unresolved",
                            source_id=source_id,
                            source_field=field_name,
                            original_value=field_value,
                            reason="missing_context",
                            rule="osm.country_context",
                            reference_version=_reference_version(),
                        )
                    )
            for component in address.components:
                managed_resolutions.append(
                    SemanticResolution(
                        status="unresolved",
                        source_id=source_id,
                        source_field=component.source_field,
                        original_value=component.value,
                        reason="missing_context",
                        rule="osm.country_context",
                        reference_version=_reference_version(),
                    )
                )
            return address.model_copy(
                update={
                    "components": [c.model_copy() for c in address.components],
                    "resolutions": external_resolutions + managed_resolutions,
                }
            )

        components = [c.model_copy() for c in address.components]

        # Collect raw `addr:province` / `addr:district` values either from the
        # direct Address fields or from preserved components (after a prior conflict).
        province_inputs: list[str] = []
        if address.province is not None:
            province_inputs.append(address.province)
        else:
            province_inputs.extend(
                c.value for c in components if c.source_field == "addr:province"
            )

        district_inputs: list[str] = []
        if address.district is not None:
            district_inputs.append(address.district)
        else:
            district_inputs.extend(
                c.value for c in components if c.source_field == "addr:district"
            )

        province_res_indices: list[int] = []
        district_res_indices: list[int] = []

        # 1. Evaluate explicit `addr:province` values.
        for raw_prov in province_inputs:
            raw_res = resolve_province_by_name(raw_prov)
            res = _carry_original_value(
                _with_provenance(
                    raw_res,
                    source_id=source_id,
                    source_field="addr:province",
                    rule="osm.addr_province.province_name",
                ),
                previous_managed,
            )
            if res.status == "resolved":
                province_res_indices.append(len(managed_resolutions))
            managed_resolutions.append(res)

        explicit_provinces = {
            managed_resolutions[i].resolved_value for i in province_res_indices
        }
        candidate_province: str | None = (
            next(iter(explicit_provinces)) if len(explicit_provinces) == 1 else None
        )

        # 2. Evaluate `addr:city` and any other components (preserving order).
        province_conflict = len(explicit_provinces) > 1
        for component in components:
            if component.source_field in {"addr:province", "addr:district"}:
                # Already evaluated via province_inputs / district_inputs.
                continue
            if component.source_field != "addr:city":
                managed_resolutions.append(
                    SemanticResolution(
                        status="unresolved",
                        source_id=source_id,
                        source_field=component.source_field,
                        original_value=component.value,
                        reason="unsupported_representation",
                        rule="osm.unknown_field",
                        reference_version=_reference_version(),
                    )
                )
                continue

            city_res = self._resolve_addr_city(
                component.value,
                source_id=source_id,
                current_province=candidate_province,
            )
            idx = len(managed_resolutions)
            managed_resolutions.append(city_res)

            if city_res.status == "resolved":
                if city_res.concept_type == "province":
                    province_res_indices.append(idx)
                    if candidate_province is None and not province_conflict:
                        candidate_province = city_res.resolved_value
                    elif (
                        candidate_province is not None
                        and city_res.resolved_value != candidate_province
                    ):
                        province_conflict = True
                elif city_res.concept_type == "district":
                    district_res_indices.append(idx)
            elif (
                candidate_province is not None
                and city_res.concept_type == "district"
                and city_res.reason == "unknown_value"
            ):
                valid_provinces = get_provinces_for_district(component.value)
                if valid_provinces and candidate_province not in valid_provinces:
                    province_conflict = True
                    managed_resolutions[idx] = _mark_ambiguous(city_res)

        # 3. Evaluate explicit `addr:district` values using unambiguous province context.
        active_province_ctx = None if province_conflict else candidate_province
        for raw_dist in district_inputs:
            raw_res = resolve_district_by_name(raw_dist, province=active_province_ctx)
            res = _carry_original_value(
                _with_provenance(
                    raw_res,
                    source_id=source_id,
                    source_field="addr:district",
                    rule="osm.addr_district.district_name",
                ),
                previous_managed,
            )
            idx = len(managed_resolutions)
            managed_resolutions.append(res)

            if res.status == "resolved":
                district_res_indices.append(idx)
            elif active_province_ctx is not None and res.reason == "unknown_value":
                valid_provinces = get_provinces_for_district(raw_dist)
                if valid_provinces and active_province_ctx not in valid_provinces:
                    province_conflict = True
                    managed_resolutions[idx] = _mark_ambiguous(res)

        # 4. Commit consistent province / district values; preserve raw fields on conflict.
        all_provinces = {
            managed_resolutions[i].resolved_value
            for i in province_res_indices
            if managed_resolutions[i].status == "resolved"
        }
        if province_conflict or len(all_provinces) > 1:
            for idx in province_res_indices:
                managed_resolutions[idx] = _mark_ambiguous(managed_resolutions[idx])
            if address.province is not None and not any(
                c.source_field == "addr:province" and c.value == address.province
                for c in components
            ):
                components.append(
                    AddressComponent(
                        source_field="addr:province",
                        value=address.province,
                    )
                )
            final_province = None
        elif len(all_provinces) == 1:
            final_province = next(iter(all_provinces))
        else:
            # No resolved province; preserve raw unresolved `address.province` if any.
            final_province = address.province

        all_districts = {
            managed_resolutions[i].resolved_value
            for i in district_res_indices
            if managed_resolutions[i].status == "resolved"
        }
        if province_conflict or len(all_districts) > 1:
            for idx in district_res_indices:
                managed_resolutions[idx] = _mark_ambiguous(managed_resolutions[idx])
            if address.district is not None and not any(
                c.source_field == "addr:district" and c.value == address.district
                for c in components
            ):
                components.append(
                    AddressComponent(
                        source_field="addr:district",
                        value=address.district,
                    )
                )
            final_district = None
        elif len(all_districts) == 1:
            final_district = next(iter(all_districts))
        else:
            # No resolved district; preserve raw unresolved `address.district` if any.
            final_district = address.district

        return address.model_copy(
            update={
                "province": final_province,
                "district": final_district,
                "components": components,
                "resolutions": external_resolutions + managed_resolutions,
            }
        )

    @staticmethod
    def _resolve_addr_city(
        value: str,
        *,
        source_id: str,
        current_province: str | None,
    ) -> SemanticResolution:
        province_res = resolve_province_by_name(value)
        if province_res.status == "resolved":
            return _with_provenance(
                province_res,
                source_id=source_id,
                source_field="addr:city",
                rule="osm.addr_city.province_name",
            )

        district_res = resolve_district_by_name(value, province=current_province)
        return _with_provenance(
            district_res,
            source_id=source_id,
            source_field="addr:city",
            rule="osm.addr_city.district_name",
        )


_OSM_PROFILE = OSMSemanticProfile()
_OVERTURE_PROFILE = OvertureSemanticProfile()

_PROFILE_REGISTRY: dict[str, SemanticProfile] = {
    "osm": _OSM_PROFILE,
    "osm_geofabrik_turkey": _OSM_PROFILE,
    "overture": _OVERTURE_PROFILE,
    "overture_places_turkey": _OVERTURE_PROFILE,
}


def get_semantic_profile(source_id: str) -> SemanticProfile | None:
    """Return the registered semantic profile for ``source_id``, or ``None``."""
    return _PROFILE_REGISTRY.get(source_id)


def register_semantic_profile(source_id: str, profile: SemanticProfile) -> None:
    """Register or override a semantic profile for ``source_id``."""
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source_id must be a non-empty string.")
    _PROFILE_REGISTRY[source_id] = profile


def apply_semantic_normalization(
    record: NormalizedRecord,
    *,
    profile: SemanticProfile | None = None,
) -> NormalizedRecord:
    """Return a new :class:`NormalizedRecord` with semantic address normalization applied.

    Never mutates ``record`` or its nested :class:`Address` objects in place.
    If no profile is provided and none is registered for ``record.source_id``,
    returns an unchanged shallow copy safely.
    """
    active_profile = (
        profile if profile is not None else get_semantic_profile(record.source_id)
    )
    if active_profile is None or not record.addresses:
        return record.model_copy()

    normalized_addresses = [
        active_profile.normalize_address(address, source_id=record.source_id)
        for address in record.addresses
    ]
    return record.model_copy(update={"addresses": normalized_addresses})
