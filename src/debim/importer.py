"""
IFC Importer for debim.
Parses buildingSMART IFC4 / IFC2X3 files via IfcOpenShell
and converts them into declarative ProjectManifest (project.yaml) for QTO & Cost estimation.
"""

from pathlib import Path
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple, Union
import yaml

from debim.schema import (
    BoxProfile,
    ColumnPlacement,
    ColumnReinforcement,
    BeamPlacement,
    BeamReinforcement,
    ChimneyPlacement,
    CoveringPlacement,
    Dimensions,
    EnergyConversionPlacement,
    FlowMovingPlacement,
    FurniturePlacement,
    IfcBeam,
    IfcChimney,
    IfcColumn,
    IfcCovering,
    IfcCustomElement,
    IfcEnergyConversionDevice,
    IfcFlowMovingDevice,
    IfcFlowController,
    CustomElementPlacement,
    IfcDoor,
    IfcFurnishingElement,
    IfcFurniture,
    IfcRoof,
    IfcSlab,
    IfcSpace,
    IfcWall,
    IfcWindow,
    RoofCoveringConfig,
    RoofPlacement,
    WallPlacement,
    SlabPlacement,
    SpacePlacement,
    TerminalPlacement,
    TerminalDimensions,
    Material,
    ProjectInfo,
    ProjectManifest,
    SpatialStructure,
    Storey,
    Grids,
    Units,
)


import math
import numpy as np


def _extract_euler_angles(mat: Any) -> Optional[Tuple[float, float, float]]:
    """Extract Euler angles (rx, ry, rz) in radians from a 3x3 or 4x4 transformation matrix."""
    try:
        R = mat[:3, :3]
        sy = math.sqrt(R[0, 0] * R[0, 0] + R[1, 0] * R[1, 0])
        singular = sy < 1e-6
        if not singular:
            rx = math.atan2(R[2, 1], R[2, 2])
            ry = math.atan2(-R[2, 0], sy)
            rz = math.atan2(R[1, 0], R[0, 0])
        else:
            rx = math.atan2(-R[1, 2], R[1, 1])
            ry = math.atan2(-R[2, 0], sy)
            rz = 0.0
        return (round(rx, 4), round(ry, 4), round(rz, 4))
    except Exception:
        return None


def _extract_extruded_solid_dimensions(elem: Any) -> Optional[Dimensions]:
    """Extract dimensions from IfcExtrudedAreaSolid representation if available."""
    try:
        if not hasattr(elem, "Representation") or not elem.Representation:
            return None
        for rep in getattr(elem.Representation, "Representations", []):
            for item in getattr(rep, "Items", []):
                if item.is_a("IfcExtrudedAreaSolid"):
                    depth = float(item.Depth)
                    profile = item.SweptArea
                    x_dim, y_dim = None, None
                    if profile.is_a("IfcRectangleProfileDef"):
                        x_dim = float(profile.XDim)
                        y_dim = float(profile.YDim)
                    elif profile.is_a("IfcArbitraryClosedProfileDef") or profile.is_a("IfcArbitraryProfileDefWithVoids"):
                        curve = getattr(profile, "OuterCurve", None)
                        if curve and curve.is_a("IfcPolyline"):
                            pts = [p.Coordinates for p in curve.Points]
                            pxs = [float(p[0]) for p in pts]
                            pys = [float(p[1]) for p in pts]
                            x_dim = max(pxs) - min(pxs)
                            y_dim = max(pys) - min(pys)

                    dir_r = getattr(item.ExtrudedDirection, "DirectionRatios", (0.0, 0.0, 1.0))
                    dx, dy, dz = (dir_r[0], dir_r[1], dir_r[2]) if len(dir_r) >= 3 else (0.0, 0.0, 1.0)

                    if x_dim is not None and y_dim is not None:
                        if abs(dz) > 0.9:
                            w, d, h = x_dim, y_dim, depth
                        elif abs(dx) > 0.9:
                            w, d, h = depth, x_dim, y_dim
                        elif abs(dy) > 0.9:
                            w, d, h = x_dim, depth, y_dim
                        else:
                            w, d, h = x_dim, y_dim, depth
                        return Dimensions(
                            width=round(float(w), 3),
                            depth=round(float(d), 3),
                            height=round(float(h), 3),
                        )
    except Exception:
        pass
    return None


def _extract_bounding_box(elem: Any, settings: Any = None) -> Optional[Dimensions]:
    """Extract exact 3D bounding box (width, depth, height) using ifcopenshell.geom.create_shape."""
    if settings is None:
        try:
            import ifcopenshell.geom
            settings = ifcopenshell.geom.settings()
        except Exception:
            return _extract_extruded_solid_dimensions(elem)
    try:
        import ifcopenshell.geom
        shape = ifcopenshell.geom.create_shape(settings, elem)
        verts = shape.geometry.verts
        xs = verts[0::3]
        ys = verts[1::3]
        zs = verts[2::3]
        w = round(float(max(xs) - min(xs)), 3)
        d = round(float(max(ys) - min(ys)), 3)
        h = round(float(max(zs) - min(zs)), 3)
        if w > 0 and d > 0 and h > 0:
            return Dimensions(width=w, depth=d, height=h)
    except Exception:
        pass
    return _extract_extruded_solid_dimensions(elem)


def _derive_furniture_slug(name: Optional[str]) -> str:
    """Derive clean slug from element family name."""
    if not name:
        return "furniture"
    family = name.split(":")[0]
    if family.startswith(("M_", "m_")):
        family = family[2:]
    family = re.sub(r"\([^)]*\)", "", family)
    parts = family.split("-")
    if len(parts) > 1:
        if any(kw in parts[1].lower() for kw in ["single", "double", "wall", "drawer", "sink"]):
            family = parts[0]
        else:
            family = "_".join(parts)
    else:
        family = parts[0]
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", family).strip("_").lower()
    return slug or "furniture"


def _get_host_wall_geometry(wall: Any) -> Tuple[float, Tuple[float, float, float], Any]:
    """
    Returns (wall_length, vector_D_wall, w_mat) for a host IfcWall.
    vector_D_wall = P_end - P_start in 3D world coordinates.
    """
    import ifcopenshell.util.element
    import ifcopenshell.util.placement
    import numpy as np

    w_mat = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)

    ps = ifcopenshell.util.element.get_psets(wall)
    dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {}) or ps.get("Qto_WallBaseQuantities", {}) or ps.get("PSet_WallCommon", {})
    wall_length = float(dims.get("Length", 0.0)) if dims.get("Length") else 0.0
    if wall_length > 100:
        wall_length /= 1000.0

    p_start_world = None
    p_end_world = None

    if hasattr(wall, "Representation") and wall.Representation:
        for rep in getattr(wall.Representation, "Representations", []):
            rep_id = getattr(rep, "RepresentationIdentifier", None)
            if rep_id == "Axis" or not p_start_world:
                for item in getattr(rep, "Items", []):
                    pts = None
                    if item.is_a("IfcPolyline"):
                        pts = [p.Coordinates for p in item.Points]
                    elif item.is_a("IfcPolyLoop"):
                        pts = [p.Coordinates for p in item.Polygon]
                    elif item.is_a("IfcTrimmedCurve"):
                        bc = getattr(item, "BasisCurve", None)
                        if bc and bc.is_a("IfcPolyline"):
                            pts = [p.Coordinates for p in bc.Points]
                    elif item.is_a("IfcLine"):
                        p_loc = item.Pnt.Coordinates
                        dir_v = item.Dir.Orientation.DirectionRatios
                        l_val = wall_length or 3.0
                        pts = [p_loc, [p_loc[0] + dir_v[0] * l_val, p_loc[1] + dir_v[1] * l_val, p_loc[2] if len(p_loc) > 2 else 0.0]]

                    if pts and len(pts) >= 2:
                        p_s_loc = np.array([float(pts[0][0]), float(pts[0][1]), float(pts[0][2]) if len(pts[0]) > 2 else 0.0, 1.0])
                        p_e_loc = np.array([float(pts[-1][0]), float(pts[-1][1]), float(pts[-1][2]) if len(pts[-1]) > 2 else 0.0, 1.0])
                        p_start_world = (w_mat @ p_s_loc)[:3]
                        p_end_world = (w_mat @ p_e_loc)[:3]
                        if rep_id == "Axis":
                            break

    if p_start_world is not None and p_end_world is not None:
        vec_D = p_end_world - p_start_world
        calc_len = float(np.linalg.norm(vec_D))
        if wall_length <= 0.0 and calc_len > 0:
            wall_length = calc_len
        return wall_length, (float(vec_D[0]), float(vec_D[1]), float(vec_D[2])), w_mat

    if wall_length <= 0.0:
        wall_length = 3.0

    x_local = w_mat[:3, 0]
    vec_D = x_local * wall_length
    return wall_length, (float(vec_D[0]), float(vec_D[1]), float(vec_D[2])), w_mat


def _bake_element_to_glb(
    elem: Any,
    slug: str,
    assets_dir: Path,
    geom_settings: Any,
) -> Optional[str]:
    """
    Bake complex 3D element geometry from IFC into a compact binary .glb asset.
    Centers the mesh origin at its local coordinate base (X/Y center, min Z).
    Re-uses existing .glb file if present.
    """
    glb_dir = assets_dir / "furniture"
    glb_path = glb_dir / f"{slug}.glb"
    rel_path = f"assets/furniture/{slug}.glb"

    if glb_path.exists():
        return rel_path

    if geom_settings is None:
        return None

    try:
        import ifcopenshell.geom
        import numpy as np

        shape = ifcopenshell.geom.create_shape(geom_settings, elem)
        verts_flat = shape.geometry.verts
        faces_flat = shape.geometry.faces

        if not verts_flat or not faces_flat:
            return None

        verts = np.array(verts_flat, dtype=np.float64).reshape(-1, 3)
        faces = np.array(faces_flat, dtype=np.int32).reshape(-1, 3)

        if len(verts) == 0:
            return None

        min_bounds = verts.min(axis=0)
        max_bounds = verts.max(axis=0)
        center_x = (min_bounds[0] + max_bounds[0]) / 2.0
        center_y = (min_bounds[1] + max_bounds[1]) / 2.0
        min_z = min_bounds[2]

        verts_centered = verts - [center_x, center_y, min_z]

        glb_dir.mkdir(parents=True, exist_ok=True)
        try:
            import importlib
            trimesh_mod = importlib.import_module("trimesh")
            mesh = trimesh_mod.Trimesh(vertices=verts_centered, faces=faces, process=False)
            glb_data = trimesh_mod.exchange.gltf.export_glb(mesh)
            glb_path.write_bytes(glb_data)
        except Exception:
            return None

        return rel_path
    except Exception:
        return None


def _patch_fallback_geometry_multithreaded(
    ifc_path: Union[str, Path],
    manifest_dict: Dict[str, Any],
    fallback_global_ids: List[str],
) -> None:
    """
    Run multi-threaded ifcopenshell.geom.iterator ONLY for complex CSG/NURBS GlobalIds
    flagged by the Rust fast-path, and patch their bounding boxes into manifest_dict.
    """
    if not fallback_global_ids:
        return
    try:
        import ifcopenshell
        import ifcopenshell.geom
        import ifcopenshell.util.placement
    except Exception:
        return

    try:
        ifc_file = ifcopenshell.open(str(ifc_path))
    except Exception:
        return

    fallback_entities = []
    entity_tags_by_gid: Dict[str, str] = {}
    for gid in fallback_global_ids:
        try:
            ent = ifc_file.by_guid(gid)
            if ent is not None:
                fallback_entities.append(ent)
                entity_tags_by_gid[gid] = ent.Name or gid[:8]
        except Exception:
            continue

    if not fallback_entities:
        return

    # Map storey elevation by id
    storey_elev_by_id: Dict[str, float] = {}
    for st in manifest_dict.get("spatial_structure", {}).get("storeys", []):
        if isinstance(st, dict) and "id" in st:
            storey_elev_by_id[str(st["id"])] = float(st.get("elevation", 0.0))

    # Build lookup from global_id / tag / short-gid -> list of mutable element dicts in manifest_dict
    elems_by_gid: Dict[str, List[Dict[str, Any]]] = {}
    elems_by_tag: Dict[str, List[Dict[str, Any]]] = {}
    for el in manifest_dict.get("elements", []):
        if isinstance(el, dict):
            if el.get("global_id"):
                elems_by_gid.setdefault(str(el["global_id"]), []).append(el)
            if el.get("tag"):
                elems_by_tag.setdefault(str(el["tag"]), []).append(el)

    try:
        settings = ifcopenshell.geom.settings()
        num_threads = os.cpu_count() or 1
        iterator = ifcopenshell.geom.iterator(
            settings,
            ifc_file,
            num_threads,
            include=fallback_entities,
        )
        if not iterator.initialize():
            return

        while True:
            shape = iterator.get()
            gid = getattr(shape, "guid", None)
            verts_flat = getattr(getattr(shape, "geometry", None), "verts", None)
            if gid and verts_flat:
                verts = np.array(verts_flat, dtype=np.float64).reshape(-1, 3)
                if len(verts) > 0:
                    min_b = verts.min(axis=0)
                    max_b = verts.max(axis=0)
                    d_ext = max_b - min_b
                    w_val = round(float(d_ext[0]), 3)
                    d_val = round(float(d_ext[1]), 3)
                    h_val = round(float(d_ext[2]), 3)
                    if w_val > 0 and d_val > 0 and h_val > 0:
                        ent = ifc_file.by_guid(gid)
                        targets = elems_by_gid.get(gid, [])
                        if not targets:
                            tag_key = entity_tags_by_gid.get(gid)
                            targets = elems_by_tag.get(tag_key, []) if tag_key else []
                        if not targets and gid:
                            short = gid[:8]
                            for t_k, t_list in elems_by_tag.items():
                                if short in t_k:
                                    targets = t_list
                                    break
                        if targets:
                            center_local = (min_b + max_b) / 2.0
                            mat = None
                            if ent is not None and getattr(ent, "ObjectPlacement", None):
                                try:
                                    mat = ifcopenshell.util.placement.get_local_placement(
                                        ent.ObjectPlacement
                                    )
                                except Exception:
                                    mat = None
                            for el in targets:
                                if "dimensions" in el and isinstance(el["dimensions"], dict):
                                    el["dimensions"]["width"] = w_val
                                    el["dimensions"]["depth"] = d_val
                                    el["dimensions"]["height"] = h_val
                                if (
                                    mat is not None
                                    and isinstance(el.get("placement"), dict)
                                    and "position" in el["placement"]
                                ):
                                    st_elev = storey_elev_by_id.get(
                                        str(el["placement"].get("storey", "")), 0.0
                                    )
                                    world_center = (mat[:3, :3] @ center_local) + mat[:3, 3]
                                    el["placement"]["position"] = [
                                        round(float(world_center[0]), 3),
                                        round(float(world_center[1]), 3),
                                        round(float(world_center[2] - h_val / 2.0 - st_elev), 3),
                                    ]
            if not iterator.next():
                break
    except Exception:
        pass


