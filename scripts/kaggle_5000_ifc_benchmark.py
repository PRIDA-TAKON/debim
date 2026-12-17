#!/usr/bin/env python3
"""
Kaggle 5,000-IFC 3-Way Round-Trip Benchmark Runner (debim 2.2.6a1).

For each .ifc file in `--input-dir` (default: /kaggle/input/debim-5000-ifc-benchmark):
  1. Import original .ifc -> .debim
  2. Generate HTML viewer + re-compile new .ifc
  3. Compare Original IFC vs New IFC vs HTML triangles & tags 1-to-1
  4. Write per-file CSV + aggregate JSON summary to `--output-dir`
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
import time
from collections import Counter
from pathlib import Path

import yaml
from debim.importer import import_ifc_to_manifest
from debim.mesh_parity import compare_3way_ifc_html


def run_benchmark(input_dir: Path, output_dir: Path, limit: int = 0) -> dict:
    ifc_files = sorted(
        p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".ifc"
    )
    if limit > 0:
        ifc_files = ifc_files[:limit]

    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "benchmark_3way_results.csv"
    summary_path = output_dir / "benchmark_3way_summary.json"

    totals = Counter()
    ok_count = 0
    err_count = 0

    fieldnames = [
        "file",
        "status",
        "elapsed_ms",
        "total_tags",
        "match_3way",
        "detail_gap",
        "lost_in_import",
        "lost_in_export",
        "extra_in_derived",
        "orig_ifc_tris",
        "new_ifc_tris",
        "html_tris",
        "error",
    ]

    with open(csv_path, "w", newline="", encoding="utf-8") as f_csv:
        writer = csv.DictWriter(f_csv, fieldnames=fieldnames)
        writer.writeheader()

        for idx, orig_ifc in enumerate(ifc_files, 1):
            t0 = time.perf_counter()
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    debim_path = Path(tmp) / f"{orig_ifc.stem}.debim"
                    manifest = import_ifc_to_manifest(str(orig_ifc))
                    data = manifest.model_dump(by_alias=True, exclude_none=True)
                    data.setdefault("schema", "IFC4-Minimal")
                    debim_path.write_text(
                        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                        encoding="utf-8",
                    )
                    rep = compare_3way_ifc_html(orig_ifc, debim_path)
                    c = rep.counts_by_status
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                    writer.writerow(
                        {
                            "file": str(orig_ifc.relative_to(input_dir)),
                            "status": "OK",
                            "elapsed_ms": elapsed_ms,
                            "total_tags": len(rep.entries),
                            "match_3way": c["MATCH_3WAY"],
                            "detail_gap": c["DETAIL_GAP"],
                            "lost_in_import": c["LOST_IN_IMPORT"],
                            "lost_in_export": c["LOST_IN_EXPORT"],
                            "extra_in_derived": c["EXTRA_IN_DERIVED"],
                            "orig_ifc_tris": rep.total_orig_ifc_triangles,
                            "new_ifc_tris": rep.total_new_ifc_triangles,
                            "html_tris": rep.total_html_triangles,
                            "error": "",
                        }
                    )
                    ok_count += 1
                    for k, v in c.items():
                        totals[k] += v
                    totals["orig_ifc_tris"] += rep.total_orig_ifc_triangles
                    totals["new_ifc_tris"] += rep.total_new_ifc_triangles
                    totals["html_tris"] += rep.total_html_triangles
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                writer.writerow(
                    {
                        "file": str(orig_ifc.relative_to(input_dir)),
                        "status": "ERROR",
                        "elapsed_ms": elapsed_ms,
                        "total_tags": 0,
                        "match_3way": 0,
                        "detail_gap": 0,
                        "lost_in_import": 0,
                        "lost_in_export": 0,
                        "extra_in_derived": 0,
                        "orig_ifc_tris": 0,
                        "new_ifc_tris": 0,
                        "html_tris": 0,
                        "error": str(exc)[:300],
                    }
                )
                err_count += 1

            if idx % 100 == 0 or idx == len(ifc_files):
                print(f"[{idx}/{len(ifc_files)}] ok={ok_count} err={err_count} match_3way={totals['MATCH_3WAY']}")

    summary = {
        "total_files": len(ifc_files),
        "ok_files": ok_count,
        "error_files": err_count,
        "aggregate_counts": dict(totals),
        "csv_path": str(csv_path),
    }
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description="Run 3-way IFC->debim->(new IFC + HTML) benchmark")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("/kaggle/input/debim-5000-ifc-benchmark"),
        help="Directory containing .ifc files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/kaggle/working/debim_benchmark"),
        help="Output directory for CSV & JSON summary",
    )
    parser.add_argument("--limit", type=int, default=0, help="Limit number of files (0 = all)")
    args = parser.parse_args()
    summary = run_benchmark(args.input_dir, args.output_dir, limit=args.limit)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
