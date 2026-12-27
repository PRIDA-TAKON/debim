#!/usr/bin/env python3
"""
deBIM-AEC-Bench: 4-Layer Text-to-Construction-DXF Benchmark Runner (Kaggle & Local).

Evaluates AI-generated `.debim` manifests across the 100 TH/EN construction scenarios
from `pridatakon/debim-qto-anti-hallucination-benchmark` with 4 deterministic + visual layers:

  Layer 1: `debim validate -f json` + `debim physics -f json` (schema, grid topology, load path)
  Layer 2: `debim qto -f json` vs ground-truth QTO quantities (relative tolerance & MAPE)
  Layer 3: Export ISO-layered DXF sheets (`overflow: auto_fit`) + `verify_dxf.py --strict-layers`
  Layer 4: Render PNG via Linux `cadcraft-cli` + evaluate with `gemini-decision-2` (Decisions API)

Outputs under `<output_dir>/runs/<run_id>/`:
  - cases_eval.csv     (1 row per case: L1..L4 pass/scores + composite 0..100 score)
  - sheets_eval.csv    (1 row per DXF/PNG sheet: verify metrics + Decisions rubric)
  - summary.json       (overall, TH vs EN, by category, L1..L4 funnel, verdict counts)
  - errors.jsonl       (structured errors per case/stage)
  - artifacts/<case_id>/{model.debim,validate.json,physics.json,qto.json,verify_report.json,dxf/*.dxf,png/*.png}

Usage examples:
  # Evaluate pre-generated .debim files (from any LLM/SLM notebook)
  python scripts/kaggle_aec_bench.py \
      --dataset-dir /kaggle/input/debim-qto-anti-hallucination-benchmark \
      --predictions-dir /kaggle/working/preds \
      --output-dir /kaggle/working/aec_bench \
      --run-id qwen25_coder_14b \
      --cadcraft-bin /tmp/cadcraft/cadcraft-cli

  # Generate .debim with Gemini directly, then run all 4 layers
  python scripts/kaggle_aec_bench.py \
      --dataset-dir /kaggle/input/debim-qto-anti-hallucination-benchmark \
      --output-dir /kaggle/working/aec_bench \
      --run-id gemini_35_flash_lite \
      --generator-provider gemini \
      --generator-model gemini-3.5-flash-lite \
      --cadcraft-bin /tmp/cadcraft/cadcraft-cli \
      --limit 10
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from kaggle_dxf_batch import (
    _auto_select_sheets_for_model,
    _collect_all_dxf_tags,
    _collect_manifest_stats,
    _render_dxf_with_cadcraft,
    _resolve_cadcraft_bin,
    _safe_png_dimensions,
)
from kaggle_dxf_eval_decisions import (
    _build_rubric_questions,
    _call_decisions_with_retry,
    _extract_choice,
    _extract_input_tokens,
    _extract_noul,
    _extract_score,
    _make_image_part,
    _to_plain_dict,
)
from verify_dxf import verify_dxf_file

logger = logging.getLogger("kaggle_aec_bench")

# Canonical QTO keys emitted by `debim qto -f json`
CANONICAL_QTO_KEYS = (
    "total_concrete_m3",
    "total_formwork_m2",
    "total_rebar_kg",
    "total_slab_area_m2",
    "total_wall_net_area_m2",
    "total_roof_area_m2",
    "total_space_area_m2",
    "total_bricks_pcs",
    "total_mortar_m3",
    "total_plaster_m2",
    "total_paint_liters",
    "total_steel_kg",
    "total_glazing_area_m2",
)

# Common aliases used across QTO benchmark JSON/CSV files
QTO_KEY_ALIASES: Dict[str, str] = {
    "concrete_m3": "total_concrete_m3",
    "concrete": "total_concrete_m3",
    "gt_concrete_m3": "total_concrete_m3",
    "expected_concrete_m3": "total_concrete_m3",
    "ground_truth_m3": "total_concrete_m3",
    "total_m3": "total_concrete_m3",
    "formwork_m2": "total_formwork_m2",
    "formwork": "total_formwork_m2",
    "gt_formwork_m2": "total_formwork_m2",
    "expected_formwork_m2": "total_formwork_m2",
    "rebar_kg": "total_rebar_kg",
    "rebar": "total_rebar_kg",
    "gt_rebar_kg": "total_rebar_kg",
    "expected_rebar_kg": "total_rebar_kg",
    "slab_area_m2": "total_slab_area_m2",
    "slab_area": "total_slab_area_m2",
    "gt_slab_area_m2": "total_slab_area_m2",
    "wall_net_area_m2": "total_wall_net_area_m2",
    "wall_area_m2": "total_wall_net_area_m2",
    "gt_wall_net_area_m2": "total_wall_net_area_m2",
    "roof_area_m2": "total_roof_area_m2",
    "space_area_m2": "total_space_area_m2",
    "bricks_pcs": "total_bricks_pcs",
    "mortar_m3": "total_mortar_m3",
    "plaster_m2": "total_plaster_m2",
    "paint_liters": "total_paint_liters",
    "steel_kg": "total_steel_kg",
    "glazing_area_m2": "total_glazing_area_m2",
}
for _k in CANONICAL_QTO_KEYS:
    QTO_KEY_ALIASES[_k] = _k
    QTO_KEY_ALIASES[f"gt_{_k}"] = _k
    QTO_KEY_ALIASES[f"expected_{_k}"] = _k

THAI_CHAR_RE = re.compile(r"[\u0E00-\u0E7F]")
YAML_FENCE_RE = re.compile(r"```(?:ya?ml|debim)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)

CASES_FIELDNAMES = [
    "case_id",
    "run_id",
    "lang",
    "category",
    "difficulty",
    "has_debim",
    # Layer 1: validate + physics
    "l1_validate_ok",
    "l1_validate_errors",
    "l1_validate_warnings",
    "l1_validate_codes",
    "l1_physics_ok",
    "l1_physics_errors",
    "l1_physics_warnings",
    "l1_anchored_count",
    "l1_total_elements",
    "pass_l1",
    "score_l1",
    # Layer 2: QTO vs ground truth
    "l2_metrics_checked",
    "l2_metrics_passed",
    "l2_mape_pct",
    "l2_gt_json",
    "l2_pred_json",
    "l2_detail_json",
    "pass_l2",
    "score_l2",
    # Layer 3: DXF export + verify_dxf --strict-layers
    "l3_sheets_generated",
    "l3_layer_zero_violations",
    "l3_audit_errors",
    "l3_tag_parity_pct",
    "l3_dxf_status",
    "pass_l3",
    "score_l3",
    # Layer 4: cadcraft PNG + gemini-decision-2
    "l4_png_rendered",
    "l4_decisions_count",
    "l4_mean_fit_framing",
    "l4_mean_legibility",
    "l4_mean_lineweight",
    "l4_mean_completeness",
    "l4_pass_sheet_rate",
    "l4_majority_verdict",
    "pass_l4",
    "score_l4",
    # Composite
    "aec_bench_score",
    "all_4_layers_pass",
    "elapsed_ms",
    "error",
]

SHEETS_FIELDNAMES = [
    "case_id",
    "run_id",
    "lang",
    "sheet_id",
    "discipline",
    "entity_count",
    "debim_tag_count",
    "layer_zero_count",
    "audit_error_count",
    "verify_passed",
    "render_status",
    "png_width",
    "png_height",
    "evaluator_model",
    "latency_ms",
    "input_tokens",
    "fit_framing",
    "fit_framing_conf",
    "legibility",
    "legibility_conf",
    "lineweight_symbols",
    "lineweight_symbols_conf",
    "completeness",
    "completeness_conf",
    "overall_verdict",
    "overall_verdict_conf",
    "p_overflow",
    "p_text_overlap",
    "p_title_block_clash",
    "p_missing_symbol",
    "p_broken_font",
    "p_empty_sheet",
    "p_too_small",
    "dxf_path",
    "png_path",
]


# ---------------------------------------------------------------------------
# Helpers: YAML extraction, case loading, QTO comparison, composite scoring
# ---------------------------------------------------------------------------

def extract_debim_yaml(raw_text: str) -> str:
    """Extract clean `.debim` YAML from raw LLM text or fenced markdown."""
    if not raw_text:
        return ""
    matches = YAML_FENCE_RE.findall(raw_text)
    if matches:
        # Prefer the block that looks like a debim manifest
        for block in matches:
            if any(k in block for k in ("elements:", "spatial_structure:", "project:", "schema_version:")):
                return block.strip() + "\n"
        return matches[0].strip() + "\n"
    return raw_text.strip() + "\n"


def detect_language(text: str, explicit: Optional[str] = None) -> str:
    """Normalize language tag to 'th' or 'en'."""
    if explicit:
        low = str(explicit).strip().lower()
        if low.startswith("th") or "thai" in low:
            return "th"
        if low.startswith("en") or "eng" in low:
            return "en"
    if THAI_CHAR_RE.search(text or ""):
        return "th"
    return "en"


def _normalize_gt_dict(raw: Any) -> Dict[str, float]:
    """Extract canonical numeric QTO ground-truth metrics from a dict or JSON string."""
    if raw is None:
        return {}
    if isinstance(raw, str):
        raw_s = raw.strip()
        if not raw_s:
            return {}
        try:
            raw = json.loads(raw_s)
        except Exception:
            return {}
    if not isinstance(raw, dict):
        return {}

    out: Dict[str, float] = {}
    for k, v in raw.items():
        if v is None or v == "":
            continue
        norm_key = QTO_KEY_ALIASES.get(str(k).strip().lower())
        if not norm_key:
            continue
        try:
            val = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val):
            out[norm_key] = val
    return out


def _normalize_case_record(rec: Dict[str, Any], idx: int) -> Optional[Dict[str, Any]]:
    """Normalize one benchmark row into standard schema."""
    case_id = str(
        rec.get("case_id")
        or rec.get("id")
        or rec.get("scenario_id")
        or rec.get("task_id")
        or f"CASE_{idx:03d}"
    ).strip()

    prompt = str(
        rec.get("prompt")
        or rec.get("question")
        or rec.get("description")
        or rec.get("instruction")
        or rec.get("prompt_th")
        or rec.get("prompt_en")
        or rec.get("text")
        or ""
    ).strip()
    if not prompt:
        return None

    lang = detect_language(prompt, rec.get("lang") or rec.get("language"))
    category = str(rec.get("category") or rec.get("type") or rec.get("domain") or "general").strip()
    difficulty = str(rec.get("difficulty") or rec.get("tier") or rec.get("complexity") or "").strip()

    gt: Dict[str, float] = {}
    for nested_key in ("ground_truth", "expected_qto", "expected", "qto_ground_truth", "gt_qto", "answers"):
        if nested_key in rec and rec[nested_key]:
            gt.update(_normalize_gt_dict(rec[nested_key]))
    # Also scan top-level columns for flat CSV layouts
    gt.update(_normalize_gt_dict(rec))

    return {
        "case_id": case_id,
        "prompt": prompt,
        "lang": lang,
        "category": category,
        "difficulty": difficulty,
        "ground_truth": gt,
        "reference_debim": str(rec.get("reference_debim") or rec.get("debim_yaml") or "").strip(),
    }


def _find_case_files(dataset_path: Path) -> List[Path]:
    """Find candidate JSONL / JSON / CSV benchmark files inside a directory or return the file itself."""
    if dataset_path.is_file():
        return [dataset_path]
    candidates = sorted(
        p for p in dataset_path.rglob("*")
        if p.is_file() and p.suffix.lower() in (".jsonl", ".json", ".csv")
        and not p.name.startswith("summary")
        and "evals" not in p.parts
        and "artifacts" not in p.parts
    )
    # Prefer files whose names suggest prompts/scenarios/cases/benchmark
    priority = [
        p for p in candidates
        if any(tok in p.stem.lower() for tok in ("case", "scenario", "prompt", "benchmark", "test", "qto", "question"))
    ]
    return priority + [p for p in candidates if p not in priority]


def load_benchmark_cases(dataset_path: Path, limit: int = 0) -> Tuple[List[Dict[str, Any]], Optional[Path]]:
    """Auto-detect and load TH/EN benchmark cases + ground-truth QTO from file or Kaggle dataset dir."""
    files = _find_case_files(dataset_path)
    for fp in files:
        rows: List[Dict[str, Any]] = []
        try:
            suffix = fp.suffix.lower()
            if suffix == ".jsonl":
                with open(fp, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            obj = json.loads(line)
                            if isinstance(obj, dict):
                                rows.append(obj)
            elif suffix == ".json":
                payload = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(payload, list):
                    rows = [x for x in payload if isinstance(x, dict)]
                elif isinstance(payload, dict):
                    for key in ("cases", "scenarios", "data", "items", "tasks", "benchmark", "rows"):
                        if isinstance(payload.get(key), list):
                            rows = [x for x in payload[key] if isinstance(x, dict)]
                            break
                    if not rows and any(k in payload for k in ("prompt", "question", "description")):
                        rows = [payload]
            elif suffix == ".csv":
                with open(fp, "r", encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
        except Exception as exc:
            logger.debug("Skipping unreadable candidate %s: %s", fp, exc)
            continue

        normalized: List[Dict[str, Any]] = []
        for idx, rec in enumerate(rows, 1):
            p_th = str(rec.get("prompt_th") or "").strip()
            p_en = str(rec.get("prompt_en") or "").strip()
            if p_th and p_en:
                base_id = str(
                    rec.get("case_id")
                    or rec.get("id")
                    or rec.get("scenario_id")
                    or rec.get("task_id")
                    or f"CASE_{idx:03d}"
                ).strip()
                gt_shared: Dict[str, float] = {}
                for nested_key in ("ground_truth", "expected_qto", "expected", "qto_ground_truth", "gt_qto", "answers"):
                    if nested_key in rec and rec[nested_key]:
                        gt_shared.update(_normalize_gt_dict(rec[nested_key]))
                gt_shared.update(_normalize_gt_dict(rec))
                category = str(rec.get("category") or rec.get("type") or rec.get("domain") or "general").strip()
                difficulty = str(rec.get("difficulty") or rec.get("tier") or rec.get("complexity") or "").strip()
                ref_debim = str(rec.get("reference_debim") or rec.get("debim_yaml") or "").strip()
                normalized.append(
                    {
                        "case_id": f"{base_id}_th",
                        "prompt": p_th,
                        "lang": "th",
                        "category": category,
                        "difficulty": difficulty,
                        "ground_truth": dict(gt_shared),
                        "reference_debim": ref_debim,
                    }
                )
                normalized.append(
                    {
                        "case_id": f"{base_id}_en",
                        "prompt": p_en,
                        "lang": "en",
                        "category": category,
                        "difficulty": difficulty,
                        "ground_truth": dict(gt_shared),
                        "reference_debim": ref_debim,
                    }
                )
            else:
                norm = _normalize_case_record(rec, idx)
                if norm is not None:
                    normalized.append(norm)

        if normalized:
            if limit > 0:
                normalized = normalized[:limit]
            return normalized, fp

    return [], None


NESTED_QTO_FALLBACKS: Dict[str, Tuple[str, ...]] = {
    "total_concrete_m3": ("concrete_volume_m3", "concrete_m3"),
    "total_formwork_m2": ("formwork_area_m2", "formwork_m2"),
    "total_rebar_kg": ("rebar_weight_kg", "rebar_kg"),
    "total_steel_kg": ("structural_steel_weight_kg", "steel_kg"),
    "total_roof_area_m2": ("roof_covering_area_m2", "roof_area_m2"),
}


def compare_qto(
    gt: Dict[str, float],
    pred_qto: Dict[str, Any],
    rel_tol: float = 0.02,
    abs_floor: float = 0.01,
) -> Dict[str, Any]:
    """Compare predicted `debim qto -f json` metrics against ground-truth quantities."""
    if not gt:
        return {
            "checked": 0,
            "passed": 0,
            "mape_pct": None,
            "pass_l2": False,
            "score_l2": 0.0,
            "detail": {},
            "pred_subset": {},
        }

    detail: Dict[str, Dict[str, Any]] = {}
    pred_subset: Dict[str, float] = {}
    passed = 0
    ape_list: List[float] = []
    nested_q = pred_qto.get("quantities") if isinstance(pred_qto, dict) and isinstance(pred_qto.get("quantities"), dict) else {}

    for key, gt_val in gt.items():
        raw_pred = pred_qto.get(key) if isinstance(pred_qto, dict) else None
        if raw_pred is None and nested_q:
            for alt_key in NESTED_QTO_FALLBACKS.get(key, (key,)):
                if alt_key in nested_q and nested_q[alt_key] is not None:
                    raw_pred = nested_q[alt_key]
                    break
        if raw_pred is None:
            raw_pred = 0.0
        try:
            pred_val = float(raw_pred or 0.0)
        except (TypeError, ValueError):
            pred_val = 0.0
        pred_subset[key] = round(pred_val, 4)

        abs_err = abs(pred_val - gt_val)
        allowed = max(abs_floor, abs(gt_val) * rel_tol)
        ok = abs_err <= allowed
        if ok:
            passed += 1

        if abs(gt_val) > 1e-9:
            ape = (abs_err / abs(gt_val)) * 100.0
            ape_list.append(ape)
        else:
            ape = 0.0 if abs_err <= abs_floor else 100.0
            ape_list.append(ape)

        detail[key] = {
            "gt": round(gt_val, 4),
            "pred": round(pred_val, 4),
            "abs_err": round(abs_err, 4),
            "ape_pct": round(ape, 2),
            "passed": ok,
        }

    checked = len(gt)
    score_l2 = round(passed / checked, 4) if checked > 0 else 0.0
    mape_pct = round(sum(ape_list) / len(ape_list), 2) if ape_list else None
    return {
        "checked": checked,
        "passed": passed,
        "mape_pct": mape_pct,
        "pass_l2": passed == checked,
        "score_l2": score_l2,
        "detail": detail,
        "pred_subset": pred_subset,
    }


def compute_composite_score(
    score_l1: float,
    score_l2: float,
    score_l3: float,
    score_l4: Optional[float],
) -> float:
    """
    Weighted 0..100 composite deBIM-AEC-Bench score.
    Default weights: L1 (20%) + L2 QTO (35%) + L3 DXF (25%) + L4 Visual QA (20%).
    If Layer 4 is skipped (score_l4 is None), renormalizes L1..L3 weights proportionally.
    """
    if score_l4 is None:
        raw = (0.20 * score_l1 + 0.35 * score_l2 + 0.25 * score_l3) / 0.80
    else:
        raw = 0.20 * score_l1 + 0.35 * score_l2 + 0.25 * score_l3 + 0.20 * score_l4
    return round(max(0.0, min(100.0, raw * 100.0)), 2)


# ---------------------------------------------------------------------------
# Subprocess runners for Layer 1 & Layer 2
# ---------------------------------------------------------------------------

def _run_debim_json(subcmd: Sequence[str], timeout_sec: int = 60) -> Tuple[int, Optional[Dict[str, Any]], str]:
    """Run a `debim <subcmd> -f json` command and parse JSON output."""
    cmd = ["debim", *subcmd, "-f", "json"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except FileNotFoundError:
        cmd = [sys.executable, "-m", "debim.cli", *subcmd, "-f", "json"]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return -1, None, f"timeout after {timeout_sec}s"

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    parsed: Optional[Dict[str, Any]] = None
    if stdout:
        # Handle occasional leading log lines before '{'
        idx = stdout.find("{")
        if idx >= 0:
            try:
                parsed = json.loads(stdout[idx:])
            except json.JSONDecodeError:
                parsed = None
    err_msg = "" if parsed is not None else (stderr or stdout or f"exit_code={proc.returncode}")[:500]
    return proc.returncode, parsed, err_msg


# ---------------------------------------------------------------------------
# Prediction loading / optional Gemini generation
# ---------------------------------------------------------------------------

def _load_predictions_map(
    predictions_dir: Optional[Path],
    predictions_jsonl: Optional[Path],
) -> Dict[str, str]:
    preds: Dict[str, str] = {}
    if predictions_jsonl and predictions_jsonl.exists():
        with open(predictions_jsonl, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                cid = str(obj.get("case_id") or obj.get("id") or "").strip()
                raw = str(obj.get("debim_yaml") or obj.get("yaml") or obj.get("response") or obj.get("output") or "")
                if cid and raw:
                    preds[cid] = extract_debim_yaml(raw)
    if predictions_dir and predictions_dir.exists():
        for ext in ("*.debim", "*.yaml", "*.yml"):
            for fp in sorted(predictions_dir.glob(ext)):
                preds[fp.stem] = extract_debim_yaml(fp.read_text(encoding="utf-8"))
    return preds


def _generate_debim_with_gemini(
    prompt: str,
    model_name: str,
    client: Any,
    schema_hint: str,
) -> str:
    few_shot_example = """schema: "IFC4-Minimal"
