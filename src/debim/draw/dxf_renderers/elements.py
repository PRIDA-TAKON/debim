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


def draw_slabs(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcSlab"):
        return
    slab_layer = ctx.layer_map["slab_outline"]
    for slab in ctx.resolved.get("slabs", []):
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


def draw_roofs(ctx: DxfRenderContext) -> None:
    # Draw roofs on roof sheets, AND lower roofs belonging to the current floor plan storey (e.g. front gable roof on FL2)
    is_floor_arch = ctx.is_arch_sheet and ctx.sheet_spec.get("view_type") == "floor_plan"
    if not (is_floor_arch or ctx.includes_class("IfcRoof")):
        return
    roof_layer = ctx.layer_map["roof"]
    for roof in ctx.resolved.get("roofs", []):
        if not ctx.match_storey(roof):
            continue
        raw_pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in roof.get("boundary", [])]
        if len(raw_pts) < 3:
            continue

        # Expand boundary by actual eave overhang (per-edge if provided, else uniform overhang)
        xs = [p[0] for p in raw_pts]
        ys = [p[1] for p in raw_pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        default_oh = float(roof.get("overhang", 0.0) or 0.0)
        oh_edges = roof.get("overhang_edges") or {}
        if isinstance(oh_edges, dict) and oh_edges:
            oh_l = float(oh_edges.get("left", default_oh)) * ctx.unit_scale
            oh_r = float(oh_edges.get("right", default_oh)) * ctx.unit_scale
            oh_f = float(oh_edges.get("front", default_oh)) * ctx.unit_scale
            oh_b = float(oh_edges.get("rear", default_oh)) * ctx.unit_scale
        else:
            oh_l = oh_r = oh_f = oh_b = default_oh * ctx.unit_scale

        is_rect = len(raw_pts) == 4
        if is_rect and (oh_l > 0 or oh_r > 0 or oh_f > 0 or oh_b > 0):
            pts = [
                (min_x - oh_l, min_y - oh_f),
                (max_x + oh_r, min_y - oh_f),
                (max_x + oh_r, max_y + oh_b),
                (min_x - oh_l, max_y + oh_b),
            ]
        else:
            pts = raw_pts

        # Draw WIPEOUT behind roof so columns underneath are masked (while grids drawn afterwards stay visible)
        if is_floor_arch:
            try:
                ctx.msp.add_wipeout(pts, dxfattribs={"layer": roof_layer})
            except Exception:
                pass

        ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": roof_layer})
        attach_xdata(ent, roof.get("tag"), "IfcRoof")
        ctx.record_pts(roof.get("tag"), pts)

        # Draw ridge cap (double-line) + eave gutters + outward SLOPE arrows honoring ridge_orientation
        rtype = str(roof.get("roof_type", "")).upper()
        if "GABLE" in rtype and len(pts) == 4:
            ex0, ex1 = min(p[0] for p in pts), max(p[0] for p in pts)
            ey0, ey1 = min(p[1] for p in pts), max(p[1] for p in pts)
            orient = str(roof.get("ridge_orientation", "")).upper()
            ridge_w = 0.20 * ctx.unit_scale   # Standard ridge cap width ~20 cm
            gutter_w = 0.15 * ctx.unit_scale  # Standard eave gutter width ~15 cm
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
            # Double-line ridge cap
            rq = wall_quad(m1, m2, ridge_w)
            if rq:
                rl = ctx.msp.add_lwpolyline(rq, close=True, dxfattribs={"layer": roof_layer})
                attach_xdata(rl, roof.get("tag"), "IfcRoof")
            # Eave gutters on both sides
            for ga, gb in gutters:
                gq = wall_quad(ga, gb, gutter_w)
                if gq:
                    gl = ctx.msp.add_lwpolyline(gq, close=True, dxfattribs={"layer": roof_layer})
                    attach_xdata(gl, roof.get("tag"), "IfcRoof")

            # Slope arrows pointing outward from the ridge to both eaves, labeled "SLOPE"
            pitch_val = roof.get("pitch_deg")
            slope_txt = f"SLOPE {float(pitch_val):.0f}°" if pitch_val is not None else "SLOPE"
            lbl_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
            cx_r, cy_r = (ex0 + ex1) / 2.0, (ey0 + ey1) / 2.0
            for sign in (-1.0, 1.0):
                if orient == "Y" or (orient != "X" and (ey1 - ey0) >= (ex1 - ex0)):
                    span = (ex1 - ex0) / 2.0
                    a0 = (cx_r + sign * span * 0.18, cy_r)
                    a1 = (cx_r + sign * span * 0.82, cy_r)
                    ux, uy = sign, 0.0
                    txt_pt = ((a0[0] + a1[0]) / 2.0, cy_r + lbl_h * 0.9)
                    rot_txt = 0.0
                else:
                    span = (ey1 - ey0) / 2.0
                    a0 = (cx_r, cy_r + sign * span * 0.18)
                    a1 = (cx_r, cy_r + sign * span * 0.82)
                    ux, uy = 0.0, sign
                    txt_pt = (cx_r + lbl_h * 0.9, (a0[1] + a1[1]) / 2.0)
                    rot_txt = 90.0
                ah = min(span * 0.12, 0.28 * ctx.unit_scale)
                nx, ny = -uy, ux
                al = ctx.msp.add_line(a0, a1, dxfattribs={"layer": roof_layer})
                attach_xdata(al, roof.get("tag"), "IfcRoof")
                ctx.msp.add_lwpolyline(
                    [(a1[0] - ux * ah + nx * ah * 0.55, a1[1] - uy * ah + ny * ah * 0.55),
                     a1,
                     (a1[0] - ux * ah - nx * ah * 0.55, a1[1] - uy * ah - ny * ah * 0.55)],
                    close=False,
                    dxfattribs={"layer": roof_layer},
                )
                st_ent = ctx.msp.add_text(slope_txt, dxfattribs={"layer": roof_layer, "style": ctx.ts_name, "height": lbl_h, "rotation": rot_txt})
                st_ent.set_placement(txt_pt, align=TextEntityAlignment.MIDDLE_CENTER)
        elif "HIP" in rtype and len(pts) == 4:
            ex0, ex1 = min(p[0] for p in pts), max(p[0] for p in pts)
            ey0, ey1 = min(p[1] for p in pts), max(p[1] for p in pts)
            w, h = ex1 - ex0, ey1 - ey0
            orient = str(roof.get("ridge_orientation", "")).upper()
            if orient == "Y" or (orient != "X" and h >= w):
                inset = w / 2.0
                r1, r2 = ((ex0 + ex1) / 2.0, ey0 + inset), ((ex0 + ex1) / 2.0, ey1 - inset)
                hip_lines = [(r1, r2), ((ex0, ey0), r1), ((ex1, ey0), r1), ((ex0, ey1), r2), ((ex1, ey1), r2)]
            else:
                inset = h / 2.0
                r1, r2 = (ex0 + inset, (ey0 + ey1) / 2.0), (ex1 - inset, (ey0 + ey1) / 2.0)
                hip_lines = [(r1, r2), ((ex0, ey0), r1), ((ex0, ey1), r1), ((ex1, ey0), r2), ((ex1, ey1), r2)]
            for ha, hb in hip_lines:
                hl = ctx.msp.add_line(ha, hb, dxfattribs={"layer": roof_layer})
                attach_xdata(hl, roof.get("tag"), "IfcRoof")


def draw_footings(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcFooting"):
        return
    footing_layer = ctx.layer_map["footing"]
    for ft in ctx.resolved.get("footings", []):
        if not ctx.match_storey(ft):
            continue
        pts_raw = ft.get("boundary")
        if isinstance(pts_raw, list) and len(pts_raw) >= 3:
            pts = [(float(p[0]) * ctx.unit_scale, float(p[1]) * ctx.unit_scale) for p in pts_raw]
            ent = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": footing_layer})
            attach_xdata(ent, ft.get("tag"), "IfcFooting")
            ctx.record_pts(ft.get("tag"), pts)
        elif "x" in ft and "y" in ft:
            cx, cy = float(ft["x"]) * ctx.unit_scale, float(ft["y"]) * ctx.unit_scale
            w = float(ft.get("width", 1.0)) * ctx.unit_scale
            d = float(ft.get("depth", 1.0)) * ctx.unit_scale
            rect = rotated_rect(cx, cy, w, d, float(ft.get("rotation_deg", 0.0)))
            ent = ctx.msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": footing_layer})
            attach_xdata(ent, ft.get("tag"), "IfcFooting")
            ctx.record_pts(ft.get("tag"), rect)


def draw_beams(ctx: DxfRenderContext) -> None:
    if not ctx.includes_class("IfcBeam"):
        return
    beam_layer = ctx.layer_map["beam_above"]
    for beam in ctx.resolved.get("beams", []):
        if not ctx.match_storey(beam):
            continue
        s, e = beam["start"], beam["end"]
        p1 = (float(s[0]) * ctx.unit_scale, float(s[1]) * ctx.unit_scale)
        p2 = (float(e[0]) * ctx.unit_scale, float(e[1]) * ctx.unit_scale)
        ent = ctx.msp.add_line(p1, p2, dxfattribs={"layer": beam_layer})
        attach_xdata(ent, beam.get("tag"), "IfcBeam")
        ctx.record_pts(beam.get("tag"), [p1, p2])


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
    if not ctx.includes_class("IfcColumn"):
        return
    col_layer = ctx.layer_map["column_cut"]
    col_hatch_cfg = ctx.cfg.get("hatches", {}).get("IfcColumn")
    use_col_wipeout = bool(ctx.blocks_cfg.get("columns_wipeout", ctx.blocks_cfg.get("openings_wipeout", True)))
    for col in ctx.resolved.get("columns", []):
        if not ctx.match_storey(col):
            continue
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
            if ctx.is_arch_sheet:
                # Never dump A-GEN proxy clutter (sleeves, ceilings, tiles, fans, AC units) onto arch floor plans
                if ifc_cls == "IfcBuildingElementProxy" and not is_kitchen_counter:
                    continue
                if ifc_cls == "IfcUnitaryEquipment":
                    continue
                if not is_kitchen_counter and not ctx.includes_class(ifc_cls):
                    continue
            else:
                if not ctx.includes_class(ifc_cls):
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
