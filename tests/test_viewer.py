"""
Unit tests for 3D Viewer generator and local HTTP server (debim.viewer)
"""

import re
from pathlib import Path
from cli_runner import CliRunner
from debim.cli import app
from debim.schema import load_manifest
from debim.viewer import generate_viewer_html

runner = CliRunner()


def test_generate_viewer_html_from_path(sample_project_path: Path):
    html = generate_viewer_html(sample_project_path)
    assert "<!DOCTYPE html>" in html
    assert "three.min.js" in html
    assert "OrbitControls.js" in html

    # Check element tags requirement: C-A1, B-A1_B1, W-A1_A2, D1
    assert "C-A1" in html
    assert "B-A1_B1" in html
    assert "W-A1_A2" in html
    assert "D1" in html

    # Check hierarchical layer tree UI
    assert "Hierarchical Layer Explorer" in html
    assert "layerTreeRoot" in html
    assert "buildLayerTree" in html
    assert "renderLayerTree" in html

    # Check 3D Measurement Tool & ISO Camera default
    assert "toggleMeasureTool" in html
    assert "clearMeasurements" in html
    assert "measure-btn" in html
    assert "Default: ISO View" in html

    # Check project metadata
    assert "Townhouse-Feasibility" in html
    assert "PRJ-2026-001" in html


def test_generate_viewer_html_from_manifest_object(sample_project_path: Path):
    manifest = load_manifest(sample_project_path)
    html = generate_viewer_html(manifest)
    assert "<!DOCTYPE html>" in html
    assert "C-A1" in html
    assert "B-A1_B1" in html


def test_roof_framing_and_fascia_3d_rendering(tmp_path: Path):
    manifest_yaml = tmp_path / "roof_project.yaml"
    manifest_yaml.write_text(
        """
schema: IFC4-Minimal
project:
  id: PRJ-TEST-ROOF
  name: Roof 3D Framing Test
  units:
    length: METER
spatial_structure:
  storeys:
    - id: L1
      name: "Level 1"
      elevation: 0.0
      height: 3.0
grids:
  axes_x:
    "1": 0.0
    "2": 6.0
  axes_y:
    "A": 0.0
    "B": 4.0
materials:
  - id: STEEL_SS400
    name: Structural Steel
    category: STEEL
    unit_cost_ref: MAT-STEEL-01
elements:
  - class: IfcRoof
    tag: ROOF-01
    material: STEEL_SS400
    roof_type: HIP
    placement:
      boundary:
        - ["1", "A"]
        - ["2", "A"]
        - ["2", "B"]
        - ["1", "B"]
      storey: L1
      overhang: 0.8
    covering:
      tile_type: CONCRETE_TILE
      pitch: 30.0
      fascia_board: true
    framing:
      truss_type: STEEL_TRUSS
      material: STEEL_SS400
      spacing: 1.0
      purlin_spacing: 0.50
"""
    )

    manifest = load_manifest(manifest_yaml)
    html = generate_viewer_html(manifest)

    # Check 3D volumetric framing members and fascia elements
    assert "IfcRoofFraming" in html
    assert "IfcFasciaBoard" in html
    assert "direction_vector_3d" in html
    assert "architecture/roofs/covering" in html
    assert "architecture/roofs/framing" in html
    assert "architecture/roofs/fascia" in html
    assert "ไม้เชิงชาย (Fascia Board)" in html
    assert "ISHAPE" in html or "USHAPE" in html or "RHS" in html


