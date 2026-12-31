"""
3D Contact & Load-Path Physics Verification Engine for debim.

Detects floating / unsupported elements using 2D Polygon / Oriented Bounding Box
(OBB) footprints + [z_min, z_max] elevation intervals and a BFS load-path graph
rooted at physical anchors (ground_z, SUBGRADE, IfcFooting, IfcPile, or custom
--anchors selectors).
"""

from __future__ import annotations

import fnmatch
import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Set, Tuple, Union

try:
    from shapely.geometry import LineString, Point, Polygon  # type: ignore
    from shapely.ops import unary_union  # type: ignore
    _HAS_SHAPELY = True
except ImportError:
    LineString = Point = Polygon = unary_union = None  # type: ignore
    _HAS_SHAPELY = False

if TYPE_CHECKING:
    from shapely.geometry import Polygon as ShapelyPolygon

from debim.geometry.arc import ArcGeometry, arc_wall_footprint
from debim.resolver import ResolvedManifest, resolve_manifest
from debim.schema import ProjectManifest, load_manifest


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class PhysicsBody:
    """3D engineering bounding representation of a resolved BIM element."""

    tag: str
    ifc_class: str
    storey: Optional[str]
    layer: str
    polygon_2d: Polygon
    z_min: float
    z_max: float
    can_support: bool = True
    is_linear_inclined: bool = False
    p1_3d: Optional[Tuple[float, float, float]] = None
    p2_3d: Optional[Tuple[float, float, float]] = None
    profile_depth: float = 0.0
    span_length: float = 0.0
    host_wall_tag: Optional[str] = None

    def z_range_at_xy(self, x: float, y: float) -> Tuple[float, float]:
        """Return local [z_min, z_max] at XY for inclined linear elements."""
        if not self.is_linear_inclined or self.p1_3d is None or self.p2_3d is None:
            return (self.z_min, self.z_max)
        x1, y1, z1 = self.p1_3d
        x2, y2, z2 = self.p2_3d
        dx = x2 - x1
        dy = y2 - y1
        len2 = dx * dx + dy * dy
        if len2 <= 1e-12:
            return (self.z_min, self.z_max)
        t = ((x - x1) * dx + (y - y1) * dy) / len2
        t = max(0.0, min(1.0, t))
        z_top = z1 + t * (z2 - z1)
        return (z_top - self.profile_depth, z_top)


@dataclass
class PhysicsDiagnostic:
    """Structured AI-actionable diagnostic for a floating element or warning."""

    code: str
    severity: str  # "ERROR" | "WARNING"
    tag: str
    ifc_class: str
    storey: Optional[str]
    z_min: float
    z_max: float
    nearest_element: Optional[str] = None
    vertical_gap_mm: float = 0.0
    xy_distance_m: Optional[float] = None
    hint: str = ""
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "tag": self.tag,
            "class": self.ifc_class,
            "storey": self.storey,
            "z_min": round(self.z_min, 6),
            "z_max": round(self.z_max, 6),
            "nearest_element": self.nearest_element,
            "vertical_gap_mm": round(self.vertical_gap_mm, 2),
            "xy_distance_m": round(self.xy_distance_m, 4) if self.xy_distance_m is not None else None,
            "hint": self.hint,
            "message": self.message,
        }


@dataclass
class PhysicsReport:
    """Full result of the 3D load-path physics check."""

    valid: bool
    manifest_path: Optional[str]
    ground_z: float
    tol: float
    allow_lateral: bool
    anchors_selectors: List[str]
    total_elements: int
    anchored_elements: List[str]
    supported_elements: List[str]
    floating_elements: List[PhysicsDiagnostic] = field(default_factory=list)
    warnings: List[PhysicsDiagnostic] = field(default_factory=list)
    support_edges: List[Tuple[str, str, str]] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return len(self.floating_elements)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": "ok" if self.valid else "error",
            "valid": self.valid,
            "manifest": self.manifest_path,
            "ground_z": round(self.ground_z, 6),
            "tol": self.tol,
            "allow_lateral": self.allow_lateral,
            "anchors": self.anchors_selectors,
            "total_elements": self.total_elements,
            "anchored_count": len(self.anchored_elements),
            "supported_count": len(self.supported_elements),
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "errors": [d.to_dict() for d in self.floating_elements],
            "warnings": [w.to_dict() for w in self.warnings],
        }


# ---------------------------------------------------------------------------
# 2D Geometry Helpers (OBB & Polygon)
# ---------------------------------------------------------------------------


