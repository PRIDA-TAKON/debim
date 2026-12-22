"""
Modular MEP floor-plan DXF renderers for debim v2.3.0:
- E-101 / E-102: Electrical Lighting Plans (IfcLightFixture, IfcSwitchingDevice, COND LIGHTING)
- E-111 / E-112: Electrical Power & Receptacle Plans (IfcDistributionBoard, IfcOutlet, COND POWER, ELEC)
- SN-111 / SN-112: Cold/Hot Water Supply Plans (IfcSanitaryTerminal, COLD_WATER pipes)
- SN-121 / SN-122: Soil, Waste & Vent Drainage Plans (IfcSanitaryTerminal, SOIL/WASTE/VENT pipes)
- AC-101 / AC-102: Air-Conditioning Plans (IfcUnitaryEquipment IN/OUT, REF & CONDENSATE pipes)

Every entity is placed on an explicit discipline layer (never layer "0") and
text heights scale from paper_mm * scale_den * mm_to_model.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    point_in_polygon,
    rotated_rect,
)


def _xy_of(el: Dict[str, Any]) -> Tuple[float, float]:
    pos = el.get("position")
    if isinstance(pos, (list, tuple)) and len(pos) >= 2:
        return float(pos[0]), float(pos[1])
    return float(el.get("x", 0.0)), float(el.get("y", 0.0))


def _pipe_pts_2d(pipe: Dict[str, Any], u: float) -> Tuple[List[Tuple[float, float]], bool]:
    """Return (2D points in drawing units, is_vertical_only)."""
    raw = pipe.get("waypoints") or []
    pts_3d: List[Tuple[float, float, float]] = []
    if isinstance(raw, list) and len(raw) >= 2:
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                z = float(p[2]) if len(p) >= 3 else 0.0
                pts_3d.append((float(p[0]) * u, float(p[1]) * u, z * u))
    else:
        sp = pipe.get("start_point") or pipe.get("start")
        ep = pipe.get("end_point") or pipe.get("end")
        if isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2:
            sz = float(sp[2]) if len(sp) >= 3 else 0.0
            ez = float(ep[2]) if len(ep) >= 3 else 0.0
            pts_3d = [(float(sp[0]) * u, float(sp[1]) * u, sz * u), (float(ep[0]) * u, float(ep[1]) * u, ez * u)]

    if not pts_3d:
        return [], False

    dedup: List[Tuple[float, float]] = [(pts_3d[0][0], pts_3d[0][1])]
    for x, y, _ in pts_3d[1:]:
        if math.hypot(x - dedup[-1][0], y - dedup[-1][1]) > 1e-4 * u:
            dedup.append((x, y))

    if len(dedup) < 2:
        return dedup, True
    return dedup, False


def _draw_riser_symbol(
    ctx: DxfRenderContext,
    pt: Tuple[float, float],
    layer: str,
    radius: float,
    label: Optional[str] = None,
    text_layer: Optional[str] = None,
    text_h: float = 0.14,
    tag: Optional[str] = None,
) -> None:
    c = ctx.msp.add_circle(pt, radius, dxfattribs={"layer": layer})
    attach_xdata(c, tag, "IfcPipeSegment")
    # Small crosshair for riser readability
    ctx.msp.add_line((pt[0] - radius * 0.7, pt[1]), (pt[0] + radius * 0.7, pt[1]), dxfattribs={"layer": layer})
    ctx.msp.add_line((pt[0], pt[1] - radius * 0.7), (pt[0], pt[1] + radius * 0.7), dxfattribs={"layer": layer})
    ctx.record_pts(tag, [(pt[0] - radius, pt[1] - radius), (pt[0] + radius, pt[1] + radius)])
    if label:
        tl = text_layer or layer
        t = ctx.msp.add_text(label, dxfattribs={"layer": tl, "style": ctx.ts_name, "height": text_h})
        t.set_placement((pt[0] + radius * 1.4, pt[1] + radius * 0.8), align=TextEntityAlignment.BOTTOM_LEFT)


def _fillet_polyline_xyb(
    pts: List[Tuple[float, float]],
    radius: float,
) -> List[Tuple[float, float, float]]:
    """Return LWPOLYLINE (x, y, bulge) vertices with rounded circular fillets at corners."""
    n = len(pts)
    if n < 3 or radius <= 1e-6:
        return [(x, y, 0.0) for x, y in pts]

    out: List[Tuple[float, float, float]] = [(pts[0][0], pts[0][1], 0.0)]
    for i in range(1, n - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1x, v1y = p0[0] - p1[0], p0[1] - p1[1]
        v2x, v2y = p2[0] - p1[0], p2[1] - p1[1]
        l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
        if l1 < 1e-6 or l2 < 1e-6:
            out.append((p1[0], p1[1], 0.0))
            continue
        u1x, u1y = v1x / l1, v1y / l1
        u2x, u2y = v2x / l2, v2y / l2
        dot = max(-1.0, min(1.0, u1x * u2x + u1y * u2y))
        theta = math.acos(dot)  # interior angle between legs (pi/2 for 90 deg)
        # Only fillet genuine corners (skip nearly straight or 180-deg reversals)
        if theta < math.radians(15.0) or theta > math.radians(165.0):
            out.append((p1[0], p1[1], 0.0))
            continue
        tan_half = math.tan(theta * 0.5)
        max_d = min(l1, l2) * 0.42
        d = min(radius / tan_half, max_d)
        if d < 1e-5:
            out.append((p1[0], p1[1], 0.0))
            continue
        p_in = (p1[0] + u1x * d, p1[1] + u1y * d)
        p_out = (p1[0] + u2x * d, p1[1] + u2y * d)
        # Turn direction from incoming (-u1) to outgoing (u2)
        cross = (-u1x) * u2y - (-u1y) * u2x
        sweep = math.pi - theta
        bulge = math.tan(sweep * 0.25) * (1.0 if cross > 0 else -1.0)
        out.append((p_in[0], p_in[1], bulge))
        out.append((p_out[0], p_out[1], 0.0))
    out.append((pts[-1][0], pts[-1][1], 0.0))
    return out


def _snap_end_to_device(
    ctx: DxfRenderContext,
    pts: List[Tuple[float, float]],
    targets: Optional[List[Tuple[float, float, float]]],
    snap_tol: float,
) -> List[Tuple[float, float]]:
    """Route the final conduit leg dead-straight inside the wall centerline, then stub 90° out into the symbol back."""
    if not targets or len(pts) < 2:
        return pts
    u = ctx.unit_scale
    out = list(pts)
    ex, ey = out[-1]
    px, py = out[-2]
    best_d = snap_tol
    best_target: Optional[Tuple[float, float, float]] = None
    for tx, ty, tr in targets:
        d = math.hypot(ex - tx, ey - ty)
        if d <= best_d:
            best_d = d
            best_target = (tx, ty, tr)
    if best_target is None:
        return out

    tx, ty, tr = best_target
    dx, dy = ex - px, ey - py
    is_horiz = abs(dx) >= abs(dy)

    # Snap final leg axis onto exact nearest matching wall centerline if close
    axis_coord = py if is_horiz else px
    best_wc: Optional[float] = None
    best_wd = 0.25 * u
    for w in ctx.resolved.get("walls", []) or []:
        if not ctx.match_storey(w):
            continue
        sp = w.get("start") or w.get("start_point")
        ep = w.get("end") or w.get("end_point")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2):
            continue
        ax, ay = float(sp[0]) * u, float(sp[1]) * u
        bx, by = float(ep[0]) * u, float(ep[1]) * u
        if is_horiz and abs(ay - by) < 0.02 * u:
            # Horizontal wall: check longitudinal overlap with target
            if min(ax, bx) - 0.1 * u <= tx <= max(ax, bx) + 0.1 * u:
                wd = abs(ay - axis_coord)
                if wd < best_wd:
                    best_wd, best_wc = wd, ay
        elif (not is_horiz) and abs(ax - bx) < 0.02 * u:
            # Vertical wall: check longitudinal overlap with target
            if min(ay, by) - 0.1 * u <= ty <= max(ay, by) + 0.1 * u:
                wd = abs(ax - axis_coord)
                if wd < best_wd:
                    best_wd, best_wc = wd, ax

    if best_wc is not None:
        if is_horiz:
            out[-2] = (px, best_wc)
            corner = (tx, best_wc)
        else:
            out[-2] = (best_wc, py)
            corner = (best_wc, ty)
    else:
        corner = (tx, py) if is_horiz else (px, ty)

    stub_dx, stub_dy = corner[0] - tx, corner[1] - ty
    stub_len = math.hypot(stub_dx, stub_dy)
    if stub_len > tr + 1e-4:
        edge_pt = (tx + (stub_dx / stub_len) * tr, ty + (stub_dy / stub_len) * tr)
        out[-1] = corner
        out.append(edge_pt)
    else:
        out[-1] = corner
    return out


def _offset_polyline_2d(
    pts: List[Tuple[float, float]],
    offset_dist: float,
) -> List[Tuple[float, float]]:
    """Offset a 2D polyline laterally by offset_dist (miter-joined at interior corners)."""
    if len(pts) < 2:
        return pts
    normals: List[Tuple[float, float]] = []
    for i in range(len(pts) - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        l = math.hypot(dx, dy)
        normals.append((-dy / l, dx / l) if l > 1e-9 else (0.0, 0.0))

    out: List[Tuple[float, float]] = [
        (pts[0][0] + normals[0][0] * offset_dist, pts[0][1] + normals[0][1] * offset_dist)
    ]
    for i in range(1, len(pts) - 1):
        n1, n2 = normals[i - 1], normals[i]
        mx, my = n1[0] + n2[0], n1[1] + n2[1]
        ml = math.hypot(mx, my)
        if ml < 1e-6:
            out.append((pts[i][0] + n1[0] * offset_dist, pts[i][1] + n1[1] * offset_dist))
        else:
            mx, my = mx / ml, my / ml
            cos_h = max(0.35, mx * n1[0] + my * n1[1])
            scale = offset_dist / cos_h
            out.append((pts[i][0] + mx * scale, pts[i][1] + my * scale))
    out.append(
        (pts[-1][0] + normals[-1][0] * offset_dist, pts[-1][1] + normals[-1][1] * offset_dist)
    )
    return out


def _draw_pipe_run(
    ctx: DxfRenderContext,
    pipe: Dict[str, Any],
    layer: str,
    linetype: Optional[str] = None,
    draw_flow_arrow: bool = False,
    riser_label: Optional[str] = None,
    text_layer: Optional[str] = None,
    fillet_radius: float = 0.0,
    skip_vertical_drop: bool = False,
    snap_targets: Optional[List[Tuple[float, float, float]]] = None,
    double_line_min_dn: Optional[float] = None,
) -> None:
    u = ctx.unit_scale
    pts, is_vert = _pipe_pts_2d(pipe, u)
    if not pts:
        return
    tag = str(pipe.get("tag", ""))
    dn_m = float(pipe.get("nominal_diameter", 0.0) or 0.0)
    if is_vert:
        if skip_vertical_drop:
            return
        riser_r = (dn_m * 0.5 * u) if dn_m > 1e-4 else (0.075 * u)
        _draw_riser_symbol(
            ctx,
            pts[0],
            layer=layer,
            radius=riser_r,
            label=riser_label,
            text_layer=text_layer,
            text_h=ctx.annot_height("room_label_paper_mm", "room_label_height", 1.35) * 0.72,
            tag=tag,
        )
        return

    if snap_targets and len(pts) >= 2:
        pts = _snap_end_to_device(ctx, pts, snap_targets, snap_tol=0.45 * u)

    if double_line_min_dn is not None and dn_m > double_line_min_dn + 1e-6:
        half_w = (dn_m * 0.5) * u
        left_pts = _offset_polyline_2d(pts, half_w)
        right_pts = _offset_polyline_2d(pts, -half_w)
        p_left = ctx.msp.add_lwpolyline(left_pts, close=False, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
        ctx.msp.add_lwpolyline(right_pts, close=False, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
        # Dashed centerline along true pipe axis
        ctx.msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer, "linetype": "DASHED"})
        attach_xdata(p_left, tag, "IfcPipeSegment")
        ctx.record_pts(tag, left_pts + right_pts)
    else:
        attribs: Dict[str, Any] = {"layer": layer}
        if linetype:
            attribs["linetype"] = linetype
        if fillet_radius > 0.0 and len(pts) >= 3:
            xyb = _fillet_polyline_xyb(pts, fillet_radius)
            pl = ctx.msp.add_lwpolyline(xyb, format="xyb", close=False, dxfattribs=attribs)
        else:
            pl = ctx.msp.add_lwpolyline(pts, close=False, dxfattribs=attribs)
        attach_xdata(pl, tag, "IfcPipeSegment")
        ctx.record_pts(tag, pts)

    if draw_flow_arrow:
        # Place a small chevron at midpoint of the longest segment
        best_i = max(
            range(len(pts) - 1),
            key=lambda i: math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]),
        )
        p0, p1 = pts[best_i], pts[best_i + 1]
        seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if seg_len >= 0.45 * u:
            ux, uy = (p1[0] - p0[0]) / seg_len, (p1[1] - p0[1]) / seg_len
            nx, ny = -uy, ux
            mx, my = (p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5
            aw = 0.08 * u
            ctx.msp.add_lwpolyline(
                [(mx - ux * aw + nx * aw * 0.55, my - uy * aw + ny * aw * 0.55),
                 (mx + ux * aw * 0.4, my + uy * aw * 0.4),
                 (mx - ux * aw - nx * aw * 0.55, my - uy * aw - ny * aw * 0.55)],
                close=False,
                dxfattribs={"layer": layer},
            )


def _draw_light_fixture(ctx: DxfRenderContext, el: Dict[str, Any], layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    r = max(0.14, min(0.24, max(float(el.get("width", 0.15)), float(el.get("depth", 0.15))) * 1.1)) * u
    tag = str(el.get("tag", ""))
    c = ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    attach_xdata(c, tag, "IfcLightFixture")
    # Recessed LED downlight crosshairs
    ctx.msp.add_line((cx - r * 1.15, cy), (cx + r * 1.15, cy), dxfattribs={"layer": layer})
    ctx.msp.add_line((cx, cy - r * 1.15), (cx, cy + r * 1.15), dxfattribs={"layer": layer})
    ctx.record_pts(tag, [(cx - r, cy - r), (cx + r, cy + r)])


def _offset_to_wall_face(
    ctx: DxfRenderContext,
    cx: float,
    cy: float,
    symbol_radius: float,
) -> Tuple[float, float]:
    """Shift a wall-mounted electrical symbol flush onto the room-facing surface of the nearest wall."""
    u = ctx.unit_scale
    best_dist = 0.35 * u
    best_result: Optional[Tuple[float, float]] = None

    for w in ctx.resolved.get("walls", []) or []:
        if not ctx.match_storey(w):
            continue
        sp = w.get("start") or w.get("start_point")
        ep = w.get("end") or w.get("end_point")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2):
            continue
        ax, ay = float(sp[0]) * u, float(sp[1]) * u
        bx, by = float(ep[0]) * u, float(ep[1]) * u
        dx, dy = bx - ax, by - ay
        seg_sq = dx * dx + dy * dy
        if seg_sq < 1e-8:
            continue
        t = ((cx - ax) * dx + (cy - ay) * dy) / seg_sq
        if t < -0.05 or t > 1.05:
            continue
        t = max(0.0, min(1.0, t))
        px, py = ax + t * dx, ay + t * dy
        dist = math.hypot(cx - px, cy - py)
        if dist >= best_dist:
            continue

        seg_len = math.sqrt(seg_sq)
        nx, ny = -dy / seg_len, dx / seg_len
        half_t = float(w.get("thickness", 0.15) or 0.15) * u * 0.5
        need_off = half_t + symbol_radius + 0.01 * u

        # Choose side already facing away from centerline; if right on centerline, prefer interior space
        side_dot = (cx - px) * nx + (cy - py) * ny
        if abs(side_dot) > 0.01 * u:
            sgn = 1.0 if side_dot > 0 else -1.0
        else:
            sgn = 1.0
            probe_pos = (px + nx * (half_t + 0.25 * u), py + ny * (half_t + 0.25 * u))
            probe_neg = (px - nx * (half_t + 0.25 * u), py - ny * (half_t + 0.25 * u))
            pos_in = any(point_in_polygon(probe_pos, poly) for _, poly in ctx.space_polys_for_walls)
            neg_in = any(point_in_polygon(probe_neg, poly) for _, poly in ctx.space_polys_for_walls)
            if neg_in and not pos_in:
                sgn = -1.0

        best_dist = dist
        best_result = (px + nx * sgn * need_off, py + ny * sgn * need_off)

    return best_result if best_result is not None else (cx, cy)


def _draw_switch_symbol_at(ctx: DxfRenderContext, cx: float, cy: float, r: float, layer: str, tag: Optional[str] = None) -> None:
    """Draw a crisp switch symbol: circle with a centered vector 'S' inside (font-independent, never overflows)."""
    c = ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    if tag:
        attach_xdata(c, tag, "IfcSwitchingDevice")
    # Clean polyline 'S' scaled safely to 52% of circle radius
    sw = r * 0.34
    sh = r * 0.52
    s_pts = [
        (cx + sw, cy + sh * 0.72),
        (cx + sw * 0.35, cy + sh),
        (cx - sw * 0.35, cy + sh),
        (cx - sw, cy + sh * 0.55),
        (cx - sw, cy + sh * 0.18),
        (cx + sw, cy - sh * 0.18),
        (cx + sw, cy - sh * 0.55),
        (cx + sw * 0.35, cy - sh),
        (cx - sw * 0.35, cy - sh),
        (cx - sw, cy - sh * 0.72),
    ]
    ctx.msp.add_lwpolyline(s_pts, close=False, dxfattribs={"layer": layer})


def _draw_switch(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    tag = str(el.get("tag", ""))
    r = 0.11 * u
    cx, cy = _offset_to_wall_face(ctx, cx, cy, r)
    _draw_switch_symbol_at(ctx, cx, cy, r, layer, tag=tag)
    ctx.record_pts(tag, [(cx - r, cy - r), (cx + r, cy + r)])


def _draw_outlet_symbol_at(ctx: DxfRenderContext, cx: float, cy: float, r: float, rot: float, layer: str, tag: Optional[str] = None) -> None:
    rad = math.radians(rot)
    dx, dy = math.cos(rad), math.sin(rad)
    nx, ny = -dy, dx
    c = ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    if tag:
        attach_xdata(c, tag, "IfcOutlet")
    off = r * 0.35
    chord_half = math.sqrt(max(0.0, r * r - off * off))
    for sgn in (-1.0, 1.0):
        ox, oy = nx * (sgn * off), ny * (sgn * off)
        p0 = (cx + ox - dx * chord_half, cy + oy - dy * chord_half)
        p1 = (cx + ox + dx * chord_half, cy + oy + dy * chord_half)
        ctx.msp.add_line(p0, p1, dxfattribs={"layer": layer})


def _draw_outlet(ctx: DxfRenderContext, el: Dict[str, Any], layer: str) -> Tuple[float, float, float]:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    tag = str(el.get("tag", ""))
    r = 0.11 * u
    cx, cy = _offset_to_wall_face(ctx, cx, cy, r)
    rot = float(el.get("rotation_deg", 0.0) or 0.0)
    _draw_outlet_symbol_at(ctx, cx, cy, r, rot, layer, tag=tag)
    ctx.record_pts(tag, [(cx - r, cy - r), (cx + r, cy + r)])
    return (cx, cy, r)


def _draw_db_panel(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(0.24, float(el.get("width", 0.12))) * u
    d = max(0.42, float(el.get("depth", 0.38))) * u
    tag = str(el.get("tag", "DB"))
    pts = rotated_rect(cx, cy, w, d, float(el.get("rotation_deg", 0.0) or 0.0))
    pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    attach_xdata(pl, tag, "IfcDistributionBoard")
    # Diagonal split inside DB panel box
    ctx.msp.add_line(pts[0], pts[2], dxfattribs={"layer": layer})
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.8) * 0.85
    t = ctx.msp.add_text(tag, dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx - w * 1.15, cy), align=TextEntityAlignment.MIDDLE_RIGHT)
    ctx.record_pts(tag, pts)


def _draw_ac_unit(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(0.75, float(el.get("width", 0.85))) * u
    d = max(0.24, float(el.get("depth", 0.24))) * u
    tag = str(el.get("tag", "AC"))
    name = str(el.get("name", ""))
    is_outdoor = tag.upper().endswith("-OUT") or "OUTDOOR" in name.upper() or "CONDENSER" in name.upper()
    pts = rotated_rect(cx, cy, w, d, float(el.get("rotation_deg", 0.0) or 0.0))
    pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    attach_xdata(pl, tag, "IfcUnitaryEquipment")

    m_btu = re.search(r"(\d{1,3}(?:,\d{3})+|\d{4,6})\s*BTU", name, re.IGNORECASE)
    btu_short = f"{int(m_btu.group(1).replace(',', '')) // 1000}k BTU" if m_btu else ""
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.5) * 0.78

    if is_outdoor:
        # Fan circle inside condenser box
        fr = min(w, d) * 0.36
        ctx.msp.add_circle((cx, cy), fr, dxfattribs={"layer": layer})
        ctx.msp.add_line((cx - fr * 0.7, cy - fr * 0.7), (cx + fr * 0.7, cy + fr * 0.7), dxfattribs={"layer": layer})
        ctx.msp.add_line((cx - fr * 0.7, cy + fr * 0.7), (cx + fr * 0.7, cy - fr * 0.7), dxfattribs={"layer": layer})
        short_lbl = f"CDU {btu_short}".strip()
        offset_y = -d * 0.95
        va = TextEntityAlignment.TOP_CENTER
    else:
        # Indoor FCU louvers
        ctx.msp.add_line((cx - w * 0.42, cy), (cx + w * 0.42, cy), dxfattribs={"layer": layer})
        short_lbl = f"FCU {btu_short}".strip()
        offset_y = d * 0.95
        va = TextEntityAlignment.BOTTOM_CENTER

    t = ctx.msp.add_text(short_lbl, dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx, cy + offset_y), align=va)
    ctx.record_pts(tag, pts)


def _draw_water_tank(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(0.8, float(el.get("width", 1.1))) * u
    r = w * 0.48
    tag = str(el.get("tag", "TANK"))
    name = str(el.get("name", ""))
    m_cap = re.search(r"(\d[\d,]*)\s*L", tag + " " + name, re.IGNORECASE)
    cap_lbl = f"{m_cap.group(1)}L" if m_cap else ""
    c = ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    attach_xdata(c, tag, "IfcBuildingElementProxy")
    ctx.msp.add_circle((cx, cy), r * 0.22, dxfattribs={"layer": layer})
    ctx.msp.add_line((cx - r * 0.85, cy), (cx + r * 0.85, cy), dxfattribs={"layer": layer, "linetype": "DASHED"})
    ctx.msp.add_line((cx, cy - r * 0.85), (cx, cy + r * 0.85), dxfattribs={"layer": layer, "linetype": "DASHED"})
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.5) * 0.78
    lbl = f"TANK {cap_lbl}".strip()
    t = ctx.msp.add_text(lbl, dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx + r * 1.15, cy - r * 0.45), align=TextEntityAlignment.MIDDLE_LEFT)
    ctx.record_pts(tag, [(cx - r, cy - r), (cx + r, cy + r)])


def _draw_water_pump(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(0.36, float(el.get("width", 0.38))) * u
    d = max(0.30, float(el.get("depth", 0.34))) * u
    tag = str(el.get("tag", "PUMP"))
    pts = rotated_rect(cx, cy, w, d, float(el.get("rotation_deg", 0.0) or 0.0))
    pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    attach_xdata(pl, tag, "IfcBuildingElementProxy")
    pr = min(w, d) * 0.38
    ctx.msp.add_circle((cx, cy), pr, dxfattribs={"layer": layer})
    # Impeller triangle inside pump circle
    ctx.msp.add_lwpolyline(
        [(cx - pr * 0.45, cy - pr * 0.55), (cx + pr * 0.65, cy), (cx - pr * 0.45, cy + pr * 0.55)],
        close=True,
        dxfattribs={"layer": layer},
    )
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.4) * 0.75
    t = ctx.msp.add_text("PUMP", dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx - w * 0.75, cy), align=TextEntityAlignment.MIDDLE_RIGHT)
    ctx.record_pts(tag, pts)


def _draw_valve(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    tag = str(el.get("tag", "VALVE"))
    s = 0.14 * u
    # Classic bow-tie gate/isolation valve symbol
    v1 = ctx.msp.add_lwpolyline(
        [(cx - s, cy - s * 0.75), (cx + s, cy - s * 0.75), (cx, cy)],
        close=True,
        dxfattribs={"layer": layer},
    )
    ctx.msp.add_lwpolyline(
        [(cx - s, cy + s * 0.75), (cx + s, cy + s * 0.75), (cx, cy)],
        close=True,
        dxfattribs={"layer": layer},
    )
    attach_xdata(v1, tag, "IfcBuildingElementProxy")
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.4) * 0.72
    t = ctx.msp.add_text("V", dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx + s * 1.45, cy), align=TextEntityAlignment.MIDDLE_LEFT)
    ctx.record_pts(tag, [(cx - s, cy - s), (cx + s, cy + s)])


def _draw_water_meter(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    tag = str(el.get("tag", "WM"))
    r = 0.18 * u
    c = ctx.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})
    attach_xdata(c, tag, "IfcBuildingElementProxy")
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.4) * 0.78
    tm = ctx.msp.add_text("M", dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h * 0.9})
    tm.set_placement((cx, cy), align=TextEntityAlignment.MIDDLE_CENTER)
    t = ctx.msp.add_text("WM", dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx + r * 1.35, cy), align=TextEntityAlignment.MIDDLE_LEFT)
    ctx.record_pts(tag, [(cx - r, cy - r), (cx + r, cy + r)])


def _draw_septic_tank(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(1.0, float(el.get("width", 1.25))) * u
    r = w * 0.50
    tag = str(el.get("tag", "SAT"))
    name = str(el.get("name", ""))
    m_cap = re.search(r"(\d[\d,]*)\s*L", tag + " " + name, re.IGNORECASE)
    cap_lbl = f"{m_cap.group(1)}L" if m_cap else ""
    pts = rotated_rect(cx, cy, w, w, 0.0)
    box = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer, "linetype": "DASHED"})
    attach_xdata(box, tag, "IfcBuildingElementProxy")
    ctx.msp.add_circle((cx, cy), r * 0.88, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    ctx.msp.add_circle((cx, cy), r * 0.24, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.5) * 0.78
    lbl = f"SAT {cap_lbl}".strip()
    t = ctx.msp.add_text(lbl, dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((cx + w * 0.62, cy), align=TextEntityAlignment.MIDDLE_LEFT)
    ctx.record_pts(tag, pts)


def _get_or_create_manhole_block(
    ctx: DxfRenderContext,
    w: float,
    d: float,
    layer: str,
) -> str:
    """Create a reusable DXF Block for a manhole/catch basin with a WIPEOUT mask on `layer`."""
    u = ctx.unit_scale
    w_mm = int(round((w / u) * 1000))
    d_mm = int(round((d / u) * 1000))
    bname = f"DEBIM_MH_{w_mm}x{d_mm}"
    if bname in ctx.doc.blocks:
        return bname

    blk = ctx.doc.blocks.new(name=bname)
    hw, hd = w * 0.5, d * 0.5
    wipe_pts = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    blk.add_wipeout(wipe_pts, dxfattribs={"layer": layer})
    blk.add_lwpolyline(wipe_pts, close=True, dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    blk.add_line((-hw, -hd), (hw, hd), dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    blk.add_line((-hw, hd), (hw, -hd), dxfattribs={"layer": layer, "linetype": "CONTINUOUS"})
    return bname


def _draw_manhole(ctx: DxfRenderContext, el: Dict[str, Any], layer: str, text_layer: str) -> None:
    u = ctx.unit_scale
    x, y = _xy_of(el)
    cx, cy = x * u, y * u
    w = max(0.55, float(el.get("width", 0.6))) * u
    d = max(0.55, float(el.get("depth", 0.6))) * u
    rot = float(el.get("rotation_deg", 0.0) or 0.0)
    tag = str(el.get("tag", "MH"))
    bname = _get_or_create_manhole_block(ctx, w, d, layer)
    ref = ctx.msp.add_blockref(bname, (cx, cy), dxfattribs={"layer": layer, "rotation": rot})
    attach_xdata(ref, tag, "IfcBuildingElementProxy")
    pts = rotated_rect(cx, cy, w, d, rot)
    h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.35) * 0.72
    short_lbl = "MH-01" if "DRAIN-MH" in tag.upper() else "MH"
    tx = cx + w * 0.65 if cx >= 5.0 * u else cx - w * 0.65
    align = TextEntityAlignment.MIDDLE_LEFT if cx >= 5.0 * u else TextEntityAlignment.MIDDLE_RIGHT
    t = ctx.msp.add_text(short_lbl, dxfattribs={"layer": text_layer, "style": ctx.ts_name, "height": h})
    t.set_placement((tx, cy), align=align)
    ctx.record_pts(tag, pts)


def _pipe_target_storey(pipe: Dict[str, Any], storey_ids: List[str]) -> Optional[str]:
    """Infer a branch pipe's destination storey if its tag explicitly targets a different storey ID."""
    tag_u = str(pipe.get("tag", "")).upper()
    pst = str(pipe.get("storey", ""))
    tokens = set(re.split(r"[^A-Z0-9]+", tag_u))
    for sid in storey_ids:
        sid_u = str(sid).upper()
        if sid_u and sid_u != pst.upper() and sid_u in tokens:
            return sid
    return None


