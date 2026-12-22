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


def _elev_section_ir() -> dict:
    return {
        "project": {"id": "PRJ-EL", "name": "Elevation & Section Test House"},
        "resolved": {
            "storeys": [
                {"id": "Ground", "name": "Ground", "elevation": 0.0, "height": 0.5},
                {"id": "FL1", "name": "FL1", "elevation": 0.5, "height": 3.0},
                {"id": "FL2", "name": "FL2", "elevation": 3.5, "height": 3.0},
                {"id": "Roof", "name": "Roof", "elevation": 6.5, "height": 2.0},
            ],
            "grids": {
                "axes_x": {"X1": 0.0, "X2": 4.0, "X3": 8.0},
                "axes_y": {"Y1": 0.0, "Y2": 5.0, "Y3": 10.0},
            },
            "walls": [
                {"tag": "W-FL1-EXT-FRONT", "storey": "FL1", "start": [0.0, 0.0, 0.5], "end": [8.0, 0.0, 0.5], "thickness": 0.15, "height": 3.0, "material": "WALL_EXT_BRICK"},
                {"tag": "W-FL1-EXT-REAR", "storey": "FL1", "start": [0.0, 10.0, 0.5], "end": [8.0, 10.0, 0.5], "thickness": 0.15, "height": 3.0, "material": "WALL_EXT_BRICK"},
                {"tag": "W-FL1-EXT-LEFT", "storey": "FL1", "start": [0.0, 0.0, 0.5], "end": [0.0, 10.0, 0.5], "thickness": 0.15, "height": 3.0, "material": "WALL_EXT_BRICK"},
                {"tag": "W-FL1-EXT-RIGHT", "storey": "FL1", "start": [8.0, 0.0, 0.5], "end": [8.0, 10.0, 0.5], "thickness": 0.15, "height": 3.0, "material": "WALL_EXT_BRICK"},
                {"tag": "W-FL2-EXT-FRONT", "storey": "FL2", "start": [0.0, 0.0, 3.5], "end": [8.0, 0.0, 3.5], "thickness": 0.15, "height": 3.0, "material": "WALL_EXT_BRICK"},
                {
                    "tag": "W-GABLE-FRONT",
                    "storey": "FL2",
                    "start": [0.0, 0.0, 6.5],
                    "end": [8.0, 0.0, 6.5],
                    "thickness": 0.15,
                    "height": 1.8,
                    "top_profile": [[0.0, 0.0], [4.0, 1.8], [8.0, 0.0]],
                    "material": "WALL_EXT_BRICK",
                },
            ],
            "openings": [
                {"tag": "D-FL1-MAIN", "class": "IfcDoor", "storey": "FL1", "host_wall": "W-FL1-EXT-FRONT", "width": 1.6, "height": 2.1, "sill_height": 0.0, "position": [4.0, 0.0, 0.5], "rotation_deg": 0.0, "frame_width": 0.05, "operation_type": "DOUBLE_DOOR_SINGLE_SWING"},
                {"tag": "WIN-FL2-FRONT", "class": "IfcWindow", "storey": "FL2", "host_wall": "W-FL2-EXT-FRONT", "width": 2.0, "height": 1.4, "sill_height": 0.8, "position": [2.0, 0.0, 4.3], "rotation_deg": 0.0, "frame_width": 0.05, "operation_type": "DOUBLE_PANEL_VERTICAL"},
                {"tag": "WIN-FL1-RIGHT", "class": "IfcWindow", "storey": "FL1", "host_wall": "W-FL1-EXT-RIGHT", "width": 1.5, "height": 1.2, "sill_height": 0.9, "position": [8.0, 5.0, 1.4], "rotation_deg": 90.0, "frame_width": 0.05, "operation_type": "SINGLE_PANEL"},
                {"tag": "OPEN-FAN-FL1-BATH", "class": "IfcWindow", "storey": "FL1", "host_wall": "W-FL1-EXT-REAR", "width": 0.3, "height": 0.3, "sill_height": 2.05, "position": [2.0, 10.0, 2.55], "rotation_deg": 0.0, "frame_width": 0.05, "operation_type": "VOID_OPENING"},
            ],
            "slabs": [
                {"tag": "STR-SLAB-FL1", "storey": "FL1", "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 10.0], [0.0, 10.0]], "elevation": 0.5, "thickness": 0.12, "material": "CONC_STR_240"},
                {"tag": "STR-SLAB-FL2", "storey": "FL2", "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 10.0], [0.0, 10.0]], "elevation": 3.5, "thickness": 0.12, "material": "CONC_STR_240"},
            ],
            "beams": [
                {"tag": "B-FL1-MID", "storey": "FL1", "start": [0.0, 5.0, 0.5], "end": [8.0, 5.0, 0.5], "width": 0.2, "depth": 0.4, "material": "CONC_STR_240"},
                {"tag": "B-FL2-X2", "storey": "FL2", "start": [4.0, 0.0, 3.5], "end": [4.0, 10.0, 3.5], "width": 0.2, "depth": 0.4, "material": "CONC_STR_240"},
            ],
            "columns": [
                {"tag": "C-FL1-1", "storey": "FL1", "x": 4.0, "y": 5.0, "z": 0.5, "width": 0.2, "depth": 0.2, "height": 3.0, "material": "CONC_STR_240"},
                {"tag": "C-FL1-2", "storey": "FL1", "x": 0.0, "y": 0.0, "z": 0.5, "width": 0.2, "depth": 0.2, "height": 3.0, "material": "CONC_STR_240"},
            ],
            "footings": [
                {"tag": "F-MID", "storey": "Ground", "position": [4.0, 5.0, -1.0], "width": 1.0, "depth": 1.0, "thickness": 0.4, "material": "CONC_STR_240"},
            ],
            "proxies": [
                {"tag": "P-MID-1", "class": "IfcPile", "storey": "Ground", "position": [4.0, 5.0, -7.0], "width": 0.2, "depth": 0.2, "height": 6.0, "material": "CONC_PILE"},
            ],
            "railings": [
                {
                    "tag": "RL-FL2-BALC",
                    "storey": "FL2",
                    "posts": [[[0.0, 0.0, 3.5], [0.0, 0.0, 4.4]], [[1.5, 0.0, 3.5], [1.5, 0.0, 4.4]]],
                    "rails": [[[0.0, 0.0, 4.4], [1.5, 0.0, 4.4]], [[0.0, 0.0, 3.95], [1.5, 0.0, 3.95]]],
                }
            ],
            "stairs": [
                {
                    "tag": "STAIR-01",
                    "storey": "FL1",
                    "width": 0.9,
                    "waist_thickness": 0.15,
                    "flights": [
                        {"tag": "STAIR-01-F1", "start_point": [5.0, 6.0, 0.5], "end_point": [5.0, 8.0, 2.0], "width": 0.9, "waist_thickness": 0.15, "n_risers": 8},
                        {"tag": "STAIR-01-F2", "start_point": [6.0, 8.0, 2.0], "end_point": [6.0, 6.0, 3.5], "width": 0.9, "waist_thickness": 0.15, "n_risers": 8},
                    ],
                    "landing_polygon": [[4.55, 8.0, 2.0], [6.45, 8.0, 2.0], [6.45, 9.0, 2.0], [4.55, 9.0, 2.0]],
                    "landing_thickness": 0.15,
                }
            ],
            "roofs": [
                {
                    "tag": "ROOF-MAIN-HIP",
                    "storey": "Roof",
                    "roof_type": "HIP",
                    "pitch_deg": 25.0,
                    "elevation": 6.5,
                    "overhang": 0.9,
                    "ridge_orientation": "Y",
                    "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 10.0], [0.0, 10.0]],
                }
            ],
            "pipes": [
                {"tag": "GUTTER-FRONT", "storey": "Roof", "nominal_diameter": 0.2, "start_point": [-0.9, -0.9, 6.5], "end_point": [8.9, -0.9, 6.5]},
                {"tag": "RW-DS-FRONT-VERT", "storey": "Ground", "nominal_diameter": 0.075, "start_point": [0.0, 0.0, 6.5], "end_point": [0.0, 0.0, 0.0]},
            ],
            "spaces": [
                {"tag": "SP-LIV", "name": "Living Room (+0.50m)", "storey": "FL1", "height": 3.0, "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 10.0], [0.0, 10.0]]},
                {"tag": "SP-BED", "name": "Bedroom 1 (+3.50m)", "storey": "FL2", "height": 3.0, "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 10.0], [0.0, 10.0]]},
            ],
        },
    }


@pytest.mark.parametrize("sheet_id,expected_grid", [
    ("A-201", "X1"),
    ("A-202", "X1"),
    ("A-203", "Y1"),
    ("A-204", "Y1"),
])
def test_elevation_sheets_a201_to_a204(tmp_path: Path, sheet_id: str, expected_grid: str):
    ir = _elev_section_ir()
    out = export_ir_to_styled_dxf(ir, tmp_path / f"{sheet_id}.dxf", style={"units": "m"}, sheet=sheet_id)
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()

    assert all(e.dxf.layer != "0" for e in msp), f"{sheet_id} has entity on layer 0"
    assert any(e.dxf.layer == "A-GL" for e in msp)
    assert any(e.dxf.layer == "A-ELEV-CUT" for e in msp)
    assert any(e.dxf.layer == "A-ROOF" for e in msp)
    assert any(e.dxf.layer == "A-GUTTER" for e in msp)
    assert any(e.dxf.layer == "A-RAIL" for e in msp)

    texts = [t.dxf.text for t in msp.query("TEXT")]
    assert expected_grid in texts
    assert any("GL ±0.00" in t or "GL +0.00" in t for t in texts)
    assert any("RIDGE" in t for t in texts)
    assert len(list(msp.query("DIMENSION"))) >= 2

    # Double-line pipes on A-GUTTER clipped at GL >= 0.0 (no underground segments)
    gutter_polys = [e for e in msp.query("LWPOLYLINE") if e.dxf.layer == "A-GUTTER"]
    assert len(gutter_polys) >= (2 if sheet_id in ("A-201", "A-202") else 1)
    for pl in gutter_polys:
        assert min(pt[1] for pt in pl.get_points("xy")) >= -0.10

    # Short door/window codes & exhaust fan callout on rear elevation
    if sheet_id == "A-201":
        assert "D1" in texts or "W1" in texts
        assert not any("D-FL1-MAIN" in t for t in texts)
    if sheet_id == "A-202":
        assert any("พัดลมดูดอากาศ" in t for t in texts)
        # Extra dimensions for exhaust fan height & horizontal offset
        assert len(list(msp.query("DIMENSION"))) >= 4

    # Gable wall sloped vertex must be preserved on front/rear elevations
    if sheet_id in ("A-201", "A-202"):
        gable_ents = [
            e for e in msp.query("LWPOLYLINE")
            if e.has_xdata("DEBIM") and any("tag=W-GABLE-FRONT" in str(v) for c, v in e.get_xdata("DEBIM"))
        ]
        assert len(gable_ents) == 1
        ys = [pt[1] for pt in gable_ents[0].get_points("xy")]
        assert max(ys) >= 8.25

    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"] is True, report


@pytest.mark.parametrize("sheet_id,expected_grid", [
    ("A-301", "X1"),
    ("A-302", "Y1"),
])
def test_section_sheets_a301_a302(tmp_path: Path, sheet_id: str, expected_grid: str):
    ir = _elev_section_ir()
    out = export_ir_to_styled_dxf(ir, tmp_path / f"{sheet_id}.dxf", style={"units": "m"}, sheet=sheet_id)
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()

    assert all(e.dxf.layer != "0" for e in msp), f"{sheet_id} has entity on layer 0"
    assert any(e.dxf.layer == "A-GL" for e in msp)
    assert any(e.dxf.layer == "A-SECT-CUT" for e in msp)
    assert any(e.dxf.layer == "A-SECT-BEYOND" for e in msp)
    assert not any(e.dxf.layer == "S-FNDN" for e in msp)
    assert not any(e.dxf.layer == "S-PILE" for e in msp)
    assert any(e.dxf.layer == "S-TRUSS" for e in msp)

    texts = [t.dxf.text for t in msp.query("TEXT")]
    assert expected_grid in texts
    assert any("RIDGE" in t for t in texts)
    assert len(list(msp.query("DIMENSION"))) >= 2

    mtexts = [m.text for m in msp.query("MTEXT")]
    assert any("Living Room" in m for m in mtexts)
    assert any("Bedroom 1" in m for m in mtexts)

    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"] is True, report


def test_opening_symbols_all_8_types_plan_and_elevation(tmp_path: Path):
    from debim.draw.dxf_renderers.helpers import DxfRenderContext, ensure_appid, ensure_linetypes
    from debim.draw.dxf_renderers.opening_symbols import (
        draw_opening_elevation_symbol,
        draw_opening_plan_symbol,
        normalize_opening_kind,
    )

    assert normalize_opening_kind("SINGLE_SWING_LEFT", "IfcDoor") == "SWING"
    assert normalize_opening_kind("BIFOLD", "IfcDoor") == "BIFOLD"
    assert normalize_opening_kind("SLIDING_TO_LEFT", "IfcDoor") == "SLIDING"
    assert normalize_opening_kind("SLIDING_BYPASS", "IfcWindow") == "SLIDING_BYPASS"
    assert normalize_opening_kind("LOUVER", "IfcWindow") == "LOUVER"
    assert normalize_opening_kind("AWNING", "IfcWindow") == "AWNING"
    assert normalize_opening_kind("PIVOT", "IfcDoor") == "PIVOT"
    assert normalize_opening_kind("FIXED", "IfcWindow") == "FIXED"

    doc = ezdxf.new("R2010", setup=True)
    ensure_linetypes(doc)
    ensure_appid(doc)
    doc.layers.add("A-DOOR-WIND", color=7, lineweight=25)
    doc.layers.add("A-ELEV-FINE", color=8, lineweight=15)
    doc.layers.add("A-ANNO-TEXT", color=2, lineweight=18)

    ctx = DxfRenderContext(
        doc=doc, msp=doc.modelspace(), resolved={}, cfg={},
        layer_map={"opening": "A-DOOR-WIND", "elev_fine": "A-ELEV-FINE", "room_label": "A-ANNO-TEXT"},
        blocks_cfg={}, ts_cfg={}, ts_name="Standard",
        unit_scale=1.0, dimdec=2, effective_scale_den=50.0,
        target_storey=None, sheet="A-601", sheet_spec={}, is_arch_sheet=True,
        include_classes=None, exclude_classes=None,
    )
    kinds = ["SWING", "BIFOLD", "SLIDING", "SLIDING_BYPASS", "LOUVER", "AWNING", "PIVOT", "FIXED"]
    for idx, kind in enumerate(kinds):
        x0 = idx * 4.0
        draw_opening_plan_symbol(ctx, kind, x0 + 1.0, 3.0, 1.8, 0.15, layer="A-DOOR-WIND", fine_layer="A-ELEV-FINE")
        draw_opening_elevation_symbol(ctx, kind, x0, 0.0, x0 + 2.0, 1.8, layer="A-DOOR-WIND", fine_layer="A-ELEV-FINE", tag_layer="A-ANNO-TEXT")

    out = tmp_path / "openings_8_types.dxf"
    doc.saveas(str(out))
    msp = doc.modelspace()
    assert all(e.dxf.layer != "0" for e in msp)
    assert any(t.dxf.text == "FIX" for t in msp.query("TEXT"))
    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"] is True, report


def test_section_cut_line_grid_config_sync(tmp_path: Path):
    from debim.draw.dxf_renderers.helpers import parse_grid_axis_expr, resolve_section_cut_line

    ir = _elev_section_ir()
    resolved = ir["resolved"]
    assert pytest.approx(parse_grid_axis_expr("Y2 + 1.50", resolved["grids"]["axes_y"])) == 6.5
    assert pytest.approx(parse_grid_axis_expr("X2 - 0.50", resolved["grids"]["axes_x"])) == 3.5

    style = {
        "units": "m",
        "sheets": {
            "A-301": {"cut": {"grid": "Y2 + 2.00", "look_dir": "+Y"}},
            "A-302": {"cut": {"grid": "X2 - 1.00", "look_dir": "+X"}},
        },
    }
    ax_a, coord_a, look_a = resolve_section_cut_line(resolved, style, "A-301")
    ax_b, coord_b, look_b = resolve_section_cut_line(resolved, style, "A-302")
    assert (ax_a, coord_a, look_a) == ("x", 7.0, 1.0)
    assert (ax_b, coord_b, look_b) == ("y", 3.0, 1.0)

    # Confirm plan A-101 draws section line A-A at exact y=7.0 and B-B at exact x=3.0
    p_plan = export_ir_to_styled_dxf(ir, tmp_path / "A-101_sync.dxf", style=style, storey="FL1", sheet="A-101")
    d_plan = ezdxf.readfile(str(p_plan))
    center_lines = [
        e for e in d_plan.modelspace().query("LINE")
        if e.dxf.layer == "A-GRID" and e.dxf.linetype == "CENTER"
    ]
    assert any(abs(ln.dxf.start.y - 7.0) < 1e-4 and abs(ln.dxf.end.y - 7.0) < 1e-4 for ln in center_lines)
    assert any(abs(ln.dxf.start.x - 3.0) < 1e-4 and abs(ln.dxf.end.x - 3.0) < 1e-4 for ln in center_lines)
    assert verify_dxf_file(p_plan, strict_layers=True)["passed"] is True


def test_parametric_3d_roof_framing_and_plane_slicer():
    from debim.draw.dxf_renderers.elevations import ViewBasis
    from debim.draw.dxf_renderers.roof_framing import (
        generate_roof_framing_3d,
        slice_roof_framing_with_plane,
    )

    hip_roof = {
        "tag": "ROOF-HIP-01",
        "roof_type": "HIP",
        "pitch_deg": 25.0,
        "elevation": 6.5,
        "overhang": 1.0,
        "ridge_orientation": "Y",
        "boundary": [[0.0, 0.0], [6.0, 0.0], [6.0, 10.0], [0.0, 10.0]],
    }
    members = generate_roof_framing_3d(hip_roof)
    kinds = {m.kind for m in members}
    assert {"RIDGE", "HIP", "RAFTER", "PURLIN", "EAVE"}.issubset(kinds)

    basis_x = ViewBasis("section_a", "A-A", "A-A", axis="x", look_sign=1.0, ref_sum=6.0, cut_coord=5.0)
    in_plane, cross_hits = slice_roof_framing_with_plane(members, basis_x)
    assert any(m.kind == "RAFTER" for _, _, m in in_plane)
    assert any(m.kind == "RIDGE" for _, m in cross_hits)
    assert any(m.kind == "PURLIN" for _, m in cross_hits)


def test_door_window_schedule_a601(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-DW", "name": "DW Test"},
        "resolved": {
            "storeys": [{"id": "FL1", "elevation": 0.0, "height": 3.0}],
            "openings": [
                {"tag": "D-MAIN", "class": "IfcDoor", "storey": "FL1", "width": 1.8, "height": 2.1, "operation_type": "DOUBLE_SWING"},
                {"tag": "D-BED1", "class": "IfcDoor", "storey": "FL1", "width": 0.9, "height": 2.0, "operation_type": "SINGLE_SWING_LEFT"},
                {"tag": "D-BED2", "class": "IfcDoor", "storey": "FL1", "width": 0.9, "height": 2.0, "operation_type": "SINGLE_SWING_LEFT"},
                {"tag": "W-LIV", "class": "IfcWindow", "storey": "FL1", "width": 2.4, "height": 1.2, "sill_height": 0.9, "operation_type": "SLIDING"},
                {"tag": "W-FAN", "class": "IfcWindow", "storey": "FL1", "width": 0.3, "height": 0.3, "sill_height": 2.2, "operation_type": "VOID_OPENING"},
            ],
        },
    }
    out = export_ir_to_styled_dxf(ir, tmp_path / "A-601.dxf", style={"units": "m", "scale": "1:25"}, sheet="A-601")
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()
    assert all(e.dxf.layer != "0" for e in msp)
    texts = [t.dxf.text for t in msp.query("TEXT")]
    assert "D1" in texts and "D2" in texts and "W1" in texts and "EF1" in texts
    assert any("2" == t for t in texts)  # grouped count for D2
    assert len(list(msp.query("DIMENSION"))) >= 8
    assert verify_dxf_file(out, strict_layers=True)["passed"] is True


def test_enlarged_stair_a402_and_struct_stair_s505(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-ST", "name": "Stair Test"},
        "resolved": {
            "storeys": [
                {"id": "FL1", "elevation": 0.0, "height": 3.0},
                {"id": "FL2", "elevation": 3.0, "height": 3.0},
            ],
            "stairs": [
                {"tag": "ST-MAIN", "storey": "FL1", "width": 1.1, "height": 3.0, "risers": 16, "tread": 0.28},
            ],
            "railings": [{"tag": "RL-1", "height": 0.95}],
        },
    }
    out_a = export_ir_to_styled_dxf(ir, tmp_path / "A-402.dxf", style={"units": "m", "scale": "1:25"}, sheet="A-402")
    dwg_a = ezdxf.readfile(str(out_a))
    msp_a = dwg_a.modelspace()
    assert all(e.dxf.layer != "0" for e in msp_a)
    assert any(e.dxf.layer == "A-STAIR" for e in msp_a)
    assert any(e.dxf.layer == "A-RAIL" for e in msp_a)
    assert len(list(msp_a.query("DIMENSION"))) >= 4
    assert verify_dxf_file(out_a, strict_layers=True)["passed"] is True

    out_s = export_ir_to_styled_dxf(ir, tmp_path / "S-505.dxf", style={"units": "m", "scale": "1:25"}, sheet="S-505")
    dwg_s = ezdxf.readfile(str(out_s))
    msp_s = dwg_s.modelspace()
    assert all(e.dxf.layer != "0" for e in msp_s)
    assert any(e.dxf.layer == "S-STRS" for e in msp_s)
    assert any(e.dxf.layer == "S-REBR" for e in msp_s)
    assert any(e.dxf.layer == "S-BEAM" for e in msp_s)
    assert verify_dxf_file(out_s, strict_layers=True)["passed"] is True


def test_enlarged_bathroom_a401(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-BA", "name": "Bath Test"},
        "resolved": {
            "storeys": [{"id": "FL1", "elevation": 0.0, "height": 3.0}],
            "spaces": [
                {
                    "tag": "SP-BATH-1",
                    "name": "Bathroom 1",
                    "storey": "FL1",
                    "boundary": [[0.0, 0.0], [2.0, 0.0], [2.0, 2.5], [0.0, 2.5]],
                }
            ],
        },
    }
    out = export_ir_to_styled_dxf(ir, tmp_path / "A-401.dxf", style={"units": "m", "scale": "1:25"}, sheet="A-401")
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()
    assert all(e.dxf.layer != "0" for e in msp)
    texts = [t.dxf.text for t in msp.query("TEXT")]
    for lbl in ("A", "B", "C", "D"):
        assert lbl in texts
    assert any("รูปด้านใน A" in t for t in texts)
    assert any("รูปด้านใน D" in t for t in texts)
    assert any(e.dxf.layer == "SN-FIXT" for e in msp)
    assert len(list(msp.query("DIMENSION"))) >= 6
    assert verify_dxf_file(out, strict_layers=True)["passed"] is True


@pytest.mark.parametrize("sheet_id", ["A-001", "S-001", "E-001", "SN-001", "AC-001"])
def test_drawing_index_001_series(tmp_path: Path, sheet_id: str):
    out = export_ir_to_styled_dxf(_sample_ir(), tmp_path / f"{sheet_id}.dxf", style={"units": "m", "scale": "NTS"}, sheet=sheet_id)
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()
    assert all(e.dxf.layer != "0" for e in msp)
    texts = [t.dxf.text for t in msp.query("TEXT")]
    assert any(sheet_id in t for t in texts)
    if sheet_id == "A-001":
        for req in ("A-401", "A-402", "A-601", "S-505", "E-601", "SN-601", "AC-601"):
            assert req in texts, f"Missing {req} in A-001 index"
    assert verify_dxf_file(out, strict_layers=True)["passed"] is True


def test_title_block_parametric_sizes_and_byo_field_map(tmp_path: Path):
    from debim.draw.dxf_renderers.title_block import PAPER_SIZES_MM, get_paper_dims

    # Parametric border across A4..A0 both orientations
    for sz in ("A4", "A3", "A2", "A1", "A0"):
        for orient in ("landscape", "portrait"):
            name, w, h, o = get_paper_dims({"size": sz, "orientation": orient})
            assert name == sz and o == orient
            if orient == "landscape":
                assert w >= h and (w, h) == PAPER_SIZES_MM[sz]
            else:
                assert h >= w

    # BYO DXF title block with ATTDEF, {{PLACEHOLDER}}, and custom field_map
    tb = ezdxf.new("R2010")
    msp_tb = tb.modelspace()
    msp_tb.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    msp_tb.add_text("{{PROJ_TITLE}} | {{ARCHITECT}}", dxfattribs={"insert": (20, 20), "height": 4.0})
    msp_tb.add_attdef("DWG_NO", (360, 20), dxfattribs={"height": 4.0})
    msp_tb.add_attdef("DRAWN_BY", (200, 20), dxfattribs={"height": 3.0})
    tb_path = tmp_path / "byo_tb.dxf"
    tb.saveas(str(tb_path))

    style = {
        "units": "m",
        "paper": {"size": "A3", "orientation": "landscape"},
        "scale": "1:100",
        "title_block": {
            "A3": str(tb_path),
            "field_map": {"PROJ_TITLE": "PROJECT_NAME", "DWG_NO": "SHEET_NO"},
        },
        "metadata": {
            "ARCHITECT": "Arch. Somchai",
            "ENGINEER": "Eng. Somsak",
            "DRAWN_BY": "AI-Agent",
            "CHECKED_BY": "Lead-Eng",
            "APPROVED_BY": "Director",
            "REVISION": "R2",
            "DATE": "2026-12-22",
        },
    }
    out = export_ir_to_styled_dxf(_sample_ir(), tmp_path / "byo_out.dxf", style=style, sheet="A-101")
    dwg = ezdxf.readfile(str(out))
    layout = dwg.layouts.get("A-101")
    blk = dwg.blocks.get("DEBIM_TTLB_A3")
    blk_texts = [e.dxf.text for e in blk.query("TEXT")]
    assert any("Test House | Arch. Somchai" in t for t in blk_texts)
    inserts = list(layout.query("INSERT"))
    assert inserts
    attribs = {a.dxf.tag: a.dxf.text for a in inserts[0].attribs}
    assert attribs.get("DWG_NO") == "A-101"
    assert attribs.get("DRAWN_BY") == "AI-Agent"
    assert verify_dxf_file(out, strict_layers=True)["passed"] is True

    # Explicit mode: "builtin" forces parametric title block even when A3 path is configured
    style_builtin = dict(style, title_block={"mode": "builtin", "A3": str(tb_path)})
    out_bi = export_ir_to_styled_dxf(_sample_ir(), tmp_path / "builtin_out.dxf", style=style_builtin, sheet="A-101")
    dwg_bi = ezdxf.readfile(str(out_bi))
    assert "DEBIM_TTLB_A3" not in dwg_bi.blocks

    # Explicit mode: "byo" raises when template file is missing
    style_missing = dict(style, title_block={"mode": "byo", "A3": str(tmp_path / "missing_tb.dxf")})
    with pytest.raises(FileNotFoundError):
        export_ir_to_styled_dxf(_sample_ir(), tmp_path / "missing_out.dxf", style=style_missing, sheet="A-101")


def test_annotative_scale_engine_and_paper_sizes():
    from debim.draw.dxf_renderers.annotative import (
        ISO_LINEWEIGHTS,
        AnnotativeScaleSpec,
        audit_paper_text_sizes,
        lineweight_plot_preview,
        snap_iso_lineweight,
    )

    for scale_str, expected_den in (("1:20", 20.0), ("1:25", 25.0), ("1:50", 50.0), ("1:100", 100.0), ("1:200", 200.0)):
        spec = AnnotativeScaleSpec.from_scale(scale_str, unit_scale=1.0)
        model_h = spec.text_height("body")  # 2.0mm on paper
        assert pytest.approx(model_h) == 2.0 * expected_den * 0.001
        assert pytest.approx(spec.to_paper_mm(model_h)) == 2.0

        dim_ovr = spec.dim_override("THAI_STD", dimdec=2, paper_mm=2.0)
        assert pytest.approx(spec.to_paper_mm(dim_ovr["dimtxt"])) == 2.0
        assert pytest.approx(dim_ovr["dimasz"]) == dim_ovr["dimtxt"] * 0.72
        assert pytest.approx(dim_ovr["dimexo"]) == dim_ovr["dimtxt"] * 0.35
        assert pytest.approx(dim_ovr["dimgap"]) == dim_ovr["dimtxt"] * 0.25

        # Paper Space 1:1 spec must return raw mm directly
        ps_spec = spec.paper_space_spec()
        assert pytest.approx(ps_spec.to_model(2.5)) == 2.5

    nts = AnnotativeScaleSpec.from_scale("NTS", unit_scale=1.0)
    assert nts.is_nts is True and nts.scale_label == "NTS"

    # Lineweight plot preview snaps non-ISO weights cleanly
    assert snap_iso_lineweight(22) in ISO_LINEWEIGHTS
    preview = lineweight_plot_preview({"A-WALL": 35, "A-SECT-CUT": 50, "A-ELEV-FINE": 15})
    by_layer = {p["layer"]: p for p in preview}
    assert by_layer["A-SECT-CUT"]["stroke_class"] == "heavy_cut"
    assert by_layer["A-WALL"]["stroke_class"] == "medium_cut"
    assert by_layer["A-ELEV-FINE"]["stroke_class"] == "fine"

    # Audit paper text sizes on a generated doc
    doc = ezdxf.new("R2010")
    s100 = AnnotativeScaleSpec.from_scale("1:100", unit_scale=1.0)
    doc.modelspace().add_text("OK", dxfattribs={"height": s100.to_model(2.0)})
    audit = audit_paper_text_sizes(doc, s100)
    assert audit["count"] == 1 and not audit["out_of_range"]


def test_reflected_ceiling_plan_a121(tmp_path: Path):
    ir = {
        "project": {"id": "PRJ-RCP", "name": "RCP Test"},
        "resolved": {
            "storeys": [{"id": "FL1", "elevation": 0.0, "height": 3.0}],
            "grids": {"axes_x": {"1": 0.0, "2": 6.0}, "axes_y": {"A": 0.0, "B": 4.0}},
            "walls": [{"tag": "W-1", "storey": "FL1", "start": [0.0, 0.0], "end": [6.0, 0.0], "thickness": 0.15}],
            "spaces": [
                {"tag": "SP-LIV", "name": "Living", "storey": "FL1", "boundary": [[0.0, 0.0], [4.0, 0.0], [4.0, 4.0], [0.0, 4.0]]},
                {"tag": "SP-WC", "name": "Bathroom 1", "storey": "FL1", "boundary": [[4.0, 0.0], [6.0, 0.0], [6.0, 4.0], [4.0, 4.0]]},
            ],
            "proxies": [
                {"tag": "LT-1", "class": "IfcLightFixture", "storey": "FL1", "position": [2.0, 2.0, 2.6]},
            ],
        },
    }
    out = export_ir_to_styled_dxf(ir, tmp_path / "A-121.dxf", style={"units": "m", "scale": "1:100"}, sheet="A-121")
    dwg = ezdxf.readfile(str(out))
    msp = dwg.modelspace()
    assert all(e.dxf.layer != "0" for e in msp)
    assert any(e.dxf.layer == "A-CLNG" for e in msp)
    assert any(e.dxf.layer == "E-LIGHT" for e in msp)
    mtexts = [m.text for m in msp.query("MTEXT")]
    assert any("C1" in m for m in mtexts)
    assert any("C2" in m for m in mtexts)
    assert verify_dxf_file(out, strict_layers=True)["passed"] is True

