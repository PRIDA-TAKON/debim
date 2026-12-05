"""
Tests for deBIM v2.0.0 Phase 3:
- debim calc (calc_structural.yaml / calc_electrical.yaml over JSON IR)
- debim spec compile (spec_map.yaml -> Markdown)
- debim draw dxf --style dxf_style.yaml (direct .debim -> styled 2D DXF)
- Lightweight IR-driven HTML 3D viewer
- Complete debim import (IFC4 -> .debim round-trip)
"""

from pathlib import Path
import ezdxf
import ifcopenshell
import ifcopenshell.validate

import debim

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "src" / "debim" / "templates"


def test_phase3_calc_structural_and_electrical():
    doc = debim.readfile(TEMPLATES_DIR / "project_house.debim")

    struct_report = doc.calc(TEMPLATES_DIR / "calc_structural.yaml")
    assert struct_report["discipline"] == "structural"
    assert struct_report["summary"]["ultimate_gravity_load_kn"] > 0.0
    assert len(struct_report["checks"]) >= 6

    elec_report = doc.calc(TEMPLATES_DIR / "calc_electrical.yaml")
    assert elec_report["discipline"] == "electrical"
    assert elec_report["summary"]["total_connected_va"] > 0.0
    assert elec_report["summary"]["selected_main_breaker_a"] >= 16.0
    assert elec_report["summary"]["selected_transformer_kva"] >= 50.0


def test_phase3_spec_compile_markdown(tmp_path: Path):
    doc = debim.readfile(TEMPLATES_DIR / "project_house.debim")
    out_md = tmp_path / "spec_book.md"
    md = doc.compile_spec(TEMPLATES_DIR / "spec_map.yaml", output_path=out_md)

    assert out_md.exists()
    assert "Section 03 30 00" in md
    assert "Section 04 22 00" in md
    assert "Section 08 11 00" in md
    assert "C1-1A" in md
    assert "D-01" in md


def test_phase3_styled_dxf_export_cartesian_and_radial(tmp_path: Path):
    # 1. Cartesian house with dxf_style.yaml
    house = debim.readfile(TEMPLATES_DIR / "project_house.debim")
    dxf_house = house.export_dxf(
        tmp_path / "house_plan.dxf",
        style=TEMPLATES_DIR / "dxf_style.yaml",
        storey="L1",
    )
    assert dxf_house.exists()

    dwg = ezdxf.readfile(str(dxf_house))
    assert "THAI_STD" in dwg.styles
    assert "S-COLS" in dwg.layers
    assert "A-WALL" in dwg.layers
    assert "A-GRID" in dwg.layers
    assert "A-ANNO-TEXT" in dwg.layers
    msp = dwg.modelspace()
    assert len(list(msp.query("LWPOLYLINE"))) >= 10
    assert len(list(msp.query("HATCH"))) >= 6
    assert len(list(msp.query("MTEXT"))) >= 2

    # 2. Radial pavilion with dxf_style.yaml
    radial = debim.readfile(TEMPLATES_DIR / "project_radial.debim")
    dxf_radial = radial.export_dxf(
        tmp_path / "radial_plan.dxf",
        style=TEMPLATES_DIR / "dxf_style.yaml",
        storey="L1",
    )
    assert dxf_radial.exists()
    rdwg = ezdxf.readfile(str(dxf_radial))
    assert len(list(rdwg.modelspace().query("CIRCLE"))) >= 2


def test_phase3_ir_html_3d_viewer(tmp_path: Path):
    doc = debim.readfile(TEMPLATES_DIR / "project_house.debim")
    html_path = doc.export_html_3d(tmp_path / "house_3d.html")
    assert html_path.exists()
    content = html_path.read_text(encoding="utf-8")
    assert "deBIM v2.0 3D Viewer" in content
    assert "Starter Modern House" in content
    assert "OrbitControls" in content
    assert "C1-1A" in content


def test_phase3_ifc_import_roundtrip(tmp_path: Path):
    # Compile starter house to zero-defect IFC4 via Rust core
    doc = debim.readfile(TEMPLATES_DIR / "project_house.debim")
    ifc_path = doc.compile_ifc(tmp_path / "roundtrip.ifc")

    # Verify zero IFC4 validation errors
    m = ifcopenshell.open(str(ifc_path))
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(m, logger)
    assert len(logger.statements) == 0

    # Import IFC4 back into a v2.0 Document
    imported_debim = tmp_path / "imported.debim"
    imported_doc = debim.import_ifc(ifc_path, output_path=imported_debim)
    assert imported_debim.exists()
    assert len(imported_doc.elements) > 0
    assert len(imported_doc.storeys) >= 1
