"""Per-class 2D DXF element renderers (slabs, walls, columns, stairs, openings, sanitary, generic)."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    is_gable_trim_wall,
    layer_role_for_class,
    point_to_segment_dist,
    rotated_rect,
    wall_quad,
)


def emit_block_or_rect(
    ctx: DxfRenderContext,
    el: Dict[str, Any],
    cx: float,
    cy: float,
    w: float,
    d: float,
    rot: float,
    layer: str,
    ifc_class: str,
) -> None:
    tag = el.get("tag")
    blk_name = el.get("dxf_block") or ctx.blocks_cfg.get(ifc_class)
    if blk_name and blk_name in ctx.doc.blocks:
        ent = ctx.msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": rot})
        attach_xdata(ent, tag, ifc_class)
        ctx.record_pts(tag, rotated_rect(cx, cy, max(w, 0.2 * ctx.unit_scale), max(d, 0.2 * ctx.unit_scale), rot))
    else:
        rect = rotated_rect(cx, cy, max(w, 0.1 * ctx.unit_scale), max(d, 0.1 * ctx.unit_scale), rot)
        ent = ctx.msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": layer})
        attach_xdata(ent, tag, ifc_class)
        ctx.record_pts(tag, rect)


def emit_opening_symbol(
    ctx: DxfRenderContext,
    el: Dict[str, Any],
    cx: float,
    cy: float,
    ow: float,
    thick: float,
    ang_deg: float,
    layer: str,
    ifc_class: str,
) -> None:
    tag = el.get("tag")
    use_wipeout = bool(ctx.blocks_cfg.get("openings_wipeout", True))
    blk_name = el.get("dxf_block") or ctx.blocks_cfg.get(ifc_class)
    if blk_name and blk_name in ctx.doc.blocks:
        ent = ctx.msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": ang_deg})
        attach_xdata(ent, tag, ifc_class)
        ctx.record_pts(tag, rotated_rect(cx, cy, max(ow, 0.2 * ctx.unit_scale), max(thick, 0.15 * ctx.unit_scale), ang_deg))
        return

    op_type = str(el.get("operation_type") or "SINGLE_SWING_LEFT").upper()
    leaf_thick = float(el.get("leaf_thickness", 0.05)) * ctx.unit_scale
    safe_tag = re.sub(r"[^A-Za-z0-9_]+", "_", str(tag or f"{ifc_class}_{int(round(ow))}"))
    local_blk_name = f"DEBIM_{safe_tag}"
    if local_blk_name in ctx.doc.blocks:
        blk = ctx.doc.blocks.get(local_blk_name)
    else:
        blk = ctx.doc.blocks.new(name=local_blk_name)
        hw = ow / 2.0
        ht = thick / 2.0
        mask_pad = max(thick * 0.08, 0.005 * ctx.unit_scale)
        mask_rect = [(-hw, -(ht + mask_pad)), (hw, -(ht + mask_pad)), (hw, ht + mask_pad), (-hw, ht + mask_pad)]
        if use_wipeout:
            try:
                blk.add_wipeout(mask_rect, dxfattribs={"layer": layer})
            except Exception:
                pass
        blk.add_lwpolyline([(-hw, -ht), (hw, -ht), (hw, ht), (-hw, ht)], close=True, dxfattribs={"layer": layer})

        if ifc_class == "IfcDoor":
            def _add_local_leaf(hx: float, leaf_w: float, is_right: bool) -> None:
                inward = -1.0 if is_right else 1.0
                blk.add_lwpolyline(
                    [(hx, 0.0), (hx, leaf_w), (hx + inward * leaf_thick, leaf_w), (hx + inward * leaf_thick, 0.0)],
                    close=True,
                    dxfattribs={"layer": layer},
                )
                blk.add_arc(
                    center=(hx, 0.0),
                    radius=leaf_w,
                    start_angle=90.0 if is_right else 0.0,
                    end_angle=180.0 if is_right else 90.0,
                    dxfattribs={"layer": layer},
                )

            if "SLIDING" in op_type or "SLIDE" in op_type:
                # Double-panel glass sliding door: two staggered overlapping panels on parallel tracks + arrow
                panel_w = ow * 0.54
                panel_t = max(ht * 0.42, 0.015 * ctx.unit_scale)
                # Left panel (rear track)
                blk.add_lwpolyline(
                    [(-hw, -panel_t * 1.1), (-hw + panel_w, -panel_t * 1.1), (-hw + panel_w, -panel_t * 0.1), (-hw, -panel_t * 0.1)],
                    close=True,
                    dxfattribs={"layer": layer},
                )
                # Right panel (front track)
                blk.add_lwpolyline(
                    [(hw - panel_w, panel_t * 0.1), (hw, panel_t * 0.1), (hw, panel_t * 1.1), (hw - panel_w, panel_t * 1.1)],
                    close=True,
                    dxfattribs={"layer": layer},
                )
                # Subtle slide direction arrow on moving leaf
                dir_sign = -1.0 if "LEFT" in op_type else 1.0
                ax0, ax1 = -dir_sign * ow * 0.16, dir_sign * ow * 0.16
                ay = ht * 0.48 * dir_sign
                ah = min(ow * 0.06, 0.09 * ctx.unit_scale)
                blk.add_line((ax0, ay), (ax1, ay), dxfattribs={"layer": layer})
                blk.add_lwpolyline([(ax1 - dir_sign * ah, ay + ah * 0.55), (ax1, ay), (ax1 - dir_sign * ah, ay - ah * 0.55)], close=False, dxfattribs={"layer": layer})
            elif "DOUBLE" in op_type:
                leaf_w = ow / 2.0
                _add_local_leaf(-hw, leaf_w, is_right=False)
                _add_local_leaf(hw, leaf_w, is_right=True)
            elif "RIGHT" in op_type:
                _add_local_leaf(hw, ow, is_right=True)
            else:
                _add_local_leaf(-hw, ow, is_right=False)
        else:
            blk.add_line((-hw, 0.0), (hw, 0.0), dxfattribs={"layer": layer})
            if ht > 0:
                blk.add_line((-hw, ht * 0.35), (hw, ht * 0.35), dxfattribs={"layer": layer})
                blk.add_line((-hw, -ht * 0.35), (hw, -ht * 0.35), dxfattribs={"layer": layer})

    ref = ctx.msp.add_blockref(local_blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": ang_deg})
    attach_xdata(ref, tag, ifc_class)
    ctx.record_pts(tag, rotated_rect(cx, cy, ow, thick, ang_deg))


def emit_sanitary_symbol(
    ctx: DxfRenderContext,
    el: Dict[str, Any],
    cx: float,
    cy: float,
    w: float,
    d: float,
    rot: float,
    lyr: str,
) -> None:
    tag = el.get("tag")
    ftype = str(el.get("fixture_type") or el.get("predefined_type") or "").upper()
    safe_key = re.sub(r"[^A-Za-z0-9_]+", "_", ftype or "FIXT")
    blk_name = el.get("dxf_block") or (
        f"DEBIM_SAN_{safe_key}_{int(round(w * 1000 / ctx.unit_scale))}x{int(round(d * 1000 / ctx.unit_scale))}"
    )
    if blk_name not in ctx.doc.blocks:
        sb = ctx.doc.blocks.new(blk_name)
        hw, hd = w / 2.0, d / 2.0
        box = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
        try:
            sb.add_wipeout(box, dxfattribs={"layer": lyr})
        except Exception:
            pass
        if "WATER" in ftype or "WC" in ftype or "TOILET" in ftype:
            tank_w = w * 0.30
            sb.add_lwpolyline(
                [(-hw, -hd * 0.85), (-hw + tank_w, -hd * 0.85), (-hw + tank_w, hd * 0.85), (-hw, hd * 0.85)],
                close=True,
                dxfattribs={"layer": lyr},
            )
            sb.add_ellipse(
                center=(hw * 0.25, 0.0),
                major_axis=(w * 0.32, 0.0),
                ratio=max(0.45, min(0.95, (d * 0.72) / max(w * 0.64, 1e-6))),
                dxfattribs={"layer": lyr},
            )
        elif "BASIN" in ftype or "SINK" in ftype or "WASH" in ftype:
            sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
            sb.add_ellipse(
                center=(0.0, 0.0),
                major_axis=(hw * 0.72, 0.0),
                ratio=max(0.45, min(0.95, hd / max(hw, 1e-6))),
                dxfattribs={"layer": lyr},
            )
            sb.add_circle((0.0, 0.0), min(w, d) * 0.07, dxfattribs={"layer": lyr})
        elif "SHOWER" in ftype:
            sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
            sb.add_line((-hw, -hd), (hw, hd), dxfattribs={"layer": lyr})
            sb.add_line((-hw, hd), (hw, -hd), dxfattribs={"layer": lyr})
            sb.add_circle((0.0, 0.0), min(w, d) * 0.14, dxfattribs={"layer": lyr})
        else:
            sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
    ref = ctx.msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": lyr, "rotation": rot})
    attach_xdata(ref, tag, "IfcSanitaryTerminal")
    ctx.record_pts(tag, rotated_rect(cx, cy, w, d, rot))


def _is_structural_slab(slab: Dict[str, Any]) -> bool:
    tag = str(slab.get("tag", "")).upper()
    mat = str(slab.get("material", "")).upper()
    if "FLOOR_FINISH" in mat or "CONCRETE_ROAD" in mat:
        return False
    if "APRON" in tag or "STEP" in tag or "ROAD" in tag:
        return False
    if tag.startswith("STR-SLAB-") or "CONC_STR" in mat:
        return True
    return True


def _draw_slab_span_symbol(
    ctx: DxfRenderContext,
    pts: List[Tuple[float, float]],
    layer: str,
) -> None:
    """Draw a subtle 2-way cast-in-place slab cross symbol inside a structural slab rectangle."""
    if len(pts) < 3:
        return
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    w, h = x1 - x0, y1 - y0
    if w < 1.0 * ctx.unit_scale or h < 1.0 * ctx.unit_scale:
        return
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    ax = min(w * 0.28, 0.70 * ctx.unit_scale)
    ay = min(h * 0.28, 0.70 * ctx.unit_scale)
    ah = 0.08 * ctx.unit_scale
    # Two-way short double-headed arrows (skip center gap for label)
    gap_x = min(ax * 0.45, 0.32 * ctx.unit_scale)
    gap_y = min(ay * 0.45, 0.26 * ctx.unit_scale)
    if ax > gap_x + ah * 1.2:
        ctx.msp.add_line((cx - ax, cy), (cx - gap_x, cy), dxfattribs={"layer": layer})
        ctx.msp.add_line((cx + gap_x, cy), (cx + ax, cy), dxfattribs={"layer": layer})
        ctx.msp.add_lwpolyline([(cx - ax + ah, cy + ah * 0.55), (cx - ax, cy), (cx - ax + ah, cy - ah * 0.55)], close=False, dxfattribs={"layer": layer})
        ctx.msp.add_lwpolyline([(cx + ax - ah, cy + ah * 0.55), (cx + ax, cy), (cx + ax - ah, cy - ah * 0.55)], close=False, dxfattribs={"layer": layer})
    if ay > gap_y + ah * 1.2:
        ctx.msp.add_line((cx, cy - ay), (cx, cy - gap_y), dxfattribs={"layer": layer})
        ctx.msp.add_line((cx, cy + gap_y), (cx, cy + ay), dxfattribs={"layer": layer})
        ctx.msp.add_lwpolyline([(cx - ah * 0.55, cy - ay + ah), (cx, cy - ay), (cx + ah * 0.55, cy - ay + ah)], close=False, dxfattribs={"layer": layer})
        ctx.msp.add_lwpolyline([(cx - ah * 0.55, cy + ay - ah), (cx, cy + ay), (cx + ah * 0.55, cy + ay - ah)], close=False, dxfattribs={"layer": layer})


def draw_slabs(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcSlab"):
        return
    slab_layer = ctx.layer_map["slab_outline"]
    for slab in ctx.resolved.get("slabs", []):
        tag_u = str(slab.get("tag", "")).upper()
        if ctx.is_foundation_plan:
            # On Foundation Plan (S-101), exclude road/apron/step/parking/finish slabs so footings stay crisp
            if not ctx.match_storey(slab) or not _is_structural_slab(slab) or "PARK" in tag_u:
                continue
        elif ctx.is_ground_beam_plan:
            # Ground Beam plan shows first-floor structural slabs sitting on GB beams
            if not (ctx.is_ground_floor_slab(slab) and _is_structural_slab(slab)):
                continue
        elif ctx.is_struct_sheet:
            if not ctx.match_storey(slab) or not _is_structural_slab(slab):
                continue
        else:
            if not ctx.match_storey(slab):
                continue
        pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in slab.get("boundary", [])]
        if len(pts) >= 3:
            ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": slab_layer})
            attach_xdata(ent, slab.get("tag"), "IfcSlab")
            ctx.record_pts(slab.get("tag"), pts)


def _chain_segments(
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]],
    tol: float = 1e-3,
) -> List[List[Tuple[float, float]]]:
    """Chain unordered 2D line segments into continuous polylines."""
    remaining = list(segs)
    chains: List[List[Tuple[float, float]]] = []
    while remaining:
        a, b = remaining.pop(0)
        chain = [a, b]
        extended = True
        while extended:
            extended = False
            for idx, (sa, sb) in enumerate(remaining):
                if math.hypot(sa[0] - chain[-1][0], sa[1] - chain[-1][1]) <= tol:
                    chain.append(sb)
                    remaining.pop(idx)
                    extended = True
                    break
                if math.hypot(sb[0] - chain[-1][0], sb[1] - chain[-1][1]) <= tol:
                    chain.append(sa)
                    remaining.pop(idx)
                    extended = True
                    break
                if math.hypot(sb[0] - chain[0][0], sb[1] - chain[0][1]) <= tol:
                    chain.insert(0, sa)
                    remaining.pop(idx)
                    extended = True
                    break
                if math.hypot(sa[0] - chain[0][0], sa[1] - chain[0][1]) <= tol:
                    chain.insert(0, sb)
                    remaining.pop(idx)
                    extended = True
                    break
        chains.append(chain)
    return chains


def _offset_polyline_ribbon(
    pts: List[Tuple[float, float]],
    thickness: float,
) -> List[Tuple[float, float]]:
    """Build a single closed ribbon polygon by offsetting a polyline left & right with mitered corners."""
    if len(pts) < 2:
        return []
    half = thickness / 2.0
    # Compute unit tangents and left normals per segment
    norms: List[Tuple[float, float]] = []
    dirs: List[Tuple[float, float]] = []
    for i in range(len(pts) - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        ux, uy = dx / length, dy / length
        dirs.append((ux, uy))
        norms.append((-uy, ux))
    if not dirs:
        return []

    left_pts: List[Tuple[float, float]] = []
    right_pts: List[Tuple[float, float]] = []
    for i, p in enumerate(pts):
        if i == 0:
            nx, ny = norms[0]
            left_pts.append((p[0] + nx * half, p[1] + ny * half))
            right_pts.append((p[0] - nx * half, p[1] - ny * half))
        elif i == len(pts) - 1:
            nx, ny = norms[-1]
            left_pts.append((p[0] + nx * half, p[1] + ny * half))
            right_pts.append((p[0] - nx * half, p[1] - ny * half))
        else:
            n0 = norms[min(i - 1, len(norms) - 1)]
            n1 = norms[min(i, len(norms) - 1)]
            mx, my = n0[0] + n1[0], n0[1] + n1[1]
            mlen = math.hypot(mx, my)
            if mlen < 1e-6:
                left_pts.append((p[0] + n1[0] * half, p[1] + n1[1] * half))
                right_pts.append((p[0] - n1[0] * half, p[1] - n1[1] * half))
            else:
                mx, my = mx / mlen, my / mlen
                dot = max(0.35, mx * n1[0] + my * n1[1])  # miter clamp for acute turns
                scale = half / dot
                left_pts.append((p[0] + mx * scale, p[1] + my * scale))
                right_pts.append((p[0] - mx * scale, p[1] - my * scale))
    return left_pts + list(reversed(right_pts))


def _draw_mitered_rails(
    ctx: DxfRenderContext,
    raw_rails: List[Any],
    layer: str,
    tag: str | None,
    ifc_class: str,
    thickness_m: float = 0.05,
) -> None:
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for seg in raw_rails or []:
        if isinstance(seg, (list, tuple)) and len(seg) == 2:
            p1 = (float(seg[0][0]) * ctx.unit_scale, float(seg[0][1]) * ctx.unit_scale)
            p2 = (float(seg[1][0]) * ctx.unit_scale, float(seg[1][1]) * ctx.unit_scale)
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) > 1e-4:
                segs.append((p1, p2))
    if not segs:
        return
    tol = max(0.01 * ctx.unit_scale, 1e-3)
    rail_thick = thickness_m * ctx.unit_scale
    for chain in _chain_segments(segs, tol=tol):
        ribbon = _offset_polyline_ribbon(chain, rail_thick)
        if len(ribbon) >= 4:
            ent = ctx.msp.add_lwpolyline(ribbon, close=True, dxfattribs={"layer": layer})
            attach_xdata(ent, tag, ifc_class)
            ctx.record_pts(tag, ribbon)


def _draw_slope_arrow(
    ctx: DxfRenderContext,
    a0: Tuple[float, float],
    a1: Tuple[float, float],
    slope_txt: str,
    lbl_h: float,
    layer: str,
    tag: str | None,
) -> None:
    dx, dy = a1[0] - a0[0], a1[1] - a0[1]
    span = math.hypot(dx, dy)
    if span < 1e-6:
        return
    ux, uy = dx / span, dy / span
    nx, ny = -uy, ux
    ah = min(span * 0.16, 0.28 * ctx.unit_scale)
    al = ctx.msp.add_line(a0, a1, dxfattribs={"layer": layer})
    attach_xdata(al, tag, "IfcRoof")
    ctx.msp.add_lwpolyline(
        [
            (a1[0] - ux * ah + nx * ah * 0.55, a1[1] - uy * ah + ny * ah * 0.55),
            a1,
            (a1[0] - ux * ah - nx * ah * 0.55, a1[1] - uy * ah - ny * ah * 0.55),
        ],
        close=False,
        dxfattribs={"layer": layer},
    )
    rot_txt = 0.0 if abs(ux) >= abs(uy) else 90.0
    if rot_txt == 0.0:
        txt_pt = ((a0[0] + a1[0]) / 2.0, (a0[1] + a1[1]) / 2.0 + lbl_h * 0.90)
    else:
        txt_pt = ((a0[0] + a1[0]) / 2.0 + lbl_h * 0.90, (a0[1] + a1[1]) / 2.0)
    st_ent = ctx.msp.add_text(
        slope_txt,
        dxfattribs={"layer": layer, "style": ctx.ts_name, "height": lbl_h, "rotation": rot_txt},
    )
    st_ent.set_placement(txt_pt, align=TextEntityAlignment.MIDDLE_CENTER)


def _line_intersection_2d(
    p1: Tuple[float, float],
    d1: Tuple[float, float],
    p2: Tuple[float, float],
    d2: Tuple[float, float],
) -> Tuple[float, float]:
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(denom) < 1e-12:
        return p1
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / denom
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _split_segment_by_rect(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    rect: Tuple[float, float, float, float],
) -> Tuple[List[Tuple[Tuple[float, float], Tuple[float, float]]], List[Tuple[Tuple[float, float], Tuple[float, float]]]]:
    """Split segment (p1, p2) into (outside_segs, inside_segs) relative to axis-aligned rect (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = rect
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p1[0] - x0), (dx, x1 - p1[0]), (-dy, p1[1] - y0), (dy, y1 - p1[1])):
        if abs(p) < 1e-12:
            if q < 0.0:
                return [(p1, p2)], []
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return [(p1, p2)], []
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return [(p1, p2)], []
                if r < t1:
                    t1 = r
    if t1 - t0 < 1e-6:
        return [(p1, p2)], []

    def _lerp(t: float) -> Tuple[float, float]:
        return (p1[0] + dx * t, p1[1] + dy * t)

    outside: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    if t0 > 1e-6:
        outside.append((p1, _lerp(t0)))
    if t1 < 1.0 - 1e-6:
        outside.append((_lerp(t1), p2))
    inside = [(_lerp(t0), _lerp(t1))]
    return outside, inside


