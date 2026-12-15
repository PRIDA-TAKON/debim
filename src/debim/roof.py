"""Composite hip roof geometry and framing solver module for debim.

Provides 3D polygon ridge solver for non-convex L-shaped and T-shaped boundary polygons,
intersecting hips (สันตะเข้) and valleys (ตะเข้ราง) solver, multi-level eaves,
dual ridge heights, and structural rafter/purlin take-off synthesis.
"""

import math
import re
from typing import Callable, Dict, List, Optional, Tuple, Any, Union

from debim.schema import IfcRoof, resolve_roof_overhang


def _calc_polygon_3d(pts: List[Tuple[float, float, float]]) -> Tuple[float, Tuple[float, float, float]]:
    """Calculates 3D surface area and normal vector for a planar polygon in 3D."""
    n = len(pts)
    if n < 3:
        return 0.0, (0.0, 0.0, 1.0)
    nx = 0.0
    ny = 0.0
    nz = 0.0
    for i in range(n):
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        nx += (p1[1] * p2[2] - p1[2] * p2[1])
        ny += (p1[2] * p2[0] - p1[0] * p2[2])
        nz += (p1[0] * p2[1] - p1[1] * p2[0])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    area = 0.5 * length
    if length > 1e-9:
        normal = (nx / length, ny / length, nz / length)
    else:
        normal = (0.0, 0.0, 1.0)
    return area, normal


def _offset_l_shape_2d(
    poly: List[Tuple[float, float]],
    offset: Union[float, Tuple[float, float, float, float]],
) -> List[Tuple[float, float]]:
    """Offsets a 2D simple polygon (L-shape, T-shape, etc.) outwards.

    ``offset`` may be a uniform scalar or ``(left/-X, right/+X, front/-Y, rear/+Y)``.
    Preserves vertex order and handles convex vs. re-entrant (concave) corners correctly.
    """
    n = len(poly)
    if isinstance(offset, tuple):
        oh_left, oh_right, oh_front, oh_rear = offset
        all_zero = max(abs(oh_left), abs(oh_right), abs(oh_front), abs(oh_rear)) < 1e-6
    else:
        oh_left = oh_right = oh_front = oh_rear = float(offset)
        all_zero = abs(oh_left) < 1e-6
    if n < 3 or all_zero:
        return list(poly)

    # Determine winding order (positive area = CCW)
    signed_area = 0.0
    for i in range(n):
        p1 = poly[i]
        p2 = poly[(i + 1) % n]
        signed_area += (p1[0] * p2[1] - p2[0] * p1[1])
    is_ccw = signed_area > 0

    offset_lines = []
    for i in range(n):
        p1 = poly[i]
        p2 = poly[(i + 1) % n]
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length < 1e-9:
            nx, ny = 0.0, 0.0
        else:
            if is_ccw:
                # Normal pointing right/outward for CCW
                nx, ny = dy / length, -dx / length
            else:
                # Normal pointing left/outward for CW
                nx, ny = -dy / length, dx / length

        if abs(nx) >= abs(ny):
            edge_offset = oh_right if nx > 0 else oh_left
        else:
            edge_offset = oh_rear if ny > 0 else oh_front

        line_p1 = (p1[0] + nx * edge_offset, p1[1] + ny * edge_offset)
        line_p2 = (p2[0] + nx * edge_offset, p2[1] + ny * edge_offset)
        offset_lines.append((line_p1, line_p2))

    # Intersect adjacent offset lines to find new vertices
    new_poly = []
    for i in range(n):
        l1 = offset_lines[(i - 1) % n]
        l2 = offset_lines[i]

        (x1, y1), (x2, y2) = l1
        (x3, y3), (x4, y4) = l2

        denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(denom) < 1e-9:
            new_poly.append(l2[0])
        else:
            ix = ((x1 * y2 - y1 * x2) * (x3 - x4) - (x1 - x2) * (x3 * y4 - y3 * x4)) / denom
            iy = ((x1 * y2 - y1 * x2) * (y3 - y4) - (y1 - y2) * (x3 * y4 - y3 * x4)) / denom
            new_poly.append((ix, iy))

    return new_poly


