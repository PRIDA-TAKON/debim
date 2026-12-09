"""Tests for IfcBeam / IfcRoofFraming / IfcFasciaBoard cross-section axis rotation in 3D HTML viewer."""

import json
import math
import re
from pathlib import Path

from debim.resolver import SpatialResolver
from debim.schema import (
    BeamPlacement,
    ColumnPlacement,
    Grids,
    IfcBeam,
    IfcColumn,
    IfcSlab,
    Material,
    ProjectInfo,
    ProjectManifest,
    SlabPlacement,
    SpatialStructure,
    Storey,
)
from debim.viewer import generate_viewer_html


def test_viewer_beam_extrude_profiles_rotate_y_then_x(tmp_path: Path):
    """Every ExtrudeGeometry beam profile must rotateY(pi/2) then rotateX(pi/2) so X=length, Y=width, Z=depth."""
    manifest = ProjectManifest(
        project=ProjectInfo(id="BEAM-AXES", name="Beam Axes Test"),
        spatial_structure=SpatialStructure(
            storeys=[Storey(id="L1", name="Ground", elevation=0.0, height=3.0)]
        ),
        grids=Grids(axes_x={"1": 0.0, "2": 4.0}, axes_y={"A": 0.0, "B": 4.0}),
        materials=[
            Material(id="CONC", name="Concrete", category="concrete"),
            Material(id="STEEL", name="Steel", category="steel"),
        ],
        elements=[
            IfcColumn(
                tag="C1",
                material="CONC",
                profile={"shape": "BOX", "width": 0.20, "depth": 0.20},
                placement=ColumnPlacement(grid=("1", "A"), storey="L1"),
            ),
            IfcBeam(
                tag="B-RECT",
                material="STEEL",
                profile={"shape": "BOX", "width": 0.10, "depth": 0.15},
                placement=BeamPlacement(from_grid=("1", "A"), to_grid=("2", "A"), storey="L1"),
            ),
            IfcBeam(
                tag="B-JOIST",
                material="STEEL",
                profile={"shape": "RHS", "width": 0.05, "depth": 0.12, "wall_thickness": 0.004},
                placement=BeamPlacement(
                    from_grid=("1", "A"),
                    to_grid=("2", "A"),
                    storey="L1",
                    offset_z=0.12,
                ),
            ),
            IfcBeam(
                tag="B-LSHAPE",
                material="STEEL",
                profile={"shape": "LSHAPE", "width": 0.075, "depth": 0.100, "thickness": 0.006},
                placement=BeamPlacement(from_grid=("1", "B"), to_grid=("2", "B"), storey="L1"),
            ),
            IfcSlab(
                tag="S1",
                material="CONC",
                thickness=0.15,
                placement=SlabPlacement(
                    boundary=[("1", "A"), ("2", "A"), ("2", "B"), ("1", "B")],
                    storey="L1",
                ),
            ),
        ],
    )

    resolved = SpatialResolver(manifest).resolve()
    html = generate_viewer_html(resolved)

    # 1. Every rotateY(Math.PI / 2) in viewer JS must be immediately followed by rotateX(Math.PI / 2)
    rot_y_matches = list(re.finditer(r"geometry\.rotateY\(Math\.PI\s*/\s*2\);", html))
    assert len(rot_y_matches) == 7
    for m in rot_y_matches:
        after = html[m.end() : m.end() + 80]
        assert "geometry.rotateX(Math.PI / 2);" in after

    # 2. Verify resolved beam dimensions & Z positions (TOP-CENTERLINE: z_center = top_z - depth / 2)
    data_match = re.search(r"const sceneData = (\{.*?\});", html, re.DOTALL)
    assert data_match is not None
    scene_data = json.loads(data_match.group(1))
    by_tag = {e["tag"]: e for e in scene_data["elements"]}

    b_rect = by_tag["B-RECT"]
    assert math.isclose(b_rect["dimensions"]["width"], 0.10, abs_tol=1e-6)
    assert math.isclose(b_rect["dimensions"]["depth"], 0.15, abs_tol=1e-6)
    assert math.isclose(b_rect["dimensions"]["length"], 4.0, abs_tol=1e-6)
    # Storey elevation 0.0 -> top at 0.0, center at 0.0 - 0.15/2 = -0.075
    assert math.isclose(b_rect["position"][2], -0.075, abs_tol=1e-6)

    b_joist = by_tag["B-JOIST"]
    assert math.isclose(b_joist["dimensions"]["width"], 0.05, abs_tol=1e-6)
    assert math.isclose(b_joist["dimensions"]["depth"], 0.12, abs_tol=1e-6)
    # Top at 0.0 + 0.12 = 0.12, center at 0.12 - 0.12/2 = 0.06 -> bottom sits flush at 0.0 on B-RECT top
    assert math.isclose(b_joist["position"][2], 0.06, abs_tol=1e-6)


def test_viewer_camera_coordinates_and_cli_parsing():
    from debim.cli import _parse_xyz_arg

    assert _parse_xyz_arg("10, -8, 6.5", "--camera") == (10.0, -8.0, 6.5)
    assert _parse_xyz_arg(None, "--camera") is None

    manifest = ProjectManifest(
        project=ProjectInfo(id="CAM-TEST", name="Camera Test"),
        spatial_structure=SpatialStructure(
            storeys=[Storey(id="L1", name="Ground", elevation=0.0, height=3.0)]
        ),
        grids=Grids(axes_x={"1": 0.0, "2": 4.0}, axes_y={"A": 0.0, "B": 4.0}),
        materials=[Material(id="CONC", name="Concrete", category="concrete")],
        elements=[
            IfcColumn(
                tag="C1",
                material="CONC",
                profile={"shape": "BOX", "width": 0.2, "depth": 0.2},
                placement=ColumnPlacement(grid=("1", "A"), storey="L1"),
            )
        ],
    )
    html = generate_viewer_html(
        manifest,
        camera_pos=(8.0, -6.0, 5.0),
        camera_target=(2.0, 2.0, 1.5),
        camera_view="iso",
    )
    data_match = re.search(r"const sceneData = (\{.*?\});", html, re.DOTALL)
    assert data_match is not None
    scene_data = json.loads(data_match.group(1))
    assert scene_data["camera"] == {
        "pos": [8.0, -6.0, 5.0],
        "target": [2.0, 2.0, 1.5],
        "view": "iso",
    }
    assert "URLSearchParams(window.location.search)" in html
