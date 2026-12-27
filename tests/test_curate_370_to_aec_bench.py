"""Unit tests for scripts/curate_370_to_aec_bench.py."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import curate_370_to_aec_bench as curate


SAMPLE_DEBIM = """schema: "IFC4-Minimal"
project:
  id: "PRJ-SAMPLE"
  name: "Sample Building"
spatial_structure:
  storeys:
    - { id: "L1", name: "Ground", elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
elements:
  - { class: IfcColumn, tag: "C1", material: "CONC_240", placement: { grid: ["1", "A"], base_storey: "L1", top_storey: "L1" } }
  - { class: IfcColumn, tag: "C2", material: "CONC_240", placement: { grid: ["2", "A"], base_storey: "L1", top_storey: "L1" } }
  - { class: IfcBeam, tag: "B1", material: "CONC_240", placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: "L1" } }
  - { class: IfcSlab, tag: "S1", material: "CONC_240", thickness: 0.12, placement: { boundary: [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]], storey: "L1", offset_z: 0.0 } }
  - { class: IfcWall, tag: "W1", material: "BRICK", thickness: 0.10, placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: "L1" } }
  - { class: IfcDoor, tag: "D1", material: "WOOD", host_wall: "W1", placement: { offset_distance: 1.0, storey: "L1" } }
"""


def test_verify_numbers_preserved():
    ok, missing = curate.verify_numbers_preserved(
        "House 2 storey 6.00m x 8.00m with 12 columns",
        "ออกแบบบ้าน 2 ชั้น ขนาด 6.00 x 8.00 ม. เสา 12 ต้น",
    )
    assert ok is True
    assert missing == []

    ok2, missing2 = curate.verify_numbers_preserved(
        "House 2 storey 6.00m x 8.00m",
        "ออกแบบบ้าน 2 ชั้น ขนาด 6.00 ม.",
    )
    assert ok2 is False
    assert missing2 == ["8.00"]


def test_curate_dataset_filters_and_generates_three_task_families(tmp_path: Path):
    ds_dir = tmp_path / "ds370"
    models_dir = ds_dir / "models"
    models_dir.mkdir(parents=True)
    good_file = models_dir / "M_GOOD.debim"
    good_file.write_text(SAMPLE_DEBIM, encoding="utf-8")

    csv_path = ds_dir / "models.csv"
    fieldnames = [
        "model_id", "source_ifc", "complexity_tier", "storey_count", "total_elements",
        "bbox_w_m", "bbox_d_m", "bbox_h_m", "has_bathroom", "has_stair", "has_openings",
        "has_mep", "import_status", "dxf_status", "layer_zero_violations", "audit_errors",
        "debim_path",
    ]
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        # Clean full building -> creation + edit_completion + self_healing
        w.writerow({
            "model_id": "M_GOOD", "source_ifc": "good.ifc", "complexity_tier": "full_building",
            "storey_count": "1", "total_elements": "6", "bbox_w_m": "4.0", "bbox_d_m": "4.0",
            "bbox_h_m": "3.0", "has_bathroom": "false", "has_stair": "false", "has_openings": "true",
            "has_mep": "false", "import_status": "ok", "dxf_status": "ok",
            "layer_zero_violations": "0", "audit_errors": "0", "debim_path": "models/M_GOOD.debim",
        })
        # Should be skipped: empty_or_invalid
        w.writerow({
            "model_id": "M_EMPTY", "source_ifc": "empty.ifc", "complexity_tier": "empty_or_invalid",
            "storey_count": "0", "total_elements": "0", "bbox_w_m": "0", "bbox_d_m": "0",
            "bbox_h_m": "0", "has_bathroom": "false", "has_stair": "false", "has_openings": "false",
            "has_mep": "false", "import_status": "ok", "dxf_status": "ok",
            "layer_zero_violations": "0", "audit_errors": "0", "debim_path": "models/M_EMPTY.debim",
        })
        # Should be skipped: layer_zero_violations > 0
        w.writerow({
            "model_id": "M_DIRTY", "source_ifc": "dirty.ifc", "complexity_tier": "full_building",
            "storey_count": "1", "total_elements": "6", "bbox_w_m": "4.0", "bbox_d_m": "4.0",
            "bbox_h_m": "3.0", "has_bathroom": "false", "has_stair": "false", "has_openings": "true",
            "has_mep": "false", "import_status": "ok", "dxf_status": "ok",
            "layer_zero_violations": "3", "audit_errors": "0", "debim_path": "models/M_GOOD.debim",
        })

    out_dir = tmp_path / "curated"
    args = curate.parse_args(["--dataset-dir", str(ds_dir), "--output-dir", str(out_dir)])
    summary = curate.curate_dataset(args)
    assert summary["total_rows_scanned"] == 3
    assert summary["task_counts"]["creation"] == 1
    assert summary["task_counts"]["edit_completion"] == 1
    assert summary["task_counts"]["self_healing"] == 1
    assert summary["skipped_counts"]["empty_or_invalid"] == 1
    assert summary["skipped_counts"]["layer_zero_violations"] == 1

    records = [
        json.loads(line)
        for line in (out_dir / "curated_cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {r["task_family"] for r in records} == {"creation", "edit_completion", "self_healing"}
    edit_rec = next(r for r in records if r["task_family"] == "edit_completion")
    assert edit_rec["target_class"] == "IfcDoor"
    assert edit_rec["removed_tags"] == ["D1"]
    heal_rec = next(r for r in records if r["task_family"] == "self_healing")
    assert heal_rec["mutation_type"] == "swap_grid_xy"
