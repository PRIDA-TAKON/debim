"""Regression & Rust-vs-Python parity tests for GitHub Issue #604:
- Sloped / gable walls (height_start/height_end, top_profile, clip_to_roof)
- QTO trapezoidal elevation area & STEP IfcArbitraryClosedProfileDef
- Wall & gutter L-corner / T-junction butt-joins in viewer_3d.html
- Stair railing intermediate posts (every 3 steps), DOG_LEG side flip, landing corner post & deduplication
- Window frame/mullion, VOID_OPENING, and IfcSanitaryTerminal tag matching
"""

import json
import math
from pathlib import Path

import ifcopenshell
import ifcopenshell.validate
import pytest

from debim import _core
from debim.qto import calculate_element_qto
from debim.resolver import SpatialResolver
from debim.schema import ProjectManifest


def _viewer_template_text() -> str:
    root = Path(__file__).resolve().parent.parent
    return (root / "src" / "debim" / "templates" / "viewer_3d.html").read_text(encoding="utf-8")


def test_rust_python_parity_sloped_gable_walls_and_clip_to_roof(tmp_path: Path):
    yaml_str = """
project: { id: TEST-604-WALL, name: "Issue 604 Wall Parity" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
    - { id: FL2, name: FL2, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { "X0": 0.0, "X3": 3.0, "X6": 6.0 }
  axes_y: { "Y0": 0.0, "Y4": 4.0 }
materials:
  - { id: WALL_EXT_BRICK, name: "Brick Wall", category: masonry }
  - { id: WALL_CONC, name: "Concrete Wall", category: concrete }
  - { id: ROOF_TILE, name: "Roof Tile", category: finish }
elements:
  - class: IfcWall
    tag: W-SLOPE
    material: WALL_EXT_BRICK
    thickness: 0.15
    height_start: 1.0
    height_end: 3.0
    placement: { storey: FL1, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
  - class: IfcWall
    tag: W-GABLE
    material: WALL_CONC
    thickness: 0.15
    top_profile: [[0.0, 0.5], [3.0, 2.5], [6.0, 0.5]]
    placement: { storey: FL2, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
  - class: IfcRoof
    tag: ROOF-GABLE
    material: ROOF_TILE
    roof_type: GABLE
    pitch_deg: 25.0
    placement:
      storey: FL2
      offset_z: 0.30
      overhang: 0.50
      ridge_orientation: Y
      boundary: [["X0", "Y0"], ["X6", "Y0"], ["X6", "Y4"], ["X0", "Y4"]]
  - class: IfcWall
    tag: W-AUTO-GABLE
    material: WALL_EXT_BRICK
    thickness: 0.15
    clip_to_roof: "ROOF-GABLE"
    placement: { storey: FL2, from_grid: ["X0", "Y4"], to_grid: ["X6", "Y4"] }
"""
    diag = json.loads(_core.validate_yaml(yaml_str, False))
    assert diag["valid"] is True

    ir = json.loads(_core.ir_yaml(yaml_str, False))
    rust_walls = {w["tag"]: w for w in ir["resolved"]["walls"]}

    import yaml
    manifest = ProjectManifest(**yaml.safe_load(yaml_str))
    py_resolved = SpatialResolver(manifest).resolve()
    py_walls = {w.tag: w for w in py_resolved.walls}

    for tag in ("W-SLOPE", "W-GABLE", "W-AUTO-GABLE"):
        rw = rust_walls[tag]
        pw = py_walls[tag]
        assert rw["height"] == pytest.approx(pw.height, abs=1e-4)
        assert len(rw["top_profile"]) == len(pw.top_profile)
        for (rs, rh), (ps, ph) in zip(rw["top_profile"], pw.top_profile):
            assert rs == pytest.approx(ps, abs=1e-4)
            assert rh == pytest.approx(ph, abs=1e-4)

    # QTO parity
    rust_qto = json.loads(_core.qto_yaml(yaml_str, None))
    rust_items = {it["tag"]: it for it in rust_qto["items"]}
    assert rust_items["W-SLOPE"]["area_m2"] == pytest.approx(12.0, rel=1e-5)
    assert rust_items["W-GABLE"]["area_m2"] == pytest.approx(9.0, rel=1e-5)
    assert rust_items["W-GABLE"]["concrete_m3"] == pytest.approx(9.0 * 0.15, rel=1e-5)

    py_qto_slope = calculate_element_qto(py_walls["W-SLOPE"], manifest)
    assert rust_items["W-SLOPE"]["area_m2"] == pytest.approx(py_qto_slope.wall_masonry_area, rel=1e-5)

    # Native IFC4 STEP compilation & ifcopenshell.validate check
    ifc_str = _core.compile_ifc4_yaml(yaml_str, False)
    assert ifc_str.count("IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'WallProfile'") == 3
    ifc_path = tmp_path / "sloped_walls_604.ifc"
    ifc_path.write_text(ifc_str, encoding="utf-8")
    model = ifcopenshell.open(str(ifc_path))
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model, logger)
    assert len(logger.statements) == 0, f"IFC4 validation errors: {logger.statements}"