def _obb_from_center(cx: float, cy: float, width: float, depth: float, angle: float = 0.0) -> Polygon:
    """Create a 2D oriented bounding box centered at (cx, cy)."""
    hw = max(width, 1e-4) / 2.0
    hd = max(depth, 1e-4) / 2.0
    c = math.cos(angle)
    s = math.sin(angle)
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    pts = [(cx + dx * c - dy * s, cy + dx * s + dy * c) for dx, dy in corners]
    return Polygon(pts)


def _obb_from_segment(p1: Tuple[float, float], p2: Tuple[float, float], thickness: float) -> Polygon:
    """Create a 2D oriented bounding box along segment p1 -> p2 with given thickness."""
    x1, y1 = p1
    x2, y2 = p2
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    t = max(thickness, 1e-4)
    if length < 1e-6:
        return _obb_from_center(x1, y1, t, t, 0.0)
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    angle = math.atan2(dy, dx)
    return _obb_from_center(cx, cy, length, t, angle)


def _ensure_valid_poly(poly: Polygon) -> Polygon:
    if not poly.is_valid:
        fixed = poly.buffer(0)
        if isinstance(fixed, Polygon) and not fixed.is_empty:
            return fixed
    return poly


def _extract_profile_dim(prof: Any, attrs: Tuple[str, ...], default: float) -> float:
    if prof is None:
        return default
    for attr in attrs:
        val = getattr(prof, attr, None)
        if val is not None:
            return float(val)
    return default


def _get_storey(element: Any) -> Optional[str]:
    placement = getattr(element, "placement", None)
    if placement is None:
        return None
    return getattr(placement, "storey", None) or getattr(placement, "base_storey", None)


# ---------------------------------------------------------------------------
# Body Extraction from ResolvedManifest
# ---------------------------------------------------------------------------


