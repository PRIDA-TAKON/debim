"""DXF annotation renderers (grids, dims, room labels, wall finish triangles, north/elev keys, sections, legend)."""

from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    classify_wall_face_finish,
    default_floor_finish_code,
    is_gable_trim_wall,
    point_to_segment_dist,
    polygon_centroid,
    resolve_section_cut_line,
    space_category,
)

logger = logging.getLogger("debim.dxf")


def _assign_stagger_lanes(
    positions: Sequence[float],
    min_gap: float,
    max_lanes: int = 8,
) -> List[int]:
    """Assign each sorted position to the lowest lane without overlapping neighbors.

    Lossless: every input position keeps its exact coordinate and receives a lane >= 0.
    Well-spaced drawings keep every position on lane 0 (zero visual change).
    """
    lane_last: List[float] = []
    lanes: List[int] = []
    for pos in positions:
        placed = None
        for idx, last_pos in enumerate(lane_last):
            if pos - last_pos >= min_gap:
                lane_last[idx] = pos
                placed = idx
                break
        if placed is None:
            if len(lane_last) < max_lanes:
                placed = len(lane_last)
                lane_last.append(pos)
            else:
                # Extreme stress-test fallback: pick lane with widest gap from previous label.
                placed = min(range(len(lane_last)), key=lambda i: lane_last[i])
                lane_last[placed] = pos
        lanes.append(placed)
    return lanes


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

        # On roof plans and structural plans, push grid bubbles & 2-tier dims outside outermost eave/footing/beam
        if (ctx.is_roof_plan or ctx.is_struct_sheet) and ctx.content_bbox is not None:
            cbx0, cby0, cbx1, cby1 = ctx.content_bbox
            pad = 0.80 * ctx.unit_scale
            ext_l = max(ext, (min_x - cbx0) + pad)
            ext_r = max(ext, (cbx1 - max_x) + pad)
            ext_b = max(ext, (min_y - cby0) + pad)
            ext_t = max(ext, (cby1 - max_y) + pad)
            ext = max(ext_l, ext_r, ext_b, ext_t)
        else:
            ext_l = ext_r = ext_b = ext_t = ext

        bubble_gap = 2.25 * uniform_br
        bubble_step = 2.35 * uniform_br

        sorted_x_items = sorted(axes_x.items(), key=lambda kv: float(kv[1]))
        x_lanes = _assign_stagger_lanes(
            [float(kv[1]) * ctx.unit_scale for kv in sorted_x_items],
            min_gap=bubble_gap,
        )
        for (label, xv), lane in zip(sorted_x_items, x_lanes):
            x = float(xv) * ctx.unit_scale
            by = max_y + ext_t + uniform_br + lane * bubble_step
            ctx.msp.add_line((x, min_y - ext_b), (x, by - uniform_br), dxfattribs={"layer": grid_layer})
            ctx.msp.add_circle((x, by), uniform_br, dxfattribs={"layer": grid_layer})
            t = ctx.msp.add_text(str(label), dxfattribs={"layer": grid_layer, "style": ctx.ts_name, "height": bubble_h})
            t.set_placement((x, by), align=TextEntityAlignment.MIDDLE_CENTER)

        sorted_y_items = sorted(axes_y.items(), key=lambda kv: float(kv[1]))
        y_lanes = _assign_stagger_lanes(
            [float(kv[1]) * ctx.unit_scale for kv in sorted_y_items],
            min_gap=bubble_gap,
        )
        for (label, yv), lane in zip(sorted_y_items, y_lanes):
            y = float(yv) * ctx.unit_scale
            bx = min_x - ext_l - uniform_br - lane * bubble_step
            ctx.msp.add_line((bx + uniform_br, y), (max_x + ext_r, y), dxfattribs={"layer": grid_layer})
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
        dim_min_gap = dim_h * 4.5
        dim_lane_step = dim_h * 2.6
        if len(xs) >= 2:
            tier1_y = min_y - ext_b - dim_h * 1.4
            max_lane_x = 0
            if len(xs) >= 3:
                spans_x = [
                    (xs[i] * ctx.unit_scale, xs[i + 1] * ctx.unit_scale)
                    for i in range(len(xs) - 1)
                    if abs((xs[i + 1] - xs[i]) * ctx.unit_scale) > 1e-6
                ]
                span_x_lanes = _assign_stagger_lanes(
                    [(xa + xb) * 0.5 for xa, xb in spans_x],
                    min_gap=dim_min_gap,
                )
                max_lane_x = max(span_x_lanes, default=0)
                for (xa, xb), lane in zip(spans_x, span_x_lanes):
                    ctx.msp.add_linear_dim(
                        base=(xa, tier1_y - lane * dim_lane_step), p1=(xa, min_y), p2=(xb, min_y),
                        override=dim_override, dxfattribs={"layer": dim_layer},
                    ).render()
            tier2_y = tier1_y - dim_h * 3.8 - max_lane_x * dim_lane_step
            ctx.msp.add_linear_dim(
                base=(min_x, tier2_y), p1=(min_x, min_y), p2=(max_x, min_y),
                override=dim_override, dxfattribs={"layer": dim_layer},
            ).render()
        if len(ys) >= 2:
            tier1_x = max_x + ext_r + dim_h * 1.4
            max_lane_y = 0
            if len(ys) >= 3:
                spans_y = [
                    (ys[i] * ctx.unit_scale, ys[i + 1] * ctx.unit_scale)
                    for i in range(len(ys) - 1)
                    if abs((ys[i + 1] - ys[i]) * ctx.unit_scale) > 1e-6
                ]
                span_y_lanes = _assign_stagger_lanes(
                    [(ya + yb) * 0.5 for ya, yb in spans_y],
                    min_gap=dim_min_gap,
                )
                max_lane_y = max(span_y_lanes, default=0)
                for (ya, yb), lane in zip(spans_y, span_y_lanes):
                    ctx.msp.add_linear_dim(
                        base=(tier1_x + lane * dim_lane_step, ya), p1=(max_x, ya), p2=(max_x, yb),
                        angle=90, override=dim_override, dxfattribs={"layer": dim_layer},
                    ).render()
            tier2_x = tier1_x + dim_h * 3.8 + max_lane_y * dim_lane_step
            ctx.msp.add_linear_dim(
                base=(tier2_x, min_y), p1=(max_x, min_y), p2=(max_x, max_y),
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
    if not (ctx.is_arch_sheet and ctx.includes_class("IfcWall")) or ctx.is_roof_plan:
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
    dim_outer = ext + (1.4 + 3.8 + 1.0) * (ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)) if ctx.is_roof_plan else ext * 1.85

    # Single source of truth: section cut lines on plan MUST match A-301 / A-302 cut plane
    for label, ref_sheet in (("A", "A-301"), ("B", "A-302")):
        axis, coord_m, look_sign = resolve_section_cut_line(ctx.resolved, ctx.cfg, ref_sheet)
        c_val = coord_m * ctx.unit_scale
        if axis == "x":
            _add_section_line(
                (gx_min - ext - uniform_br * 2.0 - sec_clear, c_val),
                (gx_max + dim_outer + sec_clear, c_val),
                label, ref_sheet, (0.0, look_sign),
            )
        else:
            _add_section_line(
                (c_val, gy_min - dim_outer - sec_clear),
                (c_val, gy_max + ext + uniform_br * 2.0 + sec_clear),
                label, ref_sheet, (look_sign, 0.0),
            )

    # Legend (Roof Plan legend vs Floor/Wall Finish legend)
    if ctx.is_roof_plan:
        legend_lines = ["ROOF LEGEND (สัญลักษณ์หลังคา)"]
        roofs = sorted(
            ctx.resolved.get("roofs", []) or [],
            key=lambda r: float(r.get("elevation", 0.0) or 0.0),
            reverse=True,
        )
        for r in roofs:
            rtag = str(r.get("tag", "ROOF"))
            rtype = str(r.get("roof_type", "")).upper() or "ROOF"
            pitch = r.get("pitch_deg")
            elev = r.get("elevation")
            oh = r.get("overhang")
            parts = [rtype]
            if pitch is not None:
                parts.append(f"{float(pitch):.0f}°")
            if elev is not None:
                parts.append(f"{float(elev):+.2f}m")
            if oh is not None:
                parts.append(f"OH {float(oh):.2f}m")
            legend_lines.append(f"{rtag} : {' / '.join(parts)}")
        legend_lines.append("GUTTER : รางน้ำฝนรอบชายคา")
        legend_lines.append("DS (circle) : รูท่อระบายน้ำฝนบนรางน้ำ Ø75mm")
    else:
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
        dxfattribs={"layer": label_layer, "style": ctx.ts_name, "char_height": tag_h, "width": 9.5 * ctx.unit_scale},
    )
    mt_leg.set_location((gx_max + 4.8 * ctx.unit_scale, gy_max - 1.0 * ctx.unit_scale), attachment_point=1)


