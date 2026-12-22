"""Enlarged Stair & Railing Details (A-402) and Structural Stair Details (S-505).

- A-402: Architectural enlarged stair plan (1:25) + Section A-A reusing
         `draw_stair_elevation` and `draw_railing_elevation` from `elevation_components.py`.
- S-505: RC Structural stair section (1:25) with waist slab, top/bottom beams,
         main rebar, temperature/distribution bars, and landing slab rebar
         matching the S-501..S-503 detailing style.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.annotative import AnnotativeScaleSpec
from debim.draw.dxf_renderers.elevation_components import (
    draw_railing_elevation,
    draw_sloped_railing_elevation,
    draw_stair_elevation,
    rect_pts,
    safe_wipeout,
)
from debim.draw.dxf_renderers.helpers import DxfRenderContext, attach_xdata

logger = logging.getLogger("debim.dxf")


def _extract_stair_spec(ctx: DxfRenderContext) -> Dict[str, Any]:
    """Derive generic parametric stair geometry from IR stairs/storeys/railings and style config."""
    scfg = ctx.cfg.get("stair_details") if isinstance(ctx.cfg.get("stair_details"), dict) else {}
    stairs = list(ctx.resolved.get("stairs", []) or [])
    if not stairs:
        logger.warning(
            "WARN [W_NO_STAIR_FOUND] Sheet %s: No IfcStair found in model; using default stair template. "
            "Hint: Add an IfcStair element or customize stair_details.* in dxf_style_v2.yaml.",
            ctx.sheet or "A-402",
        )
    storeys = sorted(
        (s for s in (ctx.resolved.get("storeys", []) or []) if isinstance(s, dict)),
        key=lambda s: float(s.get("elevation", 0.0) or 0.0),
    )
    railings = list(ctx.resolved.get("railings", []) or [])

    default_rise = float(scfg.get("default_rise_m", 3.0))
    if len(storeys) >= 2:
        non_gnd = [s for s in storeys if str(s.get("id", "")).lower() not in ("ground", "gnd", "subgrade", "foundation")]
        if len(non_gnd) >= 2:
            delta = float(non_gnd[1].get("elevation", 3.0) or 3.0) - float(non_gnd[0].get("elevation", 0.0) or 0.0)
            if delta > 1.5:
                default_rise = delta
        elif storeys[0].get("height"):
            default_rise = float(storeys[0]["height"])

    st = stairs[0] if stairs else {}
    tag = str(st.get("tag") or "ST-1")
    width = float(st.get("width") or scfg.get("default_width_m", 1.0))
    rise_total = float(st.get("height") or st.get("rise") or default_rise)
    if rise_total < 1.2:
        rise_total = default_rise

    target_riser = float(scfg.get("default_riser_m", 0.175))
    n_risers = int(st.get("risers") or st.get("steps") or st.get("n_risers") or round(rise_total / max(0.10, target_riser)))
    n_risers = max(6, n_risers)
    riser_h = rise_total / n_risers
    tread_d = float(st.get("tread") or st.get("tread_depth") or scfg.get("default_tread_m", 0.28))
    waist_t = float(st.get("waist_thickness") or scfg.get("default_waist_m", 0.15))
    landing_d = float(st.get("landing_depth") or max(width, float(scfg.get("default_landing_m", 1.0))))

    rail_h = float(scfg.get("default_railing_h_m", 0.90))
    if railings:
        rail_h = float(railings[0].get("height") or rail_h)

    split_landing = n_risers >= int(scfg.get("split_landing_min_risers", 12))
    n_f1 = n_risers // 2 if split_landing else n_risers
    n_f2 = n_risers - n_f1 if split_landing else 0

    return {
        "tag": tag,
        "width": width,
        "rise_total": rise_total,
        "n_risers": n_risers,
        "n_f1": n_f1,
        "n_f2": n_f2,
        "riser_h": riser_h,
        "tread_d": tread_d,
        "waist_t": waist_t,
        "landing_d": landing_d,
        "railing_h": rail_h,
        "split_landing": split_landing,
        "main_bar": str(scfg.get("main_bar", "DB12 @0.15m")),
        "dist_bar": str(scfg.get("dist_bar", "RB9 @0.20m")),
        "step_bar": str(scfg.get("step_bar", "RB9 @0.20m")),
        "landing_bar": str(scfg.get("landing_bar", "DB12 @0.15m (บน/ล่าง)")),
        "support_beam_label": str(scfg.get("support_beam_label", "0.25x0.45m (4-DB12, RB6@0.15)")),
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
    width_m: float = 2.6,
) -> None:
    u = ctx.unit_scale
    ctx.msp.add_circle(target, 0.015 * u, dxfattribs={"layer": layer})
    ctx.msp.add_lwpolyline([target, knee, end], close=False, dxfattribs={"layer": layer})
    mt = ctx.msp.add_mtext(
        label,
        dxfattribs={"layer": layer, "style": ctx.ts_name, "char_height": ch_h, "width": width_m * u},
    )
    pad = -0.05 * u if align_right else 0.05 * u
    mt.set_location((end[0] + pad, end[1]), attachment_point=6 if align_right else 4)


def draw_stair_arch_details(ctx: DxfRenderContext) -> None:
    """Render A-402: Enlarged Architectural Stair Plan (1:25) & Section A-A."""
    u = ctx.unit_scale
    msp = ctx.msp
    scale_den = ctx.effective_scale_den or 25.0
    spec = AnnotativeScaleSpec.from_scale(scale_den, unit_scale=u, default_den=25.0)
    st = _extract_stair_spec(ctx)

    stair_layer = ctx.layer_map.get("stair", "A-STAIR")
    rail_layer = ctx.layer_map.get("railing", "A-RAIL")
    fine_layer = ctx.layer_map.get("elev_fine", "A-ELEV-FINE")
    wall_layer = ctx.layer_map.get("wall_cut", "A-WALL")
    txt_layer = ctx.layer_map.get("room_label", "A-ANNO-TEXT")
    dim_layer = ctx.layer_map.get("dimension", "A-ANNO-DIMS")
    for lyr, color, lw in (
        (stair_layer, 7, 25),
        (rail_layer, 4, 18),
        (fine_layer, 8, 15),
        (wall_layer, 7, 35),
        (txt_layer, 2, 18),
        (dim_layer, 6, 18),
    ):
        if lyr not in ctx.doc.layers:
            ctx.doc.layers.add(lyr, color=color, lineweight=lw)

    h_title = spec.text_height("title", 3.8)
    h_sub = spec.text_height("header", 2.4)
    h_txt = spec.text_height("note", 1.75)
    d_ovr = spec.dim_override(ctx.ts_name, ctx.dimdec, paper_mm=1.7)

    w = st["width"] * u
    td = st["tread_d"] * u
    ld = st["landing_d"] * u
    rh = st["riser_h"] * u
    rise_t = st["rise_total"] * u
    waist_t = st["waist_t"] * u
    rail_h = st["railing_h"] * u
    n1 = st["n_f1"]
    n2 = st["n_f2"]
    n_treads_1 = max(1, n1 - 1)
    run1 = n_treads_1 * td
    gap = 0.12 * u

    # Main title
    t_main = msp.add_text(
        f"แบบขยายบันไดและราวกันตก (ENLARGED STAIR & RAILING DETAILS — {st['tag']})",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_title},
    )
    t_main.set_placement((0.0, 4.35 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    # --- 1. LEFT: ENLARGED STAIR PLAN (1:25) ---
    px0, py0 = 0.0, 0.4 * u
    tot_plan_w = run1 + ld
    tot_plan_h = (2.0 * w + gap) if st["split_landing"] else w

    # Bounding outline & enclosure walls
    pl_out = msp.add_lwpolyline(
        rect_pts(px0 - 0.15 * u, py0 - 0.15 * u, px0 + tot_plan_w + 0.15 * u, py0 + tot_plan_h + 0.15 * u),
        close=True,
        dxfattribs={"layer": wall_layer},
    )
    attach_xdata(pl_out, st["tag"], "IfcStair")
    msp.add_lwpolyline(rect_pts(px0, py0, px0 + tot_plan_w, py0 + tot_plan_h), close=True, dxfattribs={"layer": stair_layer})

    # Flight 1 treads (bottom lane, going right -> landing)
    for i in range(n_treads_1 + 1):
        tx = px0 + i * td
        msp.add_line((tx, py0), (tx, py0 + w), dxfattribs={"layer": stair_layer})
        if i < n_treads_1:
            tnum = msp.add_text(str(i + 1), dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.72})
            tnum.set_placement((tx + td * 0.5, py0 + w * 0.22), align=TextEntityAlignment.MIDDLE_CENTER)

    # UP arrow along Flight 1 centerline
    cy1 = py0 + w * 0.52
    msp.add_line((px0 + td * 0.3, cy1), (px0 + run1 - td * 0.2, cy1), dxfattribs={"layer": fine_layer})
    ax_end = px0 + run1 - td * 0.2
    msp.add_lwpolyline(
        [(ax_end - 0.18 * u, cy1 + 0.10 * u), (ax_end, cy1), (ax_end - 0.18 * u, cy1 - 0.10 * u)],
        close=False, dxfattribs={"layer": fine_layer},
    )
    t_up = msp.add_text("UP / ขึ้น", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.8})
    t_up.set_placement((px0 + td * 0.4, cy1 + 0.14 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    # Flight 2 treads (top lane, returning left from landing) if split U-stair
    if st["split_landing"] and n2 > 0:
        fy2 = py0 + w + gap
        # Railing line along stairwell gap
        msp.add_line((px0, py0 + w), (px0 + run1, py0 + w), dxfattribs={"layer": rail_layer})
        msp.add_line((px0, fy2), (px0 + run1, fy2), dxfattribs={"layer": rail_layer})
        n_treads_2 = max(1, n2 - 1)
        for i in range(n_treads_2 + 1):
            tx = px0 + run1 - i * td
            if tx >= px0 - 1e-4:
                msp.add_line((tx, fy2), (tx, fy2 + w), dxfattribs={"layer": stair_layer})
                if i < n_treads_2:
                    tnum = msp.add_text(str(n1 + i + 1), dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.72})
                    tnum.set_placement((tx - td * 0.5, fy2 + w * 0.78), align=TextEntityAlignment.MIDDLE_CENTER)
        t_land = msp.add_text("ชานพัก", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.85})
        t_land.set_placement((px0 + run1 + ld * 0.5, py0 + tot_plan_h * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)

    # Section cut indicator A-A through Flight 1
    msp.add_line(
        (px0 - 0.35 * u, py0 + w * 0.5),
        (px0 + tot_plan_w + 0.35 * u, py0 + w * 0.5),
        dxfattribs={"layer": fine_layer, "linetype": "CENTER"},
    )
    for sx in (px0 - 0.48 * u, px0 + tot_plan_w + 0.48 * u):
        msp.add_circle((sx, py0 + w * 0.5), 0.16 * u, dxfattribs={"layer": txt_layer})
        ta = msp.add_text("A", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt * 0.9})
        ta.set_placement((sx, py0 + w * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)

    # Plan dimensions
    msp.add_linear_dim(base=(px0, py0 - 0.45 * u), p1=(px0, py0), p2=(px0 + run1, py0), override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    msp.add_linear_dim(base=(px0 + run1, py0 - 0.45 * u), p1=(px0 + run1, py0), p2=(px0 + tot_plan_w, py0), override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    msp.add_linear_dim(base=(px0 - 0.45 * u, py0), p1=(px0, py0), p2=(px0, py0 + w), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()

    tp_lbl = msp.add_text("แปลนขยายบันได (1:25)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_sub})
    tp_lbl.set_placement((px0 + tot_plan_w * 0.5, py0 - 0.95 * u), align=TextEntityAlignment.TOP_CENTER)

    # --- 2. RIGHT: SECTION A-A (REUSING draw_stair_elevation & draw_railing_elevation) ---
    sx0 = px0 + tot_plan_w + 1.8 * u
    sz0 = 0.0
    z_mid = n1 * rh
    draw_stair_elevation(
        ctx, sx0, sz0, sx0 + run1, z_mid,
        n_risers=n1, waist_thickness=waist_t, layer=stair_layer, tag=st["tag"],
    )
    # Landing slab
    msp.add_lwpolyline(
        rect_pts(sx0 + run1, z_mid - waist_t, sx0 + run1 + ld, z_mid),
        close=True, dxfattribs={"layer": stair_layer},
    )
    # Floor & landing datum lines
    msp.add_line((sx0 - 0.4 * u, sz0), (sx0 + run1 + ld + 0.4 * u, sz0), dxfattribs={"layer": fine_layer, "linetype": "CENTER"})
    msp.add_line((sx0 + run1 - 0.2 * u, z_mid), (sx0 + run1 + ld + 0.4 * u, z_mid), dxfattribs={"layer": fine_layer, "linetype": "CENTER"})

    # Landing railing using reusable component
    draw_railing_elevation(
        ctx, sx0 + run1, sx0 + run1 + ld, z_mid, rail_h,
        layer=rail_layer, fine_layer=fine_layer, tag=f"{st['tag']}-RAIL",
    )
    # Full sloped railing elevation along Flight 1 (handrail, mid-rails, posts, balusters)
    draw_sloped_railing_elevation(
        ctx, sx0, sz0, sx0 + run1, z_mid, rail_h,
        layer=rail_layer, fine_layer=fine_layer, tag=f"{st['tag']}-RAIL-F1",
    )

    # Upper flight rising back left (with sloped railing) if split_landing
    if st["split_landing"] and n2 > 0:
        draw_stair_elevation(
            ctx, sx0 + run1, z_mid, sx0, rise_t,
            n_risers=n2, waist_thickness=waist_t, layer=fine_layer,
        )
        draw_sloped_railing_elevation(
            ctx, sx0 + run1, z_mid, sx0, rise_t, rail_h,
            layer=rail_layer, fine_layer=fine_layer,
        )
        draw_railing_elevation(
            ctx, sx0, sx0 + 0.9 * u, rise_t, rail_h,
            layer=rail_layer, fine_layer=fine_layer,
        )

    # Section dimensions
    sec_r = sx0 + run1 + ld
    msp.add_linear_dim(base=(sec_r + 0.45 * u, sz0), p1=(sec_r, sz0), p2=(sec_r, z_mid), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    if st["split_landing"] and n2 > 0:
        msp.add_linear_dim(base=(sec_r + 0.95 * u, sz0), p1=(sec_r, sz0), p2=(sec_r, rise_t), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()
    # Railing height dim on landing
    msp.add_linear_dim(base=(sx0 + run1 + ld * 0.5, z_mid), p1=(sec_r, z_mid), p2=(sec_r, z_mid + rail_h), angle=90, override=d_ovr, dxfattribs={"layer": dim_layer}).render()

    ts_lbl = msp.add_text("รูปตัดบันได A-A (1:25)", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_sub})
    ts_lbl.set_placement((sx0 + (run1 + ld) * 0.5, -0.95 * u), align=TextEntityAlignment.TOP_CENTER)

    # Summary schedule note box placed cleanly below BOTH plan & section titles
    info_lines = [
        f"จำนวนขั้นทั้งหมด: {st['n_risers']} ขั้น (ช่วง 1: {n1}, ช่วง 2: {n2})" if st["split_landing"] else f"จำนวนขั้นทั้งหมด: {st['n_risers']} ขั้น",
        f"ลูกตั้ง (Riser): {st['riser_h'] * 100:.1f} cm  |  ลูกนอน (Tread): {st['tread_d'] * 100:.1f} cm",
        f"ความกว้างบันได: {st['width']:.2f} m  |  ชานพัก: {st['landing_d']:.2f} m",
        f"ความสูงราวกันตก: {st['railing_h']:.2f} m  |  ความสูงชั้น: {st['rise_total']:.2f} m",
    ]
    ny = -2.45 * u
    for idx, line in enumerate(info_lines):
        tl = msp.add_text(line, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_txt})
        tl.set_placement((px0, ny + (len(info_lines) - 1 - idx) * h_txt * 1.6), align=TextEntityAlignment.BOTTOM_LEFT)

    ctx.record_pts(f"A-402-{st['tag']}", [(px0 - 0.8 * u, ny - 0.35 * u), (sec_r + 1.4 * u, max(rise_t + rail_h + 0.6 * u, 4.9 * u))])


def draw_stair_struct_details(ctx: DxfRenderContext) -> None:
    """Render S-505: Structural RC Stair Section (waist slab, top/bottom beams, rebar)."""
    u = ctx.unit_scale
    msp = ctx.msp
    scale_den = ctx.effective_scale_den or 25.0
    spec = AnnotativeScaleSpec.from_scale(scale_den, unit_scale=u, default_den=25.0)
    st = _extract_stair_spec(ctx)

    # Match S-501..S-503 layer naming
    lyr_specs = {
        "strs": ("S-STRS", 7, "CONTINUOUS", 35),
        "beam": ("S-BEAM", 3, "CONTINUOUS", 35),
        "rebr": ("S-REBR", 1, "CONTINUOUS", 25),
        "text": ("S-ANNO-TEXT", 2, "CONTINUOUS", 18),
        "dims": ("S-ANNO-DIMS", 6, "CONTINUOUS", 18),
    }
    lyr: Dict[str, str] = {}
    for role, (name, color, lt, lw) in lyr_specs.items():
        if name not in ctx.doc.layers:
            ctx.doc.layers.add(name, color=color, linetype=lt, lineweight=lw)
        lyr[role] = name

    h_title = spec.text_height("title", 3.8)
    h_txt = spec.text_height("note", 1.75)
    d_ovr = spec.dim_override(ctx.ts_name, ctx.dimdec, paper_mm=1.7)

    # Single representative flight structural section
    n_steps = max(6, st["n_f1"])
    td = st["tread_d"] * u
    rh = st["riser_h"] * u
    run = n_steps * td
    rise = n_steps * rh
    wt = st["waist_t"] * u
    ld = st["landing_d"] * u
    bw, bd = 0.25 * u, 0.45 * u
    cover = 0.025 * u

    t_main = msp.add_text(
        f"แบบขยายโครงสร้างบันได ค.ส.ล. ({st['tag']} — STRUCTURAL STAIR DETAILS)",
        dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": h_title},
    )
    t_main.set_placement((0.0, rise + 1.25 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    # Concrete profile: stepped treads/risers + sloped waist slab + landing slab
    draw_stair_elevation(
        ctx, 0.0, 0.0, run, rise,
        n_risers=n_steps, waist_thickness=wt, layer=lyr["strs"], tag=st["tag"],
    )
    # Landing slab extending from top of flight
    msp.add_lwpolyline(
        rect_pts(run, rise - wt, run + ld, rise),
        close=True, dxfattribs={"layer": lyr["strs"]},
    )

    # Bottom starter beam & Top support beam with stirrups + corner main bars
    bot_beam = rect_pts(-bw * 0.5, -bd, bw * 0.5, 0.0)
    top_beam = rect_pts(run + ld - bw * 0.5, rise - bd, run + ld + bw * 0.5, rise)
    for beam_pts, btag in ((bot_beam, "B-ST-BOT"), (top_beam, "B-ST-TOP")):
        safe_wipeout(msp, beam_pts, lyr["beam"])
        pb = msp.add_lwpolyline(beam_pts, close=True, dxfattribs={"layer": lyr["beam"]})
        attach_xdata(pb, btag, "IfcBeam")
        bx0, by0 = beam_pts[0]
        bx1, by1 = beam_pts[2]
        # Stirrup loop
        msp.add_lwpolyline(rect_pts(bx0 + cover, by0 + cover, bx1 - cover, by1 - cover), close=True, dxfattribs={"layer": lyr["rebr"]})
        # Main longitudinal bar dots (2 top, 3 bottom)
        for fx in (0.22, 0.78):
            msp.add_circle((bx0 + (bx1 - bx0) * fx, by1 - cover - 0.015 * u), 0.012 * u, dxfattribs={"layer": lyr["rebr"]})
        for fx in (0.20, 0.50, 0.80):
            msp.add_circle((bx0 + (bx1 - bx0) * fx, by0 + cover + 0.015 * u), 0.012 * u, dxfattribs={"layer": lyr["rebr"]})

    # Bottom & top main longitudinal rebar in waist slab + landing slab
    ang = math.atan2(rise, run)
    nx, ny = -math.sin(ang), math.cos(ang)
    land_bot_z = rise - wt + cover
    land_top_z = rise - cover
    beam_anchor_x = run + ld + bw * 0.32
    hook_len = 0.14 * u

    # Bottom main steel (anchored cleanly into bottom beam -> sloping up -> across landing bottom -> upward hook inside top beam)
    p_bot_start = (-bw * 0.32, -cover)
    p_bot_1 = (0.0, -wt + cover)
    p_bot_2 = (run, land_bot_z)
    bot_hook_top = min(land_bot_z + hook_len, land_top_z)
    msp.add_lwpolyline(
        [p_bot_start, p_bot_1, p_bot_2, (beam_anchor_x, land_bot_z), (beam_anchor_x, bot_hook_top)],
        close=False, dxfattribs={"layer": lyr["rebr"]},
    )

    # Top main steel running straight horizontally inside top step & landing top -> 90° downward hook inside top beam
    msp.add_lwpolyline(
        [
            (run - td + cover, land_top_z),
            (beam_anchor_x, land_top_z),
            (beam_anchor_x, max(land_top_z - hook_len, land_bot_z)),
        ],
        close=False, dxfattribs={"layer": lyr["rebr"]},
    )

    # Distribution / temperature bar dots along waist slab (RB9 @0.20m)
    slope_len = math.hypot(run, rise)
    n_dots = max(4, int(slope_len / (0.22 * u)))
    for i in range(1, n_dots):
        frac = i / n_dots
        bx = run * frac - nx * (wt - cover * 1.6)
        by = rise * frac - ny * (wt - cover * 1.6)
        msp.add_circle((bx, by), 0.011 * u, dxfattribs={"layer": lyr["rebr"]})

    # Stepped nosing / riser-tread rebar following the stair step profile (anchored into bottom beam)
    step_rebar_pts: List[Tuple[float, float]] = [(cover, -hook_len)]
    for i in range(n_steps):
        sx = i * td
        sz = i * rh
        r_x = sx + cover
        r_z_bot = sz + cover
        r_z_top = sz + rh - cover
        t_x_end = sx + td - cover
        step_rebar_pts.append((r_x, r_z_bot))
        step_rebar_pts.append((r_x, r_z_top))
        step_rebar_pts.append((t_x_end, r_z_top))
        # Nosing cross-bar dot at top corner of each step
        msp.add_circle((r_x + 0.016 * u, r_z_top - 0.016 * u), 0.010 * u, dxfattribs={"layer": lyr["rebr"]})
    if step_rebar_pts:
        msp.add_lwpolyline(step_rebar_pts, close=False, dxfattribs={"layer": lyr["rebr"]})

    # Landing distribution dots (both bottom & top mats)
    lx = run + 0.15 * u
    while lx < run + ld - 0.10 * u:
        msp.add_circle((lx, land_bot_z + 0.015 * u), 0.011 * u, dxfattribs={"layer": lyr["rebr"]})
        msp.add_circle((lx, land_top_z - 0.015 * u), 0.011 * u, dxfattribs={"layer": lyr["rebr"]})
        lx += 0.20 * u

    # Dimensions: run, landing, rise, waist thickness
    msp.add_linear_dim(base=(0.0, -0.82 * u), p1=(0.0, -bd), p2=(run, 0.0), override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()
    msp.add_linear_dim(base=(run, -0.82 * u), p1=(run, rise - wt), p2=(run + ld, rise - wt), override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()
    msp.add_linear_dim(base=(run + ld + 0.65 * u, 0.0), p1=(0.0, 0.0), p2=(run + ld, rise), angle=90, override=d_ovr, dxfattribs={"layer": lyr["dims"]}).render()

    # Leaders matching S-501..S-503 detailing style (positioned clear of dims & caption)
    _add_leader(
        ctx,
        (run * 0.50, rise * 0.50 - wt + cover),
        (run * 0.50 + 0.45 * u, rise * 0.50 - 0.45 * u),
        (run + ld + 1.15 * u, rise * 0.50 - 0.45 * u),
        f"เหล็กหลัก {st['main_bar']}\\Pความหนาเอวบันได t = {st['waist_t']:.2f} m",
        lyr["text"], h_txt, width_m=2.8,
    )
    _add_leader(
        ctx,
        (run * 0.32, rise * 0.32 - wt * 0.5),
        (run * 0.32 - 0.35 * u, rise * 0.32 + 1.15 * u),
        (run * 0.32 - 1.05 * u, rise * 0.32 + 1.15 * u),
        f"เหล็กกันร้าว/กระจายแรง\\P{st['dist_bar']}",
        lyr["text"], h_txt, align_right=True, width_m=2.6,
    )
    _add_leader(
        ctx,
        (td * 2.0 + cover, rh * 3.0 - cover),
        (td * 2.0 - 0.35 * u, rh * 3.0 + 0.32 * u),
        (td * 2.0 - 1.15 * u, rh * 3.0 + 0.32 * u),
        f"เหล็กเสริมลูกขั้น/จมูกบันได\\P{st['step_bar']}",
        lyr["text"], h_txt, align_right=True, width_m=2.6,
    )
    _add_leader(
        ctx,
        (run + ld * 0.55, land_top_z),
        (run + ld * 0.55 + 0.25 * u, rise + 0.55 * u),
        (run + ld + 1.15 * u, rise + 0.55 * u),
        f"เหล็กเสริมชานพัก\\P{st['landing_bar']}",
        lyr["text"], h_txt, width_m=2.8,
    )
    _add_leader(
        ctx,
        (-bw * 0.5, -bd * 0.5),
        (-0.55 * u, -bd * 0.35),
        (-1.15 * u, -bd * 0.35),
        f"คานหัว-ท้ายบันได\\P{st['support_beam_label']}",
        lyr["text"], h_txt, align_right=True, width_m=2.8,
    )

    # Bottom caption
    t_cap = msp.add_text(
        f"รูปตัดโครงสร้างบันได {st['tag']}  (เอวหนา {st['waist_t']:.2f}m | ลูกตั้ง {st['riser_h']*100:.1f}cm | ลูกนอน {st['tread_d']*100:.1f}cm)",
        dxfattribs={"layer": lyr["text"], "style": ctx.ts_name, "height": h_txt * 1.1},
    )
    t_cap.set_placement(((run + ld) * 0.5, -1.55 * u), align=TextEntityAlignment.TOP_CENTER)

    ctx.record_pts(f"S-505-{st['tag']}", [(-3.8 * u, -1.95 * u), (run + ld + 3.8 * u, rise + 1.8 * u)])
