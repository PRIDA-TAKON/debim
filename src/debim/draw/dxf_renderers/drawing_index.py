"""Cover & Drawing Index sheet renderer (A-001 / S-001 / E-001 / SN-001 / AC-001).

Automatically builds a clean Thai/English Drawing Index table from `sheet_matrix.yaml`
grouped by discipline (A, S, E, SN, AC) and clearly marks which sheets are natively
compiled by the debim v2.3.0 DXF renderer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Tuple

import yaml
from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.annotative import AnnotativeScaleSpec
from debim.draw.dxf_renderers.helpers import DxfRenderContext

DISCIPLINE_ORDER: Tuple[str, ...] = ("A", "S", "E", "SN", "AC")

DISCIPLINE_LABELS: Dict[str, Tuple[str, str]] = {
    "A": ("งานสถาปัตยกรรม", "ARCHITECTURAL"),
    "S": ("งานโครงสร้าง", "STRUCTURAL"),
    "E": ("งานไฟฟ้าและสื่อสาร", "ELECTRICAL"),
    "SN": ("งานสุขาภิบาล", "SANITARY"),
    "AC": ("งานปรับอากาศและระบายอากาศ", "HVAC / MECHANICAL"),
}

# Sheets natively supported by debim v2.3.0 Production DXF Compiler
SUPPORTED_SHEETS: Set[str] = {
    "A-001", "A-101", "A-102", "A-110", "A-121", "A-122",
    "A-201", "A-202", "A-203", "A-204",
    "A-301", "A-302",
    "A-401", "A-402", "A-601",
    "S-001", "S-101", "S-102", "S-103", "S-110",
    "S-501", "S-502", "S-503", "S-505",
    "E-001", "E-101", "E-102", "E-111", "E-112", "E-601", "E-602",
    "SN-001", "SN-111", "SN-112", "SN-121", "SN-122", "SN-601",
    "AC-001", "AC-101", "AC-102", "AC-601", "AC-602",
}


def _sheet_matrix_path() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "templates" / "sheet_matrix.yaml"


def load_index_entries(
    discipline_filter: Sequence[str] | None = None,
    supported_only: bool = True,
) -> Dict[str, List[Dict[str, str]]]:
    """Load drawing index entries grouped by discipline from `sheet_matrix.yaml`."""
    p = _sheet_matrix_path()
    matrix: Dict[str, Dict[str, Any]] = {}
    if p.is_file():
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            sheets = raw.get("sheets")
            matrix = sheets if isinstance(sheets, dict) else raw

    allowed = {d.upper() for d in discipline_filter} if discipline_filter else set(DISCIPLINE_ORDER)
    grouped: Dict[str, List[Dict[str, str]]] = {d: [] for d in DISCIPLINE_ORDER if d in allowed}

    def _sheet_sort_key(sid: str) -> Tuple[int, str]:
        parts = sid.split("-", 1)
        num = 999
        if len(parts) == 2:
            try:
                num = int(parts[1])
            except ValueError:
                num = 999
        return (num, sid)

    # First collect canonical rows from sheet_matrix.yaml
    seen: Set[str] = set()
    for sid, spec in matrix.items():
        if not isinstance(spec, dict):
            continue
        disc = str(spec.get("discipline", "")).upper()
        if disc not in grouped:
            continue
        is_sup = sid.upper() in SUPPORTED_SHEETS
        if supported_only and not is_sup:
            continue
        seen.add(sid.upper())
        grouped[disc].append({
            "sheet_no": sid.upper(),
            "title_th": str(spec.get("title_th", "")),
            "title_en": str(spec.get("title_en", "")),
            "scale": str(spec.get("default_scale", "NTS")),
            "status": "READY" if is_sup else "PLANNED",
        })

    # Include multi-storey sibling sheets present in SUPPORTED_SHEETS (e.g. A-202..204, A-302, E-102...)
    for sid in sorted(SUPPORTED_SHEETS):
        if sid in seen:
            continue
        disc = sid.split("-", 1)[0].upper()
        if disc not in grouped:
            continue
        base_prefix = sid[:-1] + "1"
        base_spec = matrix.get(base_prefix, {}) if isinstance(matrix.get(base_prefix), dict) else {}
        if not base_spec and sid.startswith("A-20"):
            base_spec = matrix.get("A-201", {})
        elif not base_spec and sid.startswith("A-30"):
            base_spec = matrix.get("A-301", {})
        title_th = str(base_spec.get("title_th", sid))
        title_en = str(base_spec.get("title_en", sid))
        if sid.startswith("A-20"):
            elev_names = {
                "A-202": ("รูปด้านอาคาร ด้านหลัง (Rear / North)", "Rear Elevation"),
                "A-203": ("รูปด้านอาคาร ด้านซ้าย (Left / West)", "Left Elevation"),
                "A-204": ("รูปด้านอาคาร ด้านขวา (Right / East)", "Right Elevation"),
            }
            if sid in elev_names:
                title_th, title_en = elev_names[sid]
        elif sid == "A-302":
            title_th, title_en = "รูปตัดอาคาร B-B", "Building Section B-B"
        elif sid.endswith("2") and sid[:2] in ("E-", "SN", "AC"):
            title_th = f"{title_th} (ชั้น 2)"
            title_en = f"{title_en} (Floor 2)"
        elif sid == "A-102":
            title_th = "แปลนพื้นสถาปัตยกรรม ชั้น 2"
            title_en = "Architectural Floor Plan - Level 2"

        grouped[disc].append({
            "sheet_no": sid,
            "title_th": title_th,
            "title_en": title_en,
            "scale": str(base_spec.get("default_scale", "1:100")),
            "status": "READY",
        })

    for disc in grouped:
        grouped[disc].sort(key=lambda r: _sheet_sort_key(r["sheet_no"]))
    return grouped


def draw_drawing_index(ctx: DxfRenderContext) -> None:
    """Render Cover & Drawing Index sheet (A-001 / S-001 / E-001 / SN-001 / AC-001)."""
    sheet_u = str(ctx.sheet or "A-001").upper()
    disc = sheet_u.split("-", 1)[0] if "-" in sheet_u else "A"
    disc_th, disc_en = DISCIPLINE_LABELS.get(disc, ("งานออกแบบ", "DESIGN"))

    # Use clean 1:100 equivalent annotative sizing in model units (NTS sheet)
    spec = AnnotativeScaleSpec.from_scale(ctx.effective_scale_den or 100.0, unit_scale=ctx.unit_scale, default_den=100.0)
    u = ctx.unit_scale
    msp = ctx.msp

    layer_role = {
        "A": "room_label",
        "S": "struct_text",
        "E": "e_text",
        "SN": "sn_text",
        "AC": "ac_text",
    }.get(disc, "room_label")
    txt_layer = ctx.layer_map.get(layer_role, "A-ANNO-TEXT")
    line_layer = ctx.layer_map.get("title_block", "G-ANNO-TTLB")
    if txt_layer not in ctx.doc.layers:
        ctx.doc.layers.add(txt_layer, color=2, lineweight=18)
    if line_layer not in ctx.doc.layers:
        ctx.doc.layers.add(line_layer, color=7, lineweight=25)

    # A-001 acts as the Master Index showing all disciplines (A/S/E/SN/AC).
    # Other 001 sheets (S-001, E-001, SN-001, AC-001) highlight their own discipline first,
    # then include a compact cross-discipline summary.
    if disc == "A":
        grouped = load_index_entries(DISCIPLINE_ORDER, supported_only=True)
    else:
        grouped = load_index_entries([disc], supported_only=True)

    # Table geometry sized in meters (scaled by ctx.unit_scale)
    h_title = spec.text_height("title", 4.2)
    h_sub = spec.text_height("header", 2.8)
    h_hdr = spec.text_height("body", 2.2)
    h_row = spec.text_height("note", 1.85)
    row_h = max(0.58 * u, h_row * 2.5)
    hdr_h = max(0.75 * u, h_hdr * 2.8)

    col_ws = [2.2 * u, 9.2 * u, 7.6 * u, 2.2 * u, 2.2 * u]
    total_w = sum(col_ws)
    col_xs = [0.0]
    for cw in col_ws:
        col_xs.append(col_xs[-1] + cw)

    # Top title banner
    y = 0.0
    title_text = (
        "สารบัญแบบรวม (MASTER DRAWING INDEX)"
        if disc == "A"
        else f"สารบัญแบบ{disc_th} ({disc_en} DRAWING INDEX)"
    )
    t_main = msp.add_text(title_text, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_title})
    t_main.set_placement((total_w * 0.5, y + 1.2 * u), align=TextEntityAlignment.MIDDLE_CENTER)

    sub_text = f"SHEET {sheet_u}  |  SCALE: NTS  |  DEBIM v2.3.0 PRODUCTION COMPILER"
    t_sub = msp.add_text(sub_text, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_sub * 0.8})
    t_sub.set_placement((total_w * 0.5, y + 0.45 * u), align=TextEntityAlignment.MIDDLE_CENTER)

    # Table column header bar
    headers = ["เลขแผ่น", "ชื่อแบบ (ภาษาไทย)", "DRAWING TITLE (ENGLISH)", "สเกล", "สถานะ"]
    y_top = y
    y_bot = y - hdr_h
    msp.add_lwpolyline([(0.0, y_bot), (total_w, y_bot), (total_w, y_top), (0.0, y_top)], close=True, dxfattribs={"layer": line_layer})
    for idx, label in enumerate(headers):
        cx = (col_xs[idx] + col_xs[idx + 1]) * 0.5
        t = msp.add_text(label, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_hdr})
        t.set_placement((cx, (y_top + y_bot) * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)
        if idx > 0:
            msp.add_line((col_xs[idx], y_bot), (col_xs[idx], y_top), dxfattribs={"layer": line_layer})

    y_cur = y_bot
    total_count = 0
    for d_key, rows in grouped.items():
        if not rows:
            continue
        d_th, d_en = DISCIPLINE_LABELS.get(d_key, (d_key, d_key))
        # Section banner row
        yn = y_cur - row_h
        msp.add_lwpolyline([(0.0, yn), (total_w, yn), (total_w, y_cur), (0.0, y_cur)], close=True, dxfattribs={"layer": line_layer})
        tb = msp.add_text(
            f"{d_key}  —  {d_th} ({d_en}) [{len(rows)} แผ่น]",
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_row * 1.05},
        )
        tb.set_placement((0.35 * u, (y_cur + yn) * 0.5), align=TextEntityAlignment.MIDDLE_LEFT)
        y_cur = yn

        for row in rows:
            total_count += 1
            yn = y_cur - row_h
            msp.add_lwpolyline([(0.0, yn), (total_w, yn), (total_w, y_cur), (0.0, y_cur)], close=True, dxfattribs={"layer": line_layer})
            for cx_line in col_xs[1:-1]:
                msp.add_line((cx_line, yn), (cx_line, y_cur), dxfattribs={"layer": line_layer})

            yc = (y_cur + yn) * 0.5
            vals = [
                (row["sheet_no"], TextEntityAlignment.MIDDLE_CENTER, 0.5),
                (row["title_th"], TextEntityAlignment.MIDDLE_LEFT, 0.08),
                (row["title_en"], TextEntityAlignment.MIDDLE_LEFT, 0.08),
                (row["scale"], TextEntityAlignment.MIDDLE_CENTER, 0.5),
                (row["status"], TextEntityAlignment.MIDDLE_CENTER, 0.5),
            ]
            for idx, (val, align, frac) in enumerate(vals):
                px = col_xs[idx] + col_ws[idx] * frac if align == TextEntityAlignment.MIDDLE_CENTER else col_xs[idx] + 0.25 * u
                t = msp.add_text(val, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_row})
                t.set_placement((px, yc), align=align)
            y_cur = yn

    # Summary footer line
    t_foot = msp.add_text(
        f"รวมทั้งหมด {total_count} แผ่น (TOTAL SHEETS: {total_count})",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_hdr},
    )
    t_foot.set_placement((total_w, y_cur - 0.55 * u), align=TextEntityAlignment.TOP_RIGHT)

    ctx.record_pts(f"INDEX-{sheet_u}", [(0.0, y_cur - 1.0 * u), (total_w, y + 1.8 * u)])
