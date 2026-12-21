"""DXF annotation renderers (grids, dims, room labels, wall finish triangles, north/elev keys, sections, legend)."""

from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    classify_wall_face_finish,
    default_floor_finish_code,
    is_gable_trim_wall,
    point_to_segment_dist,
    polygon_centroid,
    space_category,
)

logger = logging.getLogger("debim.dxf")


def draw_grids_and_dims(
    ctx: DxfRenderContext,
) -> Tuple[Dict[str, float], Dict[str, float], float, float, float]:
    """Draw Cartesian & radial grids with uniform bubbles and 2-tier annotative dimensions."""
    grids = ctx.resolved.get("grids", {})
    axes_x: Dict[str, float] = grids.get("axes_x", {}) or {}
    axes_y: Dict[str, float] = grids.get("axes_y", {}) or {}
    grid_layer = ctx.layer_map["grid_line"]
    bubble_h = ctx.annot_height("grid_bubble_paper_mm", "grid_bubble_height", 2.5)
    dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
    ext = 1.5 * ctx.unit_scale
    uniform_br = bubble_h * 1.15

    if axes_x and axes_y:
        xs = sorted(float(v) for v in axes_x.values())
        ys = sorted(float(v) for v in axes_y.values())
        min_x, max_x = xs[0] * ctx.unit_scale, xs[-1] * ctx.unit_scale
        min_y, max_y = ys[0] * ctx.unit_scale, ys[-1] * ctx.unit_scale
        all_labels = [str(k) for k in axes_x.keys()] + [str(k) for k in axes_y.keys()]
        uniform_br = max((ctx.bubble_radius(lbl, bubble_h) for lbl in all_labels), default=bubble_h * 1.15)

        for label, xv in axes_x.items():
            x = float(xv) * ctx.unit_scale
            by = max_y + ext + uniform_br
            ctx.msp.add_line((x, min_y - ext), (x, max_y + ext), dxfattribs={"layer": grid_layer})
            ctx.msp.add_circle((x, by), uniform_br, dxfattribs={"layer": grid_layer})
            t = ctx.msp.add_text(str(label), dxfattribs={"layer": grid_layer, "style": ctx.ts_name, "height": bubble_h})
            t.set_placement((x, by), align=TextEntityAlignment.MIDDLE_CENTER)

        for label, yv in axes_y.items():
            y = float(yv) * ctx.unit_scale
            bx = min_x - ext - uniform_br
            ctx.msp.add_line((min_x - ext, y), (max_x + ext, y), dxfattribs={"layer": grid_layer})
            ctx.msp.add_circle((bx, y), uniform_br, dxfattribs={"layer": grid_layer})
            t = ctx.msp.add_text(str(label), dxfattribs={"layer": grid_layer, "style": ctx.ts_name, "height": bubble_h})
            t.set_placement((bx, y), align=TextEntityAlignment.MIDDLE_CENTER)

        dim_layer = ctx.layer_map["dimension"]
        dim_override = {
            "dimlfac": 1.0,
            "dimtxt": dim_h,
            "dimasz": dim_h * 0.75,
            "dimexo": dim_h * 0.4,
            "dimexe": dim_h * 0.5,
            "dimgap": dim_h * 0.3,
            "dimtxsty": ctx.ts_name,
            "dimdec": ctx.dimdec,
            "dimzin": 0,
            "dimdsep": ord("."),
        }
        if len(xs) >= 2:
            tier1_y = min_y - ext * 1.15
            if len(xs) >= 3:
                for i in range(len(xs) - 1):
                    xa, xb = xs[i] * ctx.unit_scale, xs[i + 1] * ctx.unit_scale
                    if abs(xb - xa) > 1e-6:
                        ctx.msp.add_linear_dim(
                            base=(xa, tier1_y), p1=(xa, min_y), p2=(xb, min_y),
                            override=dim_override, dxfattribs={"layer": dim_layer},
                        ).render()
            ctx.msp.add_linear_dim(
                base=(min_x, min_y - ext * 1.85), p1=(min_x, min_y), p2=(max_x, min_y),
                override=dim_override, dxfattribs={"layer": dim_layer},
            ).render()
        if len(ys) >= 2:
            tier1_x = max_x + ext * 1.15
            if len(ys) >= 3:
                for i in range(len(ys) - 1):
                    ya, yb = ys[i] * ctx.unit_scale, ys[i + 1] * ctx.unit_scale
                    if abs(yb - ya) > 1e-6:
                        ctx.msp.add_linear_dim(
                            base=(tier1_x, ya), p1=(max_x, ya), p2=(max_x, yb),
                            angle=90, override=dim_override, dxfattribs={"layer": dim_layer},
                        ).render()
            ctx.msp.add_linear_dim(
                base=(max_x + ext * 1.85, min_y), p1=(max_x, min_y), p2=(max_x, max_y),
                angle=90, override=dim_override, dxfattribs={"layer": dim_layer},
            ).render()

    radial = grids.get("radial")
    if isinstance(radial, dict):
        ox, oy = radial.get("origin", [0.0, 0.0])
        ox, oy = float(ox) * ctx.unit_scale, float(oy) * ctx.unit_scale
        axes_r = radial.get("axes_r", {}) or {}
        axes_t = radial.get("axes_theta", {}) or {}
        max_r = max((float(v) for v in axes_r.values()), default=0.0) * ctx.unit_scale
        for r_val in axes_r.values():
            if float(r_val) > 0:
                ctx.msp.add_circle((ox, oy), float(r_val) * ctx.unit_scale, dxfattribs={"layer": grid_layer})
        for t_val in axes_t.values():
            rad = math.radians(float(t_val))
            ctx.msp.add_line(
                (ox, oy),
                (ox + (max_r + ctx.unit_scale) * math.cos(rad), oy + (max_r + ctx.unit_scale) * math.sin(rad)),
                dxfattribs={"layer": grid_layer},
            )

    return axes_x, axes_y, bubble_h, ext, uniform_br