def test_rust_python_parity_stair_railings_and_dedup():
    yaml_str = """
project: { id: TEST-604-STAIR, name: "Issue 604 Stair Railing Parity" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
    - { id: FL2, name: FL2, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
materials:
  - { id: MAT_CONC, name: "Concrete", category: concrete }
  - { id: STEEL, name: "Steel", category: steel }
elements:
  - class: IfcStair
    tag: ST-DOG
    material: MAT_CONC
    stair_type: DOG_LEG
    width: 1.0
    waist_thickness: 0.15
    flight_steps: [8, 8]
    tread_depth: 0.25
    placement: { grid_anchor: ["1", "A"], from_storey: FL1, to_storey: FL2, orientation: "+Y" }
    railing: { height: 0.90, type: STEEL_HANDRAIL, side: INNER, layout: SINGLE }
  - class: IfcRailing
    tag: GR-TOP
    material: STEEL
    height: 0.90
    post_spacing: 1.0
    placement:
      storey: FL2
      from_grid: ["1", "A"]
      to_grid: ["1", "A"]
      from_offset: [1.05, -0.125, 0.0]
      to_offset: [1.05, -1.125, 0.0]
"""
    ir = json.loads(_core.ir_yaml(yaml_str, False))
    rust_rail = ir["resolved"]["stairs"][0]["railing"]

    import yaml
    manifest = ProjectManifest(**yaml.safe_load(yaml_str))
    py_resolved = SpatialResolver(manifest).resolve()
    py_rail = py_resolved.stairs[0].railing

    assert len(rust_rail["posts"]) == len(py_rail.posts) == 8
    assert len(rust_rail["rails"]) == len(py_rail.rails) == 5
    for (r_base, r_top), (p_base, p_top) in zip(rust_rail["posts"], py_rail.posts):
        for k in range(3):
            assert r_base[k] == pytest.approx(p_base[k], abs=1e-5)
            assert r_top[k] == pytest.approx(p_top[k], abs=1e-5)


def test_rust_ir_pipes_windows_sanitary_and_viewer_template_parity():
    yaml_str = """
project: { id: TEST-604-VIEW, name: "Issue 604 Viewer Parity" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "X0": 0.0, "X6": 6.0 }
  axes_y: { "Y0": 0.0, "Y4": 4.0 }
materials:
  - { id: WALL_MAT, name: "Brick", category: masonry }
  - { id: PVC, name: "PVC", category: finish }
elements:
  - class: IfcWall
    tag: W1
    material: WALL_MAT
    thickness: 0.15
    placement: { storey: FL1, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
    children:
      - class: IfcWindow
        tag: WIN-DBL
        operation_type: DOUBLE_PANEL_VERTICAL
        frame_width: 0.06
        dimensions: { width: 1.8, height: 1.5 }
        sill_height: 0.9
        offset_distance: 2.0
      - class: IfcWindow
        tag: WIN-VOID
        operation_type: VOID_OPENING
        dimensions: { width: 0.3, height: 0.3 }
        sill_height: 2.1
        offset_distance: 4.5
  - class: IfcPipeSegment
    tag: GUTTER-WEST
    system_type: DRAINAGE
    material: PVC
    nominal_diameter: 0.40
    placement:
      storey: FL1
      from_grid: ["X0", "Y0"]
      to_grid: ["X0", "Y4"]
      slope: 0.005
  - class: IfcSanitaryTerminal
    tag: SAN-KIT-SINK
    name: "Kitchen Sink"
    terminal_type: SINK
    predefined_type: SINK
    fixture_type: KITCHEN_SINK
    fixture_name_th: "อ่างล้างจาน"
    material: PVC
    dimensions: { width: 0.78, depth: 0.46, height: 0.22 }
    placement: { storey: FL1, grid: ["X0", "Y0"], offset_x: 1.0, offset_y: 1.0, offset_z: 0.85, rotation: 90 }
"""
    ir = json.loads(_core.ir_yaml(yaml_str, False))
    openings = {o["tag"]: o for o in ir["resolved"]["openings"]}
    assert openings["WIN-DBL"]["operation_type"] == "DOUBLE_PANEL_VERTICAL"
    assert openings["WIN-DBL"]["frame_width"] == pytest.approx(0.06)
    assert openings["WIN-VOID"]["operation_type"] == "VOID_OPENING"

    pipes = ir["resolved"]["pipes"]
    assert len(pipes) == 1
    assert pipes[0]["tag"] == "GUTTER-WEST"
    assert pipes[0]["nominal_diameter"] == pytest.approx(0.40)

    san = ir["resolved"]["proxies"][0]
    assert san["fixture_type"] == "KITCHEN_SINK"
    assert san["predefined_type"] == "SINK"
    assert san["fixture_name_th"] == "อ่างล้างจาน"
    assert san["rotation_deg"] == pytest.approx(90.0)

    tpl = _viewer_template_text()
    assert "isSlopedWall" in tpl
    assert "wallJoins" in tpl
    assert "gutterJoins" in tpl
    assert "createRainGutter" in tpl
    assert "hasCenterMullion" in tpl
    assert "isVoidOpening" in tpl
    assert "px.fixture_type, px.predefined_type, px.tag, px.fixture_name_th" in tpl