def extract_physics_bodies(resolved: ResolvedManifest) -> List[PhysicsBody]:
    """Convert all physical elements in ResolvedManifest into PhysicsBody records."""
    bodies: List[PhysicsBody] = []

    # 1. Footings & Piles
    for footing in resolved.footings:
        fx, fy, fz = footing.position
        storey = _get_storey(footing.element)
        bodies.append(
            PhysicsBody(
                tag=footing.tag,
                ifc_class="IfcFooting",
                storey=storey,
                layer=footing.layer,
                polygon_2d=_obb_from_center(fx, fy, footing.width, footing.depth),
                z_min=fz,
                z_max=fz + footing.thickness,
                can_support=True,
            )
        )
        for pile in footing.piles:
            px, py, pz_top = pile.position
            bodies.append(
                PhysicsBody(
                    tag=pile.tag,
                    ifc_class="IfcPile",
                    storey=storey,
                    layer=pile.layer,
                    polygon_2d=_obb_from_center(px, py, pile.dimension, pile.dimension),
                    z_min=pz_top - pile.length,
                    z_max=pz_top,
                    can_support=True,
                )
            )

    # 2. Columns
    for col in resolved.columns:
        p1 = col.start_point
        p2 = col.end_point
        prof = col.element.profile
        w = _extract_profile_dim(prof, ("width", "overall_width", "flange_width", "diameter", "radius"), 0.3)
        d = _extract_profile_dim(prof, ("depth", "overall_depth", "diameter", "radius"), w)
        horiz_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        is_inclined = horiz_len > 1e-4 and abs(p2[2] - p1[2]) > 0.05
        if horiz_len < 1e-4:
            poly = _obb_from_center(p1[0], p1[1], w, d, angle=col.yaw_angle)
        else:
            poly = _obb_from_segment((p1[0], p1[1]), (p2[0], p2[1]), max(w, d))
        bodies.append(
            PhysicsBody(
                tag=col.tag,
                ifc_class="IfcColumn",
                storey=_get_storey(col.element),
                layer=col.layer,
                polygon_2d=poly,
                z_min=min(p1[2], p2[2]),
                z_max=max(p1[2], p2[2]),
                can_support=True,
                is_linear_inclined=is_inclined,
                p1_3d=p1,
                p2_3d=p2,
                profile_depth=0.0,
                span_length=col.height,
            )
        )

    # 3. Beams & Members
    for ifc_cls, collection in (("IfcBeam", resolved.beams), ("IfcMember", resolved.members)):
        for elem in collection:
            p1 = elem.start_point
            p2 = elem.end_point
            w = elem.width
            d = elem.depth
            waypoints = getattr(elem, "waypoints", None) or []
            if len(waypoints) > 2:
                line = LineString([(pt[0], pt[1]) for pt in waypoints])
                poly = _ensure_valid_poly(line.buffer(max(w / 2.0, 0.01), cap_style=2, join_style=2))
                zs = [pt[2] for pt in waypoints]
                z_min = min(zs) - d
                z_max = max(zs)
                is_inclined = False
            else:
                poly = _obb_from_segment((p1[0], p1[1]), (p2[0], p2[1]), w)
                z_min = min(p1[2], p2[2]) - d
                z_max = max(p1[2], p2[2])
                is_inclined = abs(p2[2] - p1[2]) > 0.05

            bodies.append(
                PhysicsBody(
                    tag=elem.tag,
                    ifc_class=ifc_cls,
                    storey=_get_storey(elem.element),
                    layer=elem.layer,
                    polygon_2d=poly,
                    z_min=z_min,
                    z_max=z_max,
                    can_support=True,
                    is_linear_inclined=is_inclined,
                    p1_3d=p1,
                    p2_3d=p2,
                    profile_depth=d,
                    span_length=elem.span_length,
                )
            )

    # 4. Walls (straight & curved) + hosted Doors & Windows
    for wall in resolved.walls:
        is_curved = (
            getattr(wall, "is_curved", False)
            and wall.arc_center is not None
            and wall.arc_radius is not None
        )
        if is_curved:
            arc = ArcGeometry(
                center=wall.arc_center,
                radius=wall.arc_radius,
                start_angle=wall.arc_start_angle or 0.0,
                end_angle=(wall.arc_start_angle or 0.0) + (wall.arc_sweep_rad or 0.0),
                sweep_angle=wall.arc_sweep_rad or 0.0,
                arc_length=wall.length,
                segments=wall.arc_segments,
            )
            fp = arc_wall_footprint(arc, wall.thickness)
            if len(fp) >= 3:
                wall_poly = _ensure_valid_poly(Polygon(fp))
            else:
                wall_poly = _obb_from_segment(
                    (wall.start_point[0], wall.start_point[1]),
                    (wall.end_point[0], wall.end_point[1]),
                    wall.thickness,
                )
        else:
            wall_poly = _obb_from_segment(
                (wall.start_point[0], wall.start_point[1]),
                (wall.end_point[0], wall.end_point[1]),
                wall.thickness,
            )

        wall_storey = _get_storey(wall.element)
        bodies.append(
            PhysicsBody(
                tag=wall.tag,
                ifc_class="IfcWall",
                storey=wall_storey,
                layer=wall.layer,
                polygon_2d=wall_poly,
                z_min=wall.start_point[2],
                z_max=wall.start_point[2] + wall.height,
                can_support=True,
            )
        )

        wall_angle = math.atan2(
            wall.end_point[1] - wall.start_point[1],
            wall.end_point[0] - wall.start_point[0],
        )
        for child in wall.children:
            child_cls = "IfcDoor" if child.__class__.__name__ == "ResolvedDoor" else "IfcWindow"
            if is_curved and wall.arc_center is not None:
                c_angle = math.atan2(
                    child.position[1] - wall.arc_center[1],
                    child.position[0] - wall.arc_center[0],
                ) + math.pi / 2.0
            else:
                c_angle = wall_angle
            child_poly = _obb_from_center(
                child.position[0],
                child.position[1],
                child.width,
                max(wall.thickness, child.frame_thickness),
                angle=c_angle,
            )
            bodies.append(
                PhysicsBody(
                    tag=child.tag,
                    ifc_class=child_cls,
                    storey=wall_storey,
                    layer=child.layer,
                    polygon_2d=child_poly,
                    z_min=child.position[2],
                    z_max=child.position[2] + child.height,
                    can_support=False,
                    host_wall_tag=wall.tag,
                )
            )

    # 5. Slabs
    for slab in resolved.slabs:
        ext = [(p[0], p[1]) for p in slab.polygon]
        if len(ext) < 3:
            continue
        holes = [[(p[0], p[1]) for p in v] for v in getattr(slab, "voids", []) if len(v) >= 3]
        poly = _ensure_valid_poly(Polygon(ext, holes=holes))
        bodies.append(
            PhysicsBody(
                tag=slab.tag,
                ifc_class="IfcSlab",
                storey=_get_storey(slab.element),
                layer=slab.layer,
                polygon_2d=poly,
                z_min=slab.center[2] - slab.thickness,
                z_max=slab.center[2],
                can_support=True,
            )
        )

    # 6. Roofs
    for roof in resolved.roofs:
        ext = [(p[0], p[1]) for p in roof.footprint_polygon]
        if len(ext) < 3:
            continue
        poly = _ensure_valid_poly(Polygon(ext))
        bodies.append(
            PhysicsBody(
                tag=roof.tag,
                ifc_class="IfcRoof",
                storey=_get_storey(roof.element),
                layer=roof.layer,
                polygon_2d=poly,
                z_min=roof.eaves_elevation,
                z_max=max(roof.eaves_elevation, roof.ridge_elevation),
                can_support=True,
            )
        )

    # 7. Curtain Walls
    for cw in resolved.curtain_walls:
        poly = _obb_from_segment(
            (cw.start_point[0], cw.start_point[1]),
            (cw.end_point[0], cw.end_point[1]),
            0.15,
        )
        bodies.append(
            PhysicsBody(
                tag=cw.tag,
                ifc_class="IfcCurtainWall",
                storey=_get_storey(cw.element),
                layer=cw.layer,
                polygon_2d=poly,
                z_min=cw.start_point[2],
                z_max=cw.start_point[2] + cw.height,
                can_support=True,
            )
        )

    # 8. Stairs & Ramps
    for stair in resolved.stairs:
        pts: List[Tuple[float, float]] = []
        zs: List[float] = []
        for step in stair.steps:
            sx, sy, sz = step.position
            td = getattr(step, "tread_depth", getattr(step, "tread", 0.25))
            rh = getattr(step, "riser_height", getattr(step, "riser", 0.18))
            pts.extend([(sx - step.width / 2, sy - td / 2), (sx + step.width / 2, sy + td / 2)])
            zs.extend([sz, sz + rh])
        if pts and zs:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            poly = _obb_from_center((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys))
            bodies.append(
                PhysicsBody(
                    tag=stair.tag,
                    ifc_class="IfcStair",
                    storey=_get_storey(stair.element),
                    layer=stair.layer,
                    polygon_2d=poly,
                    z_min=min(zs),
                    z_max=max(zs),
                    can_support=True,
                )
            )

    for ramp in resolved.ramps:
        p1 = ramp.start_point
        p2 = ramp.end_point
        poly = _obb_from_segment((p1[0], p1[1]), (p2[0], p2[1]), ramp.width)
        bodies.append(
            PhysicsBody(
                tag=ramp.tag,
                ifc_class="IfcRamp",
                storey=_get_storey(ramp.element),
                layer=ramp.layer,
                polygon_2d=poly,
                z_min=min(p1[2], p2[2]) - ramp.thickness,
                z_max=max(p1[2], p2[2]),
                can_support=True,
            )
        )

    return bodies


