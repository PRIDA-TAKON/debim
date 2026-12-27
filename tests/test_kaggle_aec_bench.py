"""Unit & smoke tests for deBIM-AEC-Bench (scripts/kaggle_aec_bench.py)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import kaggle_aec_bench as bench


def test_extract_debim_yaml_from_fenced_block():
    raw = (
        "Here is the model:\n"
        "```yaml\n"
        "schema_version: '2.1'\n"
        "project: {name: 'Demo'}\n"
        "elements: []\n"
        "```\n"
        "Done!"
    )
    extracted = bench.extract_debim_yaml(raw)
    assert extracted.startswith("schema_version: '2.1'")
    assert "elements: []" in extracted
    assert "```" not in extracted


def test_detect_language_th_and_en():
    assert bench.detect_language("ออกแบบบ้านพักอาศัย 1 ชั้น ขนาด 6x8 ม.") == "th"
    assert bench.detect_language("Design a single-storey 6x8m house.") == "en"
    assert bench.detect_language("Mixed text", explicit="Thai") == "th"
    assert bench.detect_language("ข้อความไทย", explicit="en") == "en"


def test_compare_qto_tolerance_and_mape():
    gt = {
        "total_concrete_m3": 10.0,
        "total_formwork_m2": 50.0,
        "total_rebar_kg": 1000.0,
    }
    pred = {
        "total_concrete_m3": 10.1,   # 1% error -> pass
        "total_formwork_m2": 55.0,   # 10% error -> fail
        "total_rebar_kg": 990.0,     # 1% error -> pass
    }
    res = bench.compare_qto(gt, pred, rel_tol=0.02)
    assert res["checked"] == 3
    assert res["passed"] == 2
    assert res["pass_l2"] is False
    assert res["score_l2"] == pytest.approx(2 / 3, abs=1e-3)
    assert res["mape_pct"] == pytest.approx((1.0 + 10.0 + 1.0) / 3.0, abs=0.05)

    # Also support nested `quantities.*` schema returned by debim qto CLI on Linux/Kaggle
    nested_res = bench.compare_qto(
        {"total_concrete_m3": 7.81},
        {"status": "ok", "quantities": {"concrete_volume_m3": 7.8075}},
        rel_tol=0.02,
    )
    assert nested_res["pass_l2"] is True
    assert nested_res["score_l2"] == 1.0
    assert nested_res["pred_subset"]["total_concrete_m3"] == 7.8075


def test_compute_composite_score_with_and_without_l4():
    assert bench.compute_composite_score(1.0, 1.0, 1.0, 1.0) == 100.0
    assert bench.compute_composite_score(1.0, 1.0, 1.0, None) == 100.0
    assert bench.compute_composite_score(0.0, 0.0, 0.0, 0.0) == 0.0
    # Without L4: 0.20*1 + 0.35*0 + 0.25*1 = 0.45 / 0.80 = 56.25
    assert bench.compute_composite_score(1.0, 0.0, 1.0, None) == pytest.approx(56.25, abs=0.01)


def test_load_benchmark_cases_jsonl_and_csv(tmp_path: Path):
    # JSONL with nested ground_truth
    jsonl_path = tmp_path / "scenarios.jsonl"
    jsonl_path.write_text(
        json.dumps(
            {
                "case_id": "TH_01",
                "prompt": "สร้างเสา คสล. 4 ต้น สูง 3.5 ม.",
                "category": "structure",
                "ground_truth": {"concrete_m3": 4.6375, "formwork_m2": 47.0},
            },
            ensure_ascii=False,
        )
        + "\n"
        + json.dumps(
            {
                "id": "EN_02",
                "question": "Single bay slab 4x4m with 4 columns",
                "expected_qto": {"total_rebar_kg": 430.0},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    cases, src = bench.load_benchmark_cases(tmp_path)
    assert src == jsonl_path
    assert len(cases) == 2
    assert cases[0]["lang"] == "th"
    assert cases[0]["ground_truth"]["total_concrete_m3"] == pytest.approx(4.6375)
    assert cases[1]["lang"] == "en"
    assert cases[1]["ground_truth"]["total_rebar_kg"] == pytest.approx(430.0)

    # CSV with flat columns
    csv_dir = tmp_path / "csv_ds"
    csv_dir.mkdir()
    csv_path = csv_dir / "benchmark_cases.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "prompt", "ground_truth_m3", "gt_rebar_kg"])
        w.writeheader()
        w.writerow({"id": "C1", "prompt": "Test beam", "ground_truth_m3": "7.81", "gt_rebar_kg": "120"})
    cases_csv, _ = bench.load_benchmark_cases(csv_dir)
    assert len(cases_csv) == 1
    assert cases_csv[0]["ground_truth"] == {
        "total_concrete_m3": 7.81,
        "total_rebar_kg": 120.0,
    }

    # Bilingual CSV with both prompt_th and prompt_en expands into 2 cases per row
    bi_dir = tmp_path / "bi_ds"
    bi_dir.mkdir()
    bi_path = bi_dir / "building_qto_benchmark_100_bilingual.csv"
    with open(bi_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "type", "ground_truth_m3", "prompt_th", "prompt_en"])
        w.writeheader()
        w.writerow({"id": "1", "type": "House", "ground_truth_m3": "7.81", "prompt_th": "โจทย์ไทย", "prompt_en": "English prompt"})
    cases_bi, _ = bench.load_benchmark_cases(bi_dir)
    assert len(cases_bi) == 2
    assert [(c["case_id"], c["lang"]) for c in cases_bi] == [("1_th", "th"), ("1_en", "en")]
    assert cases_bi[0]["ground_truth"] == cases_bi[1]["ground_truth"] == {"total_concrete_m3": 7.81}


def test_smoke_run_layers_1_to_3_on_house_fixture(tmp_path: Path):
    house_path = REPO_ROOT / "house.debim"
    if not house_path.exists():
        pytest.skip("house.debim fixture not found")

    ds_path = tmp_path / "cases.jsonl"
    ds_path.write_text(
        json.dumps(
            {
                "case_id": "HOUSE_SMOKE",
                "prompt": "4-column single-bay slab with 1 wall (house.debim fixture)",
                "lang": "en",
                "category": "smoke",
                "ground_truth": {
                    "total_concrete_m3": 4.6375,
                    "total_formwork_m2": 47.0,
                    "total_rebar_kg": 430.0,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    preds_dir = tmp_path / "preds"
    preds_dir.mkdir()
    (preds_dir / "HOUSE_SMOKE.debim").write_text(house_path.read_text(encoding="utf-8"), encoding="utf-8")

    out_dir = tmp_path / "out"
    args = bench.parse_args(
        [
            "--dataset-dir", str(ds_path),
            "--predictions-dir", str(preds_dir),
            "--output-dir", str(out_dir),
            "--run-id", "smoke_test",
            "--sheets", "A-101",
            "--skip-layer4",
        ]
    )
    summary = bench.run_benchmark(args)
    assert summary["overall"]["count"] == 1
    assert summary["overall"]["pass_l1_rate"] == 100.0
    assert summary["overall"]["pass_l2_rate"] == 100.0
    assert summary["overall"]["pass_l3_rate"] == 100.0
    assert summary["sheets_layer_zero_violations"] == 0
    assert summary["sheets_audit_errors"] == 0
    assert (out_dir / "runs" / "smoke_test" / "cases_eval.csv").exists()
    assert (out_dir / "runs" / "smoke_test" / "sheets_eval.csv").exists()
    assert summary["meta"]["generator_model"] is None
    assert summary["meta"]["l4_workers"] == 4


def test_generator_model_explicit_and_l4_workers_flag(tmp_path: Path):
    house_path = REPO_ROOT / "house.debim"
    if not house_path.exists():
        pytest.skip("house.debim fixture not found")

    ds_path = tmp_path / "cases.jsonl"
    ds_path.write_text(
        json.dumps(
            {
                "case_id": "META_1",
                "prompt": "4-column single-bay slab",
                "lang": "en",
                "ground_truth": {"total_concrete_m3": 4.6375},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    preds_dir = tmp_path / "preds"
    preds_dir.mkdir()
    (preds_dir / "META_1.debim").write_text(house_path.read_text(encoding="utf-8"), encoding="utf-8")

    out_dir = tmp_path / "out"
    args = bench.parse_args(
        [
            "--dataset-dir", str(ds_path),
            "--predictions-dir", str(preds_dir),
            "--output-dir", str(out_dir),
            "--run-id", "meta_test",
            "--generator-provider", "none",
            "--generator-model", "google/gemma-4-26b-a4b",
            "--l4-workers", "6",
            "--sheets", "A-101",
            "--skip-layer4",
        ]
    )
    summary = bench.run_benchmark(args)
    assert summary["meta"]["generator_model"] == "google/gemma-4-26b-a4b"
    assert summary["meta"]["l4_workers"] == 6