def draw_room_labels(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcSpace"):
        return
    label_layer = ctx.layer_map["room_label"]
    label_h = ctx.annot_height("room_label_paper_mm", "room_label_height", 2.0)
    storeys = ctx.resolved.get("storeys", [])
    base_storey_elev = 0.0
    for st_info in storeys:
        if st_info.get("id") == ctx.target_storey:
            base_storey_elev = float(st_info.get("elevation", 0.0) or 0.0)
            break

    # Collect stair flight boxes to keep room labels off stair treads when a clear spot exists
    stair_boxes: List[Tuple[float, float, float, float]] = []
    for st in ctx.resolved.get("stairs", []):
        if not ctx.match_storey(st):
            continue
        for fl in st.get("flights", []) or []:
            sp_p, ep_p = fl.get("start_point"), fl.get("end_point")
            if isinstance(sp_p, (list, tuple)) and isinstance(ep_p, (list, tuple)) and len(sp_p) >= 2 and len(ep_p) >= 2:
                fw = float(fl.get("width", st.get("width", 0.9))) * ctx.unit_scale * 0.5
                xs_s = [float(sp_p[0]) * ctx.unit_scale, float(ep_p[0]) * ctx.unit_scale]
                ys_s = [float(sp_p[1]) * ctx.unit_scale, float(ep_p[1]) * ctx.unit_scale]
                stair_boxes.append((min(xs_s) - fw, min(ys_s), max(xs_s) + fw, max(ys_s)))

    for sp in ctx.resolved.get("spaces", []):
        if not ctx.match_storey(sp):
            continue
        pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in sp.get("boundary", [])]
        if len(pts) >= 3:
            ctx.space_polys_for_walls.append((space_category(f"{sp.get('name', '')} {sp.get('tag', '')}"), pts))
        cx, cy = polygon_centroid(pts)
        room_w = (max(p[0] for p in pts) - min(p[0] for p in pts)) if pts else 0.0
        room_h = (max(p[1] for p in pts) - min(p[1] for p in pts)) if pts else 0.0
        wrap_w = max(room_w * 0.85, label_h * 4.0) if room_w > 0 else 0.0

        # Auto-nudge label to avoid door/window tags and stair treads; warn if crowded
        lx, ly = cx, cy
        def _is_clear_label(px: float, py: float) -> bool:
            if any(math.hypot(px - ox, py - oy) < 0.70 * ctx.unit_scale for ox, oy in ctx.opening_points):
                return False
            if any(bx0 <= px <= bx1 and by0 <= py <= by1 for bx0, by0, bx1, by1 in stair_boxes):
                return False
            return True

        if not _is_clear_label(cx, cy):
            found_clear = False
            for ox_f, oy_f in (
                (0.0, -0.32), (0.0, 0.32), (-0.25, 0.0), (0.25, 0.0),
                (0.0, -0.40), (0.0, 0.40), (-0.28, -0.28), (0.28, -0.28),
            ):
                tx = cx + room_w * ox_f
                ty = cy + room_h * oy_f
                if _is_clear_label(tx, ty):
                    lx, ly = tx, ty
                    found_clear = True
                    break
            if not found_clear:
                logger.warning(
                    "WARN [W_LABEL_OVERLAP] Space %s: room label overlaps opening/stair; please adjust manually.",
                    sp.get("tag", "?"),
                )

        raw_name = str(sp.get("name", sp.get("tag", "Room")))
        level_match = re.search(r"([+-]\d+(?:\.\d+)?)\s*m", raw_name)
        elev_val = float(level_match.group(1)) if level_match else (base_storey_elev + float(sp.get("drop_elevation", 0.0) or 0.0))
        clean_name = re.sub(r"\s*\([^)]*\)", "", raw_name).strip() or raw_name
        lines = [clean_name, f"{elev_val:+.2f}m"]
        if ctx.is_arch_sheet:
            floor_code = default_floor_finish_code(sp)
            ceil_code = sp.get("ceiling_finish") or sp.get("ceiling_material")
            parts = [f"F:{floor_code}"]
            if ceil_code:
                parts.append(f"C:{ceil_code}")
            lines.append(" / ".join(parts))

        mt_attribs: Dict[str, Any] = {"layer": label_layer, "style": ctx.ts_name, "char_height": label_h}
        if wrap_w > 0:
            mt_attribs["width"] = wrap_w
        mt = ctx.msp.add_mtext("\\P".join(lines), dxfattribs=mt_attribs)
        mt.set_location((lx, ly), attachment_point=5)
        attach_xdata(mt, sp.get("tag"), "IfcSpace")
        ctx.record_pts(sp.get("tag"), pts or [(cx, cy)], is_space=True)