def _split_segment_by_rects(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    rects: List[Tuple[float, float, float, float]],
) -> Tuple[List[Tuple[Tuple[float, float], Tuple[float, float]]], List[Tuple[Tuple[float, float], Tuple[float, float]]]]:
    if not rects:
        return [(p1, p2)], []
    visible = [(p1, p2)]
    hidden: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for rect in rects:
        next_visible: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
        for sa, sb in visible:
            out_s, in_s = _split_segment_by_rect(sa, sb, rect)
            next_visible.extend(out_s)
            hidden.extend(in_s)
        visible = next_visible
    return visible, hidden


def _emit_clipped_line(
    ctx: DxfRenderContext,
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    higher_rects: List[Tuple[float, float, float, float]],
    layer: str,
    tag: str | None,
    ifc_class: str,
    deferred_hidden: List[Tuple[Tuple[float, float], Tuple[float, float], str, str | None, str]],
) -> None:
    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-6:
        return
    vis_segs, hid_segs = _split_segment_by_rects(p1, p2, higher_rects)
    for sa, sb in vis_segs:
        ent = ctx.msp.add_line(sa, sb, dxfattribs={"layer": layer})
        attach_xdata(ent, tag, ifc_class)
    for sa, sb in hid_segs:
        deferred_hidden.append((sa, sb, layer, tag, ifc_class))


