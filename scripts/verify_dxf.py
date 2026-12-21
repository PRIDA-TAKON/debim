#!/usr/bin/env python3
"""
Automated 5-Metric DXF Verifier for debim v2.3.0.

Checks 5 deterministic verification dimensions using ezdxf:
  1. Entity / Tag count parity (reads DEBIM appid XDATA `tag` if present;
     gracefully reports when XDATA is missing)
  2. 2D BBox & Centroid parity against an optional .debim manifest or JSON
     reference (default tolerance: 0.005 m / 5 mm)
  3. 2D Complexity (primitive counts: LINE, ARC, CIRCLE, LWPOLYLINE vertices,
     HATCH, INSERT, etc.) & footprint area / total length sanity
  4. Layer & Block integrity (optional --strict-layers flags entities on layer
     "0", and verifies every INSERT references an existing block in doc.blocks)
  5. CAD File Sanity (doc.audit(), NaN/Inf check, extreme coordinates > 1e6)

Usage:
  python scripts/verify_dxf.py --dxf path/to/file.dxf [--report out.json]
  python scripts/verify_dxf.py --dir path/to/dxf_dir [--strict-layers] [--report report.json]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import ezdxf
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity

DEBIM_APPID = "DEBIM"
DEFAULT_TOL = 0.005
DEFAULT_EXTREME_THRESHOLD = 1e6
DEFAULT_REL_AREA_LEN_TOL = 0.01  # +/- 1%

BBox2D = Tuple[float, float, float, float]  # (min_x, min_y, max_x, max_y)
Point2D = Tuple[float, float]


def _extract_debim_tag(entity: DXFEntity) -> Optional[str]:
    """Extract element `tag` from DEBIM appid XDATA if present."""
    if not entity.has_xdata(DEBIM_APPID):
        return None
    try:
        tags = entity.get_xdata(DEBIM_APPID)
    except Exception:
        return None

    for code, value in tags:
        if code != 1000:
            continue
        text = str(value).strip()
        if not text:
            continue
        if text.startswith("tag="):
            candidate = text[4:].strip()
            return candidate or None
        if text.startswith("tag:"):
            candidate = text[4:].strip()
            return candidate or None
        return text
    return None


def _shoelace_area(points: Sequence[Point2D]) -> float:
    """Compute unsigned polygon area using the shoelace formula."""
    n = len(points)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return abs(total) * 0.5


def _arc_sweep_radians(start_deg: float, end_deg: float) -> float:
    """Compute counter-clockwise arc sweep in radians (0, 2*pi]."""
    sweep = (end_deg - start_deg) % 360.0
    if sweep == 0.0 and start_deg != end_deg:
        sweep = 360.0
    return math.radians(sweep)


def _angle_in_arc_ccw(angle_deg: float, start_deg: float, end_deg: float) -> bool:
    """Return True if angle_deg lies within the CCW arc [start_deg, end_deg]."""
    a = angle_deg % 360.0
    s = start_deg % 360.0
    e = end_deg % 360.0
    if s <= e:
        return s <= a <= e
    return a >= s or a <= e


def _inspect_coord(
    x: float,
    y: float,
    extreme_threshold: float,
    nan_inf_hits: List[str],
    extreme_hits: List[str],
    label: str,
) -> bool:
    """Validate a single 2D coordinate. Returns True if finite."""
    if not (math.isfinite(x) and math.isfinite(y)):
        if len(nan_inf_hits) < 20:
            nan_inf_hits.append(f"{label}: ({x}, {y})")
        return False
    if abs(x) > extreme_threshold or abs(y) > extreme_threshold:
        if len(extreme_hits) < 20:
            extreme_hits.append(f"{label}: ({x:.3f}, {y:.3f})")
    return True


def _extract_entity_geometry(
    entity: DXFEntity,
    extreme_threshold: float,
    nan_inf_hits: List[str],
    extreme_hits: List[str],
) -> Tuple[List[Point2D], float, float, int]:
    """
    Extract 2D points, length, area, and vertex count from a DXF entity.

    Returns: (points, length, area, lwpoly_or_poly_vertex_count)
    """
    dxftype = entity.dxftype()
    pts: List[Point2D] = []
    length = 0.0
    area = 0.0
    vert_count = 0
    label = f"{dxftype}:{getattr(entity.dxf, 'handle', '?')}"

    def add_pt(x_val: Any, y_val: Any) -> Optional[Point2D]:
        try:
            xf = float(x_val)
            yf = float(y_val)
        except (TypeError, ValueError):
            if len(nan_inf_hits) < 20:
                nan_inf_hits.append(f"{label}: non-numeric ({x_val}, {y_val})")
            return None
        if _inspect_coord(xf, yf, extreme_threshold, nan_inf_hits, extreme_hits, label):
            pt = (xf, yf)
            pts.append(pt)
            return pt
        return None

    try:
        if dxftype == "LINE":
            p0 = add_pt(entity.dxf.start.x, entity.dxf.start.y)
            p1 = add_pt(entity.dxf.end.x, entity.dxf.end.y)
            if p0 and p1:
                length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])

        elif dxftype == "CIRCLE":
            c = add_pt(entity.dxf.center.x, entity.dxf.center.y)
            r = float(entity.dxf.radius)
            if not math.isfinite(r):
                if len(nan_inf_hits) < 20:
                    nan_inf_hits.append(f"{label}: radius={r}")
            elif c is not None:
                rr = abs(r)
                add_pt(c[0] - rr, c[1] - rr)
                add_pt(c[0] + rr, c[1] + rr)
                length = 2.0 * math.pi * rr
                area = math.pi * rr * rr

        elif dxftype == "ARC":
            c = add_pt(entity.dxf.center.x, entity.dxf.center.y)
            r = float(entity.dxf.radius)
            start_deg = float(entity.dxf.start_angle)
            end_deg = float(entity.dxf.end_angle)
            if not (math.isfinite(r) and math.isfinite(start_deg) and math.isfinite(end_deg)):
                if len(nan_inf_hits) < 20:
                    nan_inf_hits.append(f"{label}: arc params=({r}, {start_deg}, {end_deg})")
            elif c is not None:
                rr = abs(r)
                sr = math.radians(start_deg)
                er = math.radians(end_deg)
                add_pt(c[0] + rr * math.cos(sr), c[1] + rr * math.sin(sr))
                add_pt(c[0] + rr * math.cos(er), c[1] + rr * math.sin(er))
                for cardinal in (0.0, 90.0, 180.0, 270.0):
                    if _angle_in_arc_ccw(cardinal, start_deg, end_deg):
                        cr = math.radians(cardinal)
                        add_pt(c[0] + rr * math.cos(cr), c[1] + rr * math.sin(cr))
                length = rr * _arc_sweep_radians(start_deg, end_deg)

        elif dxftype == "LWPOLYLINE":
            raw_pts = list(entity.get_points("xy"))
            vert_count = len(raw_pts)
            poly_pts: List[Point2D] = []
            for x_val, y_val in raw_pts:
                pt = add_pt(x_val, y_val)
                if pt is not None:
                    poly_pts.append(pt)
            for i in range(len(poly_pts) - 1):
                length += math.hypot(
                    poly_pts[i + 1][0] - poly_pts[i][0],
                    poly_pts[i + 1][1] - poly_pts[i][1],
                )
            if entity.closed and len(poly_pts) >= 2:
                length += math.hypot(
                    poly_pts[0][0] - poly_pts[-1][0],
                    poly_pts[0][1] - poly_pts[-1][1],
                )
                area = _shoelace_area(poly_pts)

        elif dxftype == "POLYLINE":
            raw_pts = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
            vert_count = len(raw_pts)
            poly_pts = []
            for x_val, y_val in raw_pts:
                pt = add_pt(x_val, y_val)
                if pt is not None:
                    poly_pts.append(pt)
            for i in range(len(poly_pts) - 1):
                length += math.hypot(
                    poly_pts[i + 1][0] - poly_pts[i][0],
                    poly_pts[i + 1][1] - poly_pts[i][1],
                )
            if entity.is_closed and len(poly_pts) >= 2:
                length += math.hypot(
                    poly_pts[0][0] - poly_pts[-1][0],
                    poly_pts[0][1] - poly_pts[-1][1],
                )
                area = _shoelace_area(poly_pts)

        elif dxftype == "POINT":
            add_pt(entity.dxf.location.x, entity.dxf.location.y)

        elif dxftype in ("TEXT", "MTEXT", "INSERT"):
            add_pt(entity.dxf.insert.x, entity.dxf.insert.y)

        elif dxftype == "HATCH":
            for path in entity.paths:
                path_type = path.__class__.__name__
                if path_type == "PolylinePath":
                    poly_pts = []
                    for vx in path.vertices:
                        pt = add_pt(vx[0], vx[1])
                        if pt is not None:
                            poly_pts.append(pt)
                    if len(poly_pts) >= 3:
                        area += _shoelace_area(poly_pts)
                elif path_type == "EdgePath":
                    for edge in path.edges:
                        ename = edge.__class__.__name__
                        if ename == "LineEdge":
                            add_pt(edge.start[0], edge.start[1])
                            add_pt(edge.end[0], edge.end[1])
                        elif ename == "ArcEdge":
                            add_pt(edge.center[0], edge.center[1])

        elif dxftype == "SPLINE":
            for cp in getattr(entity, "control_points", []):
                add_pt(cp[0], cp[1])
            for fp in getattr(entity, "fit_points", []):
                add_pt(fp[0], fp[1])

        elif dxftype == "ELLIPSE":
            c = add_pt(entity.dxf.center.x, entity.dxf.center.y)
            mx, my = float(entity.dxf.major_axis.x), float(entity.dxf.major_axis.y)
            ratio = float(entity.dxf.ratio)
            if c is not None and math.isfinite(mx) and math.isfinite(my) and math.isfinite(ratio):
                a = math.hypot(mx, my)
                b = a * abs(ratio)
                add_pt(c[0] - a, c[1] - b)
                add_pt(c[0] + a, c[1] + b)
                area = math.pi * a * b

        elif dxftype in ("SOLID", "3DFACE", "TRACE"):
            for attr in ("vtx0", "vtx1", "vtx2", "vtx3"):
                if entity.dxf.hasattr(attr):
                    v = getattr(entity.dxf, attr)
                    add_pt(v.x, v.y)

    except Exception:
        # Individual entity geometry errors are still captured via doc.audit()
        pass

    return pts, length, area, vert_count


def _update_bbox(bbox: Optional[BBox2D], pts: Sequence[Point2D]) -> Optional[BBox2D]:
    if not pts:
        return bbox
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    mnx, mxx = min(xs), max(xs)
    mny, mxy = min(ys), max(ys)
    if bbox is None:
        return (mnx, mny, mxx, mxy)
    return (
        min(bbox[0], mnx),
        min(bbox[1], mny),
        max(bbox[2], mxx),
        max(bbox[3], mxy),
    )


def _bbox_centroid(bbox: BBox2D) -> Point2D:
    return ((bbox[0] + bbox[2]) * 0.5, (bbox[1] + bbox[3]) * 0.5)


def _bbox_delta(a: Sequence[float], b: Sequence[float]) -> float:
    return max(abs(float(a[i]) - float(b[i])) for i in range(4))


def _normalize_reference(raw: Dict[str, Any], source: str = "<memory>") -> Dict[str, Any]:
    """Normalize a reference dictionary so `elements` is always a dict keyed by tag."""
    ref: Dict[str, Any] = {
        "source": raw.get("source", source),
        "bbox": raw.get("bbox"),
        "centroid": raw.get("centroid"),
        "total_area": raw.get("total_area"),
        "total_length": raw.get("total_length"),
        "elements": {},
    }
    elements = raw.get("elements")
    if isinstance(elements, list):
        for item in elements:
            if isinstance(item, dict) and item.get("tag"):
                ref["elements"][str(item["tag"])] = item
    elif isinstance(elements, dict):
        for tag, item in elements.items():
            if isinstance(item, dict):
                ref["elements"][str(tag)] = item
    else:
        reserved = {"source", "bbox", "centroid", "total_area", "total_length", "elements"}
        for key, val in raw.items():
            if key not in reserved and isinstance(val, dict):
                ref["elements"][str(key)] = val
    return ref


def _load_json_reference(path: Path) -> Dict[str, Any]:
    """Load a JSON reference file into a normalized dict."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return _normalize_reference(raw, source=str(path))


