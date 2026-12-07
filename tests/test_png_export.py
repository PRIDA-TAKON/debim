"""Tests for Issue #574: headless PNG preview export for floor plans and 3D views."""

from pathlib import Path

from debim.cli import build_parser
from debim.draw.png_export import export_cad_png, screenshot_viewer_html
from debim.viewer import generate_viewer_html


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _write_sample_manifest(tmp_path: Path) -> Path:
    manifest = tmp_path / "sample.debim"
    manifest.write_text(
        """
project: { id: P-574, name: PNG Preview Test }
spatial_structure:
  storeys:
    - { id: L0, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { A: 0.0, B: 6.0 }
  axes_y: { "1": 0.0, "2": 4.0 }
materials:
  - { id: CONC, name: Concrete, category: concrete, unit_cost_ref: CONC-01 }
elements:
  - class: IfcColumn
    tag: C1
    material: CONC
    profile: { shape: BOX, width: 0.3, depth: 0.3 }
    placement: { grid: ["A", "1"], base_storey: L0, height: 3.0 }
  - class: IfcWall
    tag: W1
    material: CONC
    thickness: 0.2
    height: 3.0
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0 }
""",
        encoding="utf-8",
    )
    return manifest


def test_export_cad_png_creates_valid_png(tmp_path: Path):
    manifest = _write_sample_manifest(tmp_path)
    out_png = tmp_path / "plan.png"
    res = export_cad_png(manifest, out_png, drawing_type="floor_plan", width=800, height=600)
    assert res == out_png
    assert out_png.exists()
    data = out_png.read_bytes()
    assert data.startswith(PNG_SIGNATURE)
    assert len(data) > 500


def test_view_screenshot_creates_valid_png(tmp_path: Path):
    manifest = _write_sample_manifest(tmp_path)
    html = generate_viewer_html(manifest, live_reload=False)
    out_png = tmp_path / "preview3d.png"
    res = screenshot_viewer_html(html, out_png, width=800, height=600, wait_ms=500)
    assert res == out_png
    assert out_png.exists()
    data = out_png.read_bytes()
    assert data.startswith(PNG_SIGNATURE)
    assert len(data) > 500


def test_cli_export_png_and_view_screenshot_flags(tmp_path: Path):
    manifest = _write_sample_manifest(tmp_path)
    parser = build_parser()

    plan_png = tmp_path / "cli_plan.png"
    args_exp = parser.parse_args(["export", "-m", str(manifest), "-f", "png", "-t", "floor_plan", "-o", str(plan_png)])
    args_exp.func(args_exp)
    assert plan_png.exists() and plan_png.read_bytes().startswith(PNG_SIGNATURE)

    view_png = tmp_path / "cli_3d.png"
    args_view = parser.parse_args(["view", "-m", str(manifest), "--screenshot", str(view_png)])
    args_view.func(args_view)
    assert view_png.exists() and view_png.read_bytes().startswith(PNG_SIGNATURE)