def _closest_point_on_segments(
    pt: Tuple[float, float],
    segments: List[Tuple[Tuple[float, float], Tuple[float, float]]],
) -> Tuple[Optional[Tuple[float, float]], float]:
    best_pt: Optional[Tuple[float, float]] = None
    best_d = math.inf
    for a, b in segments:
        dx, dy = b[0] - a[0], b[1] - a[1]
        sq = dx * dx + dy * dy
        if sq < 1e-12:
            continue
        t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / sq))
        proj = (a[0] + t * dx, a[1] + t * dy)
        d = math.hypot(pt[0] - proj[0], pt[1] - proj[1])
        if d < best_d:
            best_d = d
            best_pt = proj
    return best_pt, best_d


def _draw_mep_plan_power(
    ctx: DxfRenderContext,
    proxies: List[Dict[str, Any]],
    pipes: List[Dict[str, Any]],
    e_power: str,
    e_wire: str,
    e_panel: str,
    e_text: str,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    ext: float,
    uniform_br: float,
) -> None:
    st = ctx.target_storey
    u = ctx.unit_scale
    storey_ids = [str(s.get("id", "")) for s in (ctx.resolved.get("storeys", []) or []) if isinstance(s, dict)]

    out_count = 0
    outlet_targets: List[Tuple[float, float, float]] = []
    db_positions: List[Tuple[float, float]] = []
    for p in proxies:
        if not ctx.match_storey(p):
            continue
        cls = str(p.get("class", ""))
        if cls == "IfcOutlet":
            outlet_targets.append(_draw_outlet(ctx, p, e_power))
            out_count += 1
        elif cls == "IfcDistributionBoard":
            _draw_db_panel(ctx, p, e_panel, e_text)
            db_positions.append(_xy_of(p))

    # Gather real power conduits for this storey (and pull under-slab branches whose tag targets this storey)
    power_pipes: List[Dict[str, Any]] = []
    trunk_pipes: List[Dict[str, Any]] = []
    main_feeder_pipe: Optional[Dict[str, Any]] = None
    has_ground_elec = False

    for pipe in pipes:
        sys_t = str(pipe.get("system_type", "")).upper()
        tag = str(pipe.get("tag", "")).upper()
        pst = str(pipe.get("storey", ""))
        if sys_t == "MAIN_FEEDER" and main_feeder_pipe is None:
            main_feeder_pipe = pipe

        target_st = _pipe_target_storey(pipe, storey_ids) if tag.startswith("COND-BR-OUT-") else None
        is_for_this_storey = ctx.match_storey(pipe) and (target_st is None or target_st == st)
        is_from_lower_storey = (target_st == st) and not ctx.match_storey(pipe)

        if is_for_this_storey or is_from_lower_storey:
            # Skip outdoor condenser wall-penetration stubs on power plans (shown on AC plans)
            if tag.startswith("COND-PWR-AC-") and tag.endswith("-OUT"):
                continue
            if tag.startswith("COND") and sys_t == "POWER":
                power_pipes.append(pipe)
            elif tag.startswith("COND") and "TRUNK" in tag and ctx.match_storey(pipe):
                trunk_pipes.append(pipe)
            elif sys_t == "MAIN_FEEDER" and ctx.match_storey(pipe):
                _draw_pipe_run(ctx, pipe, layer=e_panel, riser_label=None, text_layer=e_text)

        # Show underground ELEC main feeder entering DB on lowest non-ground storey
        non_gnd = [s for s in storey_ids if s.lower() != "ground"]
        if non_gnd and st == non_gnd[0] and tag.startswith("ELEC") and pst.lower() == "ground":
            _draw_pipe_run(ctx, pipe, layer=e_power, linetype="CONTINUOUS", text_layer=e_text, fillet_radius=0.22 * u)
            has_ground_elec = True

    # Build trunk segments from both POWER trunks and any shared TRUNK conduits on this storey
    all_trunk_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    drawn_trunk_tags: set = set()
    for tp in power_pipes:
        if "TRUNK" in str(tp.get("tag", "")).upper():
            pts_m, is_v = _pipe_pts_2d(tp, 1.0)
            if not is_v:
                for i in range(len(pts_m) - 1):
                    all_trunk_segs.append((pts_m[i], pts_m[i + 1]))
            drawn_trunk_tags.add(str(tp.get("tag", "")).upper())

    # Include shared TRUNK conduits (e.g. LIGHTING trunk) when a POWER branch needs them
    shared_trunk_segs: List[Tuple[Tuple[float, float], Tuple[float, float], Dict[str, Any]]] = []
    for tp in trunk_pipes:
        pts_m, is_v = _pipe_pts_2d(tp, 1.0)
        if not is_v:
            for i in range(len(pts_m) - 1):
                shared_trunk_segs.append((pts_m[i], pts_m[i + 1], tp))

    active_shared_trunks: Dict[str, Dict[str, Any]] = {}
    branch_tie_ins: Dict[int, List[Tuple[float, float]]] = {}
    for idx, bp in enumerate(power_pipes):
        tag_u = str(bp.get("tag", "")).upper()
        if not tag_u.startswith("COND-BR-") or "TRUNK" in tag_u:
            continue
        pts_m, is_v = _pipe_pts_2d(bp, 1.0)
        if is_v or not pts_m:
            continue
        start_pt = pts_m[0]
        _, d_own = _closest_point_on_segments(start_pt, all_trunk_segs)
        if d_own <= 0.08:
            continue
        # Try to attach onto nearest shared trunk on the same storey (if within reasonable span)
        if shared_trunk_segs:
            cand_segs = [(a, b) for a, b, _ in shared_trunk_segs]
            hit_pt, d_sh = _closest_point_on_segments(start_pt, cand_segs)
            if hit_pt is not None and d_sh <= 2.5:
                for a, b, tp in shared_trunk_segs:
                    hp, hd = _closest_point_on_segments(start_pt, [(a, b)])
                    if hp is not None and abs(hd - d_sh) < 1e-4:
                        active_shared_trunks[str(tp.get("tag", "")).upper()] = tp
                        break
                if d_sh > 0.05:
                    # Clean orthogonal tie-in from shared trunk to branch start
                    if abs(hit_pt[0] - start_pt[0]) > 0.05 and abs(hit_pt[1] - start_pt[1]) > 0.05:
                        branch_tie_ins[idx] = [hit_pt, (hit_pt[0], start_pt[1])]
                    else:
                        branch_tie_ins[idx] = [hit_pt]

    # Draw activated shared trunks
    for tp in active_shared_trunks.values():
        _draw_pipe_run(ctx, tp, layer=e_wire, linetype="DASHED", text_layer=e_text, fillet_radius=0.22 * u)

    # Draw all power conduits (prepending any computed orthogonal tie-in so corners fillet smoothly)
    for idx, bp in enumerate(power_pipes):
        tag_u = str(bp.get("tag", "")).upper()
        snap_t = outlet_targets if (tag_u.startswith("COND-BR-OUT-") or "PUMP-FEED" in tag_u) else None
        if idx in branch_tie_ins:
            raw_pts = _pipe_pts_2d(bp, 1.0)[0]
            bp_copy = dict(bp)
            bp_copy["waypoints"] = [[x, y, 0.0] for x, y in (branch_tie_ins[idx] + raw_pts)]
            _draw_pipe_run(
                ctx, bp_copy, layer=e_wire, linetype="DASHED", text_layer=e_text,
                fillet_radius=0.22 * u, skip_vertical_drop=("DROP" in tag_u),
                snap_targets=snap_t,
            )
        else:
            _draw_pipe_run(
                ctx, bp, layer=e_wire, linetype="DASHED", text_layer=e_text,
                fillet_radius=0.22 * u, skip_vertical_drop=("DROP" in tag_u),
                snap_targets=snap_t,
            )

    # On upper storeys (no local DB), place FROM DB riser dynamically from MAIN_FEEDER (or lower DB) XY
    if not db_positions:
        feeder_xy: Optional[Tuple[float, float]] = None
        feeder_dn = 0.025
        if main_feeder_pipe is not None:
            fpts, _ = _pipe_pts_2d(main_feeder_pipe, 1.0)
            if fpts:
                feeder_xy = fpts[0]
            feeder_dn = float(main_feeder_pipe.get("nominal_diameter", 0.025) or 0.025)
        else:
            for p in proxies:
                if str(p.get("class", "")) == "IfcDistributionBoard":
                    feeder_xy = _xy_of(p)
                    break
        if feeder_xy is not None:
            fx, fy = feeder_xy[0] * u, feeder_xy[1] * u
            _draw_riser_symbol(
                ctx, (fx, fy), layer=e_panel,
                radius=max(0.02 * u, feeder_dn * 0.5 * u),
                label=None, text_layer=e_text,
                tag=str(main_feeder_pipe.get("tag", "DB-RISER")) if main_feeder_pipe else "DB-RISER",
            )
            mid_x = ((min(axes_x.values()) + max(axes_x.values())) * 0.5 * u) if axes_x else fx
            on_left = fx <= mid_x
            t_fdb = ctx.msp.add_text(
                "FROM DB",
                dxfattribs={
                    "layer": e_text, "style": ctx.ts_name,
                    "height": ctx.annot_height("room_label_paper_mm", "room_label_height", 1.35) * 0.72,
                },
            )
            t_fdb.set_placement(
                (fx - 0.22 * u if on_left else fx + 0.22 * u, fy),
                align=TextEntityAlignment.MIDDLE_RIGHT if on_left else TextEntityAlignment.MIDDLE_LEFT,
            )

        # Label indoor AC power feed endpoints cleanly on upper storeys
        for ac_p in proxies:
            if ctx.match_storey(ac_p) and str(ac_p.get("class", "")) == "IfcUnitaryEquipment" and not str(ac_p.get("tag", "")).upper().endswith("-OUT"):
                ax, ay = _xy_of(ac_p)
                _draw_riser_symbol(
                    ctx, (ax * u, ay * u), layer=e_power,
                    radius=0.04 * u, label="AC", text_layer=e_text,
                    text_h=ctx.annot_height("room_label_paper_mm", "room_label_height", 1.25) * 0.68,
                    tag=str(ac_p.get("tag", "")),
                )

    _draw_mep_legend(
        ctx, axes_x, axes_y, ext, uniform_br,
        title=f"POWER LEGEND ({st or ''})",
        lines=[
            f"\u00a0\u00a0\u00a0\u00a0\u00a0\u00a0เต้ารับคู่มีกราวด์ ({out_count} จุด)",
            "DB  ตู้ไฟหลัก (Distribution Board)",
            "---  ท่อร้อยสายวงจรปลั๊ก PVC Ø20mm",
            "───  สายเมนเข้าตู้ DB (NYV/THW)" if has_ground_elec else "───  ท่อเมนขึ้น/ลงตู้ DB",
        ],
        layer=e_text,
    )
    # Draw crisp vector duplex outlet symbol inside POWER LEGEND box (avoids missing Unicode glyph)
    if axes_x and axes_y:
        xs = sorted(float(v) for v in axes_x.values())
        ys = sorted(float(v) for v in axes_y.values())
        dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
        ch_h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.8) * 0.90
        lx = xs[-1] * u + ext + uniform_br + dim_h * 6.5
        ly = ys[-1] * u
        _draw_outlet_symbol_at(ctx, lx + 0.14 * u, ly - ch_h * 1.98, 0.11 * u, 0.0, e_power)