def _load_manifest_reference(path: Path) -> Dict[str, Any]:
    """Load a .debim / .yaml manifest as a reference (best-effort)."""
    repo_src = Path(__file__).resolve().parent.parent / "src"
    if str(repo_src) not in sys.path:
        sys.path.insert(0, str(repo_src))

    from debim.resolver import resolve_manifest
    from debim.schema import load_manifest

    manifest = load_manifest(str(path))
    resolved = resolve_manifest(manifest)

    elements: Dict[str, Dict[str, Any]] = {}
    overall_bbox: Optional[BBox2D] = None

    for el in getattr(resolved, "elements", []):
        tag = getattr(el, "tag", None)
        if not tag:
            continue
        entry: Dict[str, Any] = {}
        bbox_pts: List[Point2D] = []

        for attr in ("start", "end", "origin", "position"):
            vec = getattr(el, attr, None)
            if vec is not None and len(vec) >= 2:
                bbox_pts.append((float(vec[0]), float(vec[1])))

        boundary = getattr(el, "boundary", None) or getattr(el, "boundary_points", None)
        if boundary:
            for pt in boundary:
                if len(pt) >= 2:
                    bbox_pts.append((float(pt[0]), float(pt[1])))

        if bbox_pts:
            b = _update_bbox(None, bbox_pts)
            if b is not None:
                entry["bbox"] = list(b)
                entry["centroid"] = list(_bbox_centroid(b))
                overall_bbox = _update_bbox(overall_bbox, bbox_pts)
        elements[str(tag)] = entry

    return {
        "source": str(path),
        "bbox": list(overall_bbox) if overall_bbox else None,
        "centroid": list(_bbox_centroid(overall_bbox)) if overall_bbox else None,
        "total_area": None,
        "total_length": None,
        "elements": elements,
    }