def _resolve_axis_expr(expr: str, axes: Dict[str, float], axis_label: str) -> float:
    """Resolve a grid name, float literal, or inline arithmetic expression against axes."""
    s = str(expr).strip()
    if s in axes:
        return float(axes[s])
    try:
        return float(s)
    except ValueError:
        pass
    tokens = re.findall(r"[^\s\+\-\*\/\(\)]+|[\+\-\*\/\(\)]", s)
    if tokens:
        has_grid = False
        replaced = []
        for token in tokens:
            if token in axes:
                has_grid = True
                replaced.append(f"({float(axes[token])})")
            else:
                replaced.append(token)
        if has_grid:
            math_str = " ".join(replaced)
            if re.match(r"^[0-9\.\+\-\*\/\(\)\s]+$", math_str):
                return float(eval(math_str, {"__builtins__": None}, {}))
    raise KeyError(f"Grid {axis_label} axis '{s}' not found in axes.")


def solve_composite_hip_roof(
    roof: IfcRoof,
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    storey_elevation: float,
    grid_xy_resolver: Optional[Callable[[Tuple[str, str]], Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Solves geometry, 3D hip/valley intersections, sloped planes, and framing take-off

    for non-convex concave composite roofs (L-shaped, T-shaped boundaries).
    """
    from debim.resolver import ResolvedRoofPlane, ResolvedRoofRidge, ResolvedRoofFramingMember

    # 1. Base coordinates & parameters
    boundary_pts = []
    for pt in roof.placement.boundary:
        if grid_xy_resolver is not None:
            boundary_pts.append(grid_xy_resolver(pt))
        else:
            gx, gy = pt
            boundary_pts.append((
                _resolve_axis_expr(str(gx), axes_x, "X"),
                _resolve_axis_expr(str(gy), axes_y, "Y"),
            ))

    z0 = storey_elevation + roof.placement.offset_z
    pitch = roof.pitch_deg if roof.pitch_deg is not None else (roof.covering.pitch if roof.covering else 30.0)
    pitch_rad = math.radians(pitch)
    oh_left, oh_right, oh_front, oh_rear = resolve_roof_overhang(roof.placement.overhang)

    # Outward eave overhang offset
    eave_poly_2d = _offset_l_shape_2d(boundary_pts, (oh_left, oh_right, oh_front, oh_rear))

    # Eaves levels mapping or single porch eave level
    porch_eave_dz = roof.placement.porch_eaves_level or 0.0
    eaves_levels = roof.placement.eaves_levels or {}

    # Assign 3D elevations to footprint polygon
    footprint_polygon_3d: List[Tuple[float, float, float]] = []
    for idx, (x, y) in enumerate(eave_poly_2d):
        key = f"P{idx+1}"
        e_z = z0 + eaves_levels.get(key, eaves_levels.get(str(idx), 0.0))
        footprint_polygon_3d.append((x, y, e_z))

    # 2. Decompose boundary into Main Wing and Stem / Porch Wing
    xs = [p[0] for p in boundary_pts]
    ys = [p[1] for p in boundary_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    n_pts = len(boundary_pts)
    signed_area = sum(
        boundary_pts[k][0] * boundary_pts[(k + 1) % n_pts][1] - boundary_pts[(k + 1) % n_pts][0] * boundary_pts[k][1]
        for k in range(n_pts)
    )

    reentrant_indices = []
    convex_indices = []

    for i in range(n_pts):
        p_prev = boundary_pts[(i - 1) % n_pts]
        p_curr = boundary_pts[i]
        p_next = boundary_pts[(i + 1) % n_pts]

        v1 = (p_curr[0] - p_prev[0], p_curr[1] - p_prev[1])
        v2 = (p_next[0] - p_curr[0], p_next[1] - p_curr[1])
        cross = v1[0] * v2[1] - v1[1] * v2[0]

        if (signed_area > 0 and cross < -1e-4) or (signed_area < 0 and cross > 1e-4):
            reentrant_indices.append(i)
        else:
            convex_indices.append(i)

    if not reentrant_indices:
        reentrant_indices = [0]

    # Handle L-shape (1 re-entrant) vs T-shape (2 re-entrants) or fallback
    if len(reentrant_indices) == 1:
        reentrant_idx = reentrant_indices[0]
        re_corner_2d = boundary_pts[reentrant_idx]
        rx, ry = re_corner_2d

        if rx in (min_x, max_x):
            main_x0, main_x1 = min_x, max_x
            if ry > (min_y + max_y) / 2.0:
                main_y0, main_y1 = min_y, ry
                porch_y0, porch_y1 = ry, max_y
            else:
                main_y0, main_y1 = ry, max_y
                porch_y0, porch_y1 = min_y, ry
            porch_x0 = min_x if abs(rx - max_x) < 1e-3 else rx
            porch_x1 = rx if abs(rx - max_x) < 1e-3 else max_x
        else:
            main_y0, main_y1 = min_y, max_y
            if rx > (min_x + max_x) / 2.0:
                main_x0, main_x1 = min_x, rx
                porch_x0, porch_x1 = rx, max_x
            else:
                main_x0, main_x1 = rx, max_x
                porch_x0, porch_x1 = min_x, rx
            porch_y0 = min_y if abs(ry - max_y) < 1e-3 else ry
            porch_y1 = ry if abs(ry - max_y) < 1e-3 else max_y
    else:
        # T-Shape or multi-concave wing decomposition
        r0 = boundary_pts[reentrant_indices[0]]
        r1 = boundary_pts[reentrant_indices[1]]

        if abs(r0[1] - r1[1]) < 1e-3:
            # Stem extends in Y
            stem_x0, stem_x1 = min(r0[0], r1[0]), max(r0[0], r1[0])
            main_x0, main_x1 = min_x, max_x

            # Check stem direction
            stem_pts_y = [p[1] for idx, p in enumerate(boundary_pts) if idx not in (reentrant_indices[0], reentrant_indices[1]) and stem_x0 <= p[0] <= stem_x1]
            avg_stem_y = sum(stem_pts_y) / max(1, len(stem_pts_y)) if stem_pts_y else r0[1]

            if avg_stem_y > r0[1]:
                main_y0, main_y1 = min_y, r0[1]
                porch_y0, porch_y1 = r0[1], max_y
            else:
                main_y0, main_y1 = r0[1], max_y
                porch_y0, porch_y1 = min_y, r0[1]
            porch_x0, porch_x1 = stem_x0, stem_x1
        else:
            # Stem extends in X
            stem_y0, stem_y1 = min(r0[1], r1[1]), max(r0[1], r1[1])
            main_y0, main_y1 = min_y, max_y

            stem_pts_x = [p[0] for idx, p in enumerate(boundary_pts) if idx not in (reentrant_indices[0], reentrant_indices[1]) and stem_y0 <= p[1] <= stem_y1]
            avg_stem_x = sum(stem_pts_x) / max(1, len(stem_pts_x)) if stem_pts_x else r0[0]

            if avg_stem_x > r0[0]:
                main_x0, main_x1 = min_x, r0[0]
                porch_x0, porch_x1 = r0[0], max_x
            else:
                main_x0, main_x1 = r0[0], max_x
                porch_x0, porch_x1 = min_x, r0[0]
            porch_y0, porch_y1 = stem_y0, stem_y1

    # Overhang extended wing bounding boxes
    m_x0, m_x1 = main_x0 - oh_left, main_x1 + oh_right
    m_y0, m_y1 = main_y0 - oh_front, main_y1 + oh_rear
    p_x0, p_x1 = porch_x0 - oh_left, porch_x1 + oh_right
    p_y0, p_y1 = porch_y0 - oh_front, porch_y1 + oh_rear

    # 3. Ridge Heights & Elevations
    m_width = (m_x1 - m_x0) if (m_x1 - m_x0) < (m_y1 - m_y0) else (m_y1 - m_y0)
    p_width = (p_x1 - p_x0) if (p_x1 - p_x0) < (p_y1 - p_y0) else (p_y1 - p_y0)

    z_eave_main = z0
    z_eave_porch = z0 + porch_eave_dz

    if roof.placement.main_ridge_height is not None:
        zr_main = z0 + roof.placement.main_ridge_height
    else:
        zr_main = z_eave_main + (m_width / 2.0) * math.tan(pitch_rad)

    if roof.placement.porch_ridge_height is not None:
        zr_porch = z0 + roof.placement.porch_ridge_height
    else:
        zr_porch = z_eave_porch + (p_width / 2.0) * math.tan(pitch_rad)

    eaves_elevation = min(z_eave_main, z_eave_porch)
    ridge_elevation = max(zr_main, zr_porch)

    planes: List[ResolvedRoofPlane] = []
    ridges: List[ResolvedRoofRidge] = []
    framing_members: List[ResolvedRoofFramingMember] = []

    # 4. Construct 3D Ridge, Valley, and Hip Lines
    if (m_x1 - m_x0) >= (m_y1 - m_y0):
        # Main ridge along X
        y_m_mid = (m_y0 + m_y1) / 2.0
        mr_start = (m_x0 + m_width / 2.0, y_m_mid, zr_main)
        mr_end = (m_x1 - m_width / 2.0, y_m_mid, zr_main)

        # Porch extends in Y
        mid_x = (p_x0 + p_x1) / 2.0
        v_top_x = mid_x
        v_top_y = y_m_mid
        if p_y0 < (m_y0 + m_y1) / 2.0:
            pr_start = (mid_x, p_y0 + p_width / 2.0, zr_porch)
        else:
            pr_start = (mid_x, p_y1 - p_width / 2.0, zr_porch)
    else:
        # Main ridge along Y
        x_m_mid = (m_x0 + m_x1) / 2.0
        mr_start = (x_m_mid, m_y0 + m_width / 2.0, zr_main)
        mr_end = (x_m_mid, m_y1 - m_width / 2.0, zr_main)

        # Porch extends in X
        mid_y = (p_y0 + p_y1) / 2.0
        v_top_x = x_m_mid
        v_top_y = mid_y
        if p_x0 < (m_x0 + m_x1) / 2.0:
            pr_start = (p_x0 + p_width / 2.0, mid_y, zr_porch)
        else:
            pr_start = (p_x1 - p_width / 2.0, mid_y, zr_porch)

    v_top_3d = (v_top_x, v_top_y, zr_porch)

    m_ridge_len = math.dist(mr_start, mr_end)
    if m_ridge_len > 0.01:
        ridges.append(ResolvedRoofRidge(
            tag=f"{roof.tag}-MainRidge",
            start_point=mr_start,
            end_point=mr_end,
            length=m_ridge_len,
            ridge_type="RIDGE",
        ))

    # Porch Ridge
    p_ridge_len = math.dist(pr_start, v_top_3d)
    if p_ridge_len > 0.01:
        ridges.append(ResolvedRoofRidge(
            tag=f"{roof.tag}-PorchRidge",
            start_point=pr_start,
            end_point=v_top_3d,
            length=p_ridge_len,
            ridge_type="RIDGE",
        ))

    # Valleys at re-entrant corners
    for v_i, r_idx in enumerate(reentrant_indices):
        re_eave_2d = eave_poly_2d[r_idx]
        re_eave_3d = (re_eave_2d[0], re_eave_2d[1], z_eave_main)
        v_len = math.dist(re_eave_3d, v_top_3d)
        ridges.append(ResolvedRoofRidge(
            tag=f"{roof.tag}-Valley-{v_i+1}",
            start_point=re_eave_3d,
            end_point=v_top_3d,
            length=v_len,
            ridge_type="VALLEY",
        ))

    # Secondary valley if porch ridge height is lower than main ridge height
    if zr_porch < zr_main - 0.01:
        # Find point on main ridge closest to v_top_3d
        v2_end = (v_top_x, v_top_y, zr_main)
        v2_len = math.dist(v_top_3d, v2_end)
        ridges.append(ResolvedRoofRidge(
            tag=f"{roof.tag}-Valley-Secondary",
            start_point=v_top_3d,
            end_point=v2_end,
            length=v2_len,
            ridge_type="VALLEY",
        ))

    # Hips (สันตะเข้) from all convex corners
    corner_top_points: Dict[int, Tuple[float, float, float]] = {}
    candidate_ridge_pts = [mr_start, mr_end, pr_start]

    for idx in range(n_pts):
        pt3d = footprint_polygon_3d[idx]
        if idx in reentrant_indices:
            corner_top_points[idx] = v_top_3d
        else:
            best_r = min(candidate_ridge_pts, key=lambda rp: math.dist(pt3d, rp))
            corner_top_points[idx] = best_r
            h_len = math.dist(pt3d, best_r)
            ridges.append(ResolvedRoofRidge(
                tag=f"{roof.tag}-Hip-C{idx+1}",
                start_point=pt3d,
                end_point=best_r,
                length=h_len,
                ridge_type="HIP",
            ))

    # Eaves perimeter ridges
    n_fp = len(footprint_polygon_3d)
    for i in range(n_fp):
        e_s = footprint_polygon_3d[i]
        e_e = footprint_polygon_3d[(i + 1) % n_fp]
        ridges.append(ResolvedRoofRidge(
            tag=f"{roof.tag}-Eave-{i+1}",
            start_point=e_s,
            end_point=e_e,
            length=math.dist(e_s, e_e),
            ridge_type="EAVE",
        ))

    # 5. Roof Planes (Sloped Facets)
    for i in range(n_fp):
        e_s = footprint_polygon_3d[i]
        e_e = footprint_polygon_3d[(i + 1) % n_fp]
        r_s = corner_top_points[i]
        r_e = corner_top_points[(i + 1) % n_fp]

        if r_s == r_e:
            facet_poly = [e_s, e_e, r_s]
        else:
            facet_poly = [e_s, e_e, r_e, r_s]

        area, normal = _calc_polygon_3d(facet_poly)
        planes.append(ResolvedRoofPlane(
            tag=f"{roof.tag}-Slope-{i+1}",
            polygon=facet_poly,
            area=area,
            slope_degrees=pitch,
            normal=normal,
        ))

    # 6. Roof Framing Synthesis
    f_mat = roof.framing.material if roof.framing else "STEEL_SS400"
    profiles_dict = roof.framing.profiles if (roof.framing and roof.framing.profiles and isinstance(roof.framing.profiles, dict)) else {}
    raf_prof = profiles_dict.get("rafter", "C100x50x20x3.2")
    pur_prof = profiles_dict.get("purlin", "C75x45x15x2.3")
    ridge_prof = profiles_dict.get("ridge", "2C150x50x20x3.2")
    hip_prof = profiles_dict.get("hip", "2C150x50x20x3.2")
    valley_prof = profiles_dict.get("valley", "2C150x50x20x3.2")
    wp_prof = profiles_dict.get("wall_plate", "C150x50x20x3.2")

    # Wall Plates (อะเส)
    for i in range(n_fp):
        e_s = footprint_polygon_3d[i]
        e_e = footprint_polygon_3d[(i + 1) % n_fp]
        framing_members.append(ResolvedRoofFramingMember(
            tag=f"{roof.tag}-WallPlate-{i+1}",
            member_type="WALL_PLATE",
            name_th="อะเส (Wall Plate)",
            start_point=e_s,
            end_point=e_e,
            length=math.dist(e_s, e_e),
            color="#3B82F6",
            material=f_mat,
            profile=wp_prof,
        ))

    # Ridge Beams, Hip Rafters, Valley Rafters, King Posts, Tie Beams
    for r in ridges:
        if r.ridge_type == "RIDGE":
            framing_members.append(ResolvedRoofFramingMember(
                tag=f"{r.tag}-Beam",
                member_type="RIDGE_BEAM",
                name_th="อกไก่ (Ridge Beam)",
                start_point=r.start_point,
                end_point=r.end_point,
                length=r.length,
                color="#EF4444",
                material=f_mat,
                profile=ridge_prof,
            ))
            # King Post at start point
            framing_members.append(ResolvedRoofFramingMember(
                tag=f"{r.tag}-KingPost-1",
                member_type="KING_POST",
                name_th="เสาดั้ง (King Post)",
                start_point=(r.start_point[0], r.start_point[1], z0),
                end_point=r.start_point,
                length=max(0.1, r.start_point[2] - z0),
                color="#A855F7",
                material=f_mat,
                profile="2C100x50x20x3.2",
            ))
            if r.length > 0.01:
                framing_members.append(ResolvedRoofFramingMember(
                    tag=f"{r.tag}-KingPost-2",
                    member_type="KING_POST",
                    name_th="เสาดั้ง (King Post)",
                    start_point=(r.end_point[0], r.end_point[1], z0),
                    end_point=r.end_point,
                    length=max(0.1, r.end_point[2] - z0),
                    color="#A855F7",
                    material=f_mat,
                    profile="2C100x50x20x3.2",
                ))
                framing_members.append(ResolvedRoofFramingMember(
                    tag=f"{r.tag}-TieBeam",
                    member_type="TIE_BEAM",
                    name_th="ขื่อ (Tie Beam)",
                    start_point=(r.start_point[0], r.start_point[1], z0),
                    end_point=(r.end_point[0], r.end_point[1], z0),
                    length=r.length,
                    color="#6366F1",
                    material=f_mat,
                    profile="2C125x50x20x3.2",
                ))
        elif r.ridge_type == "HIP":
            framing_members.append(ResolvedRoofFramingMember(
                tag=r.tag.replace("Roof", "HipRafter"),
                member_type="HIP_RAFTER",
                name_th="ตะเข้สัน (Hip Rafter)",
                start_point=r.start_point,
                end_point=r.end_point,
                length=r.length,
                color="#F59E0B",
                material=f_mat,
                profile=hip_prof,
            ))
        elif r.ridge_type == "VALLEY":
            framing_members.append(ResolvedRoofFramingMember(
                tag=r.tag.replace("Roof", "ValleyRafter"),
                member_type="VALLEY_RAFTER",
                name_th="ตะเข้ราง (Valley Rafter)",
                start_point=r.start_point,
                end_point=r.end_point,
                length=r.length,
                color="#10B981",
                material=f_mat,
                profile=valley_prof,
            ))

    # Common & Jack Rafters along sloped planes
    r_spacing = roof.framing.rafter_spacing if (roof.framing and roof.framing.rafter_spacing) else (roof.framing.spacing if roof.framing else 1.0)
    raf_idx = 1
    for plane in planes:
        poly = plane.polygon
        poly_xs = [p[0] for p in poly]
        poly_ys = [p[1] for p in poly]
        min_px, max_px = min(poly_xs), max(poly_xs)
        min_py, max_py = min(poly_ys), max(poly_ys)

        nx, ny, nz = plane.normal
        if abs(nx) > abs(ny):
            y_curr = min_py + r_spacing
            while y_curr < max_py - 0.2:
                x_pts = []
                n_p = len(poly)
                for i in range(n_p):
                    p_a = poly[i]
                    p_b = poly[(i + 1) % n_p]
                    if (p_a[1] <= y_curr <= p_b[1]) or (p_b[1] <= y_curr <= p_a[1]):
                        if abs(p_b[1] - p_a[1]) > 1e-4:
                            t = (y_curr - p_a[1]) / (p_b[1] - p_a[1])
                            ix = p_a[0] + t * (p_b[0] - p_a[0])
                            iz = p_a[2] + t * (p_b[2] - p_a[2])
                            x_pts.append((ix, y_curr, iz))
                if len(x_pts) >= 2:
                    x_pts.sort(key=lambda p: p[0])
                    p_start = x_pts[0]
                    p_end = x_pts[-1]
                    l_raf = math.dist(p_start, p_end)
                    if l_raf > 0.3:
                        framing_members.append(ResolvedRoofFramingMember(
                            tag=f"{roof.tag}-Rafter-{raf_idx}",
                            member_type="COMMON_RAFTER" if l_raf > (m_width / 2.0 / math.cos(pitch_rad) - 0.5) else "JACK_RAFTER",
                            name_th="จันทัน (Rafter)",
                            start_point=p_start,
                            end_point=p_end,
                            length=l_raf,
                            color="#10B981",
                            material=f_mat,
                            profile=raf_prof,
                        ))
                        raf_idx += 1
                y_curr += r_spacing
        else:
            x_curr = min_px + r_spacing
            while x_curr < max_px - 0.2:
                y_pts = []
                n_p = len(poly)
                for i in range(n_p):
                    p_a = poly[i]
                    p_b = poly[(i + 1) % n_p]
                    if (p_a[0] <= x_curr <= p_b[0]) or (p_b[0] <= x_curr <= p_a[0]):
                        if abs(p_b[0] - p_a[0]) > 1e-4:
                            t = (x_curr - p_a[0]) / (p_b[0] - p_a[0])
                            iy = p_a[1] + t * (p_b[1] - p_a[1])
                            iz = p_a[2] + t * (p_b[2] - p_a[2])
                            y_pts.append((x_curr, iy, iz))
                if len(y_pts) >= 2:
                    y_pts.sort(key=lambda p: p[1])
                    p_start = y_pts[0]
                    p_end = y_pts[-1]
                    l_raf = math.dist(p_start, p_end)
                    if l_raf > 0.3:
                        framing_members.append(ResolvedRoofFramingMember(
                            tag=f"{roof.tag}-Rafter-{raf_idx}",
                            member_type="COMMON_RAFTER" if l_raf > (m_width / 2.0 / math.cos(pitch_rad) - 0.5) else "JACK_RAFTER",
                            name_th="จันทัน (Rafter)",
                            start_point=p_start,
                            end_point=p_end,
                            length=l_raf,
                            color="#10B981",
                            material=f_mat,
                            profile=raf_prof,
                        ))
                        raf_idx += 1
                x_curr += r_spacing

    # Purlins (แป)
    p_spacing = roof.framing.purlin_spacing if (roof.framing and roof.framing.purlin_spacing) else 0.32
    pur_idx = 1
    for plane in planes:
        poly = plane.polygon
        poly_zs = [p[2] for p in poly]
        min_pz, max_pz = min(poly_zs), max(poly_zs)
        z_curr = min_pz + p_spacing * math.sin(pitch_rad)
        while z_curr < max_pz - 0.05:
            pur_pts = []
            n_p = len(poly)
            for i in range(n_p):
                p_a = poly[i]
                p_b = poly[(i + 1) % n_p]
                if (p_a[2] <= z_curr <= p_b[2]) or (p_b[2] <= z_curr <= p_a[2]):
                    if abs(p_b[2] - p_a[2]) > 1e-4:
                        t = (z_curr - p_a[2]) / (p_b[2] - p_a[2])
                        ix = p_a[0] + t * (p_b[0] - p_a[0])
                        iy = p_a[1] + t * (p_b[1] - p_a[1])
                        pur_pts.append((ix, iy, z_curr))
            if len(pur_pts) >= 2:
                pur_pts.sort(key=lambda p: (p[0], p[1]))
                p_s = pur_pts[0]
                p_e = pur_pts[-1]
                l_pur = math.dist(p_s, p_e)
                if l_pur > 0.3:
                    framing_members.append(ResolvedRoofFramingMember(
                        tag=f"{roof.tag}-Purlin-{pur_idx}",
                        member_type="PURLIN",
                        name_th="แป (Purlin)",
                        start_point=p_s,
                        end_point=p_e,
                        length=l_pur,
                        color="#EAB308",
                        material=f_mat,
                        profile=pur_prof,
                    ))
                    pur_idx += 1
            z_curr += p_spacing * math.sin(pitch_rad)

    # Calculate footprint area via Shoelace formula
    fp_area = 0.5 * abs(sum(eave_poly_2d[i][0] * eave_poly_2d[(i+1)%n_fp][1] - eave_poly_2d[(i+1)%n_fp][0] * eave_poly_2d[i][1] for i in range(n_fp)))
    tot_sloped_area = sum(p.area for p in planes)
    tot_ridge_len = sum(r.length for r in ridges if r.ridge_type == "RIDGE")
    tot_hip_len = sum(r.length for r in ridges if r.ridge_type == "HIP")
    tot_valley_len = sum(r.length for r in ridges if r.ridge_type == "VALLEY")
    tot_eaves_len = sum(r.length for r in ridges if r.ridge_type == "EAVE")

    steel_rate = roof.framing.steel_weight_per_sqm if roof.framing else 18.0
    tot_steel = fp_area * steel_rate

    target_type = str(roof.roof_type).upper()
    if target_type not in ("L_SHAPE", "L_SHAPE_HIP", "T_SHAPE", "T_SHAPE_HIP"):
        target_type = "L_SHAPE_HIP" if n_pts <= 6 else "T_SHAPE_HIP"

    return {
        "roof_type": target_type,
        "pitch": pitch,
        "eaves_elevation": eaves_elevation,
        "ridge_elevation": ridge_elevation,
        "footprint_polygon": footprint_polygon_3d,
        "planes": planes,
        "ridges": ridges,
        "framing_members": framing_members,
        "total_footprint_area": fp_area,
        "total_sloped_area": tot_sloped_area,
        "total_ridge_length": tot_ridge_len,
        "total_hip_length": tot_hip_len,
        "total_valley_length": tot_valley_len,
        "total_eaves_length": tot_eaves_len,
        "total_steel_weight": tot_steel,
    }


solve_l_shape_roof = solve_composite_hip_roof
