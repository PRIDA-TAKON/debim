"""Generic 2D architectural elevation renderers (A-201..A-204) and shared projection helpers.

Uses reusable elevation components and ordered WIPEOUT occlusion from `elevation_components.py`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.elevation_components import (
    Point2,
    build_opening_code_map,
    draw_double_line_strip,
    draw_exhaust_fan_elevation,
    draw_opening_elevation,
    draw_railing_elevation,
    draw_wall_finish_triangle,
    is_exhaust_fan_opening,
    poly_area_2d,
    safe_wipeout,
)
from debim.draw.dxf_renderers.helpers import DxfRenderContext, attach_xdata

Point3 = Tuple[float, float, float]


@dataclass(frozen=True)
class ViewBasis:
    """Orthographic 3D -> 2D elevation/section projection basis.

    project(x, y, z) returns (u, v, depth) in meters, where:
      - u is screen-horizontal (left -> right)
      - v is elevation Z
      - depth increases away from the viewer (smaller depth is closer)
    """

    name: str
    title_th: str
    title_en: str
    axis: str  # "x" (looking along +/-Y) or "y" (looking along +/-X)
    look_sign: float  # +1 for +Y / +X, -1 for -Y / -X
    ref_sum: float  # min+max used when flipping u so drawing stays in positive coords
    cut_coord: Optional[float] = None  # world Y (for axis=="x") or world X (for axis=="y")

    def project(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        if self.axis == "x":
            if self.look_sign > 0:
                u = x
                depth = y - (self.cut_coord if self.cut_coord is not None else 0.0)
            else:
                u = self.ref_sum - x
                depth = -y
            return (u, z, depth)
        else:
            if self.look_sign > 0:
                u = self.ref_sum - y
                depth = x - (self.cut_coord if self.cut_coord is not None else 0.0)
            else:
                u = y
                depth = -x
            return (u, z, depth)

    def grid_u_map(self, axes_x: Dict[str, float], axes_y: Dict[str, float]) -> Dict[str, float]:
        src = axes_x if self.axis == "x" else axes_y
        out: Dict[str, float] = {}
        for label, val in src.items():
            fv = float(val)
            if self.axis == "x":
                out[str(label)] = fv if self.look_sign > 0 else (self.ref_sum - fv)
            else:
                out[str(label)] = (self.ref_sum - fv) if self.look_sign > 0 else fv
        return out


def compute_grid_bounds(resolved: Dict[str, Any]) -> Tuple[float, float, float, float]:
    grids = resolved.get("grids", {}) or {}
    axes_x = [float(v) for v in (grids.get("axes_x") or {}).values()]
    axes_y = [float(v) for v in (grids.get("axes_y") or {}).values()]
    if axes_x and axes_y:
        return min(axes_x), max(axes_x), min(axes_y), max(axes_y)

    xs: List[float] = []
    ys: List[float] = []
    for w in resolved.get("walls", []) or []:
        for key in ("start", "end"):
            p = w.get(key)
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                xs.append(float(p[0]))
                ys.append(float(p[1]))
    for sl in resolved.get("slabs", []) or []:
        for p in sl.get("boundary", []) or []:
            if len(p) >= 2:
                xs.append(float(p[0]))
                ys.append(float(p[1]))
    if xs and ys:
        return min(xs), max(xs), min(ys), max(ys)
    return 0.0, 10.0, 0.0, 10.0


def build_elevation_basis(ctx: DxfRenderContext) -> ViewBasis:
    gx0, gx1, gy0, gy1 = compute_grid_bounds(ctx.resolved)
    sheet_u = str(ctx.sheet or "A-201").upper()
    if sheet_u == "A-202":
        return ViewBasis(
            name="north",
            title_th="รูปด้านหลัง",
            title_en="NORTH / REAR ELEVATION",
            axis="x",
            look_sign=-1.0,
            ref_sum=gx0 + gx1,
        )
    if sheet_u == "A-203":
        return ViewBasis(
            name="west",
            title_th="รูปด้านข้างซ้าย",
            title_en="WEST / LEFT ELEVATION",
            axis="y",
            look_sign=1.0,
            ref_sum=gy0 + gy1,
        )
    if sheet_u == "A-204":
        return ViewBasis(
            name="east",
            title_th="รูปด้านข้างขวา",
            title_en="EAST / RIGHT ELEVATION",
            axis="y",
            look_sign=-1.0,
            ref_sum=gy0 + gy1,
        )
    return ViewBasis(
        name="south",
        title_th="รูปด้านหน้า",
        title_en="SOUTH / FRONT ELEVATION",
        axis="x",
        look_sign=1.0,
        ref_sum=gx0 + gx1,
    )


def _storey_elev_map(resolved: Dict[str, Any]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for st in resolved.get("storeys", []) or []:
        if isinstance(st, dict) and st.get("id"):
            out[str(st["id"])] = float(st.get("elevation", 0.0) or 0.0)
    return out


def wall_3d_profile(wall: Dict[str, Any], storey_elevs: Dict[str, float]) -> List[Point3]:
    """Return closed 3D polygon along a wall's centerline (supports flat, sloped, and top_profile gable walls)."""
    s = wall.get("start")
    e = wall.get("end")
    if not (isinstance(s, (list, tuple)) and isinstance(e, (list, tuple)) and len(s) >= 2 and len(e) >= 2):
        return []
    sx, sy = float(s[0]), float(s[1])
    ex, ey = float(e[0]), float(e[1])
    z0 = float(s[2]) if len(s) >= 3 else storey_elevs.get(str(wall.get("storey", "")), 0.0)
    wlen = math.hypot(ex - sx, ey - sy)
    if wlen < 1e-6:
        return []
    h_default = float(wall.get("height", 3.0) or 3.0)
    top_profile = wall.get("top_profile")
    h_start = wall.get("height_start")
    h_end = wall.get("height_end")

    pts: List[Point3] = [(sx, sy, z0), (ex, ey, z0)]
    if isinstance(top_profile, list) and len(top_profile) >= 2:
        prof_pts = sorted(
            ((float(p[0]), float(p[1])) for p in top_profile if isinstance(p, (list, tuple)) and len(p) >= 2),
            key=lambda item: item[0],
            reverse=True,
        )
        for dist_s, h_val in prof_pts:
            t = max(0.0, min(1.0, dist_s / wlen))
            pts.append((sx + (ex - sx) * t, sy + (ey - sy) * t, z0 + max(0.0, h_val)))
    elif h_start is not None or h_end is not None:
        hs = float(h_start if h_start is not None else h_default)
        he = float(h_end if h_end is not None else h_default)
        pts.append((ex, ey, z0 + he))
        pts.append((sx, sy, z0 + hs))
    else:
        pts.append((ex, ey, z0 + h_default))
        pts.append((sx, sy, z0 + h_default))
    return pts


