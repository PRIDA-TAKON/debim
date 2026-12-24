"""Generic 2D building section renderers (A-301 Section A-A, A-302 Section B-B)."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.elevation_components import (
    draw_double_line_strip,
    draw_stair_elevation,
    safe_wipeout,
)
from debim.draw.dxf_renderers.elevations import (
    Point2,
    Point3,
    ViewBasis,
    _chain_and_offset_polylines,
    _storey_elev_map,
    column_roof_cap_z,
    compute_grid_bounds,
    draw_datum_levels_and_height_dims,
    draw_ground_line,
    draw_opening_projected,
    draw_railing_projected,
    draw_view_title,
    roof_3d_faces,
    wall_3d_profile,
)
from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    resolve_section_cut_line,
    rotated_rect,
)
from debim.draw.dxf_renderers.roof_framing import (
    generate_roof_framing_3d,
    slice_roof_framing_with_plane,
)


def build_section_basis(ctx: DxfRenderContext) -> ViewBasis:
    gx0, gx1, gy0, gy1 = compute_grid_bounds(ctx.resolved)
    sheet_u = str(ctx.sheet or "A-301").upper()
    axis, cut_coord, look_sign = resolve_section_cut_line(ctx.resolved, ctx.cfg, sheet_u)
    if sheet_u == "A-302":
        return ViewBasis(
            name="section_b",
            title_th="รูปตัด B-B",
            title_en="SECTION B-B",
            axis=axis,
            look_sign=look_sign,
            ref_sum=(gy0 + gy1) if axis == "y" else (gx0 + gx1),
            cut_coord=cut_coord,
        )
    return ViewBasis(
        name="section_a",
        title_th="รูปตัด A-A",
        title_en="SECTION A-A",
        axis=axis,
        look_sign=look_sign,
        ref_sum=(gx0 + gx1) if axis == "x" else (gy0 + gy1),
        cut_coord=cut_coord,
    )


def _plane_signed_dist(x: float, y: float, basis: ViewBasis) -> float:
    """Signed distance from cut plane: > 0 means behind the cut plane (visible in view)."""
    c = basis.cut_coord if basis.cut_coord is not None else 0.0
    return (y - c) if basis.axis == "x" else (x - c)


def _intersect_poly_with_plane(
    bnd: Sequence[Sequence[float]],
    basis: ViewBasis,
) -> List[Tuple[float, float]]:
    """Intersect a 2D polygon with the section cut plane and return sorted [u0, u1] intervals."""
    n = len(bnd)
    if n < 3:
        return []
    us_hit: List[float] = []
    for i in range(n):
        p1, p2 = bnd[i], bnd[(i + 1) % n]
        x1, y1 = float(p1[0]), float(p1[1])
        x2, y2 = float(p2[0]), float(p2[1])
        d1 = _plane_signed_dist(x1, y1, basis)
        d2 = _plane_signed_dist(x2, y2, basis)
        if abs(d1) < 1e-6 and abs(d2) < 1e-6:
            us_hit.append(basis.project(x1, y1, 0.0)[0])
            us_hit.append(basis.project(x2, y2, 0.0)[0])
        elif (d1 <= 0.0 <= d2) or (d2 <= 0.0 <= d1):
            denom = d2 - d1
            if abs(denom) > 1e-9:
                t = (0.0 - d1) / denom
                if 0.0 <= t <= 1.0:
                    ix = x1 + t * (x2 - x1)
                    iy = y1 + t * (y2 - y1)
                    us_hit.append(basis.project(ix, iy, 0.0)[0])
    if len(us_hit) < 2:
        return []
    us_hit.sort()
    # Deduplicate near-identical hits
    uniq: List[float] = []
    for u in us_hit:
        if not uniq or abs(u - uniq[-1]) > 1e-3:
            uniq.append(u)
    intervals: List[Tuple[float, float]] = []
    for i in range(0, len(uniq) - 1, 2):
        if uniq[i + 1] - uniq[i] > 0.05:
            intervals.append((uniq[i], uniq[i + 1]))
    return intervals


def _intersect_3d_poly_with_plane(
    pts3: Sequence[Point3],
    basis: ViewBasis,
) -> Optional[Tuple[Point2, Point2]]:
    """Intersect a 3D planar face polygon with the section cut plane, returning (u,z) segment."""
    n = len(pts3)
    if n < 3:
        return None
    hits: List[Point2] = []
    for i in range(n):
        p1, p2 = pts3[i], pts3[(i + 1) % n]
        d1 = _plane_signed_dist(p1[0], p1[1], basis)
        d2 = _plane_signed_dist(p2[0], p2[1], basis)
        if abs(d1) < 1e-5:
            pr = basis.project(p1[0], p1[1], p1[2])
            hits.append((pr[0], pr[1]))
        if (d1 < -1e-5 and d2 > 1e-5) or (d2 < -1e-5 and d1 > 1e-5):
            t = (0.0 - d1) / (d2 - d1)
            ix = p1[0] + t * (p2[0] - p1[0])
            iy = p1[1] + t * (p2[1] - p1[1])
            iz = p1[2] + t * (p2[2] - p1[2])
            pr = basis.project(ix, iy, iz)
            hits.append((pr[0], pr[1]))
    # Deduplicate
    uniq: List[Point2] = []
    for h in hits:
        if not any(math.hypot(h[0] - u[0], h[1] - u[1]) < 1e-3 for u in uniq):
            uniq.append(h)
    if len(uniq) < 2:
        return None
    # Return the two farthest apart points
    best = (uniq[0], uniq[1])
    best_d = math.hypot(uniq[1][0] - uniq[0][0], uniq[1][1] - uniq[0][1])
    for i in range(len(uniq)):
        for j in range(i + 1, len(uniq)):
            d = math.hypot(uniq[j][0] - uniq[i][0], uniq[j][1] - uniq[i][1])
            if d > best_d:
                best_d = d
                best = (uniq[i], uniq[j])
    return best if best_d > 0.05 else None


def _draw_cut_rect_hatch(
    ctx: DxfRenderContext,
    su0: float,
    su1: float,
    sz0: float,
    sz1: float,
    layer: str,
) -> None:
    """Draw clean lightweight 45-deg cut fill lines inside a cut slab/wall/beam rectangle."""
    w = su1 - su0
    h = sz1 - sz0
    if w <= 1e-4 or h <= 1e-4:
        return
    step = max(0.18 * ctx.unit_scale, min(w, h) * 1.1)
    # Draw crisp diagonal cross ticks for structural concrete/masonry cut emphasis
    s = -h
    while s < w:
        x0 = max(su0, su0 + s)
        y0 = max(sz0, sz0 - s)
        x1 = min(su1, su0 + s + h)
        y1 = min(sz1, sz0 + (x1 - (su0 + s)))
        if x1 > x0 + 1e-4 and y1 > y0 + 1e-4:
            ctx.msp.add_line((x0, y0), (x1, y1), dxfattribs={"layer": layer})
        s += step


def _draw_stair_section(
    ctx: DxfRenderContext,
    st: Dict[str, Any],
    basis: ViewBasis,
    cut_layer: str,
    beyond_layer: str,
    rail_layer: str,
) -> None:
    """Project stair flights (stepped treads/risers + waist slab), landing, and railing."""
    sc = ctx.unit_scale
    flights = st.get("flights") or []
    for fl in flights:
        sp = fl.get("start_point")
        ep = fl.get("end_point")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 3 and len(ep) >= 3):
            continue
        p0 = basis.project(float(sp[0]), float(sp[1]), float(sp[2]))
        p1 = basis.project(float(ep[0]), float(ep[1]), float(ep[2]))
        fw = float(fl.get("width", st.get("width", 0.9)) or 0.9)
        if p0[2] < -fw * 0.5 and p1[2] < -fw * 0.5:
            continue
        is_cut = (min(p0[2], p1[2]) <= fw * 0.5 and max(p0[2], p1[2]) >= -fw * 0.5)
        layer = cut_layer if is_cut else beyond_layer

        n_risers = max(1, int(fl.get("n_risers", 8) or 8))
        waist = float(fl.get("waist_thickness", st.get("waist_thickness", 0.15)) or 0.15)
        draw_stair_elevation(
            ctx,
            u0=p0[0] * sc,
            z0=p0[1] * sc,
            u1=p1[0] * sc,
            z1=p1[1] * sc,
            n_risers=n_risers,
            waist_thickness=waist * sc,
            layer=layer,
            tag=st.get("tag"),
        )

    # Landing slab
    land = st.get("landing_polygon") or []
    if len(land) >= 3:
        projs = [basis.project(float(p[0]), float(p[1]), float(p[2])) for p in land if len(p) >= 3]
        if projs and max(p[2] for p in projs) >= -0.05:
            us = [p[0] for p in projs]
            lz = projs[0][1]
            lt = float(st.get("landing_thickness", 0.15) or 0.15)
            is_cut = min(p[2] for p in projs) <= 0.05
            layer = cut_layer if is_cut else beyond_layer
            pts = [(min(us) * sc, (lz - lt) * sc), (max(us) * sc, (lz - lt) * sc), (max(us) * sc, lz * sc), (min(us) * sc, lz * sc)]
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
            attach_xdata(pl, st.get("tag"), "IfcStair")

    # Stair railing (double-line handrail with WIPEOUT + posts)
    rl = st.get("railing")
    if isinstance(rl, dict):
        for seg in rl.get("posts") or []:
            if isinstance(seg, (list, tuple)) and len(seg) == 2 and len(seg[0]) >= 3 and len(seg[1]) >= 3:
                a = basis.project(float(seg[0][0]), float(seg[0][1]), float(seg[0][2]))
                b = basis.project(float(seg[1][0]), float(seg[1][1]), float(seg[1][2]))
                draw_double_line_strip(ctx, (a[0] * sc, a[1] * sc), (b[0] * sc, b[1] * sc), width=0.04 * sc, layer=rail_layer, use_wipeout=True, tag=rl.get("tag"), ifc_class="IfcRailing")
        for seg in rl.get("rails") or []:
            if isinstance(seg, (list, tuple)) and len(seg) == 2 and len(seg[0]) >= 3 and len(seg[1]) >= 3:
                a = basis.project(float(seg[0][0]), float(seg[0][1]), float(seg[0][2]))
                b = basis.project(float(seg[1][0]), float(seg[1][1]), float(seg[1][2]))
                draw_double_line_strip(ctx, (a[0] * sc, a[1] * sc), (b[0] * sc, b[1] * sc), width=0.055 * sc, layer=rail_layer, use_wipeout=True, tag=rl.get("tag"), ifc_class="IfcRailing")


def _draw_break_line(ctx: DxfRenderContext, x0: float, x1: float, y: float, layer: str) -> None:
    mid = (x0 + x1) * 0.5
    amp = max(0.08 * ctx.unit_scale, (x1 - x0) * 0.25)
    hw = max(0.06 * ctx.unit_scale, (x1 - x0) * 0.18)
    pts = [(x0, y), (mid - hw, y), (mid - hw * 0.4, y + amp), (mid + hw * 0.4, y - amp), (mid + hw, y), (x1, y)]
    ctx.msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})


def draw_section(ctx: DxfRenderContext) -> None:
    """Render an orthographic building section (A-301 Section A-A, A-302 Section B-B) from 3D IR."""
    basis = build_section_basis(ctx)
    sc = ctx.unit_scale
    storey_elevs = _storey_elev_map(ctx.resolved)
    cut_layer = ctx.layer_map.get("sect_cut", ctx.layer_map["wall_cut"])
    beyond_layer = ctx.layer_map.get("sect_beyond", ctx.layer_map["slab_outline"])
    hatch_layer = ctx.layer_map.get("sect_hatch", ctx.layer_map["elev_fine"])
    roof_layer = ctx.layer_map["roof"]
    truss_layer = ctx.layer_map.get("truss", ctx.layer_map["opening"])
    fndn_layer = ctx.layer_map.get("footing", cut_layer)
    pile_layer = ctx.layer_map.get("pile", fndn_layer)
    rail_layer = ctx.layer_map.get("railing", beyond_layer)
    open_layer = ctx.layer_map["opening"]
    lbl_layer = ctx.layer_map["room_label"]

    u_vals: List[float] = []
    lowest_z_m = 0.0
    pile_display_bottom_m = -2.20

    def _track_u(u_m: float) -> None:
        if math.isfinite(u_m):
            u_vals.append(u_m)

    # ------------------------------------------------------------------
    # 1. BEYOND elements — orthographic elevation sorted BACK-TO-FRONT by depth (with WIPEOUT)
    # ------------------------------------------------------------------
    beyond_items: List[Tuple[float, int, Any]] = []
    roofs = ctx.resolved.get("roofs", []) or []

    # Beyond walls
    for w in ctx.resolved.get("walls", []) or []:
        prof3 = wall_3d_profile(w, storey_elevs)
        if len(prof3) < 3:
            continue
        projs = [basis.project(p[0], p[1], p[2]) for p in prof3]
        if max(p[2] for p in projs) <= 0.05 or min(p[2] for p in projs) <= 0.05:
            continue
        pts_2d = [(p[0] * sc, p[1] * sc) for p in projs]
        if max(p[0] for p in projs) - min(p[0] for p in projs) >= 0.05:
            d_w = sum(p[2] for p in projs) / len(projs)
            for p in projs:
                _track_u(p[0])
            beyond_items.append((
                d_w, 1,
                lambda pts=pts_2d, tag=w.get("tag"): (
                    safe_wipeout(ctx.msp, pts, beyond_layer),
                    attach_xdata(ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": beyond_layer}), tag, "IfcWall"),
                ),
            ))

    # Beyond openings (doors & windows visible behind cut plane — omit text tags to prevent clutter)
    for op in ctx.resolved.get("openings", []) or []:
        pos = op.get("position")
        if not (isinstance(pos, (list, tuple)) and len(pos) >= 3):
            continue
        d = _plane_signed_dist(float(pos[0]), float(pos[1]), basis)
        if d > 0.05:
            beyond_items.append((
                d - 0.02, 2,
                lambda o=op: draw_opening_projected(ctx, o, basis, beyond_layer, beyond_layer, lbl_layer, use_wipeout=False, show_tag=False),
            ))

    # Beyond columns (clipped to roof slope above)
    for col in ctx.resolved.get("columns", []) or []:
        mat_u = str(col.get("material", "")).upper()
        if "WOOD_POLE" in mat_u or "POLE-ELEC" in str(col.get("tag", "")).upper():
            continue
        cx, cy = float(col.get("x", 0.0)), float(col.get("y", 0.0))
        cz = float(col.get("z", 0.0) or 0.0)
        ch = float(col.get("height", 3.0) or 3.0)
        cap_z = column_roof_cap_z(cx, cy, roofs)
        z_top = min(cz + ch, cap_z) if cap_z is not None else (cz + ch)
        if z_top <= max(0.0, cz) + 0.05:
            continue
        cw, cd = float(col.get("width", 0.2) or 0.2), float(col.get("depth", 0.2) or 0.2)
        d = _plane_signed_dist(cx, cy, basis)
        half_perp = (cd if basis.axis == "x" else cw) * 0.5
        if d > half_perp + 0.05 and z_top > 0.0:
            half_u = (cw if basis.axis == "x" else cd) * 0.5
            u = basis.project(cx, cy, cz)[0]
            pts = [((u - half_u) * sc, max(0.0, cz) * sc), ((u + half_u) * sc, max(0.0, cz) * sc), ((u + half_u) * sc, z_top * sc), ((u - half_u) * sc, z_top * sc)]
            beyond_items.append((
                d, 3,
                lambda p=pts, tag=col.get("tag"): (
                    safe_wipeout(ctx.msp, p, beyond_layer),
                    attach_xdata(ctx.msp.add_lwpolyline(p, close=True, dxfattribs={"layer": beyond_layer}), tag, "IfcColumn"),
                ),
            ))

    # Beyond railings (rich posts/balusters/top+bottom rails seated flush on storey/balcony slab!)
    for rl in ctx.resolved.get("railings", []) or []:
        posts = rl.get("posts") or []
        ds_r = [_plane_signed_dist(float(p[0][0]), float(p[0][1]), basis) for p in posts if len(p) >= 1 and len(p[0]) >= 2]
        if ds_r and max(ds_r) >= -0.05:
            st_id_r = str(rl.get("storey", ""))
            rl_floor_z = storey_elevs.get(st_id_r)
            # Snap post bottoms flush to balcony/floor structural slab (avoids 0.05-0.12m visual gap)
            rl_copy = rl
            if rl_floor_z is not None and posts:
                new_posts = []
                for p in posts:
                    if len(p) == 2 and len(p[0]) >= 3 and len(p[1]) >= 3:
                        z0_p = float(p[0][2])
                        if 0.0 < z0_p - rl_floor_z <= 0.16:
                            p = [[p[0][0], p[0][1], rl_floor_z - 0.05], p[1]]
                    new_posts.append(p)
                rl_copy = dict(rl, posts=new_posts)
            beyond_items.append((
                min(ds_r), 4,
                lambda r=rl_copy: draw_railing_projected(ctx, r, basis, rail_layer, fine_layer=beyond_layer, use_rich_component=True),
            ))

    # Paint all BEYOND items strictly back-to-front (largest depth first)
    beyond_items.sort(key=lambda item: (-item[0], item[1]))
    for _, _, fn in beyond_items:
        fn()

    # Stairs (flights + landing + railing)
    for st in ctx.resolved.get("stairs", []) or []:
        _draw_stair_section(ctx, st, basis, cut_layer, beyond_layer, rail_layer)

    # ------------------------------------------------------------------
    # 2. CUT elements (thick lines, ALWAYS ON TOP of beyond layer!)
    #    Order: Columns -> Walls -> Slabs -> Beams (ON TOP!) -> Footings/Piles -> Roof
    # ------------------------------------------------------------------
    # Cut Columns (clipped to roof slope above)
    for col in ctx.resolved.get("columns", []) or []:
        mat_u = str(col.get("material", "")).upper()
        if "WOOD_POLE" in mat_u or "POLE-ELEC" in str(col.get("tag", "")).upper():
            continue
        cx, cy = float(col.get("x", 0.0)), float(col.get("y", 0.0))
        cw, cd = float(col.get("width", 0.2) or 0.2), float(col.get("depth", 0.2) or 0.2)
        half_perp = (cd if basis.axis == "x" else cw) * 0.5
        if abs(_plane_signed_dist(cx, cy, basis)) <= half_perp + 0.15:
            cz = float(col.get("z", 0.0) or 0.0)
            ch = float(col.get("height", 3.0) or 3.0)
            cap_z = column_roof_cap_z(cx, cy, roofs)
            z_top = min(cz + ch, cap_z) if cap_z is not None else (cz + ch)
            if z_top <= cz + 0.05:
                continue
            half_u = (cw if basis.axis == "x" else cd) * 0.5
            u = basis.project(cx, cy, cz)[0]
            _track_u(u - half_u)
            _track_u(u + half_u)
            pts = [((u - half_u) * sc, cz * sc), ((u + half_u) * sc, cz * sc), ((u + half_u) * sc, z_top * sc), ((u - half_u) * sc, z_top * sc)]
            safe_wipeout(ctx.msp, pts, cut_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": cut_layer})
            attach_xdata(pl, col.get("tag"), "IfcColumn")
            _draw_cut_rect_hatch(ctx, (u - half_u) * sc, (u + half_u) * sc, cz * sc, z_top * sc, hatch_layer)
            lowest_z_m = min(lowest_z_m, cz)

    # Cut Walls (drawn BEFORE slabs & beams so slabs and beams cleanly cap wall tops!)
    for w in ctx.resolved.get("walls", []) or []:
        prof3 = wall_3d_profile(w, storey_elevs)
        if len(prof3) < 3:
            continue
        projs = [basis.project(p[0], p[1], p[2]) for p in prof3]
        d_min, d_max = min(p[2] for p in projs), max(p[2] for p in projs)
        if not (d_min <= 0.05 and d_max >= -0.05):
            continue
        us = [p[0] for p in projs]
        zs = [p[1] for p in projs]
        if max(us) - min(us) < 0.05:
            thick = float(w.get("thickness", 0.15) or 0.15)
            uc = (min(us) + max(us)) * 0.5
            pts = [((uc - thick * 0.5) * sc, min(zs) * sc), ((uc + thick * 0.5) * sc, min(zs) * sc), ((uc + thick * 0.5) * sc, max(zs) * sc), ((uc - thick * 0.5) * sc, max(zs) * sc)]
            safe_wipeout(ctx.msp, pts, cut_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": cut_layer})
            attach_xdata(pl, w.get("tag"), "IfcWall")
            _draw_cut_rect_hatch(ctx, (uc - thick * 0.5) * sc, (uc + thick * 0.5) * sc, min(zs) * sc, max(zs) * sc, hatch_layer)
        else:
            pts_2d = [(p[0] * sc, p[1] * sc) for p in projs]
            safe_wipeout(ctx.msp, pts_2d, cut_layer)
            pl = ctx.msp.add_lwpolyline(pts_2d, close=True, dxfattribs={"layer": cut_layer})
            attach_xdata(pl, w.get("tag"), "IfcWall")
        _track_u(min(us))
        _track_u(max(us))

    # Cut Slabs
    for sl in ctx.resolved.get("slabs", []) or []:
        tag_u = str(sl.get("tag", "")).upper()
        mat_u = str(sl.get("material", "")).upper()
        if "ROAD" in tag_u or "CONCRETE_ROAD" in mat_u or "FLOOR_FINISH" in mat_u:
            continue
        bnd = sl.get("boundary") or []
        intervals = _intersect_poly_with_plane(bnd, basis)
        if not intervals:
            continue
        ev = float(sl.get("elevation", 0.0) or 0.0)
        th = float(sl.get("thickness", 0.12) or 0.12)
        for u0, u1 in intervals:
            _track_u(u0)
            _track_u(u1)
            pts = [(u0 * sc, (ev - th) * sc), (u1 * sc, (ev - th) * sc), (u1 * sc, ev * sc), (u0 * sc, ev * sc)]
            safe_wipeout(ctx.msp, pts, cut_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": cut_layer})
            attach_xdata(pl, sl.get("tag"), "IfcSlab")
            _draw_cut_rect_hatch(ctx, u0 * sc, u1 * sc, (ev - th) * sc, ev * sc, hatch_layer)
            lowest_z_m = min(lowest_z_m, ev - th)

    # Cut Beams (ALWAYS ON TOP of columns, walls & slabs so every cut beam is razor-clean!)
    for bm in ctx.resolved.get("beams", []) or []:
        sp, ep = bm.get("start"), bm.get("end")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 3 and len(ep) >= 3):
            continue
        x1, y1, z1 = float(sp[0]), float(sp[1]), float(sp[2])
        x2, y2, z2 = float(ep[0]), float(ep[1]), float(ep[2])
        d1 = _plane_signed_dist(x1, y1, basis)
        d2 = _plane_signed_dist(x2, y2, basis)
        bw = float(bm.get("width", 0.2) or 0.2)
        bd = float(bm.get("depth", 0.4) or 0.4)
        z_top = max(z1, z2)
        if abs(d1) <= 0.22 and abs(d2) <= 0.22:
            u1 = basis.project(x1, y1, z_top)[0]
            u2 = basis.project(x2, y2, z_top)[0]
            u0, u1_s = min(u1, u2), max(u1, u2)
            if u1_s - u0 > 0.05:
                pts = [(u0 * sc, (z_top - bd) * sc), (u1_s * sc, (z_top - bd) * sc), (u1_s * sc, z_top * sc), (u0 * sc, z_top * sc)]
                safe_wipeout(ctx.msp, pts, cut_layer)
                pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": cut_layer})
                attach_xdata(pl, bm.get("tag"), "IfcBeam")
                _draw_cut_rect_hatch(ctx, u0 * sc, u1_s * sc, (z_top - bd) * sc, z_top * sc, hatch_layer)
                lowest_z_m = min(lowest_z_m, z_top - bd)
        elif (d1 <= 0.0 <= d2) or (d2 <= 0.0 <= d1):
            denom = d2 - d1
            if abs(denom) > 1e-9:
                t = (0.0 - d1) / denom
                ix = x1 + t * (x2 - x1)
                iy = y1 + t * (y2 - y1)
                u_c = basis.project(ix, iy, z_top)[0]
                u0, u1_s = u_c - bw * 0.5, u_c + bw * 0.5
                pts = [(u0 * sc, (z_top - bd) * sc), (u1_s * sc, (z_top - bd) * sc), (u1_s * sc, z_top * sc), (u0 * sc, z_top * sc)]
                safe_wipeout(ctx.msp, pts, cut_layer)
                pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": cut_layer})
                attach_xdata(pl, bm.get("tag"), "IfcBeam")
                _draw_cut_rect_hatch(ctx, u0 * sc, u1_s * sc, (z_top - bd) * sc, z_top * sc, hatch_layer)
                lowest_z_m = min(lowest_z_m, z_top - bd)

    # Footings & Piles are structural details (shown on S-* sections like S-301, hidden on architectural A-301/A-302)
    if ctx.is_struct_sheet:
        all_footings = ctx.resolved.get("footings", []) or []
        footing_target_d = 0.0
        if all_footings:
            ft_ds: List[float] = []
            for ft in all_footings:
                pos = ft.get("position")
                if "x" in ft and "y" in ft:
                    ft_ds.append(_plane_signed_dist(float(ft["x"]), float(ft["y"]), basis))
                elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
                    ft_ds.append(_plane_signed_dist(float(pos[0]), float(pos[1]), basis))
            if ft_ds and all(abs(d) > 0.65 for d in ft_ds):
                behind = [d for d in ft_ds if d >= 0.0]
                footing_target_d = min(behind) if behind else min(ft_ds, key=abs)

        for ft in all_footings:
            pos = ft.get("position")
            if "x" in ft and "y" in ft:
                fx, fy, fz = float(ft["x"]), float(ft["y"]), float(ft.get("z", -1.0) or -1.0)
            elif isinstance(pos, (list, tuple)) and len(pos) >= 3:
                fx, fy, fz = float(pos[0]), float(pos[1]), float(pos[2])
            else:
                continue
            fw = float(ft.get("width", 0.8) or 0.8)
            fd = float(ft.get("depth", 0.8) or 0.8)
            fth = float(ft.get("thickness", 0.4) or 0.4)
            half_perp = (fd if basis.axis == "x" else fw) * 0.5
            if abs(_plane_signed_dist(fx, fy, basis) - footing_target_d) <= half_perp + 0.35:
                half_u = (fw if basis.axis == "x" else fd) * 0.5
                u = basis.project(fx, fy, fz)[0]
                _track_u(u - half_u)
                _track_u(u + half_u)
                pts = [((u - half_u) * sc, fz * sc), ((u + half_u) * sc, fz * sc), ((u + half_u) * sc, (fz + fth) * sc), ((u - half_u) * sc, (fz + fth) * sc)]
                safe_wipeout(ctx.msp, pts, fndn_layer)
                pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": fndn_layer})
                attach_xdata(pl, ft.get("tag"), "IfcFooting")
                _draw_cut_rect_hatch(ctx, (u - half_u) * sc, (u + half_u) * sc, fz * sc, (fz + fth) * sc, hatch_layer)
                lowest_z_m = min(lowest_z_m, fz)

        labeled_pile_us: List[float] = []
        for px_el in ctx.resolved.get("proxies", []) or []:
            if str(px_el.get("class", "")) != "IfcPile":
                continue
            pos = px_el.get("position")
            if not (isinstance(pos, (list, tuple)) and len(pos) >= 3):
                continue
            px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
            pw = float(px_el.get("width", 0.2) or 0.2)
            ph = float(px_el.get("height", 6.0) or 6.0)
            if abs(_plane_signed_dist(px, py, basis) - footing_target_d) <= 0.45:
                u = basis.project(px, py, pz)[0]
                z_top = pz + ph
                z_bot_show = max(pz, pile_display_bottom_m)
                if z_top > z_bot_show + 0.1:
                    pts = [((u - pw * 0.5) * sc, z_bot_show * sc), ((u + pw * 0.5) * sc, z_bot_show * sc), ((u + pw * 0.5) * sc, z_top * sc), ((u - pw * 0.5) * sc, z_top * sc)]
                    pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": pile_layer})
                    attach_xdata(pl, px_el.get("tag"), "IfcPile")
                    if pz < pile_display_bottom_m - 0.1:
                        _draw_break_line(ctx, (u - pw * 0.8) * sc, (u + pw * 0.8) * sc, z_bot_show * sc, pile_layer)
                        if all(abs(u - lu) > 0.95 for lu in labeled_pile_us):
                            th = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.6) * 0.65
                            t = ctx.msp.add_text(f"L={ph:.1f}m", dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "height": th})
                            t.set_placement((u * sc, (z_bot_show - 0.18) * sc), align=TextEntityAlignment.TOP_CENTER)
                            labeled_pile_us.append(u)
                    lowest_z_m = min(lowest_z_m, z_bot_show)

    # Cut Roof Structure — always slice each roof through its highest ridge line along this section axis
    # so the complete ridge/rafter/purlin roof framing profile is visible!
    max_ridge_z: Optional[float] = None
    for rf in ctx.resolved.get("roofs", []) or []:
        faces, ridge_z = roof_3d_faces(rf)
        max_ridge_z = ridge_z if max_ridge_z is None else max(max_ridge_z, ridge_z)
        r_tag = str(rf.get("tag", "ROOF"))
        bnd_r = rf.get("boundary") or []
        if len(bnd_r) >= 3:
            oh_r = float(rf.get("overhang", 0.0) or 0.0)
            rxs = [float(p[0]) for p in bnd_r]
            rys = [float(p[1]) for p in bnd_r]
            # Only slice roofs whose eave footprint actually intersects (straddles) the section cut plane!
            if basis.axis == "x":
                d_lo = (min(rys) - oh_r) - (basis.cut_coord or 0.0)
                d_hi = (max(rys) + oh_r) - (basis.cut_coord or 0.0)
            else:
                d_lo = (min(rxs) - oh_r) - (basis.cut_coord or 0.0)
                d_hi = (max(rxs) + oh_r) - (basis.cut_coord or 0.0)
            if not (d_lo <= 0.05 and d_hi >= -0.05):
                continue
            peak_cut = ((min(rys) + max(rys)) * 0.5) if basis.axis == "x" else ((min(rxs) + max(rxs)) * 0.5)
            roof_basis = ViewBasis(
                name=basis.name,
                title_th=basis.title_th,
                title_en=basis.title_en,
                axis=basis.axis,
                look_sign=basis.look_sign,
                ref_sum=basis.ref_sum,
                cut_coord=peak_cut,
            )
        else:
            roof_basis = basis
        # Outer roofing tile profile layer (offset cleanly on top of tilted purlins)
        rf_specs = ctx.cfg.get("roof_framing_specs") or {}
        raf_spec = str(rf_specs.get("rafter", "C-100x50x20x2.3mm @1.00m"))
        pur_spec = str(rf_specs.get("purlin", "แปสำเร็จรูป/เหล็กกล่อง @0.35m"))
        rh_spec = str(rf_specs.get("ridge_hip", "2C-100x50x20x2.3mm"))
        roof_tile_spec = str(rf_specs.get("roofing_material", f"วัสดุมุงหลังคา ({rf.get('material', 'ROOF_TILE')})"))

        gutter_layer = ctx.layer_map.get("gutter", open_layer)
        slope_callout_pt: Optional[Point2] = None
        tile_callout_pt: Optional[Point2] = None
        gutter_callout_pt: Optional[Point2] = None
        ridge_callout_pt: Optional[Point2] = None
        purlin_callout_pt: Optional[Point2] = None

        for kind, f3 in faces:
            if kind == "fascia":
                continue
            seg = _intersect_3d_poly_with_plane(f3, roof_basis)
            if seg is not None:
                (u0, z0), (u1, z1) = seg
                _track_u(u0)
                _track_u(u1)
                if kind == "slope":
                    dx, dz = u1 - u0, z1 - z0
                    slen = math.hypot(dx, dz)
                    if slen > 0.2:
                        # Normal pointing UPWARD perpendicular to slope
                        nx, nz = -dz / slen, dx / slen
                        if nz < 0:
                            nx, nz = -nx, -nz
                        tile_off = 0.055
                        tu0, tz0 = u0 + nx * tile_off, z0 + nz * tile_off
                        tu1, tz1 = u1 + nx * tile_off, z1 + nz * tile_off
                        draw_double_line_strip(
                            ctx,
                            (tu0 * sc, tz0 * sc),
                            (tu1 * sc, tz1 * sc),
                            width=0.04 * sc,
                            layer=roof_layer,
                            use_wipeout=True,
                            tag=r_tag,
                            ifc_class="IfcRoof",
                        )
                        if tile_callout_pt is None and dx != 0 and abs(dz) > 0.25 and min(z0, z1) <= float(rf.get("elevation", 0.0) or 0.0) + 0.15:
                            mid_t = 0.35
                            tile_callout_pt = ((tu0 + dx * mid_t) * sc, (tz0 + dz * mid_t) * sc)
                            # Gutter box at lower eave end of sloped face only
                            low_u, low_z = (u0, z0) if z0 <= z1 else (u1, z1)
                            dir_out = -1.0 if low_u <= (u0 + u1) * 0.5 else 1.0
                            gx = (low_u + dir_out * 0.06) * sc
                            gz = (low_z - 0.06) * sc
                            gw, gh = 0.14 * sc, 0.14 * sc
                            g_pts = [(gx - gw * 0.5, gz - gh * 0.5), (gx + gw * 0.5, gz - gh * 0.5), (gx + gw * 0.5, gz + gh * 0.5), (gx - gw * 0.5, gz + gh * 0.5)]
                            safe_wipeout(ctx.msp, g_pts, gutter_layer)
                            ctx.msp.add_lwpolyline(g_pts, close=True, dxfattribs={"layer": gutter_layer})
                            gutter_callout_pt = (gx, gz)

        # Pure parametric 3D roof framing sliced against roof_basis (rafters, ridge, king posts, tilted purlins, eave beams)
        rf_members = generate_roof_framing_3d(rf, rafter_spacing=1.00, purlin_spacing=0.70)
        in_plane, cross_hits = slice_roof_framing_with_plane(rf_members, roof_basis, parallel_tol=0.52)
        eave_z_rf = float(rf.get("elevation", 0.0) or 0.0)
        sloped_segs_drawn: List[Tuple[Point2, Point2]] = []
        has_in_plane_rafter = False
        for (u0, z0), (u1, z1), m in in_plane:
            if m.kind == "RAFTER":
                has_in_plane_rafter = True
                if slope_callout_pt is None:
                    slope_callout_pt = (((u0 + u1) * 0.5) * sc, ((z0 + z1) * 0.5) * sc)
            draw_double_line_strip(
                ctx,
                (u0 * sc, z0 * sc),
                (u1 * sc, z1 * sc),
                width=m.depth * sc,
                layer=truss_layer,
                use_wipeout=True,
                tag=m.roof_tag,
                ifc_class="IfcMember",
            )
            if m.kind == "RIDGE" and ridge_callout_pt is None:
                ridge_callout_pt = (((u0 + u1) * 0.5) * sc, ((z0 + z1) * 0.5) * sc)

        # Ensure every sloped cut face displays a continuous sloped rafter (จันทัน) underneath purlins
        if not has_in_plane_rafter:
            for kind, f3 in faces:
                if kind != "slope":
                    continue
                seg = _intersect_3d_poly_with_plane(f3, roof_basis)
                if seg is None:
                    continue
                (u0, z0), (u1, z1) = seg
                if abs(z1 - z0) > 0.25:
                    dx, dz = u1 - u0, z1 - z0
                    slen = math.hypot(dx, dz)
                    if slen > 0.2:
                        nx, nz = dz / slen, -dx / slen
                        if nz > 0:
                            nx, nz = -nx, -nz
                        ru0, rz0 = u0 + nx * 0.06, z0 + nz * 0.06
                        ru1, rz1 = u1 + nx * 0.06, z1 + nz * 0.06
                        draw_double_line_strip(
                            ctx,
                            (ru0 * sc, rz0 * sc),
                            (ru1 * sc, rz1 * sc),
                            width=0.10 * sc,
                            layer=truss_layer,
                            use_wipeout=True,
                            tag=r_tag,
                            ifc_class="IfcMember",
                        )
                        if slope_callout_pt is None:
                            slope_callout_pt = (((ru0 + ru1) * 0.5) * sc, ((rz0 + rz1) * 0.5) * sc)

        for (uc, zc), m in cross_hits:
            if m.kind == "PURLIN":
                # Rotate purlin cross-section to match exact rafter slope angle!
                # Check which side of ridge this purlin sits on for the correct slope sign
                slope_ang = m.pitch_deg
                if basis.axis == "y" and basis.look_sign > 0:
                    slope_ang = -slope_ang
                pts = rotated_rect(uc * sc, zc * sc, m.width * sc, m.depth * sc, slope_ang)
                if purlin_callout_pt is None:
                    purlin_callout_pt = (uc * sc, zc * sc)
            else:
                hw, hd = m.width * 0.5 * sc, m.depth * 0.5 * sc
                pts = [
                    (uc * sc - hw, zc * sc - hd),
                    (uc * sc + hw, zc * sc - hd),
                    (uc * sc + hw, zc * sc + hd),
                    (uc * sc - hw, zc * sc + hd),
                ]
                if m.kind == "RIDGE" and ridge_callout_pt is None:
                    ridge_callout_pt = (uc * sc, zc * sc)
            safe_wipeout(ctx.msp, pts, truss_layer)
            pl = ctx.msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": truss_layer})
            attach_xdata(pl, m.roof_tag, "IfcMember")

        # Clean leader callouts for roof structure, roofing material & gutter (only on highest main roof)
        if ridge_z == max_ridge_z:
            ch_call = ctx.annot_height("dim_text_paper_mm", "dim_text_height", 1.7) * 0.68
            dot_r = 0.045 * sc
            def _roof_callout(target: Optional[Point2], land: Point2, text: str, align_right: bool = False) -> None:
                if target is None:
                    return
                sh_len = (-0.45 if align_right else 0.45) * sc
                sh = (land[0] + sh_len, land[1])
                ctx.msp.add_circle(target, dot_r, dxfattribs={"layer": lbl_layer})
                ctx.msp.add_lwpolyline([target, land, sh], close=False, dxfattribs={"layer": lbl_layer})
                mt = ctx.msp.add_mtext(
                    text,
                    dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "char_height": ch_call, "width": 5.5 * sc},
                )
                mt.set_location((sh[0] + ((-0.10 if align_right else 0.10) * sc), sh[1]), attachment_point=(6 if align_right else 4))

            if ridge_callout_pt is not None:
                _roof_callout(ridge_callout_pt, (ridge_callout_pt[0] + 0.9 * sc, ridge_callout_pt[1] + 0.65 * sc), f"อกไก่: {rh_spec}", False)
            if tile_callout_pt is not None:
                _roof_callout(tile_callout_pt, (tile_callout_pt[0] - 1.2 * sc, tile_callout_pt[1] + 0.95 * sc), roof_tile_spec, True)
            if purlin_callout_pt is not None:
                _roof_callout(purlin_callout_pt, (purlin_callout_pt[0] - 1.5 * sc, purlin_callout_pt[1] + 0.35 * sc), f"แป: {pur_spec}", True)
            if slope_callout_pt is not None:
                _roof_callout(slope_callout_pt, (slope_callout_pt[0] + 1.5 * sc, slope_callout_pt[1] - 0.65 * sc), f"จันทัน: {raf_spec}", False)
            if gutter_callout_pt is not None:
                _roof_callout(gutter_callout_pt, (gutter_callout_pt[0] - 0.9 * sc, gutter_callout_pt[1] - 0.45 * sc), "รางน้ำฝนสำเร็จรูป", True)

    # ------------------------------------------------------------------
    # 3. Room Labels inside Cut Spaces (strictly interior-cut rooms only to avoid adjacent-wall duplicates)
    # ------------------------------------------------------------------
    room_h = ctx.annot_height("room_label_paper_mm", "room_label_height", 1.9) * 0.85
    for sp in ctx.resolved.get("spaces", []) or []:
        bnd = sp.get("boundary") or []
        if len(bnd) < 3:
            continue
        ds = [_plane_signed_dist(float(p[0]), float(p[1]), basis) for p in bnd]
        # Require space polygon to straddle the cut plane strictly (not just share a boundary wall)
        if not (min(ds) < -0.05 and max(ds) > 0.05):
            continue
        intervals = _intersect_poly_with_plane(bnd, basis)
        if not intervals:
            continue
        st_id = str(sp.get("storey", ""))
        base_ev = storey_elevs.get(st_id, 0.0)
        sp_h = float(sp.get("height", 3.0) or 3.0)
        raw_name = str(sp.get("name", sp.get("tag", "Room")))
        clean_name = re.sub(r"\s*\([^)]*\)", "", raw_name).strip() or raw_name
        # Place room labels in the upper wall zone (clear of window center FIX tags at ~1.2-1.6m)
        label_z = base_ev + min(max(sp_h - 0.55, 0.80), max(2.15, sp_h * 0.76))
        for u0, u1 in intervals:
            if u1 - u0 < 0.8:
                continue
            cx = (u0 + u1) * 0.5 * sc
            mt = ctx.msp.add_mtext(
                f"{clean_name}\\P{base_ev:+.2f}m",
                dxfattribs={"layer": lbl_layer, "style": ctx.ts_name, "char_height": room_h, "width": max((u1 - u0) * 0.9 * sc, room_h * 4.0)},
            )
            mt.set_location((cx, label_z * sc), attachment_point=5)
            attach_xdata(mt, sp.get("tag"), "IfcSpace")

    # ------------------------------------------------------------------
    # 4. Ground Line, Datum Levels, Vertical Grids, Height Dims & Title
    # ------------------------------------------------------------------
    gx0, gx1, gy0, gy1 = compute_grid_bounds(ctx.resolved)
    u_min_m = min(u_vals) if u_vals else (gx0 if basis.axis == "x" else gy0)
    u_max_m = max(u_vals) if u_vals else (gx1 if basis.axis == "x" else gy1)

    draw_ground_line(ctx, u_min_m, u_max_m, ground_z_m=0.0)
    draw_datum_levels_and_height_dims(ctx, basis, u_min_m, u_max_m, ridge_z_m=max_ridge_z, lowest_z_m=lowest_z_m)
    draw_view_title(ctx, u_min_m, u_max_m, min(lowest_z_m, 0.0), basis.title_th, basis.title_en)
