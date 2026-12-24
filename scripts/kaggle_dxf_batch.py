#!/usr/bin/env python3
"""
Kaggle 371-IFC -> .debim -> Default 2D DXF -> Union Tag Parity -> cadcraft-cli PNG Batch Runner.

Outputs a publishable, Kaggle/HuggingFace-ready dataset layout:
  <output_dir>/
    README.md
    dataset_meta.json
    index/
      models.csv
      sheets.csv
      errors.jsonl
    artifacts/<model_id>/
      meta.json
      model.debim
      verify_report.json
      dxf/<sheet_id>.dxf
      png/<sheet_id>.png

Usage:
  python scripts/kaggle_dxf_batch.py \
      --input-dir /kaggle/input/debim-371-ifc \
      --output-dir /kaggle/working/debim_dxf_371_dataset \
      --cadcraft-bin cadcraft-cli
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import yaml

# Ensure repo root & scripts/ are importable when executed directly on Kaggle or locally.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from debim.document import readfile
from debim.draw.styled_dxf import load_dxf_style, load_sheet_matrix
from debim.importer import import_ifc_to_manifest
from verify_dxf import _extract_debim_tag, verify_dxf_file

logger = logging.getLogger("kaggle_dxf_batch")

BATHROOM_KEYWORDS = (
    "bath",
    "toilet",
    "wc",
    "restroom",
    "washroom",
    "powder",
    "shower",
    "ห้องน้ำ",
    "สุขา",
)
MAJOR_STRUCT_CLASSES = {"IfcColumn", "IfcBeam", "IfcFooting", "IfcSlab"}
MAJOR_ARCH_CLASSES = {"IfcWall", "IfcWallStandardCase", "IfcRoof", "IfcSpace"}
OPENING_CLASSES = {"IfcDoor", "IfcWindow"}
MEP_CLASSES = {
    "IfcPipeSegment",
    "IfcPipeFitting",
    "IfcDuctSegment",
    "IfcDuctFitting",
    "IfcCableCarrierSegment",
    "IfcFlowTerminal",
    "IfcSanitaryTerminal",
    "IfcLightFixture",
    "IfcOutlet",
    "IfcSwitchingDevice",
    "IfcAirTerminal",
    "IfcDistributionElement",
}
DIAGNOSTIC_CODE_RE = re.compile(r"\[?([EW]_[A-Z0-9_]+)\]?")

MODELS_FIELDNAMES = [
    "model_id",
    "source_ifc",
    "file_size_kb",
    "ifc_schema",
    "complexity_tier",
    "storey_count",
    "total_elements",
    "class_counts_json",
    "bbox_w_m",
    "bbox_d_m",
    "bbox_h_m",
    "has_bathroom",
    "has_stair",
    "has_openings",
    "has_mep",
    "import_status",
    "dxf_status",
    "png_status",
    "elapsed_import_ms",
    "elapsed_dxf_ms",
    "elapsed_png_ms",
    "expected_tags_debim",
    "dxf_union_tags",
    "dxf_missing_tags_count",
    "dxf_extra_tags_count",
    "dxf_tag_parity_pct",
    "sheets_generated",
    "sheets_overflow_count",
    "layer_zero_violations",
    "audit_errors",
    "debim_path",
    "verify_report_path",
]

SHEETS_FIELDNAMES = [
    "model_id",
    "sheet_id",
    "discipline",
    "paper_size",
    "orientation",
    "scale",
    "overflow_policy",
    "entity_count",
    "debim_tag_count",
    "layer_zero_count",
    "has_overflow_warning",
    "diagnostics_codes",
    "dxf_path",
    "png_path",
    "png_width",
    "png_height",
    "render_status",
]


class _LogCaptureHandler(logging.Handler):
    """Capture warning/error log messages emitted during DXF export for diagnostics."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: List[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.messages.append(record.getMessage())
        except Exception:
            pass


def _slugify_model_id(rel_path: Path, index: int) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", rel_path.stem).strip("_").lower()
    if not stem:
        stem = "model"
    stem = stem[:48]
    digest = hashlib.sha1(str(rel_path).encode("utf-8")).hexdigest()[:6]
    return f"{index:04d}_{stem}_{digest}"