def roof_3d_faces(roof: Dict[str, Any]) -> Tuple[List[Tuple[str, List[Point3]]], float]:
    """Build 3D planar face polygons for HIP, GABLE, SHED, or FLAT roofs."""
    raw = roof.get("boundary") or []
    if len(raw) < 3:
        return [], float(roof.get("elevation", 0.0) or 0.0)
    xs = [float(p[0]) for p in raw]
    ys = [float(p[1]) for p in raw]
    bx0, bx1 = min(xs), max(xs)
    by0, by1 = min(ys), max(ys)

    oh_default = float(roof.get("overhang", 0.0) or 0.0)
    oh_edges = roof.get("overhang_edges") or {}
    x0 = bx0 - float(oh_edges.get("left", oh_default))
    x1 = bx1 + float(oh_edges.get("right", oh_default))
    y0 = by0 - float(oh_edges.get("front", oh_default))
    y1 = by1 + float(oh_edges.get("rear", oh_default))
    w, h = x1 - x0, y1 - y0
    eave_z = float(roof.get("elevation", 0.0) or 0.0)
    pitch_deg = float(roof.get("pitch_deg", 0.0) or 0.0)
    rtype = str(roof.get("roof_type", "FLAT")).upper()
    orient = str(roof.get("ridge_orientation", "")).upper()
    if orient not in ("X", "Y"):
        orient = "X" if w >= h else "Y"

    faces: List[Tuple[str, List[Point3]]] = []
    if pitch_deg <= 0.1 or rtype == "FLAT":
        faces.append(("slope", [(x0, y0, eave_z), (x1, y0, eave_z), (x1, y1, eave_z), (x0, y1, eave_z)]))
        return faces, eave_z

    tan_p = math.tan(math.radians(pitch_deg))
    if rtype == "GABLE":
        if orient == "Y":
            xm = (x0 + x1) / 2.0
            ridge_z = eave_z + (w / 2.0) * tan_p
            faces.append(("slope", [(x0, y0, eave_z), (xm, y0, ridge_z), (xm, y1, ridge_z), (x0, y1, eave_z)]))
            faces.append(("slope", [(x1, y0, eave_z), (x1, y1, eave_z), (xm, y1, ridge_z), (xm, y0, ridge_z)]))
            faces.append(("gable", [(x0, y0, eave_z), (x1, y0, eave_z), (xm, y0, ridge_z)]))
            faces.append(("gable", [(x0, y1, eave_z), (x1, y1, eave_z), (xm, y1, ridge_z)]))
        else:
            ym = (y0 + y1) / 2.0
            ridge_z = eave_z + (h / 2.0) * tan_p
            faces.append(("slope", [(x0, y0, eave_z), (x1, y0, eave_z), (x1, ym, ridge_z), (x0, ym, ridge_z)]))
            faces.append(("slope", [(x0, y1, eave_z), (x0, ym, ridge_z), (x1, ym, ridge_z), (x1, y1, eave_z)]))
            faces.append(("gable", [(x0, y0, eave_z), (x0, y1, eave_z), (x0, ym, ridge_z)]))
            faces.append(("gable", [(x1, y0, eave_z), (x1, y1, eave_z), (x1, ym, ridge_z)]))
    elif rtype == "SHED":
        if orient == "Y":
            ridge_z = eave_z + w * tan_p
            faces.append(("slope", [(x0, y0, eave_z), (x1, y0, ridge_z), (x1, y1, ridge_z), (x0, y1, eave_z)]))
            faces.append(("gable", [(x0, y0, eave_z), (x1, y0, eave_z), (x1, y0, ridge_z)]))
            faces.append(("gable", [(x0, y1, eave_z), (x1, y1, eave_z), (x1, y1, ridge_z)]))
        else:
            ridge_z = eave_z + h * tan_p
            faces.append(("slope", [(x0, y0, eave_z), (x1, y0, eave_z), (x1, y1, ridge_z), (x0, y1, ridge_z)]))
            faces.append(("gable", [(x0, y0, eave_z), (x0, y1, eave_z), (x0, y1, ridge_z)]))
            faces.append(("gable", [(x1, y0, eave_z), (x1, y1, eave_z), (x1, y1, ridge_z)]))
    else:
        inset = min(w, h) / 2.0
        ridge_z = eave_z + inset * tan_p
        if w >= h:
            ym = (y0 + y1) / 2.0
            r0 = (x0 + inset, ym, ridge_z)
            r1 = (x1 - inset, ym, ridge_z)
            faces.append(("slope", [(x0, y0, eave_z), (x1, y0, eave_z), r1, r0]))
            faces.append(("slope", [(x1, y1, eave_z), (x0, y1, eave_z), r0, r1]))
            faces.append(("slope", [(x0, y1, eave_z), (x0, y0, eave_z), r0]))
            faces.append(("slope", [(x1, y0, eave_z), (x1, y1, eave_z), r1]))
        else:
            xm = (x0 + x1) / 2.0
            r0 = (xm, y0 + inset, ridge_z)
            r1 = (xm, y1 - inset, ridge_z)
            faces.append(("slope", [(x0, y0, eave_z), r0, r1, (x0, y1, eave_z)]))
            faces.append(("slope", [(x1, y1, eave_z), r1, r0, (x1, y0, eave_z)]))
            faces.append(("slope", [(x1, y0, eave_z), (x0, y0, eave_z), r0]))
            faces.append(("slope", [(x0, y1, eave_z), (x1, y1, eave_z), r1]))

    fascia_h = 0.16
    ez_b = eave_z - fascia_h
    for a, b in (
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    ):
        faces.append(("fascia", [(a[0], a[1], ez_b), (b[0], b[1], ez_b), (b[0], b[1], eave_z), (a[0], a[1], eave_z)]))

    return faces, ridge_z


def _intersect_2d_lines(
    p1: Point2, d1: Point2, p2: Point2, d2: Point2
) -> Optional[Point2]:
    """Intersect infinite 2D lines p1 + t*d1 and p2 + s*d2."""
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(denom) < 1e-9:
        return None
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    t = (dx * d2[1] - dy * d2[0]) / denom
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _chain_and_offset_polylines(
    ctx: DxfRenderContext,
    segments_2d: Sequence[Tuple[Point2, Point2]],
    width: float,
    layer: str,
    tag: str,
    ifc_class: str = "IfcPipeSegment",
) -> None:
    """Chain connected 2D pipe segments into continuous polylines, then offset ±width/2 into ONE seamless closed LWPOLYLINE per run (no internal elbow seams!)."""
    if not segments_2d or width <= 1e-5:
        return
    tol = 0.08 * ctx.unit_scale
    hw = width * 0.5
    # Deduplicate near-identical overlapping segments
    remaining: List[Tuple[Point2, Point2]] = []
    for a, b in segments_2d:
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.05 * ctx.unit_scale:
            continue
        if not any(
            (math.hypot(a[0] - ua[0], a[1] - ua[1]) < 1e-2 and math.hypot(b[0] - ub[0], b[1] - ub[1]) < 1e-2)
            or (math.hypot(a[0] - ub[0], a[1] - ub[1]) < 1e-2 and math.hypot(b[0] - ua[0], b[1] - ua[1]) < 1e-2)
            for ua, ub in remaining
        ):
            remaining.append((a, b))

    # Build continuous vertex chains greedily
    chains: List[List[Point2]] = []
    while remaining:
        sa, sb = remaining.pop(0)
        chain = [sa, sb]
        extended = True
        while extended:
            extended = False
            for i, (pa, pb) in enumerate(remaining):
                if math.hypot(pa[0] - chain[-1][0], pa[1] - chain[-1][1]) <= tol:
                    chain.append(pb)
                    remaining.pop(i)
                    extended = True
                    break
                if math.hypot(pb[0] - chain[-1][0], pb[1] - chain[-1][1]) <= tol:
                    chain.append(pa)
                    remaining.pop(i)
                    extended = True
                    break
                if math.hypot(pb[0] - chain[0][0], pb[1] - chain[0][1]) <= tol:
                    chain.insert(0, pa)
                    remaining.pop(i)
                    extended = True
                    break
                if math.hypot(pa[0] - chain[0][0], pa[1] - chain[0][1]) <= tol:
                    chain.insert(0, pb)
                    remaining.pop(i)
                    extended = True
                    break
        chains.append(chain)

    # Offset each chain left & right with exact mitered corner intersections
    for pts in chains:
        if len(pts) < 2:
            continue
        left_side: List[Point2] = []
        right_side: List[Point2] = []
        segs_u: List[Point2] = []
        segs_n: List[Point2] = []
        for i in range(len(pts) - 1):
            dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            ln = math.hypot(dx, dy)
            u = (dx / ln, dy / ln) if ln > 1e-9 else (1.0, 0.0)
            segs_u.append(u)
            segs_n.append((-u[1], u[0]))

        for i, p in enumerate(pts):
            if i == 0:
                u0, n0 = segs_u[0], segs_n[0]
                left_side.append((p[0] + n0[0] * hw, p[1] + n0[1] * hw))
                right_side.append((p[0] - n0[0] * hw, p[1] - n0[1] * hw))
            elif i == len(pts) - 1:
                u1, n1 = segs_u[-1], segs_n[-1]
                left_side.append((p[0] + n1[0] * hw, p[1] + n1[1] * hw))
                right_side.append((p[0] - n1[0] * hw, p[1] - n1[1] * hw))
            else:
                u_prev, n_prev = segs_u[i - 1], segs_n[i - 1]
                u_next, n_next = segs_u[i], segs_n[i]
                il = _intersect_2d_lines(
                    (p[0] + n_prev[0] * hw, p[1] + n_prev[1] * hw), u_prev,
                    (p[0] + n_next[0] * hw, p[1] + n_next[1] * hw), u_next,
                )
                ir = _intersect_2d_lines(
                    (p[0] - n_prev[0] * hw, p[1] - n_prev[1] * hw), u_prev,
                    (p[0] - n_next[0] * hw, p[1] - n_next[1] * hw), u_next,
                )
                left_side.append(il if il is not None and math.hypot(il[0] - p[0], il[1] - p[1]) <= width * 2.4 else (p[0] + n_prev[0] * hw, p[1] + n_prev[1] * hw))
                right_side.append(ir if ir is not None and math.hypot(ir[0] - p[0], ir[1] - p[1]) <= width * 2.4 else (p[0] - n_prev[0] * hw, p[1] - n_prev[1] * hw))

        poly = left_side + list(reversed(right_side))
        safe_wipeout(ctx.msp, poly, layer)
        pl = ctx.msp.add_lwpolyline(poly, close=True, dxfattribs={"layer": layer})
        attach_xdata(pl, tag, ifc_class)


