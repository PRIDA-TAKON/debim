"""Reusable 2D elevation component library with layered WIPEOUT occlusion.

Designed to be shared across building elevations (A-201..A-204), building sections
(A-301..A-302), and future enlarged detail sheets:
  - A-401: Bathroom & Sanitary Elevations (draw_sanitary_elevation)
  - A-402: Enlarged Stair & Railing Details (draw_stair_elevation, draw_railing_elevation)
  - A-601: Door & Window Schedule / Elevations (draw_opening_elevation)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import DxfRenderContext, attach_xdata
from debim.draw.dxf_renderers.opening_symbols import (
    draw_opening_elevation_symbol,
    normalize_opening_kind,
)

Point2 = Tuple[float, float]


def poly_area_2d(pts: Sequence[Point2]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def safe_wipeout(msp: Any, pts: Sequence[Point2], layer: str) -> None:
    """Add a closed WIPEOUT polygon explicitly assigned to `layer` (never layer '0')."""
    if len(pts) < 3 or poly_area_2d(pts) < 1e-6:
        return
    try:
        wo = msp.add_wipeout(list(pts), dxfattribs={"layer": layer})
        if wo is not None:
            wo.dxf.layer = layer
    except Exception:
        pass


def rect_pts(x0: float, y0: float, x1: float, y1: float) -> List[Point2]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def draw_double_line_strip(
    ctx: DxfRenderContext,
    p0: Point2,
    p1: Point2,
    width: float,
    layer: str,
    use_wipeout: bool = True,
    tag: Optional[str] = None,
    ifc_class: Optional[str] = None,
    draw_centerline: bool = False,
    center_layer: Optional[str] = None,
) -> None:
    """Draw a double-line strip (pipe, gutter, ridge cap, beam edge) centered on p0->p1 with optional WIPEOUT."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1e-5 or width <= 1e-5:
        return
    nx, ny = (-dy / length) * (width * 0.5), (dx / length) * (width * 0.5)
    quad = [
        (p0[0] + nx, p0[1] + ny),
        (p1[0] + nx, p1[1] + ny),
        (p1[0] - nx, p1[1] - ny),
        (p0[0] - nx, p0[1] - ny),
    ]
    if use_wipeout:
        safe_wipeout(ctx.msp, quad, layer)
    pl = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": layer})
    if tag or ifc_class:
        attach_xdata(pl, tag, ifc_class)
    if draw_centerline:
        ctx.msp.add_line(
            p0,
            p1,
            dxfattribs={"layer": center_layer or layer, "linetype": "CENTER"},
        )


def is_exhaust_fan_opening(op: Dict[str, Any]) -> bool:
    """Generic check for exhaust fan / vent openings in walls."""
    tag_u = str(op.get("tag", "")).upper()
    op_type = str(op.get("operation_type", "")).upper()
    return ("FAN" in tag_u or "EXHAUST" in tag_u) or (op_type == "VOID_OPENING")


