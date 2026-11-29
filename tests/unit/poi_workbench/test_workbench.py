import json
from pathlib import Path

import pytest

from poi_normalization.inspection import validate_layers
from poi_workbench.cli import main
from poi_workbench.runners.normalization import parse_layers, run_normalization
from poi_workbench.runners.quality import load_normalized_records, run_quality

FIXTURES = Path(__file__).resolve().parents[3] / "poi_workbench" / "fixtures"


def test_parse_layers_and_validation():
    assert parse_layers("all") == [1, 2, 3, 4]
    assert parse_layers("1,2") == [1, 2]
    assert parse_layers("2, 1, 3") == [1, 2, 3]
    assert parse_layers("1") == [1]

    with pytest.raises(ValueError, match="Layer 2"):
        parse_layers("3,4")

    with pytest.raises(ValueError, match="Layer 2"):
        validate_layers([1, 4])

    with pytest.raises(ValueError, match="Unsupported normalization layer"):
        parse_layers("1,5")

    with pytest.raises(ValueError, match="Invalid layer value"):
        parse_layers("abc")


def test_normalization_overture_selected_layers_produce_distinct_stage_outputs():
    raw_file = FIXTURES / "raw" / "overture_cafe.json"

    # Layers 1,2 only: raw whitespace preserved, no semantic resolution yet.
    traces_12 = run_normalization(source="overture", input_path=raw_file, layers=[1, 2])
    assert len(traces_12) == 1
    trace_12 = traces_12[0]
    assert [layer.layer for layer in trace_12.layers] == [1, 2]
    assert trace_12.layers[0].name == "schema_mapping"
    assert trace_12.layers[1].name == "structural_normalization"
    assert trace_12.final_record is not None
    # Layer 2 output has raw uncleaned name and unresolved province/district.
    assert trace_12.final_record.names[0].value == "  Godik   Cafe  "
    assert trace_12.final_record.addresses[0].province is None
    assert trace_12.final_record.addresses[0].district is None
    assert trace_12.final_record.addresses[0].resolutions == []

    # All 4 layers: each stage genuinely reflects its own transformation.
    traces_all = run_normalization(
        source="overture", input_path=raw_file, layers=[1, 2, 3, 4]
    )
    trace_all = traces_all[0]
    assert [layer.layer for layer in trace_all.layers] == [1, 2, 3, 4]

    l2_payload = trace_all.layers[1].payload
    l3_payload = trace_all.layers[2].payload
    l4_payload = trace_all.layers[3].payload

    # Layer 2 -> Layer 3: whitespace cleaned, still no semantic resolution.
    assert l2_payload["names"][0]["value"] == "  Godik   Cafe  "
    assert l3_payload["names"][0]["value"] == "Godik Cafe"
    assert l3_payload["addresses"][0]["province"] is None
    assert l3_payload["addresses"][0]["resolutions"] == []

    # Layer 3 -> Layer 4: TR-35 and ÇEŞME resolved with provenance.
    assert l4_payload["addresses"][0]["province"] == "İzmir"
    assert l4_payload["addresses"][0]["district"] == "Çeşme"
    assert len(l4_payload["addresses"][0]["resolutions"]) == 2
    assert trace_all.final_record is not None
    assert trace_all.final_record.addresses[0].province == "İzmir"
    assert trace_all.final_record.addresses[0].district == "Çeşme"


def test_normalization_osm_all_layers_and_layer1_only():
    osm_file = FIXTURES / "raw" / "osm_restaurant.osm"

    # Layer 1 only: produces schema mapping without constructing final_record.
    traces_l1 = run_normalization(source="osm", input_path=osm_file, layers=[1])
    assert len(traces_l1) == 1
    assert [layer.layer for layer in traces_l1[0].layers] == [1]
    assert traces_l1[0].final_record is None
    assert traces_l1[0].layers[0].payload["address_mapping"]["preserved_components"] == {
        "addr:city": "İZMİR"
    }

    # All 4 layers on real OSM XML fixture.
    traces_all = run_normalization(
        source="osm", input_path=osm_file, layers=[1, 2, 3, 4]
    )
    assert len(traces_all) == 1
    trace = traces_all[0]
    assert trace.source_record_id == "node/1001"
    assert trace.layers[1].payload["names"][0]["value"] == "  Alaçatı   Sofrası  "
    assert trace.layers[2].payload["names"][0]["value"] == "Alaçatı Sofrası"
    assert trace.layers[2].payload["addresses"][0]["province"] is None
    assert trace.layers[3].payload["addresses"][0]["province"] == "İzmir"
    assert trace.layers[3].payload["addresses"][0]["district"] == "Çeşme"
    assert trace.final_record is not None
    assert trace.final_record.source_attributes["name:signed"] == "no"
    assert all(n.language != "signed" for n in trace.final_record.names)