def _offset_closed_loop(pts: List[Tuple[float, float]], offset: float) -> List[Tuple[float, float]]:
    """Offset a closed 2D polygon loop (e.g. gutter centerline) with exact mitered corners."""
    n = len(pts)
    if n < 3:
        return list(pts)
    # Remove closing duplicate vertex if present
    if math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) < 1e-6:
        pts = pts[:-1]
        n = len(pts)
    if n < 3:
        return list(pts)
    # Compute signed area to orient outward normal consistently
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sign = 1.0 if area2 >= 0 else -1.0
    out_pts: List[Tuple[float, float]] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        d1x, d1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        l1 = math.hypot(d1x, d1y) or 1.0
        u1 = (d1x / l1, d1y / l1)
        n1 = (sign * u1[1], -sign * u1[0])  # outward normal
        d2x, d2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l2 = math.hypot(d2x, d2y) or 1.0
        u2 = (d2x / l2, d2y / l2)
        n2 = (sign * u2[1], -sign * u2[0])
        a1 = (p_curr[0] + n1[0] * offset, p_curr[1] + n1[1] * offset)
        a2 = (p_curr[0] + n2[0] * offset, p_curr[1] + n2[1] * offset)
        out_pts.append(_line_intersection_2d(a1, u1, a2, u2))
    return out_pts


def _hip_double_line_segments(
    ex0: float,
    ey0: float,
    ex1: float,
    ey1: float,
    is_y_ridge: bool,
    ridge_w: float,
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """
    Build AutoCAD OFFSET+TRIM style double-line segments for a rectangular hip roof.
    Returns exact trimmed line pairs with clean mitered Y-junctions at both ridge ends
    and clean trims at all 4 eave corners (zero crossing stubs).
    """
    hw = ridge_w / 2.0
    cx, cy = (ex0 + ex1) / 2.0, (ey0 + ey1) / 2.0
    w, h = ex1 - ex0, ey1 - ey0
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

    def _build_y_hip(bx0: float, by0: float, bx1: float, by1: float) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
        bcx = (bx0 + bx1) / 2.0
        bw = bx1 - bx0
        inset = bw / 2.0
        r1 = (bcx, by0 + inset)
        r2 = (bcx, by1 - inset)
        s_list: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

        # Unit directions & perpendiculars for the 4 hips (from ridge apex -> eave corner)
        def _hip_pair(apex: Tuple[float, float], corner: Tuple[float, float], sx: float, sy: float) -> Tuple[Tuple[Tuple[float, float], Tuple[float, float]], Tuple[Tuple[float, float], Tuple[float, float]]]:
            dx, dy = corner[0] - apex[0], corner[1] - apex[1]
            ln = math.hypot(dx, dy)
            ux, uy = dx / ln, dy / ln
            # Perpendicular normal pointing toward the main ridge side (inner) vs eave tip (outer)
            nx, ny = -uy, ux
            # Choose inner normal so dot with (0, -sy) > 0? Wait: inner side is toward vertical ridge y-axis!
            # Test point toward vertical ridge: x shifts toward bcx => sign of (bcx - mid_x) = -sx
            # We want inner offset to be the one CLOSER to the side wall (moving toward main ridge y-center)
            # In Y-ridge: south hips go down (sy=-1), main ridge goes UP (+y), so inner offset has ny > 0!
            # North hips go up (sy=+1), main ridge goes DOWN (-y), so inner offset has ny < 0!
            if ny * (-sy) < 0:
                nx, ny = -nx, -ny
            p_in = (apex[0] + nx * hw, apex[1] + ny * hw)
            p_out = (apex[0] - nx * hw, apex[1] - ny * hw)
            # Intersect inner line with main ridge side line (x = bcx + sx * hw)
            in_apex = _line_intersection_2d(p_in, (ux, uy), (bcx + sx * hw, apex[1]), (0.0, 1.0))
            # Intersect outer line with centerline (x = bcx)
            out_apex = _line_intersection_2d(p_out, (ux, uy), (bcx, apex[1]), (0.0, 1.0))
            # Trim at eave edges: inner line hits vertical side eave (x = corner_x), outer line hits horizontal eave (y = corner_y)
            eave_x = bx0 if sx < 0 else bx1
            eave_y = by0 if sy < 0 else by1
            in_eave = _line_intersection_2d(p_in, (ux, uy), (eave_x, corner[1]), (0.0, 1.0))
            out_eave = _line_intersection_2d(p_out, (ux, uy), (corner[0], eave_y), (1.0, 0.0))
            return (in_apex, in_eave), (out_apex, out_eave)

        sw_in, sw_out = _hip_pair(r1, (bx0, by0), -1.0, -1.0)
        se_in, se_out = _hip_pair(r1, (bx1, by0), +1.0, -1.0)
        nw_in, nw_out = _hip_pair(r2, (bx0, by1), -1.0, +1.0)
        ne_in, ne_out = _hip_pair(r2, (bx1, by1), +1.0, +1.0)

        # Trimmed main ridge side lines (connecting SW_in_apex <-> NW_in_apex and SE_in_apex <-> NE_in_apex)
        s_list.append((sw_in[0], nw_in[0]))
        s_list.append((se_in[0], ne_in[0]))
        # 4 double-line hip ridges (no internal crossing lines at apex!)
        s_list.extend([sw_in, sw_out, se_in, se_out, nw_in, nw_out, ne_in, ne_out])
        return s_list

    if is_y_ridge:
        return _build_y_hip(ex0, ey0, ex1, ey1)
    # For X-ridge, rotate coordinate frame 90° (swap x/y), build, then swap back
    swapped = _build_y_hip(ey0, ex0, ey1, ex1)
    return [((a[1], a[0]), (b[1], b[0])) for a, b in swapped]


def _draw_roof_gutters_for_roof(
    ctx: DxfRenderContext,
    roof: Dict[str, Any],
    gutter_pipes: List[Dict[str, Any]],
    gutter_layer: str,
    higher_rects: List[Tuple[float, float, float, float]],
    deferred_hidden: List[Tuple[Tuple[float, float], Tuple[float, float], str, str | None, str]],
) -> int:
    """
    Draw rainwater gutters by chaining connected segments into continuous polylines
    and offsetting inward/outward with mitered corners (no overlapping box corners).
    Segments hidden beneath higher roofs are deferred to be drawn DASHED.
    """
    roof_elev = roof.get("elevation")
    roof_storey = roof.get("storey")
    matched: List[Tuple[Tuple[float, float], Tuple[float, float], float, str | None]] = []
    for pipe in gutter_pipes:
        sp = pipe.get("start_point")
        ep = pipe.get("end_point")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2):
            continue
        p_storey = pipe.get("storey")
        p_z = float(sp[2]) if len(sp) >= 3 else None
        same_storey = roof_storey is not None and p_storey == roof_storey
        same_elev = roof_elev is not None and p_z is not None and abs(p_z - float(roof_elev)) < 0.60
        if not (same_storey or same_elev):
            continue
        p1 = (float(sp[0]) * ctx.unit_scale, float(sp[1]) * ctx.unit_scale)
        p2 = (float(ep[0]) * ctx.unit_scale, float(ep[1]) * ctx.unit_scale)
        width = max(float(pipe.get("nominal_diameter", 0.15) or 0.15), 0.12) * ctx.unit_scale
        matched.append((p1, p2, width, pipe.get("tag")))

    if not matched:
        return 0

    tol = max(0.05 * ctx.unit_scale, 1e-3)
    raw_segs = [(m[0], m[1]) for m in matched]
    chains = _chain_segments(raw_segs, tol=tol)
    width = matched[0][2]
    half_w = width / 2.0
    gtag = matched[0][3]

    for chain in chains:
        is_closed = len(chain) >= 4 and math.hypot(chain[0][0] - chain[-1][0], chain[0][1] - chain[-1][1]) <= tol
        if is_closed:
            outer_loop = _offset_closed_loop(chain, half_w)
            inner_loop = _offset_closed_loop(chain, -half_w)
            ctx.record_pts(gtag, outer_loop)
            for loop in (outer_loop, inner_loop):
                if not higher_rects:
                    pl = ctx.msp.add_lwpolyline(loop, close=True, dxfattribs={"layer": gutter_layer})
                    attach_xdata(pl, gtag, "IfcPipeSegment")
                else:
                    for i in range(len(loop)):
                        _emit_clipped_line(
                            ctx, loop[i], loop[(i + 1) % len(loop)],
                            higher_rects, gutter_layer, gtag, "IfcPipeSegment", deferred_hidden,
                        )
        else:
            # Open gutter polyline -> offset left & right and close ends
            ribbon = _offset_polyline_ribbon(chain, width)
            if len(ribbon) >= 4:
                ctx.record_pts(gtag, ribbon)
                if not higher_rects:
                    pl = ctx.msp.add_lwpolyline(ribbon, close=True, dxfattribs={"layer": gutter_layer})
                    attach_xdata(pl, gtag, "IfcPipeSegment")
                else:
                    for i in range(len(ribbon)):
                        _emit_clipped_line(
                            ctx, ribbon[i], ribbon[(i + 1) % len(ribbon)],
                            higher_rects, gutter_layer, gtag, "IfcPipeSegment", deferred_hidden,
                        )
    return len(matched)


