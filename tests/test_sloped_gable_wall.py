"""Tests for sloped/gable walls (height_start/height_end, top_profile, clip_to_roof)."""

import math
from debim.schema import ProjectManifest
from debim.resolver import SpatialResolver
from debim.qto import calculate_element_qto
from debim.viewer import generate_viewer_html


def _base_manifest_dict(elements):
    return {
        "schema": "IFC4-Minimal",
        "project": {"id": "TEST-GABLE", "name": "Test Gable Wall"},
        "spatial_structure": {
            "storeys": [
                {"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0},
                {"id": "FL2", "name": "FL2", "elevation": 3.0, "height": 3.0},
            ]
        },
        "grids": {
            "axes_x": {"X0": 0.0, "X3": 3.0, "X6": 6.0},
            "axes_y": {"Y0": 0.0, "Y4": 4.0},
        },
        "materials": [
            {"id": "WALL_EXT_BRICK", "name": "Brick Wall", "category": "masonry"},
            {"id": "ROOF_TILE", "name": "Roof Tile", "category": "finish"},
        ],
        "elements": elements,
    }


def test_sloped_wall_height_start_end_qto_and_viewer():
    manifest = ProjectManifest(**_base_manifest_dict([
        {
            "class": "IfcWall",
            "tag": "W-SLOPE",
            "material": "WALL_EXT_BRICK",
            "thickness": 0.15,
            "height_start": 1.0,
            "height_end": 3.0,
            "placement": {"storey": "FL1", "from_grid": ["X0", "Y0"], "to_grid": ["X6", "Y0"]},
        }
    ]))
    resolved = SpatialResolver(manifest).resolve()
    wall = resolved.walls[0]
    assert wall.top_profile == [(0.0, 1.0), (6.0, 3.0)]
    assert wall.height == 3.0

    qto = calculate_element_qto(wall, manifest)
    # Trapezoid area: 0.5 * (1 + 3) * 6 = 12.0 m2
    assert math.isclose(qto.wall_masonry_area, 12.0, rel_tol=1e-5)

    html = generate_viewer_html(resolved)
    assert "W-SLOPE" in html


def test_top_profile_gable_wall():
    manifest = ProjectManifest(**_base_manifest_dict([
        {
            "class": "IfcWall",
            "tag": "W-GABLE",
            "material": "WALL_EXT_BRICK",
            "thickness": 0.15,
            "top_profile": [[0.0, 0.5], [3.0, 2.5], [6.0, 0.5]],
            "placement": {"storey": "FL2", "from_grid": ["X0", "Y0"], "to_grid": ["X6", "Y0"]},
        }
    ]))
    resolved = SpatialResolver(manifest).resolve()
    wall = resolved.walls[0]
    assert wall.top_profile == [(0.0, 0.5), (3.0, 2.5), (6.0, 0.5)]
    assert wall.height == 2.5

    qto = calculate_element_qto(wall, manifest)
    # Area: 2 * 0.5 * (0.5 + 2.5) * 3.0 = 9.0 m2
    assert math.isclose(qto.wall_masonry_area, 9.0, rel_tol=1e-5)


def test_clip_to_roof_gable_auto_trim():
    manifest = ProjectManifest(**_base_manifest_dict([
        {
            "class": "IfcRoof",
            "tag": "ROOF-GABLE",
            "material": "ROOF_TILE",
            "roof_type": "GABLE",
            "pitch_deg": 25.0,
            "placement": {
                "storey": "FL2",
                "offset_z": 0.30,
                "overhang": 0.50,
                "ridge_orientation": "Y",
                "boundary": [["X0", "Y0"], ["X6", "Y0"], ["X6", "Y4"], ["X0", "Y4"]],
            },
        },
        {
            "class": "IfcWall",
            "tag": "W-AUTO-GABLE",
            "material": "WALL_EXT_BRICK",
            "thickness": 0.15,
            "clip_to_roof": "ROOF-GABLE",
            "placement": {"storey": "FL2", "from_grid": ["X0", "Y0"], "to_grid": ["X6", "Y0"]},
        },
    ]))
    resolved = SpatialResolver(manifest).resolve()
    wall = resolved.walls[0]
    assert wall.top_profile is not None
    assert len(wall.top_profile) == 3  # (0.0, eave), (3.0, ridge), (6.0, eave)

    # Overhang eave at X=-0.5, 6.5 is 0.30m above FL2; at wall X=0,6 it is 0.30 + 0.5*tan(25deg)
    expected_eave_h = 0.30 + 0.50 * math.tan(math.radians(25.0))
    expected_ridge_h = 0.30 + 3.50 * math.tan(math.radians(25.0))
    assert math.isclose(wall.top_profile[0][1], expected_eave_h, abs_tol=1e-3)
    assert math.isclose(wall.top_profile[1][0], 3.0, abs_tol=1e-3)
    assert math.isclose(wall.top_profile[1][1], expected_ridge_h, abs_tol=1e-3)
    assert math.isclose(wall.top_profile[2][1], expected_eave_h, abs_tol=1e-3)