def verify_dxf_file(
    dxf_path: Path,
    *,
    reference: Optional[Dict[str, Any]] = None,
    tol: float = DEFAULT_TOL,
    strict_layers: bool = False,
    extreme_threshold: float = DEFAULT_EXTREME_THRESHOLD,
    rel_tol: float = DEFAULT_REL_AREA_LEN_TOL,
) -> Dict[str, Any]:
    """Run all 5 verification metrics on a single DXF file."""
    failure_reasons: List[str] = []
    warnings: List[str] = []
    if reference is not None:
        reference = _normalize_reference(reference)

    try:
        doc: Drawing = ezdxf.readfile(str(dxf_path))
    except Exception as exc:
        return {
            "path": str(dxf_path),
            "status": "failed",
            "passed": False,
            "failure_reasons": ["read_error"],
            "warnings": [],
            "error": str(exc),
            "metrics": {},
        }

    msp = doc.modelspace()

    # Metric accumulators
    primitive_counts: Counter[str] = Counter()
    layer_counts: Counter[str] = Counter()
    lwpoly_vertices = 0
    poly_vertices = 0
    total_length = 0.0
    total_area = 0.0
    total_entities = 0
    geometry_entity_count = 0

    tag_counts: Counter[str] = Counter()
    tag_bboxes: Dict[str, Optional[BBox2D]] = {}
    tag_areas: Counter[str] = Counter()
    tag_lengths: Counter[str] = Counter()
    overall_bbox: Optional[BBox2D] = None

    broken_blocks: List[Dict[str, str]] = []
    layer_zero_entities: List[Dict[str, str]] = []
    nan_inf_hits: List[str] = []
    extreme_hits: List[str] = []

    block_names: Set[str] = {b.name.lower() for b in doc.blocks}

    geometry_types = {
        "LINE", "ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE", "HATCH", "SPLINE", "ELLIPSE"
    }

    for entity in msp:
        total_entities += 1
        dxftype = entity.dxftype()
        primitive_counts[dxftype] += 1
        if dxftype in geometry_types:
            geometry_entity_count += 1

        layer_name = str(getattr(entity.dxf, "layer", "0"))
        layer_counts[layer_name] += 1
        handle = str(getattr(entity.dxf, "handle", "?"))

        if layer_name == "0":
            if len(layer_zero_entities) < 50:
                layer_zero_entities.append({"handle": handle, "type": dxftype})

        if dxftype == "INSERT":
            blk_name = str(getattr(entity.dxf, "name", ""))
            if blk_name.lower() not in block_names:
                broken_blocks.append({"handle": handle, "block": blk_name})

        pts, el_len, el_area, vcount = _extract_entity_geometry(
            entity, extreme_threshold, nan_inf_hits, extreme_hits
        )
        if dxftype == "LWPOLYLINE":
            lwpoly_vertices += vcount
        elif dxftype == "POLYLINE":
            poly_vertices += vcount

        total_length += el_len
        total_area += el_area
        overall_bbox = _update_bbox(overall_bbox, pts)

        tag = _extract_debim_tag(entity)
        if tag is not None:
            tag_counts[tag] += 1
            tag_bboxes[tag] = _update_bbox(tag_bboxes.get(tag), pts)
            tag_areas[tag] += el_area
            tag_lengths[tag] += el_len

    # Check nested INSERTs inside non-layout block definitions
    for block in doc.blocks:
        if block.name.startswith("*Model_Space") or block.name.startswith("*Paper_Space"):
            continue
        for entity in block:
            if entity.dxftype() == "INSERT":
                blk_name = str(getattr(entity.dxf, "name", ""))
                if blk_name.lower() not in block_names:
                    broken_blocks.append({
                        "handle": str(getattr(entity.dxf, "handle", "?")),
                        "block": blk_name,
                        "in_block": block.name,
                    })

    # ------------------------------------------------------------------
    # Metric 1: Entity / Tag Count Parity
    # ------------------------------------------------------------------
    unique_tags = sorted(tag_counts.keys())
    xdata_present = len(unique_tags) > 0
    missing_tags: List[str] = []
    extra_tags: List[str] = []

    if total_entities == 0:
        failure_reasons.append("empty_modelspace")

    if not xdata_present:
        warnings.append("No DEBIM XDATA tags found in modelspace")

    if reference and reference.get("elements"):
        expected_tags = sorted(reference["elements"].keys())
        expected_set = set(expected_tags)
        actual_set = set(unique_tags)
        missing_tags = sorted(expected_set - actual_set)
        extra_tags = sorted(actual_set - expected_set)
        if missing_tags:
            failure_reasons.append("missing_tag")
    else:
        expected_tags = None

    metric_1 = {
        "total_entities": total_entities,
        "xdata_present": xdata_present,
        "unique_tag_count": len(unique_tags),
        "unique_tags_sample": unique_tags[:50],
        "expected_tag_count": len(expected_tags) if expected_tags is not None else None,
        "missing_tags": missing_tags[:50],
        "extra_tags": extra_tags[:50],
    }

    # ------------------------------------------------------------------
    # Metric 2: 2D BBox & Centroid Parity
    # ------------------------------------------------------------------
    overall_centroid = _bbox_centroid(overall_bbox) if overall_bbox else None
    bbox_mismatches: List[Dict[str, Any]] = []
    centroid_mismatches: List[Dict[str, Any]] = []
    reference_checked = False

    if reference:
        ref_bbox = reference.get("bbox")
        if ref_bbox and overall_bbox:
            reference_checked = True
            delta = _bbox_delta(overall_bbox, ref_bbox)
            if delta > tol:
                bbox_mismatches.append({
                    "scope": "overall",
                    "actual": list(overall_bbox),
                    "expected": list(ref_bbox),
                    "max_delta": round(delta, 6),
                })

        ref_centroid = reference.get("centroid")
        if ref_centroid and overall_centroid:
            reference_checked = True
            dist = math.hypot(
                overall_centroid[0] - float(ref_centroid[0]),
                overall_centroid[1] - float(ref_centroid[1]),
            )
            if dist > tol:
                centroid_mismatches.append({
                    "scope": "overall",
                    "actual": list(overall_centroid),
                    "expected": list(ref_centroid),
                    "distance": round(dist, 6),
                })

        for tag, ref_el in reference.get("elements", {}).items():
            actual_b = tag_bboxes.get(tag)
            if actual_b is None:
                continue
            actual_c = _bbox_centroid(actual_b)
            if ref_el.get("bbox"):
                reference_checked = True
                delta = _bbox_delta(actual_b, ref_el["bbox"])
                if delta > tol:
                    bbox_mismatches.append({
                        "scope": f"tag:{tag}",
                        "actual": list(actual_b),
                        "expected": list(ref_el["bbox"]),
                        "max_delta": round(delta, 6),
                    })
            if ref_el.get("centroid"):
                reference_checked = True
                dist = math.hypot(
                    actual_c[0] - float(ref_el["centroid"][0]),
                    actual_c[1] - float(ref_el["centroid"][1]),
                )
                if dist > tol:
                    centroid_mismatches.append({
                        "scope": f"tag:{tag}",
                        "actual": list(actual_c),
                        "expected": list(ref_el["centroid"]),
                        "distance": round(dist, 6),
                    })

        if bbox_mismatches or centroid_mismatches:
            failure_reasons.append("bbox_mismatch")

    metric_2 = {
        "tol": tol,
        "reference_checked": reference_checked,
        "overall_bbox": list(overall_bbox) if overall_bbox else None,
        "overall_centroid": list(overall_centroid) if overall_centroid else None,
        "bbox_mismatches": bbox_mismatches[:50],
        "centroid_mismatches": centroid_mismatches[:50],
    }

    # ------------------------------------------------------------------
    # Metric 3: 2D Complexity & Footprint Area / Total Length Sanity
    # ------------------------------------------------------------------
    footprint_area = 0.0
    if overall_bbox is not None:
        footprint_area = max(0.0, overall_bbox[2] - overall_bbox[0]) * max(
            0.0, overall_bbox[3] - overall_bbox[1]
        )

    if geometry_entity_count > 0 and total_length == 0.0 and total_area == 0.0:
        failure_reasons.append("zero_area")

    area_length_mismatches: List[Dict[str, Any]] = []
    if reference:
        ref_area = reference.get("total_area")
        if isinstance(ref_area, (int, float)) and ref_area > 0:
            diff_ratio = abs(total_area - float(ref_area)) / float(ref_area)
            if diff_ratio > rel_tol:
                area_length_mismatches.append({
                    "scope": "overall_area",
                    "actual": round(total_area, 6),
                    "expected": float(ref_area),
                    "rel_diff": round(diff_ratio, 6),
                })
        ref_len = reference.get("total_length")
        if isinstance(ref_len, (int, float)) and ref_len > 0:
            diff_ratio = abs(total_length - float(ref_len)) / float(ref_len)
            if diff_ratio > rel_tol:
                area_length_mismatches.append({
                    "scope": "overall_length",
                    "actual": round(total_length, 6),
                    "expected": float(ref_len),
                    "rel_diff": round(diff_ratio, 6),
                })
        if area_length_mismatches:
            failure_reasons.append("area_length_mismatch")

    metric_3 = {
        "primitives": {
            "LINE": primitive_counts["LINE"],
            "ARC": primitive_counts["ARC"],
            "CIRCLE": primitive_counts["CIRCLE"],
            "LWPOLYLINE": primitive_counts["LWPOLYLINE"],
            "LWPOLYLINE_VERTICES": lwpoly_vertices,
            "POLYLINE": primitive_counts["POLYLINE"],
            "POLYLINE_VERTICES": poly_vertices,
            "HATCH": primitive_counts["HATCH"],
            "INSERT": primitive_counts["INSERT"],
            "TEXT": primitive_counts["TEXT"],
            "MTEXT": primitive_counts["MTEXT"],
            "DIMENSION": primitive_counts["DIMENSION"],
            "SPLINE": primitive_counts["SPLINE"],
            "ELLIPSE": primitive_counts["ELLIPSE"],
        },
        "total_length": round(total_length, 6),
        "total_area": round(total_area, 6),
        "footprint_area": round(footprint_area, 6),
        "area_length_mismatches": area_length_mismatches[:50],
    }

    # ------------------------------------------------------------------
    # Metric 4: Layer & Block Integrity
    # ------------------------------------------------------------------
    if broken_blocks:
        failure_reasons.append("broken_block")

    layer_zero_count = layer_counts["0"]
    if strict_layers and layer_zero_count > 0:
        failure_reasons.append("layer_zero_entity")
    elif layer_zero_count > 0:
        warnings.append(f"{layer_zero_count} entity(ies) on layer '0'")

    metric_4 = {
        "layer_count": len(layer_counts),
        "layers": dict(sorted(layer_counts.items())),
        "layer_zero_count": layer_zero_count,
        "layer_zero_entities_sample": layer_zero_entities[:20],
        "strict_layers": strict_layers,
        "block_count": len(block_names),
        "broken_block_count": len(broken_blocks),
        "broken_blocks": broken_blocks[:50],
    }

    # ------------------------------------------------------------------
    # Metric 5: CAD File Sanity (doc.audit(), NaN/Inf, Extreme Coords)
    # ------------------------------------------------------------------
    auditor = doc.audit()
    audit_errors = [str(err.message) for err in auditor.errors]
    audit_fixes = [str(fix.message) for fix in auditor.fixes]

    if audit_errors:
        failure_reasons.append("audit_error")
    if nan_inf_hits:
        failure_reasons.append("nan_inf_coord")
    if extreme_hits:
        failure_reasons.append("extreme_coord")

    metric_5 = {
        "audit_error_count": len(audit_errors),
        "audit_fix_count": len(audit_fixes),
        "audit_errors_sample": audit_errors[:20],
        "nan_inf_count": len(nan_inf_hits),
        "nan_inf_sample": nan_inf_hits[:20],
        "extreme_threshold": extreme_threshold,
        "extreme_coord_count": len(extreme_hits),
        "extreme_coords_sample": extreme_hits[:20],
    }

    # Deduplicate failure reasons while preserving order
    unique_reasons = list(dict.fromkeys(failure_reasons))
    passed = len(unique_reasons) == 0

    return {
        "path": str(dxf_path),
        "status": "passed" if passed else "failed",
        "passed": passed,
        "failure_reasons": unique_reasons,
        "warnings": warnings,
        "metrics": {
            "entity_tag": metric_1,
            "bbox_centroid": metric_2,
            "complexity": metric_3,
            "layer_block": metric_4,
            "cad_sanity": metric_5,
        },
    }