def draw_roof_downspouts(ctx: DxfRenderContext) -> None:
    """
    On roof plan sheets (architectural A-110), do NOT draw under-eave elbow pipe runs.
    Instead, draw a clean drain-hole circle directly ON the gutter centerline
    at each downspout inlet point (from RW-DS-*-ELBOW45 start_point, else *-VERT).
    """
    if not ctx.is_roof_plan or ctx.is_struct_sheet:
        return
    pipes = ctx.resolved.get("pipes", []) or []
    gutter_layer = ctx.layer_map.get("gutter", ctx.layer_map["roof"])
    lbl_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.72

    # Prefer exact gutter inlet coordinates from ELBOW45 start_point; fallback to VERT start_point
    inlets: Dict[str, Tuple[Tuple[float, float], float, str]] = {}
    for pipe in pipes:
        tag = str(pipe.get("tag", "")).upper()
        if not tag.startswith("RW-DS-"):
            continue
        sp = pipe.get("start_point")
        if not (isinstance(sp, (list, tuple)) and len(sp) >= 2):
            continue
        pt = (float(sp[0]) * ctx.unit_scale, float(sp[1]) * ctx.unit_scale)
        base = re.sub(r"-(ELBOW45|ELBOW|VERT|TAIL)$", "", tag)
        diam = max(float(pipe.get("nominal_diameter", 0.075) or 0.075), 0.075) * ctx.unit_scale
        if tag.endswith("-ELBOW45") or tag.endswith("-ELBOW"):
            inlets[base] = (pt, diam, str(pipe.get("tag")))
        elif tag.endswith("-VERT") and base not in inlets:
            inlets[base] = (pt, diam, str(pipe.get("tag")))

    for base, (pt, diam, raw_tag) in inlets.items():
        r = max(diam * 1.45, 0.13 * ctx.unit_scale)
        circ = ctx.msp.add_circle(pt, r, dxfattribs={"layer": gutter_layer})
        attach_xdata(circ, raw_tag, "IfcPipeSegment")
        ctx.msp.add_circle(pt, r * 0.32, dxfattribs={"layer": gutter_layer})
        ctx.record_pts(raw_tag, [(pt[0] - r, pt[1] - r), (pt[0] + r, pt[1] + r)])
        # Place concise DS label just outside the gutter edge to stay crisp and unobstructed
        side_sign = -1.0 if pt[0] < 5.0 * ctx.unit_scale else 1.0
        dt = ctx.msp.add_text("DS", dxfattribs={"layer": gutter_layer, "style": ctx.ts_name, "height": lbl_h})
        dt.set_placement((pt[0] + side_sign * (r + lbl_h * 1.45), pt[1]), align=TextEntityAlignment.MIDDLE_CENTER)


