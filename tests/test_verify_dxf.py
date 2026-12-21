"""Focused unit tests for scripts/verify_dxf.py (5-Metric DXF Verifier)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import ezdxf
import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import verify_dxf  # noqa: E402


def _make_clean_dxf(path: Path, *, with_xdata: bool = False) -> Path:
    doc = ezdxf.new("R2010")
    doc.layers.add("A-WALL", color=7)
    doc.layers.add("S-COLS", color=3)
    doc.layers.add("A-DOOR", color=2)
    doc.layers.add("A-FURN", color=30)

    if with_xdata and "DEBIM" not in doc.appids:
        doc.appids.add("DEBIM")

    # Reusable block
    blk = doc.blocks.new("CHAIR_BLK")
    blk.add_lwpolyline([(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)], close=True, dxfattribs={"layer": "A-FURN"})

    msp = doc.modelspace()

    wall = msp.add_lwpolyline(
        [(0.0, 0.0), (10.0, 0.0), (10.0, 0.2), (0.0, 0.2)],
        close=True,
        dxfattribs={"layer": "A-WALL"},
    )
    col = msp.add_circle((0.0, 0.0), radius=0.15, dxfattribs={"layer": "S-COLS"})
    line = msp.add_line((0.0, 0.0), (10.0, 0.0), dxfattribs={"layer": "A-WALL"})
    arc = msp.add_arc((2.0, 0.2), radius=0.9, start_angle=0.0, end_angle=90.0, dxfattribs={"layer": "A-DOOR"})
    ins = msp.add_blockref("CHAIR_BLK", (5.0, 2.0), dxfattribs={"layer": "A-FURN"})

    if with_xdata:
        wall.set_xdata("DEBIM", [(1000, "W-01")])
        col.set_xdata("DEBIM", [(1000, "tag=C-01")])
        line.set_xdata("DEBIM", [(1000, "W-01")])
        arc.set_xdata("DEBIM", [(1000, "tag:D-01")])
        ins.set_xdata("DEBIM", [(1000, "F-01")])

    doc.saveas(str(path))
    return path


def test_clean_dxf_passes_and_reports_complexity(tmp_path: Path) -> None:
    dxf_path = _make_clean_dxf(tmp_path / "clean.dxf", with_xdata=False)

    res = verify_dxf.verify_dxf_file(dxf_path, strict_layers=True)

    assert res["passed"] is True
    assert res["status"] == "passed"
    assert res["failure_reasons"] == []
    # Gracefully reports missing XDATA without failing
    assert res["metrics"]["entity_tag"]["xdata_present"] is False
    assert any("XDATA" in w for w in res["warnings"])

    prims = res["metrics"]["complexity"]["primitives"]
    assert prims["LWPOLYLINE"] == 1
    assert prims["LWPOLYLINE_VERTICES"] == 4
    assert prims["CIRCLE"] == 1
    assert prims["LINE"] == 1
    assert prims["ARC"] == 1
    assert prims["INSERT"] == 1
    assert res["metrics"]["complexity"]["total_area"] > 0.0
    assert res["metrics"]["complexity"]["total_length"] > 0.0
    assert res["metrics"]["cad_sanity"]["audit_error_count"] == 0


def test_xdata_tag_parity_pass_and_mismatch(tmp_path: Path) -> None:
    dxf_path = _make_clean_dxf(tmp_path / "tagged.dxf", with_xdata=True)

    good_ref = {
        "elements": [
            {"tag": "W-01", "bbox": [0.0, 0.0, 10.0, 0.2], "centroid": [5.0, 0.1]},
            {"tag": "C-01"},
            {"tag": "D-01"},
            {"tag": "F-01"},
        ]
    }
    res_ok = verify_dxf.verify_dxf_file(dxf_path, reference=good_ref, tol=0.005)
    assert res_ok["passed"] is True
    assert res_ok["metrics"]["entity_tag"]["xdata_present"] is True
    assert res_ok["metrics"]["entity_tag"]["unique_tag_count"] == 4
    assert res_ok["metrics"]["entity_tag"]["missing_tags"] == []
    assert res_ok["metrics"]["bbox_centroid"]["reference_checked"] is True

    bad_ref = {
        "elements": [
            {"tag": "W-01", "bbox": [0.0, 0.0, 10.05, 0.2], "centroid": [5.025, 0.1]},
            {"tag": "MISSING-TAG"},
        ]
    }
    res_bad = verify_dxf.verify_dxf_file(dxf_path, reference=bad_ref, tol=0.005)
    assert res_bad["passed"] is False
    assert "missing_tag" in res_bad["failure_reasons"]
    assert "bbox_mismatch" in res_bad["failure_reasons"]
    assert "MISSING-TAG" in res_bad["metrics"]["entity_tag"]["missing_tags"]


def test_layer_zero_check(tmp_path: Path) -> None:
    dxf_path = tmp_path / "layer0.dxf"
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (4, 0), dxfattribs={"layer": "0"})
    doc.saveas(str(dxf_path))

    res_relaxed = verify_dxf.verify_dxf_file(dxf_path, strict_layers=False)
    assert res_relaxed["passed"] is True
    assert res_relaxed["metrics"]["layer_block"]["layer_zero_count"] == 1
    assert any("layer '0'" in w for w in res_relaxed["warnings"])

    res_strict = verify_dxf.verify_dxf_file(dxf_path, strict_layers=True)
    assert res_strict["passed"] is False
    assert "layer_zero_entity" in res_strict["failure_reasons"]


def test_broken_block_detection(tmp_path: Path) -> None:
    dxf_path = tmp_path / "broken_block.dxf"
    doc = ezdxf.new("R2010")
    doc.layers.add("A-FURN", color=30)
    doc.modelspace().add_blockref("NON_EXISTENT_BLK", (1, 1), dxfattribs={"layer": "A-FURN"})
    doc.saveas(str(dxf_path))

    res = verify_dxf.verify_dxf_file(dxf_path)
    assert res["passed"] is False
    assert "broken_block" in res["failure_reasons"]
    assert res["metrics"]["layer_block"]["broken_block_count"] >= 1
    assert res["metrics"]["layer_block"]["broken_blocks"][0]["block"] == "NON_EXISTENT_BLK"


def test_audit_error_and_extreme_coords_detection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dxf_path = tmp_path / "sanity_fail.dxf"
    doc = ezdxf.new("R2010")
    doc.layers.add("A-WALL", color=7)
    doc.modelspace().add_line((0.0, 0.0), (2_000_000.0, 0.0), dxfattribs={"layer": "A-WALL"})
    doc.saveas(str(dxf_path))

    # Simulate doc.audit() reporting a structural error
    class _FakeErr:
        message = "Invalid entity handle reference"

    class _FakeAuditor:
        errors = [_FakeErr()]
        fixes = []

    orig_readfile = ezdxf.readfile

    def _patched_readfile(p: str):
        d = orig_readfile(p)
        monkeypatch.setattr(d, "audit", lambda: _FakeAuditor())
        return d

    monkeypatch.setattr(ezdxf, "readfile", _patched_readfile)

    res = verify_dxf.verify_dxf_file(dxf_path)
    assert res["passed"] is False
    assert "audit_error" in res["failure_reasons"]
    assert "extreme_coord" in res["failure_reasons"]
    assert res["metrics"]["cad_sanity"]["audit_error_count"] == 1
    assert res["metrics"]["cad_sanity"]["extreme_coord_count"] >= 1


def test_nan_coord_detection(tmp_path: Path) -> None:
    dxf_path = tmp_path / "nan.dxf"
    doc = ezdxf.new("R2010")
    doc.layers.add("A-WALL", color=7)
    doc.modelspace().add_line((0.0, 0.0), (math.nan, 1.0), dxfattribs={"layer": "A-WALL"})
    doc.saveas(str(dxf_path))

    res = verify_dxf.verify_dxf_file(dxf_path)
    assert res["passed"] is False
    assert "nan_inf_coord" in res["failure_reasons"]


def test_cli_batch_dir_and_json_report(tmp_path: Path) -> None:
    batch_dir = tmp_path / "batch"
    batch_dir.mkdir()
    _make_clean_dxf(batch_dir / "01_ok.dxf", with_xdata=True)

    bad_path = batch_dir / "02_bad.dxf"
    doc = ezdxf.new("R2010")
    doc.layers.add("A-FURN")
    doc.modelspace().add_blockref("MISSING_BLK", (0, 0), dxfattribs={"layer": "A-FURN"})
    doc.saveas(str(bad_path))

    report_path = tmp_path / "report.json"
    exit_code = verify_dxf.main(["--dir", str(batch_dir), "--report", str(report_path)])

    assert exit_code == 1
    assert report_path.exists()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["summary"]["total"] == 2
    assert data["summary"]["passed"] == 1
    assert data["summary"]["failed"] == 1
    assert data["summary"]["failure_reason_counts"]["broken_block"] == 1
