"""
Direct .debim -> 2D DXF exporter driven by `dxf_style.yaml` (CAD-Standard-as-Code).

Consumes resolved JSON IR from the Rust micro-core (no IFC round-trip required)
and emits clean semantic 2D primitives with customizable units, Thai/Unicode
text styles, office CTB layers, hatches, and external DXF block libraries.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import ezdxf
from ezdxf.addons import Importer
import yaml

PathLike = Union[str, Path]

DEFAULT_DXF_STYLE: Dict[str, Any] = {
    "units": "mm",
    "scale": 100,
    "text_style": {
        "name": "THAI_STD",
        "font": "TH Sarabun New",
        "room_label_height": 250.0,
        "grid_bubble_height": 300.0,
        "dim_text_height": 180.0,
        "room_label_template": "{name}\\P{area:.1f} m²",
    },
    "layers": {
        "grid_line": {"name": "A-GRID", "color": 8, "linetype": "CENTER", "lineweight": 18},
        "column_cut": {"name": "S-COLS", "color": 1, "linetype": "CONTINUOUS", "lineweight": 50},
        "wall_cut": {"name": "A-WALL", "color": 7, "linetype": "CONTINUOUS", "lineweight": 35},
        "beam_above": {"name": "S-BEAM", "color": 3, "linetype": "DASHED", "lineweight": 25},
        "slab_outline": {"name": "S-SLAB", "color": 9, "linetype": "CONTINUOUS", "lineweight": 18},
        "opening": {"name": "A-DOOR-WIND", "color": 4, "linetype": "CONTINUOUS", "lineweight": 25},
        "room_label": {"name": "A-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "dimension": {"name": "A-ANNO-DIMS", "color": 6, "linetype": "CONTINUOUS", "lineweight": 18},
    },
    "hatches": {
        "IfcColumn": {"pattern": "SOLID", "scale": 1.0, "color": 8},
        "IfcWall": {"pattern": "ANSI31", "scale": 20.0, "color": 8},
    },
    "blocks": {
        "library_dxf": None,
        "IfcDoor": "DOOR_900",
        "IfcWindow": "WIN_1200",
    },
}


def load_dxf_style(style: Optional[Union[str, Path, Dict[str, Any]]] = None) -> Dict[str, Any]:
    merged = yaml.safe_load(yaml.safe_dump(DEFAULT_DXF_STYLE))
    if style is None:
        return merged
    if isinstance(style, dict):
        user = style
    else:
        p = Path(style)
        user = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else yaml.safe_load(str(style))
    if not isinstance(user, dict):
        return merged
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def _ensure_linetypes(doc: ezdxf.document.Drawing) -> None:
    if "DASHED" not in doc.linetypes:
        doc.linetypes.add("DASHED", pattern=[0.6, 0.4, -0.2], description="Dashed __ __ __")
    if "CENTER" not in doc.linetypes:
        doc.linetypes.add("CENTER", pattern=[1.2, 0.8, -0.15, 0.1, -0.15], description="Center ____ _ ____")


def _rotated_rect(cx: float, cy: float, w: float, d: float, deg: float) -> List[Tuple[float, float]]:
    rad = math.radians(deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    hw, hd = w / 2.0, d / 2.0
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    return [(cx + x * cos_a - y * sin_a, cy + x * sin_a + y * cos_a) for x, y in corners]


def _wall_quad(p1: Tuple[float, float], p2: Tuple[float, float], thickness: float) -> List[Tuple[float, float]]:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    nx, ny = -dy / length * (thickness / 2.0), dx / length * (thickness / 2.0)
    return [
        (p1[0] + nx, p1[1] + ny),
        (p2[0] + nx, p2[1] + ny),
        (p2[0] - nx, p2[1] - ny),
        (p1[0] - nx, p1[1] - ny),
    ]


def _polygon_centroid(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    if not pts:
        return (0.0, 0.0)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def export_ir_to_styled_dxf(
    ir: Dict[str, Any],
    output_path: PathLike,
    style: Optional[Union[str, Path, Dict[str, Any]]] = None,
    storey: Optional[str] = None,
) -> Path:
    """
    Export a resolved deBIM JSON IR dictionary directly to a styled 2D DXF floor plan.
    """
    cfg = load_dxf_style(style)
    unit_scale = 1000.0 if str(cfg.get("units", "mm")).lower() == "mm" else 1.0

    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4 if unit_scale == 1000.0 else 6  # 4=mm, 6=m
    _ensure_linetypes(doc)

    # Configure Thai/Unicode Text Style
    ts_cfg = cfg["text_style"]
    ts_name = ts_cfg.get("name", "THAI_STD")
    ts_font = ts_cfg.get("font", "TH Sarabun New")
    if ts_name not in doc.styles:
        doc.styles.add(ts_name, font=ts_font)

    # Configure semantic layers
    layer_map: Dict[str, str] = {}
    for role, lcfg in cfg["layers"].items():
        lname = lcfg["name"]
        layer_map[role] = lname
        if lname not in doc.layers:
            doc.layers.add(
                lname,
                color=int(lcfg.get("color", 7)),
                linetype=str(lcfg.get("linetype", "CONTINUOUS")),
                lineweight=int(lcfg.get("lineweight", 25)),
            )

    # Optionally import external office DXF block library
    blocks_cfg = cfg.get("blocks", {})
    lib_path = blocks_cfg.get("library_dxf")
    if lib_path and Path(lib_path).is_file():
        src_doc = ezdxf.readfile(str(lib_path))
        importer = Importer(src_doc, doc)
        importer.import_blocks(src_doc.blocks.block_names())
        importer.finalize()

    msp = doc.modelspace()
    resolved = ir.get("resolved", ir)

    # Pick target storey (defaults to first storey if not specified)
    storeys = resolved.get("storeys", [])
    target_storey = storey or (storeys[0]["id"] if storeys else None)

    def _match_storey(el: Dict[str, Any]) -> bool:
        return target_storey is None or el.get("storey") == target_storey

    # 1. Grids (Cartesian + Radial)
    grids = resolved.get("grids", {})
    axes_x: Dict[str, float] = grids.get("axes_x", {}) or {}
    axes_y: Dict[str, float] = grids.get("axes_y", {}) or {}
    grid_layer = layer_map["grid_line"]
    bubble_h = float(ts_cfg.get("grid_bubble_height", 300.0)) * (1.0 if unit_scale == 1000.0 else 0.001)

    if axes_x and axes_y:
        xs = sorted(axes_x.values())
        ys = sorted(axes_y.values())
        ext = 1.5 * unit_scale
        min_x, max_x = xs[0] * unit_scale, xs[-1] * unit_scale
        min_y, max_y = ys[0] * unit_scale, ys[-1] * unit_scale

        for label, xv in axes_x.items():
            x = xv * unit_scale
            msp.add_line((x, min_y - ext), (x, max_y + ext), dxfattribs={"layer": grid_layer})
            msp.add_circle((x, max_y + ext + bubble_h * 1.2), bubble_h * 1.2, dxfattribs={"layer": grid_layer})
            msp.add_text(
                str(label),
                dxfattribs={"layer": grid_layer, "style": ts_name, "height": bubble_h, "insert": (x, max_y + ext + bubble_h * 1.2)},
            )

        for label, yv in axes_y.items():
            y = yv * unit_scale
            msp.add_line((min_x - ext, y), (max_x + ext, y), dxfattribs={"layer": grid_layer})
            msp.add_circle((min_x - ext - bubble_h * 1.2, y), bubble_h * 1.2, dxfattribs={"layer": grid_layer})
            msp.add_text(
                str(label),
                dxfattribs={"layer": grid_layer, "style": ts_name, "height": bubble_h, "insert": (min_x - ext - bubble_h * 1.2, y)},
            )

        # Overall grid dimensions
        dim_layer = layer_map["dimension"]
        if len(xs) >= 2:
            msp.add_linear_dim(
                base=(min_x, min_y - ext * 1.5),
                p1=(min_x, min_y),
                p2=(max_x, min_y),
                dxfattribs={"layer": dim_layer},
            ).render()
        if len(ys) >= 2:
            msp.add_linear_dim(
                base=(max_x + ext * 1.5, min_y),
                p1=(max_x, min_y),
                p2=(max_x, max_y),
                angle=90,
                dxfattribs={"layer": dim_layer},
            ).render()

    # Radial grid lines (circles + spokes)
    radial = grids.get("radial")
    if isinstance(radial, dict):
        ox, oy = radial.get("origin", [0.0, 0.0])
        ox, oy = ox * unit_scale, oy * unit_scale
        axes_r = radial.get("axes_r", {}) or {}
        axes_t = radial.get("axes_theta", {}) or {}
        max_r = max((float(v) for v in axes_r.values()), default=0.0) * unit_scale
        for r_val in axes_r.values():
            if float(r_val) > 0:
                msp.add_circle((ox, oy), float(r_val) * unit_scale, dxfattribs={"layer": grid_layer})
        for t_val in axes_t.values():
            rad = math.radians(float(t_val))
            msp.add_line(
                (ox, oy),
                (ox + (max_r + unit_scale) * math.cos(rad), oy + (max_r + unit_scale) * math.sin(rad)),
                dxfattribs={"layer": grid_layer},
            )

    # 2. Slabs
    slab_layer = layer_map["slab_outline"]
    for slab in resolved.get("slabs", []):
        if not _match_storey(slab):
            continue
        pts = [(p[0] * unit_scale, p[1] * unit_scale) for p in slab.get("boundary", [])]
        if len(pts) >= 3:
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": slab_layer})

    # 3. Beams (overhead dashed)
    beam_layer = layer_map["beam_above"]
    for beam in resolved.get("beams", []):
        if not _match_storey(beam):
            continue
        s = beam["start"]
        e = beam["end"]
        p1 = (s[0] * unit_scale, s[1] * unit_scale)
        p2 = (e[0] * unit_scale, e[1] * unit_scale)
        msp.add_line(p1, p2, dxfattribs={"layer": beam_layer})

    # 4. Walls (cut polygon + optional hatch)
    wall_layer = layer_map["wall_cut"]
    wall_hatch_cfg = cfg.get("hatches", {}).get("IfcWall")
    wall_midpoints: Dict[str, Tuple[float, float, float]] = {}
    for wall in resolved.get("walls", []):
        if not _match_storey(wall):
            continue
        s = wall["start"]
        e = wall["end"]
        p1 = (s[0] * unit_scale, s[1] * unit_scale)
        p2 = (e[0] * unit_scale, e[1] * unit_scale)
        thick = float(wall.get("thickness", 0.15)) * unit_scale
        quad = _wall_quad(p1, p2, thick)
        if quad:
            msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": wall_layer})
            if wall_hatch_cfg:
                h = msp.add_hatch(color=int(wall_hatch_cfg.get("color", 8)), dxfattribs={"layer": wall_layer})
                pat = str(wall_hatch_cfg.get("pattern", "ANSI31"))
                if pat.upper() == "SOLID":
                    h.set_solid_fill()
                else:
                    h.set_pattern_fill(pat, scale=float(wall_hatch_cfg.get("scale", 20.0)))
                h.paths.add_polyline_path(quad, is_closed=True)
            ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
            wall_midpoints[wall["tag"]] = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, ang)

    # 5. Columns (rotated cut polygon + optional hatch)
    col_layer = layer_map["column_cut"]
    col_hatch_cfg = cfg.get("hatches", {}).get("IfcColumn")
    for col in resolved.get("columns", []):
        if not _match_storey(col):
            continue
        cx, cy = col["x"] * unit_scale, col["y"] * unit_scale
        w, d = col["width"] * unit_scale, col["depth"] * unit_scale
        rot = float(col.get("rotation_deg", 0.0))
        rect = _rotated_rect(cx, cy, w, d, rot)
        msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": col_layer})
        if col_hatch_cfg:
            h = msp.add_hatch(color=int(col_hatch_cfg.get("color", 8)), dxfattribs={"layer": col_layer})
            pat = str(col_hatch_cfg.get("pattern", "SOLID"))
            if pat.upper() == "SOLID":
                h.set_solid_fill()
            else:
                h.set_pattern_fill(pat, scale=float(col_hatch_cfg.get("scale", 1.0)))
            h.paths.add_polyline_path(rect, is_closed=True)

    # 6. Openings (IfcDoor / IfcWindow via custom block or schematic symbol)
    opening_layer = layer_map["opening"]
    for op in resolved.get("openings", []):
        if not _match_storey(op):
            continue
        host = op.get("host_wall")
        if host and host in wall_midpoints:
            mx, my, ang = wall_midpoints[host]
        else:
            mx, my, ang = 0.0, 0.0, 0.0
        blk_name = blocks_cfg.get(op["class"])
        if blk_name and blk_name in doc.blocks:
            msp.add_blockref(blk_name, (mx, my), dxfattribs={"layer": opening_layer, "rotation": ang})
        else:
            ow = float(op.get("width", 0.9)) * unit_scale
            rect = _rotated_rect(mx, my, ow, 0.15 * unit_scale, ang)
            msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": opening_layer})

    # 7. Room Labels (Spaces)
    label_layer = layer_map["room_label"]
    label_h = float(ts_cfg.get("room_label_height", 250.0)) * (1.0 if unit_scale == 1000.0 else 0.001)
    tpl = str(ts_cfg.get("room_label_template", "{name}\n{area:.1f} m²")).replace("\n", "\\P")
    for sp in resolved.get("spaces", []):
        if not _match_storey(sp):
            continue
        pts = [(p[0] * unit_scale, p[1] * unit_scale) for p in sp.get("boundary", [])]
        cx, cy = _polygon_centroid(pts)
        text = tpl.format(name=sp.get("name", sp.get("tag", "Room")), area=float(sp.get("area", 0.0)))
        mt = msp.add_mtext(
            text,
            dxfattribs={"layer": label_layer, "style": ts_name, "char_height": label_h},
        )
        mt.set_location((cx, cy), attachment_point=5)  # MIDDLE_CENTER

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out))
    return out
