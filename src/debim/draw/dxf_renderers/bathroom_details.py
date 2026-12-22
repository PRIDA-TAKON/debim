"""Enlarged Bathroom Plans & 4 Interior Elevations renderer (A-401).

Scale 1:25 architectural detail sheet that reuses:
  - `draw_sanitary_elevation` (elevation_components.py)
  - `draw_opening_elevation` & `draw_exhaust_fan_elevation` (elevation_components.py)
  - `draw_wall_finish_triangle` (elevation_components.py)
  - `draw_opening_plan_symbol` (opening_symbols.py)
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.annotative import AnnotativeScaleSpec
from debim.draw.dxf_renderers.elevation_components import (
    draw_exhaust_fan_elevation,
    draw_opening_elevation,
    draw_sanitary_elevation,
    draw_wall_finish_triangle,
    rect_pts,
    safe_wipeout,
)
from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    space_category,
)
from debim.draw.dxf_renderers.opening_symbols import draw_opening_plan_symbol

logger = logging.getLogger("debim.dxf")


def _extract_bathroom(ctx: DxfRenderContext) -> Dict[str, Any]:
    """Select the primary bathroom space from IR and compute local width/depth/height."""
    bcfg = ctx.cfg.get("bathroom_details") if isinstance(ctx.cfg.get("bathroom_details"), dict) else {}
    spaces = [s for s in (ctx.resolved.get("spaces", []) or []) if isinstance(s, dict)]
    baths = [s for s in spaces if space_category(f"{s.get('name', '')} {s.get('tag', '')}") == "bath"]
    if not baths:
        logger.warning(
            "WARN [W_NO_BATHROOM_FOUND] Sheet %s: No bathroom IfcSpace matched name/tag; "
            "falling back to generic %.1fx%.1fm template. Hint: Add an IfcSpace named/tagged 'bath'/'toilet'/'ห้องน้ำ' "
            "or override bathroom_details.default_width_m / default_depth_m in dxf_style_v2.yaml.",
            ctx.sheet or "A-401",
            float(bcfg.get("default_width_m", 1.8)),
            float(bcfg.get("default_depth_m", 2.4)),
        )
    sp = baths[0] if baths else (spaces[0] if spaces else {})

    boundary = sp.get("boundary") or sp.get("boundary_points") or []
    if len(boundary) >= 3:
        xs = [float(p[0]) for p in boundary]
        ys = [float(p[1]) for p in boundary]
        w = max(1.2, max(xs) - min(xs))
        d = max(1.5, max(ys) - min(ys))
    else:
        w = float(sp.get("width") or bcfg.get("default_width_m", 1.8))
        d = float(sp.get("depth") or bcfg.get("default_depth_m", 2.4))

    # Clamp overly large fallback spaces when no bathroom is defined in synthetic tests
    if not baths and (w > 4.0 or d > 4.0):
        w = float(bcfg.get("default_width_m", 2.0))
        d = float(bcfg.get("default_depth_m", 2.5))

    storeys = [s for s in (ctx.resolved.get("storeys", []) or []) if isinstance(s, dict)]
    fallback_st = str(storeys[0].get("id")) if storeys and storeys[0].get("id") else "L1"
    st_id = str(sp.get("storey") or ctx.target_storey or ctx.first_floor_storey_id or fallback_st)
    ceil_h = float(bcfg.get("ceiling_height_m", 2.40))
    for s_info in storeys:
        if str(s_info.get("id")) == st_id:
            sh = float(s_info.get("height") or 2.8)
            ceil_h = min(float(bcfg.get("max_ceiling_height_m", 2.60)), max(2.20, sh - 0.40))
            break

    return {
        "tag": str(sp.get("tag") or "BATH-1"),
        "name": str(sp.get("name") or "ห้องน้ำ (Bathroom)"),
        "storey": st_id,
        "width": round(w, 3),
        "depth": round(d, 3),
        "ceil_h": round(ceil_h, 3),
        "drop_m": float(bcfg.get("floor_drop_m", -0.05)),
        "floor_tile_m": float(bcfg.get("floor_tile_m", 0.30)),
        "wall_tile_w_m": float(bcfg.get("wall_tile_w_m", 0.60)),
        "wall_tile_h_m": float(bcfg.get("wall_tile_h_m", 0.30)),
        "wall_tile_top_m": float(bcfg.get("wall_tile_top_m", 2.40)),
    }


def _fixture_badge(
    ctx: DxfRenderContext,
    cx: float,
    cy: float,
    code: str,
    spec: AnnotativeScaleSpec,
    layer: str,
) -> None:
    """Draw a compact annotative circular English code badge (e.g. WC, LAV, SHW) with WIPEOUT."""
    th = spec.to_model(1.50)
    r = max(th * 1.10, th * (0.42 * len(code) + 0.45))
    ring = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(0, 360, 30)]
    safe_wipeout(ctx.msp, ring, layer)
    ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    t = ctx.msp.add_text(code, dxfattribs={"layer": layer, "style": ctx.ts_name, "height": th * 0.90})
    t.set_placement((cx, cy), align=TextEntityAlignment.MIDDLE_CENTER)


def _build_fixture_schedule(ctx: DxfRenderContext, bath: Dict[str, Any]) -> List[Tuple[str, str, str, int]]:
    """Build sanitary fixture schedule rows `(CODE, DESCRIPTION, MODEL/SPEC, QTY)` from IR or defaults."""
    proxies = [
        p for p in (ctx.resolved.get("proxies", []) or [])
        if isinstance(p, dict) and str(p.get("storey", "")) == bath["storey"]
    ]
    model_by_code: Dict[str, str] = {}
    for p in proxies:
        cls = str(p.get("class", ""))
        name = str(p.get("name") or "")
        tag_u = str(p.get("tag") or "").upper()
        if cls == "IfcSanitaryTerminal" or "SAN" in tag_u:
            spec_str = str(p.get("model") or p.get("material") or name).strip()
            if ("WC" in tag_u or "TOILET" in name.upper()) and spec_str:
                model_by_code.setdefault("WC", spec_str)
            elif ("BASIN" in tag_u or "LAV" in tag_u or "SINK" in name.upper()) and spec_str:
                model_by_code.setdefault("LAV", spec_str)
            elif ("SHOWER" in tag_u or "SHW" in tag_u) and spec_str:
                model_by_code.setdefault("SHW", spec_str)

    return [
        ("WC", "ชักโครก / Water Closet", model_by_code.get("WC", "Standard Dual-Flush (ระบุรุ่น)"), 1),
        ("LAV", "อ่างล้างหน้า / Lavatory", model_by_code.get("LAV", "Ceramic Basin + Faucet (ระบุรุ่น)"), 1),
        ("SHW", "ชุดฝักบัว / Rain Shower Set", model_by_code.get("SHW", "Rain Shower + Mixer (ระบุรุ่น)"), 1),
        ("FD", "ตะแกรงระบายน้ำ / Floor Drain", "SUS304 10x10cm Odor-Stop", 1),
        ("EF", "พัดลมดูดอากาศ / Exhaust Fan", "Ceiling/Wall 8\" 220V", 1),
        ("MR", "กระจกเงา / Beveled Mirror", "60x80cm Frameless 5mm", 1),
    ]


def draw_bathroom_details(ctx: DxfRenderContext) -> None:
    """Render A-401: Enlarged Bathroom Plan (1:25) + 4 Interior Elevations (A/B/C/D)."""
    u = ctx.unit_scale
    msp = ctx.msp
    scale_den = ctx.effective_scale_den or 25.0
    spec = AnnotativeScaleSpec.from_scale(scale_den, unit_scale=u, default_den=25.0)
    bath = _extract_bathroom(ctx)

    wall_layer = ctx.layer_map.get("wall_cut", "A-WALL")
    open_layer = ctx.layer_map.get("opening", "A-DOOR-WIND")
    fixt_layer = ctx.layer_map.get("sanitary", "SN-FIXT")
    fine_layer = ctx.layer_map.get("elev_fine", "A-ELEV-FINE")
    txt_layer = ctx.layer_map.get("room_label", "A-ANNO-TEXT")
    dim_layer = ctx.layer_map.get("dimension", "A-ANNO-DIMS")
    for lyr, color, lw in (
        (wall_layer, 7, 35),
        (open_layer, 4, 25),
        (fixt_layer, 5, 18),
        (fine_layer, 8, 15),
        (txt_layer, 2, 18),
        (dim_layer, 6, 18),
    ):
        if lyr not in ctx.doc.layers:
            ctx.doc.layers.add(lyr, color=color, lineweight=lw)

    h_title = spec.text_height("title", 3.8)
    h_sub = spec.text_height("header", 2.4)
    h_txt = spec.text_height("note", 1.75)
    d_ovr = spec.dim_override(ctx.ts_name, ctx.dimdec, paper_mm=1.7)

    w = bath["width"] * u
    d = bath["depth"] * u
    ch = bath["ceil_h"] * u
    wt = 0.12 * u

    # Sheet title
    t_main = msp.add_text(
        f"แบบขยายห้องน้ำ (ENLARGED BATHROOM DETAILS — {bath['name']})",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_title},
    )
    t_main.set_placement((0.0, max(d, ch) + 3.85 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    # --- 1. LEFT: ENLARGED BATHROOM PLAN (1:25) ---
    px0, py0 = 0.0, 0.8 * u
    outer = rect_pts(px0 - wt, py0 - wt, px0 + w + wt, py0 + d + wt)
    inner = rect_pts(px0, py0, px0 + w, py0 + d)
    pl_sp = msp.add_lwpolyline(outer, close=True, dxfattribs={"layer": wall_layer})
    attach_xdata(pl_sp, bath["tag"], "IfcSpace")
    msp.add_lwpolyline(inner, close=True, dxfattribs={"layer": wall_layer})

    # Floor tile grid (configurable via bathroom_details.floor_tile_m, default 30x30cm)
    ft_cm = int(round(bath["floor_tile_m"] * 100))
    wt_w_cm = int(round(bath["wall_tile_w_m"] * 100))
    wt_h_cm = int(round(bath["wall_tile_h_m"] * 100))
    floor_tile = bath["floor_tile_m"] * u
    fx = px0 + floor_tile
    while fx < px0 + w - 0.04 * u:
        msp.add_line((fx, py0), (fx, py0 + d), dxfattribs={"layer": fine_layer})
        fx += floor_tile
    fy = py0 + floor_tile
    while fy < py0 + d - 0.04 * u:
        msp.add_line((px0, fy), (px0 + w, fy), dxfattribs={"layer": fine_layer})
        fy += floor_tile
    # Starting tile dot at bottom-left corner inside bathroom
    msp.add_circle((px0 + 0.06 * u, py0 + 0.06 * u), spec.symbol_size(1.0), dxfattribs={"layer": txt_layer})

    # Door on bottom wall (Wall A)
    door_w = min(0.75 * u, w * 0.45)
    draw_opening_plan_symbol(
        ctx, "SWING",
        cx=px0 + door_w * 0.5 + 0.18 * u, cy=py0 - wt * 0.5,
        width=door_w, thick=wt,
        layer=open_layer, fine_layer=fine_layer,
        swing_left=True, flip_side=1.0, use_wipeout=True,
    )

    # Sanitary fixtures in plan: WC (right wall), Basin (left-mid), Shower zone + floor drain (top)
    wc_x, wc_y = px0 + w - 0.34 * u, py0 + d * 0.44
    msp.add_lwpolyline(rect_pts(wc_x - 0.12 * u, wc_y - 0.18 * u, wc_x + 0.22 * u, wc_y + 0.18 * u), close=True, dxfattribs={"layer": fixt_layer})
    msp.add_ellipse(center=(wc_x - 0.18 * u, wc_y), major_axis=(0.20 * u, 0.0), ratio=0.72, dxfattribs={"layer": fixt_layer})
    _fixture_badge(ctx, wc_x - 0.24 * u, wc_y + 0.26 * u, "WC", spec, txt_layer)

    bs_x, bs_y = px0 + 0.24 * u, py0 + d * 0.52
    msp.add_lwpolyline(rect_pts(px0, bs_y - 0.25 * u, bs_x + 0.18 * u, bs_y + 0.25 * u), close=True, dxfattribs={"layer": fixt_layer})
    msp.add_circle((bs_x - 0.02 * u, bs_y), 0.03 * u, dxfattribs={"layer": fixt_layer})
    _fixture_badge(ctx, bs_x + 0.26 * u, bs_y + 0.22 * u, "LAV", spec, txt_layer)

    # Shower zone divider & floor drain
    sh_y = py0 + d - min(0.90 * u, d * 0.38)
    msp.add_line((px0, sh_y), (px0 + w, sh_y), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
    fd_x, fd_y = px0 + w * 0.5, (sh_y + py0 + d) * 0.5
    msp.add_lwpolyline(rect_pts(fd_x - 0.06 * u, fd_y - 0.06 * u, fd_x + 0.06 * u, fd_y + 0.06 * u), close=True, dxfattribs={"layer": fixt_layer})
    msp.add_line((fd_x - 0.06 * u, fd_y - 0.06 * u), (fd_x + 0.06 * u, fd_y + 0.06 * u), dxfattribs={"layer": fine_layer})
    msp.add_line((fd_x - 0.06 * u, fd_y + 0.06 * u), (fd_x + 0.06 * u, fd_y - 0.06 * u), dxfattribs={"layer": fine_layer})
    _fixture_badge(ctx, fd_x + 0.22 * u, fd_y, "FD", spec, txt_layer)
    _fixture_badge(ctx, px0 + 0.32 * u, sh_y + 0.30 * u, "SHW", spec, txt_layer)

    # Interior elevation key circle (A/B/C/D) — purely annotative scale
    kx, ky = px0 + w * 0.5, py0 + d * 0.30
    kr = spec.elevation_key_radius(2.8)
    msp.add_circle((kx, ky), kr, dxfattribs={"layer": txt_layer})
    for lbl, dx, dy in (("A", 0, -1), ("B", 1, 0), ("C", 0, 1), ("D", -1, 0)):
        t_k = msp.add_text(lbl, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.85})
        t_k.set_placement((kx + dx * kr * 1.9, ky + dy * kr * 1.9), align=TextEntityAlignment.MIDDLE_CENTER)

    # Dropped floor, tile size & ceiling level tag
    t_fin = msp.add_text(f"F3  FL {bath['drop_m']:.2f}m  (กระเบื้อง {ft_cm}x{ft_cm}cm)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.72})
    t_fin.set_placement((px0 + w * 0.5, py0 + d * 0.14), align=TextEntityAlignment.MIDDLE_CENTER)
    t_cl = msp.add_text(f"ฝ้าเพดาน +{bath['ceil_h']:.2f}m (C2 กันชื้น)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.68})
    t_cl.set_placement((px0 + w * 0.5, py0 + d * 0.07), align=TextEntityAlignment.MIDDLE_CENTER)
    draw_wall_finish_triangle(ctx, px0 + w * 0.5, py0 + d - 0.22 * u, "3", txt_layer, paper_mm=1.65)

    # Plan dimensions
    msp.add_linear_dim(base=(px0, py0 - 0.52 * u), p1=(px0, py0 - wt), p2=(px0 + w, py0 - wt), override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    msp.add_linear_dim(base=(px0 - 0.52 * u, py0), p1=(px0 - wt, py0), p2=(px0 - wt, py0 + d), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    tp_lbl = msp.add_text("แปลนขยายห้องน้ำ (1:25)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_sub})
    tp_lbl.set_placement((px0 + w * 0.5, py0 - 0.98 * u), align=TextEntityAlignment.TOP_CENTER)

    # --- 2. RIGHT (2x2 GRID): 4 INTERIOR ELEVATIONS (A, B, C, D) ---
    elev_specs = [
        ("A", "รูปด้านใน A (ประตู / พัดลม)", w),
        ("B", "รูปด้านใน B (สุขภัณฑ์ WC)", d),
        ("C", "รูปด้านใน C (ฝักบัว / อาบน้ำ)", w),
        ("D", "รูปด้านใน D (อ่างล้างหน้า)", d),
    ]
    ex_base = px0 + w + 1.55 * u
    col_step = max(w, d) + 1.25 * u
    row_step = ch + 1.15 * u

    max_x = ex_base + col_step * 2.0
    min_y = py0 - 1.3 * u

    for idx, (code, label, span) in enumerate(elev_specs):
        col = idx % 2
        row = idx // 2
        ox = ex_base + col * col_step
        oy = (1 - row) * row_step
        min_y = min(min_y, oy - 0.65 * u)

        # Interior wall rectangle + wall tile grid (configurable via bathroom_details.*) + ceiling datum line
        tile_top_h = min(ch, bath["wall_tile_top_m"] * u)
        msp.add_lwpolyline(rect_pts(ox, oy, ox + span, oy + ch), close=True, dxfattribs={"layer": wall_layer})
        msp.add_line((ox, oy), (ox + span, oy), dxfattribs={"layer": wall_layer})

        # Wall tile joints (vertical wall_tile_w_m, horizontal wall_tile_h_m)
        tw_step = bath["wall_tile_w_m"] * u
        th_step = bath["wall_tile_h_m"] * u
        tx = ox + tw_step
        while tx < ox + span - 0.04 * u:
            msp.add_line((tx, oy), (tx, oy + tile_top_h), dxfattribs={"layer": fine_layer})
            tx += tw_step
        ty = oy + th_step
        while ty < oy + tile_top_h - 0.04 * u:
            msp.add_line((ox, ty), (ox + span, ty), dxfattribs={"layer": fine_layer})
            ty += th_step
        # Bold tiling termination line & ceiling dashed line
        msp.add_line((ox, oy + tile_top_h), (ox + span, oy + tile_top_h), dxfattribs={"layer": wall_layer})
        msp.add_line((ox - 0.18 * u, oy + ch), (ox + span + 0.18 * u, oy + ch), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
        t_ceil = msp.add_text(
            f"ฝ้า +{bath['ceil_h']:.2f}m | กระเบื้องผนัง {wt_h_cm}x{wt_w_cm}cm ถึง +{tile_top_h / u:.2f}m",
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.66},
        )
        t_ceil.set_placement((ox + span * 0.5, oy + ch + 0.08 * u), align=TextEntityAlignment.BOTTOM_CENTER)
        draw_wall_finish_triangle(ctx, ox + span * 0.14, oy + tile_top_h - 0.24 * u, "3", txt_layer, paper_mm=1.65)

        if code == "A":
            draw_opening_elevation(
                ctx, ox + 0.18 * u, oy + 0.18 * u + door_w, oy, oy + min(2.0 * u, ch - 0.25 * u),
                cls="IfcDoor", op_type="SINGLE_SWING_LEFT", frame_w=0.05 * u,
                code_label="D", layer=open_layer, fine_layer=fine_layer, tag_layer=txt_layer,
            )
            draw_exhaust_fan_elevation(
                ctx, ox + span - 0.42 * u, oy + ch - 0.48 * u, 0.30 * u, 0.30 * u,
                layer=open_layer, fine_layer=fine_layer, tag_layer=txt_layer, dim_layer=dim_layer,
            )
            _fixture_badge(ctx, ox + span - 0.42 * u, oy + ch - 0.80 * u, "EF", spec, txt_layer)
        elif code == "B":
            draw_sanitary_elevation(ctx, "wc", ox + span * 0.48, oy, fixt_layer, fine_layer)
            _fixture_badge(ctx, ox + span * 0.48, oy + 1.00 * u, "WC", spec, txt_layer)
        elif code == "C":
            draw_sanitary_elevation(ctx, "shower", ox + span * 0.50, oy, fixt_layer, fine_layer)
            _fixture_badge(ctx, ox + span * 0.50 + 0.36 * u, oy + 1.80 * u, "SHW", spec, txt_layer)
            # Subtle soap niche beside shower
            nx = ox + span * 0.50 - 0.46 * u
            msp.add_lwpolyline(rect_pts(nx - 0.16 * u, oy + 1.00 * u, nx + 0.16 * u, oy + 1.28 * u), close=True, dxfattribs={"layer": fine_layer})
        elif code == "D":
            draw_sanitary_elevation(ctx, "basin", ox + span * 0.52, oy, fixt_layer, fine_layer)
            _fixture_badge(ctx, ox + span * 0.52 + 0.44 * u, oy + 0.85 * u, "LAV", spec, txt_layer)
            # Beveled mirror above basin with diagonal glass sheen lines
            mx, my = ox + span * 0.52, oy + 1.44 * u
            msp.add_lwpolyline(rect_pts(mx - 0.32 * u, my - 0.40 * u, mx + 0.32 * u, my + 0.40 * u), close=True, dxfattribs={"layer": open_layer})
            msp.add_lwpolyline(rect_pts(mx - 0.29 * u, my - 0.37 * u, mx + 0.29 * u, my + 0.37 * u), close=True, dxfattribs={"layer": fine_layer})
            msp.add_line((mx - 0.12 * u, my - 0.08 * u), (mx + 0.08 * u, my + 0.14 * u), dxfattribs={"layer": fine_layer})
            msp.add_line((mx - 0.06 * u, my - 0.12 * u), (mx + 0.12 * u, my + 0.08 * u), dxfattribs={"layer": fine_layer})
            _fixture_badge(ctx, mx + 0.48 * u, my, "MR", spec, txt_layer)

        # Vertical ceiling height dimension
        msp.add_linear_dim(base=(ox + span + 0.30 * u, oy), p1=(ox + span, oy), p2=(ox + span, oy + ch), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()

        te = msp.add_text(f"{label} (1:25)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt})
        te.set_placement((ox + span * 0.5, oy - 0.28 * u), align=TextEntityAlignment.TOP_CENTER)

    # --- 3. SANITARY FIXTURE SCHEDULE TABLE BELOW ---
    sched_rows = _build_fixture_schedule(ctx, bath)
    tbl_y = min_y - 0.45 * u
    col_ws = [1.05 * u, 3.00 * u, 4.10 * u, 0.90 * u]
    tbl_w = sum(col_ws)
    col_xs = [px0]
    for cw in col_ws:
        col_xs.append(col_xs[-1] + cw)

    t_sh = msp.add_text(
        "ตารางรายการสุขภัณฑ์และอุปกรณ์ (SANITARY FIXTURE SCHEDULE)",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_sub * 0.92},
    )
    t_sh.set_placement((px0, tbl_y + 0.16 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    row_h = max(0.32 * u, h_txt * 2.2)
    y_hdr_bot = tbl_y - row_h
    headers = ["ตัวย่อ", "รายการสุขภัณฑ์ / อุปกรณ์", "รุ่น / สเปก (MODEL / SPEC)", "จำนวน"]
    msp.add_lwpolyline(rect_pts(px0, y_hdr_bot, px0 + tbl_w, tbl_y), close=True, dxfattribs={"layer": wall_layer})
    for i, lbl in enumerate(headers):
        if i > 0:
            msp.add_line((col_xs[i], y_hdr_bot), (col_xs[i], tbl_y), dxfattribs={"layer": wall_layer})
        t = msp.add_text(lbl, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.88})
        t.set_placement(((col_xs[i] + col_xs[i + 1]) * 0.5, (tbl_y + y_hdr_bot) * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)

    y_cur = y_hdr_bot
    for code_s, desc_s, model_s, qty_s in sched_rows:
        yn = y_cur - row_h
        msp.add_lwpolyline(rect_pts(px0, yn, px0 + tbl_w, y_cur), close=True, dxfattribs={"layer": fine_layer})
        for cx_line in col_xs[1:-1]:
            msp.add_line((cx_line, yn), (cx_line, y_cur), dxfattribs={"layer": fine_layer})
        yc = (y_cur + yn) * 0.5
        t0 = msp.add_text(code_s, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.88})
        t0.set_placement(((col_xs[0] + col_xs[1]) * 0.5, yc), align=TextEntityAlignment.MIDDLE_CENTER)
        t1 = msp.add_text(desc_s, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.84})
        t1.set_placement((col_xs[1] + 0.14 * u, yc), align=TextEntityAlignment.MIDDLE_LEFT)
        t2 = msp.add_text(model_s, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.82})
        t2.set_placement((col_xs[2] + 0.14 * u, yc), align=TextEntityAlignment.MIDDLE_LEFT)
        t3 = msp.add_text(str(qty_s), dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.88})
        t3.set_placement(((col_xs[3] + col_xs[4]) * 0.5, yc), align=TextEntityAlignment.MIDDLE_CENTER)
        y_cur = yn

    ctx.record_pts(f"A-401-{bath['tag']}", [(px0 - 1.0 * u, y_cur - 0.4 * u), (max(max_x, px0 + tbl_w), max(d, ch) + 4.4 * u)])
