"""Declarative radial and orthogonal grid framing generator for slabs and roofs."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple


Point2D = Tuple[float, float]


def _polygon_area_centroid(pts: Sequence[Point2D]) -> Tuple[float, Point2D]:
    """Return signed area and centroid of a 2D polygon."""
    if len(pts) < 3:
        return 0.0, (0.0, 0.0)
    area = 0.0
    cx = 0.0
    cy = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area *= 0.5
    if abs(area) < 1e-9:
        avg_x = sum(p[0] for p in pts) / n
        avg_y = sum(p[1] for p in pts) / n
        return 0.0, (avg_x, avg_y)
    return area, (cx / (6.0 * area), cy / (6.0 * area))


def _clip_line_to_polygon(
    pts: Sequence[Point2D],
    axis: str,
    coord: float,
) -> List[Tuple[float, float]]:
    """Return sorted [start, end] intervals where an axis-aligned line intersects a polygon."""
    intersections: List[float] = []
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if axis == "x":
            # Horizontal line y = coord
            if (y1 <= coord < y2) or (y2 <= coord < y1):
                t = (coord - y1) / (y2 - y1)
                intersections.append(x1 + t * (x2 - x1))
        else:
            # Vertical line x = coord
            if (x1 <= coord < x2) or (x2 <= coord < x1):
                t = (coord - x1) / (x2 - x1)
                intersections.append(y1 + t * (y2 - y1))
    intersections.sort()
    intervals: List[Tuple[float, float]] = []
    for i in range(0, len(intersections) - 1, 2):
        a, b = intersections[i], intersections[i + 1]
        if b - a > 1e-4:
            intervals.append((a, b))
    return intervals


def _subtract_intervals(
    outer: List[Tuple[float, float]],
    holes: List[Tuple[float, float]],
) -> List[Tuple[float, float]]:
    """Subtract hole intervals from outer intervals."""
    result = list(outer)
    for ha, hb in holes:
        next_res: List[Tuple[float, float]] = []
        for oa, ob in result:
            if hb <= oa or ha >= ob:
                next_res.append((oa, ob))
            else:
                if ha > oa + 1e-4:
                    next_res.append((oa, ha))
                if hb < ob - 1e-4:
                    next_res.append((hb, ob))
        result = next_res
    return result


def extract_slab_circle_params(slab: Dict[str, Any]) -> Dict[str, Any]:
    """Infer center, outer radius, inner void radius, storey, and z_top from an IfcSlab dict."""
    placement = slab.get("placement") or {}
    boundary = placement.get("boundary") or []
    pts: List[Point2D] = [(float(p[0]), float(p[1])) for p in boundary if isinstance(p, (list, tuple)) and len(p) >= 2]
    _, center = _polygon_area_centroid(pts)
    r_outer = max((math.hypot(x - center[0], y - center[1]) for x, y in pts), default=0.0)

    r_inner = 0.0
    voids = placement.get("voids") or []
    if voids:
        vpts = [(float(p[0]), float(p[1])) for p in voids[0] if isinstance(p, (list, tuple)) and len(p) >= 2]
        if vpts:
            r_inner = sum(math.hypot(x - center[0], y - center[1]) for x, y in vpts) / len(vpts)

    return {
        "center": center,
        "r_outer": round(r_outer, 4),
        "r_inner": round(r_inner, 4),
        "storey": placement.get("storey", "L1"),
        "offset_z": float(placement.get("offset_z") or 0.0),
        "thickness": float(slab.get("thickness") or 0.1),
        "boundary": pts,
        "voids": [[(float(p[0]), float(p[1])) for p in v] for v in voids],
    }


def _make_beam(
    tag: str,
    material: str,
    width: float,
    depth: float,
    p1: Point2D,
    p2: Point2D,
    storey: str,
    offset_z: float,
    layer: str,
) -> Dict[str, Any]:
    return {
        "class": "IfcBeam",
        "tag": tag,
        "material": material,
        "structural": False,
        "profile": {
            "shape": "BOX",
            "width": round(width, 4),
            "depth": round(depth, 4),
        },
        "layer": layer,
        "placement": {
            "storey": storey,
            "from_pos": [round(p1[0], 4), round(p1[1], 4)],
            "to_pos": [round(p2[0], 4), round(p2[1], 4)],
            "offset_z": round(offset_z, 4),
            "to_offset_z": round(offset_z, 4),
        },
    }


def generate_radial_slab_framing(
    *,
    tag_prefix: str,
    material: str,
    storey: str,
    offset_z: float,
    r_outer: float,
    r_inner: float = 0.0,
    center: Point2D = (0.0, 0.0),
    angles_deg: Optional[Sequence[float]] = None,
    ring_radii: Optional[Sequence[float]] = None,
    width: float = 0.05,
    depth: float = 0.10,
    layer: str = "structure/framing",
) -> List[Dict[str, Any]]:
    """Generate radial spokes and concentric ring beams for a circular/annular slab."""
    cx, cy = center
    if not angles_deg:
        angles_deg = [i * 22.5 for i in range(16)]
    sorted_angles = sorted(float(a) % 360.0 for a in angles_deg)

    # Keep inner ring chord & spokes clear of inner void, and outer ring clear of outer edge
    max_dtheta = max(
        ((sorted_angles[(i + 1) % len(sorted_angles)] - sorted_angles[i]) % 360.0) or 360.0
        for i in range(len(sorted_angles))
    )
    cos_half = max(0.5, math.cos(0.5 * math.radians(max_dtheta)))
    if r_inner > 0.05:
        r_start = round((r_inner + 0.5 * width) / cos_half + 0.02, 4)
    else:
        r_start = min(0.30, r_outer * 0.15)
    r_end = round(r_outer - width, 4)

    if ring_radii is None:
        rings = [r_start]
        step = 1.25
        cur = r_start + step
        while cur < r_end - 0.35:
            rings.append(round(cur, 4))
            cur += step
        rings.append(r_end)
    else:
        rings = [
            round(max(r_start, min(r_end, float(r))), 4)
            for r in ring_radii
            if r_inner - 1e-4 <= float(r) <= r_outer + 1e-4
        ]
        # Deduplicate while preserving order
        rings = list(dict.fromkeys(rings))

    def pt(r: float, deg: float) -> Point2D:
        rad = math.radians(deg)
        return (cx + r * math.cos(rad), cy + r * math.sin(rad))

    elements: List[Dict[str, Any]] = []

    # 1. Radial spokes
    for idx, deg in enumerate(sorted_angles):
        p1 = pt(r_start, deg)
        p2 = pt(r_end, deg)
        elements.append(
            _make_beam(
                tag=f"{tag_prefix}-SPK-{idx + 1:02d}",
                material=material,
                width=width,
                depth=depth,
                p1=p1,
                p2=p2,
                storey=storey,
                offset_z=offset_z,
                layer=f"{layer}/spokes",
            )
        )

    # 2. Concentric rings (segmented spoke-to-spoke with miter extension)
    n_ang = len(sorted_angles)
    for r_idx, r_val in enumerate(rings):
        for i in range(n_ang):
            d1 = sorted_angles[i]
            d2 = sorted_angles[(i + 1) % n_ang]
            if d2 <= d1:
                d2 += 360.0
            dtheta = math.radians(d2 - d1)
            miter_ext = 0.5 * width * math.tan(0.5 * dtheta) if dtheta < math.pi * 0.9 else 0.0
            p1 = pt(r_val, d1)
            p2 = pt(r_val, d2)
            vx, vy = p2[0] - p1[0], p2[1] - p1[1]
            vlen = math.hypot(vx, vy)
            if vlen > 1e-6 and miter_ext > 0.0:
                ux, uy = vx / vlen, vy / vlen
                p1 = (p1[0] - ux * miter_ext, p1[1] - uy * miter_ext)
                p2 = (p2[0] + ux * miter_ext, p2[1] + uy * miter_ext)
            elements.append(
                _make_beam(
                    tag=f"{tag_prefix}-RNG{r_idx + 1}-{i + 1:02d}",
                    material=material,
                    width=width,
                    depth=depth,
                    p1=p1,
                    p2=p2,
                    storey=storey,
                    offset_z=offset_z,
                    layer=f"{layer}/rings",
                )
            )

    return elements


def generate_grid_slab_framing(
    *,
    tag_prefix: str,
    material: str,
    storey: str,
    offset_z: float,
    boundary: Sequence[Point2D],
    voids: Optional[Sequence[Sequence[Point2D]]] = None,
    spacing_x: float = 0.60,
    spacing_y: float = 0.60,
    width: float = 0.05,
    depth: float = 0.10,
    layer: str = "structure/framing",
) -> List[Dict[str, Any]]:
    """Generate an orthogonal X/Y grid mesh of joists clipped to a polygon boundary."""
    if len(boundary) < 3:
        return []

    xs = [p[0] for p in boundary]
    ys = [p[1] for p in boundary]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    void_list = list(voids or [])

    elements: List[Dict[str, Any]] = []

    # X-running joists (along Y steps)
    y_start = math.ceil(min_y / spacing_y) * spacing_y
    y_cur = y_start
    row_idx = 0
    while y_cur <= max_y - 1e-4:
        segs = _clip_line_to_polygon(boundary, "x", y_cur)
        for v in void_list:
            segs = _subtract_intervals(segs, _clip_line_to_polygon(v, "x", y_cur))
        for s_idx, (x0, x1) in enumerate(segs):
            if x1 - x0 >= 0.15:
                row_idx += 1
                elements.append(
                    _make_beam(
                        tag=f"{tag_prefix}-GX-{row_idx:03d}",
                        material=material,
                        width=width,
                        depth=depth,
                        p1=(x0, y_cur),
                        p2=(x1, y_cur),
                        storey=storey,
                        offset_z=offset_z,
                        layer=f"{layer}/grid-x",
                    )
                )
        y_cur += spacing_y

    # Y-running joists (along X steps)
    x_start = math.ceil(min_x / spacing_x) * spacing_x
    x_cur = x_start
    col_idx = 0
    while x_cur <= max_x - 1e-4:
        segs = _clip_line_to_polygon(boundary, "y", x_cur)
        for v in void_list:
            segs = _subtract_intervals(segs, _clip_line_to_polygon(v, "y", x_cur))
        for s_idx, (y0, y1) in enumerate(segs):
            if y1 - y0 >= 0.15:
                col_idx += 1
                elements.append(
                    _make_beam(
                        tag=f"{tag_prefix}-GY-{col_idx:03d}",
                        material=material,
                        width=width,
                        depth=depth,
                        p1=(x_cur, y0),
                        p2=(x_cur, y1),
                        storey=storey,
                        offset_z=offset_z,
                        layer=f"{layer}/grid-y",
                    )
                )
        x_cur += spacing_x

    return elements


def apply_framing_to_manifest(
    data: Dict[str, Any],
    *,
    target: str = "both",
    floor_mode: str = "radial",
    roof_mode: str = "radial",
    floor_tag: str = "SPACE-1-FLOOR",
    roof_tag: str = "SPACE-3-ROOF",
    material_id: str = "TIMBER_FRAMING_50X100",
    spacing: float = 0.60,
    width: float = 0.05,
    depth: float = 0.10,
) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """Add radial/grid framing to a parsed .debim manifest dictionary and return (data, counts)."""
    materials = data.setdefault("materials", [])
    if not any(m.get("id") == material_id for m in materials):
        materials.append({
            "id": material_id,
            "name": "โครงไม้โครงสร้าง 2\"x4\" (50x100 มม.)",
            "category": "Wood",
        })

    radial_grid = (data.get("grids") or {}).get("radial") or {}
    raw_thetas = radial_grid.get("axes_theta") or {}
    # Filter to main 22.5-deg axes if sub-axes exist, or use all sorted angles
    main_angles = [
        float(v) for k, v in raw_thetas.items()
        if not k.endswith("A")
    ] or [i * 22.5 for i in range(16)]
    raw_radii = radial_grid.get("axes_r") or {}

    elements = data.setdefault("elements", [])
    prefixes_to_replace: List[str] = []
    if target in ("roof", "both"):
        prefixes_to_replace.append("RF-FRM-")
    if target in ("floor", "both"):
        prefixes_to_replace.append("FL-FRM-")

    elements[:] = [
        el for el in elements
        if not any(str(el.get("tag", "")).startswith(p) for p in prefixes_to_replace)
    ]

    counts = {"roof": 0, "floor": 0}

    if target in ("roof", "both"):
        roof_slab = next((el for el in elements if el.get("tag") == roof_tag), None)
        if roof_slab is not None:
            params = extract_slab_circle_params(roof_slab)
            if roof_mode == "grid":
                generated = generate_grid_slab_framing(
                    tag_prefix="RF-FRM",
                    material=material_id,
                    storey=params["storey"],
                    offset_z=params["offset_z"],
                    boundary=params["boundary"],
                    voids=params["voids"],
                    spacing_x=spacing,
                    spacing_y=spacing,
                    width=width,
                    depth=depth,
                    layer="structure/roof-framing",
                )
            else:
                r1 = float(raw_radii.get("R1", 3.6))
                r_mid = round(0.5 * (r1 + params["r_outer"]), 4)
                rings = [params["r_inner"], r1, r_mid, round(params["r_outer"] - 0.5 * width, 4)]
                generated = generate_radial_slab_framing(
                    tag_prefix="RF-FRM",
                    material=material_id,
                    storey=params["storey"],
                    offset_z=params["offset_z"],
                    r_outer=params["r_outer"],
                    r_inner=params["r_inner"],
                    center=params["center"],
                    angles_deg=main_angles,
                    ring_radii=rings,
                    width=width,
                    depth=depth,
                    layer="structure/roof-framing",
                )
            elements.extend(generated)
            counts["roof"] = len(generated)

    if target in ("floor", "both"):
        floor_slab = next((el for el in elements if el.get("tag") == floor_tag), None)
        if floor_slab is not None:
            params = extract_slab_circle_params(floor_slab)
            if floor_mode == "grid":
                generated = generate_grid_slab_framing(
                    tag_prefix="FL-FRM",
                    material=material_id,
                    storey=params["storey"],
                    offset_z=params["offset_z"],
                    boundary=params["boundary"],
                    voids=params["voids"],
                    spacing_x=spacing,
                    spacing_y=spacing,
                    width=width,
                    depth=depth,
                    layer="structure/floor-framing",
                )
            else:
                r1 = float(raw_radii.get("R1", 3.6))
                rings = [0.60, 2.40, r1, round(0.5 * (r1 + params["r_outer"]), 4), round(params["r_outer"] - 0.5 * width, 4)]
                generated = generate_radial_slab_framing(
                    tag_prefix="FL-FRM",
                    material=material_id,
                    storey=params["storey"],
                    offset_z=params["offset_z"],
                    r_outer=params["r_outer"],
                    r_inner=0.0,
                    center=params["center"],
                    angles_deg=main_angles,
                    ring_radii=rings,
                    width=width,
                    depth=depth,
                    layer="structure/floor-framing",
                )
            elements.extend(generated)
            counts["floor"] = len(generated)

    return data, counts