def draw_wall_finish_triangles(ctx: DxfRenderContext) -> None:
    if not (ctx.is_arch_sheet and ctx.includes_class("IfcWall")):
        return
    label_layer = ctx.layer_map["room_label"]
    tag_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
    tri_h = tag_h * 2.10
    min_wall_len = 1.2 * ctx.unit_scale
    all_storey_walls = [
        w for w in ctx.resolved.get("walls", [])
        if ctx.match_storey(w) and not is_gable_trim_wall(w)
    ]
    all_wall_segs = [
        (
            (float(w["start"][0]) * ctx.unit_scale, float(w["start"][1]) * ctx.unit_scale),
            (float(w["end"][0]) * ctx.unit_scale, float(w["end"][1]) * ctx.unit_scale),
        )
        for w in all_storey_walls
    ]
    col_pts = [
        (float(c["x"]) * ctx.unit_scale, float(c["y"]) * ctx.unit_scale)
        for c in ctx.resolved.get("columns", [])
        if ctx.match_storey(c) and "x" in c and "y" in c
    ]

    for w_idx, wall in enumerate(all_storey_walls):
        p1, p2 = all_wall_segs[w_idx]
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        wlen = math.hypot(dx, dy)
        if wlen < min_wall_len:
            continue
        ux, uy = dx / wlen, dy / wlen
        nx, ny = -uy, ux
        thick = float(wall.get("thickness", 0.15)) * ctx.unit_scale
        chosen: Optional[Tuple[float, float]] = None
        for frac in (0.5, 0.25, 0.75, 0.35, 0.65, 0.20, 0.80, 0.15, 0.85):
            cand = (p1[0] + dx * frac, p1[1] + dy * frac)
            clear_open = all(math.hypot(cand[0] - ox, cand[1] - oy) > 0.75 * ctx.unit_scale for ox, oy in ctx.opening_points)
            clear_cols = all(math.hypot(cand[0] - cx, cand[1] - cy) > 0.55 * ctx.unit_scale for cx, cy in col_pts)
            clear_walls = all(
                j == w_idx or point_to_segment_dist(cand, oa, ob) > 0.55 * ctx.unit_scale
                for j, (oa, ob) in enumerate(all_wall_segs)
            )
            if clear_open and clear_cols and clear_walls:
                chosen = cand
                break
        if chosen is None:
            logger.warning(
                "WARN [W_CALLOUT_COLLISION] Wall %s: no clear space for finish triangle callout; please place manually.",
                wall.get("tag", "?"),
            )
            continue

        for side in (1.0, -1.0):
            face_pt = (chosen[0] + nx * side * (thick / 2.0), chosen[1] + ny * side * (thick / 2.0))
            probe_pt = (
                chosen[0] + nx * side * (thick / 2.0 + 0.35 * ctx.unit_scale),
                chosen[1] + ny * side * (thick / 2.0 + 0.35 * ctx.unit_scale),
            )
            code = classify_wall_face_finish(probe_pt, ctx.space_polys_for_walls)
            local_tri_h = tri_h * (1.12 if len(code) >= 2 else 1.0)
            local_half_base = max(local_tri_h * 0.72, tag_h * (0.58 * len(code) + 0.35))
            base_cx = face_pt[0] + nx * side * local_tri_h
            base_cy = face_pt[1] + ny * side * local_tri_h
            tri_pts = [
                face_pt,
                (base_cx + ux * local_half_base, base_cy + uy * local_half_base),
                (base_cx - ux * local_half_base, base_cy - uy * local_half_base),
            ]
            ctx.msp.add_lwpolyline(tri_pts, close=True, dxfattribs={"layer": label_layer})
            tcx = face_pt[0] + nx * side * (local_tri_h * 0.66)
            tcy = face_pt[1] + ny * side * (local_tri_h * 0.66)
            tt = ctx.msp.add_text(code, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h * 0.80})
            tt.set_placement((tcx, tcy), align=TextEntityAlignment.MIDDLE_CENTER)


