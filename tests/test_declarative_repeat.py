"""Tests for Issue #570: declarative repeat, repeat_grid, and $for syntax in .debim YAML."""

from pathlib import Path
import pytest

from debim.loader import expand_declarative_loops, load_manifest


def test_option_a_repeat_2d_array(tmp_path: Path):
    manifest_yaml = """
project: { id: P-570-A, name: Church on the Water Pews }
spatial_structure:
  storeys:
    - { id: L0, name: Ground, elevation: 0.0, height: 3.5 }
grids:
  axes_x: { A: 0.0, B: 10.0 }
  axes_y: { "1": 0.0, "2": 10.0 }
materials:
  - { id: TIMBER_PEW, name: Timber, category: wood, unit_cost_ref: WOOD-01 }
elements:
  - class: IfcFurniture
    tag_template: "FN-01-R{row}-{col}"
    material: TIMBER_PEW
    dimensions: { width: 2.50, depth: 0.45, height: 0.50 }
    repeat:
      rows: { count: 2, start: 3.80, step_x: 3.40 }
      cols: { count: 5, start: 1.80, step_y: 1.45 }
    placement:
      position: ["{x}", "{y}", 0.0]
      storey: L0
"""
    p = tmp_path / "pews.debim"
    p.write_text(manifest_yaml, encoding="utf-8")
    manifest = load_manifest(p)
    assert len(manifest.elements) == 10
    assert manifest.elements[0].tag == "FN-01-R1-1"
    assert manifest.elements[0].placement.position == pytest.approx((3.80, 1.80, 0.0))
    assert manifest.elements[-1].tag == "FN-01-R2-5"
    assert manifest.elements[-1].placement.position == pytest.approx((7.20, 7.60, 0.0))


def test_option_b_repeat_grid(tmp_path: Path):
    manifest_yaml = """
project: { id: P-570-B, name: Perimeter Columns }
spatial_structure:
  storeys:
    - { id: L1, name: First, elevation: 0.0, height: 5.6 }
grids:
  axes_x: { A: 0.0, M1: 5.0, B: 10.0 }
  axes_y: { "2": 0.0, M2: 5.0, "3": 10.0 }
materials:
  - { id: CONC_ANDO, name: Concrete, category: concrete, unit_cost_ref: CONC-01 }
elements:
  - class: IfcColumn
    tag_template: "COL-{gx}{gy}"
    material: CONC_ANDO
    profile: { shape: BOX, width: 0.90, depth: 0.90 }
    repeat_grid:
      points: [["A","2"], ["M1","2"], ["B","2"], ["A","M2"], ["B","M2"], ["A","3"], ["M1","3"], ["B","3"]]
      base_storey: L1
"""
    p = tmp_path / "cols.debim"
    p.write_text(manifest_yaml, encoding="utf-8")
    manifest = load_manifest(p)
    assert len(manifest.elements) == 8
    tags = [e.tag for e in manifest.elements]
    assert tags == ["COL-A2", "COL-M12", "COL-B2", "COL-AM2", "COL-BM2", "COL-A3", "COL-M13", "COL-B3"]
    assert manifest.elements[0].placement.grid == ("A", "2")
    assert manifest.elements[0].placement.base_storey == "L1"


def test_option_c_dollar_for_cartesian(tmp_path: Path):
    manifest_yaml = """
project: { id: P-570-C, name: Dollar For Pews }
spatial_structure:
  storeys:
    - { id: L0, name: Ground, elevation: 0.0, height: 3.5 }
grids:
  axes_x: { A: 0.0, B: 10.0 }
  axes_y: { "1": 0.0, "2": 10.0 }
materials:
  - { id: TIMBER_PEW, name: Timber, category: wood, unit_cost_ref: WOOD-01 }
elements:
  - $for: { x: [3.8, 7.2], y: [1.80, 3.25, 4.70, 6.15, 7.60] }
    template:
      class: IfcFurniture
      tag: "FN-01-{i}"
      material: TIMBER_PEW
      dimensions: { width: 2.50, depth: 0.45, height: 0.50 }
      placement: { position: ["{x}", "{y}", 0.0], storey: L0 }
"""
    p = tmp_path / "for_pews.debim"
    p.write_text(manifest_yaml, encoding="utf-8")
    manifest = load_manifest(p)
    assert len(manifest.elements) == 10
    assert manifest.elements[0].tag == "FN-01-1"
    assert manifest.elements[0].placement.position == pytest.approx((3.8, 1.80, 0.0))
    assert manifest.elements[9].tag == "FN-01-10"
    assert manifest.elements[9].placement.position == pytest.approx((7.2, 7.60, 0.0))


def test_plain_manifest_unchanged():
    raw = {"elements": [{"class": "IfcWall", "tag": "W1"}]}
    out = expand_declarative_loops(raw)
    assert out["elements"] == [{"class": "IfcWall", "tag": "W1"}]