project:
  id: "PRJ-01"
  name: "Single Storey House"
  units: { length: "METER", area: "SQUARE_METER", volume: "CUBIC_METER" }
spatial_structure:
  storeys:
    - { id: "L1", name: "Ground Floor", elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 3.0, "3": 6.0 }
  axes_y: { "A": 0.0, "B": 3.0, "C": 6.0 }
materials:
  - { id: "CONC_240", name: "Concrete 240 ksc", category: "concrete" }
elements:
  - class: IfcColumn
    tag: "C1"
    material: "CONC_240"
    profile: { shape: BOX, width: 0.25, depth: 0.25 }
    placement: { grid: ["1", "A"], base_storey: "L1", top_storey: "L1" }
  - class: IfcBeam
    tag: "B1"
    material: "CONC_240"
    profile: { shape: BOX, width: 0.20, depth: 0.40 }
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: "L1", elevation_offset: 0.0 }
  - class: IfcSlab
    tag: "S1"
    material: "CONC_240"
    thickness: 0.10
    placement: { boundary: [["1", "A"], ["3", "A"], ["3", "C"], ["1", "C"]], storey: "L1" }
"""
    system_prompt = (
        "You are an expert BIM engineer authoring valid `.debim` YAML manifests.\n"
        "Output ONLY a single valid `.debim` YAML manifest inside a ```yaml block.\n"
        "CRITICAL field names (do NOT invent `type:`, `id:`, `geometry:`, `axis_x:` on elements):\n"
        "- Every item in `elements:` MUST have `class:`, `tag:`, `material:`, and `placement:`.\n"
        "- `IfcColumn`: `profile: {shape: BOX, width: <m>, depth: <m>}`, `placement: {grid: [\"X\", \"Y\"], base_storey: \"L1\", top_storey: \"L1\"}`.\n"
        "- `IfcBeam`: `profile: {shape: BOX, width: <m>, depth: <m>}`, `placement: {from_grid: [\"X1\", \"Y1\"], to_grid: [\"X2\", \"Y2\"], storey: \"L1\"}`.\n"
        "- `IfcWall`: `height: <m>`, `thickness: <m>`, `placement: {from_grid: [\"X1\", \"Y1\"], to_grid: [\"X2\", \"Y2\"], storey: \"L1\"}`.\n"
        "- `IfcSlab`: `thickness: <m>`, `placement: {boundary: [[\"X1\",\"Y1\"], ...], storey: \"L1\"}` (CCW polygon).\n"
        "- Include ONLY the structural elements described in the prompt so `debim qto` matches exact ground truth.\n"
        "- Grid keys in `axes_x` / `axes_y` MUST be strings quoted like \"1\", \"2\", \"A\", \"B\".\n"
        f"\nValid minimal example:\n```yaml\n{few_shot_example}```\n"
        f"\nCompact schema reference:\n{schema_hint[:4000]}"
    )
    last_exc: Optional[Exception] = None
    for attempt in range(4):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=f"{system_prompt}\n\nConstruction Scenario:\n{prompt}",
            )
            text = getattr(resp, "text", "") or ""
            return extract_debim_yaml(text)
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            retryable = any(code in msg for code in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "500", "408", "Timeout", "timed out"))
            if not retryable or attempt >= 3:
                raise
            sleep_sec = min(30.0, 3.0 * (2 ** attempt))
            logger.warning("Generator API retry %d/3 after %.1fs: %s", attempt + 1, sleep_sec, msg[:120])
            time.sleep(sleep_sec)
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------------------
# Main 4-layer evaluation loop
# ---------------------------------------------------------------------------

def _get_compact_schema_hint() -> str:
    try:
        proc = subprocess.run(
            ["debim", "schema", "--compact"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return "schema_version: '2.1'\nproject: {name: 'Project'}\nspatial_structure: {storeys: [{id: 'L1', elevation: 0.0, height: 3.0}]}\ngrids: {axes_x: {1: 0.0}, axes_y: {A: 0.0}}\nelements: []"


def _summarize_runs(
    case_rows: List[Dict[str, Any]],
    sheet_rows: List[Dict[str, Any]],
    meta: Dict[str, Any],
) -> Dict[str, Any]:
    def _group_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        n = len(rows)
        if n == 0:
            return {"count": 0}
        mapes = [float(r["l2_mape_pct"]) for r in rows if r["l2_mape_pct"] not in ("", None)]
        l4_scores = [float(r["score_l4"]) for r in rows if r["score_l4"] not in ("", None)]
        return {
            "count": n,
            "has_debim_rate": round(sum(1 for r in rows if r["has_debim"]) / n * 100.0, 2),
            "pass_l1_rate": round(sum(1 for r in rows if r["pass_l1"]) / n * 100.0, 2),
            "pass_l2_rate": round(sum(1 for r in rows if r["pass_l2"]) / n * 100.0, 2),
            "pass_l3_rate": round(sum(1 for r in rows if r["pass_l3"]) / n * 100.0, 2),
            "pass_l4_rate": round(sum(1 for r in rows if r["pass_l4"]) / n * 100.0, 2) if l4_scores else None,
            "all_4_layers_pass_rate": round(sum(1 for r in rows if r["all_4_layers_pass"]) / n * 100.0, 2),
            "mean_aec_bench_score": round(sum(float(r["aec_bench_score"]) for r in rows) / n, 2),
            "mean_qto_mape_pct": round(sum(mapes) / len(mapes), 2) if mapes else None,
        }

    by_lang: Dict[str, Any] = {}
    for lang in sorted({r["lang"] for r in case_rows}):
        by_lang[lang] = _group_stats([r for r in case_rows if r["lang"] == lang])

    by_cat: Dict[str, Any] = {}
    for cat in sorted({r["category"] for r in case_rows}):
        by_cat[cat] = _group_stats([r for r in case_rows if r["category"] == cat])

    verdict_counts = Counter(
        r["overall_verdict"] for r in sheet_rows if r.get("overall_verdict")
    )

    return {
        "meta": meta,
        "overall": _group_stats(case_rows),
        "by_lang": by_lang,
        "by_category": by_cat,
        "sheets_total": len(sheet_rows),
        "sheets_rendered_ok": sum(1 for r in sheet_rows if r.get("render_status") == "ok"),
        "sheets_layer_zero_violations": sum(int(r.get("layer_zero_count") or 0) for r in sheet_rows),
        "sheets_audit_errors": sum(int(r.get("audit_error_count") or 0) for r in sheet_rows),
        "decisions_verdict_counts": dict(verdict_counts),
    }


def run_benchmark(args: argparse.Namespace) -> Dict[str, Any]:
    dataset_path = Path(args.dataset_dir).resolve()
    cases, source_file = load_benchmark_cases(dataset_path, limit=args.limit)
    if not cases:
        raise FileNotFoundError(
            f"No benchmark cases found under {dataset_path}. "
            "Expected a .jsonl, .json, or .csv file from pridatakon/debim-qto-anti-hallucination-benchmark."
        )

    output_dir = Path(args.output_dir).resolve()
    run_id = args.run_id or dt.datetime.now(dt.timezone.utc).strftime("run_%Y%m%d_%H%M%S")
    run_dir = output_dir / "runs" / run_id
    artifacts_dir = run_dir / "artifacts"
    run_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    preds_map = _load_predictions_map(
        Path(args.predictions_dir).resolve() if args.predictions_dir else None,
        Path(args.predictions_jsonl).resolve() if args.predictions_jsonl else None,
    )

    cadcraft_bin = (
        None if (args.skip_layer4 or args.no_render_png) else _resolve_cadcraft_bin(args.cadcraft_bin)
    )

    if args.dry_run:
        lang_counts = Counter(c["lang"] for c in cases)
        gt_present = sum(1 for c in cases if c["ground_truth"])
        summary = {
            "dry_run": True,
            "run_id": run_id,
            "source_file": str(source_file),
            "cases_loaded": len(cases),
            "lang_counts": dict(lang_counts),
            "cases_with_ground_truth": gt_present,
            "predictions_loaded": len(preds_map),
            "cadcraft_bin": cadcraft_bin,
            "layer4_enabled": not args.skip_layer4,
            "output_dir": str(run_dir),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return summary

    # Lazy imports so --dry-run and unit tests stay lightweight
    from debim.document import readfile
    from debim.draw.styled_dxf import load_dxf_style, load_sheet_matrix

    style_path = args.style or str(REPO_ROOT / "src" / "debim" / "templates" / "dxf_style_v2.yaml")
    style_cfg = load_dxf_style(style_path)
    style_cfg["overflow"] = args.overflow or "auto_fit"
    matrix = load_sheet_matrix()
    fixed_sheets = [s.strip() for s in args.sheets.split(",") if s.strip()] if args.sheets else []

    effective_generator_model = (
        args.generator_model
        if args.generator_model is not None
        else ("gemini-3.5-flash-lite" if args.generator_provider == "gemini" else None)
    )

    gen_client = None
    schema_hint = ""
    if args.generator_provider == "gemini":
        from google import genai

        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        gen_client = genai.Client(api_key=api_key) if api_key else genai.Client()
        schema_hint = _get_compact_schema_hint()

    dec_client = None
    rubric_questions = _build_rubric_questions()
    if not args.skip_layer4 and not args.skip_decisions:
        from google import genai

        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        client_kwargs: Dict[str, Any] = {"http_options": {"api_version": "v1beta"}}
        if api_key:
            client_kwargs["api_key"] = api_key
        dec_client = genai.Client(**client_kwargs)

    cases_csv = run_dir / "cases_eval.csv"
    sheets_csv = run_dir / "sheets_eval.csv"
    errors_jsonl = run_dir / "errors.jsonl"
    summary_json = run_dir / "summary.json"

    case_rows: List[Dict[str, Any]] = []
    sheet_rows: List[Dict[str, Any]] = []

    with (
        open(cases_csv, "w", encoding="utf-8", newline="") as f_cases,
        open(sheets_csv, "w", encoding="utf-8", newline="") as f_sheets,
        open(errors_jsonl, "w", encoding="utf-8") as f_errors,
    ):
        cases_writer = csv.DictWriter(f_cases, fieldnames=CASES_FIELDNAMES)
        sheets_writer = csv.DictWriter(f_sheets, fieldnames=SHEETS_FIELDNAMES)
        cases_writer.writeheader()
        sheets_writer.writeheader()

        for idx, case in enumerate(cases, 1):
            t_case = time.perf_counter()
            cid = case["case_id"]
            case_dir = artifacts_dir / cid
            case_dir.mkdir(parents=True, exist_ok=True)
            debim_path = case_dir / "model.debim"

            crow: Dict[str, Any] = {
                "case_id": cid,
                "run_id": run_id,
                "lang": case["lang"],
                "category": case["category"],
                "difficulty": case["difficulty"],
                "has_debim": False,
                "l1_validate_ok": False,
                "l1_validate_errors": 0,
                "l1_validate_warnings": 0,
                "l1_validate_codes": "",
                "l1_physics_ok": False,
                "l1_physics_errors": 0,
                "l1_physics_warnings": 0,
                "l1_anchored_count": 0,
                "l1_total_elements": 0,
                "pass_l1": False,
                "score_l1": 0.0,
                "l2_metrics_checked": 0,
                "l2_metrics_passed": 0,
                "l2_mape_pct": "",
                "l2_gt_json": json.dumps(case["ground_truth"], ensure_ascii=False),
                "l2_pred_json": "{}",
                "l2_detail_json": "{}",
                "pass_l2": False,
                "score_l2": 0.0,
                "l3_sheets_generated": 0,
                "l3_layer_zero_violations": 0,
                "l3_audit_errors": 0,
                "l3_tag_parity_pct": 0.0,
                "l3_dxf_status": "skipped",
                "pass_l3": False,
                "score_l3": 0.0,
                "l4_png_rendered": 0,
                "l4_decisions_count": 0,
                "l4_mean_fit_framing": "",
                "l4_mean_legibility": "",
                "l4_mean_lineweight": "",
                "l4_mean_completeness": "",
                "l4_pass_sheet_rate": "",
                "l4_majority_verdict": "",
                "pass_l4": False,
                "score_l4": "",
                "aec_bench_score": 0.0,
                "all_4_layers_pass": False,
                "elapsed_ms": 0.0,
                "error": "",
            }

            # Step 0: Acquire `.debim` YAML
            yaml_text = preds_map.get(cid, "")
            if not yaml_text and args.use_reference_debim and case.get("reference_debim"):
                yaml_text = extract_debim_yaml(case["reference_debim"])
            if not yaml_text and gen_client is not None:
                try:
                    yaml_text = _generate_debim_with_gemini(
                        case["prompt"], effective_generator_model or "gemini-3.5-flash-lite", gen_client, schema_hint
                    )
                except Exception as exc:
                    crow["error"] = f"gen: {exc}"[:300]
                    f_errors.write(json.dumps({"case_id": cid, "stage": "generate", "error": str(exc)[:500]}) + "\n")

            if yaml_text:
                debim_path.write_text(yaml_text, encoding="utf-8")
                crow["has_debim"] = True

            if not crow["has_debim"]:
                crow["elapsed_ms"] = round((time.perf_counter() - t_case) * 1000.0, 2)
                case_rows.append(crow)
                cases_writer.writerow(crow)
                f_cases.flush()
                logger.info("[%d/%d] %s (%s) NO_DEBIM", idx, len(cases), cid, case["lang"])
                continue

            # ---------------------------------------------------------------
            # Layer 1: debim validate + debim physics
            # ---------------------------------------------------------------
            _, val_data, val_err = _run_debim_json(["validate", "-m", str(debim_path)], timeout_sec=args.timeout)
            if val_data is not None:
                (case_dir / "validate.json").write_text(json.dumps(val_data, ensure_ascii=False, indent=2), encoding="utf-8")
                crow["l1_validate_ok"] = bool(val_data.get("valid", False))
                crow["l1_validate_errors"] = int(val_data.get("error_count", 0) or 0)
                crow["l1_validate_warnings"] = int(val_data.get("warning_count", 0) or 0)
                codes = sorted({str(d.get("code", "")) for d in (val_data.get("diagnostics") or []) if d.get("code")})
                crow["l1_validate_codes"] = ",".join(codes)
            elif val_err:
                f_errors.write(json.dumps({"case_id": cid, "stage": "validate", "error": val_err}) + "\n")

            _, phys_data, phys_err = _run_debim_json(["physics", "-m", str(debim_path)], timeout_sec=args.timeout)
            if phys_data is not None:
                (case_dir / "physics.json").write_text(json.dumps(phys_data, ensure_ascii=False, indent=2), encoding="utf-8")
                crow["l1_physics_ok"] = bool(phys_data.get("valid", False))
                crow["l1_physics_errors"] = int(phys_data.get("error_count", 0) or 0)
                crow["l1_physics_warnings"] = int(phys_data.get("warning_count", 0) or 0)
                crow["l1_anchored_count"] = int(phys_data.get("anchored_count", 0) or 0)
                crow["l1_total_elements"] = int(phys_data.get("total_elements", 0) or 0)
            elif phys_err:
                f_errors.write(json.dumps({"case_id": cid, "stage": "physics", "error": phys_err}) + "\n")

            crow["pass_l1"] = bool(crow["l1_validate_ok"] and crow["l1_physics_ok"])
            crow["score_l1"] = round(
                (0.5 if crow["l1_validate_ok"] else 0.0) + (0.5 if crow["l1_physics_ok"] else 0.0),
                4,
            )

            # ---------------------------------------------------------------
            # Layer 2: debim qto vs ground truth
            # ---------------------------------------------------------------
            _, qto_data, qto_err = _run_debim_json(["qto", "-m", str(debim_path)], timeout_sec=args.timeout)
            if qto_data is not None:
                (case_dir / "qto.json").write_text(json.dumps(qto_data, ensure_ascii=False, indent=2), encoding="utf-8")
                qcmp = compare_qto(case["ground_truth"], qto_data, rel_tol=args.qto_tol)
                crow["l2_metrics_checked"] = qcmp["checked"]
                crow["l2_metrics_passed"] = qcmp["passed"]
                crow["l2_mape_pct"] = "" if qcmp["mape_pct"] is None else qcmp["mape_pct"]
                crow["l2_pred_json"] = json.dumps(qcmp["pred_subset"], ensure_ascii=False)
                crow["l2_detail_json"] = json.dumps(qcmp["detail"], ensure_ascii=False)
                crow["pass_l2"] = bool(qcmp["pass_l2"])
                crow["score_l2"] = qcmp["score_l2"]
            elif qto_err:
                f_errors.write(json.dumps({"case_id": cid, "stage": "qto", "error": qto_err}) + "\n")

            # ---------------------------------------------------------------
            # Layer 3: Export DXF + verify_dxf.py --strict-layers
            # ---------------------------------------------------------------
            dxf_dir = case_dir / "dxf"
            png_dir = case_dir / "png"
            expected_tags: Set[str] = set()
            union_tags: Set[str] = set()
            sheet_reports: List[Dict[str, Any]] = []
            case_sheet_rows: List[Dict[str, Any]] = []

            try:
                manifest_raw: Any = {}
                try:
                    manifest_raw = yaml.safe_load(yaml_text) or {}
                except yaml.YAMLError as yexc:
                    f_errors.write(
                        json.dumps({"case_id": cid, "stage": "yaml_safe_load_warn", "error": str(yexc)[:500]}) + "\n"
                    )
                    manifest_raw = {}
                stats = _collect_manifest_stats(manifest_raw) if isinstance(manifest_raw, dict) else {}
                expected_tags = set(stats.get("expected_tags", []))
                target_sheets = fixed_sheets or _auto_select_sheets_for_model(stats, matrix) or ["A-101"]
                doc = readfile(str(debim_path))
                dxf_dir.mkdir(parents=True, exist_ok=True)
                dxf_errors = 0

                exported_sheets: List[Dict[str, Any]] = []
                for sid in target_sheets:
                    spec = matrix.get(sid, {})
                    discipline = str(spec.get("discipline", ""))
                    sheet_dxf = dxf_dir / f"{sid}.dxf"
                    sheet_png = png_dir / f"{sid}.png"

                    try:
                        doc.export_dxf(sheet_dxf, style=style_cfg, sheet=sid)
                    except Exception as exc:
                        dxf_errors += 1
                        f_errors.write(json.dumps({"case_id": cid, "sheet_id": sid, "stage": "export_dxf", "error": str(exc)[:500]}) + "\n")
                        continue

                    vrep = verify_dxf_file(sheet_dxf, strict_layers=True)
                    metrics = vrep.get("metrics") or {}
                    m_tags = metrics.get("entity_tag") or {}
                    m_layer = metrics.get("layer_block") or {}
                    m_sanity = metrics.get("cad_sanity") or {}

                    layer_zero = int(m_layer.get("layer_zero_count", 0) or 0)
                    audit_err = int(m_sanity.get("audit_error_count", 0) or 0)
                    entity_count = int(m_tags.get("total_entities", 0) or 0)
                    sheet_tags = _collect_all_dxf_tags(sheet_dxf)
                    union_tags.update(sheet_tags)

                    crow["l3_layer_zero_violations"] += layer_zero
                    crow["l3_audit_errors"] += audit_err
                    verify_passed = bool(vrep.get("passed", False)) and layer_zero == 0 and audit_err == 0

                    srow: Dict[str, Any] = {
                        "case_id": cid,
                        "run_id": run_id,
                        "lang": case["lang"],
                        "sheet_id": sid,
                        "discipline": discipline,
                        "entity_count": entity_count,
                        "debim_tag_count": len(sheet_tags),
                        "layer_zero_count": layer_zero,
                        "audit_error_count": audit_err,
                        "verify_passed": verify_passed,
                        "render_status": "skipped",
                        "png_width": 0,
                        "png_height": 0,
                        "evaluator_model": args.decision_model if dec_client else "",
                        "latency_ms": "",
                        "input_tokens": "",
                        "fit_framing": "",
                        "fit_framing_conf": "",
                        "legibility": "",
                        "legibility_conf": "",
                        "lineweight_symbols": "",
                        "lineweight_symbols_conf": "",
                        "completeness": "",
                        "completeness_conf": "",
                        "overall_verdict": "",
                        "overall_verdict_conf": "",
                        "p_overflow": "",
                        "p_text_overlap": "",
                        "p_title_block_clash": "",
                        "p_missing_symbol": "",
                        "p_broken_font": "",
                        "p_empty_sheet": "",
                        "p_too_small": "",
                        "dxf_path": str(sheet_dxf.relative_to(run_dir)).replace("\\", "/"),
                        "png_path": "",
                    }
                    exported_sheets.append(
                        {
                            "sid": sid,
                            "discipline": discipline,
                            "sheet_dxf": sheet_dxf,
                            "sheet_png": sheet_png,
                            "srow": srow,
                            "vrep": vrep,
                        }
                    )

                # -----------------------------------------------------------
                # Layer 4: Render PNG (cadcraft-cli) + gemini-decision-2 (parallel)
                # -----------------------------------------------------------
                def _run_l4_for_sheet(item: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool, bool]:
                    sid_ = item["sid"]
                    disc_ = item["discipline"]
                    dxf_p = item["sheet_dxf"]
                    png_p = item["sheet_png"]
                    sr = item["srow"]
                    errs: List[Dict[str, Any]] = []
                    rendered_ok = False
                    decided_ok = False

                    if cadcraft_bin:
                        ok_r, err_r = _render_dxf_with_cadcraft(
                            cadcraft_bin, dxf_p, png_p, args.png_width, args.png_height, timeout_sec=args.render_timeout
                        )
                        if ok_r:
                            sr["render_status"] = "ok"
                            rendered_ok = True
                            pw, ph = _safe_png_dimensions(png_p)
                            sr["png_width"] = pw
                            sr["png_height"] = ph
                            sr["png_path"] = str(png_p.relative_to(run_dir)).replace("\\", "/")
                        else:
                            sr["render_status"] = "failed"
                            errs.append({"case_id": cid, "sheet_id": sid_, "stage": "cadcraft_render", "error": err_r})

                    if dec_client is not None and sr["render_status"] == "ok":
                        meta_text = (
                            f"Inspect this rendered 2D CAD construction drawing sheet generated from a text prompt.\n"
                            f"case_id={cid}, lang={case['lang']}, sheet_id={sid_}, discipline={disc_}."
                        )
                        td0 = time.perf_counter()
                        try:
                            img_part = _make_image_part(png_p, resolution=args.resolution)
                            resp = _call_decisions_with_retry(
                                dec_client,
                                args.decision_model,
                                [{"type": "text", "text": meta_text}, img_part],
                                rubric_questions,
                            )
                            sr["latency_ms"] = round((time.perf_counter() - td0) * 1000.0, 2)
                            sr["input_tokens"] = _extract_input_tokens(resp)
                            answers = getattr(resp, "answers", None) or {}
                            fit, fit_c = _extract_score(answers.get("fit_framing"))
                            leg, leg_c = _extract_score(answers.get("legibility"))
                            linew, linew_c = _extract_score(answers.get("lineweight_symbols"))
                            comp, comp_c = _extract_score(answers.get("completeness"))
                            verdict, verdict_c, _ = _extract_choice(answers.get("overall_verdict"))
                            sr.update(
                                {
                                    "fit_framing": fit,
                                    "fit_framing_conf": fit_c,
                                    "legibility": leg,
                                    "legibility_conf": leg_c,
                                    "lineweight_symbols": linew,
                                    "lineweight_symbols_conf": linew_c,
                                    "completeness": comp,
                                    "completeness_conf": comp_c,
                                    "overall_verdict": verdict,
                                    "overall_verdict_conf": verdict_c,
                                    "p_overflow": _extract_noul(answers.get("p_overflow")),
                                    "p_text_overlap": _extract_noul(answers.get("p_text_overlap")),
                                    "p_title_block_clash": _extract_noul(answers.get("p_title_block_clash")),
                                    "p_missing_symbol": _extract_noul(answers.get("p_missing_symbol")),
                                    "p_broken_font": _extract_noul(answers.get("p_broken_font")),
                                    "p_empty_sheet": _extract_noul(answers.get("p_empty_sheet")),
                                    "p_too_small": _extract_noul(answers.get("p_too_small")),
                                }
                            )
                            decided_ok = True
                        except Exception as exc:
                            errs.append({"case_id": cid, "sheet_id": sid_, "stage": "decisions_api", "error": str(exc)[:500]})

                    return item, errs, rendered_ok, decided_ok

                l4_workers = max(1, int(getattr(args, "l4_workers", 1) or 1))
                if exported_sheets and (cadcraft_bin or dec_client is not None) and l4_workers > 1:
                    with ThreadPoolExecutor(max_workers=min(l4_workers, len(exported_sheets))) as pool:
                        l4_results = list(pool.map(_run_l4_for_sheet, exported_sheets))
                else:
                    l4_results = [_run_l4_for_sheet(item) for item in exported_sheets]

                for item, errs, rendered_ok, decided_ok in l4_results:
                    if rendered_ok:
                        crow["l4_png_rendered"] += 1
                    if decided_ok:
                        crow["l4_decisions_count"] += 1
                    for err_obj in errs:
                        f_errors.write(json.dumps(err_obj) + "\n")
                    case_sheet_rows.append(item["srow"])
                    sheet_rows.append(item["srow"])
                    sheets_writer.writerow(item["srow"])
                    sheet_reports.append({"sheet_id": item["sid"], "verify": item["vrep"]})

                crow["l3_sheets_generated"] = len(case_sheet_rows)
                if expected_tags:
                    matched = len(expected_tags & union_tags)
                    crow["l3_tag_parity_pct"] = round(matched / len(expected_tags) * 100.0, 2)
                crow["l3_dxf_status"] = (
                    "ok" if (case_sheet_rows and dxf_errors == 0)
                    else ("partial" if case_sheet_rows else "failed")
                )
                (case_dir / "verify_report.json").write_text(
                    json.dumps(sheet_reports, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except Exception as exc:
                crow["l3_dxf_status"] = "failed"
                crow["error"] = (crow["error"] + f" dxf: {exc}").strip()[:300]
                f_errors.write(json.dumps({"case_id": cid, "stage": "dxf_layer", "error": str(exc)[:500]}) + "\n")

            crow["pass_l3"] = bool(
                crow["l3_sheets_generated"] > 0
                and crow["l3_layer_zero_violations"] == 0
                and crow["l3_audit_errors"] == 0
                and crow["l3_dxf_status"] == "ok"
            )
            if crow["l3_sheets_generated"] > 0:
                clean_bonus = 0.5 if (crow["l3_layer_zero_violations"] == 0 and crow["l3_audit_errors"] == 0) else 0.0
                parity_part = 0.5 * min(1.0, float(crow["l3_tag_parity_pct"]) / 100.0)
                crow["score_l3"] = round(clean_bonus + parity_part, 4)

            # Aggregate Layer 4 decisions for this case
            scored_sheets = [s for s in case_sheet_rows if s["overall_verdict"]]
            score_l4_val: Optional[float] = None
            if scored_sheets:
                m_fit = sum(float(s["fit_framing"]) for s in scored_sheets) / len(scored_sheets)
                m_leg = sum(float(s["legibility"]) for s in scored_sheets) / len(scored_sheets)
                m_line = sum(float(s["lineweight_symbols"]) for s in scored_sheets) / len(scored_sheets)
                m_comp = sum(float(s["completeness"]) for s in scored_sheets) / len(scored_sheets)
                pass_rate = sum(1 for s in scored_sheets if s["overall_verdict"] == "PASS") / len(scored_sheets)
                maj_verdict = Counter(s["overall_verdict"] for s in scored_sheets).most_common(1)[0][0]
                # Mean rubric normalized from 0..4 scale to 0..1
                score_l4_val = round(((m_fit + m_leg + m_line + m_comp) / 4.0) / 4.0, 4)
                crow.update(
                    {
                        "l4_mean_fit_framing": round(m_fit, 3),
                        "l4_mean_legibility": round(m_leg, 3),
                        "l4_mean_lineweight": round(m_line, 3),
                        "l4_mean_completeness": round(m_comp, 3),
                        "l4_pass_sheet_rate": round(pass_rate, 3),
                        "l4_majority_verdict": maj_verdict,
                        "pass_l4": pass_rate >= 0.5,
                        "score_l4": score_l4_val,
                    }
                )

            crow["aec_bench_score"] = compute_composite_score(
                float(crow["score_l1"]), float(crow["score_l2"]), float(crow["score_l3"]), score_l4_val
            )
            crow["all_4_layers_pass"] = bool(
                crow["pass_l1"] and crow["pass_l2"] and crow["pass_l3"] and (crow["pass_l4"] if score_l4_val is not None else False)
            )
            crow["elapsed_ms"] = round((time.perf_counter() - t_case) * 1000.0, 2)

            case_rows.append(crow)
            cases_writer.writerow(crow)
            f_cases.flush()
            f_sheets.flush()

            logger.info(
                "[%d/%d] %s (%s) L1=%s L2=%s(%s%%) L3=%s L4=%s Score=%.1f",
                idx,
                len(cases),
                cid,
                case["lang"],
                "OK" if crow["pass_l1"] else "FAIL",
                "OK" if crow["pass_l2"] else "FAIL",
                crow["l2_mape_pct"] if crow["l2_mape_pct"] != "" else "n/a",
                "OK" if crow["pass_l3"] else "FAIL",
                crow["l4_majority_verdict"] or ("SKIP" if args.skip_layer4 else "N/A"),
                crow["aec_bench_score"],
            )

    summary = _summarize_runs(
        case_rows,
        sheet_rows,
        meta={
            "run_id": run_id,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "source_file": str(source_file),
            "total_cases": len(cases),
            "qto_tol": args.qto_tol,
            "generator_provider": args.generator_provider,
            "generator_model": effective_generator_model,
            "decision_model": args.decision_model if dec_client else None,
            "cadcraft_bin": cadcraft_bin,
            "l4_workers": max(1, int(getattr(args, "l4_workers", 1) or 1)),
        },
    )
    summary_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="deBIM-AEC-Bench: 4-layer Text-to-Construction-DXF benchmark runner."
    )
    p.add_argument("--dataset-dir", required=True, help="Path to dataset directory or JSONL/JSON/CSV file.")
    p.add_argument("--output-dir", required=True, help="Output directory for run artifacts and leaderboard CSVs.")
    p.add_argument("--run-id", default=None, help="Run/model identifier (defaults to timestamp).")
    p.add_argument("--predictions-dir", default=None, help="Directory with pre-generated <case_id>.debim files.")
    p.add_argument("--predictions-jsonl", default=None, help="JSONL with {case_id, debim_yaml|response}.")
    p.add_argument("--use-reference-debim", action="store_true", help="Fallback to reference_debim column if present.")
    p.add_argument("--generator-provider", choices=["none", "gemini"], default="none", help="Optional LLM generator.")
    p.add_argument("--generator-model", default=None, help="Generator model ID recorded in summary.json (defaults to gemini-3.5-flash-lite only when --generator-provider gemini).")
    p.add_argument("--decision-model", default="gemini-decision-2", help="Decisions API model for Layer 4.")
    p.add_argument("--style", default=None, help="Path to dxf_style_v2.yaml.")
    p.add_argument("--sheets", default=None, help="Comma-separated sheet IDs (default: auto-select per model).")
    p.add_argument("--overflow", default="auto_fit", choices=["warn_clip", "auto_fit", "error"])
    p.add_argument("--qto-tol", type=float, default=0.02, help="Relative tolerance for Layer 2 QTO comparison (default: 0.02).")
    p.add_argument("--cadcraft-bin", default=None, help="Path to Linux/Windows cadcraft-cli binary.")
    p.add_argument("--png-width", type=int, default=2400)
    p.add_argument("--png-height", type=int, default=1600)
    p.add_argument("--render-timeout", type=int, default=120)
    p.add_argument("--l4-workers", type=int, default=4, help="Concurrent workers for Layer 4 PNG render & Decisions API (default: 4).")
    p.add_argument("--resolution", default="medium", choices=["low", "medium", "high", "ultra_high"])
    p.add_argument("--timeout", type=int, default=60, help="Subprocess timeout per debim CLI call.")
    p.add_argument("--skip-layer4", action="store_true", help="Skip PNG render and Decisions API evaluation.")
    p.add_argument("--skip-decisions", action="store_true", help="Render PNGs only without calling Decisions API.")
    p.add_argument("--no-render-png", action="store_true", help="Skip cadcraft-cli PNG rendering.")
    p.add_argument("--limit", type=int, default=0, help="Run at most N cases (0 = all).")
    p.add_argument("--dry-run", action="store_true", help="Inspect loaded cases & config without running layers.")
    p.add_argument("--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    run_benchmark(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
