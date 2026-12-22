"""Paper Space Layout & Title Block System for debim v2.3.0.

Supports:
1. Built-in parametric border + standard Thai engineering title block for
   A4 / A3 / A2 / A1 / A0 in both landscape and portrait orientations.
2. Bring-Your-Own (BYO) DXF Title Block imported via `dxf_style_v2.yaml`
   supporting both `ATTDEF` tags and `{{PLACEHOLDER}}` text replacement,
   with optional custom `field_map` aliasing.
"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

import ezdxf
from ezdxf.addons import Importer
from ezdxf.enums import TextEntityAlignment

# ISO 216 paper sizes in mm (landscape: width x height)
PAPER_SIZES_MM: Dict[str, Tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}

# Recommended parametric title block bar height (mm) scaled per paper size
DEFAULT_TB_HEIGHT_MM: Dict[str, float] = {
    "A4": 20.0,
    "A3": 24.0,
    "A2": 28.0,
    "A1": 32.0,
    "A0": 38.0,
}

STANDARD_METADATA_KEYS: Tuple[str, ...] = (
    "PROJECT_NAME",
    "PROJECT_ID",
    "SHEET_NO",
    "SHEET_TITLE",
    "DISCIPLINE",
    "SCALE",
    "PAPER_SIZE",
    "REVISION",
    "DATE",
    "ARCHITECT",
    "ENGINEER",
    "DRAWN_BY",
    "CHECKED_BY",
    "APPROVED_BY",
    "OWNER",
)


def default_sheet_metadata() -> Dict[str, str]:
    """Return a clean metadata dictionary populated with all standard keys."""
    return {
        "PROJECT_NAME": "",
        "PROJECT_ID": "",
        "SHEET_NO": "",
        "SHEET_TITLE": "",
        "DISCIPLINE": "",
        "SCALE": "",
        "PAPER_SIZE": "",
        "REVISION": "R0",
        "DATE": _dt.date.today().isoformat(),
        "ARCHITECT": "",
        "ENGINEER": "",
        "DRAWN_BY": "",
        "CHECKED_BY": "",
        "APPROVED_BY": "",
        "OWNER": "",
    }


def get_paper_dims(paper_cfg: Dict[str, Any]) -> Tuple[str, float, float, str]:
    """Resolve `(size_name, width_mm, height_mm, orientation)` for ISO A4..A0."""
    size_name = str(paper_cfg.get("size", "A3")).strip().upper()
    if size_name not in PAPER_SIZES_MM:
        size_name = "A3"
    w, h = PAPER_SIZES_MM[size_name]
    orient = str(paper_cfg.get("orientation", "landscape")).strip().lower()
    if orient == "portrait":
        if w > h:
            w, h = h, w
    else:
        orient = "landscape"
        if h > w:
            w, h = h, w
    return size_name, w, h, orient


def get_default_tb_height(paper_size: str, paper_cfg: Dict[str, Any]) -> float:
    """Return title block height (mm), honoring explicit config or ISO paper default."""
    if "title_block_height_mm" in paper_cfg and paper_cfg["title_block_height_mm"] is not None:
        return float(paper_cfg["title_block_height_mm"])
    return DEFAULT_TB_HEIGHT_MM.get(paper_size.upper(), 24.0)


def replace_placeholders(text: str, meta: Dict[str, str]) -> str:
    """Replace `{{KEY}}` placeholders and exact tag matches with metadata values."""
    out = str(text)
    for k, v in meta.items():
        token = f"{{{{{k}}}}}"
        if token in out:
            out = out.replace(token, str(v))
        elif out.strip() == k:
            out = str(v)
    return out


def _resolve_byo_title_block_path(title_block_cfg: Dict[str, Any], paper_size: str, orient: str) -> str | None:
    """Find matching external DXF title block path for paper size + orientation."""
    if not isinstance(title_block_cfg, dict):
        return None
    candidates = [
        f"{paper_size}_{orient}",
        f"{paper_size.lower()}_{orient}",
        paper_size,
        paper_size.lower(),
        "file",
    ]
    for key in candidates:
        val = title_block_cfg.get(key)
        if val and Path(str(val)).is_file():
            return str(val)
    return None


def _build_effective_metadata(metadata: Dict[str, str], field_map: Dict[str, str] | None) -> Dict[str, str]:
    """Build metadata dictionary including optional company custom tag aliases."""
    eff = {k: str(v) for k, v in metadata.items()}
    if isinstance(field_map, dict):
        for custom_tag, canonical_key in field_map.items():
            ck = str(canonical_key).strip()
            ct = str(custom_tag).strip()
            if ck in eff and ct:
                eff[ct] = eff[ck]
    return eff


def apply_byo_title_block(
    doc: ezdxf.document.Drawing,
    layout: Any,
    ext_file: str,
    paper_size: str,
    metadata: Dict[str, str],
    field_map: Dict[str, str] | None,
    tb_layer: str,
) -> None:
    """Import an external company DXF title block and populate ATTDEF tags & {{PLACEHOLDER}} text."""
    tb_doc = ezdxf.readfile(ext_file)
    importer = Importer(tb_doc, doc)
    tb_name = f"DEBIM_TTLB_{paper_size}"
    eff_meta = _resolve_effective_meta = _build_effective_metadata(metadata, field_map)
    if tb_name in doc.blocks:
        tb_block = doc.blocks.get(tb_name)
    else:
        tb_block = doc.blocks.new(name=tb_name)
        importer.import_blocks(tb_doc.blocks.block_names())
        importer.import_entities(tb_doc.modelspace(), target_layout=tb_block)
        importer.finalize()

    att_values: Dict[str, str] = {}
    for ent in tb_block:
        # Ensure imported title block entities stay on explicit layer if they were on "0"
        try:
            if ent.dxf.layer == "0":
                ent.dxf.layer = tb_layer
        except Exception:
            pass
        etype = ent.dxftype()
        if etype == "ATTDEF":
            tag = ent.dxf.tag.strip()
            if tag in eff_meta:
                att_values[tag] = str(eff_meta[tag])
        elif etype == "TEXT":
            ent.dxf.text = replace_placeholders(ent.dxf.text, eff_meta)
        elif etype == "MTEXT":
            ent.text = replace_placeholders(ent.text, eff_meta)

    ref = layout.add_blockref(tb_name, (0.0, 0.0), dxfattribs={"layer": tb_layer})
    if att_values:
        ref.add_auto_attribs(att_values)
    # Suppress unused var warning
    _ = _resolve_effective_meta


def apply_parametric_title_block(
    layout: Any,
    paper_size: str,
    paper_w: float,
    paper_h: float,
    margins: Sequence[float],
    tb_height: float,
    metadata: Dict[str, str],
    tb_layer: str,
    ts_name: str,
) -> None:
    """Draw a standard Thai parametric border + bottom title block scaled to ISO A4..A0."""
    ml, mt, mr, mb = (float(margins[0]), float(margins[1]), float(margins[2]), float(margins[3]))
    # Outer cut-sheet edge (dashed subtle reference? No, solid thin frame)
    layout.add_lwpolyline(
        [(0.0, 0.0), (paper_w, 0.0), (paper_w, paper_h), (0.0, paper_h)],
        close=True,
        dxfattribs={"layer": tb_layer},
    )

    x0, y0, x1, y1 = ml, mb, paper_w - mr, paper_h - mt
    # Inner double border frame
    layout.add_lwpolyline(
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
        close=True,
        dxfattribs={"layer": tb_layer},
    )
    frame_gap = 1.0 if paper_size in ("A4", "A3") else 1.5
    layout.add_lwpolyline(
        [(x0 + frame_gap, y0 + frame_gap), (x1 - frame_gap, y0 + frame_gap),
         (x1 - frame_gap, y1 - frame_gap), (x0 + frame_gap, y1 - frame_gap)],
        close=True,
        dxfattribs={"layer": tb_layer},
    )

    if tb_height <= 0:
        return

    ix0, iy0, ix1 = x0 + frame_gap, y0 + frame_gap, x1 - frame_gap
    tw = ix1 - ix0
    th = max(14.0, tb_height - frame_gap)
    yt = iy0 + th

    # Proportional text heights in Paper Space mm
    s_fac = 0.85 if paper_size == "A4" else (1.0 if paper_size == "A3" else (1.15 if paper_size == "A2" else 1.3))
    h_big = 4.2 * s_fac
    h_med = 2.6 * s_fac
    h_lbl = 1.6 * s_fac
    h_val = 2.0 * s_fac
    pad_x = 2.0

    # Top divider line of title block strip
    layout.add_line((ix0, yt), (ix1, yt), dxfattribs={"layer": tb_layer})

    # Column splits (landscape vs portrait safe)
    if tw >= 250.0:
        # 4 clean zones: Project/Owner | Sign-off (Arch/Eng/Drawn/Check/App) | Sheet Title | Sheet No & Scale
        c1 = ix0 + tw * 0.27
        c2 = ix0 + tw * 0.56
        c3 = ix0 + tw * 0.84
    else:
        # Compact portrait / A4: 3 zones: Project | Sheet Title | Sheet No & Scale
        c1 = ix0 + tw * 0.34
        c2 = ix0 + tw * 0.34
        c3 = ix0 + tw * 0.78

    layout.add_line((c1, iy0), (c1, yt), dxfattribs={"layer": tb_layer})
    if c2 > c1:
        layout.add_line((c2, iy0), (c2, yt), dxfattribs={"layer": tb_layer})
    layout.add_line((c3, iy0), (c3, yt), dxfattribs={"layer": tb_layer})

    # Internal horizontal row dividers
    mid_y = iy0 + th * 0.50
    layout.add_line((c1, mid_y), (ix1, mid_y), dxfattribs={"layer": tb_layer})

    def _put(text: str, x: float, y: float, h: float, align: TextEntityAlignment = TextEntityAlignment.LEFT) -> None:
        if not text:
            return
        t = layout.add_text(text, dxfattribs={"layer": tb_layer, "style": ts_name, "height": h})
        t.set_placement((x, y), align=align)

    # Zone 1: Project Name & Owner
    _put("PROJECT / โครงการ", ix0 + pad_x, yt - h_lbl * 1.4, h_lbl)
    _put(metadata.get("PROJECT_NAME") or "deBIM Project", ix0 + pad_x, iy0 + th * 0.52, h_med)
    owner_txt = metadata.get("OWNER") or metadata.get("PROJECT_ID") or ""
    if owner_txt:
        _put(f"OWNER: {owner_txt}", ix0 + pad_x, iy0 + th * 0.16, h_val)

    # Zone 2 (wide sheets): Architect / Engineer / Drawn / Checked / Approved
    if c2 > c1:
        mid_c = (c1 + c2) * 0.5
        layout.add_line((mid_c, iy0), (mid_c, yt), dxfattribs={"layer": tb_layer})
        _put(f"ARCH: {metadata.get('ARCHITECT', '-') or '-'}", c1 + pad_x, mid_y + th * 0.24, h_lbl)
        _put(f"ENG:  {metadata.get('ENGINEER', '-') or '-'}", c1 + pad_x, mid_y + th * 0.06, h_lbl)
        _put(f"DRAWN: {metadata.get('DRAWN_BY', '-') or '-'}", c1 + pad_x, iy0 + th * 0.26, h_lbl)
        _put(f"DATE:  {metadata.get('DATE', '-') or '-'}", c1 + pad_x, iy0 + th * 0.07, h_lbl)

        _put(f"CHECK: {metadata.get('CHECKED_BY', '-') or '-'}", mid_c + pad_x, mid_y + th * 0.24, h_lbl)
        _put(f"APPR:  {metadata.get('APPROVED_BY', '-') or '-'}", mid_c + pad_x, mid_y + th * 0.06, h_lbl)
        _put(f"REV:   {metadata.get('REVISION', 'R0') or 'R0'}", mid_c + pad_x, iy0 + th * 0.26, h_lbl)
        _put(f"SIZE:  {paper_size}", mid_c + pad_x, iy0 + th * 0.07, h_lbl)

    # Zone 3: Sheet Title
    tx0 = c2 if c2 > c1 else c1
    _put("SHEET TITLE / ชื่อแบบ", tx0 + pad_x, yt - h_lbl * 1.4, h_lbl)
    _put(metadata.get("SHEET_TITLE") or "-", tx0 + pad_x, mid_y + th * 0.14, h_val)
    disc = metadata.get("DISCIPLINE", "")
    _put(f"DISC: {disc}" if disc else "", tx0 + pad_x, iy0 + th * 0.18, h_lbl)
    if c2 <= c1:
        _put(f"REV {metadata.get('REVISION', 'R0')} | {metadata.get('DATE', '')}", tx0 + pad_x, iy0 + th * 0.06, h_lbl)

    # Zone 4: Sheet No & Scale
    cx_r = (c3 + ix1) * 0.5
    _put(metadata.get("SHEET_NO") or "-", cx_r, mid_y + th * 0.24, h_big, align=TextEntityAlignment.MIDDLE_CENTER)
    _put(f"SCALE  {metadata.get('SCALE', 'NTS') or 'NTS'}", cx_r, iy0 + th * 0.24, h_val, align=TextEntityAlignment.MIDDLE_CENTER)


def apply_title_block(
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
    orientation: str = "landscape",
) -> str:
    """Apply BYO DXF title block or built-in parametric border according to `title_block.mode`.

    Supported `mode` values:
      - `"auto"` (default): use BYO DXF if configured & found, else built-in parametric
      - `"builtin"`: always use built-in parametric border (ignores BYO file paths)
      - `"byo"`: require BYO DXF file (raises `FileNotFoundError` if missing)

    Returns `"byo"` or `"parametric"`.
    """
    mode = str((title_block_cfg or {}).get("mode", "auto")).strip().lower() if isinstance(title_block_cfg, dict) else "auto"
    if mode not in ("auto", "builtin", "byo"):
        mode = "auto"

    if mode != "builtin":
        ext_file = _resolve_byo_title_block_path(title_block_cfg, paper_size, orientation)
        if ext_file:
            field_map = title_block_cfg.get("field_map") if isinstance(title_block_cfg, dict) else None
            apply_byo_title_block(
                doc=doc,
                layout=layout,
                ext_file=ext_file,
                paper_size=paper_size,
                metadata=metadata,
                field_map=field_map,
                tb_layer=tb_layer,
            )
            return "byo"
        if mode == "byo":
            raise FileNotFoundError(
                f"ERROR [E_TITLE_BLOCK_MISSING] title_block.mode is 'byo' but no DXF template was found "
                f"for {paper_size} ({orientation}). Hint: Set title_block.{paper_size}: <path/to/template.dxf> "
                f"in dxf_style_v2.yaml or switch title_block.mode to 'auto' / 'builtin'."
            )

    apply_parametric_title_block(
        layout=layout,
        paper_size=paper_size,
        paper_w=paper_w,
        paper_h=paper_h,
        margins=margins,
        tb_height=tb_height,
        metadata=metadata,
        tb_layer=tb_layer,
        ts_name=ts_name,
    )
    return "parametric"
