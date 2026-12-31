"""
Element-by-Element QTO Parity Checker (debim qto_parity).

Compares per-element quantities from ``debim qto`` against:
  1. Embedded IFC4/IFC2X3 ``IfcElementQuantity`` (``Qto_*BaseQuantities``) via
     ``IfcRelDefinesByProperties``.
  2. Optional ``ifcopenshell.geom`` mesh ground-truth volume and surface area
     (when ``compute_mesh_gt=True``).

Reports per-element status:
  - MATCH         : Matched in both IFC and debim QTO within ``rel_tol``.
  - QTO_DIFF      : Matched in both, but one or more quantities diverge beyond ``rel_tol``.
  - NO_QTO_IN_IFC : Element has no comparable QTO in the original IFC.
  - LOST_IN_QTO   : Element has QTO in the original IFC, but is missing from ``debim qto``.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from debim.mesh_parity import _extract_manifest_global_ids


_NON_ELEMENT_QTO_CLASSES: Set[str] = {
    "IfcFeatureElementSubtraction",
    "IfcOpeningElement",
    "IfcOpeningStandardCase",
    "IfcVoidingFeature",
    "IfcProjectionElement",
    "IfcSite",
    "IfcBuilding",
    "IfcBuildingStorey",
    "IfcProject",
    "IfcTypeObject",
    "IfcTypeProduct",
    "IfcElementType",
    "IfcAnnotation",
    "IfcGrid",
    "IfcPort",
    "IfcDistributionPort",
    "IfcVirtualElement",
}


def _is_non_element_qto_class(cls_name: Optional[str]) -> bool:
    """Return True if ``cls_name`` is a non-element IFC class whose QTO is excluded."""
    if not cls_name:
        return False
    if cls_name in _NON_ELEMENT_QTO_CLASSES:
        return True
    if cls_name.startswith("Ifc") and cls_name.endswith("Type"):
        return True
    return False


def _is_decomposed_empty_container(obj: Any) -> bool:
    """Return True if ``obj`` is a decomposed parent container with no own Representation."""
    if obj is None:
        return False
    is_a = getattr(obj, "is_a", None)
    if not callable(is_a):
        return False
    try:
        if not (obj.is_a("IfcCurtainWall") or obj.is_a("IfcElementAssembly")):
            return False
        if getattr(obj, "Representation", None) is not None:
            return False
        decomposed = getattr(obj, "IsDecomposedBy", None) or ()
        return any(getattr(rel, "RelatedObjects", None) for rel in decomposed)
    except Exception:
        return False


def _is_non_element_qto_obj(obj: Any) -> bool:
    """Return True if ``obj`` is a non-element IFC object (opening, spatial container, type, etc.)."""
    if obj is None:
        return False
    if _is_decomposed_empty_container(obj):
        return True
    is_a = getattr(obj, "is_a", None)
    if callable(is_a):
        try:
            for base in (
                "IfcFeatureElementSubtraction",
                "IfcProjectionElement",
                "IfcSite",
                "IfcBuilding",
                "IfcBuildingStorey",
                "IfcProject",
                "IfcTypeObject",
                "IfcAnnotation",
                "IfcGrid",
                "IfcPort",
                "IfcVirtualElement",
            ):
                if obj.is_a(base):
                    return True
            cls_name = obj.is_a()
        except Exception:
            cls_name = None
        return _is_non_element_qto_class(cls_name)
    return _is_non_element_qto_class(getattr(obj, "ifc_class", None))


_VOLUMETRIC_CLASSES: Set[str] = {
    "IFCCOLUMN",
    "IFCBEAM",
    "IFCWALL",
    "IFCWALLSTANDARDCASE",
    "IFCSLAB",
    "IFCFOOTING",
    "IFCSTAIR",
    "IFCSTAIRFLIGHT",
    "IFCPILE",
    "IFCRAMP",
    "IFCMEMBER",
    "IFCPLATE",
    "IFCRETAININGWALL",
}

_AREA_CLASSES: Set[str] = {
    "IFCWALL",
    "IFCWALLSTANDARDCASE",
    "IFCSLAB",
    "IFCROOF",
    "IFCSPACE",
    "IFCCOVERING",
    "IFCCURTAINWALL",
    "IFCDOOR",
    "IFCWINDOW",
    "IFCFOOTING",
}

_VOLUME_PRIORITY = ("NetVolume", "GrossVolume")
_AREA_PRIORITY = (
    "NetArea",
    "NetSideArea",
    "NetFloorArea",
    "GrossArea",
    "GrossSideArea",
    "GrossFloorArea",
    "NetFootprintArea",
    "GrossFootprintArea",
    "CrossSectionArea",
)
_LENGTH_PRIORITY = ("Length", "Height")


@dataclass
class IfcElementQto:
    """Embedded (and optional mesh ground-truth) QTO for a single IFC element."""

    global_id: str
    tag: str
    ifc_class: str
    ifc_tag: Optional[str] = None
    qto_set_name: str = ""
    volume_m3: Optional[float] = None
    net_volume_m3: Optional[float] = None
    gross_volume_m3: Optional[float] = None
    area_m2: Optional[float] = None
    net_area_m2: Optional[float] = None
    gross_area_m2: Optional[float] = None
    net_side_area_m2: Optional[float] = None
    length_m: Optional[float] = None
    mesh_volume_m3: Optional[float] = None
    mesh_area_m2: Optional[float] = None
    quantities: Dict[str, float] = field(default_factory=dict)
    is_decomposed_container: bool = False


@dataclass
class DebimElementQto:
    """Per-element QTO computed by ``debim qto``."""

    tag: str
    ifc_class: str
    storey: str = ""
    material: str = ""
    global_id: Optional[str] = None
    volume_m3: float = 0.0
    area_m2: float = 0.0
    length_m: float = 0.0
    formwork_m2: float = 0.0
    perimeter_m: float = 0.0
    concrete_m3: float = 0.0
    rebar_kg: float = 0.0
    steel_kg: float = 0.0


@dataclass
class QtoParityEntry:
    """Comparison result for a single element."""

    tag: str
    global_id: Optional[str]
    ifc_class: str
    qto_set_name: str = ""
    status: str = "NO_QTO_IN_IFC"  # MATCH | QTO_DIFF | NO_QTO_IN_IFC | LOST_IN_QTO
    ifc_volume_m3: Optional[float] = None
    debim_volume_m3: Optional[float] = None
    volume_rel_diff: Optional[float] = None
    ifc_area_m2: Optional[float] = None
    debim_area_m2: Optional[float] = None
    area_rel_diff: Optional[float] = None
    ifc_length_m: Optional[float] = None
    debim_length_m: Optional[float] = None
    length_rel_diff: Optional[float] = None
    debim_formwork_m2: Optional[float] = None
    volume_source: str = "none"  # embedded | mesh | none
    notes: List[str] = field(default_factory=list)


@dataclass
class QtoParityReport:
    """Aggregate QTO parity report across all matched and unmatched elements."""

    entries: List[QtoParityEntry] = field(default_factory=list)
    rel_tol: float = 0.10
    compute_mesh_gt: bool = False
    total_ifc_volume_m3: float = 0.0
    total_debim_volume_m3: float = 0.0
    total_ifc_area_m2: float = 0.0
    total_debim_area_m2: float = 0.0
    skipped_non_element_qto: Dict[str, int] = field(default_factory=dict)

    @property
    def counts_by_status(self) -> Dict[str, int]:
        counts = {"MATCH": 0, "QTO_DIFF": 0, "NO_QTO_IN_IFC": 0, "LOST_IN_QTO": 0}
        for e in self.entries:
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": {
                "total_elements": len(self.entries),
                "rel_tol": self.rel_tol,
                "compute_mesh_gt": self.compute_mesh_gt,
                "status_counts": self.counts_by_status,
                "skipped_non_element_qto": dict(self.skipped_non_element_qto),
                "total_ifc_volume_m3": round(self.total_ifc_volume_m3, 6),
                "total_debim_volume_m3": round(self.total_debim_volume_m3, 6),
                "total_ifc_area_m2": round(self.total_ifc_area_m2, 6),
                "total_debim_area_m2": round(self.total_debim_area_m2, 6),
            },
            "entries": [
                {
                    "tag": e.tag,
                    "global_id": e.global_id,
                    "class": e.ifc_class,
                    "qto_set_name": e.qto_set_name,
                    "status": e.status,
                    "volume_source": e.volume_source,
                    "ifc_volume_m3": e.ifc_volume_m3,
                    "debim_volume_m3": e.debim_volume_m3,
                    "volume_rel_diff": e.volume_rel_diff,
                    "ifc_area_m2": e.ifc_area_m2,
                    "debim_area_m2": e.debim_area_m2,
                    "area_rel_diff": e.area_rel_diff,
                    "ifc_length_m": e.ifc_length_m,
                    "debim_length_m": e.debim_length_m,
                    "length_rel_diff": e.length_rel_diff,
                    "debim_formwork_m2": e.debim_formwork_m2,
                    "notes": e.notes,
                }
                for e in self.entries
            ],
        }


def _get_unit_scales(ifc_file: Any) -> Tuple[float, float, float]:
    """Return (length_scale, area_scale, volume_scale) to convert IFC units to m, m2, m3."""
    try:
        import ifcopenshell.util.unit as ifc_unit

        len_scale = float(ifc_unit.calculate_unit_scale(ifc_file, "LENGTHUNIT") or 1.0)
        area_scale = float(ifc_unit.calculate_unit_scale(ifc_file, "AREAUNIT") or (len_scale ** 2))
        vol_scale = float(ifc_unit.calculate_unit_scale(ifc_file, "VOLUMEUNIT") or (len_scale ** 3))
        return len_scale, area_scale, vol_scale
    except Exception:
        return 1.0, 1.0, 1.0


def _pick_first_present(quantities: Dict[str, float], priority: Tuple[str, ...]) -> Optional[float]:
    for key in priority:
        if key in quantities:
            return quantities[key]
    return None


def _element_tag_from_ifc(elem: Any) -> str:
    tag = getattr(elem, "Tag", None)
    name = getattr(elem, "Name", None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    if isinstance(tag, str) and tag.strip():
        return tag.strip()
    gid = getattr(elem, "GlobalId", None)
    if isinstance(gid, str) and gid.strip():
        return gid.strip()
    return f"{elem.is_a()}_{elem.id()}"


def count_ifc_qto_elements(
    ifc_path: Path,
    *,
    exclude_non_element_qto: bool = True,
) -> Dict[str, Any]:
    """
    Fast scan of an IFC file to check whether it contains embedded
    ``IfcElementQuantity`` (``Qto_*``) sets and how many elements have them.
    """
    import ifcopenshell

    ifc_path = Path(ifc_path)
    ifc_file = ifcopenshell.open(str(ifc_path))

    qto_sets: Dict[str, int] = {}
    elements_seen: Set[str] = set()
    elements_with_volume: Set[str] = set()
    elements_with_area: Set[str] = set()
    elements_with_length: Set[str] = set()
    qto_set_count = 0

    for rel in ifc_file.by_type("IfcRelDefinesByProperties"):
        prop_def = getattr(rel, "RelatingPropertyDefinition", None)
        if prop_def is None or not prop_def.is_a("IfcElementQuantity"):
            continue
        related = [
            obj
            for obj in (getattr(rel, "RelatedObjects", None) or ())
            if not (exclude_non_element_qto and _is_non_element_qto_obj(obj))
        ]
        if not related:
            continue
        qto_set_count += 1
        set_name = getattr(prop_def, "Name", None) or "UnnamedQto"
        qto_sets[set_name] = qto_sets.get(set_name, 0) + 1

        has_vol = False
        has_area = False
        has_len = False
        for q in getattr(prop_def, "Quantities", None) or ():
            if q.is_a("IfcQuantityVolume") and getattr(q, "VolumeValue", None) is not None:
                has_vol = True
            elif q.is_a("IfcQuantityArea") and getattr(q, "AreaValue", None) is not None:
                has_area = True
            elif q.is_a("IfcQuantityLength") and getattr(q, "LengthValue", None) is not None:
                has_len = True

        for obj in related:
            gid = getattr(obj, "GlobalId", None)
            if not gid:
                continue
            elements_seen.add(gid)
            if has_vol:
                elements_with_volume.add(gid)
            if has_area:
                elements_with_area.add(gid)
            if has_len:
                elements_with_length.add(gid)

    return {
        "ifc_path": str(ifc_path),
        "has_qto": qto_set_count > 0 and len(elements_seen) > 0,
        "qto_set_count": qto_set_count,
        "element_count": len(elements_seen),
        "elements_with_volume": len(elements_with_volume),
        "elements_with_area": len(elements_with_area),
        "elements_with_length": len(elements_with_length),
        "qto_sets": qto_sets,
    }


def extract_ifc_embedded_qto(
    ifc_path: Path,
    *,
    exclude_non_element_qto: bool = True,
) -> Dict[str, IfcElementQto]:
    """
    Scan ``IfcRelDefinesByProperties`` -> ``IfcElementQuantity`` in ``ifc_path``
    and return a mapping of ``GlobalId`` -> :class:`IfcElementQto`.
    """
    import ifcopenshell

    ifc_path = Path(ifc_path)
    ifc_file = ifcopenshell.open(str(ifc_path))
    len_scale, area_scale, vol_scale = _get_unit_scales(ifc_file)

    results: Dict[str, IfcElementQto] = {}

    for rel in ifc_file.by_type("IfcRelDefinesByProperties"):
        prop_def = getattr(rel, "RelatingPropertyDefinition", None)
        if prop_def is None or not prop_def.is_a("IfcElementQuantity"):
            continue

        set_name = getattr(prop_def, "Name", None) or ""
        vol_map: Dict[str, float] = {}
        area_map: Dict[str, float] = {}
        len_map: Dict[str, float] = {}
        all_q: Dict[str, float] = {}

        for q in getattr(prop_def, "Quantities", None) or ():
            q_name = getattr(q, "Name", None) or ""
            if q.is_a("IfcQuantityVolume"):
                val = getattr(q, "VolumeValue", None)
                if val is not None:
                    scaled = float(val) * vol_scale
                    vol_map[q_name] = scaled
                    all_q[q_name] = scaled
            elif q.is_a("IfcQuantityArea"):
                val = getattr(q, "AreaValue", None)
                if val is not None:
                    scaled = float(val) * area_scale
                    area_map[q_name] = scaled
                    all_q[q_name] = scaled
            elif q.is_a("IfcQuantityLength"):
                val = getattr(q, "LengthValue", None)
                if val is not None:
                    scaled = float(val) * len_scale
                    len_map[q_name] = scaled
                    all_q[q_name] = scaled

        if not all_q:
            continue

        for obj in getattr(rel, "RelatedObjects", None) or ():
            if exclude_non_element_qto and _is_non_element_qto_obj(obj):
                continue
            gid = getattr(obj, "GlobalId", None)
            if not gid:
                continue

            entry = results.get(gid)
            if entry is None:
                entry = IfcElementQto(
                    global_id=gid,
                    tag=_element_tag_from_ifc(obj),
                    ifc_class=obj.is_a(),
                    qto_set_name=set_name,
                    is_decomposed_container=_is_decomposed_empty_container(obj),
                )
                results[gid] = entry
            elif set_name and (
                not entry.qto_set_name
                or ("BaseQuantities" in set_name and "BaseQuantities" not in entry.qto_set_name)
            ):
                entry.qto_set_name = set_name

            entry.quantities.update(all_q)

            if "NetVolume" in vol_map:
                entry.net_volume_m3 = vol_map["NetVolume"]
            if "GrossVolume" in vol_map:
                entry.gross_volume_m3 = vol_map["GrossVolume"]
            best_vol = _pick_first_present(vol_map, _VOLUME_PRIORITY)
            if best_vol is None and vol_map:
                best_vol = next(iter(vol_map.values()))
            if best_vol is not None and (entry.volume_m3 is None or "NetVolume" in vol_map):
                entry.volume_m3 = best_vol

            if "NetSideArea" not in area_map:
                side_vals = [
                    v
                    for v in (area_map.get("NetSideAreaLeft"), area_map.get("NetSideAreaRight"))
                    if v is not None
                ]
                if side_vals:
                    area_map["NetSideArea"] = max(side_vals)

            if "NetArea" in area_map:
                entry.net_area_m2 = area_map["NetArea"]
            if "GrossArea" in area_map:
                entry.gross_area_m2 = area_map["GrossArea"]
            if "NetSideArea" in area_map:
                entry.net_side_area_m2 = area_map["NetSideArea"]
            best_area = _pick_first_present(area_map, _AREA_PRIORITY)
            if best_area is None and area_map:
                best_area = next(iter(area_map.values()))
            if best_area is not None and (
                entry.area_m2 is None
                or any(k in area_map for k in ("NetArea", "NetSideArea", "NetFloorArea"))
            ):
                entry.area_m2 = best_area

            cls_upper = entry.ifc_class.upper()
            len_priority = (
                ("Width", "Length", "Height")
                if cls_upper in ("IFCDOOR", "IFCWINDOW")
                else _LENGTH_PRIORITY
            )
            best_len = _pick_first_present(len_map, len_priority)
            if best_len is None and len_map:
                best_len = next(iter(len_map.values()))
            if best_len is not None and (
                entry.length_m is None
                or "Length" in len_map
                or (cls_upper in ("IFCDOOR", "IFCWINDOW") and "Width" in len_map)
            ):
                entry.length_m = best_len

    return results


def _default_rust_bin() -> Path:
    return Path(__file__).parent / "_bin" / ("debim.exe" if sys.platform == "win32" else "debim")


def _debim_volume_from_rust_item(item: Dict[str, Any]) -> float:
    net_vol = item.get("net_volume_m3")
    if net_vol is not None and float(net_vol) > 0.0:
        return float(net_vol)
    concrete = float(item.get("concrete_m3") or 0.0)
    if concrete > 0.0:
        return concrete
    steel_kg = float(item.get("steel_kg") or 0.0)
    cls = str(item.get("class") or "")
    if steel_kg > 0.0 and cls != "IfcRoof":
        mat = str(item.get("material") or "").upper()
        density = 2700.0 if ("ALUM" in mat or "METAL" in mat) and "STEEL" not in mat else 7850.0
        return steel_kg / density
    return 0.0


def _extract_manifest_tag_gid_lists(manifest_path: Path) -> Dict[str, List[str]]:
    """Read a .debim YAML manifest and map element tag -> ordered list of IFC GlobalIds."""
    import re

    guid_re = re.compile(r"^[0-9A-Za-z_$]{22}$")
    tag_to_gids: Dict[str, List[str]] = {}
    try:
        import yaml

        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except Exception:
        return tag_to_gids

    def _walk(items: Any) -> None:
        if not isinstance(items, list):
            return
        for el in items:
            if not isinstance(el, dict):
                continue
            tag = el.get("tag")
            gid = el.get("global_id") or el.get("GlobalId")
            if not gid:
                src = el.get("source")
                if isinstance(src, str) and src:
                    if "#" in src:
                        cand = src.rsplit("#", 1)[-1].strip()
                        if guid_re.match(cand):
                            gid = cand
                    if not gid and "/" in src:
                        cand = src.rsplit("/", 1)[-1].strip()
                        if guid_re.match(cand):
                            gid = cand
            if isinstance(tag, str) and tag and isinstance(gid, str) and gid:
                tag_to_gids.setdefault(tag, []).append(gid)
            children = el.get("children")
            if children:
                _walk(children)

    _walk(data.get("elements"))
    return tag_to_gids


def _pop_gid_for_tag(
    tag: str,
    tag_to_gids: Dict[str, List[str]],
    tag_cursors: Dict[str, int],
    fallback_gid: Optional[str] = None,
) -> Optional[str]:
    if fallback_gid:
        return fallback_gid
    gids = tag_to_gids.get(tag)
    if not gids:
        return None
    idx = tag_cursors.get(tag, 0)
    tag_cursors[tag] = idx + 1
    if idx < len(gids):
        return gids[idx]
    return gids[0]


def _debim_qto_from_python(
    manifest_path: Path,
    tag_to_gids: Dict[str, List[str]],
) -> List[DebimElementQto]:
    from debim.qto import calculate_qto

    report = calculate_qto(manifest_path)
    out: List[DebimElementQto] = []
    tag_cursors: Dict[str, int] = {}
    for el in report.elements:
        area = 0.0
        if el.wall_finishes is not None:
            area = float(getattr(el.wall_finishes, "net_wall_area", 0.0) or 0.0)
        elif el.slab_finishes is not None:
            area = float(getattr(el.slab_finishes, "slab_area", 0.0) or 0.0)
        elif el.roof is not None:
            area = float(getattr(el.roof, "roof_area", 0.0) or 0.0)
        elif el.space is not None:
            area = float(getattr(el.space, "area", 0.0) or 0.0)
        elif el.covering is not None:
            area = float(getattr(el.covering, "area", 0.0) or 0.0)
        elif el.curtain_wall is not None:
            area = float(getattr(el.curtain_wall, "facade_area", 0.0) or 0.0)
        elif el.plate is not None:
            area = float(getattr(el.plate, "area", 0.0) or 0.0)
        elif el.wall_masonry_area > 0.0:
            area = float(el.wall_masonry_area)

        conc = float(el.concrete_volume or 0.0)
        steel = float(el.structural_steel_weight or 0.0)
        timber = float(el.timber_volume or 0.0)
        vol = conc if conc > 0.0 else (timber if timber > 0.0 else (steel / 7850.0 if steel > 0.0 else 0.0))

        out.append(
            DebimElementQto(
                tag=el.tag,
                ifc_class=el.element_class,
                storey="",
                material=el.material or "",
                global_id=_pop_gid_for_tag(el.tag, tag_to_gids, tag_cursors),
                volume_m3=vol,
                area_m2=area,
                length_m=float(el.length or 0.0),
                formwork_m2=float(el.formwork_area or 0.0),
                perimeter_m=0.0,
                concrete_m3=conc,
                rebar_kg=float(el.total_rebar_weight or 0.0),
                steel_kg=steel,
            )
        )
    return out


def extract_debim_qto(
    manifest_path: Path,
    *,
    rust_bin: Optional[Path] = None,
) -> List[DebimElementQto]:
    """
    Run ``debim qto -m <manifest> --format json`` (falling back to Python
    ``calculate_qto`` if the Rust binary is unavailable) and return a list of
    :class:`DebimElementQto` enriched with ``global_id`` from the manifest
    (preserving duplicate tags 1-to-1).
    """
    manifest_path = Path(manifest_path)
    tag_to_gids = _extract_manifest_tag_gid_lists(manifest_path)
    if not tag_to_gids:
        single_map = _extract_manifest_global_ids(manifest_path)
        tag_to_gids = {k: [v] for k, v in single_map.items()}

    bin_path = rust_bin if rust_bin is not None else _default_rust_bin()
    if bin_path.exists():
        try:
            proc = subprocess.run(
                [str(bin_path), "qto", "-m", str(manifest_path), "--format", "json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            payload = json.loads(proc.stdout)
            out: List[DebimElementQto] = []
            tag_cursors: Dict[str, int] = {}
            for item in payload.get("items") or []:
                tag = item.get("tag")
                if not tag:
                    continue
                net_area = item.get("net_area_m2")
                area_m2 = (
                    float(net_area)
                    if net_area is not None and float(net_area) > 0.0
                    else float(item.get("area_m2") or 0.0)
                )
                gid = _pop_gid_for_tag(
                    tag,
                    tag_to_gids,
                    tag_cursors,
                    fallback_gid=item.get("global_id"),
                )
                out.append(
                    DebimElementQto(
                        tag=tag,
                        ifc_class=str(item.get("class") or ""),
                        storey=str(item.get("storey") or ""),
                        material=str(item.get("material") or ""),
                        global_id=gid,
                        volume_m3=_debim_volume_from_rust_item(item),
                        area_m2=area_m2,
                        length_m=float(item.get("length_m") or 0.0),
                        formwork_m2=float(item.get("formwork_m2") or 0.0),
                        perimeter_m=float(item.get("perimeter_m") or 0.0),
                        concrete_m3=float(item.get("concrete_m3") or 0.0),
                        rebar_kg=float(item.get("rebar_kg") or 0.0),
                        steel_kg=float(item.get("steel_kg") or 0.0),
                    )
                )
            return out
        except Exception:
            pass

    return _debim_qto_from_python(manifest_path, tag_to_gids)


def extract_debim_qto_by_tag(
    manifest_path: Path,
    *,
    rust_bin: Optional[Path] = None,
) -> Dict[str, DebimElementQto]:
    """
    Run ``debim qto -m <manifest> --format json`` (falling back to Python
    ``calculate_qto`` if the Rust binary is unavailable) and return a mapping
    of ``tag`` -> :class:`DebimElementQto` enriched with ``global_id``.
    """
    return {item.tag: item for item in extract_debim_qto(manifest_path, rust_bin=rust_bin)}


def _compute_mesh_volume_and_area(
    elem: Any,
    geom_settings: Any,
) -> Tuple[Optional[float], Optional[float]]:
    """Tessellate an IFC element via ``ifcopenshell.geom`` and return (volume_m3, surface_area_m2)."""
    import ifcopenshell.geom

    try:
        shape = ifcopenshell.geom.create_shape(geom_settings, elem)
    except Exception:
        return None, None

    geom = shape.geometry
    verts = geom.verts
    faces = geom.faces
    if not verts or not faces or len(faces) < 3:
        return None, None

    signed_vol_6 = 0.0
    total_area_2 = 0.0

    for idx in range(0, len(faces), 3):
        i0 = faces[idx] * 3
        i1 = faces[idx + 1] * 3
        i2 = faces[idx + 2] * 3

        x0, y0, z0 = verts[i0], verts[i0 + 1], verts[i0 + 2]
        x1, y1, z1 = verts[i1], verts[i1 + 1], verts[i1 + 2]
        x2, y2, z2 = verts[i2], verts[i2 + 1], verts[i2 + 2]

        # v0 . (v1 x v2)
        cx = y1 * z2 - z1 * y2
        cy = z1 * x2 - x1 * z2
        cz = x1 * y2 - y1 * x2
        signed_vol_6 += x0 * cx + y0 * cy + z0 * cz

        # |(v1 - v0) x (v2 - v0)|
        ax, ay, az = x1 - x0, y1 - y0, z1 - z0
        bx, by, bz = x2 - x0, y2 - y0, z2 - z0
        nx = ay * bz - az * by
        ny = az * bx - ax * bz
        nz = ax * by - ay * bx
        total_area_2 += math.sqrt(nx * nx + ny * ny + nz * nz)

    return abs(signed_vol_6) / 6.0, total_area_2 / 2.0


def _rel_diff(a: float, b: float) -> float:
    if abs(a - b) <= 1e-4:
        return 0.0
    denom = max(abs(a), abs(b))
    if denom <= 1e-9:
        return 0.0
    return abs(a - b) / denom


def _compute_mesh_via_rust_csg(
    manifest_path: Path,
) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
    """Compute mesh volume & surface area using pure-Rust ``debim._core`` CSG tessellator
    when ``ifcopenshell.geom`` is not installed."""
    try:
        from debim import _core as _rust_core  # type: ignore
    except ImportError:
        return {}
    if not hasattr(_rust_core, "tessellate_box_json"):
        return {}

    from debim.resolver import resolve_manifest
    from debim.schema import load_manifest

    manifest = load_manifest(manifest_path)
    resolved = resolve_manifest(manifest)
    out: Dict[str, Tuple[Optional[float], Optional[float]]] = {}

    # Columns
    for col in resolved.columns:
        tag = getattr(col, "tag", None)
        if not tag:
            continue
        prof = getattr(col, "profile", None)
        shape = str(getattr(prof, "shape", "BOX")).upper()
        height = float(getattr(col, "height", 0.0) or 0.0)
        if height <= 0.0:
            continue
        if shape in ("CIRCLE", "CIRCULAR", "ROUND") and getattr(prof, "radius", None):
            r = float(prof.radius)
            res = json.loads(_rust_core.tessellate_cylinder_json(r, height, 32))
        else:
            w = float(getattr(prof, "width", 0.0) or 0.0)
            d = float(getattr(prof, "depth", 0.0) or w)
            if w <= 0.0 or d <= 0.0:
                continue
            res = json.loads(_rust_core.tessellate_box_json(w, d, height))
        out[tag] = (float(res["volume"]), float(res["surface_area"]))

    # Beams
    for beam in resolved.beams:
        tag = getattr(beam, "tag", None)
        if not tag:
            continue
        length = float(getattr(beam, "length", 0.0) or 0.0)
        prof = getattr(beam, "profile", None)
        w = float(getattr(prof, "width", 0.0) or 0.0)
        d = float(getattr(prof, "depth", 0.0) or 0.0)
        if length <= 0.0 or w <= 0.0 or d <= 0.0:
            continue
        res = json.loads(_rust_core.tessellate_box_json(length, w, d))
        out[tag] = (float(res["volume"]), float(res["surface_area"]))

    # Walls (with openings via coordinate-compressed CSG)
    openings_by_wall: Dict[str, List[List[float]]] = {}
    for op in list(resolved.doors) + list(resolved.windows):
        host = getattr(op, "host_wall", None)
        if not host:
            continue
        ow = float(getattr(op, "width", 0.0) or 0.0)
        oh = float(getattr(op, "height", 0.0) or 0.0)
        s = float(getattr(op, "offset_distance", 0.0) or 0.0)
        sill = float(getattr(op, "sill_height", 0.0) or 0.0)
        if ow > 0.0 and oh > 0.0:
            openings_by_wall.setdefault(host, []).append([s, sill, ow, oh])

    for wall in resolved.walls:
        tag = getattr(wall, "tag", None)
        if not tag:
            continue
        length = float(getattr(wall, "length", 0.0) or 0.0)
        thickness = float(getattr(wall, "thickness", 0.0) or 0.0)
        height = float(getattr(wall, "height", 0.0) or 0.0)
        if length <= 0.0 or thickness <= 0.0 or height <= 0.0:
            continue
        ops_json = json.dumps(openings_by_wall.get(tag, []))
        res = json.loads(_rust_core.tessellate_box_with_openings_json(length, thickness, height, ops_json))
        out[tag] = (float(res["volume"]), float(res["surface_area"]))

    # Slabs
    for slab in resolved.slabs:
        tag = getattr(slab, "tag", None)
        if not tag:
            continue
        thickness = float(getattr(slab, "thickness", 0.0) or 0.0)
        pts = getattr(slab, "polygon", None) or getattr(slab, "boundary_points", None)
        if thickness <= 0.0 or not pts or len(pts) < 3:
            continue
        poly_json = json.dumps([[float(p[0]), float(p[1])] for p in pts])
        res = json.loads(_rust_core.tessellate_extruded_polygon_json(poly_json, thickness))
        out[tag] = (float(res["volume"]), float(res["surface_area"]))

    return out


def compare_qto_parity(
    orig_ifc_path: Path,
    manifest_path: Path,
    *,
    compute_mesh_gt: bool = False,
    rel_tol: float = 0.10,
    rust_bin: Optional[Path] = None,
) -> QtoParityReport:
    """
    Compare original IFC element quantities (embedded ``IfcElementQuantity`` and/or
    ``ifcopenshell.geom`` mesh ground truth when ``compute_mesh_gt=True``, falling back
    to pure-Rust ``debim._core`` CSG tessellation when ``ifcopenshell`` is unavailable)
    against ``debim qto`` output for ``manifest_path``.

    Elements are matched by ``GlobalId`` first, then by ``tag``.
    """
    orig_ifc_path = Path(orig_ifc_path)
    manifest_path = Path(manifest_path)

    ifc_qto_by_gid = extract_ifc_embedded_qto(orig_ifc_path, exclude_non_element_qto=False)
    debim_items = extract_debim_qto(manifest_path, rust_bin=rust_bin)

    if compute_mesh_gt:
        try:
            import ifcopenshell  # type: ignore
            import ifcopenshell.geom  # type: ignore
        except ImportError:
            csg_by_tag = _compute_mesh_via_rust_csg(manifest_path)
            for tag, (mesh_vol, mesh_area) in csg_by_tag.items():
                existing = next((v for v in ifc_qto_by_gid.values() if v.tag == tag), None)
                if existing is not None:
                    existing.mesh_volume_m3 = mesh_vol
                    existing.mesh_area_m2 = mesh_area
        else:
            ifc_file = ifcopenshell.open(str(orig_ifc_path))
            geom_settings = ifcopenshell.geom.settings()
            geom_settings.set(geom_settings.USE_WORLD_COORDS, True)

            for prod in ifc_file.by_type("IfcProduct"):
                if _is_non_element_qto_obj(prod):
                    continue
                if getattr(prod, "Representation", None) is None:
                    continue
                gid = getattr(prod, "GlobalId", None)
                if not gid:
                    continue
                mesh_vol, mesh_area = _compute_mesh_volume_and_area(prod, geom_settings)
                if mesh_vol is None and mesh_area is None:
                    continue
                existing = ifc_qto_by_gid.get(gid)
                if existing is None:
                    raw_tag = getattr(prod, "Tag", None)
                    existing = IfcElementQto(
                        global_id=gid,
                        tag=_element_tag_from_ifc(prod),
                        ifc_class=prod.is_a(),
                        ifc_tag=raw_tag.strip() if isinstance(raw_tag, str) and raw_tag.strip() else None,
                    )
                    ifc_qto_by_gid[gid] = existing
                elif existing.ifc_tag is None:
                    raw_tag = getattr(prod, "Tag", None)
                    if isinstance(raw_tag, str) and raw_tag.strip():
                        existing.ifc_tag = raw_tag.strip()
                existing.mesh_volume_m3 = mesh_vol
                existing.mesh_area_m2 = mesh_area

    # Build lookup indexes for debim_items: GlobalId first, then tag
    gid_to_debim_idx: Dict[str, int] = {}
    tag_to_debim_indices: Dict[str, List[int]] = {}
    for idx, d_item in enumerate(debim_items):
        if d_item.global_id and d_item.global_id not in gid_to_debim_idx:
            gid_to_debim_idx[d_item.global_id] = idx
        tag_to_debim_indices.setdefault(d_item.tag, []).append(idx)

    report = QtoParityReport(rel_tol=rel_tol, compute_mesh_gt=compute_mesh_gt)

    # Partition out non-element QTOs (e.g. IfcOpeningElement, IfcBuildingStorey, IfcTypeObject)
    sorted_ifc = sorted(ifc_qto_by_gid.items(), key=lambda kv: (kv[1].tag, kv[0]))
    element_ifc_items: List[Tuple[str, IfcElementQto]] = []
    for gid, orig in sorted_ifc:
        if _is_non_element_qto_class(orig.ifc_class) or orig.is_decomposed_container:
            report.skipped_non_element_qto[orig.ifc_class] = (
                report.skipped_non_element_qto.get(orig.ifc_class, 0) + 1
            )
            continue
        element_ifc_items.append((gid, orig))

    # First pass: strictly match by GlobalId 1-to-1 so duplicate tags never steal a GlobalId match
    gid_matched_idx: Dict[str, int] = {}
    claimed_indices: Set[int] = set()
    for gid, _orig in element_ifc_items:
        cand_idx = gid_to_debim_idx.get(gid)
        if cand_idx is not None and cand_idx not in claimed_indices:
            gid_matched_idx[gid] = cand_idx
            claimed_indices.add(cand_idx)

    # Second pass: resolve remaining by tag fallback and compute parity
    for gid, orig in element_ifc_items:
        matched_idx = gid_matched_idx.get(gid)
        if matched_idx is None:
            orig_cls = orig.ifc_class.upper()
            cands = [i for i in tag_to_debim_indices.get(orig.tag, ()) if i not in claimed_indices]
            if not cands and orig.ifc_tag:
                cands = [i for i in tag_to_debim_indices.get(orig.ifc_tag, ()) if i not in claimed_indices]
            if cands:
                # Prefer same IFC class when falling back to tag
                same_cls = [i for i in cands if debim_items[i].ifc_class.upper() == orig_cls]
                matched_idx = same_cls[0] if same_cls else cands[0]
                claimed_indices.add(matched_idx)

        # Determine IFC reference volume & area
        ifc_vol: Optional[float] = None
        vol_source = "none"
        if orig.volume_m3 is not None:
            ifc_vol = orig.volume_m3
            vol_source = "embedded"
        elif compute_mesh_gt and orig.mesh_volume_m3 is not None:
            ifc_vol = orig.mesh_volume_m3
            vol_source = "mesh"

        ifc_area: Optional[float] = orig.area_m2
        ifc_len: Optional[float] = orig.length_m

        if matched_idx is None:
            has_ifc_qto = (ifc_vol is not None) or (ifc_area is not None) or (ifc_len is not None)
            status = "LOST_IN_QTO" if has_ifc_qto else "NO_QTO_IN_IFC"
            report.entries.append(
                QtoParityEntry(
                    tag=orig.tag,
                    global_id=gid,
                    ifc_class=orig.ifc_class,
                    qto_set_name=orig.qto_set_name,
                    status=status,
                    ifc_volume_m3=ifc_vol,
                    ifc_area_m2=ifc_area,
                    ifc_length_m=ifc_len,
                    volume_source=vol_source,
                    notes=["Present in IFC but missing from debim qto"] if has_ifc_qto else [],
                )
            )
            if ifc_vol is not None:
                report.total_ifc_volume_m3 += ifc_vol
            if ifc_area is not None:
                report.total_ifc_area_m2 += ifc_area
            continue

        deb = debim_items[matched_idx]

        cls_upper = (deb.ifc_class or orig.ifc_class).upper()
        notes: List[str] = []
        diffs: List[float] = []

        vol_diff: Optional[float] = None
        if ifc_vol is not None and cls_upper in _VOLUMETRIC_CLASSES:
            vol_diff = _rel_diff(ifc_vol, deb.volume_m3)
            diffs.append(vol_diff)
            if vol_diff > rel_tol:
                notes.append(f"volume diff {vol_diff:.1%} (ifc={ifc_vol:.4f}, debim={deb.volume_m3:.4f})")

        area_diff: Optional[float] = None
        if ifc_area is not None and cls_upper in _AREA_CLASSES:
            area_diff = _rel_diff(ifc_area, deb.area_m2)
            diffs.append(area_diff)
            if area_diff > rel_tol:
                notes.append(f"area diff {area_diff:.1%} (ifc={ifc_area:.4f}, debim={deb.area_m2:.4f})")

        len_diff: Optional[float] = None
        if ifc_len is not None and deb.length_m > 0.0:
            len_diff = _rel_diff(ifc_len, deb.length_m)
            diffs.append(len_diff)
            if len_diff > rel_tol:
                notes.append(f"length diff {len_diff:.1%} (ifc={ifc_len:.4f}, debim={deb.length_m:.4f})")

        if not diffs:
            status = "NO_QTO_IN_IFC"
        elif any(d > rel_tol for d in diffs):
            status = "QTO_DIFF"
        else:
            status = "MATCH"

        report.entries.append(
            QtoParityEntry(
                tag=deb.tag,
                global_id=gid,
                ifc_class=deb.ifc_class or orig.ifc_class,
                qto_set_name=orig.qto_set_name,
                status=status,
                ifc_volume_m3=ifc_vol,
                debim_volume_m3=deb.volume_m3,
                volume_rel_diff=vol_diff,
                ifc_area_m2=ifc_area,
                debim_area_m2=deb.area_m2,
                area_rel_diff=area_diff,
                ifc_length_m=ifc_len,
                debim_length_m=deb.length_m,
                length_rel_diff=len_diff,
                debim_formwork_m2=deb.formwork_m2,
                volume_source=vol_source,
                notes=notes,
            )
        )
        if ifc_vol is not None:
            report.total_ifc_volume_m3 += ifc_vol
        report.total_debim_volume_m3 += deb.volume_m3
        if ifc_area is not None:
            report.total_ifc_area_m2 += ifc_area
        report.total_debim_area_m2 += deb.area_m2

    # Remaining debim elements that had no IFC QTO entry
    for idx, deb in enumerate(debim_items):
        if idx in claimed_indices:
            continue
        report.entries.append(
            QtoParityEntry(
                tag=deb.tag,
                global_id=deb.global_id,
                ifc_class=deb.ifc_class,
                status="NO_QTO_IN_IFC",
                debim_volume_m3=deb.volume_m3,
                debim_area_m2=deb.area_m2,
                debim_length_m=deb.length_m,
                debim_formwork_m2=deb.formwork_m2,
                volume_source="none",
                notes=["No embedded QTO found in original IFC"],
            )
        )
        report.total_debim_volume_m3 += deb.volume_m3
        report.total_debim_area_m2 += deb.area_m2

    return report
