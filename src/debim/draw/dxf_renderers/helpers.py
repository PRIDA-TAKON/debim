"""Shared geometry, XDATA, layer, and context helpers for DXF renderers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import ezdxf

DEBIM_APPID = "DEBIM"


@dataclass
class DxfRenderContext:
    """Shared state passed across modular DXF element and annotation renderers."""

    doc: ezdxf.document.Drawing
    msp: Any
    resolved: Dict[str, Any]
    cfg: Dict[str, Any]
    layer_map: Dict[str, str]
    blocks_cfg: Dict[str, Any]
    ts_cfg: Dict[str, Any]
    ts_name: str
    unit_scale: float
    dimdec: int
    effective_scale_den: float
    target_storey: Optional[str]
    sheet: Optional[str]
    sheet_spec: Dict[str, Any]
    is_arch_sheet: bool
    include_classes: Optional[Set[str]]
    exclude_classes: Optional[Set[str]]
    content_bbox: Optional[Tuple[float, float, float, float]] = None
    tag_bboxes: Dict[str, Tuple[float, float, float, float]] = field(default_factory=dict)
    space_bboxes: Dict[str, Tuple[float, float, float, float]] = field(default_factory=dict)
    wall_midpoints: Dict[str, Tuple[float, float, float]] = field(default_factory=dict)
    opening_points: List[Tuple[float, float]] = field(default_factory=list)
    space_polys_for_walls: List[Tuple[str, List[Tuple[float, float]]]] = field(default_factory=list)

    @property
    def mm_to_model(self) -> float:
        return self.unit_scale / 1000.0

    @property
    def is_roof_plan(self) -> bool:
        return str(self.sheet_spec.get("view_type", "")).lower() == "roof_plan"

    @property
    def is_struct_sheet(self) -> bool:
        return str(self.sheet_spec.get("discipline", "")).upper() == "S" or str(self.sheet or "").upper().startswith("S-")

    @property
    def is_foundation_plan(self) -> bool:
        return str(self.sheet or "").upper() == "S-101"

    @property
    def is_ground_beam_plan(self) -> bool:
        return str(self.sheet or "").upper() == "S-102"

    @property
    def is_framing_plan(self) -> bool:
        s = str(self.sheet or "").upper()
        return s.startswith("S-10") and s not in ("S-101", "S-102")

    @property
    def is_elec_lighting_plan(self) -> bool:
        return str(self.sheet or "").upper().startswith("E-10")

    @property
    def is_elec_power_plan(self) -> bool:
        return str(self.sheet or "").upper().startswith("E-11")

    @property
    def is_sn_supply_plan(self) -> bool:
        return str(self.sheet or "").upper().startswith("SN-11")

    @property
    def is_sn_drain_plan(self) -> bool:
        return str(self.sheet or "").upper().startswith("SN-12")

    @property
    def is_ac_plan(self) -> bool:
        s = str(self.sheet or "").upper()
        return s.startswith("AC-10") or s.startswith("AC-11")

    @property
    def is_mep_plan(self) -> bool:
        return (
            self.is_elec_lighting_plan
            or self.is_elec_power_plan
            or self.is_sn_supply_plan
            or self.is_sn_drain_plan
            or self.is_ac_plan
        )

    @property
    def is_diagram_sheet(self) -> bool:
        return str(self.sheet or "").upper() in ("E-601", "E-602", "SN-601", "AC-601", "AC-602")

    @property
    def ground_beam_storeys(self) -> Set[str]:
        """Storey IDs that host ground beams (lowest storey + first floor above grade if distinct)."""
        storeys = sorted(
            (s for s in (self.resolved.get("storeys", []) or []) if isinstance(s, dict) and s.get("id")),
            key=lambda s: float(s.get("elevation", 0.0) or 0.0),
        )
        if not storeys:
            return set()
        ids = {str(storeys[0]["id"])}
        if len(storeys) >= 2:
            s0_id = str(storeys[0]["id"]).lower()
            s0_elev = float(storeys[0].get("elevation", 0.0) or 0.0)
            s1_elev = float(storeys[1].get("elevation", 0.0) or 0.0)
            if s0_id in ("ground", "gnd", "subgrade", "foundation", "l0", "s0") or (s0_elev <= 0.0 and s1_elev - s0_elev <= 1.5):
                ids.add(str(storeys[1]["id"]))
        return ids

    @property
    def first_floor_storey_id(self) -> Optional[str]:
        """First habitable floor storey ID above grade (or lowest storey if single-storey)."""
        storeys = sorted(
            (s for s in (self.resolved.get("storeys", []) or []) if isinstance(s, dict) and s.get("id")),
            key=lambda s: float(s.get("elevation", 0.0) or 0.0),
        )
        if not storeys:
            return None
        gb = self.ground_beam_storeys
        if len(storeys) >= 2 and str(storeys[1]["id"]) in gb:
            return str(storeys[1]["id"])
        return str(storeys[0]["id"])

    def is_ground_beam_element(self, el: Dict[str, Any]) -> bool:
        """True if beam/element belongs to the ground-beam level regardless of storey naming."""
        st = el.get("storey")
        if st is None:
            return True
        return str(st) in self.ground_beam_storeys or self.match_storey(el) and str(st) in self.ground_beam_storeys

    def is_ground_floor_slab(self, slab: Dict[str, Any]) -> bool:
        """True if slab sits on the ground-floor (first habitable) level regardless of storey/tag naming."""
        st = slab.get("storey")
        first_id = self.first_floor_storey_id
        if first_id is not None and st is not None:
            return str(st) == first_id
        return self.match_storey(slab)

    def match_storey(self, el: Dict[str, Any]) -> bool:
        return self.target_storey is None or el.get("storey") is None or el.get("storey") == self.target_storey

    def includes_class(self, ifc_class: str) -> bool:
        return should_include_class(ifc_class, self.include_classes, self.exclude_classes)

    def annot_height(self, paper_key: str, legacy_key: str, default_paper_mm: float) -> float:
        if paper_key in self.ts_cfg:
            return float(self.ts_cfg[paper_key]) * self.effective_scale_den * self.mm_to_model
        if legacy_key in self.ts_cfg:
            return float(self.ts_cfg[legacy_key]) * (self.effective_scale_den / 100.0) * self.mm_to_model
        return default_paper_mm * self.effective_scale_den * self.mm_to_model

    def bubble_radius(self, label_str: str, bubble_h: float) -> float:
        return max(bubble_h * 1.15, bubble_h * (0.38 * len(label_str) + 0.40))

    def record_pts(
        self,
        tag: Optional[str],
        pts: Iterable[Tuple[float, float]],
        is_space: bool = False,
    ) -> None:
        pts_list = list(pts)
        if not pts_list:
            return
        self.content_bbox = update_bbox(self.content_bbox, pts_list)
        if tag:
            self.tag_bboxes[tag] = update_bbox(self.tag_bboxes.get(tag), pts_list)  # type: ignore[assignment]
            if is_space:
                self.space_bboxes[tag] = update_bbox(self.space_bboxes.get(tag), pts_list)  # type: ignore[assignment]


def ensure_linetypes(doc: ezdxf.document.Drawing) -> None:
    if "DASHED" not in doc.linetypes:
        doc.linetypes.add("DASHED", pattern=[0.6, 0.4, -0.2], description="Dashed __ __ __")
    if "CENTER" not in doc.linetypes:
        doc.linetypes.add("CENTER", pattern=[1.2, 0.8, -0.15, 0.1, -0.15], description="Center ____ _ ____")


def ensure_appid(doc: ezdxf.document.Drawing, appid: str = DEBIM_APPID) -> None:
    if appid not in doc.appids:
        doc.appids.add(appid)


def attach_xdata(entity: Any, tag: Optional[str], ifc_class: Optional[str] = None) -> None:
    if not tag and not ifc_class:
        return
    pairs: List[Tuple[int, str]] = []
    if tag:
        pairs.append((1000, f"tag={tag}"))
    if ifc_class:
        pairs.append((1000, f"class={ifc_class}"))
    try:
        entity.set_xdata(DEBIM_APPID, pairs)
    except Exception:
        pass


def should_include_class(
    ifc_class: str,
    include_classes: Optional[Set[str]],
    exclude_classes: Optional[Set[str]],
) -> bool:
    if exclude_classes and ifc_class in exclude_classes:
        return False
    if include_classes is not None:
        return ifc_class in include_classes
    return True


def rotated_rect(cx: float, cy: float, w: float, d: float, deg: float) -> List[Tuple[float, float]]:
    rad = math.radians(deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    hw, hd = w / 2.0, d / 2.0
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    return [(cx + x * cos_a - y * sin_a, cy + x * sin_a + y * cos_a) for x, y in corners]


def wall_quad(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    thickness: float,
    extend: float = 0.0,
    extend_start: Optional[float] = None,
    extend_end: Optional[float] = None,
) -> List[Tuple[float, float]]:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = dx / length, dy / length
    nx, ny = -uy * (thickness / 2.0), ux * (thickness / 2.0)
    e1 = extend if extend_start is None else extend_start
    e2 = extend if extend_end is None else extend_end
    sp1 = (p1[0] - ux * e1, p1[1] - uy * e1)
    sp2 = (p2[0] + ux * e2, p2[1] + uy * e2)
    return [
        (sp1[0] + nx, sp1[1] + ny),
        (sp2[0] + nx, sp2[1] + ny),
        (sp2[0] - nx, sp2[1] - ny),
        (sp1[0] - nx, sp1[1] - ny),
    ]


def point_to_segment_dist(
    pt: Tuple[float, float],
    a: Tuple[float, float],
    b: Tuple[float, float],
) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    seg_sq = dx * dx + dy * dy
    if seg_sq < 1e-12:
        return math.hypot(pt[0] - a[0], pt[1] - a[1])
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / seg_sq))
    proj_x, proj_y = a[0] + t * dx, a[1] + t * dy
    return math.hypot(pt[0] - proj_x, pt[1] - proj_y)


def point_in_polygon(pt: Tuple[float, float], poly: List[Tuple[float, float]]) -> bool:
    if len(poly) < 3:
        return False
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def space_category(name_and_tag: str) -> str:
    s = name_and_tag.lower()
    if any(k in s for k in ("bath", "toilet", "wc", "restroom", "ห้องน้ำ")):
        return "bath"
    if any(k in s for k in ("park", "car", "garage", "จอดรถ")):
        return "parking"
    if any(k in s for k in ("porch", "yard", "terrace", "balcony", "deck", "เฉลียง", "ลานซักล้าง", "ระเบียง")):
        return "exterior"
    return "interior"


def default_floor_finish_code(sp: Dict[str, Any]) -> str:
    explicit = sp.get("floor_finish") or sp.get("floor_material")
    if explicit:
        return str(explicit)
    cat = space_category(f"{sp.get('name', '')} {sp.get('tag', '')}")
    if cat == "parking":
        return "F2"
    if cat == "bath":
        return "F3"
    return "F1"


def classify_wall_face_finish(
    pt: Tuple[float, float],
    space_polys: List[Tuple[str, List[Tuple[float, float]]]],
) -> str:
    """Return '1' (ext painted), '2' (int painted), or '3' (bath wall tile)."""
    for cat, poly in space_polys:
        if point_in_polygon(pt, poly):
            if cat == "bath":
                return "3"
            if cat in ("parking", "exterior"):
                return "1"
            return "2"
    return "1"


def polygon_centroid(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    if not pts:
        return (0.0, 0.0)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def update_bbox(
    bbox: Optional[Tuple[float, float, float, float]],
    pts: Iterable[Tuple[float, float]],
) -> Optional[Tuple[float, float, float, float]]:
    min_x, min_y, max_x, max_y = bbox if bbox else (math.inf, math.inf, -math.inf, -math.inf)
    found = bbox is not None
    for x, y in pts:
        if math.isfinite(x) and math.isfinite(y):
            found = True
            if x < min_x:
                min_x = x
            if y < min_y:
                min_y = y
            if x > max_x:
                max_x = x
            if y > max_y:
                max_y = y
    return (min_x, min_y, max_x, max_y) if found else None


def is_gable_trim_wall(wall: Dict[str, Any]) -> bool:
    """True for roof-gable siding/backing/infill walls that should be omitted on cut floor plans."""
    tag = str(wall.get("tag", "")).upper()
    if tag.startswith("GABLE-SIDING") or tag.startswith("GABLE-BACKING"):
        return True
    if "GABLE" in tag:
        return True
    return False


def parse_grid_axis_expr(expr: Any, axes_map: Dict[str, float]) -> Optional[float]:
    """Parse grid axis reference with optional +/- offset (e.g. 'Y11', 'Y11 + 0.50', 'X5 - 0.25')."""
    if isinstance(expr, (int, float)):
        return float(expr)
    if not isinstance(expr, str):
        return None
    s = expr.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    import re as _re
    m = _re.match(r"^([A-Za-z0-9_.\-]+)\s*(?:([+-])\s*(\d+(?:\.\d+)?))?$", s)
    if not m:
        return None
    axis_name, sign, offset_str = m.group(1), m.group(2), m.group(3)
    if axis_name not in axes_map:
        return None
    base = float(axes_map[axis_name])
    if sign and offset_str:
        off = float(offset_str)
        return base + off if sign == "+" else base - off
    return base


def resolve_section_cut_line(
    resolved: Dict[str, Any],
    cfg: Dict[str, Any],
    sheet_id: str,
) -> Tuple[str, float, float]:
    """Single source of truth for section cut lines shared by plans (annotations.py) and sections (sections.py).

    Supports grid-relative config in `cfg["sheets"][sheet_id]["cut"]` (or `cfg["sections"][sheet_id]`):
      - `grid: "Y11"` or `"Y11 + 0.50"` (matches `axes_y` or `axes_x` automatically)
      - `look_dir: "+Y" | "-Y" | "+X" | "-X"`
      - Legacy numeric keys: `cut_y`, `cut_x`, `cut_coord`

    Returns `(axis, cut_coord_m, look_sign)` where:
      - `axis == "x"`: horizontal cut line `y = cut_coord_m`, looking `+Y` (+1) or `-Y` (-1)
      - `axis == "y"`: vertical cut line `x = cut_coord_m`, looking `+X` (+1) or `-X` (-1)
    """
    grids = resolved.get("grids", {}) or {}
    axes_x: Dict[str, float] = {str(k): float(v) for k, v in (grids.get("axes_x") or {}).items()}
    axes_y: Dict[str, float] = {str(k): float(v) for k, v in (grids.get("axes_y") or {}).items()}
    gx_vals = list(axes_x.values())
    gy_vals = list(axes_y.values())
    mid_x = (min(gx_vals) + max(gx_vals)) * 0.5 if gx_vals else 5.0
    mid_y = (min(gy_vals) + max(gy_vals)) * 0.5 if gy_vals else 5.0

    su = str(sheet_id or "A-301").upper()
    default_axis = "y" if su == "A-302" else "x"
    default_coord = mid_x if default_axis == "y" else mid_y
    default_look = 1.0

    sheet_cfg = (cfg.get("sheets") or {}).get(su) or (cfg.get("sheets") or {}).get(sheet_id) or {}
    sec_cfg = (cfg.get("sections") or {}).get(su) or (cfg.get("sections") or {}).get(sheet_id) or {}
    cut_cfg = sheet_cfg.get("cut") if isinstance(sheet_cfg.get("cut"), dict) else (sec_cfg if isinstance(sec_cfg, dict) else {})

    axis = default_axis
    coord = default_coord
    look_sign = default_look

    # Optional explicit grid expression (e.g. "Y11 + 0.50" or "X5 - 0.25")
    grid_expr = cut_cfg.get("grid")
    if grid_expr is not None:
        val_y = parse_grid_axis_expr(grid_expr, axes_y)
        val_x = parse_grid_axis_expr(grid_expr, axes_x)
        if val_y is not None and (default_axis == "x" or val_x is None):
            axis = "x"
            coord = val_y
        elif val_x is not None:
            axis = "y"
            coord = val_x
    else:
        if "cut_y" in sheet_cfg:
            axis, coord = "x", float(sheet_cfg["cut_y"])
        elif "cut_x" in sheet_cfg:
            axis, coord = "y", float(sheet_cfg["cut_x"])
        elif "cut_coord" in sheet_cfg:
            coord = float(sheet_cfg["cut_coord"])
        elif "offset" in cut_cfg:
            coord = default_coord + float(cut_cfg["offset"])

    look_raw = str(cut_cfg.get("look_dir", sheet_cfg.get("look_dir", ""))).strip().upper()
    if look_raw in ("-Y", "-X", "-1"):
        look_sign = -1.0
    elif look_raw in ("+Y", "+X", "+1", "Y", "X"):
        look_sign = 1.0

    return axis, coord, look_sign


def layer_role_for_class(ifc_class: str) -> str:
    c = (ifc_class or "").lower()
    if "column" in c:
        return "column_cut"
    if "beam" in c:
        return "beam_above"
    if "wall" in c:
        return "curtain_wall" if "curtain" in c else "wall_cut"
    if "slab" in c or "covering" in c:
        return "slab_outline"
    if "roof" in c:
        return "roof"
    if "footing" in c or "pile" in c:
        return "footing"
    if "stair" in c or "ramp" in c:
        return "stair"
    if "railing" in c:
        return "railing"
    if "door" in c or "window" in c:
        return "opening"
    if "member" in c or "plate" in c:
        return "member"
    if "furniture" in c:
        return "furniture"
    if "sanitary" in c or "waste" in c or "tank" in c:
        return "sanitary"
    if any(k in c for k in ("pipe", "valve", "pump")):
        return "mep_pipe"
    if any(k in c for k in ("duct", "fan", "air", "chiller", "coil", "damper", "diffuser")):
        return "hvac"
    if any(k in c for k in ("light", "lamp", "switch", "outlet", "cable", "electric", "alarm", "sensor", "panel")):
        return "electrical"
    if any(k in c for k in ("tree", "plant", "landscape", "shrub")):
        return "landscape"
    return "proxy"
