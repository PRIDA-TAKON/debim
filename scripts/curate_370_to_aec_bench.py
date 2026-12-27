#!/usr/bin/env python3
"""
Curate real-building `.debim` manifests from `debim-dxf-370-benchmark` into
structured bilingual (TH/EN) AEC-Bench v2 JSONL tasks.

Produces 3 complementary task families from clean `models.csv` entries:
  1. `creation`        — Text-to-BIM full generation (<= --max-creation-elements)
  2. `edit_completion` — Partial `.debim` with a target class removed; restore it
  3. `self_healing`    — Realistic mutations matching observed LLM failures:
                         * `swap_grid_xy`     (like Gemma 4 `35_th`, `40_en`)
                         * `float_slab_z`     (like Gemma 4 `97_en`, +0.28m)
                         * `trailing_bracket` (like Gemma 4 `19_th`, stray `]`)

Usage:
  python scripts/curate_370_to_aec_bench.py \
      --dataset-dir /kaggle/input/debim-dxf-370-benchmark \
      --output-dir /kaggle/working/aec_bench_v2_curated \
      --run-oracle \
      --limit-per-task 40
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import yaml

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
SUPPORTED_CANONICAL_QTO = {
    "concrete_volume_m3": "total_concrete_m3",
    "formwork_area_m2": "total_formwork_m2",
    "rebar_weight_kg": "total_rebar_kg",
    "slab_area_m2": "total_slab_area_m2",
    "wall_net_area_m2": "total_wall_net_area_m2",
    "roof_covering_area_m2": "total_roof_area_m2",
    "structural_steel_weight_kg": "total_steel_kg",
}

EDIT_TARGET_PRIORITY = ("IfcDoor", "IfcWindow", "IfcSlab", "IfcWall", "IfcBeam")


def _as_bool(val: Any) -> bool:
    return str(val or "").strip().lower() in ("true", "1", "yes", "y")


def _as_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(str(val).strip()))
    except Exception:
        return default


def _as_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(str(val).strip())
    except Exception:
        return default


def _run_debim_json(subcmd: Sequence[str], timeout_sec: int = 60) -> Tuple[int, Optional[Dict[str, Any]], str]:
    """Invoke `debim <subcmd> -f json` and return (returncode, parsed_json, stderr)."""
    cmd = ["debim", *subcmd, "-f", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        return -1, None, f"timeout after {timeout_sec}s"
    except FileNotFoundError as exc:
        return -1, None, f"debim CLI not found: {exc}"

    out = (proc.stdout or "").strip()
    if out:
        try:
            return proc.returncode, json.loads(out), (proc.stderr or "").strip()
        except json.JSONDecodeError:
            pass
    return proc.returncode, None, (proc.stderr or out)[:500]


def _extract_canonical_qto(qto_data: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Normalize `debim qto -f json` output into canonical benchmark keys."""
    if not isinstance(qto_data, dict):
        return {}
    src = qto_data.get("quantities") if isinstance(qto_data.get("quantities"), dict) else qto_data
    out: Dict[str, float] = {}
    for raw_key, canon_key in SUPPORTED_CANONICAL_QTO.items():
        val = src.get(raw_key)
        if val is None:
            val = src.get(canon_key)
        if isinstance(val, (int, float)) and val >= 0:
            out[canon_key] = round(float(val), 4)
    return out


def verify_numbers_preserved(source_text: str, rewritten_text: str) -> Tuple[bool, List[str]]:
    """Guardrail for optional LLM prompt rewriting: verify every numeric token remains present."""
    src_nums = Counter(NUMBER_RE.findall(source_text))
    dst_nums = Counter(NUMBER_RE.findall(rewritten_text))
    missing: List[str] = []
    for num, count in src_nums.items():
        if dst_nums.get(num, 0) < count:
            missing.extend([num] * (count - dst_nums.get(num, 0)))
    return (len(missing) == 0), missing