def _import_ifc_rust_hybrid(
    ifc_path: Union[str, Path],
    project_name: Optional[str],
    engine: str,
    strict_geometry: bool,
) -> Optional[ProjectManifest]:
    """
    Fast-path IFC importer backed by Rust `debim._core.import_ifc_fast`,
    with optional multi-threaded ifcopenshell fallback for complex CSG/NURBS.
    """
    try:
        from debim import _core as _rust_core  # type: ignore
    except ImportError:
        _rust_core = None

    if _rust_core is None or not hasattr(_rust_core, "import_ifc_fast"):
        if engine == "rust":
            raise RuntimeError(
                "Rust importer (`debim._core.import_ifc_fast`) is not available. "
                "Build debim-py or pass engine='python'."
            )
        return None

    res_json = _rust_core.import_ifc_fast(
        str(ifc_path),
        strict_geometry=strict_geometry,
        project_name=project_name,
    )
    res = json.loads(res_json)
    manifest_dict = res.get("manifest")
    if not isinstance(manifest_dict, dict):
        manifest_dict = yaml.safe_load(res["yaml"])

    fallback_ids = res.get("fallback_global_ids") or []
    if engine == "auto" and fallback_ids:
        _patch_fallback_geometry_multithreaded(ifc_path, manifest_dict, fallback_ids)

    from debim.loader import coerce_manifest_string_fields
    coerce_manifest_string_fields(manifest_dict)
    raw_storeys = (manifest_dict.get("spatial_structure") or {}).get("storeys")
    if isinstance(raw_storeys, list) and len(raw_storeys) > 1:
        sorted_st = sorted(
            (s for s in raw_storeys if isinstance(s, dict) and s.get("elevation") is not None),
            key=lambda s: float(s["elevation"]),
        )
        for i in range(len(sorted_st) - 1):
            delta = round(float(sorted_st[i + 1]["elevation"]) - float(sorted_st[i]["elevation"]), 3)
            if delta > 0 and sorted_st[i].get("height") in (None, 3.5):
                sorted_st[i]["height"] = delta
    return ProjectManifest.model_validate(manifest_dict)


_GRID_EXPR_RE = re.compile(r"^\s*([^\s+-]+)\s*(?:([+-])\s*([0-9]+(?:\.[0-9]+)?))?\s*$")
_STEP_X2_RE = re.compile(r"\\X2\\([0-9A-Fa-f]+)\\X0\\")
_STEP_X4_RE = re.compile(r"\\X4\\([0-9A-Fa-f]+)\\X0\\")


def _decode_ifc_step_string(value: Any) -> Any:
    """Decode ISO-10303-21 STEP escape sequences (\\X2\\, \\X4\\, \\X\\, \\S\\) to Unicode."""
    if not isinstance(value, str) or "\\" not in value:
        return value
    text = value
    try:
        text = _STEP_X2_RE.sub(lambda m: bytes.fromhex(m.group(1)).decode("utf-16-be", errors="replace"), text)
        text = _STEP_X4_RE.sub(lambda m: bytes.fromhex(m.group(1)).decode("utf-32-be", errors="replace"), text)
        # Handle Shift-JIS / Latin-1 byte runs produced by \X\XX and \S\c
        raw_parts: List[str] = []
        i = 0
        n = len(text)
        while i < n:
            if text.startswith("\\X\\", i) and i + 5 <= n:
                byte_buf = bytearray()
                while i < n:
                    if text.startswith("\\X\\", i) and i + 5 <= n:
                        try:
                            byte_buf.append(int(text[i + 3 : i + 5], 16))
                            i += 5
                            continue
                        except ValueError:
                            break
                    elif text.startswith("\\S\\", i) and i + 4 <= n:
                        byte_buf.append((ord(text[i + 3]) + 128) & 0xFF)
                        i += 4
                        continue
                    elif ord(text[i]) < 128 and byte_buf:
                        # Continue Shift-JIS trailing ASCII byte only when immediately inside a multibyte pair
                        break
                    else:
                        break
                if byte_buf:
                    decoded = None
                    for enc in ("cp932", "shift_jis", "latin-1"):
                        try:
                            decoded = byte_buf.decode(enc)
                            break
                        except UnicodeDecodeError:
                            continue
                    raw_parts.append(decoded if decoded is not None else byte_buf.decode("latin-1", errors="replace"))
                    continue
            if text.startswith("\\S\\", i) and i + 4 <= n:
                raw_parts.append(chr((ord(text[i + 3]) + 128) & 0xFF))
                i += 4
                continue
            raw_parts.append(text[i])
            i += 1
        return "".join(raw_parts)
    except Exception:
        return value


def _eval_grid_expr(expr: Any, axis_map: Dict[str, float]) -> Optional[float]:
    if not isinstance(expr, str):
        return None
    m = _GRID_EXPR_RE.match(expr)
    if not m:
        return None
    base_key, sign, off_s = m.group(1), m.group(2), m.group(3)
    if base_key not in axis_map:
        return None
    val = float(axis_map[base_key])
    if sign and off_s:
        off = float(off_s)
        val += off if sign == "+" else -off
    return val


def _select_main_axes_weighted(
    weighted_coords: List[Tuple[float, float]],
    cluster_tol: float = 0.30,
    min_spacing: float = 1.50,
    max_axes: int = 16,
) -> List[float]:
    """Select well-spaced main grid axes sorted ascending, weighted toward structure."""
    if not weighted_coords:
        return []
    ordered = sorted(weighted_coords, key=lambda item: item[0])
    clusters: List[List[Tuple[float, float]]] = [[ordered[0]]]
    for item in ordered[1:]:
        if item[0] - clusters[-1][-1][0] <= cluster_tol:
            clusters[-1].append(item)
        else:
            clusters.append([item])
    scored = []
    for cl in clusters:
        w_sum = sum(w for _, w in cl)
        mean_pos = sum(pos * w for pos, w in cl) / max(w_sum, 1e-9)
        scored.append((w_sum, round(mean_pos, 2)))
    # Highest structural weight wins spacing conflicts
    scored.sort(key=lambda item: (-item[0], item[1]))
    selected: List[float] = []
    for _w, pos in scored:
        if all(abs(pos - existing) >= min_spacing for existing in selected):
            selected.append(pos)
            if len(selected) >= max_axes:
                break
    return sorted(selected)


def _format_offset_ref(val: float, axis_map: Dict[str, float]) -> str:
    nearest_k = ""
    nearest_diff = 0.0
    nearest_abs = float("inf")
    for k, v in axis_map.items():
        diff = val - v
        adiff = abs(diff)
        if adiff < nearest_abs:
            nearest_abs = adiff
            nearest_k = k
            nearest_diff = diff
    if nearest_abs < 0.005:
        return nearest_k
    sign = "+" if nearest_diff >= 0 else "-"
    return f"{nearest_k} {sign} {nearest_abs:.3f}".rstrip("0").rstrip(".")


def _compact_manifest_grids(manifest: ProjectManifest) -> ProjectManifest:
    """Losslessly compact auto-generated GX_*/GY_* grids into clean X1/Y1 main axes + exact offsets.

    Works on manifests returned by the Rust hybrid fast-path (including prebuilt PyPI wheels)
    without altering any resolved element world coordinate (precision <= 1 mm).
    """
    try:
        data = manifest.model_dump(mode="python", by_alias=True, exclude_none=True)
        # Decode ISO-10303-21 STEP escapes (\X2\, \X\, \S\) in human-readable storey/element names
        for st in ((data.get("spatial_structure") or {}).get("storeys") or []):
            if isinstance(st, dict) and isinstance(st.get("name"), str):
                st["name"] = _decode_ifc_step_string(st["name"])
        for el in (data.get("elements") or []):
            if isinstance(el, dict) and isinstance(el.get("name"), str):
                el["name"] = _decode_ifc_step_string(el["name"])
        grids = data.get("grids") or {}
        old_x: Dict[str, float] = {str(k): float(v) for k, v in (grids.get("axes_x") or {}).items()}
        old_y: Dict[str, float] = {str(k): float(v) for k, v in (grids.get("axes_y") or {}).items()}
        if not old_x or not old_y:
            return manifest
        # Only compact auto-generated GX_*/GY_* grids; preserve user-authored named grids.
        is_auto_x = all(k.startswith("GX_") for k in old_x)
        is_auto_y = all(k.startswith("GY_") for k in old_y)
        if not (is_auto_x and is_auto_y):
            return manifest

        # Gather weighted coordinate support from elements (columns dominate, then beams/walls)
        weighted_x: List[Tuple[float, float]] = []
        weighted_y: List[Tuple[float, float]] = []
        class_weights = {
            "IfcColumn": 10.0,
            "IfcFooting": 6.0,
            "IfcBeam": 3.0,
            "IfcWall": 2.0,
            "IfcWallStandardCase": 2.0,
            "IfcSlab": 1.0,
        }
        elements = data.get("elements") or []
        for el in elements:
            if not isinstance(el, dict):
                continue
            wt = class_weights.get(str(el.get("class", "")), 0.5)
            pl = el.get("placement")
            if not isinstance(pl, dict):
                continue
            for key in ("grid", "from_grid", "to_grid", "mid_grid"):
                pair = pl.get(key)
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    vx = _eval_grid_expr(pair[0], old_x)
                    vy = _eval_grid_expr(pair[1], old_y)
                    if vx is not None:
                        weighted_x.append((vx, wt))
                    if vy is not None:
                        weighted_y.append((vy, wt))
            for bkey in ("boundary", "boundary_points"):
                pts = pl.get(bkey)
                if isinstance(pts, (list, tuple)):
                    for pt in pts:
                        if isinstance(pt, (list, tuple)) and len(pt) == 2:
                            vx = _eval_grid_expr(pt[0], old_x)
                            vy = _eval_grid_expr(pt[1], old_y)
                            if vx is not None:
                                weighted_x.append((vx, wt * 0.5))
                            if vy is not None:
                                weighted_y.append((vy, wt * 0.5))

        if not weighted_x:
            weighted_x = [(v, 1.0) for v in old_x.values()]
        if not weighted_y:
            weighted_y = [(v, 1.0) for v in old_y.values()]

        # If already small (<= 8 axes), just rename GX_->X / GY_->Y sorted spatially
        if len(old_x) <= 8:
            sel_x = sorted(old_x.values())
        else:
            sel_x = _select_main_axes_weighted(weighted_x)
        if len(old_y) <= 8:
            sel_y = sorted(old_y.values())
        else:
            sel_y = _select_main_axes_weighted(weighted_y)

        if not sel_x or not sel_y:
            return manifest

        new_x = {f"X{i}": round(v, 2) for i, v in enumerate(sel_x, 1)}
        new_y = {f"Y{i}": round(v, 2) for i, v in enumerate(sel_y, 1)}

        def _rewrite_pair(pair: Any) -> Any:
            if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
                return pair
            vx = _eval_grid_expr(pair[0], old_x)
            vy = _eval_grid_expr(pair[1], old_y)
            nx = _format_offset_ref(vx, new_x) if vx is not None else pair[0]
            ny = _format_offset_ref(vy, new_y) if vy is not None else pair[1]
            return [nx, ny]

        for el in elements:
            if not isinstance(el, dict):
                continue
            pl = el.get("placement")
            if not isinstance(pl, dict):
                continue
            for key in ("grid", "from_grid", "to_grid", "mid_grid"):
                if key in pl:
                    pl[key] = _rewrite_pair(pl[key])
            for bkey in ("boundary", "boundary_points"):
                pts = pl.get(bkey)
                if isinstance(pts, (list, tuple)):
                    pl[bkey] = [_rewrite_pair(pt) for pt in pts]

        grids["axes_x"] = new_x
        grids["axes_y"] = new_y
        data["grids"] = grids
        return ProjectManifest.model_validate(data)
    except Exception as exc:
        import logging

        logging.getLogger("debim.importer").warning("Grid compaction skipped: %s", exc)
        return manifest