def build_opening_code_map(openings: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """Assign compact architectural codes (D1/D2..., W1/W2..., EF1...) grouped by class, size, and operation."""
    groups: Dict[str, Dict[Tuple[str, int, int, str], List[str]]] = {
        "D": {},
        "W": {},
        "EF": {},
    }
    for op in openings:
        tag = str(op.get("tag", ""))
        if not tag or "GATE" in tag.upper():
            continue
        cls = str(op.get("class", "IfcDoor"))
        w_mm = int(round(float(op.get("width", 0.9) or 0.9) * 1000.0))
        h_mm = int(round(float(op.get("height", 2.0) or 2.0) * 1000.0))
        op_type = str(op.get("operation_type", "")).upper()
        if is_exhaust_fan_opening(op):
            pfx = "EF"
        elif cls == "IfcDoor":
            pfx = "D"
        else:
            pfx = "W"
        key = (cls, w_mm, h_mm, op_type)
        groups[pfx].setdefault(key, []).append(tag)

    code_map: Dict[str, str] = {}
    for pfx, bucket in groups.items():
        sorted_keys = sorted(bucket.keys(), key=lambda k: (-k[1], -k[2], k[3]))
        for idx, k in enumerate(sorted_keys, start=1):
            code = f"{pfx}{idx}"
            for tag in bucket[k]:
                code_map[tag] = code
    return code_map


def draw_opening_elevation(
    ctx: DxfRenderContext,
    su0: float,
    su1: float,
    sz0: float,
    sz1: float,
    cls: str,
    op_type: str,
    frame_w: float,
    code_label: str,
    layer: str,
    fine_layer: str,
    tag_layer: str,
    tag: Optional[str] = None,
    use_wipeout: bool = True,
    show_tag: bool = True,
) -> None:
    """Reusable Door / Window elevation drawing delegating to the 8-type `opening_symbols` library."""
    sc = ctx.unit_scale
    pw = su1 - su0
    ph = sz1 - sz0
    if pw <= 1e-4 or ph <= 1e-4:
        return
    sfw = min(frame_w, pw * 0.14, ph * 0.14)
    kind = normalize_opening_kind(op_type=op_type, cls=cls, tag=tag or "")
    op_u = op_type.upper()
    is_door = (cls == "IfcDoor")
    draw_opening_elevation_symbol(
        ctx,
        kind=kind,
        x0=su0,
        y0=sz0,
        x1=su1,
        y1=sz1,
        layer=layer,
        fine_layer=fine_layer,
        tag_layer=tag_layer,
        swing_left=("LEFT" in op_u),
        double_swing=("DOUBLE" in op_u and is_door),
        frame_w=sfw,
        use_wipeout=use_wipeout,
        is_door=is_door,
    )
    if tag:
        pl_tag = ctx.msp.add_lwpolyline(rect_pts(su0, sz0, su1, sz1), close=True, dxfattribs={"layer": layer})
        attach_xdata(pl_tag, tag, cls)
    if not is_door:
        sill_ext = 0.06 * sc
        ctx.msp.add_line((su0 - sill_ext, sz0), (su1 + sill_ext, sz0), dxfattribs={"layer": layer})

    # Clean circular short door/window code (e.g. D1, D2, W1) — purely annotative scale
    if show_tag and code_label and pw >= 0.40 * sc and ph >= 0.50 * sc:
        th = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.7) * 0.85
        badge_r = max(th * 1.05, th * (0.42 * len(code_label) + 0.45))
        cy = sz1 - sfw - badge_r * 1.45 if is_door else (sz0 + sz1) * 0.5
        cx = (su0 + su1) * 0.5
        if (not is_door and pw >= 1.1 * sc) or ("DOUBLE" in op_u or "SLID" in op_u):
            cx = su0 + (su1 - su0) * 0.28
        safe_wipeout(
            ctx.msp,
            [(cx + badge_r * math.cos(math.radians(a)), cy + badge_r * math.sin(math.radians(a))) for a in range(0, 360, 30)],
            tag_layer,
        )
        ctx.msp.add_circle((cx, cy), badge_r, dxfattribs={"layer": tag_layer})
        t = ctx.msp.add_text(code_label, dxfattribs={"layer": tag_layer, "style": ctx.ts_name, "height": th})
        t.set_placement((cx, cy), align=TextEntityAlignment.MIDDLE_CENTER)