def _summarize_manifest(manifest: Dict[str, Any]) -> Dict[str, Any]:
    spatial = manifest.get("spatial_structure") or {}
    storeys = spatial.get("storeys") or []
    grids = manifest.get("grids") or {}
    axes_x = list((grids.get("axes_x") or {}).keys())
    axes_y = list((grids.get("axes_y") or {}).keys())
    elements = [e for e in (manifest.get("elements") or []) if isinstance(e, dict)]

    class_counts: Counter[str] = Counter()
    tags: List[str] = []
    for el in elements:
        cls = str(el.get("class") or "Unknown")
        class_counts[cls] += 1
        tag = el.get("tag")
        if tag:
            tags.append(str(tag))

    return {
        "storey_count": len(storeys) if isinstance(storeys, list) else 0,
        "storey_ids": [str(s.get("id")) for s in storeys if isinstance(s, dict) and s.get("id")],
        "axes_x": [str(a) for a in axes_x],
        "axes_y": [str(a) for a in axes_y],
        "total_elements": len(elements),
        "class_counts": dict(sorted(class_counts.items())),
        "expected_tags": sorted(set(tags)),
    }


def build_creation_prompts(row: Dict[str, str], stats: Dict[str, Any]) -> Tuple[str, str]:
    """Build deterministic bilingual TH/EN Text-to-BIM prompts from real model stats."""
    model_id = row.get("model_id", "building")
    w = _as_float(row.get("bbox_w_m"))
    d = _as_float(row.get("bbox_d_m"))
    h = _as_float(row.get("bbox_h_m"))
    storeys = stats["storey_count"] or _as_int(row.get("storey_count"), 1)
    class_parts_en = [f"{cnt} {cls}" for cls, cnt in stats["class_counts"].items()]
    class_parts_th = [f"{cls} จำนวน {cnt} ชิ้น" for cls, cnt in stats["class_counts"].items()]
    axes_desc = ""
    if stats["axes_x"] and stats["axes_y"]:
        axes_desc = f" (X: {stats['axes_x'][0]}..{stats['axes_x'][-1]}, Y: {stats['axes_y'][0]}..{stats['axes_y'][-1]})"

    prompt_en = (
        f"Create a valid `.debim` YAML manifest for real building '{model_id}' "
        f"({storeys} storey(s), approximate footprint {w:.2f}m x {d:.2f}m, height {h:.2f}m{axes_desc}). "
        f"Include exactly {stats['total_elements']} structural/architectural elements: "
        + ", ".join(class_parts_en)
        + ". Ensure `debim validate` and `debim physics` pass with zero errors."
    )
    prompt_th = (
        f"สร้างไฟล์ `.debim` YAML สำหรับอาคารจริง '{model_id}' "
        f"({storeys} ชั้น, ขนาดโดยประมาณ {w:.2f} ม. x {d:.2f} ม., สูง {h:.2f} ม.{axes_desc}) "
        f"โดยมีองค์ประกอบรวมทั้งหมด {stats['total_elements']} ชิ้น ได้แก่ "
        + ", ".join(class_parts_th)
        + " และต้องผ่านทั้ง `debim validate` และ `debim physics` โดยไม่มี error"
    )
    return prompt_th, prompt_en


def create_edit_completion_variant(
    manifest: Dict[str, Any],
) -> Optional[Tuple[str, List[str], str]]:
    """
    Remove one target IFC class from `manifest['elements']` to create an
    edit/completion task. Returns `(target_class, removed_tags, partial_yaml)`.
    """
    elements = [e for e in (manifest.get("elements") or []) if isinstance(e, dict)]
    if len(elements) < 5:
        return None
    present = {str(e.get("class") or "") for e in elements}
    target_cls = next((c for c in EDIT_TARGET_PRIORITY if c in present), None)
    if not target_cls:
        return None

    kept = [e for e in elements if str(e.get("class") or "") != target_cls]
    removed = [str(e.get("tag") or "") for e in elements if str(e.get("class") or "") == target_cls]
    if not kept or not removed:
        return None

    partial = dict(manifest)
    partial["elements"] = kept
    return target_cls, sorted(t for t in removed if t), yaml.safe_dump(partial, sort_keys=False, allow_unicode=True)


