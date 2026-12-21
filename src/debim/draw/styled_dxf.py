"""
Direct .debim -> 2D DXF exporter driven by `dxf_style.yaml` (CAD-Standard-as-Code).

Consumes resolved JSON IR from the Rust micro-core (no IFC round-trip required)
and emits clean semantic 2D primitives with customizable units, Thai/Unicode
text styles, office CTB layers, hatches, external DXF block libraries,
DEBIM XDATA tag tracking, Paper Space VIEWPORTs with overflow checks,
Title Block placeholder injection, sheet-matrix filtering, and custom plot hooks.
"""

from __future__ import annotations

import datetime as _dt
import importlib.util
import logging
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

import ezdxf
from ezdxf.addons import Importer
from ezdxf.enums import TextEntityAlignment
import yaml

PathLike = Union[str, Path]
logger = logging.getLogger("debim.dxf")

DEBIM_APPID = "DEBIM"
SHEET_MATRIX_PATH = Path(__file__).resolve().parent.parent / "templates" / "sheet_matrix.yaml"

# ISO paper sizes in mm (landscape: width x height)
PAPER_SIZES_MM: Dict[str, Tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}

STANDARD_SCALES: List[int] = [10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500, 1000, 2000]

# Supported drawing units: (meters->model factor, DXF $INSUNITS, dimdec, dim_unit_label)
UNIT_SPECS: Dict[str, Tuple[float, int, int]] = {
    "mm": (1000.0, 4, 0),
    "cm": (100.0, 5, 1),
    "m": (1.0, 6, 2),
    "in": (1.0 / 0.0254, 1, 2),
    "inch": (1.0 / 0.0254, 1, 2),
    "inches": (1.0 / 0.0254, 1, 2),
    "ft": (1.0 / 0.3048, 2, 2),
    "feet": (1.0 / 0.3048, 2, 2),
    "foot": (1.0 / 0.3048, 2, 2),
}


def _resolve_unit_spec(unit_name: Any) -> Tuple[str, float, int, int]:
    key = str(unit_name or "mm").strip().lower()
    if key not in UNIT_SPECS:
        raise ValueError(f"Unsupported DXF unit '{unit_name}'. Supported: mm, cm, m, in, ft")
    scale, insunits, dimdec = UNIT_SPECS[key]
    canonical = "in" if key in ("in", "inch", "inches") else ("ft" if key in ("ft", "feet", "foot") else key)
    return canonical, scale, insunits, dimdec

