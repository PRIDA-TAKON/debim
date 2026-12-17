import yaml
from pathlib import Path

from debim.cli import main as cli_main
from debim.resolver import resolve_manifest
from debim.schema import ProjectManifest
from debim.space_to_walls import generate_walls_from_spaces


def _sample_multi_storey_spaces_manifest():
    return {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-SPACE-FIRST", "name": "Space-Box-First House"},
        "spatial_structure": {
            "storeys": [
                {"id": "FL1", "name": "First Floor", "elevation": 0.0, "height": 3.0},
                {"id": "FL2", "name": "Second Floor", "elevation": 3.0, "height": 2.8},
            ]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "LIVING",
                "name": "Living Room",
                "must_connect": ["KITCHEN"],
                "placement": {
                    "storey": "FL1",
                    "boundary_points": [[0.0, 0.0], [4.0, 0.0], [4.0, 5.0], [0.0, 5.0]],
                },
            },
            {
                "class": "IfcSpace",
                "tag": "KITCHEN",
                "name": "Kitchen",
                "placement": {
                    "storey": "FL1",
                    "boundary_points": [[4.0, 0.0], [7.0, 0.0], [7.0, 5.0], [4.0, 5.0]],
                },
            },
            {
                "class": "IfcSpace",
                "tag": "STAIR-CORE",
                "name": "Main Staircase",
                "space_type": "STAIR",
                "placement": {
                    "storey": "FL1",
                    "origin": [7.0, 0.0],
                    "dimensions": [2.5, 5.0],
                },
            },
            {
                "class": "IfcSpace",
                "tag": "BEDROOM-1",
                "name": "Master Bedroom",
                "placement": {
                    "storey": "FL2",
                    "boundary_points": [[0.0, 0.0], [7.0, 0.0], [7.0, 5.0], [0.0, 5.0]],
                },
            },
        ],
    }


def test_space_to_walls_multi_storey_without_grids():
    raw = _sample_multi_storey_spaces_manifest()
    updated, report = generate_walls_from_spaces(raw, with_stairs=True)

    assert report.storeys_processed == ["FL1", "FL2"]
    assert report.spaces_processed == 4
    # FL1: 3 adjacent rectangles (0..4, 4..7, 7..9.5) x (0..5) -> 2 shared interior walls + 8 exterior segments = 10
    # FL2: 1 rectangle -> 4 exterior walls
    assert report.interior_walls == 2
    assert report.exterior_walls == 12
    assert report.walls_created == 14
    assert report.doors_created == 1
    assert report.stairs_created == 1

    # Must validate cleanly against Pydantic schema & resolve_manifest without grids!
    manifest = ProjectManifest.model_validate(updated)
    resolved = resolve_manifest(manifest)
    assert len(resolved.walls) == 14
    assert len(resolved.doors) == 1
    assert len(resolved.stairs) == 1


def test_space_to_walls_l_shaped_collinear_splitting():
    raw = {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-LSHAPE", "name": "L-Shape Test"},
        "spatial_structure": {
            "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "HALL",
                "placement": {
                    "storey": "FL1",
                    "boundary_points": [
                        [0.0, 0.0],
                        [6.0, 0.0],
                        [6.0, 2.0],
                        [2.0, 2.0],
                        [2.0, 5.0],
                        [0.0, 5.0],
                    ],
                },
            },
            {
                "class": "IfcSpace",
                "tag": "STUDY",
                "must_connect": ["HALL"],
                "placement": {
                    "storey": "FL1",
                    "boundary_points": [[2.0, 2.0], [6.0, 2.0], [6.0, 5.0], [2.0, 5.0]],
                },
            },
        ],
    }

    updated, report = generate_walls_from_spaces(raw)
    # Shared walls: (2,2)->(6,2) [len 4.0] and (2,2)->(2,5) [len 3.0] = 2 interior walls
    assert report.interior_walls == 2
    assert report.doors_created == 1  # Only 1 door for the pair (HALL, STUDY)

    # Door must be placed on the LONGEST shared wall (length 4.0m -> offset_distance 2.0)
    doors = [
        child
        for el in updated["elements"]
        if el.get("class") == "IfcWall"
        for child in el.get("children", [])
        if child.get("class") == "IfcDoor"
    ]
    assert len(doors) == 1
    assert doors[0]["offset_distance"] == 2.0

    manifest = ProjectManifest.model_validate(updated)
    walls = [e for e in manifest.elements if e.class_ == "IfcWall"]
    assert len(walls) == report.walls_created