def _fmt_size_key(w: float, d: float) -> Tuple[int, int]:
    return (int(round(w * 1000.0)), int(round(d * 1000.0)))


def draw_structural_labels_and_legend(
    ctx: DxfRenderContext,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    bubble_h: float,
    ext: float,
    uniform_br: float,
) -> None:
    """Draw structural member tags (F1/F2, C1, GB1/B1, GS1/S1) and STRUCTURAL LEGEND on S-* sheets."""
    if not ctx.is_struct_sheet:
        return
    txt_layer = ctx.layer_map.get("struct_text", ctx.layer_map["room_label"])
    tag_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.82
    small_h = tag_h * 0.88

    # 1. Footing marks (S-101)
    footing_codes: Dict[Tuple[int, int, int], Tuple[str, float, float, float]] = {}
    if ctx.includes_class("IfcFooting"):
        footings = [f for f in ctx.resolved.get("footings", []) if ctx.match_storey(f)]
        uniq_f = sorted({
            (
                int(round(float(f.get("width", 1.0)) * 1000.0)),
                int(round(float(f.get("depth", 1.0)) * 1000.0)),
                int(round(float(f.get("thickness", 0.4)) * 1000.0)),
            )
            for f in footings
        }, key=lambda k: (k[0] * k[1], k[2]))
        for idx, k in enumerate(uniq_f, start=1):
            footing_codes[k] = (f"F{idx}", k[0] / 1000.0, k[1] / 1000.0, k[2] / 1000.0)

        if ctx.is_foundation_plan:
            for f in footings:
                pos = f.get("position")
                if "x" in f and "y" in f:
                    cx, cy = float(f["x"]) * ctx.unit_scale, float(f["y"]) * ctx.unit_scale
                elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
                    cx, cy = float(pos[0]) * ctx.unit_scale, float(pos[1]) * ctx.unit_scale
                else:
                    continue
                fw = float(f.get("width", 1.0))
                fd = float(f.get("depth", 1.0))
                ft_t = float(f.get("thickness", 0.4))
                k = (int(round(fw * 1000.0)), int(round(fd * 1000.0)), int(round(ft_t * 1000.0)))
                code = footing_codes[k][0]
                lx = cx + (fw * 0.5 + 0.22) * ctx.unit_scale
                ly = cy - (fd * 0.5 + 0.12) * ctx.unit_scale
                t = ctx.msp.add_text(code, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": tag_h})
                t.set_placement((lx, ly), align=TextEntityAlignment.MIDDLE_LEFT)
                attach_xdata(t, f.get("tag"), "IfcFooting")
                # Show footing elevation level (e.g. -1.25m / +0.00m) directly under the footing mark
                fz_val = None
                if "elevation" in f and f["elevation"] is not None:
                    fz_val = float(f["elevation"])
                elif "z" in f and f["z"] is not None:
                    fz_val = float(f["z"])
                elif isinstance(pos, (list, tuple)) and len(pos) >= 3:
                    fz_val = float(pos[2])
                if fz_val is not None:
                    el_str = "±0.00m" if abs(fz_val) < 0.005 else f"{fz_val:+.2f}m"
                    te = ctx.msp.add_text(el_str, dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": small_h * 0.85})
                    te.set_placement((lx, ly - tag_h * 1.15), align=TextEntityAlignment.MIDDLE_LEFT)
                    attach_xdata(te, f.get("tag"), "IfcFooting")

    # 2. Column marks (S-101, S-102, S-103, S-110)
    col_codes: Dict[Tuple[int, int, str], Tuple[str, float, float, str]] = {}
    if ctx.includes_class("IfcColumn") or ctx.is_foundation_plan:
        cols = [
            c for c in ctx.resolved.get("columns", [])
            if ctx.match_storey(c) and "WOOD" not in str(c.get("material", "")).upper() and "POLE-ELEC" not in str(c.get("tag", "")).upper()
        ]
        uniq_c = sorted({
            (*_fmt_size_key(float(c.get("width", 0.2)), float(c.get("depth", 0.2))), str(c.get("material", "RC")))
            for c in cols
        })
        for idx, k in enumerate(uniq_c, start=1):
            col_codes[k] = (f"C{idx}", k[0] / 1000.0, k[1] / 1000.0, k[2])
        for c in cols:
            if "x" not in c or "y" not in c:
                continue
            cx, cy = float(c["x"]) * ctx.unit_scale, float(c["y"]) * ctx.unit_scale
            cw, cd = float(c.get("width", 0.2)), float(c.get("depth", 0.2))
            mat = str(c.get("material", "RC"))
            code = col_codes[(*_fmt_size_key(cw, cd), mat)][0]
            t = ctx.msp.add_text(
                code,
                dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": small_h},
            )
            t.set_placement(
                (cx + (cw * 0.5 + 0.14) * ctx.unit_scale, cy + (cd * 0.5 + 0.14) * ctx.unit_scale),
                align=TextEntityAlignment.BOTTOM_LEFT,
            )
            attach_xdata(t, c.get("tag"), "IfcColumn")

    # 3. Beam marks (S-102: GB1/GB2, S-103: B1/B2/SB1/CB1) — merge overlapping tags at same XY
    beam_codes: Dict[Tuple[int, int, str, str], Tuple[str, float, float, str]] = {}
    beam_segs_for_slabs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    if ctx.includes_class("IfcBeam"):
        beams = []
        for b in ctx.resolved.get("beams", []):
            if ctx.is_ground_beam_plan:
                if ctx.is_ground_beam_element(b):
                    beams.append(b)
            elif ctx.match_storey(b):
                beams.append(b)

        def _beam_prefix(b: Dict[str, Any]) -> str:
            tag_u = str(b.get("tag", "")).upper()
            mat_u = str(b.get("material", "")).upper()
            if "CURB" in tag_u:
                return "CURB"
            if ctx.is_ground_beam_plan:
                return "GB"
            if "STEEL" in mat_u:
                return "SB"
            if "BALC" in tag_u:
                return "CB"
            return "B"

        non_curb_keys = sorted({
            (*_fmt_size_key(float(b.get("width", 0.2)), float(b.get("depth", 0.4))), str(b.get("material", "RC")), _beam_prefix(b))
            for b in beams if _beam_prefix(b) != "CURB"
        }, key=lambda k: (k[3], k[0], k[1]))
        counters: Dict[str, int] = {}
        for k in non_curb_keys:
            pfx = k[3]
            counters[pfx] = counters.get(pfx, 0) + 1
            beam_codes[k] = (f"{pfx}{counters[pfx]}", k[0] / 1000.0, k[1] / 1000.0, k[2])

        grouped_labels: Dict[Tuple[int, int, int], Tuple[float, float, float, List[str], Optional[str]]] = {}
        for b in beams:
            s, e = b["start"], b["end"]
            p1 = (float(s[0]) * ctx.unit_scale, float(s[1]) * ctx.unit_scale)
            p2 = (float(e[0]) * ctx.unit_scale, float(e[1]) * ctx.unit_scale)
            beam_segs_for_slabs.append((p1, p2))
            pfx = _beam_prefix(b)
            if pfx == "CURB":
                continue
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            blen = math.hypot(dx, dy)
            if blen < 1.2 * ctx.unit_scale:
                continue
            ux, uy = dx / blen, dy / blen
            nx, ny = -uy, ux
            # Keep text upright (0° horizontal, 90° vertical)
            ang = math.degrees(math.atan2(dy, dx))
            if ang > 90.0 or ang < -90.0:
                ang += 180.0
                nx, ny = -nx, -ny
            bw = float(b.get("width", 0.2))
            bd = float(b.get("depth", 0.4))
            mat = str(b.get("material", "RC"))
            code = beam_codes[(*_fmt_size_key(bw, bd), mat, pfx)][0]
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
            off = (bw * 0.5) * ctx.unit_scale + small_h * 0.85
            lx, ly = mx + nx * off, my + ny * off
            gkey = (int(round(lx * 20.0 / ctx.unit_scale)), int(round(ly * 20.0 / ctx.unit_scale)), int(round(ang)))
            if gkey in grouped_labels:
                if code not in grouped_labels[gkey][3]:
                    grouped_labels[gkey][3].append(code)
            else:
                grouped_labels[gkey] = (lx, ly, ang, [code], b.get("tag"))

        for lx, ly, ang, codes_list, btag in grouped_labels.values():
            combined = "/".join(codes_list)
            t = ctx.msp.add_text(
                combined,
                dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": small_h, "rotation": ang},
            )
            t.set_placement((lx, ly), align=TextEntityAlignment.MIDDLE_CENTER)
            attach_xdata(t, btag, "IfcBeam")

    # 4. Structural slab marks (S-102: GS1, S-103: S1/S2) with beam-collision auto-nudge + span arrow
    slab_codes: Dict[Tuple[int, str], Tuple[str, float, str]] = {}
    slab_layer = ctx.layer_map["slab_outline"]
    if ctx.includes_class("IfcSlab") and not ctx.is_foundation_plan:
        slabs = []
        for sl in ctx.resolved.get("slabs", []):
            tag_u = str(sl.get("tag", "")).upper()
            mat_u = str(sl.get("material", "")).upper()
            if "FLOOR_FINISH" in mat_u or "CONCRETE_ROAD" in mat_u or "APRON" in tag_u or "STEP" in tag_u or "ROAD" in tag_u:
                continue
            if ctx.is_ground_beam_plan:
                if ctx.is_ground_floor_slab(sl):
                    slabs.append(sl)
            elif ctx.match_storey(sl):
                slabs.append(sl)
        pfx = "GS" if ctx.is_ground_beam_plan else "S"
        uniq_s = sorted({
            (int(round(float(sl.get("thickness", 0.10)) * 1000.0)), str(sl.get("material", "RC")))
            for sl in slabs
        })
        for idx, k in enumerate(uniq_s, start=1):
            slab_codes[k] = (f"{pfx}{idx}", k[0] / 1000.0, k[1])
        for sl in slabs:
            pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in sl.get("boundary", [])]
            if len(pts) < 3:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            sw, sh = max(xs) - min(xs), max(ys) - min(ys)
            if sw < 0.7 * ctx.unit_scale or sh < 0.7 * ctx.unit_scale:
                continue
            cx, cy = polygon_centroid(pts)

            # Nudge slab label & span symbol off any beam passing through the slab centroid
            def _slab_pt_clear(px: float, py: float) -> bool:
                return all(point_to_segment_dist((px, py), sa, sb) > 0.55 * ctx.unit_scale for sa, sb in beam_segs_for_slabs)

            lx, ly = cx, cy
            if not _slab_pt_clear(cx, cy):
                for ox_f, oy_f in ((-0.25, 0.0), (0.25, 0.0), (0.0, -0.25), (0.0, 0.25), (-0.25, -0.25), (0.25, 0.25)):
                    tx, ty = cx + sw * ox_f, cy + sh * oy_f
                    if _slab_pt_clear(tx, ty):
                        lx, ly = tx, ty
                        break

            is_narrow = sw < 1.6 * ctx.unit_scale or sh < 1.6 * ctx.unit_scale
            th = float(sl.get("thickness", 0.10))
            mat = str(sl.get("material", "RC"))
            code = slab_codes[(int(round(th * 1000.0)), mat)][0]
            elev = sl.get("elevation")
            if is_narrow:
                label_txt = f"{code}\\Pt={th:.2f}"
                ch_h = small_h * 0.76
                mt_w = max(sw * 0.85, 0.65 * ctx.unit_scale)
            else:
                elev_str = f"\\P{float(elev):+.2f}m" if elev is not None else ""
                label_txt = f"{code} (t={th:.2f}){elev_str}"
                ch_h = small_h
                mt_w = 2.4 * ctx.unit_scale
                # Draw 2-way cast-in-place slab span arrows centered on the clear (lx, ly)
                ax = min(sw * 0.22, 0.68 * ctx.unit_scale)
                ay = min(sh * 0.22, 0.68 * ctx.unit_scale)
                ah = 0.08 * ctx.unit_scale
                gx = min(ax * 0.45, 0.36 * ctx.unit_scale)
                gy = min(ay * 0.45, 0.28 * ctx.unit_scale)
                if ax > gx + ah * 1.2:
                    ctx.msp.add_line((lx - ax, ly), (lx - gx, ly), dxfattribs={"layer": slab_layer})
                    ctx.msp.add_line((lx + gx, ly), (lx + ax, ly), dxfattribs={"layer": slab_layer})
                    ctx.msp.add_lwpolyline([(lx - ax + ah, ly + ah * 0.55), (lx - ax, ly), (lx - ax + ah, ly - ah * 0.55)], close=False, dxfattribs={"layer": slab_layer})
                    ctx.msp.add_lwpolyline([(lx + ax - ah, ly + ah * 0.55), (lx + ax, ly), (lx + ax - ah, ly - ah * 0.55)], close=False, dxfattribs={"layer": slab_layer})
                if ay > gy + ah * 1.2:
                    ctx.msp.add_line((lx, ly - ay), (lx, ly - gy), dxfattribs={"layer": slab_layer})
                    ctx.msp.add_line((lx, ly + gy), (lx, ly + ay), dxfattribs={"layer": slab_layer})
                    ctx.msp.add_lwpolyline([(lx - ah * 0.55, ly - ay + ah), (lx, ly - ay), (lx + ah * 0.55, ly - ay + ah)], close=False, dxfattribs={"layer": slab_layer})
                    ctx.msp.add_lwpolyline([(lx - ah * 0.55, ly + ay - ah), (lx, ly + ay), (lx + ah * 0.55, ly + ay - ah)], close=False, dxfattribs={"layer": slab_layer})

            mt = ctx.msp.add_mtext(
                label_txt,
                dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "char_height": ch_h, "width": mt_w},
            )
            mt.set_location((lx, ly), attachment_point=5)
            attach_xdata(mt, sl.get("tag"), "IfcSlab")

    # 5. STRUCTURAL LEGEND (replaces FINISH/ROOF legend on S-* sheets)
    if not (axes_x and axes_y):
        return
    gx_max = max(float(v) for v in axes_x.values()) * ctx.unit_scale
    gy_max = max(float(v) for v in axes_y.values()) * ctx.unit_scale
    leg_lines: List[str] = ["STRUCTURAL LEGEND (สัญลักษณ์โครงสร้าง)"]
    if ctx.is_foundation_plan:
        for code, fw, fd, ft_t in footing_codes.values():
            leg_lines.append(f"{code} : ฐานราก {fw:.2f} x {fd:.2f} x {ft_t:.2f} m (CONC)")
    if col_codes:
        for code, cw, cd, mat in col_codes.values():
            lbl = "เสาตอม่อ" if (ctx.is_ground_beam_plan or ctx.is_foundation_plan) else ("เสาเหล็กหลังคา" if ctx.is_roof_plan else "เสา")
            leg_lines.append(f"{code} : {lbl} {cw:.2f} x {cd:.2f} m ({mat})")
    if beam_codes:
        for code, bw, bd, mat in beam_codes.values():
            lbl = "อะเส/คานหลังคา" if (ctx.is_roof_plan and "STEEL" in mat.upper()) else ("คานรัดหัวเสา" if ctx.is_roof_plan else "คาน")
            leg_lines.append(f"{code} : {lbl} {bw:.2f} x {bd:.2f} m ({mat})")
    if slab_codes:
        for code, th, mat in slab_codes.values():
            leg_lines.append(f"{code} : พื้นหล่อในที่ หนา {th:.2f} m ({mat})")
    if ctx.is_roof_plan:
        rf_specs = ctx.cfg.get("roof_framing_specs") or {}
        raf_spec = str(rf_specs.get("rafter", "C-100x50x20x2.3mm @1.00m"))
        pur_spec = str(rf_specs.get("purlin", "แปสำเร็จรูป/เหล็กกล่อง @0.35m"))
        rh_spec = str(rf_specs.get("ridge_hip", "2C-100x50x20x2.3mm"))
        leg_lines.append(f"R1 : จันทัน {raf_spec} (S-TRUSS)")
        leg_lines.append(f"PL1 : แป {pur_spec} (S-TRUSS)")
        leg_lines.append(f"RG1/HR1 : อกไก่/ตะเข้สัน {rh_spec} (S-TRUSS)")
        for r in sorted(ctx.resolved.get("roofs", []) or [], key=lambda x: float(x.get("elevation", 0.0) or 0.0), reverse=True):
            leg_lines.append(f"{r.get('tag', 'ROOF')} (เส้นประ) : แนวชายคาอ้างอิง")
    if ctx.is_framing_plan:
        leg_lines.append("↔ : สัญลักษณ์พื้น ค.ส.ล. หล่อในที่")

    dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
    leg_x = gx_max + ext + dim_h * 5.2 + 2.0 * ctx.unit_scale
    mt_leg = ctx.msp.add_mtext(
        "\\P".join(leg_lines),
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "char_height": tag_h, "width": 11.5 * ctx.unit_scale},
    )
    mt_leg.set_location((leg_x, gy_max - 0.5 * ctx.unit_scale), attachment_point=1)

    # Leader callouts pointing directly at rafters (R1), purlins (PL1), and hip/ridge (HR1/RG1) on S-110
    if ctx.is_roof_plan and ctx.is_struct_sheet:
        _draw_roof_framing_callouts(ctx, axes_x, axes_y, ext, uniform_br, txt_layer, tag_h * 0.90)


