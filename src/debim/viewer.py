"""
Lightweight 3D Web Viewer generator and local HTTP preview server for debim.
"""

import json
import math
import os
import re
import subprocess
import sys
import tempfile
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import webbrowser
import yaml

from debim.resolver import (
    ResolvedDoor,
    ResolvedManifest,
    ResolvedRevolvedArea,
    ResolvedSweptDisk,
    ResolvedWindow,
    resolve_manifest,
)
from debim.schema import ProjectManifest, load_manifest


def parse_framing_profile(profile: Optional[str], length: float) -> Dict[str, Any]:
    """Parse roof framing member profile string into viewer 3D profile dimensions."""
    if not profile:
        return {
            "shape": "USHAPE",
            "depth": 0.15,
            "width": 0.05,
            "flange_width": 0.05,
            "web_thickness": 0.0032,
            "flange_thickness": 0.0032,
            "length": length,
        }

    s = profile.strip().upper().replace(" ", "")
    is_double = s.startswith("2")
    if is_double:
        s = re.sub(r"^2[-_]?", "", s)
    s = s.replace("-", "")

    # C or U profile e.g. C150X50X20X3.2 or 2C150X50X20X3.2
    m = re.match(r"^[CU]?([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        d, bf, lip, t = map(float, m.groups())
        f_w = (bf * 2.0 if is_double else bf) / 1000.0
        return {
            "shape": "ISHAPE" if is_double else "USHAPE",
            "depth": d / 1000.0,
            "width": f_w,
            "flange_width": f_w,
            "web_thickness": t / 1000.0,
            "flange_thickness": t / 1000.0,
            "length": length,
        }

    # 3 params e.g. SHS50X50X2.3 or RHS100X50X3.2 or L50X50X4 or C150X50X3.2
    m = re.match(r"^(?:SHS|RHS|BOX|L|C|U)?([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        p1, p2, t = map(float, m.groups())
        if "L" in s[:2]:
            shape = "LSHAPE"
        elif any(k in s[:4] for k in ("SHS", "RHS", "BOX")):
            shape = "RHS"
        elif "C" in s[:2] or "U" in s[:2]:
            shape = "ISHAPE" if is_double else "USHAPE"
        else:
            shape = "RHS"

        w = (p2 * 2.0 if is_double else p2) / 1000.0
        return {
            "shape": shape,
            "depth": p1 / 1000.0,
            "width": w,
            "flange_width": w,
            "thickness": t / 1000.0,
            "wall_thickness": t / 1000.0,
            "web_thickness": t / 1000.0,
            "flange_thickness": t / 1000.0,
            "length": length,
        }

    return {
        "shape": "ISHAPE" if is_double else "USHAPE",
        "depth": 0.15,
        "width": 0.10 if is_double else 0.05,
        "flange_width": 0.10 if is_double else 0.05,
        "web_thickness": 0.0032,
        "flange_thickness": 0.0032,
        "length": length,
    }


def extract_profile_viewer_dim(prof: Any, length_or_height: float, is_column: bool = True) -> Dict[str, Any]:
    shape = getattr(prof, "shape", "BOX")
    len_key = "height" if is_column else "length"
    dim: Dict[str, Any] = {
        "shape": shape,
        len_key: length_or_height,
        "width": getattr(prof, "width", 0.3),
        "depth": getattr(prof, "depth", 0.3),
    }
    if shape == "CIRCULAR":
        dim["radius"] = prof.radius
        dim["diameter"] = prof.diameter
    elif shape == "ELLIPSE":
        dim["semi_major_axis"] = prof.semi_major_axis
        dim["semi_minor_axis"] = prof.semi_minor_axis
    elif shape in ("ISHAPE", "I", "H"):
        dim["overall_width"] = prof.overall_width
        dim["overall_depth"] = prof.overall_depth
        dim["web_thickness"] = prof.web_thickness
        dim["flange_thickness"] = prof.flange_thickness
        dim["width"] = prof.overall_width
        dim["depth"] = prof.overall_depth
    elif shape in ("LSHAPE", "L"):
        dim["width"] = prof.width
        dim["depth"] = prof.depth
        dim["thickness"] = prof.thickness
    elif shape in ("USHAPE", "U", "CSHAPE", "C"):
        dim["flange_width"] = prof.flange_width
        dim["depth"] = prof.depth
        dim["web_thickness"] = prof.web_thickness
        dim["flange_thickness"] = prof.flange_thickness
        dim["width"] = prof.flange_width
    elif shape in ("TSHAPE", "T"):
        dim["flange_width"] = prof.flange_width
        dim["depth"] = prof.depth
        dim["web_thickness"] = prof.web_thickness
        dim["flange_thickness"] = prof.flange_thickness
        dim["width"] = prof.flange_width
    elif shape in ("RHS", "RECTANGLE_HOLLOW", "BOX_HOLLOW"):
        dim["width"] = prof.width
        dim["depth"] = prof.depth
        dim["wall_thickness"] = prof.wall_thickness
    elif shape in ("CHS", "CIRCLE_HOLLOW", "PIPE_HOLLOW"):
        dim["radius"] = prof.radius
        dim["diameter"] = prof.diameter
        dim["wall_thickness"] = prof.wall_thickness
        dim["width"] = prof.diameter
        dim["depth"] = prof.diameter
    elif shape in ("ARBITRARY", "ARBITRARY_CLOSED", "POLYGON", "ARBITRARY_WITH_VOIDS"):
        dim["points"] = getattr(prof, "outer_curve", None) or getattr(prof, "points", None) or []
        dim["voids"] = getattr(prof, "inner_curves", None) or getattr(prof, "voids", None) or []
        dim["width"] = getattr(prof, "width", 0.3)
        dim["depth"] = getattr(prof, "depth", 0.3)
    return dim


def _is_concrete_stair(material: Optional[str]) -> bool:
    """Return True if the stair material represents cast-in-place or precast concrete."""
    if not material:
        return True
    m = material.strip().upper()
    if any(kw in m for kw in (
        "STEEL", "SS400", "SM400", "A36", "METAL", "IRON", "ALUM",
        "WOOD", "TIMBER", "TEAK", "OAK", "PINE", "PLYWOOD", "BAMBOO",
    )):
        return False
    return (
        any(kw in m for kw in ("CONC", "RC", "CEMENT", "PRECAST"))
        or m.startswith("MAT_CONC")
        or bool(re.match(r"^C\d{2}$", m))
    )


def _build_monolithic_concrete_flight_mesh(flight: Any) -> Optional[Tuple[List[List[float]], List[List[int]]]]:
    """Build a watertight 3D triangulated mesh combining steps and sloped waist slab."""
    steps = getattr(flight, "steps", None) or []
    n_risers = int(getattr(flight, "n_risers", 0) or len(steps))
    if n_risers <= 0 or not steps:
        return None

    w = float(getattr(flight, "width", 1.0) or 1.0)
    waist_t = float(getattr(flight, "waist_thickness", 0.12) or 0.12)
    tread = float(getattr(flight, "tread", 0.25) or 0.25)
    riser = float(getattr(flight, "riser", 0.18) or 0.18)
    if w <= 0 or tread <= 0 or riser <= 0 or waist_t <= 0:
        return None

    p_start = flight.start_point
    p_end = flight.end_point
    dx = p_end[0] - p_start[0]
    dy = p_end[1] - p_start[1]
    horiz = math.hypot(dx, dy)
    if horiz < 1e-6:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = dx / horiz, dy / horiz
    nx, ny = -uy, ux

    # Align transverse center to the resolved steps so it never drifts from start_point conventions
    s0_pos = steps[0].position
    lat_offset = (s0_pos[0] - p_start[0]) * nx + (s0_pos[1] - p_start[1]) * ny
    cx0 = p_start[0] + lat_offset * nx
    cy0 = p_start[1] + lat_offset * ny
    z_start = float(p_start[2])

    run = n_risers * tread
    rise = n_risers * riser
    slope = math.hypot(run, rise)
    z_drop = waist_t * (slope / run)

    def soffit_z(s_val: float) -> float:
        return z_start + s_val * (rise / run) - z_drop

    vertices: List[List[float]] = []
    faces: List[List[int]] = []

    def add_pt(s_val: float, z_val: float, lat: float) -> int:
        vertices.append([
            round(cx0 + s_val * ux + lat * nx, 5),
            round(cy0 + s_val * uy + lat * ny, 5),
            round(z_val, 5),
        ])
        return len(vertices)  # 1-based index for Three.js triangulated_mesh

    def add_quad(v1: int, v2: int, v3: int, v4: int) -> None:
        faces.append([v1, v2, v3])
        faces.append([v1, v3, v4])

    half_w = w / 2.0

    # Bottom toe cap at s = 0 and top head cap at s = run
    b_toe_l = add_pt(0.0, soffit_z(0.0), -half_w)
    b_toe_r = add_pt(0.0, soffit_z(0.0), half_w)
    t_toe_l = add_pt(0.0, z_start + riser, -half_w)
    t_toe_r = add_pt(0.0, z_start + riser, half_w)
    add_quad(b_toe_l, b_toe_r, t_toe_r, t_toe_l)

    b_head_l = add_pt(run, soffit_z(run), -half_w)
    b_head_r = add_pt(run, soffit_z(run), half_w)
    t_head_l = add_pt(run, z_start + rise, -half_w)
    t_head_r = add_pt(run, z_start + rise, half_w)
    add_quad(b_head_r, b_head_l, t_head_l, t_head_r)

    for i in range(n_risers):
        s0 = i * tread
        s1 = (i + 1) * tread
        z0 = z_start + i * riser
        z1 = z_start + (i + 1) * riser
        zs0 = soffit_z(s0)
        zs1 = soffit_z(s1)

        # Left (-half_w) and Right (+half_w) vertices for step i + waist quad below it
        bl0 = add_pt(s0, zs0, -half_w)
        bl1 = add_pt(s1, zs1, -half_w)
        il0 = add_pt(s0, z0, -half_w)
        tl0 = add_pt(s0, z1, -half_w)
        tl1 = add_pt(s1, z1, -half_w)

        br0 = add_pt(s0, zs0, half_w)
        br1 = add_pt(s1, zs1, half_w)
        ir0 = add_pt(s0, z0, half_w)
        tr0 = add_pt(s0, z1, half_w)
        tr1 = add_pt(s1, z1, half_w)

        # Side cheeks (Left & Right)
        faces.append([il0, tl0, tl1])
        add_quad(bl0, il0, tl1, bl1)
        faces.append([ir0, tr1, tr0])
        add_quad(br0, tr1, ir0, br1)

        # Riser face (skip i=0 since toe cap already closes s=0 from zs0 to z_start+riser)
        if i > 0:
            add_quad(il0, ir0, tr0, tl0)

        # Tread face
        add_quad(tl0, tr0, tr1, tl1)

        # Sloped soffit (ท้องบันได) face
        add_quad(bl0, bl1, br1, br0)

    return vertices, faces


def _build_spiral_waist_mesh(stair: Any) -> Optional[Tuple[List[List[float]], List[List[int]]]]:
    """Build a continuous helical waist slab mesh under spiral concrete steps."""
    steps = getattr(stair, "steps", None) or []
    poly_steps = [s for s in steps if getattr(s, "polygon", None) and len(s.polygon) >= 4]
    if len(poly_steps) < 2:
        return None

    waist_t = float(getattr(stair.element, "waist_thickness", 0.12) or 0.12)
    if waist_t <= 0:
        return None

    vertices: List[List[float]] = []
    faces: List[List[int]] = []

    def add_v(pt: Tuple[float, float, float]) -> int:
        vertices.append([round(pt[0], 5), round(pt[1], 5), round(pt[2], 5)])
        return len(vertices)

    def add_quad(v1: int, v2: int, v3: int, v4: int) -> None:
        faces.append([v1, v2, v3])
        faces.append([v1, v3, v4])

    # Polygon order in resolver: [p_in_front, p_out_front, p_out_back, p_in_back]
    for s in poly_steps:
        p0, p1, p2, p3 = s.polygon[0], s.polygon[1], s.polygon[2], s.polygon[3]
        riser = float(getattr(s, "riser", 0.18) or 0.18)
        z_top = float(p0[2])
        z_bot = z_top - riser
        # Approximate perpendicular waist drop using mid-radius chord slope
        mid_front = ((p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0)
        mid_back = ((p3[0] + p2[0]) / 2.0, (p3[1] + p2[1]) / 2.0)
        run_mid = max(0.05, math.hypot(mid_back[0] - mid_front[0], mid_back[1] - mid_front[1]))
        slope_mid = math.hypot(run_mid, riser)
        waist_z = waist_t * (slope_mid / run_mid)

        # Top of waist slab (underside of step wedge) and bottom of waist slab
        ti0 = add_v((p0[0], p0[1], z_bot))
        to0 = add_v((p1[0], p1[1], z_bot))
        to1 = add_v((p2[0], p2[1], z_top))
        ti1 = add_v((p3[0], p3[1], z_top))

        bi0 = add_v((p0[0], p0[1], z_bot - waist_z))
        bo0 = add_v((p1[0], p1[1], z_bot - waist_z))
        bo1 = add_v((p2[0], p2[1], z_top - waist_z))
        bi1 = add_v((p3[0], p3[1], z_top - waist_z))

        add_quad(ti0, to0, to1, ti1)  # top
        add_quad(bi0, bi1, bo1, bo0)  # bottom
        add_quad(ti0, ti1, bi1, bi0)  # inner face
        add_quad(to0, bo0, bo1, to1)  # outer face
        add_quad(ti0, bi0, bo0, to0)  # front cap
        add_quad(ti1, to1, bo1, bi1)  # back cap

    return vertices, faces


def _build_prism_beam_mesh(
    start_corners: List[Tuple[float, float, float]],
    end_corners: List[Tuple[float, float, float]],
) -> Optional[Tuple[List[List[float]], List[List[int]]]]:
    """Build a closed 6-face triangulated mesh from 4 start and 4 end profile corners."""
    if not start_corners or not end_corners or len(start_corners) != 4 or len(end_corners) != 4:
        return None
    vertices = [[round(p[0], 5), round(p[1], 5), round(p[2], 5)] for p in (*start_corners, *end_corners)]
    faces = [
        [1, 3, 2], [1, 4, 3],  # start cap
        [5, 6, 7], [5, 7, 8],  # end cap
        [1, 2, 6], [1, 6, 5],  # side 0-1
        [2, 3, 7], [2, 7, 6],  # side 1-2
        [3, 4, 8], [3, 8, 7],  # side 2-3
        [4, 1, 5], [4, 5, 8],  # side 3-0
    ]
    return vertices, faces


def _resolve_railing_infill(railing_type: str, infill_type: Optional[str]) -> str:
    """Determine 3D railing infill style from explicit infill_type or predefined/railing type."""
    if infill_type:
        return infill_type.strip().upper()
    rt = (railing_type or "").strip().upper()
    if "GLASS" in rt or "BALUSTRADE" in rt:
        return "GLASS"
    if "GUARDRAIL" in rt:
        return "BALUSTER"
    if "CABLE" in rt:
        return "CABLE"
    return "MID_RAIL"


def _emit_railing_elements(
    tag: str,
    posts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]],
    rails: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]],
    height: float,
    railing_type: str,
    layer: str,
    material: Optional[str] = None,
    layout: str = "SINGLE",
    post_asset: Optional[str] = None,
    post_scale: Optional[Tuple[float, float, float]] = None,
    infill_type: Optional[str] = None,
    handrail_profile: Any = None,
) -> List[Dict[str, Any]]:
    """Emit 3D railing elements (posts, custom GLB posts, top rails, joints, and infill)."""
    out: List[Dict[str, Any]] = []
    mat_name = material or "STEEL_SS400"
    post_color = "#1E293B"
    rail_color = "#475569"
    if handrail_profile and getattr(handrail_profile, "shape", "") in ("BOX", "RHS", "RECTANGLE_HOLLOW", "BOX_HOLLOW"):
        rail_shape = "box"
        rail_w = float(getattr(handrail_profile, "width", 0.05) or 0.05)
        rail_d = float(getattr(handrail_profile, "depth", 0.04) or 0.04)
    else:
        rail_shape = "cylinder"
        rail_r = float(getattr(handrail_profile, "radius", 0.022) or 0.022) if handrail_profile else 0.022

    # Compute yaw angle for custom 3D post orientation from first rail segment if available
    default_yaw = 0.0
    if rails:
        dx0 = rails[0][1][0] - rails[0][0][0]
        dy0 = rails[0][1][1] - rails[0][0][1]
        if math.hypot(dx0, dy0) > 1e-6:
            default_yaw = math.atan2(dy0, dx0)

    # 1. Posts (custom 3D GLB/GLTF asset or procedural 3D cylinder + base plate)
    for p_idx, (p_base, p_top) in enumerate(posts):
        post_len = max(0.05, math.dist(p_base, p_top))
        if post_asset:
            post_entry: Dict[str, Any] = {
                "tag": f"{tag}-Post-{p_idx + 1}",
                "class": "IfcRailing",
                "material": mat_name,
                "source": post_asset,
                "position": [p_base[0], p_base[1], p_base[2]],
                "rotation": [0.0, 0.0, default_yaw],
                "dimensions": {"width": 0.05, "depth": 0.05, "height": post_len},
                "color": post_color,
                "layer": f"{layer}/posts",
            }
            if post_scale:
                post_entry["scale"] = list(post_scale)
            out.append(post_entry)
        else:
            out.append({
                "tag": f"{tag}-Post-{p_idx + 1}",
                "class": "IfcRailing",
                "material": mat_name,
                "geometry_type": "cylinder_segment",
                "points": [list(p_base), list(p_top)],
                "radius": 0.020,
                "color": post_color,
                "layer": f"{layer}/posts",
            })
            # Base plate at post foot
            out.append({
                "tag": f"{tag}-BasePlate-{p_idx + 1}",
                "class": "IfcRailing",
                "material": mat_name,
                "position": [p_base[0], p_base[1], p_base[2] + 0.005],
                "rotation": [0.0, 0.0, default_yaw],
                "dimensions": {"width": 0.08, "depth": 0.08, "height": 0.01},
                "color": post_color,
                "layer": f"{layer}/posts",
            })

    # 2. Top Handrails + Corner Joint Spheres + Infill (Mid-rail / Baluster / Glass / Cable)
    infill = _resolve_railing_infill(railing_type, infill_type)
    joint_points = set()

    for r_idx, (r_start, r_end) in enumerate(rails):
        seg_len = math.dist(r_start, r_end)
        if seg_len < 1e-4:
            continue

        rail_elem: Dict[str, Any] = {
            "tag": f"{tag}-Rail-{r_idx + 1}",
            "class": "IfcRailing",
            "material": mat_name,
            "points": [list(r_start), list(r_end)],
            "color": rail_color,
            "layer": f"{layer}/rails",
        }
        if rail_shape == "box":
            rail_elem["geometry_type"] = "box_segment"
            rail_elem["width"] = rail_w
            rail_elem["depth"] = rail_d
        else:
            rail_elem["geometry_type"] = "cylinder_segment"
            rail_elem["radius"] = rail_r
        out.append(rail_elem)

        for pt in (r_start, r_end):
            key = (round(pt[0], 4), round(pt[1], 4), round(pt[2], 4))
            if key not in joint_points:
                joint_points.add(key)
                out.append({
                    "tag": f"{tag}-Joint-{len(joint_points)}",
                    "class": "IfcRailing",
                    "material": mat_name,
                    "geometry_type": "sphere",
                    "position": list(pt),
                    "radius": 0.024 if rail_shape == "cylinder" else max(rail_w, rail_d) * 0.55,
                    "color": rail_color,
                    "layer": f"{layer}/rails",
                })

        h = max(0.30, float(height or 0.90))
        b_start = (r_start[0], r_start[1], r_start[2] - h)
        b_end = (r_end[0], r_end[1], r_end[2] - h)

        # Double-height child handrail if requested
        if layout == "DOUBLE":
            drop = min(0.25, h * 0.30)
            out.append({
                "tag": f"{tag}-ChildRail-{r_idx + 1}",
                "class": "IfcRailing",
                "material": mat_name,
                "geometry_type": "cylinder_segment",
                "points": [
                    [r_start[0], r_start[1], r_start[2] - drop],
                    [r_end[0], r_end[1], r_end[2] - drop],
                ],
                "radius": 0.016,
                "color": rail_color,
                "layer": f"{layer}/rails",
            })

        if infill == "GLASS":
            # Tempered glass balustrade panel between base+0.06 and top-0.04
            p_bl = [b_start[0], b_start[1], b_start[2] + 0.06]
            p_br = [b_end[0], b_end[1], b_end[2] + 0.06]
            p_tr = [r_end[0], r_end[1], r_end[2] - 0.04]
            p_tl = [r_start[0], r_start[1], r_start[2] - 0.04]
            out.append({
                "tag": f"{tag}-Glass-{r_idx + 1}",
                "class": "IfcRailing",
                "material": "GLASS_TEMPERED",
                "geometry_type": "polygon",
                "points": [p_bl, p_br, p_tr, p_tl],
                "color": "#93C5FD",
                "layer": f"{layer}/glass",
            })
        elif infill == "BALUSTER":
            # Bottom rail + vertical balusters spaced ~0.12m apart (guardrail standard)
            bot_z_off = 0.06
            top_z_off = 0.03
            out.append({
                "tag": f"{tag}-BottomRail-{r_idx + 1}",
                "class": "IfcRailing",
                "material": mat_name,
                "geometry_type": "cylinder_segment",
                "points": [
                    [b_start[0], b_start[1], b_start[2] + bot_z_off],
                    [b_end[0], b_end[1], b_end[2] + bot_z_off],
                ],
                "radius": 0.012,
                "color": rail_color,
                "layer": f"{layer}/infill",
            })
            horiz_len = math.hypot(r_end[0] - r_start[0], r_end[1] - r_start[1])
            n_bal = max(1, int(horiz_len / 0.12))
            for k in range(1, n_bal):
                t_val = k / float(n_bal)
                bx = b_start[0] + t_val * (b_end[0] - b_start[0])
                by = b_start[1] + t_val * (b_end[1] - b_start[1])
                bz_bot = b_start[2] + t_val * (b_end[2] - b_start[2]) + bot_z_off
                bz_top = r_start[2] + t_val * (r_end[2] - r_start[2]) - top_z_off
                out.append({
                    "tag": f"{tag}-Baluster-{r_idx + 1}-{k}",
                    "class": "IfcRailing",
                    "material": mat_name,
                    "geometry_type": "cylinder_segment",
                    "points": [[bx, by, bz_bot], [bx, by, bz_top]],
                    "radius": 0.008,
                    "color": post_color,
                    "layer": f"{layer}/infill",
                })
        elif infill == "CABLE":
            for c_idx, frac in enumerate((0.20, 0.40, 0.60, 0.80), start=1):
                z_off = h * frac
                out.append({
                    "tag": f"{tag}-Cable-{r_idx + 1}-{c_idx}",
                    "class": "IfcRailing",
                    "material": mat_name,
                    "geometry_type": "cylinder_segment",
                    "points": [
                        [b_start[0], b_start[1], b_start[2] + z_off],
                        [b_end[0], b_end[1], b_end[2] + z_off],
                    ],
                    "radius": 0.004,
                    "color": "#94A3B8",
                    "layer": f"{layer}/infill",
                })
        elif infill == "MID_RAIL":
            for m_idx, frac in enumerate((0.40, 0.70), start=1):
                z_off = h * frac
                out.append({
                    "tag": f"{tag}-MidRail-{r_idx + 1}-{m_idx}",
                    "class": "IfcRailing",
                    "material": mat_name,
                    "geometry_type": "cylinder_segment",
                    "points": [
                        [b_start[0], b_start[1], b_start[2] + z_off],
                        [b_end[0], b_end[1], b_end[2] + z_off],
                    ],
                    "radius": 0.011,
                    "color": rail_color,
                    "layer": f"{layer}/infill",
                })

    return out



def _get_rust_debim_bin() -> Optional[Path]:
    bin_name = "debim.exe" if sys.platform == "win32" else "debim"
    candidate = Path(__file__).resolve().parent / "_bin" / bin_name
    return candidate if candidate.is_file() else None


