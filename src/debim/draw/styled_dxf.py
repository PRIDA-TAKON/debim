"""
Direct .debim -> 2D DXF exporter driven by `dxf_style.yaml` (CAD-Standard-as-Code).

Clean orchestrator that delegates geometry and annotation drawing to focused
modules in `debim.draw.dxf_renderers`:
- `helpers.py`: shared `DxfRenderContext`, XDATA, unit/layer/geometry utilities
- `elements.py`: slabs, roofs, footings, beams, walls, columns, stairs, openings, sanitary, generic
- `annotations.py`: grids/2-tier dims, room labels, wall finish triangles, north/elev keys, sections, legend
"""

from __future__ import annotations

import datetime as _dt
import importlib.util
import logging
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple, Union

import ezdxf
from ezdxf.addons import Importer
import yaml

from debim.draw.dxf_renderers.annotations import (
    draw_arch_symbols_and_legend,
    draw_grids_and_dims,
    draw_room_labels,
    draw_structural_labels_and_legend,
    draw_wall_finish_triangles,
)
from debim.draw.dxf_renderers.diagrams import (
    draw_ac_equipment_schedule,
    draw_ac_riser_diagram,
    draw_electrical_load_schedule,
    draw_electrical_sld,
    draw_sanitary_riser,
)
from debim.draw.dxf_renderers.elements import (
    draw_beams,
    draw_columns,
    draw_footings,
    draw_generic_elements,
    draw_openings,
    draw_roof_downspouts,
    draw_roofs,
    draw_slabs,
    draw_stairs,
    draw_walls,
)
from debim.draw.dxf_renderers.helpers import (
    DEBIM_APPID,
    DxfRenderContext,
    ensure_appid,
    ensure_linetypes,
)
from debim.draw.dxf_renderers.annotative import (
    parse_scale_label,
    snap_iso_lineweight,
)
from debim.draw.dxf_renderers.bathroom_details import draw_bathroom_details
from debim.draw.dxf_renderers.ceiling_plan import draw_ceiling_plan
from debim.draw.dxf_renderers.door_window_schedule import draw_door_window_schedule
from debim.draw.dxf_renderers.drawing_index import draw_drawing_index
from debim.draw.dxf_renderers.elevations import draw_elevation
from debim.draw.dxf_renderers.mep import draw_mep_plan_elements
from debim.draw.dxf_renderers.sections import draw_section
from debim.draw.dxf_renderers.stair_details import (
    draw_stair_arch_details,
    draw_stair_struct_details,
)
from debim.draw.dxf_renderers.struct_details import (
    draw_beam_details,
    draw_column_details,
    draw_footing_details,
)
from debim.draw.dxf_renderers.title_block import (
    PAPER_SIZES_MM,
    apply_title_block,
    default_sheet_metadata,
    get_default_tb_height,
    get_paper_dims,
)

PathLike = Union[str, Path]
logger = logging.getLogger("debim.dxf")

SHEET_MATRIX_PATH = Path(__file__).resolve().parent.parent / "templates" / "sheet_matrix.yaml"

STANDARD_SCALES: List[int] = [10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500, 1000, 2000]