def draw_exhaust_fan_elevation(
    ctx: DxfRenderContext,
    cx: float,
    cz: float,
    w: float,
    h: float,
    layer: str,
    fine_layer: str,
    tag_layer: str,
    dim_layer: str,
    tag: Optional[str] = None,
    floor_z: Optional[float] = None,
    col_edge_x: Optional[float] = None,
    label_side: float = 1.0,
) -> None:
    """Draw a wall-mounted exhaust fan elevation symbol with callout label and height/offset dimensions."""
    sc = ctx.unit_scale
    hw, hh = w * 0.5, h * 0.5
    outer = rect_pts(cx - hw, cz - hh, cx + hw, cz + hh)
    safe_wipeout(ctx.msp, outer, layer)
    pl = ctx.msp.add_lwpolyline(outer, close=True, dxfattribs={"layer": layer})
    if tag:
        attach_xdata(pl, tag, "IfcWindow")

    r_fan = min(hw, hh) * 0.72
    ctx.msp.add_circle((cx, cz), r_fan, dxfattribs={"layer": layer})
    # 4 fan blades / crosshairs
    for ang in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(ang)
        ctx.msp.add_line(
            (cx, cz),
            (cx + r_fan * 0.85 * math.cos(rad), cz + r_fan * 0.85 * math.sin(rad)),
            dxfattribs={"layer": fine_layer},
        )
    # Centerline cross extending slightly beyond frame for dimension clarity
    ext = 0.08 * sc
    ctx.msp.add_line((cx - hw - ext, cz), (cx + hw + ext, cz), dxfattribs={"layer": fine_layer, "linetype": "CENTER"})
    ctx.msp.add_line((cx, cz - hh - ext), (cx, cz + hh + ext), dxfattribs={"layer": fine_layer, "linetype": "CENTER"})

    # Leader callout: พัดลมดูดอากาศ
    txt_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.7) * 0.72
    land_x = cx + label_side * 0.85 * sc
    land_y = cz + 0.50 * sc
    shoulder_x = land_x + label_side * 0.40 * sc
    ctx.msp.add_circle((cx + label_side * hw * 0.7, cz + hh * 0.7), 0.03 * sc, dxfattribs={"layer": tag_layer})
    ctx.msp.add_lwpolyline(
        [(cx + label_side * hw * 0.7, cz + hh * 0.7), (land_x, land_y), (shoulder_x, land_y)],
        close=False,
        dxfattribs={"layer": tag_layer},
    )
    align = TextEntityAlignment.BOTTOM_LEFT if label_side >= 0 else TextEntityAlignment.BOTTOM_RIGHT
    t = ctx.msp.add_text("พัดลมดูดอากาศ", dxfattribs={"layer": tag_layer, "style": ctx.ts_name, "height": txt_h})
    t.set_placement((shoulder_x + label_side * 0.06 * sc, land_y + txt_h * 0.25), align=align)

    dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.7) * 0.70
    dim_override = {
        "dimlfac": 1.0,
        "dimtxt": dim_h,
        "dimasz": dim_h * 0.75,
        "dimexo": dim_h * 0.35,
        "dimexe": dim_h * 0.45,
        "dimgap": dim_h * 0.28,
        "dimtxsty": ctx.ts_name,
        "dimdec": ctx.dimdec,
        "dimzin": 0,
        "dimdsep": ord("."),
    }
    # 1. Vertical height dimension from storey floor to fan center
    if floor_z is not None and abs(cz - floor_z) > 0.10 * sc:
        dim_x = cx + label_side * 0.48 * sc
        ctx.msp.add_linear_dim(
            base=(dim_x, floor_z),
            p1=(cx, floor_z),
            p2=(cx, cz),
            angle=90,
            override=dim_override,
            dxfattribs={"layer": dim_layer},
        ).render()

    # 2. Horizontal distance dimension from nearest column edge to fan center
    if col_edge_x is not None and abs(cx - col_edge_x) > 0.12 * sc:
        dim_y = cz - hh - 0.35 * sc
        x_lo, x_hi = min(col_edge_x, cx), max(col_edge_x, cx)
        ctx.msp.add_linear_dim(
            base=(x_lo, dim_y),
            p1=(x_lo, cz),
            p2=(x_hi, cz),
            override=dim_override,
            dxfattribs={"layer": dim_layer},
        ).render()


