#!/usr/bin/env python3
"""
Evaluate the debim 2D DXF 371-IFC Dataset using Google's Decisions API (gemini-decision-2).

Zero output tokens, single forward pass, calibrated probabilities & confidence scores:
  - Part A (Layout Decisions): given building metadata JSON, choose paper_size, orientation,
    plan_scale, overflow_policy (`choice`), and per-sheet inclusion (`noul`).
  - Part B (Visual QA Rubric): given rendered PNG from cadcraft-cli + sheet metadata,
    score 4 ordered criteria (`score`, levels=5), pick overall_verdict (`choice`),
    and evaluate 7 defect checklist flags (`noul`).

Outputs (isolated per evaluator model):
  <dataset_dir>/evals/<evaluator_id>/
    layout_decisions.csv
    sheet_rubric.csv
    raw_responses.jsonl

Requirements:
  pip install --upgrade "google-genai>=3.2.0"
  export GEMINI_API_KEY=...
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import logging
import mimetypes
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger("kaggle_dxf_eval_decisions")

PAPER_OPTIONS = ["A4", "A3", "A2", "A1", "A0"]
ORIENTATION_OPTIONS = ["landscape", "portrait"]
SCALE_OPTIONS = ["1:50", "1:75", "1:100", "1:150", "1:200"]
OVERFLOW_OPTIONS = ["warn_clip", "auto_fit", "error"]
VERDICT_OPTIONS = ["PASS", "MINOR_FIX", "MAJOR_FIX", "FAIL"]

CANDIDATE_SHEETS = [
    "A-001",
    "A-101",
    "A-102",
    "A-110",
    "A-201",
    "A-301",
    "A-401",
    "A-402",
    "A-601",
    "S-101",
    "S-102",
    "S-103",
    "S-505",
]

LAYOUT_FIELDNAMES = [
    "model_id",
    "evaluator_id",
    "complexity_tier",
    "latency_ms",
    "input_tokens",
    "paper_size",
    "paper_size_conf",
    "orientation",
    "orientation_conf",
    "plan_scale",
    "plan_scale_conf",
    "overflow_policy",
    "overflow_policy_conf",
    "include_sheet_probs_json",
]

RUBRIC_FIELDNAMES = [
    "model_id",
    "sheet_id",
    "evaluator_id",
    "complexity_tier",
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
    "overall_probs_json",
    "p_overflow",
    "p_text_overlap",
    "p_title_block_clash",
    "p_missing_symbol",
    "p_broken_font",
    "p_empty_sheet",
    "p_too_small",
]


def _build_layout_questions(sheet_ids: Sequence[str]) -> Dict[str, Any]:
    questions: Dict[str, Any] = {
        "paper_size": {
            "type": "choice",
            "instructions": (
                "Select the best ISO paper size for printing the main architectural floor plans "
                "of this building clearly without crowding or excessive empty space."
            ),
            "criteria": {
                "A4": "210x297 mm — tiny component details or small sheds (<6 m).",
                "A3": "297x420 mm — standard houses and small/medium buildings (6–25 m).",
                "A2": "420x594 mm — larger residences or multi-unit buildings (25–40 m).",
                "A1": "594x841 mm — commercial, institutional, or wide buildings (40–70 m).",
                "A0": "841x1189 mm — large campuses, complexes, or long infrastructure (>70 m).",
            },
        },
        "orientation": {
            "type": "choice",
            "instructions": (
                "Based on the building footprint width (bbox_w_m) vs depth (bbox_d_m), "
                "select the best page orientation."
            ),
            "criteria": {
                "landscape": "Wider than deep (bbox_w_m >= bbox_d_m) or standard horizontal sheets.",
                "portrait": "Significantly deeper/taller than wide (bbox_d_m > bbox_w_m).",
            },
        },
        "plan_scale": {
            "type": "choice",
            "instructions": (
                "Select the most appropriate architectural floor plan scale for this building "
                "footprint so that walls, dimensions, and labels remain readable on the chosen sheet."
            ),
            "criteria": {
                "1:50": "Detailed small plans or single-room/component drawings.",
                "1:75": "Compact residential plans needing extra label clarity.",
                "1:100": "Standard architectural floor plan scale for houses/medium buildings.",
                "1:150": "Medium-large buildings that slightly overflow 1:100.",
                "1:200": "Large buildings, wide footprints, or site/overall key plans.",
            },
        },
        "overflow_policy": {
            "type": "choice",
            "instructions": (
                "Select the safest DXF overflow policy for automated batch generation."
            ),
            "criteria": {
                "warn_clip": "Preserve exact architectural scale and emit a warning when content overflows.",
                "auto_fit": "Automatically adjust scale so all content fits inside printable borders.",
                "error": "Abort export immediately when any element overflows the sheet border.",
            },
        },
    }
    for sid in sheet_ids:
        key = f"include_{sid.replace('-', '_')}"
        questions[key] = {
            "type": "noul",
            "instructions": (
                f"Should standard construction drawing sheet '{sid}' be included in the drawing set "
                f"for this model? Answer yes only if the model contains relevant elements "
                f"(e.g., A-401 needs bathroom, A-402/S-505 need stair, A-601 needs doors/windows, "
                f"A-102 needs >=2 storeys)."
            ),
        }
    return questions


def _build_rubric_questions() -> Dict[str, Any]:
    return {
        "fit_framing": {
            "type": "score",
            "instructions": "Rate how well the drawing fits inside the sheet border and title block frame.",
            "criteria": [
                "Severely clipped or overflowing outside the sheet border.",
                "Touches the border or collides with the title block area.",
                "Fits inside the sheet but is too small or unbalanced.",
                "Well framed with comfortable, balanced margins.",
                "Permit-ready, crisp, perfectly balanced framing.",
            ],
        },
        "legibility": {
            "type": "score",
            "instructions": "Rate the readability of text labels, dimensions, and annotations.",
            "criteria": [
                "Unreadable or heavily overlapping text/dimensions.",
                "Multiple overlapping labels or obscured dimensions.",
                "Mostly readable with minor overlaps in tight spots.",
                "Clear and readable with almost no overlap.",
                "Crisp, clean, and effortless to read everywhere.",
            ],
        },
        "lineweight_symbols": {
            "type": "score",
            "instructions": "Rate line quality, visual hierarchy, hatches, and CAD symbols.",
            "criteria": [
                "Broken, corrupted, or missing primary geometry.",
                "Missing major expected symbols (doors, windows, grids).",
                "Basic geometry present but flat, sparse, or cluttered lines.",
                "Clean drafting with clear layer color/line separation.",
                "Crisp professional drafting quality matching CAD standards.",
            ],
        },
        "completeness": {
            "type": "score",
            "instructions": "Rate sheet completeness as a construction drawing.",
            "criteria": [
                "Blank or effectively empty drawing area.",
                "Missing most primary architectural/structural elements.",
                "Main geometry present but sparse details, legend, or title block.",
                "Nearly complete construction drawing sheet.",
                "Complete and ready for use.",
            ],
        },
        "overall_verdict": {
            "type": "choice",
            "instructions": "Assign the overall QA verdict for this rendered 2D CAD sheet.",
            "criteria": {
                "PASS": "Ready to use as-is with no significant issues.",
                "MINOR_FIX": "Minor tweaks needed (small text overlap or scale adjustment).",
                "MAJOR_FIX": "Needs re-layout, different scale, or larger paper size.",
                "FAIL": "Unusable, blank, severely clipped, or broken drawing.",
            },
        },
        "p_overflow": {
            "type": "noul",
            "instructions": "Does the drawing overflow or get clipped by the sheet border?",
        },
        "p_text_overlap": {
            "type": "noul",
            "instructions": "Do text labels, dimensions, or grid bubbles noticeably overlap each other?",
        },
        "p_title_block_clash": {
            "type": "noul",
            "instructions": "Does drawing geometry or text collide with the title block area?",
        },
        "p_missing_symbol": {
            "type": "noul",
            "instructions": "Are expected architectural/structural symbols (grids, door swings, tags) missing?",
        },
        "p_broken_font": {
            "type": "noul",
            "instructions": "Are there garbled characters, tofu boxes, or broken Thai/Latin font glyphs?",
        },
        "p_empty_sheet": {
            "type": "noul",
            "instructions": "Is the drawing area effectively empty or missing the building geometry?",
        },
        "p_too_small": {
            "type": "noul",
            "instructions": "Is the drawing scaled too small inside the sheet to read details comfortably?",
        },
    }


def _to_plain_dict(obj: Any) -> Any:
    """Convert SDK Pydantic / dataclass response objects into plain JSON-serializable structures."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _to_plain_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain_dict(v) for v in obj]
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump()
        except Exception:
            pass
    if hasattr(obj, "__dict__"):
        return {k: _to_plain_dict(v) for k, v in obj.__dict__.items() if not k.startswith("_")}
    return str(obj)


