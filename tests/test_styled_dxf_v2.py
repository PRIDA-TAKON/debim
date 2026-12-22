"""Tests for v2.3.0 styled_dxf.py upgrades."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

import ezdxf
import pytest

from debim.draw.styled_dxf import export_ir_to_styled_dxf

_VERIFY_SPEC = importlib.util.spec_from_file_location(
    "verify_dxf",
    str(Path(__file__).resolve().parent.parent / "scripts" / "verify_dxf.py"),
)
_VERIFY_MOD = importlib.util.module_from_spec(_VERIFY_SPEC)
assert _VERIFY_SPEC is not None and _VERIFY_SPEC.loader is not None
_VERIFY_SPEC.loader.exec_module(_VERIFY_MOD)
verify_dxf_file = _VERIFY_MOD.verify_dxf_file


def _sample_ir() -> dict:
    return {
        "project": {"id": "PRJ-01", "name": "Test House"},
        "resolved": {
            "storeys": [{"id": "L1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}],
            "grids": {"axes_x": {"1": 0.0, "2": 10.0}, "axes_y": {"A": 0.0, "B": 8.0}},
            "slabs": [
                {
                    "tag": "SL-1",
                    "storey": "L1",
                    "boundary": [[0.0, 0.0], [10.0, 0.0], [10.0, 8.0], [0.0, 8.0]],
                }
            ],
            "walls": [
                {"tag": "W-1", "storey": "L1", "start": [0.0, 0.0], "end": [10.0, 0.0], "thickness": 0.15}
            ],
            "columns": [
                {"tag": "C-1", "storey": "L1", "x": 0.0, "y": 0.0, "width": 0.3, "depth": 0.3, "rotation_deg": 0.0}
            ],
            "beams": [
                {"tag": "B-1", "storey": "L1", "start": [0.0, 0.0], "end": [10.0, 0.0]}
            ],
            "openings": [
                {"tag": "D-1", "class": "IfcDoor", "storey": "L1", "host_wall": "W-1", "width": 0.9, "dxf_block": "AC_UNIT"}
            ],
            "spaces": [
                {
                    "tag": "SP-1",
                    "name": "Living",
                    "storey": "L1",
                    "area": 80.0,
                    "boundary": [[0.0, 0.0], [10.0, 0.0], [10.0, 8.0], [0.0, 8.0]],
                }
            ],
            "mep": [
                {"tag": "AC-1", "class": "IfcUnitaryEquipment", "storey": "L1", "x": 2.0, "y": 2.0, "width": 0.8, "depth": 0.3, "dxf_block": "AC_UNIT"}
            ],
        },
    }


def _make_block_lib(path: Path) -> Path:
    lib = ezdxf.new("R2010")
    blk = lib.blocks.new("AC_UNIT")
    blk.add_lwpolyline([(-400, -150), (400, -150), (400, 150), (-400, 150)], close=True)
    lib.saveas(str(path))
    return path


def _make_title_block(path: Path) -> Path:
    tb = ezdxf.new("R2010")
    msp = tb.modelspace()
    msp.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    msp.add_text("{{PROJECT_NAME}}", dxfattribs={"insert": (20, 20), "height": 5.0})
    msp.add_attdef("SHEET_NO", (350, 20), dxfattribs={"height": 5.0})
    tb.saveas(str(path))
    return path


def test_xdata_tags_and_per_element_dxf_block(tmp_path: Path):
    lib_path = _make_block_lib(tmp_path / "lib.dxf")
    out = export_ir_to_styled_dxf(
        _sample_ir(),
        tmp_path / "out.dxf",
        style={"blocks": {"library_dxf": str(lib_path)}},
        storey="L1",
    )
    dwg = ezdxf.readfile(str(out))
    assert "DEBIM" in dwg.appids

    inserts = list(dwg.modelspace().query("INSERT"))
    assert any(ins.dxf.name == "AC_UNIT" for ins in inserts)

    tags = set()
    for ent in dwg.modelspace():
        if ent.has_xdata("DEBIM"):
            for code, val in ent.get_xdata("DEBIM"):
                if code == 1000 and str(val).startswith("tag="):
                    tags.add(str(val).split("=", 1)[1])
    assert {"SL-1", "W-1", "C-1", "B-1", "D-1", "SP-1", "AC-1"}.issubset(tags)

    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"] is True, report


def test_paper_viewport_overflow_policies_and_title_block(tmp_path: Path, caplog):
    tb_path = _make_title_block(tmp_path / "tb_a3.dxf")
    style = {
        "paper": {"size": "A3", "orientation": "landscape"},
        "scale": "1:20",  # 10m -> 500mm on paper -> overflows A3 printable area
        "overflow": "warn_clip",
        "viewport": {"center": {"grid": ["1", "A"]}},
        "title_block": {"A3": str(tb_path)},
    }
    with caplog.at_level(logging.WARNING, logger="debim.dxf"):
        out = export_ir_to_styled_dxf(_sample_ir(), tmp_path / "overflow_warn.dxf", style=style, storey="L1", sheet="A-101")
    assert any("W_SHEET_OVERFLOW" in rec.message for rec in caplog.records)

    dwg = ezdxf.readfile(str(out))
    assert "A-101" in dwg.layouts
    layout = dwg.layouts.get("A-101")
    vps = list(layout.query("VIEWPORT"))
    assert len(vps) >= 1

    # Check title block placeholder replaced
    tb_blk = dwg.blocks.get("DEBIM_TTLB_A3")
    texts = [e.dxf.text for e in tb_blk.query("TEXT")]
    assert "Test House" in texts
    refs = list(layout.query("INSERT"))
    assert refs and refs[0].get_attrib_text("SHEET_NO") == "A-101"

    # error policy raises ValueError
    style_err = dict(style, overflow="error")
    with pytest.raises(ValueError, match="W_SHEET_OVERFLOW"):
        export_ir_to_styled_dxf(_sample_ir(), tmp_path / "overflow_err.dxf", style=style_err, storey="L1", sheet="A-101")

    # auto_fit succeeds without warning
    caplog.clear()
    style_fit = dict(style, overflow="auto_fit")
    with caplog.at_level(logging.WARNING, logger="debim.dxf"):
        export_ir_to_styled_dxf(_sample_ir(), tmp_path / "overflow_fit.dxf", style=style_fit, storey="L1", sheet="A-101")
    assert not any("W_SHEET_OVERFLOW" in rec.message for rec in caplog.records)


def test_sheet_matrix_filter_and_custom_script_hook(tmp_path: Path):
    hook = tmp_path / "custom_plot.py"
    hook.write_text(
        "def plot(doc, ir, style, sheet):\n"
        "    doc.modelspace().add_text('HOOK_OK', dxfattribs={'insert': (0, 0), 'layer': 'A-ANNO-TEXT'})\n",
        encoding="utf-8",
    )
    out = export_ir_to_styled_dxf(
        _sample_ir(),
        tmp_path / "s101.dxf",
        storey="L1",
        sheet="S-101",
        script=hook,
    )
    dwg = ezdxf.readfile(str(out))
    classes = set()
    for ent in dwg.modelspace():
        if ent.has_xdata("DEBIM"):
            for code, val in ent.get_xdata("DEBIM"):
                if code == 1000 and str(val).startswith("class="):
                    classes.add(str(val).split("=", 1)[1])
    assert "IfcColumn" in classes or "IfcSlab" in classes
    assert "IfcSpace" not in classes
    assert any(t.dxf.text == "HOOK_OK" for t in dwg.modelspace().query("TEXT"))


@pytest.mark.parametrize(
    "unit,expected_insunits,expected_dimdec,expected_span",
    [
        ("mm", 4, 0, 10000.0),
        ("cm", 5, 1, 1000.0),
        ("m", 6, 2, 10.0),
        ("in", 1, 2, 10.0 / 0.0254),
        ("ft", 2, 2, 10.0 / 0.3048),
    ],
)
def test_supported_drawing_units_and_dim_format(
    tmp_path: Path, unit: str, expected_insunits: int, expected_dimdec: int, expected_span: float
):
    out = export_ir_to_styled_dxf(
        _sample_ir(),
        tmp_path / f"plan_{unit}.dxf",
        style={"units": unit},
        storey="L1",
    )
    dwg = ezdxf.readfile(str(out))
    assert dwg.header["$INSUNITS"] == expected_insunits
    dims = list(dwg.modelspace().query("DIMENSION"))
    assert len(dims) >= 1
    x_dim = dims[0]
    assert pytest.approx(x_dim.get_measurement(), rel=1e-4) == expected_span
    assert x_dim.override().get("dimdec") == expected_dimdec


def test_roof_plan_a110_all_roofs_gutters_downspouts_and_strict_layers(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-R1", "name": "Roof Test House"},
        "resolved": {
            "storeys": [
                {"id": "Ground", "name": "Ground", "elevation": 0.0, "height": 0.5},
                {"id": "FL2", "name": "FL2", "elevation": 3.5, "height": 3.0},
                {"id": "Roof", "name": "Roof", "elevation": 6.5, "height": 2.5},
            ],
            "grids": {"axes_x": {"X2": 2.0, "X5": 5.0, "X8": 8.0}, "axes_y": {"Y2": 2.0, "Y8": 8.0, "Y14": 14.0}},
            "roofs": [
                {
                    "tag": "ROOF-MAIN-HIP",
                    "storey": "Roof",
                    "roof_type": "HIP",
                    "pitch_deg": 25.0,
                    "elevation": 6.8,
                    "overhang": 1.3,
                    "ridge_orientation": "Y",
                    "boundary": [[2.0, 8.0], [8.0, 8.0], [8.0, 14.0], [2.0, 14.0]],
                },
                {
                    "tag": "ROOF-FRONT-GABLE",
                    "storey": "FL2",
                    "roof_type": "GABLE",
                    "pitch_deg": 25.0,
                    "elevation": 3.8,
                    "overhang": 0.9,
                    "ridge_orientation": "Y",
                    "boundary": [[2.0, 2.0], [8.0, 2.0], [8.0, 7.1], [2.0, 7.1]],
                },
            ],
            "pipes": [
                {
                    "tag": "GUTTER-MAIN-WEST",
                    "storey": "Roof",
                    "nominal_diameter": 0.4,
                    "start_point": [0.7, 15.3, 6.79],
                    "end_point": [0.7, 6.7, 6.73],
                },
                {
                    "tag": "RW-DS-MAIN-SW-VERT",
                    "storey": "Ground",
                    "nominal_diameter": 0.075,
                    "start_point": [1.82, 8.2, 5.67],
                    "end_point": [1.82, 8.2, -0.4],
                },
            ],
        },
    }
    out = export_ir_to_styled_dxf(ir, tmp_path / "A-110.dxf", style={"units": "m"}, sheet="A-110")
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()

    # Both roofs across FL2 and Roof storeys must appear, with WIPEOUT on A-ROOF (never layer 0)
    tags = set()
    for ent in msp:
        assert ent.dxf.layer != "0", f"Entity {ent.dxftype()} landed on layer 0"
        if ent.has_xdata("DEBIM"):
            for code, val in ent.get_xdata("DEBIM"):
                if code == 1000 and str(val).startswith("tag="):
                    tags.add(str(val).split("=", 1)[1])
    assert {"ROOF-MAIN-HIP", "ROOF-FRONT-GABLE", "GUTTER-MAIN-WEST", "RW-DS-MAIN-SW-VERT"}.issubset(tags)

    # Gutters and downspouts on A-GUTTER layer (drain circles directly on gutter, no elbow lines)
    gutter_ents = [e for e in msp if e.dxf.layer == "A-GUTTER"]
    assert len(gutter_ents) >= 3
    assert len(list(msp.query('CIRCLE[layer=="A-GUTTER"]'))) >= 2

    # Hidden overlapped lower-roof segments rendered as DASHED
    dashed_roof_lines = [e for e in msp.query("LINE") if e.dxf.layer == "A-ROOF" and e.dxf.linetype == "DASHED"]
    assert len(dashed_roof_lines) >= 1

    # SLOPE 25° labels on all 4 hip faces + 2 gable faces = 6
    slope_texts = [t.dxf.text for t in msp.query("TEXT") if "SLOPE 25" in t.dxf.text]
    assert len(slope_texts) == 6

    # Roof legend replaces finish legend
    mtexts = [m.text for m in msp.query("MTEXT")]
    assert any("ROOF LEGEND" in txt for txt in mtexts)
    assert not any("FINISH LEGEND" in txt for txt in mtexts)

    # Passes 5-metric automated verifier with --strict-layers
    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"] is True, report


def _structural_ir() -> dict:
    return {
        "project": {"id": "PRJ-S1", "name": "Struct Test House"},
        "resolved": {
            "storeys": [
                {"id": "Ground", "name": "Ground", "elevation": 0.0, "height": 0.5},
                {"id": "FL1", "name": "FL1", "elevation": 0.5, "height": 3.0},
                {"id": "FL2", "name": "FL2", "elevation": 3.5, "height": 3.0},
            ],
            "grids": {
                "axes_x": {"X1": 0.0, "X2": 4.0, "X3": 8.0},
                "axes_y": {"Y1": 0.0, "Y2": 5.0},
            },
            "footings": [
                {"tag": "F1-1", "storey": "Ground", "position": [0.0, 0.0, -1.0], "width": 0.6, "depth": 0.6, "thickness": 0.4, "material": "CONC_STR_240"},
                {"tag": "F1-2", "storey": "Ground", "position": [4.0, 0.0, -1.0], "width": 1.0, "depth": 1.0, "thickness": 0.5, "material": "CONC_STR_240"},
                {"tag": "F1-3", "storey": "Ground", "position": [8.0, 0.0, -1.0], "width": 1.0, "depth": 1.0, "thickness": 0.5, "material": "CONC_STR_240"},
            ],
            "columns": [
                {"tag": "POLE-ELEC-WOOD-01", "storey": "Ground", "x": 8.5, "y": -0.5, "width": 0.2, "depth": 0.2, "material": "WOOD_POLE"},
                {"tag": "C-GND-1", "storey": "Ground", "x": 0.0, "y": 0.0, "width": 0.2, "depth": 0.2, "material": "CONC_STR_240"},
                {"tag": "C-GND-2", "storey": "Ground", "x": 4.0, "y": 0.0, "width": 0.2, "depth": 0.2, "material": "CONC_STR_240"},
                {"tag": "C-GND-3", "storey": "Ground", "x": 8.0, "y": 0.0, "width": 0.2, "depth": 0.2, "material": "CONC_STR_240"},
                {"tag": "C-FL2-1", "storey": "FL2", "x": 0.0, "y": 0.0, "width": 0.2, "depth": 0.2, "material": "CONC_STR_240"},
                {"tag": "C-FL2-2", "storey": "FL2", "x": 4.0, "y": 0.0, "width": 0.2, "depth": 0.2, "material": "CONC_STR_240"},
            ],
            "beams": [
                {"tag": "B-FL1-A", "storey": "Ground", "start": [0.0, 0.0, 0.0], "end": [4.0, 0.0, 0.0], "width": 0.2, "depth": 0.4, "material": "CONC_STR_240"},
                {"tag": "B-FL1-B", "storey": "FL1", "start": [4.0, 0.0, 0.5], "end": [8.0, 0.0, 0.5], "width": 0.2, "depth": 0.45, "material": "CONC_STR_240"},
                {"tag": "B-FL2-A", "storey": "FL2", "start": [0.0, 0.0, 3.5], "end": [4.0, 0.0, 3.5], "width": 0.2, "depth": 0.4, "material": "CONC_STR_240"},
                {"tag": "B-FL2-B", "storey": "FL2", "start": [4.0, 0.0, 3.5], "end": [8.0, 0.0, 3.5], "width": 0.2, "depth": 0.4, "material": "STEEL_SS400"},
            ],
            "slabs": [
                {"tag": "SLAB-FL1-FINISH", "storey": "FL1", "boundary": [[0.0, 0.0], [4.0, 0.0], [4.0, 5.0], [0.0, 5.0]], "elevation": 0.5, "thickness": 0.05, "material": "FLOOR_FINISH"},
                {"tag": "STR-SLAB-FL1-MAIN", "storey": "FL1", "boundary": [[0.0, 0.0], [4.0, 0.0], [4.0, 5.0], [0.0, 5.0]], "elevation": 0.45, "thickness": 0.1, "material": "CONC_STR_240"},
                {"tag": "SLAB-FL2-FINISH", "storey": "FL2", "boundary": [[0.0, 0.0], [4.0, 0.0], [4.0, 5.0], [0.0, 5.0]], "elevation": 3.5, "thickness": 0.05, "material": "FLOOR_FINISH"},
                {"tag": "STR-SLAB-FL2-MAIN", "storey": "FL2", "boundary": [[0.0, 0.0], [4.0, 0.0], [4.0, 5.0], [0.0, 5.0]], "elevation": 3.45, "thickness": 0.1, "material": "CONC_STR_240"},
            ],
        },
    }


def test_structural_sheets_s101_s102_s103_double_line_beams_and_legend(tmp_path: Path):
    ir = _structural_ir()

    # S-101: Foundation Plan (clean footing rectangles + stub columns, F1/F2 & C1 marks, no diagonals, no piles)
    p101 = export_ir_to_styled_dxf(ir, tmp_path / "S-101.dxf", style={"units": "m"}, sheet="S-101")
    d101 = ezdxf.readfile(str(p101))
    m101 = d101.modelspace()
    f_polys = [e for e in m101.query("LWPOLYLINE") if e.dxf.layer == "S-FNDN"]
    assert len(f_polys) == 3  # 3 footing outer rectangles only (no inner pedestal / diagonals)
    f_lines = [e for e in m101.query("LINE") if e.dxf.layer == "S-FNDN"]
    assert len(f_lines) == 0  # no diagonal lines inside footings
    assert all(e.dxf.layer != "0" for e in m101)
    t101 = [t.dxf.text for t in m101.query("TEXT")]
    assert "F1" in t101 and "F2" in t101 and "C1" in t101
    mt101 = [m.text for m in m101.query("MTEXT")]
    assert any("STRUCTURAL LEGEND" in txt for txt in mt101)
    assert not any("FINISH LEGEND" in txt for txt in mt101)
    assert verify_dxf_file(p101, strict_layers=True)["passed"] is True

    # S-102: Ground Beam & Stub Column Plan (double-line beams across Ground+FL1 trimmed to columns, no WOOD_POLE)
    p102 = export_ir_to_styled_dxf(ir, tmp_path / "S-102.dxf", style={"units": "m"}, sheet="S-102")
    d102 = ezdxf.readfile(str(p102))
    m102 = d102.modelspace()
    b_polys = [e for e in m102.query("LWPOLYLINE") if e.dxf.layer == "S-BEAM"]
    assert len(b_polys) == 2  # both B-FL1-A (Ground) and B-FL1-B (FL1) as double-line closed polylines
    # Beam B-FL1-A starts at x=0.0, column C-GND-1 has width=0.2 -> trimmed start must be x=0.1
    b_xs = [p[0] for p in b_polys[0].get_points("xy")]
    assert min(b_xs) >= 0.099 and max(b_xs) <= 3.901
    tags_102 = set()
    for ent in m102:
        if ent.has_xdata("DEBIM"):
            for code, val in ent.get_xdata("DEBIM"):
                if code == 1000 and str(val).startswith("tag="):
                    tags_102.add(str(val).split("=", 1)[1])
    assert "POLE-ELEC-WOOD-01" not in tags_102
    assert "SLAB-FL1-FINISH" not in tags_102
    assert {"B-FL1-A", "B-FL1-B", "C-GND-1", "STR-SLAB-FL1-MAIN"}.issubset(tags_102)
    t102 = [t.dxf.text for t in m102.query("TEXT")]
    assert any(txt.startswith("GB") for txt in t102)
    assert "C1" in t102
    assert verify_dxf_file(p102, strict_layers=True)["passed"] is True

    # S-103: FL2 Structural Framing & Slab Plan (double-line B1/SB1 beams, S1 slab, no FLOOR_FINISH)
    p103 = export_ir_to_styled_dxf(ir, tmp_path / "S-103.dxf", style={"units": "m"}, storey="FL2", sheet="S-103")
    d103 = ezdxf.readfile(str(p103))
    m103 = d103.modelspace()
    tags_103 = set()
    for ent in m103:
        if ent.has_xdata("DEBIM"):
            for code, val in ent.get_xdata("DEBIM"):
                if code == 1000 and str(val).startswith("tag="):
                    tags_103.add(str(val).split("=", 1)[1])
    assert "SLAB-FL2-FINISH" not in tags_103
    assert {"B-FL2-A", "B-FL2-B", "C-FL2-1", "STR-SLAB-FL2-MAIN"}.issubset(tags_103)
    t103 = [t.dxf.text for t in m103.query("TEXT")]
    assert "B1" in t103 and "SB1" in t103
    assert verify_dxf_file(p103, strict_layers=True)["passed"] is True


def test_roof_framing_plan_s110_no_wipeout_dashed_roof_ref(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-S110", "name": "Roof Framing House"},
        "resolved": {
            "storeys": [
                {"id": "FL2", "name": "FL2", "elevation": 3.5, "height": 3.0},
                {"id": "Roof", "name": "Roof", "elevation": 6.5, "height": 2.5},
            ],
            "grids": {"axes_x": {"X2": 2.0, "X8": 8.0}, "axes_y": {"Y8": 8.0, "Y14": 14.0}},
            "columns": [
                {"tag": "SC-ROOF-1", "storey": "Roof", "x": 2.0, "y": 8.0, "width": 0.15, "depth": 0.15, "material": "STEEL_SS400"},
                {"tag": "SC-ROOF-2", "storey": "Roof", "x": 8.0, "y": 8.0, "width": 0.15, "depth": 0.15, "material": "STEEL_SS400"},
            ],
            "beams": [
                {"tag": "B-ROOF-1", "storey": "Roof", "start": [2.0, 8.0, 6.5], "end": [8.0, 8.0, 6.5], "width": 0.2, "depth": 0.4, "material": "CONC_STR_240"},
                {"tag": "SB-ROOF-1", "storey": "Roof", "start": [2.0, 8.0, 6.5], "end": [8.0, 8.0, 6.5], "width": 0.2, "depth": 0.4, "material": "STEEL_SS400"},
            ],
            "roofs": [
                {
                    "tag": "ROOF-MAIN-HIP",
                    "storey": "Roof",
                    "roof_type": "HIP",
                    "pitch_deg": 25.0,
                    "elevation": 6.8,
                    "overhang": 1.3,
                    "ridge_orientation": "Y",
                    "boundary": [[2.0, 8.0], [8.0, 8.0], [8.0, 14.0], [2.0, 14.0]],
                }
            ],
            "pipes": [
                {"tag": "GUTTER-MAIN", "storey": "Roof", "nominal_diameter": 0.4, "start_point": [0.7, 15.3, 6.8], "end_point": [0.7, 6.7, 6.7]},
                {"tag": "RW-DS-MAIN-VERT", "storey": "FL2", "nominal_diameter": 0.075, "start_point": [1.8, 8.2, 5.7], "end_point": [1.8, 8.2, 0.0]},
            ],
        },
    }
    p110 = export_ir_to_styled_dxf(ir, tmp_path / "S-110.dxf", style={"units": "m"}, sheet="S-110")
    d110 = ezdxf.readfile(str(p110))
    m110 = d110.modelspace()
    assert all(e.dxf.layer != "0" for e in m110)
    # No WIPEOUT in modelspace covering roof structure, no gutters/DS
    assert len(list(m110.query("WIPEOUT"))) == 0
    assert len([e for e in m110 if e.dxf.layer == "A-GUTTER"]) == 0
    # Roof outline drawn DASHED as reference + rafters & purlins on S-TRUSS
    roof_polys = [e for e in m110.query("LWPOLYLINE") if e.dxf.layer == "A-ROOF"]
    assert len(roof_polys) == 1 and roof_polys[0].dxf.linetype == "DASHED"
    truss_lines = [e for e in m110.query("LINE") if e.dxf.layer == "S-TRUSS"]
    assert len(truss_lines) >= 20  # ridge + 4 hip rafters + jack/common rafters + concentric purlins
    # Combined B1/SB1 beam tag + C1 column tag + STRUCTURAL LEGEND with rafters/purlins
    texts = [t.dxf.text for t in m110.query("TEXT")]
    assert "B1/SB1" in texts and "C1" in texts
    mtexts = [m.text for m in m110.query("MTEXT")]
    assert any("STRUCTURAL LEGEND" in m and "จันทัน" in m and "แป" in m for m in mtexts)
    assert any("R1 จันทัน" in m for m in mtexts)
    assert any("PL1 แป" in m for m in mtexts)
    assert any("HR1/RG1" in m for m in mtexts)
    assert verify_dxf_file(p110, strict_layers=True)["passed"] is True


def test_structural_detail_sheets_s501_s502_s503(tmp_path: Path):
    ir = _structural_ir()
    ir["resolved"]["proxies"] = [
        {"tag": "P-1", "class": "IfcPile", "storey": "Ground", "position": [0.0, 0.0, -7.0], "width": 0.2, "depth": 0.2, "height": 6.0, "material": "CONC_PILE"},
        {"tag": "P-2", "class": "IfcPile", "storey": "Ground", "position": [4.0, -0.3, -7.0], "width": 0.2, "depth": 0.2, "height": 6.0, "material": "CONC_PILE"},
        {"tag": "P-3", "class": "IfcPile", "storey": "Ground", "position": [4.0, 0.3, -7.0], "width": 0.2, "depth": 0.2, "height": 6.0, "material": "CONC_PILE"},
    ]

    # S-501: Footing & Pile Cap Details (top view + section + piles + rebar + soil layers)
    p501 = export_ir_to_styled_dxf(ir, tmp_path / "S-501.dxf", style={"units": "m"}, sheet="S-501")
    d501 = ezdxf.readfile(str(p501))
    m501 = d501.modelspace()
    assert all(e.dxf.layer != "0" for e in m501)
    assert len([e for e in m501 if e.dxf.layer == "S-PILE"]) >= 4
    assert len([e for e in m501 if e.dxf.layer == "S-REBR"]) >= 6
    assert len([e for e in m501 if e.dxf.layer == "S-SOIL"]) >= 4
    assert verify_dxf_file(p501, strict_layers=True)["passed"] is True

    # S-502: Column cross-section details
    p502 = export_ir_to_styled_dxf(ir, tmp_path / "S-502.dxf", style={"units": "m"}, sheet="S-502")
    d502 = ezdxf.readfile(str(p502))
    m502 = d502.modelspace()
    assert all(e.dxf.layer != "0" for e in m502)
    assert len([e for e in m502 if e.dxf.layer == "S-COLS"]) >= 1
    assert len([e for e in m502 if e.dxf.layer == "S-REBR"]) >= 4
    assert verify_dxf_file(p502, strict_layers=True)["passed"] is True

    # S-503: Beam cross-section details (RC + steel H/I)
    p503 = export_ir_to_styled_dxf(ir, tmp_path / "S-503.dxf", style={"units": "m"}, sheet="S-503")
    d503 = ezdxf.readfile(str(p503))
    m503 = d503.modelspace()
    assert all(e.dxf.layer != "0" for e in m503)
    assert len([e for e in m503 if e.dxf.layer == "S-BEAM"]) >= 3
    assert len([e for e in m503 if e.dxf.layer == "S-REBR"]) >= 4
    assert verify_dxf_file(p503, strict_layers=True)["passed"] is True


def _mep_ir() -> dict:
    return {
        "project": {"id": "PRJ-MEP", "name": "MEP Test House"},
        "resolved": {
            "storeys": [
                {"id": "Ground", "name": "Ground", "elevation": 0.0, "height": 0.5},
                {"id": "FL1", "name": "FL1", "elevation": 0.5, "height": 3.0},
                {"id": "FL2", "name": "FL2", "elevation": 3.5, "height": 3.0},
            ],
            "grids": {
                "axes_x": {"X1": 0.0, "X2": 8.0},
                "axes_y": {"Y1": 0.0, "Y2": 10.0},
            },
            "walls": [
                {"tag": "W-1", "storey": "FL1", "start": [0.0, 0.0], "end": [8.0, 0.0], "thickness": 0.15},
                {"tag": "W-2", "storey": "FL2", "start": [0.0, 0.0], "end": [8.0, 0.0], "thickness": 0.15},
            ],
            "spaces": [
                {"tag": "SP-LIV", "name": "Living", "storey": "FL1", "area": 40.0, "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 5.0], [0.0, 5.0]]},
                {"tag": "SP-BED", "name": "Bedroom 1", "storey": "FL2", "area": 40.0, "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 5.0], [0.0, 5.0]]},
            ],
            "proxies": [
                {"tag": "DB-FL1-MAIN", "class": "IfcDistributionBoard", "storey": "FL1", "position": [0.5, 5.0, 1.8], "width": 0.15, "depth": 0.35, "name": "Main DB"},
                {"tag": "LGT-FL1-01", "class": "IfcLightFixture", "storey": "FL1", "position": [2.0, 2.5, 3.0], "width": 0.15, "depth": 0.15, "name": "LED Downlight 12W"},
                {"tag": "SW-FL1-01", "class": "IfcSwitchingDevice", "storey": "FL1", "position": [1.0, 0.2, 1.5], "width": 0.08, "depth": 0.04, "name": "Switch"},
                {"tag": "OUT-FL1-01", "class": "IfcOutlet", "storey": "FL1", "position": [4.0, 0.2, 0.4], "width": 0.12, "depth": 0.04, "name": "Outlet"},
                {"tag": "OUT-GND-PUMP", "class": "IfcOutlet", "storey": "FL1", "position": [0.5, 8.0, 0.5], "width": 0.08, "depth": 0.04, "name": "Pump Outlet"},
                {"tag": "LGT-FL2-01", "class": "IfcLightFixture", "storey": "FL2", "position": [2.0, 2.5, 6.0], "width": 0.15, "depth": 0.15, "name": "LED Downlight 9W"},
                {"tag": "OUT-FL2-01", "class": "IfcOutlet", "storey": "FL2", "position": [4.0, 0.2, 3.9], "width": 0.12, "depth": 0.04, "name": "Outlet FL2"},
                {"tag": "SAN-FL1-WC", "class": "IfcSanitaryTerminal", "storey": "FL1", "position": [1.0, 7.0, 0.5], "width": 0.7, "depth": 0.4, "name": "WC FL1"},
                {"tag": "TANK-GND-WATER-1500L", "class": "IfcBuildingElementProxy", "storey": "FL1", "position": [3.0, 8.5, 0.45], "width": 1.1, "depth": 1.1, "name": "PE Water Tank 1,500L"},
                {"tag": "PUMP-GND-AUTO-01", "class": "IfcBuildingElementProxy", "storey": "FL1", "position": [2.2, 8.0, 0.45], "width": 0.38, "depth": 0.34, "name": "Water Pump 250W"},
                {"tag": "WTR-VALVE-2IN", "class": "IfcBuildingElementProxy", "storey": "Ground", "position": [1.5, -0.5, 0.15], "width": 0.12, "depth": 0.12, "name": "Isolation Valve"},
                {"tag": "WTR-METER-01", "class": "IfcBuildingElementProxy", "storey": "Ground", "position": [1.5, -0.25, 0.15], "width": 0.15, "depth": 0.25, "name": "Water Meter"},
                {"tag": "TANK-GND-SEPTIC-1600L", "class": "IfcBuildingElementProxy", "storey": "Ground", "position": [2.6, 11.0, -1.45], "width": 1.25, "depth": 1.25, "name": "Septic Tank SAT 1,600L"},
                {"tag": "DRAIN-MH-01", "class": "IfcBuildingElementProxy", "storey": "Ground", "position": [0.6, -0.6, -1.0], "width": 0.8, "depth": 0.8, "name": "Manhole"},
                {"tag": "SAN-FL2-BASIN", "class": "IfcSanitaryTerminal", "storey": "FL2", "position": [1.0, 7.0, 3.9], "width": 0.45, "depth": 0.55, "name": "Basin FL2"},
                {"tag": "AC-FL1-LIV-IN", "class": "IfcUnitaryEquipment", "storey": "FL1", "position": [7.5, 2.5, 2.6], "width": 0.95, "depth": 0.22, "height": 0.30, "name": "AC 18,000 BTU"},
                {"tag": "AC-FL1-LIV-OUT", "class": "IfcUnitaryEquipment", "storey": "FL1", "position": [8.3, 2.5, 1.1], "width": 0.80, "depth": 0.30, "height": 0.55, "name": "CDU 18,000 BTU"},
                {"tag": "AC-FL2-BED-IN", "class": "IfcUnitaryEquipment", "storey": "FL2", "position": [3.5, 0.3, 5.6], "width": 0.85, "depth": 0.22, "height": 0.29, "name": "AC 12,000 BTU"},
                {"tag": "AC-FL2-BED-OUT", "class": "IfcUnitaryEquipment", "storey": "FL2", "position": [3.5, -0.3, 4.1], "width": 0.78, "depth": 0.28, "height": 0.52, "name": "CDU 12,000 BTU"},
            ],
            "pipes": [
                {"tag": "COND-FL1-LGT", "storey": "FL1", "system_type": "LIGHTING", "nominal_diameter": 0.016, "waypoints": [[0.5, 5.0, 3.0], [2.0, 5.0, 3.0], [2.0, 2.5, 3.0]]},
                {"tag": "COND-FL1-PWR", "storey": "FL1", "system_type": "POWER", "nominal_diameter": 0.02, "waypoints": [[0.5, 5.0, 3.0], [4.0, 0.2, 3.0]]},
                {"tag": "ELEC-MAIN-UG", "storey": "Ground", "system_type": "POWER", "nominal_diameter": 0.032, "waypoints": [[0.5, 0.0, -0.5], [0.5, 5.0, 1.8]]},
                {"tag": "COND-FL2-LGT", "storey": "FL2", "system_type": "LIGHTING", "nominal_diameter": 0.016, "waypoints": [[0.5, 5.0, 6.0], [2.0, 2.5, 6.0]]},
                {"tag": "PIPE-CW-FL1", "storey": "FL1", "system_type": "COLD_WATER", "nominal_diameter": 0.02, "waypoints": [[0.5, 7.0, 0.6], [1.0, 7.0, 0.6]]},
                {"tag": "PIPE-CW-FL2", "storey": "FL2", "system_type": "COLD_WATER", "nominal_diameter": 0.02, "waypoints": [[0.5, 7.0, 3.9], [1.0, 7.0, 3.9]]},
                {"tag": "PIPE-SOIL-FL1", "storey": "FL1", "system_type": "SOIL", "nominal_diameter": 0.10, "waypoints": [[1.0, 7.0, 0.45], [0.0, 7.0, 0.35]]},
                {"tag": "PIPE-WASTE-FL2", "storey": "FL2", "system_type": "WASTE", "nominal_diameter": 0.05, "waypoints": [[1.0, 7.0, 3.8], [0.0, 7.0, 3.7]]},
                {"tag": "REF-FL1-LIV", "storey": "FL1", "system_type": "REFRIGERANT", "nominal_diameter": 0.016, "waypoints": [[7.5, 2.5, 2.5], [8.3, 2.5, 2.5]]},
                {"tag": "CONDENSATE-FL1-LIV", "storey": "FL1", "system_type": "CONDENSATE", "nominal_diameter": 0.02, "waypoints": [[7.5, 2.5, 2.45], [8.3, 2.5, 0.1]]},
                {"tag": "REF-FL2-BED", "storey": "FL2", "system_type": "REFRIGERANT", "nominal_diameter": 0.013, "waypoints": [[3.5, 0.3, 5.5], [3.5, -0.3, 5.5]]},
                {"tag": "CONDENSATE-FL2-BED", "storey": "FL2", "system_type": "CONDENSATE", "nominal_diameter": 0.02, "waypoints": [[3.5, 0.3, 5.45], [3.5, -0.3, 3.6]]},
            ],
        },
    }


def test_mep_plans_and_diagrams_strict_layers(tmp_path: Path):
    ir = _mep_ir()
    sheets = [
        ("E-101", "E-LIGHT"),
        ("E-102", "E-LIGHT"),
        ("E-111", "E-POWER"),
        ("E-112", "E-POWER"),
        ("E-601", "E-DIAG"),
        ("E-602", "E-ANNO-TEXT"),
        ("SN-111", "SN-SUPPLY"),
        ("SN-112", "SN-SUPPLY"),
        ("SN-121", "SN-DRAIN"),
        ("SN-122", "SN-DRAIN"),
        ("SN-601", "SN-SUPPLY"),
        ("AC-101", "AC-EQUIP"),
        ("AC-102", "AC-EQUIP"),
        ("AC-601", "AC-ANNO-TEXT"),
        ("AC-602", "AC-PIPE"),
    ]
    for sheet_id, required_layer in sheets:
        out = export_ir_to_styled_dxf(ir, tmp_path / f"{sheet_id}.dxf", style={"units": "m"}, sheet=sheet_id)
        dwg = ezdxf.readfile(str(out))
        msp = dwg.modelspace()
        assert all(e.dxf.layer != "0" for e in msp), f"{sheet_id} has entity on layer 0"
        assert any(e.dxf.layer == required_layer for e in msp), f"{sheet_id} missing layer {required_layer}"
        report = verify_dxf_file(out, strict_layers=True)
        assert report["passed"] is True, f"{sheet_id} failed verify: {report}"
        if sheet_id in ("SN-111", "SN-121"):
            tags = set()
            for ent in msp:
                if ent.has_xdata("DEBIM"):
                    for code, val in ent.get_xdata("DEBIM"):
                        if code == 1000 and str(val).startswith("tag="):
                            tags.add(str(val).split("=", 1)[1])
            if sheet_id == "SN-111":
                assert {"TANK-GND-WATER-1500L", "PUMP-GND-AUTO-01", "WTR-VALVE-2IN", "WTR-METER-01"}.issubset(tags)
            else:
                assert {"TANK-GND-SEPTIC-1600L", "DRAIN-MH-01"}.issubset(tags)
        if sheet_id == "E-101":
            # Verify electrical conduit 90-deg corner is rounded via LWPOLYLINE bulge arc
            e_wires = [e for e in msp.query("LWPOLYLINE") if e.dxf.layer == "E-WIRE"]
            assert any(abs(pt[4]) > 0.1 for pl in e_wires for pt in pl.get_points("xyseb"))