def draw_railing_elevation(
    ctx: DxfRenderContext,
    u0: float,
    u1: float,
    z_base: float,
    height: float,
    layer: str,
    fine_layer: str,
    tag: Optional[str] = None,
    post_spacing: float = 0.90,
    baluster_spacing: float = 0.15,
    include_mid_rail: bool = True,
    use_wipeout: bool = True,
) -> None:
    """Reusable architectural railing elevation: thick base rail, posts with width, balusters, top handrail."""
    sc = ctx.unit_scale
    span = u1 - u0
    if span < 0.08 * sc or height < 0.2 * sc:
        return
    z_top = z_base + height
    post_w = 0.045 * sc
    rail_h = 0.050 * sc
    mid_h = 0.030 * sc

    # Bottom curb/rail & top handrail (flush with outer faces of end posts!)
    ext_l, ext_r = u0 - post_w * 0.5, u1 + post_w * 0.5
    if use_wipeout:
        safe_wipeout(ctx.msp, rect_pts(ext_l, z_top - rail_h, ext_r, z_top), layer)

    pl_top = ctx.msp.add_lwpolyline(rect_pts(ext_l, z_top - rail_h, ext_r, z_top), close=True, dxfattribs={"layer": layer})
    if tag:
        attach_xdata(pl_top, tag, "IfcRailing")
    ctx.msp.add_lwpolyline(rect_pts(ext_l, z_base, ext_r, z_base + mid_h), close=True, dxfattribs={"layer": layer})

    # Optional mid-rails (2 horizontal bars for modern stainless guardrail look)
    if include_mid_rail:
        for frac in (0.36, 0.68):
            zm = z_base + height * frac
            ctx.msp.add_lwpolyline(rect_pts(u0, zm - mid_h * 0.4, u1, zm + mid_h * 0.4), close=True, dxfattribs={"layer": fine_layer})

    # Vertical balusters (thin) + structural posts (thick double-line)
    n_posts = max(2, int(round(span / (post_spacing * sc))) + 1)
    post_xs = [u0 + span * (i / (n_posts - 1)) for i in range(n_posts)]
    # Vertical balusters between posts
    if baluster_spacing > 0:
        bx = u0 + baluster_spacing * sc
        while bx < u1 - baluster_spacing * sc * 0.5:
            if all(abs(bx - px) > post_w * 0.8 for px in post_xs):
                ctx.msp.add_line((bx, z_base + mid_h), (bx, z_top - rail_h), dxfattribs={"layer": fine_layer})
            bx += baluster_spacing * sc
    for px in post_xs:
        p_pts = rect_pts(px - post_w * 0.5, z_base, px + post_w * 0.5, z_top - rail_h)
        if use_wipeout:
            safe_wipeout(ctx.msp, p_pts, layer)
        ctx.msp.add_lwpolyline(p_pts, close=True, dxfattribs={"layer": layer})


