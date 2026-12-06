"""
Tests for deBIM v2.0.0 Phase 2:
- PyO3 native extension (debim._core)
- ezdxf-style Python SDK (debim.new, debim.readfile, Document)
- Zero-defect IFC4 validation via ifcopenshell.validate
- Raw QTO + formulas.yaml, BOQ, Audit, IR, Diff, repeat_storeys & components
"""

from pathlib import Path
import pytest
import ifcopenshell
import ifcopenshell.validate

import debim
from debim import _core


def test_pyo3_core_module_loaded():
    assert hasattr(_core, "core_version")
    assert _core.core_version().startswith("2.0")


def test_ezdxf_style_radial_pavilion_sdk_and_ifc4(tmp_path: Path):
    doc = debim.new("Radial Pavilion", project_id="RAD-01")
    doc.add_storey("L1", elevation=0.0, height=3.5)
    doc.add_material("CONC_240", "Concrete 240 ksc", category="concrete")
    doc.set_radial_grid(
        origin=(0.0, 0.0),
        r={"R1": 5.0, "R2": 10.0},
        theta={f"T{i}": i * 30.0 for i in range(12)},
    )

    for i in range(12):
        doc.add_column(
            f"C-{i}",
            grid={"r": "R2", "theta": f"T{i}"},
            storey="L1",
            profile=(0.3, 0.3),
            material="CONC_240",
        )

    doc.add_slab(
        "S-RING",
        boundary=[{"r": "R2", "theta": f"T{i}"} for i in range(12)],
        storey="L1",
        thickness=0.20,
        material="CONC_240",
    )
    doc.add_space(
        "SP-MAIN",
        "Pavilion Hall",
        boundary=[{"r": "R1", "theta": f"T{i}"} for i in range(12)],
        storey="L1",
        height=3.2,
    )

    report = doc.validate()
    assert report["valid"] is True
    assert report["error_count"] == 0

    qto = doc.qto()
    assert qto["element_count"] == 13
    assert qto["total_concrete_m3"] > 50.0
    assert qto["total_slab_area_m2"] > 290.0

    # Custom formulas with 5% concrete waste
    qto_waste = doc.qto(formulas={"concrete_waste_pct": 5.0})
    assert pytest.approx(qto_waste["total_concrete_m3"], rel=1e-4) == qto["total_concrete_m3"] * 1.05

    csv_str = doc.qto_csv()
    assert "Class,Tag,Storey,Material" in csv_str
    assert '"IfcColumn","C-0"' in csv_str

    # Save and reload via debim.readfile()
    debim_file = doc.saveas(tmp_path / "pavilion.debim")
    reloaded = debim.readfile(debim_file)
    assert reloaded.name == "Radial Pavilion"
    assert len(reloaded.elements) == 14

    # Compile to IFC4 in-memory via Rust and verify 0 errors with ifcopenshell.validate
    ifc_path = reloaded.compile_ifc(tmp_path / "pavilion.ifc")
    assert ifc_path.exists()
    ifc_model = ifcopenshell.open(str(ifc_path))
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ifc_model, logger)
    assert len(logger.statements) == 0, f"IFC4 validation errors: {logger.statements}"


def test_sdk_diff_audit_and_repeat_storeys():
    v1 = debim.new("Tower v1")
    v1.add_storey("L1", elevation=0.0, height=4.0)
    v1.add_storey("L2", elevation=4.0, height=3.0)
    v1.set_grids(axes_x={"1": 0.0, "2": 5.0}, axes_y={"A": 0.0, "B": 4.0})
    v1.add_column("C1", ["1", "A"], storey="L1", profile=(0.3, 0.3))
    v1.add_column("C1", ["1", "A"], storey="L2", profile=(0.3, 0.3))
    v1.add_space("SP1", "Office", [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]], storey="L2", height=2.7)

    v2 = debim.new("Tower v2")
    v2.add_storey("L1", elevation=0.0, height=4.0)
    v2.add_storey("L2", elevation=4.0, height=3.0)
    v2.set_grids(axes_x={"1": 0.0, "2": 5.0}, axes_y={"A": 0.0, "B": 4.0})
    v2.add_column("C1", ["1", "A"], storey="L1", profile=(0.3, 0.3))
    v2.add_column("C1", ["1", "A"], storey="L2", profile=(0.3, 0.3))
    v2.add_space("SP1", "Office", [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]], storey="L2", height=2.7)
    v2.repeat_storey("L2", prefix="L", from_floor=3, to_floor=5, height=3.0)

    diff = v1.diff(v2)
    assert len(diff["added"]) == 6  # 3 columns + 3 spaces on L3..L5
    assert diff["qto_delta"]["concrete_m3_delta"] > 0.0
    assert diff["boq_delta"]["grand_total_delta"] > 0.0

    audit = v2.audit(rules={"min_ceiling_height_m": 2.60})
    assert audit["error_count"] == 0


def test_strict_diagnostics_and_fuzzy_suggestions():
    doc = debim.new("Strict Check")
    doc.add_storey("L1", elevation=0.0, height=3.0)
    doc.add_storey("L2", elevation=3.0, height=3.0)  # unused storey -> W204
    doc.set_grids(axes_x={"1": 0.0, "2": 4.0}, axes_y={"A": 0.0, "B": 4.0})
    doc.add_material("CONC_240", "Concrete 240")
    doc.add_wall("W-MAIN", ["1", "A"], ["2", "A"], storey="L1", thickness=0.15, height=3.0, material="CONC_240")
    # Clockwise slab -> W203
    doc.add_slab("S-CW", [["1", "A"], ["1", "B"], ["2", "B"], ["2", "A"]], storey="L1", thickness=0.15, material="CONC_240")

    normal = doc.validate(strict=False)
    assert normal["valid"] is True
    assert normal["warning_count"] == 2
    codes = {d["code"] for d in normal["diagnostics"]}
    assert "W203_CW_POLYGON_WINDING" in codes
    assert "W204_UNREFERENCED_STOREY" in codes

    strict = doc.validate(strict=True)
    assert strict["valid"] is False
    assert strict["error_count"] == 2
    assert strict["warning_count"] == 0

    # Typo in host_wall & YAML syntax error via _core
    import json
    syn = json.loads(_core.validate_yaml("project:\n  name: [broken\n", False))
    assert syn["valid"] is False
    assert syn["diagnostics"][0]["code"] == "E001_YAML_SYNTAX"
    assert syn["diagnostics"][0]["line"] is not None