def _extract_diag_codes(messages: Sequence[str]) -> List[str]:
    codes: List[str] = []
    seen: Set[str] = set()
    for msg in messages:
        for match in DIAGNOSTIC_CODE_RE.findall(msg):
            if match not in seen:
                seen.add(match)
                codes.append(match)
    return codes


def _safe_png_dimensions(png_path: Path) -> Tuple[int, int]:
    """Read PNG width/height directly from the IHDR header without extra dependencies."""
    try:
        with open(png_path, "rb") as f:
            sig = f.read(24)
        if len(sig) >= 24 and sig[:8] == b"\x89PNG\r\n\x1a\n" and sig[12:16] == b"IHDR":
            w = int.from_bytes(sig[16:20], "big")
            h = int.from_bytes(sig[20:24], "big")
            return w, h
    except Exception:
        pass
    return 0, 0


def _collect_manifest_stats(manifest_data: Dict[str, Any]) -> Dict[str, Any]:
    """Summarize elements, tags, storeys, semantic flags, and complexity tier."""
    elements_raw = manifest_data.get("elements")
    elements: List[Dict[str, Any]] = []
    if isinstance(elements_raw, list):
        elements = [e for e in elements_raw if isinstance(e, dict)]
    elif isinstance(elements_raw, dict):
        for k, v in elements_raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("tag", k)
                elements.append(item)

    class_counts: Counter[str] = Counter()
    expected_tags: Set[str] = set()
    has_bathroom = False
    has_stair = False
    has_openings = False
    has_mep = False

    for el in elements:
        ifc_class = str(el.get("class") or el.get("ifc_class") or el.get("type") or "Unknown")
        class_counts[ifc_class] += 1
        tag = el.get("tag")
        if tag is not None and str(tag).strip():
            expected_tags.add(str(tag).strip())

        if ifc_class in {"IfcStair", "IfcStairFlight"}:
            has_stair = True
        if ifc_class in OPENING_CLASSES:
            has_openings = True
        if ifc_class in MEP_CLASSES:
            has_mep = True
        if ifc_class == "IfcSpace":
            label = f"{el.get('tag', '')} {el.get('name', '')} {el.get('long_name', '')}".lower()
            if any(kw in label for kw in BATHROOM_KEYWORDS):
                has_bathroom = True

    spatial = manifest_data.get("spatial_structure") or {}
    storeys = spatial.get("storeys") if isinstance(spatial, dict) else []
    storey_count = len(storeys) if isinstance(storeys, list) else 0

    total_elements = len(elements)
    classes_present = set(class_counts.keys())
    has_struct = bool(classes_present & MAJOR_STRUCT_CLASSES)
    has_arch = bool(classes_present & MAJOR_ARCH_CLASSES)

    if total_elements == 0:
        complexity_tier = "empty_or_invalid"
    elif (has_struct and has_arch and total_elements >= 20) or (
        len(classes_present) >= 4 and total_elements >= 20
    ):
        complexity_tier = "full_building"
    elif total_elements >= 5 and len(classes_present) >= 2:
        complexity_tier = "partial_building"
    else:
        complexity_tier = "component_test"

    return {
        "storey_count": storey_count,
        "total_elements": total_elements,
        "class_counts": dict(sorted(class_counts.items())),
        "expected_tags": sorted(expected_tags),
        "has_bathroom": has_bathroom,
        "has_stair": has_stair,
        "has_openings": has_openings,
        "has_mep": has_mep,
        "complexity_tier": complexity_tier,
        "ifc_schema": str(manifest_data.get("schema") or "IFC4-Minimal"),
    }