def draw_sloped_railing_elevation(
    ctx: DxfRenderContext,
    u0: float,
    z0: float,
    u1: float,
    z1: float,
    height: float,
    layer: str,
    fine_layer: str,
    tag: Optional[str] = None,
    post_spacing: float = 0.90,
    baluster_spacing: float = 0.15,
    include_mid_rail: bool = True,
    use_wipeout: bool = True,
) -> None:
    """Reusable sloped stair/ramp railing elevation: handrail, mid-rails, posts & vertical balusters."""
    sc = ctx.unit_scale
    du = u1 - u0
    dz = z1 - z0
    span_h = abs(du)
    if span_h < 0.12 * sc or height < 0.2 * sc:
        return

    post_w = 0.045 * sc
    rail_h = 0.050 * sc
    mid_h = 0.024 * sc
    slope_len = math.hypot(du, dz)
    # Normal unit vector pointing roughly upward for handrail strip thickness
    nx, nz = (-dz / slope_len), (du / slope_len)
    if nz < 0:
        nx, nz = -nx, -nz

    def _sloped_strip(z_off: float, thick: float, lay: str, xdata_tag: Optional[str] = None) -> None:
        a = (u0, z0 + z_off)
        b = (u1, z1 + z_off)
        quad = [
            (a[0], a[1]),
            (b[0], b[1]),
            (b[0] - nx * thick, b[1] - nz * thick),
            (a[0] - nx * thick, a[1] - nz * thick),
        ]
        if use_wipeout:
            safe_wipeout(ctx.msp, quad, lay)
        pl = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": lay})
        if xdata_tag:
            attach_xdata(pl, xdata_tag, "IfcRailing")

    # Compute post locations along horizontal run
    n_posts = max(2, int(round(span_h / (post_spacing * sc))) + 1)
    post_fracs = [i / (n_posts - 1) for i in range(n_posts)]
    post_us = [u0 + du * f for f in post_fracs]

    # Vertical balusters clipped cleanly between stair pitch line and top handrail
    if baluster_spacing > 0:
        n_bal = max(2, int(span_h / (baluster_spacing * sc)))
        for i in range(1, n_bal):
            f = i / n_bal
            bu = u0 + du * f
            bz = z0 + dz * f
            if all(abs(bu - pu) > post_w * 0.85 for pu in post_us):
                ctx.msp.add_line((bu, bz + mid_h), (bu, bz + height - rail_h), dxfattribs={"layer": fine_layer})

    # Structural posts (double-line with optional wipeout)
    for f in post_fracs:
        pu = u0 + du * f
        pz = z0 + dz * f
        p_pts = rect_pts(pu - post_w * 0.5, pz, pu + post_w * 0.5, pz + height - rail_h * 0.5)
        if use_wipeout:
            safe_wipeout(ctx.msp, p_pts, layer)
        ctx.msp.add_lwpolyline(p_pts, close=True, dxfattribs={"layer": layer})

    # Bottom sloped bar + optional mid-rails
    _sloped_strip(mid_h * 1.4, mid_h, layer)
    if include_mid_rail:
        for frac in (0.38, 0.68):
            _sloped_strip(height * frac, mid_h * 0.75, fine_layer)

    # Top handrail drawn last so it caps posts cleanly
    _sloped_strip(height, rail_h, layer, xdata_tag=tag)


def draw_stair_elevation(
    ctx: DxfRenderContext,
    u0: float,
    z0: float,
    u1: float,
    z1: float,
    n_risers: int,
    waist_thickness: float,
    layer: str,
    tag: Optional[str] = None,
) -> None:
    """Reusable stair flight elevation/section profile (stepped treads/risers + sloped waist slab)."""
    n = max(1, n_risers)
    du = (u1 - u0) / n
    dz = (z1 - z0) / n
    if abs(u1 - u0) > 0.15 * ctx.unit_scale:
        pts: List[Point2] = [(u0, z0)]
        for i in range(n):
            uc, zc = u0 + du * i, z0 + dz * i
            pts.append((uc, zc + dz))
            pts.append((uc + du, zc + dz))
        pts.append((u1, z1 - waist_thickness))
        pts.append((u0, z0 - waist_thickness))
        pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    else:
        fw = 0.90 * ctx.unit_scale
        uc = (u0 + u1) * 0.5
        pl = ctx.msp.add_lwpolyline(rect_pts(uc - fw * 0.5, min(z0, z1), uc + fw * 0.5, max(z0, z1)), close=True, dxfattribs={"layer": layer})
        for i in range(1, n):
            zy = z0 + dz * i
            ctx.msp.add_line((uc - fw * 0.5, zy), (uc + fw * 0.5, zy), dxfattribs={"layer": layer})
    if tag:
        attach_xdata(pl, tag, "IfcStair")