# Supported drawing units: (meters->model factor, DXF $INSUNITS, dimdec)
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
        "margin_mm": [15.0, 10.0, 10.0, 10.0],
        "title_block_height_mm": 22.0,
    },
    "overflow": "warn_clip",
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
        "room_label_paper_mm": 2.0,
        "grid_bubble_paper_mm": 2.5,
        "dim_text_paper_mm": 2.0,
        "room_label_template": "{name}\\P{level}",
        "room_label_arch_template": "{name}\\P{level}{finishes}",
    },
    "layers": {
        "grid_line": {"name": "A-GRID", "color": 9, "linetype": "CENTER", "lineweight": 18},
        "column_cut": {"name": "S-COLS", "color": 1, "linetype": "CONTINUOUS", "lineweight": 50},
        "wall_cut": {"name": "A-WALL", "color": 7, "linetype": "CONTINUOUS", "lineweight": 35},
        "elev_cut": {"name": "A-ELEV-CUT", "color": 7, "linetype": "CONTINUOUS", "lineweight": 35},
        "elev": {"name": "A-ELEV", "color": 7, "linetype": "CONTINUOUS", "lineweight": 25},
        "elev_fine": {"name": "A-ELEV-FINE", "color": 8, "linetype": "CONTINUOUS", "lineweight": 15},
        "sect_cut": {"name": "A-SECT-CUT", "color": 7, "linetype": "CONTINUOUS", "lineweight": 50},
        "sect_beyond": {"name": "A-SECT-BEYOND", "color": 8, "linetype": "CONTINUOUS", "lineweight": 18},
        "sect_hatch": {"name": "A-SECT-HATCH", "color": 8, "linetype": "CONTINUOUS", "lineweight": 13},
        "ground_line": {"name": "A-GL", "color": 7, "linetype": "CONTINUOUS", "lineweight": 50},
        "soil": {"name": "S-SOIL", "color": 8, "linetype": "CONTINUOUS", "lineweight": 15},
        "pile": {"name": "S-PILE", "color": 5, "linetype": "CONTINUOUS", "lineweight": 25},
        "beam_above": {"name": "S-BEAM", "color": 3, "linetype": "DASHED", "lineweight": 25},
        "slab_outline": {"name": "S-SLAB", "color": 9, "linetype": "CONTINUOUS", "lineweight": 18},
        "opening": {"name": "A-DOOR-WIND", "color": 4, "linetype": "CONTINUOUS", "lineweight": 25},
        "roof": {"name": "A-ROOF", "color": 30, "linetype": "CONTINUOUS", "lineweight": 25},
        "gutter": {"name": "A-GUTTER", "color": 4, "linetype": "CONTINUOUS", "lineweight": 20},
        "footing": {"name": "S-FNDN", "color": 5, "linetype": "DASHED", "lineweight": 25},
        "stair": {"name": "A-STAIR", "color": 7, "linetype": "CONTINUOUS", "lineweight": 25},
        "railing": {"name": "A-RAIL", "color": 4, "linetype": "CONTINUOUS", "lineweight": 18},
        "member": {"name": "S-MEMB", "color": 3, "linetype": "CONTINUOUS", "lineweight": 25},
        "truss": {"name": "S-TRUSS", "color": 4, "linetype": "CONTINUOUS", "lineweight": 15},
        "curtain_wall": {"name": "A-GLAZ", "color": 140, "linetype": "CONTINUOUS", "lineweight": 18},
        "furniture": {"name": "ID-FURN", "color": 8, "linetype": "CONTINUOUS", "lineweight": 15},
        "sanitary": {"name": "SN-FIXT", "color": 5, "linetype": "CONTINUOUS", "lineweight": 18},
        "hvac": {"name": "AC-EQUIP", "color": 6, "linetype": "CONTINUOUS", "lineweight": 20},
        "electrical": {"name": "E-EQUIP", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "mep_pipe": {"name": "SN-PIPE", "color": 5, "linetype": "CONTINUOUS", "lineweight": 20},
        "e_light": {"name": "E-LIGHT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 20},
        "e_power": {"name": "E-POWER", "color": 1, "linetype": "CONTINUOUS", "lineweight": 20},
        "e_wire": {"name": "E-WIRE", "color": 2, "linetype": "DASHED", "lineweight": 15},
        "e_panel": {"name": "E-PANEL", "color": 1, "linetype": "CONTINUOUS", "lineweight": 30},
        "e_text": {"name": "E-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "e_diag": {"name": "E-DIAG", "color": 7, "linetype": "CONTINUOUS", "lineweight": 20},
        "sn_supply": {"name": "SN-SUPPLY", "color": 4, "linetype": "CONTINUOUS", "lineweight": 25},
        "sn_drain": {"name": "SN-DRAIN", "color": 6, "linetype": "DASHED", "lineweight": 25},
        "sn_vent": {"name": "SN-VENT", "color": 3, "linetype": "DASHED", "lineweight": 18},
        "sn_text": {"name": "SN-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "sn_diag": {"name": "SN-DIAG", "color": 7, "linetype": "CONTINUOUS", "lineweight": 20},
        "ac_pipe": {"name": "AC-PIPE", "color": 5, "linetype": "CONTINUOUS", "lineweight": 25},
        "ac_drain": {"name": "AC-COND", "color": 4, "linetype": "DASHED", "lineweight": 18},
        "ac_text": {"name": "AC-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "ac_diag": {"name": "AC-DIAG", "color": 7, "linetype": "CONTINUOUS", "lineweight": 20},
        "landscape": {"name": "L-GEN", "color": 92, "linetype": "CONTINUOUS", "lineweight": 18},
        "proxy": {"name": "A-GEN", "color": 8, "linetype": "CONTINUOUS", "lineweight": 18},
        "room_label": {"name": "A-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
        "struct_text": {"name": "S-ANNO-TEXT", "color": 2, "linetype": "CONTINUOUS", "lineweight": 18},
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
    "roof_framing_specs": {
        "rafter": "C-100x50x20x2.3mm @1.00m",
        "purlin": "แปสำเร็จรูป/เหล็กกล่อง @0.35m",
        "ridge_hip": "2C-100x50x20x2.3mm",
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
    _, den, _ = parse_scale_label(value, default_den=float(default))
    return den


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
                "lineweight": snap_iso_lineweight(int(lw if lw is not None else 25)),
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
    ext_file = None
    if isinstance(title_block_cfg, dict):
        ext_file = title_block_cfg.get(paper_size) or title_block_cfg.get(paper_size.lower()) or title_block_cfg.get("file")

    if ext_file and Path(str(ext_file)).is_file():
        tb_doc = ezdxf.readfile(str(ext_file))
        importer = Importer(tb_doc, doc)
        tb_name = f"DEBIM_TTLB_{paper_size}"
        if tb_name in doc.blocks:
            tb_block = doc.blocks.get(tb_name)
        else:
            tb_block = doc.blocks.new(name=tb_name)
            importer.import_blocks(tb_doc.blocks.block_names())
            importer.import_entities(tb_doc.modelspace(), target_layout=tb_block)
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

    x0, y0, x1, y1 = ml, mb, paper_w - mr, paper_h - mt
    layout.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": tb_layer})
    if tb_height > 0:
        layout.add_line((x0, y0 + tb_height), (x1, y0 + tb_height), dxfattribs={"layer": tb_layer})
        mid_x, right_x = x0 + (x1 - x0) * 0.55, x0 + (x1 - x0) * 0.80
        layout.add_line((mid_x, y0), (mid_x, y0 + tb_height), dxfattribs={"layer": tb_layer})
        layout.add_line((right_x, y0), (right_x, y0 + tb_height), dxfattribs={"layer": tb_layer})
        layout.add_text(
            f"{metadata.get('PROJECT_NAME', '')}".strip() or "deBIM Project",
            dxfattribs={"layer": tb_layer, "style": ts_name, "height": 4.0, "insert": (x0 + 4.0, y0 + tb_height * 0.58)},
        )
        layout.add_text(
            f"{metadata.get('SHEET_NO', '')}  {metadata.get('SHEET_TITLE', '')}".strip(),
            dxfattribs={"layer": tb_layer, "style": ts_name, "height": 3.5, "insert": (mid_x + 4.0, y0 + tb_height * 0.55)},
        )
        layout.add_text(
            f"SCALE {metadata.get('SCALE', '')} | {metadata.get('REVISION', 'R0')} | {metadata.get('DATE', '')}",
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
    if isinstance(crop_box_raw, (list, tuple)) and len(crop_box_raw) == 4:
        cb = tuple(float(v) * unit_scale for v in crop_box_raw)
        return ((cb[0] + cb[2]) / 2.0, (cb[1] + cb[3]) / 2.0), "crop_box", cb  # type: ignore[return-value]

    center = vp_cfg.get("center", "auto")
    if isinstance(center, dict):
        if "grid" in center and isinstance(center["grid"], (list, tuple)) and len(center["grid"]) >= 2:
            gx_key, gy_key = str(center["grid"][0]), str(center["grid"][1])
            if gx_key in axes_x and gy_key in axes_y:
                return (float(axes_x[gx_key]) * unit_scale, float(axes_y[gy_key]) * unit_scale), f'grid ["{gx_key}", "{gy_key}"]', None
        if "space" in center and str(center["space"]) in space_bboxes:
            b = space_bboxes[str(center["space"])]
            return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), f'space "{center["space"]}"', None
        if "tag" in center and str(center["tag"]) in tag_bboxes:
            b = tag_bboxes[str(center["tag"])]
            return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), f'tag "{center["tag"]}"', None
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
    ctx: DxfRenderContext,
    sheet_id: str,
    sheet_title: str,
    discipline: str,
    ir: Dict[str, Any],
    axes_x: Dict[str, float],
    axes_y: Dict[str, float],
) -> Optional[Dict[str, Any]]:
    paper_cfg = dict(ctx.cfg.get("paper") or {})
    sheet_override = (ctx.cfg.get("sheets") or {}).get(sheet_id) or {}
    if isinstance(sheet_override.get("paper"), dict):
        paper_cfg.update(sheet_override["paper"])

    paper_size, paper_w, paper_h, orient = get_paper_dims(paper_cfg)
    raw_margins = paper_cfg.get("margin_mm", [15.0, 10.0, 10.0, 10.0])
    margins = list(raw_margins) if isinstance(raw_margins, (list, tuple)) and len(raw_margins) == 4 else [15.0, 10.0, 10.0, 10.0]
    tb_height = get_default_tb_height(paper_size, paper_cfg)
    ml, mt, mr, mb = (float(margins[0]), float(margins[1]), float(margins[2]), float(margins[3]))
    print_w, print_h = max(10.0, paper_w - ml - mr), max(10.0, paper_h - mb - mt - tb_height)

    scale_label_raw = sheet_override.get("scale", ctx.cfg.get("scale", 100))
    scale_label, scale_den, is_nts = parse_scale_label(scale_label_raw, default_den=100.0)
    overflow_policy = str(sheet_override.get("overflow", ctx.cfg.get("overflow", "warn_clip"))).lower()
    vp_cfg = dict(ctx.cfg.get("viewport") or {})
    if isinstance(sheet_override.get("viewport"), dict):
        vp_cfg.update(sheet_override["viewport"])

    (center_x, center_y), anchor_label, crop_box = _resolve_viewport_center(
        vp_cfg, ctx.content_bbox, axes_x, axes_y, ctx.tag_bboxes, ctx.space_bboxes, ctx.unit_scale
    )
    offset_mm = vp_cfg.get("offset_mm", [0.0, 0.0])
    ox_mm = float(offset_mm[0]) if isinstance(offset_mm, (list, tuple)) and len(offset_mm) >= 1 else 0.0
    oy_mm = float(offset_mm[1]) if isinstance(offset_mm, (list, tuple)) and len(offset_mm) >= 2 else 0.0

    mm_factor = 1000.0 / ctx.unit_scale
    overflow_info: Optional[Dict[str, Any]] = None
    effective_bbox = crop_box or ctx.content_bbox
    if effective_bbox is not None:
        content_w_mm = (effective_bbox[2] - effective_bbox[0]) * mm_factor
        content_h_mm = (effective_bbox[3] - effective_bbox[1]) * mm_factor
        drawn_w_mm, drawn_h_mm = content_w_mm / scale_den, content_h_mm / scale_den
        over_x, over_y = max(0.0, drawn_w_mm - print_w), max(0.0, drawn_h_mm - print_h)
        if over_x > 0.1 or over_y > 0.1:
            suggested_scale = _suggest_scale(content_w_mm, content_h_mm, print_w, print_h)
            if overflow_policy == "auto_fit":
                scale_den = float(suggested_scale)
                logger.info("INFO [I_SHEET_AUTOFIT] Sheet %s (%s): auto-fitted scale to 1:%d (anchor: %s)", sheet_id, paper_size, suggested_scale, anchor_label)
            else:
                half_w = (print_w * scale_den / 2.0) / mm_factor
                half_h = (print_h * scale_den / 2.0) / mm_factor
                clipped_tags = sorted(
                    t for t, b in ctx.tag_bboxes.items()
                    if b[2] < center_x - half_w or b[0] > center_x + half_w or b[3] < center_y - half_h or b[1] > center_y + half_h
                )
                msg = (
                    f"WARN [W_SHEET_OVERFLOW] Sheet {sheet_id} ({paper_size} @ 1:{int(round(scale_den))}): "
                    f"Printable area {print_w:.1f}x{print_h:.1f} mm, Content {drawn_w_mm:.1f}x{drawn_h_mm:.1f} mm "
                    f"(overflow X:+{over_x:.1f}mm, Y:+{over_y:.1f}mm), Anchor: {anchor_label}, "
                    f"Clipped tags: {len(clipped_tags)} {clipped_tags[:8]}. Hint: Use scale 1:{suggested_scale} or larger paper."
                )
                overflow_info = {
                    "code": "W_SHEET_OVERFLOW", "sheet": sheet_id, "paper_size": paper_size,
                    "scale": f"1:{int(round(scale_den))}", "suggested_scale": f"1:{suggested_scale}",
                    "overflow_x_mm": round(over_x, 2), "overflow_y_mm": round(over_y, 2),
                    "clipped_tags": clipped_tags, "message": msg,
                }
                if overflow_policy == "error":
                    raise ValueError(msg)
                logger.warning(msg)

    layout_name = sheet_id if sheet_id else "Sheet"
    layout = ctx.doc.layouts.get(layout_name) if layout_name in ctx.doc.layouts else ctx.doc.layouts.new(layout_name)
    layout.add_viewport(
        center=(ml + print_w / 2.0 + ox_mm, mb + tb_height + print_h / 2.0 + oy_mm),
        size=(print_w, print_h),
        view_center_point=(center_x, center_y),
        view_height=(print_h * scale_den) / mm_factor,
        dxfattribs={"layer": ctx.layer_map.get("viewport", "G-ANNO-VPORT")},
    )

    project_info = ir.get("project") or {}
    metadata = default_sheet_metadata()
    metadata.update({
        "PROJECT_NAME": str(project_info.get("name", "")),
        "PROJECT_ID": str(project_info.get("id", "")),
        "SHEET_NO": sheet_id,
        "SHEET_TITLE": sheet_title,
        "DISCIPLINE": discipline,
        "SCALE": "NTS" if is_nts else f"1:{int(round(scale_den))}",
        "PAPER_SIZE": paper_size,
    })
    cfg_meta = ctx.cfg.get("metadata")
    if isinstance(cfg_meta, dict):
        for k, v in cfg_meta.items():
            if v is not None:
                metadata[str(k).upper()] = str(v)
    apply_title_block(
        doc=ctx.doc, layout=layout, paper_size=paper_size, paper_w=paper_w, paper_h=paper_h,
        margins=margins, tb_height=tb_height, title_block_cfg=ctx.cfg.get("title_block") or {},
        metadata=metadata, tb_layer=ctx.layer_map.get("title_block", "G-ANNO-TTLB"),
        ts_name=ctx.ts_name, orientation=orient,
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


def _lookup_sheet_spec(matrix: Dict[str, Any], sheet_id: str) -> Dict[str, Any]:
    if not isinstance(matrix, dict) or not sheet_id:
        return {}
    if sheet_id in matrix and isinstance(matrix[sheet_id], dict):
        return matrix[sheet_id]
    # Fallback: match multi-storey sheet series like A-102 -> A-101 ("A-101..10x")
    m = __import__("re").match(r"^([A-Z]+-\d{2})\d$", sheet_id.upper())
    if m:
        prefix = m.group(1)
        for key, spec in matrix.items():
            if not isinstance(spec, dict):
                continue
            pat = str(spec.get("sheet_pattern", "")).upper()
            if pat.startswith(prefix) or str(key).upper() == f"{prefix}1":
                return spec
    return {}


def export_ir_to_styled_dxf(
    ir: Dict[str, Any],
    output_path: PathLike,
    style: Optional[Union[str, Path, Dict[str, Any]]] = None,
    storey: Optional[str] = None,
    sheet: Optional[str] = None,
    sheet_matrix: Optional[Union[str, Path, Dict[str, Any]]] = None,
    script: Optional[PathLike] = None,
) -> Path:
    """Export a resolved deBIM JSON IR dictionary directly to a styled 2D DXF drawing."""
    cfg = load_dxf_style(style)
    _, unit_scale, insunits_code, dimdec = _resolve_unit_spec(cfg.get("units", "mm"))

    matrix = sheet_matrix if isinstance(sheet_matrix, dict) else load_sheet_matrix(sheet_matrix)
    sheet_spec: Dict[str, Any] = {}
    include_classes: Optional[Set[str]] = None
    exclude_classes: Optional[Set[str]] = None
    if sheet:
        sheet_spec = _lookup_sheet_spec(matrix, sheet)
        if isinstance(sheet_spec.get("include_classes"), list) and sheet_spec["include_classes"]:
            include_classes = {str(c) for c in sheet_spec["include_classes"]}
        if isinstance(sheet_spec.get("exclude_classes"), list) and sheet_spec["exclude_classes"]:
            exclude_classes = {str(c) for c in sheet_spec["exclude_classes"]}

    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = insunits_code
    ensure_linetypes(doc)
    ensure_appid(doc, DEBIM_APPID)

    ts_cfg = cfg["text_style"]
    ts_name = ts_cfg.get("name", "THAI_STD")
    if ts_name not in doc.styles:
        doc.styles.add(ts_name, font=ts_cfg.get("font", "TH Sarabun New"))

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

    blocks_cfg = cfg.get("blocks", {})
    lib_path = blocks_cfg.get("library_dxf")
    if lib_path and Path(lib_path).is_file():
        src_doc = ezdxf.readfile(str(lib_path))
        importer = Importer(src_doc, doc)
        importer.import_blocks(src_doc.blocks.block_names())
        importer.finalize()

    resolved = ir.get("resolved", ir)
    storeys = resolved.get("storeys", [])
    is_roof_view = str(sheet_spec.get("view_type", "")).lower() == "roof_plan"
    sheet_upper = str(sheet or "").upper()
    if storey:
        target_storey = storey
    elif storeys and is_roof_view:
        target_storey = max(storeys, key=lambda s: float(s.get("elevation", 0.0) or 0.0))["id"]
    elif storeys and sheet_upper in ("S-101", "S-102"):
        target_storey = min(storeys, key=lambda s: float(s.get("elevation", 0.0) or 0.0))["id"]
    elif storeys and sheet_upper in ("A-121", "E-101", "E-111", "SN-111", "SN-121", "AC-101"):
        sorted_st = sorted(storeys, key=lambda s: float(s.get("elevation", 0.0) or 0.0))
        non_gnd = [s for s in sorted_st if str(s.get("id", "")).lower() not in ("ground", "gnd", "subgrade", "foundation", "l0", "s0")]
        target_storey = non_gnd[0]["id"] if non_gnd else sorted_st[0]["id"]
    elif storeys and sheet_upper in ("A-122", "E-102", "E-112", "SN-112", "SN-122", "AC-102"):
        sorted_st = sorted(storeys, key=lambda s: float(s.get("elevation", 0.0) or 0.0))
        non_gnd = [s for s in sorted_st if str(s.get("id", "")).lower() not in ("ground", "gnd", "subgrade", "foundation", "l0", "s0")]
        target_storey = non_gnd[1]["id"] if len(non_gnd) >= 2 else (non_gnd[0]["id"] if non_gnd else sorted_st[-1]["id"])
    else:
        target_storey = storeys[0]["id"] if storeys else None
    sheet_override = (cfg.get("sheets") or {}).get(sheet) or {} if sheet else {}
    effective_scale_den = _parse_scale_denominator(sheet_override.get("scale", cfg.get("scale", 100)), 100)
    is_arch_sheet = str(sheet_spec.get("discipline", "")).upper() == "A" or str(sheet or "").upper().startswith("A-")

    ctx = DxfRenderContext(
        doc=doc,
        msp=doc.modelspace(),
        resolved=resolved,
        cfg=cfg,
        layer_map=layer_map,
        blocks_cfg=blocks_cfg,
        ts_cfg=ts_cfg,
        ts_name=ts_name,
        unit_scale=unit_scale,
        dimdec=dimdec,
        effective_scale_den=effective_scale_den,
        target_storey=target_storey,
        sheet=sheet,
        sheet_spec=sheet_spec,
        is_arch_sheet=is_arch_sheet,
        include_classes=include_classes,
        exclude_classes=exclude_classes,
    )

    # Dedicated index, elevation, section, enlarged detail, structural detail, diagram & schedule renderers
    detail_dispatch = {
        "A-001": draw_drawing_index,
        "S-001": draw_drawing_index,
        "E-001": draw_drawing_index,
        "SN-001": draw_drawing_index,
        "AC-001": draw_drawing_index,
        "A-121": draw_ceiling_plan,
        "A-122": draw_ceiling_plan,
        "A-201": draw_elevation,
        "A-202": draw_elevation,
        "A-203": draw_elevation,
        "A-204": draw_elevation,
        "A-301": draw_section,
        "A-302": draw_section,
        "A-401": draw_bathroom_details,
        "A-402": draw_stair_arch_details,
        "A-601": draw_door_window_schedule,
        "S-501": draw_footing_details,
        "S-502": draw_column_details,
        "S-503": draw_beam_details,
        "S-505": draw_stair_struct_details,
        "E-601": draw_electrical_sld,
        "E-602": draw_electrical_load_schedule,
        "SN-601": draw_sanitary_riser,
        "AC-601": draw_ac_equipment_schedule,
        "AC-602": draw_ac_riser_diagram,
    }
    if sheet_upper in detail_dispatch:
        detail_dispatch[sheet_upper](ctx)
        axes_x, axes_y = {}, {}
    else:
        # Render pipeline (clean, ordered, individually replaceable functions)
        # Draw roofs AFTER columns so roof WIPEOUT hides columns beneath lower roofs,
        # and draw grids AFTER roofs so grid lines remain visible over the roof.
        draw_slabs(ctx)
        draw_footings(ctx)
        draw_beams(ctx)
        draw_walls(ctx)
        draw_columns(ctx)
        draw_roofs(ctx)
        draw_roof_downspouts(ctx)
        axes_x, axes_y, bubble_h, ext, uniform_br = draw_grids_and_dims(ctx)
        draw_stairs(ctx)
        draw_openings(ctx)
        if not ctx.is_mep_plan:
            draw_generic_elements(ctx)
        else:
            # On sanitary plans, keep sanitary terminal symbols from generic renderer
            if ctx.is_sn_supply_plan or ctx.is_sn_drain_plan:
                draw_generic_elements(ctx)
        draw_room_labels(ctx)
        if not ctx.is_mep_plan:
            draw_wall_finish_triangles(ctx)
            draw_arch_symbols_and_legend(ctx, axes_x, axes_y, bubble_h, ext, uniform_br)
            draw_structural_labels_and_legend(ctx, axes_x, axes_y, bubble_h, ext, uniform_br)
        else:
            draw_mep_plan_elements(ctx, axes_x, axes_y, ext, uniform_br)

    if sheet or (cfg.get("paper") and (style is not None)):
        sheet_id = sheet or str(target_storey or "Sheet-1")
        sheet_title = str(sheet_spec.get("title_th") or sheet_spec.get("title_en") or f"Storey {target_storey or ''}").strip()
        _setup_paper_viewport(ctx, sheet_id, sheet_title, str(sheet_spec.get("discipline", "")), ir, axes_x, axes_y)

    if script:
        _run_custom_script(script, doc, ir, cfg, sheet)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out))
    return out