def draw_arch_symbols_and_legend(
    ctx: DxfRenderContext,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    bubble_h: float,
    ext: float,
    uniform_br: float,
) -> None:
    """Draw North Arrow block, 4-way Elevation Key block, L-corner Section lines, and Finish Legend."""
    if not (ctx.is_arch_sheet and axes_x and axes_y):
        return
    label_layer = ctx.layer_map["room_label"]
    grid_layer = ctx.layer_map["grid_line"]
    tag_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85

    gx_min = min(float(v) for v in axes_x.values()) * ctx.unit_scale
    gx_max = max(float(v) for v in axes_x.values()) * ctx.unit_scale
    gy_min = min(float(v) for v in axes_y.values()) * ctx.unit_scale
    gy_max = max(float(v) for v in axes_y.values()) * ctx.unit_scale
    g_cx, g_cy = (gx_min + gx_max) / 2.0, (gy_min + gy_max) / 2.0

    # North Arrow block (bottom-right)
    na_name = "DEBIM_NORTH_ARROW"
    if na_name not in ctx.doc.blocks:
        nb = ctx.doc.blocks.new(na_name)
        r = 0.65 * ctx.unit_scale
        nb.add_circle((0.0, 0.0), r, dxfattribs={"layer": label_layer})
        nb.add_lwpolyline([(0.0, r), (-r * 0.32, -r * 0.25), (0.0, -r * 0.05), (r * 0.32, -r * 0.25)], close=True, dxfattribs={"layer": label_layer})
        nh = nb.add_hatch(color=7, dxfattribs={"layer": label_layer})
        nh.paths.add_polyline_path([(0.0, r), (0.0, -r * 0.05), (r * 0.32, -r * 0.25)], is_closed=True)
        nh.set_solid_fill()
        nt = nb.add_text("N", dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": bubble_h * 1.1})
        nt.set_placement((0.0, r + bubble_h * 0.75), align=TextEntityAlignment.MIDDLE_CENTER)
    key_x, key_y = gx_max + 6.4 * ctx.unit_scale, gy_min + 0.6 * ctx.unit_scale
    ctx.msp.add_blockref(na_name, (key_x, key_y), dxfattribs={"layer": label_layer})

    # Combined 4-way Elevation Key block (X-cross square + 4 tangent circles with WIPEOUT)
    ek_name = "DEBIM_ELEV_KEY"
    if ek_name not in ctx.doc.blocks:
        eb = ctx.doc.blocks.new(ek_name)
        elev_r = max(bubble_h * 1.20, 0.40 * ctx.unit_scale)
        box_h = elev_r * math.sqrt(2.0)
        eb.add_lwpolyline([(-box_h, -box_h), (box_h, -box_h), (box_h, box_h), (-box_h, box_h)], close=True, dxfattribs={"layer": label_layer})
        eb.add_line((-box_h, -box_h), (box_h, box_h), dxfattribs={"layer": label_layer})
        eb.add_line((-box_h, box_h), (box_h, -box_h), dxfattribs={"layer": label_layer})

        def _eb_mark(ex: float, ey: float, code: str, ref_sheet: str) -> None:
            try:
                eb.add_wipeout(
                    [(ex + elev_r * math.cos(math.radians(a)), ey + elev_r * math.sin(math.radians(a))) for a in range(0, 360, 15)],
                    dxfattribs={"layer": label_layer},
                )
            except Exception:
                pass
            eb.add_circle((ex, ey), elev_r, dxfattribs={"layer": label_layer})
            eb.add_line((ex - elev_r, ey), (ex + elev_r, ey), dxfattribs={"layer": label_layer})
            t_top = eb.add_text(code, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h * 0.90})
            t_top.set_placement((ex, ey + elev_r * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)
            t_bot = eb.add_text(ref_sheet, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h * 0.68})
            t_bot.set_placement((ex, ey - elev_r * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)

        _eb_mark(0.0, -box_h, "1", "A-201")
        _eb_mark(box_h, 0.0, "2", "A-202")
        _eb_mark(0.0, box_h, "3", "A-203")
        _eb_mark(-box_h, 0.0, "4", "A-204")
    ctx.msp.add_blockref(ek_name, (key_x + 3.2 * ctx.unit_scale, key_y), dxfattribs={"layer": label_layer})

    # L-corner Section cut lines A-A and B-B
    def _add_section_line(
        s_p1: Tuple[float, float],
        s_p2: Tuple[float, float],
        label: str,
        ref_sheet: str,
        look_dir: Tuple[float, float],
    ) -> None:
        ctx.msp.add_line(s_p1, s_p2, dxfattribs={"layer": grid_layer, "linetype": "CENTER"})
        sr = max(bubble_h * 1.15, 0.38 * ctx.unit_scale)
        tick_len = sr * 0.70
        lx, ly = look_dir
        for pt in (s_p1, s_p2):
            rim_pt = (pt[0] - lx * tick_len, pt[1] - ly * tick_len)
            cx, cy = rim_pt[0] - lx * sr, rim_pt[1] - ly * sr
            ctx.msp.add_line(rim_pt, pt, dxfattribs={"layer": label_layer})
            ctx.msp.add_circle((cx, cy), sr, dxfattribs={"layer": label_layer})
            ctx.msp.add_line((cx - sr, cy), (cx + sr, cy), dxfattribs={"layer": label_layer})
            tl = ctx.msp.add_text(label, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h * 0.90})
            tl.set_placement((cx, cy + sr * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)
            tr_s = ctx.msp.add_text(ref_sheet, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h * 0.65})
            tr_s.set_placement((cx, cy - sr * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)

    sec_clear = 0.85 * ctx.unit_scale
    _add_section_line((gx_min - ext - uniform_br * 2.0 - sec_clear, g_cy), (gx_max + ext * 1.85 + sec_clear, g_cy), "A", "A-301", (0.0, 1.0))
    _add_section_line((g_cx, gy_min - ext * 1.85 - sec_clear), (g_cx, gy_max + ext + uniform_br * 2.0 + sec_clear), "B", "A-302", (1.0, 0.0))

    # Finish Legend
    legend_lines = [
        "FINISH LEGEND (สัญลักษณ์ผิว)",
        "F1 : พื้นปูกระเบื้องแกรนิตโต 60x60 cm",
        "F2 : พื้นผิวคอนกรีตขัดหยาบ (จอดรถ)",
        "F3 : พื้นกระเบื้องกันลื่น (ห้องน้ำ)",
        "▲1 : อิฐมวลเบาฉาบปูนทาสีภายนอก",
        "▲2 : อิฐมวลเบาฉาบปูนทาสีภายใน",
        "▲3 : อิฐมวลเบาปูกระเบื้องผนัง (ห้องน้ำ)",
    ]
    mt_leg = ctx.msp.add_mtext(
        "\\P".join(legend_lines),
        dxfattribs={"layer": label_layer, "style": ctx.ts_name, "char_height": tag_h, "width": 7.5 * ctx.unit_scale},
    )
    mt_leg.set_location((gx_max + 4.8 * ctx.unit_scale, gy_max - 1.0 * ctx.unit_scale), attachment_point=1)
