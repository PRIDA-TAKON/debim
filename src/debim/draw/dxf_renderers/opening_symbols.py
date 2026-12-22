"""Standard Thai architectural door/window Plan & Elevation symbols (8 glass types).

Reference types implemented with exact CAD conventions (Plan + Elevation):
  1. SWING          (บานเปิด / สวิง)       - casement / swing door & window
  2. BIFOLD         (บานเฟี้ยม)             - accordion bi-fold panels
  3. SLIDING        (บานเลื่อน)             - multi-panel sliding (e.g. 2 or 4 panels)
  4. SLIDING_BYPASS (บานเลื่อนสลับ)         - 2-panel bypass sliding
  5. LOUVER         (บานเกล็ด)             - horizontal glass louver / jalousie
  6. AWNING         (บานกระทุ้ง)            - top-hung outward awning
  7. PIVOT          (บานหมุน)              - center/offset pivot leaf
  8. FIXED          (บานยึดตาย / FIX)      - non-operable fixed glass

Every entity is assigned explicitly to a non-"0" layer and supports optional WIPEOUT masking.
"""

from __future__ import annotations

import math
from typing import Any, List, Optional, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import DxfRenderContext

Point2 = Tuple[float, float]


def _poly_area_2d(pts: Sequence[Point2]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def _safe_wipeout(msp: Any, pts: Sequence[Point2], layer: str) -> None:
    if len(pts) < 3 or _poly_area_2d(pts) < 1e-6:
        return
    try:
        wo = msp.add_wipeout(list(pts), dxfattribs={"layer": layer})
        if wo is not None:
            wo.dxf.layer = layer
    except Exception:
        pass


def _rect(x0: float, y0: float, x1: float, y1: float) -> List[Point2]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def normalize_opening_kind(op_type: str = "", cls: str = "IfcWindow", tag: str = "") -> str:
    """Map IFC/debim operation_type or tag to one of the 8 standard glass opening types."""
    s = f"{op_type} {tag}".upper()
    if "BIFOLD" in s or "FOLD" in s or "เฟี้ยม" in s:
        return "BIFOLD"
    if "LOUVER" in s or "JALOUSIE" in s or "เกล็ด" in s:
        return "LOUVER"
    if "AWNING" in s or "TOP_HUNG" in s or "กระทุ้ง" in s:
        return "AWNING"
    if "PIVOT" in s or "REVOLV" in s or "หมุน" in s:
        return "PIVOT"
    if "FIXED" in s or "FIX" in s or "ยึดตาย" in s:
        return "FIXED"
    if "BYPASS" in s or "SLIDING_BYPASS" in s or "เลื่อนสลับ" in s:
        return "SLIDING_BYPASS"
    if "SLID" in s or "เลื่อน" in s:
        return "SLIDING"
    if "SWING" in s or "CASEMENT" in s or "เปิด" in s:
        return "SWING"
    return "SWING" if cls == "IfcDoor" else "FIXED"


def draw_glass_sheen(msp: Any, cx: float, cy: float, size: float, layer: str) -> None:
    """Draw the classic Thai architectural triple diagonal glass sheen tick (///)."""
    if size <= 1e-5:
        return
    ang = math.radians(40.0)
    dx, dy = math.cos(ang) * size, math.sin(ang) * size
    perp_x, perp_y = -math.sin(ang) * (size * 0.24), math.cos(ang) * (size * 0.24)
    for mult, k in ((-1.0, 0.72), (0.0, 1.0), (1.0, 0.72)):
        ox, oy = perp_x * mult, perp_y * mult
        msp.add_line(
            (cx + ox - dx * k * 0.5, cy + oy - dy * k * 0.5),
            (cx + ox + dx * k * 0.5, cy + oy + dy * k * 0.5),
            dxfattribs={"layer": layer},
        )


def draw_half_arrow(
    msp: Any,
    cx: float,
    cy: float,
    length: float,
    direction: float,
    layer: str,
    barb_up: bool = True,
) -> None:
    """Draw architectural sliding half-arrowhead (shaft + single angled barb)."""
    hl = length * 0.5
    x0, x1 = cx - hl * direction, cx + hl * direction
    by = (1.0 if barb_up else -1.0) * (length * 0.26)
    bx = x1 - direction * (length * 0.26)
    msp.add_lwpolyline([(x0, cy), (x1, cy), (bx, cy + by)], close=False, dxfattribs={"layer": layer})


def draw_opening_elevation_symbol(
    ctx: DxfRenderContext,
    kind: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    layer: str,
    fine_layer: str,
    tag_layer: str,
    panels: Optional[int] = None,
    swing_left: bool = True,
    double_swing: bool = False,
    frame_w: Optional[float] = None,
    use_wipeout: bool = True,
    is_door: bool = False,
) -> None:
    """Draw elevation geometry for any of the 8 standard Thai glass door/window types."""
    msp = ctx.msp
    sc = ctx.unit_scale
    w = x1 - x0
    h = y1 - y0
    if w <= 1e-4 or h <= 1e-4:
        return
    fw = frame_w if frame_w is not None else min(0.05 * sc, w * 0.08, h * 0.08)
    fw = min(fw, w * 0.14, h * 0.14)
    k = kind.upper()

    outer = _rect(x0, y0, x1, y1)
    if use_wipeout:
        _safe_wipeout(msp, outer, layer)
    msp.add_lwpolyline(outer, close=True, dxfattribs={"layer": layer})

    ix0, ix1 = x0 + fw, x1 - fw
    iy0 = y0 + (0.0 if is_door else fw)
    iy1 = y1 - fw
    iw, ih = ix1 - ix0, iy1 - iy0
    if iw <= 1e-4 or ih <= 1e-4:
        return
    msp.add_lwpolyline(_rect(ix0, iy0, ix1, iy1), close=True, dxfattribs={"layer": layer})
    sheen_sz = min(iw, ih) * 0.16
    sheen_sz = max(min(sheen_sz, 0.16 * sc), 0.06 * sc)

    if k == "SWING":
        if double_swing:
            mid = (ix0 + ix1) * 0.5
            msp.add_line((mid, iy0), (mid, iy1), dxfattribs={"layer": layer})
            for (px0, px1, hl) in ((ix0, mid, True), (mid, ix1, False)):
                hx, lx = (px0, px1) if hl else (px1, px0)
                my = (iy0 + iy1) * 0.5
                msp.add_line((hx, iy0), (lx, my), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                msp.add_line((hx, iy1), (lx, my), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                draw_glass_sheen(msp, (px0 + px1) * 0.5, my, sheen_sz * 0.85, fine_layer)
        else:
            hx, lx = (ix0, ix1) if swing_left else (ix1, ix0)
            my = (iy0 + iy1) * 0.5
            msp.add_line((hx, iy0), (lx, my), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            msp.add_line((hx, iy1), (lx, my), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            draw_glass_sheen(msp, (ix0 + ix1) * 0.5, my, sheen_sz, fine_layer)

    elif k == "BIFOLD":
        n = max(2, int(panels if panels is not None else 4))
        pw = iw / n
        for i in range(n):
            px0 = ix0 + pw * i
            px1 = px0 + pw
            if i > 0:
                msp.add_line((px0, iy0), (px0, iy1), dxfattribs={"layer": layer})
            # Inner stile
            sf = min(fw * 0.55, pw * 0.14)
            msp.add_lwpolyline(_rect(px0 + sf, iy0 + sf, px1 - sf, iy1 - sf), close=True, dxfattribs={"layer": fine_layer})
            # Alternating dashed fold triangle (^ / V)
            mid_x = (px0 + px1) * 0.5
            if i % 2 == 0:
                msp.add_line((px0, iy0), (mid_x, iy1), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                msp.add_line((mid_x, iy1), (px1, iy0), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            else:
                msp.add_line((px0, iy1), (mid_x, iy0), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                msp.add_line((mid_x, iy0), (px1, iy1), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            draw_glass_sheen(msp, mid_x, (iy0 + iy1) * 0.5, min(sheen_sz * 0.78, pw * 0.25), fine_layer)

    elif k == "SLIDING":
        n = max(2, int(panels if panels is not None else (4 if iw >= 2.2 * sc else 2)))
        pw = iw / n
        for i in range(n):
            px0 = ix0 + pw * i
            px1 = px0 + pw
            if i > 0:
                msp.add_line((px0, iy0), (px0, iy1), dxfattribs={"layer": layer})
            sf = min(fw * 0.55, pw * 0.12)
            msp.add_lwpolyline(_rect(px0 + sf, iy0 + sf, px1 - sf, iy1 - sf), close=True, dxfattribs={"layer": fine_layer})
            cx, cy = (px0 + px1) * 0.5, (iy0 + iy1) * 0.5
            draw_glass_sheen(msp, cx, cy, min(sheen_sz, pw * 0.22), fine_layer)
            # Active inner leaves get half-arrows pointing outward
            if n >= 4:
                if i == 1:
                    draw_half_arrow(msp, cx, cy - sheen_sz * 1.15, pw * 0.30, -1.0, fine_layer, barb_up=False)
                elif i == n - 2:
                    draw_half_arrow(msp, cx, cy - sheen_sz * 1.15, pw * 0.30, 1.0, fine_layer, barb_up=False)
            elif i == 0:
                draw_half_arrow(msp, cx, cy - sheen_sz * 1.10, pw * 0.34, 1.0, fine_layer, barb_up=False)

    elif k == "SLIDING_BYPASS":
        mid = (ix0 + ix1) * 0.5
        msp.add_line((mid, iy0), (mid, iy1), dxfattribs={"layer": layer})
        my = (iy0 + iy1) * 0.5
        draw_glass_sheen(msp, (ix0 + mid) * 0.5, my, sheen_sz * 0.85, fine_layer)
        draw_glass_sheen(msp, (mid + ix1) * 0.5, my, sheen_sz * 0.85, fine_layer)
        ar_len = min(iw * 0.22, 0.42 * sc)
        draw_half_arrow(msp, mid - ar_len * 0.20, my + sheen_sz * 0.65, ar_len, 1.0, fine_layer, barb_up=True)
        draw_half_arrow(msp, mid + ar_len * 0.20, my - sheen_sz * 0.65, ar_len, -1.0, fine_layer, barb_up=False)

    elif k == "LOUVER":
        n_bays = max(1, int(panels if panels is not None else (2 if iw >= 0.9 * sc else 1)))
        bw = iw / n_bays
        slat_step = max(0.09 * sc, ih / 12.0)
        for i in range(n_bays):
            bx0 = ix0 + bw * i
            bx1 = bx0 + bw
            if i > 0:
                msp.add_line((bx0, iy0), (bx0, iy1), dxfattribs={"layer": layer})
            yy = iy0 + slat_step
            while yy < iy1 - slat_step * 0.35:
                msp.add_line((bx0, yy), (bx1, yy), dxfattribs={"layer": fine_layer})
                yy += slat_step

    elif k == "AWNING":
        n_bays = max(1, int(panels if panels is not None else (3 if iw >= 1.5 * sc else 1)))
        bw = iw / n_bays
        for i in range(n_bays):
            bx0 = ix0 + bw * i
            bx1 = bx0 + bw
            if i > 0:
                msp.add_line((bx0, iy0), (bx0, iy1), dxfattribs={"layer": layer})
            mid_x = (bx0 + bx1) * 0.5
            # Top-hung inverted V dashed lines (hinges at top, swings out at bottom)
            msp.add_line((bx0, iy1), (mid_x, iy0), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            msp.add_line((bx1, iy1), (mid_x, iy0), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            draw_glass_sheen(msp, mid_x, (iy0 + iy1) * 0.5, min(sheen_sz * 0.85, bw * 0.22), fine_layer)

    elif k == "PIVOT":
        n_leaves = max(1, int(panels if panels is not None else (2 if iw >= 1.3 * sc else 1)))
        lw = iw / n_leaves
        for i in range(n_leaves):
            lx0 = ix0 + lw * i
            lx1 = lx0 + lw
            if i > 0:
                msp.add_line((lx0, iy0), (lx0, iy1), dxfattribs={"layer": layer})
            piv_x = lx0 + lw * (0.62 if i % 2 == 0 else 0.38)
            mid_y = (iy0 + iy1) * 0.5
            msp.add_line((piv_x, iy0), (piv_x, iy1), dxfattribs={"layer": fine_layer, "linetype": "CENTER"})
            # X dashed pivot swing indicator
            msp.add_line((lx0, iy0), (piv_x, mid_y), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            msp.add_line((lx0, iy1), (piv_x, mid_y), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            msp.add_line((lx1, iy0), (piv_x, mid_y), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
            msp.add_line((lx1, iy1), (piv_x, mid_y), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})

    else:  # FIXED
        draw_glass_sheen(msp, (ix0 + ix1) * 0.5, (iy0 + iy1) * 0.5, sheen_sz, fine_layer)
        th = max(0.08 * sc, min(ih * 0.22, 0.14 * sc))
        t = msp.add_text("FIX", dxfattribs={"layer": tag_layer, "style": ctx.ts_name, "height": th})
        t.set_placement((ix1 - th * 0.45, iy0 + th * 0.45), align=TextEntityAlignment.BOTTOM_RIGHT)


def draw_opening_plan_symbol(
    ctx: DxfRenderContext,
    kind: str,
    cx: float,
    cy: float,
    width: float,
    thick: float,
    *,
    rot_deg: float = 0.0,
    layer: str,
    fine_layer: str,
    panels: Optional[int] = None,
    swing_left: bool = True,
    flip_side: float = 1.0,
    frame_w: Optional[float] = None,
    use_wipeout: bool = True,
) -> None:
    """Draw plan symbol for any of the 8 standard Thai glass door/window types (rotated by rot_deg)."""
    msp = ctx.msp
    sc = ctx.unit_scale
    hw, ht = width * 0.5, thick * 0.5
    fw = frame_w if frame_w is not None else min(0.05 * sc, width * 0.08)
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def _xform(lx: float, ly: float) -> Point2:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

    def _line(a: Point2, b: Point2, lay: str, lt: Optional[str] = None) -> None:
        attribs = {"layer": lay}
        if lt:
            attribs["linetype"] = lt
        msp.add_line(_xform(*a), _xform(*b), dxfattribs=attribs)

    def _poly(pts: Sequence[Point2], lay: str, closed: bool = True, lt: Optional[str] = None) -> None:
        attribs = {"layer": lay}
        if lt:
            attribs["linetype"] = lt
        msp.add_lwpolyline([_xform(*p) for p in pts], close=closed, dxfattribs=attribs)

    if use_wipeout:
        _safe_wipeout(msp, [_xform(*p) for p in _rect(-hw, -ht, hw, ht)], layer)

    # Outer jamb frames at both ends
    _poly(_rect(-hw, -ht, -hw + fw, ht), layer)
    _poly(_rect(hw - fw, -ht, hw, ht), layer)
    iw = width - 2.0 * fw
    ix0, ix1 = -hw + fw, hw - fw
    k = kind.upper()
    fs = 1.0 if flip_side >= 0 else -1.0

    if k == "SWING":
        hx = ix0 if swing_left else ix1
        sgn = 1.0 if swing_left else -1.0
        leaf_t = min(0.04 * sc, thick * 0.3)
        _poly(_rect(hx, 0.0, hx + sgn * leaf_t, fs * iw) if swing_left else _rect(hx - leaf_t, 0.0, hx, fs * iw), layer)
        # Quarter-circle dashed arc
        n_seg = 12
        arc_pts: List[Point2] = []
        for i in range(n_seg + 1):
            a = (math.pi * 0.5) * (i / n_seg)
            ax = hx + sgn * iw * math.cos(a)
            ay = fs * iw * math.sin(a)
            arc_pts.append((ax, ay))
        _poly(arc_pts, fine_layer, closed=False, lt="DASHED")

    elif k == "BIFOLD":
        _line((ix0, ht * 0.4), (ix1, ht * 0.4), layer)
        _line((ix0, -ht * 0.4), (ix1, -ht * 0.4), layer)
        # Folded zigzag stacks on left and right sides
        fold_d = min(thick * 2.2, width * 0.16)
        fold_w = iw * 0.14
        for side_x, sgn in ((ix0, 1.0), (ix1, -1.0)):
            pts = [
                (side_x, 0.0),
                (side_x + sgn * fold_w * 0.33, -fs * fold_d),
                (side_x + sgn * fold_w * 0.66, 0.0),
                (side_x + sgn * fold_w, -fs * fold_d),
            ]
            _poly(pts, layer, closed=False)
            # Small inward arrow
            ax0 = side_x + sgn * (fold_w + iw * 0.06)
            ax1 = ax0 + sgn * (iw * 0.12)
            _line((ax0, -fs * fold_d * 0.5), (ax1, -fs * fold_d * 0.5), fine_layer)

    elif k == "SLIDING":
        n = max(2, int(panels if panels is not None else (4 if width >= 2.2 * sc else 2)))
        pw = iw / n
        off = ht * 0.32
        for i in range(n):
            px0 = ix0 + pw * i
            px1 = px0 + pw
            yy = off if (i % 2 == 0) else -off
            _poly(_rect(px0, yy - ht * 0.18, px1, yy + ht * 0.18), layer)
        # Sliding direction half-arrows outside frame
        ar_y = -fs * (ht + 0.16 * sc)
        ar_l = min(iw * 0.22, 0.45 * sc)
        _poly([(-ar_l * 1.15, ar_y), (-ar_l * 0.15, ar_y), (-ar_l * 0.35, ar_y - fs * ar_l * 0.22)], fine_layer, closed=False)
        _poly([(ar_l * 1.15, ar_y), (ar_l * 0.15, ar_y), (ar_l * 0.35, ar_y - fs * ar_l * 0.22)], fine_layer, closed=False)

    elif k == "SLIDING_BYPASS":
        mid = 0.0
        off = ht * 0.30
        _poly(_rect(ix0, off - ht * 0.18, mid + fw * 0.3, off + ht * 0.18), layer)
        _poly(_rect(mid - fw * 0.3, -off - ht * 0.18, ix1, -off + ht * 0.18), layer)
        ar_y = -fs * (ht + 0.14 * sc)
        ar_l = min(iw * 0.35, 0.45 * sc)
        _poly([(-ar_l * 0.5, ar_y), (ar_l * 0.5, ar_y), (ar_l * 0.30, ar_y - fs * ar_l * 0.20)], fine_layer, closed=False)

    elif k == "LOUVER":
        mid = 0.0
        _line((ix0, 0.0), (ix1, 0.0), layer)
        _line((mid, -ht * 0.6), (mid, ht * 0.6), layer)
        for sx in (-iw * 0.25, iw * 0.25):
            _line((sx - iw * 0.20, ht * 0.35), (sx + iw * 0.20, ht * 0.35), fine_layer)

    elif k == "AWNING":
        n = max(1, int(panels if panels is not None else (3 if width >= 1.5 * sc else 1)))
        bw = iw / n
        proj = min(thick * 2.1, bw * 0.55)
        for i in range(n):
            bx0 = ix0 + bw * i
            bx1 = bx0 + bw
            mid_x = (bx0 + bx1) * 0.5
            _poly(_rect(bx0, -ht * 0.35, bx1, ht * 0.35), layer)
            _poly(_rect(bx0, ht * 0.35, bx1, ht * 0.35 + fs * proj), fine_layer, closed=True, lt="DASHED")
            _line((bx0, ht * 0.35 + fs * proj), (mid_x, ht * 0.35), fine_layer, lt="DASHED")
            _line((bx1, ht * 0.35 + fs * proj), (mid_x, ht * 0.35), fine_layer, lt="DASHED")

    elif k == "PIVOT":
        n = max(1, int(panels if panels is not None else (2 if width >= 1.3 * sc else 1)))
        lw = iw / n
        for i in range(n):
            lx0 = ix0 + lw * i
            piv_x = lx0 + lw * 0.5
            r = lw * 0.5
            _line((piv_x, -r), (piv_x, r), layer)
            n_seg = 10
            arc1 = [(piv_x + r * math.cos(math.pi * 0.5 * j / n_seg), r * math.sin(math.pi * 0.5 * j / n_seg)) for j in range(n_seg + 1)]
            arc2 = [(piv_x - r * math.cos(math.pi * 0.5 * j / n_seg), -r * math.sin(math.pi * 0.5 * j / n_seg)) for j in range(n_seg + 1)]
            _poly(arc1, fine_layer, closed=False, lt="DASHED")
            _poly(arc2, fine_layer, closed=False, lt="DASHED")

    else:  # FIXED
        _line((ix0, 0.0), (ix1, 0.0), layer)
        _line((ix0, -ht * 0.35), (ix1, -ht * 0.35), fine_layer)
        _line((ix0, ht * 0.35), (ix1, ht * 0.35), fine_layer)