def _generate_rust_viewer_html(
    manifest: Union[ProjectManifest, ResolvedManifest, Path, str],
) -> Optional[str]:
    """Generate unified 3D HTML via Rust `debim view` using templates/viewer_3d.html."""
    rust_bin = _get_rust_debim_bin()
    if rust_bin is None:
        return None

    template_path = Path(__file__).resolve().parent / "templates" / "viewer_3d.html"
    if not template_path.is_file():
        return None

    env = os.environ.copy()
    env["DEBIM_VIEWER_TEMPLATE"] = str(template_path)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_dir = Path(tmpdir)
        if isinstance(manifest, (str, Path)):
            manifest_path = Path(manifest)
            if not manifest_path.is_file():
                return None
        elif isinstance(manifest, ProjectManifest):
            manifest_path = tmp_dir / "manifest.debim"
            manifest_path.write_text(
                yaml.safe_dump(
                    manifest.model_dump(mode="json", by_alias=True, exclude_none=True),
                    allow_unicode=True,
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
        elif isinstance(manifest, ResolvedManifest):
            manifest_path = tmp_dir / "manifest.debim"
            manifest_path.write_text(
                yaml.safe_dump(
                    manifest.manifest.model_dump(mode="json", by_alias=True, exclude_none=True),
                    allow_unicode=True,
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
        else:
            return None

        out_html = tmp_dir / "viewer.html"
        proc = subprocess.run(
            [str(rust_bin), "view", "-m", str(manifest_path), "-o", str(out_html)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        if proc.returncode == 0 and out_html.is_file():
            return out_html.read_text(encoding="utf-8")
    return None


def generate_viewer_html(
    manifest: Union[ProjectManifest, ResolvedManifest, Path, str],
    live_reload: bool = False,
    camera_pos: Optional[Tuple[float, float, float]] = None,
    camera_target: Optional[Tuple[float, float, float]] = None,
    camera_view: Optional[str] = None,
    use_rust: bool = False,
    legacy_python: bool = True,
) -> str:
    """
    Generate a self-contained, standalone 3D web viewer HTML string.
    When `use_rust=True` (or `legacy_python=False`), delegates to Rust `debim view`
    with `templates/viewer_3d.html` and falls back to the legacy Python sceneData
    generator if the Rust binary is unavailable or cannot parse the manifest.
    """
    if use_rust or not legacy_python:
        rust_html = _generate_rust_viewer_html(manifest)
        if rust_html is not None:
            return rust_html
    if isinstance(manifest, (str, Path)):
        manifest_obj = load_manifest(manifest)
        resolved = resolve_manifest(manifest_obj)
    elif isinstance(manifest, ProjectManifest):
        resolved = resolve_manifest(manifest)
    elif isinstance(manifest, ResolvedManifest):
        resolved = manifest
    else:
        raise TypeError(f"Unsupported manifest type: {type(manifest)}")

    proj = resolved.manifest.project
    storeys_data = [s.model_dump() for s in resolved.manifest.spatial_structure.storeys]
    def _dump_radial_grid(rg: Any) -> Optional[Dict[str, Any]]:
        if rg is None:
            return None
        if hasattr(rg, "model_dump"):
            data = rg.model_dump()
        elif isinstance(rg, dict):
            data = dict(rg)
        else:
            return None
        return {
            "origin": list(data.get("origin") or [0.0, 0.0]),
            "axes_r": {str(k): float(v) for k, v in (data.get("axes_r") or {}).items()},
            "axes_theta": {str(k): float(v) for k, v in (data.get("axes_theta") or {}).items()},
            "sub_axes_r": {str(k): float(v) for k, v in (data.get("sub_axes_r") or {}).items()},
            "sub_axes_theta": {str(k): float(v) for k, v in (data.get("sub_axes_theta") or {}).items()},
        }

    resolved_radial = getattr(resolved, "resolved_radial", None)
    resolved_radial_grids = getattr(resolved, "resolved_radial_grids", None) or {}
    if resolved_radial is None and not resolved_radial_grids:
        raw_radial = getattr(resolved.manifest.grids, "radial", None)
        raw_sub = getattr(resolved.manifest.grids, "sub_grids", None)
        raw_radial_grids = getattr(resolved.manifest.grids, "radial_grids", None) or {}
        if raw_radial is not None or raw_radial_grids or (raw_sub and (raw_sub.axes_r or raw_sub.axes_theta)):
            _tmp_resolver = SpatialResolver(resolved.manifest)
            resolved_radial = _tmp_resolver.radial_data
            resolved_radial_grids = _tmp_resolver.radial_grids

    grids_data = {
        "axes_x": resolved.manifest.grids.axes_x,
        "axes_y": resolved.manifest.grids.axes_y,
        "radial": _dump_radial_grid(resolved_radial),
        "radial_grids": {
            str(name): dumped
            for name, rg in resolved_radial_grids.items()
            if (dumped := _dump_radial_grid(rg)) is not None
        },
    }

    elements_data: List[Dict[str, Any]] = []

    # Footings & Piles
    for footing in resolved.footings:
        elements_data.append({
            "tag": footing.tag,
            "class": "IfcFooting",
            "material": footing.element.material,
            "position": [
                footing.position[0],
                footing.position[1],
                footing.position[2] + footing.thickness / 2.0,
            ],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": footing.width,
                "depth": footing.depth,
                "height": footing.thickness,
            },
            "color": "#6A6A6A",
            "layer": footing.layer,
        })

        for pile in footing.piles:
            elements_data.append({
                "tag": pile.tag,
                "class": "IfcPile",
                "material": pile.material or footing.element.material,
                "position": [
                    pile.position[0],
                    pile.position[1],
                    pile.position[2] - pile.length / 2.0,
                ],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": pile.dimension,
                    "depth": pile.dimension,
                    "height": pile.length,
                },
                "color": "#4F4F4F",
                "layer": pile.layer,
            })

    # Columns
    for col in resolved.columns:
        prof = col.element.profile
        dim = extract_profile_viewer_dim(prof, col.height, is_column=True)

        cx = (col.start_point[0] + col.end_point[0]) / 2.0
        cy = (col.start_point[1] + col.end_point[1]) / 2.0
        cz = (col.start_point[2] + col.end_point[2]) / 2.0
        elements_data.append({
            "tag": col.tag,
            "class": "IfcColumn",
            "material": col.element.material,
            "position": [cx, cy, cz],
            "rotation_z": math.radians(getattr(getattr(col.element, "placement", None), "rotation_deg", None) or 0.0),
            "direction_vector_3d": col.direction_vector_3d,
            "dimensions": dim,
            "color": "#808080",
            "layer": col.layer,
        })

    # Beams
    # Collect column geometries and straight beam endpoints for clean beam-column & corner joins
    col_records = []
    for c in resolved.columns:
        cdim = extract_profile_viewer_dim(c.element.profile, c.height, is_column=True)
        col_records.append((
            (c.start_point[0] + c.end_point[0]) * 0.5,
            (c.start_point[1] + c.end_point[1]) * 0.5,
            min(c.start_point[2], c.end_point[2]),
            max(c.start_point[2], c.end_point[2]),
            float(cdim.get("width", cdim.get("diameter", 0.20)) or 0.20),
            float(cdim.get("depth", cdim.get("diameter", 0.20)) or 0.20),
        ))
    straight_beams = [b for b in resolved.beams if not (b.waypoints and len(b.waypoints) > 2)]

    def _has_col_near(x, y):
        return any(math.hypot(x - cx, y - cy) < 0.15 for cx, cy, *_ in col_records)

    def _column_trim(pt, ux, uy, b_depth):
        """Return half-width of an intersecting column along (ux, uy) so the beam stops at the column face."""
        bz_top = pt[2]
        bz_bot = pt[2] - b_depth
        best = 0.0
        for cx, cy, cz_min, cz_max, cw, cd in col_records:
            if math.hypot(pt[0] - cx, pt[1] - cy) < 0.15:
                if cz_max >= bz_bot - 0.05 and cz_min <= bz_top + 0.05:
                    half_ext = 0.5 * (abs(ux) * cw + abs(uy) * cd)
                    if half_ext > best:
                        best = half_ext
        return best

    def _corner_extension(beam, pt):
        if _has_col_near(pt[0], pt[1]):
            return 0.0
        bx = beam.end_point[0] - beam.start_point[0]
        by = beam.end_point[1] - beam.start_point[1]
        blen = math.hypot(bx, by)
        if blen < 1e-4:
            return 0.0
        bux, buy = bx / blen, by / blen
        for other in straight_beams:
            if other is beam:
                continue
            for opt in (other.start_point, other.end_point):
                if abs(opt[0] - pt[0]) < 0.02 and abs(opt[1] - pt[1]) < 0.02 and abs(opt[2] - pt[2]) < 0.05:
                    ox = other.end_point[0] - other.start_point[0]
                    oy = other.end_point[1] - other.start_point[1]
                    olen = math.hypot(ox, oy)
                    if olen > 1e-4 and abs(bux * (ox / olen) + buy * (oy / olen)) < 0.2:
                        ow = getattr(other.element.profile, "width", 0.15) or 0.15
                        return ow * 0.5
        return 0.0

    for beam in resolved.beams:
        prof = beam.element.profile
        dim = extract_profile_viewer_dim(prof, beam.span_length, is_column=False)

        if beam.waypoints and len(beam.waypoints) > 2:
            elements_data.append({
                "tag": beam.tag,
                "class": "IfcBeam",
                "geometry_type": "line",
                "points": beam.waypoints,
                "color": "#9A9A9A",
                "linewidth": 4,
                "layer": beam.layer,
                "material": beam.element.material,
                "dimensions": dim,
            })
        else:
            sx, sy, sz = beam.start_point
            ex, ey, ez = beam.end_point
            b_depth = getattr(prof, "depth", getattr(prof, "overall_depth", 0.3))
            dx, dy = ex - sx, ey - sy
            span_2d = math.hypot(dx, dy)
            trim_s = 0.0
            trim_e = 0.0
            if span_2d > 1e-4:
                ux, uy = dx / span_2d, dy / span_2d
                ext_s = _corner_extension(beam, beam.start_point)
                ext_e = _corner_extension(beam, beam.end_point)
                if ext_s > 0.0 or ext_e > 0.0:
                    sx -= ux * ext_s
                    sy -= uy * ext_s
                    ex += ux * ext_e
                    ey += uy * ext_e
                    dim = dict(dim)
                    dim["length"] = math.hypot(ex - sx, ey - sy)
                elif getattr(beam.element, "structural", True):
                    trim_s = _column_trim(beam.start_point, ux, uy, b_depth)
                    trim_e = _column_trim(beam.end_point, ux, uy, b_depth)
            cx = (sx + ex) / 2.0
            cy = (sy + ey) / 2.0
            cz = (sz + ez) / 2.0 - b_depth / 2.0
            elem_payload = {
                "tag": beam.tag,
                "class": "IfcBeam",
                "material": beam.element.material,
                "position": [cx, cy, cz],
                "direction_vector_3d": beam.direction_vector_3d,
                "rotation": [0, 0, beam.rotation_angle],
                "dimensions": dim,
                "color": "#9A9A9A",
                "layer": beam.layer,
            }
            if (trim_s > 0.0 or trim_e > 0.0) and span_2d > trim_s + trim_e + 0.05:
                vsx = sx + ux * trim_s
                vsy = sy + uy * trim_s
                vex = ex - ux * trim_e
                vey = ey - uy * trim_e
                elem_payload["visual_position"] = [(vsx + vex) / 2.0, (vsy + vey) / 2.0, cz]
                elem_payload["visual_length"] = math.hypot(vex - vsx, vey - vsy)
            elements_data.append(elem_payload)

    # Structural Members (IfcMember)
    for mem in getattr(resolved, "members", []) or []:
        prof = mem.element.profile
        dim = extract_profile_viewer_dim(prof, mem.span_length, is_column=False)
        cx = (mem.start_point[0] + mem.end_point[0]) / 2.0
        cy = (mem.start_point[1] + mem.end_point[1]) / 2.0
        cz = (mem.start_point[2] + mem.end_point[2]) / 2.0
        elements_data.append({
            "tag": mem.tag,
            "class": "IfcMember",
            "material": mem.element.material,
            "position": [cx, cy, cz],
            "direction_vector_3d": mem.direction_vector_3d,
            "rotation": [0, 0, mem.rotation_angle],
            "dimensions": dim,
            "color": "#64748B",
            "layer": mem.layer,
        })

    # Slabs
    for slab in resolved.slabs:
        xs = [pt[0] for pt in slab.polygon]
        ys = [pt[1] for pt in slab.polygon]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        w = max_x - min_x
        d = max_y - min_y
        h = slab.thickness
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0
        cz = slab.center[2] - h / 2.0

        elements_data.append({
            "tag": slab.tag,
            "class": "IfcSlab",
            "material": slab.element.material,
            "position": [cx, cy, cz],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": w,
                "depth": d,
                "height": h,
                "polygon": [[pt[0], pt[1]] for pt in slab.polygon],
                "voids": [[[pt[0], pt[1]] for pt in vloop] for vloop in getattr(slab, "voids", [])],
                "area": slab.area,
            },
            "color": "#A8B2C1",
            "transparent": True,
            "opacity": 0.85,
            "layer": slab.layer,
        })

    # Spaces (IfcSpace - translucent volumetric blocks)
    for space in getattr(resolved, "spaces", []):
        if not space.polygon or len(space.polygon) < 3:
            continue
        xs = [pt[0] for pt in space.polygon]
        ys = [pt[1] for pt in space.polygon]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        w = max_x - min_x
        d = max_y - min_y
        h = space.height
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0
        cz = space.center[2] + h / 2.0

        elements_data.append({
            "tag": space.tag,
            "name": space.name or space.tag,
            "class": "IfcSpace",
            "material": space.floor_material or "SPACE_VOLUME",
            "position": [cx, cy, cz],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": w,
                "depth": d,
                "height": h,
                "polygon": [[pt[0], pt[1]] for pt in space.polygon],
                "area": space.net_floor_area,
            },
            "color": "#38BDF8" if space.center[2] < 3.0 else "#A78BFA",
            "transparent": True,
            "opacity": 0.30,
            "layer": space.layer,
        })

    # Stairs Assembly
    for stair in resolved.stairs:
        is_conc = _is_concrete_stair(stair.element.material)
        rendered_monolithic = False

        if is_conc:
            # Straight / Dog-leg / L-shape flights: monolithic concrete flight (steps + sloped waist slab)
            if stair.flights:
                all_flights_built = True
                for flight in stair.flights:
                    mesh = _build_monolithic_concrete_flight_mesh(flight)
                    if mesh:
                        verts, faces = mesh
                        elements_data.append({
                            "tag": flight.tag,
                            "class": "IfcStairFlight",
                            "material": stair.element.material,
                            "geometry_type": "triangulated_mesh",
                            "vertices": verts,
                            "faces": faces,
                            "color": "#94A3B8",
                            "layer": f"{stair.layer}/structure",
                        })
                    else:
                        all_flights_built = False
                rendered_monolithic = all_flights_built
            elif stair.steps and any(getattr(s, "polygon", None) for s in stair.steps):
                # Spiral / Helical concrete stair: keep wedge steps + add continuous helical waist slab
                waist_mesh = _build_spiral_waist_mesh(stair)
                if waist_mesh:
                    verts, faces = waist_mesh
                    elements_data.append({
                        "tag": f"{stair.tag}-WaistSlab",
                        "class": "IfcStairFlight",
                        "material": stair.element.material,
                        "geometry_type": "triangulated_mesh",
                        "vertices": verts,
                        "faces": faces,
                        "color": "#94A3B8",
                        "layer": f"{stair.layer}/structure",
                    })

        if not rendered_monolithic:
            for step in stair.steps:
                if getattr(step, "polygon", None) and len(step.polygon) >= 3:
                    elements_data.append({
                        "tag": f"{stair.tag}-Step-{step.step_index}",
                        "class": "IfcStairStep",
                        "material": stair.element.finishes.tread_finish if (stair.element.finishes and stair.element.finishes.tread_finish) else stair.element.material,
                        "geometry_type": "polygon",
                        "points": step.polygon,
                        "color": "#D4A373",
                        "layer": f"{stair.layer}/steps",
                    })
                else:
                    elements_data.append({
                        "tag": f"{stair.tag}-Step-{step.step_index}",
                        "class": "IfcStairStep",
                        "material": stair.element.finishes.tread_finish if (stair.element.finishes and stair.element.finishes.tread_finish) else stair.element.material,
                        "position": [step.position[0], step.position[1], step.position[2]],
                        "rotation": [0, 0, getattr(step, "rotation", 0.0)],
                        "dimensions": {
                            "width": step.width,
                            "depth": step.tread,
                            "height": step.riser,
                        },
                        "color": "#D4A373",
                        "layer": f"{stair.layer}/steps",
                    })
        elif stair.element.finishes and stair.element.finishes.tread_finish:
            # Optional thin tread finish overlay (15mm) on top of monolithic concrete steps
            for step in stair.steps:
                if not getattr(step, "polygon", None):
                    elements_data.append({
                        "tag": f"{stair.tag}-TreadFinish-{step.step_index}",
                        "class": "IfcStairStep",
                        "material": stair.element.finishes.tread_finish,
                        "position": [step.position[0], step.position[1], step.position[2] + step.riser / 2.0 + 0.0075],
                        "rotation": [0, 0, getattr(step, "rotation", 0.0)],
                        "dimensions": {
                            "width": step.width,
                            "depth": step.tread,
                            "height": 0.015,
                        },
                        "color": "#D4A373",
                        "layer": f"{stair.layer}/finishes",
                    })

        if not (is_conc and rendered_monolithic):
            for stringer in stair.stringers:
                beam_mesh = _build_prism_beam_mesh(stringer.start_profile_corners, stringer.end_profile_corners)
                if beam_mesh and not (getattr(stringer, "curve_points", None) and len(stringer.curve_points) > 2):
                    verts, faces = beam_mesh
                    elements_data.append({
                        "tag": stringer.tag,
                        "class": "IfcStairStringer",
                        "material": stringer.material or stair.element.material,
                        "geometry_type": "triangulated_mesh",
                        "vertices": verts,
                        "faces": faces,
                        "color": "#475569",
                        "layer": f"{stair.layer}/stringers",
                    })
                else:
                    st_points = stringer.curve_points if (getattr(stringer, "curve_points", None) and len(stringer.curve_points) >= 2) else [stringer.start_point, stringer.end_point]
                    elements_data.append({
                        "tag": f"{stringer.tag}-Centerline",
                        "class": "IfcStairStringer",
                        "geometry_type": "line",
                        "points": st_points,
                        "color": "#3B82F6",
                        "linewidth": 3,
                        "layer": f"{stair.layer}/stringers",
                    })

        if stair.landing_polygon and len(stair.landing_polygon) >= 4:
            l_xs = [p[0] for p in stair.landing_polygon]
            l_ys = [p[1] for p in stair.landing_polygon]
            l_z = stair.landing_polygon[0][2]
            l_min_x, l_max_x = min(l_xs), max(l_xs)
            l_min_y, l_max_y = min(l_ys), max(l_ys)
            elements_data.append({
                "tag": f"{stair.tag}-Landing",
                "class": "IfcStairLanding",
                "material": stair.element.landing.material if (stair.element.landing and stair.element.landing.material) else stair.element.material,
                "position": [
                    (l_min_x + l_max_x) / 2.0,
                    (l_min_y + l_max_y) / 2.0,
                    l_z - stair.landing_thickness / 2.0,
                ],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": l_max_x - l_min_x,
                    "depth": l_max_y - l_min_y,
                    "height": stair.landing_thickness,
                },
                "color": "#94A3B8" if is_conc else "#BC6C25",
                "layer": f"{stair.layer}/landing",
            })

            for eb in stair.landing_edge_beams:
                eb_mesh = _build_prism_beam_mesh(eb.start_profile_corners, eb.end_profile_corners)
                if eb_mesh:
                    verts, faces = eb_mesh
                    elements_data.append({
                        "tag": eb.tag,
                        "class": "IfcStairLanding",
                        "material": stair.element.material,
                        "geometry_type": "triangulated_mesh",
                        "vertices": verts,
                        "faces": faces,
                        "color": "#64748B",
                        "layer": f"{stair.layer}/landing",
                    })
                else:
                    elements_data.append({
                        "tag": f"{eb.tag}-Centerline",
                        "class": "IfcStairLanding",
                        "geometry_type": "line",
                        "points": [eb.start_point, eb.end_point],
                        "color": "#1D4ED8",
                        "linewidth": 3,
                        "layer": f"{stair.layer}/landing",
                    })

        if stair.railing:
            elements_data.extend(_emit_railing_elements(
                tag=f"{stair.tag}-Railing",
                posts=stair.railing.posts,
                rails=stair.railing.rails,
                height=stair.railing.height,
                railing_type=stair.railing.railing_type,
                layer=f"{stair.layer}/railing",
                material=stair.element.material,
                layout=stair.railing.layout,
                post_asset=getattr(stair.railing, "post_asset", None),
                post_scale=getattr(stair.railing, "post_scale", None),
                infill_type=getattr(stair.railing, "infill_type", None),
            ))

    # Standalone Stair Flights
    for flight in resolved.stair_flights:
        flight_mat = flight.element.material if flight.element else "MAT_CONC"
        mesh = _build_monolithic_concrete_flight_mesh(flight) if _is_concrete_stair(flight_mat) else None
        if mesh:
            verts, faces = mesh
            elements_data.append({
                "tag": flight.tag,
                "class": "IfcStairFlight",
                "material": flight_mat,
                "geometry_type": "triangulated_mesh",
                "vertices": verts,
                "faces": faces,
                "color": "#94A3B8",
                "layer": f"{flight.layer}/structure",
            })
        else:
            for step in flight.steps:
                elements_data.append({
                    "tag": f"{flight.tag}-Step-{step.step_index}",
                    "class": "IfcStairStep",
                    "material": flight_mat,
                    "position": [step.position[0], step.position[1], step.position[2]],
                    "rotation": [0, 0, getattr(step, "rotation", 0.0)],
                    "dimensions": {
                        "width": step.width,
                        "depth": step.tread,
                        "height": step.riser,
                    },
                    "color": "#D4A373",
                    "layer": f"{flight.layer}/steps",
                })

    # Ramps
    for ramp in resolved.ramps:
        cx = (ramp.start_point[0] + ramp.end_point[0]) / 2.0
        cy = (ramp.start_point[1] + ramp.end_point[1]) / 2.0
        cz = (ramp.start_point[2] + ramp.end_point[2]) / 2.0
        elements_data.append({
            "tag": ramp.tag,
            "class": "IfcRamp",
            "material": ramp.element.material,
            "position": [cx, cy, cz],
            "direction_vector_3d": ramp.direction_vector_3d,
            "dimensions": {
                "length": ramp.slope_length,
                "width": ramp.width,
                "height": ramp.slab_thickness,
                "slope_percentage": ramp.slope_percentage,
            },
            "color": "#78716C",
            "layer": ramp.layer,
        })

    # Railings (Handrails & Guardrails)
    for railing in resolved.railings:
        elements_data.extend(_emit_railing_elements(
            tag=railing.tag,
            posts=railing.posts,
            rails=railing.rails,
            height=railing.height,
            railing_type=railing.predefined_type,
            layer=railing.layer,
            material=railing.element.material,
            post_asset=getattr(railing, "post_asset", None),
            post_scale=getattr(railing, "post_scale", None),
            infill_type=getattr(railing, "infill_type", None),
            handrail_profile=railing.element.handrail_profile,
        ))

    # Precompute clean L-corner & T-junction butt-join extensions/trims for straight walls
    wall_joins: Dict[int, List[float]] = {}  # idx -> [start_ext, end_ext]
    straight_info: List[Tuple[int, Any, float, float, float, float, float, float]] = []
    for w_idx, w in enumerate(resolved.walls):
        is_c = getattr(w, "is_curved", False) and w.arc_center is not None
        tp = getattr(w, "top_profile", None)
        is_sp = tp and len(tp) >= 2 and (max(h for _, h in tp) - min(h for _, h in tp)) > 1e-4
        if is_c or is_sp or w.length <= 1e-4:
            continue
        wdx = w.end_point[0] - w.start_point[0]
        wdy = w.end_point[1] - w.start_point[1]
        wlen = math.hypot(wdx, wdy)
        if wlen <= 1e-4:
            continue
        wall_joins[w_idx] = [0.0, 0.0]
        straight_info.append((w_idx, w, wdx / wlen, wdy / wlen, wlen, w.start_point[2], w.start_point[2] + w.height, w.thickness))

    for a_pos in range(len(straight_info)):
        i, wi, uxi, uyi, len_i, z0_i, z1_i, ti = straight_info[a_pos]
        ax1, ay1 = wi.start_point[0], wi.start_point[1]
        ax2, ay2 = wi.end_point[0], wi.end_point[1]
        for b_pos in range(a_pos + 1, len(straight_info)):
            j, wj, uxj, uyj, len_j, z0_j, z1_j, tj = straight_info[b_pos]
            if max(z0_i, z0_j) >= min(z1_i, z1_j) - 1e-3:
                continue
            dot = abs(uxi * uxj + uyi * uyj)
            if dot > 0.7:
                continue
            bx1, by1 = wj.start_point[0], wj.start_point[1]
            bx2, by2 = wj.end_point[0], wj.end_point[1]

            # 1. Check shared endpoint (L-corner)
            l_corner_matched = False
            for ep_i, (pxi, pyi) in ((0, (ax1, ay1)), (1, (ax2, ay2))):
                for ep_j, (pxj, pyj) in ((0, (bx1, by1)), (1, (bx2, by2))):
                    if math.hypot(pxi - pxj, pyi - pyj) <= 0.02:
                        i_wins = (ti > tj + 1e-4) or (abs(ti - tj) <= 1e-4 and len_i >= len_j)
                        if i_wins:
                            wall_joins[i][ep_i] = max(wall_joins[i][ep_i], tj / 2.0)
                            wall_joins[j][ep_j] = min(wall_joins[j][ep_j], -ti / 2.0)
                        else:
                            wall_joins[j][ep_j] = max(wall_joins[j][ep_j], ti / 2.0)
                            wall_joins[i][ep_i] = min(wall_joins[i][ep_i], -tj / 2.0)
                        l_corner_matched = True
                        break
                if l_corner_matched:
                    break
            if l_corner_matched:
                continue

            # 2. Check T-junctions (endpoint of j on interior of i, or vice versa)
            for ep_j, (px, py) in ((0, (bx1, by1)), (1, (bx2, by2))):
                s_proj = (px - ax1) * uxi + (py - ay1) * uyi
                perp = abs((px - ax1) * (-uyi) + (py - ay1) * uxi)
                if 0.02 < s_proj < len_i - 0.02 and perp <= ti / 2.0 + 0.02:
                    wall_joins[j][ep_j] = min(wall_joins[j][ep_j], -ti / 2.0)
            for ep_i, (px, py) in ((0, (ax1, ay1)), (1, (ax2, ay2))):
                s_proj = (px - bx1) * uxj + (py - by1) * uyj
                perp = abs((px - bx1) * (-uyj) + (py - by1) * uxj)
                if 0.02 < s_proj < len_j - 0.02 and perp <= tj / 2.0 + 0.02:
                    wall_joins[i][ep_i] = min(wall_joins[i][ep_i], -tj / 2.0)

    # Walls & Children
    for w_idx, wall in enumerate(resolved.walls):
        dx = wall.end_point[0] - wall.start_point[0]
        dy = wall.end_point[1] - wall.start_point[1]
        angle = math.atan2(dy, dx)
        cx = (wall.start_point[0] + wall.end_point[0]) / 2.0
        cy = (wall.start_point[1] + wall.end_point[1]) / 2.0
        cz = wall.start_point[2] + wall.height / 2.0

        mat_str = str(wall.element.material or "").lower()
        tag_str = str(wall.tag or "").lower()
        is_glass = "glass" in mat_str or "glass" in tag_str or "กระจก" in mat_str or "กระจก" in tag_str

        is_curved = getattr(wall, "is_curved", False) and wall.arc_center is not None and wall.arc_radius is not None
        top_profile = getattr(wall, "top_profile", None)
        is_sloped_profile = (
            top_profile
            and len(top_profile) >= 2
            and not is_curved
            and wall.length > 1e-6
            and (max(h for _, h in top_profile) - min(h for _, h in top_profile)) > 1e-4
        )
        if is_sloped_profile:
            ux = dx / wall.length
            uy = dy / wall.length
            nx = -uy * (wall.thickness / 2.0)
            ny = ux * (wall.thickness / 2.0)
            z0 = wall.start_point[2]
            verts: List[List[float]] = []
            faces: List[List[int]] = []
            for s_pt, h_pt in top_profile:
                px = wall.start_point[0] + ux * s_pt
                py = wall.start_point[1] + uy * s_pt
                # 4 vertices per station: 0=front-bot(-n), 1=front-top(-n), 2=back-top(+n), 3=back-bot(+n)
                verts.append([round(px - nx, 5), round(py - ny, 5), round(z0, 5)])
                verts.append([round(px - nx, 5), round(py - ny, 5), round(z0 + h_pt, 5)])
                verts.append([round(px + nx, 5), round(py + ny, 5), round(z0 + h_pt, 5)])
                verts.append([round(px + nx, 5), round(py + ny, 5), round(z0, 5)])
            n_st = len(top_profile)
            # 1-based indices for Three.js triangulated_mesh (viewer subtracts 1)
            # Start cap (normal -u)
            faces.append([1, 2, 3])
            faces.append([1, 3, 4])
            for i in range(n_st - 1):
                a = i * 4 + 1
                b = (i + 1) * 4 + 1
                # Front face (-n)
                faces.append([a + 0, b + 0, b + 1])
                faces.append([a + 0, b + 1, a + 1])
                # Back face (+n)
                faces.append([a + 3, a + 2, b + 2])
                faces.append([a + 3, b + 2, b + 3])
                # Top sloped face (+z)
                faces.append([a + 1, b + 1, b + 2])
                faces.append([a + 1, b + 2, a + 2])
                # Bottom face (-z)
                faces.append([a + 0, a + 3, b + 3])
                faces.append([a + 0, b + 3, b + 0])
            # End cap (normal +u)
            e = (n_st - 1) * 4 + 1
            faces.append([e + 0, e + 3, e + 2])
            faces.append([e + 0, e + 2, e + 1])
            wall_dict = {
                "tag": wall.tag,
                "class": "IfcWall",
                "material": wall.element.material,
                "geometry_type": "triangulated_mesh",
                "vertices": verts,
                "faces": faces,
                "color": "#00FFFF" if is_glass else "#D3D3D3",
                "layer": wall.layer,
                "storey": getattr(getattr(wall.element, "placement", None), "storey", None),
            }
        elif is_curved:
            from debim.geometry.arc import ArcGeometry, arc_wall_footprint, sample_arc_points
            arc = ArcGeometry(
                center=wall.arc_center,
                radius=wall.arc_radius,
                start_angle=wall.arc_start_angle or 0.0,
                end_angle=(wall.arc_start_angle or 0.0) + (wall.arc_sweep_rad or 0.0),
                sweep_angle=wall.arc_sweep_rad or 0.0,
                arc_length=wall.length,
                segments=wall.arc_segments,
            )
            wall_layers = getattr(wall.element, "layers", None) or []
            if wall_layers and not is_glass:
                total_lt = sum(float(wl.thickness) for wl in wall_layers)
                cursor = -0.5 * total_lt
                layer_colors = {
                    "finish": "#C68B59",
                    "substrate": "#D8C3A5",
                    "structure": "#A47148",
                    "insulation": "#F6E58D",
                    "membrane": "#7ED6DF",
                }
                for l_idx, wl in enumerate(wall_layers):
                    lt = float(wl.thickness)
                    mid_off = cursor + 0.5 * lt
                    cursor += lt
                    outer_pts = sample_arc_points(arc, segments=wall.arc_segments, radius_offset=mid_off + 0.5 * lt)
                    inner_pts = sample_arc_points(arc, segments=wall.arc_segments, radius_offset=mid_off - 0.5 * lt)
                    inner_pts.reverse()
                    l_footprint = [[round(px, 5), round(py, 5)] for px, py in (outer_pts + inner_pts)]
                    fn = wl.function or "structure"
                    elements_data.append({
                        "tag": f"{wall.tag}__L{l_idx + 1}",
                        "name": wl.name or wl.material,
                        "class": "IfcWall",
                        "material": wl.material,
                        "position": [0.0, 0.0, wall.start_point[2]],
                        "rotation": [0, 0, 0],
                        "dimensions": {
                            "length": wall.length,
                            "thickness": lt,
                            "height": wall.height,
                            "footprint": l_footprint,
                        },
                        "color": layer_colors.get(fn, "#D3D3D3"),
                        "layer": f"{wall.layer}/{fn}",
                        "storey": getattr(getattr(wall.element, "placement", None), "storey", None),
                    })
                wall_dict = None
            else:
                footprint = [[round(px, 5), round(py, 5)] for px, py in arc_wall_footprint(arc, wall.thickness)]
                wall_dict = {
                    "tag": wall.tag,
                    "class": "IfcWall",
                    "material": wall.element.material,
                    "position": [0.0, 0.0, wall.start_point[2]],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "length": wall.length,
                        "thickness": wall.thickness,
                        "height": wall.height,
                        "footprint": footprint,
                    },
                    "color": "#00FFFF" if is_glass else "#D3D3D3",
                    "layer": wall.layer,
                    "storey": getattr(getattr(wall.element, "placement", None), "storey", None),
                }
        else:
            start_ext, end_ext = wall_joins.get(w_idx, (0.0, 0.0))
            eff_len = wall.length + start_ext + end_ext
            if eff_len <= 1e-4 or wall.length <= 1e-6:
                start_ext, end_ext = 0.0, 0.0
                eff_len = wall.length
            ux_w = dx / wall.length if wall.length > 1e-6 else 0.0
            uy_w = dy / wall.length if wall.length > 1e-6 else 0.0
            adj_sx = wall.start_point[0] - ux_w * start_ext
            adj_sy = wall.start_point[1] - uy_w * start_ext
            adj_ex = wall.end_point[0] + ux_w * end_ext
            adj_ey = wall.end_point[1] + uy_w * end_ext
            adj_cx = (adj_sx + adj_ex) / 2.0
            adj_cy = (adj_sy + adj_ey) / 2.0

            openings = []
            for ch in wall.children:
                if isinstance(ch, (ResolvedDoor, ResolvedWindow)):
                    sill_z = getattr(ch, "sill_height", 0.0) or 0.0
                    openings.append({
                        "offset": round(ch.offset_distance + start_ext, 4),
                        "width": round(ch.width, 4),
                        "height": round(ch.height, 4),
                        "sill": round(sill_z, 4),
                    })
            wall_layers = getattr(wall.element, "layers", None) or []
            if wall_layers and not is_glass:
                total_lt = sum(float(wl.thickness) for wl in wall_layers)
                cursor = -0.5 * total_lt
                nx_w, ny_w = -uy_w, ux_w
                layer_colors = {
                    "finish": "#C68B59",
                    "substrate": "#D8C3A5",
                    "structure": "#A47148",
                    "insulation": "#F6E58D",
                    "membrane": "#7ED6DF",
                }
                for l_idx, wl in enumerate(wall_layers):
                    lt = float(wl.thickness)
                    mid_off = cursor + 0.5 * lt
                    cursor += lt
                    l_dims = {
                        "length": round(eff_len, 5),
                        "thickness": lt,
                        "height": wall.height,
                    }
                    if openings:
                        l_dims["openings"] = openings
                    fn = wl.function or "structure"
                    elements_data.append({
                        "tag": f"{wall.tag}__L{l_idx + 1}",
                        "name": wl.name or wl.material,
                        "class": "IfcWall",
                        "material": wl.material,
                        "position": [adj_cx + nx_w * mid_off, adj_cy + ny_w * mid_off, cz],
                        "rotation": [0, 0, angle],
                        "dimensions": l_dims,
                        "color": layer_colors.get(fn, "#D3D3D3"),
                        "layer": f"{wall.layer}/{fn}",
                        "storey": getattr(getattr(wall.element, "placement", None), "storey", None),
                    })
                wall_dict = None
            else:
                wall_dims = {
                    "length": round(eff_len, 5),
                    "thickness": wall.thickness,
                    "height": wall.height,
                }
                if openings:
                    wall_dims["openings"] = openings
                wall_dict = {
                    "tag": wall.tag,
                    "class": "IfcWall",
                    "material": wall.element.material,
                    "position": [adj_cx, adj_cy, cz],
                    "rotation": [0, 0, angle],
                    "dimensions": wall_dims,
                    "color": "#00FFFF" if is_glass else "#D3D3D3",
                    "layer": wall.layer,
                    "storey": getattr(getattr(wall.element, "placement", None), "storey", None),
                }
        if wall_dict is not None:
            if is_glass:
                wall_dict["transparent"] = True
                wall_dict["opacity"] = 0.35

            elements_data.append(wall_dict)

        for child in wall.children:
            if isinstance(child, ResolvedDoor):
                elements_data.append({
                    "tag": child.tag,
                    "class": "IfcDoor",
                    "material": child.element.material or "Wood",
                    "position": [
                        child.position[0],
                        child.position[1],
                        child.position[2] + child.height / 2.0,
                    ],
                    "rotation": [0, 0, angle],
                    "dimensions": {
                        "width": child.width,
                        "thickness": child.frame_thickness,
                        "height": child.height,
                        "frame_width": child.frame_width,
                        "frame_thickness": child.frame_thickness,
                        "casing_width": child.casing_width,
                        "casing_thickness": child.casing_thickness,
                        "panel_thickness": child.panel_thickness,
                        "operation_type": child.operation_type,
                    },
                    "color": "#8B4513",
                    "layer": child.layer,
                })
            elif isinstance(child, ResolvedWindow):
                elements_data.append({
                    "tag": child.tag,
                    "class": "IfcWindow",
                    "material": getattr(child.element, "material", None) or "Glass",
                    "position": [
                        child.position[0],
                        child.position[1],
                        child.position[2] + child.height / 2.0,
                    ],
                    "rotation": [0, 0, angle],
                    "dimensions": {
                        "width": child.width,
                        "thickness": wall.thickness * 1.08,
                        "height": child.height,
                        "frame_width": child.frame_width,
                        "operation_type": child.operation_type or "",
                    },
                    "color": "#00FFFF",
                    "transparent": True,
                    "opacity": 0.6,
                    "layer": child.layer,
                })

    # Roofs
    for roof in resolved.roofs:
        for plane in roof.planes:
            nx, ny, nz = plane.normal if getattr(plane, "normal", None) else (0.0, 0.0, 1.0)
            n_len = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            nx, ny, nz = nx / n_len, ny / n_len, nz / n_len
            if nz < 0:
                nx, ny, nz = -nx, -ny, -nz
            cov_offset = 0.055
            cov_pts = [
                [pt[0] + nx * cov_offset, pt[1] + ny * cov_offset, pt[2] + nz * cov_offset]
                for pt in plane.polygon
            ]
            elements_data.append({
                "tag": plane.tag,
                "class": "IfcRoofCovering",
                "geometry_type": "thick_polygon",
                "points": cov_pts,
                "normal": [nx, ny, nz],
                "thickness": 0.025,
                "material": roof.element.covering.tile_type if roof.element.covering else "Roof Tiles",
                "color": "#9E4734",
                "layer": f"{roof.layer}/covering",
                "member_name": "Roof Covering",
                "dimensions": {
                    "area": plane.area,
                    "slope_degrees": plane.slope_degrees,
                    "thickness": 0.025,
                },
            })

        for member in roof.framing_members:
            p1 = member.start_point
            p2 = member.end_point
            length = member.length or math.dist(p1, p2)
            if length <= 1e-4:
                continue
            up_v = getattr(member, "up_vector", None)
            if member.member_type == "PURLIN":
                if up_v:
                    cx = (p1[0] + p2[0]) / 2.0 + up_v[0] * 0.030
                    cy = (p1[1] + p2[1]) / 2.0 + up_v[1] * 0.030
                    cz = (p1[2] + p2[2]) / 2.0 + up_v[2] * 0.030
                else:
                    cx = (p1[0] + p2[0]) / 2.0
                    cy = (p1[1] + p2[1]) / 2.0
                    cz = (p1[2] + p2[2]) / 2.0 + 0.030
            else:
                z_shift = -0.050 if member.member_type in ("COMMON_RAFTER", "JACK_RAFTER", "HIP_RAFTER", "RIDGE_BEAM") else 0.0
                cx = (p1[0] + p2[0]) / 2.0
                cy = (p1[1] + p2[1]) / 2.0
                cz = (p1[2] + p2[2]) / 2.0 + z_shift
            dir_v = [(p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length, (p2[2] - p1[2]) / length]
            dim = parse_framing_profile(member.profile, length)

            framing_payload = {
                "tag": member.tag,
                "class": "IfcRoofFraming",
                "material": member.material or "STEEL_SS400",
                "position": [cx, cy, cz],
                "direction_vector_3d": dir_v,
                "dimensions": dim,
                "color": member.color or "#64748B",
                "layer": f"{roof.layer}/framing",
                "member_type": member.member_type,
                "member_name": getattr(member, "name_th", None) or member.member_type.replace("_", " ").title(),
                "profile": member.profile,
            }
            if up_v:
                framing_payload["up_vector"] = list(up_v)
            elements_data.append(framing_payload)

        for ridge in roof.ridges:
            if ridge.ridge_type in ("RIDGE", "HIP"):
                elements_data.append({
                    "tag": ridge.tag,
                    "class": "IfcRoofRidge",
                    "geometry_type": "ridge_cap",
                    "points": [
                        [ridge.start_point[0], ridge.start_point[1], ridge.start_point[2] + 0.105],
                        [ridge.end_point[0], ridge.end_point[1], ridge.end_point[2] + 0.105],
                    ],
                    "cap_width": 0.24,
                    "cap_height": 0.06,
                    "color": "#7C2D12",
                    "layer": f"{roof.layer}/covering",
                    "member_name": "ครอบสันหลังคา (Ridge Cap)" if ridge.ridge_type == "RIDGE" else "ครอบตะเข้สัน (Hip Cap)",
                    "dimensions": {
                        "length": ridge.length,
                        "width": 0.24,
                    },
                })
            elif ridge.ridge_type == "VALLEY":
                elements_data.append({
                    "tag": ridge.tag,
                    "class": "IfcRoofRidge",
                    "geometry_type": "valley_gutter",
                    "points": [
                        [ridge.start_point[0], ridge.start_point[1], ridge.start_point[2] + 0.045],
                        [ridge.end_point[0], ridge.end_point[1], ridge.end_point[2] + 0.045],
                    ],
                    "gutter_width": 0.26,
                    "gutter_depth": 0.05,
                    "color": "#475569",
                    "layer": f"{roof.layer}/covering",
                    "member_name": "ตะเข้ราง (Valley Gutter)",
                    "dimensions": {
                        "length": ridge.length,
                        "width": 0.26,
                    },
                })
            else:
                elements_data.append({
                    "tag": ridge.tag,
                    "class": "IfcRoofRidge",
                    "geometry_type": "line",
                    "points": [ridge.start_point, ridge.end_point],
                    "color": "#64748B",
                    "linewidth": 2,
                    "layer": f"{roof.layer}/covering",
                    "member_name": f"Roof Ridge ({ridge.ridge_type.title()})",
                    "dimensions": {
                        "length": ridge.length,
                    },
                })

        # Generate 3D Fascia Boards along eaves perimeter
        if getattr(roof, "footprint_polygon", None) and len(roof.footprint_polygon) >= 3:
            poly = roof.footprint_polygon
            n_pts = len(poly)
            for f_idx in range(n_pts):
                p1 = poly[f_idx]
                p2 = poly[(f_idx + 1) % n_pts]
                f_len = math.dist(p1, p2)
                if f_len <= 1e-4:
                    continue
                cx = (p1[0] + p2[0]) / 2.0
                cy = (p1[1] + p2[1]) / 2.0
                cz = (p1[2] + p2[2]) / 2.0 - 0.10
                dir_v = [(p2[0] - p1[0]) / f_len, (p2[1] - p1[1]) / f_len, (p2[2] - p1[2]) / f_len]

                elements_data.append({
                    "tag": f"{roof.tag}-Fascia-{f_idx+1}",
                    "class": "IfcFasciaBoard",
                    "material": "Timber / Fiber Cement Fascia",
                    "position": [cx, cy, cz],
                    "direction_vector_3d": dir_v,
                    "dimensions": {
                        "length": f_len,
                        "width": 0.02,
                        "height": 0.20,
                        "depth": 0.02,
                    },
                    "color": "#8B4513",
                    "layer": f"{roof.layer}/fascia",
                    "member_name": "ไม้เชิงชาย (Fascia Board)",
                })

    # Curtain Walls
    for cw in resolved.curtain_walls:
        dx = cw.end_point[0] - cw.start_point[0]
        dy = cw.end_point[1] - cw.start_point[1]
        angle = math.atan2(dy, dx)
        cx = (cw.start_point[0] + cw.end_point[0]) / 2.0
        cy = (cw.start_point[1] + cw.end_point[1]) / 2.0
        cz = cw.start_point[2] + cw.height / 2.0

        # Facade Glass Panel
        elements_data.append({
            "tag": cw.tag,
            "class": "IfcCurtainWall",
            "material": cw.element.material,
            "position": [cx, cy, cz],
            "rotation": [0, 0, angle],
            "dimensions": {
                "length": cw.length,
                "thickness": cw.element.glass_thickness,
                "height": cw.height,
                "facade_area": cw.gross_facade_area,
                "glass_panels_count": cw.glass_panels_count,
            },
            "color": "#38BDF8",
            "transparent": True,
            "opacity": 0.45,
            "layer": cw.layer,
        })

        # Mullion Grid Lines
        for g_idx, (p1, p2) in enumerate(cw.mullion_grid_lines):
            elements_data.append({
                "tag": f"{cw.tag}-Mullion-{g_idx+1}",
                "class": "IfcCurtainWallMullion",
                "geometry_type": "line",
                "points": [p1, p2],
                "color": "#1E293B",
                "linewidth": 3,
                "layer": f"{cw.layer}/mullions",
                "dimensions": {
                    "mullion_width": cw.element.mullion_width,
                    "mullion_depth": cw.element.mullion_depth,
                },
            })

    # Civil Infrastructure Alignments (IFC4.3)
    for align in resolved.alignments:
        if align.swept_solids:
            for s_idx, solid in enumerate(align.swept_solids):
                s_name = solid.get("name", "corridor")
                color = "#F59E0B" if "carriageway" in s_name else ("#64748B" if "curb" in s_name else "#10B981")
                elements_data.append({
                    "tag": f"{align.tag}-{s_name}",
                    "class": "IfcAlignment",
                    "predefined_type": align.predefined_type,
                    "geometry_type": "triangulated_mesh",
                    "vertices": solid["vertices"],
                    "faces": solid["faces"],
                    "color": color,
                    "layer": align.layer,
                    "dimensions": {
                        "total_length": align.total_length,
                        "start_chainage": align.start_chainage,
                        "end_chainage": align.end_chainage,
                        "cross_section": s_name,
                    },
                })
        elif align.points_3d and len(align.points_3d) >= 2:
            elements_data.append({
                "tag": align.tag,
                "class": "IfcAlignment",
                "predefined_type": align.predefined_type,
                "geometry_type": "line",
                "points": align.points_3d,
                "color": "#F59E0B",
                "linewidth": 4,
                "layer": align.layer,
                "dimensions": {
                    "total_length": align.total_length,
                    "start_chainage": align.start_chainage,
                    "end_chainage": align.end_chainage,
                },
            })

    # Civil Infrastructure Roads (IFC4.3) - Render as full-width 3D pavement surface
    for road in resolved.roads:
        pts = road.centerline_points
        if pts and len(pts) >= 2:
            rw = float(getattr(road, "road_width", 6.0) or 6.0)
            thick = float(getattr(road.element, "pavement_surface_thickness", 0.15) or 0.15)
            for idx in range(len(pts) - 1):
                p1, p2 = pts[idx], pts[idx + 1]
                dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
                seg_len = math.hypot(dx, dy)
                if seg_len < 1e-4:
                    continue
                ang = math.atan2(dy, dx)
                elements_data.append({
                    "tag": road.tag if len(pts) == 2 else f"{road.tag}-{idx + 1}",
                    "class": "IfcRoad",
                    "predefined_type": road.predefined_type,
                    "material": road.element.material or "Asphalt Concrete",
                    "position": [
                        (p1[0] + p2[0]) * 0.5,
                        (p1[1] + p2[1]) * 0.5,
                        (p1[2] + p2[2]) * 0.5 - thick * 0.5,
                    ],
                    "rotation": [0, 0, ang],
                    "color": "#334155",
                    "layer": road.layer,
                    "dimensions": {
                        "width": seg_len,
                        "depth": rw,
                        "height": thick,
                        "road_width": road.road_width,
                        "corridor_length": road.corridor_length,
                        "surface_area": road.surface_area,
                        "asphalt_volume": road.asphalt_volume,
                        "base_volume": road.base_volume,
                        "subbase_volume": road.subbase_volume,
                    },
                })

    # Civil Infrastructure Railways & Track Infrastructure (IFC4.3)
    for rw in resolved.railways:
        pts = rw.centerline_points
        if pts and len(pts) >= 2:
            elements_data.append({
                "tag": rw.tag,
                "class": "IfcRailway",
                "predefined_type": rw.predefined_type,
                "geometry_type": "line",
                "points": pts,
                "color": "#EF4444",
                "linewidth": 5,
                "layer": rw.layer,
                "dimensions": {
                    "total_length": rw.total_length,
                    "track_gauge": rw.track_gauge,
                },
            })

    for rwp in resolved.railway_parts:
        pts = rwp.centerline_points
        if pts and len(pts) >= 2:
            elements_data.append({
                "tag": rwp.tag,
                "class": "IfcRailwayPart",
                "predefined_type": rwp.predefined_type,
                "geometry_type": "line",
                "points": pts,
                "color": "#F59E0B",
                "linewidth": 4,
                "layer": rwp.layer,
                "dimensions": {
                    "total_length": rwp.total_length,
                },
            })

    for te in resolved.track_elements:
        # 1. Left Rail
        if te.left_rail_points and len(te.left_rail_points) >= 2:
            elements_data.append({
                "tag": f"{te.tag}-LeftRail",
                "class": "IfcTrackElement",
                "predefined_type": te.predefined_type,
                "material": te.element.material or "Steel Rail (UIC60)",
                "geometry_type": "line",
                "points": te.left_rail_points,
                "color": "#38BDF8",
                "linewidth": 4,
                "layer": f"{te.layer}/rail",
            })

        # 2. Right Rail
        if te.right_rail_points and len(te.right_rail_points) >= 2:
            elements_data.append({
                "tag": f"{te.tag}-RightRail",
                "class": "IfcTrackElement",
                "predefined_type": te.predefined_type,
                "material": te.element.material or "Steel Rail (UIC60)",
                "geometry_type": "line",
                "points": te.right_rail_points,
                "color": "#38BDF8",
                "linewidth": 4,
                "layer": f"{te.layer}/rail",
            })

        # 3. Sleepers / Ties
        for s in te.sleepers:
            elements_data.append({
                "tag": s.tag,
                "class": "IfcTrackElement",
                "predefined_type": "SLEEPER",
                "material": "Prestressed Concrete Sleeper",
                "position": [s.position[0], s.position[1], s.position[2]],
                "rotation": [0, 0, s.rotation_yaw],
                "dimensions": {
                    "width": s.length,  # sleeper length across rails
                    "depth": s.width,
                    "height": s.height,
                },
                "color": "#94A3B8",
                "layer": f"{te.layer}/sleeper",
            })

    # Civil Infrastructure Bridges (IFC4.3)
    for bridge in resolved.bridges:
        d_pos = bridge.deck_position
        d_w = bridge.deck_width
        d_l = bridge.span_length
        d_h = bridge.deck_thickness

        # Deck Slab Mesh
        elements_data.append({
            "tag": f"{bridge.tag}-Deck",
            "class": "IfcBridge",
            "predefined_type": bridge.predefined_type,
            "material": bridge.element.material or "Reinforced Concrete",
            "position": [d_pos[0], d_pos[1], d_pos[2]],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": d_l,
                "depth": d_w,
                "height": d_h,
                "span_length": bridge.span_length,
                "deck_concrete_volume": bridge.deck_concrete_volume,
                "total_concrete_volume": bridge.total_concrete_volume,
                "formwork_area": bridge.formwork_area,
            },
            "color": "#94A3B8",
            "layer": bridge.layer,
        })

        # Support Piers
        for p_idx, p_pos in enumerate(bridge.pier_positions):
            elements_data.append({
                "tag": f"{bridge.tag}-Pier-{p_idx+1}",
                "class": "IfcBridge",
                "predefined_type": bridge.predefined_type,
                "material": bridge.element.material or "Reinforced Concrete",
                "position": [p_pos[0], p_pos[1], p_pos[2]],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "shape": "CYLINDER" if bridge.element.pier_shape == "CYLINDRICAL" else "BOX",
                    "radius": (bridge.element.pier_diameter or 1.0) / 2.0,
                    "width": bridge.element.pier_width or bridge.element.pier_diameter or 1.0,
                    "depth": bridge.element.pier_depth or bridge.element.pier_diameter or 1.0,
                    "height": bridge.pier_height,
                },
                "color": "#64748B",
                "layer": bridge.layer,
            })

    # Civil Earthworks Elements
    for ew in resolved.earthworks_elements:
        cz = ew.position[2] + ew.depth / 2.0
        if ew.tiers:
            for t_idx, t in enumerate(ew.tiers):
                elements_data.append({
                    "tag": f"{ew.tag}-Tier-{t_idx+1}",
                    "class": "IfcEarthworksElement",
                    "predefined_type": ew.predefined_type,
                    "material": ew.element.material or ("Gabion Basket / Rock Fill" if ew.predefined_type == "GABION" else "Retaining Structure"),
                    "position": [t["position"][0], t["position"][1], t["position"][2]],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "width": t["width"],
                        "depth": t["length"],
                        "height": t["height"],
                        "tier_index": t_idx + 1,
                        "gabion_stone_fill_volume": ew.gabion_stone_fill_volume,
                        "wire_mesh_cage_area": ew.wire_mesh_cage_area,
                        "geotextile_area": ew.geotextile_area,
                    },
                    "color": "#8B5A2B" if ew.predefined_type == "GABION" else "#A16207",
                    "transparent": True,
                    "opacity": 0.85,
                    "layer": ew.layer,
                })
        elif ew.polygon and len(ew.polygon) >= 3:
            elements_data.append({
                "tag": ew.tag,
                "class": "IfcEarthworksElement",
                "predefined_type": ew.predefined_type,
                "material": ew.element.material or "Earthworks Element",
                "geometry_type": "polygon",
                "points": ew.polygon,
                "color": "#A16207",
                "transparent": True,
                "opacity": 0.70,
                "layer": ew.layer,
                "dimensions": {
                    "width": ew.width,
                    "length": ew.length,
                    "depth": ew.depth,
                    "volume": ew.volume,
                    "surface_area": ew.surface_area,
                    "gabion_stone_fill_volume": ew.gabion_stone_fill_volume,
                    "wire_mesh_cage_area": ew.wire_mesh_cage_area,
                    "geotextile_area": ew.geotextile_area,
                    "soil_nail_count": ew.soil_nail_count,
                    "total_drilling_depth": ew.total_drilling_depth,
                    "grout_volume": ew.grout_volume,
                    "facing_shotcrete_area": ew.facing_shotcrete_area,
                },
            })
        else:
            elements_data.append({
                "tag": ew.tag,
                "class": "IfcEarthworksElement",
                "predefined_type": ew.predefined_type,
                "material": ew.element.material or "Earthworks Element",
                "position": [ew.position[0], ew.position[1], cz],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": ew.width,
                    "depth": ew.length,
                    "height": ew.depth,
                    "volume": ew.volume,
                    "surface_area": ew.surface_area,
                    "gabion_stone_fill_volume": ew.gabion_stone_fill_volume,
                    "wire_mesh_cage_area": ew.wire_mesh_cage_area,
                    "geotextile_area": ew.geotextile_area,
                    "soil_nail_count": ew.soil_nail_count,
                    "total_drilling_depth": ew.total_drilling_depth,
                    "grout_volume": ew.grout_volume,
                    "facing_shotcrete_area": ew.facing_shotcrete_area,
                },
                "color": "#A16207",
                "transparent": True,
                "opacity": 0.70,
                "layer": ew.layer,
            })

        for nail in ew.soil_nails:
            elements_data.append({
                "tag": nail["tag"],
                "class": "IfcEarthworksElement",
                "predefined_type": "SOIL_NAILING",
                "geometry_type": "line",
                "points": [nail["start_point"], nail["end_point"]],
                "color": "#DC2626",
                "linewidth": 3,
                "layer": f"{ew.layer}/soil_nails",
                "material": "Steel Rebar / Rock Bolt",
                "dimensions": {
                    "length": nail["length"],
                    "inclination_deg": nail["inclination_deg"],
                },
            })
    # Civil Marine Infrastructure Parts (IFC4.3)
    for mp in getattr(resolved, "marine_parts", []) or []:
        ptype_str = mp.predefined_type.upper() if mp.predefined_type else "BERTH"
        if ptype_str in ("BREAKWATER", "REVETMENT"):
            H = mp.depth + mp.crest_elevation if (mp.depth + mp.crest_elevation) > 0 else mp.depth
            elements_data.append({
                "tag": mp.tag,
                "class": "IfcMarinePart",
                "predefined_type": mp.predefined_type,
                "material": mp.element.material or "Rubble Mound Rock / Armor Unit",
                "position": [mp.position[0], mp.position[1], mp.position[2] + H / 2.0],
                "rotation": [0, 0, mp.rotation_angle],
                "dimensions": {
                    "length": mp.length,
                    "crest_width": mp.crest_width,
                    "base_width": mp.base_width,
                    "height": H,
                    "slope_ratio": mp.slope_ratio,
                    "core_rock_volume": mp.core_rock_volume,
                    "armor_rock_tonnage": mp.armor_weight_tons or 0.0,
                },
                "color": "#475569",
                "layer": mp.layer,
            })
        elif mp.predefined_type in ("SEAWALL", "GROYNE"):
            elements_data.append({
                "tag": mp.tag,
                "class": "IfcMarinePart",
                "predefined_type": mp.predefined_type,
                "material": mp.element.material or "Marine Concrete Seawall",
                "position": [mp.position[0], mp.position[1], mp.position[2] + mp.deck_elevation],
                "rotation": [0, 0, mp.rotation_angle],
                "dimensions": {
                    "length": mp.length,
                    "width": mp.base_width,
                    "height": mp.wall_height,
                    "wall_height": mp.wall_height,
                    "crest_width": mp.crest_width,
                    "base_width": mp.base_width,
                    "parapet_height": mp.parapet_height,
                    "concrete_volume": mp.concrete_volume,
                    "formwork_area": mp.formwork_area,
                    "foundation_key_trench_volume": mp.foundation_key_trench_volume,
                },
                "color": "#0284C7",
                "layer": mp.layer,
            })
        elif mp.predefined_type.upper() in ("LOCK", "CANAL"):
            total_h = mp.wall_height + mp.invert_thickness
            elements_data.append({
                "tag": mp.tag,
                "class": "IfcMarinePart",
                "predefined_type": mp.predefined_type,
                "material": mp.element.material or "Marine Reinforced Concrete",
                "position": [mp.position[0], mp.position[1], mp.position[2] + mp.deck_elevation + total_h / 2.0],
                "rotation": [0, 0, mp.rotation_angle],
                "dimensions": {
                    "length": mp.length,
                    "width": mp.width,
                    "height": total_h,
                    "deck_thickness": mp.deck_thickness,
                    "depth": mp.depth,
                    "chamber_length": mp.chamber_length,
                    "chamber_width": mp.chamber_width,
                    "wall_height": mp.wall_height,
                    "wall_thickness": mp.wall_thickness,
                    "invert_thickness": mp.invert_thickness,
                    "chamber_water_volume": mp.chamber_water_volume,
                    "concrete_volume": mp.concrete_volume,
                    "formwork_area": mp.formwork_area,
                    "pile_count": mp.pile_count,
                },
                "color": "#0284C7",
                "layer": mp.layer,
            })
        else:
            elements_data.append({
                "tag": mp.tag,
                "class": "IfcMarinePart",
                "predefined_type": mp.predefined_type,
                "material": mp.element.material or "Marine Reinforced Concrete",
                "position": [mp.position[0], mp.position[1], mp.position[2] + mp.deck_elevation + mp.deck_thickness / 2.0],
                "rotation": [0, 0, mp.rotation_angle],
                "dimensions": {
                    "length": mp.length,
                    "width": mp.width,
                    "height": mp.deck_thickness,
                    "deck_thickness": mp.deck_thickness,
                    "depth": mp.depth,
                    "dock_length": mp.dock_length,
                    "dock_width": mp.dock_width,
                    "dock_depth": mp.dock_depth,
                    "floor_slope": mp.floor_slope,
                    "sill_elevation": mp.sill_elevation,
                    "concrete_volume": mp.concrete_volume,
                    "dock_floor_concrete_volume": mp.dock_floor_concrete_volume,
                    "dock_wall_concrete_volume": mp.dock_wall_concrete_volume,
                    "basin_excavation_volume": mp.basin_excavation_volume,
                    "formwork_area": mp.formwork_area,
                    "pile_count": mp.pile_count,
                },
                "color": "#0284C7",
                "layer": mp.layer,
            })
        for pile in mp.piles:
            elements_data.append({
                "tag": pile.tag,
                "class": "IfcPile",
                "material": pile.material or mp.element.material or "Precast Concrete",
                "position": [
                    pile.position[0],
                    pile.position[1],
                    pile.position[2] - pile.length / 2.0,
                ],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": pile.dimension,
                    "depth": pile.dimension,
                    "height": pile.length,
                },
                "color": "#64748B",
                "layer": pile.layer,
            })

    # Maritime Navigation Elements (IFC4.3)
    light_colors = {
        "RED": "#EF4444",
        "GREEN": "#10B981",
        "WHITE": "#F8FAFC",
        "YELLOW": "#F59E0B",
    }
    for nav in getattr(resolved, "navigation_elements", []) or []:
        c = light_colors.get(nav.light_color.upper(), "#10B981")
        elements_data.append({
            "tag": nav.tag,
            "class": "IfcNavigationElement",
            "predefined_type": nav.predefined_type,
            "material": nav.element.material or f"NavAid {nav.light_color}",
            "position": [nav.position[0], nav.position[1], nav.position[2] + nav.focal_height / 2.0],
            "rotation": [0, 0, nav.rotation_angle],
            "dimensions": {
                "width": nav.buoy_diameter,
                "depth": nav.buoy_diameter,
                "height": nav.focal_height,
                "focal_height": nav.focal_height,
                "light_color": nav.light_color,
                "nominal_range_nm": nav.nominal_range_nm,
                "anchor_chain_length": nav.anchor_chain_length,
            },
            "color": c,
            "layer": nav.layer,
        })

    # Civil Infrastructure Bridge Parts (IFC4.3)
    for bp in getattr(resolved, "bridge_parts", []) or []:
        elements_data.append({
            "tag": bp.tag,
            "class": "IfcBridgePart",
            "predefined_type": bp.predefined_type,
            "material": bp.element.material or "Reinforced Concrete",
            "position": [bp.position[0], bp.position[1], bp.position[2] + bp.thickness / 2.0],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": bp.span_length,
                "depth": bp.width,
                "height": bp.thickness,
                "concrete_volume": bp.concrete_volume,
                "formwork_area": bp.formwork_area,
            },
            "color": "#38BDF8",
            "layer": bp.layer,
        })

    # Civil Marine Infrastructure Mooring Devices / Fenders / Bollards / Cleats (IFC4.3)
    for md in getattr(resolved, "mooring_devices", []) or []:
        is_bollard = str(md.predefined_type).upper() in ("BOLLARD", "CLEAT")
        h_val = float(md.height_m if md.height_m and md.height_m > 0 else 0.60) if is_bollard else md.height_m
        mat_default = "Cast Steel Grade 60-40-18" if is_bollard else "EPDM Marine Rubber"
        color_default = "#475569" if is_bollard else "#111827"
        w_val = float(md.base_plate_length) if is_bollard else md.length_m
        d_val = float(md.base_plate_width) if is_bollard else md.projection_m

        elements_data.append({
            "tag": md.tag,
            "class": "IfcMooringDevice",
            "predefined_type": md.predefined_type,
            "fender_type": md.fender_type,
            "bollard_type": md.bollard_type,
            "capacity_tons": md.capacity_tons,
            "anchor_bolts_count": md.anchor_bolts_count,
            "material": md.element.material or mat_default,
            "position": [md.position[0], md.position[1], md.position[2] + h_val / 2.0],
            "rotation": [0, 0, md.rotation],
            "dimensions": {
                "width": w_val,
                "depth": d_val,
                "height": h_val,
                "fender_type": md.fender_type,
                "bollard_type": md.bollard_type,
                "capacity_tons": md.capacity_tons,
                "anchor_bolts_count": md.anchor_bolts_count,
                "height_mm": md.height_mm,
                "length_mm": md.length_mm,
                "frontal_panel": md.frontal_panel,
                "frontal_panel_area": md.frontal_panel_area,
            },
            "color": color_default,
            "layer": md.layer,
        })

    # Discrete Accessories (IfcDiscreteAccessory)
    for da in getattr(resolved, "discrete_accessories", []) or []:
        elements_data.append({
            "tag": da.tag,
            "class": "IfcDiscreteAccessory",
            "predefined_type": da.predefined_type,
            "material": da.element.material or "Steel Accessory",
            "position": [da.position[0], da.position[1], da.position[2] + da.height / 2.0],
            "rotation": list(da.rotation) if da.rotation else [0, 0, 0],
            "dimensions": {
                "width": da.width,
                "depth": da.depth,
                "height": da.height,
            },
            "color": "#475569",
            "layer": da.layer,
        })

    # Civil Infrastructure Bearings (IFC4.3)
    for br in getattr(resolved, "bearings", []) or []:
        elements_data.append({
            "tag": br.tag,
            "class": "IfcBearing",
            "predefined_type": br.predefined_type,
            "material": br.element.material or "Elastomeric Rubber",
            "position": [br.position[0], br.position[1], br.position[2] + br.height / 2.0],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": br.width,
                "depth": br.depth,
                "height": br.height,
            },
            "color": "#1E293B",
            "layer": br.layer,
        })

    # Civil Pavements, Kerbs, Impact Protection, Facility Parts & Marine Facilities (IFC4.3)
    for pav in getattr(resolved, "pavements", []) or []:
        if pav.polygon and len(pav.polygon) >= 3:
            elements_data.append({
                "tag": pav.tag,
                "class": "IfcPavement",
                "predefined_type": pav.predefined_type,
                "material": pav.element.material or "Asphalt / Concrete Pavement",
                "geometry_type": "polygon",
                "points": pav.polygon,
                "color": "#334155" if pav.predefined_type == "FLEXIBLE" else "#94A3B8",
                "layer": pav.layer,
                "dimensions": {"width": pav.width, "depth": pav.length, "thickness": pav.thickness},
            })
        elif pav.centerline_points and len(pav.centerline_points) >= 2:
            p1, p2 = pav.centerline_points[0], pav.centerline_points[-1]
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            seg_len = math.hypot(dx, dy) or pav.length or 10.0
            elements_data.append({
                "tag": pav.tag,
                "class": "IfcPavement",
                "predefined_type": pav.predefined_type,
                "material": pav.element.material or "Pavement",
                "position": [(p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5, (p1[2] + p2[2]) * 0.5 + pav.thickness * 0.5],
                "rotation": [0, 0, math.atan2(dy, dx)],
                "dimensions": {"width": seg_len, "depth": pav.width or 7.0, "height": pav.thickness or 0.10},
                "color": "#334155",
                "layer": pav.layer,
            })

    for kerb in getattr(resolved, "kerbs", []) or []:
        pts = kerb.centerline_points
        if pts and len(pts) >= 2:
            elements_data.append({
                "tag": kerb.tag,
                "class": "IfcKerb",
                "predefined_type": kerb.predefined_type,
                "material": kerb.element.material or "Precast Concrete Kerb",
                "geometry_type": "line",
                "points": pts,
                "color": "#CBD5E1",
                "layer": kerb.layer,
                "dimensions": {"width": kerb.width, "height": kerb.height, "length": kerb.length},
            })

    for ip in getattr(resolved, "impact_protection_devices", []) or []:
        pts = ip.centerline_points
        if pts and len(pts) >= 2:
            elements_data.append({
                "tag": ip.tag,
                "class": "IfcImpactProtectionDevice",
                "predefined_type": ip.predefined_type,
                "material": ip.element.material or "Galvanized Steel / Elastomer",
                "geometry_type": "line",
                "points": pts,
                "color": "#F59E0B",
                "layer": ip.layer,
                "dimensions": {"width": ip.width, "height": ip.height, "length": ip.length},
            })

    for fp in getattr(resolved, "facility_parts", []) or []:
        fp_cls = getattr(fp.element, "class_", "IfcFacilityPart")
        elements_data.append({
            "tag": fp.tag,
            "class": fp_cls,
            "predefined_type": fp.predefined_type,
            "material": getattr(fp.element, "material", None) or "Civil Facility Part",
            "position": [fp.position[0], fp.position[1], fp.position[2] + 0.10],
            "rotation": [0, 0, math.radians(fp.rotation_angle or 0.0)],
            "dimensions": {"width": 6.0, "depth": 3.0, "height": 0.20},
            "color": "#64748B",
            "layer": fp.layer,
        })

    for mf in getattr(resolved, "marine_facilities", []) or []:
        if mf.boundary_coordinates and len(mf.boundary_coordinates) >= 3:
            elements_data.append({
                "tag": mf.tag,
                "class": "IfcMarineFacility",
                "predefined_type": mf.predefined_type,
                "material": "Marine Facility",
                "geometry_type": "polygon",
                "points": mf.boundary_coordinates,
                "color": "#0284C7",
                "transparent": True,
                "opacity": 0.35,
                "layer": mf.layer,
                "dimensions": {"thickness": 0.30},
            })
        else:
            elements_data.append({
                "tag": mf.tag,
                "class": "IfcMarineFacility",
                "predefined_type": mf.predefined_type,
                "material": "Marine Facility",
                "position": [mf.position[0], mf.position[1], mf.position[2] + 0.5],
                "rotation": [0, 0, 0],
                "dimensions": {"width": 12.0, "depth": 8.0, "height": 1.0},
                "color": "#0284C7",
                "layer": mf.layer,
            })

    for dc in getattr(resolved, "distribution_chamber_elements", []) or []:
        elements_data.append({
            "tag": dc.tag,
            "class": "IfcDistributionChamberElement",
            "predefined_type": dc.predefined_type,
            "material": dc.element.material or "Precast Concrete",
            "position": [dc.position[0], dc.position[1], dc.position[2] + dc.height / 2.0],
            "rotation": [0, 0, 0],
            "dimensions": {"width": dc.width, "depth": dc.length, "height": dc.height},
            "color": "#9CA3AF",
            "layer": dc.layer,
        })

    # Stormwater Box & Drainage Culverts (IFC4.3 IfcDistributionFlowElement)
    for dfe in getattr(resolved, "distribution_flow_elements", []) or []:
        cx = (dfe.start_point[0] + dfe.end_point[0]) / 2.0
        cy = (dfe.start_point[1] + dfe.end_point[1]) / 2.0
        cz = (dfe.start_point[2] + dfe.end_point[2]) / 2.0 + dfe.outer_height / 2.0
        elements_data.append({
            "tag": dfe.tag,
            "class": "IfcDistributionFlowElement",
            "predefined_type": dfe.predefined_type,
            "material": dfe.element.material or "Reinforced Concrete C30/37",
            "position": [cx, cy, cz],
            "rotation": [0, 0, dfe.rotation],
            "direction_vector_3d": dfe.direction_vector_3d,
            "dimensions": {
                "width": dfe.outer_width,
                "depth": dfe.outer_height,
                "length": dfe.length,
                "internal_span": dfe.internal_span,
                "internal_rise": dfe.internal_rise,
                "wall_thickness": dfe.wall_thickness,
                "slab_thickness": dfe.slab_thickness,
                "cell_count": dfe.cell_count,
                "slope_percent": dfe.slope_percent,
            },
            "color": "#0284C7",
            "layer": dfe.layer,
        })

    # Civil Earthworks Cut
    for cut in resolved.earthworks_cuts:
        cz = cut.position[2] - cut.depth / 2.0
        if cut.polygon and len(cut.polygon) >= 3:
            elements_data.append({
                "tag": cut.tag,
                "class": "IfcEarthworksCut",
                "predefined_type": cut.predefined_type,
                "material": cut.element.material or "Excavated Earth",
                "geometry_type": "polygon",
                "points": cut.polygon,
                "color": "#D97706",
                "transparent": True,
                "opacity": 0.50,
                "layer": cut.layer,
                "dimensions": {
                    "width": cut.width,
                    "length": cut.length,
                    "depth": cut.depth,
                    "cut_volume": cut.cut_volume,
                    "footprint_area": cut.footprint_area,
                },
            })
        else:
            elements_data.append({
                "tag": cut.tag,
                "class": "IfcEarthworksCut",
                "predefined_type": cut.predefined_type,
                "material": cut.element.material or "Excavated Earth",
                "position": [cut.position[0], cut.position[1], cz],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": cut.width,
                    "depth": cut.length,
                    "height": cut.depth,
                    "cut_volume": cut.cut_volume,
                    "footprint_area": cut.footprint_area,
                },
                "color": "#D97706",
                "transparent": True,
                "opacity": 0.50,
                "layer": cut.layer,
            })

    # Civil Earthworks Fill
    for fill in resolved.earthworks_fills:
        cz = fill.position[2] + fill.depth / 2.0
        if fill.polygon and len(fill.polygon) >= 3:
            elements_data.append({
                "tag": fill.tag,
                "class": "IfcEarthworksFill",
                "predefined_type": fill.predefined_type,
                "material": fill.element.material or "Compacted Soil",
                "geometry_type": "polygon",
                "points": fill.polygon,
                "color": "#8B5A2B",
                "transparent": True,
                "opacity": 0.85,
                "layer": fill.layer,
                "dimensions": {
                    "width": fill.width,
                    "length": fill.length,
                    "depth": fill.depth,
                    "fill_volume": fill.fill_volume,
                    "compacted_volume": fill.compacted_volume,
                    "surface_area": fill.surface_area,
                },
            })
        else:
            elements_data.append({
                "tag": fill.tag,
                "class": "IfcEarthworksFill",
                "predefined_type": fill.predefined_type,
                "material": fill.element.material or "Compacted Soil",
                "position": [fill.position[0], fill.position[1], cz],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": fill.width,
                    "depth": fill.length,
                    "height": fill.depth,
                    "fill_volume": fill.fill_volume,
                    "compacted_volume": fill.compacted_volume,
                    "surface_area": fill.surface_area,
                },
                "color": "#8B5A2B",
                "transparent": True,
                "opacity": 0.85,
                "layer": fill.layer,
            })

    # Geotechnical Strata
    for strat in resolved.geotechnical_strata:
        cz = strat.position[2] - strat.thickness / 2.0
        if strat.polygon and len(strat.polygon) >= 3:
            elements_data.append({
                "tag": strat.tag,
                "class": "IfcGeotechnicalStratum",
                "predefined_type": strat.predefined_type,
                "material": strat.element.material or f"Soil Stratum ({strat.soil_type})",
                "geometry_type": "polygon",
                "points": strat.polygon,
                "color": "#78350F",
                "transparent": True,
                "opacity": 0.60,
                "layer": strat.layer,
                "dimensions": {
                    "width": strat.width,
                    "length": strat.length,
                    "thickness": strat.thickness,
                    "volume": strat.volume,
                    "area": strat.area,
                },
            })
        else:
            elements_data.append({
                "tag": strat.tag,
                "class": "IfcGeotechnicalStratum",
                "predefined_type": strat.predefined_type,
                "material": strat.element.material or f"Soil Stratum ({strat.soil_type})",
                "position": [strat.position[0], strat.position[1], cz],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": strat.width,
                    "depth": strat.length,
                    "height": strat.thickness,
                    "volume": strat.volume,
                    "area": strat.area,
                },
                "color": "#78350F",
                "transparent": True,
                "opacity": 0.60,
                "layer": strat.layer,
            })

    # Soil
    for soil in resolved.soils:
        cz = soil.position[2] - soil.thickness / 2.0
        if soil.polygon and len(soil.polygon) >= 3:
            elements_data.append({
                "tag": soil.tag,
                "class": "IfcSoil",
                "soil_type": soil.soil_type,
                "material": soil.element.material or f"Soil ({soil.soil_type})",
                "geometry_type": "polygon",
                "points": soil.polygon,
                "color": "#9A3412",
                "transparent": True,
                "opacity": 0.65,
                "layer": soil.layer,
                "dimensions": {
                    "width": soil.width,
                    "length": soil.length,
                    "thickness": soil.thickness,
                    "volume": soil.volume,
                    "area": soil.area,
                    "density_kg_m3": soil.density_kg_m3,
                },
            })
        else:
            elements_data.append({
                "tag": soil.tag,
                "class": "IfcSoil",
                "soil_type": soil.soil_type,
                "material": soil.element.material or f"Soil ({soil.soil_type})",
                "position": [soil.position[0], soil.position[1], cz],
                "rotation": [0, 0, 0],
                "dimensions": {
                    "width": soil.width,
                    "depth": soil.length,
                    "height": soil.thickness,
                    "volume": soil.volume,
                    "area": soil.area,
                    "density_kg_m3": soil.density_kg_m3,
                },
                "color": "#9A3412",
                "transparent": True,
                "opacity": 0.65,
                "layer": soil.layer,
            })

    # Civil Retaining Walls
    for rw in resolved.retaining_walls:
        dx = rw.end_point[0] - rw.start_point[0]
        dy = rw.end_point[1] - rw.start_point[1]
        angle = math.atan2(dy, dx)
        cx = (rw.start_point[0] + rw.end_point[0]) / 2.0
        cy = (rw.start_point[1] + rw.end_point[1]) / 2.0
        cz_stem = rw.start_point[2] + rw.footing_thickness + rw.stem_height / 2.0
        cz_footing = rw.start_point[2] + rw.footing_thickness / 2.0

        # Stem Mesh
        elements_data.append({
            "tag": f"{rw.tag}-Stem",
            "class": "IfcRetainingWall",
            "predefined_type": rw.predefined_type,
            "material": rw.element.material,
            "position": [cx, cy, cz_stem],
            "rotation": [0, 0, angle],
            "dimensions": {
                "length": rw.length,
                "thickness": rw.stem_thickness,
                "height": rw.stem_height,
                "concrete_volume": rw.concrete_volume,
                "formwork_area": rw.formwork_area,
            },
            "color": "#64748B",
            "layer": rw.layer,
        })

        # Base Footing Slab Mesh
        elements_data.append({
            "tag": f"{rw.tag}-Footing",
            "class": "IfcRetainingWall",
            "predefined_type": rw.predefined_type,
            "material": rw.element.material,
            "position": [cx, cy, cz_footing],
            "rotation": [0, 0, angle],
            "dimensions": {
                "length": rw.length,
                "thickness": rw.footing_base_width,
                "height": rw.footing_thickness,
            },
            "color": "#475569",
            "layer": rw.layer,
        })

    # Plates
    for plate in resolved.plates:
        rot = [0.0, 0.0, 0.0]
        if plate.rotation:
            rot = [math.radians(plate.rotation[0]), math.radians(plate.rotation[1]), math.radians(plate.rotation[2])]

        p_type = plate.element.predefined_type
        is_glass = p_type == "CURTAIN_PANEL" or "glass" in (plate.element.material or "").lower()
        color = "#00FFFF" if is_glass else ("#94A3B8" if p_type in ("FLANGE_PLATE", "BASE_PLATE") else "#E2E8F0")

        if plate.polygon and len(plate.polygon) >= 3:
            elements_data.append({
                "tag": plate.tag,
                "class": "IfcPlate",
                "material": plate.element.material,
                "geometry_type": "polygon",
                "points": plate.polygon,
                "color": color,
                "layer": plate.layer,
                "transparent": is_glass,
                "opacity": 0.55 if is_glass else 1.0,
                "dimensions": {
                    "area": plate.area,
                    "thickness": plate.thickness,
                    "weight": plate.weight,
                },
            })
        else:
            cz = plate.position[2] + plate.thickness / 2.0
            elements_data.append({
                "tag": plate.tag,
                "class": "IfcPlate",
                "material": plate.element.material,
                "position": [plate.position[0], plate.position[1], cz],
                "rotation": rot,
                "dimensions": {
                    "width": plate.width,
                    "depth": plate.depth,
                    "height": plate.thickness,
                    "area": plate.area,
                    "weight": plate.weight,
                },
                "color": color,
                "transparent": is_glass,
                "opacity": 0.55 if is_glass else 1.0,
                "layer": plate.layer,
            })

    # Custom Elements
    for custom in resolved.custom_elements:
        tag_upper = custom.tag.upper()
        tag_lower = custom.tag.lower()
        layer_lower = (custom.layer or "").lower()
        rot = list(custom.rotation) if custom.rotation else [0.0, 0.0, 0.0]

        if custom.resolved_solid:
            s = custom.resolved_solid
            if isinstance(s, ResolvedSweptDisk):
                is_fit = "fitting" in layer_lower or "fitting" in tag_lower or any(kw in tag_lower for kw in ["elbow", "tee", "transition", "bend", "reducer", "cross"])
                elem_dict = {
                    "tag": custom.tag,
                    "class": "IfcFlowFitting" if is_fit else "IfcCustomElement",
                    "geometry_type": "swept_disk",
                    "material": "Swept Disk Asset",
                    "position": list(s.centroid),
                    "points": list(s.directrix),
                    "radius": s.radius,
                    "inner_radius": s.inner_radius,
                    "color": "#0284C7" if is_fit else "#38BDF8",
                    "layer": custom.layer,
                    "dimensions": s.bounding_box,
                }
                elements_data.append(elem_dict)
                continue
            elif isinstance(s, ResolvedRevolvedArea):
                prof_dim = extract_profile_viewer_dim(s.profile, 1.0, is_column=True)
                elem_dict = {
                    "tag": custom.tag,
                    "class": "IfcCustomElement",
                    "geometry_type": "revolved_area",
                    "material": "Revolved Asset",
                    "position": list(custom.position),
                    "profile": prof_dim,
                    "axis_point": list(s.axis_point),
                    "axis_direction": list(s.axis_direction),
                    "revolution_angle": s.revolution_angle,
                    "color": "#A855F7",
                    "layer": custom.layer,
                    "dimensions": s.bounding_box,
                }
                elements_data.append(elem_dict)
                continue

        if custom.dimensions:
            w = custom.dimensions.width
            d = custom.dimensions.depth if custom.dimensions.depth is not None else 0.8
            h = custom.dimensions.height
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
            if "mirror" in tag_lower:
                color = "#BAE6FD"
            elif "ply" in tag_lower or "plywood" in tag_lower:
                color = "#C29B61"
            elif "tile" in tag_lower or "granito" in tag_lower:
                color = "#E2E8F0"
            elif "glass" in tag_lower or "glass" in layer_lower or "railing" in tag_lower or "railing" in layer_lower:
                color = "#90CAF9"
            elif "furniture" in layer_lower or any(kw in tag_lower for kw in ["chair", "desk", "table", "bed", "sofa", "cabinet"]):
                color = "#D4A373" if any(kw in tag_lower for kw in ["desk", "table"]) else ("#C5A880" if "bed" in tag_lower else "#B58A63")
            elif any(kw in tag_lower for kw in ["water closet", "wc", "lavatory", "sink", "bath tub", "bathtub", "shower"]) or "sanitary" in layer_lower:
                color = "#FFFFFF"
            elif any(kw in layer_lower for kw in ["duct", "hvac"]):
                color = "#CBD5E1"
            elif any(kw in layer_lower for kw in ["electrical", "elec"]):
                color = "#FDE047" if "light" in tag_lower else "#F97316"
            elif any(kw in layer_lower for kw in ["pipe", "plumbing"]):
                color = "#0284C7" if "cold" in tag_lower else ("#EF4444" if "hot" in tag_lower else "#64748B")
            elif any(kw in layer_lower for kw in ["controls", "control"]):
                color = "#3B82F6"
            else:
                color = "#9370DB" if "furniture" in layer_lower else "#808080"
        elif "F2" in tag_upper or "FOOTING" in tag_upper:
            w, d, h = 0.9, 0.9, 0.35
            pos = [custom.position[0], custom.position[1], custom.position[2] - h / 2.0]
            color = "#64748B"
        elif "PIN" in tag_upper:
            w, d, h = 0.35, 0.35, 0.8
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
            color = "#E63946"
        elif "TRUSS" in tag_upper:
            w, d, h = 5.5, 0.8, 3.8
            pos = [custom.position[0] - w / 2.0, custom.position[1], custom.position[2] + h / 2.0]
            color = "#2A6F97"
        elif "LINE" in tag_upper or "BOUNDARY" in tag_upper:
            w, d, h = 134.0, 40.0, 0.05
            pos = [67.0, 20.0, 0.025]
            color = "#FFB703"
        elif "furniture" in layer_lower or any(kw in tag_lower for kw in ["chair", "desk", "table", "bed", "sofa", "cabinet", "shelf", "credenza", "counter"]):
            if "bed" in tag_lower:
                w, d, h = 2.0, 1.6, 0.55
                color = "#C5A880"
            elif any(kw in tag_lower for kw in ["desk", "table"]):
                w, d, h = 1.4, 0.75, 0.75
                color = "#D4A373"
            elif "chair" in tag_lower:
                w, d, h = 0.5, 0.5, 0.85
                color = "#8D99AE"
            elif any(kw in tag_lower for kw in ["sofa", "couch"]):
                w, d, h = 1.8, 0.85, 0.75
                color = "#6C757D"
            elif any(kw in tag_lower for kw in ["cabinet", "credenza", "shelf"]):
                h_val = 1.9 if "tall" in tag_lower else 0.9
                w, d, h = 0.8, 0.55, h_val
                color = "#8C6D53"
            elif "counter" in tag_lower:
                w, d, h = 1.2, 0.6, 0.85
                color = "#A3B18A"
            else:
                w, d, h = 0.6, 0.6, 0.75
                color = "#B58A63"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        elif any(kw in tag_lower for kw in ["water closet", "wc", "lavatory", "sink", "bath tub", "bathtub", "shower"]) or "sanitary" in layer_lower:
            if any(kw in tag_lower for kw in ["water closet", "wc"]):
                w, d, h = 0.45, 0.70, 0.75
                color = "#FFFFFF"
            elif any(kw in tag_lower for kw in ["lavatory", "sink"]):
                w, d, h = 0.60, 0.50, 0.82
                color = "#F8FAFC"
            elif any(kw in tag_lower for kw in ["bath tub", "bathtub"]):
                w, d, h = 1.52, 0.76, 0.52
                color = "#FFFFFF"
            elif "shower" in tag_lower:
                w, d, h = 0.90, 0.90, 2.00
                color = "#E2E8F0"
            else:
                w, d, h = 0.5, 0.5, 0.6
                color = "#FFFFFF"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        elif any(kw in layer_lower for kw in ["electrical", "elec"]) or any(kw in tag_lower for kw in ["light", "sconce", "pendant", "panelboard", "receptacle", "conduit", "emt"]):
            if any(kw in tag_lower for kw in ["light", "sconce", "pendant"]):
                w, d, h = 0.25, 0.25, 0.25
                color = "#FDE047"
            elif "panelboard" in tag_lower:
                w, d, h = 0.45, 0.15, 0.65
                color = "#475569"
            elif any(kw in tag_lower for kw in ["receptacle", "switch"]):
                w, d, h = 0.08, 0.05, 0.12
                color = "#F1F5F9"
            elif any(kw in tag_lower for kw in ["conduit", "emt"]):
                w, d, h = 0.05, 0.05, 0.05
                color = "#F97316"
            else:
                w, d, h = 0.2, 0.2, 0.2
                color = "#F59E0B"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        elif any(kw in layer_lower for kw in ["duct", "hvac"]) or any(kw in tag_lower for kw in ["duct", "mechanical pipe"]):
            if "duct" in tag_lower:
                w, d, h = 0.35, 0.35, 0.25
                color = "#CBD5E1"
            elif "mechanical pipe" in tag_lower:
                w, d, h = 0.08, 0.08, 0.08
                color = "#10B981"
            else:
                w, d, h = 0.25, 0.25, 0.20
                color = "#94A3B8"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        elif any(kw in layer_lower for kw in ["pipe", "plumbing"]) or any(kw in tag_lower for kw in ["cold water", "hot water", "waste", "soil", "pvc"]):
            if "cold water" in tag_lower:
                w, d, h = 0.06, 0.06, 0.06
                color = "#0284C7"
            elif "hot water" in tag_lower:
                w, d, h = 0.06, 0.06, 0.06
                color = "#EF4444"
            elif any(kw in tag_lower for kw in ["waste", "soil"]):
                w, d, h = 0.10, 0.10, 0.10
                color = "#64748B"
            elif "pvc" in tag_lower:
                w, d, h = 0.08, 0.08, 0.08
                color = "#0EA5E9"
            else:
                w, d, h = 0.06, 0.06, 0.06
                color = "#38BDF8"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        elif "fitting" in layer_lower or any(kw in tag_lower for kw in ["elbow", "tee", "transition", "bend"]):
            w, d, h = 0.08, 0.08, 0.08
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
            color = "#475569"
        elif any(kw in layer_lower for kw in ["stair", "railing"]):
            if "railing" in tag_lower or "railing" in layer_lower:
                w, d, h = 0.08, 1.20, 0.90
                color = "#334155"
            else:
                w, d, h = 1.00, 2.50, 1.50
                color = "#A0522D"
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
        else:
            w, d, h = 0.3, 0.3, 0.3
            pos = [custom.position[0], custom.position[1], custom.position[2] + h / 2.0]
            color = "#A855F7"

        elem_dict = {
            "tag": custom.tag,
            "class": "IfcCustomElement",
            "source": custom.element.source if custom.element and hasattr(custom.element, "source") else None,
            "material": "Custom Asset",
            "position": pos,
            "rotation": rot,
            "dimensions": {
                "width": w,
                "depth": d,
                "height": h,
            },
            "color": color,
            "layer": custom.layer,
        }
        if "furniture" in layer_lower or any(kw in tag_lower for kw in ["chair", "desk", "table", "bed", "sofa", "cabinet"]):
            furn_type = "furniture"
            if any(kw in tag_lower for kw in ["desk", "table"]):
                furn_type = "table"
            elif any(kw in tag_lower for kw in ["chair", "seat", "bench"]):
                furn_type = "chair"
            elif any(kw in tag_lower for kw in ["sofa", "couch"]):
                furn_type = "sofa"
            elif "bed" in tag_lower:
                furn_type = "bed"
            elem_dict["furniture_type"] = furn_type
        if "glass" in tag_lower or "glass" in layer_lower:
            elem_dict["transparent"] = True
            elem_dict["opacity"] = 0.45
        elements_data.append(elem_dict)

    # Coverings
    for cov in resolved.coverings:
        c_type = cov.covering_type
        cov_layer = cov.layer or ""
        if cov_layer.startswith("architecture/coverings/"):
            cov_layer = cov_layer.replace("architecture/coverings/", "architecture/finishes/")
        elif not cov_layer or cov_layer in ("architecture/coverings", "architecture/finishes"):
            cov_layer = f"architecture/finishes/{c_type.lower()}"

        if c_type == "CEILING":
            c_th = "Ceiling"
            color = "#EDE8F5" if "GYPSUM" in (cov.element.material or "") else ("#E2E8F0" if "TBAR" in (cov.element.material or "") else "#D1D5DB")
            opacity = 0.50
        elif c_type == "FLOORING":
            c_th = "Flooring"
            color = "#CBD5E1"
            opacity = 0.85
        elif c_type == "SKIRTING":
            c_th = "Skirting"
            color = "#B45309"
            opacity = 1.0
        elif c_type == "CLADDING":
            c_th = "Cladding"
            color = "#D97706"
            opacity = 1.0
        else:
            c_th = f"Finish ({c_type})"
            color = "#E5E7EB"
            opacity = 0.70

        if c_type == "SKIRTING":
            sk_height = 0.10
            sk_depth = cov.thickness if cov.thickness > 0 else 0.015
            pts = cov.polygon or []
            n_pts = len(pts)
            if n_pts >= 2:
                n_segs = n_pts if n_pts >= 3 else 1
                for i in range(n_segs):
                    p1 = pts[i]
                    p2 = pts[(i + 1) % n_pts] if n_pts >= 3 else pts[1]
                    dx = p2[0] - p1[0]
                    dy = p2[1] - p1[1]
                    seg_len = math.hypot(dx, dy)
                    if seg_len <= 1e-4:
                        continue
                    angle = math.atan2(dy, dx)
                    cx = (p1[0] + p2[0]) / 2.0
                    cy = (p1[1] + p2[1]) / 2.0
                    cz = (p1[2] + p2[2]) / 2.0 + sk_height / 2.0

                    tag_val = f"{cov.tag}-Seg-{i+1}" if n_segs > 1 else cov.tag
                    elements_data.append({
                        "tag": tag_val,
                        "class": "IfcCovering",
                        "material": cov.element.material,
                        "position": [cx, cy, cz],
                        "rotation": [0, 0, angle],
                        "dimensions": {
                            "length": seg_len,
                            "thickness": sk_depth,
                            "height": sk_height,
                        },
                        "color": color,
                        "layer": cov_layer,
                        "covering_type": c_type,
                        "member_name": f"{c_th} - {cov.element.material}",
                    })
            else:
                w = math.sqrt(cov.area) if cov.area > 0 else (cov.perimeter or 2.0)
                elements_data.append({
                    "tag": cov.tag,
                    "class": "IfcCovering",
                    "material": cov.element.material,
                    "position": [cov.center[0], cov.center[1], cov.center[2] + sk_height / 2.0],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "length": w,
                        "thickness": sk_depth,
                        "height": sk_height,
                        "area": cov.area,
                        "length_total": cov.perimeter if cov.perimeter > 0 else None,
                    },
                    "color": color,
                    "layer": cov_layer,
                    "covering_type": c_type,
                    "member_name": f"{c_th} - {cov.element.material}",
                })

        elif c_type == "CLADDING":
            cl_depth = cov.thickness if cov.thickness > 0 else 0.015
            pts = cov.polygon or []
            n_pts = len(pts)

            z_vals = [p[2] for p in pts] if pts else []
            is_vertical_poly = bool(z_vals and (max(z_vals) - min(z_vals) > 0.1))

            if n_pts >= 3 and is_vertical_poly:
                elements_data.append({
                    "tag": cov.tag,
                    "class": "IfcCovering",
                    "material": cov.element.material,
                    "geometry_type": "polygon",
                    "points": cov.polygon,
                    "color": color,
                    "layer": cov_layer,
                    "covering_type": c_type,
                    "member_name": f"{c_th} - {cov.element.material}",
                    "dimensions": {
                        "area": cov.area,
                        "thickness": cov.thickness,
                    },
                })
            elif n_pts >= 2:
                cl_height = 2.70
                if cov.area > 0 and cov.perimeter > 0:
                    calc_h = cov.area / cov.perimeter
                    if 0.5 <= calc_h <= 6.0:
                        cl_height = calc_h

                n_segs = n_pts if n_pts >= 3 else 1
                for i in range(n_segs):
                    p1 = pts[i]
                    p2 = pts[(i + 1) % n_pts] if n_pts >= 3 else pts[1]
                    dx = p2[0] - p1[0]
                    dy = p2[1] - p1[1]
                    seg_len = math.hypot(dx, dy)
                    if seg_len <= 1e-4:
                        continue
                    angle = math.atan2(dy, dx)
                    cx = (p1[0] + p2[0]) / 2.0
                    cy = (p1[1] + p2[1]) / 2.0
                    cz = (p1[2] + p2[2]) / 2.0 + cl_height / 2.0

                    tag_val = f"{cov.tag}-Seg-{i+1}" if n_segs > 1 else cov.tag
                    elements_data.append({
                        "tag": tag_val,
                        "class": "IfcCovering",
                        "material": cov.element.material,
                        "position": [cx, cy, cz],
                        "rotation": [0, 0, angle],
                        "dimensions": {
                            "length": seg_len,
                            "thickness": cl_depth,
                            "height": cl_height,
                        },
                        "color": color,
                        "layer": cov_layer,
                        "covering_type": c_type,
                        "member_name": f"{c_th} - {cov.element.material}",
                    })
            else:
                w = math.sqrt(cov.area) if cov.area > 0 else 2.0
                cl_height = 2.70
                elements_data.append({
                    "tag": cov.tag,
                    "class": "IfcCovering",
                    "material": cov.element.material,
                    "position": [cov.center[0], cov.center[1], cov.center[2] + cl_height / 2.0],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "width": w,
                        "depth": w,
                        "height": cl_height,
                        "area": cov.area,
                    },
                    "color": color,
                    "layer": cov_layer,
                    "covering_type": c_type,
                    "member_name": f"{c_th} - {cov.element.material}",
                })

        else:
            if cov.polygon and len(cov.polygon) >= 3:
                xs = [pt[0] for pt in cov.polygon]
                ys = [pt[1] for pt in cov.polygon]
                min_x, max_x = min(xs), max(xs)
                min_y, max_y = min(ys), max(ys)
                w = max_x - min_x
                d = max_y - min_y
                h = cov.thickness if cov.thickness > 0 else 0.015
                cx = (min_x + max_x) / 2.0
                cy = (min_y + max_y) / 2.0
                cz = cov.center[2] + h / 2.0

                elements_data.append({
                    "tag": cov.tag,
                    "class": "IfcCovering",
                    "material": cov.element.material,
                    "position": [cx, cy, cz],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "width": w,
                        "depth": d,
                        "height": h,
                        "polygon": [[pt[0], pt[1]] for pt in cov.polygon],
                        "area": cov.area,
                    },
                    "color": color,
                    "layer": cov_layer,
                    "covering_type": c_type,
                    "member_name": f"{c_th} - {cov.element.material}",
                    "transparent": True,
                    "opacity": opacity,
                })
            else:
                w = math.sqrt(cov.area) if cov.area > 0 else 2.0
                elements_data.append({
                    "tag": cov.tag,
                    "class": "IfcCovering",
                    "material": cov.element.material,
                    "position": [cov.center[0], cov.center[1], cov.center[2]],
                    "rotation": [0, 0, 0],
                    "dimensions": {
                        "width": w,
                        "depth": w,
                        "height": cov.thickness,
                        "area": cov.area,
                        "length": cov.perimeter if cov.perimeter > 0 else None,
                    },
                    "color": color,
                    "layer": cov_layer,
                    "covering_type": c_type,
                    "member_name": f"{c_th} - {cov.element.material}",
                    "transparent": True,
                    "opacity": opacity,
                })

    # MEP Elements: Pipes
    # Precompute clean L-corner butt-joins for rain gutters (extend winner +w/2, trim loser -w/2 with open end)
    gutter_joins: Dict[str, Dict[str, Any]] = {}
    gutter_info: List[Tuple[Any, float, float, float, float]] = []
    for p in resolved.pipes:
        if "GUTTER" in (p.tag or "").upper() and p.waypoints and len(p.waypoints) >= 2:
            p0, p1 = p.waypoints[0], p.waypoints[-1]
            dx_g, dy_g = p1[0] - p0[0], p1[1] - p0[1]
            glen = math.hypot(dx_g, dy_g)
            if glen > 1e-4:
                gw = p.nominal_diameter or 0.40
                gutter_joins[p.tag] = {"start_ext": 0.0, "end_ext": 0.0, "open_start": False, "open_end": False}
                gutter_info.append((p, dx_g / glen, dy_g / glen, glen, gw))

    for a_i in range(len(gutter_info)):
        pa, uxa, uya, lena, wa = gutter_info[a_i]
        a0, a1 = pa.waypoints[0], pa.waypoints[-1]
        for b_i in range(a_i + 1, len(gutter_info)):
            pb, uxb, uyb, lenb, wb = gutter_info[b_i]
            if abs(a0[2] - pb.waypoints[0][2]) > 0.15:
                continue
            if abs(uxa * uxb + uya * uyb) > 0.7:
                continue
            b0, b1 = pb.waypoints[0], pb.waypoints[-1]
            for ep_a, pta in ((0, a0), (1, a1)):
                for ep_b, ptb in ((0, b0), (1, b1)):
                    if math.hypot(pta[0] - ptb[0], pta[1] - ptb[1]) <= 0.05:
                        key_a = "start_ext" if ep_a == 0 else "end_ext"
                        key_b = "start_ext" if ep_b == 0 else "end_ext"
                        open_b = "open_start" if ep_b == 0 else "open_end"
                        gutter_joins[pa.tag][key_a] = max(gutter_joins[pa.tag][key_a], wb / 2.0)
                        gutter_joins[pb.tag][key_b] = min(gutter_joins[pb.tag][key_b], -wa / 2.0)
                        gutter_joins[pb.tag][open_b] = True

    for pipe in resolved.pipes:
        pipe_pts = [list(pt) for pt in pipe.waypoints] if pipe.waypoints else []
        gj = gutter_joins.get(pipe.tag)
        if gj and len(pipe_pts) >= 2:
            p0, p1 = pipe_pts[0], pipe_pts[-1]
            dx_g, dy_g = p1[0] - p0[0], p1[1] - p0[1]
            glen = math.hypot(dx_g, dy_g)
            if glen > 1e-4:
                ux_g, uy_g = dx_g / glen, dy_g / glen
                s_ext, e_ext = gj["start_ext"], gj["end_ext"]
                pipe_pts[0] = [p0[0] - ux_g * s_ext, p0[1] - uy_g * s_ext, p0[2]]
                pipe_pts[-1] = [p1[0] + ux_g * e_ext, p1[1] + uy_g * e_ext, p1[2]]
        sys_th = {
            "COLD_WATER": "Cold Water",
            "HOT_WATER": "Hot Water",
            "SOIL": "Soil Pipe",
            "WASTE": "Waste Pipe",
            "VENT": "Vent Pipe",
            "DRAINAGE": "Drainage",
            "REFRIGERANT": "Refrigerant Pipe",
            "CONDENSATE": "AC Condensate Drain",
        }.get(pipe.system_type, pipe.system_type)

        elements_data.append({
            "tag": pipe.tag,
            "class": "IfcPipeSegment",
            "geometry_type": "line",
            "points": pipe_pts,
            "open_start": bool(gj and gj["open_start"]),
            "open_end": bool(gj and gj["open_end"]),
            "color": pipe.color,
            "linewidth": 4,
            "layer": pipe.layer,
            "system_type": pipe.system_type,
            "system_name_th": sys_th,
            "material": pipe.element.material or ("PPR" if pipe.system_type == "COLD_WATER" else "PVC"),
            "dimensions": {
                "length": pipe.length,
                "diameter": pipe.nominal_diameter,
                "slope": pipe.slope,
            },
            "fittings_count": pipe.fittings_count,
        })

    # MEP Elements: Conduits
    for conduit in resolved.conduits:
        sys_th = {
            "POWER": "Power Conduit",
            "LIGHTING": "Lighting Conduit",
            "MAIN_FEEDER": "Main Feeder",
            "COMMUNICATION": "Telecom / LAN",
            "SOLAR": "Solar PV Conduit",
        }.get(conduit.system_type, conduit.system_type)

        elements_data.append({
            "tag": conduit.tag,
            "class": "IfcCableCarrierSegment",
            "geometry_type": "line",
            "points": conduit.waypoints,
            "color": conduit.color,
            "linewidth": 3,
            "layer": conduit.layer,
            "system_type": conduit.system_type,
            "system_name_th": sys_th,
            "material": conduit.element.material or "EMT / PVC",
            "dimensions": {
                "length": conduit.length,
                "diameter": conduit.nominal_diameter,
            },
            "fittings_count": conduit.fittings_count,
        })

    # MEP Elements: Sanitary Terminals
    for term in resolved.sanitary_terminals:
        type_th = {
            "WATER_CLOSET": "Water Closet (WC)",
            "WATERCLOSET": "Water Closet (WC)",
            "LAVATORY": "Lavatory / Basin",
            "WASHHANDBASIN": "Wash Hand Basin",
            "URINAL": "Urinal",
            "SHOWER": "Shower",
            "BATH": "Bathtub",
            "BIDET": "Bidet",
            "KITCHEN_SINK": "Kitchen Sink",
            "SINK": "Sink",
            "FLOOR_DRAIN": "Floor Drain",
            "GREASE_TRAP": "Grease Trap",
            "SEPTIC_TANK": "Septic Tank",
            "WATER_TANK": "Water Storage Tank",
            "WATER_PUMP": "Water Booster Pump",
        }.get(term.terminal_type, term.terminal_type)

        elem_dict = {
            "tag": term.tag,
            "class": "IfcSanitaryTerminal",
            "material": term.element.material or "Sanitary Ware",
            "position": [
                term.position[0],
                term.position[1],
                term.position[2] + term.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(term.rotation)],
            "dimensions": {
                "width": term.dimensions[0],
                "depth": term.dimensions[1],
                "height": term.dimensions[2],
            },
            "color": term.color,
            "layer": term.layer,
            "fixture_type": term.terminal_type,
            "predefined_type": term.predefined_type,
            "fixture_name_th": type_th,
        }
        if term.element.cold_water_inlet_diameter or term.element.hot_water_inlet_diameter or term.element.waste_outlet_diameter:
            elem_dict["ports"] = {
                "cold_water_in": term.element.cold_water_inlet_diameter,
                "hot_water_in": term.element.hot_water_inlet_diameter,
                "waste_out": term.element.waste_outlet_diameter,
            }
        elements_data.append(elem_dict)

    # MEP Elements: Waste Terminals
    for term in resolved.waste_terminals:
        type_th = {
            "FLOORDRAIN": "Floor Drain",
            "FLOOR_DRAIN": "Floor Drain",
            "FLOORTRAP": "Floor Trap",
            "GULLYSUMP": "Gully Sump",
            "GREASEINTERCEPTOR": "Grease Interceptor / Trap",
            "GREASE_TRAP": "Grease Trap",
            "ROOFDRAIN": "Roof Drain",
        }.get(term.terminal_type, term.terminal_type)

        elem_dict = {
            "tag": term.tag,
            "class": "IfcWasteTerminal",
            "material": term.element.material or "Drainage Fixture",
            "position": [
                term.position[0],
                term.position[1],
                term.position[2] + term.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(term.rotation)],
            "dimensions": {
                "width": term.dimensions[0],
                "depth": term.dimensions[1],
                "height": term.dimensions[2],
            },
            "color": term.color,
            "layer": term.layer,
            "fixture_type": term.terminal_type,
            "predefined_type": term.predefined_type,
            "fixture_name_th": type_th,
        }
        if term.element.waste_outlet_diameter:
            elem_dict["ports"] = {
                "waste_out": term.element.waste_outlet_diameter,
            }
        elements_data.append(elem_dict)

    # MEP Elements: Distribution Boards
    for board in resolved.distribution_boards:
        b_th = f"Distribution Panel ({board.board_type})"
        ifc_cls = getattr(board.element, "class_", "IfcDistributionBoard")
        elements_data.append({
            "tag": board.tag,
            "class": ifc_cls,
            "material": board.element.material or "Enclosure Box",
            "position": [
                board.position[0],
                board.position[1],
                board.position[2] + board.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(board.rotation)],
            "dimensions": {
                "width": board.dimensions[0],
                "depth": board.dimensions[1],
                "height": board.dimensions[2],
            },
            "color": board.color,
            "layer": board.layer,
            "board_type": board.board_type,
            "circuits_count": board.circuits_count,
            "voltage": board.voltage,
            "phases": board.phases,
            "main_breaker_rating_amperes": board.main_breaker_rating_amperes,
            "poles_count": board.poles_count or board.circuits_count,
            "predefined_type": board.predefined_type,
            "fixture_name_th": b_th,
        })

    # MEP Elements: Lighting Fixtures
    for light in resolved.light_fixtures:
        l_th = {
            "DOWNLIGHT": "Downlight",
            "LED_TUBE": "LED Tube / Batten",
            "PENDANT": "Pendant Lamp",
            "WALL_LAMP": "Wall Lamp",
            "FLOODLIGHT": "Floodlight",
            "POINTSOURCE": "Point Source Light",
            "DIRECTIONSOURCE": "Directional Light",
            "SECURITYLIGHTING": "Emergency / Security Light",
        }.get(light.fixture_type, light.fixture_type)

        elements_data.append({
            "tag": light.tag,
            "class": "IfcLightFixture",
            "material": light.element.material or "Lighting Fixture",
            "position": [
                light.position[0],
                light.position[1],
                light.position[2] - light.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": light.dimensions[0],
                "depth": light.dimensions[1],
                "height": light.dimensions[2],
            },
            "color": light.color,
            "layer": light.layer,
            "fixture_type": light.fixture_type,
            "wattage": light.power_watts or light.wattage,
            "power_watts": light.power_watts or light.wattage,
            "luminous_flux_lumens": light.luminous_flux_lumens,
            "color_temperature_kelvin": light.color_temperature_kelvin,
            "predefined_type": light.predefined_type,
            "fixture_name_th": l_th,
        })

    # MEP Elements: Switches
    for sw in resolved.switches:
        s_th = f"Switch {sw.gangs}-Gang ({sw.switch_type})"
        elements_data.append({
            "tag": sw.tag,
            "class": "IfcSwitchingDevice",
            "material": sw.element.material or "Polycarbonate",
            "position": [
                sw.position[0],
                sw.position[1],
                sw.position[2] + sw.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": sw.dimensions[0],
                "depth": sw.dimensions[1],
                "height": sw.dimensions[2],
            },
            "color": sw.color,
            "layer": sw.layer,
            "switch_type": sw.switch_type,
            "gangs": sw.gangs,
            "fixture_name_th": s_th,
        })

    # MEP Elements: Outlets
    for out in resolved.outlets:
        o_th = f"Power Outlet ({out.outlet_type})"
        elements_data.append({
            "tag": out.tag,
            "class": "IfcOutlet",
            "material": out.element.material or "Polycarbonate",
            "position": [
                out.position[0],
                out.position[1],
                out.position[2] + out.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, 0],
            "dimensions": {
                "width": out.dimensions[0],
                "depth": out.dimensions[1],
                "height": out.dimensions[2],
            },
            "color": out.color,
            "layer": out.layer,
            "outlet_type": out.outlet_type,
            "predefined_type": out.predefined_type,
            "gangs": out.gangs,
            "fixture_name_th": o_th,
        })

    # MEP Elements: Ducts
    for duct in resolved.ducts:
        sys_th = {
            "SUPPLY_AIR": "Supply Air Duct",
            "RETURN_AIR": "Return Air Duct",
            "EXHAUST_AIR": "Exhaust Air Duct",
            "FRESH_AIR": "Fresh Air Duct",
        }.get(duct.system_type, duct.system_type)

        elements_data.append({
            "tag": duct.tag,
            "class": "IfcDuctSegment",
            "geometry_type": "line",
            "points": duct.waypoints,
            "color": duct.color,
            "linewidth": 4,
            "layer": duct.layer,
            "system_type": duct.system_type,
            "system_name_th": sys_th,
            "material": duct.element.material or "Galvanized Steel / Aluminum",
            "dimensions": {
                "length": duct.length,
                "width": duct.width,
                "height": duct.height,
            },
            "fittings_count": duct.fittings_count,
        })

    # MEP Elements: Air Terminals
    for air in resolved.air_terminals:
        type_th = {
            "EXHAUST_FAN_CEILING": "Ceiling Exhaust Fan",
            "EXHAUST_FAN_WALL": "Wall Exhaust Fan",
            "KITCHEN_HOOD": "Kitchen Range Hood",
            "DIFFUSER": "Supply Diffuser",
            "GRILLE": "Return Grille / Bar Grille",
            "REGISTER": "Air Register",
            "LOUVRE": "Weather Louvre",
            "SUPPLY_DIFFUSER": "Supply Diffuser",
            "RETURN_GRILLE": "Return Grille",
        }.get(air.terminal_type, air.terminal_type)

        elements_data.append({
            "tag": air.tag,
            "class": "IfcAirTerminal",
            "material": air.element.material or "Ventilation Terminal",
            "position": [
                air.position[0],
                air.position[1],
                air.position[2] + air.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(air.rotation)],
            "dimensions": {
                "width": air.dimensions[0],
                "depth": air.dimensions[1],
                "height": air.dimensions[2],
            },
            "color": air.color,
            "layer": air.layer,
            "terminal_type": air.terminal_type,
            "predefined_type": air.predefined_type,
            "flow_rate_cfm": air.flow_rate_cfm,
            "air_flow_rate_m3h": air.air_flow_rate_m3h,
            "face_area_m2": air.face_area_m2,
            "neck_width": air.neck_width,
            "neck_depth": air.neck_depth,
            "neck_diameter": air.neck_diameter,
            "throw_distance_m": air.throw_distance_m,
            "fixture_name_th": type_th,
        })

    # MEP Elements: Dampers
    for damper in resolved.dampers:
        d_th = {
            "FIRE_DAMPER": "Fire Damper",
            "FIREDAMPER": "Fire Damper",
            "SMOKE_DAMPER": "Smoke Damper",
            "SMOKEDAMPER": "Smoke Damper",
            "FIRESMOKE_DAMPER": "Fire & Smoke Damper",
            "VOLUME_CONTROL_DAMPER": "Volume Control Damper (VCD)",
            "CONTROLDAMPER": "Control Damper",
            "GRAVITY_DAMPER": "Gravity / Backdraft Damper",
        }.get(damper.damper_type, damper.damper_type)

        elements_data.append({
            "tag": damper.tag,
            "class": "IfcDamper",
            "material": damper.element.material or "Galvanized Steel / Aluminum",
            "position": [
                damper.position[0],
                damper.position[1],
                damper.position[2] + damper.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(damper.rotation)],
            "dimensions": {
                "width": damper.dimensions[0],
                "depth": damper.dimensions[1],
                "height": damper.dimensions[2],
            },
            "color": damper.color,
            "layer": damper.layer,
            "damper_type": damper.damper_type,
            "predefined_type": damper.predefined_type,
            "duct_width": damper.duct_width,
            "duct_depth": damper.duct_depth,
            "duct_diameter": damper.duct_diameter,
            "actuator_type": damper.actuator_type,
            "fixture_name_th": d_th,
        })

    # MEP Elements: Flow Controllers
    for controller in resolved.flow_controllers:
        fc_th = {
            "AIR_CONTROLLER": "VAV Terminal Unit / Air Controller",
            "PRESSURE_CONTROLLER": "Pressure Controller",
        }.get(controller.controller_type, controller.controller_type)

        elements_data.append({
            "tag": controller.tag,
            "class": "IfcFlowController",
            "material": controller.element.material or "Metallic Enclosure / Controls",
            "position": [
                controller.position[0],
                controller.position[1],
                controller.position[2] + controller.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(controller.rotation)],
            "dimensions": {
                "width": controller.dimensions[0],
                "depth": controller.dimensions[1],
                "height": controller.dimensions[2],
            },
            "color": controller.color,
            "layer": controller.layer,
            "controller_type": controller.controller_type,
            "predefined_type": controller.predefined_type,
            "air_flow_rate_m3h": controller.air_flow_rate_m3h,
            "duct_width": controller.duct_width,
            "duct_depth": controller.duct_depth,
            "duct_diameter": controller.duct_diameter,
            "fixture_name_th": fc_th,
        })

    # MEP Elements: Unitary Equipment
    for eq in resolved.unitary_equipments:
        eq_th = {
            "AC_INDOOR_WALL": "Wall Mounted AC",
            "AC_INDOOR_CASSETTE": "4-Way Cassette AC",
            "AC_INDOOR_CONCEALED": "Concealed Duct AC",
            "AC_OUTDOOR_CONDENSER": "Outdoor Condensing Unit",
        }.get(eq.equipment_type, eq.equipment_type)

        elements_data.append({
            "tag": eq.tag,
            "class": "IfcUnitaryEquipment",
            "material": eq.element.material or "Air Conditioner",
            "position": [
                eq.position[0],
                eq.position[1],
                eq.position[2] + eq.dimensions[2] / 2.0,
            ],
            "rotation": [0, 0, math.radians(eq.rotation)],
            "dimensions": {
                "width": eq.dimensions[0],
                "depth": eq.dimensions[1],
                "height": eq.dimensions[2],
            },
            "color": eq.color,
            "layer": eq.layer,
            "equipment_type": eq.equipment_type,
            "cooling_capacity_btu": eq.cooling_capacity_btu,
            "fixture_name_th": eq_th,
        })

    # Architectural Chimneys (IfcChimney)
    for ch in getattr(resolved, "chimneys", []) or []:
        w, d, h = ch.dimensions
        elements_data.append({
            "tag": ch.tag,
            "class": "IfcChimney",
            "predefined_type": ch.element.predefined_type,
            "material": ch.element.material or "Masonry / Flue",
            "position": [ch.position[0], ch.position[1], ch.position[2] + h / 2.0],
            "rotation": list(ch.rotation) if ch.rotation else [0.0, 0.0, 0.0],
            "dimensions": {"width": w, "depth": d, "height": h},
            "color": "#9A3412",
            "layer": ch.layer,
        })

    # MEP Energy Conversion & Flow Moving Devices
    for ecd in getattr(resolved, "energy_conversion_devices", []) or []:
        w, d, h = ecd.dimensions
        elements_data.append({
            "tag": ecd.tag,
            "class": "IfcEnergyConversionDevice",
            "predefined_type": ecd.element.predefined_type,
            "material": ecd.element.material or "HVAC / Energy Equipment",
            "position": [ecd.position[0], ecd.position[1], ecd.position[2] + h / 2.0],
            "rotation": list(ecd.rotation) if ecd.rotation else [0.0, 0.0, 0.0],
            "dimensions": {"width": w, "depth": d, "height": h},
            "color": "#10B981",
            "layer": ecd.layer,
        })

    for fmd in getattr(resolved, "flow_moving_devices", []) or []:
        w, d, h = fmd.dimensions
        elements_data.append({
            "tag": fmd.tag,
            "class": "IfcFlowMovingDevice",
            "predefined_type": fmd.element.predefined_type,
            "material": fmd.element.material or "Pump / Fan",
            "position": [fmd.position[0], fmd.position[1], fmd.position[2] + h / 2.0],
            "rotation": list(fmd.rotation) if fmd.rotation else [0.0, 0.0, 0.0],
            "dimensions": {"width": w, "depth": d, "height": h},
            "color": "#0284C7",
            "layer": fmd.layer,
        })

    ports_data: List[Dict[str, Any]] = []
    for p in getattr(resolved, "resolved_ports", []) or []:
        ports_data.append({
            "port_id": p.port_id,
            "global_port_id": p.global_port_id,
            "host_tag": p.host_tag,
            "world_position": list(p.world_position),
            "flow_direction": p.flow_direction,
            "connection_type": p.connection_type,
            "nominal_diameter": p.nominal_diameter,
        })

    topology_conns: List[Dict[str, Any]] = []
    if getattr(resolved, "topology_graph", None):
        tg = resolved.topology_graph
        for p1_id, p2_id in tg.connected_edges:
            if p1_id in tg.ports and p2_id in tg.ports:
                p1 = tg.ports[p1_id]
                p2 = tg.ports[p2_id]
                topology_conns.append({
                    "p1_id": p1_id,
                    "p2_id": p2_id,
                    "p1_pos": list(p1.world_position),
                    "p2_pos": list(p2.world_position),
                })

    # Furniture & Furnishing Elements
    for furn in getattr(resolved, "furniture", []) or []:
        f_class = getattr(furn, "ifc_class", None) or "IfcFurniture"
        f_tag = furn.tag
        f_layer = getattr(furn, "layer", None) or "interior/furniture"
        f_mat = getattr(furn.element, "material", None) or "Furniture Asset"
        w, d, h = furn.dimensions
        f_dims = {
            "width": w,
            "depth": d,
            "height": h,
        }
        cz = furn.position[2] + h / 2.0

        pt = (getattr(furn, "predefined_type", None) or getattr(furn.element, "predefined_type", None) or "").upper()
        tag_lower = f_tag.lower()
        furn_type = "furniture"
        if pt in ("TABLE", "DESK") or any(kw in tag_lower for kw in ["desk", "table"]):
            color = "#C18C5D"
            furn_type = "table"
        elif pt in ("CHAIR", "STOOL") or any(kw in tag_lower for kw in ["chair", "seat", "bench", "stool"]):
            color = "#4B5563"
            furn_type = "chair"
        elif pt in ("SOFA", "COUCH") or any(kw in tag_lower for kw in ["sofa", "couch"]):
            color = "#64748B"
            furn_type = "sofa"
        elif pt in ("BED",) or "bed" in tag_lower:
            color = "#C5A880"
            furn_type = "bed"
        elif pt in ("SHELF", "FILECABINET") or any(kw in tag_lower for kw in ["shelf", "cabinet", "credenza"]):
            color = "#8C6D53"
            furn_type = "shelf"
        else:
            color = "#B58A63"

        def _to_rad(a):
            if not a:
                return 0.0
            if abs(a) > 2.0 * math.pi:
                return math.radians(a)
            if abs(abs(a) - math.pi) < 0.05 or abs(abs(a) - math.pi / 2.0) < 0.05:
                return a
            return math.radians(a)

        elements_data.append({
            "tag": f_tag,
            "class": f_class,
            "predefined_type": pt or None,
            "furniture_type": furn_type,
            "material": f_mat,
            "position": [furn.position[0], furn.position[1], cz],
            "rotation": [
                _to_rad(furn.rotation[0]),
                _to_rad(furn.rotation[1]),
                _to_rad(furn.rotation[2]),
            ],
            "dimensions": f_dims,
            "color": color,
            "layer": f_layer,
        })

    # Declarative Proxies (Universal Proxy Engine)
    for proxy in resolved.proxies:
        p_class = proxy.ifc_class or "IfcBuildingElementProxy"
        p_tag = proxy.tag
        p_layer = proxy.layer
        p_mat = proxy.element.material or "Proxy Component"
        p_props = proxy.properties or {}
        w, d, h = proxy.dimensions
        p_dims = {
            "width": w,
            "depth": d,
            "height": h,
        }

        elem_geom = getattr(proxy.element, "geometry", None)
        if elem_geom:
            if hasattr(elem_geom, "cylinder") and elem_geom.cylinder:
                p_dims["shape"] = "CYLINDER"
                p_dims["radius"] = w / 2.0
            elif hasattr(elem_geom, "profile") and elem_geom.profile:
                prof_dims = extract_profile_viewer_dim(elem_geom.profile, h, is_column=True)
                p_dims.update(prof_dims)
            elif isinstance(elem_geom, dict):
                if elem_geom.get("cylinder"):
                    p_dims["shape"] = "CYLINDER"
                    p_dims["radius"] = w / 2.0
                elif elem_geom.get("profile"):
                    prof_dims = extract_profile_viewer_dim(elem_geom["profile"], h, is_column=True)
                    p_dims.update(prof_dims)

        cz = proxy.position[2] + h / 2.0

        tag_lower = p_tag.lower()
        layer_lower = (p_layer or "").lower()
        class_lower = p_class.lower()
        is_furn = (
            "furn" in class_lower
            or "furn" in layer_lower
            or any(kw in tag_lower for kw in ["chair", "desk", "table", "bed", "sofa", "cabinet", "shelf", "bench", "seat"])
        )

        furn_type = None
        if is_furn:
            if not p_layer or "proxy" in p_layer:
                p_layer = "interior/furniture"
            if any(kw in tag_lower for kw in ["desk", "table"]):
                color = "#C18C5D"
                furn_type = "table"
            elif any(kw in tag_lower for kw in ["chair", "seat", "bench"]):
                color = "#4B5563"
                furn_type = "chair"
            elif any(kw in tag_lower for kw in ["sofa", "couch"]):
                color = "#64748B"
                furn_type = "sofa"
            elif "bed" in tag_lower:
                color = "#C5A880"
                furn_type = "bed"
            else:
                color = "#B58A63"
                furn_type = "furniture"
        elif any(kw in p_class for kw in ["Energy", "Chiller", "Compressor", "Unitary", "Burner", "Solar"]):
            color = "#10B981"
        else:
            color = "#8B5CF6"

        elem_entry = {
            "tag": p_tag,
            "class": p_class,
            "predefined_type": proxy.predefined_type,
            "material": p_mat,
            "position": [proxy.position[0], proxy.position[1], cz],
            "rotation": [
                math.radians(proxy.rotation[0]),
                math.radians(proxy.rotation[1]),
                math.radians(proxy.rotation[2]),
            ],
            "dimensions": p_dims,
            "color": color,
            "layer": p_layer,
            "properties": p_props,
        }
        if furn_type:
            elem_entry["furniture_type"] = furn_type

        elements_data.append(elem_entry)

    # Auto-detected Penetration Sleeves
    pipe_dir_map: Dict[str, Tuple[float, float, float]] = {}
    for _p in getattr(resolved, "pipes", []) or []:
        _pts = getattr(_p, "waypoints", None) or [getattr(_p, "start_point", None), getattr(_p, "end_point", None)]
        if len(_pts) >= 2 and _pts[0] and _pts[-1]:
            _dx = float(_pts[-1][0]) - float(_pts[0][0])
            _dy = float(_pts[-1][1]) - float(_pts[0][1])
            _dz = float(_pts[-1][2]) - float(_pts[0][2])
            _ln = math.sqrt(_dx * _dx + _dy * _dy + _dz * _dz)
            if _ln > 1e-6:
                pipe_dir_map[getattr(_p, "tag", "")] = (_dx / _ln, _dy / _ln, _dz / _ln)

    for sleeve in getattr(resolved, "penetration_sleeves", []) or []:
        s_tag = sleeve.proxy_element.get("tag", "SLEEVE") if isinstance(sleeve.proxy_element, dict) else getattr(sleeve, "id", "SLEEVE")
        s_pos = sleeve.intersection_point
        d_sleeve = sleeve.sleeve_diameter
        s_len = sleeve.sleeve_length
        s_dir = pipe_dir_map.get(getattr(sleeve, "pipe_tag", ""), (0.0, 0.0, 1.0))
        elements_data.append({
            "tag": s_tag,
            "class": "IfcBuildingElementProxy",
            "predefined_type": "PROT_SLEEVE",
            "layer": "mep/plumbing/sleeves",
            "position": list(s_pos),
            "direction_vector_3d": list(s_dir),
            "dimensions": {
                "shape": "CYLINDER",
                "radius": d_sleeve / 2.0,
                "width": d_sleeve,
                "depth": d_sleeve,
                "height": s_len,
            },
            "color": "#94A3B8",
            "material": "Steel Sleeve",
            "properties": {
                "Penetration": {
                    "Host": sleeve.host_tag,
                    "PipeTag": sleeve.pipe_tag,
                    "PipeDiameter": sleeve.pipe_diameter,
                    "SleeveDiameter": sleeve.sleeve_diameter,
                }
            },
            "storey": "L1",
        })

    facade_tess = getattr(resolved, "facade_tessellation", None)
    if facade_tess is None and hasattr(resolved, "manifest") and resolved.manifest:
        if resolved.manifest.facade and resolved.manifest.facade.envelope_skin and resolved.manifest.geometry_rules:
            from debim.geometry.tessellation import generate_facade_tessellation
            facade_tess = generate_facade_tessellation(resolved.manifest)

    facade_data = None
    if facade_tess and facade_tess.panels:
        facade_data = {
            "target_panel_size": facade_tess.target_panel_size,
            "joint_gap": facade_tess.joint_gap,
            "material": facade_tess.material,
            "pattern": facade_tess.pattern,
            "panel_count": facade_tess.total_panel_count,
            "panels": [p.to_dict() for p in facade_tess.panels],
        }

    # Ensure every serialized element has its storey ID for per-storey visibility toggling
    tag_to_storey = {}
    for _mel in getattr(resolved.manifest, "elements", []) or []:
        _pl = getattr(_mel, "placement", None)
        _st = (
            getattr(_pl, "storey", None)
            or getattr(_pl, "base_storey", None)
            or getattr(_pl, "from_storey", None)
        )
        _mtag = getattr(_mel, "tag", None)
        if _mtag and _st:
            tag_to_storey[_mtag] = _st
        for _ch in getattr(_mel, "children", None) or []:
            _ctag = getattr(_ch, "tag", None)
            if _ctag and _st:
                tag_to_storey[_ctag] = _st

    _sorted_storeys = sorted(storeys_data, key=lambda s: float(s.get("elevation", 0.0)))
    for _el in elements_data:
        if _el.get("storey"):
            continue
        _etag = _el.get("tag") or ""
        _ptag = _el.get("parent_tag") or ""
        _found_st = tag_to_storey.get(_etag) or tag_to_storey.get(_ptag)
        if not _found_st and "-" in _etag:
            for _suffix in ("-covering", "-framing", "-ridge", "-fascia"):
                if _etag.endswith(_suffix):
                    _found_st = tag_to_storey.get(_etag[: -len(_suffix)])
                    break
        if not _found_st and _sorted_storeys and isinstance(_el.get("position"), (list, tuple)) and len(_el["position"]) >= 3:
            _ez = float(_el["position"][2])
            _found_st = _sorted_storeys[0]["id"]
            for _s in _sorted_storeys:
                if _ez >= float(_s.get("elevation", 0.0)) - 0.5:
                    _found_st = _s["id"]
        if _found_st:
            _el["storey"] = _found_st

    scene_json = json.dumps({
        "camera": {
            "pos": [float(c) for c in camera_pos] if camera_pos is not None else None,
            "target": [float(t) for t in camera_target] if camera_target is not None else None,
            "view": camera_view,
        },
        "project": {
            "id": proj.id,
            "name": proj.name,
            "units": proj.units.model_dump(),
        },
        "storeys": storeys_data,
        "grids": grids_data,
        "elements": elements_data,
        "ports": ports_data,
        "topology_connections": topology_conns,
        "facade": facade_data,
    }, indent=2, ensure_ascii=False)

    lowpoly_js_path = Path(__file__).parent / "templates" / "lowpoly_primitives.js"
    lowpoly_js = lowpoly_js_path.read_text(encoding="utf-8") if lowpoly_js_path.exists() else ""

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>debim 3D Viewer - {proj.name}</title>
    <!-- CDN-hosted Three.js and OrbitControls -->
    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/loaders/GLTFLoader.js"></script>
    <style>
        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}
        body {{
            width: 100vw;
            height: 100vh;
            overflow: hidden;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #1a1a1e;
            color: #e0e0e0;
        }}
        #canvas-container {{
            width: 100%;
            height: 100%;
            display: block;
        }}
        .ui-panel {{
            position: absolute;
            background: rgba(25, 27, 31, 0.88);
            backdrop-filter: blur(8px);
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 8px;
            padding: 16px;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
            pointer-events: auto;
            z-index: 10;
        }}
        #layer-explorer-panel {{
            top: 16px;
            left: 16px;
            width: 310px;
            max-height: calc(100vh - 120px);
            display: flex;
            flex-direction: column;
        }}
        #layer-tree-container {{
            overflow-y: auto;
            max-height: calc(100vh - 280px);
            margin-top: 8px;
            padding-right: 4px;
        }}
        .search-box {{
            width: 100%;
            padding: 6px 10px;
            background: rgba(15, 23, 42, 0.8);
            border: 1px solid rgba(255, 255, 255, 0.15);
            border-radius: 6px;
            color: #ffffff;
            font-size: 0.8rem;
            margin-bottom: 8px;
        }}
        .search-box:focus {{
            outline: none;
            border-color: #3b82f6;
        }}
        .batch-controls {{
            display: flex;
            gap: 4px;
            margin-bottom: 8px;
            flex-wrap: wrap;
        }}
        .batch-btn {{
            background: #1e293b;
            color: #94a3b8;
            border: 1px solid rgba(255, 255, 255, 0.1);
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 0.7rem;
            cursor: pointer;
            transition: all 0.15s;
        }}
        .batch-btn:hover {{
            background: #3b82f6;
            color: #ffffff;
        }}
        .tree-node {{
            user-select: none;
            font-size: 0.8rem;
            line-height: 1.5;
        }}
        .tree-node-content {{
            display: flex;
            align-items: center;
            padding: 2px 4px;
            border-radius: 4px;
        }}
        .tree-node-content:hover {{
            background: rgba(255, 255, 255, 0.05);
        }}
        .tree-expander {{
            cursor: pointer;
            width: 16px;
            text-align: center;
            margin-right: 4px;
            font-size: 0.8rem;
            color: #94a3b8;
        }}
        .tree-checkbox {{
            margin-right: 6px;
            cursor: pointer;
        }}
        .tree-label {{
            cursor: pointer;
            flex-grow: 1;
            color: #e2e8f0;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }}
        .tree-count {{
            font-size: 0.7rem;
            color: #64748b;
            margin-left: 6px;
        }}
        .tree-children {{
            margin-left: 16px;
            display: block;
        }}
        .tree-children.collapsed {{
            display: none;
        }}
        #info-panel {{
            bottom: 16px;
            left: 16px;
            width: 310px;
            max-height: 200px;
            overflow-y: auto;
        }}
        #inspector-panel {{
            top: 16px;
            right: 16px;
            width: 320px;
        }}
        h1 {{
            font-size: 1.1rem;
            color: #ffffff;
            margin-bottom: 4px;
        }}
        .subtitle {{
            font-size: 0.8rem;
            color: #8888aa;
            margin-bottom: 12px;
        }}
        .section-title {{
            font-size: 0.85rem;
            font-weight: 600;
            color: #4da6ff;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-top: 12px;
            margin-bottom: 6px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
            padding-bottom: 4px;
        }}
        .data-row {{
            display: flex;
            justify-content: space-between;
            font-size: 0.82rem;
            margin-bottom: 4px;
        }}
        .data-label {{
            color: #aaaaaa;
        }}
        .data-value {{
            font-weight: 500;
            color: #ffffff;
            text-align: right;
        }}
        .badge {{
            display: inline-block;
            padding: 2px 6px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 600;
            background: #2a3a4e;
            color: #66b2ff;
        }}
        #view-toolbar {{
            position: absolute;
            top: 12px;
            left: 50%;
            transform: translateX(-50%);
            display: flex;
            align-items: center;
            gap: 4px;
            background: rgba(15, 23, 42, 0.85);
            border: 1px solid rgba(255, 255, 255, 0.12);
            backdrop-filter: blur(10px);
            padding: 3px 6px;
            border-radius: 6px;
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.3);
            z-index: 100;
            white-space: nowrap;
            max-width: calc(100vw - 32px);
            overflow-x: auto;
        }}
        .view-btn {{
            background: #1e293b;
            color: #cbd5e1;
            border: 1px solid rgba(255, 255, 255, 0.08);
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 0.72rem;
            font-weight: 500;
            line-height: 1.3;
            cursor: pointer;
            transition: all 0.15s ease;
            text-decoration: none;
            display: inline-flex;
            align-items: center;
            white-space: nowrap;
        }}
        .view-btn:hover {{
            background: #334155;
            color: #ffffff;
            border-color: rgba(255, 255, 255, 0.2);
        }}
        .view-btn.active {{
            background: #334155;
            color: #38bdf8;
            border-color: #38bdf8;
        }}
        #axes-legend {{
            position: absolute;
            bottom: 16px;
            right: 16px;
            background: rgba(20, 24, 33, 0.85);
            border: 1px solid rgba(255, 255, 255, 0.1);
            padding: 8px 12px;
            border-radius: 8px;
            font-size: 0.75rem;
            color: #ddd;
            z-index: 10;
            pointer-events: none;
        }}
        #instructions {{
            position: absolute;
            bottom: 16px;
            left: 50%;
            transform: translateX(-50%);
            background: rgba(0,0,0,0.6);
            padding: 8px 16px;
            border-radius: 20px;
            font-size: 0.8rem;
            color: #cccccc;
            pointer-events: none;
        }}
    </style>