def test_skirting_and_cladding_rendering(tmp_path: Path):
    manifest_yaml = tmp_path / "project.yaml"
    manifest_yaml.write_text(
        """
schema: IFC4-Minimal
project:
  id: PRJ-TEST-COVERING
  name: Covering Test Project
  units:
    length: METER
spatial_structure:
  storeys:
    - id: L1
      name: "Level 1"
      elevation: 0.0
      height: 3.5
grids:
  axes_x:
    "1": 0.0
    "2": 4.0
  axes_y:
    "A": 0.0
    "B": 5.0
materials:
  - id: MAT_WOOD
    name: Wood Finish
    category: FINISH
    unit_cost_ref: REF_WOOD
elements:
  - class: IfcCovering
    tag: SKIRT-1
    covering_type: SKIRTING
    material: MAT_WOOD
    thickness: 0.015
    placement:
      storey: L1
      boundary:
        - ["1", "A"]
        - ["2", "A"]
        - ["2", "B"]
        - ["1", "B"]
  - class: IfcCovering
    tag: CLAD-1
    covering_type: CLADDING
    material: MAT_WOOD
    thickness: 0.02
    placement:
      storey: L1
      boundary:
        - ["1", "A"]
        - ["2", "A"]
"""
    )

    manifest = load_manifest(manifest_yaml)
    html = generate_viewer_html(manifest)

    assert "SKIRT-1" in html
    assert "CLAD-1" in html
    assert "architecture/finishes/skirting" in html
    assert "architecture/finishes/cladding" in html
    assert "Skirting" in html
    assert "Cladding" in html


def test_cli_view_help():
    result = runner.invoke(app, ["view", "--help"])
    assert result.exit_code == 0
    clean_output = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", result.output)
    assert "--manifest" in clean_output or "-m" in clean_output
    assert "--port" in clean_output or "-p" in clean_output
    assert "--no-browser" in clean_output or "no-browser" in clean_output


def test_cli_view_missing_manifest():
    result = runner.invoke(app, ["view", "--manifest", "non_existent.yaml"])
    assert result.exit_code == 1
    assert "Error" in result.output


def test_viewer_live_reload_script_injection(sample_project_path: Path):
    html = generate_viewer_html(sample_project_path, live_reload=True)
    assert "/api/version" in html
    assert "debim Live Hot-Reload Watcher" in html
    assert "sessionStorage.setItem('debim_cam_state'" in html


def test_door_parametric_assembly_viewer_rendering(sample_project_path: Path):
    html = generate_viewer_html(sample_project_path)
    assert "IfcDoor" in html
    assert "casing_width" in html
    assert "frame_thickness" in html
    assert "data.class === \"IfcDoor\"" in html


def test_viewer_cartesian_and_radial_grids_payload_and_layers(tmp_path: Path):
    import json
    import re

    manifest_path = tmp_path / "radial_cartesian.debim"
    manifest_path.write_text(
        """
project:
  id: PROJ-RADIAL-VIEWER
  name: Radial & Cartesian Grid Viewer Test
spatial_structure:
  storeys:
    - id: S1
      name: Ground Floor
      elevation: 0.0
      height: 3.5
grids:
  axes_x:
    A: -6.0
    B: 0.0
    C: 6.0
  axes_y:
    "1": -6.0
    "2": 0.0
    "3": 6.0
  radial:
    origin: [0.0, 0.0]
    axes_r:
      R1: 2.5
      R2: 5.0
    axes_theta:
      T1: 0.0
      T2: 45.0
      T3: 90.0
      T4: 135.0
      T5: 180.0
      T6: 225.0
      T7: 270.0
      T8: 315.0
  radial_grids:
    annex:
      origin: [10.0, 0.0]
      axes_r:
        AR1: 2.0
      axes_theta:
        AT1: 0.0
        AT2: 90.0
materials:
  - id: CONCRETE
    name: Concrete C30
    category: Concrete
elements:
  - class: IfcColumn
    tag: C1
    material: CONCRETE
    profile:
      shape: BOX
      width: 0.4
      depth: 0.4
    placement:
      storey: S1
      grid: [B, "2"]
""",
        encoding="utf-8",
    )

    html = generate_viewer_html(manifest_path)

    # 1. Verify JSON payload includes Cartesian, radial, and radial_grids
    m = re.search(r"const sceneData = (\{.*?\});\s*\n", html, re.DOTALL)
    assert m is not None, "Could not locate embedded sceneData JSON"
    scene_data = json.loads(m.group(1))
    assert scene_data["grids"]["axes_x"] == {"A": -6.0, "B": 0.0, "C": 6.0}
    assert scene_data["grids"]["axes_y"] == {"1": -6.0, "2": 0.0, "3": 6.0}
    assert scene_data["grids"]["radial"]["origin"] == [0.0, 0.0]
    assert scene_data["grids"]["radial"]["axes_r"] == {"R1": 2.5, "R2": 5.0}
    assert len(scene_data["grids"]["radial"]["axes_theta"]) == 8
    assert "annex" in scene_data["grids"]["radial_grids"]
    assert scene_data["grids"]["radial_grids"]["annex"]["origin"] == [10.0, 0.0]

    # 2. Verify Three.js groups and Hierarchical Layer Explorer sub-layers
    assert "const cartesianGridGroup = new THREE.Group();" in html
    assert "const radialGridGroup = new THREE.Group();" in html
    assert "const radialGridGroups = {};" in html
    assert "general/grids/cartesian" in html
    assert 'path: "general/grids/" + rName' in html
    assert "cartesianGridGroup.visible = gridsChecked && gridsNode.children[\"cartesian\"].checked;" in html
    assert "rgGroup.visible = gridsChecked && gridsNode.children[rName].checked;" in html


