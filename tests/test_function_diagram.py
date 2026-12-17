import json
from pathlib import Path
import pytest
import yaml

from debim.cli import main as cli_main
from debim.function_diagram import analyze_function_diagram
from debim.space_to_walls import generate_walls_from_spaces


def test_function_diagram_matches_space_to_walls_output():
    raw = {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-FD-1", "name": "FD Match Test"},
        "spatial_structure": {
            "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "LIVING",
                "must_connect": ["KITCHEN"],
                "placement": {"storey": "FL1", "origin": [0.0, 0.0], "dimensions": [4.0, 5.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "KITCHEN",
                "must_not_connect": ["TOILET"],
                "placement": {"storey": "FL1", "origin": [4.0, 0.0], "dimensions": [3.0, 5.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "TOILET",
                "must_connect": ["LIVING"],
                "placement": {"storey": "FL1", "origin": [0.0, 5.0], "dimensions": [2.0, 2.5]},
            },
        ],
    }

    walled, _ = generate_walls_from_spaces(raw)
    report = analyze_function_diagram(walled)

    assert report.error_count == 0
    assert {tuple(sorted((e.space_a, e.space_b))) for e in report.edges} == {
        ("KITCHEN", "LIVING"),
        ("LIVING", "TOILET"),
    }
    assert "LIVING <-->|\"DOOR" in report.to_mermaid()


def test_function_diagram_detects_open_boundary_and_anomalies():
    # LIVING and DINING share an unwalled 4m open boundary -> OPEN edge
    # TOILET has must_not_connect: [DINING], but has a DOOR to DINING -> FORBIDDEN_CONNECTION
    # STORE has no door and no open boundary -> ISOLATED_SPACE
    # LIVING has must_connect: [STORE], which has no door -> MISSING_CONNECTION
    raw = {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-FD-ANOMALY", "name": "FD Anomaly Test"},
        "spatial_structure": {
            "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "LIVING",
                "must_connect": ["DINING", "STORE"],
                "placement": {"storey": "FL1", "origin": [0.0, 0.0], "dimensions": [4.0, 4.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "DINING",
                "must_not_connect": ["TOILET"],
                "placement": {"storey": "FL1", "origin": [4.0, 0.0], "dimensions": [4.0, 4.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "TOILET",
                "placement": {"storey": "FL1", "origin": [8.0, 0.0], "dimensions": [2.0, 4.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "STORE",
                "placement": {"storey": "FL1", "origin": [0.0, 4.0], "dimensions": [2.0, 2.0]},
            },
            # Wall between DINING and TOILET WITH a door (forbidden!)
            {
                "class": "IfcWall",
                "tag": "W-DT",
                "material": "WALL_INT_BLOCK",
                "thickness": 0.10,
                "height": 3.0,
                "placement": {"from_pos": [8.0, 0.0, 0.0], "to_pos": [8.0, 4.0, 0.0], "storey": "FL1"},
                "children": [
                    {
                        "class": "IfcDoor",
                        "tag": "D-BAD",
                        "dimensions": {"width": 0.80, "height": 2.0},
                        "offset_distance": 2.0,
                    }
                ],
            },
            # Solid wall between LIVING and STORE (no door -> isolated + missing!)
            {
                "class": "IfcWall",
                "tag": "W-LS",
                "material": "WALL_INT_BLOCK",
                "thickness": 0.10,
                "height": 3.0,
                "placement": {"from_pos": [0.0, 4.0, 0.0], "to_pos": [2.0, 4.0, 0.0], "storey": "FL1"},
            },
        ],
    }

    report = analyze_function_diagram(raw)
    codes = {i.code for i in report.issues}
    assert "FORBIDDEN_CONNECTION" in codes
    assert "ISOLATED_SPACE" in codes
    assert "MISSING_CONNECTION" in codes
    assert any(e.kind == "OPEN" and {e.space_a, e.space_b} == {"DINING", "LIVING"} for e in report.edges)


def test_cli_function_diagram_json_and_strict(tmp_path: Path, capsys):
    in_file = tmp_path / "model.debim"
    with open(in_file, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-CLI-FD", "name": "CLI FD"},
                "spatial_structure": {"storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]},
                "elements": [
                    {
                        "class": "IfcSpace",
                        "tag": "A",
                        "must_connect": ["B"],
                        "placement": {"storey": "FL1", "origin": [0.0, 0.0], "dimensions": [3.0, 3.0]},
                    },
                    {
                        "class": "IfcSpace",
                        "tag": "B",
                        "placement": {"storey": "FL1", "origin": [3.0, 0.0], "dimensions": [3.0, 3.0]},
                    },
                ],
            },
            f,
        )

    cli_main(["function-diagram", "-m", str(in_file), "--format", "json", "--strict"])
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed["error_count"] == 0
    assert parsed["edges"][0]["kind"] == "OPEN"