def _compute_bbox_dims(debim_path: Path) -> Tuple[float, float, float]:
    """Compute approximate 3D bounding box dimensions (W, D, H) in metres from resolved model."""
    try:
        from debim.resolver import resolve_manifest
        from debim.schema import load_manifest

        manifest = load_manifest(str(debim_path))
        resolved = resolve_manifest(manifest)
        xs: List[float] = []
        ys: List[float] = []
        zs: List[float] = []
        for el in resolved.elements.values():
            bb = getattr(el, "bbox", None)
            if bb is not None and len(bb) >= 6:
                xs.extend([float(bb[0]), float(bb[3])])
                ys.extend([float(bb[1]), float(bb[4])])
                zs.extend([float(bb[2]), float(bb[5])])
                continue
            pos = getattr(el, "position", None)
            if pos is not None and len(pos) >= 3:
                xs.append(float(pos[0]))
                ys.append(float(pos[1]))
                zs.append(float(pos[2]))
        if xs and ys:
            w = round(max(xs) - min(xs), 3)
            d = round(max(ys) - min(ys), 3)
            h = round((max(zs) - min(zs)) if zs else 0.0, 3)
            return w, d, h
    except Exception:
        pass
    return 0.0, 0.0, 0.0


def _resolve_cadcraft_bin(explicit: Optional[str]) -> Optional[str]:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return str(p)
        found = shutil.which(explicit)
        if found:
            return found
        logger.warning("Specified --cadcraft-bin not found: %s", explicit)
        return None
    for candidate in ("cadcraft-cli", "cadcraft-cli.exe", "cadcraft.cli"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _collect_all_dxf_tags(dxf_path: Path) -> Set[str]:
    """Read every DEBIM XDATA tag in modelspace (no 50-item sample truncation)."""
    tags: Set[str] = set()
    try:
        import ezdxf

        doc = ezdxf.readfile(str(dxf_path))
        for entity in doc.modelspace():
            tag = _extract_debim_tag(entity)
            if tag:
                tags.add(tag)
    except Exception:
        pass
    return tags


def _render_dxf_with_cadcraft(
    cadcraft_bin: str,
    dxf_path: Path,
    png_path: Path,
    width: int,
    height: int,
    timeout_sec: int = 120,
) -> Tuple[bool, str]:
    png_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        cadcraft_bin,
        "convert",
        str(dxf_path),
        str(png_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode == 0 and png_path.exists() and png_path.stat().st_size > 0:
            return True, ""
        err = (proc.stderr or proc.stdout or f"exit_code={proc.returncode}").strip()
        return False, err[:500]
    except subprocess.TimeoutExpired:
        return False, f"timeout after {timeout_sec}s"
    except Exception as exc:
        return False, str(exc)[:500]


def _auto_select_sheets_for_model(
    stats: Dict[str, Any],
    matrix: Dict[str, Dict[str, Any]],
) -> List[str]:
    """Select only discipline sheets backed by real elements in the model (avoids blank sheets)."""
    cc = stats.get("class_counts") or {}
    present = {k for k, v in cc.items() if int(v or 0) > 0}
    has_any = bool(present)
    if not has_any:
        return []

    sheets: List[str] = []

    def _add(sid: str) -> None:
        if sid in matrix and sid not in sheets:
            sheets.append(sid)

    _add("A-001")
    _add("A-101")
    if int(stats.get("storey_count") or 0) >= 2:
        _add("A-102")
    if present & {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcBeam", "IfcRoof", "IfcStair", "IfcStairFlight"}:
        _add("A-201")
        _add("A-301")
    if present & {"IfcFooting", "IfcPile", "IfcSlab"}:
        _add("S-101")
    if present & {"IfcBeam", "IfcColumn", "IfcFooting"}:
        _add("S-102")
    return sheets


def _select_sheets(
    matrix: Dict[str, Dict[str, Any]],
    sheets_arg: Optional[str],
    disciplines_arg: Optional[str],
) -> List[str]:
    if sheets_arg:
        selected = [s.strip() for s in sheets_arg.split(",") if s.strip()]
        return [s for s in selected if s in matrix] or selected
    if disciplines_arg:
        wanted = {d.strip().upper() for d in disciplines_arg.split(",") if d.strip()}
        return [sid for sid, spec in matrix.items() if str(spec.get("discipline", "")).upper() in wanted]
    return list(matrix.keys())


def _write_dataset_card(output_dir: Path, meta: Dict[str, Any], tier_counts: Counter[str]) -> None:
    readme = output_dir / "README.md"
    lines = [
        "# debim 2D DXF Benchmark Dataset (371 IFC Corpus)",
        "",
        "Paired `.debim` manifests, ISO-layered 2D `.dxf` sheets, rendered `.png` drawings (`cadcraft-cli`),",
        "deterministic 5-metric verification reports, and pluggable AI evaluation rubrics (`evals/<model_id>/`).",
        "",
        "## Generation Metadata",
        f"- Created: `{meta['created_at']}`",
        f"- Total IFC files scanned: `{meta['total_ifc_files']}`",
        f"- Sheets requested per model: `{', '.join(meta['sheets_requested'])}`",
        f"- Style config: `{meta['style_path']}`",
        f"- Renderer: `{meta['cadcraft_bin'] or 'skipped'}` ({meta['png_width']}x{meta['png_height']})",
        "",
        "## Complexity Tier Breakdown",
        "| Tier | Count |",
        "|---|---:|",
    ]
    for tier in ("full_building", "partial_building", "component_test", "empty_or_invalid"):
        lines.append(f"| `{tier}` | {tier_counts.get(tier, 0)} |")
    lines.extend(
        [
            "",
            "## Directory Layout",
            "- `index/models.csv` — 1 row per IFC file (tier, bbox, parity, status)",
            "- `index/sheets.csv` — 1 row per generated DXF/PNG sheet",
            "- `index/errors.jsonl` — structured error & diagnostic trace",
            "- `artifacts/<model_id>/` — `meta.json`, `model.debim`, `verify_report.json`, `dxf/*.dxf`, `png/*.png`",
            "- `evals/<evaluator_id>/` — `layout_decisions.csv`, `sheet_rubric.csv`, `raw_responses.jsonl`",
            "",
            "## Quick Filter Example (Python / Pandas)",
            "```python",
            "import pandas as pd",
            "models = pd.read_csv('index/models.csv')",
            "sheets = pd.read_csv('index/sheets.csv')",
            "buildings = models[models['complexity_tier'] == 'full_building']",
            "```",
            "",
        ]
    )
    readme.write_text("\n".join(lines), encoding="utf-8")


def _load_existing_ids(models_csv: Path) -> Set[str]:
    if not models_csv.exists():
        return set()
    existing: Set[str] = set()
    try:
        with open(models_csv, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                mid = row.get("model_id", "").strip()
                if mid:
                    existing.add(mid)
    except Exception:
        pass
    return existing


def run_batch(args: argparse.Namespace) -> Dict[str, Any]:
    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    index_dir = output_dir / "index"
    artifacts_dir = output_dir / "artifacts"
    index_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    models_csv = index_dir / "models.csv"
    sheets_csv = index_dir / "sheets.csv"
    errors_jsonl = index_dir / "errors.jsonl"

    style_path = args.style or str(REPO_ROOT / "src" / "debim" / "templates" / "dxf_style_v2.yaml")
    style_cfg = load_dxf_style(style_path)
    if args.overflow:
        style_cfg["overflow"] = args.overflow
    if args.include_custom_elements:
        style_cfg["include_custom_elements"] = True
    paper_cfg = style_cfg.get("paper") or {}
    default_paper = str(paper_cfg.get("size", "A3"))
    default_orient = str(paper_cfg.get("orientation", "landscape"))
    default_scale = str(style_cfg.get("scale", "1:100"))
    default_overflow = str(style_cfg.get("overflow", "warn_clip"))

    matrix = load_sheet_matrix()
    selected_sheets = _select_sheets(matrix, args.sheets, args.disciplines)

    cadcraft_bin = None if args.no_render_png else _resolve_cadcraft_bin(args.cadcraft_bin)
    if not args.no_render_png and not cadcraft_bin:
        logger.warning("cadcraft-cli not found; PNG rendering will be marked 'skipped'.")

    ifc_files = sorted(
        p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".ifc"
    )
    if args.limit > 0:
        ifc_files = ifc_files[: args.limit]

    existing_ids = _load_existing_ids(models_csv) if args.resume else set()
    mode = "a" if (args.resume and models_csv.exists()) else "w"
    write_header = mode == "w"

    tier_counts: Counter[str] = Counter()
    ok_import = 0
    ok_dxf = 0
    ok_png = 0

    with (
        open(models_csv, mode, encoding="utf-8", newline="") as f_models,
        open(sheets_csv, mode, encoding="utf-8", newline="") as f_sheets,
        open(errors_jsonl, mode, encoding="utf-8") as f_errors,
    ):
        models_writer = csv.DictWriter(f_models, fieldnames=MODELS_FIELDNAMES)
        sheets_writer = csv.DictWriter(f_sheets, fieldnames=SHEETS_FIELDNAMES)
        if write_header:
            models_writer.writeheader()
            sheets_writer.writeheader()

        for idx, ifc_path in enumerate(ifc_files, 1):
            rel_path = ifc_path.relative_to(input_dir)
            model_id = _slugify_model_id(rel_path, idx)
            if model_id in existing_ids:
                logger.info("[%d/%d] Skipping existing %s", idx, len(ifc_files), model_id)
                continue

            file_size_kb = round(ifc_path.stat().st_size / 1024.0, 2)
            model_dir = artifacts_dir / model_id
            dxf_dir = model_dir / "dxf"
            png_dir = model_dir / "png"
            debim_path = model_dir / "model.debim"
            verify_report_path = model_dir / "verify_report.json"
            meta_path = model_dir / "meta.json"
            model_dir.mkdir(parents=True, exist_ok=True)

            row: Dict[str, Any] = {
                "model_id": model_id,
                "source_ifc": str(rel_path).replace("\\", "/"),
                "file_size_kb": file_size_kb,
                "ifc_schema": "",
                "complexity_tier": "empty_or_invalid",
                "storey_count": 0,
                "total_elements": 0,
                "class_counts_json": "{}",
                "bbox_w_m": 0.0,
                "bbox_d_m": 0.0,
                "bbox_h_m": 0.0,
                "has_bathroom": False,
                "has_stair": False,
                "has_openings": False,
                "has_mep": False,
                "import_status": "failed",
                "dxf_status": "skipped",
                "png_status": "skipped",
                "elapsed_import_ms": 0.0,
                "elapsed_dxf_ms": 0.0,
                "elapsed_png_ms": 0.0,
                "expected_tags_debim": 0,
                "dxf_union_tags": 0,
                "dxf_missing_tags_count": 0,
                "dxf_extra_tags_count": 0,
                "dxf_tag_parity_pct": 0.0,
                "sheets_generated": 0,
                "sheets_overflow_count": 0,
                "layer_zero_violations": 0,
                "audit_errors": 0,
                "debim_path": "",
                "verify_report_path": "",
            }

            # Stage 1: IFC -> .debim
            t0 = time.perf_counter()
            manifest_data: Optional[Dict[str, Any]] = None
            stats: Dict[str, Any] = {}
            try:
                manifest = import_ifc_to_manifest(str(ifc_path))
                manifest_data = manifest.model_dump(by_alias=True, exclude_none=True)
                manifest_data.setdefault("schema", "IFC4-Minimal")
                debim_path.write_text(
                    yaml.safe_dump(manifest_data, allow_unicode=True, sort_keys=False),
                    encoding="utf-8",
                )
                stats = _collect_manifest_stats(manifest_data)
                w, d, h = _compute_bbox_dims(debim_path)
                row.update(
                    {
                        "ifc_schema": stats["ifc_schema"],
                        "complexity_tier": stats["complexity_tier"],
                        "storey_count": stats["storey_count"],
                        "total_elements": stats["total_elements"],
                        "class_counts_json": json.dumps(stats["class_counts"], ensure_ascii=False),
                        "bbox_w_m": w,
                        "bbox_d_m": d,
                        "bbox_h_m": h,
                        "has_bathroom": stats["has_bathroom"],
                        "has_stair": stats["has_stair"],
                        "has_openings": stats["has_openings"],
                        "has_mep": stats["has_mep"],
                        "import_status": "ok",
                        "expected_tags_debim": len(stats["expected_tags"]),
                        "debim_path": str(debim_path.relative_to(output_dir)).replace("\\", "/"),
                    }
                )
                ok_import += 1
            except Exception as exc:
                f_errors.write(
                    json.dumps(
                        {
                            "model_id": model_id,
                            "stage": "import_ifc",
                            "source_ifc": row["source_ifc"],
                            "error": str(exc)[:1000],
                            "traceback": traceback.format_exc()[-1500:],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            row["elapsed_import_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            tier_counts[row["complexity_tier"]] += 1

            # Stage 2: .debim -> default DXF sheets + union tag parity
            expected_set = set(stats.get("expected_tags", []))
            union_tags: Set[str] = set()
            sheet_reports: List[Dict[str, Any]] = []
            model_diag_codes: Set[str] = set()

            if row["import_status"] == "ok" and stats.get("total_elements", 0) > 0:
                dxf_dir.mkdir(parents=True, exist_ok=True)
                t1 = time.perf_counter()
                dxf_errors = 0
                try:
                    doc = readfile(str(debim_path))
                except Exception as exc:
                    doc = None
                    dxf_errors += 1
                    f_errors.write(
                        json.dumps(
                            {
                                "model_id": model_id,
                                "stage": "read_debim",
                                "error": str(exc)[:1000],
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

                if doc is not None:
                    t_png_total = 0.0
                    png_ok_count = 0
                    png_fail_count = 0
                    root_logger = logging.getLogger("debim")

                    model_sheets = (
                        _auto_select_sheets_for_model(stats, matrix)
                        if args.auto_sheets
                        else selected_sheets
                    )
                    for sid in model_sheets:
                        spec = matrix.get(sid, {})
                        discipline = str(spec.get("discipline", ""))
                        sheet_dxf = dxf_dir / f"{sid}.dxf"
                        sheet_png = png_dir / f"{sid}.png"

                        cap = _LogCaptureHandler()
                        root_logger.addHandler(cap)
                        try:
                            doc.export_dxf(sheet_dxf, style=style_cfg, sheet=sid)
                        except Exception as exc:
                            dxf_errors += 1
                            if dxf_errors <= 3:
                                logger.warning("[%s/%s] export_dxf failed: %s", model_id, sid, exc)
                            f_errors.write(
                                json.dumps(
                                    {
                                        "model_id": model_id,
                                        "sheet_id": sid,
                                        "stage": "export_dxf",
                                        "error": str(exc)[:1000],
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                            continue
                        finally:
                            root_logger.removeHandler(cap)

                        diag_codes = _extract_diag_codes(cap.messages)
                        model_diag_codes.update(diag_codes)
                        has_overflow = "W_SHEET_OVERFLOW" in diag_codes
                        if has_overflow:
                            row["sheets_overflow_count"] += 1

                        # Verify DXF (single sheet) & collect ALL tags for exact union parity
                        vrep = verify_dxf_file(sheet_dxf, strict_layers=True)
                        metrics = vrep.get("metrics") or {}
                        m_tags = metrics.get("entity_tag") or {}
                        m_layer = metrics.get("layer_block") or {}
                        m_sanity = metrics.get("cad_sanity") or {}

                        sheet_tags = _collect_all_dxf_tags(sheet_dxf)
                        union_tags.update(sheet_tags)

                        layer_zero = int(m_layer.get("layer_zero_count", 0) or 0)
                        row["layer_zero_violations"] += layer_zero
                        audit_err = int(m_sanity.get("audit_error_count", 0) or 0)
                        row["audit_errors"] += audit_err

                        entity_count = int(m_tags.get("total_entities", 0) or 0)

                        # Stage 3: Render DXF -> PNG with cadcraft-cli
                        render_status = "skipped"
                        png_w, png_h = 0, 0
                        if cadcraft_bin:
                            tp0 = time.perf_counter()
                            ok_r, err_r = _render_dxf_with_cadcraft(
                                cadcraft_bin,
                                sheet_dxf,
                                sheet_png,
                                args.png_width,
                                args.png_height,
                                timeout_sec=args.render_timeout,
                            )
                            t_png_total += (time.perf_counter() - tp0) * 1000.0
                            if ok_r:
                                render_status = "ok"
                                png_ok_count += 1
                                png_w, png_h = _safe_png_dimensions(sheet_png)
                            else:
                                render_status = "failed"
                                png_fail_count += 1
                                f_errors.write(
                                    json.dumps(
                                        {
                                            "model_id": model_id,
                                            "sheet_id": sid,
                                            "stage": "cadcraft_render",
                                            "error": err_r,
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )

                        sheet_scale = str(
                            ((style_cfg.get("sheets") or {}).get(sid) or {}).get("scale")
                            or spec.get("scale")
                            or default_scale
                        )
                        sheets_writer.writerow(
                            {
                                "model_id": model_id,
                                "sheet_id": sid,
                                "discipline": discipline,
                                "paper_size": default_paper,
                                "orientation": default_orient,
                                "scale": sheet_scale,
                                "overflow_policy": default_overflow,
                                "entity_count": entity_count,
                                "debim_tag_count": len(sheet_tags),
                                "layer_zero_count": layer_zero,
                                "has_overflow_warning": has_overflow,
                                "diagnostics_codes": ";".join(diag_codes),
                                "dxf_path": str(sheet_dxf.relative_to(output_dir)).replace("\\", "/"),
                                "png_path": (
                                    str(sheet_png.relative_to(output_dir)).replace("\\", "/")
                                    if render_status == "ok"
                                    else ""
                                ),
                                "png_width": png_w,
                                "png_height": png_h,
                                "render_status": render_status,
                            }
                        )
                        sheet_reports.append(
                            {
                                "sheet_id": sid,
                                "passed": bool(vrep.get("passed", False)),
                                "diagnostics_codes": diag_codes,
                                "debim_tag_count": len(sheet_tags),
                                "layer_zero_count": layer_zero,
                                "audit_errors": audit_err,
                                "render_status": render_status,
                            }
                        )
                        row["sheets_generated"] += 1

                    row["elapsed_png_ms"] = round(t_png_total, 2)
                    if cadcraft_bin:
                        if png_ok_count > 0 and png_fail_count == 0:
                            row["png_status"] = "ok"
                            ok_png += 1
                        elif png_ok_count > 0:
                            row["png_status"] = "partial"
                        elif row["sheets_generated"] > 0:
                            row["png_status"] = "failed"

                row["elapsed_dxf_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)
                if row["sheets_generated"] > 0 and dxf_errors == 0:
                    row["dxf_status"] = "ok"
                    ok_dxf += 1
                elif row["sheets_generated"] > 0:
                    row["dxf_status"] = "partial"
                else:
                    row["dxf_status"] = "failed"

                missing_tags = sorted(expected_set - union_tags)
                extra_tags = sorted(union_tags - expected_set)
                parity_pct = (
                    round((len(expected_set & union_tags) / len(expected_set)) * 100.0, 2)
                    if expected_set
                    else 0.0
                )
                row["dxf_union_tags"] = len(union_tags)
                row["dxf_missing_tags_count"] = len(missing_tags)
                row["dxf_extra_tags_count"] = len(extra_tags)
                row["dxf_tag_parity_pct"] = parity_pct

                verify_payload = {
                    "model_id": model_id,
                    "expected_tags_count": len(expected_set),
                    "dxf_union_tags_count": len(union_tags),
                    "parity_pct": parity_pct,
                    "missing_tags": missing_tags[:500],
                    "extra_tags": extra_tags[:500],
                    "missing_tags_truncated": len(missing_tags) > 500,
                    "extra_tags_truncated": len(extra_tags) > 500,
                    "model_diagnostics": sorted(model_diag_codes),
                    "sheets": sheet_reports,
                }
                verify_report_path.write_text(
                    json.dumps(verify_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                row["verify_report_path"] = str(verify_report_path.relative_to(output_dir)).replace(
                    "\\", "/"
                )

            meta_payload = dict(row)
            meta_payload["class_counts"] = stats.get("class_counts", {})
            meta_payload["model_diagnostics"] = sorted(model_diag_codes)
            meta_path.write_text(
                json.dumps(meta_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            models_writer.writerow(row)
            f_models.flush()
            f_sheets.flush()

            logger.info(
                "[%d/%d] %s | tier=%s | import=%s dxf=%s png=%s | parity=%.1f%% (%d/%d) | sheets=%d",
                idx,
                len(ifc_files),
                model_id,
                row["complexity_tier"],
                row["import_status"],
                row["dxf_status"],
                row["png_status"],
                row["dxf_tag_parity_pct"],
                row["dxf_union_tags"],
                row["expected_tags_debim"],
                row["sheets_generated"],
            )

    dataset_meta = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "total_ifc_files": len(ifc_files),
        "sheets_requested": selected_sheets,
        "style_path": str(style_path),
        "cadcraft_bin": cadcraft_bin,
        "png_width": args.png_width,
        "png_height": args.png_height,
        "tier_counts": dict(tier_counts),
        "import_ok": ok_import,
        "dxf_ok": ok_dxf,
        "png_ok": ok_png,
    }
    (output_dir / "dataset_meta.json").write_text(
        json.dumps(dataset_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    _write_dataset_card(output_dir, dataset_meta, tier_counts)
    return dataset_meta


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Batch convert IFC files -> .debim -> default 2D DXF -> union tag parity -> cadcraft-cli PNG."
    )
    p.add_argument(
        "--input-dir",
        required=True,
        help="Directory containing .ifc files (scanned recursively).",
    )
    p.add_argument(
        "--output-dir",
        required=True,
        help="Destination directory for the structured dataset.",
    )
    p.add_argument(
        "--style",
        default=None,
        help="Path to dxf_style_v2.yaml (defaults to built-in template).",
    )
    p.add_argument(
        "--sheets",
        default="A-001,A-101,A-102,A-201,A-301,S-101,S-102",
        help="Comma-separated sheet IDs to export (default: core A/S sheets).",
    )
    p.add_argument(
        "--disciplines",
        default=None,
        help="Optional comma-separated disciplines (A,S,E,SN,AC); overrides --sheets if --sheets is empty.",
    )
    p.add_argument(
        "--auto-sheets",
        action="store_true",
        help="Select only sheets relevant to elements present in each model (skips blank S-101/S-102/A-102 sheets).",
    )
    p.add_argument(
        "--overflow",
        default=None,
        choices=["warn_clip", "auto_fit", "error"],
        help="Override overflow policy in dxf_style_v2.yaml (e.g. auto_fit to eliminate W_SHEET_OVERFLOW).",
    )
    p.add_argument(
        "--include-custom-elements",
        action="store_true",
        help="Project IfcCustomElement / IfcFurnishingElement footprints with XDATA tags on floor plans for higher parity.",
    )
    p.add_argument(
        "--cadcraft-bin",
        default=None,
        help="Path to Linux/Windows cadcraft-cli binary (defaults to searching PATH).",
    )
    p.add_argument("--png-width", type=int, default=2000, help="Rendered PNG width in pixels.")
    p.add_argument("--png-height", type=int, default=1414, help="Rendered PNG height in pixels.")
    p.add_argument("--render-timeout", type=int, default=120, help="Timeout per PNG render (sec).")
    p.add_argument("--no-render-png", action="store_true", help="Skip cadcraft-cli PNG rendering.")
    p.add_argument("--limit", type=int, default=0, help="Process at most N IFC files (0 = all).")
    p.add_argument("--resume", action="store_true", help="Skip model_ids already in index/models.csv.")
    p.add_argument("--verbose", action="store_true", help="Enable verbose logging.")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    # Silence noisy ezdxf dictionary creation INFO logs in bulk runs.
    if not args.verbose:
        logging.getLogger("ezdxf").setLevel(logging.WARNING)
    # If user explicitly passed --disciplines without overriding --sheets, prioritize disciplines.
    if args.disciplines and "--sheets" not in (argv or sys.argv[1:]):
        args.sheets = None

    summary = run_batch(args)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