def _extract_choice(ans: Any) -> Tuple[str, float, Dict[str, float]]:
    d = _to_plain_dict(ans)
    if not isinstance(d, dict):
        return str(d), 0.0, {}
    probs = d.get("probabilities") or d.get("probs") or {}
    if not isinstance(probs, dict):
        probs = {}
    value = str(d.get("choice") or d.get("value") or d.get("answer") or d.get("selected") or "")
    if not value and probs:
        value = max(probs.items(), key=lambda kv: float(kv[1]))[0]
    conf = d.get("confidence")
    if conf is None and value in probs:
        conf = probs[value]
    return value, round(float(conf or 0.0), 4), {str(k): round(float(v), 4) for k, v in probs.items()}


def _extract_score(ans: Any) -> Tuple[float, float]:
    d = _to_plain_dict(ans)
    if not isinstance(d, dict):
        try:
            return float(d), 0.0
        except Exception:
            return 0.0, 0.0
    score = d.get("score")
    if score is None:
        score = d.get("expected_score")
    if score is None:
        score = d.get("value")
    if score is None:
        probs = d.get("probabilities") or d.get("probs")
        if isinstance(probs, dict) and probs:
            total = 0.0
            for k, v in probs.items():
                try:
                    total += float(k) * float(v)
                except Exception:
                    pass
            score = total
    conf = d.get("confidence", 0.0)
    return round(float(score or 0.0), 4), round(float(conf or 0.0), 4)