def _draw_mitered_double_line_network(
    ctx: DxfRenderContext,
    segments_2d: Sequence[Tuple[Point2, Point2]],
    width: float,
    layer: str,
    tag: str,
    ifc_class: str = "IfcRoof",
    eave_y_clip: Optional[float] = None,
) -> None:
    """Draw double-line segments (roof ridge/hip caps or pipes/downspouts) with mitered corner joints."""
    if not segments_2d or width <= 1e-5:
        return
    hw = width * 0.5
    # Deduplicate near-identical projected segments (e.g. front+rear gable rakes overlapping in elevation)
    uniq: List[Tuple[Point2, Point2]] = []
    for a, b in segments_2d:
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.08 * ctx.unit_scale:
            continue
        # Optionally trim vertical/sloped bottom end slightly to sit flush on top of gutter/eave
        pa, pb = a, b
        if eave_y_clip is not None:
            if pa[1] < eave_y_clip and pb[1] > eave_y_clip:
                t = (eave_y_clip - pa[1]) / (pb[1] - pa[1])
                pa = (pa[0] + t * (pb[0] - pa[0]), eave_y_clip)
            elif pb[1] < eave_y_clip and pa[1] > eave_y_clip:
                t = (eave_y_clip - pb[1]) / (pa[1] - pb[1])
                pb = (pb[0] + t * (pa[0] - pb[0]), eave_y_clip)
        if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) < 0.08 * ctx.unit_scale:
            continue
        is_dup = False
        for ua, ub in uniq:
            if (math.hypot(pa[0] - ua[0], pa[1] - ua[1]) < 1e-2 and math.hypot(pb[0] - ub[0], pb[1] - ub[1]) < 1e-2) or \
               (math.hypot(pa[0] - ub[0], pa[1] - ub[1]) < 1e-2 and math.hypot(pb[0] - ua[0], pb[1] - ua[1]) < 1e-2):
                is_dup = True
                break
        if not is_dup:
            uniq.append((pa, pb))

    # Build unit direction & left normal for each segment
    info: List[Tuple[Point2, Point2, Point2, Point2]] = []
    for a, b in uniq:
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        u = (dx / ln, dy / ln)
        n = (-u[1], u[0])
        info.append((a, b, u, n))

    def _miter_corner(pt: Point2, seg_idx: int, is_end: bool, side_sign: float) -> Point2:
        a, b, u, n = info[seg_idx]
        p_off = (pt[0] + n[0] * side_sign * hw, pt[1] + n[1] * side_sign * hw)
        # Find any other segment sharing vertex `pt`
        for j, (ja, jb, ju, jn) in enumerate(info):
            if j == seg_idx:
                continue
            shared = None
            if math.hypot(pt[0] - ja[0], pt[1] - ja[1]) < 0.05 * ctx.unit_scale:
                shared = ja
            elif math.hypot(pt[0] - jb[0], pt[1] - jb[1]) < 0.05 * ctx.unit_scale:
                shared = jb
            if shared is None:
                continue
            # Skip parallel / collinear segments
            if abs(u[0] * ju[1] - u[1] * ju[0]) < 0.05:
                continue
            # Pick the side of segment j whose offset normal points outward consistently with side_sign
            # Choose whichever offset line (jn*+hw or jn*-hw) produces the intersection closest to pt (tight miter)
            cand_p = _intersect_2d_lines(p_off, u, (shared[0] + jn[0] * hw, shared[1] + jn[1] * hw), ju)
            cand_m = _intersect_2d_lines(p_off, u, (shared[0] - jn[0] * hw, shared[1] - jn[1] * hw), ju)
            cands = [c for c in (cand_p, cand_m) if c is not None and math.hypot(c[0] - pt[0], c[1] - pt[1]) <= width * 2.4]
            if cands:
                # Choose outer miter when side_sign matches upward/outward, inner otherwise
                # Match dot product between normals aligned away from vertex center
                if side_sign >= 0:
                    return max(cands, key=lambda c: c[1] + (c[0] - pt[0]) * 0.01)
                return min(cands, key=lambda c: c[1] + (c[0] - pt[0]) * 0.01)
        return p_off

    # For each segment compute mitered quad: [a+, b+, b-, a-]
    for idx, (a, b, u, n) in enumerate(info):
        # Ensure normal n points generally upward (+Y) for horizontal/sloped lines, or rightward (+X) for vertical
        if (abs(n[1]) > 0.1 and n[1] < 0) or (abs(n[1]) <= 0.1 and n[0] < 0):
            n = (-n[0], -n[1])
            info[idx] = (a, b, u, n)

    for idx, (a, b, u, n) in enumerate(info):
        ap = _miter_corner(a, idx, False, 1.0)
        bp = _miter_corner(b, idx, True, 1.0)
        bm = _miter_corner(b, idx, True, -1.0)
        am = _miter_corner(a, idx, False, -1.0)
        quad = [ap, bp, bm, am]
        safe_wipeout(ctx.msp, quad, layer)
        pl = ctx.msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": layer})
        attach_xdata(pl, tag, ifc_class)


def roof_ridge_hip_edges(roof: Dict[str, Any]) -> List[Tuple[Point3, Point3]]:
    """Return 3D ridge and hip cap segments for double-line rendering on elevations."""
    raw = roof.get("boundary") or []
    if len(raw) < 3:
        return []
    xs = [float(p[0]) for p in raw]
    ys = [float(p[1]) for p in raw]
    oh_default = float(roof.get("overhang", 0.0) or 0.0)
    oh_edges = roof.get("overhang_edges") or {}
    x0 = min(xs) - float(oh_edges.get("left", oh_default))
    x1 = max(xs) + float(oh_edges.get("right", oh_default))
    y0 = min(ys) - float(oh_edges.get("front", oh_default))
    y1 = max(ys) + float(oh_edges.get("rear", oh_default))
    w, h = x1 - x0, y1 - y0
    eave_z = float(roof.get("elevation", 0.0) or 0.0)
    pitch_deg = float(roof.get("pitch_deg", 0.0) or 0.0)
    rtype = str(roof.get("roof_type", "FLAT")).upper()
    if pitch_deg <= 0.1 or rtype == "FLAT":
        return []
    tan_p = math.tan(math.radians(pitch_deg))
    orient = str(roof.get("ridge_orientation", "")).upper()
    if orient not in ("X", "Y"):
        orient = "X" if w >= h else "Y"

    edges: List[Tuple[Point3, Point3]] = []
    if rtype == "GABLE":
        if orient == "Y":
            xm = (x0 + x1) / 2.0
            rz = eave_z + (w / 2.0) * tan_p
            edges.append(((xm, y0, rz), (xm, y1, rz)))
            edges.append(((x0, y0, eave_z), (xm, y0, rz)))
            edges.append(((x1, y0, eave_z), (xm, y0, rz)))
            edges.append(((x0, y1, eave_z), (xm, y1, rz)))
            edges.append(((x1, y1, eave_z), (xm, y1, rz)))
        else:
            ym = (y0 + y1) / 2.0
            rz = eave_z + (h / 2.0) * tan_p
            edges.append(((x0, ym, rz), (x1, ym, rz)))
            edges.append(((x0, y0, eave_z), (x0, ym, rz)))
            edges.append(((x0, y1, eave_z), (x0, ym, rz)))
            edges.append(((x1, y0, eave_z), (x1, ym, rz)))
            edges.append(((x1, y1, eave_z), (x1, ym, rz)))
    elif rtype == "HIP":
        inset = min(w, h) / 2.0
        rz = eave_z + inset * tan_p
        if w >= h:
            ym = (y0 + y1) / 2.0
            r0 = (x0 + inset, ym, rz)
            r1 = (x1 - inset, ym, rz)
            edges.extend([
                (r0, r1),
                ((x0, y0, eave_z), r0),
                ((x0, y1, eave_z), r0),
                ((x1, y0, eave_z), r1),
                ((x1, y1, eave_z), r1),
            ])
        else:
            xm = (x0 + x1) / 2.0
            r0 = (xm, y0 + inset, rz)
            r1 = (xm, y1 - inset, rz)
            edges.extend([
                (r0, r1),
                ((x0, y0, eave_z), r0),
                ((x1, y0, eave_z), r0),
                ((x0, y1, eave_z), r1),
                ((x1, y1, eave_z), r1),
            ])
    return edges