def test_quality_runner_loads_valid_and_flawed_fixtures():
    valid_path = FIXTURES / "normalized" / "cafe.json"
    flawed_path = FIXTURES / "normalized" / "flawed_poi.json"

    valid_records = load_normalized_records(valid_path)
    assert len(valid_records) == 1
    assert valid_records[0].names[0].value == "Godik Cafe"

    valid_assessments = run_quality(input_path=valid_path)
    assert len(valid_assessments) == 1
    assert not valid_assessments[0].has_failures
    assert not valid_assessments[0].has_warnings

    flawed_assessments = run_quality(input_path=flawed_path)
    assert len(flawed_assessments) == 1
    flawed = flawed_assessments[0]
    by_id = {r.rule_id: r for r in flawed.results}
    assert by_id["completeness.name_present"].status == "failed"
    assert by_id["validity.contacts_format"].status == "failed"
    assert by_id["consistency.address_internal"].status == "failed"
    assert by_id["consistency.address_semantic_resolutions"].status == "warning"
    assert by_id["timeliness.source_updated_present"].status == "warning"
    assert by_id["timeliness.source_freshness"].status == "not_applicable"


def test_cli_normalization_and_quality_end_to_end_with_json_output(
    tmp_path: Path, capsys
):
    norm_output = tmp_path / "norm_result.json"
    exit_code = main(
        [
            "normalization",
            "run",
            "--source",
            "overture",
            "--input",
            str(FIXTURES / "raw" / "overture_cafe.json"),
            "--layers",
            "all",
            "--output",
            str(norm_output),
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "POI Normalization Inspection" in captured.out
    assert "[Layer 1: schema_mapping]" in captured.out
    assert "[Layer 4: semantic_normalization]" in captured.out
    assert norm_output.is_file()

    norm_json = json.loads(norm_output.read_text(encoding="utf-8"))
    assert norm_json["workbench"] == "normalization"
    assert norm_json["record_count"] == 1
    assert len(norm_json["traces"][0]["layers"]) == 4
    assert norm_json["traces"][0]["final_record"]["addresses"][0]["province"] == "İzmir"

    # Chain normalization JSON output directly into quality CLI!
    qual_output = tmp_path / "quality_result.json"
    exit_code_q = main(
        [
            "quality",
            "run",
            "--input",
            str(norm_output),
            "--reference-time",
            "2026-11-29T12:00:00Z",
            "--max-source-age-days",
            "365",
            "--turkey-bounds",
            "--output",
            str(qual_output),
        ]
    )
    captured_q = capsys.readouterr()
    assert exit_code_q == 0
    assert "POI Quality Inspection" in captured_q.out
    assert "Dimension Summaries:" in captured_q.out
    assert qual_output.is_file()

    qual_json = json.loads(qual_output.read_text(encoding="utf-8"))
    assert qual_json["workbench"] == "quality"
    assert qual_json["record_count"] == 1
    assert qual_json["assessments"][0]["source_id"] == "overture_places_turkey"


def test_cli_reports_clear_errors_for_invalid_inputs(tmp_path: Path, capsys):
    # Invalid layers
    code = main(
        [
            "normalization",
            "run",
            "--source",
            "overture",
            "--input",
            str(FIXTURES / "raw" / "overture_cafe.json"),
            "--layers",
            "3,4",
        ]
    )
    err = capsys.readouterr().err
    assert code == 1
    assert "Error:" in err

    # Missing file
    code_missing = main(
        [
            "quality",
            "run",
            "--input",
            str(tmp_path / "does_not_exist.json"),
        ]
    )
    err_missing = capsys.readouterr().err
    assert code_missing == 1
    assert "Error:" in err_missing