def _draw_sanitary_geom(
    target: Any,
    k: str,
    cx: float,
    floor_z: float,
    sc: float,
    layer: str,
    fine_layer: str,
) -> Any:
    """Emit sanitary elevation geometry (WIPEOUT first for tile masking) into `target` (msp or block)."""
    msp = target
    if "wc" in k or "toilet" in k:
        ped = [
            (cx - 0.14 * sc, floor_z),
            (cx + 0.14 * sc, floor_z),
            (cx + 0.13 * sc, floor_z + 0.14 * sc),
            (cx + 0.18 * sc, floor_z + 0.30 * sc),
            (cx + 0.19 * sc, floor_z + 0.40 * sc),
            (cx - 0.19 * sc, floor_z + 0.40 * sc),
            (cx - 0.18 * sc, floor_z + 0.30 * sc),
            (cx - 0.13 * sc, floor_z + 0.14 * sc),
        ]
        safe_wipeout(msp, ped, layer)
        pl = msp.add_lwpolyline(ped, close=True, dxfattribs={"layer": layer})
        seat = rect_pts(cx - 0.195 * sc, floor_z + 0.40 * sc, cx + 0.195 * sc, floor_z + 0.435 * sc)
        safe_wipeout(msp, seat, layer)
        msp.add_lwpolyline(seat, close=True, dxfattribs={"layer": layer})
        msp.add_line((cx - 0.17 * sc, floor_z + 0.34 * sc), (cx + 0.17 * sc, floor_z + 0.34 * sc), dxfattribs={"layer": fine_layer})
        for sgn in (-1.0, 1.0):
            msp.add_circle((cx + sgn * 0.10 * sc, floor_z + 0.04 * sc), 0.012 * sc, dxfattribs={"layer": fine_layer})
        tank = [
            (cx - 0.175 * sc, floor_z + 0.435 * sc),
            (cx + 0.175 * sc, floor_z + 0.435 * sc),
            (cx + 0.19 * sc, floor_z + 0.74 * sc),
            (cx - 0.19 * sc, floor_z + 0.74 * sc),
        ]
        lid = rect_pts(cx - 0.205 * sc, floor_z + 0.74 * sc, cx + 0.205 * sc, floor_z + 0.785 * sc)
        safe_wipeout(msp, tank, layer)
        safe_wipeout(msp, lid, layer)
        msp.add_lwpolyline(tank, close=True, dxfattribs={"layer": layer})
        msp.add_lwpolyline(lid, close=True, dxfattribs={"layer": layer})
        msp.add_lwpolyline(rect_pts(cx - 0.045 * sc, floor_z + 0.785 * sc, cx + 0.045 * sc, floor_z + 0.805 * sc), close=True, dxfattribs={"layer": fine_layer})
        msp.add_line((cx, floor_z + 0.785 * sc), (cx, floor_z + 0.805 * sc), dxfattribs={"layer": fine_layer})
        vx, vz = cx + 0.25 * sc, floor_z + 0.22 * sc
        msp.add_circle((vx, vz), 0.022 * sc, dxfattribs={"layer": fine_layer})
        msp.add_lwpolyline([(vx, vz + 0.022 * sc), (vx, floor_z + 0.36 * sc), (cx + 0.18 * sc, floor_z + 0.46 * sc)], close=False, dxfattribs={"layer": fine_layer})
        tx, tz = cx - 0.42 * sc, floor_z + 0.65 * sc
        safe_wipeout(msp, rect_pts(tx - 0.065 * sc, tz - 0.065 * sc, tx + 0.065 * sc, tz + 0.065 * sc), fine_layer)
        msp.add_lwpolyline(rect_pts(tx - 0.065 * sc, tz - 0.065 * sc, tx + 0.065 * sc, tz + 0.065 * sc), close=True, dxfattribs={"layer": fine_layer})
        msp.add_line((tx - 0.08 * sc, tz + 0.075 * sc), (tx + 0.08 * sc, tz + 0.075 * sc), dxfattribs={"layer": layer})
        return pl

    if "basin" in k or "sink" in k or "lav" in k:
        z_top = floor_z + 0.85 * sc
        bowl = [
            (cx - 0.28 * sc, z_top),
            (cx + 0.28 * sc, z_top),
            (cx + 0.24 * sc, z_top - 0.13 * sc),
            (cx + 0.14 * sc, z_top - 0.18 * sc),
            (cx - 0.14 * sc, z_top - 0.18 * sc),
            (cx - 0.24 * sc, z_top - 0.13 * sc),
        ]
        safe_wipeout(msp, bowl, layer)
        pl = msp.add_lwpolyline(bowl, close=True, dxfattribs={"layer": layer})
        rim = rect_pts(cx - 0.295 * sc, z_top - 0.028 * sc, cx + 0.295 * sc, z_top + 0.005 * sc)
        safe_wipeout(msp, rim, layer)
        msp.add_lwpolyline(rim, close=True, dxfattribs={"layer": layer})
        faucet = [
            (cx - 0.022 * sc, z_top + 0.005 * sc),
            (cx + 0.022 * sc, z_top + 0.005 * sc),
            (cx + 0.018 * sc, z_top + 0.155 * sc),
            (cx - 0.018 * sc, z_top + 0.155 * sc),
        ]
        safe_wipeout(msp, faucet, layer)
        msp.add_lwpolyline(faucet, close=True, dxfattribs={"layer": layer})
        msp.add_line((cx - 0.01 * sc, z_top + 0.13 * sc), (cx + 0.08 * sc, z_top + 0.145 * sc), dxfattribs={"layer": fine_layer})
        msp.add_line((cx - 0.018 * sc, z_top + 0.165 * sc), (cx + 0.045 * sc, z_top + 0.18 * sc), dxfattribs={"layer": layer})
        pipe = rect_pts(cx - 0.018 * sc, z_top - 0.29 * sc, cx + 0.018 * sc, z_top - 0.18 * sc)
        safe_wipeout(msp, pipe, fine_layer)
        msp.add_lwpolyline(pipe, close=True, dxfattribs={"layer": fine_layer})
        trap = rect_pts(cx - 0.036 * sc, z_top - 0.37 * sc, cx + 0.036 * sc, z_top - 0.29 * sc)
        safe_wipeout(msp, trap, fine_layer)
        msp.add_lwpolyline(trap, close=True, dxfattribs={"layer": layer})
        for sgn in (-1.0, 1.0):
            msp.add_circle((cx + sgn * 0.12 * sc, z_top - 0.33 * sc), 0.018 * sc, dxfattribs={"layer": fine_layer})
            msp.add_line((cx + sgn * 0.12 * sc, z_top - 0.312 * sc), (cx + sgn * 0.09 * sc, z_top - 0.18 * sc), dxfattribs={"layer": fine_layer})
        return pl

    z_mix = floor_z + 1.05 * sc
    z_top = floor_z + 2.08 * sc
    mix_box = rect_pts(cx - 0.10 * sc, z_mix - 0.045 * sc, cx + 0.10 * sc, z_mix + 0.045 * sc)
    safe_wipeout(msp, mix_box, layer)
    pl = msp.add_lwpolyline(mix_box, close=True, dxfattribs={"layer": layer})
    msp.add_circle((cx - 0.04 * sc, z_mix), 0.024 * sc, dxfattribs={"layer": fine_layer})
    msp.add_circle((cx + 0.04 * sc, z_mix), 0.024 * sc, dxfattribs={"layer": fine_layer})
    riser = rect_pts(cx - 0.012 * sc, z_mix + 0.045 * sc, cx + 0.012 * sc, z_top)
    safe_wipeout(msp, riser, layer)
    msp.add_lwpolyline(riser, close=True, dxfattribs={"layer": layer})
    head_w = 0.24 * sc
    rain_head = rect_pts(cx - head_w * 0.5, z_top - 0.03 * sc, cx + head_w * 0.5, z_top + 0.015 * sc)
    safe_wipeout(msp, rain_head, layer)
    msp.add_lwpolyline(rain_head, close=True, dxfattribs={"layer": layer})
    for i in range(-3, 4):
        sx = cx + i * (head_w * 0.12)
        msp.add_line((sx, z_top - 0.03 * sc), (sx + i * 0.008 * sc, z_top - 0.10 * sc), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
    hx, hz = cx + 0.16 * sc, floor_z + 1.48 * sc
    msp.add_lwpolyline(rect_pts(cx + 0.012 * sc, hz - 0.02 * sc, hx, hz + 0.02 * sc), close=True, dxfattribs={"layer": fine_layer})
    hand_head = rect_pts(hx - 0.015 * sc, hz - 0.06 * sc, hx + 0.015 * sc, hz + 0.12 * sc)
    safe_wipeout(msp, hand_head, layer)
    msp.add_lwpolyline(hand_head, close=True, dxfattribs={"layer": layer})
    msp.add_circle((hx, hz + 0.13 * sc), 0.038 * sc, dxfattribs={"layer": layer})
    hose_pts = [
        (cx + 0.06 * sc, z_mix - 0.045 * sc),
        (cx + 0.08 * sc, z_mix - 0.28 * sc),
        (cx + 0.14 * sc, z_mix - 0.34 * sc),
        (hx + 0.02 * sc, z_mix - 0.16 * sc),
        (hx, hz - 0.06 * sc),
    ]
    msp.add_lwpolyline(hose_pts, close=False, dxfattribs={"layer": fine_layer})
    return pl


def draw_sanitary_elevation(
    ctx: DxfRenderContext,
    kind: str,
    cx: float,
    floor_z: float,
    layer: str,
    fine_layer: str,
    tag: Optional[str] = None,
    as_block: bool = True,
) -> None:
    """Reusable detailed sanitary fixture elevation inserted as a movable DXF BLOCK with WIPEOUT."""
    sc = ctx.unit_scale
    k = kind.lower()
    if as_block:
        if "wc" in k or "toilet" in k:
            bname = "DEBIM_SAN_WC_ELEV"
        elif "basin" in k or "sink" in k or "lav" in k:
            bname = "DEBIM_SAN_BASIN_ELEV"
        else:
            bname = "DEBIM_SAN_SHOWER_ELEV"
        if bname not in ctx.doc.blocks:
            blk = ctx.doc.blocks.new(name=bname)
            _draw_sanitary_geom(blk, k, 0.0, 0.0, sc, layer, fine_layer)
        ref = ctx.msp.add_blockref(bname, (cx, floor_z), dxfattribs={"layer": layer})
        if tag:
            attach_xdata(ref, tag, "IfcSanitaryTerminal")
        return

    pl = _draw_sanitary_geom(ctx.msp, k, cx, floor_z, sc, layer, fine_layer)
    if tag and pl is not None:
        attach_xdata(pl, tag, "IfcSanitaryTerminal")


def draw_wall_finish_triangle(
    ctx: DxfRenderContext,
    cx: float,
    cy: float,
    code: str,
    layer: str,
    paper_mm: float = 1.65,
) -> None:
    """Standard architectural triangular wall material tag scaled purely to print scale."""
    th = ctx.annot_height("dim_text_paper_mm", "dim_text_height", paper_mm)
    tri_h = th * 2.35
    half_b = max(tri_h * 0.72, th * (0.58 * len(str(code)) + 0.42))
    pts = [(cx, cy + tri_h * 0.65), (cx - half_b, cy - tri_h * 0.35), (cx + half_b, cy - tri_h * 0.35)]
    safe_wipeout(ctx.msp, pts, layer)
    ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
    t = ctx.msp.add_text(str(code), dxfattribs={"layer": layer, "style": ctx.ts_name, "height": th * 0.92})
    t.set_placement((cx, cy - tri_h * 0.02), align=TextEntityAlignment.MIDDLE_CENTER)