def roof_tile_course_lines(face_pts: Sequence[Point3], spacing_m: float = 0.42) -> List[Tuple[Point3, Point3]]:
    """Generate horizontal roof tile contour lines across a sloped roof polygon."""
    if len(face_pts) < 3:
        return []
    zs = [p[2] for p in face_pts]
    z_min, z_max = min(zs), max(zs)
    if z_max - z_min < spacing_m * 0.8:
        return []
    lines: List[Tuple[Point3, Point3]] = []
    n = len(face_pts)
    z = z_min + spacing_m
    while z < z_max - 0.08:
        hits: List[Point3] = []
        for i in range(n):
            p1, p2 = face_pts[i], face_pts[(i + 1) % n]
            dz = p2[2] - p1[2]
            if abs(dz) < 1e-6:
                continue
            if (p1[2] <= z <= p2[2]) or (p2[2] <= z <= p1[2]):
                t = (z - p1[2]) / dz
                if 0.0 <= t <= 1.0:
                    hits.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), z))
        uniq: List[Point3] = []
        for h in hits:
            if not any(math.hypot(h[0] - u[0], h[1] - u[1]) < 1e-3 for u in uniq):
                uniq.append(h)
        if len(uniq) >= 2:
            lines.append((uniq[0], uniq[1]))
        z += spacing_m
    return lines


def compute_max_roof_ridge_z(resolved: Dict[str, Any]) -> Optional[float]:
    max_z: Optional[float] = None
    for rf in resolved.get("roofs", []) or []:
        _, rz = roof_3d_faces(rf)
        max_z = rz if max_z is None else max(max_z, rz)
    return max_z


def roof_surface_z_at(roof: Dict[str, Any], x: float, y: float) -> Optional[float]:
    """Return roof surface Z at (x, y) if inside the roof's eave footprint, else None."""
    raw = roof.get("boundary") or []
    if len(raw) < 3:
        return None
    xs = [float(p[0]) for p in raw]
    ys = [float(p[1]) for p in raw]
    oh_default = float(roof.get("overhang", 0.0) or 0.0)
    oh_edges = roof.get("overhang_edges") or {}
    x0 = min(xs) - float(oh_edges.get("left", oh_default))
    x1 = max(xs) + float(oh_edges.get("right", oh_default))
    y0 = min(ys) - float(oh_edges.get("front", oh_default))
    y1 = max(ys) + float(oh_edges.get("rear", oh_default))
    if not (x0 - 0.05 <= x <= x1 + 0.05 and y0 - 0.05 <= y <= y1 + 0.05):
        return None
    eave_z = float(roof.get("elevation", 0.0) or 0.0)
    pitch_deg = float(roof.get("pitch_deg", 0.0) or 0.0)
    if pitch_deg <= 0.1:
        return eave_z
    rtype = str(roof.get("roof_type", "FLAT")).upper()
    if rtype == "FLAT":
        return eave_z
    tan_p = math.tan(math.radians(pitch_deg))
    w, h = x1 - x0, y1 - y0
    orient = str(roof.get("ridge_orientation", "")).upper()
    if orient not in ("X", "Y"):
        orient = "X" if w >= h else "Y"
    if rtype == "GABLE":
        dist = min(x - x0, x1 - x) if orient == "Y" else min(y - y0, y1 - y)
    elif rtype == "SHED":
        dist = (x - x0) if orient == "Y" else (y - y0)
    else:
        dist = min(x - x0, x1 - x, y - y0, y1 - y)
    return eave_z + max(0.0, dist) * tan_p


def column_roof_cap_z(cx: float, cy: float, roofs: Sequence[Dict[str, Any]]) -> Optional[float]:
    """Return the lowest roof surface Z covering (cx, cy), if any."""
    best: Optional[float] = None
    for rf in roofs:
        rz = roof_surface_z_at(rf, cx, cy)
        if rz is not None:
            best = rz if best is None else min(best, rz)
    return best


def draw_opening_projected(
    ctx: DxfRenderContext,
    op: Dict[str, Any],
    basis: ViewBasis,
    layer: str,
    fine_layer: str,
    tag_layer: str,
    min_proj_width_m: float = 0.08,
    use_wipeout: bool = True,
    show_tag: bool = True,
    code_label: str = "",
) -> None:
    """Thin wrapper projecting an IR opening onto ViewBasis and delegating to `draw_opening_elevation`."""
    pos = op.get("position")
    if not (isinstance(pos, (list, tuple)) and len(pos) >= 3):
        return
    px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
    w = float(op.get("width", 0.9) or 0.9)
    h = float(op.get("height", 2.0) or 2.0)
    rot_deg = float(op.get("rotation_deg", 0.0) or 0.0)
    rad = math.radians(rot_deg)
    dx, dy = math.cos(rad) * (w * 0.5), math.sin(rad) * (w * 0.5)
    p_l = basis.project(px - dx, py - dy, pz)
    p_r = basis.project(px + dx, py + dy, pz)
    u0, u1 = min(p_l[0], p_r[0]), max(p_l[0], p_r[0])
    if u1 - u0 < min_proj_width_m:
        return
    sc = ctx.unit_scale
    draw_opening_elevation(
        ctx,
        su0=u0 * sc,
        su1=u1 * sc,
        sz0=pz * sc,
        sz1=(pz + h) * sc,
        cls=str(op.get("class", "IfcDoor")),
        op_type=str(op.get("operation_type", "")),
        frame_w=float(op.get("frame_width", 0.05) or 0.05) * sc,
        code_label=code_label,
        layer=layer,
        fine_layer=fine_layer,
        tag_layer=tag_layer,
        tag=op.get("tag"),
        use_wipeout=use_wipeout,
        show_tag=show_tag,
    )
    ctx.record_pts(op.get("tag"), [(u0 * sc, pz * sc), (u1 * sc, (pz + h) * sc)])


def draw_railing_projected(
    ctx: DxfRenderContext,
    rl: Dict[str, Any],
    basis: ViewBasis,
    layer: str,
    fine_layer: Optional[str] = None,
    use_rich_component: bool = False,
) -> None:
    sc = ctx.unit_scale
    posts = rl.get("posts") or []
    rails = rl.get("rails") or []
    pts_rec: List[Point2] = []

    if use_rich_component and posts:
        proj_posts: List[Tuple[float, float, float]] = []
        for seg in posts:
            if isinstance(seg, (list, tuple)) and len(seg) == 2 and len(seg[0]) >= 3 and len(seg[1]) >= 3:
                a = basis.project(float(seg[0][0]), float(seg[0][1]), float(seg[0][2]))
                b = basis.project(float(seg[1][0]), float(seg[1][1]), float(seg[1][2]))
                proj_posts.append((a[0], min(a[1], b[1]), max(a[1], b[1])))
        if proj_posts:
            us = [p[0] for p in proj_posts]
            z0 = min(p[1] for p in proj_posts)
            z1 = max(p[2] for p in proj_posts)
            span = max(us) - min(us)
            if span >= 0.12:
                draw_railing_elevation(
                    ctx,
                    u0=min(us) * sc,
                    u1=max(us) * sc,
                    z_base=z0 * sc,
                    height=(z1 - z0) * sc,
                    layer=layer,
                    fine_layer=fine_layer or layer,
                    tag=rl.get("tag"),
                    use_wipeout=True,
                )
                ctx.record_pts(rl.get("tag"), [(min(us) * sc, z0 * sc), (max(us) * sc, z1 * sc)])
                return

    for seg_key in ("posts", "rails"):
        for seg in rl.get(seg_key) or []:
            if isinstance(seg, (list, tuple)) and len(seg) == 2:
                p1, p2 = seg[0], seg[1]
                if len(p1) >= 3 and len(p2) >= 3:
                    a = basis.project(float(p1[0]), float(p1[1]), float(p1[2]))
                    b = basis.project(float(p2[0]), float(p2[1]), float(p2[2]))
                    pa, pb = (a[0] * sc, a[1] * sc), (b[0] * sc, b[1] * sc)
                    if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) > 1e-4:
                        ln = ctx.msp.add_line(pa, pb, dxfattribs={"layer": layer})
                        attach_xdata(ln, rl.get("tag"), "IfcRailing")
                        pts_rec.extend([pa, pb])
    if pts_rec:
        ctx.record_pts(rl.get("tag"), pts_rec)


def draw_ground_line(
    ctx: DxfRenderContext,
    u_min_m: float,
    u_max_m: float,
    ground_z_m: float = 0.0,
    soil_depth_m: float = 0.35,
) -> None:
    sc = ctx.unit_scale
    gl_layer = ctx.layer_map.get("ground_line", ctx.layer_map["wall_cut"])
    soil_layer = ctx.layer_map.get("soil", ctx.layer_map["elev_fine"])
    x0 = (u_min_m - 2.2) * sc
    x1 = (u_max_m + 2.2) * sc
    gy = ground_z_m * sc
    ctx.msp.add_line((x0, gy), (x1, gy), dxfattribs={"layer": gl_layer})

    step = 0.45 * sc
    d = soil_depth_m * sc
    xx = x0
    while xx + d <= x1:
        ctx.msp.add_line((xx, gy), (xx - d * 0.65, gy - d), dxfattribs={"layer": soil_layer})
        xx += step

    lbl_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.80
    t = ctx.msp.add_text(f"GL {ground_z_m:+.2f}", dxfattribs={"layer": ctx.layer_map["room_label"], "style": ctx.ts_name, "height": lbl_h})
    t.set_placement(((u_min_m - 2.0) * sc, gy - d - lbl_h * 0.85), align=TextEntityAlignment.TOP_LEFT)
    ctx.record_pts(None, [(x0, gy - d - lbl_h * 1.6), (x1, gy)])