def _extract_noul(ans: Any) -> float:
    d = _to_plain_dict(ans)
    if isinstance(d, (int, float)):
        return round(float(d), 4)
    if isinstance(d, bool):
        return 1.0 if d else 0.0
    if not isinstance(d, dict):
        return 0.0
    for key in ("noul", "probability", "prob_yes", "yes_probability", "value", "score", "p"):
        if key in d and d[key] is not None:
            val = d[key]
            if isinstance(val, bool):
                return 1.0 if val else 0.0
            try:
                return round(float(val), 4)
            except Exception:
                pass
    probs = d.get("probabilities") or d.get("probs") or {}
    if isinstance(probs, dict):
        for yes_key in ("yes", "true", "True", "1"):
            if yes_key in probs:
                return round(float(probs[yes_key]), 4)
    return 0.0


def _extract_input_tokens(response: Any) -> int:
    usage = getattr(response, "usage_metadata", None) or getattr(response, "usage", None)
    if usage is None:
        return 0
    for attr in ("prompt_token_count", "input_tokens", "total_token_count"):
        val = getattr(usage, attr, None)
        if val is not None:
            return int(val)
    d = _to_plain_dict(usage)
    if isinstance(d, dict):
        for k in ("prompt_token_count", "input_tokens", "total_token_count"):
            if d.get(k) is not None:
                return int(d[k])
    return 0


def _load_done_keys(csv_path: Path, key_cols: Sequence[str]) -> Set[Tuple[str, ...]]:
    if not csv_path.exists():
        return set()
    done: Set[Tuple[str, ...]] = set()
    try:
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = tuple(str(row.get(c, "")) for c in key_cols)
                if any(key):
                    done.add(key)
    except Exception:
        pass
    return done


def _make_image_part(png_path: Path, resolution: str = "medium") -> Dict[str, Any]:
    mime_type = mimetypes.guess_type(str(png_path))[0] or "image/png"
    image_b64 = base64.b64encode(png_path.read_bytes()).decode("utf-8")
    return {
        "type": "image",
        "data": image_b64,
        "mime_type": mime_type,
        "resolution": resolution,
    }


def _call_decisions_with_retry(
    client: Any,
    model: str,
    inp: Any,
    questions: Dict[str, Any],
    max_retries: int = 4,
) -> Any:
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            return client.decisions.create(model=model, input=inp, questions=questions)
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            is_retryable = any(code in msg for code in ("429", "RESOURCE_EXHAUSTED", "503", "500", "timed out"))
            if not is_retryable or attempt >= max_retries:
                raise
            sleep_sec = min(30.0, 2.0 ** (attempt + 1))
            logger.warning("Retryable API error (attempt %d/%d), sleeping %.1fs: %s", attempt + 1, max_retries, sleep_sec, msg[:160])
            time.sleep(sleep_sec)
    assert last_exc is not None
    raise last_exc


