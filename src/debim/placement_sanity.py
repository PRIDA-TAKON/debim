"""
Placement & Orientation Sanity Auditor (debim sanity).

Detects real-world modeling & rendering anomalies:
  1. DEVICE_IN_OPENING        - Wall switches / outlets / DBs / wall lights overlapping a window or door opening
  2. AC_OUTDOOR_FACING_WALL   - Outdoor AC condenser fan blowing directly into an adjacent wall (< 0.50m)
  3. DEVICE_NOT_ON_WALL       - Wall-mounted switches / outlets floating > 0.30m away from any wall
  4. SLEEVE_AXIS_MISMATCH     - Penetration sleeve cylinder axis misaligned with its host pipe direction
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from debim.loader import load_manifest
from debim.resolver import resolve_manifest
from debim.viewer import generate_viewer_html


@dataclass
class SanityIssue:
    code: str
    severity: str  # ERROR | WARNING
    tag: str
    element_class: str
    message: str
    hint: Optional[str] = None


@dataclass
class SanityReport:
    issues: List[SanityIssue] = field(default_factory=list)
    checked_devices: int = 0
    checked_openings: int = 0
    checked_ac_outdoor: int = 0
    checked_sleeves: int = 0

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "WARNING")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": {
                "checked_devices": self.checked_devices,
                "checked_openings": self.checked_openings,
                "checked_ac_outdoor": self.checked_ac_outdoor,
                "checked_sleeves": self.checked_sleeves,
                "error_count": self.error_count,
                "warning_count": self.warning_count,
            },
            "issues": [
                {
                    "code": i.code,
                    "severity": i.severity,
                    "tag": i.tag,
                    "class": i.element_class,
                    "message": i.message,
                    "hint": i.hint,
                }
                for i in self.issues
            ],
        }


def _point_to_segment_dist_2d(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> float:
    dx, dy = bx - ax, by - ay
    len2 = dx * dx + dy * dy
    if len2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _local_wall_coords(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> Tuple[float, float, float]:
    """Return (along_s, perp_dist_signed, wall_len) of (px, py) relative to wall a->b."""
    dx, dy = bx - ax, by - ay
    wall_len = math.hypot(dx, dy)
    if wall_len < 1e-6:
        return 0.0, math.hypot(px - ax, py - ay), 0.0
    ux, uy = dx / wall_len, dy / wall_len
    nx, ny = -uy, ux
    rx, ry = px - ax, py - ay
    return rx * ux + ry * uy, rx * nx + ry * ny, wall_len


def _extract_viewer_elements(manifest_path: Path) -> List[Dict[str, Any]]:
    html = generate_viewer_html(manifest_path)
    marker = "const sceneData = "
    idx = html.find(marker)
    if idx == -1:
        return []
    scene_data, _ = json.JSONDecoder().raw_decode(html, idx + len(marker))
    return list(scene_data.get("elements") or [])


def run_placement_sanity(
    manifest_path: Path,
    *,
    check_viewer_sleeves: bool = True,
) -> SanityReport:
    """Run placement, opening-overlap, and orientation sanity checks on a manifest."""
    manifest = load_manifest(manifest_path)
    resolved = resolve_manifest(manifest)
    report = SanityReport()

    # Collect wall geometry + opening boxes (doors & windows)
    wall_records: List[Dict[str, Any]] = []
    opening_records: List[Dict[str, Any]] = []

    for w in getattr(resolved, "walls", []) or []:
        ax, ay, az = w.start_point
        bx, by, _ = w.end_point
        z_min = az
        z_max = az + float(w.height or 3.0)
        wall_records.append(
            {
                "tag": w.tag,
                "a": (ax, ay),
                "b": (bx, by),
                "thickness": float(w.thickness or 0.15),
                "z_min": z_min,
                "z_max": z_max,
            }
        )
        for op in list(getattr(w, "children", []) or []):
            op_cls = getattr(getattr(op, "element", None), "class_", None) or type(op).__name__.replace("Resolved", "Ifc")
            if op_cls not in ("IfcDoor", "IfcWindow"):
                continue
            s_center = float(op.offset_distance)
            op_w = float(op.width)
            op_z_min = az + float(op.sill_height)
            op_z_max = op_z_min + float(op.height)
            opening_records.append(
                {
                    "tag": op.tag,
                    "class": op_cls,
                    "wall_tag": w.tag,
                    "a": (ax, ay),
                    "b": (bx, by),
                    "wall_thick": float(w.thickness or 0.15),
                    "s_min": s_center - op_w * 0.5,
                    "s_max": s_center + op_w * 0.5,
                    "z_min": op_z_min,
                    "z_max": op_z_max,
                }
            )
    # Also include top-level resolved.doors / resolved.windows if not already in wall.children
    seen_opening_tags = {o["tag"] for o in opening_records}
    wall_by_tag = {w["tag"]: w for w in wall_records}
    for op_cls, op_list in (("IfcDoor", getattr(resolved, "doors", []) or []), ("IfcWindow", getattr(resolved, "windows", []) or [])):
        for op in op_list:
            if op.tag in seen_opening_tags:
                continue
            hw_tag = getattr(getattr(op, "element", None), "host_wall", None)
            w_rec = wall_by_tag.get(hw_tag) if hw_tag else None
            if w_rec is None and wall_records:
                ox, oy, _ = op.position
                w_rec = min(wall_records, key=lambda wr: _point_to_segment_dist_2d(ox, oy, wr["a"][0], wr["a"][1], wr["b"][0], wr["b"][1]))
            if w_rec is not None:
                ox, oy, oz = op.position
                s_center, _, _ = _local_wall_coords(ox, oy, w_rec["a"][0], w_rec["a"][1], w_rec["b"][0], w_rec["b"][1])
                op_w = float(op.width)
                opening_records.append(
                    {
                        "tag": op.tag,
                        "class": op_cls,
                        "wall_tag": w_rec["tag"],
                        "a": w_rec["a"],
                        "b": w_rec["b"],
                        "wall_thick": w_rec["thickness"],
                        "s_min": s_center - op_w * 0.5,
                        "s_max": s_center + op_w * 0.5,
                        "z_min": float(oz),
                        "z_max": float(oz) + float(op.height),
                    }
                )
                seen_opening_tags.add(op.tag)
    report.checked_openings = len(opening_records)

    # 1 & 3. Check Switches, Outlets, Distribution Boards vs Openings & Walls
    wall_devices: List[Tuple[str, str, Tuple[float, float, float], Tuple[float, float, float]]] = []
    for sw in getattr(resolved, "switches", []) or []:
        wall_devices.append((sw.tag, "IfcSwitchingDevice", sw.position, sw.dimensions))
    for out in getattr(resolved, "outlets", []) or []:
        wall_devices.append((out.tag, "IfcOutlet", out.position, out.dimensions))
    for db in getattr(resolved, "distribution_boards", []) or []:
        wall_devices.append((db.tag, "IfcDistributionBoard", db.position, db.dimensions))

    for tag, cls, pos, dims in wall_devices:
        report.checked_devices += 1
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        dev_w, dev_d, dev_h = float(dims[0]), float(dims[1]), float(dims[2])
        dev_r = max(dev_w, dev_d) * 0.5
        dz_min = pz - dev_h * 0.5
        dz_max = pz + dev_h * 0.5

        # Check overlap with any door/window opening
        for op in opening_records:
            if dz_max < op["z_min"] - 0.01 or dz_min > op["z_max"] + 0.01:
                continue
            s, perp, _ = _local_wall_coords(px, py, op["a"][0], op["a"][1], op["b"][0], op["b"][1])
            half_thick = op["wall_thick"] * 0.5 + dev_r + 0.05
            if abs(perp) <= half_thick and (op["s_min"] - dev_r) <= s <= (op["s_max"] + dev_r):
                report.issues.append(
                    SanityIssue(
                        code="DEVICE_IN_OPENING",
                        severity="ERROR",
                        tag=tag,
                        element_class=cls,
                        message=(
                            f"{cls} '{tag}' at ({px:.2f}, {py:.2f}, {pz:.2f}) overlaps "
                            f"{op['class']} '{op['tag']}' on wall '{op['wall_tag']}'."
                        ),
                        hint=f"Move '{tag}' outside [{op['s_min']:.2f}m .. {op['s_max']:.2f}m] along wall '{op['wall_tag']}' or below sill Z={op['z_min']:.2f}m.",
                    )
                )
                break

        # Check proximity to at least one wall (vertical Z overlapping or nearby)
        min_wall_dist = float("inf")
        for w in wall_records:
            if dz_max < w["z_min"] - 0.20 or dz_min > w["z_max"] + 0.20:
                continue
            d = _point_to_segment_dist_2d(px, py, w["a"][0], w["a"][1], w["b"][0], w["b"][1])
            if d < min_wall_dist:
                min_wall_dist = d
        if min_wall_dist > 0.30 and wall_records:
            report.issues.append(
                SanityIssue(
                    code="DEVICE_NOT_ON_WALL",
                    severity="WARNING",
                    tag=tag,
                    element_class=cls,
                    message=f"{cls} '{tag}' is {min_wall_dist:.2f}m away from the nearest wall.",
                    hint="Align placement offset_x/offset_y to a wall surface.",
                )
            )

    # 2. Check AC Outdoor Condenser orientation (fan blows toward local +Y = (-sin(rot), cos(rot)))
    for eq in getattr(resolved, "unitary_equipments", []) or []:
        eq_type = str(getattr(eq, "equipment_type", "") or "").upper()
        if "OUTDOOR" not in eq_type and "CONDENSER" not in eq_type:
            continue
        report.checked_ac_outdoor += 1
        px, py, pz = float(eq.position[0]), float(eq.position[1]), float(eq.position[2])
        rot_deg = float(getattr(eq, "rotation", 0.0) or 0.0)
        rot_rad = math.radians(rot_deg)
        # In lowpoly_primitives.js, fan is on +Y face; rotating +Y CCW by rot_deg gives (-sin(rot), cos(rot))
        fx, fy = -math.sin(rot_rad), math.cos(rot_rad)
        _, eq_d, eq_h = float(eq.dimensions[0]), float(eq.dimensions[1]), float(eq.dimensions[2])

        # Probe 0.15m .. 0.55m ahead of the fan face
        blocked_wall = None
        for step_dist in (0.15, 0.30, 0.45):
            probe_x = px + fx * (eq_d * 0.5 + step_dist)
            probe_y = py + fy * (eq_d * 0.5 + step_dist)
            for w in wall_records:
                if pz + eq_h < w["z_min"] or pz > w["z_max"]:
                    continue
                d = _point_to_segment_dist_2d(probe_x, probe_y, w["a"][0], w["a"][1], w["b"][0], w["b"][1])
                if d <= w["thickness"] * 0.5 + 0.08:
                    blocked_wall = w["tag"]
                    break
            if blocked_wall:
                break

        if blocked_wall:
            suggested_rot = (rot_deg + 180.0) % 360.0
            report.issues.append(
                SanityIssue(
                    code="AC_OUTDOOR_FACING_WALL",
                    severity="ERROR",
                    tag=eq.tag,
                    element_class="IfcUnitaryEquipment",
                    message=(
                        f"Outdoor condenser '{eq.tag}' (rotation={rot_deg:.0f} deg) has its fan facing directly into wall '{blocked_wall}'."
                    ),
                    hint=f"Change placement.rotation from {rot_deg:.0f} to {suggested_rot:.0f} so the fan blows outward.",
                )
            )

    # 4. Check Penetration Sleeve axis vs Pipe axis in HTML viewer output
    if check_viewer_sleeves:
        pipe_dirs: Dict[str, Tuple[float, float, float]] = {}
        for p in getattr(resolved, "pipes", []) or []:
            pts = getattr(p, "waypoints", None) or [getattr(p, "start_point", None), getattr(p, "end_point", None)]
            if len(pts) >= 2 and pts[0] and pts[-1]:
                dx = float(pts[-1][0]) - float(pts[0][0])
                dy = float(pts[-1][1]) - float(pts[0][1])
                dz = float(pts[-1][2]) - float(pts[0][2])
                ln = math.sqrt(dx * dx + dy * dy + dz * dz)
                if ln > 1e-6:
                    pipe_dirs[p.tag] = (dx / ln, dy / ln, dz / ln)

        viewer_elems = _extract_viewer_elements(manifest_path)
        for el in viewer_elems:
            if el.get("predefined_type") != "PROT_SLEEVE":
                continue
            report.checked_sleeves += 1
            s_tag = str(el.get("tag") or "SLEEVE")
            props = (el.get("properties") or {}).get("Penetration") or {}
            pipe_tag = str(props.get("PipeTag") or "")
            p_dir = pipe_dirs.get(pipe_tag)
            s_dir = el.get("direction_vector_3d") or [0.0, 0.0, 1.0]
            if p_dir is not None:
                dot = abs(
                    p_dir[0] * float(s_dir[0])
                    + p_dir[1] * float(s_dir[1])
                    + p_dir[2] * float(s_dir[2])
                )
                if dot < 0.95:
                    report.issues.append(
                        SanityIssue(
                            code="SLEEVE_AXIS_MISMATCH",
                            severity="ERROR",
                            tag=s_tag,
                            element_class="IfcBuildingElementProxy",
                            message=f"Sleeve '{s_tag}' axis {s_dir} does not align with pipe '{pipe_tag}' axis {p_dir}.",
                            hint="Set sleeve direction_vector_3d to match host pipe direction.",
                        )
                    )

    return report