def draw_datum_levels_and_height_dims(
    ctx: DxfRenderContext,
    basis: ViewBasis,
    u_min_m: float,
    u_max_m: float,
    ridge_z_m: Optional[float],
    lowest_z_m: Optional[float] = None,
) -> None:
    sc = ctx.unit_scale
    grid_layer = ctx.layer_map["grid_line"]
    dim_layer = ctx.layer_map["dimension"]
    lbl_layer = ctx.layer_map["room_label"]
    bubble_h = ctx.annot_height("grid_bubble_paper_mm", "grid_bubble_height", 2.5)
    dim_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 2.0)
    lbl_h = dim_h * 0.82

    storeys = sorted(
        (s for s in (ctx.resolved.get("storeys", []) or []) if isinstance(s, dict)),
        key=lambda s: float(s.get("elevation", 0.0) or 0.0),
    )
    levels: List[Tuple[float, str]] = []
    for st in storeys:
        ev = float(st.get("elevation", 0.0) or 0.0)
        label = str(st.get("id") or st.get("name") or f"L{len(levels)}")
        if not any(abs(ev - existing[0]) < 0.02 for existing in levels):
            levels.append((ev, label))
    if ridge_z_m is not None and (not levels or ridge_z_m > levels[-1][0] + 0.15):
        levels.append((ridge_z_m, "ยอดหลังคา (RIDGE)"))
    levels.sort(key=lambda item: item[0])

    grids = ctx.resolved.get("grids", {}) or {}
    u_map = basis.grid_u_map(grids.get("axes_x") or {}, grids.get("axes_y") or {})
    # Keep grid bubbles cleanly above the tallest storey, ridge, and actual roof/parapet height
    highest_storey_top = max(
        (
            float(s.get("elevation", 0.0) or 0.0) + max(float(s.get("height", 3.0) or 3.0), 0.0)
            for s in storeys
        ),
        default=6.0,
    )
    top_ref_z = max(
        levels[-1][0] if levels else 6.0,
        ridge_z_m if ridge_z_m is not None else 0.0,
        highest_storey_top,
    )
    top_z_m = top_ref_z + 1.15
    bot_z_m = min(lowest_z_m if lowest_z_m is not None else 0.0, 0.0) - 0.55
    if u_map:
        from debim.draw.dxf_renderers.annotations import _assign_stagger_lanes

        uniform_br = max((ctx.bubble_radius(lbl, bubble_h) for lbl in u_map.keys()), default=bubble_h * 1.15)
        sorted_u = sorted(u_map.items(), key=lambda kv: kv[1])
        lanes = _assign_stagger_lanes([u_m * sc for _, u_m in sorted_u], min_gap=2.25 * uniform_br)
        bubble_step = 2.35 * uniform_br
        for (lbl, u_m), lane in zip(sorted_u, lanes):
            x = u_m * sc
            by = top_z_m * sc + uniform_br + lane * bubble_step
            ctx.msp.add_line((x, bot_z_m * sc), (x, by - uniform_br), dxfattribs={"layer": grid_layer})
            ctx.msp.add_circle((x, by), uniform_br, dxfattribs={"layer": grid_layer})
            t = ctx.msp.add_text(lbl, dxfattribs={"layer": grid_layer, "style": ctx.ts_name, "height": bubble_h})
            t.set_placement((x, by), align=TextEntityAlignment.MIDDLE_CENTER)
            ctx.record_pts(None, [(x - uniform_br, by + uniform_br), (x + uniform_br, by + uniform_br)])

    line_x0 = (u_min_m - 2.6) * sc
    line_x1 = (u_max_m + 1.8) * sc
    tri_h = 0.28 * sc
    tri_w = 0.34 * sc
    prev_y_txt: Optional[float] = None
    for ev, name in levels:
        yy = ev * sc
        ctx.msp.add_line((line_x0, yy), (line_x1, yy), dxfattribs={"layer": grid_layer, "linetype": "CENTER"})
        tx = line_x0 + tri_w * 0.5
        ctx.msp.add_lwpolyline([(tx, yy), (tx - tri_w * 0.5, yy + tri_h), (tx + tri_w * 0.5, yy + tri_h)], close=True, dxfattribs={"layer": lbl_layer})
        ctx.msp.add_line((tx - tri_w * 0.8, yy), (tx + tri_w * 1.4, yy), dxfattribs={"layer": lbl_layer})
        txt_y = yy + tri_h * 0.45
        if prev_y_txt is not None and txt_y - prev_y_txt < lbl_h * 1.35:
            txt_y = prev_y_txt + lbl_h * 1.35
        prev_y_txt = txt_y
        sign_str = "±0.00" if abs(ev) < 0.005 else f"{ev:+.2f}"
        mt = ctx.msp.add_text(f"{name} {sign_str}", dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "height": lbl_h})
        mt.set_placement((line_x0 - 0.18 * sc, txt_y), align=TextEntityAlignment.MIDDLE_RIGHT)
        ctx.record_pts(None, [(line_x0 - 2.2 * sc, yy), (line_x1, yy)])

    if len(levels) >= 2:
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
        anchor_x = (u_max_m + 1.2) * sc
        tier1_x = (u_max_m + 2.4) * sc
        tier2_x = tier1_x + dim_h * 3.8
        for i in range(len(levels) - 1):
            z0 = levels[i][0] * sc
            z1 = levels[i + 1][0] * sc
            if z1 - z0 > 0.05 * sc:
                ctx.msp.add_linear_dim(
                    base=(tier1_x, z0),
                    p1=(anchor_x, z0),
                    p2=(anchor_x, z1),
                    angle=90,
                    override=dim_override,
                    dxfattribs={"layer": dim_layer},
                ).render()
        z_bot = levels[0][0] * sc
        z_top = levels[-1][0] * sc
        if z_top - z_bot > 0.05 * sc:
            ctx.msp.add_linear_dim(
                base=(tier2_x, z_bot),
                p1=(anchor_x, z_bot),
                p2=(anchor_x, z_top),
                angle=90,
                override=dim_override,
                dxfattribs={"layer": dim_layer},
            ).render()
        ctx.record_pts(None, [(tier2_x + dim_h * 2.0, z_bot), (tier2_x + dim_h * 2.0, z_top)])


def draw_view_title(
    ctx: DxfRenderContext,
    u_min_m: float,
    u_max_m: float,
    base_z_m: float,
    title_th: str,
    title_en: str,
) -> None:
    sc = ctx.unit_scale
    lbl_layer = ctx.layer_map["room_label"]
    th = ctx.annot_height("grid_bubble_paper_mm", "grid_bubble_height", 2.8) * 1.15
    sub_h = th * 0.68
    cx = (u_min_m + u_max_m) * 0.5 * sc
    ty = (base_z_m - 1.15) * sc
    scale_txt = f"SCALE 1:{int(round(ctx.effective_scale_den))}"
    t1 = ctx.msp.add_text(f"{title_th} ({title_en})", dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "height": th})
    t1.set_placement((cx, ty), align=TextEntityAlignment.MIDDLE_CENTER)
    t2 = ctx.msp.add_text(f"{ctx.sheet or ''}  |  {scale_txt}".strip(" |"), dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "height": sub_h})
    t2.set_placement((cx, ty - th * 1.35), align=TextEntityAlignment.MIDDLE_CENTER)
    ctx.record_pts(None, [(cx, ty - th * 2.0)])


def _is_exterior_wall_candidate(wall: Dict[str, Any]) -> bool:
    tag_u = str(wall.get("tag", "")).upper()
    mat_u = str(wall.get("material", "")).upper()
    if any(k in tag_u for k in ("FENCE", "GATE")):
        return False
    if any(k in tag_u for k in ("-EXT-", "EXT_", "GABLE", "PARAPET", "FACADE")) or "EXT" in mat_u:
        return True
    if wall.get("top_profile") or wall.get("height_start") is not None or wall.get("height_end") is not None:
        return True
    return "INT" not in tag_u