def run_eval(args: argparse.Namespace) -> Dict[str, Any]:
    dataset_dir = Path(args.dataset_dir).resolve()
    models_csv = dataset_dir / "index" / "models.csv"
    sheets_csv = dataset_dir / "index" / "sheets.csv"
    if not models_csv.exists():
        raise FileNotFoundError(f"Missing {models_csv}")

    evaluator_id = args.evaluator_id or args.model
    eval_dir = dataset_dir / "evals" / evaluator_id
    eval_dir.mkdir(parents=True, exist_ok=True)
    layout_csv = eval_dir / "layout_decisions.csv"
    rubric_csv = eval_dir / "sheet_rubric.csv"
    raw_jsonl = eval_dir / "raw_responses.jsonl"

    allowed_tiers: Optional[Set[str]] = None
    if args.tiers and args.tiers.lower() != "all":
        allowed_tiers = {t.strip() for t in args.tiers.split(",") if t.strip()}

    with open(models_csv, "r", encoding="utf-8", newline="") as f:
        models_rows = list(csv.DictReader(f))

    if allowed_tiers is not None:
        models_rows = [r for r in models_rows if r.get("complexity_tier") in allowed_tiers]
    if args.limit > 0:
        models_rows = models_rows[: args.limit]
    allowed_model_ids = {r["model_id"] for r in models_rows}
    model_tier_map = {r["model_id"]: r.get("complexity_tier", "") for r in models_rows}

    sheets_rows: List[Dict[str, str]] = []
    if sheets_csv.exists():
        with open(sheets_csv, "r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("model_id") in allowed_model_ids and r.get("render_status") == "ok" and r.get("png_path"):
                    sheets_rows.append(r)

    layout_questions = _build_layout_questions(CANDIDATE_SHEETS)
    rubric_questions = _build_rubric_questions()

    if args.dry_run:
        summary = {
            "dry_run": True,
            "evaluator_id": evaluator_id,
            "model": args.model,
            "models_selected": len(models_rows),
            "sheets_selected": len(sheets_rows),
            "layout_questions_count": len(layout_questions),
            "rubric_questions_count": len(rubric_questions),
            "output_dir": str(eval_dir),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return summary

    # Import google-genai lazily so --dry-run and syntax checks work without the package installed.
    from google import genai

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client_kwargs: Dict[str, Any] = {"http_options": {"api_version": "v1beta"}}
    if api_key:
        client_kwargs["api_key"] = api_key
    client = genai.Client(**client_kwargs)

    done_layout = _load_done_keys(layout_csv, ("model_id",)) if args.resume else set()
    done_rubric = _load_done_keys(rubric_csv, ("model_id", "sheet_id")) if args.resume else set()
    mode = "a" if args.resume else "w"
    write_layout_header = (mode == "w") or (not layout_csv.exists())
    write_rubric_header = (mode == "w") or (not rubric_csv.exists())

    layout_ok = 0
    rubric_ok = 0
    errors = 0
    consecutive_errors = 0
    max_consec = max(1, int(args.max_consecutive_errors))

    with (
        open(layout_csv, mode, encoding="utf-8", newline="") as f_layout,
        open(rubric_csv, mode, encoding="utf-8", newline="") as f_rubric,
        open(raw_jsonl, mode, encoding="utf-8") as f_raw,
    ):
        layout_writer = csv.DictWriter(f_layout, fieldnames=LAYOUT_FIELDNAMES)
        rubric_writer = csv.DictWriter(f_rubric, fieldnames=RUBRIC_FIELDNAMES)
        if write_layout_header:
            layout_writer.writeheader()
        if write_rubric_header:
            rubric_writer.writeheader()

        # Part A: Layout decisions
        if not args.skip_layout:
            for idx, mrow in enumerate(models_rows, 1):
                mid = mrow["model_id"]
                if (mid,) in done_layout:
                    continue
                context = {
                    "model_id": mid,
                    "complexity_tier": mrow.get("complexity_tier"),
                    "storey_count": int(mrow.get("storey_count") or 0),
                    "total_elements": int(mrow.get("total_elements") or 0),
                    "bbox_w_m": float(mrow.get("bbox_w_m") or 0.0),
                    "bbox_d_m": float(mrow.get("bbox_d_m") or 0.0),
                    "bbox_h_m": float(mrow.get("bbox_h_m") or 0.0),
                    "has_bathroom": str(mrow.get("has_bathroom")).lower() == "true",
                    "has_stair": str(mrow.get("has_stair")).lower() == "true",
                    "has_openings": str(mrow.get("has_openings")).lower() == "true",
                    "has_mep": str(mrow.get("has_mep")).lower() == "true",
                    "class_counts": json.loads(mrow.get("class_counts_json") or "{}"),
                }
                prompt_text = (
                    "Evaluate the optimal 2D construction drawing sheet configuration for this BIM model:\n"
                    + json.dumps(context, ensure_ascii=False, indent=2)
                )
                t0 = time.perf_counter()
                try:
                    resp = _call_decisions_with_retry(
                        client,
                        args.model,
                        prompt_text,
                        layout_questions,
                    )
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    in_tokens = _extract_input_tokens(resp)
                    answers = getattr(resp, "answers", None) or {}
                    paper, paper_c, _ = _extract_choice(answers.get("paper_size"))
                    orient, orient_c, _ = _extract_choice(answers.get("orientation"))
                    scale, scale_c, _ = _extract_choice(answers.get("plan_scale"))
                    overflow, overflow_c, _ = _extract_choice(answers.get("overflow_policy"))
                    sheet_probs = {
                        sid: _extract_noul(answers.get(f"include_{sid.replace('-', '_')}"))
                        for sid in CANDIDATE_SHEETS
                    }

                    layout_writer.writerow(
                        {
                            "model_id": mid,
                            "evaluator_id": evaluator_id,
                            "complexity_tier": context["complexity_tier"],
                            "latency_ms": latency_ms,
                            "input_tokens": in_tokens,
                            "paper_size": paper,
                            "paper_size_conf": paper_c,
                            "orientation": orient,
                            "orientation_conf": orient_c,
                            "plan_scale": scale,
                            "plan_scale_conf": scale_c,
                            "overflow_policy": overflow,
                            "overflow_policy_conf": overflow_c,
                            "include_sheet_probs_json": json.dumps(sheet_probs, ensure_ascii=False),
                        }
                    )
                    f_raw.write(
                        json.dumps(
                            {
                                "phase": "layout",
                                "evaluator_id": evaluator_id,
                                "model_id": mid,
                                "latency_ms": latency_ms,
                                "input_tokens": in_tokens,
                                "answers": _to_plain_dict(answers),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    layout_ok += 1
                    consecutive_errors = 0
                    logger.info("[Layout %d/%d] %s -> %s %s %s", idx, len(models_rows), mid, paper, orient, scale)
                except Exception as exc:
                    errors += 1
                    consecutive_errors += 1
                    logger.warning("[Layout %d/%d] %s failed: %s", idx, len(models_rows), mid, exc)
                    f_raw.write(
                        json.dumps(
                            {
                                "phase": "layout",
                                "evaluator_id": evaluator_id,
                                "model_id": mid,
                                "error": str(exc)[:1000],
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    if consecutive_errors >= max_consec:
                        raise RuntimeError(
                            f"Aborting after {consecutive_errors} consecutive errors. Last error: {exc}"
                        ) from exc
                f_layout.flush()

        # Part B: Visual QA rubric on rendered PNGs
        if not args.skip_rubric:
            for idx, srow in enumerate(sheets_rows, 1):
                mid = srow["model_id"]
                sid = srow["sheet_id"]
                if (mid, sid) in done_rubric:
                    continue
                png_path = dataset_dir / srow["png_path"]
                if not png_path.exists():
                    continue
                meta_text = (
                    f"Inspect this rendered 2D CAD construction drawing sheet.\n"
                    f"model_id={mid}, sheet_id={sid}, discipline={srow.get('discipline')}, "
                    f"paper={srow.get('paper_size')} {srow.get('orientation')}, "
                    f"scale={srow.get('scale')}, complexity_tier={model_tier_map.get(mid, '')}."
                )
                t0 = time.perf_counter()
                try:
                    img_part = _make_image_part(png_path, resolution=args.resolution)
                    resp = _call_decisions_with_retry(
                        client,
                        args.model,
                        [{"type": "text", "text": meta_text}, img_part],
                        rubric_questions,
                    )
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    in_tokens = _extract_input_tokens(resp)
                    answers = getattr(resp, "answers", None) or {}

                    fit, fit_c = _extract_score(answers.get("fit_framing"))
                    leg, leg_c = _extract_score(answers.get("legibility"))
                    linew, linew_c = _extract_score(answers.get("lineweight_symbols"))
                    comp, comp_c = _extract_score(answers.get("completeness"))
                    verdict, verdict_c, verdict_probs = _extract_choice(answers.get("overall_verdict"))

                    rubric_writer.writerow(
                        {
                            "model_id": mid,
                            "sheet_id": sid,
                            "evaluator_id": evaluator_id,
                            "complexity_tier": model_tier_map.get(mid, ""),
                            "latency_ms": latency_ms,
                            "input_tokens": in_tokens,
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
                            "overall_probs_json": json.dumps(verdict_probs, ensure_ascii=False),
                            "p_overflow": _extract_noul(answers.get("p_overflow")),
                            "p_text_overlap": _extract_noul(answers.get("p_text_overlap")),
                            "p_title_block_clash": _extract_noul(answers.get("p_title_block_clash")),
                            "p_missing_symbol": _extract_noul(answers.get("p_missing_symbol")),
                            "p_broken_font": _extract_noul(answers.get("p_broken_font")),
                            "p_empty_sheet": _extract_noul(answers.get("p_empty_sheet")),
                            "p_too_small": _extract_noul(answers.get("p_too_small")),
                        }
                    )
                    f_raw.write(
                        json.dumps(
                            {
                                "phase": "rubric",
                                "evaluator_id": evaluator_id,
                                "model_id": mid,
                                "sheet_id": sid,
                                "latency_ms": latency_ms,
                                "input_tokens": in_tokens,
                                "answers": _to_plain_dict(answers),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    rubric_ok += 1
                    consecutive_errors = 0
                    logger.info(
                        "[Rubric %d/%d] %s/%s -> %s (conf=%.2f, fit=%.2f, leg=%.2f)",
                        idx,
                        len(sheets_rows),
                        mid,
                        sid,
                        verdict,
                        verdict_c,
                        fit,
                        leg,
                    )
                except Exception as exc:
                    errors += 1
                    consecutive_errors += 1
                    logger.warning("[Rubric %d/%d] %s/%s failed: %s", idx, len(sheets_rows), mid, sid, exc)
                    f_raw.write(
                        json.dumps(
                            {
                                "phase": "rubric",
                                "evaluator_id": evaluator_id,
                                "model_id": mid,
                                "sheet_id": sid,
                                "error": str(exc)[:1000],
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    if consecutive_errors >= max_consec:
                        raise RuntimeError(
                            f"Aborting after {consecutive_errors} consecutive errors. Last error: {exc}"
                        ) from exc
                f_rubric.flush()

    summary = {
        "evaluator_id": evaluator_id,
        "model": args.model,
        "layout_ok": layout_ok,
        "rubric_ok": rubric_ok,
        "errors": errors,
        "output_dir": str(eval_dir),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Evaluate debim 2D DXF dataset using Google Decisions API (gemini-decision-2)."
    )
    p.add_argument("--dataset-dir", required=True, help="Output directory produced by kaggle_dxf_batch.py.")
    p.add_argument("--model", default="gemini-decision-2", help="Decision model ID.")
    p.add_argument("--evaluator-id", default=None, help="Subdirectory name under evals/ (defaults to --model).")
    p.add_argument(
        "--tiers",
        default="all",
        help="Comma-separated complexity tiers to evaluate (e.g. full_building,partial_building or all).",
    )
    p.add_argument("--limit", type=int, default=0, help="Evaluate at most N models (0 = all).")
    p.add_argument("--skip-layout", action="store_true", help="Skip Part A layout decisions.")
    p.add_argument("--skip-rubric", action="store_true", help="Skip Part B visual PNG rubric.")
    p.add_argument("--resume", action="store_true", help="Skip rows already written to output CSVs.")
    p.add_argument(
        "--resolution",
        default="medium",
        choices=["low", "medium", "high", "ultra_high"],
        help="Image resolution sent to Decisions API (default: medium).",
    )
    p.add_argument("--max-consecutive-errors", type=int, default=5, help="Fail fast after N consecutive API errors.")
    p.add_argument("--dry-run", action="store_true", help="Show selected counts without calling the API.")
    p.add_argument("--verbose", action="store_true", help="Enable verbose logging.")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    run_eval(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
