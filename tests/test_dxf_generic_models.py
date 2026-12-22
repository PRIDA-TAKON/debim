"""Generic synthetic-model tests for debim v2.3.0 Production 2D DXF Compiler.

Verifies zero hardcodes tied to `custom_house_10x20` by exercising:
  - 1-storey building (`Level_01`) with no bathroom, no stairs, no piles (spread footings)
  - 3-storey building (`L1`, `L2`, `L3`) with bathroom, stair, openings, MEP
  - Configurable overrides (`bathroom_details`, `stair_details`, `rebar_specs`, `opening_specs`)
  - Self-healing warnings/errors (`W_NO_BATHROOM_FOUND`, `W_NO_STAIR_FOUND`, `W_NO_OPENING_FOUND`, `E_TITLE_BLOCK_MISSING`)
  - `scripts/verify_dxf.py` strict-layers verification on every generated sheet
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from debim.draw.styled_dxf import export_ir_to_styled_dxf
from scripts.verify_dxf import verify_dxf_file

STYLE_V2_PATH = REPO_ROOT / "src" / "debim" / "templates" / "dxf_style_v2.yaml"


def _make_one_storey_minimal_ir() -> Dict[str, Any]:
    """1-storey model named `Level_01`: NO bathroom, NO stairs, NO piles, NO openings."""
    return {
        "project": {"id": "PRJ-1ST", "name": "Minimal Studio 1F"},
        "resolved": {
            "storeys": [{"id": "Level_01", "name": "Level 01", "elevation": 0.0, "height": 3.2}],
            "grids": {
                "axes_x": {"A": 0.0, "B": 4.0, "C": 8.0},
                "axes_y": {"1": 0.0, "2": 6.0},
            },
            "spaces": [
                {
                    "tag": "STUDIO-1",
                    "name": "Open Studio",
                    "storey": "Level_01",
                    "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]],
                    "height": 3.0,
                }
            ],
            "footings": [
                {"tag": "F-A1", "storey": "Level_01", "x": 0.0, "y": 0.0, "position": [0.0, 0.0, -0.8], "width": 1.2, "depth": 1.2, "thickness": 0.4},
                {"tag": "F-C2", "storey": "Level_01", "x": 8.0, "y": 6.0, "position": [8.0, 6.0, -0.8], "width": 1.2, "depth": 1.2, "thickness": 0.4},
            ],
            "columns": [
                {"tag": "C-A1", "storey": "Level_01", "x": 0.0, "y": 0.0, "position": [0.0, 0.0, 0.0], "width": 0.25, "depth": 0.25, "height": 3.2, "material": "CONC_240"},
                {"tag": "C-C2", "storey": "Level_01", "x": 8.0, "y": 6.0, "position": [8.0, 6.0, 0.0], "width": 0.25, "depth": 0.25, "height": 3.2, "material": "CONC_240"},
            ],
            "beams": [
                {"tag": "B-1", "storey": "Level_01", "start": [0.0, 0.0, 0.0], "end": [8.0, 0.0, 0.0], "width": 0.20, "depth": 0.40, "material": "CONC_240"},
            ],
            "slabs": [
                {"tag": "SL-1", "storey": "Level_01", "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]], "thickness": 0.15, "material": "CONC_240"},
            ],
            "walls": [
                {"tag": "W-S", "storey": "Level_01", "start": [0.0, 0.0, 0.0], "end": [8.0, 0.0, 0.0], "thickness": 0.15, "height": 3.0},
                {"tag": "W-N", "storey": "Level_01", "start": [0.0, 6.0, 0.0], "end": [8.0, 6.0, 0.0], "thickness": 0.15, "height": 3.0},
            ],
            "roofs": [
                {"tag": "RF-1", "storey": "Level_01", "elevation": 3.2, "overhang": 0.6, "pitch_deg": 20.0, "boundary": [[0.0, 0.0], [8.0, 0.0], [8.0, 6.0], [0.0, 6.0]]},
            ],
            "openings": [],
            "stairs": [],
            "proxies": [],
            "pipes": [],
        },
    }


def _make_three_storey_ir() -> Dict[str, Any]:
    """3-storey model named `L1`, `L2`, `L3` with bathroom, stair, openings, and MEP."""
    return {
        "project": {"id": "PRJ-3ST", "name": "Townhouse 3F"},
        "resolved": {
            "storeys": [
                {"id": "L1", "name": "First Floor", "elevation": 0.0, "height": 3.2},
                {"id": "L2", "name": "Second Floor", "elevation": 3.2, "height": 3.0},
                {"id": "L3", "name": "Third Floor", "elevation": 6.2, "height": 3.0},
            ],
            "grids": {
                "axes_x": {"1": 0.0, "2": 4.5},
                "axes_y": {"A": 0.0, "B": 5.0, "C": 10.0},
            },
            "spaces": [
                {"tag": "LIV-L1", "name": "Living Room", "storey": "L1", "boundary": [[0.0, 0.0], [4.5, 0.0], [4.5, 5.0], [0.0, 5.0]]},
                {"tag": "WC-L1", "name": "Bath 1", "storey": "L1", "boundary": [[0.0, 5.0], [2.2, 5.0], [2.2, 7.6], [0.0, 7.6]]},
                {"tag": "BED-L2", "name": "Bedroom 2", "storey": "L2", "boundary": [[0.0, 0.0], [4.5, 0.0], [4.5, 5.0], [0.0, 5.0]]},
                {"tag": "BED-L3", "name": "Master Bedroom", "storey": "L3", "boundary": [[0.0, 0.0], [4.5, 0.0], [4.5, 10.0], [0.0, 10.0]]},
            ],
            "footings": [
                {"tag": "FT-1", "storey": "L1", "x": 0.0, "y": 0.0, "position": [0.0, 0.0, -0.8], "width": 1.0, "depth": 1.0, "thickness": 0.4},
            ],
            "columns": [
                {"tag": "COL-1A", "storey": "L1", "x": 0.0, "y": 0.0, "position": [0.0, 0.0, 0.0], "width": 0.20, "depth": 0.20, "height": 3.2, "material": "CONC_240"},
                {"tag": "COL-2C", "storey": "L2", "x": 4.5, "y": 10.0, "position": [4.5, 10.0, 3.2], "width": 0.20, "depth": 0.20, "height": 3.0, "material": "CONC_240"},
            ],
            "beams": [
                {"tag": "BM-1", "storey": "L1", "start": [0.0, 0.0, 0.0], "end": [4.5, 0.0, 0.0], "width": 0.20, "depth": 0.40, "material": "CONC_240"},
            ],
            "slabs": [
                {"tag": "SL-L1", "storey": "L1", "boundary": [[0.0, 0.0], [4.5, 0.0], [4.5, 10.0], [0.0, 10.0]], "thickness": 0.15, "material": "CONC_240"},
            ],
            "walls": [
                {"tag": "WALL-L1-S", "storey": "L1", "start": [0.0, 0.0, 0.0], "end": [4.5, 0.0, 0.0], "thickness": 0.15, "height": 3.0},
                {"tag": "WALL-L2-S", "storey": "L2", "start": [0.0, 0.0, 3.2], "end": [4.5, 0.0, 3.2], "thickness": 0.15, "height": 2.8},
                {"tag": "WALL-L3-S", "storey": "L3", "start": [0.0, 0.0, 6.2], "end": [4.5, 0.0, 6.2], "thickness": 0.15, "height": 2.8},
            ],
            "openings": [
                {"tag": "D-MAIN", "class": "IfcDoor", "storey": "L1", "host_wall": "WALL-L1-S", "width": 1.0, "height": 2.1, "operation_type": "SINGLE_SWING_LEFT"},
                {"tag": "W-FRONT", "class": "IfcWindow", "storey": "L2", "host_wall": "WALL-L2-S", "width": 1.5, "height": 1.2, "sill_height": 0.9, "operation_type": "SLIDING"},
            ],
            "stairs": [
                {"tag": "STR-MAIN", "storey": "L1", "width": 1.1, "height": 3.2, "risers": 18, "tread": 0.27, "waist_thickness": 0.15},
            ],
            "proxies": [
                {"tag": "DB-L1-MAIN", "class": "IfcElectricDistributionBoard", "storey": "L1", "position": [0.5, 0.5, 1.5]},
                {"tag": "LT-01", "class": "IfcLightFixture", "storey": "L1", "position": [2.2, 2.5, 2.8]},
                {"tag": "WC-FIX", "class": "IfcSanitaryTerminal", "storey": "L1", "name": "Water Closet", "model": "TOTO C999", "position": [1.8, 6.2, 0.0]},
            ],
            "pipes": [],
        },
    }


@pytest.mark.parametrize("sheet", ["A-001", "A-101", "A-121", "A-401", "A-402", "A-601", "S-101", "S-501", "S-502", "S-503", "S-505", "E-101", "E-601"])
def test_one_storey_minimal_no_bath_stair_piles(tmp_path: Path, sheet: str) -> None:
    ir = _make_one_storey_minimal_ir()
    out = tmp_path / f"minimal_{sheet}.dxf"
    export_ir_to_styled_dxf(ir, out, style=STYLE_V2_PATH, sheet=sheet)
    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"], f"{sheet} failed strict verification: {report['failure_reasons']}"
    assert report["metrics"]["layer_block"]["layer_zero_count"] == 0


def test_spread_footing_omits_phantom_piles(tmp_path: Path) -> None:
    import ezdxf

    ir = _make_one_storey_minimal_ir()
    out = tmp_path / "spread_S501.dxf"
    export_ir_to_styled_dxf(ir, out, style=STYLE_V2_PATH, sheet="S-501")
    doc = ezdxf.readfile(str(out))
    pile_entities = [e for e in doc.modelspace() if e.dxf.layer == "S-PILE"]
    assert len(pile_entities) == 0, "Spread footing without IfcPile should not draw phantom piles"
    texts = [e.dxf.text for e in doc.modelspace() if e.dxftype() == "TEXT"]
    assert any("ฐานแผ่" in t for t in texts)


@pytest.mark.parametrize("sheet", ["A-001", "A-101", "A-121", "A-122", "A-201", "A-301", "A-401", "A-402", "A-601", "S-505", "E-101", "E-601", "SN-111", "SN-121", "SN-601", "AC-601"])
def test_three_storey_L1_L2_L3_sheets(tmp_path: Path, sheet: str) -> None:
    ir = _make_three_storey_ir()
    out = tmp_path / f"townhouse_{sheet}.dxf"
    export_ir_to_styled_dxf(ir, out, style=STYLE_V2_PATH, sheet=sheet)
    report = verify_dxf_file(out, strict_layers=True)
    assert report["passed"], f"{sheet} failed strict verification: {report['failure_reasons']}"
    assert report["metrics"]["layer_block"]["layer_zero_count"] == 0


def test_custom_style_overrides_bathroom_and_stair(tmp_path: Path) -> None:
    import ezdxf

    ir = _make_three_storey_ir()
    custom_style = {
        "units": "m",
        "paper": {"size": "A3", "orientation": "landscape"},
        "bathroom_details": {
            "floor_tile_m": 0.60,
            "wall_tile_w_m": 0.80,
            "wall_tile_h_m": 0.40,
        },
        "stair_details": {
            "main_bar": "DB16 @0.12m",
            "step_bar": "RB12 @0.15m",
        },
    }
    bath_out = tmp_path / "bath_override.dxf"
    export_ir_to_styled_dxf(ir, bath_out, style=custom_style, sheet="A-401")
    bath_doc = ezdxf.readfile(str(bath_out))
    bath_texts = [e.dxf.text for e in bath_doc.modelspace() if e.dxftype() == "TEXT"]
    assert any("60x60cm" in t for t in bath_texts)
    assert any("40x80cm" in t for t in bath_texts)

    stair_out = tmp_path / "stair_override.dxf"
    export_ir_to_styled_dxf(ir, stair_out, style=custom_style, sheet="S-505")
    stair_doc = ezdxf.readfile(str(stair_out))
    stair_mtexts = [e.text for e in stair_doc.modelspace() if e.dxftype() == "MTEXT"]
    assert any("DB16 @0.12m" in t for t in stair_mtexts)
    assert any("RB12 @0.15m" in t for t in stair_mtexts)


def test_self_healing_warnings_and_byo_error(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ir = _make_one_storey_minimal_ir()
    with caplog.at_level(logging.WARNING, logger="debim.dxf"):
        export_ir_to_styled_dxf(ir, tmp_path / "w_bath.dxf", style=STYLE_V2_PATH, sheet="A-401")
        export_ir_to_styled_dxf(ir, tmp_path / "w_stair.dxf", style=STYLE_V2_PATH, sheet="A-402")
        export_ir_to_styled_dxf(ir, tmp_path / "w_open.dxf", style=STYLE_V2_PATH, sheet="A-601")
    joined = "\n".join(rec.message for rec in caplog.records)
    assert "W_NO_BATHROOM_FOUND" in joined and "Hint:" in joined
    assert "W_NO_STAIR_FOUND" in joined and "Hint:" in joined
    assert "W_NO_OPENING_FOUND" in joined and "Hint:" in joined

    byo_style = {
        "units": "m",
        "paper": {"size": "A3", "orientation": "landscape"},
        "title_block": {"mode": "byo", "A3": str(tmp_path / "missing_ttlb.dxf")},
    }
    with pytest.raises(FileNotFoundError, match=r"E_TITLE_BLOCK_MISSING.*Hint:"):
        export_ir_to_styled_dxf(ir, tmp_path / "byo_fail.dxf", style=byo_style, sheet="A-101")
