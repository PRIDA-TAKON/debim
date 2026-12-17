"""
Reverse Function-Diagram Extractor & Comparator (debim function-diagram).

Inspects a .debim/.yaml model to detect how humans can actually move between
IfcSpace rooms:
  1. DOOR  — IfcDoor (width >= min_opening) on a wall separating two spaces (or EXTERIOR)
  2. OPEN  — Shared boundary between two spaces with no wall blocking it (>= min_opening)
  3. STAIR — IfcStair / IfcStairFlight connecting spaces across storeys

Compares the reconstructed actual Function Diagram against the designed
must_connect / must_not_connect specs and flags anomalies:
  - MISSING_CONNECTION   (must_connect not satisfied)
  - FORBIDDEN_CONNECTION (must_not_connect violated)
  - ISOLATED_SPACE       (space has no passable entry at all)
  - EXTRA_CONNECTION     (actual connection not listed in must_connect)
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml

from debim.space_to_walls import (
    _extract_must_connect_pairs,
    _extract_space_polygon,
    _split_collinear_edges_for_storey,
)


@dataclass
class ConnectionEdge:
    space_a: str
    space_b: str
    kind: str  # "DOOR" | "OPEN" | "STAIR"
    storey: str
    width: float
    via: str  # door tag, "open-boundary", or stair tag


@dataclass
class DiagramIssue:
    code: str  # MISSING_CONNECTION | FORBIDDEN_CONNECTION | ISOLATED_SPACE | UNREACHABLE_FROM_ENTRY | EXTRA_CONNECTION
    severity: str  # ERROR | WARNING | INFO
    spaces: Tuple[str, ...]
    message: str


@dataclass
class FunctionDiagramReport:
    spaces: List[str] = field(default_factory=list)
    edges: List[ConnectionEdge] = field(default_factory=list)
    designed_must_connect: List[Tuple[str, str]] = field(default_factory=list)
    designed_must_not_connect: List[Tuple[str, str]] = field(default_factory=list)
    issues: List[DiagramIssue] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "WARNING")

    def to_mermaid(self) -> str:
        lines = ["flowchart LR"]
        seen_edges: Set[Tuple[str, str, str]] = set()
        for e in self.edges:
            a, b = sorted((e.space_a, e.space_b))
            key = (a, b, e.kind)
            if key in seen_edges:
                continue
            seen_edges.add(key)
            if e.kind == "DOOR":
                lines.append(f"    {a} <-->|\"DOOR ({e.via}, {e.width:.2f}m)\"| {b}")
            elif e.kind == "OPEN":
                lines.append(f"    {a} <-.->|\"OPEN ({e.width:.2f}m)\"| {b}")
            else:
                lines.append(f"    {a} <==>|\"STAIR ({e.via})\"| {b}")

        for issue in self.issues:
            if issue.code == "MISSING_CONNECTION" and len(issue.spaces) == 2:
                a, b = issue.spaces
                lines.append(f"    {a} x--x|\"MISSING\"| {b}")
            elif issue.code == "FORBIDDEN_CONNECTION" and len(issue.spaces) == 2:
                a, b = issue.spaces
                lines.append(f"    {a} -.->|\"FORBIDDEN!\"| {b}")
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "spaces": self.spaces,
            "edges": [
                {
                    "space_a": e.space_a,
                    "space_b": e.space_b,
                    "kind": e.kind,
                    "storey": e.storey,
                    "width": e.width,
                    "via": e.via,
                }
                for e in self.edges
            ],
            "designed_must_connect": [list(p) for p in self.designed_must_connect],
            "designed_must_not_connect": [list(p) for p in self.designed_must_not_connect],
            "issues": [
                {
                    "code": i.code,
                    "severity": i.severity,
                    "spaces": list(i.spaces),
                    "message": i.message,
                }
                for i in self.issues
            ],
            "error_count": self.error_count,
            "warning_count": self.warning_count,
        }


def _point_in_polygon(x: float, y: float, poly: List[Tuple[float, float]], tol: float = 0.02) -> bool:
    """Ray-casting point-in-polygon with boundary tolerance."""
    n = len(poly)
    # Check distance to edges first for boundary tolerance
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        len2 = dx * dx + dy * dy
        if len2 > 1e-12:
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / len2))
            px, py = x1 + t * dx, y1 + t * dy
            if math.hypot(x - px, y - py) <= tol:
                return True

    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _extract_must_not_connect_pairs(spaces: List[Dict[str, Any]]) -> Set[Tuple[str, str]]:
    pairs: Set[Tuple[str, str]] = set()
    for sp in spaces:
        tag = sp.get("tag")
        if not tag:
            continue
        targets: List[str] = []
        if isinstance(sp.get("must_not_connect"), list):
            targets.extend(str(t) for t in sp["must_not_connect"])
        adj = sp.get("adjacencies")
        if isinstance(adj, dict) and isinstance(adj.get("must_not_connect"), list):
            targets.extend(str(t) for t in adj["must_not_connect"])
        dspec = sp.get("design_spec")
        if isinstance(dspec, dict):
            d_adj = dspec.get("adjacencies")
            if isinstance(d_adj, dict) and isinstance(d_adj.get("must_not_connect"), list):
                targets.extend(str(t) for t in d_adj["must_not_connect"])
        for t in targets:
            if t != tag:
                pairs.add(tuple(sorted((tag, t))))
    return pairs


def _resolve_wall_endpoints(
    wall: Dict[str, Any],
    grids: Optional[Dict[str, Any]],
) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    pl = wall.get("placement") or {}
    fp = pl.get("from_pos")
    tp = pl.get("to_pos")
    if isinstance(fp, (list, tuple)) and isinstance(tp, (list, tuple)) and len(fp) >= 2 and len(tp) >= 2:
        return (float(fp[0]), float(fp[1])), (float(tp[0]), float(tp[1]))

    fg = pl.get("from_grid")
    tg = pl.get("to_grid")
    if isinstance(fg, (list, tuple)) and isinstance(tg, (list, tuple)) and isinstance(grids, dict):
        ax = grids.get("axes_x") or {}
        ay = grids.get("axes_y") or {}
        if str(fg[0]) in ax and str(fg[1]) in ay and str(tg[0]) in ax and str(tg[1]) in ay:
            return (float(ax[str(fg[0])]), float(ay[str(fg[1])])), (
                float(ax[str(tg[0])]),
                float(ay[str(tg[1])]),
            )
    return None


def analyze_function_diagram(
    manifest_or_dict: Any,
    *,
    min_opening: float = 0.60,
) -> FunctionDiagramReport:
    """
    Reconstruct actual human-passable connectivity (DOOR, OPEN, STAIR) between
    IfcSpaces and compare it against designed must_connect / must_not_connect rules.
    """
    if isinstance(manifest_or_dict, (str, Path)):
        with open(manifest_or_dict, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    elif isinstance(manifest_or_dict, dict):
        data = manifest_or_dict
    else:
        data = manifest_or_dict.model_dump(by_alias=True, exclude_none=True)

    report = FunctionDiagramReport()
    spatial = data.get("spatial_structure") or {}
    storeys = spatial.get("storeys") or []
    default_storey = str(storeys[0]["id"]) if storeys and isinstance(storeys[0], dict) and storeys[0].get("id") else "STOREY-1"
    grids = data.get("grids")
    elements = list(data.get("elements") or [])

    spaces = [el for el in elements if isinstance(el, dict) and el.get("class") == "IfcSpace"]
    if not spaces:
        raise ValueError("No IfcSpace elements found in manifest.")

    must_connect_pairs, _ = _extract_must_connect_pairs(spaces)
    must_not_connect_pairs = _extract_must_not_connect_pairs(spaces)
    report.designed_must_connect = sorted(must_connect_pairs)
    report.designed_must_not_connect = sorted(must_not_connect_pairs)

    by_storey: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    space_storey: Dict[str, str] = {}
    for sp in spaces:
        tag = str(sp.get("tag") or "")
        if not tag:
            continue
        pl = sp.get("placement") or {}
        st_id = str(pl.get("storey") or default_storey)
        poly = _extract_space_polygon(sp, grids=grids)
        if poly is None:
            continue
        by_storey.setdefault(st_id, {})[tag] = poly
        space_storey[tag] = st_id
        report.spaces.append(tag)

    # Collect walls & doors per storey
    walls_by_storey: Dict[str, List[Tuple[Tuple[float, float], Tuple[float, float], Dict[str, Any]]]] = defaultdict(list)
    wall_by_tag: Dict[str, Tuple[str, Tuple[float, float], Tuple[float, float], Dict[str, Any]]] = {}
    top_level_doors: List[Dict[str, Any]] = []

    for el in elements:
        if not isinstance(el, dict):
            continue
        if el.get("class") == "IfcWall":
            pl = el.get("placement") or {}
            st_id = str(pl.get("storey") or default_storey)
            pts = _resolve_wall_endpoints(el, grids)
            if pts is not None:
                p1, p2 = pts
                walls_by_storey[st_id].append((p1, p2, el))
                if el.get("tag"):
                    wall_by_tag[str(el["tag"])] = (st_id, p1, p2, el)
        elif el.get("class") == "IfcDoor":
            top_level_doors.append(el)

    # 1. Detect DOOR connections
    def _process_door(door: Dict[str, Any], st_id: str, p1: Tuple[float, float], p2: Tuple[float, float]):
        dims = door.get("dimensions") or {}
        d_width = float(dims.get("width") or door.get("overall_width") or 0.90)
        if d_width < min_opening:
            return
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length < 1e-4:
            return
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux

        off = door.get("offset_distance")
        dist = float(off) if off is not None else 0.5 * length
        cx = p1[0] + ux * dist
        cy = p1[1] + uy * dist

        # Probe 0.25m on LEFT and RIGHT sides of the wall
        left_pt = (cx + nx * 0.25, cy + ny * 0.25)
        right_pt = (cx - nx * 0.25, cy - ny * 0.25)
        polys = by_storey.get(st_id) or {}

        left_spaces = [sp_tag for sp_tag, poly in polys.items() if _point_in_polygon(left_pt[0], left_pt[1], poly)]
        right_spaces = [sp_tag for sp_tag, poly in polys.items() if _point_in_polygon(right_pt[0], right_pt[1], poly)]

        door_tag = str(door.get("tag") or "DOOR")
        if left_spaces and right_spaces:
            for la in left_spaces:
                for rb in right_spaces:
                    if la != rb:
                        a, b = sorted((la, rb))
                        report.edges.append(
                            ConnectionEdge(space_a=a, space_b=b, kind="DOOR", storey=st_id, width=d_width, via=door_tag)
                        )
        elif left_spaces or right_spaces:
            inside_sp = (left_spaces or right_spaces)[0]
            a, b = sorted((inside_sp, "EXTERIOR"))
            report.edges.append(
                ConnectionEdge(space_a=a, space_b=b, kind="DOOR", storey=st_id, width=d_width, via=door_tag)
            )

    for st_id, wall_list in walls_by_storey.items():
        for p1, p2, wall in wall_list:
            for child in wall.get("children") or []:
                if isinstance(child, dict) and child.get("class") == "IfcDoor":
                    _process_door(child, st_id, p1, p2)

    for door in top_level_doors:
        hw = door.get("host_wall")
        if hw and str(hw) in wall_by_tag:
            st_id, p1, p2, _ = wall_by_tag[str(hw)]
            _process_door(door, st_id, p1, p2)

    # 2. Detect OPEN (unwalled) passable boundaries between adjacent spaces on each storey
    for st_id, polys in by_storey.items():
        atomic_segs = _split_collinear_edges_for_storey(polys, st_id, min_length=min_opening)
        st_walls = walls_by_storey.get(st_id, [])
        for seg in atomic_segs:
            if len(seg.covering_spaces) != 2:
                continue
            dx = seg.p2[0] - seg.p1[0]
            dy = seg.p2[1] - seg.p1[1]
            seg_len = math.hypot(dx, dy)
            if seg_len < min_opening:
                continue
            ux, uy = dx / seg_len, dy / seg_len
            nx, ny = -uy, ux

            # Find collinear wall intervals covering [0, seg_len]
            covered: List[Tuple[float, float]] = []
            for wp1, wp2, _ in st_walls:
                # Distance from wall endpoints to segment line
                d1 = abs((wp1[0] - seg.p1[0]) * nx + (wp1[1] - seg.p1[1]) * ny)
                d2 = abs((wp2[0] - seg.p1[0]) * nx + (wp2[1] - seg.p1[1]) * ny)
                if d1 <= 0.15 and d2 <= 0.15:
                    t1 = (wp1[0] - seg.p1[0]) * ux + (wp1[1] - seg.p1[1]) * uy
                    t2 = (wp2[0] - seg.p1[0]) * ux + (wp2[1] - seg.p1[1]) * uy
                    lo, hi = max(0.0, min(t1, t2)), min(seg_len, max(t1, t2))
                    if hi - lo > 1e-4:
                        covered.append((lo, hi))

            # Merge covered intervals and find uncovered gaps >= min_opening
            covered.sort()
            merged: List[Tuple[float, float]] = []
            for lo, hi in covered:
                if not merged or lo > merged[-1][1] + 1e-4:
                    merged.append((lo, hi))
                else:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], hi))

            cursor = 0.0
            max_gap = 0.0
            for lo, hi in merged:
                if lo - cursor > max_gap:
                    max_gap = lo - cursor
                cursor = max(cursor, hi)
            if seg_len - cursor > max_gap:
                max_gap = seg_len - cursor

            if max_gap >= min_opening:
                a, b = sorted(seg.covering_spaces)
                report.edges.append(
                    ConnectionEdge(
                        space_a=a,
                        space_b=b,
                        kind="OPEN",
                        storey=st_id,
                        width=round(max_gap, 3),
                        via="open-boundary",
                    )
                )

    # 3. Detect STAIR connections across storeys
    for el in elements:
        if not isinstance(el, dict) or el.get("class") not in ("IfcStair", "IfcStairFlight"):
            continue
        pl = el.get("placement") or {}
        from_st = str(pl.get("from_storey") or "")
        to_st = str(pl.get("to_storey") or "")
        pos = pl.get("position")
        if not (from_st and to_st):
            continue
        from_sp = None
        to_sp = None
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            px, py = float(pos[0]), float(pos[1])
            for sp_tag, poly in (by_storey.get(from_st) or {}).items():
                if _point_in_polygon(px, py, poly, tol=0.25):
                    from_sp = sp_tag
                    break
            for sp_tag, poly in (by_storey.get(to_st) or {}).items():
                if _point_in_polygon(px, py, poly, tol=0.25):
                    to_sp = sp_tag
                    break
        if from_sp and to_sp and from_sp != to_sp:
            a, b = sorted((from_sp, to_sp))
            report.edges.append(
                ConnectionEdge(
                    space_a=a,
                    space_b=b,
                    kind="STAIR",
                    storey=f"{from_st}->{to_st}",
                    width=float(el.get("width") or 1.0),
                    via=str(el.get("tag") or "STAIR"),
                )
            )

    # 4. Compare actual graph vs designed Function Diagram
    actual_pairs: Set[Tuple[str, str]] = {
        tuple(sorted((e.space_a, e.space_b))) for e in report.edges
    }
    adj_map: Dict[str, Set[str]] = defaultdict(set)
    for e in report.edges:
        adj_map[e.space_a].add(e.space_b)
        adj_map[e.space_b].add(e.space_a)

    for pair in sorted(must_connect_pairs):
        if pair not in actual_pairs:
            report.issues.append(
                DiagramIssue(
                    code="MISSING_CONNECTION",
                    severity="ERROR",
                    spaces=pair,
                    message=f"Required connection '{pair[0]}' <-> '{pair[1]}' has no passable DOOR or OPEN boundary (>= {min_opening:.2f}m).",
                )
            )

    for pair in sorted(must_not_connect_pairs):
        if pair in actual_pairs:
            report.issues.append(
                DiagramIssue(
                    code="FORBIDDEN_CONNECTION",
                    severity="ERROR",
                    spaces=pair,
                    message=f"Forbidden adjacency '{pair[0]}' <-> '{pair[1]}' is connected in the model!",
                )
            )

    for sp in report.spaces:
        if not adj_map.get(sp):
            report.issues.append(
                DiagramIssue(
                    code="ISOLATED_SPACE",
                    severity="ERROR",
                    spaces=(sp,),
                    message=f"Space '{sp}' is completely isolated (no DOOR, OPEN boundary, or STAIR).",
                )
            )

    # If EXTERIOR entry exists, check BFS reachability from EXTERIOR
    if "EXTERIOR" in adj_map:
        visited: Set[str] = {"EXTERIOR"}
        q: deque[str] = deque(["EXTERIOR"])
        while q:
            cur = q.popleft()
            for nxt in adj_map.get(cur, ()):
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        for sp in report.spaces:
            if sp not in visited and adj_map.get(sp):
                report.issues.append(
                    DiagramIssue(
                        code="UNREACHABLE_FROM_ENTRY",
                        severity="WARNING",
                        spaces=(sp,),
                        message=f"Space '{sp}' is connected locally but unreachable from EXTERIOR entry.",
                    )
                )

    for pair in sorted(actual_pairs):
        if "EXTERIOR" in pair:
            continue
        if pair not in must_connect_pairs and pair not in must_not_connect_pairs:
            report.issues.append(
                DiagramIssue(
                    code="EXTRA_CONNECTION",
                    severity="INFO",
                    spaces=pair,
                    message=f"Actual connection '{pair[0]}' <-> '{pair[1]}' exists (not listed in must_connect).",
                )
            )

    return report