def test_space_to_walls_warns_when_must_connect_spaces_do_not_touch():
    raw = {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-WARN", "name": "Disconnected Warning Test"},
        "spatial_structure": {
            "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "ROOM_A",
                "must_connect": ["ROOM_B"],
                "placement": {"storey": "FL1", "origin": [0.0, 0.0], "dimensions": [3.0, 3.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "ROOM_B",
                "placement": {"storey": "FL1", "origin": [5.0, 0.0], "dimensions": [3.0, 3.0]},
            },
        ],
    }

    updated, report = generate_walls_from_spaces(raw)
    assert report.doors_created == 0
    assert len(report.warnings) == 1
    assert "ROOM_A" in report.warnings[0] and "ROOM_B" in report.warnings[0]


def test_space_to_walls_door_flipped_by_target_side():
    # Vertical shared wall at x=4 from y=0 to y=5:
    # Wall vector (4,0)->(4,5) points +Y, so LEFT normal is (-1, 0) [x < 4 = LEFT_ROOM],
    # RIGHT normal is (+1, 0) [x > 4 = RIGHT_ROOM].
    base = {
        "schema": "IFC4-Minimal",
        "project": {"id": "PRJ-SWING", "name": "Swing Test"},
        "spatial_structure": {
            "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
        },
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "LEFT_ROOM",
                "placement": {"storey": "FL1", "origin": [0.0, 0.0], "dimensions": [4.0, 5.0]},
            },
            {
                "class": "IfcSpace",
                "tag": "RIGHT_ROOM",
                "placement": {"storey": "FL1", "origin": [4.0, 0.0], "dimensions": [4.0, 5.0]},
            },
        ],
    }

    # Case 1: LEFT_ROOM -> RIGHT_ROOM (swing into RIGHT_ROOM => flipped=True)
    case1 = {**base, "elements": [dict(base["elements"][0], must_connect=["RIGHT_ROOM"]), dict(base["elements"][1])]}
    out1, _ = generate_walls_from_spaces(case1)
    door1 = [c for e in out1["elements"] for c in e.get("children", []) if c.get("class") == "IfcDoor"][0]
    assert door1["flipped"] is True

    # Case 2: RIGHT_ROOM -> LEFT_ROOM (swing into LEFT_ROOM => flipped=False)
    case2 = {**base, "elements": [dict(base["elements"][0]), dict(base["elements"][1], must_connect=["LEFT_ROOM"])]}
    out2, _ = generate_walls_from_spaces(case2)
    door2 = [c for e in out2["elements"] for c in e.get("children", []) if c.get("class") == "IfcDoor"][0]
    assert door2["flipped"] is False


def test_space_to_walls_is_idempotent():
    raw = _sample_multi_storey_spaces_manifest()
    first_out, first_report = generate_walls_from_spaces(raw)
    second_out, second_report = generate_walls_from_spaces(first_out)

    assert second_report.walls_created == 0
    assert second_report.walls_skipped_existing == first_report.walls_created
    assert len(second_out["elements"]) == len(first_out["elements"])


def test_cli_space_to_walls(tmp_path: Path):
    in_file = tmp_path / "spaces.debim"
    out_file = tmp_path / "walled.debim"
    with open(in_file, "w", encoding="utf-8") as f:
        yaml.safe_dump(_sample_multi_storey_spaces_manifest(), f, allow_unicode=True, sort_keys=False)

    cli_main(["space-to-walls", "-m", str(in_file), "-o", str(out_file), "--with-stairs"])
    assert out_file.exists()

    with open(out_file, "r", encoding="utf-8") as f:
        loaded = yaml.safe_load(f)
    manifest = ProjectManifest.model_validate(loaded)
    assert any(e.class_ == "IfcWall" for e in manifest.elements)
    assert any(e.class_ == "IfcStair" for e in manifest.elements)
