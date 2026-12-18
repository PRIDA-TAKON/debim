"""
Element-by-Element Polygon & Triangle Parity Checker (debim parity).

Compares 3D geometry detail 1-to-1 (by element `tag`) between:
  1. HTML Three.js Viewer (`debim view` sceneData)
  2. Compiled IFC4 STEP File (`debim compile` output)

Reports per-tag status:
  - MATCH      : Present in both HTML and IFC with matching face/triangle counts
  - DETAIL_GAP : Present in both, but polygon/triangle counts diverge
  - HTML_ONLY  : Rendered in HTML, missing from IFC
  - IFC_ONLY   : Present in IFC, missing from HTML
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from debim.viewer import generate_viewer_html


_IFC_PRODUCT_CLASSES = {
    "IFCCOLUMN",
    "IFCBEAM",
    "IFCWALL",
    "IFCWALLSTANDARDCASE",
    "IFCSLAB",
    "IFCROOF",
    "IFCSTAIR",
    "IFCSTAIRFLIGHT",
    "IFCDOOR",
    "IFCWINDOW",
    "IFCFURNITURE",
    "IFCFURNISHINGELEMENT",
    "IFCFOOTING",
    "IFCPILE",
    "IFCSOIL",
    "IFCSPACE",
    "IFCPIPESEGMENT",
    "IFCCABLECARRIERSEGMENT",
    "IFCRAILING",
    "IFCBUILDINGELEMENTPROXY",
    "IFCCURTAINWALL",
    "IFCCOVERING",
    "IFCMEMBER",
    "IFCPLATE",
    "IFCRAMP",
    "IFCUNITARYEQUIPMENT",
    "IFCLIGHTFIXTURE",
    "IFCSWITCHINGDEVICE",
    "IFCOUTLET",
    "IFCSANITARYTERMINAL",
    "IFCDISTRIBUTIONBOARD",
    "IFCROAD",
    # MEP classes
    "IFCAIRTERMINAL",
    "IFCDUCTSEGMENT",
    "IFCELECTRICDISTRIBUTIONBOARD",
    "IFCWASTETERMINAL",
    # Civil & Infrastructure classes (IFC4.3)
    "IFCALIGNMENT",
    "IFCBRIDGE",
    "IFCEARTHWORKSCUT",
    "IFCEARTHWORKSELEMENT",
    "IFCEARTHWORKSFILL",
    "IFCRAILWAY",
    "IFCRAILWAYPART",
    "IFCRETAININGWALL",
    "IFCTRACKELEMENT",
    "IFCCHIMNEY",
    "IFCGEOTECHNICALSTRATUM",
    "IFCPAVEMENT",
    "IFCKERB",
    "IFCFACILITYPART",
    "IFCBRIDGEPART",
    "IFCTRANSPORTELEMENT",
    "IFCSHADINGDEVICE",
}

_STEP_LINE_RE = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;$", re.DOTALL)


@dataclass
class MeshStats:
    tag: str
    ifc_class: str
    faces: int = 0
    triangles: int = 0
    parts: int = 0
    alt_name: Optional[str] = None
    global_id: Optional[str] = None


@dataclass
class TagParityEntry:
    tag: str
    ifc_class: str
    html_faces: int
    html_triangles: int
    html_parts: int
    ifc_faces: int
    ifc_triangles: int
    ifc_parts: int
    status: str  # MATCH | DETAIL_GAP | HTML_ONLY | IFC_ONLY


@dataclass
class ParityReport:
    entries: List[TagParityEntry] = field(default_factory=list)
    total_html_faces: int = 0
    total_html_triangles: int = 0
    total_ifc_faces: int = 0
    total_ifc_triangles: int = 0

    @property
    def counts_by_status(self) -> Dict[str, int]:
        counts = {"MATCH": 0, "DETAIL_GAP": 0, "HTML_ONLY": 0, "IFC_ONLY": 0}
        for e in self.entries:
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": {
                "total_tags": len(self.entries),
                "status_counts": self.counts_by_status,
                "total_html_faces": self.total_html_faces,
                "total_html_triangles": self.total_html_triangles,
                "total_ifc_faces": self.total_ifc_faces,
                "total_ifc_triangles": self.total_ifc_triangles,
            },
            "entries": [
                {
                    "tag": e.tag,
                    "class": e.ifc_class,
                    "html_faces": e.html_faces,
                    "html_triangles": e.html_triangles,
                    "html_parts": e.html_parts,
                    "ifc_faces": e.ifc_faces,
                    "ifc_triangles": e.ifc_triangles,
                    "ifc_parts": e.ifc_parts,
                    "status": e.status,
                }
                for e in self.entries
            ],
        }


def _split_step_args(arg_str: str) -> List[str]:
    """Split top-level comma-separated STEP arguments respecting quotes & parentheses."""
    args: List[str] = []
    cur: List[str] = []
    depth = 0
    in_str = False
    i = 0
    n = len(arg_str)
    while i < n:
        ch = arg_str[i]
        if ch == "'":
            if in_str and i + 1 < n and arg_str[i + 1] == "'":
                cur.append("''")
                i += 2
                continue
            in_str = not in_str
            cur.append(ch)
        elif not in_str:
            if ch == "(":
                depth += 1
                cur.append(ch)
            elif ch == ")":
                depth = max(0, depth - 1)
                cur.append(ch)
            elif ch == "," and depth == 0:
                args.append("".join(cur).strip())
                cur = []
                i += 1
                continue
            else:
                cur.append(ch)
        else:
            cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail or args:
        args.append(tail)
    return args


def _unquote_step(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val.startswith("'") and val.endswith("'"):
        return val[1:-1].replace("''", "'")
    return val


def _extract_refs(expr: str) -> List[int]:
    return [int(m) for m in re.findall(r"#(\d+)", expr)]


def _parse_ifc_entities(ifc_text: str) -> Dict[int, Tuple[str, List[str]]]:
    """Parse STEP records (handling multi-line statements) into {id: (ENTITY, args)}."""
    entities: Dict[int, Tuple[str, List[str]]] = {}
    buf: List[str] = []
    in_data = False
    for raw_line in ifc_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line == "DATA;":
            in_data = True
            continue
        if line == "ENDSEC;":
            in_data = False
            buf.clear()
            continue
        if not in_data:
            continue
        buf.append(line)
        if line.endswith(";"):
            stmt = " ".join(buf)
            buf.clear()
            m = _STEP_LINE_RE.match(stmt)
            if m:
                eid = int(m.group(1))
                etype = m.group(2).upper()
                args = _split_step_args(m.group(3))
                entities[eid] = (etype, args)
    return entities


def _ifc_item_geometry_counts(
    eid: int,
    entities: Dict[int, Tuple[str, List[str]]],
    visited: Optional[Set[int]] = None,
) -> Tuple[int, int]:
    """Return (faces, triangles) for an IFC geometry representation item."""
    if visited is None:
        visited = set()
    if eid in visited or eid not in entities:
        return 0, 0
    visited.add(eid)

    etype, args = entities[eid]

    if etype == "IFCEXTRUDEDAREASOLID":
        # arg 0 is SweptArea profile ref
        if args:
            refs = _extract_refs(args[0])
            if refs and refs[0] in entities:
                ptype, pargs = entities[refs[0]]
                if ptype == "IFCRECTANGLEPROFILEDEF":
                    return 6, 12
                if ptype == "IFCCIRCLEPROFILEDEF":
                    return 34, 128
                if ptype == "IFCARBITRARYCLOSEDPROFILEDEF":
                    # pargs[2] is OuterCurve (#IFCPOLYLINE)
                    curve_refs = _extract_refs(pargs[2]) if len(pargs) >= 3 else []
                    if curve_refs and curve_refs[0] in entities:
                        ctype, cargs = entities[curve_refs[0]]
                        if ctype == "IFCPOLYLINE" and cargs:
                            pts = _extract_refs(cargs[0])
                            # Polyline is closed (last == first)
                            n_verts = max(3, len(pts) - 1 if len(pts) > 3 and pts[0] == pts[-1] else len(pts))
                            return n_verts + 2, max(4, 4 * n_verts - 4)
                    return 6, 12
        return 6, 12

    if etype == "IFCFACETEDBREP":
        # arg 0 is #IFCCLOSEDSHELL
        shell_refs = _extract_refs(args[0]) if args else []
        if shell_refs and shell_refs[0] in entities:
            _, sargs = entities[shell_refs[0]]
            face_refs = _extract_refs(sargs[0]) if sargs else []
            faces = 0
            tris = 0
            for fid in face_refs:
                if fid not in entities:
                    continue
                faces += 1
                _, fargs = entities[fid]
                bound_refs = _extract_refs(fargs[0]) if fargs else []
                face_tris = 2
                if bound_refs and bound_refs[0] in entities:
                    _, bargs = entities[bound_refs[0]]
                    loop_refs = _extract_refs(bargs[0]) if bargs else []
                    if loop_refs and loop_refs[0] in entities:
                        _, largs = entities[loop_refs[0]]
                        pt_refs = _extract_refs(largs[0]) if largs else []
                        if len(pt_refs) >= 3:
                            face_tris = len(pt_refs) - 2
                tris += face_tris
            return faces, tris
        return 0, 0

    if etype in ("IFCBOOLEANCLIPPINGRESULT", "IFCBOOLEANRESULT"):
        # arg 1 is FirstOperand
        if len(args) >= 2:
            op_refs = _extract_refs(args[1])
            if op_refs:
                return _ifc_item_geometry_counts(op_refs[0], entities, visited)
        return 6, 12

    if etype == "IFCTRIANGULATEDFACESET":
        # CoordIndex is arg 3 (0-indexed: Coordinates, Normals, Closed, CoordIndex, ...)
        for arg in args[2:]:
            if arg.startswith("(("):
                n_tris = len(re.findall(r"\([^()]+\)", arg))
                if n_tris > 0:
                    return n_tris, n_tris
        return 2, 2

    if etype == "IFCPOLYGONALFACESET":
        for arg in args[1:]:
            if arg.startswith("("):
                face_refs = _extract_refs(arg)
                if face_refs:
                    return len(face_refs), len(face_refs) * 2
        return 6, 12

    if etype in ("IFCSWEPTDISKSOLID", "IFCSWEPTDISKSOLIDPOLYGONAL"):
        return 34, 128

    if etype in ("IFCEXTRUDEDAREASOLIDTAPERED", "IFCREVOLVEDAREASOLID", "IFCSECTIONEDSOLIDHORIZONTAL"):
        return 12, 24

    if etype == "IFCMAPPEDITEM":
        if args:
            src_refs = _extract_refs(args[0])
            if src_refs and src_refs[0] in entities:
                _, margs = entities[src_refs[0]]
                rep_refs = _extract_refs(margs[1]) if len(margs) >= 2 else []
                if rep_refs and rep_refs[0] in entities:
                    _, rargs = entities[rep_refs[0]]
                    item_refs = _extract_refs(rargs[3]) if len(rargs) >= 4 else []
                    f_sum, t_sum = 0, 0
                    for iid in item_refs:
                        f, t = _ifc_item_geometry_counts(iid, entities, visited)
                        f_sum += f
                        t_sum += t
                    return f_sum, t_sum
    return 0, 0


def _extract_ifc_element_records(ifc_path: Path) -> List[MeshStats]:
    """Extract per-entity MeshStats from an IFC4 STEP file without merging duplicate tags."""
    text = ifc_path.read_text(encoding="utf-8", errors="replace")
    entities = _parse_ifc_entities(text)
    records: List[MeshStats] = []

    for eid, (etype, args) in entities.items():
        if etype not in _IFC_PRODUCT_CLASSES:
            continue
        # GlobalId is arg 0, Name is arg 2, Representation is arg 6, Tag is arg 7 (for most IfcBuildingElement).
        # Note: IFCSPACE has Name (tag) at arg 2 and LongName (display name) at arg 7.
        raw_gid = _unquote_step(args[0]) if len(args) > 0 and args[0] != "$" else ""
        global_id = raw_gid if raw_gid and raw_gid != "$" else None
        raw_name = _unquote_step(args[2]) if len(args) > 2 and args[2] != "$" else ""
        raw_tag = _unquote_step(args[7]) if len(args) > 7 and args[7] != "$" else ""
        if etype == "IFCSPACE":
            tag = raw_name or raw_tag or f"{etype}_{eid}"
        else:
            tag = raw_tag or raw_name or f"{etype}_{eid}"
        if tag == "$":
            tag = f"{etype}_{eid}"

        rep_refs = _extract_refs(args[6]) if len(args) > 6 and args[6] != "$" else []
        faces = 0
        tris = 0
        parts = 0
        if rep_refs and rep_refs[0] in entities:
            _, pds_args = entities[rep_refs[0]]
            # IFCPRODUCTDEFINITIONSHAPE(..., ..., (#shape_rep, ...))
            sr_refs = _extract_refs(pds_args[2]) if len(pds_args) >= 3 else []
            for srid in sr_refs:
                if srid not in entities:
                    continue
                _, sr_args = entities[srid]
                item_refs = _extract_refs(sr_args[3]) if len(sr_args) >= 4 else []
                for iid in item_refs:
                    f, t = _ifc_item_geometry_counts(iid, entities)
                    faces += f
                    tris += t
                    if f > 0 or t > 0:
                        parts += 1

        records.append(
            MeshStats(
                tag=tag,
                ifc_class=etype,
                faces=faces,
                triangles=tris,
                parts=parts,
                alt_name=raw_name if raw_name and raw_name != "$" and raw_name != tag else None,
                global_id=global_id,
            )
        )

    return records


def extract_ifc_element_polygons(ifc_path: Path) -> Dict[str, MeshStats]:
    """Extract per-tag (faces, triangles, parts) from an IFC4 STEP file."""
    result: Dict[str, MeshStats] = {}
    for rec in _extract_ifc_element_records(ifc_path):
        if rec.tag in result:
            result[rec.tag].faces += rec.faces
            result[rec.tag].triangles += rec.triangles
            result[rec.tag].parts += rec.parts
            if not result[rec.tag].global_id and rec.global_id:
                result[rec.tag].global_id = rec.global_id
        else:
            result[rec.tag] = rec
    return result


def _estimate_html_element_mesh(el: Dict[str, Any]) -> Tuple[int, int]:
    """Estimate (faces, triangles) rendered by viewer.py Three.js for one element payload."""
    cls = str(el.get("class") or "")
    dims = el.get("dimensions") or {}

    if el.get("geometry_type") == "triangulated_mesh":
        faces = el.get("faces")
        if isinstance(faces, list) and faces:
            tris = sum(max(1, len(f) - 2) if isinstance(f, (list, tuple)) else 1 for f in faces)
            return len(faces), tris
        verts = el.get("vertices")
        if isinstance(verts, list) and len(verts) >= 3:
            tris = len(verts) // 3
            return tris, tris

    if cls == "IfcDoor":
        # Frame (3 boxes) + leaf (1 box)
        return 24, 48
    if cls == "IfcWindow":
        # Frame (4 boxes) + glass (1 box)
        return 30, 60
    if cls == "IfcStair":
        steps = el.get("steps")
        n_steps = len(steps) if isinstance(steps, list) and steps else int(el.get("total_risers") or 12)
        n_steps = max(1, n_steps)
        return n_steps * 6, n_steps * 12
    if cls in ("IfcSlab", "IfcSpace", "IfcCovering", "IfcSoil"):
        poly = (
            el.get("polygon")
            or el.get("boundary")
            or (dims.get("polygon") if isinstance(dims, dict) else None)
            or el.get("points")
            or []
        )
        if isinstance(poly, list) and len(poly) >= 3:
            n = len(poly) - 1 if len(poly) > 3 and poly[0] == poly[-1] else len(poly)
            n = max(3, n)
            return n + 2, max(4, 4 * n - 4)
        return 6, 12
    if cls == "IfcWall":
        pts = el.get("points")
        if isinstance(pts, list) and len(pts) >= 3:
            segs = len(pts) - 1
            return 2 * segs + 2, 4 * segs
        return 6, 12
    if cls == "IfcRoofPlane":
        poly = el.get("polygon") or []
        if isinstance(poly, list) and len(poly) >= 3:
            n = len(poly)
            return n + 2, max(4, 4 * n - 4)
        return 6, 12
    if cls in ("IfcPipeSegment",):
        pts = el.get("points")
        segs = len(pts) - 1 if isinstance(pts, list) and len(pts) >= 2 else 1
        return 34 * segs, 128 * segs
    if isinstance(dims, dict) and str(dims.get("shape") or "").upper() == "CIRCLE":
        return 34, 128
    return 6, 12


_SUB_ELEMENT_INFIX_MARKERS = (
    # Roof framing, ridge, covering, fascia
    "-Purlin-",
    "-Rafter-",
    "-JackRafter-",
    "-VergeRafter-",
    "-Hip-",
    "-Valley-",
    "-Ridge-",
    "-WallPlate-",
    "-WP-",
    "-Mullion-",
    "-Panel-",
    "-Plane-",
    "-Covering-",
    "-Fascia-",
    "-Eave-",
    "-Verge-",
    "-KingPost-",
    # Stair sub-elements
    "-Step-",
    "-Flight-",
    "-TreadFinish-",
    "-LandingBeam-",
    "-Landing-",
    "-Stringer-",
    # Railing sub-elements (checked before "-Railing-" so standalone X-Railing wins if present)
    "-Post-",
    "-BasePlate-",
    "-Rail-",
    "-Joint-",
    "-ChildRail-",
    "-Glass-",
    "-BottomRail-",
    "-Baluster-",
    "-Cable-",
    "-MidRail-",
    # Stair-hosted railing
    "-Railing-",
    # Civil sub-elements
    "-Pier-",
    "-Sleeper-",
)

_SUB_ELEMENT_EXACT_SUFFIXES = (
    "-Landing",
    "-WaistSlab",
    "-Centerline",
    "-Ridge",
    "-RidgeBeam",
    "-TieBeam",
    "-EastSlope",
    "-WestSlope",
    "-NorthSlope",
    "-SouthSlope",
    "-NorthHip",
    "-SouthHip",
    "-EastHip",
    "-WestHip",
    # Civil sub-elements
    "-Deck",
    "-Footing",
    "-Stem",
    "-LeftRail",
    "-RightRail",
    "-carriageway",
)


def _normalize_html_parent_tag(raw_tag: str, known_tags: Set[str]) -> str:
    """Map viewer sub-element tags (e.g. ROOF-Purlin-1, STAIR-F1, RL-Post-1, WALL (Layer 1)) back to parent tag when known."""
    if raw_tag in known_tags:
        return raw_tag
    # Strip " (Layer ...)" suffix
    if " (" in raw_tag:
        base = raw_tag.split(" (", 1)[0]
        if base in known_tags:
            return base
    # Strip "__L1", "__L2", ... wall-layer suffixes from viewer.py
    m_layer = re.match(r"^(.+)__L\d+$", raw_tag)
    if m_layer and m_layer.group(1) in known_tags:
        return m_layer.group(1)
    # Strip stair flight suffixes like "-F1", "-F2"
    m_flight = re.match(r"^(.+)-F\d+$", raw_tag)
    if m_flight and m_flight.group(1) in known_tags:
        return m_flight.group(1)
    # Strip exact sub-element suffixes (e.g. "-Landing", "-WaistSlab", "-EastSlope", "-RidgeBeam")
    for suffix in _SUB_ELEMENT_EXACT_SUFFIXES:
        if raw_tag.endswith(suffix):
            base = raw_tag[: -len(suffix)]
            if base in known_tags:
                return base
    # Strip roof, stair, and railing sub-element infix markers
    for marker in _SUB_ELEMENT_INFIX_MARKERS:
        if marker in raw_tag:
            base = raw_tag.split(marker, 1)[0]
            if base in known_tags:
                return base
    return raw_tag


def extract_html_element_polygons(manifest_path: Path) -> Dict[str, MeshStats]:
    """Generate viewer HTML in-memory and extract per-tag (faces, triangles, parts)."""
    html = generate_viewer_html(manifest_path)
    marker = "const sceneData = "
    idx = html.find(marker)
    if idx == -1:
        raise ValueError("Could not locate sceneData JSON inside generated viewer HTML.")
    start = idx + len(marker)
    scene_data, _ = json.JSONDecoder().raw_decode(html, start)
    elements = scene_data.get("elements") or []

    raw_tags = {str(el.get("tag") or "") for el in elements if isinstance(el, dict) and el.get("tag")}
    result: Dict[str, MeshStats] = {}

    for el in elements:
        if not isinstance(el, dict):
            continue
        raw_tag = str(el.get("tag") or "")
        if not raw_tag:
            continue
        cls = str(el.get("class") or "Unknown")
        # Map roof/wall sub-elements back to parent tag if parent exists
        tag = _normalize_html_parent_tag(raw_tag, raw_tags)
        faces, tris = _estimate_html_element_mesh(el)

        if tag in result:
            result[tag].faces += faces
            result[tag].triangles += tris
            result[tag].parts += 1
        else:
            result[tag] = MeshStats(tag=tag, ifc_class=cls.upper(), faces=faces, triangles=tris, parts=1)

    return result


def _poly_prism_counts(boundary: Any) -> Tuple[int, int]:
    if isinstance(boundary, list) and len(boundary) >= 3:
        n = len(boundary)
        if n > 3 and boundary[0] == boundary[-1]:
            n -= 1
        return n + 2, max(4, 4 * n - 4)
    return 6, 12


def extract_rust_ir_element_polygons(
    manifest_path: Path,
    rust_bin: Optional[Path] = None,
) -> Dict[str, MeshStats]:
    """
    Fast path: invoke Rust `debim ir` to resolve manifest in milliseconds and
    compute per-tag (faces, triangles, parts) matching viewer_3d.html without
    running Python load_manifest/viewer.py.
    """
    if rust_bin is None:
        rust_bin = Path(__file__).parent / "_bin" / ("debim.exe" if sys.platform == "win32" else "debim")
    if not rust_bin.exists():
        raise FileNotFoundError(f"Rust debim binary not found at {rust_bin}")

    with tempfile.TemporaryDirectory() as tmp:
        ir_path = Path(tmp) / f"{manifest_path.stem}.ir.json"
        proc = subprocess.run(
            [str(rust_bin), "ir", "-m", str(manifest_path), "-o", str(ir_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0 or not ir_path.exists():
            raise RuntimeError(f"Rust ir failed: {proc.stderr or proc.stdout}")
        ir_data = json.loads(ir_path.read_text(encoding="utf-8"))

    resolved = ir_data.get("resolved") or {}
    result: Dict[str, MeshStats] = {}

    def _add(tag: str, cls: str, faces: int, tris: int, parts: int = 1) -> None:
        if not tag:
            return
        if tag in result:
            result[tag].faces += faces
            result[tag].triangles += tris
            result[tag].parts += parts
        else:
            result[tag] = MeshStats(tag=tag, ifc_class=cls.upper(), faces=faces, triangles=tris, parts=parts)

    for col in resolved.get("columns") or []:
        _add(str(col.get("tag") or ""), "IfcColumn", 6, 12)

    for beam in resolved.get("beams") or []:
        _add(str(beam.get("tag") or ""), "IfcBeam", 6, 12)

    for wall in resolved.get("walls") or []:
        if wall.get("is_curved"):
            segs = int(wall.get("arc_segments") or 24)
            _add(str(wall.get("tag") or ""), "IfcWall", 2 * segs + 2, 4 * segs)
        else:
            layers = wall.get("layers") or []
            n_parts = max(1, len(layers))
            _add(str(wall.get("tag") or ""), "IfcWall", n_parts * 6, n_parts * 12, parts=n_parts)

    for cw in resolved.get("curtain_walls") or []:
        _add(str(cw.get("tag") or ""), "IfcCurtainWall", 6, 12)

    for slab in resolved.get("slabs") or []:
        f, t = _poly_prism_counts(slab.get("boundary"))
        _add(str(slab.get("tag") or ""), "IfcSlab", f, t)

    for sp in resolved.get("spaces") or []:
        f, t = _poly_prism_counts(sp.get("boundary"))
        _add(str(sp.get("tag") or ""), "IfcSpace", f, t)

    for cov in resolved.get("coverings") or []:
        f, t = _poly_prism_counts(cov.get("boundary"))
        _add(str(cov.get("tag") or ""), "IfcCovering", f, t)

    for roof in resolved.get("roofs") or []:
        bnd = roof.get("boundary") or []
        if float(roof.get("pitch_deg") or 0.0) > 0.5 and len(bnd) >= 3:
            n = len(bnd)
            _add(str(roof.get("tag") or ""), "IfcRoof", n + 1, max(4, 2 * n - 2))
        else:
            f, t = _poly_prism_counts(bnd)
            _add(str(roof.get("tag") or ""), "IfcRoof", f, t)

    for stair in resolved.get("stairs") or []:
        n_steps = max(2, min(40, int(stair.get("total_risers") or 12)))
        # Match monolithic sawtooth + waist slab extrusion (2*n_steps + 3 profile vertices)
        n_verts = 2 * n_steps + 3
        _add(str(stair.get("tag") or ""), "IfcStair", n_verts + 2, 4 * n_verts - 4, parts=1)

    for rail in resolved.get("railings") or []:
        n_parts = max(1, len(rail.get("posts") or []) + len(rail.get("rails") or []))
        _add(str(rail.get("tag") or ""), "IfcRailing", n_parts * 6, n_parts * 12, parts=n_parts)

    for furn in resolved.get("furniture") or []:
        _add(str(furn.get("tag") or ""), str(furn.get("class") or "IfcFurniture"), 6, 12)

    for ftg in resolved.get("footings") or []:
        _add(str(ftg.get("tag") or ""), "IfcFooting", 6, 12)

    for op in resolved.get("openings") or []:
        cls = str(op.get("class") or "IfcDoor")
        if cls == "IfcWindow":
            _add(str(op.get("tag") or ""), cls, 30, 60, parts=5)
        else:
            _add(str(op.get("tag") or ""), cls, 24, 48, parts=4)

    for pipe in resolved.get("pipes") or []:
        cls = str(pipe.get("class") or "IfcPipeSegment")
        segs = max(1, len(pipe.get("waypoints") or []) - 1)
        if cls == "IfcDuctSegment":
            _add(str(pipe.get("tag") or ""), cls, segs * 6, segs * 12, parts=segs)
        else:
            _add(str(pipe.get("tag") or ""), cls, segs * 34, segs * 128, parts=segs)

    for px in resolved.get("proxies") or []:
        cls = str(px.get("class") or "IfcBuildingElementProxy")
        if px.get("predefined_type") == "PROT_SLEEVE":
            _add(str(px.get("tag") or ""), cls, 34, 128)
        elif px.get("parts"):
            n_parts = len(px["parts"])
            _add(str(px.get("tag") or ""), cls, n_parts * 6, n_parts * 12, parts=n_parts)
        elif px.get("boundary"):
            f, t = _poly_prism_counts(px.get("boundary"))
            _add(str(px.get("tag") or ""), cls, f, t)
        else:
            _add(str(px.get("tag") or ""), cls, 6, 12)

    return result


def compare_html_ifc_parity(
    manifest_path: Path,
    ifc_path: Optional[Path] = None,
    *,
    use_rust_ir: bool = True,
) -> ParityReport:
    """
    Compare HTML viewer meshes vs compiled IFC4 STEP geometry element-by-element (by tag).
    If ifc_path is None, compiles manifest_path to a temporary IFC4 file automatically.
    Uses Rust `debim ir` fast path when available unless `use_rust_ir=False`.
    """
    tmp_dir_ctx = None
    try:
        rust_bin = Path(__file__).parent / "_bin" / ("debim.exe" if sys.platform == "win32" else "debim")
        if ifc_path is None:
            tmp_dir_ctx = tempfile.TemporaryDirectory()
            ifc_path = Path(tmp_dir_ctx.name) / f"{manifest_path.stem}.ifc"
            if rust_bin.exists():
                proc = subprocess.run(
                    [str(rust_bin), "compile", "-m", str(manifest_path), "-o", str(ifc_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if proc.returncode != 0 or not ifc_path.exists():
                    raise RuntimeError(f"Rust compile failed: {proc.stderr or proc.stdout}")
            else:
                from debim.compiler import compile_to_ifc
                compile_to_ifc(manifest_path, ifc_path)

        if use_rust_ir and rust_bin.exists():
            try:
                html_map = extract_rust_ir_element_polygons(manifest_path, rust_bin=rust_bin)
            except Exception:
                html_map = extract_html_element_polygons(manifest_path)
        else:
            html_map = extract_html_element_polygons(manifest_path)
        ifc_map = extract_ifc_element_polygons(ifc_path)

        # Re-normalize HTML sub-tags against IFC tags as well (e.g. ROOF-MAIN-HIP-Purlin-1 -> ROOF-MAIN-HIP)
        ifc_tags = set(ifc_map.keys())
        merged_html: Dict[str, MeshStats] = {}
        for t, st in html_map.items():
            norm = _normalize_html_parent_tag(t, ifc_tags)
            if norm in merged_html:
                merged_html[norm].faces += st.faces
                merged_html[norm].triangles += st.triangles
                merged_html[norm].parts += st.parts
            else:
                merged_html[norm] = MeshStats(
                    tag=norm,
                    ifc_class=st.ifc_class,
                    faces=st.faces,
                    triangles=st.triangles,
                    parts=st.parts,
                )

        all_tags = sorted(set(merged_html.keys()) | set(ifc_map.keys()))
        report = ParityReport()

        for tag in all_tags:
            h = merged_html.get(tag)
            i = ifc_map.get(tag)
            if h and i:
                tol = max(4, int(0.25 * max(h.triangles, i.triangles)))
                status = "MATCH" if abs(h.triangles - i.triangles) <= tol else "DETAIL_GAP"
                entry = TagParityEntry(
                    tag=tag,
                    ifc_class=i.ifc_class or h.ifc_class,
                    html_faces=h.faces,
                    html_triangles=h.triangles,
                    html_parts=h.parts,
                    ifc_faces=i.faces,
                    ifc_triangles=i.triangles,
                    ifc_parts=i.parts,
                    status=status,
                )
            elif h:
                entry = TagParityEntry(
                    tag=tag,
                    ifc_class=h.ifc_class,
                    html_faces=h.faces,
                    html_triangles=h.triangles,
                    html_parts=h.parts,
                    ifc_faces=0,
                    ifc_triangles=0,
                    ifc_parts=0,
                    status="HTML_ONLY",
                )
            else:
                assert i is not None
                entry = TagParityEntry(
                    tag=tag,
                    ifc_class=i.ifc_class,
                    html_faces=0,
                    html_triangles=0,
                    html_parts=0,
                    ifc_faces=i.faces,
                    ifc_triangles=i.triangles,
                    ifc_parts=i.parts,
                    status="IFC_ONLY",
                )

            report.entries.append(entry)
            report.total_html_faces += entry.html_faces
            report.total_html_triangles += entry.html_triangles
            report.total_ifc_faces += entry.ifc_faces
            report.total_ifc_triangles += entry.ifc_triangles

        return report
    finally:
        if tmp_dir_ctx is not None:
            tmp_dir_ctx.cleanup()


@dataclass
class ThreeWayTagParityEntry:
    tag: str
    ifc_class: str
    orig_ifc_triangles: int
    new_ifc_triangles: int
    html_triangles: int
    status: str  # MATCH_3WAY | DETAIL_GAP | LOST_IN_IMPORT | LOST_IN_EXPORT | EXTRA_IN_DERIVED


@dataclass
class ThreeWayParityReport:
    entries: List[ThreeWayTagParityEntry] = field(default_factory=list)
    total_orig_ifc_triangles: int = 0
    total_new_ifc_triangles: int = 0
    total_html_triangles: int = 0

    @property
    def counts_by_status(self) -> Dict[str, int]:
        counts = {
            "MATCH_3WAY": 0,
            "DETAIL_GAP": 0,
            "LOST_IN_IMPORT": 0,
            "LOST_IN_EXPORT": 0,
            "EXTRA_IN_DERIVED": 0,
        }
        for e in self.entries:
            counts[e.status] = counts.get(e.status, 0) + 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": {
                "total_tags": len(self.entries),
                "status_counts": self.counts_by_status,
                "total_orig_ifc_triangles": self.total_orig_ifc_triangles,
                "total_new_ifc_triangles": self.total_new_ifc_triangles,
                "total_html_triangles": self.total_html_triangles,
            },
            "entries": [
                {
                    "tag": e.tag,
                    "class": e.ifc_class,
                    "orig_ifc_triangles": e.orig_ifc_triangles,
                    "new_ifc_triangles": e.new_ifc_triangles,
                    "html_triangles": e.html_triangles,
                    "status": e.status,
                }
                for e in self.entries
            ],
        }


_IFC_GUID_RE = re.compile(r"^[0-9A-Za-z_$]{22}$")


def _extract_manifest_global_ids(manifest_path: Path) -> Dict[str, str]:
    """Read a .debim YAML manifest and map element tag -> IFC GlobalId from global_id or source."""
    tag_to_gid: Dict[str, str] = {}
    try:
        import yaml

        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except Exception:
        return tag_to_gid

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
                        if _IFC_GUID_RE.match(cand):
                            gid = cand
                    if not gid and "/" in src:
                        cand = src.rsplit("/", 1)[-1].strip()
                        if _IFC_GUID_RE.match(cand):
                            gid = cand
            if isinstance(tag, str) and tag and isinstance(gid, str) and gid:
                tag_to_gid.setdefault(tag, gid)
            children = el.get("children")
            if children:
                _walk(children)

    _walk(data.get("elements"))
    return tag_to_gid


def compare_3way_ifc_html(
    orig_ifc_path: Path,
    manifest_path: Path,
    new_ifc_path: Optional[Path] = None,
) -> ThreeWayParityReport:
    """
    Compare Original IFC vs Re-compiled New IFC vs HTML Viewer 1-to-1 by element tag.
    """
    orig_records = _extract_ifc_element_records(orig_ifc_path)
    two_way = compare_html_ifc_parity(manifest_path, ifc_path=new_ifc_path)
    derived_by_tag = {e.tag: e for e in two_way.entries}

    manifest_gids = _extract_manifest_global_ids(manifest_path)
    gid_to_derived_tag: Dict[str, str] = {}
    for d_tag, gid in manifest_gids.items():
        if d_tag in derived_by_tag and gid not in gid_to_derived_tag:
            gid_to_derived_tag[gid] = d_tag

    # Re-key orig_records when derived_by_tag uses Name, GlobalId-derived tag, source GlobalId, or proxy/synthetic fallback
    rekeyed_orig: Dict[str, MeshStats] = {}
    claimed_derived: set[str] = set()
    pass1_claimed: set[str] = set()
    unmatched_after_gid: List[MeshStats] = []

    def _add_rekeyed(key: str, o_st: MeshStats) -> None:
        if key in rekeyed_orig:
            rekeyed_orig[key].faces += o_st.faces
            rekeyed_orig[key].triangles += o_st.triangles
            rekeyed_orig[key].parts += o_st.parts
        else:
            rekeyed_orig[key] = MeshStats(
                tag=key,
                ifc_class=o_st.ifc_class,
                faces=o_st.faces,
                triangles=o_st.triangles,
                parts=o_st.parts,
                alt_name=o_st.alt_name,
                global_id=o_st.global_id,
            )

    # Pass 1: Exact GlobalId match via manifest source/global_id or GlobalId/prefix embedded in derived tag
    # Prefer exact GlobalId match first (handles duplicate elem.Name renamed to <Name>-<gid8>)
    for o_st in orig_records:
        matched_tag: Optional[str] = None
        if o_st.global_id:
            gid = o_st.global_id
            cand = gid_to_derived_tag.get(gid)
            if cand and cand not in claimed_derived:
                matched_tag = cand
            else:
                gid8 = gid[:8] if len(gid) >= 8 else gid
                for d_tag in derived_by_tag:
                    if d_tag in claimed_derived:
                        continue
                    if gid in d_tag or (len(gid8) >= 6 and gid8 in d_tag):
                        matched_tag = d_tag
                        break
        if matched_tag is not None:
            claimed_derived.add(matched_tag)
            pass1_claimed.add(matched_tag)
            _add_rekeyed(matched_tag, o_st)
        else:
            unmatched_after_gid.append(o_st)

    # Pass 2: Direct tag match or alt_name match (allow merging multiple orig CAD IDs sharing same Name)
    still_unmatched: List[MeshStats] = []
    for o_st in unmatched_after_gid:
        o_tag = o_st.tag
        if o_tag in derived_by_tag and o_tag not in pass1_claimed:
            claimed_derived.add(o_tag)
            _add_rekeyed(o_tag, o_st)
        elif o_st.alt_name and o_st.alt_name in derived_by_tag and o_st.alt_name not in pass1_claimed:
            claimed_derived.add(o_st.alt_name)
            _add_rekeyed(o_st.alt_name, o_st)
        else:
            still_unmatched.append(o_st)

    # Pass 3: For synthetic fallback tags (e.g. IFCSANITARYTERMINAL_123), match 1-to-1 in order
    # with an unmatched derived entry of the same ifc_class (or compatible proxy class).
    _PROXY_CLASSES = {"IFCBUILDINGELEMENTPROXY", "IFCCUSTOMELEMENT"}
    for o_st in still_unmatched:
        o_tag = o_st.tag
        matched_tag = None
        is_synthetic = bool(re.match(rf"^{re.escape(o_st.ifc_class)}_\d+$", o_tag))
        if is_synthetic:
            orig_cls = o_st.ifc_class.upper()
            # Prefer exact ifc_class match first, then compatible proxy class
            for d_tag, d_entry in derived_by_tag.items():
                if d_tag in claimed_derived:
                    continue
                if d_entry.ifc_class.upper() == orig_cls:
                    matched_tag = d_tag
                    break
            if matched_tag is None:
                for d_tag, d_entry in derived_by_tag.items():
                    if d_tag in claimed_derived:
                        continue
                    if d_entry.ifc_class.upper() in _PROXY_CLASSES:
                        matched_tag = d_tag
                        break
        if matched_tag is not None:
            claimed_derived.add(matched_tag)
            _add_rekeyed(matched_tag, o_st)
        else:
            _add_rekeyed(o_tag, o_st)

    orig_map = rekeyed_orig

    all_tags = sorted(set(orig_map.keys()) | set(derived_by_tag.keys()))
    report = ThreeWayParityReport()

    for tag in all_tags:
        o = orig_map.get(tag)
        d = derived_by_tag.get(tag)
        o_tris = o.triangles if o else 0
        n_tris = d.ifc_triangles if d else 0
        h_tris = d.html_triangles if d else 0
        cls = (o.ifc_class if o else "") or (d.ifc_class if d else "Unknown")

        if o and d and d.ifc_triangles > 0 and d.html_triangles > 0:
            max_t = max(o_tris, n_tris, h_tris)
            min_t = min(o_tris, n_tris, h_tris)
            tol = max(4, int(0.25 * max_t))
            status = "MATCH_3WAY" if (max_t - min_t) <= tol else "DETAIL_GAP"
        elif o and (d is None or (d.html_triangles == 0 and d.ifc_triangles == 0)):
            if o_tris == 0 and d is None:
                continue
            status = "LOST_IN_IMPORT"
        elif o and d and d.html_triangles > 0 and d.ifc_triangles == 0:
            status = "LOST_IN_EXPORT"
        else:
            status = "EXTRA_IN_DERIVED"

        report.entries.append(
            ThreeWayTagParityEntry(
                tag=tag,
                ifc_class=cls,
                orig_ifc_triangles=o_tris,
                new_ifc_triangles=n_tris,
                html_triangles=h_tris,
                status=status,
            )
        )
        report.total_orig_ifc_triangles += o_tris
        report.total_new_ifc_triangles += n_tris
        report.total_html_triangles += h_tris

    return report
