"""Reflected Ceiling Plan (RCP / ผังฝ้าเพดาน) renderer for A-121 / A-122.

100% generic DXF renderer reusing `draw_walls`, `draw_columns`, and `draw_grids_and_dims`:
  - Classifies each IfcSpace into ceiling finish type:
      * C1: ฝ้ายิปซั่มบอร์ดฉาบเรียบ (Interior standard rooms, e.g. +2.60m)
      * C2: ฝ้ายิปซั่มบอร์ดกันชื้น (Bathrooms / wet zones, e.g. +2.40m)
      * C3: ฝ้าไม้เทียม / ระแนงกันน้ำ (Exterior porches / parking / balconies)
  - Draws ceiling grid/soffit border, light fixture symbols (`IfcLightFixture`),
    ceiling diffusers/fans, service access hatch for wet areas, and legend.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.annotative import AnnotativeScaleSpec
from debim.draw.dxf_renderers.elements import draw_columns, draw_walls
from debim.draw.dxf_renderers.elevation_components import rect_pts, safe_wipeout
from debim.draw.dxf_renderers.helpers import (
    DxfRenderContext,
    attach_xdata,
    polygon_centroid,
    space_category,
)
from debim.draw.dxf_renderers.annotations import draw_grids_and_dims


def _ceiling_spec_for_space(
    sp: Dict[str, Any],
    storey_h: float,
    ceiling_cfg: Dict[str, Any] | None = None,
) -> Tuple[str, str, float]:
    """Return `(code, thai_label, clear_height_m)` for a space."""
    ccfg = ceiling_cfg if isinstance(ceiling_cfg, dict) else {}
    explicit_code = sp.get("ceiling_finish") or sp.get("ceiling_code")
    cat = space_category(f"{sp.get('name', '')} {sp.get('tag', '')}")
    std_h = max(2.40, round(min(2.80, storey_h - 0.35), 2))
    bath_h = max(2.20, round(min(2.40, std_h - 0.20), 2))
    if cat == "bath":
        return (str(explicit_code or "C2"), str(ccfg.get("wet_label", "ยิปซั่มกันชื้น 9mm")), bath_h)
    if cat in ("parking", "exterior"):
        return (str(explicit_code or "C3"), str(ccfg.get("exterior_label", "ฝ้าภายนอก/ระแนงกันน้ำ")), std_h)
    return (str(explicit_code or "C1"), str(ccfg.get("standard_label", "ยิปซั่มฉาบเรียบ 9mm")), std_h)


def draw_ceiling_plan(ctx: DxfRenderContext) -> None:
    """Render Reflected Ceiling Plan (A-121 / A-122) for the target storey."""
    u = ctx.unit_scale
    msp = ctx.msp
    scale_den = ctx.effective_scale_den or 100.0
    spec = AnnotativeScaleSpec.from_scale(scale_den, unit_scale=u, default_den=100.0)

    # Ensure RCP layers exist
    clng_layer = "A-CLNG"
    light_layer = ctx.layer_map.get("e_light", "E-LIGHT")
    fine_layer = ctx.layer_map.get("elev_fine", "A-ELEV-FINE")
    txt_layer = ctx.layer_map.get("room_label", "A-ANNO-TEXT")
    for lyr, color, lw in (
        (clng_layer, 3, 20),
        (light_layer, 2, 20),
        (fine_layer, 8, 15),
        (txt_layer, 2, 18),
    ):
        if lyr not in ctx.doc.layers:
            ctx.doc.layers.add(lyr, color=color, lineweight=lw)

    # Storey clear height lookup
    storey_h = 3.0
    for st in (ctx.resolved.get("storeys", []) or []):
        if isinstance(st, dict) and str(st.get("id")) == str(ctx.target_storey):
            storey_h = float(st.get("height") or 3.0)
            break

    # 1. Structural shell (walls & columns) + grid/dimensions
    draw_walls(ctx)
    draw_columns(ctx)
    axes_x, axes_y, bubble_h, ext, uniform_br = draw_grids_and_dims(ctx)
    _ = (bubble_h, ext, uniform_br)

    h_lbl = spec.text_height("room", 2.0)
    h_small = spec.text_height("small", 1.55)
    h_title = spec.text_height("title", 3.8)

    # 2. Ceiling finish zones & gypsum/grid patterns per IfcSpace
    spaces = [
        s for s in (ctx.resolved.get("spaces", []) or [])
        if isinstance(s, dict) and ctx.match_storey(s)
    ]
    used_codes: Dict[str, Tuple[str, float]] = {}

    ccfg = ctx.cfg.get("ceiling_plan") if isinstance(ctx.cfg.get("ceiling_plan"), dict) else {}
    wet_grid_m = float(ccfg.get("wet_grid_m", 0.60))
    ext_slat_m = float(ccfg.get("exterior_slat_m", 0.30))

    for sp in spaces:
        raw_pts = sp.get("boundary") or sp.get("boundary_points") or []
        if len(raw_pts) < 3:
            continue
        pts = [(float(p[0]) * u, float(p[1]) * u) for p in raw_pts]
        code, desc, ch_m = _ceiling_spec_for_space(sp, storey_h, ceiling_cfg=ccfg)
        used_codes[code] = (desc, ch_m)

        pl = msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": clng_layer})
        attach_xdata(pl, str(sp.get("tag", "")), "IfcSpace")

        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)

        # Draw T-bar / wet-zone ceiling pattern (configurable via ceiling_plan.*)
        if code == "C2":
            step = wet_grid_m * u
            gx = x0 + step
            while gx < x1 - 0.05 * u:
                msp.add_line((gx, y0), (gx, y1), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                gx += step
            gy = y0 + step
            while gy < y1 - 0.05 * u:
                msp.add_line((x0, gy), (x1, gy), dxfattribs={"layer": fine_layer, "linetype": "DASHED"})
                gy += step
            # Service access hatch (60x60cm dashed square with X) near corner
            hx0, hy0 = x0 + 0.15 * u, y1 - 0.75 * u
            if x1 - x0 >= 1.2 * u and y1 - y0 >= 1.2 * u:
                msp.add_lwpolyline(rect_pts(hx0, hy0, hx0 + 0.60 * u, hy0 + 0.60 * u), close=True, dxfattribs={"layer": clng_layer, "linetype": "DASHED"})
                msp.add_line((hx0, hy0), (hx0 + 0.60 * u, hy0 + 0.60 * u), dxfattribs={"layer": fine_layer})
                msp.add_line((hx0 + 0.60 * u, hy0), (hx0, hy0 + 0.60 * u), dxfattribs={"layer": fine_layer})
        elif code == "C3":
            # Exterior soffit parallel louver/slat lines
            step = ext_slat_m * u
            gy = y0 + step
            while gy < y1 - 0.05 * u:
                msp.add_line((x0, gy), (x1, gy), dxfattribs={"layer": fine_layer})
                gy += step
        else:
            # Interior smooth gypsum subtle inset shadow/cove line
            ins = 0.15 * u
            if x1 - x0 > 0.8 * u and y1 - y0 > 0.8 * u:
                msp.add_lwpolyline(rect_pts(x0 + ins, y0 + ins, x1 - ins, y1 - ins), close=True, dxfattribs={"layer": fine_layer})

        # Room ceiling tag + clear elevation height at centroid (shrink font for narrow strips)
        cx, cy = polygon_centroid(pts)
        room_w = max(0.4 * u, x1 - x0)
        sp_name = str(sp.get("name") or sp.get("tag") or "")
        if "(" in sp_name and len(sp_name) > 18:
            sp_name = sp_name.split("(", 1)[0].strip()
        if room_w < 1.3 * u and " - " in sp_name:
            sp_name = sp_name.split(" - ", 1)[0].strip()
        ch_lbl = h_lbl * (0.62 if room_w < 1.3 * u else 0.88)
        label_str = f"{sp_name}\\P{code}  +{ch_m:.2f}m"
        mt = msp.add_mtext(
            label_str,
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "char_height": ch_lbl, "width": max(0.75 * u, room_w * 0.90)},
        )
        mt.set_location((cx, cy), attachment_point=5)
        ctx.record_pts(sp.get("tag"), pts, is_space=True)

    # 3. Project ceiling-mounted light fixtures & air terminals/fans
    for el in (ctx.resolved.get("proxies", []) or []):
        if not isinstance(el, dict) or not ctx.match_storey(el):
            continue
        cls = str(el.get("class", ""))
        if cls not in ("IfcLightFixture", "IfcAirTerminal", "IfcFan"):
            continue
        pos = el.get("position") or [el.get("x", 0.0), el.get("y", 0.0), 0.0]
        lx, ly = float(pos[0]) * u, float(pos[1]) * u
        r = spec.symbol_size(2.0)
        safe_wipeout(msp, rect_pts(lx - r, ly - r, lx + r, ly + r), light_layer)
        c = msp.add_circle((lx, ly), r, dxfattribs={"layer": light_layer})
        attach_xdata(c, str(el.get("tag", "")), cls)
        msp.add_line((lx - r * 0.7, ly - r * 0.7), (lx + r * 0.7, ly + r * 0.7), dxfattribs={"layer": light_layer})
        msp.add_line((lx - r * 0.7, ly + r * 0.7), (lx + r * 0.7, ly - r * 0.7), dxfattribs={"layer": light_layer})

    # 4. Sheet title & ceiling finish legend below plan
    if ctx.content_bbox:
        bx0, by0, bx1, by1 = ctx.content_bbox
    else:
        bx0, by0, bx1, by1 = 0.0, 0.0, 10.0 * u, 10.0 * u
        _ = (axes_x, axes_y)

    t_main = msp.add_text(
        f"แปลนฝ้าเพดาน (REFLECTED CEILING PLAN — {ctx.target_storey or ''})",
        dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_title},
    )
    t_main.set_placement((bx0, by1 + 2.4 * u), align=TextEntityAlignment.BOTTOM_LEFT)

    # Compact legend placed cleanly below bottom grid dimension lines
    ly = by0 - 2.6 * u
    t_lh = msp.add_text("สัญลักษณ์ฝ้าเพดาน (CEILING LEGEND):", dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_lbl})
    t_lh.set_placement((bx0, ly), align=TextEntityAlignment.TOP_LEFT)
    for idx, code in enumerate(sorted(used_codes.keys())):
        desc, ch_m = used_codes[code]
        yy = ly - (idx + 1) * h_lbl * 1.65
        t_row = msp.add_text(
            f"{code}  :  {desc}  (ระดับ +{ch_m:.2f} m จากระดับพื้นชั้น)",
            dxfattribs={"layer": txt_layer, "style": ctx.ts_name, "height": h_small},
        )
        t_row.set_placement((bx0 + 0.3 * u, yy), align=TextEntityAlignment.TOP_LEFT)

    ctx.record_pts(f"RCP-{ctx.target_storey}", [(bx0, ly - 3.0 * u), (bx1, by1 + 3.2 * u)])
