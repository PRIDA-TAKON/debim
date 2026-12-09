"""
Circular arc geometry utilities & curved wall builder for debim.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional, Tuple

if TYPE_CHECKING:
    from debim.schema import IfcWall


@dataclass(frozen=True)
class ArcGeometry:
    """Resolved 2D circular arc parameters."""

    center: Tuple[float, float]
    radius: float
    start_angle: float  # radians
    end_angle: float  # radians
    sweep_angle: float  # signed radians (+ = CCW, - = CW)
    arc_length: float
    segments: int = 24

    @property
    def bulge(self) -> float:
        """DXF-compatible bulge = tan(sweep_angle / 4)."""
        return math.tan(self.sweep_angle / 4.0)

    @property
    def is_ccw(self) -> bool:
        return self.sweep_angle >= 0.0


def _norm_angle_pos(a: float) -> float:
    """Normalize angle to [0, 2*pi)."""
    twopi = 2.0 * math.pi
    r = a % twopi
    return r if r >= 0.0 else r + twopi


def compute_arc_geometry(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    *,
    radius: Optional[float] = None,
    arc_direction: Optional[Literal["ccw", "cw"]] = "ccw",
    large_arc: bool = False,
    bulge: Optional[float] = None,
    mid_point: Optional[Tuple[float, float]] = None,
    segments: int = 24,
) -> Optional[ArcGeometry]:
    """Compute circular arc geometry between 2D endpoints p1 and p2.

    Priority: ``mid_point`` -> ``bulge`` -> ``radius``.
    Returns ``None`` if no curve parameters are given or if the 3 points are collinear.
    Raises ``ValueError`` when ``radius`` is non-positive or smaller than half the chord.
    """
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    dx = x2 - x1
    dy = y2 - y1
    chord = math.hypot(dx, dy)
    seg = max(3, min(256, int(segments or 24)))

    if chord < 1e-9:
        return None

    # 1. Three-point arc (p1 -> mid_point -> p2)
    if mid_point is not None:
        xm, ym = float(mid_point[0]), float(mid_point[1])
        denom = 2.0 * (x1 * (ym - y2) + xm * (y2 - y1) + x2 * (y1 - ym))
        if abs(denom) < 1e-9:
            return None  # Collinear -> straight wall
        s1 = x1 * x1 + y1 * y1
        sm = xm * xm + ym * ym
        s2 = x2 * x2 + y2 * y2
        cx = (s1 * (ym - y2) + sm * (y2 - y1) + s2 * (y1 - ym)) / denom
        cy = (s1 * (x2 - xm) + sm * (x1 - x2) + s2 * (xm - x1)) / denom
        r = math.hypot(x1 - cx, y1 - cy)
        a1 = math.atan2(y1 - cy, x1 - cx)
        am = math.atan2(ym - cy, xm - cx)
        a2 = math.atan2(y2 - cy, x2 - cx)
        d_ccw = _norm_angle_pos(a2 - a1)
        if d_ccw < 1e-9:
            d_ccw = 2.0 * math.pi
        dm_ccw = _norm_angle_pos(am - a1)
        if dm_ccw <= d_ccw:
            sweep = d_ccw
        else:
            sweep = d_ccw - 2.0 * math.pi
        return ArcGeometry(
            center=(cx, cy),
            radius=r,
            start_angle=a1,
            end_angle=a1 + sweep,
            sweep_angle=sweep,
            arc_length=r * abs(sweep),
            segments=seg,
        )

    # 2. DXF-style bulge = tan(sweep / 4)
    if bulge is not None:
        b = float(bulge)
        if abs(b) < 1e-9:
            return None
        sweep = 4.0 * math.atan(b)
        r = chord * (1.0 + b * b) / (4.0 * abs(b))
        h = (chord * 0.5) * (1.0 - b * b) / (2.0 * b)
        mx = 0.5 * (x1 + x2)
        my = 0.5 * (y1 + y2)
        nx = -dy / chord
        ny = dx / chord
        cx = mx + h * nx
        cy = my + h * ny
        a1 = math.atan2(y1 - cy, x1 - cx)
        return ArcGeometry(
            center=(cx, cy),
            radius=r,
            start_angle=a1,
            end_angle=a1 + sweep,
            sweep_angle=sweep,
            arc_length=r * abs(sweep),
            segments=seg,
        )

    # 3. Explicit radius + arc_direction + large_arc
    if radius is not None:
        r = float(radius)
        if r <= 0.0:
            raise ValueError(f"Arc radius must be positive, got {r}.")
        half_chord = 0.5 * chord
        if r < half_chord - 1e-6:
            raise ValueError(
                f"Arc radius ({r:.4f}m) cannot be smaller than half the chord length ({half_chord:.4f}m)."
            )
        h0 = math.sqrt(max(0.0, r * r - half_chord * half_chord))
        is_ccw = (arc_direction or "ccw").lower() != "cw"
        # For CCW minor arc, center is on the left normal (-dy, dx).
        # Flipping large_arc or CW reverses the side.
        side = 1.0 if (is_ccw ^ bool(large_arc)) else -1.0
        mx = 0.5 * (x1 + x2)
        my = 0.5 * (y1 + y2)
        nx = -dy / chord
        ny = dx / chord
        cx = mx + side * h0 * nx
        cy = my + side * h0 * ny
        a1 = math.atan2(y1 - cy, x1 - cx)
        a2 = math.atan2(y2 - cy, x2 - cx)
        if is_ccw:
            sweep = _norm_angle_pos(a2 - a1)
            if sweep < 1e-9:
                sweep = 2.0 * math.pi
        else:
            cw_mag = _norm_angle_pos(a1 - a2)
            if cw_mag < 1e-9:
                cw_mag = 2.0 * math.pi
            sweep = -cw_mag
        return ArcGeometry(
            center=(cx, cy),
            radius=r,
            start_angle=a1,
            end_angle=a1 + sweep,
            sweep_angle=sweep,
            arc_length=r * abs(sweep),
            segments=seg,
        )

    return None


def sample_arc_points(
    arc: ArcGeometry,
    segments: Optional[int] = None,
    radius_offset: float = 0.0,
) -> List[Tuple[float, float]]:
    """Sample ``segments + 1`` points along the arc (optionally offset radially)."""
    n = max(3, int(segments if segments is not None else arc.segments))
    r = max(0.005, arc.radius + radius_offset)
    cx, cy = arc.center
    pts: List[Tuple[float, float]] = []
    for i in range(n + 1):
        t = i / n
        ang = arc.start_angle + arc.sweep_angle * t
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def arc_wall_footprint(
    arc: ArcGeometry,
    thickness: float,
    segments: Optional[int] = None,
) -> List[Tuple[float, float]]:
    """Build closed 2D polygon vertices (outer arc + reversed inner arc) for a curved wall."""
    half_t = 0.5 * thickness
    outer = sample_arc_points(arc, segments=segments, radius_offset=half_t)
    inner = sample_arc_points(arc, segments=segments, radius_offset=-half_t)
    inner.reverse()
    return outer + inner


def arc_point_and_tangent_at_distance(
    arc: ArcGeometry,
    distance: float,
) -> Tuple[float, float, float]:
    """Return ``(x, y, tangent_deg)`` at arc-length ``distance`` from start."""
    sign = 1.0 if arc.sweep_angle >= 0.0 else -1.0
    d_ang = sign * (distance / arc.radius) if arc.radius > 1e-9 else 0.0
    ang = arc.start_angle + d_ang
    cx, cy = arc.center
    x = cx + arc.radius * math.cos(ang)
    y = cy + arc.radius * math.sin(ang)
    # Tangent direction along arc travel
    tan_ang = ang + sign * (math.pi * 0.5)
    return x, y, math.degrees(tan_ang)


def create_curved_wall(
    tag: str,
    *,
    material: Optional[str] = None,
    thickness: Optional[float] = 0.15,
    height: Optional[float] = None,
    storey: str = "L1",
    from_pos: Optional[Tuple[float, float, float]] = None,
    to_pos: Optional[Tuple[float, float, float]] = None,
    from_grid: Optional[Tuple[str, str]] = None,
    to_grid: Optional[Tuple[str, str]] = None,
    radius: Optional[float] = None,
    arc_direction: Literal["ccw", "cw"] = "ccw",
    large_arc: bool = False,
    bulge: Optional[float] = None,
    mid_pos: Optional[Tuple[float, float, float]] = None,
    mid_grid: Optional[Tuple[str, str]] = None,
    center_pos: Optional[Tuple[float, float]] = None,
    start_angle_deg: Optional[float] = None,
    end_angle_deg: Optional[float] = None,
    arc_segments: int = 24,
    layers: Optional[List[Dict[str, Any]]] = None,
    children: Optional[List[Any]] = None,
) -> "IfcWall":
    """Convenience builder for creating a curved ``IfcWall`` element.

    Supports either:
    - Endpoints (``from_pos``/``from_grid`` -> ``to_pos``/``to_grid``) with ``radius``, ``bulge``, or ``mid_pos``/``mid_grid``, OR
    - Center-angle specification (``center_pos``, ``radius``, ``start_angle_deg``, ``end_angle_deg``).
    """
    from debim.schema import IfcWall, WallPlacement

    if center_pos is not None:
        if radius is None or start_angle_deg is None or end_angle_deg is None:
            raise ValueError(
                "center_pos requires 'radius', 'start_angle_deg', and 'end_angle_deg'."
            )
        cx, cy = float(center_pos[0]), float(center_pos[1])
        a1 = math.radians(start_angle_deg)
        a2 = math.radians(end_angle_deg)
        from_pos = (cx + radius * math.cos(a1), cy + radius * math.sin(a1), 0.0)
        to_pos = (cx + radius * math.cos(a2), cy + radius * math.sin(a2), 0.0)
        sweep_deg = end_angle_deg - start_angle_deg
        arc_direction = "ccw" if sweep_deg >= 0 else "cw"
        large_arc = abs(sweep_deg) > 180.0

    placement = WallPlacement(
        from_grid=from_grid,
        to_grid=to_grid,
        from_pos=from_pos,
        to_pos=to_pos,
        storey=storey,
        radius=radius,
        arc_direction=arc_direction,
        large_arc=large_arc,
        bulge=bulge,
        mid_pos=mid_pos,
        mid_grid=mid_grid,
        arc_segments=arc_segments,
    )

    wall_kwargs: Dict[str, Any] = {
        "tag": tag,
        "placement": placement,
        "children": children or [],
    }
    if layers is not None:
        wall_kwargs["layers"] = layers
        if thickness is not None:
            wall_kwargs["thickness"] = thickness
        if material is not None:
            wall_kwargs["material"] = material
    else:
        wall_kwargs["thickness"] = thickness
        wall_kwargs["material"] = material or "BRICK_100"
    if height is not None:
        wall_kwargs["height"] = height

    return IfcWall(**wall_kwargs)