# ---------------------------------------------------------------------------
# Ground Z & Anchor Selection
# ---------------------------------------------------------------------------


def determine_ground_z(manifest: ProjectManifest, ground_z: Optional[float] = None) -> float:
    """Resolve reference ground_z from explicit value, SUBGRADE storey, or lowest storey."""
    if ground_z is not None:
        return float(ground_z)
    storeys = getattr(getattr(manifest, "spatial_structure", None), "storeys", None) or []
    if not storeys:
        return 0.0
    for s in storeys:
        sid = (getattr(s, "id", "") or "").upper()
        sname = (getattr(s, "name", "") or "").upper()
        if sid == "SUBGRADE" or sname == "SUBGRADE":
            return float(s.elevation)
    return float(min(s.elevation for s in storeys))


def _matches_anchor_selector(body: PhysicsBody, selector: str) -> bool:
    sel = selector.strip()
    if not sel:
        return False
    if ":" in sel:
        kind, pattern = sel.split(":", 1)
        kind = kind.strip().lower()
        pattern = pattern.strip()
        if kind == "storey":
            return fnmatch.fnmatch((body.storey or "").lower(), pattern.lower())
        if kind == "class":
            return fnmatch.fnmatch(body.ifc_class.lower(), pattern.lower())
        if kind == "layer":
            return fnmatch.fnmatch((body.layer or "").lower(), pattern.lower())
        if kind == "tag":
            return fnmatch.fnmatch(body.tag.lower(), pattern.lower())
    return fnmatch.fnmatch(body.tag.lower(), sel.lower())


def is_fixed_anchor(
    body: PhysicsBody,
    ground_z: float,
    tol: float,
    anchor_selectors: Iterable[str] = (),
) -> bool:
    """Return True if the element qualifies as a Fixed Anchor root in the load-path graph."""
    if body.z_min <= ground_z + tol:
        return True
    if (body.storey or "").upper() == "SUBGRADE":
        return True
    if body.ifc_class in ("IfcFooting", "IfcPile"):
        return True
    for sel in anchor_selectors:
        if _matches_anchor_selector(body, sel):
            return True
    return False