def create_self_healing_mutation(
    manifest: Dict[str, Any],
    raw_yaml: str,
    mutation_type: str,
) -> Optional[Tuple[str, str, str]]:
    """
    Apply a targeted mutation mirroring real LLM errors observed in deBIM-AEC-Bench.
    Returns `(mutation_type, broken_yaml, expected_hint)` or None if not applicable.
    """
    if mutation_type == "trailing_bracket":
        return (
            "trailing_bracket",
            raw_yaml.rstrip() + "\n]\n",
            "Remove the stray closing bracket `]` at the end of the YAML manifest.",
        )

    elements = [e for e in (manifest.get("elements") or []) if isinstance(e, dict)]
    if mutation_type == "swap_grid_xy":
        cloned = json.loads(json.dumps(manifest))
        for el in cloned.get("elements", []):
            pl = el.get("placement")
            if isinstance(pl, dict) and isinstance(pl.get("from_grid"), list) and len(pl["from_grid"]) == 2:
                x_axis, y_axis = str(pl["from_grid"][0]), str(pl["from_grid"][1])
                if x_axis != y_axis:
                    pl["from_grid"] = [y_axis, x_axis]
                    return (
                        "swap_grid_xy",
                        yaml.safe_dump(cloned, sort_keys=False, allow_unicode=True),
                        f"Fix swapped [axis_x, axis_y] grid order on element '{el.get('tag', '')}'.",
                    )
        return None

    if mutation_type == "float_slab_z":
        cloned = json.loads(json.dumps(manifest))
        for el in cloned.get("elements", []):
            if str(el.get("class") or "") == "IfcSlab":
                pl = el.setdefault("placement", {})
                if isinstance(pl, dict):
                    cur = _as_float(pl.get("offset_z"), 0.0)
                    pl["offset_z"] = round(cur + 0.28, 3)
                    return (
                        "float_slab_z",
                        yaml.safe_dump(cloned, sort_keys=False, allow_unicode=True),
                        f"Lower IfcSlab '{el.get('tag', '')}' `placement.offset_z` by -280.0mm to resolve E501_FLOATING_ELEMENT.",
                    )
        return None

    if not elements:
        return None
    return None


def _resolve_debim_path(dataset_dir: Path, row: Dict[str, str]) -> Optional[Path]:
    rel = (row.get("debim_path") or "").strip()
    if rel:
        cand = (dataset_dir / rel).resolve()
        if cand.exists():
            return cand
        cand_name = (dataset_dir / Path(rel).name).resolve()
        if cand_name.exists():
            return cand_name
    mid = (row.get("model_id") or "").strip()
    if mid:
        hits = sorted(dataset_dir.rglob(f"{mid}.debim"))
        if hits:
            return hits[0]
    return None


