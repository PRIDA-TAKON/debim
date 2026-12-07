"""Tests for Issue #573: Unified placement syntax (grid and [x, y] coordinates) across IFC classes."""

import pytest
from pydantic import ValidationError

from debim.resolver import resolve_manifest
from debim.schema import ProjectManifest


def _base_manifest(elements: list) -> dict:
    return {
        "project": {"id": "P-573", "name": "Unified Placement Test"},
        "spatial_structure": {
            "storeys": [
                {"id": "L0", "name": "Ground", "elevation": 0.0, "height": 3.0},
                {"id": "L1", "name": "First", "elevation": 3.0, "height": 3.0},
            ]
        },
        "grids": {"axes_x": {"A": 0.0, "B": 5.0}, "axes_y": {"1": 0.0, "2": 4.0}},
        "materials": [
            {"id": "CONC", "name": "Concrete", "category": "concrete", "unit_cost_ref": "CONC-01"},
            {"id": "GLASS", "name": "Glass", "category": "glass", "unit_cost_ref": "GLASS-01"},
            {"id": "WOOD", "name": "Wood", "category": "wood", "unit_cost_ref": "WOOD-01"},
        ],
        "elements": elements,
    }


def test_point_elements_accept_position_and_grid():
    manifest = ProjectManifest.model_validate(
        _base_manifest(
            [
                {
                    "class": "IfcColumn",
                    "tag": "C-POS",
                    "material": "CONC",
                    "profile": {"shape": "BOX", "width": 0.4, "depth": 0.4},
                    "placement": {"position": [2.5, 1.5], "storey": "L0", "height": 3.0},
                },
                {
                    "class": "IfcFooting",
                    "tag": "F-POS",
                    "material": "CONC",
                    "profile": {"shape": "BOX", "width": 1.2, "depth": 1.2, "thickness": 0.4},
                    "placement": {"position": [2.5, 1.5, -0.4], "storey": "L0"},
                },
                {
                    "class": "IfcFurniture",
                    "tag": "FN-GRID",
                    "material": "WOOD",
                    "dimensions": {"width": 1.2, "depth": 0.6, "height": 0.75},
                    "placement": {"grid": ["B", "2"], "offset_x": 0.5, "storey": "L0"},
                },
                {
                    "class": "IfcStair",
                    "tag": "ST-POS",
                    "material": "CONC",
                    "width": 1.2,
                    "placement": {"position": [1.0, 2.0], "from_storey": "L0", "to_storey": "L1"},
                },
            ]
        )
    )
    resolved = resolve_manifest(manifest)

    col = next(c for c in resolved.columns if c.tag == "C-POS")
    assert col.start_point == pytest.approx((2.5, 1.5, 0.0))
    assert col.end_point == pytest.approx((2.5, 1.5, 3.0))

    furn = next(f for f in resolved.furniture if f.tag == "FN-GRID")
    assert furn.position == pytest.approx((5.5, 4.0, 0.0))

    stair = next(s for s in resolved.stairs if s.tag == "ST-POS")
    assert stair.tag == "ST-POS"


def test_linear_elements_accept_from_pos_and_to_pos():
    manifest = ProjectManifest.model_validate(
        _base_manifest(
            [
                {
                    "class": "IfcWall",
                    "tag": "W-POS",
                    "material": "CONC",
                    "thickness": 0.2,
                    "height": 3.0,
                    "placement": {"from_pos": [1.0, 1.0], "to_pos": [6.0, 1.0], "storey": "L0"},
                },
                {
                    "class": "IfcBeam",
                    "tag": "B-POS",
                    "material": "CONC",
                    "profile": {"shape": "BOX", "width": 0.25, "depth": 0.5},
                    "placement": {"from_pos": [0.0, 2.0], "to_pos": [4.0, 2.0], "storey": "L1"},
                },
                {
                    "class": "IfcCurtainWall",
                    "tag": "CW-POS",
                    "material": "GLASS",
                    "height": 3.0,
                    "placement": {"from_pos": [0.0, 0.0], "to_pos": [3.0, 0.0], "storey": "L0"},
                },
            ]
        )
    )
    resolved = resolve_manifest(manifest)

    wall = next(w for w in resolved.walls if w.tag == "W-POS")
    assert wall.length == pytest.approx(5.0)
    assert wall.start_point == pytest.approx((1.0, 1.0, 0.0))

    beam = next(b for b in resolved.beams if b.tag == "B-POS")
    assert beam.waypoints[0] == pytest.approx((0.0, 2.0, 3.0))
    assert beam.waypoints[-1] == pytest.approx((4.0, 2.0, 3.0))

    cw = next(c for c in resolved.curtain_walls if c.tag == "CW-POS")
    assert cw.length == pytest.approx(3.0)


def test_missing_both_grid_and_position_raises_validation_error():
    with pytest.raises(ValidationError):
        ProjectManifest.model_validate(
            _base_manifest(
                [
                    {
                        "class": "IfcColumn",
                        "tag": "C-BAD",
                        "material": "CONC",
                        "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                        "placement": {"storey": "L0"},
                    }
                ]
            )
        )