</head>
<body>
    <div id="canvas-container"></div>

    <div id="view-toolbar">
        <button class="view-btn" onclick="setView('top')">Top</button>
        <button class="view-btn" onclick="setView('iso')">Isometric</button>
        <button class="view-btn" onclick="setView('front')">Front</button>
        <button class="view-btn" onclick="setView('side')">Side</button>
        <button id="xray-btn" class="view-btn" onclick="toggleXRay()">X-Ray</button>
        <button id="section-btn" class="view-btn" onclick="toggleSectionPlaneUI()">Section</button>
        <button id="measure-btn" class="view-btn" onclick="toggleMeasureTool()">Measure</button>
        <button id="clear-measure-btn" class="view-btn" onclick="clearMeasurements()" style="display:none;">Clear</button>
        <span style="display:inline-block; width:1px; height:16px; background:rgba(255,255,255,0.2); margin:0 4px;"></span>
        <span style="font-size:0.7rem; color:#94a3b8; font-weight:600; margin-right:2px;">Storey:</span>
        <button class="view-btn storey-btn active" data-storey="all" onclick="filterStorey('all')">All Storeys</button>
        <span id="storey-toolbar-btns" style="display:inline-flex; gap:4px;"></span>
    </div>

    <div id="section-plane-panel" class="ui-panel" style="display: none; top: 60px; left: 50%; transform: translateX(-50%); width: 380px; z-index: 1000;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
            <h1 style="font-size: 0.95rem; color: #a78bfa;">✂️ 3D Section Plane / Floor Slicer</h1>
            <button class="batch-btn" onclick="toggleSectionPlaneUI()">✕</button>
        </div>
        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px;">
            <span class="data-label">Enable Section Cut:</span>
            <input type="checkbox" id="section-enable-toggle" onchange="setSectionCutEnabled(this.checked)">
        </div>
        <div id="section-controls" style="opacity: 0.5; pointer-events: none; transition: opacity 0.2s;">
            <div class="data-row" style="margin-bottom: 4px;">
                <span class="data-label">Cut Elevation (Z):</span>
                <span class="data-value" id="cut-z-display">0.00 m</span>
            </div>
            <input type="range" id="cut-height-slider" min="0" max="10" step="0.1" value="10" style="width: 100%; margin-bottom: 8px;" oninput="onSectionSliderChange(this.value)">
            <div style="display: flex; gap: 6px; margin-bottom: 8px;">
                <button class="batch-btn" style="flex: 1;" onclick="flipSectionDirection()">🔄 Flip Cut Dir (<span id="dir-label">Clip Above</span>)</button>
                <button class="batch-btn" style="flex: 1;" onclick="resetSectionPlane()">↺ Reset View</button>
            </div>
            <div style="font-size: 0.75rem; color: #94a3b8; margin-bottom: 4px;">Quick Storey Slices:</div>
            <div id="storey-quick-btns" style="display: flex; gap: 4px; flex-wrap: wrap;"></div>
        </div>
    </div>

    <div id="layer-explorer-panel" class="ui-panel">
        <h1>Hierarchical Layer Explorer</h1>
        <div class="subtitle">Filter and toggle layers dynamically</div>
        <input type="text" id="layer-search-input" class="search-box" placeholder="🔍 Search layers..." oninput="filterLayerTree(this.value)">
        <div class="batch-controls">
            <button class="batch-btn" onclick="setAllLayers(true)">Show All</button>
            <button class="batch-btn" onclick="setAllLayers(false)">Hide All</button>
            <button class="batch-btn" onclick="toggleExpandAll(true)">Expand All</button>
            <button class="batch-btn" onclick="toggleExpandAll(false)">Collapse All</button>
        </div>
        <div id="layer-tree-container"></div>
    </div>

    <div id="axes-legend">
        <div><span style="color:#ff4d4d; font-weight:bold;">🔴 Axis X:</span> Width (E-W)</div>
        <div><span style="color:#4dff4d; font-weight:bold;">🟢 Axis Y:</span> Depth (N-S)</div>
        <div><span style="color:#4da6ff; font-weight:bold;">🔵 Axis Z:</span> Elevation</div>
    </div>

    <div id="info-panel" class="ui-panel">
        <h1>{proj.name}</h1>
        <div class="subtitle">Project ID: <span id="project-id">{proj.id}</span></div>

        <div class="section-title">Storeys</div>
        <div id="storeys-list"></div>
    </div>

    <div id="hover-tooltip" style="display:none; position:fixed; pointer-events:none; z-index:2000; background:rgba(15,23,42,0.92); color:#f8fafc; padding:4px 9px; border-radius:5px; font-size:0.75rem; font-family:monospace; border:1px solid rgba(56,189,248,0.5); box-shadow:0 4px 12px rgba(0,0,0,0.4); white-space:nowrap;"></div>
    <div id="inspector-panel" class="ui-panel">
        <h1>Element Inspector</h1>
        <div class="subtitle">Click on any 3D element to inspect</div>

        <div id="inspector-content">
            <p style="color: #888; font-size: 0.85rem; font-style: italic;">No element selected</p>
        </div>
    </div>

    <div id="instructions">
        Rotate: Left Click + Drag | Pan: Right Click + Drag | Zoom: Scroll
    </div>

    <script>
        const sceneData = {scene_json};

        // Initialize Three.js Scene
        const container = document.getElementById('canvas-container');
        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0x1a1a1e);
        {lowpoly_js}
        const debimLowPoly = typeof createDebimLowPolyFactory === 'function' ? createDebimLowPolyFactory(THREE, {{ upAxis: 'Z', showEdges: true }}) : null;

        if (THREE.Object3D.DefaultUp) {{
            THREE.Object3D.DefaultUp.set(0, 0, 1);
        }}

        const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 1000);
        camera.up.set(0, 0, 1);

        const renderer = new THREE.WebGLRenderer({{ antialias: true }});
        renderer.setSize(window.innerWidth, window.innerHeight);
        renderer.setPixelRatio(window.devicePixelRatio);
        renderer.shadowMap.enabled = true;
        renderer.localClippingEnabled = true;
        container.appendChild(renderer.domElement);

        const gltfLoader = new THREE.GLTFLoader();

        // Section Plane Slicer Engine
        let isSectionCutEnabled = false;
        let sectionCutDir = -1; // -1: clip above, +1: clip below
        let currentCutZ = 10.0;
        let clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), currentCutZ);

        window.toggleSectionPlaneUI = function() {{
            const panel = document.getElementById('section-plane-panel');
            const btn = document.getElementById('section-btn');
            const isVisible = panel.style.display !== 'none';
            panel.style.display = isVisible ? 'none' : 'block';
            if (btn) {{
                if (!isVisible) btn.classList.add('active');
                else btn.classList.remove('active');
            }}
        }};

        window.setSectionCutEnabled = function(enabled) {{
            isSectionCutEnabled = enabled;
            const controls = document.getElementById('section-controls');
            controls.style.opacity = enabled ? '1' : '0.5';
            controls.style.pointerEvents = enabled ? 'auto' : 'none';
            updateSectionPlane();
        }};

        window.onSectionSliderChange = function(val) {{
            currentCutZ = parseFloat(val);
            document.getElementById('cut-z-display').textContent = currentCutZ.toFixed(2) + ' m';
            updateSectionPlane();
        }};

        window.flipSectionDirection = function() {{
            sectionCutDir *= -1;
            document.getElementById('dir-label').textContent = sectionCutDir === -1 ? 'Clip Above' : 'Clip Below';
            updateSectionPlane();
        }};

        const storeyElevations = sceneData.storeys.map(s => s.elevation);
        const minCutZ = storeyElevations.length > 0 ? Math.min(...storeyElevations) - 1.0 : -2.0;
        const maxCutZ = storeyElevations.length > 0 ? Math.max(...storeyElevations) + 4.0 : 15.0;

        window.resetSectionPlane = function() {{
            const toggle = document.getElementById('section-enable-toggle');
            toggle.checked = false;
            setSectionCutEnabled(false);
            currentCutZ = maxCutZ;
            document.getElementById('cut-height-slider').value = currentCutZ;
            document.getElementById('cut-z-display').textContent = currentCutZ.toFixed(2) + ' m';
        }};

        function updateSectionPlane() {{
            if (isSectionCutEnabled) {{
                const nz = sectionCutDir;
                clipPlane.normal.set(0, 0, nz);
                clipPlane.constant = sectionCutDir === -1 ? currentCutZ : -currentCutZ;
                renderer.clippingPlanes = [clipPlane];
            }} else {{
                renderer.clippingPlanes = [];
            }}
        }}

        // Setup Section Plane slider & quick buttons
        setTimeout(() => {{
            const slider = document.getElementById('cut-height-slider');
            if (slider) {{
                slider.min = minCutZ.toFixed(2);
                slider.max = maxCutZ.toFixed(2);
                slider.value = maxCutZ.toFixed(2);
                currentCutZ = maxCutZ;
                document.getElementById('cut-z-display').textContent = currentCutZ.toFixed(2) + ' m';
            }}
            const quickBtnsContainer = document.getElementById('storey-quick-btns');
            if (quickBtnsContainer) {{
                sceneData.storeys.forEach(s => {{
                    const btn = document.createElement('button');
                    btn.className = 'batch-btn';
                    btn.textContent = `${{s.name}} (+${{s.elevation.toFixed(1)}}m)`;
                    btn.onclick = () => {{
                        document.getElementById('section-enable-toggle').checked = true;
                        setSectionCutEnabled(true);
                        const targetZ = s.elevation + 1.2;
                        slider.value = targetZ.toFixed(2);
                        onSectionSliderChange(targetZ);
                    }};
                    quickBtnsContainer.appendChild(btn);
                }});
            }}
        }}, 100);

        const controls = new THREE.OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;
        controls.dampingFactor = 0.05;

        // Lighting
        const ambientLight = new THREE.AmbientLight(0xffffff, 0.7);
        scene.add(ambientLight);

        const hemiLight = new THREE.HemisphereLight(0xffffff, 0x444455, 0.6);
        hemiLight.position.set(0, 0, 50);
        scene.add(hemiLight);

        const dirLight1 = new THREE.DirectionalLight(0xffffff, 0.8);
        dirLight1.position.set(70, -20, 100);
        scene.add(dirLight1);

        const dirLight2 = new THREE.DirectionalLight(0xaaccff, 0.4);
        dirLight2.position.set(70, 60, 80);
        scene.add(dirLight2);

        // Build UI - Storeys list (with per-storey visibility checkboxes) & Toolbar Storey buttons
        const allStoreyIds = sceneData.storeys.map(s => s.id);
        const visibleStoreys = new Set(allStoreyIds);
        const storeysListEl = document.getElementById('storeys-list');
        const storeyToolbarEl = document.getElementById('storey-toolbar-btns');

        function syncStoreyUI() {{
            const allSelected = allStoreyIds.length > 0 && allStoreyIds.every(id => visibleStoreys.has(id));
            document.querySelectorAll('.storey-btn').forEach(btn => {{
                const sid = btn.getAttribute('data-storey');
                if (sid === 'all') {{
                    btn.classList.toggle('active', allSelected);
                }} else {{
                    btn.classList.toggle('active', !allSelected && visibleStoreys.has(sid));
                }}
            }});
            document.querySelectorAll('.storey-checkbox').forEach(cb => {{
                const sid = cb.getAttribute('data-storey');
                cb.checked = visibleStoreys.has(sid);
            }});
        }}

        window.toggleStoreyCheckbox = function(storeyId, checked) {{
            if (checked) {{
                visibleStoreys.add(storeyId);
            }} else {{
                visibleStoreys.delete(storeyId);
            }}
            syncStoreyUI();
            update3DVisibility();
        }};

        window.filterStorey = function(storeyId, evt) {{
            if (storeyId === 'all') {{
                allStoreyIds.forEach(id => visibleStoreys.add(id));
            }} else if (evt && (evt.ctrlKey || evt.metaKey || evt.shiftKey)) {{
                if (visibleStoreys.has(storeyId)) {{
                    visibleStoreys.delete(storeyId);
                }} else {{
                    visibleStoreys.add(storeyId);
                }}
            }} else {{
                const isOnlyThis = visibleStoreys.size === 1 && visibleStoreys.has(storeyId);
                if (isOnlyThis) {{
                    allStoreyIds.forEach(id => visibleStoreys.add(id));
                }} else {{
                    visibleStoreys.clear();
                    visibleStoreys.add(storeyId);
                }}
            }}
            syncStoreyUI();
            update3DVisibility();
        }};

        sceneData.storeys.forEach(s => {{
            const row = document.createElement('label');
            row.className = 'data-row';
            row.style.cursor = 'pointer';
            row.style.display = 'flex';
            row.style.alignItems = 'center';
            row.style.justifyContent = 'space-between';
            row.style.gap = '8px';

            const leftWrap = document.createElement('span');
            leftWrap.style.display = 'inline-flex';
            leftWrap.style.alignItems = 'center';
            leftWrap.style.gap = '6px';

            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.className = 'storey-checkbox';
            cb.setAttribute('data-storey', s.id);
            cb.checked = true;
            cb.onchange = (e) => toggleStoreyCheckbox(s.id, e.target.checked);

            const lbl = document.createElement('span');
            lbl.className = 'data-label';
            lbl.textContent = `${{s.name}} (${{s.id}})`;

            leftWrap.appendChild(cb);
            leftWrap.appendChild(lbl);

            const val = document.createElement('span');
            val.className = 'data-value';
            val.textContent = `+${{s.elevation.toFixed(2)}}m (h: ${{s.height.toFixed(2)}}m)`;

            row.appendChild(leftWrap);
            row.appendChild(val);
            storeysListEl.appendChild(row);

            if (storeyToolbarEl) {{
                const tbtn = document.createElement('button');
                tbtn.className = 'view-btn storey-btn';
                tbtn.setAttribute('data-storey', s.id);
                tbtn.textContent = `${{s.id}} (+${{s.elevation.toFixed(1)}}m)`;
                tbtn.title = `${{s.name}} — Click to isolate, Ctrl+Click to multi-toggle`;
                tbtn.onclick = (e) => filterStorey(s.id, e);
                storeyToolbarEl.appendChild(tbtn);
            }}
        }});

        // Helper to create circular grid bubble sprites
        function makeGridSprite(name, color, sublabel) {{
            const canvas = document.createElement('canvas');
            canvas.width = 128;
            canvas.height = 128;
            const ctx = canvas.getContext('2d');
            ctx.fillStyle = 'rgba(25, 30, 42, 0.90)';
            ctx.beginPath();
            ctx.arc(64, 64, 52, 0, Math.PI * 2);
            ctx.fill();
            ctx.strokeStyle = color || '#38bdf8';
            ctx.lineWidth = 6;
            ctx.stroke();
            ctx.fillStyle = '#ffffff';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            if (sublabel !== undefined && sublabel !== null && sublabel !== '') {{
                ctx.font = 'bold 34px -apple-system, BlinkMacSystemFont, sans-serif';
                ctx.fillText(name, 64, 48);
                ctx.fillStyle = color || '#fb923c';
                ctx.font = 'bold 24px -apple-system, BlinkMacSystemFont, sans-serif';
                ctx.fillText(sublabel, 64, 84);
            }} else {{
                ctx.font = 'bold 44px -apple-system, BlinkMacSystemFont, sans-serif';
                ctx.fillText(name, 64, 64);
            }}
            const texture = new THREE.CanvasTexture(canvas);
            const spriteMat = new THREE.SpriteMaterial({{ map: texture, depthTest: false }});
            const sprite = new THREE.Sprite(spriteMat);
            sprite.scale.set(0.8, 0.8, 1);
            return sprite;
        }}

        // Render Grid Lines & Ground
        const axesXObj = sceneData.grids.axes_x || {{}};
        const axesYObj = sceneData.grids.axes_y || {{}};
        const mainX = Object.entries(axesXObj).filter(([n]) => !n.includes('-')).map(([_, v]) => v);
        const mainY = Object.entries(axesYObj).filter(([n]) => !n.includes('-')).map(([_, v]) => v);
        const allX = mainX.length > 0 ? mainX.slice() : Object.values(axesXObj);
        const allY = mainY.length > 0 ? mainY.slice() : Object.values(axesYObj);

        function _hasRadialAxes(rg) {{
            if (!rg) return false;
            return (
                Object.keys(rg.axes_r || {{}}).length > 0 ||
                Object.keys(rg.axes_theta || {{}}).length > 0 ||
                Object.keys(rg.sub_axes_r || {{}}).length > 0 ||
                Object.keys(rg.sub_axes_theta || {{}}).length > 0
            );
        }}

        const radialGridEntries = [];
        if (_hasRadialAxes(sceneData.grids.radial)) {{
            radialGridEntries.push(["radial", sceneData.grids.radial]);
        }}
        if (sceneData.grids.radial_grids && typeof sceneData.grids.radial_grids === "object") {{
            Object.entries(sceneData.grids.radial_grids).forEach(([rName, rg]) => {{
                if (_hasRadialAxes(rg)) {{
                    const key = (rName === "radial" && radialGridEntries.some(([n]) => n === "radial")) ? `radial:${{rName}}` : rName;
                    radialGridEntries.push([key, rg]);
                }}
            }});
        }}

        radialGridEntries.forEach(([_, rg]) => {{
            const ox = (rg.origin && Number(rg.origin[0])) || 0;
            const oy = (rg.origin && Number(rg.origin[1])) || 0;
            const rVals = [
                ...Object.values(rg.axes_r || {{}}),
                ...Object.values(rg.sub_axes_r || {{}})
            ].map(Number).filter(v => !isNaN(v));
            const maxR = rVals.length > 0 ? Math.max(...rVals) : 5.0;
            allX.push(ox - maxR, ox + maxR);
            allY.push(oy - maxR, oy + maxR);
        }});

        const minGridX = allX.length > 0 ? Math.min(...allX) : -5;
        const maxGridX = allX.length > 0 ? Math.max(...allX) : 5;
        const minGridY = allY.length > 0 ? Math.min(...allY) : -5;
        const maxGridY = allY.length > 0 ? Math.max(...allY) : 5;
        const centerX = (minGridX + maxGridX) / 2;
        const centerY = (minGridY + maxGridY) / 2;
        const gridSize = Math.max(maxGridX - minGridX, maxGridY - minGridY, 10) * 1.4;

        // Actual Project Grid Lines & Grids Group
        const gridGroup = new THREE.Group();
        scene.add(gridGroup);

        const cartesianGridGroup = new THREE.Group();
        gridGroup.add(cartesianGridGroup);

        const radialGridGroup = new THREE.Group();
        gridGroup.add(radialGridGroup);
        const radialGridGroups = {{}};
        const radialSubGridGroups = {{}};

        const gridLineMat = new THREE.LineDashedMaterial({{
            color: 0x475569,
            dashSize: 1,
            gapSize: 0.5,
            linewidth: 1
        }});

        const bubbleOffset = 1.8;
        const lineExtend = 1.2;

        // X Grids (display primary grids, skip secondary '-')
        Object.entries(axesXObj).forEach(([name, xVal]) => {{
            if (name.includes('-')) return;
            const pts = [
                new THREE.Vector3(xVal, minGridY - lineExtend, 0),
                new THREE.Vector3(xVal, maxGridY + lineExtend, 0)
            ];
            const geom = new THREE.BufferGeometry().setFromPoints(pts);
            const line = new THREE.Line(geom, gridLineMat);
            line.computeLineDistances();
            cartesianGridGroup.add(line);

            const topBubble = makeGridSprite(name, '#38bdf8');
            topBubble.position.set(xVal, maxGridY + bubbleOffset, 0.1);
            cartesianGridGroup.add(topBubble);
            const botBubble = makeGridSprite(name, '#38bdf8');
            botBubble.position.set(xVal, minGridY - bubbleOffset, 0.1);
            cartesianGridGroup.add(botBubble);
        }});

        // Y Grids (display primary grids, skip secondary '-')
        Object.entries(axesYObj).forEach(([name, yVal]) => {{
            if (name.includes('-')) return;
            const pts = [
                new THREE.Vector3(minGridX - lineExtend, yVal, 0),
                new THREE.Vector3(maxGridX + lineExtend, yVal, 0)
            ];
            const geom = new THREE.BufferGeometry().setFromPoints(pts);
            const line = new THREE.Line(geom, gridLineMat);
            line.computeLineDistances();
            cartesianGridGroup.add(line);

            const leftBubble = makeGridSprite(name, '#4ade80');
            leftBubble.position.set(minGridX - bubbleOffset, yVal, 0.1);
            cartesianGridGroup.add(leftBubble);
            const rightBubble = makeGridSprite(name, '#4ade80');
            rightBubble.position.set(maxGridX + bubbleOffset, yVal, 0.1);
            cartesianGridGroup.add(rightBubble);
        }});

        // Radial Grids (Rings & Spokes + Sub-Grids)
        const radialRingMat = new THREE.LineDashedMaterial({{
            color: 0x38bdf8,
            dashSize: 0.8,
            gapSize: 0.4,
            linewidth: 1
        }});
        const radialSpokeMat = new THREE.LineDashedMaterial({{
            color: 0xfb923c,
            dashSize: 0.8,
            gapSize: 0.4,
            linewidth: 1
        }});
        const radialSubRingMat = new THREE.LineDashedMaterial({{
            color: 0x7dd3fc,
            dashSize: 0.25,
            gapSize: 0.25,
            transparent: true,
            opacity: 0.65,
            linewidth: 1
        }});
        const radialSubSpokeMat = new THREE.LineDashedMaterial({{
            color: 0xfdba74,
            dashSize: 0.25,
            gapSize: 0.25,
            transparent: true,
            opacity: 0.65,
            linewidth: 1
        }});

        function drawRadialRings(targetGrp, ox, oy, axesMap, mat, bubbleColor, labelAngle, bubbleScale, zOffset) {{
            const ringSegments = 72;
            Object.entries(axesMap || {{}}).forEach(([rName, rValRaw]) => {{
                const rVal = Number(rValRaw);
                if (isNaN(rVal) || rVal <= 0) return;
                const pts = [];
                for (let i = 0; i <= ringSegments; i++) {{
                    const a = (i / ringSegments) * Math.PI * 2;
                    pts.push(new THREE.Vector3(ox + rVal * Math.cos(a), oy + rVal * Math.sin(a), zOffset));
                }}
                const geom = new THREE.BufferGeometry().setFromPoints(pts);
                const ringLine = new THREE.Line(geom, mat);
                ringLine.computeLineDistances();
                targetGrp.add(ringLine);

                const rBubble = makeGridSprite(rName, bubbleColor);
                rBubble.scale.set(bubbleScale, bubbleScale, 1);
                rBubble.position.set(
                    ox + rVal * Math.cos(labelAngle),
                    oy + rVal * Math.sin(labelAngle),
                    0.12
                );
                targetGrp.add(rBubble);
            }});
        }}

        function drawRadialSpokes(targetGrp, ox, oy, axesMap, spokeExtend, spokeBubbleDist, mat, bubbleColor, bubbleScale, zOffset) {{
            Object.entries(axesMap || {{}}).forEach(([tName, degRaw]) => {{
                const deg = Number(degRaw);
                if (isNaN(deg)) return;
                const rad = deg * Math.PI / 180;
                const cosA = Math.cos(rad);
                const sinA = Math.sin(rad);
                const pts = [
                    new THREE.Vector3(ox, oy, zOffset),
                    new THREE.Vector3(ox + spokeExtend * cosA, oy + spokeExtend * sinA, zOffset)
                ];
                const geom = new THREE.BufferGeometry().setFromPoints(pts);
                const spokeLine = new THREE.Line(geom, mat);
                spokeLine.computeLineDistances();
                targetGrp.add(spokeLine);

                const degLabel = Number.isInteger(deg) ? `${{deg}}°` : `${{deg.toFixed(1)}}°`;
                const tBubble = makeGridSprite(tName, bubbleColor, degLabel);
                tBubble.scale.set(bubbleScale, bubbleScale, 1);
                tBubble.position.set(
                    ox + spokeBubbleDist * cosA,
                    oy + spokeBubbleDist * sinA,
                    0.12
                );
                targetGrp.add(tBubble);
            }});
        }}

        radialGridEntries.forEach(([setName, rg]) => {{
            const rgGroup = new THREE.Group();
            radialGridGroup.add(rgGroup);
            radialGridGroups[setName] = rgGroup;

            const subRgGroup = new THREE.Group();
            rgGroup.add(subRgGroup);
            radialSubGridGroups[setName] = subRgGroup;

            const ox = (rg.origin && Number(rg.origin[0])) || 0;
            const oy = (rg.origin && Number(rg.origin[1])) || 0;
            const axesR = rg.axes_r || {{}};
            const axesTheta = rg.axes_theta || {{}};
            const subAxesR = rg.sub_axes_r || {{}};
            const subAxesTheta = rg.sub_axes_theta || {{}};
            const rVals = [
                ...Object.values(axesR),
                ...Object.values(subAxesR)
            ].map(Number).filter(v => !isNaN(v) && v > 0);
            const maxR = rVals.length > 0 ? Math.max(...rVals) : 5.0;

            // Main Rings & Sub-Grid Rings
            drawRadialRings(rgGroup, ox, oy, axesR, radialRingMat, '#38bdf8', Math.PI / 12, 0.8, 0.01);
            drawRadialRings(subRgGroup, ox, oy, subAxesR, radialSubRingMat, '#7dd3fc', Math.PI / 6, 0.55, 0.015);

            // Main Spokes & Sub-Grid Spokes
            const spokeExtend = maxR + lineExtend;
            const spokeBubbleDist = maxR + bubbleOffset;
            drawRadialSpokes(rgGroup, ox, oy, axesTheta, spokeExtend, spokeBubbleDist, radialSpokeMat, '#fb923c', 0.8, 0.01);
            drawRadialSpokes(subRgGroup, ox, oy, subAxesTheta, spokeExtend, spokeBubbleDist + 0.35, radialSubSpokeMat, '#fdba74', 0.55, 0.015);
        }});

        const axesHelper = new THREE.AxesHelper(2.5);
        axesHelper.position.set(0, 0, 0.05);
        gridGroup.add(axesHelper);

        const gridHelper = new THREE.GridHelper(gridSize, 20, 0x223046, 0x15202e);
        gridHelper.rotation.x = Math.PI / 2;
        gridHelper.position.set(centerX, centerY, -0.05);
        gridGroup.add(gridHelper);

        sceneData.storeys.forEach(s => {{
            if (s.elevation > 0) {{
                const storeyGrid = new THREE.GridHelper(gridSize, 10, 0x334466, 0x112233);
                storeyGrid.rotation.x = Math.PI / 2;
                storeyGrid.position.set(centerX, centerY, s.elevation);
                gridGroup.add(storeyGrid);
            }}
        }});

        // Render Elements
        const pickableObjects = [];

        function renderProceduralBox(data) {{
            let geometry;
            const dim = data.dimensions || {{ width: 1, depth: 1, height: 1 }};
            if (data.class === "IfcColumn") {{
                if (dim.shape === "CIRCULAR" || dim.shape === "CHS") {{
                    geometry = new THREE.CylinderGeometry(dim.radius, dim.radius, dim.height, 32);
                    geometry.rotateX(Math.PI / 2);
                }} else if (dim.shape === "ELLIPSE") {{
                    geometry = new THREE.CylinderGeometry(1, 1, dim.height, 32);
                    geometry.rotateX(Math.PI / 2);
                    geometry.scale(dim.semi_major_axis, dim.semi_minor_axis, 1);
                }} else if (dim.shape === "ISHAPE" || dim.shape === "I" || dim.shape === "H") {{
                    const w = dim.overall_width || dim.width || 0.2;
                    const d = dim.overall_depth || dim.depth || 0.2;
                    const tw = dim.web_thickness || 0.008;
                    const tf = dim.flange_thickness || 0.012;
                    const s = new THREE.Shape();
                    const x1 = -w/2, x2 = -tw/2, x3 = tw/2, x4 = w/2;
                    const y1 = -d/2, y2 = -d/2 + tf, y3 = d/2 - tf, y4 = d/2;
                    s.moveTo(x1, y1); s.lineTo(x4, y1); s.lineTo(x4, y2); s.lineTo(x3, y2);
                    s.lineTo(x3, y3); s.lineTo(x4, y3); s.lineTo(x4, y4); s.lineTo(x1, y4);
                    s.lineTo(x1, y3); s.lineTo(x2, y3); s.lineTo(x2, y2); s.lineTo(x1, y2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                    geometry.center();
                }} else if (dim.shape === "LSHAPE" || dim.shape === "L") {{
                    const d = dim.depth || 0.05, w = dim.width || 0.05, t = dim.thickness || 0.005;
                    const s = new THREE.Shape();
                    s.moveTo(-w/2, -d/2); s.lineTo(w/2, -d/2); s.lineTo(w/2, -d/2 + t);
                    s.lineTo(-w/2 + t, -d/2 + t); s.lineTo(-w/2 + t, d/2); s.lineTo(-w/2, d/2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                    geometry.center();
                }} else if (dim.shape === "USHAPE" || dim.shape === "U" || dim.shape === "CSHAPE" || dim.shape === "C") {{
                    const d = dim.depth || 0.15, bf = dim.flange_width || dim.width || 0.075;
                    const tw = dim.web_thickness || 0.0065, tf = dim.flange_thickness || 0.01;
                    const s = new THREE.Shape();
                    s.moveTo(-bf/2, -d/2); s.lineTo(bf/2, -d/2); s.lineTo(bf/2, -d/2 + tf);
                    s.lineTo(-bf/2 + tw, -d/2 + tf); s.lineTo(-bf/2 + tw, d/2 - tf); s.lineTo(bf/2, d/2 - tf);
                    s.lineTo(bf/2, d/2); s.lineTo(-bf/2, d/2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                    geometry.center();
                }} else if (dim.shape === "TSHAPE" || dim.shape === "T") {{
                    const d = dim.depth || 0.15, bf = dim.flange_width || dim.width || 0.15;
                    const tw = dim.web_thickness || 0.006, tf = dim.flange_thickness || 0.009;
                    const s = new THREE.Shape();
                    s.moveTo(-bf/2, d/2); s.lineTo(bf/2, d/2); s.lineTo(bf/2, d/2 - tf);
                    s.lineTo(tw/2, d/2 - tf); s.lineTo(tw/2, -d/2); s.lineTo(-tw/2, -d/2);
                    s.lineTo(-tw/2, d/2 - tf); s.lineTo(-bf/2, d/2 - tf);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                    geometry.center();
                }} else if (dim.shape === "ARBITRARY" || dim.shape === "ARBITRARY_CLOSED" || dim.shape === "POLYGON" || dim.shape === "ARBITRARY_WITH_VOIDS") {{
                    const pts = dim.points || [];
                    if (pts.length >= 3) {{
                        const s = new THREE.Shape();
                        s.moveTo(pts[0][0], pts[0][1]);
                        for (let i = 1; i < pts.length; i++) {{
                            s.lineTo(pts[i][0], pts[i][1]);
                        }}
                        s.closePath();
                        const voids = dim.voids || [];
                        for (let v = 0; v < voids.length; v++) {{
                            const vpts = voids[v];
                            if (vpts && vpts.length >= 3) {{
                                const hole = new THREE.Path();
                                hole.moveTo(vpts[0][0], vpts[0][1]);
                                for (let j = 1; j < vpts.length; j++) {{
                                    hole.lineTo(vpts[j][0], vpts[j][1]);
                                }}
                                hole.closePath();
                                s.holes.push(hole);
                            }}
                        }}
                        geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                        geometry.center();
                    }} else {{
                        geometry = new THREE.BoxGeometry(dim.width, dim.depth, dim.height);
                    }}
                }} else {{
                    geometry = new THREE.BoxGeometry(dim.width, dim.depth, dim.height);
                }}
            }} else if (data.class === "IfcBeam" || data.class === "IfcMember" || data.class === "IfcRoofFraming" || data.class === "IfcFasciaBoard") {{
                const beamDim = (data.visual_length !== undefined) ? Object.assign({{}}, dim, {{ length: data.visual_length }}) : dim;
                if (beamDim.shape === "CIRCULAR" || beamDim.shape === "CHS") {{
                    geometry = new THREE.CylinderGeometry(beamDim.radius, beamDim.radius, beamDim.length, 32);
                    geometry.rotateZ(-Math.PI / 2);
                }} else if (beamDim.shape === "ELLIPSE") {{
                    geometry = new THREE.CylinderGeometry(1, 1, beamDim.length, 32);
                    geometry.rotateZ(-Math.PI / 2);
                    geometry.scale(1, beamDim.semi_major_axis, beamDim.semi_minor_axis);
                }} else if (beamDim.shape === "RHS" || beamDim.shape === "SHS" || beamDim.shape === "RECTANGLE_HOLLOW" || beamDim.shape === "BOX_HOLLOW") {{
                    const d = beamDim.depth || 0.10, w = beamDim.width || 0.05, t = beamDim.wall_thickness || beamDim.thickness || 0.0032;
                    const s = new THREE.Shape();
                    s.moveTo(-w/2, -d/2); s.lineTo(w/2, -d/2); s.lineTo(w/2, d/2); s.lineTo(-w/2, d/2); s.closePath();
                    if (t > 0 && t < Math.min(w, d) / 2) {{
                        const hole = new THREE.Path();
                        hole.moveTo(-w/2 + t, -d/2 + t); hole.lineTo(w/2 - t, -d/2 + t); hole.lineTo(w/2 - t, d/2 - t); hole.lineTo(-w/2 + t, d/2 - t); hole.closePath();
                        s.holes.push(hole);
                    }}
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "ISHAPE" || beamDim.shape === "I" || beamDim.shape === "H") {{
                    const w = beamDim.overall_width || beamDim.width || 0.2;
                    const d = beamDim.overall_depth || beamDim.depth || 0.2;
                    const tw = beamDim.web_thickness || 0.008;
                    const tf = beamDim.flange_thickness || 0.012;
                    const s = new THREE.Shape();
                    const x1 = -w/2, x2 = -tw/2, x3 = tw/2, x4 = w/2;
                    const y1 = -d/2, y2 = -d/2 + tf, y3 = d/2 - tf, y4 = d/2;
                    s.moveTo(x1, y1); s.lineTo(x4, y1); s.lineTo(x4, y2); s.lineTo(x3, y2);
                    s.lineTo(x3, y3); s.lineTo(x4, y3); s.lineTo(x4, y4); s.lineTo(x1, y4);
                    s.lineTo(x1, y3); s.lineTo(x2, y3); s.lineTo(x2, y2); s.lineTo(x1, y2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "LSHAPE" || beamDim.shape === "L") {{
                    const d = beamDim.depth || 0.05, w = beamDim.width || 0.05, t = beamDim.thickness || 0.005;
                    const s = new THREE.Shape();
                    s.moveTo(-w/2, -d/2); s.lineTo(w/2, -d/2); s.lineTo(w/2, -d/2 + t);
                    s.lineTo(-w/2 + t, -d/2 + t); s.lineTo(-w/2 + t, d/2); s.lineTo(-w/2, d/2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "USHAPE" || beamDim.shape === "U" || beamDim.shape === "CSHAPE" || beamDim.shape === "C") {{
                    const d = beamDim.depth || 0.15, bf = beamDim.flange_width || beamDim.width || 0.075;
                    const tw = beamDim.web_thickness || 0.0065, tf = beamDim.flange_thickness || 0.01;
                    const s = new THREE.Shape();
                    s.moveTo(-bf/2, -d/2); s.lineTo(bf/2, -d/2); s.lineTo(bf/2, -d/2 + tf);
                    s.lineTo(-bf/2 + tw, -d/2 + tf); s.lineTo(-bf/2 + tw, d/2 - tf); s.lineTo(bf/2, d/2 - tf);
                    s.lineTo(bf/2, d/2); s.lineTo(-bf/2, d/2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "TSHAPE" || beamDim.shape === "T") {{
                    const d = beamDim.depth || 0.15, bf = beamDim.flange_width || beamDim.width || 0.15;
                    const tw = beamDim.web_thickness || 0.006, tf = beamDim.flange_thickness || 0.009;
                    const s = new THREE.Shape();
                    s.moveTo(-bf/2, d/2); s.lineTo(bf/2, d/2); s.lineTo(bf/2, d/2 - tf);
                    s.lineTo(tw/2, d/2 - tf); s.lineTo(tw/2, -d/2); s.lineTo(-tw/2, -d/2);
                    s.lineTo(-tw/2, d/2 - tf); s.lineTo(-bf/2, d/2 - tf);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "BOX" || beamDim.shape === "RECTANGLE" || beamDim.shape === "SQUARE") {{
                    const w = beamDim.width || 0.2, d = beamDim.depth || 0.4;
                    const s = new THREE.Shape();
                    s.moveTo(-w/2, -d/2); s.lineTo(w/2, -d/2); s.lineTo(w/2, d/2); s.lineTo(-w/2, d/2);
                    s.closePath();
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                    geometry.center();
                    geometry.rotateY(Math.PI / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else if (beamDim.shape === "ARBITRARY" || beamDim.shape === "ARBITRARY_CLOSED" || beamDim.shape === "POLYGON" || beamDim.shape === "ARBITRARY_WITH_VOIDS") {{
                    const pts = beamDim.points || [];
                    if (pts.length >= 3) {{
                        const s = new THREE.Shape();
                        s.moveTo(pts[0][0], pts[0][1]);
                        for (let i = 1; i < pts.length; i++) {{
                            s.lineTo(pts[i][0], pts[i][1]);
                        }}
                        s.closePath();
                        const voids = beamDim.voids || [];
                        for (let v = 0; v < voids.length; v++) {{
                            const vpts = voids[v];
                            if (vpts && vpts.length >= 3) {{
                                const hole = new THREE.Path();
                                hole.moveTo(vpts[0][0], vpts[0][1]);
                                for (let j = 1; j < vpts.length; j++) {{
                                    hole.lineTo(vpts[j][0], vpts[j][1]);
                                }}
                                hole.closePath();
                                s.holes.push(hole);
                            }}
                        }}
                        geometry = new THREE.ExtrudeGeometry(s, {{ depth: beamDim.length, bevelEnabled: false }});
                        geometry.center();
                        geometry.rotateY(Math.PI / 2);
                        geometry.rotateX(Math.PI / 2);
                    }} else {{
                        geometry = new THREE.BoxGeometry(beamDim.length, beamDim.width || 0.05, beamDim.depth || 0.15);
                    }}
                }} else {{
                    geometry = new THREE.BoxGeometry(beamDim.length, beamDim.width || beamDim.thickness || 0.02, beamDim.height || beamDim.depth || 0.20);
                }}
            }} else if (data.class === "IfcSlab" || data.class === "IfcCovering" || data.class === "IfcSpace") {{
                if (dim.polygon && dim.polygon.length >= 3) {{
                    const s = new THREE.Shape();
                    s.moveTo(dim.polygon[0][0] - data.position[0], dim.polygon[0][1] - data.position[1]);
                    for (let i = 1; i < dim.polygon.length; i++) {{
                        s.lineTo(dim.polygon[i][0] - data.position[0], dim.polygon[i][1] - data.position[1]);
                    }}
                    s.closePath();
                    if (dim.voids && dim.voids.length > 0) {{
                        for (let v = 0; v < dim.voids.length; v++) {{
                            const vpts = dim.voids[v];
                            if (vpts && vpts.length >= 3) {{
                                const hole = new THREE.Path();
                                hole.moveTo(vpts[0][0] - data.position[0], vpts[0][1] - data.position[1]);
                                for (let j = 1; j < vpts.length; j++) {{
                                    hole.lineTo(vpts[j][0] - data.position[0], vpts[j][1] - data.position[1]);
                                }}
                                hole.closePath();
                                s.holes.push(hole);
                            }}
                        }}
                    }}
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: dim.height, bevelEnabled: false }});
                    geometry.center();
                }} else {{
                    geometry = new THREE.BoxGeometry(dim.width, dim.depth, dim.height);
                }}
            }} else if (data.class === "IfcFlowController") {{
                const w = dim.width || 0.8, d = dim.depth || 0.5, h = dim.height || 0.4;
                geometry = new THREE.BoxGeometry(w, d, h);
            }} else if (data.class === "IfcWall") {{
                if (data.dimensions && data.dimensions.footprint && data.dimensions.footprint.length >= 3) {{
                    const shape = new THREE.Shape();
                    const pts = data.dimensions.footprint;
                    shape.moveTo(pts[0][0], pts[0][1]);
                    for (let i = 1; i < pts.length; i++) shape.lineTo(pts[i][0], pts[i][1]);
                    shape.closePath();
                    geometry = new THREE.ExtrudeGeometry(shape, {{ depth: dim.height, bevelEnabled: false }});
                }} else if (dim.openings && dim.openings.length > 0 && dim.length > 0 && dim.height > 0) {{
                    const L = dim.length, H = dim.height, T = dim.thickness || 0.15;
                    const doors = [];
                    const windows = [];
                    dim.openings.forEach(op => {{
                        const u0 = Math.max(-L / 2 + 0.01, (op.offset - op.width / 2) - L / 2);
                        const u1 = Math.min(L / 2 - 0.01, (op.offset + op.width / 2) - L / 2);
                        const v0 = (op.sill || 0) - H / 2;
                        const v1 = Math.min(H / 2 - 0.01, (op.sill || 0) + op.height - H / 2);
                        if (u1 > u0 && v1 > v0) {{
                            if ((op.sill || 0) <= 0.005) doors.push({{ u0, u1, v1 }});
                            else windows.push({{ u0, u1, v0, v1 }});
                        }}
                    }});
                    doors.sort((a, b) => a.u0 - b.u0);
                    const s = new THREE.Shape();
                    s.moveTo(-L / 2, -H / 2);
                    doors.forEach(d => {{
                        s.lineTo(d.u0, -H / 2);
                        s.lineTo(d.u0, d.v1);
                        s.lineTo(d.u1, d.v1);
                        s.lineTo(d.u1, -H / 2);
                    }});
                    s.lineTo(L / 2, -H / 2);
                    s.lineTo(L / 2, H / 2);
                    s.lineTo(-L / 2, H / 2);
                    s.closePath();
                    windows.forEach(w => {{
                        const hole = new THREE.Path();
                        hole.moveTo(w.u0, w.v0);
                        hole.lineTo(w.u1, w.v0);
                        hole.lineTo(w.u1, w.v1);
                        hole.lineTo(w.u0, w.v1);
                        hole.closePath();
                        s.holes.push(hole);
                    }});
                    geometry = new THREE.ExtrudeGeometry(s, {{ depth: T, bevelEnabled: false }});
                    geometry.translate(0, 0, -T / 2);
                    geometry.rotateX(Math.PI / 2);
                }} else {{
                    geometry = new THREE.BoxGeometry(dim.length, dim.thickness, dim.height);
                }}
            }} else if (data.class === "IfcDoor") {{
                const w = dim.width || 0.9;
                const h = dim.height || 2.1;
                const f_d = dim.thickness || dim.frame_thickness || 0.15;
                const f_w = dim.frame_width || 0.05;
                const c_w = dim.casing_width || 0.076;
                const c_t = dim.casing_thickness || 0.025;
                const p_t = dim.panel_thickness || 0.035;
                const p_w = Math.max(0.01, w - 2 * f_w);
                const p_h = Math.max(0.01, h - f_w);

                const doorGroup = new THREE.Group();
                const opType = (dim.operation_type || data.operation_type || "").toUpperCase();
                const isSliding = opType.includes("SLIDING");
                const isDouble = opType.includes("DOUBLE");
                const isGlass = (data.material && data.material.toLowerCase().includes("glass")) || (data.tag && data.tag.toLowerCase().includes("glass"));
                const isBlackAlum = isSliding || (data.material && data.material.toLowerCase().includes("alum"));
                const doorMat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(isBlackAlum ? "#18181B" : (data.color || "#8B4513")),
                    roughness: isBlackAlum ? 0.35 : 0.5,
                    metalness: isBlackAlum ? 0.45 : 0.1
                }});
                const leafMat = isGlass ? new THREE.MeshStandardMaterial({{
                    color: new THREE.Color("#38BDF8"),
                    transparent: true,
                    opacity: 0.45,
                    roughness: 0.1
                }}) : doorMat;

                // 1. Frame Jambs & Head (and Sill Track for Sliding)
                const fLeftGeom = new THREE.BoxGeometry(f_w, f_d, h);
                const fLeftMesh = new THREE.Mesh(fLeftGeom, doorMat);
                fLeftMesh.position.set(-w/2 + f_w/2, 0, 0);
                doorGroup.add(fLeftMesh);

                const fRightGeom = new THREE.BoxGeometry(f_w, f_d, h);
                const fRightMesh = new THREE.Mesh(fRightGeom, doorMat);
                fRightMesh.position.set(w/2 - f_w/2, 0, 0);
                doorGroup.add(fRightMesh);

                const fTopGeom = new THREE.BoxGeometry(w, f_d, f_w);
                const fTopMesh = new THREE.Mesh(fTopGeom, doorMat);
                fTopMesh.position.set(0, 0, h/2 - f_w/2);
                doorGroup.add(fTopMesh);

                if (isSliding) {{
                    const fBotMesh = new THREE.Mesh(new THREE.BoxGeometry(w, f_d, 0.03), doorMat);
                    fBotMesh.position.set(0, 0, -h/2 + 0.015);
                    doorGroup.add(fBotMesh);
                }}

                // 2. Trim Casings (Front and Back jamb & head trims)
                const cSideGeom = new THREE.BoxGeometry(c_w, c_t, h + c_w);
                const cHeadGeom = new THREE.BoxGeometry(w + 2*c_w, c_t, c_w);

                // Front Casing (Y = f_d/2 + c_t/2)
                const cFLeft = new THREE.Mesh(cSideGeom, doorMat);
                cFLeft.position.set(-w/2 - c_w/2, f_d/2 + c_t/2, c_w/2);
                doorGroup.add(cFLeft);

                const cFRight = new THREE.Mesh(cSideGeom, doorMat);
                cFRight.position.set(w/2 + c_w/2, f_d/2 + c_t/2, c_w/2);
                doorGroup.add(cFRight);

                const cFHead = new THREE.Mesh(cHeadGeom, doorMat);
                cFHead.position.set(0, f_d/2 + c_t/2, h/2 + c_w/2);
                doorGroup.add(cFHead);

                // Back Casing (Y = -f_d/2 - c_t/2)
                const cBLeft = new THREE.Mesh(cSideGeom, doorMat);
                cBLeft.position.set(-w/2 - c_w/2, -f_d/2 - c_t/2, c_w/2);
                doorGroup.add(cBLeft);

                const cBRight = new THREE.Mesh(cSideGeom, doorMat);
                cBRight.position.set(w/2 + c_w/2, -f_d/2 - c_t/2, c_w/2);
                doorGroup.add(cBRight);

                const cBHead = new THREE.Mesh(cHeadGeom, doorMat);
                cBHead.position.set(0, -f_d/2 - c_t/2, h/2 + c_w/2);
                doorGroup.add(cBHead);

                // 3. Door Leaf Panel(s)
                if (isSliding) {{
                    const overlap = 0.045;
                    const sashW = p_w / 2 + overlap / 2;
                    const sashH = Math.max(0.1, p_h - 0.03);
                    const stile = 0.045;
                    const sashD = 0.032;
                    const buildSlidingSash = (cx, cy, cz) => {{
                        const sg = new THREE.Group();
                        const sV = new THREE.BoxGeometry(stile, sashD, sashH);
                        const sH = new THREE.BoxGeometry(sashW, sashD, stile);
                        const mL = new THREE.Mesh(sV, doorMat); mL.position.set(-sashW/2 + stile/2, 0, 0); sg.add(mL);
                        const mR = new THREE.Mesh(sV, doorMat); mR.position.set(sashW/2 - stile/2, 0, 0); sg.add(mR);
                        const mT = new THREE.Mesh(sH, doorMat); mT.position.set(0, 0, sashH/2 - stile/2); sg.add(mT);
                        const mB = new THREE.Mesh(sH, doorMat); mB.position.set(0, 0, -sashH/2 + stile/2); sg.add(mB);
                        const glassPane = new THREE.Mesh(
                            new THREE.BoxGeometry(Math.max(0.05, sashW - 2*stile), 0.012, Math.max(0.05, sashH - 2*stile)),
                            leafMat
                        );
                        sg.add(glassPane);
                        sg.position.set(cx, cy, cz);
                        doorGroup.add(sg);
                    }};
                    // Fixed sash (rear track) + Sliding sash (front track) overlapping at center
                    buildSlidingSash(-p_w / 4 + overlap / 4, -0.020, -f_w / 2 + 0.015);
                    buildSlidingSash(p_w / 4 - overlap / 4, 0.020, -f_w / 2 + 0.015);
                }} else if (isDouble) {{
                    const leafW = p_w / 2 - 0.004;
                    const leafGeom = new THREE.BoxGeometry(leafW, p_t, p_h);
                    const leftLeaf = new THREE.Mesh(leafGeom, leafMat);
                    leftLeaf.position.set(-p_w / 4 - 0.002, 0, -f_w / 2);
                    doorGroup.add(leftLeaf);
                    const rightLeaf = new THREE.Mesh(leafGeom, leafMat);
                    rightLeaf.position.set(p_w / 4 + 0.002, 0, -f_w / 2);
                    doorGroup.add(rightLeaf);
                }} else {{
                    const panelGeom = new THREE.BoxGeometry(p_w, p_t, p_h);
                    const panelMesh = new THREE.Mesh(panelGeom, leafMat);
                    panelMesh.position.set(0, 0, -f_w/2);
                    doorGroup.add(panelMesh);
                }}
                if (debimLowPoly) {{
                    const hwGroup = debimLowPoly.createDoorHardware(p_w, p_t, p_h, {{ operation_type: opType }});
                    hwGroup.position.set(0, 0, -f_w / 2);
                    doorGroup.add(hwGroup);
                }}

                if (data.position) doorGroup.position.set(...data.position);
                if (data.rotation) doorGroup.rotation.set(data.rotation[0], data.rotation[1], data.rotation[2]);

                doorGroup.userData = data;
                let layerPath = data.layer || "general/other";
                if (!layerPath.includes("/")) layerPath = "general/" + layerPath;
                doorGroup.userData.layer = layerPath;

                scene.add(doorGroup);
                pickableObjects.push(doorGroup);
                return;
            }} else if (data.class === "IfcWindow") {{
                const fw = dim.frame_width || 0.05;
                const op = (dim.operation_type || "").toUpperCase();
                const isVoidOpening = op.includes("VOID") || op.includes("OPENING");
                const hasCenterMullion = !isVoidOpening && (op.includes("DOUBLE") || op.includes("MULLION"));
                const winGroup = new THREE.Group();
                const frameMat = new THREE.MeshStandardMaterial({{ color: 0x334155, roughness: 0.35, metalness: 0.7 }});
                const fDepth = dim.thickness;
                const effFw = isVoidOpening ? 0.02 : fw;
                // Outer frame (left, right, top, bottom)
                const vFrame = new THREE.BoxGeometry(effFw, fDepth, dim.height);
                const hFrame = new THREE.BoxGeometry(Math.max(0.05, dim.width - 2 * effFw), fDepth, effFw);
                const fL = new THREE.Mesh(vFrame, frameMat); fL.position.set(-dim.width / 2 + effFw / 2, 0, 0); winGroup.add(fL);
                const fR = new THREE.Mesh(vFrame, frameMat); fR.position.set(dim.width / 2 - effFw / 2, 0, 0); winGroup.add(fR);
                const fT = new THREE.Mesh(hFrame, frameMat); fT.position.set(0, 0, dim.height / 2 - effFw / 2); winGroup.add(fT);
                const fB = new THREE.Mesh(hFrame, frameMat); fB.position.set(0, 0, -dim.height / 2 + effFw / 2); winGroup.add(fB);
                if (hasCenterMullion) {{
                    const mC = new THREE.Mesh(new THREE.BoxGeometry(effFw, fDepth * 0.9, Math.max(0.05, dim.height - 2 * effFw)), frameMat);
                    winGroup.add(mC);
                }}
                if (!isVoidOpening) {{
                    const glassMat = new THREE.MeshStandardMaterial({{
                        color: new THREE.Color(data.color || "#00FFFF"),
                        transparent: true,
                        opacity: data.opacity || 0.45,
                        roughness: 0.15,
                        metalness: 0.1
                    }});
                    const glass = new THREE.Mesh(
                        new THREE.BoxGeometry(Math.max(0.05, dim.width - 2 * effFw), 0.015, Math.max(0.05, dim.height - 2 * effFw)),
                        glassMat
                    );
                    winGroup.add(glass);
                    if (debimLowPoly) {{
                        winGroup.add(debimLowPoly.createWindowHardware(dim.width, fDepth, dim.height, {{ operation_type: op }}));
                    }}
                }}
                if (data.position) winGroup.position.set(...data.position);
                if (data.rotation) winGroup.rotation.set(data.rotation[0], data.rotation[1], data.rotation[2]);
                winGroup.userData = data;
                let wLayerPath = data.layer || "general/other";
                if (!wLayerPath.includes("/")) wLayerPath = "general/" + wLayerPath;
                winGroup.userData.layer = wLayerPath;
                scene.add(winGroup);
                pickableObjects.push(winGroup);
                return;
            }} else if (debimLowPoly && dim.shape !== "CYLINDER" && (
                data.class === "IfcSanitaryTerminal" || data.class === "IfcWasteTerminal" ||
                data.class === "IfcFurniture" || data.class === "IfcFurnishingElement" || data.furniture_type ||
                data.class === "IfcChimney" || data.class === "IfcDiscreteAccessory" ||
                data.class === "IfcUnitaryEquipment" || data.class === "IfcOutlet" || data.class === "IfcSwitchingDevice" ||
                data.class === "IfcDistributionBoard" || data.class === "IfcElectricDistributionBoard" ||
                data.class === "IfcLightFixture" || data.class === "IfcAirTerminal" || data.class === "IfcDamper" ||
                data.class === "IfcFlowController" || data.class === "IfcFlowMovingDevice" || data.class === "IfcEnergyConversionDevice" ||
                data.class === "IfcDistributionChamberElement" || data.class === "IfcDistributionChamber" ||
                data.class === "IfcFan" || data.class === "IfcTank" || data.class === "IfcPump" ||
                data.class === "IfcFlowMeter" || data.class === "IfcFlowStorageDevice" ||
                data.class === "IfcValve" || data.class === "IfcPipeFitting" || data.class === "IfcFlowFitting" ||
                data.class === "IfcRoad" || data.class === "IfcRoadPart" || data.class === "IfcPavement" || data.class === "IfcKerb" ||
                data.class === "IfcBridge" || data.class === "IfcBridgePart" || data.class === "IfcBearing" ||
                data.class === "IfcTrackElement" || data.class === "IfcMarineFacility" || data.class === "IfcMarinePart" ||
                data.class === "IfcMooringDevice" || data.class === "IfcNavigationElement" || data.class === "IfcImpactProtectionDevice" ||
                data.class === "IfcDistributionFlowElement" || data.class === "IfcRetainingWall" ||
                data.class === "IfcEarthworksElement" || data.class === "IfcEarthworksCut" || data.class === "IfcEarthworksFill" ||
                data.class === "IfcGeotechnicalStratum" || data.class === "IfcSoil" || data.class === "IfcFacilityPart" ||
                ((data.class === "IfcBuildingElementProxy" || data.class === "IfcCustomElement") &&
                 !/(mirror|plywood|tile|granito)/i.test((data.material || "") + " " + (data.tag || "")))
            )) {{
                const w = (dim.length && dim.width) ? dim.length : (dim.width || dim.length || 0.5);
                const d = (dim.length && dim.width) ? (dim.depth || dim.width) : (dim.depth || dim.thickness || dim.base_width || 0.5);
                const h = dim.height || dim.thickness || 0.5;
                const ft = [
                    data.furniture_type, data.equipment_type, data.outlet_type, data.board_type,
                    data.fan_type, data.tank_type, data.damper_type, data.controller_type,
                    data.terminal_type, data.fixture_type, data.fender_type, data.bollard_type,
                    data.predefined_type, data.ifc_class, data.tag, data.fixture_name_th, data.name
                ].filter(Boolean).join(" ").trim();
                const lpGroup = debimLowPoly.createForClass(data.class, ft, w, d, h, data);
                if (data.visual_position) lpGroup.position.set(...data.visual_position);
                else if (data.position) lpGroup.position.set(...data.position);
                if (data.direction_vector_3d) {{
                    const dv = data.direction_vector_3d;
                    const dir = new THREE.Vector3(dv[0], dv[1], dv[2]).normalize();
                    if (dir.lengthSq() > 1e-6) {{
                        lpGroup.quaternion.setFromUnitVectors(new THREE.Vector3(1, 0, 0), dir);
                    }}
                }} else if (data.rotation) {{
                    const rx = Math.abs(data.rotation[0]) > 6.29 ? data.rotation[0] * Math.PI / 180 : data.rotation[0];
                    const ry = Math.abs(data.rotation[1]) > 6.29 ? data.rotation[1] * Math.PI / 180 : data.rotation[1];
                    const rz = Math.abs(data.rotation[2]) > 6.29 ? data.rotation[2] * Math.PI / 180 : data.rotation[2];
                    lpGroup.rotation.set(rx, ry, rz);
                }}
                lpGroup.userData = data;
                let defaultCat = "general";
                if (data.class === "IfcSanitaryTerminal" || data.class === "IfcWasteTerminal") defaultCat = "mep/sanitary";
                else if (data.class === "IfcFurniture" || data.class === "IfcFurnishingElement" || data.furniture_type) defaultCat = "interior/furniture";
                else if (/^(IfcUnitary|IfcOutlet|IfcSwitch|IfcDistribution|IfcElectric|IfcLight|IfcAir|IfcDamper|IfcFlow|IfcEnergy|IfcFan|IfcTank|IfcPump|IfcValve|IfcPipe)/.test(data.class)) defaultCat = "mep/equipment";
                else defaultCat = "civil/infrastructure";
                let layerPath = data.layer || defaultCat;
                if (!layerPath.includes("/")) layerPath = defaultCat.split("/")[0] + "/" + layerPath;
                lpGroup.userData.layer = layerPath;
                scene.add(lpGroup);
                pickableObjects.push(lpGroup);
                return;
            }} else if (data.class === "IfcRamp") {{
                geometry = new THREE.BoxGeometry(dim.length || dim.width || 2.0, dim.width || 1.2, dim.height || 0.2);
            }} else if (dim.shape === "CYLINDER") {{
                const r = dim.radius || 0.5;
                const h = dim.height || 1.0;
                geometry = new THREE.CylinderGeometry(r, r, h, 32);
                geometry.rotateX(Math.PI / 2);
            }} else {{
                geometry = new THREE.BoxGeometry(dim.width || 1, dim.depth || 1, dim.height || 1);
            }}

            const isFraming = data.class === "IfcRoofFraming" || (data.material && data.material.includes("STEEL"));
            const matOptions = {{
                color: new THREE.Color(data.color || "#808080"),
                roughness: isFraming ? 0.3 : 0.5,
                metalness: isFraming ? 0.6 : 0.1
            }};
            if (data.transparent) {{
                matOptions.transparent = true;
                matOptions.opacity = data.opacity || 0.6;
            }}

            const material = new THREE.MeshStandardMaterial(matOptions);
            const mesh = new THREE.Mesh(geometry, material);

            if (data.visual_position) mesh.position.set(...data.visual_position);
            else if (data.position) mesh.position.set(...data.position);
            if (data.direction_vector_3d) {{
                const d = data.direction_vector_3d;
                const dir = new THREE.Vector3(d[0], d[1], d[2]).normalize();
                if (data.class === "IfcColumn" || data.predefined_type === "PROT_SLEEVE") {{
                    const defaultDir = new THREE.Vector3(0, 0, 1);
                    const q = new THREE.Quaternion().setFromUnitVectors(defaultDir, dir);
                    mesh.quaternion.copy(q);
                    if (data.rotation_z) {{ mesh.rotateZ(data.rotation_z); }}
                }} else if (data.class === "IfcBeam" || data.class === "IfcMember" || data.class === "IfcRoofFraming" || data.class === "IfcFasciaBoard" || data.class === "IfcRamp") {{
                    if (data.up_vector) {{
                        const up = new THREE.Vector3(data.up_vector[0], data.up_vector[1], data.up_vector[2]).normalize();
                        const yAxis = new THREE.Vector3().crossVectors(up, dir);
                        if (yAxis.lengthSq() > 1e-6) {{
                            yAxis.normalize();
                            const zAxis = new THREE.Vector3().crossVectors(dir, yAxis).normalize();
                            const m = new THREE.Matrix4().makeBasis(dir, yAxis, zAxis);
                            mesh.quaternion.setFromRotationMatrix(m);
                        }} else {{
                            const defaultDir = new THREE.Vector3(1, 0, 0);
                            mesh.quaternion.setFromUnitVectors(defaultDir, dir);
                        }}
                    }} else {{
                        const defaultDir = new THREE.Vector3(1, 0, 0);
                        const q = new THREE.Quaternion().setFromUnitVectors(defaultDir, dir);
                        mesh.quaternion.copy(q);
                    }}
                }}
            }} else if (data.rotation) {{
                mesh.rotation.set(data.rotation[0], data.rotation[1], data.rotation[2]);
            }}

            const edges = new THREE.EdgesGeometry(geometry);
            const line = new THREE.LineSegments(
                edges,
                new THREE.LineBasicMaterial({{ color: 0x000000, linewidth: 1 }})
            );
            mesh.add(line);
            mesh.userData = data;

            let layerPath = data.layer || "general/other";
            if (!layerPath.includes("/")) {{
                layerPath = "general/" + layerPath;
            }}
            mesh.userData.layer = layerPath;

            scene.add(mesh);
            pickableObjects.push(mesh);
        }}

        sceneData.elements.forEach(data => {{
            let object3D;

            const cleanSrc = data.source ? data.source.split("?")[0].toLowerCase() : "";
            if (cleanSrc.endsWith(".glb") || cleanSrc.endsWith(".gltf")) {{
                gltfLoader.load(
                    data.source,
                    function (gltf) {{
                        const model = gltf.scene;
                        if (data.position) model.position.set(...data.position);
                        if (data.rotation) model.rotation.set(...data.rotation);
                        if (data.scale) model.scale.set(...data.scale);
                        model.userData = data;
                        let layerPath = data.layer || "general/other";
                        if (!layerPath.includes("/")) layerPath = "general/" + layerPath;
                        model.userData.layer = layerPath;

                        model.traverse((child) => {{
                            if (child.isMesh) {{
                                child.userData = data;
                                child.userData.layer = layerPath;
                            }}
                        }});

                        scene.add(model);
                        pickableObjects.push(model);
                    }},
                    undefined,
                    function (error) {{
                        renderProceduralBox(data);
                    }}
                );
                return;
            }}

            if (data.geometry_type === "triangulated_mesh") {{
                const geom = new THREE.BufferGeometry();
                const verts = new Float32Array(data.vertices.flat());
                geom.setAttribute('position', new THREE.BufferAttribute(verts, 3));
                if (data.faces && data.faces.length > 0) {{
                    const indices = new Uint32Array(data.faces.flat().map(i => i - 1));
                    geom.setIndex(new THREE.BufferAttribute(indices, 1));
                }}
                geom.computeVertexNormals();

                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#F59E0B"),
                    roughness: 0.55,
                    metalness: 0.1,
                    side: THREE.DoubleSide
                }});
                const mesh = new THREE.Mesh(geom, mat);
                const edges = new THREE.EdgesGeometry(geom, 20);
                mesh.add(new THREE.LineSegments(edges, new THREE.LineBasicMaterial({{ color: 0x111111 }})));
                object3D = mesh;
            }} else if (data.geometry_type === "cylinder_segment") {{
                const p1 = new THREE.Vector3(...data.points[0]);
                const p2 = new THREE.Vector3(...data.points[1]);
                const dir = new THREE.Vector3().subVectors(p2, p1);
                const len = dir.length();
                if (len < 1e-4) return;
                const r = data.radius || 0.02;
                const geom = new THREE.CylinderGeometry(r, r, len, 12);
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#475569"),
                    roughness: 0.35,
                    metalness: 0.55
                }});
                const mesh = new THREE.Mesh(geom, mat);
                mesh.position.copy(p1).addScaledVector(dir, 0.5);
                mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
                object3D = mesh;
            }} else if (data.geometry_type === "box_segment") {{
                const p1 = new THREE.Vector3(...data.points[0]);
                const p2 = new THREE.Vector3(...data.points[1]);
                const dir = new THREE.Vector3().subVectors(p2, p1);
                const len = dir.length();
                if (len < 1e-4) return;
                const w = data.width || 0.05;
                const d = data.depth || 0.04;
                const geom = new THREE.BoxGeometry(w, len, d);
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#475569"),
                    roughness: 0.4,
                    metalness: 0.45
                }});
                const mesh = new THREE.Mesh(geom, mat);
                mesh.position.copy(p1).addScaledVector(dir, 0.5);
                mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
                const edges = new THREE.EdgesGeometry(geom, 20);
                mesh.add(new THREE.LineSegments(edges, new THREE.LineBasicMaterial({{ color: 0x111111 }})));
                object3D = mesh;
            }} else if (data.geometry_type === "sphere") {{
                const r = data.radius || 0.024;
                const geom = new THREE.SphereGeometry(r, 12, 10);
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#475569"),
                    roughness: 0.35,
                    metalness: 0.55
                }});
                const mesh = new THREE.Mesh(geom, mat);
                if (data.visual_position) mesh.position.set(...data.visual_position);
            else if (data.position) mesh.position.set(...data.position);
                object3D = mesh;
            }} else if (data.geometry_type === "swept_disk") {{
                const points = data.points.map(p => new THREE.Vector3(...p));
                const curve = new THREE.CatmullRomCurve3(points);
                const tubeGeom = new THREE.TubeGeometry(curve, 64, data.radius, 16, false);
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#38bdf8"),
                    roughness: 0.4,
                    metalness: 0.2
                }});
                object3D = new THREE.Mesh(tubeGeom, mat);
            }} else if (data.geometry_type === "revolved_area") {{
                const prof = data.profile || {{}};
                const w = prof.width || 0.4;
                const d = prof.depth || 0.4;
                const shape = new THREE.Shape();
                shape.moveTo(-w/2, -d/2);
                shape.lineTo(w/2, -d/2);
                shape.lineTo(w/2, d/2);
                shape.lineTo(-w/2, d/2);
                shape.closePath();
                const pts2d = shape.getPoints(12);
                const points = pts2d.map(p => new THREE.Vector2(p.x, p.y));
                const segments = Math.max(12, Math.round((data.revolution_angle / 360) * 32));
                const phiLength = (data.revolution_angle / 360) * Math.PI * 2;
                const latheGeom = new THREE.LatheGeometry(points, segments, 0, phiLength);
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color || "#a855f7"),
                    roughness: 0.5,
                    metalness: 0.1,
                    side: THREE.DoubleSide
                }});
                object3D = new THREE.Mesh(latheGeom, mat);
                if (data.position) object3D.position.set(...data.position);
            }} else if (debimLowPoly && data.class === "IfcPipeSegment" && data.points && data.points.length >= 2) {{
                const isGutter = (data.tag || "").toUpperCase().includes("GUTTER");
                const pipeDiam = (data.dimensions && data.dimensions.diameter) ? data.dimensions.diameter : 0.05;
                object3D = isGutter
                    ? debimLowPoly.createRainGutter(data.points, {{ width: pipeDiam, color: data.color, open_start: data.open_start, open_end: data.open_end }})
                    : debimLowPoly.createPipeRun(data.points, {{ diameter: pipeDiam, system_type: data.system_type, color: data.color }});
            }} else if (debimLowPoly && data.class === "IfcDuctSegment" && data.points && data.points.length >= 2) {{
                const dDim = data.dimensions || {{}};
                object3D = debimLowPoly.createDuctRun(data.points, {{ width: dDim.width || 0.25, height: dDim.height || 0.20, system_type: data.system_type, color: data.color }});
            }} else if (debimLowPoly && data.class === "IfcCableCarrierSegment" && data.points && data.points.length >= 2) {{
                const cDiam = (data.dimensions && data.dimensions.diameter) ? data.dimensions.diameter : 0.04;
                object3D = debimLowPoly.createCableCarrierRun(data.points, {{ diameter: cDiam, system_type: data.system_type, color: data.color }});
            }} else if (debimLowPoly && (data.class === "IfcRailway" || data.class === "IfcRailwayPart") && data.points && data.points.length >= 2) {{
                const rDim = data.dimensions || {{}};
                object3D = debimLowPoly.createRailwayTrack(data.points, {{ track_gauge: rDim.track_gauge || 1.435 }});
            }} else if (debimLowPoly && data.class === "IfcTrackElement" && data.points && data.points.length >= 2) {{
                object3D = debimLowPoly.createRailwayTrack(data.points, {{ single_rail: true }});
            }} else if (debimLowPoly && data.class === "IfcKerb" && data.points && data.points.length >= 2) {{
                const kDim = data.dimensions || {{}};
                object3D = debimLowPoly.createKerbRun(data.points, {{ width: kDim.width || 0.15, height: kDim.height || 0.30 }});
            }} else if (debimLowPoly && data.class === "IfcImpactProtectionDevice" && data.points && data.points.length >= 2) {{
                const iDim = data.dimensions || {{}};
                object3D = debimLowPoly.createGuardrailRun(data.points, {{ width: iDim.width || 0.20, height: iDim.height || 0.80 }});
            }} else if (debimLowPoly && data.class === "IfcAlignment" && data.geometry_type === "line" && data.points && data.points.length >= 2) {{
                object3D = debimLowPoly.createAlignmentRun(data.points, {{ predefined_type: data.predefined_type }});
            }} else if (data.geometry_type === "line" || data.geometry_type === "line_loop") {{
                const points = data.points.map(p => new THREE.Vector3(...p));
                const lineGeom = new THREE.BufferGeometry().setFromPoints(points);
                const lineMat = new THREE.LineBasicMaterial({{
                    color: new THREE.Color(data.color),
                    linewidth: data.linewidth || 2,
                }});
                object3D = (data.geometry_type === "line_loop")
                    ? new THREE.LineLoop(lineGeom, lineMat)
                    : new THREE.Line(lineGeom, lineMat);
            }} else if (data.geometry_type === "thick_polygon") {{
                const pts = data.points;
                const n = data.normal || [0, 0, 1];
                const t = data.thickness || 0.025;
                const topPts = pts.map(p => [p[0] + n[0] * t, p[1] + n[1] * t, p[2] + n[2] * t]);
                const vertices = [];
                // Bottom & top faces (fan triangulation)
                for (let i = 1; i < pts.length - 1; i++) {{
                    vertices.push(...pts[0], ...pts[i + 1], ...pts[i]);
                    vertices.push(...topPts[0], ...topPts[i], ...topPts[i + 1]);
                }}
                // Side faces
                for (let i = 0; i < pts.length; i++) {{
                    const j = (i + 1) % pts.length;
                    vertices.push(...pts[i], ...pts[j], ...topPts[j]);
                    vertices.push(...pts[i], ...topPts[j], ...topPts[i]);
                }}
                const geom = new THREE.BufferGeometry();
                geom.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
                geom.computeVertexNormals();
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color),
                    roughness: 0.6,
                    metalness: 0.1,
                    side: THREE.DoubleSide,
                }});
                const mesh = new THREE.Mesh(geom, mat);
                const edges = new THREE.EdgesGeometry(geom, 20);
                mesh.add(new THREE.LineSegments(edges, new THREE.LineBasicMaterial({{ color: 0x111111 }})));
                object3D = mesh;
            }} else if (data.geometry_type === "ridge_cap" || data.geometry_type === "valley_gutter") {{
                const p1 = new THREE.Vector3(...data.points[0]);
                const p2 = new THREE.Vector3(...data.points[1]);
                const dir = new THREE.Vector3().subVectors(p2, p1);
                const len = dir.length() || 1.0;
                dir.normalize();
                const up = new THREE.Vector3(0, 0, 1);
                let side = new THREE.Vector3().crossVectors(dir, up);
                if (side.lengthSq() < 1e-6) side.set(1, 0, 0);
                side.normalize();
                const perpUp = new THREE.Vector3().crossVectors(side, dir).normalize();
                const isValley = data.geometry_type === "valley_gutter";
                const halfW = (isValley ? (data.gutter_width || 0.26) : (data.cap_width || 0.24)) / 2.0;
                const hDrop = isValley ? (data.gutter_depth || 0.05) : (data.cap_height || 0.06);
                const sign = isValley ? 1.0 : -1.0;

                // 3 profile points at start & end: Left wing, Center apex/trough, Right wing
                const sL = p1.clone().addScaledVector(side, -halfW).addScaledVector(perpUp, sign * hDrop);
                const sC = p1.clone();
                const sR = p1.clone().addScaledVector(side, halfW).addScaledVector(perpUp, sign * hDrop);
                const eL = p2.clone().addScaledVector(side, -halfW).addScaledVector(perpUp, sign * hDrop);
                const eC = p2.clone();
                const eR = p2.clone().addScaledVector(side, halfW).addScaledVector(perpUp, sign * hDrop);

                const vertices = [
                    sL.x, sL.y, sL.z, sC.x, sC.y, sC.z, eC.x, eC.y, eC.z,
                    sL.x, sL.y, sL.z, eC.x, eC.y, eC.z, eL.x, eL.y, eL.z,
                    sC.x, sC.y, sC.z, sR.x, sR.y, sR.z, eR.x, eR.y, eR.z,
                    sC.x, sC.y, sC.z, eR.x, eR.y, eR.z, eC.x, eC.y, eC.z,
                ];
                const geom = new THREE.BufferGeometry();
                geom.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
                geom.computeVertexNormals();
                const mat = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color(data.color),
                    roughness: isValley ? 0.35 : 0.65,
                    metalness: isValley ? 0.6 : 0.1,
                    side: THREE.DoubleSide,
                }});
                const mesh = new THREE.Mesh(geom, mat);
                const edges = new THREE.EdgesGeometry(geom, 20);
                mesh.add(new THREE.LineSegments(edges, new THREE.LineBasicMaterial({{ color: 0x111111 }})));
                object3D = mesh;
            }} else if (data.geometry_type === "polygon") {{
                const geom = new THREE.BufferGeometry();
                const vertices = [];
                const pts = data.points;
                if (pts.length === 3) {{
                    vertices.push(...pts[0], ...pts[1], ...pts[2]);
                }} else if (pts.length >= 4) {{
                    for (let i = 1; i < pts.length - 1; i++) {{
                        vertices.push(...pts[0], ...pts[i], ...pts[i + 1]);
                    }}
                }}
                geom.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
                geom.computeVertexNormals();

                const matOptions = {{
                    color: new THREE.Color(data.color),
                    roughness: 0.6,
                    metalness: 0.1,
                    side: THREE.DoubleSide,
                }};
                if (data.material === "GLASS_TEMPERED" || (data.opacity !== undefined && data.opacity < 1.0)) {{
                    matOptions.transparent = true;
                    matOptions.opacity = data.opacity !== undefined ? data.opacity : 0.35;
                    matOptions.roughness = 0.15;
                    matOptions.metalness = 0.1;
                    matOptions.depthWrite = false;
                }}
                const mat = new THREE.MeshStandardMaterial(matOptions);
                const mesh = new THREE.Mesh(geom, mat);

                const edges = new THREE.EdgesGeometry(geom);
                const line = new THREE.LineSegments(
                    edges,
                    new THREE.LineBasicMaterial({{ color: 0x111111, linewidth: 1 }})
                );
                mesh.add(line);
                object3D = mesh;
            }} else {{
                renderProceduralBox(data);
                return;
            }}

            object3D.userData = data;

            let layerPath = data.layer || "general/other";
            if (!layerPath.includes("/")) {{
                layerPath = "general/" + layerPath;
            }}
            object3D.userData.layer = layerPath;

            scene.add(object3D);
            pickableObjects.push(object3D);
        }});

        // Automatic Model Bounding Box & Target Framing
        const modelBox = new THREE.Box3();
        pickableObjects.forEach(obj => modelBox.expandByObject(obj));
        const bCenter = new THREE.Vector3();
        const bSize = new THREE.Vector3();
        modelBox.getCenter(bCenter);
        modelBox.getSize(bSize);

        const targetX = (isFinite(bCenter.x) && bSize.x > 0.1) ? bCenter.x : centerX;
        const targetY = (isFinite(bCenter.y) && bSize.y > 0.1) ? bCenter.y : centerY;
        const targetZ = (isFinite(bCenter.z) && bSize.z > 0.1) ? bCenter.z : 2.5;
        const maxSpan = Math.max(bSize.x, bSize.y, bSize.z, 15);

        // Camera position setup (Default: ISO View framed to model)
        camera.position.set(targetX + maxSpan * 0.9, targetY - maxSpan * 1.2, targetZ + maxSpan * 0.8);
        camera.up.set(0, 0, 1);
        controls.target.set(targetX, targetY, targetZ);
        controls.minPolarAngle = 0;
        controls.maxPolarAngle = Math.PI;
        controls.update();

        window.setView = function(mode) {{
            if (mode === 'top') {{
                camera.position.set(targetX, targetY, targetZ + maxSpan * 1.6);
                camera.up.set(0, 1, 0);
                controls.target.set(targetX, targetY, targetZ);
                controls.minPolarAngle = 0;
                controls.maxPolarAngle = 0;
            }} else if (mode === 'iso') {{
                camera.position.set(targetX + maxSpan * 0.9, targetY - maxSpan * 1.2, targetZ + maxSpan * 0.8);
                camera.up.set(0, 0, 1);
                controls.target.set(targetX, targetY, targetZ);
                controls.minPolarAngle = 0;
                controls.maxPolarAngle = Math.PI;
            }} else if (mode === 'front') {{
                camera.position.set(targetX, targetY - maxSpan * 1.5, targetZ);
                camera.up.set(0, 0, 1);
                controls.target.set(targetX, targetY, targetZ);
                controls.minPolarAngle = 0;
                controls.maxPolarAngle = Math.PI;
            }} else if (mode === 'side') {{
                camera.position.set(targetX + maxSpan * 1.5, targetY, targetZ);
                camera.up.set(0, 0, 1);
                controls.target.set(targetX, targetY, targetZ);
                controls.minPolarAngle = 0;
                controls.maxPolarAngle = Math.PI;
            }}
            controls.update();
        }};

        // Apply URL query (?cam=x,y,z&target=x,y,z&view=top) or embedded sceneData.camera overrides
        (function applyInitialCamera() {{
            const params = new URLSearchParams(window.location.search);
            const parseVec3 = (str) => {{
                if (!str) return null;
                const parts = str.split(',').map(Number);
                if (parts.length === 3 && parts.every(Number.isFinite)) return parts;
                return null;
            }};
            const embedded = sceneData.camera || {{}};
            const viewMode = params.get('view') || embedded.view;
            const camPos = parseVec3(params.get('cam')) || parseVec3(params.get('camera')) || embedded.pos;
            const camTarget = parseVec3(params.get('target')) || embedded.target;

            if (viewMode && !camPos) {{
                window.setView(viewMode);
            }}
            if (camTarget) {{
                controls.target.set(camTarget[0], camTarget[1], camTarget[2]);
            }}
            if (camPos) {{
                camera.position.set(camPos[0], camPos[1], camPos[2]);
                camera.up.set(0, 0, 1);
                controls.minPolarAngle = 0;
                controls.maxPolarAngle = Math.PI;
            }}
            if (viewMode || camPos || camTarget) {{
                controls.update();
            }}
        }})();

        // X-Ray and Quick Discipline Filters
        let isXRay = false;
        window.toggleXRay = function() {{
            isXRay = !isXRay;
            const btn = document.getElementById('xray-btn');
            if (btn) {{
                if (isXRay) {{
                    btn.classList.add('active');
                    btn.textContent = 'X-Ray (On)';
                }} else {{
                    btn.classList.remove('active');
                    btn.textContent = 'X-Ray';
                }}
            }}
            pickableObjects.forEach(obj => {{
                if (obj.userData && (obj.userData.class === "IfcWall" || obj.userData.class === "IfcRoofCovering" || (obj.userData.layer && obj.userData.layer.includes("walls")))) {{
                    if (obj.material) {{
                        if (isXRay) {{
                            obj.material.transparent = true;
                            obj.material.opacity = 0.20;
                            obj.material.needsUpdate = true;
                        }} else {{
                            obj.material.transparent = Boolean(obj.userData.transparent);
                            obj.material.opacity = obj.userData.opacity || 1.0;
                            obj.material.needsUpdate = true;
                        }}
                    }}
                }}
            }});
        }};

        window.filterDiscipline = function(discipline) {{
            if (!layerTreeRoot || !layerTreeRoot.children) return;
            if (discipline === 'all') {{
                setAllLayers(true);
                return;
            }}
            setAllLayers(false);
            if (discipline === 'mep') {{
                if (layerTreeRoot.children['mep']) setNodeChecked(layerTreeRoot.children['mep'], true);
                if (layerTreeRoot.children['architecture'] && layerTreeRoot.children['architecture'].children['walls']) {{
                    layerTreeRoot.children['architecture'].children['walls'].checked = true;
                }}
                if (!isXRay) toggleXRay();
            }} else if (discipline === 'interior') {{
                if (layerTreeRoot.children['interior']) setNodeChecked(layerTreeRoot.children['interior'], true);
                if (layerTreeRoot.children['structure'] && layerTreeRoot.children['structure'].children['slabs']) {{
                    layerTreeRoot.children['structure'].children['slabs'].checked = true;
                }}
                if (!isXRay) toggleXRay();
            }} else if (discipline === 'structure') {{
                if (layerTreeRoot.children['structure']) setNodeChecked(layerTreeRoot.children['structure'], true);
            }}
            update3DVisibility();
            renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
        }};

        // Hierarchical Tree Layer Explorer Engine
        const layerTreeRoot = {{ children: {{}}, count: 0, path: "" }};

        function buildLayerTree() {{
            pickableObjects.forEach(obj => {{
                let layerPath = obj.userData.layer || "general/other";
                if (!layerPath.includes("/")) {{
                    layerPath = "general/" + layerPath;
                }}
                const parts = layerPath.split("/");
                let curr = layerTreeRoot;
                curr.count++;
                let pathSoFar = "";

                parts.forEach((part, idx) => {{
                    pathSoFar = pathSoFar ? (pathSoFar + "/" + part) : part;
                    if (!curr.children[part]) {{
                        curr.children[part] = {{
                            name: part,
                            path: pathSoFar,
                            children: {{}},
                            count: 0,
                            checked: true,
                            expanded: true,
                            objects: []
                        }};
                    }}
                    curr = curr.children[part];
                    curr.count++;
                    if (idx === parts.length - 1) {{
                        curr.objects.push(obj);
                    }}
                }});
            }});

            layerTreeRoot.children["general"] = layerTreeRoot.children["general"] || {{
                name: "general",
                path: "general",
                children: {{}},
                count: 0,
                checked: true,
                expanded: true,
                objects: []
            }};
            const gridsNode = {{
                name: "grids",
                path: "general/grids",
                children: {{}},
                count: 0,
                checked: true,
                expanded: true,
                objects: []
            }};
            if (cartesianGridGroup.children.length > 0) {{
                gridsNode.children["cartesian"] = {{
                    name: "cartesian",
                    path: "general/grids/cartesian",
                    children: {{}},
                    count: 1,
                    checked: true,
                    expanded: true,
                    objects: []
                }};
                gridsNode.count++;
            }}
            Object.keys(radialGridGroups).forEach(rName => {{
                const subGrp = radialSubGridGroups[rName];
                const rChildren = {{}};
                if (subGrp && subGrp.children.length > 0) {{
                    rChildren["sub_grids"] = {{
                        name: "sub_grids",
                        path: "general/grids/" + rName + "/sub_grids",
                        children: {{}},
                        count: 1,
                        checked: true,
                        expanded: true,
                        objects: []
                    }};
                }}
                gridsNode.children[rName] = {{
                    name: rName,
                    path: "general/grids/" + rName,
                    children: rChildren,
                    count: 1 + Object.keys(rChildren).length,
                    checked: true,
                    expanded: true,
                    objects: []
                }};
                gridsNode.count++;
            }});
            if (gridsNode.count === 0) {{
                gridsNode.count = 1;
            }}
            layerTreeRoot.children["general"].children["grids"] = gridsNode;
            layerTreeRoot.children["general"].count += gridsNode.count;
        }}

        function renderLayerTree(node, containerEl) {{
            containerEl.innerHTML = "";
            const keys = Object.keys(node.children).sort();

            keys.forEach(key => {{
                const childNode = node.children[key];
                const nodeEl = document.createElement("div");
                nodeEl.className = "tree-node";
                nodeEl.dataset.path = childNode.path;

                const hasChildren = Object.keys(childNode.children).length > 0;
                const folderIcon = hasChildren ? (childNode.expanded ? "📂" : "📁") : "📄";
                const expanderSymbol = hasChildren ? (childNode.expanded ? "▼" : "▶") : "";

                const contentEl = document.createElement("div");
                contentEl.className = "tree-node-content";

                const expanderEl = document.createElement("span");
                expanderEl.className = "tree-expander";
                expanderEl.textContent = expanderSymbol;
                expanderEl.onclick = (e) => {{
                    e.stopPropagation();
                    childNode.expanded = !childNode.expanded;
                    renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
                }};

                const checkboxEl = document.createElement("input");
                checkboxEl.type = "checkbox";
                checkboxEl.className = "tree-checkbox";
                checkboxEl.checked = childNode.checked;
                checkboxEl.onclick = (e) => {{
                    e.stopPropagation();
                    setNodeChecked(childNode, checkboxEl.checked);
                    update3DVisibility();
                    renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
                }};

                const labelEl = document.createElement("span");
                labelEl.className = "tree-label";
                labelEl.innerHTML = `${{folderIcon}} ${{childNode.name}}`;
                labelEl.onclick = () => {{
                    if (hasChildren) {{
                        childNode.expanded = !childNode.expanded;
                        renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
                    }}
                }};

                const countEl = document.createElement("span");
                countEl.className = "tree-count";
                countEl.textContent = `(${{childNode.count}})`;

                contentEl.appendChild(expanderEl);
                contentEl.appendChild(checkboxEl);
                contentEl.appendChild(labelEl);
                contentEl.appendChild(countEl);
                nodeEl.appendChild(contentEl);

                if (hasChildren) {{
                    const childrenContainer = document.createElement("div");
                    childrenContainer.className = "tree-children" + (childNode.expanded ? "" : " collapsed");
                    renderLayerTree(childNode, childrenContainer);
                    nodeEl.appendChild(childrenContainer);
                }}

                containerEl.appendChild(nodeEl);
            }});
        }}

        function setNodeChecked(node, isChecked) {{
            node.checked = isChecked;
            Object.values(node.children).forEach(child => setNodeChecked(child, isChecked));
        }}

        function update3DVisibility() {{
            function checkObjectVisible(obj) {{
                if (obj.userData && obj.userData.storey && typeof visibleStoreys !== 'undefined') {{
                    if (!visibleStoreys.has(obj.userData.storey)) return false;
                }}
                let layerPath = obj.userData.layer || "general/other";
                if (!layerPath.includes("/")) layerPath = "general/" + layerPath;
                const parts = layerPath.split("/");
                let curr = layerTreeRoot;
                for (let part of parts) {{
                    if (!curr.children[part]) return true;
                    curr = curr.children[part];
                    if (!curr.checked) return false;
                }}
                return true;
            }}

            pickableObjects.forEach(obj => {{
                obj.visible = checkObjectVisible(obj);
            }});

            if (layerTreeRoot.children["general"] && layerTreeRoot.children["general"].children["grids"]) {{
                const generalChecked = layerTreeRoot.children["general"].checked;
                const gridsNode = layerTreeRoot.children["general"].children["grids"];
                const gridsChecked = gridsNode.checked && generalChecked;
                gridGroup.visible = gridsChecked;
                if (gridsNode.children["cartesian"]) {{
                    cartesianGridGroup.visible = gridsChecked && gridsNode.children["cartesian"].checked;
                }}
                Object.entries(radialGridGroups).forEach(([rName, rgGroup]) => {{
                    if (gridsNode.children[rName]) {{
                        rgGroup.visible = gridsChecked && gridsNode.children[rName].checked;
                        if (radialSubGridGroups[rName] && gridsNode.children[rName].children["sub_grids"]) {{
                            radialSubGridGroups[rName].visible = rgGroup.visible && gridsNode.children[rName].children["sub_grids"].checked;
                        }}
                    }}
                }});
            }}
        }}

        window.setAllLayers = function(visible) {{
            setNodeChecked(layerTreeRoot, visible);
            update3DVisibility();
            renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
        }};

        window.toggleExpandAll = function(expanded) {{
            function setExpanded(node) {{
                node.expanded = expanded;
                Object.values(node.children).forEach(child => setExpanded(child));
            }}
            setExpanded(layerTreeRoot);
            renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));
        }};

        window.filterLayerTree = function(keyword) {{
            const query = keyword.trim().toLowerCase();
            const nodes = document.querySelectorAll("#layer-tree-container .tree-node");
            nodes.forEach(n => {{
                const path = (n.dataset.path || "").toLowerCase();
                if (!query || path.includes(query)) {{
                    n.style.display = "";
                }} else {{
                    n.style.display = "none";
                }}
            }});
        }};

        // Render 3D Distribution Ports and Topology Flow Lines
        if (sceneData.ports && sceneData.ports.length > 0) {{
            const portGroup = new THREE.Group();
            const sphereGeom = new THREE.SphereGeometry(0.08, 16, 16);

            sceneData.ports.forEach(p => {{
                const portData = {{
                    tag: p.global_port_id,
                    class: "IfcDistributionPort",
                    flow_direction: p.flow_direction,
                    connection_type: p.connection_type,
                    nominal_diameter: p.nominal_diameter,
                    host_tag: p.host_tag,
                    layer: "mep/ports"
                }};
                let portObj;
                if (debimLowPoly && typeof debimLowPoly.createDistributionPort === 'function') {{
                    portObj = debimLowPoly.createDistributionPort(p.flow_direction, p.nominal_diameter, p);
                    portObj.position.set(...p.world_position);
                    portObj.userData = portData;
                    portObj.traverse(ch => {{ if (ch.isMesh) ch.userData = portData; }});
                }} else {{
                    let colorHex = 0xeab308;
                    if (p.flow_direction === "SOURCE") colorHex = 0x22c55e;
                    else if (p.flow_direction === "SINK") colorHex = 0x06b6d4;
                    const mat = new THREE.MeshStandardMaterial({{ color: colorHex, roughness: 0.3, metalness: 0.2 }});
                    portObj = new THREE.Mesh(sphereGeom, mat);
                    portObj.position.set(...p.world_position);
                    portObj.userData = portData;
                }}
                portGroup.add(portObj);
                pickableObjects.push(portObj);
            }});
            scene.add(portGroup);
        }}

        if (sceneData.topology_connections && sceneData.topology_connections.length > 0) {{
            const flowGroup = new THREE.Group();
            const flowMat = new THREE.LineDashedMaterial({{
                color: 0x10b981,
                dashSize: 0.2,
                gapSize: 0.1,
                linewidth: 3
            }});

            sceneData.topology_connections.forEach(conn => {{
                const p1 = new THREE.Vector3(...conn.p1_pos);
                const p2 = new THREE.Vector3(...conn.p2_pos);
                const geom = new THREE.BufferGeometry().setFromPoints([p1, p2]);
                const line = new THREE.Line(geom, flowMat);
                line.computeLineDistances();
                line.userData = {{
                    tag: `${{conn.p1_id}} -> ${{conn.p2_id}}`,
                    class: "IfcRelConnectsPorts",
                    layer: "mep/topology"
                }};
                flowGroup.add(line);
            }});
            scene.add(flowGroup);
        }}

        // Render Facade Envelope Skin Hexagonal Panels via InstancedMesh / Tessellation
        if (sceneData.facade && sceneData.facade.panels && sceneData.facade.panels.length > 0) {{
            const facadeGroup = new THREE.Group();
            const panelCount = sceneData.facade.panels.length;
            const rOuter = (sceneData.facade.target_panel_size || 0.55) / 2.0;
            const rPanel = Math.max(rOuter - (sceneData.facade.joint_gap || 0.02) / 2.0, 0.01);

            const hexShape = new THREE.Shape();
            for (let k = 0; k < 6; k++) {{
                const angle = Math.PI / 6.0 + k * (Math.PI / 3.0);
                const x = rPanel * Math.cos(angle);
                const y = rPanel * Math.sin(angle);
                if (k === 0) hexShape.moveTo(x, y);
                else hexShape.lineTo(x, y);
            }}
            hexShape.closePath();

            const hexGeom = new THREE.ShapeGeometry(hexShape);
            const hexMat = new THREE.MeshStandardMaterial({{
                color: 0xd1d5db,
                metalness: 0.85,
                roughness: 0.25,
                side: THREE.DoubleSide
            }});

            const instancedMesh = new THREE.InstancedMesh(hexGeom, hexMat, panelCount);
            instancedMesh.userData = {{
                tag: "FACADE-ENVELOPE-SKIN",
                class: "IfcCurtainWall",
                layer: "architecture/facades/curtain_walls",
                material: sceneData.facade.material || "ALUMINUM_ANODIZED_SILVER",
                panels_count: panelCount
            }};

            const dummy = new THREE.Object3D();
            sceneData.facade.panels.forEach((p, idx) => {{
                dummy.position.set(p.center[0], p.center[1], p.center[2]);
                const normal = new THREE.Vector3(p.normal[0], p.normal[1], p.normal[2]);
                const defaultNormal = new THREE.Vector3(0, 0, 1);
                const quaternion = new THREE.Quaternion().setFromUnitVectors(defaultNormal, normal);
                dummy.quaternion.copy(quaternion);
                dummy.updateMatrix();
                instancedMesh.setMatrixAt(idx, dummy.matrix);
            }});
            instancedMesh.instanceMatrix.needsUpdate = true;

            facadeGroup.add(instancedMesh);
            scene.add(facadeGroup);
            pickableObjects.push(instancedMesh);
        }}

        buildLayerTree();
        renderLayerTree(layerTreeRoot, document.getElementById("layer-tree-container"));

        // Select first element by default if available
        if (sceneData.elements.length > 0) {{
            showInspector(sceneData.elements[0]);
        }}

        // 3D Measurement Tool Engine
        let isMeasureActive = false;
        let measurePointA = null;
        const measureGroup = new THREE.Group();
        scene.add(measureGroup);
        const measureHistory = [];

        const previewSphereGeom = new THREE.SphereGeometry(0.12, 16, 16);
        const snapMarker = new THREE.Mesh(
            previewSphereGeom,
            new THREE.MeshBasicMaterial({{ color: 0xf59e0b, depthTest: false, transparent: true, opacity: 0.85 }})
        );
        snapMarker.visible = false;
        measureGroup.add(snapMarker);

        let livePreviewLine = null;
        let startMarkerA = null;

        function getSnappedPoint(hit) {{
            let pt = hit.point.clone();
            const obj = hit.object;
            if (obj && obj.geometry && obj.geometry.attributes && obj.geometry.attributes.position) {{
                const posAttr = obj.geometry.attributes.position;
                const localHit = obj.worldToLocal(pt.clone());
                let closestDistSq = Infinity;
                let closestVertex = null;
                const v = new THREE.Vector3();
                const count = Math.min(posAttr.count, 200);
                for (let i = 0; i < count; i++) {{
                    v.fromBufferAttribute(posAttr, i);
                    const dSq = v.distanceToSquared(localHit);
                    if (dSq < closestDistSq) {{
                        closestDistSq = dSq;
                        closestVertex = v.clone();
                    }}
                }}
                if (closestVertex) {{
                    const worldV = obj.localToWorld(closestVertex);
                    if (worldV.distanceTo(hit.point) <= 0.40) {{
                        return {{ point: worldV, snapped: true }};
                    }}
                }}
            }}
            return {{ point: pt, snapped: false }};
        }}

        function makeDimensionSprite(dist, dx, dy, dz) {{
            const canvas = document.createElement('canvas');
            canvas.width = 380;
            canvas.height = 140;
            const ctx = canvas.getContext('2d');

            ctx.fillStyle = 'rgba(15, 23, 42, 0.90)';
            ctx.strokeStyle = '#2dd4bf';
            ctx.lineWidth = 4;
            const r = 16;
            ctx.beginPath();
            if (ctx.roundRect) {{
                ctx.roundRect(8, 8, 364, 124, r);
            }} else {{
                ctx.rect(8, 8, 364, 124);
            }}
            ctx.fill();
            ctx.stroke();

            ctx.fillStyle = '#f8fafc';
            ctx.font = 'bold 44px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(dist.toFixed(2) + ' m', 190, 48);

            ctx.fillStyle = '#94a3b8';
            ctx.font = '22px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
            ctx.fillText('ΔX: ' + dx.toFixed(2) + '  ΔY: ' + dy.toFixed(2) + '  ΔZ: ' + dz.toFixed(2), 190, 94);

            const texture = new THREE.CanvasTexture(canvas);
            const spriteMat = new THREE.SpriteMaterial({{ map: texture, depthTest: false }});
            const sprite = new THREE.Sprite(spriteMat);
            sprite.scale.set(2.4, 0.88, 1);
            return sprite;
        }}

        window.toggleMeasureTool = function() {{
            isMeasureActive = !isMeasureActive;
            const btn = document.getElementById('measure-btn');
            const clearBtn = document.getElementById('clear-measure-btn');
            const container = document.getElementById('canvas-container');

            if (isMeasureActive) {{
                btn.classList.add('active');
                btn.textContent = 'Measure (On)';
                container.style.cursor = 'crosshair';
                document.getElementById('instructions').textContent = 'Measure: Click element to set Point A | Esc to exit';
                if (measureHistory.length > 0) clearBtn.style.display = 'inline-block';
            }} else {{
                btn.classList.remove('active');
                btn.textContent = 'Measure';
                container.style.cursor = 'default';
                document.getElementById('instructions').textContent = 'Rotate: Left Click + Drag | Pan: Right Click + Drag | Zoom: Scroll';
                resetCurrentMeasure();
            }}
        }};

        function resetCurrentMeasure() {{
            measurePointA = null;
            snapMarker.visible = false;
            if (livePreviewLine) {{
                measureGroup.remove(livePreviewLine);
                livePreviewLine = null;
            }}
            if (startMarkerA) {{
                measureGroup.remove(startMarkerA);
                startMarkerA = null;
            }}
        }}

        window.clearMeasurements = function() {{
            measureHistory.forEach(obj => measureGroup.remove(obj));
            measureHistory.length = 0;
            resetCurrentMeasure();
            document.getElementById('clear-measure-btn').style.display = 'none';
        }};

        window.addEventListener('keydown', (e) => {{
            if (e.key === 'Escape' && isMeasureActive) {{
                toggleMeasureTool();
            }}
        }});

        window.addEventListener('mousemove', (event) => {{
            if (!isMeasureActive) return;
            if (event.target.closest('.ui-panel')) {{
                snapMarker.visible = false;
                return;
            }}

            mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
            mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;
            raycaster.setFromCamera(mouse, camera);
            let intersects = raycaster.intersectObjects(pickableObjects);
            if (isSectionCutEnabled) {{
                intersects = intersects.filter(hit => clipPlane.distanceToPoint(hit.point) >= 0);
            }}

            if (intersects.length > 0) {{
                const snap = getSnappedPoint(intersects[0]);
                snapMarker.position.copy(snap.point);
                snapMarker.material.color.setHex(snap.snapped ? 0x22c55e : 0xf59e0b);
                snapMarker.visible = true;

                if (measurePointA) {{
                    if (livePreviewLine) measureGroup.remove(livePreviewLine);
                    const pts = [measurePointA, snap.point];
                    const geom = new THREE.BufferGeometry().setFromPoints(pts);
                    const mat = new THREE.LineDashedMaterial({{ color: 0x2dd4bf, dashSize: 0.3, gapSize: 0.15, linewidth: 2 }});
                    livePreviewLine = new THREE.Line(geom, mat);
                    livePreviewLine.computeLineDistances();
                    measureGroup.add(livePreviewLine);

                    const curDist = measurePointA.distanceTo(snap.point);
                    document.getElementById('instructions').textContent = 'Distance: ' + curDist.toFixed(2) + ' m | Click Point B to complete';
                }}
            }} else {{
                snapMarker.visible = false;
            }}
        }});

        // Element Selection / Raycasting
        const raycaster = new THREE.Raycaster();
        raycaster.params.Line = {{ threshold: 0.35 }};
        const mouse = new THREE.Vector2();
        var selectedMesh = null;
        var originalColor = null;
        var hiddenObjects = [];
        const hoverTooltip = document.getElementById('hover-tooltip');

        function isObjectEffectivelyVisible(obj) {{
            let curr = obj;
            while (curr) {{
                if (curr.visible === false) return false;
                curr = curr.parent;
            }}
            return true;
        }}

        function getRootPickableObject(obj) {{
            let curr = obj;
            while (curr && curr.parent) {{
                if (curr.userData && curr.userData.tag) return curr;
                curr = curr.parent;
            }}
            return obj;
        }}

        function pickBestHit(intersects, includeSpaces) {{
            for (let i = 0; i < intersects.length; i++) {{
                const obj = intersects[i].object;
                if (obj.isLineSegments || obj.isLine) continue;
                if (!isObjectEffectivelyVisible(obj)) continue;
                const root = getRootPickableObject(obj);
                if (!root.userData || !root.userData.tag) continue;
                if (!includeSpaces && root.userData.class === "IfcSpace") continue;
                return {{ hit: intersects[i], root }};
            }}
            return null;
        }}

        window.copyTagToClipboard = function(btn) {{
            const tag = window._currentInspectedTag || (selectedMesh && selectedMesh.userData && selectedMesh.userData.tag) || '';
            if (!tag) return;
            if (navigator.clipboard && navigator.clipboard.writeText) {{
                navigator.clipboard.writeText(tag).then(() => {{
                    if (btn) {{
                        const orig = btn.textContent;
                        btn.textContent = '✓ Copied';
                        setTimeout(() => {{ btn.textContent = orig; }}, 1200);
                    }}
                }});
            }}
        }};

        window.hideSelectedElement = function() {{
            if (!selectedMesh) return;
            if (originalColor && selectedMesh.material && selectedMesh.material.color) {{
                selectedMesh.material.color.copy(originalColor);
            }}
            selectedMesh.visible = false;
            hiddenObjects.push(selectedMesh);
            selectedMesh = null;
            originalColor = null;
            showInspector(null);
        }};

        window.unhideAllElements = function() {{
            while (hiddenObjects.length > 0) {{
                const obj = hiddenObjects.pop();
                if (obj) obj.visible = true;
            }}
            update3DVisibility();
            showInspector(selectedMesh ? selectedMesh.userData : null);
        }};

        let _hoverTimer = null;
        window.addEventListener('mousemove', (event) => {{
            if (!hoverTooltip) return;
            if (event.target.closest('.ui-panel') || isMeasureActive) {{
                hoverTooltip.style.display = 'none';
                return;
            }}
            mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
            mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;
            raycaster.setFromCamera(mouse, camera);
            let intersects = raycaster.intersectObjects(pickableObjects, true);
            if (isSectionCutEnabled) {{
                intersects = intersects.filter(hit => clipPlane.distanceToPoint(hit.point) >= 0);
            }}
            const picked = pickBestHit(intersects, event.altKey);
            if (picked && picked.root && picked.root.userData) {{
                const ud = picked.root.userData;
                hoverTooltip.textContent = `[${{ud.class}}] ${{ud.tag}}`;
                hoverTooltip.style.left = (event.clientX + 14) + 'px';
                hoverTooltip.style.top = (event.clientY + 14) + 'px';
                hoverTooltip.style.display = 'block';
            }} else {{
                hoverTooltip.style.display = 'none';
            }}
        }});

        window.addEventListener('click', (event) => {{
            if (event.target.closest('.ui-panel')) return;

            mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
            mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;

            raycaster.setFromCamera(mouse, camera);
            let intersects = raycaster.intersectObjects(pickableObjects, true);

            if (isSectionCutEnabled) {{
                intersects = intersects.filter(hit => clipPlane.distanceToPoint(hit.point) >= 0);
            }}

            // Measurement Mode Click Handler
            if (isMeasureActive) {{
                intersects = intersects.filter(hit => !hit.object.isLineSegments && !hit.object.isLine && isObjectEffectivelyVisible(hit.object));
                if (intersects.length === 0) return;
                const snap = getSnappedPoint(intersects[0]);

                if (!measurePointA) {{
                    measurePointA = snap.point.clone();
                    startMarkerA = new THREE.Mesh(
                        previewSphereGeom,
                        new THREE.MeshBasicMaterial({{ color: 0x38bdf8, depthTest: false }})
                    );
                    startMarkerA.position.copy(measurePointA);
                    measureGroup.add(startMarkerA);
                    document.getElementById('instructions').textContent = 'Point A set! Click Point B to measure distance';
                }} else {{
                    const measurePointB = snap.point.clone();
                    const dist = measurePointA.distanceTo(measurePointB);
                    const dx = Math.abs(measurePointB.x - measurePointA.x);
                    const dy = Math.abs(measurePointB.y - measurePointA.y);
                    const dz = Math.abs(measurePointB.z - measurePointA.z);

                    // Create permanent dimension line
                    const lineGeom = new THREE.BufferGeometry().setFromPoints([measurePointA, measurePointB]);
                    const lineMat = new THREE.LineBasicMaterial({{ color: 0x2dd4bf, linewidth: 3, depthTest: false }});
                    const dimLine = new THREE.Line(lineGeom, lineMat);

                    // Markers
                    const endMarker = new THREE.Mesh(
                        previewSphereGeom,
                        new THREE.MeshBasicMaterial({{ color: 0x2dd4bf, depthTest: false }})
                    );
                    endMarker.position.copy(measurePointB);

                    const persistentStart = new THREE.Mesh(
                        previewSphereGeom,
                        new THREE.MeshBasicMaterial({{ color: 0x38bdf8, depthTest: false }})
                    );
                    persistentStart.position.copy(measurePointA);

                    // Midpoint label
                    const midPt = new THREE.Vector3().addVectors(measurePointA, measurePointB).multiplyScalar(0.5);
                    midPt.z += 0.20;
                    const labelSprite = makeDimensionSprite(dist, dx, dy, dz);
                    labelSprite.position.copy(midPt);

                    const record = new THREE.Group();
                    record.add(dimLine);
                    record.add(persistentStart);
                    record.add(endMarker);
                    record.add(labelSprite);
                    measureGroup.add(record);
                    measureHistory.push(record);

                    document.getElementById('clear-measure-btn').style.display = 'inline-block';
                    document.getElementById('instructions').textContent = 'Measured: ' + dist.toFixed(2) + ' m (ΔX: ' + dx.toFixed(2) + ', ΔY: ' + dy.toFixed(2) + ', ΔZ: ' + dz.toFixed(2) + ') | Click element to start new measurement';

                    resetCurrentMeasure();
                }}
                return;
            }}

            if (selectedMesh && originalColor && selectedMesh.material && selectedMesh.material.color) {{
                selectedMesh.material.color.copy(originalColor);
            }}
            selectedMesh = null;
            originalColor = null;

            const picked = pickBestHit(intersects, event.altKey);
            if (picked) {{
                selectedMesh = picked.root;
                if (selectedMesh.material && selectedMesh.material.color) {{
                    originalColor = selectedMesh.material.color.clone();
                    selectedMesh.material.color.setHex(0xffaa00);
                }}
                showInspector(selectedMesh.userData);
            }} else {{
                showInspector(null);
            }}
        }});

        function showInspector(data) {{
            const contentEl = document.getElementById('inspector-content');
            window._currentInspectedTag = (data && data.tag) ? data.tag : '';
            const _hiddenCount = (typeof hiddenObjects !== 'undefined' && hiddenObjects) ? hiddenObjects.length : 0;
            const unhideBtnHtml = _hiddenCount > 0
                ? `<button class="batch-btn" onclick="unhideAllElements()" style="margin-top:6px; width:100%;">👁️ Show Hidden (${{_hiddenCount}})</button>`
                : '';
            if (!data) {{
                contentEl.innerHTML = `<p style="color: #888; font-size: 0.85rem; font-style: italic;">No element selected (Hover to preview, Alt+Click for Space)</p>${{unhideBtnHtml}}`;
                return;
            }}

            let dimText = '-';
            if (data.dimensions) {{
                if (data.dimensions.shape === "CIRCULAR" || data.dimensions.shape === "CHS") {{
                    dimText = 'Ø ' + (data.dimensions.diameter || data.dimensions.radius * 2).toFixed(2) + 'm (Circular)';
                }} else if (data.dimensions.shape === "ELLIPSE") {{
                    dimText = (data.dimensions.semi_major_axis * 2).toFixed(2) + 'm × ' + (data.dimensions.semi_minor_axis * 2).toFixed(2) + 'm (Ellipse)';
                }} else if (data.dimensions.shape === "ISHAPE" || data.dimensions.shape === "I" || data.dimensions.shape === "H") {{
                    dimText = `${{((data.dimensions.overall_depth || data.dimensions.depth || 0) * 1000).toFixed(0)}}×${{((data.dimensions.overall_width || data.dimensions.width || 0) * 1000).toFixed(0)}}×${{((data.dimensions.web_thickness || 0) * 1000).toFixed(1)}}×${{((data.dimensions.flange_thickness || 0) * 1000).toFixed(1)}} mm (I-Shape)`;
                }} else if (data.dimensions.shape === "LSHAPE" || data.dimensions.shape === "L") {{
                    dimText = `L ${{((data.dimensions.depth || 0) * 1000).toFixed(0)}}×${{((data.dimensions.width || 0) * 1000).toFixed(0)}}×${{((data.dimensions.thickness || 0) * 1000).toFixed(1)}} mm (Angle)`;
                }} else if (data.dimensions.shape === "USHAPE" || data.dimensions.shape === "U" || data.dimensions.shape === "CSHAPE" || data.dimensions.shape === "C") {{
                    dimText = `[ ${{((data.dimensions.depth || 0) * 1000).toFixed(0)}}×${{((data.dimensions.flange_width || data.dimensions.width || 0) * 1000).toFixed(0)}}×${{((data.dimensions.web_thickness || 0) * 1000).toFixed(1)}}×${{((data.dimensions.flange_thickness || 0) * 1000).toFixed(1)}} mm (Channel)`;
                }} else if (data.dimensions.shape === "TSHAPE" || data.dimensions.shape === "T") {{
                    dimText = `T ${{((data.dimensions.depth || 0) * 1000).toFixed(0)}}×${{((data.dimensions.flange_width || data.dimensions.width || 0) * 1000).toFixed(0)}} mm (Tee)`;
                }} else if (data.dimensions.shape === "RHS" || data.dimensions.shape === "RECTANGLE_HOLLOW" || data.dimensions.shape === "BOX_HOLLOW") {{
                    dimText = `RHS ${{((data.dimensions.depth || 0) * 1000).toFixed(0)}}×${{((data.dimensions.width || 0) * 1000).toFixed(0)}}×${{((data.dimensions.wall_thickness || 0) * 1000).toFixed(1)}} mm (Hollow Box)`;
                }} else if (data.dimensions.shape === "ARBITRARY" || data.dimensions.shape === "ARBITRARY_CLOSED" || data.dimensions.shape === "POLYGON" || data.dimensions.shape === "ARBITRARY_WITH_VOIDS") {{
                    const ptsCount = data.dimensions.points ? data.dimensions.points.length : 0;
                    const voidsCount = data.dimensions.voids ? data.dimensions.voids.length : 0;
                    dimText = `Arbitrary (${{ptsCount}} pts, ${{voidsCount}} voids, ${{((data.dimensions.width || 0) * 1000).toFixed(0)}}×${{((data.dimensions.depth || 0) * 1000).toFixed(0)}} mm)`;
                }} else if (data.dimensions.area !== undefined) {{
                    dimText = `${{data.dimensions.area.toFixed(2)}} m² (Slope: ${{data.dimensions.slope_degrees || 0}}°)`;
                }} else if (data.dimensions.length !== undefined) {{
                    dimText = `${{data.dimensions.length.toFixed(2)}}m (L)`;
                    if (data.dimensions.width !== undefined) dimText += ` × ${{data.dimensions.width.toFixed(2)}}m (W)`;
                    if (data.dimensions.thickness !== undefined) dimText += ` × ${{data.dimensions.thickness.toFixed(2)}}m (Thk)`;
                    if (data.dimensions.height !== undefined) dimText += ` × ${{data.dimensions.height.toFixed(2)}}m (H)`;
                    if (data.dimensions.depth !== undefined) dimText += ` × ${{data.dimensions.depth.toFixed(2)}}m (D)`;
                }} else if (data.dimensions.width !== undefined) {{
                    dimText = `${{data.dimensions.width.toFixed(2)}}m (W) × ${{data.dimensions.depth.toFixed(2)}}m (D) × ${{data.dimensions.height.toFixed(2)}}m (H)`;
                }}
            }}

            const posText = data.position ? `(${{data.position[0].toFixed(2)}}, ${{data.position[1].toFixed(2)}}, ${{data.position[2].toFixed(2)}})` : '-';

            let memberRow = '';
            if (data.member_name) {{
                const colorDot = data.color ? `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background-color:${{data.color}};margin-right:6px;"></span>` : '';
                memberRow = `<div class="data-row"><span class="data-label">Member</span><span class="data-value">${{colorDot}}${{data.member_name}}</span></div>`;
            }}

            let profileRow = '';
            if (data.profile) {{
                profileRow = `<div class="data-row"><span class="data-label">Profile</span><span class="data-value">${{data.profile}}</span></div>`;
            }}

            let mepRow = '';
            if (data.system_name_th) {{
                const colorDot = data.color ? `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background-color:${{data.color}};margin-right:6px;"></span>` : '';
                mepRow += `<div class="data-row"><span class="data-label">System</span><span class="data-value">${{colorDot}}${{data.system_name_th}}</span></div>`;
            }}
            if (data.fixture_name_th) {{
                const colorDot = data.color ? `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background-color:${{data.color}};margin-right:6px;"></span>` : '';
                mepRow += `<div class="data-row"><span class="data-label">Fixture</span><span class="data-value">${{colorDot}}${{data.fixture_name_th}}</span></div>`;
            }}
            if (data.predefined_type) {{
                mepRow += `<div class="data-row"><span class="data-label">PredefinedType</span><span class="data-value">${{data.predefined_type}}</span></div>`;
            }}
            if (data.ports) {{
                if (data.ports.cold_water_in) {{
                    mepRow += `<div class="data-row"><span class="data-label">CW Inlet</span><span class="data-value">Ø ${{ (data.ports.cold_water_in * 1000).toFixed(0) }} mm</span></div>`;
                }}
                if (data.ports.hot_water_in) {{
                    mepRow += `<div class="data-row"><span class="data-label">HW Inlet</span><span class="data-value">Ø ${{ (data.ports.hot_water_in * 1000).toFixed(0) }} mm</span></div>`;
                }}
                if (data.ports.waste_out) {{
                    mepRow += `<div class="data-row"><span class="data-label">Waste Outlet</span><span class="data-value">Ø ${{ (data.ports.waste_out * 1000).toFixed(0) }} mm</span></div>`;
                }}
            }}
            if (data.dimensions && data.dimensions.diameter !== undefined) {{
                const dia_mm = (data.dimensions.diameter * 1000).toFixed(0);
                mepRow += `<div class="data-row"><span class="data-label">Pipe Dia</span><span class="data-value">Ø ${{dia_mm}} mm (${{data.dimensions.diameter}}m)</span></div>`;
            }}
            if (data.dimensions && data.dimensions.slope) {{
                const slope_pct = (data.dimensions.slope * 100).toFixed(1);
                mepRow += `<div class="data-row"><span class="data-label">Slope</span><span class="data-value">${{slope_pct}}% (1:${{Math.round(1/data.dimensions.slope)}})</span></div>`;
            }}
            if (data.predefined_type) {{
                mepRow += `<div class="data-row"><span class="data-label">Type</span><span class="data-value">${{data.predefined_type}}</span></div>`;
            }}
            if (data.wattage || data.power_watts) {{
                mepRow += `<div class="data-row"><span class="data-label">Power</span><span class="data-value">${{data.power_watts || data.wattage}} W</span></div>`;
            }}
            if (data.luminous_flux_lumens) {{
                mepRow += `<div class="data-row"><span class="data-label">Luminous Flux</span><span class="data-value">${{data.luminous_flux_lumens}} lm</span></div>`;
            }}
            if (data.color_temperature_kelvin) {{
                mepRow += `<div class="data-row"><span class="data-label">Color Temp</span><span class="data-value">${{data.color_temperature_kelvin}} K</span></div>`;
            }}
            if (data.voltage) {{
                mepRow += `<div class="data-row"><span class="data-label">Voltage</span><span class="data-value">${{data.voltage}} V</span></div>`;
            }}
            if (data.phases) {{
                mepRow += `<div class="data-row"><span class="data-label">Phases</span><span class="data-value">${{data.phases}}</span></div>`;
            }}
            if (data.main_breaker_rating_amperes) {{
                mepRow += `<div class="data-row"><span class="data-label">Main Breaker</span><span class="data-value">${{data.main_breaker_rating_amperes}} A</span></div>`;
            }}
            if (data.circuits_count || data.poles_count) {{
                mepRow += `<div class="data-row"><span class="data-label">Poles/Circuits</span><span class="data-value">${{data.poles_count || data.circuits_count}} poles</span></div>`;
            }}
            if (data.cooling_capacity_btu) {{
                mepRow += `<div class="data-row"><span class="data-label">Cooling</span><span class="data-value">${{data.cooling_capacity_btu.toLocaleString()}} BTU/hr</span></div>`;
            }}
            if (data.flow_rate_cfm || data.air_flow_rate_m3h) {{
                const cfm_val = data.flow_rate_cfm ? `${{data.flow_rate_cfm.toFixed(0)}} CFM` : '';
                const m3h_val = data.air_flow_rate_m3h ? `${{data.air_flow_rate_m3h.toFixed(0)}} m³/h` : '';
                const combined_flow = [m3h_val, cfm_val].filter(Boolean).join(' / ');
                mepRow += `<div class="data-row"><span class="data-label">Air Flow</span><span class="data-value">${{combined_flow}}</span></div>`;
            }}
            if (data.face_area_m2) {{
                mepRow += `<div class="data-row"><span class="data-label">Face Area</span><span class="data-value">${{data.face_area_m2.toFixed(2)}} m²</span></div>`;
            }}
            if (data.neck_width || data.neck_depth || data.neck_diameter) {{
                const neck_str = data.neck_diameter ? `Ø ${{ (data.neck_diameter * 1000).toFixed(0) }} mm` : `${{((data.neck_width||0)*1000).toFixed(0)}}×${{((data.neck_depth||0)*1000).toFixed(0)}} mm`;
                mepRow += `<div class="data-row"><span class="data-label">Neck Size</span><span class="data-value">${{neck_str}}</span></div>`;
            }}
            if (data.duct_width || data.duct_depth || data.duct_diameter) {{
                const duct_str = data.duct_diameter ? `Ø ${{ (data.duct_diameter * 1000).toFixed(0) }} mm` : `${{((data.duct_width||0)*1000).toFixed(0)}}×${{((data.duct_depth||0)*1000).toFixed(0)}} mm`;
                mepRow += `<div class="data-row"><span class="data-label">Duct Size</span><span class="data-value">${{duct_str}}</span></div>`;
            }}
            if (data.actuator_type) {{
                mepRow += `<div class="data-row"><span class="data-label">Actuator</span><span class="data-value">${{data.actuator_type}}</span></div>`;
            }}
            if (data.throw_distance_m) {{
                mepRow += `<div class="data-row"><span class="data-label">Throw Dist</span><span class="data-value">${{data.throw_distance_m.toFixed(1)}} m</span></div>`;
            }}
            if (data.covering_type) {{
                const colorDot = data.color ? `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background-color:${{data.color}};margin-right:6px;"></span>` : '';
                mepRow += `<div class="data-row"><span class="data-label">Finish Type</span><span class="data-value">${{colorDot}}${{data.covering_type}}</span></div>`;
            }}

            if (data.properties && Object.keys(data.properties).length > 0) {{
                mepRow += `<div class="section-title">Property Sets</div>`;
                for (const [psetName, psetVals] of Object.entries(data.properties)) {{
                    if (psetVals && typeof psetVals === 'object') {{
                        mepRow += `<div style="font-size: 0.78rem; font-weight: 600; color: #a78bfa; margin-top: 4px; margin-bottom: 2px;">${{psetName}}</div>`;
                        for (const [propKey, propVal] of Object.entries(psetVals)) {{
                            mepRow += `<div class="data-row"><span class="data-label">${{propKey}}</span><span class="data-value">${{propVal}}</span></div>`;
                        }}
                    }}
                }}
            }}


            if (data.class === "IfcDistributionPort") {{
                mepRow += `<div class="data-row"><span class="data-label">Flow Direction</span><span class="data-value">${{data.flow_direction || "-"}}</span></div>`;
                mepRow += `<div class="data-row"><span class="data-label">Host Element</span><span class="data-value">${{data.host_tag || "-"}}</span></div>`;
                if (data.connection_type) {{
                    mepRow += `<div class="data-row"><span class="data-label">Conn Type</span><span class="data-value">${{data.connection_type}}</span></div>`;
                }}
                if (data.nominal_diameter) {{
                    mepRow += `<div class="data-row"><span class="data-label">Port Dia</span><span class="data-value">Ø ${{ (data.nominal_diameter * 1000).toFixed(0) }} mm</span></div>`;
                }}
            }}

            contentEl.innerHTML = `
                <div style="margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center;">
                    <span class="badge" style="font-size: 0.8rem;">${{data.class}}</span>
                </div>
                <div class="data-row" style="align-items:center;">
                    <span class="data-label">Tag</span>
                    <span class="data-value" style="display:inline-flex; align-items:center; gap:6px;">
                        <span>${{data.tag}}</span>
                        <button class="batch-btn" onclick="copyTagToClipboard(this)" title="Copy Tag">📋 Copy</button>
                        <button class="batch-btn" onclick="hideSelectedElement()" title="Hide this element temporarily">👁️ Hide</button>
                    </span>
                </div>
                ${{unhideBtnHtml}}
                <div class="data-row"><span class="data-label">Layer</span><span class="data-value">${{data.layer || 'general/other'}}</span></div>
                ${{memberRow}}
                ${{profileRow}}
                ${{mepRow}}
                <div class="data-row"><span class="data-label">Material</span><span class="data-value">${{data.material || '-'}}</span></div>
                <div class="data-row"><span class="data-label">Dimensions</span><span class="data-value">${{dimText}}</span></div>
                <div class="data-row"><span class="data-label">Position</span><span class="data-value">${{posText}}</span></div>
            `;
        }}

        // Animation loop
        function animate() {{
            requestAnimationFrame(animate);
            controls.update();
            renderer.render(scene, camera);
        }}
        animate();

        // Responsive resize
        window.addEventListener('resize', () => {{
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        }});
    </script>
