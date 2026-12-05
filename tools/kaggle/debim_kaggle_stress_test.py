"""
debim Ultra-Stress Testing Runner for Kaggle (and High-Performance Batch Benchmarking).
Processes thousands of real-world IFC files in parallel with process isolation,
hard timeouts, failure taxonomy categorization, and comprehensive KPI analytics.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, TimeoutError
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

import ifcopenshell
import yaml

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from debim.importer import import_ifc_to_manifest
    from debim.compiler import compile_to_ifc
    from tools.compare_ifc import count_ifc_elements
except ImportError:
    # If running in bare environment where debim is installed via pip
    from debim.importer import import_ifc_to_manifest
    from debim.compiler import compile_to_ifc

    def count_ifc_elements(ifc_path: Path) -> Tuple[int, Counter]:
        ifc_file = ifcopenshell.open(str(ifc_path))
        elements = [e for e in ifc_file.by_type("IfcElement") if not e.is_a("IfcOpeningElement")]
        counter = Counter()
        for elem in elements:
            t = elem.is_a()
            if t == "IfcWallStandardCase":
                t = "IfcWall"
            elif t == "IfcDoorStandardCase":
                t = "IfcDoor"
            elif t == "IfcWindowStandardCase":
                t = "IfcWindow"
            counter[t] += 1
        return len(elements), counter


LEGACY_UNSUPPORTED_SCHEMAS = {"IFC20_LONGFORM", "IFC2X_FINAL", "IFC2X2_FINAL"}


def classify_dataset_file(ifc_path: Path, large_threshold_bytes: int) -> Tuple[str, str, str]:
    """
    Academic PRISMA-style pre-classification of raw corpus IFC files.
    Returns (dataset_tier, detected_schema, exclusion_reason).
    - VALID_STANDARD / VALID_LARGE_SCALE: valid IFC2X3/IFC4/IFC4X3 in-scope models
    - EXCLUDED_LFS_POINTER: Git LFS stub / non-SPF header (<512B or missing ISO-10303-21)
    - EXCLUDED_LEGACY_SCHEMA: Pre-IFC2X3 historical schemas unsupported by IfcOpenShell
    """
    size = ifc_path.stat().st_size
    try:
        with open(ifc_path, "r", encoding="utf-8", errors="ignore") as f:
            head = f.read(4096)
    except Exception as e:
        return ("EXCLUDED_CORRUPT_SYNTAX", "UNKNOWN", f"Unreadable file: {e}")

    head_upper = head.upper()
    if "VERSION HTTPS://GIT-LFS.GITHUB.COM" in head_upper or (size < 512 and "ISO-10303-21" not in head_upper):
        return (
            "EXCLUDED_LFS_POINTER",
            "UNKNOWN",
            "Git LFS pointer or truncated stub (<512B without ISO-10303-21 SPF header)",
        )
    if "ISO-10303-21" not in head_upper:
        return ("EXCLUDED_CORRUPT_SYNTAX", "UNKNOWN", "Missing ISO-10303-21 SPF header")

    m = re.search(r"FILE_SCHEMA\s*\(\s*\('([^']+)'\)", head, re.IGNORECASE)
    schema = m.group(1).upper() if m else "UNKNOWN"
    if schema in LEGACY_UNSUPPORTED_SCHEMAS:
        return (
            "EXCLUDED_LEGACY_SCHEMA",
            schema,
            f"Unsupported legacy pre-IFC2X3 schema ({schema})",
        )

    tier = "VALID_LARGE_SCALE" if size >= large_threshold_bytes else "VALID_STANDARD"
    return (tier, schema, "")


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS results (
            file_name TEXT PRIMARY KEY,
            file_path TEXT,
            file_size_bytes INTEGER,
            dataset_tier TEXT,
            exclusion_reason TEXT,
            ifc_schema TEXT,
            authoring_app TEXT,
            orig_physical_count INTEGER,
            extracted_yaml_count INTEGER,
            recompiled_ifc_count INTEGER,
            retention_rate_pct REAL,
            yaml_size_bytes INTEGER,
            compression_ratio_pct REAL,
            estimated_tokens_ifc INTEGER,
            estimated_tokens_yaml INTEGER,
            token_saving_pct REAL,
            duration_sec REAL,
            status TEXT,
            error_message TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Migrate existing DBs if missing new columns
    cols = {r[1] for r in conn.execute("PRAGMA table_info(results)").fetchall()}
    if "dataset_tier" not in cols:
        conn.execute("ALTER TABLE results ADD COLUMN dataset_tier TEXT DEFAULT 'VALID_STANDARD'")
    if "exclusion_reason" not in cols:
        conn.execute("ALTER TABLE results ADD COLUMN exclusion_reason TEXT DEFAULT ''")
    conn.commit()
    return conn


def get_completed_files(db_path: Path) -> set:
    if not db_path.exists():
        return set()
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute("SELECT file_name FROM results")
    rows = cursor.fetchall()
    conn.close()
    return {r[0] for r in rows}


def process_single_ifc(args_tuple: Tuple[str, str, int]) -> Dict[str, Any]:
    """
    Worker function executed in an isolated process.
    """
    ifc_path_str, work_dir_str, file_idx = args_tuple
    ifc_path = Path(ifc_path_str)
    work_dir = Path(work_dir_str)
    file_name = ifc_path.name

    res = {
        "file_name": file_name,
        "file_path": str(ifc_path),
        "file_size_bytes": ifc_path.stat().st_size,
        "ifc_schema": "UNKNOWN",
        "authoring_app": "UNKNOWN",
        "orig_physical_count": 0,
        "extracted_yaml_count": 0,
        "recompiled_ifc_count": 0,
        "retention_rate_pct": 0.0,
        "yaml_size_bytes": 0,
        "compression_ratio_pct": 0.0,
        "estimated_tokens_ifc": int(ifc_path.stat().st_size / 3.5),
        "estimated_tokens_yaml": 0,
        "token_saving_pct": 0.0,
        "duration_sec": 0.0,
        "status": "INIT",
        "error_message": "",
    }

    start_time = time.time()
    try:
        # 1. Inspect IFC header & elements
        ifc_obj = ifcopenshell.open(str(ifc_path))
        res["ifc_schema"] = getattr(ifc_obj, "schema", "UNKNOWN")
        apps = ifc_obj.by_type("IfcApplication")
        if apps:
            app = apps[0]
            res["authoring_app"] = f"{getattr(app, 'ApplicationFullName', '')} {getattr(app, 'Version', '')}".strip()

        orig_count, _ = count_ifc_elements(ifc_path)
        res["orig_physical_count"] = orig_count

        # 2. Convert to declarative debim manifest
        manifest = import_ifc_to_manifest(ifc_path)
        res["extracted_yaml_count"] = len(manifest.elements)

        # 3. Serialize to YAML
        yaml_out = work_dir / f"temp_{file_idx}_{ifc_path.stem}.yaml"
        manifest_dict = json.loads(manifest.model_dump_json(by_alias=True, exclude_none=True))
        with open(yaml_out, "w", encoding="utf-8") as f:
            yaml.safe_dump(manifest_dict, f, allow_unicode=True, sort_keys=False)

        yaml_size = yaml_out.stat().st_size
        res["yaml_size_bytes"] = yaml_size
        res["estimated_tokens_yaml"] = int(yaml_size / 3.5)

        if res["file_size_bytes"] > 0:
            res["compression_ratio_pct"] = round((1.0 - yaml_size / res["file_size_bytes"]) * 100.0, 2)
            res["token_saving_pct"] = res["compression_ratio_pct"]

        # 4. Re-compile back to IFC
        recomp_out = work_dir / f"temp_{file_idx}_{ifc_path.stem}_recompiled.ifc"
        compile_to_ifc(yaml_out, recomp_out)

        # 5. Count recompiled physical elements
        recomp_count, _ = count_ifc_elements(recomp_out)
        res["recompiled_ifc_count"] = recomp_count

        if orig_count > 0:
            res["retention_rate_pct"] = round(min(100.0, (recomp_count / orig_count) * 100.0), 2)
        else:
            res["retention_rate_pct"] = 100.0

        res["status"] = "SUCCESS" if res["retention_rate_pct"] >= 95.0 else "PARTIAL_RETENTION"

        # Cleanup temp files to preserve disk space
        if yaml_out.exists():
            yaml_out.unlink()
        if recomp_out.exists():
            recomp_out.unlink()

    except Exception as e:
        res["status"] = "ERROR"
        res["error_message"] = f"{type(e).__name__}: {str(e)}"

    res["duration_sec"] = round(time.time() - start_time, 2)
    return res


def scan_for_ifc_files(search_paths: List[Path]) -> List[Path]:
    """
    Recursively scan directories for *.ifc and *.IFC files.
    """
    files: List[Path] = []
    seen = set()
    for sp in search_paths:
        if not sp.exists():
            continue
        if sp.is_file() and sp.suffix.lower() == ".ifc":
            if str(sp) not in seen:
                files.append(sp)
                seen.add(str(sp))
            continue

        for root, _, filenames in os.walk(sp):
            for fn in filenames:
                if fn.lower().endswith(".ifc"):
                    fp = Path(root) / fn
                    if str(fp) not in seen:
                        files.append(fp)
                        seen.add(str(fp))
    return sorted(files, key=lambda f: f.stat().st_size)


def run_stress_test(
    input_dirs: List[Path],
    output_dir: Path,
    max_files: Optional[int] = None,
    timeout_sec: int = 60,
    large_timeout_sec: int = 600,
    large_file_threshold_mb: float = 20.0,
    workers: int = 4,
    resume: bool = True,
):
    output_dir.mkdir(parents=True, exist_ok=True)
    temp_work_dir = output_dir / "temp_run"
    temp_work_dir.mkdir(parents=True, exist_ok=True)

    db_path = output_dir / "debim_stress_test.sqlite"
    conn = init_db(db_path)

    completed = get_completed_files(db_path) if resume else set()
    print(f"[INFO] Found {len(completed)} already completed tasks in DB.")

    all_files = scan_for_ifc_files(input_dirs)
    print(f"[INFO] Discovered {len(all_files)} IFC files across input paths.")

    large_threshold_bytes = int(large_file_threshold_mb * 1024 * 1024)

    # Generate academic PRISMA dataset_manifest.csv covering 100% of raw corpus
    manifest_rows = []
    file_meta_map: Dict[str, Tuple[str, str, str]] = {}
    for f in all_files:
        tier, schema, reason = classify_dataset_file(f, large_threshold_bytes)
        file_meta_map[f.name] = (tier, schema, reason)
        manifest_rows.append(
            {
                "file_name": f.name,
                "file_path": str(f),
                "file_size_bytes": f.stat().st_size,
                "file_size_mb": round(f.stat().st_size / (1024 * 1024), 3),
                "dataset_tier": tier,
                "detected_schema": schema,
                "exclusion_reason": reason,
            }
        )
    import pandas as pd
    manifest_csv = output_dir / "dataset_manifest.csv"
    pd.DataFrame(manifest_rows).to_csv(manifest_csv, index=False)
    print(f"[INFO] Exported PRISMA dataset manifest ({len(manifest_rows)} files) to {manifest_csv}")

    pending_files = [f for f in all_files if f.name not in completed]
    if max_files:
        pending_files = pending_files[:max_files]

    print(
        f"[INFO] Running stress test on {len(pending_files)} files using {workers} workers "
        f"(standard timeout: {timeout_sec}s, large >={large_file_threshold_mb:.0f}MB timeout: {large_timeout_sec}s)..."
    )

    success_count = 0
    fail_count = 0
    timeout_count = 0

    # Separate pre-classified excluded files (record gracefully without spawning heavy workers)
    valid_pending: List[Path] = []
    for ifc_f in pending_files:
        tier, schema, reason = file_meta_map[ifc_f.name]
        if tier.startswith("EXCLUDED_"):
            fsize = ifc_f.stat().st_size
            conn.execute(
                """
                INSERT OR REPLACE INTO results (
                    file_name, file_path, file_size_bytes, dataset_tier, exclusion_reason,
                    ifc_schema, authoring_app, orig_physical_count, extracted_yaml_count,
                    recompiled_ifc_count, retention_rate_pct, yaml_size_bytes,
                    compression_ratio_pct, estimated_tokens_ifc, estimated_tokens_yaml,
                    token_saving_pct, duration_sec, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ifc_f.name, str(ifc_f), fsize, tier, reason,
                    schema, "EXCLUDED", 0, 0, 0, 0.0, 0, 0.0,
                    int(fsize / 3.5), 0, 0.0, 0.01, "EXCLUDED", reason,
                ),
            )
            conn.commit()
        else:
            valid_pending.append(ifc_f)

    print(
        f"[INFO] Pre-screened {len(pending_files) - len(valid_pending)} excluded/invalid corpus files; "
        f"executing {len(valid_pending)} valid in-scope IFC2X3/IFC4 models..."
    )

    executor = ProcessPoolExecutor(max_workers=workers)
    try:
        futures = {}
        for idx, ifc_f in enumerate(valid_pending):
            task = (str(ifc_f), str(temp_work_dir), idx)
            fut = executor.submit(process_single_ifc, task)
            futures[fut] = (ifc_f.name, str(ifc_f), ifc_f.stat().st_size)

        total_tasks = len(futures)
        completed_tasks = 0
        t_batch_start = time.time()

        for fut, (fname, fpath, fsize) in futures.items():
            completed_tasks += 1
            tier, _, _ = file_meta_map.get(fname, ("VALID_STANDARD", "UNKNOWN", ""))
            effective_timeout = large_timeout_sec if fsize >= large_threshold_bytes else timeout_sec
            try:
                res = fut.result(timeout=effective_timeout)
            except TimeoutError:
                timeout_count += 1
                res = {
                    "file_name": fname,
                    "file_path": fpath,
                    "file_size_bytes": fsize,
                    "ifc_schema": "UNKNOWN",
                    "authoring_app": "UNKNOWN",
                    "orig_physical_count": 0,
                    "extracted_yaml_count": 0,
                    "recompiled_ifc_count": 0,
                    "retention_rate_pct": 0.0,
                    "yaml_size_bytes": 0,
                    "compression_ratio_pct": 0.0,
                    "estimated_tokens_ifc": int(fsize / 3.5),
                    "estimated_tokens_yaml": 0,
                    "token_saving_pct": 0.0,
                    "duration_sec": float(effective_timeout),
                    "status": "TIMEOUT",
                    "error_message": f"Execution timed out after {effective_timeout}s",
                }
            except Exception as pe:
                fail_count += 1
                res = {
                    "file_name": fname,
                    "file_path": fpath,
                    "file_size_bytes": fsize,
                    "ifc_schema": "UNKNOWN",
                    "authoring_app": "UNKNOWN",
                    "orig_physical_count": 0,
                    "extracted_yaml_count": 0,
                    "recompiled_ifc_count": 0,
                    "retention_rate_pct": 0.0,
                    "yaml_size_bytes": 0,
                    "compression_ratio_pct": 0.0,
                    "estimated_tokens_ifc": int(fsize / 3.5),
                    "estimated_tokens_yaml": 0,
                    "token_saving_pct": 0.0,
                    "duration_sec": 0.0,
                    "status": "CRASH",
                    "error_message": f"Worker crashed: {str(pe)}",
                }

            if res["status"] in ("SUCCESS", "PARTIAL_RETENTION"):
                success_count += 1
            else:
                fail_count += 1

            # Save incrementally to SQLite
            conn.execute("""
                INSERT OR REPLACE INTO results (
                    file_name, file_path, file_size_bytes, dataset_tier, exclusion_reason,
                    ifc_schema, authoring_app, orig_physical_count, extracted_yaml_count,
                    recompiled_ifc_count, retention_rate_pct, yaml_size_bytes,
                    compression_ratio_pct, estimated_tokens_ifc, estimated_tokens_yaml,
                    token_saving_pct, duration_sec, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                res["file_name"], res["file_path"], res["file_size_bytes"],
                tier, "",
                res["ifc_schema"], res["authoring_app"], res["orig_physical_count"],
                res["extracted_yaml_count"], res["recompiled_ifc_count"],
                res["retention_rate_pct"], res["yaml_size_bytes"],
                res["compression_ratio_pct"], res["estimated_tokens_ifc"],
                res["estimated_tokens_yaml"], res["token_saving_pct"],
                res["duration_sec"], res["status"], res["error_message"],
            ))
            conn.commit()

            pct = (completed_tasks / total_tasks) * 100
            elapsed_m = (time.time() - t_batch_start) / 60
            eta_m = (elapsed_m / completed_tasks) * (total_tasks - completed_tasks) if completed_tasks > 0 else 0
            size_mb = fsize / (1024 * 1024)
            print(
                f"[{completed_tasks:>3}/{total_tasks}] ({pct:5.1f}%) [{res['status']:<15}] "
                f"{fname} ({size_mb:.1f}MB, lim={effective_timeout}s) | Ret: {res['retention_rate_pct']:.1f}% | "
                f"Time: {res['duration_sec']:.1f}s | ETA: {eta_m:.1f}m"
            )
    finally:
        # Force-terminate any hung C++ worker processes so shutdown does not block forever
        procs = getattr(executor, "_processes", None)
        if procs:
            for p in list(procs.values()):
                try:
                    if p.is_alive():
                        p.kill()
                except Exception:
                    pass
        executor.shutdown(wait=False, cancel_futures=True)

    # Generate Export CSV and Markdown summary
    export_analytics(conn, output_dir)
    conn.close()
    print("[INFO] Stress test completed successfully.")


def export_analytics(conn: sqlite3.Connection, output_dir: Path):
    import pandas as pd
    df = pd.read_sql_query("SELECT * FROM results", conn)

    csv_path = output_dir / "debim_benchmark_summary.csv"
    df.to_csv(csv_path, index=False)
    print(f"[INFO] Exported summary CSV to {csv_path}")

    total_files = len(df)
    if total_files == 0:
        return

    valid_df = df[~df["status"].isin(["EXCLUDED"])]
    excluded_df = df[df["status"] == "EXCLUDED"]
    success_df = valid_df[valid_df["status"].isin(["SUCCESS", "PARTIAL_RETENTION"])]
    valid_pass_rate = (len(success_df) / len(valid_df)) * 100.0 if len(valid_df) > 0 else 0.0
    avg_retention = success_df["retention_rate_pct"].mean() if len(success_df) > 0 else 0.0
    median_retention = success_df["retention_rate_pct"].median() if len(success_df) > 0 else 0.0
    avg_compression = success_df["compression_ratio_pct"].mean() if len(success_df) > 0 else 0.0
    total_tokens_saved = (success_df["estimated_tokens_ifc"] - success_df["estimated_tokens_yaml"]).sum()

    tier_breakdown = df["dataset_tier"].value_counts().to_markdown() if "dataset_tier" in df.columns else ""
    report_md = output_dir / "debim_benchmark_report.md"
    content = f"""# 📊 debim Ultra-Stress Testing Report (PRISMA Stratified Methodology)

## 1. Dataset Filtering Funnel (Raw Corpus -> Valid In-Scope Benchmark)
- **Total Raw Corpus Discovered:** {total_files} files
- **Excluded (Invalid / Out-of-Scope — Graceful Rejection 100%):** {len(excluded_df)} files
- **Valid In-Scope IFC2X3 / IFC4 / IFC4X3 Models:** {len(valid_df)} files

{tier_breakdown}

## 2. Valid In-Scope Benchmark Performance
- **In-Scope Completion Rate:** {valid_pass_rate:.1f}% ({len(success_df)}/{len(valid_df)})
- **Average Retention Rate:** {avg_retention:.1f}% (Median: {median_retention:.1f}%)
- **Average File Compression:** {avg_compression:.1f}%
- **Total LLM Tokens Saved:** {total_tokens_saved:,} tokens

## 3. Status Breakdown
{df['status'].value_counts().to_markdown()}

## 4. Non-Success / Exclusion Details
{df[df['status'] != 'SUCCESS']['error_message'].value_counts().head(15).to_markdown()}
"""
    report_md.write_text(content, encoding="utf-8")
    print(f"[INFO] Exported markdown report to {report_md}")


def main():
    parser = argparse.ArgumentParser(description="debim Ultra-Stress Testing Runner")
    parser.add_argument(
        "--input-dirs",
        nargs="+",
        default=["/kaggle/input", "./tests/fixtures"],
        help="Input directories containing IFC files",
    )
    parser.add_argument(
        "--output-dir",
        default="/kaggle/working" if Path("/kaggle/working").exists() else "./benchmark_output",
        help="Directory to store sqlite DB, CSV, and markdown reports",
    )
    parser.add_argument("--max-files", type=int, default=None, help="Limit number of files to process")
    parser.add_argument("--timeout", type=int, default=60, help="Per-file timeout (s) for standard files")
    parser.add_argument("--large-timeout", type=int, default=600, help="Per-file timeout (s) for large files (default: 600s = 10 min)")
    parser.add_argument("--large-threshold-mb", type=float, default=20.0, help="Size threshold in MB for large-file timeout")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1), help="Worker processes")
    parser.add_argument("--no-resume", action="store_true", help="Do not resume from existing sqlite DB")

    args = parser.parse_args()
    input_paths = [Path(p) for p in args.input_dirs]
    output_path = Path(args.output_dir)

    run_stress_test(
        input_dirs=input_paths,
        output_dir=output_path,
        max_files=args.max_files,
        timeout_sec=args.timeout,
        large_timeout_sec=args.large_timeout,
        large_file_threshold_mb=args.large_threshold_mb,
        workers=args.workers,
        resume=not args.no_resume,
    )


if __name__ == "__main__":
    main()