def _draw_roof_framing_callouts(
    ctx: DxfRenderContext,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    ext: float,
    uniform_br: float,
    txt_layer: str,
    ch_h: float,
) -> None:
    """Draw clean bent leader callouts with dot markers pointing to real rafter, purlin, and hip/ridge lines."""
    roofs = sorted(
        ctx.resolved.get("roofs", []) or [],
        key=lambda x: float(x.get("elevation", 0.0) or 0.0),
        reverse=True,
    )
    if not roofs:
        return
    main_roof = roofs[0]
    raw_pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in main_roof.get("boundary", [])]
    if len(raw_pts) != 4:
        return
    xs_r = [p[0] for p in raw_pts]
    ys_r = [p[1] for p in raw_pts]
    oh = float(main_roof.get("overhang", 0.0) or 0.0) * ctx.unit_scale
    ex0, ex1 = min(xs_r) - oh, max(xs_r) + oh
    ey0, ey1 = min(ys_r) - oh, max(ys_r) + oh
    cx_r = (ex0 + ex1) / 2.0
    w_r, h_r = ex1 - ex0, ey1 - ey0
    inset = min(w_r, h_r) / 2.0

    rf_specs = ctx.cfg.get("roof_framing_specs") or {}
    raf_spec = str(rf_specs.get("rafter", "C-100x50x20x2.3mm @1.00m"))
    pur_spec = str(rf_specs.get("purlin", "แปสำเร็จรูป/เหล็กกล่อง @0.35m"))
    rh_spec = str(rf_specs.get("ridge_hip", "2C-100x50x20x2.3mm"))

    gx_min = min(float(v) for v in axes_x.values()) * ctx.unit_scale
    # Place text shoulder cleanly to the left of the west grid bubbles so nothing collides
    text_x = gx_min - ext - uniform_br * 2.0 - 0.85 * ctx.unit_scale
    shoulder_len = 0.55 * ctx.unit_scale
    dot_r = 0.07 * ctx.unit_scale

    # Actual geometric pick points on main HIP roof (west slope, clear between grid lines Y11..Y14.5 & Y14.5..Y17.5)
    # 1. Rafter (R1) — horizontal rafter on west slope near Y = 12.75 (or mid-height)
    n_raf = max(2, int(round(h_r / (1.00 * ctx.unit_scale))))
    raf_y = ey0 + h_r * (round(n_raf * 0.45) / n_raf)
    p_raf = (ex0 + 0.55 * ctx.unit_scale, raf_y)

    # 2. Purlin (PL1) — vertical purlin line on west slope near Y = 11.8 (between rafters)
    n_pur = max(2, int(round(inset / (0.35 * ctx.unit_scale))))
    pur_d = inset * (2.0 / n_pur)
    p_pur = (ex0 + pur_d, raf_y - (1.00 * ctx.unit_scale) * 0.5)

    # 3. Hip Rafter (HR1) — northwest 45° hip line
    p_hip = (ex0 + inset * 0.45, ey1 - inset * 0.45)

    # Place callouts vertically spaced on the open left margin (aligned right to text_x)
    callouts = [
        (p_hip, ey1 - 0.40 * ctx.unit_scale, f"HR1/RG1 ตะเข้สัน/อกไก่\\P{rh_spec}"),
        (p_raf, raf_y + 0.35 * ctx.unit_scale, f"R1 จันทัน\\P{raf_spec}"),
        (p_pur, raf_y - 1.55 * ctx.unit_scale, f"PL1 แป\\P{pur_spec}"),
    ]
    for target_pt, land_y, label_txt in callouts:
        knee_pt = (text_x + shoulder_len, land_y)
        shoulder_pt = (text_x, land_y)
        ctx.msp.add_circle(target_pt, dot_r, dxfattribs={"layer": txt_layer})
        ctx.msp.add_lwpolyline([target_pt, knee_pt, shoulder_pt], close=False, dxfattribs={"layer": txt_layer})
        mt = ctx.msp.add_mtext(
            label_txt,
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "char_height": ch_h, "width": 6.0 * ctx.unit_scale},
        )
        mt.set_location((text_x - 0.15 * ctx.unit_scale, land_y), attachment_point=6)  # MIDDLE_RIGHT
