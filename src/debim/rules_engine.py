"""
Swappable Construction Law & Zoning Rule Template Engine (Python reference implementation).

Designed with a clean, flat YAML/JSON schema and deterministic geometry formulas
so templates can be swapped effortlessly (e.g., Thai Building Control Act / MR55,
BMA Ordinance, Bangkok zoning Y.3 / Y.5 / P.3 / K.1) and ported 1:1 to Rust.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import yaml
from pydantic import BaseModel, Field

from debim.compliance import (
    _segment_distance,
    check_topological_continuity,
    point_to_segment_distance,
)
from debim.resolver import ResolvedManifest, ResolvedWall, resolve_manifest
from debim.schema import ProjectManifest, load_manifest


TEMPLATES_RULES_DIR = Path(__file__).resolve().parent / "templates" / "rules"
DEFAULT_RULES_FILE = Path(__file__).resolve().parent / "templates" / "rules.yaml"


class FrontRoadSetbackTier(BaseModel):
    max_road_width_m: float
    min_from_centerline_m: float = 0.0
    min_from_boundary_m: float = 0.0


class RuleTemplate(BaseModel):
    """Declarative building code & zoning rule template (portable 1:1 to Rust)."""

    id: str = "TH_MR55"
    profile: str = "TH_MR55"
    name: str = "Thai Ministerial Regulation No. 55 (Default)"
    jurisdiction: str = "TH"
    authority: str = ""
    version: str = "1.0"
    reference: str = ""
    disclaimer: str = ""
    extends: Optional[str] = None

    # Zoning / FAR / BCR / OSR
    max_far: Optional[float] = None
    max_bcr: Optional[float] = None
    min_osr: Optional[float] = None
    osr_mode: str = "to_site"  # "to_site" | "to_gfa"

    # Setbacks
    check_setbacks: bool = True
    setback_blind_wall_min_m: Optional[float] = 0.50
    setback_opening_low_min_m: Optional[float] = 2.00
    setback_opening_high_min_m: Optional[float] = 3.00
    setback_opening_height_threshold_m: float = 9.00
    setback_rear_min_m: Optional[float] = None
    setback_front_by_road_width: List[FrontRoadSetbackTier] = Field(default_factory=list)

    # Building Envelope
    check_building_envelope: bool = True
    max_building_height_m: Optional[float] = None
    max_storeys: Optional[int] = None
    height_to_road_ratio: Optional[float] = None

    # Spaces & Habitability
    check_ceiling_height: bool = True
    min_ceiling_height_m: float = 2.40
    min_ceiling_height_bath_m: Optional[float] = None
    min_room_area_sqm: Optional[float] = None
    min_room_width_m: Optional[float] = None
    min_corridor_width_m: Optional[float] = None
    min_natural_ventilation_ratio: Optional[float] = None
    bathroom_slab_drop_max_m: Optional[float] = None

    # Openings
    check_door_width: bool = True
    min_door_width_m: Optional[float] = 0.70
    min_habitable_door_width_m: Optional[float] = None
    min_door_height_m: Optional[float] = None

    # Stairs
    check_stairs: bool = True
    min_stair_width_m: Optional[float] = 0.90
    max_stair_riser_m: Optional[float] = None
    min_stair_tread_m: Optional[float] = None
    min_stair_headroom_m: Optional[float] = None

    # Structural & Clash
    check_floating_columns: bool = True
    floating_column_tolerance_m: float = 0.20
    check_clashes: bool = True
    clash_volume_threshold_m3: float = 0.05

    # Severity Overrides: RULE_ID -> "Error" | "Warning" | "Info" | "Pass"
    severity_overrides: Dict[str, str] = Field(default_factory=dict)


class RuleIssue(BaseModel):
    severity: str  # "Pass" | "Info" | "Warning" | "Error"
    rule_id: str
    message: str
    element_tag: Optional[str] = None
    actual: Optional[float] = None
    limit: Optional[float] = None


class BuildingMetrics(BaseModel):
    site_area_sqm: float = 0.0
    footprint_area_sqm: float = 0.0
    gross_floor_area_sqm: float = 0.0
    open_space_area_sqm: float = 0.0
    far: float = 0.0
    bcr: float = 0.0
    osr_to_site: float = 0.0
    osr_to_gfa: float = 0.0
    building_height_m: float = 0.0
    num_storeys: int = 0
    front_road_width_m: Optional[float] = None


class RuleAuditReport(BaseModel):
    schema_version: str = "1.0"
    profile: str
    name: str
    jurisdiction: str
    reference: str = ""
    disclaimer: str = ""
    metrics: BuildingMetrics
    total_checks: int = 0
    passed_count: int = 0
    warning_count: int = 0
    error_count: int = 0
    issues: List[RuleIssue] = Field(default_factory=list)


def _polygon_area_2d(pts: List[Tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _is_non_habitable_storey(storey_id: str, storey_name: str = "") -> bool:
    s = f"{storey_id} {storey_name}".lower()
    return any(k in s for k in ("roof", "parapet", "หลังคา", "footing", "foundation", "ฐานราก", "substructure"))


def _is_exterior_open_space(tag: str, name: str, is_external: Optional[bool] = None) -> bool:
    if is_external:
        return True
    s = f"{tag} {name}".lower()
    return any(
        k in s
        for k in (
            "rear-yard", "yard", "carport", "park", "parking", "garden", "lawn",
            "ลานซักล้าง", "จอดรถ", "สนาม", "ลานบ้าน", "ที่จอดรถ",
        )
    )


def _is_wet_space(tag: str, name: str) -> bool:
    s = f"{tag} {name}".lower()
    return any(k in s for k in ("wc", "bath", "toilet", "washroom", "shower", "ห้องน้ำ", "ห้องส้วม"))


def _is_balcony_or_service(tag: str, name: str) -> bool:
    s = f"{tag} {name}".lower()
    return any(
        k in s
        for k in (
            "balc", "balcony", "terrace", "veranda", "porch", "patio", "deck",
            "store", "storage", "mep", "shaft", "lift",
            "ระเบียง", "เฉลียง", "ชาน", "ห้องเก็บของ",
        )
    )


def _is_bedroom(tag: str, name: str) -> bool:
    s = f"{tag} {name}".lower()
    return any(k in s for k in ("bed", "bedroom", "ห้องนอน"))


def _is_corridor(tag: str, name: str) -> bool:
    s = f"{tag} {name}".lower()
    return any(k in s for k in ("corridor", "hall", "egress", "passage", "ทางเดิน", "โถง"))


def _is_stair_space(tag: str, name: str) -> bool:
    s = f"{tag} {name}".lower()
    return any(k in s for k in ("stair", "บันได"))


def list_rule_templates() -> List[Dict[str, str]]:
    """List all built-in swappable law templates."""
    items: List[Dict[str, str]] = []
    if TEMPLATES_RULES_DIR.exists():
        for p in sorted(TEMPLATES_RULES_DIR.glob("*.yaml")):
            try:
                data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            except Exception:
                data = {}
            items.append(
                {
                    "id": p.stem,
                    "profile": str(data.get("profile", p.stem)),
                    "name": str(data.get("name", p.stem)),
                    "jurisdiction": str(data.get("jurisdiction", "TH")),
                    "path": str(p),
                }
            )
    return items


def resolve_rules_path(name_or_path: Optional[Union[str, Path]]) -> Path:
    """Resolve a template short-name (e.g. 'bkk_zone_y3') or a direct YAML/JSON path."""
    if not name_or_path:
        th_full = TEMPLATES_RULES_DIR / "th_mr55_full.yaml"
        return th_full if th_full.exists() else DEFAULT_RULES_FILE

    raw = str(name_or_path).strip()
    p = Path(raw)
    if p.exists() and p.is_file():
        return p.resolve()

    # Try built-in templates/rules/<name>[.yaml|.yml|.json]
    for candidate in (
        TEMPLATES_RULES_DIR / raw,
        TEMPLATES_RULES_DIR / f"{raw}.yaml",
        TEMPLATES_RULES_DIR / f"{raw}.yml",
        TEMPLATES_RULES_DIR / f"{raw}.json",
    ):
        if candidate.exists() and candidate.is_file():
            return candidate.resolve()

    # Legacy templates/rules.yaml
    if raw.lower() in ("default", "rules", "rules.yaml") and DEFAULT_RULES_FILE.exists():
        return DEFAULT_RULES_FILE.resolve()

    available = ", ".join(item["id"] for item in list_rule_templates())
    raise FileNotFoundError(
        f"Rule template '{raw}' not found. Available built-in templates: {available}"
    )


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for k, v in override.items():
        if k == "extends":
            continue
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def _load_raw_rules_with_extends(path: Path, seen: Optional[Set[Path]] = None) -> Dict[str, Any]:
    path = path.resolve()
    seen = seen or set()
    if path in seen:
        raise ValueError(f"Circular 'extends' detected in rule template: {path}")
    seen.add(path)

    content = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(content) or {}
    else:
        data = yaml.safe_load(content) or {}

    if not isinstance(data, dict):
        raise ValueError(f"Rule template '{path}' must be a YAML/JSON mapping.")

    parent_ref = data.get("extends")
    if parent_ref:
        parent_path = path.parent / str(parent_ref)
        if not parent_path.exists():
            parent_path = resolve_rules_path(parent_ref)
        parent_data = _load_raw_rules_with_extends(parent_path, seen=seen)
        return _deep_merge(parent_data, data)

    return data


def load_rule_template(name_or_path: Optional[Union[str, Path]] = None) -> RuleTemplate:
    """Load a RuleTemplate from a built-in template name or custom YAML/JSON file."""
    path = resolve_rules_path(name_or_path)
    raw = _load_raw_rules_with_extends(path)
    return RuleTemplate(**raw)


def _get_site_boundary_segments(
    resolved: ResolvedManifest,
) -> Tuple[List[Tuple[Tuple[float, float], Tuple[float, float]]], float, Tuple[float, float, float, float]]:
    manifest = resolved.manifest
    site = manifest.site

    if site and site.boundary and len(site.boundary) >= 3:
        pts = [(float(p[0]), float(p[1])) for p in site.boundary]
        area = _polygon_area_2d(pts)
        segs = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return segs, area, (min(xs), min(ys), max(xs), max(ys))

    if site and site.bounding_box:
        min_x, min_y, max_x, max_y = site.bounding_box
        pts = [(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)]
        area = max(0.0, (max_x - min_x) * (max_y - min_y))
        segs = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
        return segs, area, (min_x, min_y, max_x, max_y)

    # Fallback: grid extent
    xs = list(manifest.grids.axes_x.values()) if manifest.grids.axes_x else [0.0]
    ys = list(manifest.grids.axes_y.values()) if manifest.grids.axes_y else [0.0]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    pts = [(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)]
    area = max(0.0, (max_x - min_x) * (max_y - min_y))
    segs = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return segs, area, (min_x, min_y, max_x, max_y)


def compute_building_metrics(resolved: ResolvedManifest) -> BuildingMetrics:
    """Compute deterministic Site Area, Footprint, GFA, FAR, BCR, OSR, Height & Storeys."""
    manifest = resolved.manifest
    _, site_area, _ = _get_site_boundary_segments(resolved)

    # Classify storeys
    storey_map = {s.id: s for s in manifest.spatial_structure.storeys}
    habitable_storeys = [
        s
        for s in manifest.spatial_structure.storeys
        if not _is_non_habitable_storey(s.id, s.name or "") and s.height >= 1.50
    ]
    num_storeys = len(habitable_storeys)

    # Compute area per storey using IfcSpace (avoids double counting finish + structural slabs)
    area_by_storey: Dict[str, float] = {}
    if resolved.spaces:
        for sp in resolved.spaces:
            sid = sp.element.placement.storey
            st = storey_map.get(sid)
            if st and _is_non_habitable_storey(st.id, st.name or ""):
                continue
            name = sp.element.name or ""
            is_ext = getattr(sp.element, "is_external", None)
            if _is_exterior_open_space(sp.tag, name, is_ext):
                continue
            area = float(sp.net_floor_area)
            if area <= 0:
                continue
            # Assign open porch/balcony on Ground/FL1 to footprint & GFA
            area_by_storey[sid] = area_by_storey.get(sid, 0.0) + area

        footprint_area = max(area_by_storey.values(), default=0.0)
        gfa = sum(area_by_storey.values())
    else:
        # Fallback to unique non-structural slabs or grid extent
        seen_tags: Set[str] = set()
        for slab in resolved.slabs:
            t = slab.tag.upper()
            if t.startswith("STR-") or "ROAD" in t or "APRON" in t or "STEP" in t:
                continue
            sid = slab.element.placement.storey
            st = storey_map.get(sid)
            if st and _is_non_habitable_storey(st.id, st.name or ""):
                continue
            if t in seen_tags:
                continue
            seen_tags.add(t)
            area_by_storey[sid] = area_by_storey.get(sid, 0.0) + float(slab.area)
        footprint_area = max(area_by_storey.values(), default=0.0)
        gfa = sum(area_by_storey.values())

    open_space_area = max(0.0, site_area - footprint_area)
    far = (gfa / site_area) if site_area > 0 else 0.0
    bcr = (footprint_area / site_area) if site_area > 0 else 0.0
    osr_to_site = (open_space_area / site_area) if site_area > 0 else 0.0
    osr_to_gfa = (open_space_area / gfa) if gfa > 0 else 0.0

    # Building height relative to lowest ground elevation
    ground_z = min((s.elevation for s in manifest.spatial_structure.storeys), default=0.0)
    top_z = ground_z
    for s in habitable_storeys:
        top_z = max(top_z, s.elevation + s.height)
    for roof in resolved.roofs:
        top_z = max(top_z, roof.eaves_elevation, roof.ridge_elevation)
    building_height = max(0.0, top_z - ground_z)

    front_road_w = manifest.site.front_road_width if manifest.site else None

    return BuildingMetrics(
        site_area_sqm=round(site_area, 3),
        footprint_area_sqm=round(footprint_area, 3),
        gross_floor_area_sqm=round(gfa, 3),
        open_space_area_sqm=round(open_space_area, 3),
        far=round(far, 4),
        bcr=round(bcr, 4),
        osr_to_site=round(osr_to_site, 4),
        osr_to_gfa=round(osr_to_gfa, 4),
        building_height_m=round(building_height, 3),
        num_storeys=num_storeys,
        front_road_width_m=front_road_w,
    )


def _apply_severity(rule_id: str, default_sev: str, rules: RuleTemplate) -> str:
    override = rules.severity_overrides.get(rule_id)
    if override and override in ("Pass", "Info", "Warning", "Error"):
        return override
    return default_sev


def evaluate_rule_template(
    target: Union[ProjectManifest, ResolvedManifest, Path, str],
    rules: Union[RuleTemplate, Path, str, None] = None,
) -> RuleAuditReport:
    """Evaluate a project manifest against a swappable RuleTemplate."""
    if isinstance(target, (str, Path)):
        manifest = load_manifest(target)
        resolved = resolve_manifest(manifest)
    elif isinstance(target, ProjectManifest):
        resolved = resolve_manifest(target)
    elif isinstance(target, ResolvedManifest):
        resolved = target
    else:
        raise TypeError(f"Unsupported target type: {type(target)}")

    if not isinstance(rules, RuleTemplate):
        rules = load_rule_template(rules)

    metrics = compute_building_metrics(resolved)
    issues: List[RuleIssue] = []

    def add_issue(
        rule_id: str,
        default_sev: str,
        message: str,
        element_tag: Optional[str] = None,
        actual: Optional[float] = None,
        limit: Optional[float] = None,
    ) -> None:
        sev = _apply_severity(rule_id, default_sev, rules)
        issues.append(
            RuleIssue(
                severity=sev,
                rule_id=rule_id,
                message=message,
                element_tag=element_tag,
                actual=actual,
                limit=limit,
            )
        )

    # 1. Zoning: FAR, BCR, OSR
    if rules.max_far is not None:
        if metrics.far > rules.max_far + 1e-6:
            add_issue(
                "ZONING_MAX_FAR",
                "Error",
                f"FAR เกินเกณฑ์: {metrics.far:.2f} > {rules.max_far:.2f} (GFA {metrics.gross_floor_area_sqm:.1f} / ที่ดิน {metrics.site_area_sqm:.1f} ตร.ม.)",
                actual=metrics.far,
                limit=rules.max_far,
            )
        else:
            add_issue(
                "ZONING_MAX_FAR",
                "Pass",
                f"FAR ผ่านเกณฑ์: {metrics.far:.2f} <= {rules.max_far:.2f}",
                actual=metrics.far,
                limit=rules.max_far,
            )

    if rules.max_bcr is not None:
        if metrics.bcr > rules.max_bcr + 1e-6:
            add_issue(
                "ZONING_MAX_BCR",
                "Error",
                f"BCR เกินเกณฑ์: {metrics.bcr*100:.1f}% > {rules.max_bcr*100:.1f}% (Footprint {metrics.footprint_area_sqm:.1f} / ที่ดิน {metrics.site_area_sqm:.1f} ตร.ม.)",
                actual=metrics.bcr,
                limit=rules.max_bcr,
            )
        else:
            add_issue(
                "ZONING_MAX_BCR",
                "Pass",
                f"BCR ผ่านเกณฑ์: {metrics.bcr*100:.1f}% <= {rules.max_bcr*100:.1f}%",
                actual=metrics.bcr,
                limit=rules.max_bcr,
            )

    if rules.min_osr is not None:
        if rules.osr_mode.lower() == "to_gfa":
            actual_osr = metrics.osr_to_gfa
            label = "OSR (ที่ว่าง/GFA)"
        else:
            actual_osr = metrics.osr_to_site
            label = "OSR (ที่ว่าง/ที่ดิน)"
        if actual_osr < rules.min_osr - 1e-6:
            add_issue(
                "ZONING_MIN_OSR",
                "Error",
                f"{label} ต่ำกว่าเกณฑ์: {actual_osr*100:.1f}% < {rules.min_osr*100:.1f}% (ที่ว่าง {metrics.open_space_area_sqm:.1f} ตร.ม.)",
                actual=actual_osr,
                limit=rules.min_osr,
            )
        else:
            add_issue(
                "ZONING_MIN_OSR",
                "Pass",
                f"{label} ผ่านเกณฑ์: {actual_osr*100:.1f}% >= {rules.min_osr*100:.1f}%",
                actual=actual_osr,
                limit=rules.min_osr,
            )

    # 2. Building Envelope (Height, Storeys, Height-to-Road Ratio)
    if rules.check_building_envelope:
        if rules.max_building_height_m is not None:
            if metrics.building_height_m > rules.max_building_height_m + 1e-6:
                add_issue(
                    "ENVELOPE_MAX_HEIGHT",
                    "Error",
                    f"ความสูงอาคาร {metrics.building_height_m:.2f} ม. เกินเกณฑ์สูงสุด {rules.max_building_height_m:.2f} ม.",
                    actual=metrics.building_height_m,
                    limit=rules.max_building_height_m,
                )
            else:
                add_issue(
                    "ENVELOPE_MAX_HEIGHT",
                    "Pass",
                    f"ความสูงอาคารผ่านเกณฑ์: {metrics.building_height_m:.2f} <= {rules.max_building_height_m:.2f} ม.",
                    actual=metrics.building_height_m,
                    limit=rules.max_building_height_m,
                )

        if rules.max_storeys is not None and metrics.num_storeys > rules.max_storeys:
            add_issue(
                "ENVELOPE_MAX_STOREYS",
                "Error",
                f"จำนวนชั้น {metrics.num_storeys} ชั้น เกินเกณฑ์สูงสุด {rules.max_storeys} ชั้น",
                actual=float(metrics.num_storeys),
                limit=float(rules.max_storeys),
            )

    # 3. Setbacks (Front, Rear, Blind Wall, Wall with Opening)
    boundary_segs, _, bbox = _get_site_boundary_segments(resolved)
    if rules.check_setbacks and boundary_segs:
        front_seg_idx = 0  # default south edge (y == min_y)
        rear_seg_idx = 2   # default north edge (y == max_y)
        min_x, min_y, max_x, max_y = bbox

        # Check front setback from road width if defined
        front_min_required = 0.0
        if metrics.front_road_width_m is not None and rules.setback_front_by_road_width:
            rw = metrics.front_road_width_m
            for tier in sorted(rules.setback_front_by_road_width, key=lambda t: t.max_road_width_m):
                if rw <= tier.max_road_width_m:
                    needed_from_center = max(0.0, tier.min_from_centerline_m - (rw / 2.0))
                    front_min_required = max(tier.min_from_boundary_m, needed_from_center)
                    break

        if rules.check_building_envelope and rules.height_to_road_ratio and metrics.front_road_width_m:
            # Find minimum distance of any wall to the front boundary
            front_seg = boundary_segs[front_seg_idx]
            min_front_d = min(
                (
                    _segment_distance(
                        ((w.start_point[0], w.start_point[1]), (w.end_point[0], w.end_point[1])),
                        front_seg,
                    )
                    for w in resolved.walls
                ),
                default=0.0,
            )
            max_h_by_road = rules.height_to_road_ratio * (metrics.front_road_width_m + min_front_d)
            if metrics.building_height_m > max_h_by_road + 1e-6:
                add_issue(
                    "HEIGHT_TO_ROAD_RATIO",
                    "Warning",
                    f"ความสูงอาคาร {metrics.building_height_m:.2f} ม. เกินอัตราส่วน {rules.height_to_road_ratio:.1f} เท่าของความกว้างถนน+ระยะร่น ({max_h_by_road:.2f} ม.)",
                    actual=metrics.building_height_m,
                    limit=max_h_by_road,
                )

        # Evaluate each wall against site boundary
        # Only flag non-fence/non-retaining walls that lie inside/on plot
        for w in resolved.walls:
            tag_u = w.tag.upper()
            if any(k in tag_u for k in ("FENCE", "RETAIN", "BOUNDARY", "PARAPET", "GABLE")):
                continue
            w_seg = ((w.start_point[0], w.start_point[1]), (w.end_point[0], w.end_point[1]))
            d_front = _segment_distance(w_seg, boundary_segs[front_seg_idx])
            d_rear = _segment_distance(w_seg, boundary_segs[rear_seg_idx])
            min_d = min(_segment_distance(w_seg, s) for s in boundary_segs)

            has_opening = bool(w.children)
            if has_opening:
                min_sb = (
                    rules.setback_opening_high_min_m
                    if metrics.building_height_m > rules.setback_opening_height_threshold_m
                    else rules.setback_opening_low_min_m
                )
                if min_sb is not None and min_d < min_sb - 1e-3:
                    add_issue(
                        "SETBACK_OPENING",
                        "Error",
                        f"ผนังมีช่องเปิด '{w.tag}' ห่างแนวเขตที่ดิน {min_d:.2f} ม. ต่ำกว่าเกณฑ์ {min_sb:.2f} ม.",
                        element_tag=w.tag,
                        actual=round(min_d, 3),
                        limit=min_sb,
                    )
            else:
                if rules.setback_blind_wall_min_m is not None and min_d < rules.setback_blind_wall_min_m - 1e-3:
                    add_issue(
                        "SETBACK_BLIND_WALL",
                        "Warning",
                        f"ผนังทึบ '{w.tag}' ห่างแนวเขตที่ดิน {min_d:.2f} ม. ต่ำกว่าเกณฑ์ {rules.setback_blind_wall_min_m:.2f} ม. (ต้องได้รับความยินยอมข้างเคียง)",
                        element_tag=w.tag,
                        actual=round(min_d, 3),
                        limit=rules.setback_blind_wall_min_m,
                    )

            if front_min_required > 0.0 and d_front < front_min_required - 1e-3:
                # Only treat walls closest to front edge
                if abs(d_front - min_d) < 1e-3:
                    add_issue(
                        "SETBACK_FRONT",
                        "Warning",
                        f"ผนังด้านหน้า '{w.tag}' ห่างแนวเขตถนน {d_front:.2f} ม. ต่ำกว่าระยะร่นด้านหน้า {front_min_required:.2f} ม. (ถนนกว้าง {metrics.front_road_width_m:.1f} ม.)",
                        element_tag=w.tag,
                        actual=round(d_front, 3),
                        limit=front_min_required,
                    )

            if rules.setback_rear_min_m is not None and d_rear < rules.setback_rear_min_m - 1e-3:
                if abs(d_rear - min_d) < 1e-3:
                    add_issue(
                        "SETBACK_REAR",
                        "Warning",
                        f"ผนังด้านหลัง '{w.tag}' ห่างแนวเขตที่ดินด้านหลัง {d_rear:.2f} ม. ต่ำกว่าเกณฑ์ {rules.setback_rear_min_m:.2f} ม.",
                        element_tag=w.tag,
                        actual=round(d_rear, 3),
                        limit=rules.setback_rear_min_m,
                    )

    # 4. Spaces: Ceiling Height, Room Area, Width, Corridor Width, Natural Ventilation, Bath Drop
    for sp in resolved.spaces:
        name = sp.element.name or ""
        is_ext = getattr(sp.element, "is_external", None)
        is_wet = _is_wet_space(sp.tag, name)
        is_balc = _is_balcony_or_service(sp.tag, name)
        is_open = _is_exterior_open_space(sp.tag, name, is_ext)
        is_bed = _is_bedroom(sp.tag, name)
        is_corr = _is_corridor(sp.tag, name)
        is_stair = _is_stair_space(sp.tag, name)

        if rules.check_ceiling_height:
            sp_h = float(sp.element.height or 0.0)
            req_h = (
                rules.min_ceiling_height_bath_m
                if (is_wet or is_balc or is_corr) and rules.min_ceiling_height_bath_m is not None
                else rules.min_ceiling_height_m
            )
            if sp_h > 0 and sp_h < req_h - 1e-3:
                add_issue(
                    "TH_MIN_CEILING_HEIGHT",
                    "Error",
                    f"ห้อง '{name or sp.tag}' (Tag: {sp.tag}) ความสูงเคลียร์ {sp_h:.2f} ม. ต่ำกว่าเกณฑ์ {req_h:.2f} ม.",
                    element_tag=sp.tag,
                    actual=round(sp_h, 3),
                    limit=req_h,
                )

        if rules.min_room_area_sqm is not None and is_bed and not is_balc:
            area = float(sp.net_floor_area)
            if area > 0 and area < rules.min_room_area_sqm - 1e-3:
                add_issue(
                    "MIN_ROOM_AREA",
                    "Error",
                    f"ห้องนอน '{name or sp.tag}' พื้นที่ {area:.2f} ตร.ม. ต่ำกว่าเกณฑ์ {rules.min_room_area_sqm:.2f} ตร.ม.",
                    element_tag=sp.tag,
                    actual=round(area, 3),
                    limit=rules.min_room_area_sqm,
                )

        if sp.polygon:
            xs = [p[0] for p in sp.polygon]
            ys = [p[1] for p in sp.polygon]
            min_span = min(max(xs) - min(xs), max(ys) - min(ys))
            if rules.min_room_width_m is not None and is_bed and not is_balc and min_span < rules.min_room_width_m - 1e-3:
                add_issue(
                    "MIN_ROOM_WIDTH",
                    "Error",
                    f"ห้องนอน '{name or sp.tag}' ด้านแคบสุด {min_span:.2f} ม. ต่ำกว่าเกณฑ์ {rules.min_room_width_m:.2f} ม.",
                    element_tag=sp.tag,
                    actual=round(min_span, 3),
                    limit=rules.min_room_width_m,
                )
            if rules.min_corridor_width_m is not None and is_corr and min_span < rules.min_corridor_width_m - 1e-3:
                add_issue(
                    "MIN_CORRIDOR_WIDTH",
                    "Error",
                    f"ทางเดิน/โถง '{name or sp.tag}' กว้าง {min_span:.2f} ม. ต่ำกว่าเกณฑ์ {rules.min_corridor_width_m:.2f} ม.",
                    element_tag=sp.tag,
                    actual=round(min_span, 3),
                    limit=rules.min_corridor_width_m,
                )

        if rules.bathroom_slab_drop_max_m is not None and is_wet:
            drop_el = float(getattr(sp.element, "drop_elevation", 0.0) or 0.0)
            if drop_el > rules.bathroom_slab_drop_max_m + 1e-3:
                add_issue(
                    "BATHROOM_SLAB_DROP",
                    "Warning",
                    f"ห้องน้ำ '{name or sp.tag}' มีค่าระดับลดพื้น (drop_elevation) {drop_el:.2f} ม. (เกณฑ์ <= {rules.bathroom_slab_drop_max_m:.2f} ม.)",
                    element_tag=sp.tag,
                    actual=round(drop_el, 3),
                    limit=rules.bathroom_slab_drop_max_m,
                )

        if rules.min_natural_ventilation_ratio is not None and not (is_open or is_balc or is_stair or is_corr or is_wet):
            net_a = float(sp.net_floor_area)
            if net_a > 0:
                from debim.geometry2d import point_in_polygon

                pts_2d = [(p[0], p[1]) for p in sp.polygon]
                win_area = 0.0
                for win in resolved.windows:
                    wx, wy, _ = win.position
                    if point_in_polygon((wx, wy), pts_2d):
                        win_area += win.width * win.height
                    elif win.element.host_wall:
                        hw = resolved.get_element_by_tag(win.element.host_wall)
                        if isinstance(hw, ResolvedWall):
                            mid = (
                                (hw.start_point[0] + hw.end_point[0]) * 0.5,
                                (hw.start_point[1] + hw.end_point[1]) * 0.5,
                            )
                            if point_in_polygon(mid, pts_2d):
                                win_area += win.width * win.height
                ratio = win_area / net_a
                if ratio < rules.min_natural_ventilation_ratio - 1e-4:
                    add_issue(
                        "NATURAL_VENTILATION_RATIO",
                        "Warning",
                        f"ห้อง '{name or sp.tag}' มีช่องแสง/ระบายอากาศ {win_area:.2f} ตร.ม. ({ratio*100:.1f}%) ต่ำกว่าเกณฑ์ {rules.min_natural_ventilation_ratio*100:.1f}%",
                        element_tag=sp.tag,
                        actual=round(ratio, 4),
                        limit=rules.min_natural_ventilation_ratio,
                    )

    # 5. Doors
    if rules.check_door_width:
        for door in resolved.doors:
            if "GATE" in door.tag.upper():
                continue
            if rules.min_door_width_m is not None and door.width < rules.min_door_width_m - 1e-3:
                add_issue(
                    "MIN_DOOR_WIDTH",
                    "Error",
                    f"ประตู '{door.tag}' กว้าง {door.width:.2f} ม. ต่ำกว่าเกณฑ์ {rules.min_door_width_m:.2f} ม.",
                    element_tag=door.tag,
                    actual=round(door.width, 3),
                    limit=rules.min_door_width_m,
                )
            if rules.min_door_height_m is not None and door.height < rules.min_door_height_m - 1e-3:
                add_issue(
                    "MIN_DOOR_HEIGHT",
                    "Error",
                    f"ประตู '{door.tag}' สูง {door.height:.2f} ม. ต่ำกว่าเกณฑ์ {rules.min_door_height_m:.2f} ม.",
                    element_tag=door.tag,
                    actual=round(door.height, 3),
                    limit=rules.min_door_height_m,
                )

    # 6. Stairs
    if rules.check_stairs:
        for st in resolved.stairs:
            w = float(getattr(st.element, "width", 0.0) or 0.0)
            riser = float(getattr(st.element, "riser_height", 0.0) or 0.0)
            tread = float(getattr(st.element, "tread_depth", 0.0) or 0.0)
            if rules.min_stair_width_m is not None and w > 0 and w < rules.min_stair_width_m - 1e-3:
                add_issue(
                    "MIN_STAIR_WIDTH",
                    "Error",
                    f"บันได '{st.tag}' กว้าง {w:.2f} ม. ต่ำกว่าเกณฑ์ {rules.min_stair_width_m:.2f} ม.",
                    element_tag=st.tag,
                    actual=round(w, 3),
                    limit=rules.min_stair_width_m,
                )
            if rules.max_stair_riser_m is not None and riser > rules.max_stair_riser_m + 1e-3:
                add_issue(
                    "MAX_STAIR_RISER",
                    "Error",
                    f"บันได '{st.tag}' ลูกตั้งสูง {riser:.3f} ม. เกินเกณฑ์ {rules.max_stair_riser_m:.2f} ม.",
                    element_tag=st.tag,
                    actual=round(riser, 4),
                    limit=rules.max_stair_riser_m,
                )
            if rules.min_stair_tread_m is not None and tread > 0 and tread < rules.min_stair_tread_m - 1e-3:
                add_issue(
                    "MIN_STAIR_TREAD",
                    "Error",
                    f"บันได '{st.tag}' ลูกนอนกว้าง {tread:.3f} ม. ต่ำกว่าเกณฑ์ {rules.min_stair_tread_m:.2f} ม.",
                    element_tag=st.tag,
                    actual=round(tread, 4),
                    limit=rules.min_stair_tread_m,
                )

    # 7. Structural continuity (floating columns)
    if rules.check_floating_columns:
        topo = check_topological_continuity(resolved)
        for tw in topo:
            if tw.get("type") == "FLOATING_COLUMN":
                add_issue(
                    "STRUCTURAL_FLOATING_COLUMN",
                    "Warning",
                    str(tw.get("message", f"Floating column {tw.get('tag')}")),
                    element_tag=str(tw.get("tag")),
                )

    passed_count = sum(1 for i in issues if i.severity == "Pass")
    warning_count = sum(1 for i in issues if i.severity == "Warning")
    error_count = sum(1 for i in issues if i.severity == "Error")

    return RuleAuditReport(
        profile=rules.profile,
        name=rules.name,
        jurisdiction=rules.jurisdiction,
        reference=rules.reference,
        disclaimer=rules.disclaimer,
        metrics=metrics,
        total_checks=len(issues),
        passed_count=passed_count,
        warning_count=warning_count,
        error_count=error_count,
        issues=issues,
    )