def test_cli_view_export_with_radial_and_cartesian_grids(tmp_path: Path):
    from debim.cli import main

    manifest_path = tmp_path / "project.debim"
    out_html = tmp_path / "out.html"
    manifest_path.write_text(
        """
project:
  id: PROJ-CLI-RADIAL
  name: CLI Radial Viewer Test
spatial_structure:
  storeys:
    - id: L1
      name: Level 1
      elevation: 0.0
      height: 3.0
grids:
  axes_x:
    A: 0.0
    B: 6.0
  axes_y:
    "1": 0.0
    "2": 6.0
  radial:
    origin: [0.0, 0.0]
    axes_r:
      R1: 3.0
    axes_theta:
      T1: 0.0
      T2: 45.0
      T3: 90.0
      T4: 135.0
      T5: 180.0
      T6: 225.0
      T7: 270.0
      T8: 315.0
materials:
  - id: CONCRETE
    name: Concrete C30
    category: Concrete
elements: []
""",
        encoding="utf-8",
    )

    rc = main(["view", str(manifest_path), "-e", str(out_html), "--no-browser"])
    assert rc == 0 or rc is None
    assert out_html.exists()
    content = out_html.read_text(encoding="utf-8")
    assert '"radial": {"origin": [0.0, 0.0]' in content or '"radial":' in content
    assert "cartesianGridGroup" in content
    assert "radialGridGroup" in content


def test_viewer_radial_sub_grids_payload_and_distinct_styling(tmp_path: Path):
    import json
    import re
    import pytest

    manifest_path = tmp_path / "radial_sub_grids.debim"
    manifest_path.write_text(
        """
project:
  id: PROJ-RADIAL-SUBGRID-VIEWER
  name: Radial SubGrid Viewer Test
spatial_structure:
  storeys:
    - id: L1
      name: Ground
      elevation: 0.0
      height: 3.5
grids:
  radial:
    origin: [1.0, 2.0]
    axes_r:
      R1: 4.0
    axes_theta:
      G01: 0.0
      G04: 90.0
  sub_grids:
    axes_r:
      R1_WALL: "R1 + 0.075"
    axes_theta:
      G04_OFF: "G04 + 2.5"
materials:
  - id: ELEC
    name: Electrical
    category: electrical
elements:
  - class: IfcLightFixture
    tag: LF-SUB
    material: ELEC
    placement:
      grid: ["R1_WALL", "G04_OFF"]
      storey: L1
      offset_z: 3.0
""",
        encoding="utf-8",
    )

    html = generate_viewer_html(manifest_path)

    m = re.search(r"const sceneData = (\{.*?\});\s*\n", html, re.DOTALL)
    assert m is not None, "Could not locate embedded sceneData JSON"
    scene_data = json.loads(m.group(1))
    rad = scene_data["grids"]["radial"]
    assert rad["origin"] == [1.0, 2.0]
    assert rad["axes_r"] == {"R1": 4.0}
    assert rad["axes_theta"] == {"G01": 0.0, "G04": 90.0}
    assert rad["sub_axes_r"]["R1_WALL"] == pytest.approx(4.075)
    assert rad["sub_axes_theta"]["G04_OFF"] == pytest.approx(92.5)

    # Distinct radial sub-grid Three.js materials and layer explorer sub-group
    assert "radialSubRingMat" in html
    assert "radialSubSpokeMat" in html
    assert "radialSubGridGroups" in html
    assert "drawRadialRings(subRgGroup" in html
    assert "drawRadialSpokes(subRgGroup" in html
    assert 'path: "general/grids/" + rName + "/sub_grids"' in html