</body>
</html>
"""
    if live_reload:
        reload_script = """
    <script>
        // debim Live Hot-Reload Watcher
        let _debimLastVersion = 0;
        setInterval(async () => {
            try {
                const resp = await fetch('/api/version');
                if (resp.ok) {
                    const data = await resp.json();
                    if (_debimLastVersion === 0) {
                        _debimLastVersion = data.version;
                    } else if (data.version !== _debimLastVersion) {
                        _debimLastVersion = data.version;
                        if (typeof camera !== 'undefined' && typeof controls !== 'undefined') {
                            sessionStorage.setItem('debim_cam_state', JSON.stringify({
                                pos: { x: camera.position.x, y: camera.position.y, z: camera.position.z },
                                target: { x: controls.target.x, y: controls.target.y, z: controls.target.z }
                            }));
                        }
                        console.log('🔄 [debim] Model updated! Hot-reloading 3D scene...');
                        window.location.reload();
                    }
                }
            } catch (e) {}
        }, 400);

        window.addEventListener('load', () => {
            const saved = sessionStorage.getItem('debim_cam_state');
            if (saved && typeof camera !== 'undefined' && typeof controls !== 'undefined') {
                try {
                    const s = JSON.parse(saved);
                    camera.position.set(s.pos.x, s.pos.y, s.pos.z);
                    controls.target.set(s.target.x, s.target.y, s.target.z);
                    controls.update();
                } catch (e) {}
            }
        });
    </script>