def collect_dxf_files(single: Optional[Path], directory: Optional[Path]) -> List[Path]:
    """Collect target DXF files in deterministic sorted order."""
    if single is not None:
        return [single]
    assert directory is not None
    return sorted(p for p in directory.rglob("*.dxf") if p.is_file())


def build_report(
    results: List[Dict[str, Any]],
    *,
    tol: float,
    strict_layers: bool,
) -> Dict[str, Any]:
    """Aggregate per-file results into a clean summary report."""
    passed_count = sum(1 for r in results if r["passed"])
    failed_count = len(results) - passed_count
    reason_counts: Counter[str] = Counter()
    for r in results:
        for reason in r.get("failure_reasons", []):
            reason_counts[reason] += 1

    return {
        "summary": {
            "total": len(results),
            "passed": passed_count,
            "failed": failed_count,
            "tol": tol,
            "strict_layers": strict_layers,
            "failure_reason_counts": dict(sorted(reason_counts.items())),
        },
        "files": results,
    }


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Automated 5-Metric DXF Verifier for debim v2.3.0"
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--dxf", type=Path, help="Single DXF file to verify")
    target.add_argument("--dir", type=Path, help="Directory of DXF files (bulk batch mode)")

    ref_group = parser.add_mutually_exclusive_group(required=False)
    ref_group.add_argument("--manifest", type=Path, help="Optional .debim/.yaml manifest reference")
    ref_group.add_argument("--ref", type=Path, help="Optional JSON reference file")

    parser.add_argument(
        "--tol",
        type=float,
        default=DEFAULT_TOL,
        help=f"BBox/centroid tolerance in DXF units / meters (default: {DEFAULT_TOL})",
    )
    parser.add_argument(
        "--extreme-tol",
        type=float,
        default=DEFAULT_EXTREME_THRESHOLD,
        help=f"Extreme coordinate threshold (default: {DEFAULT_EXTREME_THRESHOLD:.0e})",
    )
    parser.add_argument(
        "--strict-layers",
        action="store_true",
        help="Fail if any modelspace entity is placed on layer '0'",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Write JSON verification report to this path",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    dxf_files = collect_dxf_files(args.dxf, args.dir)
    if not dxf_files:
        print("No DXF files found to verify.", file=sys.stderr)
        return 1

    reference: Optional[Dict[str, Any]] = None
    if args.ref is not None:
        reference = _load_json_reference(args.ref)
    elif args.manifest is not None:
        reference = _load_manifest_reference(args.manifest)

    results = [
        verify_dxf_file(
            path,
            reference=reference,
            tol=args.tol,
            strict_layers=args.strict_layers,
            extreme_threshold=args.extreme_tol,
        )
        for path in dxf_files
    ]

    report = build_report(results, tol=args.tol, strict_layers=args.strict_layers)

    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    s = report["summary"]
    print(
        f"DXF Verification: {s['passed']}/{s['total']} passed, {s['failed']} failed"
        + (f" | reasons: {s['failure_reason_counts']}" if s["failure_reason_counts"] else "")
    )
    return 0 if s["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
