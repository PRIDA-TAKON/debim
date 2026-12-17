import json
from pathlib import Path
import yaml

from debim.cli import main as cli_main
from debim.placement_sanity import run_placement_sanity


def test_sanity_detects_switch_in_window_and_ac_facing_wall(tmp_path: Path):
    manifest_path = tmp_path / "sanity_bad.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-SANITY", "name": "Sanity Test"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"X0": 0.0, "X5": 5.0}, "axes_y": {"Y0": 0.0}},
                "materials": [
                    {"id": "BRICK", "name": "Brick", "category": "masonry"},
                    {"id": "PVC", "name": "PVC", "category": "electrical"},
                    {"id": "HVAC", "name": "HVAC", "category": "mep"},
                ],
                "elements": [
                    {
                        "class": "IfcWall",
                        "tag": "W-SOUTH",
                        "material": "BRICK",
                        "thickness": 0.15,
                        "height": 3.0,
                        "placement": {"from_grid": ["X0", "Y0"], "to_grid": ["X5", "Y0"], "storey": "FL1"},
                        "children": [
                            {
                                "class": "IfcWindow",
                                "tag": "WIN-01",
                                "dimensions": {"width": 1.60, "height": 1.20},
                                "offset_distance": 2.50,
                                "sill_height": 0.90,
                            }
                        ],
                    },
                    # Switch placed right inside WIN-01 (x=2.50, y=0.0, z=1.20)
                    {
                        "class": "IfcSwitchingDevice",
                        "tag": "SW-BAD",
                        "material": "PVC",
                        "dimensions": {"width": 0.10, "depth": 0.04, "height": 0.12},
                        "placement": {"storey": "FL1", "grid": ["X0", "Y0"], "offset_x": 2.50, "offset_y": 0.0, "offset_z": 1.20},
                    },
                    # AC Outdoor unit at y=-0.25 with rotation=0 -> fan blows +Y directly into W-SOUTH!
                    {
                        "class": "IfcUnitaryEquipment",
                        "tag": "AC-OUT-BAD",
                        "equipment_type": "AC_OUTDOOR_CONDENSER",
                        "material": "HVAC",
                        "dimensions": {"width": 0.80, "depth": 0.30, "height": 0.55},
                        "placement": {"storey": "FL1", "grid": ["X0", "Y0"], "offset_x": 1.00, "offset_y": -0.25, "offset_z": 0.60, "rotation": 0},
                    },
                ],
            },
            f,
            allow_unicode=True,
            sort_keys=False,
        )

    report = run_placement_sanity(manifest_path, check_viewer_sleeves=False)
    codes = {(i.code, i.tag) for i in report.issues}
    assert ("DEVICE_IN_OPENING", "SW-BAD") in codes
    assert ("AC_OUTDOOR_FACING_WALL", "AC-OUT-BAD") in codes


def test_cli_sanity_json(tmp_path: Path, capsys):
    manifest_path = tmp_path / "sanity_ok.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-SANITY-OK", "name": "Sanity OK"},
                "spatial_structure": {"storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]},
                "grids": {"axes_x": {"X0": 0.0, "X5": 5.0}, "axes_y": {"Y0": 0.0}},
                "materials": [{"id": "BRICK", "name": "Brick", "category": "masonry"}],
                "elements": [
                    {
                        "class": "IfcWall",
                        "tag": "W1",
                        "material": "BRICK",
                        "thickness": 0.15,
                        "height": 3.0,
                        "placement": {"from_grid": ["X0", "Y0"], "to_grid": ["X5", "Y0"], "storey": "FL1"},
                    }
                ],
            },
            f,
        )

    cli_main(["sanity", "-m", str(manifest_path), "--format", "json", "--strict"])
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["error_count"] == 0