def _draw_mep_legend(
    ctx: DxfRenderContext,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    ext: float,
    uniform_br: float,
    title: str,
    lines: List[str],
    layer: str,
) -> None:
    if not axes_x or not axes_y:
        return
    u = ctx.unit_scale
    xs = sorted(float(v) for v in axes_x.values())
    ys = sorted(float(v) for v in axes_y.values())
    max_x = xs[-1] * u
    max_y = ys[-1] * u
    dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
    ch_h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.8) * 0.90

    lx = max_x + ext + uniform_br + dim_h * 6.5
    ly = max_y
    body = f"{title}\\P" + "\\P".join(lines)
    mt = ctx.msp.add_mtext(
        body,
        dxfattribs={"layer": layer, "style": ctx.ts_name, "char_height": ch_h, "width": 5.2 * u},
    )
    mt.set_location((lx, ly), attachment_point=1)
    # Clean box border around legend
    box_h = max(2.2 * u, (len(lines) + 2.0) * ch_h * 1.65)
    box_w = 5.4 * u
    pad = 0.25 * u
    ctx.msp.add_lwpolyline(
        [(lx - pad, ly + pad), (lx + box_w, ly + pad), (lx + box_w, ly - box_h), (lx - pad, ly - box_h)],
        close=True,
        dxfattribs={"layer": layer},
    )
    ctx.record_pts(None, [(lx - pad, ly - box_h), (lx + box_w, ly + pad)])