def test_generate_viewer_html_use_rust_unified_template(tmp_path: Path):
    manifest_path = tmp_path / "rust_viewer.debim"
    manifest_path.write_text(
        """
schema: IFC4-Minimal
project:
  id: PRJ-RUST-VIEW
  name: Rust Unified Viewer Test
  units:
    length: METER
spatial_structure:
  storeys:
    - id: L1
      name: "Level 1"
      elevation: 0.0
      height: 3.0
grids:
  axes_x:
    "1": 0.0
    "2": 4.0
  axes_y:
    "A": 0.0
    "B": 4.0
materials:
  - id: CONC
    name: Concrete
    category: CONCRETE
elements:
  - class: IfcColumn
    tag: C-RUST-1
    material: CONC
    profile:
      shape: BOX
      width: 0.30
      depth: 0.30
    placement:
      grid: ["1", "A"]
      base_storey: L1
      top_storey: L1
""",
        encoding="utf-8",
    )

    html_from_path = generate_viewer_html(manifest_path, use_rust=True)
    assert "deBIM v2.0 3D Viewer" in html_from_path
    assert "C-RUST-1" in html_from_path
    assert "const IR =" in html_from_path

    manifest_obj = load_manifest(manifest_path)
    html_from_obj = generate_viewer_html(manifest_obj, legacy_python=False)
    assert "deBIM v2.0 3D Viewer" in html_from_obj
    assert "C-RUST-1" in html_from_obj
    assert "const IR =" in html_from_obj


def test_wheel_includes_lowpoly_primitives_js(tmp_path: Path, monkeypatch):
    """Regression test: package-data & built wheel must bundle lowpoly_primitives.js so 3D pipes don't degrade to lines."""
    import importlib.util
    import tomllib
    import zipfile
    from pathlib import PurePosixPath

    repo_root = Path(__file__).resolve().parent.parent
    debim_pkg_dir = repo_root / "src" / "debim"
    pyproject_data = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    pkg_data = pyproject_data["tool"]["setuptools"]["package-data"]["debim"]

    lowpoly_src = debim_pkg_dir / "templates" / "lowpoly_primitives.js"
    assert lowpoly_src.exists()
    js_text = lowpoly_src.read_text(encoding="utf-8")
    assert "function createDebimLowPolyFactory" in js_text
    assert "createPipeRun" in js_text

    # Every .js asset under src/debim must be matched by at least one package-data glob
    js_files = sorted(debim_pkg_dir.rglob("*.js"))
    assert js_files, "Expected JS template assets under src/debim"
    for js_file in js_files:
        rel_posix = PurePosixPath(js_file.relative_to(debim_pkg_dir).as_posix())
        assert any(rel_posix.match(pat) for pat in pkg_data), (
            f"{rel_posix} is not matched by [tool.setuptools.package-data] in pyproject.toml: {pkg_data}"
        )

    # When setuptools is available, also build an actual wheel and inspect its zip entries
    if importlib.util.find_spec("setuptools") is not None:
        from setuptools import build_meta

        wheel_dir = tmp_path / "wheel_out"
        wheel_dir.mkdir()
        monkeypatch.chdir(repo_root)
        wheel_name = build_meta.build_wheel(str(wheel_dir))
        wheel_path = wheel_dir / wheel_name
        assert wheel_path.exists()

        with zipfile.ZipFile(wheel_path) as zf:
            names = set(zf.namelist())
            assert "debim/templates/lowpoly_primitives.js" in names
            assert "debim/templates/viewer_3d.html" in names
            assert "debim/docs/templates/builders/builders_mep.js" in names
            bundled_js = zf.read("debim/templates/lowpoly_primitives.js").decode("utf-8")
            assert "function createDebimLowPolyFactory" in bundled_js
            assert "createPipeRun" in bundled_js