def _nearest_column_edge_u(
    fan_u_m: float,
    fan_z_m: float,
    basis: ViewBasis,
    columns: Sequence[Dict[str, Any]],
    storey: Optional[str],
) -> Optional[float]:
    """Return the projected horizontal coordinate (m) of the nearest column face to a fan center."""
    best_edge: Optional[float] = None
    best_dist = math.inf
    for col in columns:
        mat_u = str(col.get("material", "")).upper()
        if "WOOD_POLE" in mat_u or "POLE-ELEC" in str(col.get("tag", "")).upper():
            continue
        cz = float(col.get("z", 0.0) or 0.0)
        ch = float(col.get("height", 3.0) or 3.0)
        if not (cz - 0.15 <= fan_z_m <= cz + ch + 0.15):
            continue
        if storey and col.get("storey") and str(col.get("storey")) != str(storey):
            continue
        cx, cy = float(col.get("x", 0.0)), float(col.get("y", 0.0))
        cw, cd = float(col.get("width", 0.2) or 0.2), float(col.get("depth", 0.2) or 0.2)
        half = (cw if basis.axis == "x" else cd) * 0.5
        cu = basis.project(cx, cy, fan_z_m)[0]
        for edge_u in (cu - half, cu + half):
            d = abs(edge_u - fan_u_m)
            if d < best_dist:
                best_dist = d
                best_edge = edge_u
    return best_edge