def curate_dataset(args: argparse.Namespace) -> Dict[str, Any]:
    dataset_dir = Path(args.dataset_dir).resolve()
    models_csv = Path(args.models_csv).resolve() if args.models_csv else None
    if models_csv is None:
        hits = sorted(dataset_dir.rglob("models.csv"))
        if not hits:
            raise FileNotFoundError(f"Could not find models.csv under {dataset_dir}")
        models_csv = hits[0]

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    out_jsonl = output_dir / "curated_cases.jsonl"
    out_summary = output_dir / "curated_summary.json"

    with open(models_csv, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    skipped = Counter()
    task_counts = Counter()
    tier_counts = Counter()
    mutation_counts = Counter()
    mutation_cycle = ("swap_grid_xy", "float_slab_z", "trailing_bracket")
    mutation_idx = 0

    curated: List[Dict[str, Any]] = []
    limit_per_task = max(0, int(args.limit_per_task))

    def _can_add(task_family: str) -> bool:
        return limit_per_task == 0 or task_counts[task_family] < limit_per_task

    for row in rows:
        mid = (row.get("model_id") or "").strip()
        tier = (row.get("complexity_tier") or "").strip()
        total_el = _as_int(row.get("total_elements"), 0)

        if tier == "empty_or_invalid" or total_el <= 0:
            skipped["empty_or_invalid"] += 1
            continue
        if (row.get("import_status") or "").strip().lower() != "ok":
            skipped["import_not_ok"] += 1
            continue
        if (row.get("dxf_status") or "").strip().lower() != "ok":
            skipped["dxf_not_ok"] += 1
            continue
        if _as_int(row.get("layer_zero_violations"), 0) != 0:
            skipped["layer_zero_violations"] += 1
            continue
        if _as_int(row.get("audit_errors"), 0) != 0:
            skipped["audit_errors"] += 1
            continue

        debim_path = _resolve_debim_path(dataset_dir, row)
        if debim_path is None:
            skipped["missing_debim_file"] += 1
            continue

        raw_yaml = debim_path.read_text(encoding="utf-8")
        try:
            manifest = yaml.safe_load(raw_yaml)
        except yaml.YAMLError:
            skipped["yaml_parse_error"] += 1
            continue
        if not isinstance(manifest, dict):
            skipped["invalid_manifest_root"] += 1
            continue

        oracle_qto: Dict[str, float] = {}
        validate_ok = True
        physics_ok = True
        if args.run_oracle:
            _, val_data, _ = _run_debim_json(["validate", "-m", str(debim_path)], timeout_sec=args.timeout)
            _, phys_data, _ = _run_debim_json(["physics", "-m", str(debim_path)], timeout_sec=args.timeout)
            _, qto_data, _ = _run_debim_json(["qto", "-m", str(debim_path)], timeout_sec=args.timeout)
            validate_ok = bool(isinstance(val_data, dict) and val_data.get("valid", False))
            physics_ok = bool(isinstance(phys_data, dict) and phys_data.get("valid", False))
            oracle_qto = _extract_canonical_qto(qto_data)
            if not (validate_ok and physics_ok):
                skipped["oracle_failed"] += 1
                continue

        stats = _summarize_manifest(manifest)
        base_meta = {
            "source_model_id": mid,
            "source_ifc": row.get("source_ifc", ""),
            "complexity_tier": tier,
            "storey_count": stats["storey_count"],
            "total_elements": stats["total_elements"],
            "class_counts": stats["class_counts"],
            "has_bathroom": _as_bool(row.get("has_bathroom")),
            "has_stair": _as_bool(row.get("has_stair")),
            "has_openings": _as_bool(row.get("has_openings")),
            "has_mep": _as_bool(row.get("has_mep")),
            "expected_tags": stats["expected_tags"],
            "ground_truth_qto": oracle_qto,
        }

        # 1) Creation task (small/medium clean models)
        if tier in ("partial_building", "full_building") and total_el <= args.max_creation_elements and _can_add("creation"):
            prompt_th, prompt_en = build_creation_prompts(row, stats)
            curated.append(
                {
                    "case_id": f"real_create_{mid}",
                    "task_family": "creation",
                    "prompt_th": prompt_th,
                    "prompt_en": prompt_en,
                    "gold_debim": raw_yaml,
                    **base_meta,
                }
            )
            task_counts["creation"] += 1
            tier_counts[tier] += 1

        # 2) Edit / Completion task (real full buildings, remove 1 class)
        if tier == "full_building" and total_el <= args.max_edit_elements and _can_add("edit_completion"):
            edit_res = create_edit_completion_variant(manifest)
            if edit_res is not None:
                target_cls, removed_tags, partial_yaml = edit_res
                curated.append(
                    {
                        "case_id": f"real_edit_{mid}_{target_cls.lower()}",
                        "task_family": "edit_completion",
                        "prompt_th": (
                            f"ไฟล์ `.debim` ด้านล่างของอาคาร '{mid}' ขาดองค์ประกอบประเภท `{target_cls}` "
                            f"จำนวน {len(removed_tags)} ชิ้น กรุณาเติมกลับให้ครบและผ่าน `debim validate` + `debim physics`"
                        ),
                        "prompt_en": (
                            f"The `.debim` manifest below for building '{mid}' is missing {len(removed_tags)} "
                            f"`{target_cls}` element(s). Restore them so `debim validate` and `debim physics` pass."
                        ),
                        "target_class": target_cls,
                        "removed_tags": removed_tags,
                        "input_debim": partial_yaml,
                        "gold_debim": raw_yaml,
                        **base_meta,
                    }
                )
                task_counts["edit_completion"] += 1

        # 3) Self-healing task (realistic LLM mutations)
        if tier in ("partial_building", "full_building") and total_el <= args.max_edit_elements and _can_add("self_healing"):
            mut_choice = mutation_cycle[mutation_idx % len(mutation_cycle)]
            mutation_idx += 1
            mut_res = create_self_healing_mutation(manifest, raw_yaml, mut_choice)
            if mut_res is None:
                mut_res = create_self_healing_mutation(manifest, raw_yaml, "trailing_bracket")
            if mut_res is not None:
                mut_name, broken_yaml, expected_hint = mut_res
                curated.append(
                    {
                        "case_id": f"real_heal_{mid}_{mut_name}",
                        "task_family": "self_healing",
                        "mutation_type": mut_name,
                        "expected_hint": expected_hint,
                        "prompt_th": (
                            f"ซ่อมไฟล์ `.debim` ของอาคาร '{mid}' ให้ผ่านทั้ง `debim validate`, `debim physics`, และ L3 DXF "
                            f"(ประเภทข้อผิดพลาด: `{mut_name}`)"
                        ),
                        "prompt_en": (
                            f"Repair the broken `.debim` manifest for building '{mid}' so it passes "
                            f"`debim validate`, `debim physics`, and L3 DXF export (fault: `{mut_name}`)."
                        ),
                        "input_debim": broken_yaml,
                        "gold_debim": raw_yaml,
                        **base_meta,
                    }
                )
                task_counts["self_healing"] += 1
                mutation_counts[mut_name] += 1

    with open(out_jsonl, "w", encoding="utf-8") as fout:
        for item in curated:
            fout.write(json.dumps(item, ensure_ascii=False) + "\n")

    summary = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "models_csv": str(models_csv),
        "total_rows_scanned": len(rows),
        "total_curated_cases": len(curated),
        "task_counts": dict(task_counts),
        "creation_tier_counts": dict(tier_counts),
        "self_healing_mutation_counts": dict(mutation_counts),
        "skipped_counts": dict(skipped),
        "run_oracle": bool(args.run_oracle),
        "output_jsonl": str(out_jsonl),
    }
    out_summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Curate real-building `.debim` models from debim-dxf-370-benchmark into AEC-Bench v2 JSONL tasks."
    )
    p.add_argument("--dataset-dir", required=True, help="Root path of debim-dxf-370-benchmark.")
    p.add_argument("--models-csv", default=None, help="Optional explicit path to models.csv.")
    p.add_argument("--output-dir", required=True, help="Directory for curated_cases.jsonl & curated_summary.json.")
    p.add_argument("--max-creation-elements", type=int, default=100, help="Max elements for full creation tasks.")
    p.add_argument("--max-edit-elements", type=int, default=300, help="Max elements for edit/self-healing tasks.")
    p.add_argument("--limit-per-task", type=int, default=0, help="Cap curated cases per task family (0 = all).")
    p.add_argument("--run-oracle", action="store_true", help="Run `debim validate/physics/qto` to verify & populate ground_truth_qto.")
    p.add_argument("--timeout", type=int, default=60, help="Timeout seconds per debim CLI oracle call.")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    curate_dataset(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