# ---------------------------------------------------------------------------
# Contact & Support Graph
# ---------------------------------------------------------------------------


def _local_z_pair(
    a: PhysicsBody, b: PhysicsBody
) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Evaluate local [z_min, z_max] for a and b at their closest/overlapping XY point."""
    if not a.is_linear_inclined and not b.is_linear_inclined:
        return (a.z_min, a.z_max), (b.z_min, b.z_max)

    # Sample representative point from overlap or closest points
    if a.polygon_2d.intersects(b.polygon_2d):
        inter = a.polygon_2d.intersection(b.polygon_2d)
        pt = inter.representative_point()
        px, py = pt.x, pt.y
        return a.z_range_at_xy(px, py), b.z_range_at_xy(px, py)

    from shapely.ops import nearest_points

    p_a, p_b = nearest_points(a.polygon_2d, b.polygon_2d)
    return a.z_range_at_xy(p_a.x, p_a.y), b.z_range_at_xy(p_b.x, p_b.y)


def _check_support_relation(
    supporter: PhysicsBody,
    target: PhysicsBody,
    tol: float,
    allow_lateral: bool,
) -> Optional[str]:
    """
    Check if `supporter` supports `target`.
    Returns edge type ("vertical" | "lateral" | "hosted") or None.
    """
    if not supporter.can_support:
        return None
    if target.host_wall_tag and target.host_wall_tag == supporter.tag and allow_lateral:
        return "hosted"

    # Quick Z-interval rejection before Shapely geometry checks
    if target.z_min > supporter.z_max + tol:
        return None
    if not allow_lateral and abs(target.z_min - supporter.z_max) > tol:
        # Allow slight embed up to tol
        if not (supporter.z_max - tol <= target.z_min <= supporter.z_max + tol):
            return None
    if allow_lateral and target.z_max < supporter.z_min - tol:
        return None

    # Quick XY bounding box rejection
    ax1, ay1, ax2, ay2 = supporter.polygon_2d.bounds
    bx1, by1, bx2, by2 = target.polygon_2d.bounds
    if ax2 + tol < bx1 or bx2 + tol < ax1 or ay2 + tol < by1 or by2 + tol < ay1:
        return None

    xy_dist = supporter.polygon_2d.distance(target.polygon_2d)
    if xy_dist > tol:
        return None

    (az_min, az_max), (bz_min, bz_max) = _local_z_pair(supporter, target)

    # Vertical bearing: target base rests on supporter top (within tol)
    if xy_dist <= 1e-6 and abs(bz_min - az_max) <= tol:
        return "vertical"

    # Lateral / overlap connection
    if allow_lateral:
        z_overlap = min(az_max, bz_max) - max(az_min, bz_min)
        if z_overlap >= -tol:
            return "lateral"

    return None


# ---------------------------------------------------------------------------
# Diagnostics & Bonus Warnings
# ---------------------------------------------------------------------------


def _find_nearest_and_hint(
    floating: PhysicsBody,
    all_bodies: List[PhysicsBody],
    ground_z: float,
) -> Tuple[Optional[str], float, Optional[float], str]:
    """Find nearest potential support element and build an AI-actionable hint."""
    best_body: Optional[PhysicsBody] = None
    best_score = float("inf")
    best_xy_dist = 0.0
    best_gap_m = floating.z_min - ground_z

    for other in all_bodies:
        if other.tag == floating.tag or not other.can_support:
            continue
        xy_dist = floating.polygon_2d.distance(other.polygon_2d)
        # Prefer elements whose top is below or near floating's base
        if floating.z_min >= other.z_max:
            v_gap = floating.z_min - other.z_max
        elif other.z_min <= floating.z_min <= other.z_max:
            v_gap = 0.0
        else:
            v_gap = other.z_min - floating.z_max

        score = v_gap + xy_dist * 2.0
        # Strongly prefer elements overlapping in XY beneath the floating element
        if xy_dist <= 1e-4 and floating.z_min >= other.z_max:
            score *= 0.25

        if score < best_score:
            best_score = score
            best_body = other
            best_xy_dist = xy_dist
            best_gap_m = floating.z_min - other.z_max

    if best_body is None:
        gap_mm = (floating.z_min - ground_z) * 1000.0
        hint = (
            f"Adjust placement.offset_z by {-gap_mm:.1f}mm to rest on ground_z ({ground_z:.3f}m)"
        )
        return None, gap_mm, None, hint

    gap_mm = best_gap_m * 1000.0
    if best_xy_dist <= 1e-4:
        hint = (
            f"Adjust placement.offset_z by {-gap_mm:.1f}mm to rest on '{best_body.tag}'"
        )
    else:
        hint = (
            f"Move element in XY by {best_xy_dist:.3f}m or adjust placement.offset_z by "
            f"{-gap_mm:.1f}mm to connect with '{best_body.tag}'"
        )
    return best_body.tag, gap_mm, best_xy_dist, hint


def _check_large_overhangs(
    bodies: List[PhysicsBody],
    supporters_map: Dict[str, List[PhysicsBody]],
    anchored_tags: Set[str],
) -> List[PhysicsDiagnostic]:
    """Emit W501_LARGE_OVERHANG for beams/members/slabs cantilevering far past supports."""
    warnings: List[PhysicsDiagnostic] = []
    for body in bodies:
        if body.tag in anchored_tags:
            continue
        if body.ifc_class not in ("IfcBeam", "IfcMember", "IfcSlab"):
            continue
        sups = supporters_map.get(body.tag, [])
        if not sups:
            continue
        sup_union = unary_union([s.polygon_2d for s in sups])

        if body.ifc_class in ("IfcBeam", "IfcMember"):
            coords = list(body.polygon_2d.exterior.coords)
            max_dist = max(sup_union.distance(Point(c)) for c in coords)
            limit = max(1.5, 0.35 * body.span_length)
            if max_dist > limit:
                warnings.append(
                    PhysicsDiagnostic(
                        code="W501_LARGE_OVERHANG",
                        severity="WARNING",
                        tag=body.tag,
                        ifc_class=body.ifc_class,
                        storey=body.storey,
                        z_min=body.z_min,
                        z_max=body.z_max,
                        xy_distance_m=max_dist,
                        hint=f"Add column/beam support within {max_dist:.2f}m of '{body.tag}' cantilever end.",
                        message=(
                            f"{body.ifc_class} '{body.tag}' cantilevers {max_dist:.2f}m beyond "
                            f"its nearest support (threshold {limit:.2f}m)."
                        ),
                    )
                )
        elif body.ifc_class == "IfcSlab":
            coords = list(body.polygon_2d.exterior.coords)
            max_dist = max(sup_union.distance(Point(c)) for c in coords)
            if max_dist > 2.0:
                warnings.append(
                    PhysicsDiagnostic(
                        code="W501_LARGE_OVERHANG",
                        severity="WARNING",
                        tag=body.tag,
                        ifc_class=body.ifc_class,
                        storey=body.storey,
                        z_min=body.z_min,
                        z_max=body.z_max,
                        xy_distance_m=max_dist,
                        hint=f"Add perimeter beam or column support within {max_dist:.2f}m of '{body.tag}' edge.",
                        message=(
                            f"IfcSlab '{body.tag}' overhangs {max_dist:.2f}m beyond its supports (> 2.00m)."
                        ),
                    )
                )
    return warnings


def _check_viewer_parity(
    resolved: ResolvedManifest,
    bodies: List[PhysicsBody],
    tol: float,
) -> List[PhysicsDiagnostic]:
    """Emit W502_VIEWER_PARITY if 3D viewer Z bounds diverge from engineering Core Z bounds."""
    warnings: List[PhysicsDiagnostic] = []
    body_map = {b.tag: b for b in bodies}

    viewer_ranges: Dict[str, Tuple[float, float]] = {}
    for footing in resolved.footings:
        cz = footing.position[2] + footing.thickness / 2.0
        viewer_ranges[footing.tag] = (cz - footing.thickness / 2.0, cz + footing.thickness / 2.0)
    for col in resolved.columns:
        cz = (col.start_point[2] + col.end_point[2]) / 2.0
        h = abs(col.end_point[2] - col.start_point[2])
        viewer_ranges[col.tag] = (cz - h / 2.0, cz + h / 2.0)
    for beam in resolved.beams:
        if not (beam.waypoints and len(beam.waypoints) > 2):
            b_depth = beam.depth
            cz = (beam.start_point[2] + beam.end_point[2]) / 2.0 - b_depth / 2.0
            half_z = abs(beam.end_point[2] - beam.start_point[2]) / 2.0 + b_depth / 2.0
            viewer_ranges[beam.tag] = (cz - half_z, cz + half_z)
    for slab in resolved.slabs:
        cz = slab.center[2] - slab.thickness / 2.0
        viewer_ranges[slab.tag] = (cz - slab.thickness / 2.0, cz + slab.thickness / 2.0)
    for wall in resolved.walls:
        cz = wall.start_point[2] + wall.height / 2.0
        viewer_ranges[wall.tag] = (cz - wall.height / 2.0, cz + wall.height / 2.0)

    for tag, (vz_min, vz_max) in viewer_ranges.items():
        b = body_map.get(tag)
        if b is None:
            continue
        if abs(vz_min - b.z_min) > tol or abs(vz_max - b.z_max) > tol:
            warnings.append(
                PhysicsDiagnostic(
                    code="W502_VIEWER_PARITY",
                    severity="WARNING",
                    tag=b.tag,
                    ifc_class=b.ifc_class,
                    storey=b.storey,
                    z_min=b.z_min,
                    z_max=b.z_max,
                    vertical_gap_mm=max(abs(vz_min - b.z_min), abs(vz_max - b.z_max)) * 1000.0,
                    hint="Align viewer.py Z center offset with Core engineering [z_min, z_max].",
                    message=(
                        f"Viewer Z range [{vz_min:.3f}, {vz_max:.3f}] differs from Core "
                        f"[{b.z_min:.3f}, {b.z_max:.3f}] for '{tag}'."
                    ),
                )
            )
    return warnings


# ---------------------------------------------------------------------------
# Public Entrypoint
# ---------------------------------------------------------------------------


def _check_physics_via_rust(
    target: Union[ProjectManifest, ResolvedManifest, Path, str],
    manifest_path_str: Optional[str],
    *,
    tol: float,
    ground_z: Optional[float],
    anchors: Optional[List[str]],
    allow_lateral: bool,
) -> Optional[PhysicsReport]:
    """Run physics check via native Rust ``debim._core.physics_yaml`` if available."""
    import json

    try:
        from debim import _core as _rust_core  # type: ignore
    except ImportError:
        return None
    if not hasattr(_rust_core, "physics_yaml"):
        return None

    try:
        if isinstance(target, (str, Path)):
            yaml_str = Path(target).read_text(encoding="utf-8")
        elif isinstance(target, ProjectManifest):
            import yaml

            yaml_str = yaml.safe_dump(target.model_dump(mode="python", exclude_none=True), sort_keys=False)
        elif isinstance(target, ResolvedManifest):
            import yaml

            yaml_str = yaml.safe_dump(target.manifest.model_dump(mode="python", exclude_none=True), sort_keys=False)
        else:
            return None

        raw = _rust_core.physics_yaml(
            yaml_str,
            tol=float(tol),
            ground_z=float(ground_z) if ground_z is not None else None,
            anchors=list(anchors) if anchors is not None else None,
            allow_lateral=bool(allow_lateral),
        )
        data = json.loads(raw)
    except Exception:
        return None

    def _to_diag(item: Dict[str, Any]) -> PhysicsDiagnostic:
        return PhysicsDiagnostic(
            code=str(item.get("code", "E501_FLOATING_ELEMENT")),
            severity=str(item.get("severity", "ERROR")),
            tag=str(item.get("tag", "")),
            ifc_class=str(item.get("class", item.get("ifc_class", ""))),
            storey=item.get("storey"),
            z_min=float(item.get("z_min", 0.0)),
            z_max=float(item.get("z_max", 0.0)),
            nearest_element=item.get("nearest_element"),
            vertical_gap_mm=float(item.get("vertical_gap_mm", 0.0)),
            xy_distance_m=float(item["xy_distance_m"]) if item.get("xy_distance_m") is not None else None,
            hint=str(item.get("hint", "")),
            message=str(item.get("message", "")),
        )

    errors = [_to_diag(e) for e in data.get("errors", [])]
    warnings = [_to_diag(w) for w in data.get("warnings", [])]
    return PhysicsReport(
        valid=bool(data.get("valid", len(errors) == 0)),
        manifest_path=manifest_path_str,
        ground_z=float(data.get("ground_z", ground_z or 0.0)),
        tol=float(data.get("tol", tol)),
        allow_lateral=bool(data.get("allow_lateral", allow_lateral)),
        anchors_selectors=list(data.get("anchors", anchors or [])),
        total_elements=int(data.get("total_elements", 0)),
        anchored_elements=list(data.get("anchored_elements", [])),
        supported_elements=list(data.get("supported_elements", [])),
        floating_elements=errors,
        warnings=warnings,
        support_edges=[],
    )


def check_physics(
    target: Union[ProjectManifest, ResolvedManifest, Path, str],
    *,
    tol: float = 0.005,
    ground_z: Optional[float] = None,
    anchors: Optional[List[str]] = None,
    allow_lateral: bool = True,
    check_overhang: bool = True,
    check_viewer_parity: bool = True,
) -> PhysicsReport:
    """
    Run 3D Contact & Load-Path Physics check on a manifest or ResolvedManifest.
    Uses pure-Rust ``debim._core.physics_yaml`` as primary engine (no shapely needed)
    and falls back to the Python ``shapely`` engine when ``debim._core`` is unavailable.
    """
    manifest_path_str: Optional[str] = str(target) if isinstance(target, (str, Path)) else None
    rust_report = _check_physics_via_rust(
        target,
        manifest_path_str,
        tol=tol,
        ground_z=ground_z,
        anchors=anchors,
        allow_lateral=allow_lateral,
    )
    if rust_report is not None:
        return rust_report

    if not _HAS_SHAPELY:
        raise ImportError(
            "3D physics verification requires either the native Rust extension (debim._core) "
            "or the optional 'cad' extra (pip install 'debim[cad]')."
        )

    if isinstance(target, (str, Path)):
        manifest = load_manifest(target)
        resolved = resolve_manifest(manifest)
    elif isinstance(target, ProjectManifest):
        manifest = target
        resolved = resolve_manifest(manifest)
    elif isinstance(target, ResolvedManifest):
        resolved = target
        manifest = resolved.manifest
    else:
        raise TypeError(f"Unsupported target type for check_physics: {type(target)}")

    resolved_ground_z = determine_ground_z(manifest, ground_z=ground_z)
    anchor_selectors = list(anchors or [])

    bodies = extract_physics_bodies(resolved)
    body_by_tag: Dict[str, PhysicsBody] = {b.tag: b for b in bodies}

    anchored_tags: Set[str] = set()
    for b in bodies:
        if is_fixed_anchor(b, resolved_ground_z, tol, anchor_selectors):
            anchored_tags.add(b.tag)

    # Build support graph: adjacency[supporter_tag] -> list of (target_tag, edge_kind)
    adjacency: Dict[str, List[str]] = {b.tag: [] for b in bodies}
    supporters_map: Dict[str, List[PhysicsBody]] = {b.tag: [] for b in bodies}
    support_edges: List[Tuple[str, str, str]] = []

    n = len(bodies)
    for i in range(n):
        a = bodies[i]
        if not a.can_support:
            continue
        for j in range(n):
            if i == j:
                continue
            b = bodies[j]
            edge_kind = _check_support_relation(a, b, tol=tol, allow_lateral=allow_lateral)
            if edge_kind is not None:
                adjacency[a.tag].append(b.tag)
                supporters_map[b.tag].append(a)
                support_edges.append((a.tag, b.tag, edge_kind))

    # BFS from all Fixed Anchors
    visited: Set[str] = set(anchored_tags)
    queue: deque[str] = deque(sorted(anchored_tags))
    while queue:
        curr = queue.popleft()
        for nxt in adjacency.get(curr, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)

    floating_diags: List[PhysicsDiagnostic] = []
    for b in bodies:
        if b.tag not in visited:
            nearest_tag, gap_mm, xy_dist, hint = _find_nearest_and_hint(
                b, bodies, resolved_ground_z
            )
            floating_diags.append(
                PhysicsDiagnostic(
                    code="E501_FLOATING_ELEMENT",
                    severity="ERROR",
                    tag=b.tag,
                    ifc_class=b.ifc_class,
                    storey=b.storey,
                    z_min=b.z_min,
                    z_max=b.z_max,
                    nearest_element=nearest_tag,
                    vertical_gap_mm=gap_mm,
                    xy_distance_m=xy_dist,
                    hint=hint,
                    message=(
                        f"Floating {b.ifc_class} '{b.tag}' (z=[{b.z_min:.3f}, {b.z_max:.3f}]) "
                        f"has no load path to ground/anchors."
                    ),
                )
            )

    warnings: List[PhysicsDiagnostic] = []
    if check_overhang:
        warnings.extend(_check_large_overhangs(bodies, supporters_map, anchored_tags))
    if check_viewer_parity:
        warnings.extend(_check_viewer_parity(resolved, bodies, tol=tol))

    return PhysicsReport(
        valid=len(floating_diags) == 0,
        manifest_path=manifest_path_str,
        ground_z=resolved_ground_z,
        tol=tol,
        allow_lateral=allow_lateral,
        anchors_selectors=anchor_selectors,
        total_elements=len(bodies),
        anchored_elements=sorted(anchored_tags),
        supported_elements=sorted(visited),
        floating_elements=floating_diags,
        warnings=warnings,
        support_edges=support_edges,
    )