def draw_elevation(ctx: DxfRenderContext) -> None:
    """Render an orthographic architectural elevation (A-201..A-204) with layered WIPEOUT occlusion."""
    basis = build_elevation_basis(ctx)
    sc = ctx.unit_scale
    storey_elevs = _storey_elev_map(ctx.resolved)
    elev_cut = ctx.layer_map.get("elev_cut", ctx.layer_map["wall_cut"])
    elev_layer = ctx.layer_map.get("elev", ctx.layer_map["wall_cut"])
    fine_layer = ctx.layer_map.get("elev_fine", ctx.layer_map["slab_outline"])
    roof_layer = ctx.layer_map["roof"]
    gutter_layer = ctx.layer_map.get("gutter", ctx.layer_map["opening"])
    rail_layer = ctx.layer_map.get("railing", ctx.layer_map["opening"])
    open_layer = ctx.layer_map["opening"]
    lbl_layer = ctx.layer_map["room_label"]
    dim_layer = ctx.layer_map["dimension"]

    opening_codes = build_opening_code_map(ctx.resolved.get("openings", []) or [])
    roofs = ctx.resolved.get("roofs", []) or []
    columns = ctx.resolved.get("columns", []) or []

    # Back-to-front painter's queue: (depth, priority, draw_fn)
    draw_items: List[Tuple[float, int, Callable[[], None]]] = []
    u_vals: List[float] = []
    wall_tag_candidates: List[Tuple[float, float, float, str]] = []  # (depth, u_mid, z_mid, code)

    def _track_u(u_m: float) -> None:
        if math.isfinite(u_m):
            u_vals.append(u_m)

    openings_by_wall: Dict[str, List[Dict[str, Any]]] = {}
    orphan_openings: List[Dict[str, Any]] = []
    for op in ctx.resolved.get("openings", []) or []:
        if "GATE" in str(op.get("tag", "")).upper():
            continue
        hw = str(op.get("host_wall", ""))
        if hw:
            openings_by_wall.setdefault(hw, []).append(op)
        else:
            orphan_openings.append(op)

    # Collect deferred exhaust fan annotations/dims so they always render ABOVE foreground slab/beam WIPEOUTs
    deferred_annotations: List[Callable[[], None]] = []

    # Precompute exterior wall 2D (u0, u1, z0, z1, avg_depth) boxes for true geometric occlusion of deferred fan annotations
    ext_wall_boxes: List[Tuple[float, float, float, float, float]] = []
    for w_occ in ctx.resolved.get("walls", []) or []:
        if not _is_exterior_wall_candidate(w_occ):
            continue
        p3 = wall_3d_profile(w_occ, storey_elevs)
        if len(p3) < 3:
            continue
        pr = [basis.project(p[0], p[1], p[2]) for p in p3]
        us_o = [p[0] for p in pr]
        zs_o = [p[1] for p in pr]
        if max(us_o) - min(us_o) >= 0.15:
            ext_wall_boxes.append((min(us_o), max(us_o), min(zs_o), max(zs_o), sum(p[2] for p in pr) / len(pr)))

    def _is_occluded_by_wall(u_m: float, z_m: float, depth_m: float) -> bool:
        return any(
            u0 - 0.02 <= u_m <= u1 + 0.02 and z0 - 0.02 <= z_m <= z1 + 0.02 and wd < depth_m - 0.15
            for u0, u1, z0, z1, wd in ext_wall_boxes
        )

    def _render_single_opening(op: Dict[str, Any], wall_u_mid: Optional[float] = None) -> None:
        tag = str(op.get("tag", ""))
        if is_exhaust_fan_opening(op):
            pos = op.get("position")
            if not (isinstance(pos, (list, tuple)) and len(pos) >= 3):
                return
            px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
            w = float(op.get("width", 0.3) or 0.3)
            h = float(op.get("height", 0.3) or 0.3)
            rot_deg = float(op.get("rotation_deg", 0.0) or 0.0)
            rad = math.radians(rot_deg)
            dx, dy = math.cos(rad) * (w * 0.5), math.sin(rad) * (w * 0.5)
            p_l = basis.project(px - dx, py - dy, pz)
            p_r = basis.project(px + dx, py + dy, pz)
            if abs(p_r[0] - p_l[0]) < 0.08:
                return
            pc = basis.project(px, py, pz + h * 0.5)
            if _is_occluded_by_wall(pc[0], pc[1], pc[2]):
                return
            st_id = str(op.get("storey", ""))
            floor_z_m = storey_elevs.get(st_id)
            col_edge_u = _nearest_column_edge_u(pc[0], pz + h * 0.5, basis, columns, st_id)
            label_side = 1.0 if (wall_u_mid is None or pc[0] >= wall_u_mid) else -1.0

            def _draw_fan(
                cx_s: float = pc[0] * sc,
                cz_s: float = pc[1] * sc,
                w_s: float = w * sc,
                h_s: float = h * sc,
                t_s: str = tag,
                fz_s: Optional[float] = floor_z_m * sc if floor_z_m is not None else None,
                ce_s: Optional[float] = col_edge_u * sc if col_edge_u is not None else None,
                ls_s: float = label_side,
            ) -> None:
                draw_exhaust_fan_elevation(
                    ctx,
                    cx=cx_s,
                    cz=cz_s,
                    w=w_s,
                    h=h_s,
                    layer=open_layer,
                    fine_layer=fine_layer,
                    tag_layer=lbl_layer,
                    dim_layer=dim_layer,
                    tag=t_s,
                    floor_z=fz_s,
                    col_edge_x=ce_s,
                    label_side=ls_s,
                )

            deferred_annotations.append(_draw_fan)
            ctx.record_pts(tag, [(pc[0] * sc, pc[1] * sc)])
        else:
            draw_opening_projected(
                ctx,
                op,
                basis,
                open_layer,
                fine_layer,
                lbl_layer,
                use_wipeout=False,
                code_label=opening_codes.get(tag, ""),
            )

    # 1. Slabs: keep upper-floor slabs, balconies, and exterior steps/porch;
    # collapse busy ground-level interior floor slabs into a single clean plinth band [0.00 -> first_floor_elev]
    sorted_storeys = sorted(
        (s for s in (ctx.resolved.get("storeys", []) or []) if isinstance(s, dict)),
        key=lambda s: float(s.get("elevation", 0.0) or 0.0),
    )
    first_hab_elev = 0.0
    if len(sorted_storeys) >= 2 and float(sorted_storeys[0].get("elevation", 0.0) or 0.0) <= 0.05:
        first_hab_elev = float(sorted_storeys[1].get("elevation", 0.5) or 0.5)
    elif sorted_storeys:
        first_hab_elev = float(sorted_storeys[0].get("elevation", 0.0) or 0.0)

    plinth_us: List[float] = []
    for sl in ctx.resolved.get("slabs", []) or []:
        tag_u = str(sl.get("tag", "")).upper()
        mat_u = str(sl.get("material", "")).upper()
        if any(k in tag_u for k in ("ROAD", "APRON")) or "CONCRETE_ROAD" in mat_u or "FLOOR_FINISH" in mat_u:
            continue
        bnd = sl.get("boundary") or []
        if len(bnd) < 3:
            continue
        ev = float(sl.get("elevation", 0.0) or 0.0)
        th = float(sl.get("thickness", 0.12) or 0.12)
        if ev <= 0.05:
            continue
        projs = [basis.project(float(p[0]), float(p[1]), ev) for p in bnd]
        us = [p[0] for p in projs]
        ds = [p[2] for p in projs]
        u0, u1 = min(us), max(us)
        if u1 - u0 < 0.08:
            continue
        _track_u(u0)
        _track_u(u1)

        # Collapse ground-floor structural slabs (living/hall/bath/yard) into one crisp plinth band
        is_step = "STEP" in tag_u
        if ev <= first_hab_elev + 0.06 and not is_step:
            plinth_us.extend([u0, u1])
            continue

        depth = min(ds)

        def _make_slab(su0: float = u0 * sc, su1: float = u1 * sc, sz0: float = (ev - th) * sc, sz1: float = ev * sc, tag: Any = sl.get("tag")) -> None:
            pts = [(su0, sz0), (su1, sz0), (su1, sz1), (su0, sz1)]
            safe_wipeout(ctx.msp, pts, elev_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_layer})
            attach_xdata(pl, tag, "IfcSlab")

        draw_items.append((depth, 1, _make_slab))

    # Draw single clean architectural ground-floor plinth band [GL 0.00 -> FL1]
    if plinth_us and first_hab_elev > 0.05:
        pu0, pu1 = min(plinth_us) * sc, max(plinth_us) * sc
        plinth_pts = [(pu0, 0.0), (pu1, 0.0), (pu1, first_hab_elev * sc), (pu0, first_hab_elev * sc)]
        draw_items.append((
            1e6,  # Drawn FIRST (behind columns, steps, pipes & walls)
            0,
            lambda pts=plinth_pts: (
                safe_wipeout(ctx.msp, pts, elev_layer),
                ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_layer}),
            ),
        ))

    # 2. Beams (visible under balconies, porches & upper slab edges — with WIPEOUT!)
    for bm in ctx.resolved.get("beams", []) or []:
        tag_u = str(bm.get("tag", "")).upper()
        if "CURB" in tag_u:
            continue
        sp, ep = bm.get("start"), bm.get("end")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 3 and len(ep) >= 3):
            continue
        z_top = max(float(sp[2]), float(ep[2]))
        bd = float(bm.get("depth", 0.4) or 0.4)
        if z_top <= 0.55:
            continue  # Skip buried/ground beams hidden under FL1 slab
        p1 = basis.project(float(sp[0]), float(sp[1]), z_top)
        p2 = basis.project(float(ep[0]), float(ep[1]), z_top)
        bw = float(bm.get("width", 0.2) or 0.2)
        u0, u1 = min(p1[0], p2[0]), max(p1[0], p2[0])
        if u1 - u0 < 0.05:
            # Beam pointing perpendicular to facade (end view under balcony/overhang)
            c_u = (u0 + u1) * 0.5
            u0, u1 = c_u - bw * 0.5, c_u + bw * 0.5
        _track_u(u0)
        _track_u(u1)
        depth = min(p1[2], p2[2])

        def _make_beam(su0: float = u0 * sc, su1: float = u1 * sc, sz0: float = (z_top - bd) * sc, sz1: float = z_top * sc, tag: Any = bm.get("tag")) -> None:
            pts = [(su0, sz0), (su1, sz0), (su1, sz1), (su0, sz1)]
            safe_wipeout(ctx.msp, pts, elev_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_layer})
            attach_xdata(pl, tag, "IfcBeam")

        draw_items.append((depth, 2, _make_beam))

    # 3. Walls (including sloped/gable walls) + hosted openings + finish triangle candidates
    for w in ctx.resolved.get("walls", []) or []:
        if not _is_exterior_wall_candidate(w):
            continue
        prof3 = wall_3d_profile(w, storey_elevs)
        if len(prof3) < 3:
            continue
        projs = [basis.project(p[0], p[1], p[2]) for p in prof3]
        us = [p[0] for p in projs]
        ds = [p[2] for p in projs]
        u0, u1 = min(us), max(us)
        w_tag = str(w.get("tag", ""))
        hosted = openings_by_wall.get(w_tag, [])

        if u1 - u0 < 0.05:
            s_w = w.get("start")
            thick = float(w.get("thickness", 0.15) or 0.15)
            z0 = float(s_w[2]) if len(s_w) >= 3 else storey_elevs.get(str(w.get("storey", "")), 0.0)
            h_w = float(w.get("height", 3.0) or 3.0)
            c_u = (u0 + u1) * 0.5
            pts_2d = [
                ((c_u - thick * 0.5) * sc, z0 * sc),
                ((c_u + thick * 0.5) * sc, z0 * sc),
                ((c_u + thick * 0.5) * sc, (z0 + h_w) * sc),
                ((c_u - thick * 0.5) * sc, (z0 + h_w) * sc),
            ]
            depth = min(ds)

            def _make_edge_wall(pts: List[Point2] = pts_2d, tag: str = w_tag) -> None:
                safe_wipeout(ctx.msp, pts, elev_layer)
                pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_cut})
                attach_xdata(pl, tag, "IfcWall")

            draw_items.append((depth, 2, _make_edge_wall))
            continue

        _track_u(u0)
        _track_u(u1)
        pts_2d = [(p[0] * sc, p[1] * sc) for p in projs]
        depth = sum(ds) / len(ds)
        u_mid = (u0 + u1) * 0.5
        zs = [p[1] for p in projs]
        if u1 - u0 >= 1.8 and max(zs) - min(zs) >= 1.8:
            wall_tag_candidates.append((depth, u_mid, min(zs) + (max(zs) - min(zs)) * 0.72, "1"))

        def _make_wall(pts: List[Point2] = pts_2d, tag: str = w_tag, ops: List[Dict[str, Any]] = hosted, um: float = u_mid) -> None:
            safe_wipeout(ctx.msp, pts, elev_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_cut})
            attach_xdata(pl, tag, "IfcWall")
            ctx.record_pts(tag, pts)
            for op in ops:
                _render_single_opening(op, wall_u_mid=um)

        draw_items.append((depth, 2, _make_wall))

    for op in orphan_openings:
        pos = op.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) >= 3:
            d = basis.project(float(pos[0]), float(pos[1]), float(pos[2]))[2]
            draw_items.append((d, 3, lambda o=op: _render_single_opening(o)))

    # 4. Columns (skip buried stubs, utility poles & attic columns under roofs)
    for col in columns:
        mat_u = str(col.get("material", "")).upper()
        tag_u = str(col.get("tag", "")).upper()
        if "WOOD_POLE" in mat_u or "POLE-ELEC" in tag_u:
            continue
        cz = float(col.get("z", 0.0) or 0.0)
        ch = float(col.get("height", 3.0) or 3.0)
        if cz + ch <= 0.02:
            continue
        cx, cy = float(col.get("x", 0.0)), float(col.get("y", 0.0))
        cap_z = column_roof_cap_z(cx, cy, roofs)
        if cap_z is not None and any(
            roof_surface_z_at(rf, cx, cy) is not None and cz >= float(rf.get("elevation", 0.0) or 0.0) - 0.5
            for rf in roofs
        ):
            continue
        cw = float(col.get("width", 0.2) or 0.2)
        cd = float(col.get("depth", 0.2) or 0.2)
        half = (cw if basis.axis == "x" else cd) * 0.5
        proj_c = basis.project(cx, cy, max(0.0, cz))
        u0, u1 = proj_c[0] - half, proj_c[0] + half
        _track_u(u0)
        _track_u(u1)
        z0 = max(0.0, cz)
        z1 = min(cz + ch, cap_z) if cap_z is not None else (cz + ch)
        if z1 <= z0 + 0.05:
            continue
        depth = proj_c[2]

        def _make_col(su0: float = u0 * sc, su1: float = u1 * sc, sz0: float = z0 * sc, sz1: float = z1 * sc, tag: Any = col.get("tag")) -> None:
            pts = [(su0, sz0), (su1, sz0), (su1, sz1), (su0, sz1)]
            safe_wipeout(ctx.msp, pts, elev_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": elev_layer})
            attach_xdata(pl, tag, "IfcColumn")

        draw_items.append((depth, 3, _make_col))

    # 5. Railings (using reusable `draw_railing_elevation` component with posts/balusters/WIPEOUT)
    for rl in ctx.resolved.get("railings", []) or []:
        posts = rl.get("posts") or []
        if not posts:
            continue
        ds = [basis.project(float(p[0][0]), float(p[0][1]), float(p[0][2]))[2] for p in posts if len(p) >= 1 and len(p[0]) >= 3]
        depth = min(ds) if ds else 0.0
        draw_items.append((depth, 4, lambda r=rl: draw_railing_projected(ctx, r, basis, rail_layer, fine_layer=fine_layer, use_rich_component=True)))

    # 6. Roofs (slopes + tile courses + fascia + DOUBLE-LINE ridge/hip caps)
    max_ridge_z: Optional[float] = None
    roof_notes: List[Tuple[float, float, str]] = []
    for rf in roofs:
        faces, ridge_z = roof_3d_faces(rf)
        max_ridge_z = ridge_z if max_ridge_z is None else max(max_ridge_z, ridge_z)
        r_tag = str(rf.get("tag", "ROOF"))
        pitch = rf.get("pitch_deg")
        rtype = str(rf.get("roof_type", "")).upper()
        for kind, f3 in faces:
            projs = [basis.project(p[0], p[1], p[2]) for p in f3]
            us = [p[0] for p in projs]
            ds = [p[2] for p in projs]
            u0, u1 = min(us), max(us)
            if u1 - u0 < 0.04:
                continue
            _track_u(u0)
            _track_u(u1)
            pts_2d = [(p[0] * sc, p[1] * sc) for p in projs]
            if poly_area_2d(pts_2d) < 1e-4 * sc * sc:
                continue
            depth = min(ds) if kind == "fascia" else (sum(ds) / len(ds))
            course_lines_3d = roof_tile_course_lines(f3) if kind == "slope" else []

            def _make_roof_face(
                pts: List[Point2] = pts_2d,
                tag: str = r_tag,
                f_kind: str = kind,
                clines: List[Tuple[Point3, Point3]] = course_lines_3d,
            ) -> None:
                safe_wipeout(ctx.msp, pts, roof_layer)
                pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": roof_layer})
                attach_xdata(pl, tag, "IfcRoof")
                if f_kind == "slope":
                    for a3, b3 in clines:
                        pa = basis.project(a3[0], a3[1], a3[2])
                        pb = basis.project(b3[0], b3[1], b3[2])
                        ctx.msp.add_line((pa[0] * sc, pa[1] * sc), (pb[0] * sc, pb[1] * sc), dxfattribs={"layer": fine_layer})
                ctx.record_pts(tag, pts)

            draw_items.append((depth, 7 if kind == "fascia" else 4, _make_roof_face))

        # Double-line ridge, hip & rake caps with mitered corners (no V-notch at apex or corner!)
        cap_segs_2d: List[Tuple[Point2, Point2]] = []
        cap_depths: List[float] = []
        eave_z_m = float(rf.get("elevation", 0.0) or 0.0)
        for e0, e1 in roof_ridge_hip_edges(rf):
            pa = basis.project(e0[0], e0[1], e0[2])
            pb = basis.project(e1[0], e1[1], e1[2])
            if math.hypot(pb[0] - pa[0], pb[1] - pa[1]) > 0.10:
                cap_segs_2d.append(((pa[0] * sc, pa[1] * sc), (pb[0] * sc, pb[1] * sc)))
                cap_depths.extend([pa[2], pb[2]])
        if cap_segs_2d:
            d_cap = min(cap_depths) - 0.06
            draw_items.append((
                d_cap,
                5,
                lambda segs=cap_segs_2d, tag=r_tag, ez=eave_z_m * sc: _draw_mitered_double_line_network(
                    ctx, segs, width=0.14 * sc, layer=roof_layer, tag=tag, ifc_class="IfcRoof", eave_y_clip=ez
                ),
            ))

        if rf.get("boundary"):
            bxs = [float(p[0]) for p in rf["boundary"]]
            bys = [float(p[1]) for p in rf["boundary"]]
            cm = basis.project((min(bxs) + max(bxs)) * 0.5, (min(bys) + max(bys)) * 0.5, ridge_z)
            note = f"{rtype} {float(pitch):.0f}°" if pitch is not None else rtype
            roof_notes.append((cm[0], ridge_z, note))

    # 7. Gutters & Rainwater Downspouts (DOUBLE-LINE with MITERED 45° elbows, clipped at GL >= 0.0!)
    gutter_segs: List[Tuple[Point2, Point2]] = []
    ds_segs: List[Tuple[Point2, Point2]] = []
    gutter_depths: List[float] = []
    ds_depths: List[float] = []
    ds_max_w = 0.085
    for pipe in ctx.resolved.get("pipes", []) or []:
        ptag = str(pipe.get("tag", "")).upper()
        if not ("GUTTER" in ptag or "RW-DS" in ptag):
            continue
        sp = pipe.get("start_point")
        ep = pipe.get("end_point")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 3 and len(ep) >= 3):
            continue
        x0, y0, z0 = float(sp[0]), float(sp[1]), float(sp[2])
        x1, y1, z1 = float(ep[0]), float(ep[1]), float(ep[2])
        if z0 <= 0.0 and z1 <= 0.0:
            continue
        if z0 < 0.0:
            t = (0.0 - z0) / (z1 - z0)
            x0, y0, z0 = x0 + t * (x1 - x0), y0 + t * (y1 - y0), 0.0
        elif z1 < 0.0:
            t = (0.0 - z1) / (z0 - z1)
            x1, y1, z1 = x1 + t * (x0 - x1), y1 + t * (y0 - y1), 0.0

        a = basis.project(x0, y0, z0)
        b = basis.project(x1, y1, z1)
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.08:
            continue
        seg2 = ((a[0] * sc, a[1] * sc), (b[0] * sc, b[1] * sc))
        d_seg = min(a[2], b[2]) - 0.08
        if "GUTTER" in ptag:
            gutter_segs.append(seg2)
            gutter_depths.append(d_seg)
        else:
            ds_segs.append(seg2)
            ds_depths.append(d_seg)
            ds_max_w = max(ds_max_w, float(pipe.get("nominal_diameter", 0.075) or 0.075))

    if ds_segs:
        draw_items.append((
            min(ds_depths),
            6,
            lambda segs=ds_segs, wd=ds_max_w * sc: _chain_and_offset_polylines(
                ctx, segs, width=wd, layer=gutter_layer, tag="RW-DS", ifc_class="IfcPipeSegment"
            ),
        ))
    # Draw gutters strictly AFTER/ON TOP of downspouts so gutter caps the elbow tip cleanly
    if gutter_segs:
        draw_items.append((
            (min(ds_depths) if ds_depths else min(gutter_depths)) - 0.50,
            8,
            lambda segs=gutter_segs, wd=0.14 * sc: _chain_and_offset_polylines(
                ctx, segs, width=wd, layer=gutter_layer, tag="GUTTER", ifc_class="IfcPipeSegment"
            ),
        ))

    # Execute strictly back-to-front (largest depth first, smallest depth last)
    draw_items.sort(key=lambda item: (-item[0], item[1]))
    for _, _, fn in draw_items:
        fn()

    # Render deferred exhaust fan symbols, callouts & dimensions cleanly on top of all WIPEOUTs
    for fn in deferred_annotations:
        fn()

    # Wall finish triangles (▲1 exterior painted wall) on clear foreground walls, avoiding openings & roof labels
    open_pts_2d: List[Tuple[float, float]] = []
    for op in ctx.resolved.get("openings", []) or []:
        pos = op.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) >= 3:
            p = basis.project(float(pos[0]), float(pos[1]), float(pos[2]) + float(op.get("height", 2.0) or 2.0) * 0.5)
            open_pts_2d.append((p[0], p[1]))
    roof_note_pts_2d = [(ru, rz + 0.3) for ru, rz, _ in roof_notes]

    wall_tag_candidates.sort(key=lambda item: item[0])
    placed_tri: List[Tuple[float, float]] = []
    for _, um, zm, code in wall_tag_candidates:
        if len(placed_tri) >= 2:
            break
        # Check clear offsets on exterior wall so triangle NEVER touches door/window top frame or roof note
        chosen_pt: Optional[Tuple[float, float]] = None
        for du_try, dz_try in ((0.0, 0.35), (-1.2, 0.0), (1.2, 0.0), (0.0, 0.65), (-1.2, 0.35), (1.2, 0.35)):
            cu, cz = um + du_try, zm + dz_try
            if all(math.hypot(cu - pu, cz - pz) > 2.2 for pu, pz in placed_tri) and \
               all(math.hypot(cu - ou, cz - oz) > 1.35 for ou, oz in open_pts_2d) and \
               all(math.hypot(cu - rnu, cz - rnz) > 1.3 for rnu, rnz in roof_note_pts_2d):
                chosen_pt = (cu, cz)
                break
        if chosen_pt is not None:
            draw_wall_finish_triangle(ctx, chosen_pt[0] * sc, chosen_pt[1] * sc, code, lbl_layer)
            placed_tri.append(chosen_pt)

    gx0, gx1, gy0, gy1 = compute_grid_bounds(ctx.resolved)
    u_min_m = min(u_vals) if u_vals else (gx0 if basis.axis == "x" else gy0)
    u_max_m = max(u_vals) if u_vals else (gx1 if basis.axis == "x" else gy1)

    draw_ground_line(ctx, u_min_m, u_max_m, ground_z_m=0.0)
    draw_datum_levels_and_height_dims(ctx, basis, u_min_m, u_max_m, ridge_z_m=max_ridge_z)

    note_h = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.80
    for ru, rz, rnote in roof_notes:
        t = ctx.msp.add_text(f"หลังคากระเบื้อง ({rnote})", dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "height": note_h})
        t.set_placement((ru * sc, (rz + 0.25) * sc), align=TextEntityAlignment.BOTTOM_CENTER)

    draw_view_title(ctx, u_min_m, u_max_m, 0.0, basis.title_th, basis.title_en)
