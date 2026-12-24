#!/usr/bin/env python3
"""
Package the clean 370-IFC debim 2D DXF dataset + AI evaluation tables for publishing on Kaggle.

Merges:
  - Base dataset (`index/models.csv`, `index/sheets.csv`, `artifacts/<model_id>/...`)
  - Optional evaluator outputs (`evals/<evaluator_id>/layout_decisions.csv`, `sheet_rubric.csv`)

Writes:
  - `<out_dir>/README.md` (Kaggle Dataset Card with verified stats, tiers, licenses, usage examples)
  - `<out_dir>/dataset-metadata.json` (ready for `kaggle datasets create` / `version`)
  - `<out_dir>/index/sheets_with_evals.csv` (optional flattened join for instant Pandas/HF loading)

Usage:
  python scripts/package_kaggle_dataset.py \
      --dataset-dir path/to/debim_dxf_371_dataset \
      --eval-dir path/to/debim_dxf_371_eval/evals/gemini-decision-2 \
      --dataset-id pridatakon/debim-dxf-370-benchmark
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import shutil
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def _read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _compute_stats(
    models: List[Dict[str, str]],
    sheets: List[Dict[str, str]],
    rubric: List[Dict[str, str]],
) -> Dict[str, Any]:
    tiers = collections.Counter(r.get("complexity_tier", "") for r in models)
    import_ok = sum(1 for r in models if r.get("import_status") == "ok")
    dxf_ok = sum(1 for r in models if r.get("dxf_status") == "ok")
    png_ok = sum(1 for r in models if r.get("png_status") == "ok")
    layer0 = sum(int(r.get("layer_zero_violations") or 0) for r in models)
    audit_err = sum(int(r.get("audit_errors") or 0) for r in models)

    fb_parity = [
        float(r["dxf_tag_parity_pct"])
        for r in models
        if r.get("complexity_tier") == "full_building" and r.get("dxf_status") in ("ok", "partial")
    ]
    verdicts = collections.Counter(r.get("overall_verdict", "") for r in rubric) if rubric else {}
    defects: Dict[str, float] = {}
    if rubric:
        for col in (
            "p_empty_sheet",
            "p_text_overlap",
            "p_missing_symbol",
            "p_too_small",
            "p_overflow",
            "p_broken_font",
            "p_title_block_clash",
        ):
            hi = sum(1 for r in rubric if float(r.get(col) or 0.0) >= 0.5)
            defects[col] = round(hi / len(rubric) * 100.0, 1)

    return {
        "total_models": len(models),
        "total_sheets": len(sheets),
        "tiers": dict(tiers),
        "import_ok": import_ok,
        "dxf_ok": dxf_ok,
        "png_ok": png_ok,
        "layer0": layer0,
        "audit_err": audit_err,
        "fb_parity_median": round(statistics.median(fb_parity), 2) if fb_parity else 0.0,
        "fb_parity_mean": round(statistics.mean(fb_parity), 2) if fb_parity else 0.0,
        "rubric_count": len(rubric),
        "verdicts": dict(verdicts),
        "defect_pct": defects,
    }


def _render_readme(stats: Dict[str, Any], evaluator_id: str) -> str:
    t = stats["tiers"]
    lines = [
        "# deBIM 2D DXF & Multimodal CAD QA Benchmark (370 IFC Corpus)",
        "",
        "A paired 5-layer AEC dataset linking **3D BIM (`.ifc`)**, **Declarative BIM (`.debim`)**,",
        "**ISO-layered 2D CAD (`.dxf`)**, **rendered CAD PNGs (Linux `cadcraft-cli`)**, and",
        "**deterministic + AI QA evaluation scores** across 370 curated IFC models.",
        "",
        "> **License-Clean Corpus:** Derived exclusively from the 370-file cleaned",
        "> `debim-real-ifc-benchmark` v2 (the 8-file `CC BY-ND 4.0` OpenSourceBIM IFC Files subset was removed prior to generation).",
        "",
        "## Dataset Summary",
        f"- **IFC models:** `{stats['total_models']}` (`import_ok={stats['import_ok']}`, `dxf_ok={stats['dxf_ok']}`, `png_ok={stats['png_ok']}`)",
        f"- **2D CAD sheets (DXF + PNG):** `{stats['total_sheets']}`",
        f"- **ISO Layer 0 violations:** `{stats['layer0']}` | **CAD audit errors:** `{stats['audit_err']}`",
        f"- **`full_building` Union Tag Parity:** median **`{stats['fb_parity_median']}%`** (mean `{stats['fb_parity_mean']}%`)",
        "",
        "## Complexity Tiers (`complexity_tier`)",
        "| Tier | Count | Description |",
        "|---|---:|---|",
        f"| `full_building` | {t.get('full_building', 0)} | Multi-element buildings (`>=20` elements, multiple classes) |",
        f"| `partial_building` | {t.get('partial_building', 0)} | Partial assemblies (`5–19` elements, `>=2` classes) |",
        f"| `component_test` | {t.get('component_test', 0)} | Isolated component/regression test fixtures |",
        f"| `empty_or_invalid` | {t.get('empty_or_invalid', 0)} | Legacy/malformed/empty IFC files (intentional error tests) |",
        "",
    ]
    if stats["rubric_count"] > 0:
        v = stats["verdicts"]
        lines.extend(
            [
                f"## AI Visual QA Scores (`evals/{evaluator_id}/`)",
                f"- **Sheets evaluated:** `{stats['rubric_count']}` (0 output tokens, single-pass calibrated probabilities)",
                f"- **Verdicts:** `PASS={v.get('PASS', 0)}`, `MINOR_FIX={v.get('MINOR_FIX', 0)}`, `MAJOR_FIX={v.get('MAJOR_FIX', 0)}`, `FAIL={v.get('FAIL', 0)}`",
                "- **Score scale:** `0.0–4.0` (5-level ordered rubric: `fit_framing`, `legibility`, `lineweight_symbols`, `completeness`)",
                "",
                "| Defect Flag (`prob >= 0.5`) | % of Sheets |",
                "|---|---:|",
            ]
        )
        for col, pct in stats["defect_pct"].items():
            lines.append(f"| `{col}` | {pct:.1f}% |")
        lines.append("")

    lines.extend(
        [
            "## Directory Layout",
            "```text",
            "index/",
            "  models.csv                # 1 row per IFC (tier, bbox, parity, status)",
            "  sheets.csv                # 1 row per DXF/PNG sheet",
            "  sheets_with_evals.csv     # Joined table (sheets + AI rubric scores)",
            "  errors.jsonl              # Structured errors & diagnostics",
            "artifacts/<model_id>/",
            "  meta.json",
            "  model.debim",
            "  verify_report.json        # 5-metric CAD verification + union tag parity",
            "  dxf/<sheet_id>.dxf",
            "  png/<sheet_id>.png        # Rendered headlessly via Linux cadcraft-cli",
            f"evals/{evaluator_id}/",
            "  layout_decisions.csv      # Part A: AI-selected paper/scale/orientation/sheets",
            "  sheet_rubric.csv          # Part B: 0–4 rubric scores + verdict + 7 defect probs",
            "  raw_responses.jsonl       # Full API response probabilities & confidence",
            "```",
            "",
            "## Quick Start (Python / Pandas)",
            "```python",
            "import pandas as pd",
            "",
            "models = pd.read_csv('index/models.csv')",
            "sheets = pd.read_csv('index/sheets_with_evals.csv')",
            "",
            "# Filter to full buildings only",
            "buildings = models[models['complexity_tier'] == 'full_building']",
            "bldg_sheets = sheets[sheets['complexity_tier'] == 'full_building']",
            "print(bldg_sheets['overall_verdict'].value_counts())",
            "```",
            "",
            "## License & Attribution",
            "Upstream source files retain their original licenses:",
            "- **`06_adversarial_and_standard_suite/` & `debim` metadata/evals:** **CC BY 4.0** (deBIM Project)",
            "- **`01_buildingSMART_official/`:** **CC BY 4.0** ([buildingSMART/Sample-Test-Files](https://github.com/buildingSMART/Sample-Test-Files))",
            "- **`05_ifcopenshell_files/`:** **LGPL-3.0-or-later / GPL-3.0-or-later** ([IfcOpenShell](https://github.com/IfcOpenShell/IfcOpenShell))",
            "- **`03_opensourceBIM_TestFiles/`:** Individual upstream author licenses ([opensourceBIM/TestFiles](https://github.com/opensourceBIM/TestFiles))",
            "- **Renderer:** Headless Linux [`cadcraft-cli`](https://github.com/storytold/cadcraft) (pure Rust, zero-license CAD)",
            "",
        ]
    )
    return "\n".join(lines)


def build_package(args: argparse.Namespace) -> Dict[str, Any]:
    ds_dir = Path(args.dataset_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else ds_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    models = _read_csv(ds_dir / "index" / "models.csv")
    sheets = _read_csv(ds_dir / "index" / "sheets.csv")

    evaluator_id = args.evaluator_id
    rubric: List[Dict[str, str]] = []
    if args.eval_dir:
        eval_src = Path(args.eval_dir).resolve()
        evaluator_id = evaluator_id or eval_src.name
        eval_dst = out_dir / "evals" / evaluator_id
        if eval_src != eval_dst:
            eval_dst.mkdir(parents=True, exist_ok=True)
            for fn in ("layout_decisions.csv", "sheet_rubric.csv", "raw_responses.jsonl"):
                if (eval_src / fn).exists():
                    shutil.copy2(eval_src / fn, eval_dst / fn)
        rubric = _read_csv(eval_dst / "sheet_rubric.csv")

    # Build joined index/sheets_with_evals.csv when rubric is available
    if rubric and sheets:
        rmap = {(r["model_id"], r["sheet_id"]): r for r in rubric}
        mmap = {m["model_id"]: m for m in models}
        extra_cols = [
            "complexity_tier",
            "dxf_tag_parity_pct",
            "fit_framing",
            "legibility",
            "lineweight_symbols",
            "completeness",
            "overall_verdict",
            "overall_verdict_conf",
            "p_overflow",
            "p_text_overlap",
            "p_title_block_clash",
            "p_missing_symbol",
            "p_broken_font",
            "p_empty_sheet",
            "p_too_small",
        ]
        joined_fields = list(sheets[0].keys()) + [c for c in extra_cols if c not in sheets[0]]
        joined_rows: List[Dict[str, Any]] = []
        for s in sheets:
            row = dict(s)
            m = mmap.get(s["model_id"], {})
            r = rmap.get((s["model_id"], s["sheet_id"]), {})
            row["complexity_tier"] = r.get("complexity_tier") or m.get("complexity_tier", "")
            row["dxf_tag_parity_pct"] = m.get("dxf_tag_parity_pct", "")
            for c in extra_cols[2:]:
                row[c] = r.get(c, "")
            joined_rows.append(row)
        _write_csv(out_dir / "index" / "sheets_with_evals.csv", joined_fields, joined_rows)

    stats = _compute_stats(models, sheets, rubric)
    readme_text = _render_readme(stats, evaluator_id or "gemini-decision-2")
    (out_dir / "README.md").write_text(readme_text, encoding="utf-8")

    metadata = {
        "id": args.dataset_id,
        "title": args.title,
        "subtitle": f"{stats['total_models']} IFC -> .debim -> {stats['total_sheets']} DXF/PNG + AI QA scores",
        "description": readme_text,
        "licenses": [{"name": "other"}],
        "keywords": ["engineering", "architecture", "cad", "bim", "computer vision"],
    }
    (out_dir / "dataset-metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"out_dir": str(out_dir), "stats": stats}, ensure_ascii=False, indent=2))
    return stats


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Package debim 2D DXF dataset + evals for Kaggle.")
    p.add_argument("--dataset-dir", required=True, help="Directory with index/models.csv & index/sheets.csv.")
    p.add_argument("--eval-dir", default=None, help="Directory with layout_decisions.csv & sheet_rubric.csv.")
    p.add_argument("--out-dir", default=None, help="Destination directory (defaults to --dataset-dir).")
    p.add_argument("--dataset-id", default="pridatakon/debim-dxf-370-benchmark", help="Kaggle dataset slug.")
    p.add_argument("--title", default="deBIM 2D DXF & Multimodal CAD QA Benchmark", help="Kaggle dataset title.")
    p.add_argument("--evaluator-id", default=None, help="Evaluator name under evals/ (defaults to eval-dir name).")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    build_package(parse_args(argv))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
