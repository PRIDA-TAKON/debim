"""
Space-Box-First Architectural Generator (debim space-to-walls).

Converts settled multi-storey IfcSpace boxes (from Storey -> Function+Size ->
Function Diagram -> Space Boxes) into deduplicated exterior/interior IfcWalls
(using direct from_pos/to_pos without requiring column grids), IfcDoors from
Function Diagram connections (must_connect), and optional IfcStairs.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml


@dataclass
class AtomicSpaceWallSegment:
    p1: Tuple[float, float]
    p2: Tuple[float, float]
    covering_spaces: Set[str]
    storey: str
    length: float

    @property
    def is_shared(self) -> bool:
        return len(self.covering_spaces) >= 2


@dataclass
class SpaceToWallsReport:
    storeys_processed: List[str] = field(default_factory=list)
    spaces_processed: int = 0
    walls_created: int = 0
    exterior_walls: int = 0
    interior_walls: int = 0
    walls_skipped_existing: int = 0
    doors_created: int = 0
    stairs_created: int = 0
    warnings: List[str] = field(default_factory=list)


def _extract_space_polygon(
    space: Dict[str, Any],
    grids: Optional[Dict[str, Any]] = None,
) -> Optional[List[Tuple[float, float]]]:
    """Extract 2D polygon vertices [(x, y), ...] from an IfcSpace dict."""
    placement = space.get("placement") or {}
    if not isinstance(placement, dict):
        return None

    pts = placement.get("boundary_points")
    if isinstance(pts, list) and len(pts) >= 3:
        poly = [(float(p[0]), float(p[1])) for p in pts]
        if len(poly) > 3 and math.isclose(poly[0][0], poly[-1][0], abs_tol=1e-4) and math.isclose(
            poly[0][1], poly[-1][1], abs_tol=1e-4
        ):
            poly.pop()
        return poly if len(poly) >= 3 else None

    origin = placement.get("origin") or space.get("origin")
    dims = placement.get("dimensions") or space.get("dimensions")
    if isinstance(origin, (list, tuple)) and isinstance(dims, (list, tuple)) and len(origin) >= 2 and len(dims) >= 2:
        x0, y0 = float(origin[0]), float(origin[1])
        w, d = float(dims[0]), float(dims[1])
        return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)]

    boundary = placement.get("boundary")
    if isinstance(boundary, list) and len(boundary) >= 3 and isinstance(grids, dict):
        axes_x = grids.get("axes_x") or {}
        axes_y = grids.get("axes_y") or {}
        poly = []
        for pt in boundary:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                gx, gy = str(pt[0]), str(pt[1])
                if gx in axes_x and gy in axes_y:
                    poly.append((float(axes_x[gx]), float(axes_y[gy])))
        if len(poly) >= 3:
            return poly

    return None


def _extract_must_connect_pairs(
    spaces: List[Dict[str, Any]],
) -> Tuple[Set[Tuple[str, str]], List[Tuple[str, str]]]:
    """
    Collect undirected (tag_a, tag_b) pairs and directed (src, dst) edges
    from must_connect / adjacencies.
    """
    pairs: Set[Tuple[str, str]] = set()
    directed: List[Tuple[str, str]] = []
    for sp in spaces:
        tag = sp.get("tag")
        if not tag:
            continue
        targets: List[str] = []
        if isinstance(sp.get("must_connect"), list):
            targets.extend(str(t) for t in sp["must_connect"])
        adj = sp.get("adjacencies")
        if isinstance(adj, dict) and isinstance(adj.get("must_connect"), list):
            targets.extend(str(t) for t in adj["must_connect"])
        dspec = sp.get("design_spec")
        if isinstance(dspec, dict):
            d_adj = dspec.get("adjacencies")
            if isinstance(d_adj, dict) and isinstance(d_adj.get("must_connect"), list):
                targets.extend(str(t) for t in d_adj["must_connect"])
        for t in targets:
            if t != tag:
                pairs.add(tuple(sorted((tag, t))))
                directed.append((tag, t))
    return pairs, directed


def _polygon_area_and_centroid(poly: List[Tuple[float, float]]) -> Tuple[float, Tuple[float, float]]:
    """Compute unsigned polygon area (shoelace) and vertex centroid."""
    n = len(poly)
    area2 = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        area2 += x1 * y2 - x2 * y1
    cx = sum(p[0] for p in poly) / n
    cy = sum(p[1] for p in poly) / n
    return abs(area2) * 0.5, (cx, cy)


def _compute_door_flipped(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    target_poly: List[Tuple[float, float]],
) -> bool:
    """
    Determine IfcDoor.flipped so the door swings toward target_poly's interior.
    Wall vector p1->p2 has LEFT normal (-uy, ux) as unflipped (+local Y).
    """
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return False
    nx, ny = -dy / length, dx / length
    mid_x = 0.5 * (p1[0] + p2[0])
    mid_y = 0.5 * (p1[1] + p2[1])
    _, (cx, cy) = _polygon_area_and_centroid(target_poly)
    dot = (cx - mid_x) * nx + (cy - mid_y) * ny
    return dot < 0.0


def _split_collinear_edges_for_storey(
    space_polys: Dict[str, List[Tuple[float, float]]],
    storey_id: str,
    min_length: float = 0.05,
) -> List[AtomicSpaceWallSegment]:
    """
    Split all polygon edges on a storey into maximal non-overlapping atomic
    segments, tracking which spaces lie on each segment.
    Works for axis-aligned and arbitrary angled 2D polygons.
    """
    # line_key -> (nx, ny, d, ux, uy, list of (t_start, t_end, space_tag))
    groups: Dict[Tuple[float, float, float], Dict[str, Any]] = {}

    for sp_tag, poly in space_polys.items():
        n = len(poly)
        for i in range(n):
            p1 = poly[i]
            p2 = poly[(i + 1) % n]
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            length = math.hypot(dx, dy)
            if length < 1e-4:
                continue

            ux = dx / length
            uy = dy / length
            # Canonical direction: ux > 0, or ux == 0 and uy > 0
            if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
                ux, uy = -ux, -uy

            nx, ny = -uy, ux
            d = nx * p1[0] + ny * p1[1]

            key = (round(nx, 4), round(ny, 4), round(d, 4))
            if key not in groups:
                groups[key] = {
                    "nx": nx,
                    "ny": ny,
                    "d": d,
                    "ux": ux,
                    "uy": uy,
                    "intervals": [],
                }
            t1 = ux * p1[0] + uy * p1[1]
            t2 = ux * p2[0] + uy * p2[1]
            groups[key]["intervals"].append((min(t1, t2), max(t1, t2), sp_tag))

    segments: List[AtomicSpaceWallSegment] = []
    # Sort line groups deterministically
    for key in sorted(groups.keys()):
        g = groups[key]
        nx, ny, d = g["nx"], g["ny"], g["d"]
        ux, uy = g["ux"], g["uy"]
        intervals = g["intervals"]

        raw_ts: List[float] = []
        for t0, t1, _ in intervals:
            raw_ts.append(t0)
            raw_ts.append(t1)
        raw_ts.sort()

        unique_ts: List[float] = []
        for t in raw_ts:
            if not unique_ts or abs(t - unique_ts[-1]) > 1e-4:
                unique_ts.append(t)

        for i in range(len(unique_ts) - 1):
            ta = unique_ts[i]
            tb = unique_ts[i + 1]
            seg_len = tb - ta
            if seg_len < min_length:
                continue

            t_mid = 0.5 * (ta + tb)
            covering: Set[str] = set()
            for s0, s1, sp_tag in intervals:
                if s0 - 1e-4 <= t_mid <= s1 + 1e-4:
                    covering.add(sp_tag)

            if covering:
                p_start = (round(nx * d + ux * ta, 4), round(ny * d + uy * ta, 4))
                p_end = (round(nx * d + ux * tb, 4), round(ny * d + uy * tb, 4))
                segments.append(
                    AtomicSpaceWallSegment(
                        p1=p_start,
                        p2=p_end,
                        covering_spaces=covering,
                        storey=storey_id,
                        length=round(seg_len, 4),
                    )
                )

    return segments


def _existing_wall_keys(elements: List[Dict[str, Any]]) -> Set[Tuple[str, Tuple[float, float], Tuple[float, float]]]:
    """Collect normalized undirected endpoints of existing IfcWall elements per storey."""
    keys: Set[Tuple[str, Tuple[float, float], Tuple[float, float]]] = set()
    for el in elements:
        if not isinstance(el, dict) or el.get("class") != "IfcWall":
            continue
        pl = el.get("placement") or {}
        st = str(pl.get("storey") or "")
        fp = pl.get("from_pos")
        tp = pl.get("to_pos")
        if isinstance(fp, (list, tuple)) and isinstance(tp, (list, tuple)) and len(fp) >= 2 and len(tp) >= 2:
            a = (round(float(fp[0]), 2), round(float(fp[1]), 2))
            b = (round(float(tp[0]), 2), round(float(tp[1]), 2))
            p_lo, p_hi = (a, b) if a <= b else (b, a)
            keys.add((st, p_lo, p_hi))
    return keys


def _is_stair_space(sp: Dict[str, Any]) -> bool:
    st = str(sp.get("space_type") or "").upper()
    tag = str(sp.get("tag") or "").upper()
    name = str(sp.get("name") or "")
    return st == "STAIR" or "STAIR" in tag or "STAIR" in name.upper() or "บันได" in name


def _ensure_materials(
    materials: List[Dict[str, Any]],
    required_ids: Set[str],
) -> List[Dict[str, Any]]:
    existing_ids = {m.get("id") for m in materials if isinstance(m, dict) and m.get("id")}
    defaults = {
        "WALL_EXT_BRICK": {
            "id": "WALL_EXT_BRICK",
            "name": "Exterior Masonry Wall 15cm (Plastered)",
            "category": "masonry",
            "unit_cost_ref": "MAT-WALL-EXT",
        },
        "WALL_INT_BLOCK": {
            "id": "WALL_INT_BLOCK",
            "name": "Interior AAC Block Wall 10cm (Plastered)",
            "category": "masonry",
            "unit_cost_ref": "MAT-WALL-INT",
        },
        "WOOD_DOOR": {
            "id": "WOOD_DOOR",
            "name": "Solid Timber Door Leaf & Frame",
            "category": "wood",
            "unit_cost_ref": "MAT-DOOR-WOOD",
        },
        "CONC_STR_240": {
            "id": "CONC_STR_240",
            "name": "Structural Concrete 240 ksc",
            "category": "concrete",
            "unit_cost_ref": "MAT-CONC-STR-240",
        },
    }
    out = list(materials)
    for mid in sorted(required_ids):
        if mid not in existing_ids and mid in defaults:
            out.append(defaults[mid])
            existing_ids.add(mid)
    return out


def generate_walls_from_spaces(
    manifest_or_dict: Any,
    *,
    ext_thickness: float = 0.15,
    int_thickness: float = 0.10,
    ext_material: str = "WALL_EXT_BRICK",
    int_material: str = "WALL_INT_BLOCK",
    door_material: str = "WOOD_DOOR",
    door_width: float = 0.90,
    door_height: float = 2.00,
    auto_doors: bool = False,
    with_stairs: bool = False,
) -> Tuple[Dict[str, Any], SpaceToWallsReport]:
    """
    Generate deduplicated IfcWalls (via from_pos/to_pos), IfcDoors (from
    must_connect or auto_doors), and optional IfcStairs from settled IfcSpace
    boxes without requiring column grids.
    """
    if isinstance(manifest_or_dict, (str, Path)):
        with open(manifest_or_dict, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    elif isinstance(manifest_or_dict, dict):
        data = copy.deepcopy(manifest_or_dict)
    else:
        data = manifest_or_dict.model_dump(by_alias=True, exclude_none=True)

    report = SpaceToWallsReport()

    spatial = data.get("spatial_structure") or {}
    storeys = spatial.get("storeys") or []
    if not storeys:
        storeys = [{"id": "STOREY-1", "name": "Ground Floor", "elevation": 0.0, "height": 3.0}]
        data["spatial_structure"] = {"storeys": storeys}

    storey_order: List[str] = [str(s["id"]) for s in storeys if isinstance(s, dict) and s.get("id")]
    storey_heights: Dict[str, float] = {
        str(s["id"]): float(s.get("height") or 3.0) for s in storeys if isinstance(s, dict) and s.get("id")
    }
    default_storey = storey_order[0]

    elements: List[Dict[str, Any]] = list(data.get("elements") or [])
    grids = data.get("grids")

    # Collect IfcSpace elements
    spaces: List[Dict[str, Any]] = [
        el for el in elements if isinstance(el, dict) and el.get("class") == "IfcSpace"
    ]
    if not spaces and isinstance(data.get("spaces"), list):
        for sp in data["spaces"]:
            if isinstance(sp, dict):
                sp_copy = dict(sp)
                sp_copy.setdefault("class", "IfcSpace")
                spaces.append(sp_copy)

    if not spaces:
        raise ValueError("No IfcSpace elements found in manifest.")

    must_connect_pairs, directed_must_connect = _extract_must_connect_pairs(spaces)
    directed_set = set(directed_must_connect)
    existing_walls = _existing_wall_keys(elements)

    # Group resolved space polygons by storey
    by_storey: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    space_meta: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for sp in spaces:
        tag = str(sp.get("tag") or f"SP-{len(space_meta)+1}")
        pl = sp.get("placement") or {}
        st_id = str(pl.get("storey") or default_storey)
        poly = _extract_space_polygon(sp, grids=grids)
        if poly is None:
            continue
        if isinstance(pl, dict) and not pl.get("boundary_points") and not pl.get("boundary"):
            pl["boundary_points"] = [[round(p[0], 4), round(p[1], 4)] for p in poly]
        by_storey.setdefault(st_id, {})[tag] = poly
        space_meta[(st_id, tag)] = sp
        report.spaces_processed += 1

    if report.spaces_processed == 0:
        raise ValueError(
            "Found IfcSpace elements, but none had resolvable boundary_points, origin+dimensions, or grid boundary."
        )

    referenced_materials: Set[str] = set()
    new_elements: List[Dict[str, Any]] = []
    door_counter = 1
    connected_placed: Set[Tuple[str, Tuple[str, str]]] = set()

    # Preserve storey order from spatial_structure
    ordered_storey_ids = [s for s in storey_order if s in by_storey] + [
        s for s in by_storey.keys() if s not in storey_order
    ]

    for st_id in ordered_storey_ids:
        report.storeys_processed.append(st_id)
        st_height = storey_heights.get(st_id, 3.0)
        segments = _split_collinear_edges_for_storey(by_storey[st_id], st_id)
        wall_idx = 1
        storey_wall_records: List[Tuple[AtomicSpaceWallSegment, Dict[str, Any]]] = []

        for seg in segments:
            a = (round(seg.p1[0], 2), round(seg.p1[1], 2))
            b = (round(seg.p2[0], 2), round(seg.p2[1], 2))
            p_lo, p_hi = (a, b) if a <= b else (b, a)
            if (st_id, p_lo, p_hi) in existing_walls:
                report.walls_skipped_existing += 1
                continue

            is_shared = seg.is_shared
            thickness = int_thickness if is_shared else ext_thickness
            mat = int_material if is_shared else ext_material
            referenced_materials.add(mat)

            wall_tag = f"W-{st_id}-{wall_idx:03d}"
            wall_idx += 1

            wall_dict: Dict[str, Any] = {
                "class": "IfcWall",
                "tag": wall_tag,
                "material": mat,
                "thickness": thickness,
                "height": st_height,
                "placement": {
                    "from_pos": [seg.p1[0], seg.p1[1], 0.0],
                    "to_pos": [seg.p2[0], seg.p2[1], 0.0],
                    "storey": st_id,
                },
            }

            new_elements.append(wall_dict)
            storey_wall_records.append((seg, wall_dict))
            report.walls_created += 1
            if is_shared:
                report.interior_walls += 1
            else:
                report.exterior_walls += 1

        # Group shared wall candidates by space pair, then pick the LONGEST shared segment per pair
        pair_candidates: Dict[Tuple[str, str], List[Tuple[AtomicSpaceWallSegment, Dict[str, Any]]]] = {}
        for seg, wall_dict in storey_wall_records:
            if seg.is_shared and len(seg.covering_spaces) == 2:
                pair = tuple(sorted(seg.covering_spaces))
                should_door = (pair in must_connect_pairs) or (
                    auto_doors and seg.length >= door_width + 0.20
                )
                if should_door:
                    pair_candidates.setdefault(pair, []).append((seg, wall_dict))

        for pair in sorted(pair_candidates.keys()):
            if (st_id, pair) in connected_placed:
                continue
            # Pick the longest shared wall segment (handles L-shaped / multi-edge adjacency)
            best_seg, best_wall = max(pair_candidates[pair], key=lambda item: item[0].length)
            if best_seg.length < 0.85:
                if pair in must_connect_pairs:
                    report.warnings.append(
                        f"[{st_id}] Shared wall between '{pair[0]}' and '{pair[1]}' is too short ({best_seg.length:.2f}m < 0.85m) for a door."
                    )
                continue

            actual_w = min(door_width, round(best_seg.length - 0.15, 2))
            if actual_w < 0.70:
                continue

            # Determine target room for door swing orientation (flipped)
            sp_a, sp_b = pair
            a_to_b = (sp_a, sp_b) in directed_set
            b_to_a = (sp_b, sp_a) in directed_set
            if a_to_b and not b_to_a:
                target_tag = sp_b
            elif b_to_a and not a_to_b:
                target_tag = sp_a
            else:
                # Default: swing into the smaller room
                area_a, _ = _polygon_area_and_centroid(by_storey[st_id][sp_a])
                area_b, _ = _polygon_area_and_centroid(by_storey[st_id][sp_b])
                target_tag = sp_a if area_a <= area_b else sp_b

            flipped = _compute_door_flipped(best_seg.p1, best_seg.p2, by_storey[st_id][target_tag])

            referenced_materials.add(door_material)
            door_dict = {
                "class": "IfcDoor",
                "tag": f"D-{st_id}-{door_counter:02d}",
                "material": door_material,
                "dimensions": {
                    "width": actual_w,
                    "height": min(door_height, round(st_height - 0.10, 2)),
                },
                "offset_distance": round(best_seg.length / 2.0, 3),
                "sill_height": 0.0,
                "flipped": flipped,
                "host_wall": best_wall["tag"],
            }
            best_wall["children"] = [door_dict]
            door_counter += 1
            report.doors_created += 1
            connected_placed.add((st_id, pair))

        # Warn if any must_connect pair on this storey has no shared wall
        storey_spaces = set(by_storey[st_id].keys())
        for pair in sorted(must_connect_pairs):
            if pair[0] in storey_spaces and pair[1] in storey_spaces:
                if (st_id, pair) not in connected_placed and pair not in pair_candidates:
                    report.warnings.append(
                        f"[{st_id}] must_connect '{pair[0]}' <-> '{pair[1]}' has no shared wall — spaces do not touch."
                    )

    # Optional: detect stair spaces & emit IfcStair connecting consecutive storeys
    if with_stairs and len(storey_order) >= 2:
        existing_stair_spans = {
            (
                str((el.get("placement") or {}).get("from_storey") or ""),
                str((el.get("placement") or {}).get("to_storey") or ""),
            )
            for el in elements
            if isinstance(el, dict) and el.get("class") == "IfcStair"
        }
        stair_idx = 1
        for idx in range(len(storey_order) - 1):
            from_st = storey_order[idx]
            to_st = storey_order[idx + 1]
            if (from_st, to_st) in existing_stair_spans:
                continue
            polys = by_storey.get(from_st) or {}
            for sp_tag, poly in polys.items():
                sp = space_meta.get((from_st, sp_tag), {})
                if _is_stair_space(sp):
                    xs = [p[0] for p in poly]
                    ys = [p[1] for p in poly]
                    referenced_materials.add("CONC_STR_240")
                    new_elements.append(
                        {
                            "class": "IfcStair",
                            "tag": f"STAIR-{from_st}-{stair_idx:02d}",
                            "material": "CONC_STR_240",
                            "stair_type": "DOG_LEG",
                            "width": 1.00,
                            "placement": {
                                "position": [round(min(xs), 4), round(min(ys), 4), 0.0],
                                "from_storey": from_st,
                                "to_storey": to_st,
                                "orientation": "+Y",
                            },
                        }
                    )
                    stair_idx += 1
                    report.stairs_created += 1
                    break

    data["elements"] = elements + new_elements
    data["materials"] = _ensure_materials(list(data.get("materials") or []), referenced_materials)
    if not data.get("grids"):
        data["grids"] = {"axes_x": {}, "axes_y": {}}

    return data, report
