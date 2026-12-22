"""Door & Window Schedule renderer (A-601) for debim v2.3.0.

Groups all IfcDoor, IfcWindow, and wall-mounted exhaust fan openings using
`build_opening_code_map` from `elevation_components.py`, then draws for each type:
  - Elevation symbol (reusing `opening_symbols.py` / `draw_exhaust_fan_elevation`)
  - Plan symbol (reusing `opening_symbols.py`)
  - Width x Height dimensions, sill level, quantity, installed locations (storey/walls)
  - Specification summary table (frame, glass, hardware)
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.annotative import AnnotativeScaleSpec
from debim.draw.dxf_renderers.elevation_components import (
    build_opening_code_map,
    draw_exhaust_fan_elevation,
    is_exhaust_fan_opening,
    rect_pts,
    safe_wipeout,
)
from debim.draw.dxf_renderers.helpers import DxfRenderContext
from debim.draw.dxf_renderers.opening_symbols import (
    draw_opening_elevation_symbol,
    draw_opening_plan_symbol,
    normalize_opening_kind,
)

logger = logging.getLogger("debim.dxf")


def _infer_spec_row(
    cls: str,
    kind: str,
    is_fan: bool,
    op: Dict[str, Any],
    spec_cfg: Dict[str, Any] | None = None,
) -> Tuple[str, str, str]:
    """Derive clean Thai architectural frame/glass/hardware specs when not explicit in IR."""
    ocfg = spec_cfg if isinstance(spec_cfg, dict) else {}
    frame = str(op.get("frame_material") or "").strip()
    glass = str(op.get("glass_material") or "").strip()
    hw = str(op.get("hardware") or "").strip()
    if is_fan:
        return (
            frame or str(ocfg.get("fan_frame", "กรอบ ABS / PVC สีขาว")),
            glass or str(ocfg.get("fan_screen", "ตะแกรงกันแมลงในตัว")),
            hw or str(ocfg.get("fan_hardware", "พัดลมดูดอากาศ 8\" 220V")),
        )
    if cls == "IfcDoor":
        if kind in ("SLIDING", "SLIDING_BYPASS", "BIFOLD", "PIVOT"):
            frame = frame or str(ocfg.get("sliding_door_frame", "อลูมิเนียมอบขาว 1.5mm"))
            glass = glass or str(ocfg.get("sliding_door_glass", "กระจกเขียวตัดแสง 6mm"))
            hw = hw or str(ocfg.get("sliding_door_hardware", "ล้อเลื่อน+มือจับ+ล็อค"))
        else:
            frame = frame or str(ocfg.get("door_frame", "วงกบไม้เนื้อแข็ง/PVC"))
            glass = glass or str(ocfg.get("door_panel", "บานไม้/UPVC ทึบ"))
            hw = hw or str(ocfg.get("door_hardware", "ลูกบิด+บานพับ 3 ตัว"))
    else:
        frame = frame or str(ocfg.get("window_frame", "อลูมิเนียมอบขาว 1.2mm"))
        glass = glass or str(ocfg.get("window_glass", "กระจกเขียวตัดแสง 5mm"))
        hw = hw or str(ocfg.get("window_hardware", "มือจับล็อค+มุ้งลวด"))
    return frame, glass, hw


def _group_openings(
    openings: List[Dict[str, Any]],
    spec_cfg: Dict[str, Any] | None = None,
) -> List[Dict[str, Any]]:
    """Group openings by compact code map (D1.., W1.., EF1..)."""
    code_map = build_opening_code_map(openings)
    buckets: Dict[str, Dict[str, Any]] = {}
    locations: Dict[str, set[str]] = defaultdict(set)

    for op in openings:
        tag = str(op.get("tag", ""))
        code = code_map.get(tag)
        if not code:
            continue
        st = str(op.get("storey") or "-")
        locations[code].add(st)
        if code not in buckets:
            cls = str(op.get("class", "IfcDoor"))
            is_fan = is_exhaust_fan_opening(op)
            op_type = str(op.get("operation_type", ""))
            kind = "EXHAUST_FAN" if is_fan else normalize_opening_kind(op_type, cls, tag)
            w = float(op.get("width", 0.9) or 0.9)
            h = float(op.get("height", 2.0) or 2.0)
            sill = float(op.get("sill_height", 0.0 if cls == "IfcDoor" else 0.9) or (0.0 if cls == "IfcDoor" else 0.9))
            frame, glass, hw = _infer_spec_row(cls, kind, is_fan, op, spec_cfg=spec_cfg)
            buckets[code] = {
                "code": code,
                "class": cls,
                "is_fan": is_fan,
                "kind": kind,
                "op_type": op_type,
                "width": w,
                "height": h,
                "sill": sill,
                "count": 1,
                "tags": [tag],
                "frame": frame,
                "glass": glass,
                "hardware": hw,
            }
        else:
            buckets[code]["count"] += 1
            buckets[code]["tags"].append(tag)

    def _sort_key(item: Dict[str, Any]) -> Tuple[int, int, str]:
        c = item["code"]
        order = 0 if c.startswith("D") else (1 if c.startswith("W") else 2)
        num_str = "".join(ch for ch in c if ch.isdigit())
        return (order, int(num_str) if num_str else 999, c)

    result = sorted(buckets.values(), key=_sort_key)
    for item in result:
        item["locations"] = ", ".join(sorted(locations[item["code"]]))
    return result


def draw_door_window_schedule(ctx: DxfRenderContext) -> None:
    """Render A-601: Door, Window & Exhaust Fan Schedule with Plan/Elevation symbols."""
    u = ctx.unit_scale
    msp = ctx.msp
    scale_den = ctx.effective_scale_den or 25.0
    spec = AnnotativeScaleSpec.from_scale(scale_den, unit_scale=u, default_den=25.0)

    open_layer = ctx.layer_map.get("opening", "A-DOOR-WIND")
    fine_layer = ctx.layer_map.get("elev_fine", "A-ELEV-FINE")
    txt_layer = ctx.layer_map.get("room_label", "A-ANNO-TEXT")
    dim_layer = ctx.layer_map.get("dimension", "A-ANNO-DIMS")
    for lyr, color, lw in (
        (open_layer, 4, 25),
        (fine_layer, 8, 15),
        (txt_layer, 2, 18),
        (dim_layer, 6, 18),
    ):
        if lyr not in ctx.doc.layers:
            ctx.doc.layers.add(lyr, color=color, lineweight=lw)

    openings = list(ctx.resolved.get("openings", []) or [])
    items = _group_openings(openings, spec_cfg=ctx.cfg.get("opening_specs"))

    h_title = spec.text_height("title", 4.0)
    h_hdr = spec.text_height("header", 2.4)
    h_txt = spec.text_height("note", 1.8)
    h_dim = spec.text_height("dim", 1.7)
    d_ovr = spec.dim_override(ctx.ts_name, ctx.dimdec, paper_mm=1.7)

    # Sheet title
    t_title = msp.add_text(
        "แบบขยายและตารางประตู-หน้าต่าง (DOOR & WINDOW SCHEDULE)",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_title},
    )
    t_title.set_placement((0.0, 4.6 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    if not items:
        logger.warning(
            "WARN [W_NO_OPENING_FOUND] Sheet %s: No IfcDoor/IfcWindow openings found in model. "
            "Hint: Add IfcDoor/IfcWindow elements to populate the schedule.",
            ctx.sheet or "A-601",
        )
        t_empty = msp.add_text(
            "ไม่พบรายการประตู-หน้าต่างในโมเดล",
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_hdr},
        )
        t_empty.set_placement((0.0, 2.0 * u), align=TextEntityAlignment.MIDDLE_LEFT)
        ctx.record_pts("DW-EMPTY", [(0.0, 0.0), (10.0 * u, 5.0 * u)])
        return

    # 1. Graphical elevation + plan cards arranged in clean grid (up to 4 cards per row)
    # Extra vertical room below elevation so SWING/BIFOLD door plans never touch elevation
    cols_per_row = 4
    cell_w = 3.9 * u
    cell_h = 5.45 * u
    max_x = min(len(items), cols_per_row) * cell_w
    min_y = 0.0

    # Sheet title positioned cleanly above top card row
    t_title.set_placement((0.0, 5.2 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    for idx, item in enumerate(items):
        row = idx // cols_per_row
        col = idx % cols_per_row
        ox = col * cell_w
        oy = -row * cell_h

        # Card outline
        card_top = oy + 4.55 * u
        card_bot = oy - 0.55 * u
        min_y = min(min_y, card_bot - 0.35 * u)
        msp.add_lwpolyline(rect_pts(ox, card_bot, ox + cell_w - 0.25 * u, card_top), close=True, dxfattribs={"layer": fine_layer})

        cx = ox + (cell_w - 0.25 * u) * 0.5
        w_m = max(0.35, min(2.4, item["width"])) * u
        h_m = max(0.35, min(2.2, item["height"])) * u
        fit_s = min(1.0, (2.2 * u) / max(w_m, 1e-4), (1.95 * u) / max(h_m, 1e-4))
        dw = w_m * fit_s
        dh = h_m * fit_s
        ex0, ex1 = cx - dw * 0.5, cx + dw * 0.5
        ey0 = oy + 1.90 * u
        ey1 = ey0 + dh

        if item["is_fan"]:
            draw_exhaust_fan_elevation(
                ctx, cx, (ey0 + ey1) * 0.5, dw, dh,
                layer=open_layer, fine_layer=fine_layer, tag_layer=txt_layer, dim_layer=dim_layer,
                tag=item["tags"][0],
            )
        else:
            op_u = item["op_type"].upper()
            is_door = item["class"] == "IfcDoor"
            draw_opening_elevation_symbol(
                ctx,
                kind=item["kind"],
                x0=ex0, y0=ey0, x1=ex1, y1=ey1,
                layer=open_layer, fine_layer=fine_layer, tag_layer=txt_layer,
                swing_left=("LEFT" in op_u),
                double_swing=("DOUBLE" in op_u and is_door),
                use_wipeout=True,
                is_door=is_door,
            )
            # Plan symbol placed cleanly BELOW elevation, swinging downward (flip_side=-1)
            plan_y = ey0 - 0.42 * u
            draw_opening_plan_symbol(
                ctx,
                kind=item["kind"],
                cx=cx, cy=plan_y, width=dw, thick=0.14 * u,
                layer=open_layer, fine_layer=fine_layer,
                swing_left=("LEFT" in op_u),
                flip_side=-1.0,
                use_wipeout=True,
            )

        # W x H dimensions on elevation
        msp.add_linear_dim(
            base=(ex0, ey1 + 0.22 * u), p1=(ex0, ey1), p2=(ex1, ey1),
            text=f"{item['width']:.2f}", override=d_ovr, dxfattribs={"layer": dim_layer},
        ).render()
        msp.add_linear_dim(
            base=(ex1 + 0.22 * u, ey0), p1=(ex1, ey0), p2=(ex1, ey1), angle=90,
            text=f"{item['height']:.2f}", override=d_ovr, dxfattribs={"layer": dim_layer},
        ).render()

        # Code badge at top-left of card
        bx, by = ox + 0.42 * u, card_top - 0.36 * u
        br = max(0.24 * u, spec.bubble_radius(item["code"], 1.9))
        safe_wipeout(msp, [(bx - br, by - br), (bx + br, by - br), (bx + br, by + br), (bx - br, by + br)], txt_layer)
        msp.add_circle((bx, by), br, dxfattribs={"layer": txt_layer})
        tc = msp.add_text(item["code"], dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_hdr * 0.85})
        tc.set_placement((bx, by), align=TextEntityAlignment.MIDDLE_CENTER)

        # Compact 2-line caption under card (prevents horizontal overlap)
        cap1 = f"{item['width']:.2f}x{item['height']:.2f}m  |  Sill +{item['sill']:.2f}m"
        cap2 = f"จำนวน {item['count']} ชุด"
        t_cap1 = msp.add_text(cap1, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.78})
        t_cap1.set_placement((cx, card_bot + 0.28 * u), align=TextEntityAlignment.MIDDLE_CENTER)
        t_cap2 = msp.add_text(cap2, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.78})
        t_cap2.set_placement((cx, card_bot + 0.10 * u), align=TextEntityAlignment.MIDDLE_CENTER)

    # 2. Specification schedule table below cards
    tbl_y = min_y - 0.3 * u
    col_ws = [1.0 * u, 2.0 * u, 1.8 * u, 1.3 * u, 1.0 * u, 1.8 * u, 2.6 * u, 2.6 * u, 2.5 * u]
    tbl_w = sum(col_ws)
    max_x = max(max_x, tbl_w)
    col_xs = [0.0]
    for cw in col_ws:
        col_xs.append(col_xs[-1] + cw)

    headers = ["รหัส", "ชนิดบาน", "ขนาด (กxส)", "ขอบล่าง", "จำนวน", "ชั้น/ตำแหน่ง", "กรอบ/วงกบ", "กระจก/หน้าบาน", "อุปกรณ์"]
    row_h = max(0.42 * u, h_txt * 2.4)
    y_hdr_bot = tbl_y - row_h * 1.2
    msp.add_lwpolyline(rect_pts(0.0, y_hdr_bot, tbl_w, tbl_y), close=True, dxfattribs={"layer": open_layer})
    for i, lbl in enumerate(headers):
        if i > 0:
            msp.add_line((col_xs[i], y_hdr_bot), (col_xs[i], tbl_y), dxfattribs={"layer": open_layer})
        t = msp.add_text(lbl, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt})
        t.set_placement(((col_xs[i] + col_xs[i + 1]) * 0.5, (tbl_y + y_hdr_bot) * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)

    y_cur = y_hdr_bot
    for item in items:
        yn = y_cur - row_h
        msp.add_lwpolyline(rect_pts(0.0, yn, tbl_w, y_cur), close=True, dxfattribs={"layer": fine_layer})
        for cx_line in col_xs[1:-1]:
            msp.add_line((cx_line, yn), (cx_line, y_cur), dxfattribs={"layer": fine_layer})
        row_vals = [
            item["code"],
            item["kind"],
            f"{item['width']:.2f}x{item['height']:.2f}",
            f"+{item['sill']:.2f}m",
            str(item["count"]),
            item["locations"],
            item["frame"],
            item["glass"],
            item["hardware"],
        ]
        for i, val in enumerate(row_vals):
            t = msp.add_text(val, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.90})
            t.set_placement(((col_xs[i] + col_xs[i + 1]) * 0.5, (y_cur + yn) * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)
        y_cur = yn

    ctx.record_pts("A-601-SCHEDULE", [(0.0, y_cur - 0.5 * u), (max_x, 5.2 * u)])
    _ = h_dim