def _compute_roof_eave_pts(roof: Dict[str, Any], unit_scale: float) -> List[Tuple[float, float]]:
    raw_pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in roof.get("boundary", [])]
    if len(raw_pts) < 3:
        return []
    xs = [p[0] for p in raw_pts]
    ys = [p[1] for p in raw_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    default_oh = float(roof.get("overhang", 0.0) or 0.0)
    oh_edges = roof.get("overhang_edges") or {}
    if isinstance(oh_edges, dict) and oh_edges:
        oh_l = float(oh_edges.get("left", default_oh)) * unit_scale
        oh_r = float(oh_edges.get("right", default_oh)) * unit_scale
        oh_f = float(oh_edges.get("front", default_oh)) * unit_scale
        oh_b = float(oh_edges.get("rear", default_oh)) * unit_scale
    else:
        oh_l = oh_r = oh_f = oh_b = default_oh * unit_scale
    if len(raw_pts) == 4 and (oh_l > 0 or oh_r > 0 or oh_f > 0 or oh_b > 0):
        return [
            (min_x - oh_l, min_y - oh_f),
            (max_x + oh_r, min_y - oh_f),
            (max_x + oh_r, max_y + oh_b),
            (min_x - oh_l, max_y + oh_b),
        ]
    return raw_pts


def _draw_roof_framing_members(
    ctx: DxfRenderContext,
    roof: Dict[str, Any],
    pts: List[Tuple[float, float]],
    truss_layer: str,
    higher_rects: List[Tuple[float, float, float, float]],
    rafter_spacing_m: float = 1.00,
    purlin_spacing_m: float = 0.35,
) -> None:
    """
    Generate deterministic rafters (@1.00 m), purlins (@0.35 m), ridge & hip rafters
    on layer S-TRUSS for a rectangular HIP or GABLE roof. Clips lower-roof framing
    against higher overlapping roofs so two roofs stay crisp and legible.
    """
    if len(pts) != 4:
        return
    tag = roof.get("tag")
    ex0, ex1 = min(p[0] for p in pts), max(p[0] for p in pts)
    ey0, ey1 = min(p[1] for p in pts), max(p[1] for p in pts)
    w, h = ex1 - ex0, ey1 - ey0
    if w < 0.5 * ctx.unit_scale or h < 0.5 * ctx.unit_scale:
        return
    cx_r, cy_r = (ex0 + ex1) / 2.0, (ey0 + ey1) / 2.0
    rtype = str(roof.get("roof_type", "")).upper()
    orient = str(roof.get("ridge_orientation", "")).upper()
    is_y_ridge = orient == "Y" or (orient != "X" and h >= w)
    rafter_sp = rafter_spacing_m * ctx.unit_scale
    purlin_sp = purlin_spacing_m * ctx.unit_scale

    def _emit_seg(p1: Tuple[float, float], p2: Tuple[float, float], color: int) -> None:
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-4:
            return
        vis_segs, _ = _split_segment_by_rects(p1, p2, higher_rects)
        for sa, sb in vis_segs:
            ent = ctx.msp.add_line(sa, sb, dxfattribs={"layer": truss_layer, "color": color})
            attach_xdata(ent, tag, "IfcMember")

    # Color coding inside S-TRUSS: ridge/hip=cyan(4), rafters=cyan(4), purlins=dark-cyan/slate(140)
    if "GABLE" in rtype:
        if is_y_ridge:
            # Ridge along Y
            _emit_seg((cx_r, ey0), (cx_r, ey1), color=4)
            # Rafters along X (full span eave-to-eave, spaced along Y @1.00 m)
            n_raf = max(2, int(round(h / rafter_sp)))
            for i in range(n_raf + 1):
                y = ey0 + (h * i / n_raf)
                _emit_seg((ex0, y), (ex1, y), color=4)
            # Purlins parallel to ridge (Y), spaced across both half-slopes @0.35 m
            half_w = w / 2.0
            n_pur = max(2, int(round(half_w / purlin_sp)))
            for i in range(1, n_pur):
                d = half_w * i / n_pur
                _emit_seg((cx_r - d, ey0), (cx_r - d, ey1), color=140)
                _emit_seg((cx_r + d, ey0), (cx_r + d, ey1), color=140)
        else:
            # Ridge along X
            _emit_seg((ex0, cy_r), (ex1, cy_r), color=4)
            n_raf = max(2, int(round(w / rafter_sp)))
            for i in range(n_raf + 1):
                x = ex0 + (w * i / n_raf)
                _emit_seg((x, ey0), (x, ey1), color=4)
            half_h = h / 2.0
            n_pur = max(2, int(round(half_h / purlin_sp)))
            for i in range(1, n_pur):
                d = half_h * i / n_pur
                _emit_seg((ex0, cy_r - d), (ex1, cy_r - d), color=140)
                _emit_seg((ex0, cy_r + d), (ex1, cy_r + d), color=140)
    elif "HIP" in rtype:
        if is_y_ridge:
            inset = w / 2.0
            r1, r2 = (cx_r, ey0 + inset), (cx_r, ey1 - inset)
            # Ridge + 4 hip rafters
            for ha, hb in [(r1, r2), (r1, (ex0, ey0)), (r1, (ex1, ey0)), (r2, (ex0, ey1)), (r2, (ex1, ey1))]:
                _emit_seg(ha, hb, color=4)
            # Concentric purlins around all 4 hip faces (@0.35 m from eave inward to ridge)
            n_pur = max(2, int(round(inset / purlin_sp)))
            for i in range(1, n_pur):
                d = inset * i / n_pur
                loop = [
                    (ex0 + d, ey0 + d),
                    (ex1 - d, ey0 + d),
                    (ex1 - d, ey1 - d),
                    (ex0 + d, ey1 - d),
                ]
                for k in range(4):
                    _emit_seg(loop[k], loop[(k + 1) % 4], color=140)
            # Common & jack rafters (West/East horizontal @1.00 m, trimmed to hip lines)
            n_y = max(2, int(round(h / rafter_sp)))
            for i in range(1, n_y):
                y = ey0 + h * i / n_y
                if y < r1[1]:
                    dx_hip = y - ey0
                    _emit_seg((ex0, y), (ex0 + dx_hip, y), color=4)
                    _emit_seg((ex1 - dx_hip, y), (ex1, y), color=4)
                elif y > r2[1]:
                    dx_hip = ey1 - y
                    _emit_seg((ex0, y), (ex0 + dx_hip, y), color=4)
                    _emit_seg((ex1 - dx_hip, y), (ex1, y), color=4)
                else:
                    _emit_seg((ex0, y), (ex1, y), color=4)
            # Jack rafters on South/North hip triangles (vertical @1.00 m, trimmed to hip lines)
            n_x = max(2, int(round(w / rafter_sp)))
            for i in range(1, n_x):
                x = ex0 + w * i / n_x
                dy_hip = min(x - ex0, ex1 - x)
                if dy_hip > 0.05 * ctx.unit_scale:
                    _emit_seg((x, ey0), (x, ey0 + dy_hip), color=4)
                    _emit_seg((x, ey1 - dy_hip), (x, ey1), color=4)
        else:
            inset = h / 2.0
            r1, r2 = (ex0 + inset, cy_r), (ex1 - inset, cy_r)
            for ha, hb in [(r1, r2), (r1, (ex0, ey0)), (r1, (ex0, ey1)), (r2, (ex1, ey0)), (r2, (ex1, ey1))]:
                _emit_seg(ha, hb, color=4)
            n_pur = max(2, int(round(inset / purlin_sp)))
            for i in range(1, n_pur):
                d = inset * i / n_pur
                loop = [
                    (ex0 + d, ey0 + d),
                    (ex1 - d, ey0 + d),
                    (ex1 - d, ey1 - d),
                    (ex0 + d, ey1 - d),
                ]
                for k in range(4):
                    _emit_seg(loop[k], loop[(k + 1) % 4], color=140)
            n_x = max(2, int(round(w / rafter_sp)))
            for i in range(1, n_x):
                x = ex0 + w * i / n_x
                if x < r1[0]:
                    dy_hip = x - ex0
                    _emit_seg((x, ey0), (x, ey0 + dy_hip), color=4)
                    _emit_seg((x, ey1 - dy_hip), (x, ey1), color=4)
                elif x > r2[0]:
                    dy_hip = ex1 - x
                    _emit_seg((x, ey0), (x, ey0 + dy_hip), color=4)
                    _emit_seg((x, ey1 - dy_hip), (x, ey1), color=4)
                else:
                    _emit_seg((x, ey0), (x, ey1), color=4)
            n_y = max(2, int(round(h / rafter_sp)))
            for i in range(1, n_y):
                y = ey0 + h * i / n_y
                dx_hip = min(y - ey0, ey1 - y)
                if dx_hip > 0.05 * ctx.unit_scale:
                    _emit_seg((ex0, y), (ex0 + dx_hip, y), color=4)
                    _emit_seg((ex1 - dx_hip, y), (ex1, y), color=4)


def draw_roofs(ctx: DxfRenderContext) -> None:
    # Draw roofs on roof sheets (ALL storeys, sorted low->high; overlapped lower roof parts drawn DASHED!),
    # AND lower roofs belonging to the current floor plan storey (e.g. front gable roof on FL2)
    is_floor_arch = ctx.is_arch_sheet and ctx.sheet_spec.get("view_type") == "floor_plan"
    is_roof_plan = ctx.is_roof_plan
    is_struct_roof = ctx.is_struct_sheet and is_roof_plan
    if not (is_floor_arch or is_roof_plan or ctx.includes_class("IfcRoof")):
        return
    roof_layer = ctx.layer_map["roof"]
    gutter_layer = ctx.layer_map.get("gutter", roof_layer)

    roofs = list(ctx.resolved.get("roofs", []) or [])
    if is_roof_plan:
        roofs.sort(key=lambda r: float(r.get("elevation", 0.0) or 0.0))
    else:
        roofs = [r for r in roofs if ctx.match_storey(r)]

    # Structural roof framing plan (S-110): draw roof outlines DASHED + deterministic rafters & purlins on S-TRUSS
    # (no WIPEOUT masking steel columns/beams, no gutters/DS, no SLOPE arrows)
    if is_struct_roof:
        truss_layer = ctx.layer_map.get("truss", ctx.layer_map.get("member", roof_layer))
        ltscale_ref = 0.35 * ctx.unit_scale
        roof_pts_s = [_compute_roof_eave_pts(r, ctx.unit_scale) for r in roofs]
        roof_rects_s: List[Tuple[float, float, float, float] | None] = [
            (min(p[0] for p in rp), min(p[1] for p in rp), max(p[0] for p in rp), max(p[1] for p in rp))
            if len(rp) >= 3 else None
            for rp in roof_pts_s
        ]
        for r_idx, roof in enumerate(roofs):
            pts = roof_pts_s[r_idx]
            if len(pts) < 3:
                continue
            cur_elev = float(roof.get("elevation", 0.0) or 0.0)
            higher_rects = [
                roof_rects_s[j]
                for j in range(r_idx + 1, len(roofs))
                if roof_rects_s[j] is not None and float(roofs[j].get("elevation", 0.0) or 0.0) > cur_elev + 1e-3
            ]
            ent = ctx.msp.add_lwpolyline(
                pts, close=True, dxfattribs={"layer": roof_layer, "linetype": "DASHED", "ltscale": ltscale_ref}
            )
            attach_xdata(ent, roof.get("tag"), "IfcRoof")
            ctx.record_pts(roof.get("tag"), pts)
            _draw_roof_framing_members(ctx, roof, pts, truss_layer, higher_rects)
        return

    # Precompute eave boxes for all roofs so lower roofs know which parts are hidden under higher roofs
    roof_pts_list = [_compute_roof_eave_pts(r, ctx.unit_scale) for r in roofs]
    roof_rects: List[Tuple[float, float, float, float] | None] = []
    for pts in roof_pts_list:
        if len(pts) >= 3:
            roof_rects.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
        else:
            roof_rects.append(None)

    gutter_pipes: List[Dict[str, Any]] = []
    if is_roof_plan:
        gutter_pipes = [
            p for p in (ctx.resolved.get("pipes", []) or [])
            if "GUTTER" in str(p.get("tag", "")).upper()
        ]

    # Collect hidden (overlapped) segments from lower roofs to emit DASHED on top of upper roofs' WIPEOUT
    deferred_hidden: List[Tuple[Tuple[float, float], Tuple[float, float], str, str | None, str]] = []

    for r_idx, roof in enumerate(roofs):
        pts = roof_pts_list[r_idx]
        if len(pts) < 3:
            continue

        # Higher roofs that could overlap this roof
        higher_rects: List[Tuple[float, float, float, float]] = []
        if is_roof_plan:
            cur_elev = float(roof.get("elevation", 0.0) or 0.0)
            for j in range(r_idx + 1, len(roofs)):
                h_rect = roof_rects[j]
                if h_rect is not None and float(roofs[j].get("elevation", 0.0) or 0.0) > cur_elev + 1e-3:
                    higher_rects.append(h_rect)

        # Draw WIPEOUT behind roof so columns / lower roofs underneath are masked
        # (while grids and deferred dashed hidden lines drawn afterwards stay visible)
        if is_floor_arch or is_roof_plan:
            try:
                wo = ctx.msp.add_wipeout(pts, dxfattribs={"layer": roof_layer})
                wo.dxf.layer = roof_layer
            except Exception:
                pass

        ctx.record_pts(roof.get("tag"), pts)
        if not higher_rects:
            ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": roof_layer})
            attach_xdata(ent, roof.get("tag"), "IfcRoof")
        else:
            for i in range(len(pts)):
                _emit_clipped_line(
                    ctx, pts[i], pts[(i + 1) % len(pts)],
                    higher_rects, roof_layer, roof.get("tag"), "IfcRoof", deferred_hidden,
                )

        # Real rainwater gutters (chained polyline + mitered offset)
        drew_real_gutters = 0
        if is_roof_plan and gutter_pipes:
            drew_real_gutters = _draw_roof_gutters_for_roof(
                ctx, roof, gutter_pipes, gutter_layer, higher_rects, deferred_hidden,
            )

        # Draw double-line ridge cap / trimmed double-line hip ridges + outward SLOPE arrows
        rtype = str(roof.get("roof_type", "")).upper()
        pitch_val = roof.get("pitch_deg")
        slope_txt = f"SLOPE {float(pitch_val):.0f}°" if pitch_val is not None else "SLOPE"
        lbl_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
        ridge_w = 0.20 * ctx.unit_scale   # Standard ridge cap width ~20 cm
        gutter_w = 0.15 * ctx.unit_scale  # Standard synthetic gutter width ~15 cm

        if "GABLE" in rtype and len(pts) == 4:
            ex0, ex1 = min(p[0] for p in pts), max(p[0] for p in pts)
            ey0, ey1 = min(p[1] for p in pts), max(p[1] for p in pts)
            orient = str(roof.get("ridge_orientation", "")).upper()
            is_y_ridge = orient == "Y" or (orient != "X" and (ey1 - ey0) >= (ex1 - ex0))
            if is_y_ridge:
                m1 = ((ex0 + ex1) / 2.0, ey0)
                m2 = ((ex0 + ex1) / 2.0, ey1)
                gutters = [
                    ((ex0 - gutter_w / 2.0, ey0), (ex0 - gutter_w / 2.0, ey1)),
                    ((ex1 + gutter_w / 2.0, ey0), (ex1 + gutter_w / 2.0, ey1)),
                ]
            else:
                m1 = (ex0, (ey0 + ey1) / 2.0)
                m2 = (ex1, (ey0 + ey1) / 2.0)
                gutters = [
                    ((ex0, ey0 - gutter_w / 2.0), (ex1, ey0 - gutter_w / 2.0)),
                    ((ex0, ey1 + gutter_w / 2.0), (ex1, ey1 + gutter_w / 2.0)),
                ]
            rq = wall_quad(m1, m2, ridge_w)
            if rq:
                if not higher_rects:
                    rl = ctx.msp.add_lwpolyline(rq, close=True, dxfattribs={"layer": roof_layer})
                    attach_xdata(rl, roof.get("tag"), "IfcRoof")
                else:
                    for i in range(len(rq)):
                        _emit_clipped_line(
                            ctx, rq[i], rq[(i + 1) % len(rq)],
                            higher_rects, roof_layer, roof.get("tag"), "IfcRoof", deferred_hidden,
                        )
            if drew_real_gutters == 0:
                for ga, gb in gutters:
                    gq = wall_quad(ga, gb, gutter_w)
                    if gq:
                        gl = ctx.msp.add_lwpolyline(gq, close=True, dxfattribs={"layer": gutter_layer})
                        attach_xdata(gl, roof.get("tag"), "IfcRoof")

            cx_r, cy_r = (ex0 + ex1) / 2.0, (ey0 + ey1) / 2.0
            for sign in (-1.0, 1.0):
                if is_y_ridge:
                    span = (ex1 - ex0) / 2.0
                    a0 = (cx_r + sign * span * 0.18, cy_r)
                    a1 = (cx_r + sign * span * 0.82, cy_r)
                else:
                    span = (ey1 - ey0) / 2.0
                    a0 = (cx_r, cy_r + sign * span * 0.18)
                    a1 = (cx_r, cy_r + sign * span * 0.82)
                _draw_slope_arrow(ctx, a0, a1, slope_txt, lbl_h, roof_layer, roof.get("tag"))
        elif "HIP" in rtype and len(pts) == 4:
            ex0, ex1 = min(p[0] for p in pts), max(p[0] for p in pts)
            ey0, ey1 = min(p[1] for p in pts), max(p[1] for p in pts)
            w, h = ex1 - ex0, ey1 - ey0
            cx_r, cy_r = (ex0 + ex1) / 2.0, (ey0 + ey1) / 2.0
            orient = str(roof.get("ridge_orientation", "")).upper()
            is_y_ridge = orient == "Y" or (orient != "X" and h >= w)
            if is_y_ridge:
                inset = w / 2.0
                r1, r2 = (cx_r, ey0 + inset), (cx_r, ey1 - inset)
                slope_arrows = [
                    ((cx_r - w * 0.08, cy_r), (cx_r - w * 0.41, cy_r)),
                    ((cx_r + w * 0.08, cy_r), (cx_r + w * 0.41, cy_r)),
                    ((cx_r, r1[1] - inset * 0.22), (cx_r, ey0 + inset * 0.18)),
                    ((cx_r, r2[1] + inset * 0.22), (cx_r, ey1 - inset * 0.18)),
                ]
            else:
                inset = h / 2.0
                r1, r2 = (ex0 + inset, cy_r), (ex1 - inset, cy_r)
                slope_arrows = [
                    ((cx_r, cy_r - h * 0.08), (cx_r, cy_r - h * 0.41)),
                    ((cx_r, cy_r + h * 0.08), (cx_r, cy_r + h * 0.41)),
                    ((r1[0] - inset * 0.22, cy_r), (ex0 + inset * 0.18, cy_r)),
                    ((r2[0] + inset * 0.22, cy_r), (ex1 - inset * 0.18, cy_r)),
                ]
            # AutoCAD OFFSET+TRIM style double-line main ridge & 4 hip ridges
            for ha, hb in _hip_double_line_segments(ex0, ey0, ex1, ey1, is_y_ridge, ridge_w):
                if not higher_rects:
                    hl = ctx.msp.add_line(ha, hb, dxfattribs={"layer": roof_layer})
                    attach_xdata(hl, roof.get("tag"), "IfcRoof")
                else:
                    _emit_clipped_line(
                        ctx, ha, hb, higher_rects, roof_layer, roof.get("tag"), "IfcRoof", deferred_hidden,
                    )
            if is_roof_plan:
                for a0, a1 in slope_arrows:
                    _draw_slope_arrow(ctx, a0, a1, slope_txt, lbl_h, roof_layer, roof.get("tag"))

    # Emit overlapped lower-roof edges, ridges, and gutters as DASHED on top of upper-roof WIPEOUT
    ltscale_hid = 0.35 * ctx.unit_scale
    for sa, sb, lyr, tag, cls_name in deferred_hidden:
        hl = ctx.msp.add_line(sa, sb, dxfattribs={"layer": lyr, "linetype": "DASHED", "ltscale": ltscale_hid})
        attach_xdata(hl, tag, cls_name)


def draw_footings(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcFooting"):
        return
    footing_layer = ctx.layer_map["footing"]
    is_s101 = ctx.is_foundation_plan
    dxf_extra: Dict[str, Any] = {"linetype": "CONTINUOUS"} if is_s101 else {"linetype": "DASHED", "ltscale": 0.35 * ctx.unit_scale}

    for ft in ctx.resolved.get("footings", []):
        if not ctx.match_storey(ft):
            continue
        pts_raw = ft.get("boundary")
        rect: List[Tuple[float, float]] = []
        cx = cy = 0.0
        if isinstance(pts_raw, list) and len(pts_raw) >= 3:
            rect = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in pts_raw]
            cx = sum(p[0] for p in rect) / len(rect)
            cy = sum(p[1] for p in rect) / len(rect)
        else:
            pos = ft.get("position")
            if "x" in ft and "y" in ft:
                cx, cy = float(ft["x"]) * ctx.unit_scale, float(ft["y"]) * ctx.unit_scale
            elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
                cx, cy = float(pos[0]) * ctx.unit_scale, float(pos[1]) * ctx.unit_scale
            else:
                continue
            w = float(ft.get("width", 1.0)) * ctx.unit_scale
            d = float(ft.get("depth", 1.0)) * ctx.unit_scale
            rect = rotated_rect(cx, cy, w, d, float(ft.get("rotation_deg", 0.0)))

        if rect:
            ent = ctx.msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": footing_layer, **dxf_extra})
            attach_xdata(ent, ft.get("tag"), "IfcFooting")
            ctx.record_pts(ft.get("tag"), rect)


def _trim_beam_end_to_columns(
    p: Tuple[float, float],
    other: Tuple[float, float],
    cols: List[Tuple[float, float, float, float]],
    unit_scale: float,
) -> Tuple[float, float]:
    """Shorten beam endpoint `p` along beam direction to the outer face of any column sitting at `p`."""
    dx, dy = other[0] - p[0], other[1] - p[1]
    blen = math.hypot(dx, dy)
    if blen < 1e-6:
        return p
    ux, uy = dx / blen, dy / blen
    tol = 0.08 * unit_scale
    best_shift = 0.0
    for cx, cy, hw, hd in cols:
        if math.hypot(p[0] - cx, p[1] - cy) <= max(hw, hd) + tol:
            # Project half-extents along beam axis (supports orthogonal & angled beams)
            shift = abs(ux) * hw + abs(uy) * hd
            if shift > best_shift:
                best_shift = shift
    if best_shift > 0.0 and best_shift < blen * 0.45:
        return (p[0] + ux * best_shift, p[1] + uy * best_shift)
    return p


def _iter_sheet_beams(ctx: DxfRenderContext) -> List[Dict[str, Any]]:
    beams = ctx.resolved.get("beams", []) or []
    if ctx.is_ground_beam_plan:
        return [b for b in beams if ctx.is_ground_beam_element(b)]
    return [b for b in beams if ctx.match_storey(b)]


def _iter_sheet_columns(ctx: DxfRenderContext) -> List[Dict[str, Any]]:
    cols = ctx.resolved.get("columns", []) or []
    out: List[Dict[str, Any]] = []
    for col in cols:
        if not ctx.match_storey(col):
            continue
        if ctx.is_struct_sheet:
            mat = str(col.get("material", "")).upper()
            tag_u = str(col.get("tag", "")).upper()
            if "WOOD" in mat or "POLE-ELEC" in tag_u:
                continue
        out.append(col)
    return out


def draw_beams(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcBeam"):
        return
    beam_layer = ctx.layer_map["beam_above"]
    sheet_beams = _iter_sheet_beams(ctx)
    if not ctx.is_struct_sheet:
        for beam in sheet_beams:
            s, e = beam["start"], beam["end"]
            p1 = (float(s[0]) * ctx.unit_scale, float(s[1]) * ctx.unit_scale)
            p2 = (float(e[0]) * ctx.unit_scale, float(e[1]) * ctx.unit_scale)
            ent = ctx.msp.add_line(p1, p2, dxfattribs={"layer": beam_layer})
            attach_xdata(ent, beam.get("tag"), "IfcBeam")
            ctx.record_pts(beam.get("tag"), [p1, p2])
        return

    # On structural plans (S-102, S-103): draw double-line beams trimmed to column faces (CONTINUOUS)
    cols = [
        (
            float(c["x"]) * ctx.unit_scale,
            float(c["y"]) * ctx.unit_scale,
            float(c.get("width", 0.2)) * ctx.unit_scale * 0.5,
            float(c.get("depth", 0.2)) * ctx.unit_scale * 0.5,
        )
        for c in _iter_sheet_columns(ctx)
        if "x" in c and "y" in c
    ]
    for beam in sheet_beams:
        s, e = beam["start"], beam["end"]
        p1 = (float(s[0]) * ctx.unit_scale, float(s[1]) * ctx.unit_scale)
        p2 = (float(e[0]) * ctx.unit_scale, float(e[1]) * ctx.unit_scale)
        bw = float(beam.get("width", 0.20) or 0.20) * ctx.unit_scale
        tp1 = _trim_beam_end_to_columns(p1, p2, cols, ctx.unit_scale)
        tp2 = _trim_beam_end_to_columns(p2, p1, cols, ctx.unit_scale)
        quad = wall_quad(tp1, tp2, bw)
        if quad:
            ent = ctx.msp.add_lwpolyline(
                quad,
                close=True,
                dxfattribs={"layer": beam_layer, "linetype": "CONTINUOUS"},
            )
            attach_xdata(ent, beam.get("tag"), "IfcBeam")
            ctx.record_pts(beam.get("tag"), quad)


def draw_walls(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcWall"):
        return
    wall_layer = ctx.layer_map["wall_cut"]
    wall_hatch_cfg = ctx.cfg.get("hatches", {}).get("IfcWall")
    storey_walls = [
        w for w in ctx.resolved.get("walls", [])
        if ctx.match_storey(w) and not is_gable_trim_wall(w)
    ]
    wall_segs: List[Tuple[Tuple[float, float], Tuple[float, float], float]] = [
        (
            (float(w["start"][0]) * ctx.unit_scale, float(w["start"][1]) * ctx.unit_scale),
            (float(w["end"][0]) * ctx.unit_scale, float(w["end"][1]) * ctx.unit_scale),
            float(w.get("thickness", 0.15)) * ctx.unit_scale,
        )
        for w in storey_walls
    ]

    def _endpoint_extend(idx: int, pt: Tuple[float, float], own_thick: float) -> float:
        best = own_thick / 2.0
        tol = max(own_thick * 0.6, 0.02 * ctx.unit_scale)
        for j, (oa, ob, othick) in enumerate(wall_segs):
            if j != idx and point_to_segment_dist(pt, oa, ob) <= tol:
                best = max(best, othick / 2.0)
        return best

    for idx, wall in enumerate(storey_walls):
        tag = wall.get("tag")
        p1, p2, thick = wall_segs[idx]
        arc_pts = wall.get("arc_points") or wall.get("points")
        if isinstance(arc_pts, list) and len(arc_pts) >= 3:
            cpts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in arc_pts]
            ent = ctx.msp.add_lwpolyline(cpts, close=False, dxfattribs={"layer": wall_layer})
            attach_xdata(ent, tag, "IfcWall")
            ctx.record_pts(tag, cpts)
            mid = cpts[len(cpts) // 2]
            nxt = cpts[min(len(cpts) - 1, len(cpts) // 2 + 1)]
            if tag:
                ctx.wall_midpoints[tag] = (mid[0], mid[1], math.degrees(math.atan2(nxt[1] - mid[1], nxt[0] - mid[0])))
            continue

        ext1 = _endpoint_extend(idx, p1, thick)
        ext2 = _endpoint_extend(idx, p2, thick)
        quad = wall_quad(p1, p2, thick, extend_start=ext1, extend_end=ext2)
        if quad:
            ent = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": wall_layer})
            attach_xdata(ent, tag, "IfcWall")
            ctx.record_pts(tag, quad)
            if wall_hatch_cfg:
                h = ctx.msp.add_hatch(color=int(wall_hatch_cfg.get("color", 8)), dxfattribs={"layer": wall_layer})
                pat = str(wall_hatch_cfg.get("pattern", "ANSI31"))
                if pat.upper() == "SOLID":
                    h.set_solid_fill()
                else:
                    h.set_pattern_fill(pat, scale=float(wall_hatch_cfg.get("scale", 20.0)))
                h.paths.add_polyline_path(quad, is_closed=True)
                attach_xdata(h, tag, "IfcWall")
            ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
            if tag:
                ctx.wall_midpoints[tag] = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, ang)


def draw_columns(ctx: DxfRenderContext) -> None:
    # Foundation Plan (S-101) shows stub columns sitting on footings even if sheet_matrix omits IfcColumn
    if not (ctx.includes_class("IfcColumn") or ctx.is_foundation_plan):
        return
    col_layer = ctx.layer_map["column_cut"]
    col_hatch_cfg = ctx.cfg.get("hatches", {}).get("IfcColumn")
    use_col_wipeout = bool(ctx.blocks_cfg.get("columns_wipeout", ctx.blocks_cfg.get("openings_wipeout", True)))
    for col in _iter_sheet_columns(ctx):
        tag = col.get("tag")
        cx, cy = float(col["x"]) * ctx.unit_scale, float(col["y"]) * ctx.unit_scale
        w, d = float(col["width"]) * ctx.unit_scale, float(col["depth"]) * ctx.unit_scale
        rot = float(col.get("rotation_deg", 0.0))
        rect = rotated_rect(cx, cy, w, d, rot)

        if col_hatch_cfg:
            ent = ctx.msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": col_layer})
            attach_xdata(ent, tag, "IfcColumn")
            h = ctx.msp.add_hatch(color=int(col_hatch_cfg.get("color", 8)), dxfattribs={"layer": col_layer})
            pat = str(col_hatch_cfg.get("pattern", "SOLID"))
            if pat.upper() == "SOLID":
                h.set_solid_fill()
            else:
                h.set_pattern_fill(pat, scale=float(col_hatch_cfg.get("scale", 1.0)))
            h.paths.add_polyline_path(rect, is_closed=True)
            attach_xdata(h, tag, "IfcColumn")
        else:
            w_mm = int(round(float(col["width"]) * 1000.0))
            d_mm = int(round(float(col["depth"]) * 1000.0))
            col_blk_name = col.get("dxf_block") or f"DEBIM_COL_{w_mm}x{d_mm}"
            if col_blk_name not in ctx.doc.blocks:
                cb = ctx.doc.blocks.new(name=col_blk_name)
                hw, hd = w / 2.0, d / 2.0
                local_rect = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
                if use_col_wipeout:
                    try:
                        cb.add_wipeout(local_rect, dxfattribs={"layer": col_layer})
                    except Exception:
                        pass
                cb.add_lwpolyline(local_rect, close=True, dxfattribs={"layer": col_layer})
            ref = ctx.msp.add_blockref(col_blk_name, (cx, cy), dxfattribs={"layer": col_layer, "rotation": rot})
            attach_xdata(ref, tag, "IfcColumn")
        ctx.record_pts(tag, rect)


def draw_stairs(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcStair"):
        return
    stair_layer = ctx.layer_map["stair"]
    rail_layer = ctx.layer_map.get("railing", stair_layer)
    rail_thick = 0.05 * ctx.unit_scale
    stair_label_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85

    # Determine target storey elevation so stairs arriving from the storey below also appear with DN arrow
    target_elev: float | None = None
    for st_info in ctx.resolved.get("storeys", []):
        if st_info.get("id") == ctx.target_storey:
            target_elev = float(st_info.get("elevation", 0.0) or 0.0)
            break

    for st in ctx.resolved.get("stairs", []):
        on_lower = ctx.match_storey(st)
        st_pos = st.get("position")
        st_z = float(st_pos[2]) if isinstance(st_pos, (list, tuple)) and len(st_pos) >= 3 else None
        st_h = float(st.get("height", 0.0) or 0.0)
        arrives_here = (
            not on_lower
            and target_elev is not None
            and st_z is not None
            and st_h > 0.5
            and abs((st_z + st_h) - target_elev) < 0.30
        )
        if not on_lower and not arrives_here:
            continue

        tag = st.get("tag")
        flights = st.get("flights")
        landing_poly = st.get("landing_polygon")
        if isinstance(landing_poly, list) and len(landing_poly) >= 3:
            lpts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in landing_poly]
            lent = ctx.msp.add_lwpolyline(lpts, close=True, dxfattribs={"layer": stair_layer})
            attach_xdata(lent, tag, "IfcStair")
            ctx.record_pts(tag, lpts)
            # Landing elevation label (e.g. +2.00m) centered on the landing
            if len(landing_poly[0]) >= 3:
                land_z = float(landing_poly[0][2])
                lcx = sum(p[0] for p in lpts) / len(lpts)
                lcy = sum(p[1] for p in lpts) / len(lpts)
                lt = ctx.msp.add_text(
                    f"{land_z:+.2f}m",
                    dxfattribs={"layer": stair_layer, "style": ctx.ts_name, "height": stair_label_h * 0.90},
                )
                lt.set_placement((lcx, lcy), align=TextEntityAlignment.MIDDLE_CENTER)

        if isinstance(flights, list) and flights:
            for fi, fl in enumerate(flights):
                sp, ep = fl.get("start_point"), fl.get("end_point")
                if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2):
                    continue
                p1 = (float(sp[0]) * ctx.unit_scale, float(sp[1]) * ctx.unit_scale)
                p2 = (float(ep[0]) * ctx.unit_scale, float(ep[1]) * ctx.unit_scale)
                fw = float(fl.get("width", st.get("width", 0.9))) * ctx.unit_scale
                quad = wall_quad(p1, p2, fw)
                if quad:
                    ent = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": stair_layer})
                    attach_xdata(ent, tag, "IfcStair")
                    ctx.record_pts(tag, quad)
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                flen = math.hypot(dx, dy)
                n_risers = int(fl.get("n_risers", 0) or 0)
                if flen > 1e-6 and n_risers >= 2:
                    ux, uy = dx / flen, dy / flen
                    nx, ny = -uy * (fw / 2.0), ux * (fw / 2.0)
                    for step_i in range(1, n_risers):
                        t = step_i / float(n_risers)
                        cx, cy = p1[0] + dx * t, p1[1] + dy * t
                        tl = ctx.msp.add_line((cx - nx, cy - ny), (cx + nx, cy + ny), dxfattribs={"layer": stair_layer})
                        attach_xdata(tl, tag, "IfcStair")
                    # On upper storey, reverse travel arrow and label last flight "DOWN"
                    arr_start, arr_end = (p2, p1) if arrives_here else (p1, p2)
                    aux, auy = (-ux, -uy) if arrives_here else (ux, uy)
                    al = ctx.msp.add_line(arr_start, arr_end, dxfattribs={"layer": stair_layer})
                    attach_xdata(al, tag, "IfcStair")
                    ah = min(fw * 0.22, 0.18 * ctx.unit_scale)
                    a_l = (arr_end[0] - aux * ah - auy * ah * 0.65, arr_end[1] - auy * ah + aux * ah * 0.65)
                    a_r = (arr_end[0] - aux * ah + auy * ah * 0.65, arr_end[1] - auy * ah - aux * ah * 0.65)
                    ctx.msp.add_lwpolyline([a_l, arr_end, a_r], close=False, dxfattribs={"layer": stair_layer})
                    if (not arrives_here and fi == 0) or (arrives_here and fi == len(flights) - 1):
                        lbl_text = "DOWN" if arrives_here else "UP"
                        lbl_pt = (arr_start[0] + aux * (stair_label_h * 1.6), arr_start[1] + auy * (stair_label_h * 1.6))
                        ut = ctx.msp.add_text(lbl_text, dxfattribs={"layer": stair_layer, "style": ctx.ts_name, "height": stair_label_h * 0.85})
                        ut.set_placement(lbl_pt, align=TextEntityAlignment.MIDDLE_CENTER)

            # Handrail rendered as continuous mitered double-line ribbon (0.05 m thick)
            railing_obj = st.get("railing")
            if isinstance(railing_obj, dict):
                _draw_mitered_rails(ctx, railing_obj.get("rails", []) or [], rail_layer, tag, "IfcRailing", thickness_m=0.05)
            continue

        pts_raw = st.get("boundary")
        if isinstance(pts_raw, list) and len(pts_raw) >= 3:
            pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in pts_raw]
            ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": stair_layer})
            attach_xdata(ent, tag, "IfcStair")
            ctx.record_pts(tag, pts)
        elif "start" in st and "end" in st:
            p1 = (float(st["start"][0]) * ctx.unit_scale, float(st["start"][1]) * ctx.unit_scale)
            p2 = (float(st["end"][0]) * ctx.unit_scale, float(st["end"][1]) * ctx.unit_scale)
            w = float(st.get("width", 1.0)) * ctx.unit_scale
            quad = wall_quad(p1, p2, w)
            if quad:
                ent = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": stair_layer})
                attach_xdata(ent, tag, "IfcStair")
                ctx.record_pts(tag, quad)


def draw_openings(ctx: DxfRenderContext) -> None:
    opening_layer = ctx.layer_map["opening"]
    label_layer = ctx.layer_map["room_label"]
    tag_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
    door_idx = 0
    win_idx = 0

    for op in ctx.resolved.get("openings", []):
        if not ctx.match_storey(op):
            continue
        ifc_cls = str(op.get("class", "IfcDoor"))
        if not ctx.includes_class(ifc_cls):
            continue
        sill_h = float(op.get("sill_height", 0.0) or 0.0)
        cut_z = float(ctx.sheet_spec.get("cut_plane_z", 1.20) or 1.20) if ctx.sheet_spec else 1.20
        if sill_h > cut_z + 0.3:
            continue
        host = op.get("host_wall")
        pos = op.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            mx, my = float(pos[0]) * ctx.unit_scale, float(pos[1]) * ctx.unit_scale
            ang = float(op.get("rotation_deg", 0.0))
        elif "x" in op and "y" in op:
            mx, my = float(op["x"]) * ctx.unit_scale, float(op["y"]) * ctx.unit_scale
            ang = float(op.get("rotation_deg", 0.0))
        elif host and host in ctx.wall_midpoints:
            mx, my, ang = ctx.wall_midpoints[host]
        else:
            mx, my, ang = 0.0, 0.0, 0.0
        ow = float(op.get("width", 0.9)) * ctx.unit_scale
        oth = float(op.get("thickness", 0.15)) * ctx.unit_scale
        emit_opening_symbol(ctx, op, mx, my, ow, oth, ang, opening_layer, ifc_cls)
        ctx.opening_points.append((mx, my))

        if ctx.is_arch_sheet:
            if ifc_cls == "IfcDoor":
                door_idx += 1
                short_code = str(op.get("code") or f"D{door_idx}")
            else:
                win_idx += 1
                short_code = str(op.get("code") or f"W{win_idx}")
            rad = math.radians(ang)
            nx, ny = -math.sin(rad), math.cos(rad)
            offset_d = oth / 2.0 + tag_h * 1.45
            tx, ty = mx - nx * offset_d, my - ny * offset_d
            tr = max(tag_h * 1.05, tag_h * 0.42 * len(short_code) + tag_h * 0.30)
            ctx.msp.add_circle((tx, ty), tr, dxfattribs={"layer": label_layer})
            tt = ctx.msp.add_text(short_code, dxfattribs={"layer": label_layer, "style": ctx.ts_name, "height": tag_h})
            tt.set_placement((tx, ty), align=TextEntityAlignment.MIDDLE_CENTER)


def draw_generic_elements(ctx: DxfRenderContext) -> None:
    keys = ("members", "railings", "curtain_walls", "coverings", "ramps", "furniture", "sanitary", "mep", "proxies", "generic")
    for key in keys:
        items = ctx.resolved.get(key, [])
        if not isinstance(items, list):
            continue
        for el in items:
            if not isinstance(el, dict) or not ctx.match_storey(el):
                continue
            ifc_cls = str(el.get("class", "IfcRailing" if key == "railings" else "IfcBuildingElementProxy"))
            el_meta = f"{el.get('tag', '')} {el.get('name', '')}".lower()
            is_kitchen_counter = ifc_cls in ("IfcBuildingElementProxy", "IfcFurniture") and any(
                k in el_meta for k in ("counter", "cabinet", "เคาน์เตอร์")
            ) and not any(
                skip in el_meta for skip in ("ceil", "sleeve", "pipe", "fan", "tile", "mir", "ply", "cov", "ac-", "out-")
            )
            force_custom = (
                bool(ctx.cfg.get("include_custom_elements", False))
                and ifc_cls in ("IfcCustomElement", "IfcFurnishingElement", "IfcFurniture")
                and getattr(ctx, "view_type", "") == "floor_plan"
            )
            if ctx.is_arch_sheet:
                # Never dump A-GEN proxy clutter (sleeves, ceilings, tiles, fans, AC units) onto arch floor plans
                if ifc_cls == "IfcBuildingElementProxy" and not is_kitchen_counter:
                    continue
                if ifc_cls == "IfcUnitaryEquipment":
                    continue
                if not is_kitchen_counter and not force_custom and not ctx.includes_class(ifc_cls):
                    continue
            else:
                if ctx.is_foundation_plan and ifc_cls == "IfcPile":
                    # User requested clean S-101 without pile locations
                    continue
                if not force_custom and not ctx.includes_class(ifc_cls):
                    continue
            role = "furniture" if is_kitchen_counter else layer_role_for_class(ifc_cls)
            lyr = ctx.layer_map.get(role, ctx.layer_map["proxy"])
            rails = el.get("rails")
            if isinstance(rails, list) and rails:
                _draw_mitered_rails(ctx, rails, lyr, el.get("tag"), ifc_cls, thickness_m=0.05)
                continue
            pos = el.get("position")
            if isinstance(el.get("boundary"), list) and len(el["boundary"]) >= 3:
                pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in el["boundary"]]
                ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": lyr})
                attach_xdata(ent, el.get("tag"), ifc_cls)
                ctx.record_pts(el.get("tag"), pts)
            elif "start" in el and "end" in el:
                p1 = (float(el["start"][0]) * ctx.unit_scale, float(el["start"][1]) * ctx.unit_scale)
                p2 = (float(el["end"][0]) * ctx.unit_scale, float(el["end"][1]) * ctx.unit_scale)
                ent = ctx.msp.add_line(p1, p2, dxfattribs={"layer": lyr})
                attach_xdata(ent, el.get("tag"), ifc_cls)
                ctx.record_pts(el.get("tag"), [p1, p2])
            elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
                cx, cy = float(pos[0]) * ctx.unit_scale, float(pos[1]) * ctx.unit_scale
                w = float(el.get("width", 0.5)) * ctx.unit_scale
                d = float(el.get("depth", 0.5)) * ctx.unit_scale
                rot = float(el.get("rotation_deg", 0.0))
                if ifc_cls == "IfcSanitaryTerminal":
                    emit_sanitary_symbol(ctx, el, cx, cy, w, d, rot, lyr)
                else:
                    emit_block_or_rect(ctx, el, cx, cy, w, d, rot, lyr, ifc_cls)
            elif "x" in el and "y" in el:
                cx, cy = float(el["x"]) * ctx.unit_scale, float(el["y"]) * ctx.unit_scale
                w = float(el.get("width", 0.5)) * ctx.unit_scale
                d = float(el.get("depth", 0.5)) * ctx.unit_scale
                rot = float(el.get("rotation_deg", 0.0))
                if ifc_cls == "IfcSanitaryTerminal":
                    emit_sanitary_symbol(ctx, el, cx, cy, w, d, rot, lyr)
                else:
                    emit_block_or_rect(ctx, el, cx, cy, w, d, rot, lyr, ifc_cls)