DEFAULT_DXF_STYLE: Dict[str, Any] = {
    "units": "mm",
    "scale": 100,
    "paper": {
        "size": "A3",
        "orientation": "landscape",
        "margin_mm": [15.0, 10.0, 10.0, 10.0],  # left, top, right, bottom
        "title_block_height_mm": 22.0,
    },
    "overflow": "warn_clip",  # warn_clip | auto_fit | error
    "viewport": {
        "center": "auto",
        "offset_mm": [0.0, 0.0],
        "clip": True,
    },
    "title_block": {},
    "sheets": {},
    "text_style": {
        "name": "THAI_STD",
        "font": "TH Sarabun New",
        # Annotative paper heights in mm (multiplied by plot scale denominator at export)
        "room_label_paper_mm": 2.0,
        "grid_bubble_paper_mm": 2.5,
        "dim_text_paper_mm": 2.0,
        "room_label_template": "{name}\\P{level}",
        "room_label_arch_template": "{name}\\P{level}{finishes}",
    },
    "layers": {
        "grid_line": {"name": "A-GRID", "color": 8, "linetype": "CENTER", "lineweight": 18},
        "column_cut": {"name": "S-COLS", "color": 1, "linetype": "CONTINUOUS", "lineweight": 50},
        "wall_cut": {"name": "A-WALL", "color": 7, "linetype": "CONTINUOUS", "lineweight": 35},
        "beam_above": {"name": "S-BEAM", "color": 3, "linetype": "DASHED", "lineweight": 25},
        "slab_outline": {"name": "S-SLAB", "color": 9, "linetype": "CONTINUOUS", "lineweight": 18},
        "opening": {"name": "A-DOOR-WIND", "color": 4, "linetype": "CONTINUOUS", "lineweight": 25},
        "roof": {"name": "A-ROOF", "color": 30, "linetype": "CONTINUOUS", "lineweight": 25},
        "footing": {"name": "S-FNDN", "color": 5, "linetype": "DASHED", "lineweight": 25},
        "stair": {"name": "A-STAIR", "color": 7, "linetype": "CONTINUOUS", "lineweight": 25},
        "railing": {"name": "A-RAIL", "color": 4, "linetype": "CONTINUOUS", "lineweight": 18},
        "member": {"name": "S-MEMB", "color": 3, "linetype": "CONTINUOUS", "lineweight": 25},
        "curtain_wall": {"name": "A-GLAZ", "color": 140, "linetype": "CONTINUOUS", "lineweight": 18},
        "furniture": {"name": "ID-FURN", "color": 8, "linetype": "CONTINUOUS", "lineweight": 15},
        "sanitary": {"name": "SN-FIXT", "color": 5, "linetype": "CONTINUOUS", "lineweight": 18},
        "hvac": {"name": "AC-EQUIP", "color": 6, "linetype": "CONTINUOUS", "lineweight": 20},
        "electrical": {"name": "E-EQUIP", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "mep_pipe": {"name": "SN-PIPE", "color": 5, "linetype": "CONTINUOUS", "lineweight": 20},
        "landscape": {"name": "L-GEN", "color": 92, "linetype": "CONTINUOUS", "lineweight": 18},
        "proxy": {"name": "A-GEN", "color": 8, "linetype": "CONTINUOUS", "lineweight": 18},
        "room_label": {"name": "A-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "dimension": {"name": "A-ANNO-DIMS", "color": 6, "linetype": "CONTINUOUS", "lineweight": 18},
        "title_block": {"name": "G-ANNO-TTLB", "color": 7, "linetype": "CONTINUOUS", "lineweight": 25},
        "viewport": {"name": "G-ANNO-VPORT", "color": 8, "linetype": "CONTINUOUS", "lineweight": 13},
    },
    "hatches": {},  # Opt-in via dxf_style.yaml (clean lineweight + finish callouts by default)
    "blocks": {
        "library_dxf": None,
        "IfcDoor": "DOOR_900",
        "IfcWindow": "WIN_1200",
        "openings_wipeout": True,
    },
}

DEFAULT_SHEET_METADATA: Dict[str, str] = {
    "PROJECT_NAME": "",
    "PROJECT_ID": "",
    "SHEET_NO": "",
    "SHEET_TITLE": "",
    "DISCIPLINE": "",
    "SCALE": "",
    "PAPER_SIZE": "",
    "REVISION": "R0",
    "DATE": _dt.date.today().isoformat(),
    "DRAWN_BY": "",
    "CHECKED_BY": "",
    "APPROVED_BY": "",
    "ARCHITECT": "",
    "ENGINEER": "",
    "OWNER": "",
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def _parse_scale_denominator(value: Any, default: int = 100) -> float:
    if value is None:
        return float(default)
    if isinstance(value, (int, float)) and value > 0:
        return float(value)
    s = str(value).strip()
    if ":" in s:
        parts = s.split(":", 1)
        try:
            num = float(parts[0])
            den = float(parts[1])
            if num > 0 and den > 0:
                return den / num
        except ValueError:
            pass
    try:
        v = float(s)
        if v > 0:
            return v
    except ValueError:
        pass
    return float(default)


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
    _deep_merge(merged, user)
    # Normalize plot_style.layers (v2 style) into layers if supplied
    plot_layers = (merged.get("plot_style") or {}).get("layers")
    if isinstance(plot_layers, dict):
        for lname, lprops in plot_layers.items():
            if not isinstance(lprops, dict):
                continue
            lw = lprops.get("lineweight", lprops.get("lineweight_mm"))
            if "lineweight_mm" in lprops and "lineweight" not in lprops:
                lw = int(round(float(lprops["lineweight_mm"]) * 100.0))
            merged["layers"][f"custom_{lname}"] = {
                "name": lname,
                "color": int(lprops.get("color", 7)),
                "linetype": str(lprops.get("linetype", "CONTINUOUS")),
                "lineweight": int(lw if lw is not None else 25),
            }
    return merged


def load_sheet_matrix(path: Optional[PathLike] = None) -> Dict[str, Dict[str, Any]]:
    target = Path(path) if path else SHEET_MATRIX_PATH
    if not target.is_file():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    sheets = data.get("sheets")
    return sheets if isinstance(sheets, dict) else data


def _ensure_linetypes(doc: ezdxf.document.Drawing) -> None:
    if "DASHED" not in doc.linetypes:
        doc.linetypes.add("DASHED", pattern=[0.6, 0.4, -0.2], description="Dashed __ __ __")
    if "CENTER" not in doc.linetypes:
        doc.linetypes.add("CENTER", pattern=[1.2, 0.8, -0.15, 0.1, -0.15], description="Center ____ _ ____")


def _ensure_appid(doc: ezdxf.document.Drawing, appid: str = DEBIM_APPID) -> None:
    if appid not in doc.appids:
        doc.appids.add(appid)


def _attach_xdata(entity: Any, tag: Optional[str], ifc_class: Optional[str] = None) -> None:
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


def _rotated_rect(cx: float, cy: float, w: float, d: float, deg: float) -> List[Tuple[float, float]]:
    rad = math.radians(deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    hw, hd = w / 2.0, d / 2.0
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    return [(cx + x * cos_a - y * sin_a, cy + x * sin_a + y * cos_a) for x, y in corners]


def _wall_quad(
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


def _point_to_segment_dist(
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


def _point_in_polygon(pt: Tuple[float, float], poly: List[Tuple[float, float]]) -> bool:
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


def _space_category(name_and_tag: str) -> str:
    s = name_and_tag.lower()
    if any(k in s for k in ("bath", "toilet", "wc", "restroom", "ห้องน้ำ")):
        return "bath"
    if any(k in s for k in ("park", "car", "garage", "จอดรถ")):
        return "parking"
    if any(k in s for k in ("porch", "yard", "terrace", "balcony", "deck", "เฉลียง", "ลานซักล้าง", "ระเบียง")):
        return "exterior"
    return "interior"


def _default_floor_finish_code(sp: Dict[str, Any]) -> str:
    explicit = sp.get("floor_finish") or sp.get("floor_material")
    if explicit:
        return str(explicit)
    cat = _space_category(f"{sp.get('name', '')} {sp.get('tag', '')}")
    if cat == "parking":
        return "F2"
    if cat == "bath":
        return "F3"
    return "F1"


def _classify_wall_face_finish(
    pt: Tuple[float, float],
    space_polys: List[Tuple[str, List[Tuple[float, float]]]],
) -> str:
    """Return '1' (ext painted), '2' (int painted), or '3' (bath wall tile)."""
    for cat, poly in space_polys:
        if _point_in_polygon(pt, poly):
            if cat == "bath":
                return "3"
            if cat in ("parking", "exterior"):
                return "1"
            return "2"
    return "1"


def _polygon_centroid(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    if not pts:
        return (0.0, 0.0)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _update_bbox(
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


def _layer_role_for_class(ifc_class: str) -> str:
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


def _get_paper_dims(paper_cfg: Dict[str, Any]) -> Tuple[str, float, float]:
    size_name = str(paper_cfg.get("size", "A3")).upper()
    w, h = PAPER_SIZES_MM.get(size_name, PAPER_SIZES_MM["A3"])
    orient = str(paper_cfg.get("orientation", "landscape")).lower()
    if orient == "portrait" and w > h:
        w, h = h, w
    elif orient == "landscape" and h > w:
        w, h = h, w
    return size_name, w, h


def _replace_placeholders(text: str, meta: Dict[str, str]) -> str:
    out = text
    for k, v in meta.items():
        if f"{{{{{k}}}}}" in out:
            out = out.replace(f"{{{{{k}}}}}", str(v))
        elif out.strip() == k:
            out = str(v)
    return out


def _apply_title_block(
    doc: ezdxf.document.Drawing,
    layout: Any,
    paper_size: str,
    paper_w: float,
    paper_h: float,
    margins: Sequence[float],
    tb_height: float,
    title_block_cfg: Dict[str, Any],
    metadata: Dict[str, str],
    tb_layer: str,
    ts_name: str,
) -> None:
    ml, mt, mr, mb = (float(margins[0]), float(margins[1]), float(margins[2]), float(margins[3]))
    # Check for external BYO DXF Title Block
    ext_file = None
    if isinstance(title_block_cfg, dict):
        ext_file = title_block_cfg.get(paper_size) or title_block_cfg.get(paper_size.lower()) or title_block_cfg.get("file")

    if ext_file and Path(str(ext_file)).is_file():
        tb_doc = ezdxf.readfile(str(ext_file))
        importer = Importer(tb_doc, doc)
        tb_name = f"DEBIM_TTLB_{paper_size}"
        # If source has a matching named block, import blocks; otherwise import modelspace into a block
        src_msp = tb_doc.modelspace()
        if tb_name in doc.blocks:
            tb_block = doc.blocks.get(tb_name)
        else:
            tb_block = doc.blocks.new(name=tb_name)
            importer.import_blocks(tb_doc.blocks.block_names())
            importer.import_entities(src_msp, target_layout=tb_block)
            importer.finalize()

        att_values: Dict[str, str] = {}
        for ent in tb_block:
            etype = ent.dxftype()
            if etype == "ATTDEF":
                tag = ent.dxf.tag.strip()
                if tag in metadata:
                    att_values[tag] = str(metadata[tag])
            elif etype == "TEXT":
                ent.dxf.text = _replace_placeholders(ent.dxf.text, metadata)
            elif etype == "MTEXT":
                ent.text = _replace_placeholders(ent.text, metadata)

        ref = layout.add_blockref(tb_name, (0.0, 0.0), dxfattribs={"layer": tb_layer})
        if att_values:
            ref.add_auto_attribs(att_values)
        return

    # Built-in minimal default border & title block
    x0, y0 = ml, mb
    x1, y1 = paper_w - mr, paper_h - mt
    layout.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": tb_layer})
    if tb_height > 0:
        layout.add_line((x0, y0 + tb_height), (x1, y0 + tb_height), dxfattribs={"layer": tb_layer})
        mid_x = x0 + (x1 - x0) * 0.55
        right_x = x0 + (x1 - x0) * 0.80
        layout.add_line((mid_x, y0), (mid_x, y0 + tb_height), dxfattribs={"layer": tb_layer})
        layout.add_line((right_x, y0), (right_x, y0 + tb_height), dxfattribs={"layer": tb_layer})

        proj_txt = f"{metadata.get('PROJECT_NAME', '')}".strip() or "deBIM Project"
        sheet_txt = f"{metadata.get('SHEET_NO', '')}  {metadata.get('SHEET_TITLE', '')}".strip()
        info_txt = f"SCALE {metadata.get('SCALE', '')} | {metadata.get('REVISION', 'R0')} | {metadata.get('DATE', '')}"

        layout.add_text(
            proj_txt,
            dxfattribs={"layer": tb_layer, "style": ts_name, "height": 4.0, "insert": (x0 + 4.0, y0 + tb_height * 0.58)},
        )
        layout.add_text(
            sheet_txt,
            dxfattribs={"layer": tb_layer, "style": ts_name, "height": 3.5, "insert": (mid_x + 4.0, y0 + tb_height * 0.55)},
        )
        layout.add_text(
            info_txt,
            dxfattribs={"layer": tb_layer, "style": ts_name, "height": 2.8, "insert": (right_x + 3.0, y0 + tb_height * 0.45)},
        )


def _resolve_viewport_center(
    vp_cfg: Dict[str, Any],
    content_bbox: Optional[Tuple[float, float, float, float]],
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    tag_bboxes: Dict[str, Tuple[float, float, float, float]],
    space_bboxes: Dict[str, Tuple[float, float, float, float]],
    unit_scale: float,
) -> Tuple[Tuple[float, float], str, Optional[Tuple[float, float, float, float]]]:
    crop_box_raw = vp_cfg.get("crop_box")
    crop_box: Optional[Tuple[float, float, float, float]] = None
    if isinstance(crop_box_raw, (list, tuple)) and len(crop_box_raw) == 4:
        crop_box = (
            float(crop_box_raw[0]) * unit_scale,
            float(crop_box_raw[1]) * unit_scale,
            float(crop_box_raw[2]) * unit_scale,
            float(crop_box_raw[3]) * unit_scale,
        )
        return ((crop_box[0] + crop_box[2]) / 2.0, (crop_box[1] + crop_box[3]) / 2.0), "crop_box", crop_box

    center = vp_cfg.get("center", "auto")
    if isinstance(center, dict):
        if "grid" in center and isinstance(center["grid"], (list, tuple)) and len(center["grid"]) >= 2:
            gx_key, gy_key = str(center["grid"][0]), str(center["grid"][1])
            if gx_key in axes_x and gy_key in axes_y:
                return (float(axes_x[gx_key]) * unit_scale, float(axes_y[gy_key]) * unit_scale), f'grid ["{gx_key}", "{gy_key}"]', None
        if "space" in center:
            sk = str(center["space"])
            if sk in space_bboxes:
                b = space_bboxes[sk]
                return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), f'space "{sk}"', None
        if "tag" in center:
            tk = str(center["tag"])
            if tk in tag_bboxes:
                b = tag_bboxes[tk]
                return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), f'tag "{tk}"', None
        if "point" in center and isinstance(center["point"], (list, tuple)) and len(center["point"]) >= 2:
            return (float(center["point"][0]) * unit_scale, float(center["point"][1]) * unit_scale), f"point {center['point']}", None

    if content_bbox is not None:
        return ((content_bbox[0] + content_bbox[2]) / 2.0, (content_bbox[1] + content_bbox[3]) / 2.0), "auto", None
    return (0.0, 0.0), "origin", None


def _suggest_scale(content_w_mm: float, content_h_mm: float, print_w_mm: float, print_h_mm: float) -> int:
    if print_w_mm <= 0 or print_h_mm <= 0:
        return STANDARD_SCALES[-1]
    need_scale = max(content_w_mm / print_w_mm, content_h_mm / print_h_mm)
    for sc in STANDARD_SCALES:
        if sc >= need_scale - 1e-6:
            return sc
    return int(math.ceil(need_scale / 100.0) * 100)


def _setup_paper_viewport(
    doc: ezdxf.document.Drawing,
    sheet_id: str,
    sheet_title: str,
    discipline: str,
    cfg: Dict[str, Any],
    ir: Dict[str, Any],
    unit_scale: float,
    content_bbox: Optional[Tuple[float, float, float, float]],
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
    tag_bboxes: Dict[str, Tuple[float, float, float, float]],
    space_bboxes: Dict[str, Tuple[float, float, float, float]],
    layer_map: Dict[str, str],
    ts_name: str,
) -> Optional[Dict[str, Any]]:
    paper_cfg = dict(cfg.get("paper") or {})
    sheet_override = (cfg.get("sheets") or {}).get(sheet_id) or {}
    if isinstance(sheet_override.get("paper"), dict):
        paper_cfg.update(sheet_override["paper"])

    paper_size, paper_w, paper_h = _get_paper_dims(paper_cfg)
    raw_margins = paper_cfg.get("margin_mm", [15.0, 10.0, 10.0, 10.0])
    margins = list(raw_margins) if isinstance(raw_margins, (list, tuple)) and len(raw_margins) == 4 else [15.0, 10.0, 10.0, 10.0]
    tb_height = float(paper_cfg.get("title_block_height_mm", 22.0))

    ml, mt, mr, mb = (float(margins[0]), float(margins[1]), float(margins[2]), float(margins[3]))
    print_w = max(10.0, paper_w - ml - mr)
    print_h = max(10.0, paper_h - mb - mt - tb_height)

    scale_raw = sheet_override.get("scale", cfg.get("scale", 100))
    scale_den = _parse_scale_denominator(scale_raw, 100)
    overflow_policy = str(sheet_override.get("overflow", cfg.get("overflow", "warn_clip"))).lower()

    vp_cfg = dict(cfg.get("viewport") or {})
    if isinstance(sheet_override.get("viewport"), dict):
        vp_cfg.update(sheet_override["viewport"])

    (center_x, center_y), anchor_label, crop_box = _resolve_viewport_center(
        vp_cfg, content_bbox, axes_x, axes_y, tag_bboxes, space_bboxes, unit_scale
    )

    offset_mm = vp_cfg.get("offset_mm", [0.0, 0.0])
    ox_mm = float(offset_mm[0]) if isinstance(offset_mm, (list, tuple)) and len(offset_mm) >= 1 else 0.0
    oy_mm = float(offset_mm[1]) if isinstance(offset_mm, (list, tuple)) and len(offset_mm) >= 2 else 0.0

    # Convert model dimensions to mm for overflow check
    mm_factor = 1000.0 / unit_scale
    overflow_info: Optional[Dict[str, Any]] = None

    effective_bbox = crop_box or content_bbox
    if effective_bbox is not None:
        content_w_mm = (effective_bbox[2] - effective_bbox[0]) * mm_factor
        content_h_mm = (effective_bbox[3] - effective_bbox[1]) * mm_factor
        drawn_w_mm = content_w_mm / scale_den
        drawn_h_mm = content_h_mm / scale_den
        over_x = max(0.0, drawn_w_mm - print_w)
        over_y = max(0.0, drawn_h_mm - print_h)

        if over_x > 0.1 or over_y > 0.1:
            suggested_scale = _suggest_scale(content_w_mm, content_h_mm, print_w, print_h)
            if overflow_policy == "auto_fit":
                scale_den = float(suggested_scale)
                logger.info(
                    "INFO [I_SHEET_AUTOFIT] Sheet %s (%s): auto-fitted scale to 1:%d (anchor: %s)",
                    sheet_id, paper_size, suggested_scale, anchor_label,
                )
            else:
                half_w_model = (print_w * scale_den / 2.0) / mm_factor
                half_h_model = (print_h * scale_den / 2.0) / mm_factor
                vx0, vx1 = center_x - half_w_model, center_x + half_w_model
                vy0, vy1 = center_y - half_h_model, center_y + half_h_model
                clipped_tags = sorted(
                    t for t, b in tag_bboxes.items()
                    if b[2] < vx0 or b[0] > vx1 or b[3] < vy0 or b[1] > vy1
                )
                msg = (
                    f"WARN [W_SHEET_OVERFLOW] Sheet {sheet_id} ({paper_size} @ 1:{int(round(scale_den))}): "
                    f"Printable area {print_w:.1f}x{print_h:.1f} mm, Content {drawn_w_mm:.1f}x{drawn_h_mm:.1f} mm "
                    f"(overflow X:+{over_x:.1f}mm, Y:+{over_y:.1f}mm), Anchor: {anchor_label}, "
                    f"Clipped tags: {len(clipped_tags)} {clipped_tags[:8]}. "
                    f"Hint: Use scale 1:{suggested_scale} or larger paper."
                )
                overflow_info = {
                    "code": "W_SHEET_OVERFLOW",
                    "sheet": sheet_id,
                    "paper_size": paper_size,
                    "scale": f"1:{int(round(scale_den))}",
                    "suggested_scale": f"1:{suggested_scale}",
                    "overflow_x_mm": round(over_x, 2),
                    "overflow_y_mm": round(over_y, 2),
                    "clipped_tags": clipped_tags,
                    "message": msg,
                }
                if overflow_policy == "error":
                    raise ValueError(msg)
                logger.warning(msg)

    # Create or reuse Paper Space layout
    layout_name = sheet_id if sheet_id else "Sheet"
    if layout_name in doc.layouts:
        layout = doc.layouts.get(layout_name)
    else:
        layout = doc.layouts.new(layout_name)

    vp_center_paper = (ml + print_w / 2.0 + ox_mm, mb + tb_height + print_h / 2.0 + oy_mm)
    view_height_model = (print_h * scale_den) / mm_factor
    vp_layer = layer_map.get("viewport", "G-ANNO-VPORT")
    layout.add_viewport(
        center=vp_center_paper,
        size=(print_w, print_h),
        view_center_point=(center_x, center_y),
        view_height=view_height_model,
        dxfattribs={"layer": vp_layer},
    )

    project_info = ir.get("project") or {}
    metadata = dict(DEFAULT_SHEET_METADATA)
    metadata.update({
        "PROJECT_NAME": str(project_info.get("name", "")),
        "PROJECT_ID": str(project_info.get("id", "")),
        "SHEET_NO": sheet_id,
        "SHEET_TITLE": sheet_title,
        "DISCIPLINE": discipline,
        "SCALE": f"1:{int(round(scale_den))}",
        "PAPER_SIZE": paper_size,
    })
    _apply_title_block(
        doc=doc,
        layout=layout,
        paper_size=paper_size,
        paper_w=paper_w,
        paper_h=paper_h,
        margins=margins,
        tb_height=tb_height,
        title_block_cfg=cfg.get("title_block") or {},
        metadata=metadata,
        tb_layer=layer_map.get("title_block", "G-ANNO-TTLB"),
        ts_name=ts_name,
    )
    return overflow_info


def _run_custom_script(
    script_path: PathLike,
    doc: ezdxf.document.Drawing,
    ir: Dict[str, Any],
    cfg: Dict[str, Any],
    sheet_id: Optional[str],
) -> None:
    p = Path(script_path)
    if not p.is_file():
        raise FileNotFoundError(f"Custom DXF plot script not found: {p}")
    spec = importlib.util.spec_from_file_location("debim_custom_dxf_plot", str(p))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load custom plot script: {p}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn: Optional[Callable[..., Any]] = getattr(module, "plot", None) or getattr(module, "main", None)
    if callable(fn):
        fn(doc=doc, ir=ir, style=cfg, sheet=sheet_id)


def _should_include_class(
    ifc_class: str,
    include_classes: Optional[Set[str]],
    exclude_classes: Optional[Set[str]],
) -> bool:
    if exclude_classes and ifc_class in exclude_classes:
        return False
    if include_classes is not None:
        return ifc_class in include_classes
    return True


def export_ir_to_styled_dxf(
    ir: Dict[str, Any],
    output_path: PathLike,
    style: Optional[Union[str, Path, Dict[str, Any]]] = None,
    storey: Optional[str] = None,
    sheet: Optional[str] = None,
    sheet_matrix: Optional[Union[str, Path, Dict[str, Any]]] = None,
    script: Optional[PathLike] = None,
) -> Path:
    """
    Export a resolved deBIM JSON IR dictionary directly to a styled 2D DXF drawing.

    Supports:
    - DEBIM XDATA tag tracking on all emitted element entities
    - Per-element `dxf_block` INSERT + external `blocks.library_dxf`
    - Paper Space `VIEWPORT` + overflow checking (`warn_clip` | `auto_fit` | `error`)
    - Bring-Your-Own DXF Title Block with ATTDEF/Text placeholder injection
    - Sheet-matrix class filtering via `sheet="A-101"`
    - Custom user plot script hook via `script="scripts/my_plot.py"`
    """
    cfg = load_dxf_style(style)
    unit_key, unit_scale, insunits_code, dimdec = _resolve_unit_spec(cfg.get("units", "mm"))

    matrix = sheet_matrix if isinstance(sheet_matrix, dict) else load_sheet_matrix(sheet_matrix)
    sheet_spec: Dict[str, Any] = {}
    include_classes: Optional[Set[str]] = None
    exclude_classes: Optional[Set[str]] = None
    if sheet:
        sheet_spec = matrix.get(sheet, {}) if isinstance(matrix, dict) else {}
        inc = sheet_spec.get("include_classes")
        exc = sheet_spec.get("exclude_classes")
        if isinstance(inc, list) and inc:
            include_classes = {str(c) for c in inc}
        if isinstance(exc, list) and exc:
            exclude_classes = {str(c) for c in exc}

    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = insunits_code
    _ensure_linetypes(doc)
    _ensure_appid(doc, DEBIM_APPID)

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
        return target_storey is None or el.get("storey") is None or el.get("storey") == target_storey

    content_bbox: Optional[Tuple[float, float, float, float]] = None
    tag_bboxes: Dict[str, Tuple[float, float, float, float]] = {}
    space_bboxes: Dict[str, Tuple[float, float, float, float]] = {}

    def _record_pts(tag: Optional[str], pts: Iterable[Tuple[float, float]], is_space: bool = False) -> None:
        nonlocal content_bbox
        pts_list = list(pts)
        if not pts_list:
            return
        content_bbox = _update_bbox(content_bbox, pts_list)
        if tag:
            tag_bboxes[tag] = _update_bbox(tag_bboxes.get(tag), pts_list)  # type: ignore[assignment]
            if is_space:
                space_bboxes[tag] = _update_bbox(space_bboxes.get(tag), pts_list)  # type: ignore[assignment]

    def _emit_block_or_rect(
        el: Dict[str, Any],
        cx: float,
        cy: float,
        w: float,
        d: float,
        rot: float,
        layer: str,
        ifc_class: str,
    ) -> None:
        tag = el.get("tag")
        blk_name = el.get("dxf_block") or blocks_cfg.get(ifc_class)
        if blk_name and blk_name in doc.blocks:
            ent = msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": rot})
            _attach_xdata(ent, tag, ifc_class)
            _record_pts(tag, _rotated_rect(cx, cy, max(w, 0.2 * unit_scale), max(d, 0.2 * unit_scale), rot))
        else:
            rect = _rotated_rect(cx, cy, max(w, 0.1 * unit_scale), max(d, 0.1 * unit_scale), rot)
            ent = msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": layer})
            _attach_xdata(ent, tag, ifc_class)
            _record_pts(tag, rect)

    def _emit_opening_symbol(
        el: Dict[str, Any],
        cx: float,
        cy: float,
        ow: float,
        thick: float,
        ang_deg: float,
        layer: str,
        ifc_class: str,
    ) -> None:
        tag = el.get("tag")
        use_wipeout = bool(blocks_cfg.get("openings_wipeout", True))
        blk_name = el.get("dxf_block") or blocks_cfg.get(ifc_class)
        if blk_name and blk_name in doc.blocks:
            ent = msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": ang_deg})
            _attach_xdata(ent, tag, ifc_class)
            _record_pts(tag, _rotated_rect(cx, cy, max(ow, 0.2 * unit_scale), max(thick, 0.15 * unit_scale), ang_deg))
            return

        # Build reusable local block (in local opening coordinates: centered at (0,0), wall along +X)
        # so the user can move the whole door/window as one object and the WIPEOUT mask moves with it!
        op_type = str(el.get("operation_type") or "SINGLE_SWING_LEFT").upper()
        leaf_thick = float(el.get("leaf_thickness", 0.05)) * unit_scale
        safe_tag = re.sub(r"[^A-Za-z0-9_]+", "_", str(tag or f"{ifc_class}_{int(round(ow))}"))
        local_blk_name = f"DEBIM_{safe_tag}"
        if local_blk_name in doc.blocks:
            blk = doc.blocks.get(local_blk_name)
        else:
            blk = doc.blocks.new(name=local_blk_name)
            hw = ow / 2.0
            ht = thick / 2.0
            mask_pad = max(thick * 0.08, 0.005 * unit_scale)
            mask_rect = [
                (-hw, -(ht + mask_pad)),
                (hw, -(ht + mask_pad)),
                (hw, ht + mask_pad),
                (-hw, ht + mask_pad),
            ]
            # 1) WIPEOUT drawn first to hide wall lines & hatches underneath without trimming
            if use_wipeout:
                try:
                    blk.add_wipeout(mask_rect, dxfattribs={"layer": layer})
                except Exception:
                    pass

            # 2) Outer opening frame
            blk.add_lwpolyline([(-hw, -ht), (hw, -ht), (hw, ht), (-hw, ht)], close=True, dxfattribs={"layer": layer})

            if ifc_class == "IfcDoor":
                def _add_local_leaf(hx: float, leaf_w: float, is_right: bool) -> None:
                    inward = -1.0 if is_right else 1.0
                    p0 = (hx, 0.0)
                    p1 = (hx, leaf_w)
                    p2 = (hx + inward * leaf_thick, leaf_w)
                    p3 = (hx + inward * leaf_thick, 0.0)
                    blk.add_lwpolyline([p0, p1, p2, p3], close=True, dxfattribs={"layer": layer})
                    blk.add_arc(
                        center=(hx, 0.0),
                        radius=leaf_w,
                        start_angle=90.0 if is_right else 0.0,
                        end_angle=180.0 if is_right else 90.0,
                        dxfattribs={"layer": layer},
                    )

                if "DOUBLE" in op_type:
                    leaf_w = ow / 2.0
                    _add_local_leaf(-hw, leaf_w, is_right=False)
                    _add_local_leaf(hw, leaf_w, is_right=True)
                elif "RIGHT" in op_type:
                    _add_local_leaf(hw, ow, is_right=True)
                else:
                    _add_local_leaf(-hw, ow, is_right=False)
            else:
                # Window: 3-line sill + center glazing line
                blk.add_line((-hw, 0.0), (hw, 0.0), dxfattribs={"layer": layer})
                if ht > 0:
                    blk.add_line((-hw, ht * 0.35), (hw, ht * 0.35), dxfattribs={"layer": layer})
                    blk.add_line((-hw, -ht * 0.35), (hw, -ht * 0.35), dxfattribs={"layer": layer})

        ref = msp.add_blockref(local_blk_name, (cx, cy), dxfattribs={"layer": layer, "rotation": ang_deg})
        _attach_xdata(ref, tag, ifc_class)
        _record_pts(tag, _rotated_rect(cx, cy, ow, thick, ang_deg))

    # Effective plot scale for annotative text & dimension sizing (never shrunk arbitrarily)
    sheet_override = (cfg.get("sheets") or {}).get(sheet) or {} if sheet else {}
    effective_scale_den = _parse_scale_denominator(sheet_override.get("scale", cfg.get("scale", 100)), 100)
    mm_to_model = unit_scale / 1000.0

    def _annot_height(paper_key: str, legacy_key: str, default_paper_mm: float) -> float:
        if paper_key in ts_cfg:
            return float(ts_cfg[paper_key]) * effective_scale_den * mm_to_model
        if legacy_key in ts_cfg:
            # Legacy values were authored for 1:100 in mm
            return float(ts_cfg[legacy_key]) * (effective_scale_den / 100.0) * mm_to_model
        return default_paper_mm * effective_scale_den * mm_to_model

    # 1. Grids (Cartesian + Radial)
    grids = resolved.get("grids", {})
    axes_x: Dict[str, float] = grids.get("axes_x", {}) or {}
    axes_y: Dict[str, float] = grids.get("axes_y", {}) or {}
    grid_layer = layer_map["grid_line"]
    bubble_h = _annot_height("grid_bubble_paper_mm", "grid_bubble_height", 2.5)
    dim_h = _annot_height("dim_text_paper_mm", "dim_text_height", 2.0)

    def _bubble_radius(label_str: str) -> float:
        return max(bubble_h * 1.15, bubble_h * (0.38 * len(label_str) + 0.40))

    if axes_x and axes_y:
        xs = sorted(float(v) for v in axes_x.values())
        ys = sorted(float(v) for v in axes_y.values())
        ext = 1.5 * unit_scale
        min_x, max_x = xs[0] * unit_scale, xs[-1] * unit_scale
        min_y, max_y = ys[0] * unit_scale, ys[-1] * unit_scale
        # One uniform bubble radius across the entire sheet (sized to the longest label)
        all_labels = [str(k) for k in axes_x.keys()] + [str(k) for k in axes_y.keys()]
        uniform_br = max((_bubble_radius(lbl) for lbl in all_labels), default=bubble_h * 1.15)

        for label, xv in axes_x.items():
            x = float(xv) * unit_scale
            lbl = str(label)
            by = max_y + ext + uniform_br
            msp.add_line((x, min_y - ext), (x, max_y + ext), dxfattribs={"layer": grid_layer})
            msp.add_circle((x, by), uniform_br, dxfattribs={"layer": grid_layer})
            t = msp.add_text(
                lbl,
                dxfattribs={"layer": grid_layer, "style": ts_name, "height": bubble_h},
            )
            t.set_placement((x, by), align=TextEntityAlignment.MIDDLE_CENTER)

        for label, yv in axes_y.items():
            y = float(yv) * unit_scale
            lbl = str(label)
            bx = min_x - ext - uniform_br
            msp.add_line((min_x - ext, y), (max_x + ext, y), dxfattribs={"layer": grid_layer})
            msp.add_circle((bx, y), uniform_br, dxfattribs={"layer": grid_layer})
            t = msp.add_text(
                lbl,
                dxfattribs={"layer": grid_layer, "style": ts_name, "height": bubble_h},
            )
            t.set_placement((bx, y), align=TextEntityAlignment.MIDDLE_CENTER)

        dim_layer = layer_map["dimension"]
        dim_override = {
            "dimlfac": 1.0,
            "dimtxt": dim_h,
            "dimasz": dim_h * 0.75,
            "dimexo": dim_h * 0.4,
            "dimexe": dim_h * 0.5,
            "dimgap": dim_h * 0.3,
            "dimtxsty": ts_name,
            "dimdec": dimdec,
            "dimzin": 0,
            "dimdsep": ord("."),
        }
        if len(xs) >= 2:
            # Tier 1: bay-to-bay (grid-to-grid) dimensions
            tier1_y = min_y - ext * 1.15
            if len(xs) >= 3:
                for i in range(len(xs) - 1):
                    xa, xb = xs[i] * unit_scale, xs[i + 1] * unit_scale
                    if abs(xb - xa) > 1e-6:
                        msp.add_linear_dim(
                            base=(xa, tier1_y),
                            p1=(xa, min_y),
                            p2=(xb, min_y),
                            override=dim_override,
                            dxfattribs={"layer": dim_layer},
                        ).render()
            # Tier 2: overall dimension
            msp.add_linear_dim(
                base=(min_x, min_y - ext * 1.85),
                p1=(min_x, min_y),
                p2=(max_x, min_y),
                override=dim_override,
                dxfattribs={"layer": dim_layer},
            ).render()
        if len(ys) >= 2:
            # Tier 1: bay-to-bay (grid-to-grid) dimensions
            tier1_x = max_x + ext * 1.15
            if len(ys) >= 3:
                for i in range(len(ys) - 1):
                    ya, yb = ys[i] * unit_scale, ys[i + 1] * unit_scale
                    if abs(yb - ya) > 1e-6:
                        msp.add_linear_dim(
                            base=(tier1_x, ya),
                            p1=(max_x, ya),
                            p2=(max_x, yb),
                            angle=90,
                            override=dim_override,
                            dxfattribs={"layer": dim_layer},
                        ).render()
            # Tier 2: overall dimension
            msp.add_linear_dim(
                base=(max_x + ext * 1.85, min_y),
                p1=(max_x, min_y),
                p2=(max_x, max_y),
                angle=90,
                override=dim_override,
                dxfattribs={"layer": dim_layer},
            ).render()

    radial = grids.get("radial")
    if isinstance(radial, dict):
        ox, oy = radial.get("origin", [0.0, 0.0])
        ox, oy = float(ox) * unit_scale, float(oy) * unit_scale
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
    if _should_include_class("IfcSlab", include_classes, exclude_classes):
        for slab in resolved.get("slabs", []):
            if not _match_storey(slab):
                continue
            pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in slab.get("boundary", [])]
            if len(pts) >= 3:
                ent = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": slab_layer})
                _attach_xdata(ent, slab.get("tag"), "IfcSlab")
                _record_pts(slab.get("tag"), pts)

    # 3. Roofs
    roof_layer = layer_map["roof"]
    if _should_include_class("IfcRoof", include_classes, exclude_classes):
        for roof in resolved.get("roofs", []):
            if not _match_storey(roof):
                continue
            pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in roof.get("boundary", [])]
            if len(pts) >= 3:
                ent = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": roof_layer})
                _attach_xdata(ent, roof.get("tag"), "IfcRoof")
                _record_pts(roof.get("tag"), pts)

    # 4. Footings
    footing_layer = layer_map["footing"]
    if _should_include_class("IfcFooting", include_classes, exclude_classes):
        for ft in resolved.get("footings", []):
            if not _match_storey(ft):
                continue
            pts_raw = ft.get("boundary")
            if isinstance(pts_raw, list) and len(pts_raw) >= 3:
                pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in pts_raw]
                ent = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": footing_layer})
                _attach_xdata(ent, ft.get("tag"), "IfcFooting")
                _record_pts(ft.get("tag"), pts)
            elif "x" in ft and "y" in ft:
                cx, cy = float(ft["x"]) * unit_scale, float(ft["y"]) * unit_scale
                w = float(ft.get("width", 1.0)) * unit_scale
                d = float(ft.get("depth", 1.0)) * unit_scale
                rect = _rotated_rect(cx, cy, w, d, float(ft.get("rotation_deg", 0.0)))
                ent = msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": footing_layer})
                _attach_xdata(ent, ft.get("tag"), "IfcFooting")
                _record_pts(ft.get("tag"), rect)

    # 5. Beams (overhead dashed)
    beam_layer = layer_map["beam_above"]
    if _should_include_class("IfcBeam", include_classes, exclude_classes):
        for beam in resolved.get("beams", []):
            if not _match_storey(beam):
                continue
            s, e = beam["start"], beam["end"]
            p1 = (float(s[0]) * unit_scale, float(s[1]) * unit_scale)
            p2 = (float(e[0]) * unit_scale, float(e[1]) * unit_scale)
            ent = msp.add_line(p1, p2, dxfattribs={"layer": beam_layer})
            _attach_xdata(ent, beam.get("tag"), "IfcBeam")
            _record_pts(beam.get("tag"), [p1, p2])

    # 6. Walls (cut polygon + curved arc support + optional hatch)
    wall_layer = layer_map["wall_cut"]
    wall_hatch_cfg = cfg.get("hatches", {}).get("IfcWall")
    wall_midpoints: Dict[str, Tuple[float, float, float]] = {}
    if _should_include_class("IfcWall", include_classes, exclude_classes):
        storey_walls = [w for w in resolved.get("walls", []) if _match_storey(w)]
        wall_segs: List[Tuple[Tuple[float, float], Tuple[float, float], float]] = []
        for w in storey_walls:
            ws, we = w["start"], w["end"]
            wall_segs.append((
                (float(ws[0]) * unit_scale, float(ws[1]) * unit_scale),
                (float(we[0]) * unit_scale, float(we[1]) * unit_scale),
                float(w.get("thickness", 0.15)) * unit_scale,
            ))

        def _endpoint_extend(idx: int, pt: Tuple[float, float], own_thick: float) -> float:
            best = own_thick / 2.0
            tol = max(own_thick * 0.6, 0.02 * unit_scale)
            for j, (oa, ob, othick) in enumerate(wall_segs):
                if j == idx:
                    continue
                if _point_to_segment_dist(pt, oa, ob) <= tol:
                    best = max(best, othick / 2.0)
            return best

        for idx, wall in enumerate(storey_walls):
            tag = wall.get("tag")
            p1, p2, thick = wall_segs[idx]
            arc_pts = wall.get("arc_points") or wall.get("points")
            if isinstance(arc_pts, list) and len(arc_pts) >= 3:
                cpts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in arc_pts]
                ent = msp.add_lwpolyline(cpts, close=False, dxfattribs={"layer": wall_layer})
                _attach_xdata(ent, tag, "IfcWall")
                _record_pts(tag, cpts)
                mid = cpts[len(cpts) // 2]
                nxt = cpts[min(len(cpts) - 1, len(cpts) // 2 + 1)]
                wall_midpoints[tag] = (mid[0], mid[1], math.degrees(math.atan2(nxt[1] - mid[1], nxt[0] - mid[0])))
                continue

            ext1 = _endpoint_extend(idx, p1, thick)
            ext2 = _endpoint_extend(idx, p2, thick)
            quad = _wall_quad(p1, p2, thick, extend_start=ext1, extend_end=ext2)
            if quad:
                ent = msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": wall_layer})
                _attach_xdata(ent, tag, "IfcWall")
                _record_pts(tag, quad)
                if wall_hatch_cfg:
                    h = msp.add_hatch(color=int(wall_hatch_cfg.get("color", 8)), dxfattribs={"layer": wall_layer})
                    pat = str(wall_hatch_cfg.get("pattern", "ANSI31"))
                    if pat.upper() == "SOLID":
                        h.set_solid_fill()
                    else:
                        h.set_pattern_fill(pat, scale=float(wall_hatch_cfg.get("scale", 20.0)))
                    h.paths.add_polyline_path(quad, is_closed=True)
                    _attach_xdata(h, tag, "IfcWall")
                ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
                if tag:
                    wall_midpoints[tag] = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, ang)

    # 7. Columns (reusable DXF block with WIPEOUT mask so walls never show through, + optional hatch)
    col_layer = layer_map["column_cut"]
    col_hatch_cfg = cfg.get("hatches", {}).get("IfcColumn")
    use_col_wipeout = bool(blocks_cfg.get("columns_wipeout", blocks_cfg.get("openings_wipeout", True)))
    if _should_include_class("IfcColumn", include_classes, exclude_classes):
        for col in resolved.get("columns", []):
            if not _match_storey(col):
                continue
            tag = col.get("tag")
            cx, cy = float(col["x"]) * unit_scale, float(col["y"]) * unit_scale
            w, d = float(col["width"]) * unit_scale, float(col["depth"]) * unit_scale
            rot = float(col.get("rotation_deg", 0.0))
            rect = _rotated_rect(cx, cy, w, d, rot)

            # Explicit hatch mode (legacy/opt-in) draws direct LWPOLYLINE + HATCH;
            # default clean mode wraps each column size into a reusable block with WIPEOUT
            if col_hatch_cfg:
                ent = msp.add_lwpolyline(rect, close=True, dxfattribs={"layer": col_layer})
                _attach_xdata(ent, tag, "IfcColumn")
                h = msp.add_hatch(color=int(col_hatch_cfg.get("color", 8)), dxfattribs={"layer": col_layer})
                pat = str(col_hatch_cfg.get("pattern", "SOLID"))
                if pat.upper() == "SOLID":
                    h.set_solid_fill()
                else:
                    h.set_pattern_fill(pat, scale=float(col_hatch_cfg.get("scale", 1.0)))
                h.paths.add_polyline_path(rect, is_closed=True)
                _attach_xdata(h, tag, "IfcColumn")
            else:
                w_mm = int(round(float(col["width"]) * 1000.0))
                d_mm = int(round(float(col["depth"]) * 1000.0))
                col_blk_name = col.get("dxf_block") or f"DEBIM_COL_{w_mm}x{d_mm}"
                if col_blk_name not in doc.blocks:
                    cb = doc.blocks.new(name=col_blk_name)
                    hw, hd = w / 2.0, d / 2.0
                    local_rect = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
                    if use_col_wipeout:
                        try:
                            cb.add_wipeout(local_rect, dxfattribs={"layer": col_layer})
                        except Exception:
                            pass
                    cb.add_lwpolyline(local_rect, close=True, dxfattribs={"layer": col_layer})
                ref = msp.add_blockref(col_blk_name, (cx, cy), dxfattribs={"layer": col_layer, "rotation": rot})
                _attach_xdata(ref, tag, "IfcColumn")
            _record_pts(tag, rect)

    # 8. Stairs (flights with treads, landing polygon, handrails, and UP arrow)
    stair_layer = layer_map["stair"]
    if _should_include_class("IfcStair", include_classes, exclude_classes):
        stair_label_h = _annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
        for st in resolved.get("stairs", []):
            if not _match_storey(st):
                continue
            tag = st.get("tag")
            flights = st.get("flights")
            landing_poly = st.get("landing_polygon")
            if isinstance(landing_poly, list) and len(landing_poly) >= 3:
                lpts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in landing_poly]
                lent = msp.add_lwpolyline(lpts, close=True, dxfattribs={"layer": stair_layer})
                _attach_xdata(lent, tag, "IfcStair")
                _record_pts(tag, lpts)

            if isinstance(flights, list) and flights:
                for fi, fl in enumerate(flights):
                    sp = fl.get("start_point")
                    ep = fl.get("end_point")
                    if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) >= 2 and len(ep) >= 2):
                        continue
                    p1 = (float(sp[0]) * unit_scale, float(sp[1]) * unit_scale)
                    p2 = (float(ep[0]) * unit_scale, float(ep[1]) * unit_scale)
                    fw = float(fl.get("width", st.get("width", 0.9))) * unit_scale
                    quad = _wall_quad(p1, p2, fw)
                    if quad:
                        ent = msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": stair_layer})
                        _attach_xdata(ent, tag, "IfcStair")
                        _record_pts(tag, quad)
                    # Draw perpendicular tread lines along the flight
                    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                    flen = math.hypot(dx, dy)
                    n_risers = int(fl.get("n_risers", 0) or 0)
                    if flen > 1e-6 and n_risers >= 2:
                        ux, uy = dx / flen, dy / flen
                        nx, ny = -uy * (fw / 2.0), ux * (fw / 2.0)
                        for step_i in range(1, n_risers):
                            t = step_i / float(n_risers)
                            cx, cy = p1[0] + dx * t, p1[1] + dy * t
                            tl = msp.add_line((cx - nx, cy - ny), (cx + nx, cy + ny), dxfattribs={"layer": stair_layer})
                            _attach_xdata(tl, tag, "IfcStair")
                        # Centerline travel arrow + UP/DN label
                        al = msp.add_line(p1, p2, dxfattribs={"layer": stair_layer})
                        _attach_xdata(al, tag, "IfcStair")
                        ah = min(fw * 0.22, 0.18 * unit_scale)
                        a_l = (p2[0] - ux * ah - uy * ah * 0.65, p2[1] - uy * ah + ux * ah * 0.65)
                        a_r = (p2[0] - ux * ah + uy * ah * 0.65, p2[1] - uy * ah - ux * ah * 0.65)
                        msp.add_lwpolyline([a_l, p2, a_r], close=False, dxfattribs={"layer": stair_layer})
                        if fi == 0:
                            lbl_pt = (p1[0] + ux * (stair_label_h * 1.4), p1[1] + uy * (stair_label_h * 1.4))
                            ut = msp.add_text("UP", dxfattribs={"layer": stair_layer, "style": ts_name, "height": stair_label_h})
                            ut.set_placement(lbl_pt, align=TextEntityAlignment.MIDDLE_CENTER)

                # Optional handrail lines
                railing_obj = st.get("railing")
                if isinstance(railing_obj, dict):
                    for seg in railing_obj.get("rails", []) or []:
                        if isinstance(seg, (list, tuple)) and len(seg) == 2:
                            rp1 = (float(seg[0][0]) * unit_scale, float(seg[0][1]) * unit_scale)
                            rp2 = (float(seg[1][0]) * unit_scale, float(seg[1][1]) * unit_scale)
                            if math.hypot(rp2[0] - rp1[0], rp2[1] - rp1[1]) > 1e-4:
                                msp.add_line(rp1, rp2, dxfattribs={"layer": layer_map.get("railing", stair_layer)})
                continue

            pts_raw = st.get("boundary")
            if isinstance(pts_raw, list) and len(pts_raw) >= 3:
                pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in pts_raw]
                ent = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": stair_layer})
                _attach_xdata(ent, tag, "IfcStair")
                _record_pts(tag, pts)
            elif "start" in st and "end" in st:
                p1 = (float(st["start"][0]) * unit_scale, float(st["start"][1]) * unit_scale)
                p2 = (float(st["end"][0]) * unit_scale, float(st["end"][1]) * unit_scale)
                w = float(st.get("width", 1.0)) * unit_scale
                quad = _wall_quad(p1, p2, w)
                if quad:
                    ent = msp.add_lwpolyline(quad, close=True, dxfattribs={"layer": stair_layer})
                    _attach_xdata(ent, tag, "IfcStair")
                    _record_pts(tag, quad)

    # 9. Openings (IfcDoor / IfcWindow via per-element dxf_block, class block, or schematic symbol)
    opening_layer = layer_map["opening"]
    is_arch_sheet = str(sheet_spec.get("discipline", "")).upper() == "A" or (str(sheet or "").upper().startswith("A-"))
    label_layer = layer_map["room_label"]
    label_h = _annot_height("room_label_paper_mm", "room_label_height", 2.0)
    tag_h = _annot_height("dim_text_paper_mm", "dim_text_height", 1.8) * 0.85
    opening_points: List[Tuple[float, float]] = []
    door_idx = 0
    win_idx = 0

    for op in resolved.get("openings", []):
        if not _match_storey(op):
            continue
        ifc_cls = str(op.get("class", "IfcDoor"))
        if not _should_include_class(ifc_cls, include_classes, exclude_classes):
            continue
        # Skip high-level openings (e.g. exhaust fan voids above cut plane) on floor plans
        sill_h = float(op.get("sill_height", 0.0) or 0.0)
        cut_z = float(sheet_spec.get("cut_plane_z", 1.20) or 1.20) if sheet_spec else 1.20
        if sill_h > cut_z + 0.3:
            continue
        host = op.get("host_wall")
        pos = op.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            mx, my = float(pos[0]) * unit_scale, float(pos[1]) * unit_scale
            ang = float(op.get("rotation_deg", 0.0))
        elif "x" in op and "y" in op:
            mx, my = float(op["x"]) * unit_scale, float(op["y"]) * unit_scale
            ang = float(op.get("rotation_deg", 0.0))
        elif host and host in wall_midpoints:
            mx, my, ang = wall_midpoints[host]
        else:
            mx, my, ang = 0.0, 0.0, 0.0
        ow = float(op.get("width", 0.9)) * unit_scale
        oth = float(op.get("thickness", 0.15)) * unit_scale
        _emit_opening_symbol(op, mx, my, ow, oth, ang, opening_layer, ifc_cls)
        opening_points.append((mx, my))

        # Door & Window tag bubble on architectural plans (e.g. D1, W1)
        if is_arch_sheet:
            if ifc_cls == "IfcDoor":
                door_idx += 1
                short_code = str(op.get("code") or f"D{door_idx}")
            else:
                win_idx += 1
                short_code = str(op.get("code") or f"W{win_idx}")
            rad = math.radians(ang)
            nx, ny = -math.sin(rad), math.cos(rad)
            offset_d = oth / 2.0 + tag_h * 1.45
            tx, ty = mx - nx * offset_d, my - ny * offset_d
            tr = max(tag_h * 1.05, tag_h * 0.42 * len(short_code) + tag_h * 0.30)
            msp.add_circle((tx, ty), tr, dxfattribs={"layer": label_layer})
            tt = msp.add_text(short_code, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h})
            tt.set_placement((tx, ty), align=TextEntityAlignment.MIDDLE_CENTER)

    def _emit_sanitary_symbol(el: Dict[str, Any], cx: float, cy: float, w: float, d: float, rot: float, lyr: str) -> None:
        tag = el.get("tag")
        ftype = str(el.get("fixture_type") or el.get("predefined_type") or "").upper()
        safe_key = re.sub(r"[^A-Za-z0-9_]+", "_", ftype or "FIXT")
        blk_name = el.get("dxf_block") or f"DEBIM_SAN_{safe_key}_{int(round(w * 1000 / unit_scale))}x{int(round(d * 1000 / unit_scale))}"
        if blk_name not in doc.blocks:
            sb = doc.blocks.new(blk_name)
            hw, hd = w / 2.0, d / 2.0
            box = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
            try:
                sb.add_wipeout(box, dxfattribs={"layer": lyr})
            except Exception:
                pass
            if "WATER" in ftype or "WC" in ftype or "TOILET" in ftype:
                # Toilet: rear tank + front oval bowl
                tank_w = w * 0.30
                sb.add_lwpolyline([(-hw, -hd * 0.85), (-hw + tank_w, -hd * 0.85), (-hw + tank_w, hd * 0.85), (-hw, hd * 0.85)], close=True, dxfattribs={"layer": lyr})
                sb.add_ellipse(center=(hw * 0.25, 0.0), major_axis=(w * 0.32, 0.0), ratio=max(0.45, min(0.95, (d * 0.72) / max(w * 0.64, 1e-6))), dxfattribs={"layer": lyr})
            elif "BASIN" in ftype or "SINK" in ftype or "WASH" in ftype:
                sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
                sb.add_ellipse(center=(0.0, 0.0), major_axis=(hw * 0.72, 0.0), ratio=max(0.45, min(0.95, hd / max(hw, 1e-6))), dxfattribs={"layer": lyr})
                sb.add_circle((0.0, 0.0), min(w, d) * 0.07, dxfattribs={"layer": lyr})
            elif "SHOWER" in ftype:
                sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
                sb.add_line((-hw, -hd), (hw, hd), dxfattribs={"layer": lyr})
                sb.add_line((-hw, hd), (hw, -hd), dxfattribs={"layer": lyr})
                sb.add_circle((0.0, 0.0), min(w, d) * 0.14, dxfattribs={"layer": lyr})
            else:
                sb.add_lwpolyline(box, close=True, dxfattribs={"layer": lyr})
        ref = msp.add_blockref(blk_name, (cx, cy), dxfattribs={"layer": lyr, "rotation": rot})
        _attach_xdata(ref, tag, "IfcSanitaryTerminal")
        _record_pts(tag, _rotated_rect(cx, cy, w, d, rot))

    # 10. Generic / Additional Archetypes (IfcMember, IfcRailing, IfcCurtainWall, IfcFurniture, Sanitary, MEP, Proxy)
    for key in ("members", "railings", "curtain_walls", "coverings", "ramps", "furniture", "sanitary", "mep", "proxies", "generic"):
        items = resolved.get(key, [])
        if not isinstance(items, list):
            continue
        for el in items:
            if not isinstance(el, dict) or not _match_storey(el):
                continue
            ifc_cls = str(el.get("class", "IfcBuildingElementProxy"))
            # Always render IfcSanitaryTerminal & kitchen counters on architectural floor plans
            el_meta = f"{el.get('tag', '')} {el.get('name', '')}".lower()
            is_fixed_arch_proxy = ifc_cls == "IfcBuildingElementProxy" and any(
                k in el_meta for k in ("counter", "kitchen", "cabinet", "sink", "เคาน์เตอร์", "ครัว")
            )
            if not (is_fixed_arch_proxy and is_arch_sheet):
                if not _should_include_class(ifc_cls, include_classes, exclude_classes):
                    continue
            role = _layer_role_for_class(ifc_cls)
            lyr = layer_map.get(role, layer_map["proxy"])
            pos = el.get("position")
            if isinstance(el.get("boundary"), list) and len(el["boundary"]) >= 3:
                pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in el["boundary"]]
                ent = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": lyr})
                _attach_xdata(ent, el.get("tag"), ifc_cls)
                _record_pts(el.get("tag"), pts)
            elif "start" in el and "end" in el:
                p1 = (float(el["start"][0]) * unit_scale, float(el["start"][1]) * unit_scale)
                p2 = (float(el["end"][0]) * unit_scale, float(el["end"][1]) * unit_scale)
                ent = msp.add_line(p1, p2, dxfattribs={"layer": lyr})
                _attach_xdata(ent, el.get("tag"), ifc_cls)
                _record_pts(el.get("tag"), [p1, p2])
            elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
                cx, cy = float(pos[0]) * unit_scale, float(pos[1]) * unit_scale
                w = float(el.get("width", 0.5)) * unit_scale
                d = float(el.get("depth", 0.5)) * unit_scale
                rot = float(el.get("rotation_deg", 0.0))
                if ifc_cls == "IfcSanitaryTerminal":
                    _emit_sanitary_symbol(el, cx, cy, w, d, rot, lyr)
                else:
                    _emit_block_or_rect(el, cx, cy, w, d, rot, lyr, ifc_cls)
            elif "x" in el and "y" in el:
                cx, cy = float(el["x"]) * unit_scale, float(el["y"]) * unit_scale
                w = float(el.get("width", 0.5)) * unit_scale
                d = float(el.get("depth", 0.5)) * unit_scale
                rot = float(el.get("rotation_deg", 0.0))
                if ifc_cls == "IfcSanitaryTerminal":
                    _emit_sanitary_symbol(el, cx, cy, w, d, rot, lyr)
                else:
                    _emit_block_or_rect(el, cx, cy, w, d, rot, lyr, ifc_cls)

    # 11. Room Labels (Spaces) — annotative scale-linked height, concise name + level (+ finishes on Arch plans)
    base_storey_elev = 0.0
    for st_info in storeys:
        if st_info.get("id") == target_storey:
            base_storey_elev = float(st_info.get("elevation", 0.0) or 0.0)
            break

    space_polys_for_walls: List[Tuple[str, List[Tuple[float, float]]]] = []
    if _should_include_class("IfcSpace", include_classes, exclude_classes):
        for sp in resolved.get("spaces", []):
            if not _match_storey(sp):
                continue
            pts = [(float(p[0]) * unit_scale, float(p[1]) * unit_scale) for p in sp.get("boundary", [])]
            if len(pts) >= 3:
                space_polys_for_walls.append((_space_category(f"{sp.get('name', '')} {sp.get('tag', '')}"), pts))
            cx, cy = _polygon_centroid(pts)
            room_w = (max(p[0] for p in pts) - min(p[0] for p in pts)) if pts else 0.0
            wrap_w = max(room_w * 0.85, label_h * 4.0) if room_w > 0 else 0.0

            raw_name = str(sp.get("name", sp.get("tag", "Room")))
            # Strip embedded dimensions/level noise inside parentheses
            level_match = re.search(r"([+-]\d+(?:\.\d+)?)\s*m", raw_name)
            elev_val = float(level_match.group(1)) if level_match else (base_storey_elev + float(sp.get("drop_elevation", 0.0) or 0.0))
            clean_name = re.sub(r"\s*\([^)]*\)", "", raw_name).strip() or raw_name
            level_str = f"{elev_val:+.2f}m"

            lines = [clean_name, level_str]
            if is_arch_sheet:
                floor_code = _default_floor_finish_code(sp)
                ceil_code = sp.get("ceiling_finish") or sp.get("ceiling_material")
                parts = [f"F:{floor_code}"]
                if ceil_code:
                    parts.append(f"C:{ceil_code}")
                lines.append(" / ".join(parts))

            text = "\\P".join(lines)
            mt_attribs: Dict[str, Any] = {"layer": label_layer, "style": ts_name, "char_height": label_h}
            if wrap_w > 0:
                mt_attribs["width"] = wrap_w
            mt = msp.add_mtext(text, dxfattribs=mt_attribs)
            mt.set_location((cx, cy), attachment_point=5)  # MIDDLE_CENTER
            _attach_xdata(mt, sp.get("tag"), "IfcSpace")
            _record_pts(sp.get("tag"), pts or [(cx, cy)], is_space=True)

    # 11b. Wall finish triangle callouts on BOTH faces (Arch sheets only)
    # 1 = อิฐมวลเบาฉาบปูนทาสีภายนอก, 2 = ฉาบปูนทาสีภายใน, 3 = ปูกระเบื้องผนัง (ห้องน้ำ)
    if is_arch_sheet and _should_include_class("IfcWall", include_classes, exclude_classes):
        tri_h = tag_h * 2.10
        tri_half_base = tri_h * 0.72
        min_wall_len = 1.2 * unit_scale
        all_storey_walls = [w for w in resolved.get("walls", []) if _match_storey(w)]
        all_wall_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = [
            (
                (float(w["start"][0]) * unit_scale, float(w["start"][1]) * unit_scale),
                (float(w["end"][0]) * unit_scale, float(w["end"][1]) * unit_scale),
            )
            for w in all_storey_walls
        ]
        col_pts: List[Tuple[float, float]] = [
            (float(c["x"]) * unit_scale, float(c["y"]) * unit_scale)
            for c in resolved.get("columns", [])
            if _match_storey(c) and "x" in c and "y" in c
        ]

        for w_idx, wall in enumerate(all_storey_walls):
            p1, p2 = all_wall_segs[w_idx]
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            wlen = math.hypot(dx, dy)
            if wlen < min_wall_len:
                continue
            ux, uy = dx / wlen, dy / wlen
            nx, ny = -uy, ux
            thick = float(wall.get("thickness", 0.15)) * unit_scale
            # Pick a point along the wall clear of openings, intersecting walls, and columns
            chosen: Optional[Tuple[float, float]] = None
            for frac in (0.5, 0.25, 0.75, 0.35, 0.65, 0.20, 0.80, 0.15, 0.85):
                cand = (p1[0] + dx * frac, p1[1] + dy * frac)
                clear_open = all(math.hypot(cand[0] - ox, cand[1] - oy) > 0.75 * unit_scale for ox, oy in opening_points)
                clear_cols = all(math.hypot(cand[0] - cx, cand[1] - cy) > 0.55 * unit_scale for cx, cy in col_pts)
                clear_walls = all(
                    j == w_idx or _point_to_segment_dist(cand, oa, ob) > 0.55 * unit_scale
                    for j, (oa, ob) in enumerate(all_wall_segs)
                )
                if clear_open and clear_cols and clear_walls:
                    chosen = cand
                    break
            if chosen is None:
                logger.warning(
                    "WARN [W_CALLOUT_COLLISION] Wall %s: no clear space for finish triangle callout; please place manually.",
                    wall.get("tag", "?"),
                )
                continue

            for side in (1.0, -1.0):
                face_pt = (chosen[0] + nx * side * (thick / 2.0), chosen[1] + ny * side * (thick / 2.0))
                probe_pt = (chosen[0] + nx * side * (thick / 2.0 + 0.35 * unit_scale),
                            chosen[1] + ny * side * (thick / 2.0 + 0.35 * unit_scale))
                code = _classify_wall_face_finish(probe_pt, space_polys_for_walls)
                # Keep annotative text height fixed; widen triangle base for 2+ digit codes (e.g. "12", "25", "W12")
                local_tri_h = tri_h * (1.12 if len(code) >= 2 else 1.0)
                local_half_base = max(local_tri_h * 0.72, tag_h * (0.58 * len(code) + 0.35))
                base_cx = face_pt[0] + nx * side * local_tri_h
                base_cy = face_pt[1] + ny * side * local_tri_h
                tri_pts = [
                    face_pt,
                    (base_cx + ux * local_half_base, base_cy + uy * local_half_base),
                    (base_cx - ux * local_half_base, base_cy - uy * local_half_base),
                ]
                msp.add_lwpolyline(tri_pts, close=True, dxfattribs={"layer": label_layer})
                # Number centered INSIDE the triangle centroid (2/3 from tip toward base)
                tcx = face_pt[0] + nx * side * (local_tri_h * 0.66)
                tcy = face_pt[1] + ny * side * (local_tri_h * 0.66)
                tt = msp.add_text(code, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h * 0.80})
                tt.set_placement((tcx, tcy), align=TextEntityAlignment.MIDDLE_CENTER)

        # 11c. Standard North Arrow block + Combined 4-Way Elevation Key block (bottom-right)
        #      and Section Cut Lines A-A / B-B (circles touching exact line ends, clear of grids & dims)
        if axes_x and axes_y:
            gx_min = min(float(v) for v in axes_x.values()) * unit_scale
            gx_max = max(float(v) for v in axes_x.values()) * unit_scale
            gy_min = min(float(v) for v in axes_y.values()) * unit_scale
            gy_max = max(float(v) for v in axes_y.values()) * unit_scale
            g_cx = (gx_min + gx_max) / 2.0
            g_cy = (gy_min + gy_max) / 2.0

            # Reusable North Arrow block (placed bottom-right)
            na_name = "DEBIM_NORTH_ARROW"
            if na_name not in doc.blocks:
                nb = doc.blocks.new(na_name)
                r = 0.65 * unit_scale
                nb.add_circle((0.0, 0.0), r, dxfattribs={"layer": label_layer})
                nb.add_lwpolyline([(0.0, r), (-r * 0.32, -r * 0.25), (0.0, -r * 0.05), (r * 0.32, -r * 0.25)], close=True, dxfattribs={"layer": label_layer})
                nh = nb.add_hatch(color=7, dxfattribs={"layer": label_layer})
                nh.paths.add_polyline_path([(0.0, r), (0.0, -r * 0.05), (r * 0.32, -r * 0.25)], is_closed=True)
                nh.set_solid_fill()
                nt = nb.add_text("N", dxfattribs={"layer": label_layer, "style": ts_name, "height": bubble_h * 1.1})
                nt.set_placement((0.0, r + bubble_h * 0.75), align=TextEntityAlignment.MIDDLE_CENTER)
            key_x = gx_max + 6.4 * unit_scale
            key_y = gy_min + 0.6 * unit_scale
            msp.add_blockref(na_name, (key_x, key_y), dxfattribs={"layer": label_layer})

            # Combined 4-way Elevation Key block next to North Arrow (X-cross square with circles centered on each edge, tangent to X)
            ek_name = "DEBIM_ELEV_KEY"
            if ek_name not in doc.blocks:
                eb = doc.blocks.new(ek_name)
                elev_r = max(bubble_h * 1.20, 0.40 * unit_scale)
                box_h = elev_r * math.sqrt(2.0)  # Makes circles tangent to the X diagonals with horizontal divider on top/bottom edges
                spread = box_h
                # Center square with X diagonals (trimmed outside circles only visually; full diagonals sit tangent to all 4 circles)
                eb.add_lwpolyline(
                    [(-box_h, -box_h), (box_h, -box_h), (box_h, box_h), (-box_h, box_h)],
                    close=True,
                    dxfattribs={"layer": label_layer},
                )
                eb.add_line((-box_h, -box_h), (box_h, box_h), dxfattribs={"layer": label_layer})
                eb.add_line((-box_h, box_h), (box_h, -box_h), dxfattribs={"layer": label_layer})

                def _eb_mark(ex: float, ey: float, code: str, ref_sheet: str) -> None:
                    try:
                        eb.add_wipeout(
                            [(ex + elev_r * math.cos(math.radians(a)), ey + elev_r * math.sin(math.radians(a))) for a in range(0, 360, 15)],
                            dxfattribs={"layer": label_layer},
                        )
                    except Exception:
                        pass
                    eb.add_circle((ex, ey), elev_r, dxfattribs={"layer": label_layer})
                    eb.add_line((ex - elev_r, ey), (ex + elev_r, ey), dxfattribs={"layer": label_layer})
                    t_top = eb.add_text(code, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h * 0.90})
                    t_top.set_placement((ex, ey + elev_r * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)
                    t_bot = eb.add_text(ref_sheet, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h * 0.68})
                    t_bot.set_placement((ex, ey - elev_r * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)

                _eb_mark(0.0, -spread, "1", "A-201")
                _eb_mark(spread, 0.0, "2", "A-202")
                _eb_mark(0.0, spread, "3", "A-203")
                _eb_mark(-spread, 0.0, "4", "A-204")

            msp.add_blockref(ek_name, (key_x + 3.2 * unit_scale, key_y), dxfattribs={"layer": label_layer})

            # Section cut lines A-A (horizontal) and B-B (vertical):
            # Cut line connects cleanly from the tips of the perpendicular look-direction ticks (90° L-corner)
            def _add_section_line(
                s_p1: Tuple[float, float],
                s_p2: Tuple[float, float],
                label: str,
                ref_sheet: str,
                look_dir: Tuple[float, float],
            ) -> None:
                # Draw the actual cut line along s_p1 -> s_p2
                msp.add_line(s_p1, s_p2, dxfattribs={"layer": grid_layer, "linetype": "CENTER"})
                sr = max(bubble_h * 1.15, 0.38 * unit_scale)
                tick_len = sr * 0.70
                lx, ly = look_dir
                # Circle sits behind the cut line (opposite look_dir); tick connects circle rim to cut line end
                for pt in (s_p1, s_p2):
                    rim_pt = (pt[0] - lx * tick_len, pt[1] - ly * tick_len)
                    cx = rim_pt[0] - lx * sr
                    cy = rim_pt[1] - ly * sr
                    # Short solid tick from circle rim to exact cut line endpoint
                    msp.add_line(rim_pt, pt, dxfattribs={"layer": label_layer})
                    msp.add_circle((cx, cy), sr, dxfattribs={"layer": label_layer})
                    msp.add_line((cx - sr, cy), (cx + sr, cy), dxfattribs={"layer": label_layer})
                    tl = msp.add_text(label, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h * 0.90})
                    tl.set_placement((cx, cy + sr * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)
                    tr_s = msp.add_text(ref_sheet, dxfattribs={"layer": label_layer, "style": ts_name, "height": tag_h * 0.65})
                    tr_s.set_placement((cx, cy - sr * 0.42), align=TextEntityAlignment.MIDDLE_CENTER)

            sec_clear = 0.85 * unit_scale
            sec_x1 = gx_min - ext - uniform_br * 2.0 - sec_clear
            sec_x2 = gx_max + ext * 1.85 + sec_clear
            sec_y1 = gy_min - ext * 1.85 - sec_clear
            sec_y2 = gy_max + ext + uniform_br * 2.0 + sec_clear
            _add_section_line((sec_x1, g_cy), (sec_x2, g_cy), "A", "A-301", (0.0, 1.0))
            _add_section_line((g_cx, sec_y1), (g_cx, sec_y2), "B", "A-302", (1.0, 0.0))

            # Compact Finish Legend placed cleanly to the right of the plan dimensions
            lx = gx_max + 4.8 * unit_scale
            ly = gy_max - 1.0 * unit_scale
            legend_lines = [
                "FINISH LEGEND (สัญลักษณ์ผิว)",
                "F1 : พื้นปูกระเบื้องแกรนิตโต 60x60 cm",
                "F2 : พื้นผิวคอนกรีตขัดหยาบ (จอดรถ)",
                "F3 : พื้นกระเบื้องกันลื่น (ห้องน้ำ)",
                "▲1 : อิฐมวลเบาฉาบปูนทาสีภายนอก",
                "▲2 : อิฐมวลเบาฉาบปูนทาสีภายใน",
                "▲3 : อิฐมวลเบาปูกระเบื้องผนัง (ห้องน้ำ)",
            ]
            mt_leg = msp.add_mtext(
                "\\P".join(legend_lines),
                dxfattribs={"layer": label_layer, "style": ts_name, "char_height": tag_h, "width": 7.5 * unit_scale},
            )
            mt_leg.set_location((lx, ly), attachment_point=1)  # TOP_LEFT

    # 12. Paper Space VIEWPORT + Title Block + Overflow check (when sheet is specified or paper layout configured)
    if sheet or (cfg.get("paper") and (style is not None)):
        sheet_id = sheet or str(target_storey or "Sheet-1")
        sheet_title = str(sheet_spec.get("title_th") or sheet_spec.get("title_en") or f"Storey {target_storey or ''}").strip()
        discipline = str(sheet_spec.get("discipline", ""))
        _setup_paper_viewport(
            doc=doc,
            sheet_id=sheet_id,
            sheet_title=sheet_title,
            discipline=discipline,
            cfg=cfg,
            ir=ir,
            unit_scale=unit_scale,
            content_bbox=content_bbox,
            axes_x=axes_x,
            axes_y=axes_y,
            tag_bboxes=tag_bboxes,
            space_bboxes=space_bboxes,
            layer_map=layer_map,
            ts_name=ts_name,
        )

    # 13. Optional user custom plot script hook
    if script:
        _run_custom_script(script, doc, ir, cfg, sheet)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out))
    return out
