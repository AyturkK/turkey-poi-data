"""Formatting and JSON serialization for normalization inspection traces."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from poi_normalization.inspection import NormalizationTrace
from poi_normalization.models import NormalizedRecord


def _format_record_summary(record: NormalizedRecord, *, indent: str = "    ") -> list[str]:
    lines: list[str] = []
    names_text = (
        ", ".join(
            f"{n.value!r} ({n.name_type}"
            + (f", lang={n.language}" if n.language else "")
            + ")"
            for n in record.names
        )
        or "<none>"
    )
    lines.append(f"{indent}names      : {names_text}")

    if record.geometry is None:
        lines.append(f"{indent}geometry   : <none>")
    else:
        lines.append(
            f"{indent}geometry   : {record.geometry.type} {record.geometry.coordinates}"
        )

    cats_text = (
        ", ".join(f"{c.scheme}:{c.code or c.label}" for c in record.categories)
        or "<none>"
    )
    lines.append(f"{indent}categories : {cats_text}")

    contacts_text = (
        ", ".join(
            f"{c.contact_type}={c.value!r}" + (f" [{c.label}]" if c.label else "")
            for c in record.contacts
        )
        or "<none>"
    )
    lines.append(f"{indent}contacts   : {contacts_text}")

    if not record.addresses:
        lines.append(f"{indent}addresses  : <none>")
    else:
        for idx, addr in enumerate(record.addresses):
            fields = {
                k: getattr(addr, k)
                for k in (
                    "country",
                    "province",
                    "district",
                    "neighborhood",
                    "street",
                    "house_number",
                    "postal_code",
                    "formatted",
                )
                if getattr(addr, k) is not None
            }
            lines.append(f"{indent}address[{idx}] : {fields}")
            if addr.components:
                comps = ", ".join(
                    f"{c.source_field}={c.value!r}" for c in addr.components
                )
                lines.append(f"{indent}  components : {comps}")
            if addr.resolutions:
                for res in addr.resolutions:
                    outcome = (
                        f"-> {res.resolved_value!r} ({res.concept_type})"
                        if res.status == "resolved"
                        else f"({res.reason})"
                    )
                    lines.append(
                        f"{indent}  resolution : [{res.status}] "
                        f"{res.source_field}={res.original_value!r} {outcome} "
                        f"[rule={res.rule}, system={res.code_system}]"
                    )

    lines.append(
        f"{indent}timestamps : updated={record.source_updated_at}, retrieved={record.retrieved_at}"
    )
    return lines


def format_normalization_traces(
    traces: Sequence[NormalizationTrace],
    *,
    source: str,
    input_path: Path,
) -> str:
    """Format one or more normalization traces for terminal inspection."""
    lines: list[str] = [
        "=== POI Normalization Inspection ===",
        f"Source  : {source}",
        f"Input   : {input_path}",
        f"Records : {len(traces)}",
    ]

    if not traces:
        lines.append("No matching records found.")
        return "\n".join(lines)

    for idx, trace in enumerate(traces, start=1):
        layer_list = ", ".join(str(layer) for layer in trace.requested_layers)
        lines.extend(
            [
                "",
                f"--- Record {idx}: {trace.source_id} / {trace.source_record_id} ---",
                f"Executed layers: [{layer_list}]",
            ]
        )

        for layer_out in trace.layers:
            lines.append(f"  [Layer {layer_out.layer}: {layer_out.name}]")
            if layer_out.layer == 1:
                pretty = json.dumps(layer_out.payload, ensure_ascii=False, indent=2)
                for p_line in pretty.splitlines():
                    lines.append(f"    {p_line}")
            else:
                stage_record = NormalizedRecord.model_validate(layer_out.payload)
                lines.extend(_format_record_summary(stage_record, indent="    "))

        lines.append("  [Final NormalizedRecord]")
        if trace.final_record is None:
            lines.append(
                "    <not produced — select layer 2 or higher to construct NormalizedRecord>"
            )
        else:
            lines.extend(_format_record_summary(trace.final_record, indent="    "))

    return "\n".join(lines)


def serialize_normalization_traces(
    traces: Sequence[NormalizationTrace],
    *,
    source: str,
    input_path: Path,
) -> dict[str, Any]:
    """Serialize normalization traces (including intermediate layer outputs) to JSON."""
    return {
        "workbench": "normalization",
        "source": source,
        "input": str(input_path),
        "record_count": len(traces),
        "traces": [trace.model_dump(mode="json") for trace in traces],
    }