def import_ifc_to_manifest(
    ifc_path: Union[str, Path],
    project_name: Optional[str] = None,
    bake_assets: bool = False,
    assets_dir: Union[str, Path] = "assets",
    engine: str = "auto",
    strict_geometry: bool = False,
) -> ProjectManifest:
    """
    Import an IFC file and convert it into a declarative ProjectManifest object.
    Supports IFC2X3, IFC4, and IFC4X3 with columns, beams, walls, slabs, roofs, MEP, and footings.

    Parameters
    ----------
    engine : {"auto", "rust", "python"}
        - "auto" (default): Rust Fast-Path + targeted multi-threaded IfcOpenShell fallback for CSG/NURBS.
        - "rust": Pure Rust Fast-Path (Zero-Python geometry).
        - "python": Legacy single-threaded IfcOpenShell importer.
    strict_geometry : bool
        If True, flag CSG boolean solids for multi-threaded fallback instead of base-solid approximation.
    """
    engine_norm = (engine or "auto").strip().lower()
    if engine_norm not in ("auto", "rust", "python"):
        raise ValueError(f"Unsupported importer engine '{engine}'. Expected 'auto', 'rust', or 'python'.")

    if not bake_assets and engine_norm in ("auto", "rust"):
        fast_manifest = _import_ifc_rust_hybrid(
            ifc_path=ifc_path,
            project_name=project_name,
            engine=engine_norm,
            strict_geometry=strict_geometry,
        )
        if fast_manifest is not None:
            return _compact_manifest_grids(fast_manifest)

    import ifcopenshell
    import ifcopenshell.util.element
    import ifcopenshell.util.placement
    import numpy as np

    # 0. Graceful Legacy Schema Handling
    unsupported_schemas = {"IFC20_LONGFORM", "IFC2X_FINAL", "IFC2X2_FINAL"}
    try:
        with open(str(ifc_path), "r", encoding="utf-8", errors="ignore") as f_head:
            header_sample = f_head.read(4096)
        match = re.search(r"FILE_SCHEMA\s*\(\s*\('([^']+)'\)", header_sample, re.IGNORECASE)
        if match:
            schema_name = match.group(1).upper()
            if schema_name in unsupported_schemas:
                raise ValueError(
                    f"Unsupported legacy IFC schema '{schema_name}'. debim supports IFC2X3, IFC4, and IFC4X3."
                )
    except ValueError:
        raise
    except Exception:
        pass

    try:
        ifc_file = ifcopenshell.open(str(ifc_path))
    except Exception as e:
        err_msg = str(e)
        for un_schema in unsupported_schemas:
            if un_schema in err_msg:
                raise ValueError(
                    f"Unsupported legacy IFC schema '{un_schema}'. debim supports IFC2X3, IFC4, and IFC4X3."
                ) from e
        raise e

    if hasattr(ifc_file, "schema") and ifc_file.schema in unsupported_schemas:
        raise ValueError(
            f"Unsupported legacy IFC schema '{ifc_file.schema}'. debim supports IFC2X3, IFC4, and IFC4X3."
        )

    # 1. Project Info
    proj_entities = ifc_file.by_type("IfcProject")
    p_name = project_name or (proj_entities[0].Name if proj_entities else "Imported IFC Project")
    p_id = proj_entities[0].GlobalId if proj_entities else "PRJ-IMPORTED"

    # Geometry settings initialization
    try:
        import ifcopenshell.geom
        geom_settings = ifcopenshell.geom.settings()
    except Exception:
        geom_settings = None

    # 2. Storeys
    storey_entities = ifc_file.by_type("IfcBuildingStorey")
    storeys: List[Storey] = []
    storey_id_by_name: Dict[str, str] = {}
    storey_elevation_by_id: Dict[str, float] = {}
    if storey_entities:
        for idx, s in enumerate(storey_entities):
            s_name = s.Name or f"Storey_{idx + 1}"
            s_id = s.Name or f"S_{idx + 1}"
            elev = float(s.Elevation) if s.Elevation is not None else 0.0
            if elev > 500:  # mm to m
                elev /= 1000.0
            round_elev = round(elev, 3)
            storeys.append(
                Storey(
                    id=s_id,
                    name=s_name,
                    elevation=round_elev,
                    height=3.5,
                )
            )
            storey_id_by_name[s_name] = s_id
            storey_elevation_by_id[s_id] = round_elev
        # Compute storey-to-storey heights from sorted elevations (keep 3.5m fallback for top storey)
        sorted_storeys = sorted(storeys, key=lambda st: st.elevation)
        for i in range(len(sorted_storeys) - 1):
            delta = round(sorted_storeys[i + 1].elevation - sorted_storeys[i].elevation, 3)
            if delta > 0:
                sorted_storeys[i].height = delta
    else:
        storeys.append(Storey(id="GL", name="Ground Floor", elevation=0.0, height=3.5))
        storey_id_by_name["Ground Floor"] = "GL"
        storey_elevation_by_id["GL"] = 0.0

    def get_elem_storey(elem) -> str:
        try:
            container = ifcopenshell.util.element.get_container(elem)
            if container and container.Name and container.Name in storey_id_by_name:
                return storey_id_by_name[container.Name]
        except Exception:
            pass
        return storeys[0].id

    # P3 Performance Caches:
    # 1. Cache local (center_local, d_ext) for shared IfcMappedItem (RepresentationMap) geometries
    #    so 1,000 identical MEP fixtures/alarms only run OCCT create_shape() ONCE instead of 1,000x.
    mapped_item_bbox_cache: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    def _get_mapped_source_key(elem: Any) -> Optional[int]:
        try:
            rep = getattr(elem, "Representation", None)
            if not rep or not getattr(rep, "Representations", None):
                return None
            for sr in rep.Representations:
                items = getattr(sr, "Items", None) or []
                if len(items) == 1 and items[0].is_a("IfcMappedItem"):
                    src = getattr(items[0], "MappingSource", None)
                    if src is not None:
                        return src.id()
        except Exception:
            pass
        return None

    # 2. Pre-index IfcRelConnectsPortToElement once -> O(1) port lookup instead of O(N^2) scan!
    port_rel_map: Dict[int, List[Any]] = {}
    try:
        for rel in ifc_file.by_type("IfcRelConnectsPortToElement"):
            rel_el = getattr(rel, "RelatedElement", None)
            rel_port = getattr(rel, "RelatingPort", None)
            if rel_el is not None and rel_port is not None and rel_port.is_a("IfcDistributionPort"):
                port_rel_map.setdefault(rel_el.id(), []).append(rel_port)
    except Exception:
        pass

    def extract_custom_placement_and_dims(
        elem: Any,
        st_id: str,
    ) -> Tuple[CustomElementPlacement, Optional[Dimensions]]:
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        pos = (0.0, 0.0, 0.0)
        rot = None

        if geom_settings is not None:
            try:
                import ifcopenshell.geom
                import numpy as np

                map_key = _get_mapped_source_key(elem)
                cached = mapped_item_bbox_cache.get(map_key) if map_key is not None else None
                if cached is not None:
                    center_local, d_ext = cached
                else:
                    shape = ifcopenshell.geom.create_shape(geom_settings, elem)
                    verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                    if len(verts) == 0:
                        raise ValueError("empty verts")
                    min_b = verts.min(axis=0)
                    max_b = verts.max(axis=0)
                    center_local = (min_b + max_b) / 2.0
                    d_ext = max_b - min_b
                    if map_key is not None:
                        mapped_item_bbox_cache[map_key] = (center_local, d_ext)

                mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
                world_center = (mat[:3, :3] @ center_local) + mat[:3, 3]

                w_val = round(float(d_ext[0]), 3)
                d_val = round(float(d_ext[1]), 3)
                h_val = round(float(d_ext[2]), 3)

                if w_val > 0 and d_val > 0 and h_val > 0:
                    pos = (
                        round(float(world_center[0]), 3),
                        round(float(world_center[1]), 3),
                        round(float(world_center[2] - h_val / 2.0 - st_elev), 3),
                    )
                    rot = _extract_euler_angles(mat)
                    placement = CustomElementPlacement(
                        position=pos,
                        storey=st_id,
                        rotation=rot,
                    )
                    dims = Dimensions(width=w_val, depth=d_val, height=h_val)
                    return placement, dims
            except Exception:
                pass

        try:
            mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
            pos = (
                round(float(mat[0, 3]), 3),
                round(float(mat[1, 3]), 3),
                round(float(mat[2, 3]) - st_elev, 3),
            )
            rot = _extract_euler_angles(mat)
        except Exception:
            pass

        dims = _extract_bounding_box(elem, geom_settings)
        if dims is None or dims.width <= 0 or (dims.depth is not None and dims.depth <= 0) or dims.height <= 0:
            dims = Dimensions(width=0.2, depth=0.2, height=0.2)

        placement = CustomElementPlacement(
            position=pos,
            storey=st_id,
            rotation=rot,
        )
        return placement, dims

    def extract_mep_spatial_placement_and_dims(
        elem: Any,
        st_id: str,
    ) -> Tuple[CustomElementPlacement, Optional[Dimensions]]:
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        if geom_settings is not None:
            try:
                import ifcopenshell.geom
                import numpy as np

                shape = ifcopenshell.geom.create_shape(geom_settings, elem)
                verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                if len(verts) > 0:
                    if hasattr(shape, "transformation") and shape.transformation:
                        T = np.array(shape.transformation.matrix, dtype=np.float64).reshape(4, 4)
                        verts_world = (np.hstack([verts, np.ones((len(verts), 1))]) @ T)[:, :3]
                        min_b = verts_world.min(axis=0)
                        max_b = verts_world.max(axis=0)
                        center_world = (min_b + max_b) / 2.0
                        d_ext = max_b - min_b
                    else:
                        min_b = verts.min(axis=0)
                        max_b = verts.max(axis=0)
                        center_local = (min_b + max_b) / 2.0
                        d_ext = max_b - min_b
                        mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
                        center_world = (mat[:3, :3] @ center_local) + mat[:3, 3]

                    w_val = round(float(d_ext[0]), 3)
                    d_val = round(float(d_ext[1]), 3)
                    h_val = round(float(d_ext[2]), 3)

                    if w_val > 0 and d_val > 0 and h_val > 0:
                        pos = (
                            round(float(center_world[0]), 3),
                            round(float(center_world[1]), 3),
                            round(float(min_b[2] - st_elev), 3),
                        )
                        placement = CustomElementPlacement(
                            position=pos,
                            storey=st_id,
                            rotation=(0.0, 0.0, 0.0),
                        )
                        dims = Dimensions(width=w_val, depth=d_val, height=h_val)
                        return placement, dims
            except Exception:
                pass
        return extract_custom_placement_and_dims(elem, st_id)

    def _get_connected_ports(elem: Any) -> List[Any]:
        """Retrieve connected IfcDistributionPort entities for an element via IfcRelConnectsPortToElement."""
        ports = []
        if hasattr(elem, "HasPorts") and elem.HasPorts:
            for rel in elem.HasPorts:
                p = getattr(rel, "RelatingPort", None)
                if p and p.is_a("IfcDistributionPort"):
                    ports.append(p)
        if not ports:
            try:
                ports.extend(port_rel_map.get(elem.id(), []))
            except Exception:
                pass
        seen = set()
        unique_ports = []
        for p in ports:
            gid = getattr(p, "GlobalId", id(p))
            if gid not in seen:
                seen.add(gid)
                unique_ports.append(p)
        return unique_ports

    def _compute_fitting_junction(
        elem: Any,
        ports: List[Any],
        st_elev: float,
    ) -> Tuple[float, float, float]:
        """
        Compute port-aligned centerline junction for MEP fittings (IfcPipeFitting, IfcDuctFitting, IfcFlowFitting).
        If 2 or more ports exist, compute the intersection or midpoint of port axes.
        Fall back to element geometric centroid if ports are unlinked.
        """
        import ifcopenshell.util.placement
        import numpy as np

        if len(ports) >= 2:
            port_axes = []
            for p in ports:
                try:
                    m = ifcopenshell.util.placement.get_local_placement(p.ObjectPlacement)
                    P = np.array([float(m[0, 3]), float(m[1, 3]), float(m[2, 3])])
                    d = np.array([float(m[0, 2]), float(m[1, 2]), float(m[2, 2])])
                    norm = np.linalg.norm(d)
                    if norm < 1e-6:
                        d = np.array([float(m[0, 0]), float(m[1, 0]), float(m[2, 0])])
                        norm = np.linalg.norm(d)
                    if norm >= 1e-6:
                        d = d / norm
                        port_axes.append((P, d))
                except Exception:
                    pass

            if len(port_axes) >= 2:
                junctions = []
                n = len(port_axes)
                for i in range(n):
                    for j in range(i + 1, n):
                        p1, d1 = port_axes[i]
                        p2, d2 = port_axes[j]
                        cross = np.cross(d1, d2)
                        denom = np.dot(cross, cross)
                        if denom < 1e-4:
                            junctions.append((p1 + p2) / 2.0)
                        else:
                            dp = p2 - p1
                            t = np.dot(np.cross(dp, d2), cross) / denom
                            s = np.dot(np.cross(dp, d1), cross) / denom
                            pt1 = p1 + t * d1
                            pt2 = p2 + s * d2
                            junctions.append((pt1 + pt2) / 2.0)

                if junctions:
                    avg_j = np.mean(junctions, axis=0)
                    midpoint = np.mean([p[0] for p in port_axes], axis=0)
                    if np.linalg.norm(avg_j - midpoint) <= 2.0:
                        return (
                            round(float(avg_j[0]), 3),
                            round(float(avg_j[1]), 3),
                            round(float(avg_j[2] - st_elev), 3),
                        )
                    else:
                        return (
                            round(float(midpoint[0]), 3),
                            round(float(midpoint[1]), 3),
                            round(float(midpoint[2] - st_elev), 3),
                        )

        # Fallback to element geometric centroid if unlinked or < 2 ports
        raw_pos = (0.0, 0.0, 0.0)
        try:
            mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
            raw_pos = (
                float(mat[0, 3]),
                float(mat[1, 3]),
                float(mat[2, 3]),
            )
            if geom_settings is not None:
                try:
                    import ifcopenshell.geom
                    shape = ifcopenshell.geom.create_shape(geom_settings, elem)
                    verts = shape.geometry.verts
                    if verts:
                        xs = verts[0::3]
                        ys = verts[1::3]
                        zs = verts[2::3]
                        c_local = np.array([
                            (min(xs) + max(xs)) / 2.0,
                            (min(ys) + max(ys)) / 2.0,
                            (min(zs) + max(zs)) / 2.0,
                        ])
                        c_world = mat[:3, :3] @ c_local + mat[:3, 3]
                        return (
                            round(float(c_world[0]), 3),
                            round(float(c_world[1]), 3),
                            round(float(c_world[2] - st_elev), 3),
                        )
                except Exception:
                    pass
            return (
                round(float(raw_pos[0]), 3),
                round(float(raw_pos[1]), 3),
                round(float(raw_pos[2] - st_elev), 3),
            )
        except Exception:
            return (0.0, 0.0, round(0.0 - st_elev, 3))

    def extract_fitting_placement_and_dims(
        elem: Any,
        st_id: str,
    ) -> Tuple[CustomElementPlacement, Optional[Dimensions]]:
        import ifcopenshell.util.placement
        import numpy as np

        ports = _get_connected_ports(elem)
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        if len(ports) < 2:
            if geom_settings is not None:
                try:
                    import ifcopenshell.geom
                    shape = ifcopenshell.geom.create_shape(geom_settings, elem)
                    verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                    if len(verts) > 0:
                        min_b = verts.min(axis=0)
                        max_b = verts.max(axis=0)
                        center_local = (min_b + max_b) / 2.0
                        d_ext = max_b - min_b
                        mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
                        world_center = (mat[:3, :3] @ center_local) + mat[:3, 3]
                        w_val = round(float(d_ext[0]), 3)
                        d_val = round(float(d_ext[1]), 3)
                        h_val = round(float(d_ext[2]), 3)
                        if w_val > 0 and d_val > 0 and h_val > 0:
                            pos = (
                                round(float(world_center[0]), 3),
                                round(float(world_center[1]), 3),
                                round(float(world_center[2] - h_val / 2.0 - st_elev), 3),
                            )
                            rot = _extract_euler_angles(mat)
                            return (
                                CustomElementPlacement(position=pos, storey=st_id, rotation=rot),
                                Dimensions(width=w_val, depth=d_val, height=h_val),
                            )
                except Exception:
                    pass
            return extract_custom_placement_and_dims(elem, st_id)
        pos = _compute_fitting_junction(elem, ports, st_elev)
        rot = None
        try:
            mat = ifcopenshell.util.placement.get_local_placement(elem.ObjectPlacement)
            rot = _extract_euler_angles(mat)
        except Exception:
            pass

        # Inspect port direction vectors to detect vertical drops (+Z / -Z)
        if ports:
            port_dirs = []
            for p in ports:
                try:
                    m = ifcopenshell.util.placement.get_local_placement(p.ObjectPlacement)
                    d = np.array([float(m[0, 2]), float(m[1, 2]), float(m[2, 2])])
                    norm = np.linalg.norm(d)
                    if norm < 1e-6:
                        d = np.array([float(m[0, 0]), float(m[1, 0]), float(m[2, 0])])
                        norm = np.linalg.norm(d)
                    if norm >= 1e-6:
                        d = d / norm
                        port_dirs.append(d)
                except Exception:
                    pass

            if port_dirs:
                has_vert = any(abs(d[2]) > 0.7 for d in port_dirs)
                if has_vert:
                    vert_d = next(d for d in port_dirs if abs(d[2]) > 0.7)
                    horiz_d = next((d for d in port_dirs if abs(d[2]) <= 0.7), None)

                    sign = -1.0 if vert_d[2] < 0 else 1.0
                    pitch_rad = sign * (math.pi / 2.0)

                    if horiz_d is not None:
                        norm_h = np.linalg.norm(horiz_d[:2])
                        if norm_h > 1e-4:
                            yaw_rad = math.atan2(horiz_d[1], horiz_d[0])
                        else:
                            yaw_rad = rot[2] if rot else 0.0
                    else:
                        yaw_rad = rot[2] if rot else 0.0

                    rot = (round(0.0, 4), round(pitch_rad, 4), round(yaw_rad, 4))

        dims = _extract_bounding_box(elem, geom_settings)
        if dims is None or dims.width <= 0 or (dims.depth is not None and dims.depth <= 0) or dims.height <= 0:
            dims = Dimensions(width=0.2, depth=0.2, height=0.2)

        placement = CustomElementPlacement(
            position=pos,
            storey=st_id,
            rotation=rot,
        )
        return placement, dims

    # 3. Two-pass main-grid detection & lossless inline offset referencing
    grid_x_vals: Dict[str, float] = {}
    grid_y_vals: Dict[str, float] = {}

    def _cluster_main_axes(
        coords: List[float],
        cluster_tol: float = 0.30,
        min_spacing: float = 1.20,
    ) -> List[float]:
        """Cluster 1D coordinates by frequency and select well-spaced main grid axes."""
        if not coords:
            return []
        ordered = sorted(float(c) for c in coords)
        clusters: List[List[float]] = [[ordered[0]]]
        for c in ordered[1:]:
            if c - clusters[-1][-1] <= cluster_tol:
                clusters[-1].append(c)
            else:
                clusters.append([c])
        # Sort clusters by support count descending so structural bays win spacing conflicts
        ranked = sorted(
            ((len(cl), round(sum(cl) / len(cl), 2)) for cl in clusters),
            key=lambda item: (-item[0], item[1]),
        )
        selected: List[float] = []
        for _count, mean_val in ranked:
            if all(abs(mean_val - existing) >= min_spacing for existing in selected):
                selected.append(mean_val)
        return sorted(selected)

    def _seed_main_grids() -> None:
        # Pass 1a: Prefer explicit IfcGrid / IfcGridAxis definitions from the IFC model
        try:
            for ifc_grid in ifc_file.by_type("IfcGrid"):
                mat = None
                try:
                    mat = ifcopenshell.util.placement.get_local_placement(ifc_grid.ObjectPlacement)
                except Exception:
                    mat = None
                for axis_group in (getattr(ifc_grid, "UAxes", None) or (), getattr(ifc_grid, "VAxes", None) or ()):
                    for axis in axis_group:
                        curve = getattr(axis, "AxisCurve", None)
                        pts = getattr(curve, "Points", None) if curve and curve.is_a("IfcPolyline") else None
                        if not pts or len(pts) < 2:
                            continue
                        p0 = list(pts[0].Coordinates)
                        p1 = list(pts[-1].Coordinates)
                        if len(p0) < 2 or len(p1) < 2:
                            continue
                        x0, y0 = float(p0[0]), float(p0[1])
                        x1, y1 = float(p1[0]), float(p1[1])
                        if mat is not None:
                            tx0 = float(mat[0, 0] * x0 + mat[0, 1] * y0 + mat[0, 3])
                            ty0 = float(mat[1, 0] * x0 + mat[1, 1] * y0 + mat[1, 3])
                            tx1 = float(mat[0, 0] * x1 + mat[0, 1] * y1 + mat[0, 3])
                            ty1 = float(mat[1, 0] * x1 + mat[1, 1] * y1 + mat[1, 3])
                            x0, y0, x1, y1 = tx0, ty0, tx1, ty1
                        raw_tag = str(getattr(axis, "AxisTag", "") or "").strip()
                        if abs(x1 - x0) < 0.05 and abs(y1 - y0) > 0.1:
                            val = round((x0 + x1) * 0.5, 2)
                            if all(abs(val - ev) >= 0.05 for ev in grid_x_vals.values()):
                                tag = raw_tag if (raw_tag and raw_tag not in grid_x_vals and len(raw_tag) <= 6) else f"X{len(grid_x_vals) + 1}"
                                grid_x_vals[tag] = val
                        elif abs(y1 - y0) < 0.05 and abs(x1 - x0) > 0.1:
                            val = round((y0 + y1) * 0.5, 2)
                            if all(abs(val - ev) >= 0.05 for ev in grid_y_vals.values()):
                                tag = raw_tag if (raw_tag and raw_tag not in grid_y_vals and len(raw_tag) <= 6) else f"Y{len(grid_y_vals) + 1}"
                                grid_y_vals[tag] = val
        except Exception:
            pass

        # Pass 1b: If no explicit IfcGrid axes exist, derive main structural axes from IfcColumn origins
        if not grid_x_vals or not grid_y_vals:
            col_xs: List[float] = []
            col_ys: List[float] = []
            try:
                for col in ifc_file.by_type("IfcColumn"):
                    try:
                        mat = ifcopenshell.util.placement.get_local_placement(col.ObjectPlacement)
                        col_xs.append(float(mat[0, 3]))
                        col_ys.append(float(mat[1, 3]))
                    except Exception:
                        continue
            except Exception:
                pass
            if not grid_x_vals and col_xs:
                for idx_x, vx in enumerate(_cluster_main_axes(col_xs), 1):
                    grid_x_vals[f"X{idx_x}"] = vx
            if not grid_y_vals and col_ys:
                for idx_y, vy in enumerate(_cluster_main_axes(col_ys), 1):
                    grid_y_vals[f"Y{idx_y}"] = vy

    _seed_main_grids()
    seeded_x = len(grid_x_vals) > 0
    seeded_y = len(grid_y_vals) > 0

    def _format_grid_ref(
        axis_map: Dict[str, float],
        prefix: str,
        val: float,
        locked_to_seed: bool,
    ) -> str:
        val = round(float(val), 2)
        nearest_k: Optional[str] = None
        nearest_diff = 0.0
        nearest_abs = float("inf")
        for k, v in axis_map.items():
            diff = val - v
            adiff = abs(diff)
            if adiff < 0.05:
                return k
            if adiff < nearest_abs:
                nearest_abs = adiff
                nearest_k = k
                nearest_diff = diff
        if nearest_k is not None and (locked_to_seed or nearest_abs <= 0.50):
            sign = "+" if nearest_diff >= 0 else "-"
            return f"{nearest_k} {sign} {abs(nearest_diff):.2f}"
        tag = f"{prefix}{len(axis_map) + 1}"
        axis_map[tag] = val
        return tag

    def get_or_create_grid_x(val: float) -> str:
        return _format_grid_ref(grid_x_vals, "X", val, seeded_x)

    def get_or_create_grid_y(val: float) -> str:
        return _format_grid_ref(grid_y_vals, "Y", val, seeded_y)

    # 4. Material registry helper
    materials_dict: Dict[str, Material] = {
        "CONC_280": Material(
            id="CONC_280",
            name="Structural Concrete 280 ksc",
            category="concrete",
            unit_cost_ref="MAT-CONC-01",
        ),
        "STEEL_STRUCT": Material(
            id="STEEL_STRUCT",
            name="Structural Steel",
            category="steel",
            unit_cost_ref="MAT-STEEL-DB16",
        ),
    }

    def resolve_material(elem, default_id: str = "CONC_280") -> str:
        try:
            mat = ifcopenshell.util.element.get_material(elem)
            mat_name = None
            if mat:
                if hasattr(mat, "Name") and mat.Name:
                    mat_name = str(mat.Name)
                elif mat.is_a("IfcMaterialLayerSetUsage"):
                    layers = mat.ForLayerSet.MaterialLayers
                    if layers and layers[0].Material and layers[0].Material.Name:
                        mat_name = str(layers[0].Material.Name)
                elif mat.is_a("IfcMaterialLayerSet"):
                    layers = mat.MaterialLayers
                    if layers and layers[0].Material and layers[0].Material.Name:
                        mat_name = str(layers[0].Material.Name)

            tag_str = getattr(elem, "Name", "") or ""
            combined_str = f"{mat_name or ''} {tag_str}".upper()

            if mat_name or tag_str:
                clean_id = re.sub(r"[^A-Za-z0-9_]", "_", (mat_name or tag_str).strip()).upper()[:24]
                if clean_id not in materials_dict:
                    if any(k in combined_str for k in ["TIMBER", "WOOD", "LUMBER", "PLYWOOD"]):
                        cat = "timber"
                        cost_ref = "MAT-TIMBER-01"
                    elif any(k in combined_str for k in ["STEEL", "METAL", "SS400", "SM490", "WIDE", "W-"]) or re.search(r"\b(W|H|2L|UB|UC)\d", combined_str):
                        cat = "steel"
                        cost_ref = "MAT-STEEL-STRUCT"
                    elif "CONC" in combined_str:
                        cat = "concrete"
                        cost_ref = "MAT-CONC-01"
                    else:
                        cat = "masonry"
                        cost_ref = "MAT-BRICK-01"

                    materials_dict[clean_id] = Material(
                        id=clean_id,
                        name=mat_name or tag_str,
                        category=cat,
                        unit_cost_ref=cost_ref,
                    )
                return clean_id
        except Exception:
            pass
        return default_id

    # 5. Elements extraction
    elements: List[Any] = []
    extracted_custom_ids = set()
    used_tags: Set[str] = set()

    def _unique_tag(base_tag: str, gid: str) -> str:
        if base_tag not in used_tags:
            used_tags.add(base_tag)
            return base_tag
        cand = f"{base_tag}-{gid[:8]}"
        if cand not in used_tags:
            used_tags.add(cand)
            return cand
        idx = 2
        while f"{cand}-{idx}" in used_tags:
            idx += 1
        final = f"{cand}-{idx}"
        used_tags.add(final)
        return final

    def _has_own_geometry(elem: Any) -> bool:
        rep = getattr(elem, "Representation", None)
        return bool(rep and getattr(rep, "Representations", None))

    def _has_decomposed_children(elem: Any) -> bool:
        for rel in getattr(elem, "IsDecomposedBy", None) or []:
            if getattr(rel, "RelatedObjects", None):
                return True
        return False

    def safe_by_type(type_name: str) -> List[Any]:
        try:
            return list(ifc_file.by_type(type_name))
        except Exception:
            return []

    # Build wall and roof children maps (IfcDoor and IfcWindow openings)
    wall_children_map: Dict[str, List[Union[IfcDoor, IfcWindow]]] = {}
    roof_children_map: Dict[str, List[Union[IfcDoor, IfcWindow]]] = {}

    for door in ifc_file.by_type("IfcDoor"):
        parent_host_elem = None
        try:
            for rel in getattr(door, "FillsVoids", []):
                opening = rel.RelatingOpeningElement
                for vrel in getattr(opening, "VoidsElements", []):
                    parent_host_elem = vrel.RelatingBuildingElement
                    break
                if parent_host_elem:
                    break
        except Exception:
            pass

        w = 0.90
        if getattr(door, "OverallWidth", None):
            w = float(door.OverallWidth)
            if w > 10:
                w /= 1000.0
        else:
            ps = ifcopenshell.util.element.get_psets(door)
            dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
            if dims.get("Width"):
                w = float(dims["Width"])
                if w > 10:
                    w /= 1000.0

        h = 2.00
        if getattr(door, "OverallHeight", None):
            h = float(door.OverallHeight)
            if h > 10:
                h /= 1000.0
        else:
            ps = ifcopenshell.util.element.get_psets(door)
            dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
            if dims.get("Height"):
                h = float(dims["Height"])
                if h > 10:
                    h /= 1000.0

        offset = 1.0
        is_reversed = False
        flipped = False
        if parent_host_elem:
            try:
                import numpy as np
                d_mat = ifcopenshell.util.placement.get_local_placement(door.ObjectPlacement)
                w_len, vec_D_wall, w_mat = _get_host_wall_geometry(parent_host_elem)
                dx = float(d_mat[0, 3] - w_mat[0, 3])
                dy = float(d_mat[1, 3] - w_mat[1, 3])
                w_dir = w_mat[:2, 0]
                offset = float(dx * w_dir[0] + dy * w_dir[1])

                x_local_3d = w_mat[:3, 0]
                dot_prod = float(vec_D_wall[0] * x_local_3d[0] + vec_D_wall[1] * x_local_3d[1] + vec_D_wall[2] * x_local_3d[2])
                if dot_prod < -1e-5:
                    is_reversed = True
                    offset = w_len - offset - w
                    if offset < 0:
                        offset = abs(offset)
                elif offset < 0:
                    offset = abs(offset)

                rel_mat = np.linalg.inv(w_mat) @ d_mat
                placement_flipped = bool(rel_mat[0, 0] < -0.5 or rel_mat[1, 1] < -0.5)
                flipped = is_reversed ^ placement_flipped
            except Exception:
                offset = 1.0

        op_type_str = None
        op_type = getattr(door, "OperationType", None)
        if not op_type:
            try:
                ps = ifcopenshell.util.element.get_psets(door)
                op_type = ps.get("PSet_DoorCommon", {}).get("OperationType") or ps.get("DoorCommon", {}).get("OperationType")
            except Exception:
                pass
        if not op_type:
            try:
                door_type = ifcopenshell.util.element.get_type(door)
                if door_type:
                    op_type = getattr(door_type, "OperationType", None)
            except Exception:
                pass
        if op_type:
            op_type_str = str(op_type)

        d_obj = IfcDoor(
            class_="IfcDoor",
            tag=_unique_tag(door.Name or f"DOOR-{door.GlobalId[:8]}", door.GlobalId),
            dimensions=Dimensions(width=round(w, 3), height=round(h, 3)),
            offset_distance=round(offset, 2),
            operation_type=op_type_str,
            flipped=flipped,
        )
        if parent_host_elem and (parent_host_elem.is_a("IfcRoof") or parent_host_elem.is_a("IfcWall")):
            extracted_custom_ids.add(door.GlobalId)
            if parent_host_elem.is_a("IfcRoof"):
                roof_children_map.setdefault(parent_host_elem.GlobalId, []).append(d_obj)
            else:
                wall_children_map.setdefault(parent_host_elem.GlobalId, []).append(d_obj)

    for window in ifc_file.by_type("IfcWindow"):
        parent_host_elem = None
        try:
            for rel in getattr(window, "FillsVoids", []):
                opening = rel.RelatingOpeningElement
                for vrel in getattr(opening, "VoidsElements", []):
                    parent_host_elem = vrel.RelatingBuildingElement
                    break
                if parent_host_elem:
                    break
        except Exception:
            pass

        w = 1.20
        if getattr(window, "OverallWidth", None):
            w = float(window.OverallWidth)
            if w > 10:
                w /= 1000.0
        else:
            ps = ifcopenshell.util.element.get_psets(window)
            dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
            if dims.get("Width"):
                w = float(dims["Width"])
                if w > 10:
                    w /= 1000.0

        h = 1.50
        if getattr(window, "OverallHeight", None):
            h = float(window.OverallHeight)
            if h > 10:
                h /= 1000.0
        else:
            ps = ifcopenshell.util.element.get_psets(window)
            dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
            if dims.get("Height"):
                h = float(dims["Height"])
                if h > 10:
                    h /= 1000.0

        offset = 1.0
        is_reversed = False
        flipped = False
        if parent_host_elem:
            try:
                import numpy as np
                win_mat = ifcopenshell.util.placement.get_local_placement(window.ObjectPlacement)
                w_len, vec_D_wall, w_mat = _get_host_wall_geometry(parent_host_elem)
                dx = float(win_mat[0, 3] - w_mat[0, 3])
                dy = float(win_mat[1, 3] - w_mat[1, 3])
                w_dir = w_mat[:2, 0]
                offset = float(dx * w_dir[0] + dy * w_dir[1])

                x_local_3d = w_mat[:3, 0]
                dot_prod = float(vec_D_wall[0] * x_local_3d[0] + vec_D_wall[1] * x_local_3d[1] + vec_D_wall[2] * x_local_3d[2])
                if dot_prod < -1e-5:
                    is_reversed = True
                    offset = w_len - offset - w
                    if offset < 0:
                        offset = abs(offset)
                elif offset < 0:
                    offset = abs(offset)

                rel_mat = np.linalg.inv(w_mat) @ win_mat
                placement_flipped = bool(rel_mat[0, 0] < -0.5 or rel_mat[1, 1] < -0.5)
                flipped = is_reversed ^ placement_flipped
            except Exception:
                offset = 1.0

        op_type_str = None
        op_type = getattr(window, "PartitioningType", None) or getattr(window, "OperationType", None)
        if not op_type:
            try:
                ps = ifcopenshell.util.element.get_psets(window)
                op_type = ps.get("PSet_WindowCommon", {}).get("PartitioningType") or ps.get("WindowCommon", {}).get("PartitioningType")
            except Exception:
                pass
        if op_type:
            op_type_str = str(op_type)

        win_obj = IfcWindow(
            class_="IfcWindow",
            tag=_unique_tag(window.Name or f"WIN-{window.GlobalId[:8]}", window.GlobalId),
            dimensions=Dimensions(width=round(w, 3), height=round(h, 3)),
            offset_distance=round(offset, 2),
            sill_height=0.80,
            operation_type=op_type_str,
            flipped=flipped,
        )
        if parent_host_elem and (parent_host_elem.is_a("IfcRoof") or parent_host_elem.is_a("IfcWall")):
            extracted_custom_ids.add(window.GlobalId)
            if parent_host_elem.is_a("IfcRoof"):
                roof_children_map.setdefault(parent_host_elem.GlobalId, []).append(win_obj)
            else:
                wall_children_map.setdefault(parent_host_elem.GlobalId, []).append(win_obj)

    # 5.1 Extract Columns
    for col in ifc_file.by_type("IfcColumn"):
        extracted_custom_ids.add(col.GlobalId)
        tag = _unique_tag(col.Name or f"COL-{col.GlobalId[:8]}", col.GlobalId)
        w, d = 0.3, 0.3

        ps = ifcopenshell.util.element.get_psets(col)
        dims = ps.get("Dimensions", {}) or ps.get("PSet_Revit_Dimensions", {}) or ps.get("Qto_ColumnBaseQuantities", {})
        if "Width" in dims and dims["Width"]:
            w = float(dims["Width"])
            if w > 10:
                w /= 1000.0
        elif "OverallWidth" in dims and dims["OverallWidth"]:
            w = float(dims["OverallWidth"])
            if w > 10:
                w /= 1000.0

        if "Depth" in dims and dims["Depth"]:
            d = float(dims["Depth"])
            if d > 10:
                d /= 1000.0
        elif "OverallDepth" in dims and dims["OverallDepth"]:
            d = float(dims["OverallDepth"])
            if d > 10:
                d /= 1000.0

        try:
            mat = ifcopenshell.util.placement.get_local_placement(col.ObjectPlacement)
            grid_tag_x = get_or_create_grid_x(mat[0, 3])
            grid_tag_y = get_or_create_grid_y(mat[1, 3])
        except Exception:
            grid_tag_x = get_or_create_grid_x(float(len(grid_x_vals) * 5.0))
            grid_tag_y = get_or_create_grid_y(float(len(grid_y_vals) * 5.0))

        st_id = get_elem_storey(col)
        mat_id = resolve_material(col, "CONC_280")
        mat_obj = materials_dict.get(mat_id)
        mat_cat = mat_obj.category if mat_obj else "concrete"

        rebar_cfg = (
            ColumnReinforcement(main="4-DB16", stirrups="RB6 @ 0.15m")
            if mat_cat == "concrete"
            else None
        )

        elements.append(
            IfcColumn(
                **{
                    "class": "IfcColumn",
                    "tag": tag,
                    "material": mat_id,
                    "profile": BoxProfile(shape="BOX", width=round(w, 3), depth=round(d, 3)),
                    "placement": ColumnPlacement(
                        grid=(grid_tag_x, grid_tag_y),
                        base_storey=st_id,
                        top_storey=st_id,
                    ),
                    "reinforcement": rebar_cfg,
                }
            )
        )

    # 5.2 Extract Beams
    for idx, beam in enumerate(ifc_file.by_type("IfcBeam")):
        extracted_custom_ids.add(beam.GlobalId)
        tag = _unique_tag(beam.Name or f"BEAM-{beam.GlobalId[:8]}", beam.GlobalId)
        w, d = 0.2, 0.4
        ps = ifcopenshell.util.element.get_psets(beam)
        dims = ps.get("Dimensions", {}) or ps.get("PSet_Revit_Dimensions", {}) or ps.get("Qto_BeamBaseQuantities", {})
        type_dims = ps.get("PSet_Revit_Type_Dimensions", {}) or ps.get("PSet_Revit_Type_Construction", {}) or ps.get("Pset_BeamCommon", {}) or {}
        length = float(dims.get("Length", 4.0)) if dims.get("Length") else 4.0
        if length > 100:
            length /= 1000.0

        if "bf" in type_dims and type_dims["bf"]:
            w = float(type_dims["bf"])
            if w > 10:
                w /= 1000.0
        elif "FlangeWidth" in type_dims and type_dims["FlangeWidth"]:
            w = float(type_dims["FlangeWidth"])
            if w > 10:
                w /= 1000.0
        elif "Width" in type_dims and type_dims["Width"]:
            w = float(type_dims["Width"])
            if w > 10:
                w /= 1000.0
        elif "Width" in dims and dims["Width"]:
            w = float(dims["Width"])
            if w > 10:
                w /= 1000.0
        elif "OverallWidth" in dims and dims["OverallWidth"]:
            w = float(dims["OverallWidth"])
            if w > 10:
                w /= 1000.0

        if "d" in type_dims and type_dims["d"]:
            d = float(type_dims["d"])
            if d > 10:
                d /= 1000.0
        elif "OverallDepth" in type_dims and type_dims["OverallDepth"]:
            d = float(type_dims["OverallDepth"])
            if d > 10:
                d /= 1000.0
        elif "Depth" in type_dims and type_dims["Depth"]:
            d = float(type_dims["Depth"])
            if d > 10:
                d /= 1000.0
        elif "Depth" in dims and dims["Depth"]:
            d = float(dims["Depth"])
            if d > 10:
                d /= 1000.0
        elif "OverallDepth" in dims and dims["OverallDepth"]:
            d = float(dims["OverallDepth"])
            if d > 10:
                d /= 1000.0

        beam_solid = None
        if beam.Representation:
            for rep in beam.Representation.Representations:
                if rep.RepresentationType in ("SweptSolid", "AdvancedSweptSolid", "SolidModel"):
                    for it in rep.Items:
                        if it.is_a("IfcExtrudedAreaSolid"):
                            beam_solid = it
                            break

        if beam_solid:
            if hasattr(beam_solid, "Depth") and float(beam_solid.Depth) > 0:
                length = float(beam_solid.Depth)
            if hasattr(beam_solid, "SweptArea") and beam_solid.SweptArea:
                sa = beam_solid.SweptArea
                if sa.is_a("IfcRectangleProfileDef"):
                    w = float(sa.XDim)
                    d = float(sa.YDim)

        if (w == 0.2 and d == 0.4) or w <= 0 or d <= 0:
            bbox = _extract_bounding_box(beam)
            if bbox:
                if bbox.width > 0:
                    w = bbox.width
                if bbox.height > 0:
                    d = bbox.height
                elif bbox.depth > 0:
                    d = bbox.depth

        try:
            mat = ifcopenshell.util.placement.get_local_placement(beam.ObjectPlacement)
            sx, sy = float(mat[0, 3]), float(mat[1, 3])
            dx, dy = float(mat[0, 0]), float(mat[1, 0])
            if beam_solid:
                ext_dir = np.array(beam_solid.ExtrudedDirection.DirectionRatios if hasattr(beam_solid, "ExtrudedDirection") else [0.0, 0.0, 1.0])
                if hasattr(beam_solid, "Position") and beam_solid.Position:
                    try:
                        pos_mat = ifcopenshell.util.placement.get_axis2placement(beam_solid.Position)
                        ext_dir = pos_mat[:3, :3] @ ext_dir
                    except Exception:
                        pass
                world_dir = mat[:3, :3] @ ext_dir
                w_dx, w_dy = float(world_dir[0]), float(world_dir[1])
                norm = math.hypot(w_dx, w_dy)
                if norm > 1e-4:
                    dx, dy = w_dx / norm, w_dy / norm
            ex, ey = sx + dx * length, sy + dy * length
            from_g = (get_or_create_grid_x(sx), get_or_create_grid_y(sy))
            to_g = (get_or_create_grid_x(ex), get_or_create_grid_y(ey))
            if from_g == to_g:
                to_g = (get_or_create_grid_x(ex + 0.1), to_g[1])
        except Exception:
            gx_keys = list(grid_x_vals.keys()) or ["X1", "X2"]
            gy_keys = list(grid_y_vals.keys()) or ["Y1", "Y2"]
            from_g = (gx_keys[0], gy_keys[0])
            to_g = (gx_keys[-1], gy_keys[-1])

        st_id = get_elem_storey(beam)
        mat_id = resolve_material(beam, "CONC_280")
        mat_obj = materials_dict.get(mat_id)
        mat_cat = mat_obj.category if mat_obj else "concrete"

        rebar_cfg = (
            BeamReinforcement(
                main_top="2-DB16",
                main_bottom="2-DB16",
                stirrups="RB6 @ 0.15m",
            )
            if mat_cat == "concrete"
            else None
        )

        elements.append(
            IfcBeam(
                **{
                    "class": "IfcBeam",
                    "tag": tag,
                    "material": mat_id,
                    "profile": BoxProfile(shape="BOX", width=round(w, 3), depth=round(d, 3)),
                    "placement": BeamPlacement(
                        from_grid=from_g,
                        to_grid=to_g,
                        storey=st_id,
                    ),
                    "reinforcement": rebar_cfg,
                }
            )
        )

    # 5.3 Extract Walls (IfcWall and IfcWallStandardCase)
    for idx, wall in enumerate(ifc_file.by_type("IfcWall")):
        extracted_custom_ids.add(wall.GlobalId)
        tag = _unique_tag(wall.Name or f"WALL-{wall.GlobalId[:8]}", wall.GlobalId)
        th = 0.15
        h = 2.8

        ps = ifcopenshell.util.element.get_psets(wall)
        dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
        length = float(dims.get("Length", 3.0)) if dims.get("Length") else 3.0
        if "Width" in dims and dims["Width"]:
            th = float(dims["Width"])
            if th > 10:
                th /= 1000.0
        elif ps.get("PSet_Revit_Type_Construction", {}).get("Width"):
            th = float(ps["PSet_Revit_Type_Construction"]["Width"])
            if th > 10:
                th /= 1000.0

        constraints = ps.get("PSet_Revit_Constraints", {})
        if constraints.get("Unconnected Height"):
            h = float(constraints["Unconnected Height"])
            if h > 50:
                h /= 1000.0
        elif "Height" in dims and dims["Height"]:
            h = float(dims["Height"])
            if h > 50:
                h /= 1000.0

        # Check solid representation for length/thickness/height
        wall_solid = None
        if hasattr(wall, "Representation") and wall.Representation:
            for rep in wall.Representation.Representations:
                for item in getattr(rep, "Items", []):
                    if item.is_a("IfcExtrudedAreaSolid"):
                        wall_solid = item
                        break
                if wall_solid:
                    break

        offset_local_x = 0.0
        has_solid_rect = False
        if wall_solid:
            if getattr(wall_solid, "Depth", None):
                h = float(wall_solid.Depth)
            sa = getattr(wall_solid, "SweptArea", None)
            if sa and sa.is_a("IfcRectangleProfileDef"):
                length = float(sa.XDim)
                th = float(sa.YDim)
                has_solid_rect = True
                pos_loc = getattr(getattr(sa, "Position", None), "Location", None)
                if pos_loc and hasattr(pos_loc, "Coordinates"):
                    offset_local_x = float(pos_loc.Coordinates[0])

        try:
            mat = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
            cx, cy = float(mat[0, 3]), float(mat[1, 3])
            dx, dy = float(mat[0, 0]), float(mat[1, 0])
            norm = math.hypot(dx, dy)
            if norm > 1e-6:
                dx, dy = dx / norm, dy / norm
            else:
                dx, dy = 1.0, 0.0

            if has_solid_rect:
                start_l = offset_local_x - length / 2.0
                end_l = offset_local_x + length / 2.0
                sx, sy = cx + dx * start_l, cy + dy * start_l
                ex, ey = cx + dx * end_l, cy + dy * end_l
            else:
                sx, sy = cx, cy
                ex, ey = sx + dx * length, sy + dy * length
        except Exception:
            sx, sy = 0.0, 0.0
            ex, ey = 3.0, 0.0

        gx1 = get_or_create_grid_x(sx)
        gy1 = get_or_create_grid_y(sy)
        gx2 = get_or_create_grid_x(ex)
        gy2 = get_or_create_grid_y(ey)

        if gx1 == gx2 and gy1 == gy2:
            gx2 = get_or_create_grid_x(ex + 0.1)

        st_id = get_elem_storey(wall)
        mat_id = resolve_material(wall, "CONC_280")
        elements.append(
            IfcWall(
                **{
                    "class": "IfcWall",
                    "tag": tag,
                    "material": mat_id,
                    "thickness": round(th, 3),
                    "height": round(h, 3),
                    "placement": WallPlacement(
                        from_grid=(gx1, gy1),
                        to_grid=(gx2, gy2),
                        storey=st_id,
                    ),
                    "children": wall_children_map.get(wall.GlobalId, []),
                }
            )
        )

    # 5.4 Extract Slabs (IfcSlab)
    for idx, slab in enumerate(ifc_file.by_type("IfcSlab")):
        extracted_custom_ids.add(slab.GlobalId)
        tag = _unique_tag(slab.Name or f"SLAB-{slab.GlobalId[:8]}", slab.GlobalId)
        th = 0.15
        ps = ifcopenshell.util.element.get_psets(slab)
        dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {})
        if dims.get("Thickness"):
            th = float(dims["Thickness"])
            if th > 10:
                th /= 1000.0
        elif ps.get("PSet_Revit_Type_Construction", {}).get("Default Thickness"):
            th = float(ps["PSet_Revit_Type_Construction"]["Default Thickness"])
            if th > 10:
                th /= 1000.0

        st_id = get_elem_storey(slab)
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        offset_z = 0.0

        if geom_settings is not None:
            try:
                import ifcopenshell.geom
                import numpy as np
                shape = ifcopenshell.geom.create_shape(geom_settings, slab)
                verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                if len(verts) > 0:
                    if hasattr(shape, "transformation") and shape.transformation:
                        T = np.array(shape.transformation.matrix, dtype=np.float64).reshape(4, 4)
                        verts_world = (np.hstack([verts, np.ones((len(verts), 1))]) @ T)[:, :3]
                    else:
                        mat = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
                        verts_world = (verts @ mat[:3, :3].T) + mat[:3, 3]
                    min_w = verts_world.min(axis=0)
                    max_w = verts_world.max(axis=0)
                    gx1 = get_or_create_grid_x(min_w[0])
                    gy1 = get_or_create_grid_y(min_w[1])
                    gx2 = get_or_create_grid_x(max_w[0])
                    gy2 = get_or_create_grid_y(max_w[1])
                    if (max_w[2] - min_w[2]) > 0.005:
                        th = float(max_w[2] - min_w[2])
                    offset_z = float(max_w[2] - st_elev)
            except Exception:
                area = float(dims.get("Area", 16.0)) if dims.get("Area") else 16.0
                side = max(1.0, float(area) ** 0.5)
                try:
                    mat = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
                    sx, sy = float(mat[0, 3]), float(mat[1, 3])
                except Exception:
                    sx, sy = float(idx * 5.0), 0.0
                gx1 = get_or_create_grid_x(sx)
                gy1 = get_or_create_grid_y(sy)
                gx2 = get_or_create_grid_x(sx + side)
                gy2 = get_or_create_grid_y(sy + side)
        else:
            area = float(dims.get("Area", 16.0)) if dims.get("Area") else 16.0
            side = max(1.0, float(area) ** 0.5)
            try:
                mat = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
                sx, sy = float(mat[0, 3]), float(mat[1, 3])
            except Exception:
                sx, sy = float(idx * 5.0), 0.0
            gx1 = get_or_create_grid_x(sx)
            gy1 = get_or_create_grid_y(sy)
            gx2 = get_or_create_grid_x(sx + side)
            gy2 = get_or_create_grid_y(sy + side)

        mat_id = resolve_material(slab, "CONC_280")
        elements.append(
            IfcSlab(
                **{
                    "class": "IfcSlab",
                    "tag": tag,
                    "material": mat_id,
                    "thickness": round(th, 3),
                    "placement": SlabPlacement(
                        boundary=[(gx1, gy1), (gx2, gy1), (gx2, gy2), (gx1, gy2)],
                        storey=st_id,
                        offset_z=round(offset_z, 3),
                    ),
                }
            )
        )

    # 5.5 Extract Footings
    for idx, footing in enumerate(ifc_file.by_type("IfcFooting")):
        extracted_custom_ids.add(footing.GlobalId)
        tag = _unique_tag(footing.Name or f"F2-{idx + 1:02d}", footing.GlobalId)
        st_id = get_elem_storey(footing)
        placement, dims = extract_custom_placement_and_dims(footing, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": f"ifc/{footing.is_a()}/{tag}#{footing.GlobalId}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "structure/footings",
                }
            )
        )

    # 5.6 Extract Roofs (IfcRoof)
    for idx, roof in enumerate(ifc_file.by_type("IfcRoof")):
        extracted_custom_ids.add(roof.GlobalId)
        tag = _unique_tag(roof.Name or f"ROOF-{roof.GlobalId[:8]}", roof.GlobalId)
        st_id = get_elem_storey(roof)
        ps = ifcopenshell.util.element.get_psets(roof)

        pitch = 0.0
        roof_verts = None
        if ps.get("PSet_Revit_Type_Construction", {}).get("Pitch"):
            pitch = float(ps["PSet_Revit_Type_Construction"]["Pitch"])
        elif "Flat Roof" in (roof.Name or ""):
            pitch = 0.0
        elif geom_settings is not None:
            try:
                import ifcopenshell.geom
                import numpy as np
                shape = ifcopenshell.geom.create_shape(geom_settings, roof)
                roof_verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                if len(roof_verts) > 0:
                    min_z = float(roof_verts[:, 2].min())
                    max_z = float(roof_verts[:, 2].max())
                    dz = max_z - min_z
                    min_x, max_x = float(roof_verts[:, 0].min()), float(roof_verts[:, 0].max())
                    min_y, max_y = float(roof_verts[:, 1].min()), float(roof_verts[:, 1].max())
                    span = min(max_x - min_x, max_y - min_y)
                    if dz > 0.05 and span > 0.1:
                        pitch_rad = math.atan(dz / (span / 2.0))
                        pitch = round(math.degrees(pitch_rad), 1)
            except Exception:
                pass

        roof_type = "FLAT" if pitch == 0.0 else "HIP"

        if roof_verts is not None and len(roof_verts) > 0:
            min_x, max_x = float(roof_verts[:, 0].min()), float(roof_verts[:, 0].max())
            min_y, max_y = float(roof_verts[:, 1].min()), float(roof_verts[:, 1].max())
            gx1 = get_or_create_grid_x(min_x)
            gy1 = get_or_create_grid_y(min_y)
            gx2 = get_or_create_grid_x(max_x)
            gy2 = get_or_create_grid_y(max_y)
            boundary = [
                (gx1, gy1),
                (gx2, gy1),
                (gx2, gy2),
                (gx1, gy2),
            ]
        else:
            gx_keys = list(grid_x_vals.keys()) or ["X1", "X2"]
            gy_keys = list(grid_y_vals.keys()) or ["Y1", "Y2"]
            boundary = [
                (gx_keys[0], gy_keys[0]),
                (gx_keys[-1], gy_keys[0]),
                (gx_keys[-1], gy_keys[-1]),
                (gx_keys[0], gy_keys[-1]),
            ]

        mat_id = resolve_material(roof, "CONC_280")
        roof_children = roof_children_map.get(roof.GlobalId, [])

        elements.append(
            IfcRoof(
                **{
                    "class": "IfcRoof",
                    "tag": tag,
                    "material": mat_id,
                    "roof_type": roof_type,
                    "placement": RoofPlacement(
                        boundary=boundary,
                        storey=st_id,
                        overhang=0.0,
                    ),
                    "covering": RoofCoveringConfig(pitch=pitch),
                    "children": roof_children,
                }
            )
        )

    # 5.6.1 Extract Spaces (IfcSpace)
    for space in ifc_file.by_type("IfcSpace"):
        extracted_custom_ids.add(space.GlobalId)
        tag = _unique_tag(space.Name or f"SPACE-{space.GlobalId[:8]}", space.GlobalId)
        st_id = get_elem_storey(space)
        st_elev = storey_elevation_by_id.get(st_id, 0.0)

        space_h = 2.80
        poly_pts = None
        if geom_settings is not None:
            try:
                import ifcopenshell.geom
                shape = ifcopenshell.geom.create_shape(geom_settings, space)
                verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                if len(verts) > 0:
                    min_z = float(verts[:, 2].min())
                    max_z = float(verts[:, 2].max())
                    if max_z > min_z + 0.1:
                        space_h = round(max_z - min_z, 2)
                    min_x, max_x = float(verts[:, 0].min()), float(verts[:, 0].max())
                    min_y, max_y = float(verts[:, 1].min()), float(verts[:, 1].max())
                    gx1 = get_or_create_grid_x(min_x)
                    gy1 = get_or_create_grid_y(min_y)
                    gx2 = get_or_create_grid_x(max_x)
                    gy2 = get_or_create_grid_y(max_y)
                    boundary = [(gx1, gy1), (gx2, gy1), (gx2, gy2), (gx1, gy2)]
            except Exception:
                boundary = None
        else:
            boundary = None

        if not boundary:
            gx_keys = list(grid_x_vals.keys()) or ["X1", "X2"]
            gy_keys = list(grid_y_vals.keys()) or ["Y1", "Y2"]
            boundary = [
                (gx_keys[0], gy_keys[0]),
                (gx_keys[-1], gy_keys[0]),
                (gx_keys[-1], gy_keys[-1]),
                (gx_keys[0], gy_keys[-1]),
            ]

        elements.append(
            IfcSpace(
                **{
                    "class": "IfcSpace",
                    "tag": tag,
                    "name": space.Name or tag,
                    "long_name": getattr(space, "LongName", None),
                    "height": space_h,
                    "placement": SpacePlacement(
                        boundary=boundary,
                        storey=st_id,
                    ),
                    "properties": {},
                }
            )
        )

    # 5.7 Extract Coverings (IfcCovering / Ceilings)
    for cov in ifc_file.by_type("IfcCovering"):
        extracted_custom_ids.add(cov.GlobalId)
        tag = _unique_tag(cov.Name or f"COV-{cov.GlobalId[:8]}", cov.GlobalId)
        st_id = get_elem_storey(cov)
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        ps = ifcopenshell.util.element.get_psets(cov)
        dims = ps.get("PSet_Revit_Dimensions", {}) or ps.get("Dimensions", {}) or ps.get("Qto_CoveringBaseQuantities", {})
        area = float(dims.get("Area", 10.0)) if dims.get("Area") else 10.0
        th = 0.0
        if dims.get("Thickness"):
            th = float(dims["Thickness"])
        elif ps.get("PSet_Revit_Type_Construction", {}).get("Thickness"):
            th = float(ps["PSet_Revit_Type_Construction"]["Thickness"])
        if th > 10:
            th /= 1000.0
        if th <= 0.0:
            th = 0.02  # Default 20mm (0.02m) gypsum ceiling

        pred_type = "CEILING"
        if getattr(cov, "PredefinedType", None):
            pred_type = str(cov.PredefinedType)
        if pred_type not in ["CEILING", "FLOORING", "SKIRTING", "CLADDING", "ROOFING", "INSULATION", "MEMBRANE"]:
            pred_type = "CEILING"

        mat_z = 0.0
        try:
            mat = ifcopenshell.util.placement.get_local_placement(cov.ObjectPlacement)
            mat_z = float(mat[2, 3])
        except Exception:
            pass

        world_z = mat_z
        boundary = None
        if geom_settings is not None:
            try:
                shape = ifcopenshell.geom.create_shape(geom_settings, cov)
                verts = shape.geometry.verts
                if verts:
                    xs = verts[0::3]
                    ys = verts[1::3]
                    zs = verts[2::3]
                    min_z = min(zs)
                    world_z = mat_z + min_z

                    min_x, max_x = min(xs), max(xs)
                    min_y, max_y = min(ys), max(ys)
                    if abs(max_x - min_x) > 0.05 and abs(max_y - min_y) > 0.05:
                        gx1 = get_or_create_grid_x(min_x)
                        gy1 = get_or_create_grid_y(min_y)
                        gx2 = get_or_create_grid_x(max_x)
                        gy2 = get_or_create_grid_y(max_y)
                        if gx1 != gx2 and gy1 != gy2:
                            boundary = [(gx1, gy1), (gx2, gy1), (gx2, gy2), (gx1, gy2)]
            except Exception:
                pass

        offset_z = round(float(world_z - st_elev), 3)

        mat_id = resolve_material(cov, "CONC_280")
        elements.append(
            IfcCovering(
                **{
                    "class": "IfcCovering",
                    "tag": tag,
                    "covering_type": pred_type,
                    "material": mat_id,
                    "thickness": round(th, 3),
                    "placement": CoveringPlacement(
                        storey=st_id,
                        offset_z=offset_z,
                        area=round(area, 3),
                        boundary=boundary,
                    ),
                }
            )
        )

    # 5.8 Extract Stairs
    for stair in ifc_file.by_type("IfcStair"):
        extracted_custom_ids.add(stair.GlobalId)
        tag = _unique_tag(stair.Name or f"STAIR-{stair.GlobalId[:8]}", stair.GlobalId)
        st_id = get_elem_storey(stair)
        placement, dims = extract_custom_placement_and_dims(stair, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": stair.Name or tag,
                    "source": f"ifc/{stair.is_a()}/{tag}#{stair.GlobalId}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "circulation/stairs",
                }
            )
        )

    # 5.9 Extract Stair Flights
    for flight in ifc_file.by_type("IfcStairFlight"):
        extracted_custom_ids.add(flight.GlobalId)
        tag = _unique_tag(flight.Name or f"FLIGHT-{flight.GlobalId[:8]}", flight.GlobalId)
        st_id = get_elem_storey(flight)
        placement, dims = extract_custom_placement_and_dims(flight, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": flight.Name or tag,
                    "source": f"ifc/{flight.is_a()}/{tag}#{flight.GlobalId}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "circulation/stairflights",
                }
            )
        )

    # 5.10 Extract Railings
    for railing in ifc_file.by_type("IfcRailing"):
        extracted_custom_ids.add(railing.GlobalId)
        tag = _unique_tag(railing.Name or f"RAILING-{railing.GlobalId[:8]}", railing.GlobalId)
        st_id = get_elem_storey(railing)

        ps = ifcopenshell.util.element.get_psets(railing)
        h = 1.00
        if ps.get("Pset_RailingCommon", {}).get("Height"):
            h = float(ps["Pset_RailingCommon"]["Height"])
        elif ps.get("PSet_Revit_Type_Construction", {}).get("Railing Height"):
            h = float(ps["PSet_Revit_Type_Construction"]["Railing Height"])

        pred_type = "HANDRAIL"
        if getattr(railing, "PredefinedType", None) and str(railing.PredefinedType) != "NOTDEFINED":
            pred_type = str(railing.PredefinedType)
        elif "GUARD" in tag.upper():
            pred_type = "GUARDRAIL"

        p1_x, p1_y, p1_z = 0.0, 0.0, 0.0
        p2_x, p2_y, p2_z = 0.0, 3.0, 0.0

        w_min, w_max = None, None
        if geom_settings is not None:
            try:
                import numpy as np
                mat = ifcopenshell.util.placement.get_local_placement(railing.ObjectPlacement)
                shape = ifcopenshell.geom.create_shape(geom_settings, railing)
                verts = np.array(shape.geometry.verts).reshape(-1, 3)
                world_verts = (mat[:3, :3] @ verts.T).T + mat[:3, 3]

                w_min = world_verts.min(axis=0)
                w_max = world_verts.max(axis=0)

                st_elev = storey_elevation_by_id.get(st_id, 0.0)

                dx = w_max[0] - w_min[0]
                dy = w_max[1] - w_min[1]

                p1_z = float(w_min[2]) - st_elev
                p2_z = float(w_max[2]) - h - st_elev
                p1_y = w_min[1]
                p2_y = w_max[1]
                p1_x = (w_min[0] + w_max[0]) / 2.0
                p2_x = p1_x
            except Exception:
                pass

        gx1 = get_or_create_grid_x(p1_x)
        gy1 = get_or_create_grid_y(p1_y)
        gx2 = get_or_create_grid_x(p2_x)
        gy2 = get_or_create_grid_y(p2_y)

        from debim.schema import RailingPlacement, IfcRailing
        elements.append(
            IfcRailing(
                **{
                    "class": "IfcRailing",
                    "tag": tag,
                    "predefined_type": pred_type,
                    "height": round(h, 3),
                    "post_spacing": 1.50,
                    "placement": RailingPlacement(
                        storey=st_id,
                        from_grid=(gx1, gy1),
                        to_grid=(gx2, gy2),
                        from_offset=(0.0, 0.0, round(p1_z, 3)),
                        to_offset=(0.0, 0.0, round(p2_z, 3)),
                    ),
                    "layer": "architecture/railings",
                }
            )
        )

    def extract_member_placement_and_dims(
        elem: Any,
        st_id: str,
    ) -> Tuple[CustomElementPlacement, Optional[Dimensions]]:
        st_elev = storey_elevation_by_id.get(st_id, 0.0)
        if geom_settings is not None:
            try:
                import ifcopenshell.geom
                import numpy as np

                shape = ifcopenshell.geom.create_shape(geom_settings, elem)
                verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
                if len(verts) >= 4:
                    mean = np.mean(verts, axis=0)
                    cov = np.cov(verts - mean, rowvar=False)
                    evals, evecs = np.linalg.eigh(cov)
                    axis = evecs[:, -1]
                    projections = (verts - mean) @ axis
                    p1 = mean + np.min(projections) * axis
                    p2 = mean + np.max(projections) * axis
                    if p1[2] > p2[2]:
                        p1, p2 = p2, p1

                    dp = p2 - p1
                    L = float(np.linalg.norm(dp))

                    if L > 1e-4 and abs(dp[2]) > 1e-4 and math.hypot(dp[0], dp[1]) > 1e-3:
                        phi = float(math.asin(max(-1.0, min(1.0, dp[2] / L))))
                        psi = float(math.atan2(dp[1], dp[0]))

                        c_phi, s_phi = math.cos(phi), math.sin(phi)
                        c_psi, s_psi = math.cos(psi), math.sin(psi)
                        Ry = np.array([[c_phi, 0, -s_phi], [0, 1, 0], [s_phi, 0, c_phi]])
                        Rz = np.array([[c_psi, -s_psi, 0], [s_psi, c_psi, 0], [0, 0, 1]])
                        R = Rz @ Ry

                        rot = _extract_euler_angles(R)

                        v_local = (verts - mean) @ R
                        w = round(L, 3)
                        d = round(float(np.max(v_local[:, 1]) - np.min(v_local[:, 1])), 3)
                        h = round(float(np.max(v_local[:, 2]) - np.min(v_local[:, 2])), 3)
                        if d <= 0.0:
                            d = 0.2
                        if h <= 0.0:
                            h = 0.2

                        center_pos = (
                            round(float(mean[0]), 3),
                            round(float(mean[1]), 3),
                            round(float(mean[2] - st_elev), 3),
                        )
                        placement = CustomElementPlacement(
                            position=center_pos,
                            storey=st_id,
                            rotation=rot,
                        )
                        dims = Dimensions(width=w, depth=d, height=h)
                        return placement, dims
            except Exception:
                pass

        return extract_custom_placement_and_dims(elem, st_id)

    # 5.11 Extract Members
    for member in safe_by_type("IfcMember"):
        if member.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(member.GlobalId)
        tag = _unique_tag(member.Name or f"MEMBER-{member.GlobalId[:8]}", member.GlobalId)
        st_id = get_elem_storey(member)
        if member.Name and "stair" in member.Name.lower():
            placement, dims = extract_custom_placement_and_dims(member, st_id)
        else:
            placement, dims = extract_member_placement_and_dims(member, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": member.Name or tag,
                    "source": f"ifc/{member.is_a()}/{tag}#{member.GlobalId}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": "structure/members",
                }
            )
        )

    assets_dir_path = Path(assets_dir)

    # 5.12 Extract Furnishing Elements & Furniture
    for furn in safe_by_type("IfcFurnishingElement") + safe_by_type("IfcFurniture"):
        if furn.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(furn.GlobalId)
        tag = _unique_tag(furn.Name or f"FURN-{furn.GlobalId[:8]}", furn.GlobalId)
        name = furn.Name or tag
        st_id = get_elem_storey(furn)
        placement, dims = extract_custom_placement_and_dims(furn, st_id)

        unit_scale = 1.0
        if ifc_file is not None:
            try:
                import ifcopenshell.util.unit
                unit_scale = ifcopenshell.util.unit.calculate_unit_scale(ifc_file) or 1.0
            except Exception:
                unit_scale = 1.0

        pos_m = (
            round(placement.position[0] * unit_scale, 4),
            round(placement.position[1] * unit_scale, 4),
            round(placement.position[2] * unit_scale, 4),
        )

        furniture_placement = FurniturePlacement(
            position=pos_m,
            storey=st_id,
            rotation=placement.rotation,
        )

        if bake_assets:
            slug = _derive_furniture_slug(furn.Name)
            _bake_element_to_glb(furn, slug, assets_dir_path, geom_settings)

        if furn.is_a("IfcFurniture"):
            elements.append(
                IfcFurniture(
                    class_="IfcFurniture",
                    tag=tag,
                    name=name,
                    dimensions=dims,
                    placement=furniture_placement,
                    layer="interior/furniture",
                )
            )
        elif furn.is_a() == "IfcFurnishingElement":
            elements.append(
                IfcFurnishingElement(
                    class_="IfcFurnishingElement",
                    tag=tag,
                    name=name,
                    dimensions=dims,
                    placement=furniture_placement,
                    layer="interior/furniture",
                )
            )
        else:
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": name,
                        "source": f"ifc/{furn.is_a()}/{tag}#{furn.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": "interior/furniture",
                    }
                )
            )

    # 5.13 Extract MEP Flow Segments (IfcDuctSegment, IfcPipeSegment, IfcFlowSegment)
    for seg_cls in ["IfcDuctSegment", "IfcPipeSegment", "IfcFlowSegment"]:
        for seg in safe_by_type(seg_cls):
            if seg.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(seg.GlobalId)
            tag = _unique_tag(seg.Name or f"SEG-{seg.GlobalId[:8]}", seg.GlobalId)
            st_id = get_elem_storey(seg)
            layer = "mep/pipes" if seg.is_a("IfcPipeSegment") else "mep/ducts"
            placement, dims = extract_mep_spatial_placement_and_dims(seg, st_id)
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": f"ifc/{seg.is_a()}/{tag}#{seg.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": layer,
                    }
                )
            )

    # 5.17 Extract MEP Valves, Dampers, Flow Controllers & Distribution Control Elements
    for fc_elem in safe_by_type("IfcFlowController"):
        if fc_elem.is_a() != "IfcFlowController":
            continue
        if fc_elem.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(fc_elem.GlobalId)
        tag = _unique_tag(fc_elem.Name or f"FLOW_CTRL-{fc_elem.GlobalId[:8]}", fc_elem.GlobalId)
        st_id = get_elem_storey(fc_elem)
        placement_custom, dims = extract_custom_placement_and_dims(fc_elem, st_id)
        if dims is None or dims.width <= 0 or (dims.depth is not None and dims.depth <= 0) or dims.height <= 0:
            dims = Dimensions(width=0.8, depth=0.5, height=0.4)

        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": tag,
                    "source": f"ifc/{fc_elem.is_a()}/{tag}#{fc_elem.GlobalId}",
                    "placement": placement_custom,
                    "dimensions": dims,
                    "layer": "mep/flow_controllers",
                }
            )
        )

    mep_ctrl_configs = [
        ("IfcValve", "mep/valves", "VALVE"),
        ("IfcDamper", "mep/dampers", "DAMPER"),
        ("IfcDistributionControlElement", "mep/controls", "CTRL_ELEM"),
    ]
    for c_cls, c_layer, c_prefix in mep_ctrl_configs:
        for ctrl_elem in safe_by_type(c_cls):
            if ctrl_elem.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(ctrl_elem.GlobalId)
            tag = _unique_tag(ctrl_elem.Name or f"{c_prefix}-{ctrl_elem.GlobalId[:8]}", ctrl_elem.GlobalId)
            st_id = get_elem_storey(ctrl_elem)
            placement, dims = extract_custom_placement_and_dims(ctrl_elem, st_id)
            if dims is None or dims.width <= 0 or (dims.depth is not None and dims.depth <= 0) or dims.height <= 0:
                dims = Dimensions(width=0.2, depth=0.2, height=0.2)
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": f"ifc/{ctrl_elem.is_a()}/{tag}#{ctrl_elem.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": c_layer,
                    }
                )
            )

    # 5.14 Extract MEP Terminals (IfcAirTerminal, IfcSanitaryTerminal, IfcFlowTerminal)
    for term_cls in ["IfcAirTerminal", "IfcSanitaryTerminal", "IfcFlowTerminal"]:
        for term in safe_by_type(term_cls):
            if term.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(term.GlobalId)
            tag = _unique_tag(term.Name or f"TERM-{term.GlobalId[:8]}", term.GlobalId)
            st_id = get_elem_storey(term)
            if term_cls in ("IfcAirTerminal", "IfcFlowTerminal"):
                placement, dims = extract_mep_spatial_placement_and_dims(term, st_id)
            else:
                placement, dims = extract_custom_placement_and_dims(term, st_id)

            source_path = f"ifc/{term.is_a()}/{tag}#{term.GlobalId}"
            if term.is_a("IfcSanitaryTerminal") and bake_assets:
                slug = _derive_furniture_slug(term.Name or tag)
                source_path = f"assets/furniture/{slug}.glb"
                baked = _bake_element_to_glb(term, slug, assets_dir_path, geom_settings)
                if baked:
                    source_path = baked

            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": source_path,
                        "placement": placement,
                        "dimensions": dims,
                        "layer": "mep/terminals",
                    }
                )
            )

    # 5.15 Extract MEP Fittings (IfcFlowFitting, IfcPipeFitting, IfcDuctFitting)
    for fit_cls in ["IfcFlowFitting", "IfcPipeFitting", "IfcDuctFitting"]:
        for fit in safe_by_type(fit_cls):
            if fit.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(fit.GlobalId)
            tag = _unique_tag(fit.Name or f"FIT-{fit.GlobalId[:8]}", fit.GlobalId)
            st_id = get_elem_storey(fit)
            placement, dims = extract_fitting_placement_and_dims(fit, st_id)
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": f"ifc/{fit.is_a()}/{tag}#{fit.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": "mep/fittings",
                    }
                )
            )

    # 5.16 Extract Chimneys (IfcChimney)
    for chim in safe_by_type("IfcChimney"):
        if chim.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(chim.GlobalId)
        tag = _unique_tag(chim.Name or f"CHIMNEY-{chim.GlobalId[:8]}", chim.GlobalId)
        st_id = get_elem_storey(chim)
        placement_c, dims = extract_mep_spatial_placement_and_dims(chim, st_id)
        chim_placement = ChimneyPlacement(
            storey=st_id,
            position=placement_c.position,
            rotation=placement_c.rotation,
        )
        elements.append(
            IfcChimney(
                tag=tag,
                name=chim.Name or tag,
                dimensions=dims,
                placement=chim_placement,
                layer="architecture/chimneys",
            )
        )

    # 5.17 Extract MEP Energy Conversion Devices (IfcEnergyConversionDevice)
    for ecd in safe_by_type("IfcEnergyConversionDevice"):
        if ecd.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(ecd.GlobalId)
        tag = _unique_tag(ecd.Name or f"ECD-{ecd.GlobalId[:8]}", ecd.GlobalId)
        st_id = get_elem_storey(ecd)
        placement_c, dims = extract_mep_spatial_placement_and_dims(ecd, st_id)
        if ecd.is_a() == "IfcEnergyConversionDevice":
            ecd_placement = EnergyConversionPlacement(
                storey=st_id,
                position=placement_c.position,
                rotation=placement_c.rotation,
            )
            elements.append(
                IfcEnergyConversionDevice(
                    tag=tag,
                    name=ecd.Name or tag,
                    dimensions=dims,
                    placement=ecd_placement,
                    layer="mep/energy_conversion",
                )
            )
        else:
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": ecd.Name or tag,
                        "source": f"ifc/{ecd.is_a()}/{tag}#{ecd.GlobalId}",
                        "placement": placement_c,
                        "dimensions": dims,
                        "layer": "mep/energy_conversion",
                    }
                )
            )

    # 5.18 Extract MEP Flow Moving Devices (IfcFlowMovingDevice)
    for fmd in safe_by_type("IfcFlowMovingDevice"):
        if fmd.GlobalId in extracted_custom_ids:
            continue
        extracted_custom_ids.add(fmd.GlobalId)
        tag = _unique_tag(fmd.Name or f"FMD-{fmd.GlobalId[:8]}", fmd.GlobalId)
        st_id = get_elem_storey(fmd)
        placement_c, dims = extract_mep_spatial_placement_and_dims(fmd, st_id)
        if fmd.is_a() == "IfcFlowMovingDevice":
            fmd_placement = FlowMovingPlacement(
                storey=st_id,
                position=placement_c.position,
                rotation=placement_c.rotation,
            )
            elements.append(
                IfcFlowMovingDevice(
                    tag=tag,
                    name=fmd.Name or tag,
                    dimensions=dims,
                    placement=fmd_placement,
                    layer="mep/flow_moving",
                )
            )
        else:
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": fmd.Name or tag,
                        "source": f"ifc/{fmd.is_a()}/{tag}#{fmd.GlobalId}",
                        "placement": placement_c,
                        "dimensions": dims,
                        "layer": "mep/flow_moving",
                    }
                )
            )

    # 5.19 Extract Generic Proxies & Accessories (IfcBuildingElementProxy, IfcDiscreteAccessory)
    proxy_configs = [
        ("IfcBuildingElementProxy", "architecture/proxies", "PROXY"),
        ("IfcDiscreteAccessory", "structure/accessories", "ACC"),
    ]
    for p_cls, p_layer, p_prefix in proxy_configs:
        for proxy in safe_by_type(p_cls):
            if proxy.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(proxy.GlobalId)
            tag = _unique_tag(proxy.Name or f"{p_prefix}-{proxy.GlobalId[:8]}", proxy.GlobalId)
            st_id = get_elem_storey(proxy)
            placement, dims = extract_custom_placement_and_dims(proxy, st_id)
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": tag,
                        "source": f"ifc/{proxy.is_a()}/{tag}#{proxy.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": p_layer,
                    }
                )
            )

    # 5.17 Extract Plates (IfcPlate) and Building Element Parts (IfcBuildingElementPart)
    plate_configs = [
        ("IfcPlate", "structure/plates", "PLATE"),
        ("IfcBuildingElementPart", "structure/parts", "PART"),
    ]
    for p_cls, p_layer, p_prefix in plate_configs:
        for elem in safe_by_type(p_cls):
            if elem.GlobalId in extracted_custom_ids:
                continue
            extracted_custom_ids.add(elem.GlobalId)
            tag = _unique_tag(elem.Name or f"{p_prefix}-{elem.GlobalId[:8]}", elem.GlobalId)
            st_id = get_elem_storey(elem)
            placement, dims = extract_custom_placement_and_dims(elem, st_id)
            elements.append(
                IfcCustomElement(
                    **{
                        "class": "IfcCustomElement",
                        "tag": tag,
                        "name": elem.Name or tag,
                        "source": f"ifc/{elem.is_a()}/{tag}#{elem.GlobalId}",
                        "placement": placement,
                        "dimensions": dims,
                        "layer": p_layer,
                    }
                )
            )

    # 5.18 Generic Catch-All for All Remaining Concrete IfcElement Entities
    for elem in safe_by_type("IfcElement"):
        if elem.GlobalId in extracted_custom_ids:
            continue
        if elem.is_a("IfcOpeningElement"):
            continue
        extracted_custom_ids.add(elem.GlobalId)
        if elem.is_a("IfcCurtainWall") and not _has_own_geometry(elem) and _has_decomposed_children(elem):
            continue
        cls_name = elem.is_a()
        tag = _unique_tag(elem.Name or f"{cls_name.replace('Ifc', '').upper()}-{elem.GlobalId[:8]}", elem.GlobalId)
        st_id = get_elem_storey(elem)
        placement, dims = extract_custom_placement_and_dims(elem, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": elem.Name or tag,
                    "source": f"ifc/{cls_name}/{tag}#{elem.GlobalId}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": f"elements/{cls_name}",
                }
            )
        )

    # 5.19 Generic Catch-All for Remaining IfcProduct Entities with Representation (e.g. IFC4.3 Civil/Spatial)
    _EXCLUDED_PRODUCT_CLASSES = (
        "IfcOpeningElement",
        "IfcProject",
        "IfcSite",
        "IfcBuilding",
        "IfcBuildingStorey",
        "IfcSpace",
        "IfcAnnotation",
        "IfcGrid",
        "IfcPort",
    )
    for elem in safe_by_type("IfcProduct"):
        gid = getattr(elem, "GlobalId", None)
        if not gid or gid in extracted_custom_ids:
            continue
        if any(elem.is_a(cls) for cls in _EXCLUDED_PRODUCT_CLASSES):
            continue
        if not _has_own_geometry(elem):
            continue
        extracted_custom_ids.add(gid)
        cls_name = elem.is_a()
        tag = _unique_tag(elem.Name or f"{cls_name.replace('Ifc', '').upper()}-{gid[:8]}", gid)
        st_id = get_elem_storey(elem)
        placement, dims = extract_custom_placement_and_dims(elem, st_id)
        elements.append(
            IfcCustomElement(
                **{
                    "class": "IfcCustomElement",
                    "tag": tag,
                    "name": elem.Name or tag,
                    "source": f"ifc/{cls_name}/{tag}#{gid}",
                    "placement": placement,
                    "dimensions": dims,
                    "layer": f"elements/{cls_name}",
                }
            )
        )

    # Fallback grids if none created
    if not grid_x_vals:
        grid_x_vals = {"X1": 0.0, "X2": 6.0}
    if not grid_y_vals:
        grid_y_vals = {"Y1": 6.0, "Y2": 0.0}

    manifest = ProjectManifest(
        schema="IFC4-Minimal",
        project=ProjectInfo(id=str(p_id), name=str(p_name), units=Units()),
        spatial_structure=SpatialStructure(storeys=storeys),
        grids=Grids(axes_x=grid_x_vals, axes_y=grid_y_vals),
        materials=list(materials_dict.values()),
        elements=elements,
    )
    return manifest
