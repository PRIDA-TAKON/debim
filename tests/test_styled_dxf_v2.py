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