def draw_mep_plan_elements(
    ctx: DxfRenderContext,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    ext: float,
    uniform_br: float,
) -> None:
    """Render MEP overlays & legends for E-10x, E-11x, SN-11x, SN-12x, and AC-10x/11x sheets."""
    if not ctx.is_mep_plan:
        return

    proxies = [p for p in (ctx.resolved.get("proxies", []) or []) if isinstance(p, dict)]
    pipes = [p for p in (ctx.resolved.get("pipes", []) or []) if isinstance(p, dict)]

    e_light = ctx.layer_map.get("e_light", "E-LIGHT")
    e_power = ctx.layer_map.get("e_power", "E-POWER")
    e_wire = ctx.layer_map.get("e_wire", "E-WIRE")
    e_panel = ctx.layer_map.get("e_panel", "E-PANEL")
    e_text = ctx.layer_map.get("e_text", "E-ANNO-TEXT")

    sn_supply = ctx.layer_map.get("sn_supply", "SN-SUPPLY")
    sn_drain = ctx.layer_map.get("sn_drain", "SN-DRAIN")
    sn_vent = ctx.layer_map.get("sn_vent", "SN-VENT")
    sn_storm = "SN-STORM"
    if sn_storm not in ctx.doc.layers:
        ctx.doc.layers.add(sn_storm, color=140, linetype="CONTINUOUS", lineweight=25)
    sn_text = ctx.layer_map.get("sn_text", "SN-ANNO-TEXT")

    ac_equip = ctx.layer_map.get("hvac", "AC-EQUIP")
    ac_pipe = ctx.layer_map.get("ac_pipe", "AC-PIPE")
    ac_drain = ctx.layer_map.get("ac_drain", "AC-COND")
    ac_text = ctx.layer_map.get("ac_text", "AC-ANNO-TEXT")

    st = ctx.target_storey

    # 1. Electrical Lighting Plan (E-101 / E-102)
    if ctx.is_elec_lighting_plan:
        l_count = 0
        sw_count = 0
        for p in proxies:
            if not ctx.match_storey(p):
                continue
            cls = str(p.get("class", ""))
            if cls == "IfcLightFixture":
                _draw_light_fixture(ctx, p, e_light)
                l_count += 1
            elif cls == "IfcSwitchingDevice":
                _draw_switch(ctx, p, e_light, e_text)
                sw_count += 1
            elif cls == "IfcDistributionBoard":
                _draw_db_panel(ctx, p, e_panel, e_text)

        for pipe in pipes:
            if not ctx.match_storey(pipe):
                continue
            sys_t = str(pipe.get("system_type", "")).upper()
            tag = str(pipe.get("tag", "")).upper()
            if tag.startswith("COND") and sys_t == "LIGHTING":
                _draw_pipe_run(
                    ctx, pipe, layer=e_wire, linetype="DASHED", text_layer=e_text,
                    fillet_radius=0.22 * ctx.unit_scale, skip_vertical_drop=("DROP" in tag),
                )
            elif sys_t == "MAIN_FEEDER":
                _draw_pipe_run(ctx, pipe, layer=e_panel, riser_label=None, text_layer=e_text)

        db_tags = [str(p.get("tag", "")) for p in proxies if "DB" in str(p.get("tag", "")).upper() and str(p.get("class", "")) in ("IfcElectricDistributionBoard", "IfcElectricDistributionPoint", "IfcSwitchingDevice", "IfcBuildingElementProxy")]
        db_lbl = db_tags[0] if db_tags else "DB"
        _draw_mep_legend(
            ctx, axes_x, axes_y, ext, uniform_br,
            title=f"LIGHTING LEGEND ({st or ''})",
            lines=[
                f"⊕  LED Downlight ({l_count} จุด)",
                f"\u00a0\u00a0\u00a0\u00a0\u00a0\u00a0สวิตช์ไฟฟ้า ({sw_count} จุด)",
                "---  ท่อร้อยสาย PVC Ø16-20mm",
                f"DB  ตู้ไฟหลัก {db_lbl}",
            ],
            layer=e_text,
        )
        # Draw crisp vector switch icon inside LIGHTING LEGEND box
        if axes_x and axes_y:
            u = ctx.unit_scale
            xs = sorted(float(v) for v in axes_x.values())
            ys = sorted(float(v) for v in axes_y.values())
            dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
            ch_h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.8) * 0.90
            lx = xs[-1] * u + ext + uniform_br + dim_h * 6.5
            ly = ys[-1] * u
            _draw_switch_symbol_at(ctx, lx + 0.14 * u, ly - ch_h * 3.60, 0.11 * u, e_light)
        return

    # 2. Electrical Power & Receptacle Plan (E-111 / E-112)
    if ctx.is_elec_power_plan:
        _draw_mep_plan_power(ctx, proxies, pipes, e_power, e_wire, e_panel, e_text, axes_x, axes_y, ext, uniform_br)
        return

    # 3. Sanitary Cold Water Supply Plan (SN-111 / SN-112)
    is_first_habitable = (st == ctx.first_floor_storey_id)
    sub_storeys = {s for s in ctx.ground_beam_storeys if s != ctx.first_floor_storey_id}
    def _is_ground_sub(pst_val: str) -> bool:
        return is_first_habitable and (pst_val in sub_storeys or pst_val.lower() in ("ground", "gnd", "subgrade", "foundation"))

    if ctx.is_sn_supply_plan:
        cw_count = 0
        equip_count = 0
        for p in proxies:
            tag_u = str(p.get("tag", "")).upper()
            pst = str(p.get("storey", ""))
            if not (ctx.match_storey(p) or _is_ground_sub(pst)):
                continue
            if "TANK" in tag_u and "WATER" in tag_u:
                _draw_water_tank(ctx, p, sn_supply, sn_text)
                equip_count += 1
            elif tag_u.startswith("PUMP-"):
                _draw_water_pump(ctx, p, sn_supply, sn_text)
                equip_count += 1
            elif "VALVE" in tag_u and "WTR" in tag_u:
                _draw_valve(ctx, p, sn_supply, sn_text)
                equip_count += 1
            elif "METER" in tag_u and "WTR" in tag_u:
                _draw_water_meter(ctx, p, sn_supply, sn_text)
                equip_count += 1

        for pipe in pipes:
            sys_t = str(pipe.get("system_type", "")).upper()
            tag = str(pipe.get("tag", "")).upper()
            pst = str(pipe.get("storey", ""))
            if sys_t != "COLD_WATER":
                continue
            if ctx.match_storey(pipe) or _is_ground_sub(pst):
                dn_mm = int(round(float(pipe.get("nominal_diameter", 0.02)) * 1000))
                _draw_pipe_run(
                    ctx, pipe, layer=sn_supply, linetype="CONTINUOUS",
                    riser_label=f"CW Ø{dn_mm}" if "RISER" in tag else None,
                    text_layer=sn_text,
                )
                cw_count += 1

        _draw_mep_legend(
            ctx, axes_x, axes_y, ext, uniform_br,
            title=f"WATER SUPPLY LEGEND ({st or ''})",
            lines=[
                f"───  ท่อน้ำดี PVC/PPR ({cw_count} ช่วง)",
                "⊕  ท่อน้ำดีขึ้น-ลง (CW Riser)",
                "⊙  ถังเก็บน้ำดี (TANK)",
                "▷  ปั๊มน้ำอัตโนมัติ (PUMP)",
                "⋈  วาล์วตัดน้ำ (VALVE)",
                "Ⓜ  มิเตอร์น้ำประปา (WM)",
            ],
            layer=sn_text,
        )
        return

    # 4. Sanitary Soil, Waste & Vent Drainage Plan (SN-121 / SN-122)
    if ctx.is_sn_drain_plan:
        dr_count = 0
        mh_proxies: List[Dict[str, Any]] = []
        has_sat = False
        sat_cap_lbl = ""
        for p in proxies:
            tag_u = str(p.get("tag", "")).upper()
            pst = str(p.get("storey", ""))
            if not (ctx.match_storey(p) or _is_ground_sub(pst)):
                continue
            if "SEPTIC" in tag_u or "-SAT" in tag_u:
                _draw_septic_tank(ctx, p, sn_drain, sn_text)
                has_sat = True
                mc = re.search(r"(\d[\d,]*)\s*L", tag_u + " " + str(p.get("name", "")), re.IGNORECASE)
                if mc:
                    sat_cap_lbl = mc.group(1)
            elif "-MH-" in tag_u or tag_u.startswith("MH-"):
                mh_proxies.append(p)
        mh_count = len(mh_proxies)

        rw_count = 0
        for pipe in pipes:
            sys_t = str(pipe.get("system_type", "")).upper()
            tag = str(pipe.get("tag", "")).upper()
            pst = str(pipe.get("storey", ""))
            is_pub_drain = _is_ground_sub(pst) and tag.startswith("DRAIN-PUB")
            is_rw_storm = _is_ground_sub(pst) and (tag.startswith("RW-DRAIN-") or (tag.startswith("RW-DS-") and not tag.endswith("-ELBOW45")))
            if sys_t not in ("SOIL", "WASTE", "VENT") and not is_pub_drain and not is_rw_storm:
                continue
            if ctx.match_storey(pipe) or _is_ground_sub(pst):
                dn_mm = int(round(float(pipe.get("nominal_diameter", 0.05)) * 1000))
                if is_rw_storm:
                    _draw_pipe_run(
                        ctx, pipe, layer=sn_storm, linetype="CONTINUOUS", draw_flow_arrow=tag.startswith("RW-DRAIN-"),
                        riser_label=f"DS Ø{dn_mm}" if tag.endswith("-VERT") else None,
                        text_layer=sn_text,
                        double_line_min_dn=0.10,
                    )
                    rw_count += 1
                    continue
                lyr = sn_vent if sys_t == "VENT" else sn_drain
                prefix = "V" if sys_t == "VENT" else ("S" if sys_t == "SOIL" else ("D" if is_pub_drain else "W"))
                _draw_pipe_run(
                    ctx, pipe, layer=lyr, linetype="DASHED", draw_flow_arrow=True,
                    riser_label=f"{prefix}-Ø{dn_mm}" if ("STACK" in tag or "DROP" in tag) else None,
                    text_layer=sn_text,
                    double_line_min_dn=0.10,
                )
                dr_count += 1

        # Draw Manhole WIPEOUT blocks AFTER pipes so WIPEOUT cleanly masks pipes underneath
        for mh_p in mh_proxies:
            _draw_manhole(ctx, mh_p, sn_drain, sn_text)

        legend_lines = [
            f"- -  ท่อโสโครก/น้ำทิ้ง ({dr_count} ช่วง)",
            "S-Ø100  ท่อโสโครก (WC -> SAT)",
            "W-Ø40-75  ท่อน้ำทิ้ง (Basin/Sink/FD)",
            "V-Ø50  ท่ออากาศ (Vent Stack)",
            f"☒  บ่อพักระบายน้ำ ({mh_count} บ่อ)" if mh_count else "☒  บ่อพักระบายน้ำ (MH)",
            f"▣  ถังบำบัดน้ำเสีย (SAT {sat_cap_lbl}L)" if (has_sat and sat_cap_lbl) else "▣  ถังบำบัดน้ำเสีย (SAT)",
        ]
        if rw_count:
            legend_lines.append(f"───  ท่อระบายน้ำฝน RW ({rw_count} ช่วง)")
            legend_lines.append("⊕  ท่อลงน้ำฝน (DS Ø75 -> MH)")

        _draw_mep_legend(
            ctx, axes_x, axes_y, ext, uniform_br,
            title=f"DRAINAGE LEGEND ({st or ''})",
            lines=legend_lines,
            layer=sn_text,
        )
        return

    # 5. HVAC / Air-Conditioning Plan (AC-101 / AC-102)
    if ctx.is_ac_plan:
        ac_count = 0
        for p in proxies:
            if not ctx.match_storey(p):
                continue
            if str(p.get("class", "")) == "IfcUnitaryEquipment":
                _draw_ac_unit(ctx, p, ac_equip, ac_text)
                ac_count += 1

        for pipe in pipes:
            if not ctx.match_storey(pipe):
                continue
            sys_t = str(pipe.get("system_type", "")).upper()
            if sys_t == "REFRIGERANT":
                _draw_pipe_run(ctx, pipe, layer=ac_pipe, linetype="CONTINUOUS", text_layer=ac_text)
            elif sys_t == "CONDENSATE":
                _draw_pipe_run(ctx, pipe, layer=ac_drain, linetype="DASHED", draw_flow_arrow=True, text_layer=ac_text)

        _draw_mep_legend(
            ctx, axes_x, axes_y, ext, uniform_br,
            title=f"HVAC LEGEND ({st or ''})",
            lines=[
                f"□  เครื่องปรับอากาศ ({ac_count} ชิ้น)",
                "FCU  คอยล์เย็น (Indoor Unit)",
                "CDU  คอยล์ร้อน (Outdoor Unit)",
                "───  ท่อน้ำยา (REF Ø13-16mm)",
                "- -  ท่อน้ำทิ้งแอร์ (PVC Ø20mm)",
            ],
            layer=ac_text,
        )