</body>
"""
        html_content = html_content.replace("</body>", reload_script)

    return html_content


class _ViewerHTTPRequestHandler(BaseHTTPRequestHandler):
    manifest_path: Optional[Path] = None
    html_content: bytes = b""
    last_mtime: float = 0.0

    @classmethod
    def get_manifest_mtime(cls) -> float:
        if not cls.manifest_path or not cls.manifest_path.exists():
            return 0.0
        try:
            mtime = cls.manifest_path.stat().st_mtime
            base_dir = cls.manifest_path.parent
            for ext in ("*.yaml", "*.debim", "*.dbim"):
                for sub in base_dir.glob(f"**/{ext}"):
                    try:
                        mtime = max(mtime, sub.stat().st_mtime)
                    except Exception:
                        pass
            return mtime
        except Exception:
            return 0.0

    def do_GET(self) -> None:
        if self.path == "/api/version":
            current_mtime = self.get_manifest_mtime()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            data = json.dumps({"version": current_mtime})
            self.wfile.write(data.encode("utf-8"))
            return

        current_mtime = self.get_manifest_mtime()
        if self.manifest_path and current_mtime > self.__class__.last_mtime:
            try:
                new_html = generate_viewer_html(self.manifest_path, live_reload=True)
                self.__class__.html_content = new_html.encode("utf-8")
                self.__class__.last_mtime = current_mtime
            except Exception:
                pass

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(self.__class__.html_content)))
        self.end_headers()
        self.wfile.write(self.__class__.html_content)

    def log_message(self, format: str, *args: Any) -> None:
        pass


def serve_viewer(
    html_content: str,
    port: int = 8000,
    open_browser: bool = True,
    manifest_path: Optional[Union[str, Path]] = None,
    watch: bool = True,
) -> None:
    """
    Serve the viewer HTML content on a local HTTP server and optionally open in browser.
    If watch=True and manifest_path is provided, automatically hot-reloads when the file changes.
    """
    p = Path(manifest_path) if manifest_path else None
    if watch and p and p.exists() and p.is_file():
        html_content = generate_viewer_html(p, live_reload=True)
        _ViewerHTTPRequestHandler.manifest_path = p
        _ViewerHTTPRequestHandler.last_mtime = _ViewerHTTPRequestHandler.get_manifest_mtime()
    else:
        _ViewerHTTPRequestHandler.manifest_path = None
        _ViewerHTTPRequestHandler.last_mtime = 0.0

    _ViewerHTTPRequestHandler.html_content = html_content.encode("utf-8")
    server = HTTPServer(("0.0.0.0", port), _ViewerHTTPRequestHandler)
    url = f"http://localhost:{port}"

    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()

