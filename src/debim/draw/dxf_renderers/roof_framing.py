"""Pure parametric 3D roof framing generator & section plane slicer.

Generates deterministic 3D framing members directly from `IfcRoof` IR parameters
(`boundary`, `overhang`/`overhang_edges`, `elevation`, `pitch_deg`, `roof_type`,
`ridge_orientation`) — zero external 3D mesh libraries, <1 ms per roof:
  - RIDGE   (อกไก่ / RG1)
  - HIP     (ตะเข้สัน / HR1)
  - RAFTER  (จันทัน / R1)
  - PURLIN  (แป / PL1)
  - EAVE    (อะเส/เชิงชาย / TB1)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

Point2 = Tuple[float, float]
Point3 = Tuple[float, float, float]


@dataclass(frozen=True)
class FramingMember3D:
    """Single 3D structural roof framing member."""

    kind: str  # "RIDGE" | "HIP" | "RAFTER" | "PURLIN" | "EAVE"
    start: Point3
    end: Point3
    width: float  # cross-section width (m)
    depth: float  # cross-section depth (m)
    roof_tag: str = "ROOF"
    pitch_deg: float = 0.0  # signed slope angle (+ rises toward +axis, - falls toward +axis)


def _roof_extents(roof: Dict[str, Any]) -> Optional[Tuple[float, float, float, float, float, float, str, str]]:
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
    eave_z = float(roof.get("elevation", 0.0) or 0.0)
    pitch_deg = float(roof.get("pitch_deg", 0.0) or 0.0)
    rtype = str(roof.get("roof_type", "FLAT")).upper()
    orient = str(roof.get("ridge_orientation", "")).upper()
    if orient not in ("X", "Y"):
        orient = "X" if (x1 - x0) >= (y1 - y0) else "Y"
    return x0, x1, y0, y1, eave_z, pitch_deg, rtype, orient


def generate_roof_framing_3d(
    roof: Dict[str, Any],
    rafter_spacing: float = 1.00,
    purlin_spacing: float = 0.70,
) -> List[FramingMember3D]:
    """Generate deterministic 3D framing members for HIP, GABLE, SHED, or FLAT roofs."""
    ext = _roof_extents(roof)
    if ext is None:
        return []
    x0, x1, y0, y1, eave_z, pitch_deg, rtype, orient = ext
    w, h = x1 - x0, y1 - y0
    if w < 0.2 or h < 0.2 or pitch_deg <= 0.1 or rtype == "FLAT":
        return []

    r_tag = str(roof.get("tag", "ROOF"))
    tan_p = math.tan(math.radians(pitch_deg))
    members: List[FramingMember3D] = []

    # Perimeter eave / tie beams (slightly below roof plane)
    ez = eave_z - 0.12
    for a, b in (
        ((x0, y0, ez), (x1, y0, ez)),
        ((x1, y0, ez), (x1, y1, ez)),
        ((x1, y1, ez), (x0, y1, ez)),
        ((x0, y1, ez), (x0, y0, ez)),
    ):
        members.append(FramingMember3D("EAVE", a, b, width=0.05, depth=0.10, roof_tag=r_tag))

    # Drop framing centerlines slightly below outer tile surface for realistic section alignment
    z_off = -0.06
    if rtype == "GABLE":
        if orient == "Y":
            xm = (x0 + x1) * 0.5
            rz = eave_z + (w * 0.5) * tan_p
            members.append(FramingMember3D("RIDGE", (xm, y0, rz + z_off), (xm, y1, rz + z_off), 0.05, 0.15, r_tag))
            # Common rafters along Y
            n_r = max(2, int(round(h / rafter_spacing)))
            for i in range(n_r + 1):
                yy = y0 + h * (i / n_r)
                members.append(FramingMember3D("RAFTER", (x0, yy, eave_z + z_off), (xm, yy, rz + z_off), 0.05, 0.10, r_tag))
                members.append(FramingMember3D("RAFTER", (x1, yy, eave_z + z_off), (xm, yy, rz + z_off), 0.05, 0.10, r_tag))
            # Purlins along Y on both slopes
            slope_len = (w * 0.5) / math.cos(math.radians(pitch_deg))
            n_p = max(2, int(round(slope_len / purlin_spacing)))
            for j in range(1, n_p + 1):
                t = j / n_p
                zp = eave_z + (rz - eave_z) * t
                xl = x0 + (xm - x0) * t
                xr = x1 - (x1 - xm) * t
                members.append(FramingMember3D("PURLIN", (xl, y0, zp), (xl, y1, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                members.append(FramingMember3D("PURLIN", (xr, y0, zp), (xr, y1, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
        else:
            ym = (y0 + y1) * 0.5
            rz = eave_z + (h * 0.5) * tan_p
            members.append(FramingMember3D("RIDGE", (x0, ym, rz + z_off), (x1, ym, rz + z_off), 0.05, 0.15, r_tag))
            n_r = max(2, int(round(w / rafter_spacing)))
            for i in range(n_r + 1):
                xx = x0 + w * (i / n_r)
                members.append(FramingMember3D("RAFTER", (xx, y0, eave_z + z_off), (xx, ym, rz + z_off), 0.05, 0.10, r_tag))
                members.append(FramingMember3D("RAFTER", (xx, y1, eave_z + z_off), (xx, ym, rz + z_off), 0.05, 0.10, r_tag))
            slope_len = (h * 0.5) / math.cos(math.radians(pitch_deg))
            n_p = max(2, int(round(slope_len / purlin_spacing)))
            for j in range(1, n_p + 1):
                t = j / n_p
                zp = eave_z + (rz - eave_z) * t
                yf = y0 + (ym - y0) * t
                yb = y1 - (y1 - ym) * t
                members.append(FramingMember3D("PURLIN", (x0, yf, zp), (x1, yf, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                members.append(FramingMember3D("PURLIN", (x0, yb, zp), (x1, yb, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
    elif rtype == "HIP":
        inset = min(w, h) * 0.5
        rz = eave_z + inset * tan_p
        slope_len = inset / math.cos(math.radians(pitch_deg))
        n_p = max(2, int(round(slope_len / purlin_spacing)))
        if w >= h:
            ym = (y0 + y1) * 0.5
            r0 = (x0 + inset, ym, rz + z_off)
            r1 = (x1 - inset, ym, rz + z_off)
            members.append(FramingMember3D("RIDGE", r0, r1, 0.05, 0.15, r_tag))
            # King posts (ดั้ง) carrying both ridge ends down to the Roof beam/column level
            base_z = eave_z - 0.30
            members.append(FramingMember3D("KING_POST", (r0[0], r0[1], base_z), (r0[0], r0[1], rz + z_off), 0.10, 0.10, r_tag))
            members.append(FramingMember3D("KING_POST", (r1[0], r1[1], base_z), (r1[0], r1[1], rz + z_off), 0.10, 0.10, r_tag))
            for c in ((x0, y0, eave_z + z_off), (x0, y1, eave_z + z_off)):
                members.append(FramingMember3D("HIP", c, r0, 0.05, 0.12, r_tag))
            for c in ((x1, y0, eave_z + z_off), (x1, y1, eave_z + z_off)):
                members.append(FramingMember3D("HIP", c, r1, 0.05, 0.12, r_tag))
            # Common & jack rafters along X
            n_r = max(2, int(round(w / rafter_spacing)))
            for i in range(n_r + 1):
                xx = x0 + w * (i / n_r)
                d_edge = min(xx - x0, x1 - xx, inset)
                z_top = eave_z + d_edge * tan_p + z_off
                y_off = d_edge
                members.append(FramingMember3D("RAFTER", (xx, y0, eave_z + z_off), (xx, y0 + y_off, z_top), 0.05, 0.10, r_tag))
                members.append(FramingMember3D("RAFTER", (xx, y1, eave_z + z_off), (xx, y1 - y_off, z_top), 0.05, 0.10, r_tag))
            # Purlins on all 4 slopes (concentric rectangles shrinking toward ridge)
            for j in range(1, n_p + 1):
                t = j / n_p
                d_in = inset * t
                zp = eave_z + d_in * tan_p
                px0, px1 = x0 + d_in, x1 - d_in
                py0, py1 = y0 + d_in, y1 - d_in
                if px1 >= px0:
                    members.append(FramingMember3D("PURLIN", (px0, py0, zp), (px1, py0, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                    members.append(FramingMember3D("PURLIN", (px0, py1, zp), (px1, py1, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
                if py1 >= py0:
                    members.append(FramingMember3D("PURLIN", (px0, py0, zp), (px0, py1, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                    members.append(FramingMember3D("PURLIN", (px1, py0, zp), (px1, py1, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
        else:
            xm = (x0 + x1) * 0.5
            r0 = (xm, y0 + inset, rz + z_off)
            r1 = (xm, y1 - inset, rz + z_off)
            members.append(FramingMember3D("RIDGE", r0, r1, 0.05, 0.15, r_tag))
            # King posts (ดั้ง) carrying both ridge ends down to the Roof beam/column level
            base_z = eave_z - 0.30
            members.append(FramingMember3D("KING_POST", (r0[0], r0[1], base_z), (r0[0], r0[1], rz + z_off), 0.10, 0.10, r_tag))
            members.append(FramingMember3D("KING_POST", (r1[0], r1[1], base_z), (r1[0], r1[1], rz + z_off), 0.10, 0.10, r_tag))
            for c in ((x0, y0, eave_z + z_off), (x1, y0, eave_z + z_off)):
                members.append(FramingMember3D("HIP", c, r0, 0.05, 0.12, r_tag))
            for c in ((x0, y1, eave_z + z_off), (x1, y1, eave_z + z_off)):
                members.append(FramingMember3D("HIP", c, r1, 0.05, 0.12, r_tag))
            n_r = max(2, int(round(h / rafter_spacing)))
            for i in range(n_r + 1):
                yy = y0 + h * (i / n_r)
                d_edge = min(yy - y0, y1 - yy, inset)
                z_top = eave_z + d_edge * tan_p + z_off
                members.append(FramingMember3D("RAFTER", (x0, yy, eave_z + z_off), (x0 + d_edge, yy, z_top), 0.05, 0.10, r_tag))
                members.append(FramingMember3D("RAFTER", (x1, yy, eave_z + z_off), (x1 - d_edge, yy, z_top), 0.05, 0.10, r_tag))
            for j in range(1, n_p + 1):
                t = j / n_p
                d_in = inset * t
                zp = eave_z + d_in * tan_p
                px0, px1 = x0 + d_in, x1 - d_in
                py0, py1 = y0 + d_in, y1 - d_in
                if px1 >= px0:
                    members.append(FramingMember3D("PURLIN", (px0, py0, zp), (px1, py0, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                    members.append(FramingMember3D("PURLIN", (px0, py1, zp), (px1, py1, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
                if py1 >= py0:
                    members.append(FramingMember3D("PURLIN", (px0, py0, zp), (px0, py1, zp), 0.04, 0.05, r_tag, pitch_deg=pitch_deg))
                    members.append(FramingMember3D("PURLIN", (px1, py0, zp), (px1, py1, zp), 0.04, 0.05, r_tag, pitch_deg=-pitch_deg))
    return members


def slice_roof_framing_with_plane(
    members: Sequence[FramingMember3D],
    basis: Any,
    parallel_tol: float = 0.52,
) -> Tuple[List[Tuple[Point2, Point2, FramingMember3D]], List[Tuple[Point2, FramingMember3D]]]:
    """Slice 3D roof framing members against a ViewBasis cut plane.

    Returns:
      - `in_plane`: `[( (u0,z0), (u1,z1), member ), ...]` for members lying along the cut plane
      - `cross_hits`: `[( (u,z), member ), ...]` for members crossing perpendicular to the cut plane
    """
    c = basis.cut_coord if basis.cut_coord is not None else 0.0
    in_plane: List[Tuple[Point2, Point2, FramingMember3D]] = []
    cross_hits: List[Tuple[Point2, FramingMember3D]] = []

    def _dist(pt: Point3) -> float:
        return (pt[1] - c) if basis.axis == "x" else (pt[0] - c)

    for m in members:
        d0, d1 = _dist(m.start), _dist(m.end)
        # Parallel member lying near cut plane (e.g. common rafters or ridge along view axis)
        if abs(d0) <= parallel_tol and abs(d1) <= parallel_tol:
            p0 = basis.project(*m.start)
            p1 = basis.project(*m.end)
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 0.08:
                in_plane.append(((p0[0], p0[1]), (p1[0], p1[1]), m))
        elif (d0 <= 0.0 <= d1) or (d1 <= 0.0 <= d0):
            denom = d1 - d0
            if abs(denom) > 1e-9:
                t = (0.0 - d0) / denom
                ix = m.start[0] + t * (m.end[0] - m.start[0])
                iy = m.start[1] + t * (m.end[1] - m.start[1])
                iz = m.start[2] + t * (m.end[2] - m.start[2])
                pr = basis.project(ix, iy, iz)
                cross_hits.append(((pr[0], pr[1]), m))
    return in_plane, cross_hits
