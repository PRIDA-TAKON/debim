"""
Deterministic structural detail sheet renderers for debim v2.3.0:
- S-501: Footing & Pile Cap Details (Top View + Section w/ piles, rebar, lean concrete, sand, soil)
- S-502: Column Cross-Section Details & Schedule (RC columns w/ stirrups + main bars, steel columns)
- S-503: Beam Cross-Section Details & Schedule (RC beams w/ top/bot bars + stirrups, steel beams)

All rebar specifications are driven by `rebar_specs` defaults (overridable via dxf_style.yaml)
and every entity is placed on an explicit structural layer (never layer "0").
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import DxfRenderContext, attach_xdata

DEFAULT_REBAR_SPECS: Dict[str, Any] = {
    "footing_cover_m": 0.05,
    "col_cover_m": 0.025,
    "beam_cover_m": 0.025,
    "lean_conc_m": 0.05,
    "sand_m": 0.10,
    "soil_m": 0.20,
    "pile_embed_m": 0.10,
    "footing_bar": "DB12 @0.15m (บน/ล่าง)",
    "dowel_bar": "4-DB12 (งอฉาก 0.30m)",
    "col_main_bar": "4-DB12",
    "col_stirrup": "RB6 @0.15m",
    "beam_top_bar": "2-DB12",
    "beam_bot_bar": "3-DB12",
    "beam_stirrup": "RB6 @0.15m",
}


def _rebar_cfg(ctx: DxfRenderContext) -> Dict[str, Any]:
    merged = dict(DEFAULT_REBAR_SPECS)
    user = ctx.cfg.get("rebar_specs")
    if isinstance(user, dict):
        merged.update(user)
    return merged


def _ensure_detail_layers(ctx: DxfRenderContext) -> Dict[str, str]:
    """Ensure structural detail layers exist in doc.layers and return role->name map."""
    specs = {
        "fndn": ("S-FNDN", 5, "CONTINUOUS", 35),
        "pile": ("S-PILE", 4, "CONTINUOUS", 25),
        "cols": ("S-COLS", 1, "CONTINUOUS", 35),
        "beam": ("S-BEAM", 3, "CONTINUOUS", 35),
        "rebr": ("S-REBR", 1, "CONTINUOUS", 25),
        "soil": ("S-SOIL", 8, "CONTINUOUS", 15),
        "text": ("S-ANNO-TEXT", 2, "CONTINUOUS", 18),
        "dims": ("S-ANNO-DIMS", 6, "CONTINUOUS", 18),
        "grid": ("S-GRID", 8, "CENTER", 15),
    }
    out: Dict[str, str] = {}
    for role, (name, color, ltype, lw) in specs.items():
        if name not in ctx.doc.layers:
            ctx.doc.layers.add(name, color=color, linetype=ltype, lineweight=lw)
        out[role] = name
    return out


def _dim_override(ctx: DxfRenderContext, dim_h: float) -> Dict[str, Any]:
    return {
        "dimlfac": 1.0,
        "dimtxt": dim_h,
        "dimasz": dim_h * 0.72,
        "dimexo": dim_h * 0.35,
        "dimexe": dim_h * 0.45,
        "dimgap": dim_h * 0.25,
        "dimtxsty": ctx.ts_name,
        "dimdec": ctx.dimdec,
        "dimzin": 0,
        "dimdsep": ord("."),
    }


def _add_leader(
    ctx: DxfRenderContext,
    target: Tuple[float, float],
    knee: Tuple[float, float],
    end: Tuple[float, float],
    label: str,
    layer: str,
    ch_h: float,
    align_right: bool = False,
) -> None:
    u = ctx.unit_scale
    ctx.msp.add_circle(target, 0.014 * u, dxfattribs={"layer": layer})
    ctx.msp.add_lwpolyline([target, knee, end], close=False, dxfattribs={"layer": layer})
    mt = ctx.msp.add_mtext(
        label,
        dxfattribs={"layer": layer, "style": ctx.ts_name, "char_height": ch_h, "width": 1.6 * u},
    )
    pad = -0.04 * u if align_right else 0.04 * u
    mt.set_location((end[0] + pad, end[1]), attachment_point=6 if align_right else 4)


def _group_unique_footings(ctx: DxfRenderContext) -> List[Dict[str, Any]]:
    """Collect unique footing types with actual associated IfcPile offsets from IR."""
    footings = list(ctx.resolved.get("footings", []) or [])
    piles = [
        el for el in (ctx.resolved.get("proxies", []) or [])
        if isinstance(el, dict) and str(el.get("class", "")) == "IfcPile"
    ]
    groups: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
    for ft in footings:
        fw = float(ft.get("width", 1.0))
        fd = float(ft.get("depth", 1.0))
        ft_t = float(ft.get("thickness", 0.4))
        key = (int(round(fw * 1000)), int(round(fd * 1000)), int(round(ft_t * 1000)))
        if key in groups:
            groups[key]["count"] += 1
            continue
        pos = ft.get("position") or [ft.get("x", 0.0), ft.get("y", 0.0), 0.0]
        fx, fy = float(pos[0]), float(pos[1])
        # Find piles within this footing footprint
        rel_piles: List[Tuple[float, float, float, float]] = []
        for pl in piles:
            ppos = pl.get("position") or [pl.get("x", 0.0), pl.get("y", 0.0), 0.0]
            px, py = float(ppos[0]), float(ppos[1])
            if abs(px - fx) <= fw * 0.55 and abs(py - fy) <= fd * 0.55:
                rel_piles.append((px - fx, py - fy, float(pl.get("width", 0.2)), float(pl.get("depth", 0.2))))
        rel_piles.sort(key=lambda p: (round(p[1], 3), round(p[0], 3)))
        groups[key] = {
            "width": fw,
            "depth": fd,
            "thickness": ft_t,
            "material": str(ft.get("material", "CONC_STR_240")),
            "piles": rel_piles,
            "count": 1,
            "sample_tag": ft.get("tag", "F1"),
        }
    ordered = sorted(groups.values(), key=lambda g: (g["width"] * g["depth"], g["thickness"]))
    for idx, g in enumerate(ordered, start=1):
        g["code"] = f"F{idx}"
    return ordered


def draw_footing_details(ctx: DxfRenderContext) -> None:
    """Render S-501: Footing & Pile Cap Details (Top View + Section) for every unique footing type."""
    u = ctx.unit_scale
    lyr = _ensure_detail_layers(ctx)
    rcfg = _rebar_cfg(ctx)
    items = _group_unique_footings(ctx)
    if not items:
        return

    # Scale-aware text heights (default 1:20 detail sheet)
    title_h = 0.065 * u
    label_h = 0.040 * u
    dim_h = 0.036 * u
    d_ovr = _dim_override(ctx, dim_h)

    cover = float(rcfg["footing_cover_m"]) * u
    lean_t = float(rcfg["lean_conc_m"]) * u
    sand_t = float(rcfg["sand_m"]) * u
    soil_t = float(rcfg["soil_m"]) * u
    embed = float(rcfg["pile_embed_m"]) * u
    stub_w = 0.20 * u
    stub_h = 0.55 * u
    pile_show_h = 0.55 * u

    # Sheet header
    hdr = ctx.msp.add_text(
        "แบบขยายฐานรากและเสาเข็ม (FOOTING & PILE CAP DETAILS)  SCALE 1:20",
        dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": title_h},
    )
    hdr.set_placement((0.0, 2.35 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    cursor_x = 0.0
    for item in items:
        fw = item["width"] * u
        fd = item["depth"] * u
        ft_t = item["thickness"] * u
        code = item["code"]
        piles = item["piles"]
        col_cx = cursor_x + max(fw, 1.0 * u) * 0.5 + 0.35 * u

        # --- 1. TOP VIEW (PLAN) ---
        plan_cy = 1.35 * u
        x0, x1 = col_cx - fw * 0.5, col_cx + fw * 0.5
        y0, y1 = plan_cy - fd * 0.5, plan_cy + fd * 0.5
        # Footing outline
        f_rect = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        ent = ctx.msp.add_lwpolyline(f_rect, close=True, dxfattribs={"layer": lyr["fndn"]})
        attach_xdata(ent, item["sample_tag"], "IfcFooting")
        ctx.record_pts(item["sample_tag"], f_rect)
        # Center axes
        ctx.msp.add_line((x0 - 0.12 * u, plan_cy), (x1 + 0.12 * u, plan_cy), dxfattribs={"layer": lyr["grid"]})
        ctx.msp.add_line((col_cx, y0 - 0.12 * u), (col_cx, y1 + 0.12 * u), dxfattribs={"layer": lyr["grid"]})
        # Rebar grid lines (DB12 @0.15m)
        sp_r = 0.15 * u
        rx = x0 + cover
        while rx <= x1 - cover + 1e-6:
            ctx.msp.add_line((rx, y0 + cover), (rx, y1 - cover), dxfattribs={"layer": lyr["rebr"]})
            rx += sp_r
        ry = y0 + cover
        while ry <= y1 - cover + 1e-6:
            ctx.msp.add_line((x0 + cover, ry), (x1 - cover, ry), dxfattribs={"layer": lyr["rebr"]})
            ry += sp_r
        # Actual pile positions (dashed square on plan)
        for dx_m, dy_m, pw_m, pd_m in piles:
            px, py = col_cx + dx_m * u, plan_cy + dy_m * u
            pw, pd = pw_m * u, pd_m * u
            pr = [(px - pw * 0.5, py - pd * 0.5), (px + pw * 0.5, py - pd * 0.5), (px + pw * 0.5, py + pd * 0.5), (px - pw * 0.5, py + pd * 0.5)]
            pe = ctx.msp.add_lwpolyline(pr, close=True, dxfattribs={"layer": lyr["pile"], "linetype": "DASHED", "ltscale": 0.12 * u})
            attach_xdata(pe, f"{code}-PILE", "IfcPile")
            ctx.msp.add_line((px - pw * 0.35, py - pd * 0.35), (px + pw * 0.35, py + pd * 0.35), dxfattribs={"layer": lyr["pile"]})
            ctx.msp.add_line((px - pw * 0.35, py + pd * 0.35), (px + pw * 0.35, py - pd * 0.35), dxfattribs={"layer": lyr["pile"]})
        # Stub column C1 at center
        sr = [(col_cx - stub_w * 0.5, plan_cy - stub_w * 0.5), (col_cx + stub_w * 0.5, plan_cy - stub_w * 0.5), (col_cx + stub_w * 0.5, plan_cy + stub_w * 0.5), (col_cx - stub_w * 0.5, plan_cy + stub_w * 0.5)]
        ctx.msp.add_lwpolyline(sr, close=True, dxfattribs={"layer": lyr["cols"]})
        # Plan dimensions (W, D, pile spacing)
        ctx.msp.add_linear_dim(base=(x0, y0 - 0.18 * u), p1=(x0, y0), p2=(x1, y0), override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()
        ctx.msp.add_linear_dim(base=(x1 + 0.18 * u, y0), p1=(x1, y0), p2=(x1, y1), angle=90, override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()
        if len(piles) >= 2:
            pys = sorted({round(p[1], 3) for p in piles})
            if len(pys) >= 2:
                ctx.msp.add_linear_dim(
                    base=(x0 - 0.18 * u, plan_cy + pys[0] * u),
                    p1=(x0, plan_cy + pys[0] * u),
                    p2=(x0, plan_cy + pys[-1] * u),
                    angle=90, override=d_ovr, dxfattribs={"layer": lyr["dims"]},
                ).render()
        tp = ctx.msp.add_text(
            f"แปลนฐานราก {code} ({item['count']} ฐาน, เข็ม {len(piles)} ต้น)",
            dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": label_h * 1.15},
        )
        tp.set_placement((col_cx, y1 + 0.18 * u), align=TextEntityAlignment.BOTTOM_CENTER)

        # --- 2. SECTION VIEW (CUT THROUGH PILES) ---
        sec_bot = 0.0
        sec_top = ft_t
        pad_sub = 0.10 * u
        # Footing body
        ctx.msp.add_lwpolyline([(x0, sec_bot), (x1, sec_bot), (x1, sec_top), (x0, sec_top)], close=True, dxfattribs={"layer": lyr["fndn"]})
        # Stub column rising from top of footing
        ctx.msp.add_lwpolyline([(col_cx - stub_w * 0.5, sec_top), (col_cx + stub_w * 0.5, sec_top), (col_cx + stub_w * 0.5, sec_top + stub_h), (col_cx - stub_w * 0.5, sec_top + stub_h)], close=True, dxfattribs={"layer": lyr["cols"]})
        # Rebar: bottom & top mats + vertical hooks
        bot_ry = sec_bot + cover
        top_ry = sec_top - cover
        hook_h = max(0.08 * u, ft_t * 0.35)
        ctx.msp.add_lwpolyline([(x0 + cover, bot_ry + hook_h), (x0 + cover, bot_ry), (x1 - cover, bot_ry), (x1 - cover, bot_ry + hook_h)], close=False, dxfattribs={"layer": lyr["rebr"]})
        ctx.msp.add_lwpolyline([(x0 + cover, top_ry - hook_h), (x0 + cover, top_ry), (x1 - cover, top_ry), (x1 - cover, top_ry - hook_h)], close=False, dxfattribs={"layer": lyr["rebr"]})
        # Cross bar dots along bottom mat
        dx_bar = x0 + cover + 0.04 * u
        while dx_bar < x1 - cover - 0.02 * u:
            ctx.msp.add_circle((dx_bar, bot_ry + 0.015 * u), 0.008 * u, dxfattribs={"layer": lyr["rebr"]})
            ctx.msp.add_circle((dx_bar, top_ry - 0.015 * u), 0.008 * u, dxfattribs={"layer": lyr["rebr"]})
            dx_bar += sp_r
        # Column dowels (L-hooks anchored on bottom mat)
        for sgn in (-1.0, 1.0):
            dx_d = col_cx + sgn * (stub_w * 0.5 - 0.03 * u)
            ctx.msp.add_lwpolyline(
                [(dx_d + sgn * 0.20 * u, bot_ry + 0.02 * u), (dx_d, bot_ry + 0.02 * u), (dx_d, sec_top + stub_h - 0.04 * u)],
                close=False, dxfattribs={"layer": lyr["rebr"]},
            )
        # Subbase layers: lean concrete (5cm), sand cushion (10cm), compacted soil (20cm)
        lx0, lx1 = x0 - pad_sub, x1 + pad_sub
        lean_bot = sec_bot - lean_t
        sand_bot = lean_bot - sand_t
        soil_bot = sand_bot - soil_t
        ctx.msp.add_lwpolyline([(lx0, lean_bot), (lx1, lean_bot), (lx1, sec_bot), (lx0, sec_bot)], close=True, dxfattribs={"layer": lyr["soil"]})
        ctx.msp.add_lwpolyline([(lx0, sand_bot), (lx1, sand_bot), (lx1, lean_bot), (lx0, lean_bot)], close=True, dxfattribs={"layer": lyr["soil"]})
        ctx.msp.add_lwpolyline([(lx0 - 0.08 * u, soil_bot), (lx1 + 0.08 * u, soil_bot), (lx1 + 0.08 * u, sand_bot), (lx0 - 0.08 * u, sand_bot)], close=True, dxfattribs={"layer": lyr["soil"]})
        # Subtle stipple/hatch lines for sand & soil differentiation
        hx = lx0 + 0.06 * u
        while hx < lx1 - 0.04 * u:
            ctx.msp.add_circle((hx, (lean_bot + sand_bot) * 0.5), 0.006 * u, dxfattribs={"layer": lyr["soil"]})
            ctx.msp.add_line((hx - 0.03 * u, soil_bot + 0.04 * u), (hx + 0.03 * u, sand_bot - 0.04 * u), dxfattribs={"layer": lyr["soil"]})
            hx += 0.14 * u
        # Piles rising into footing (only when actual IfcPile elements exist; omit for spread footings)
        sec_piles = sorted({round(p[1] if len(piles) >= 2 and abs(p[1]) > abs(p[0]) else p[0], 3) for p in piles})
        has_piles = len(sec_piles) > 0
        for off_m in sec_piles:
            px = col_cx + off_m * u
            pw = 0.20 * u
            ctx.msp.add_lwpolyline(
                [(px - pw * 0.5, soil_bot - pile_show_h), (px + pw * 0.5, soil_bot - pile_show_h), (px + pw * 0.5, sec_bot + embed), (px - pw * 0.5, sec_bot + embed)],
                close=True, dxfattribs={"layer": lyr["pile"]},
            )
            # Break zig-zag line at bottom of pile
            by = soil_bot - pile_show_h
            ctx.msp.add_lwpolyline(
                [(px - pw * 0.6, by), (px - pw * 0.1, by + 0.03 * u), (px + pw * 0.1, by - 0.03 * u), (px + pw * 0.6, by)],
                close=False, dxfattribs={"layer": lyr["pile"]},
            )
        # Section height dim
        ctx.msp.add_linear_dim(base=(x0 - 0.22 * u, sec_bot), p1=(x0, sec_bot), p2=(x0, sec_top), angle=90, override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()

        # Leader callouts on right side of section
        ldr_x = lx1 + 0.28 * u
        _add_leader(ctx, (col_cx + stub_w * 0.5, sec_top + stub_h * 0.65), (ldr_x - 0.08 * u, sec_top + stub_h * 0.65), (ldr_x, sec_top + stub_h * 0.65), f"เสาตอม่อ C1\\P{rcfg['dowel_bar']}", lyr["text"], label_h * 0.85)
        _add_leader(ctx, (x1 - 0.15 * u, bot_ry), (ldr_x - 0.08 * u, sec_top - 0.04 * u), (ldr_x, sec_top - 0.04 * u), f"เหล็กตะแกรง {rcfg['footing_bar']}", lyr["text"], label_h * 0.85)
        _add_leader(ctx, (lx1, (sec_bot + lean_bot) * 0.5), (ldr_x - 0.08 * u, lean_bot + 0.06 * u), (ldr_x, lean_bot + 0.06 * u), f"คอนกรีตหยาบ หนา {rcfg['lean_conc_m']:.2f}m", lyr["text"], label_h * 0.82)
        _add_leader(ctx, (lx1, (lean_bot + sand_bot) * 0.5), (ldr_x - 0.08 * u, sand_bot - 0.04 * u), (ldr_x, sand_bot - 0.04 * u), f"ทรายหยาบบดอัด หนา {rcfg['sand_m']:.2f}m", lyr["text"], label_h * 0.82)
        _add_leader(ctx, (lx1 + 0.08 * u, (sand_bot + soil_bot) * 0.5), (ldr_x - 0.08 * u, soil_bot - 0.10 * u), (ldr_x, soil_bot - 0.10 * u), "ดินถมบดอัดแน่น / ดินเดิม", lyr["text"], label_h * 0.82)
        if has_piles:
            _add_leader(ctx, (col_cx + sec_piles[-1] * u + 0.10 * u, soil_bot - 0.30 * u), (ldr_x - 0.08 * u, soil_bot - 0.32 * u), (ldr_x, soil_bot - 0.32 * u), f"เสาเข็ม ค.ส.ล. 0.20x0.20m\\Pฝังในฐานราก {rcfg['pile_embed_m']:.2f}m", lyr["text"], label_h * 0.82)

        cap_y = (soil_bot - pile_show_h - 0.18 * u) if has_piles else (soil_bot - 0.22 * u)
        ts = ctx.msp.add_text(
            f"รูปตัดฐานราก {code}  ({item['width']:.2f}x{item['depth']:.2f}x{item['thickness']:.2f} m)" + ("" if has_piles else " [ฐานแผ่]"),
            dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": label_h * 1.15},
        )
        ts.set_placement((col_cx, cap_y), align=TextEntityAlignment.TOP_CENTER)

        cursor_x = ldr_x + 1.55 * u


def draw_column_details(ctx: DxfRenderContext) -> None:
    """Render S-502: Column Cross-Section Details for every unique column section in the model."""
    u = ctx.unit_scale
    lyr = _ensure_detail_layers(ctx)
    rcfg = _rebar_cfg(ctx)
    cols = [
        c for c in (ctx.resolved.get("columns", []) or [])
        if "WOOD" not in str(c.get("material", "")).upper() and "POLE-ELEC" not in str(c.get("tag", "")).upper()
    ]
    uniq: Dict[Tuple[int, int, str], Dict[str, Any]] = {}
    for c in cols:
        cw, cd = float(c.get("width", 0.2)), float(c.get("depth", 0.2))
        mat = str(c.get("material", "CONC_STR_240"))
        k = (int(round(cw * 1000)), int(round(cd * 1000)), mat)
        if k in uniq:
            uniq[k]["count"] += 1
        else:
            uniq[k] = {"width": cw, "depth": cd, "material": mat, "count": 1, "sample_tag": c.get("tag", "C1")}
    items = sorted(uniq.values(), key=lambda x: (x["material"], x["width"] * x["depth"]))
    if not items:
        return

    title_h, label_h, dim_h = 0.055 * u, 0.036 * u, 0.032 * u
    d_ovr = _dim_override(ctx, dim_h)
    cover = float(rcfg["col_cover_m"]) * u
    draw_scale = 2.0  # exaggerate section 2x in model space so bars read cleanly alongside dimensions

    hdr = ctx.msp.add_text(
        "แบบขยายหน้าตัดเสา (COLUMN DETAILS & SCHEDULE)  SCALE 1:20",
        dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": title_h},
    )
    hdr.set_placement((0.0, 1.05 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    cursor_x = 0.45 * u
    for idx, item in enumerate(items, start=1):
        mat_u = item["material"].upper()
        is_steel = "STEEL" in mat_u
        code = f"SC{idx}" if is_steel else f"C{idx}"
        bw = item["width"] * u * draw_scale
        bd = item["depth"] * u * draw_scale
        cx, cy = cursor_x, 0.45 * u
        x0, x1, y0, y1 = cx - bw * 0.5, cx + bw * 0.5, cy - bd * 0.5, cy + bd * 0.5

        ent = ctx.msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": lyr["cols"]})
        attach_xdata(ent, item["sample_tag"], "IfcColumn")
        ctx.record_pts(item["sample_tag"], [(x0, y0), (x1, y1)])

        if is_steel:
            t_st = 0.015 * u * draw_scale
            ctx.msp.add_lwpolyline([(x0 + t_st, y0 + t_st), (x1 - t_st, y0 + t_st), (x1 - t_st, y1 - t_st), (x0 + t_st, y1 - t_st)], close=True, dxfattribs={"layer": lyr["cols"]})
            spec_txt = f"เหล็กกล่อง {int(round(item['width']*1000))}x{int(round(item['depth']*1000))}mm\\P({item['material']}, {item['count']} ต้น)"
        else:
            cv = cover * draw_scale
            ctx.msp.add_lwpolyline([(x0 + cv, y0 + cv), (x1 - cv, y0 + cv), (x1 - cv, y1 - cv), (x0 + cv, y1 - cv)], close=True, dxfattribs={"layer": lyr["rebr"]})
            # 135° stirrup hook at top-right corner
            ctx.msp.add_line((x1 - cv, y1 - cv), (x1 - cv - 0.04 * u, y1 - cv - 0.04 * u), dxfattribs={"layer": lyr["rebr"]})
            # 4 corner main rebars
            br = 0.016 * u
            for bx, by in ((x0 + cv + br, y0 + cv + br), (x1 - cv - br, y0 + cv + br), (x1 - cv - br, y1 - cv - br), (x0 + cv + br, y1 - cv - br)):
                ctx.msp.add_circle((bx, by), br, dxfattribs={"layer": lyr["rebr"]})
            spec_txt = f"เหล็กยืน {rcfg['col_main_bar']}\\Pปลอก {rcfg['col_stirrup']}\\P({item['material']}, {item['count']} ต้น)"

        # Display real width x depth label (unscaled numbers!)
        d_txt = f"{item['width']:.2f} x {item['depth']:.2f} m"
        dt = ctx.msp.add_text(d_txt, dxfattribs={"layer": lyr["dims"], "style": ctx.ts_name, "height": dim_h})
        dt.set_placement((cx, y0 - 0.08 * u), align=TextEntityAlignment.TOP_CENTER)

        mt = ctx.msp.add_mtext(
            f"{code}\\P{spec_txt}",
            dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "char_height": label_h * 0.90, "width": 1.2 * u},
        )
        mt.set_location((cx, y0 - 0.17 * u), attachment_point=2)
        cursor_x += max(bw, 0.95 * u) + 0.55 * u


def draw_beam_details(ctx: DxfRenderContext) -> None:
    """Render S-503: Beam Cross-Section Details for every unique structural beam section in the model."""
    u = ctx.unit_scale
    lyr = _ensure_detail_layers(ctx)
    rcfg = _rebar_cfg(ctx)
    beams = [b for b in (ctx.resolved.get("beams", []) or []) if "CURB" not in str(b.get("tag", "")).upper()]
    uniq: Dict[Tuple[int, int, str], Dict[str, Any]] = {}
    for b in beams:
        bw, bd = float(b.get("width", 0.2)), float(b.get("depth", 0.4))
        mat = str(b.get("material", "CONC_STR_240"))
        k = (int(round(bw * 1000)), int(round(bd * 1000)), mat)
        if k in uniq:
            uniq[k]["count"] += 1
        else:
            uniq[k] = {"width": bw, "depth": bd, "material": mat, "count": 1, "sample_tag": b.get("tag", "B1")}
    items = sorted(uniq.values(), key=lambda x: (x["material"], x["width"] * x["depth"]))
    if not items:
        return

    title_h, label_h, dim_h = 0.055 * u, 0.036 * u, 0.032 * u
    cover = float(rcfg["beam_cover_m"]) * u
    draw_scale = 1.8

    hdr = ctx.msp.add_text(
        "แบบขยายหน้าตัดคาน (BEAM DETAILS & SCHEDULE)  SCALE 1:20",
        dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": title_h},
    )
    hdr.set_placement((0.0, 1.25 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    cursor_x = 0.45 * u
    for idx, item in enumerate(items, start=1):
        mat_u = item["material"].upper()
        is_steel = "STEEL" in mat_u
        code = f"SB{idx}" if is_steel else f"B{idx}"
        bw = item["width"] * u * draw_scale
        bd = item["depth"] * u * draw_scale
        cx, cy = cursor_x, 0.58 * u
        x0, x1, y0, y1 = cx - bw * 0.5, cx + bw * 0.5, cy - bd * 0.5, cy + bd * 0.5

        ent = ctx.msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": lyr["beam"]})
        attach_xdata(ent, item["sample_tag"], "IfcBeam")
        ctx.record_pts(item["sample_tag"], [(x0, y0), (x1, y1)])

        if is_steel:
            tf = max(0.014 * u * draw_scale, bd * 0.08)
            tw = max(0.010 * u * draw_scale, bw * 0.08)
            # Draw steel H/I flange & web outline inside bounding box
            ctx.msp.add_lwpolyline(
                [
                    (x0, y0), (x1, y0), (x1, y0 + tf), (cx + tw * 0.5, y0 + tf),
                    (cx + tw * 0.5, y1 - tf), (x1, y1 - tf), (x1, y1), (x0, y1),
                    (x0, y1 - tf), (cx - tw * 0.5, y1 - tf), (cx - tw * 0.5, y0 + tf), (x0, y0 + tf),
                ],
                close=True, dxfattribs={"layer": lyr["beam"]},
            )
            spec_txt = f"เหล็กรูปพรรณ {int(round(item['width']*1000))}x{int(round(item['depth']*1000))}mm\\P({item['material']}, {item['count']} ท่อน)"
        else:
            cv = cover * draw_scale
            ctx.msp.add_lwpolyline([(x0 + cv, y0 + cv), (x1 - cv, y0 + cv), (x1 - cv, y1 - cv), (x0 + cv, y1 - cv)], close=True, dxfattribs={"layer": lyr["rebr"]})
            ctx.msp.add_line((x1 - cv, y1 - cv), (x1 - cv - 0.04 * u, y1 - cv - 0.04 * u), dxfattribs={"layer": lyr["rebr"]})
            br = 0.015 * u
            # Top bars (2)
            for bx in (x0 + cv + br, x1 - cv - br):
                ctx.msp.add_circle((bx, y1 - cv - br), br, dxfattribs={"layer": lyr["rebr"]})
            # Bottom bars (3)
            for bx in (x0 + cv + br, cx, x1 - cv - br):
                ctx.msp.add_circle((bx, y0 + cv + br), br, dxfattribs={"layer": lyr["rebr"]})
            spec_txt = f"บน: {rcfg['beam_top_bar']}\\Pล่าง: {rcfg['beam_bot_bar']}\\Pปลอก: {rcfg['beam_stirrup']}\\P({item['material']}, {item['count']} ท่อน)"

        dt = ctx.msp.add_text(
            f"{item['width']:.2f} x {item['depth']:.2f} m",
            dxfattribs={"layer": lyr["dims"], "style": ctx.ts_name, "height": dim_h},
        )
        dt.set_placement((cx, y0 - 0.08 * u), align=TextEntityAlignment.TOP_CENTER)

        mt = ctx.msp.add_mtext(
            f"{code}\\P{spec_txt}",
            dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "char_height": label_h * 0.90, "width": 1.3 * u},
        )
        mt.set_location((cx, y0 - 0.17 * u), attachment_point=2)
        cursor_x += max(bw, 1.05 * u) + 0.55 * u
