"""
Deterministic engineering diagram & schedule sheet renderers for debim v2.3.0:
- E-601: Single-Line Diagram (SLD) of DB-FL1-MAIN (built from real fixtures/outlets/AC/circuits in IR)
- SN-601: Water Supply & Drainage Riser Diagram (built from real storeys, pipes & sanitary terminals)
- AC-601: AC Equipment Schedule Table (built from real IfcUnitaryEquipment + REF/CONDENSATE pipes)
- AC-602: AC Refrigerant & Condensate Schematic / Riser Diagram

Every entity is placed on an explicit discipline layer (never layer "0").
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from debim.draw.dxf_renderers.helpers import DxfRenderContext, attach_xdata


def _ensure_layer(ctx: DxfRenderContext, name: str, color: int = 7, ltype: str = "CONTINUOUS", lw: int = 20) -> str:
    if name not in ctx.doc.layers:
        ctx.doc.layers.add(name, color=color, linetype=ltype, lineweight=lw)
    return name


def _parse_btu(name: str) -> int:
    m = re.search(r"(\d{1,3}(?:,\d{3})+|\d{4,6})\s*BTU", str(name or ""), re.IGNORECASE)
    if m:
        return int(m.group(1).replace(",", ""))
    return 12000


def _short_pipe_mat(mat: Any) -> str:
    m = str(mat or "").strip().upper()
    if not m:
        return ""
    tokens = set(re.split(r"[^A-Z0-9]+", m))
    if "HDPE" in tokens:
        return "HDPE"
    if "PPR" in tokens:
        return "PPR"
    if "PVC" in tokens or "UPVC" in tokens:
        return "PVC"
    if "CONCRETE" in tokens or "RCP" in tokens:
        return "RCP"
    if "PE" in tokens:
        return "PE"
    if "COPPER" in tokens or "CU" in tokens:
        return "CU"
    if "GALV" in tokens or "GI" in tokens:
        return "GI"
    if "STEEL" in tokens:
        return "STEEL"
    return m.replace("_PIPE", "").replace("PIPE_", "").replace("_", " ").strip()


def _pipe_mat_label(pipes: List[Dict[str, Any]], pred: Any, default: str = "") -> str:
    for p in pipes:
        if pred(p):
            lbl = _short_pipe_mat(p.get("material"))
            if lbl:
                return lbl
    return default


def _draw_box(
    ctx: DxfRenderContext,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: str,
    tag: str | None = None,
    cls: str | None = None,
) -> None:
    pl = ctx.msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": layer})
    if tag or cls:
        attach_xdata(pl, tag, cls)
    ctx.record_pts(tag, [(x0, y0), (x1, y1)])


def _collect_elec_circuits(ctx: DxfRenderContext) -> Tuple[str, List[Dict[str, Any]]]:
    """Build real branch circuits for the main distribution board from IR."""
    proxies = [p for p in (ctx.resolved.get("proxies", []) or []) if isinstance(p, dict)]
    dbs = [p for p in proxies if p.get("class") == "IfcDistributionBoard"]
    db_tag = str(dbs[0].get("tag", "DB-FL1-MAIN")) if dbs else "DB-FL1-MAIN"

    lights_by_st: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    outlets_by_st: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    ac_in: List[Dict[str, Any]] = []
    pump_outlets: List[Dict[str, Any]] = []

    for p in proxies:
        cls = str(p.get("class", ""))
        st = str(p.get("storey", "FL1"))
        tag = str(p.get("tag", ""))
        if cls == "IfcLightFixture":
            lights_by_st[st].append(p)
        elif cls == "IfcOutlet":
            if "PUMP" in tag.upper():
                pump_outlets.append(p)
            else:
                outlets_by_st[st].append(p)
        elif cls == "IfcUnitaryEquipment" and not tag.upper().endswith("-OUT"):
            ac_in.append(p)

    circuits: List[Dict[str, Any]] = []
    idx = 1

    # Lighting circuits (per storey)
    for st in sorted(lights_by_st):
        items = lights_by_st[st]
        watts = 0
        for it in items:
            m = re.search(r"(\d+)\s*W", str(it.get("name", "")), re.IGNORECASE)
            watts += int(m.group(1)) if m else 12
        circuits.append({
            "no": f"C{idx}",
            "desc": f"แสงสว่าง {st} ({len(items)} จุด)",
            "breaker": "MCB 1P 16A",
            "wire": "THW 2x1.5 sq.mm",
            "conduit": "PVC Ø16mm",
            "va": max(watts, 120),
            "rcd": False,
        })
        idx += 1

    # Outlet / Power circuits (per storey)
    for st in sorted(outlets_by_st):
        items = outlets_by_st[st]
        va = len(items) * 200
        circuits.append({
            "no": f"C{idx}",
            "desc": f"ปลั๊กไฟ {st} ({len(items)} จุด)",
            "breaker": "RCBO 1P 20A",
            "wire": "THW 2x2.5+G2.5",
            "conduit": "PVC Ø20mm",
            "va": max(va, 400),
            "rcd": True,
        })
        idx += 1

    # Water pump dedicated circuit
    if pump_outlets:
        circuits.append({
            "no": f"C{idx}",
            "desc": f"ปั๊มน้ำ ({pump_outlets[0].get('tag', 'PUMP')})",
            "breaker": "RCBO 1P 16A",
            "wire": "THW 2x2.5+G2.5",
            "conduit": "PVC Ø20mm",
            "va": 750,
            "rcd": True,
        })
        idx += 1

    # AC circuits (1 per indoor unit)
    for ac in sorted(ac_in, key=lambda x: str(x.get("tag", ""))):
        btu = _parse_btu(str(ac.get("name", "")))
        va = int(round(btu / 3.412 * 0.38))  # approx input electrical VA
        breaker_a = 20 if btu >= 15000 else 16
        wire = "THW 2x4.0+G2.5" if btu >= 15000 else "THW 2x2.5+G2.5"
        circuits.append({
            "no": f"C{idx}",
            "desc": f"{ac.get('tag')} ({btu // 1000}k BTU)",
            "breaker": f"MCB 1P {breaker_a}A",
            "wire": wire,
            "conduit": "PVC Ø20mm",
            "va": va,
            "rcd": False,
        })
        idx += 1

    # Spare circuits (standard practice: at least 2 spares)
    for s_no in (1, 2):
        circuits.append({
            "no": f"C{idx}",
            "desc": f"SPARE {s_no} (วงจรสำรอง)",
            "breaker": "MCB 1P 16A",
            "wire": "-",
            "conduit": "-",
            "va": 0,
            "rcd": False,
        })
        idx += 1

    return db_tag, circuits


def draw_electrical_sld(ctx: DxfRenderContext) -> None:
    """Render E-601: Single-Line Diagram for DB-FL1-MAIN."""
    u = ctx.unit_scale
    l_diag = _ensure_layer(ctx, ctx.layer_map.get("e_diag", "E-DIAG"), color=7, lw=25)
    l_pwr = _ensure_layer(ctx, ctx.layer_map.get("e_power", "E-POWER"), color=1, lw=25)
    l_txt = _ensure_layer(ctx, ctx.layer_map.get("e_text", "E-ANNO-TEXT"), color=2, lw=18)

    db_tag, circuits = _collect_elec_circuits(ctx)
    total_va = sum(c["va"] for c in circuits)
    design_amp = max(32.0, (total_va * 0.75) / 220.0)
    main_cb = 50 if design_amp <= 45 else (63 if design_amp <= 58 else 80)

    n = len(circuits)
    col_w = 2.05 * u
    total_w = max(14.0 * u, n * col_w)
    bus_x0 = 0.0
    bus_x1 = total_w
    bus_y = 6.2 * u

    # Title header
    hdr = ctx.msp.add_text(
        f"ผังเส้นเดียวไฟฟ้า (SINGLE-LINE DIAGRAM) — {db_tag}  [NTS]",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.42 * u},
    )
    hdr.set_placement((total_w * 0.5, 11.4 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    # Utility Source -> kWh Meter -> Main CB -> Busbar
    cx_main = total_w * 0.5
    src_y = 10.2 * u
    mtr_y = 8.9 * u
    cb_y = 7.5 * u

    t_src = ctx.msp.add_text(
        "PEA / MEA 230V, 1Ph, 2W, 50Hz",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.24 * u},
    )
    t_src.set_placement((cx_main, src_y + 0.18 * u), align=TextEntityAlignment.BOTTOM_CENTER)
    ctx.msp.add_line((cx_main, src_y), (cx_main, mtr_y + 0.45 * u), dxfattribs={"layer": l_pwr})

    # Meter circle
    c_mtr = ctx.msp.add_circle((cx_main, mtr_y), 0.45 * u, dxfattribs={"layer": l_diag})
    attach_xdata(c_mtr, "KWH-METER", "IfcElectricDistributionBoard")
    tm = ctx.msp.add_text("kWh", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.24 * u})
    tm.set_placement((cx_main, mtr_y), align=TextEntityAlignment.MIDDLE_CENTER)
    t_mlbl = ctx.msp.add_text(
        "มิเตอร์ 15(45)A  |  เมน THW 2x16+G10 sq.mm (PVC Ø32mm)",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.20 * u},
    )
    t_mlbl.set_placement((cx_main + 0.65 * u, mtr_y), align=TextEntityAlignment.MIDDLE_LEFT)

    ctx.msp.add_line((cx_main, mtr_y - 0.45 * u), (cx_main, cb_y + 0.40 * u), dxfattribs={"layer": l_pwr})

    # Main Breaker symbol
    _draw_box(ctx, cx_main - 0.40 * u, cb_y - 0.40 * u, cx_main + 0.40 * u, cb_y + 0.40 * u, l_pwr, tag=db_tag, cls="IfcDistributionBoard")
    ctx.msp.add_line((cx_main - 0.25 * u, cb_y - 0.25 * u), (cx_main + 0.25 * u, cb_y + 0.25 * u), dxfattribs={"layer": l_pwr})
    t_mcb = ctx.msp.add_text(
        f"MAIN CB 2P {main_cb}A (10kA)",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.22 * u},
    )
    t_mcb.set_placement((cx_main + 0.60 * u, cb_y), align=TextEntityAlignment.MIDDLE_LEFT)

    ctx.msp.add_line((cx_main, cb_y - 0.40 * u), (cx_main, bus_y), dxfattribs={"layer": l_pwr})

    # Horizontal Copper Main Busbar (double heavy line)
    ctx.msp.add_line((bus_x0, bus_y), (bus_x1, bus_y), dxfattribs={"layer": l_pwr})
    ctx.msp.add_line((bus_x0, bus_y - 0.08 * u), (bus_x1, bus_y - 0.08 * u), dxfattribs={"layer": l_pwr})
    ctx.msp.add_text(
        f"CU BUSBAR 1Ph+N+G  |  TOTAL LOAD: {total_va:,.0f} VA",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.20 * u, "insert": (bus_x0, bus_y + 0.14 * u)},
    )

    # DB Enclosure dashed outline
    _draw_box(ctx, bus_x0 - 0.5 * u, 3.6 * u, bus_x1 + 0.5 * u, 8.2 * u, l_diag)
    ctx.record_pts(db_tag, [(bus_x0 - 0.5 * u, 3.6 * u), (bus_x1 + 0.5 * u, 8.2 * u)])

    # Grounding symbol on bottom-left of busbar
    gx = bus_x0 - 0.25 * u
    ctx.msp.add_line((bus_x0, bus_y - 0.08 * u), (gx, bus_y - 0.08 * u), dxfattribs={"layer": l_diag})
    ctx.msp.add_line((gx, bus_y - 0.08 * u), (gx, 3.0 * u), dxfattribs={"layer": l_diag})
    for idx_g, half_w in enumerate((0.32, 0.22, 0.12)):
        gy = (3.0 - idx_g * 0.12) * u
        ctx.msp.add_line((gx - half_w * u, gy), (gx + half_w * u, gy), dxfattribs={"layer": l_diag})
    tg = ctx.msp.add_text("G (แท่งกราวด์ Ø16mm ยาว 2.40m)", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u})
    tg.set_placement((gx - 0.18 * u, 2.55 * u), align=TextEntityAlignment.MIDDLE_RIGHT)

    # Branch circuits
    for i, c in enumerate(circuits):
        bx = bus_x0 + (i + 0.5) * col_w
        ctx.msp.add_circle((bx, bus_y - 0.04 * u), 0.07 * u, dxfattribs={"layer": l_pwr})
        ctx.msp.add_line((bx, bus_y - 0.08 * u), (bx, 5.25 * u), dxfattribs={"layer": l_diag})

        # Miniature CB box / RCD mark
        cb_lyr = l_pwr if c["rcd"] else l_diag
        _draw_box(ctx, bx - 0.20 * u, 4.75 * u, bx + 0.20 * u, 5.25 * u, cb_lyr)
        ctx.msp.add_line((bx - 0.14 * u, 4.83 * u), (bx + 0.14 * u, 5.17 * u), dxfattribs={"layer": cb_lyr})
        ctx.msp.add_line((bx, 4.75 * u), (bx, 3.20 * u), dxfattribs={"layer": l_diag})

        # Circuit number above breaker
        tc_no = ctx.msp.add_text(c["no"], dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.22 * u})
        tc_no.set_placement((bx, 5.42 * u), align=TextEntityAlignment.BOTTOM_CENTER)

        # Breaker rating & wire spec under enclosure
        info = f"{c['breaker']}\\P{c['wire']}\\P{c['conduit']}\\P{c['va']} VA\\P{c['desc']}"
        mt = ctx.msp.add_mtext(
            info,
            dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.16 * u, "width": col_w * 0.90},
        )
        mt.set_location((bx, 3.05 * u), attachment_point=2)

    # Legend box
    leg_x0 = bus_x0
    leg_y1 = 0.9 * u
    leg_y0 = -1.65 * u
    _draw_box(ctx, leg_x0, leg_y0, leg_x0 + 13.5 * u, leg_y1, l_txt)
    leg_txt = (
        "LEGEND & NOTES (สัญลักษณ์และข้อกำหนด)\\P"
        "• MCB : Miniature Circuit Breaker (เบรกเกอร์ย่อย)\\P"
        "• RCBO : Residual Current Breaker w/ Overcurrent (กันดูด 30mA สำหรับวงจรปลั๊ก/ปั๊มน้ำ)\\P"
        "• THW : สายทองแดงหุ้ม PVC 450/750V ร้อยในท่อ uPVC สีขาว/เหลือง\\P"
        f"• Total Connected Load : {total_va:,.0f} VA  |  Circuits : {n} วงจร (รวม SPARE 2 วงจร)"
    )
    ml = ctx.msp.add_mtext(
        leg_txt,
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.18 * u, "width": 13.0 * u},
    )
    ml.set_location((leg_x0 + 0.25 * u, leg_y1 - 0.22 * u), attachment_point=1)


def draw_electrical_load_schedule(ctx: DxfRenderContext) -> None:
    """Render E-602: Electrical Panel Load Schedule for DB-FL1-MAIN (EIT-2001 / NEC)."""
    u = ctx.unit_scale
    l_diag = _ensure_layer(ctx, ctx.layer_map.get("e_diag", "E-DIAG"), color=7, lw=25)
    l_pwr = _ensure_layer(ctx, ctx.layer_map.get("e_power", "E-POWER"), color=1, lw=25)
    l_txt = _ensure_layer(ctx, ctx.layer_map.get("e_text", "E-ANNO-TEXT"), color=2, lw=18)

    db_tag, circuits = _collect_elec_circuits(ctx)
    total_va = sum(c["va"] for c in circuits)
    demand_factor = 0.75
    demand_va = total_va * demand_factor
    total_amp = total_va / 230.0
    demand_amp = max(total_amp * demand_factor, 0.0)
    main_cb = 50 if demand_amp <= 45 else (63 if demand_amp <= 58 else 80)

    col_widths = [1.1, 4.4, 1.8, 1.5, 2.5, 2.9, 2.1, 2.3]
    headers = ["CKT", "DESCRIPTION (รายละเอียดวงจร)", "LOAD (VA)", "AMP (A)", "BREAKER", "WIRE (sq.mm)", "CONDUIT", "REMARK"]
    total_w = sum(col_widths) * u
    row_h = 0.72 * u
    n_rows = len(circuits)
    # 1 header + n_rows + 2 summary rows
    table_h = (n_rows + 3) * row_h
    y_top = table_h
    y0 = 0.0

    # Title & Panel Info
    hdr = ctx.msp.add_text(
        f"ตารางโหลดไฟฟ้า (PANEL LOAD SCHEDULE) — {db_tag}  [NTS]",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.38 * u},
    )
    hdr.set_placement((total_w * 0.5, y_top + 1.10 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    sub = ctx.msp.add_text(
        f"SYSTEM: 230V, 1Ph, 2W+G, 50Hz  |  MAIN CB: 2P {main_cb}A (10kA)  |  FEEDER: THW 2x16+G10 sq.mm (PVC Ø32mm)",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.21 * u},
    )
    sub.set_placement((total_w * 0.5, y_top + 0.42 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    # Outer border
    _draw_box(ctx, 0.0, y0, total_w, y_top, l_diag, tag=db_tag, cls="IfcDistributionBoard")

    # Vertical column dividers & header labels
    x_cur = 0.0
    for cw, htxt in zip(col_widths, headers):
        w_u = cw * u
        if x_cur > 0:
            ctx.msp.add_line((x_cur, y0 + 2 * row_h), (x_cur, y_top), dxfattribs={"layer": l_diag})
        t = ctx.msp.add_text(htxt, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u})
        t.set_placement((x_cur + w_u * 0.5, y_top - row_h * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)
        x_cur += w_u
    ctx.msp.add_line((0.0, y_top - row_h), (total_w, y_top - row_h), dxfattribs={"layer": l_pwr})

    # Circuit data rows
    for r_idx, c in enumerate(circuits):
        ry_mid = y_top - (r_idx + 1.5) * row_h
        ry_bot = y_top - (r_idx + 2) * row_h
        amp = c["va"] / 230.0
        remark = "RCD 30mA" if c["rcd"] else ("SPARE" if c["va"] == 0 else "-")
        vals = [
            c["no"],
            c["desc"],
            f"{c['va']:,.0f}" if c["va"] > 0 else "-",
            f"{amp:.2f}" if c["va"] > 0 else "-",
            c["breaker"],
            c["wire"],
            c["conduit"],
            remark,
        ]
        x_cur = 0.0
        for ci, (cw, val) in enumerate(zip(col_widths, vals)):
            w_u = cw * u
            if ci == 1:
                t = ctx.msp.add_text(val, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u})
                t.set_placement((x_cur + 0.18 * u, ry_mid), align=TextEntityAlignment.MIDDLE_LEFT)
            else:
                t = ctx.msp.add_text(val, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u})
                t.set_placement((x_cur + w_u * 0.5, ry_mid), align=TextEntityAlignment.MIDDLE_CENTER)
            x_cur += w_u
        ctx.msp.add_line((0.0, ry_bot), (total_w, ry_bot), dxfattribs={"layer": l_pwr if r_idx == n_rows - 1 else l_diag})

    # Summary row 1: Total Connected Load
    ctx.msp.add_line((0.0, row_h), (total_w, row_h), dxfattribs={"layer": l_diag})
    t_s1 = ctx.msp.add_text(
        f"รวมโหลดติดตั้งทั้งหมด (TOTAL CONNECTED LOAD) :  {total_va:,.0f} VA   |   {total_amp:.2f} A   |   {n_rows} วงจร (รวม SPARE 2 วงจร)",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.19 * u},
    )
    t_s1.set_placement((0.25 * u, 1.5 * row_h), align=TextEntityAlignment.MIDDLE_LEFT)

    # Summary row 2: Demand Load & Main CB selection
    t_s2 = ctx.msp.add_text(
        f"โหลดใช้งานออกแบบ (DEMAND LOAD, DF = {demand_factor:.2f}) :  {demand_va:,.0f} VA   |   {demand_amp:.2f} A   |   เลือก MAIN CB 2P {main_cb}A (10kA)",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.19 * u},
    )
    t_s2.set_placement((0.25 * u, 0.5 * row_h), align=TextEntityAlignment.MIDDLE_LEFT)

    # Notes box
    ny1 = -0.45 * u
    ny0 = -2.25 * u
    _draw_box(ctx, 0.0, ny0, total_w, ny1, l_txt)
    notes = (
        "หมายเหตุ (NOTES — อ้างอิงมาตรฐาน วสท. / EIT-2001):\\P"
        "• ค่าโหลดคำนวณจากอุปกรณ์จริงในโมเดล BIM (IfcLightFixture, IfcOutlet, IfcUnitaryEquipment, ปั๊มน้ำ)\\P"
        "• วงจรเต้ารับ (Outlet) และปั๊มน้ำป้องกันด้วย RCBO 30mA ตามมาตรฐานความปลอดภัยทางไฟฟ้า\\P"
        "• คำนวณกระแสที่แรงดัน 230V, 1Ph, PF ≈ 1.0 (Apparent Power VA) และเผื่อวงจรสำรอง SPARE อย่างน้อย 2 วงจร"
    )
    mn = ctx.msp.add_mtext(
        notes,
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.17 * u, "width": total_w - 0.5 * u},
    )
    mn.set_location((0.25 * u, ny1 - 0.20 * u), attachment_point=1)


def draw_sanitary_riser(ctx: DxfRenderContext) -> None:
    """Render SN-601: Water Supply & Drainage Riser Diagram."""
    u = ctx.unit_scale
    l_sup = _ensure_layer(ctx, ctx.layer_map.get("sn_supply", "SN-SUPPLY"), color=4, lw=25)
    l_drn = _ensure_layer(ctx, ctx.layer_map.get("sn_drain", "SN-DRAIN"), color=6, ltype="DASHED", lw=25)
    l_vnt = _ensure_layer(ctx, ctx.layer_map.get("sn_vent", "SN-VENT"), color=3, ltype="DASHED", lw=18)
    l_stm = _ensure_layer(ctx, "SN-STORM", color=140, lw=25)
    l_txt = _ensure_layer(ctx, ctx.layer_map.get("sn_text", "SN-ANNO-TEXT"), color=2, lw=18)
    l_diag = _ensure_layer(ctx, ctx.layer_map.get("sn_diag", "SN-DIAG"), color=7, lw=15)

    storeys = sorted(ctx.resolved.get("storeys", []) or [], key=lambda s: float(s.get("elevation", 0.0) or 0.0))
    if not storeys:
        storeys = [{"id": "Ground", "elevation": 0.0}, {"id": "FL1", "elevation": 0.5}, {"id": "FL2", "elevation": 3.5}]

    # Map real storey elevations to clean diagram Y coordinates
    y_levels: Dict[str, float] = {}
    for idx, st in enumerate(storeys):
        y_levels[str(st.get("id"))] = idx * 2.8 * u

    w_total = 26.5 * u
    y_top = max(y_levels.values()) + 2.2 * u

    hdr = ctx.msp.add_text(
        "ไดอะแกรมแนวดิ่งท่อน้ำดีและท่อระบาย (WATER SUPPLY & DRAINAGE RISER DIAGRAM)  [NTS]",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.38 * u},
    )
    hdr.set_placement((w_total * 0.5, y_top + 0.5 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    # Storey datum lines
    for st in storeys:
        sid = str(st.get("id"))
        sy = y_levels[sid]
        elev = float(st.get("elevation", 0.0) or 0.0)
        ctx.msp.add_line((0.0, sy), (w_total, sy), dxfattribs={"layer": l_diag, "linetype": "DASHED"})
        t = ctx.msp.add_text(f"{sid} ({elev:+.2f}m)", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.22 * u})
        t.set_placement((-0.25 * u, sy), align=TextEntityAlignment.MIDDLE_RIGHT)

    # Count real fixtures per storey
    proxies = [p for p in (ctx.resolved.get("proxies", []) or []) if isinstance(p, dict)]
    san_by_st: Dict[str, List[str]] = defaultdict(list)
    for p in proxies:
        if p.get("class") == "IfcSanitaryTerminal":
            san_by_st[str(p.get("storey", "FL1"))].append(str(p.get("tag", "")))

    # --- LEFT SIDE: COLD WATER SUPPLY RISER ---
    x_cw = 6.2 * u
    t_cw_hdr = ctx.msp.add_text("1. ระบบท่อน้ำดี (COLD WATER RISER)", dxfattribs={"layer": l_sup, "style": ctx.ts_name, "height": 0.26 * u})
    t_cw_hdr.set_placement((x_cw - 1.2 * u, y_top - 0.5 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    y_gnd = y_levels.get(str(storeys[0]["id"]), 0.0)
    y_main = y_gnd - 0.85 * u
    pipes_all = [p for p in (ctx.resolved.get("pipes", []) or []) if isinstance(p, dict)]

    # Dynamic pipe materials pulled straight from .debim IR (auto-updates if user edits PVC/PE/PPR/RCP)
    mat_wtr_main = _pipe_mat_label(pipes_all, lambda p: str(p.get("tag", "")).upper().startswith("WTR-MAIN"), "PVC")
    mat_cw = _pipe_mat_label(pipes_all, lambda p: str(p.get("system_type", "")).upper() == "COLD_WATER" and str(p.get("tag", "")).upper().startswith("PIPE-"), "PVC")
    mat_soil = _pipe_mat_label(pipes_all, lambda p: str(p.get("system_type", "")).upper() == "SOIL", "PVC")
    mat_waste = _pipe_mat_label(pipes_all, lambda p: str(p.get("system_type", "")).upper() == "WASTE", "PVC")
    mat_vent = _pipe_mat_label(pipes_all, lambda p: str(p.get("system_type", "")).upper() == "VENT", mat_soil or "PVC")
    mat_pub = _pipe_mat_label(pipes_all, lambda p: str(p.get("tag", "")).upper().startswith("DRAIN-PUB"), "RCP")
    mat_rw_ds = _pipe_mat_label(pipes_all, lambda p: str(p.get("tag", "")).upper().startswith("RW-DS-"), "PVC")
    mat_rw_drn = _pipe_mat_label(pipes_all, lambda p: str(p.get("tag", "")).upper().startswith("RW-DRAIN-"), "RCP")

    # 1. Public Water Main -> 2. Valve (V) -> 3. Water Meter (WM) -> 4. Supply Entry -> 5. Water Tank -> 6. Pump -> Riser
    ctx.msp.add_line((0.2 * u, y_main), (1.3 * u, y_main), dxfattribs={"layer": l_sup})
    t_wm = ctx.msp.add_mtext(f"ท่อน้ำประปาสาธารณะ\\PWTR-MAIN {mat_wtr_main} Ø100", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.16 * u, "width": 2.6 * u})
    t_wm.set_location((0.2 * u, y_main - 0.22 * u), attachment_point=1)

    # 2. Isolation Valve (bow-tie symbol)
    vx = 1.55 * u
    vs = 0.22 * u
    ctx.msp.add_lwpolyline([(vx - vs, y_main - vs * 0.7), (vx - vs, y_main + vs * 0.7), (vx, y_main)], close=True, dxfattribs={"layer": l_sup})
    ctx.msp.add_lwpolyline([(vx + vs, y_main - vs * 0.7), (vx + vs, y_main + vs * 0.7), (vx, y_main)], close=True, dxfattribs={"layer": l_sup})
    ctx.msp.add_text("วาล์ว (V)", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
        (vx, y_main + 0.30 * u), align=TextEntityAlignment.BOTTOM_CENTER
    )

    # Line Valve -> Meter
    ctx.msp.add_line((vx + vs, y_main), (2.45 * u, y_main), dxfattribs={"layer": l_sup})

    # 3. Water Meter (circle M)
    mx = 2.75 * u
    mr = 0.28 * u
    ctx.msp.add_circle((mx, y_main), mr, dxfattribs={"layer": l_sup})
    ctx.msp.add_text("M", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.20 * u}).set_placement(
        (mx, y_main), align=TextEntityAlignment.MIDDLE_CENTER
    )
    ctx.msp.add_text("มิเตอร์ (WM)", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
        (mx, y_main + 0.38 * u), align=TextEntityAlignment.BOTTOM_CENTER
    )

    # 4. Supply pipe entering building -> Tank
    ctx.msp.add_line((mx + mr, y_main), (4.55 * u, y_main), dxfattribs={"layer": l_sup})
    ctx.msp.add_text(f"ท่อน้ำดีเข้าอาคาร {mat_cw} Ø25", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
        (3.80 * u, y_main - 0.24 * u), align=TextEntityAlignment.TOP_CENTER
    )
    ctx.msp.add_line((4.55 * u, y_main), (4.55 * u, y_gnd + 1.2 * u), dxfattribs={"layer": l_sup})

    # Detect real tank / septic capacities and pump spec from IR
    wt_cap = "1,000L"
    sat_cap = ""
    pump_spec = "AUTO PUMP"
    for p in proxies:
        tu = str(p.get("tag", "")).upper()
        pname = str(p.get("name", ""))
        if "TANK" in tu and "WATER" in tu:
            mc = re.search(r"(\d[\d,]*)\s*L", tu + " " + pname, re.IGNORECASE)
            if mc:
                wt_cap = f"{mc.group(1)}L"
        elif "SEPTIC" in tu or "-SAT" in tu:
            mc = re.search(r"(\d[\d,]*)\s*L", tu + " " + pname, re.IGNORECASE)
            if mc:
                sat_cap = f"{mc.group(1)}L"
        elif tu.startswith("PUMP-"):
            mw = re.search(r"(\d+)\s*W", pname, re.IGNORECASE)
            is_auto = "AUTO" in tu or "AUTO" in pname.upper()
            parts = ["PUMP"]
            if is_auto:
                parts.append("AUTO")
            if mw:
                parts.append(f"{mw.group(1)}W")
            pump_spec = " ".join(parts)

    # 5. Water Tank box
    _draw_box(ctx, 4.55 * u, y_gnd + 0.1 * u, 5.55 * u, y_gnd + 1.4 * u, l_sup, tag="WATER-TANK")
    tt = ctx.msp.add_mtext(f"TANK\\P{wt_cap}", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.18 * u, "width": 1.0 * u})
    tt.set_location((5.05 * u, y_gnd + 0.75 * u), attachment_point=5)

    # 6. Pump circle + brief spec pulled from .debim IR
    ctx.msp.add_line((5.55 * u, y_gnd + 0.4 * u), (x_cw - 0.22 * u, y_gnd + 0.4 * u), dxfattribs={"layer": l_sup})
    ctx.msp.add_circle((x_cw, y_gnd + 0.4 * u), 0.22 * u, dxfattribs={"layer": l_sup})
    tp = ctx.msp.add_text("P", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.20 * u})
    tp.set_placement((x_cw, y_gnd + 0.4 * u), align=TextEntityAlignment.MIDDLE_CENTER)
    ctx.msp.add_text(pump_spec, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
        (x_cw + 0.34 * u, y_gnd + 0.4 * u), align=TextEntityAlignment.MIDDLE_LEFT
    )

    # Vertical CW riser up to highest floor with sanitary fixtures
    cw_storeys = [s for s in storeys if san_by_st.get(str(s["id"]))]
    y_cw_top = max((y_levels[str(s["id"])] for s in cw_storeys), default=y_gnd + 3.0 * u) + 1.1 * u
    ctx.msp.add_line((x_cw, y_gnd + 0.62 * u), (x_cw, y_cw_top), dxfattribs={"layer": l_sup})

    for st in cw_storeys:
        sid = str(st["id"])
        sy = y_levels[sid] + 1.1 * u
        tags = san_by_st[sid]
        labels = sorted(set("SINK" if "SINK" in t.upper() else t.split("-")[-1] for t in tags if t.split("-")[-1] not in ("FD",)))
        ctx.msp.add_line((x_cw, sy), (x_cw + 1.8 * u, sy), dxfattribs={"layer": l_sup})
        tf = ctx.msp.add_text(
            f"CW {mat_cw} Ø20 → {', '.join(labels[:5])}",
            dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u},
        )
        tf.set_placement((x_cw + 1.95 * u, sy), align=TextEntityAlignment.MIDDLE_LEFT)

    # --- RIGHT SIDE: SOIL, WASTE & VENT RISER ---
    x_soil = 14.0 * u
    x_waste = 15.6 * u
    x_vent = 17.2 * u
    t_dr_hdr = ctx.msp.add_text("2. ระบบท่อโสโครก/น้ำทิ้ง/อากาศ (DRAINAGE)", dxfattribs={"layer": l_drn, "style": ctx.ts_name, "height": 0.25 * u})
    t_dr_hdr.set_placement((x_soil + 1.0 * u, y_top - 0.5 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    y_dr_top = max((y_levels[str(s["id"])] for s in cw_storeys), default=y_gnd + 3.0 * u) + 1.2 * u
    ctx.msp.add_line((x_soil, y_gnd - 0.7 * u), (x_soil, y_dr_top), dxfattribs={"layer": l_drn})
    ctx.msp.add_line((x_waste, y_gnd - 0.7 * u), (x_waste, y_dr_top), dxfattribs={"layer": l_drn})
    ctx.msp.add_line((x_vent, y_gnd + 0.8 * u), (x_vent, y_top - 1.1 * u), dxfattribs={"layer": l_vnt})

    ctx.msp.add_text(f"S-{mat_soil} Ø100", dxfattribs={"layer": l_drn, "style": ctx.ts_name, "height": 0.17 * u, "insert": (x_soil - 0.50 * u, y_dr_top + 0.12 * u)})
    ctx.msp.add_text(f"W-{mat_waste} Ø75", dxfattribs={"layer": l_drn, "style": ctx.ts_name, "height": 0.17 * u, "insert": (x_waste - 0.45 * u, y_dr_top + 0.12 * u)})
    ctx.msp.add_text(f"V-{mat_vent} Ø50 (ทะลุหลังคา)", dxfattribs={"layer": l_vnt, "style": ctx.ts_name, "height": 0.17 * u, "insert": (x_vent - 0.45 * u, y_top - 1.0 * u)})

    for st in cw_storeys:
        sid = str(st["id"])
        sy = y_levels[sid] + 0.6 * u
        tags = san_by_st[sid]
        has_wc = any("WC" in t.upper() for t in tags)
        w_items = sorted(set("SINK" if "SINK" in t.upper() else t.split("-")[-1] for t in tags if any(k in t.upper() for k in ("BASIN", "SHOWER", "SINK", "FD"))))
        if has_wc:
            ctx.msp.add_line((x_soil - 1.6 * u, sy + 0.25 * u), (x_soil, sy + 0.25 * u), dxfattribs={"layer": l_drn})
            ctx.msp.add_text("WC", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.18 * u}).set_placement(
                (x_soil - 1.7 * u, sy + 0.25 * u), align=TextEntityAlignment.MIDDLE_RIGHT
            )
            ctx.msp.add_line((x_soil, sy + 0.5 * u), (x_vent, sy + 0.5 * u), dxfattribs={"layer": l_vnt})
        if w_items:
            ctx.msp.add_line((x_waste - 1.6 * u, sy - 0.15 * u), (x_waste, sy - 0.15 * u), dxfattribs={"layer": l_drn})
            ctx.msp.add_text(", ".join(w_items[:4]), dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.16 * u}).set_placement(
                (x_waste - 1.7 * u, sy - 0.15 * u), align=TextEntityAlignment.MIDDLE_RIGHT
            )

    # Septic Tank (SAT) & Manhole (MH-01) -> Public Drain
    sat_lbl = f"SAT {sat_cap}" if sat_cap else "SAT (ถังบำบัด)"
    _draw_box(ctx, x_soil - 1.1 * u, y_gnd - 1.6 * u, x_soil + 1.1 * u, y_gnd - 0.7 * u, l_drn, tag="SAT")
    ctx.msp.add_text(sat_lbl, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.17 * u}).set_placement(
        (x_soil, y_gnd - 1.15 * u), align=TextEntityAlignment.MIDDLE_CENTER
    )
    _draw_box(ctx, x_waste + 0.3 * u, y_gnd - 1.6 * u, x_waste + 1.7 * u, y_gnd - 0.7 * u, l_drn, tag="MH-01")
    ctx.msp.add_text("MH-01", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.18 * u}).set_placement(
        (x_waste + 1.0 * u, y_gnd - 1.15 * u), align=TextEntityAlignment.MIDDLE_CENTER
    )
    ctx.msp.add_line((x_soil + 1.1 * u, y_gnd - 1.15 * u), (x_waste + 0.3 * u, y_gnd - 1.15 * u), dxfattribs={"layer": l_drn})
    ctx.msp.add_line((x_waste, y_gnd - 0.7 * u), (x_waste + 0.3 * u, y_gnd - 0.9 * u), dxfattribs={"layer": l_drn})
    ctx.msp.add_line((x_waste + 1.7 * u, y_gnd - 1.15 * u), (x_waste + 3.0 * u, y_gnd - 1.15 * u), dxfattribs={"layer": l_drn})
    ctx.msp.add_mtext(f"ท่อระบายสาธารณะ\\PDRAIN {mat_pub} Ø600", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.18 * u, "width": 2.8 * u}).set_location(
        (x_waste + 3.15 * u, y_gnd - 1.15 * u), attachment_point=4
    )

    # --- 3. RAINWATER / STORM DRAINAGE RISER (GUTTER -> DS -> RW-MH -> MH-01) ---
    x_rw = 23.6 * u
    y_roof = y_levels.get(str(storeys[-1]["id"]), max(y_levels.values()))
    t_rw_hdr = ctx.msp.add_text("3. ระบบระบายน้ำฝน (STORM)", dxfattribs={"layer": l_stm, "style": ctx.ts_name, "height": 0.25 * u})
    t_rw_hdr.set_placement((x_rw, y_top - 0.5 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    ds_count = sum(1 for p in pipes_all if str(p.get("tag", "")).upper().startswith("RW-DS-") and str(p.get("tag", "")).upper().endswith("-VERT"))
    mh_rw_count = sum(1 for p in proxies if str(p.get("tag", "")).upper().startswith("RW-MH-"))

    # Roof Gutter box
    _draw_box(ctx, x_rw - 1.3 * u, y_roof + 0.15 * u, x_rw + 1.3 * u, y_roof + 0.85 * u, l_stm, tag="GUTTER-ROOF")
    ctx.msp.add_mtext("รางน้ำฝนหลังคา\\PGUTTER Ø400", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.16 * u, "width": 2.4 * u}).set_location(
        (x_rw, y_roof + 0.50 * u), attachment_point=5
    )

    # Vertical Downspout pipe -> Catch Basins (RW-MH)
    y_rw_mh = y_gnd - 1.15 * u
    ctx.msp.add_line((x_rw, y_roof + 0.15 * u), (x_rw, y_rw_mh + 0.45 * u), dxfattribs={"layer": l_stm})
    ds_lbl = f"ท่อลงน้ำฝน\\PRW-DS {mat_rw_ds} Ø75 ({ds_count} เส้น)" if ds_count else f"ท่อลงน้ำฝน\\PRW-DS {mat_rw_ds} Ø75"
    ctx.msp.add_mtext(ds_lbl, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.16 * u, "width": 2.4 * u}).set_location(
        (x_rw + 0.22 * u, (y_roof + y_gnd) * 0.52), attachment_point=4
    )

    # RW Catch Basin box (RW-MH)
    _draw_box(ctx, x_rw - 0.9 * u, y_rw_mh - 0.45 * u, x_rw + 0.9 * u, y_rw_mh + 0.45 * u, l_stm, tag="RW-MH")
    ctx.msp.add_line((x_rw - 0.9 * u, y_rw_mh - 0.45 * u), (x_rw + 0.9 * u, y_rw_mh + 0.45 * u), dxfattribs={"layer": l_stm})
    ctx.msp.add_line((x_rw - 0.9 * u, y_rw_mh + 0.45 * u), (x_rw + 0.9 * u, y_rw_mh - 0.45 * u), dxfattribs={"layer": l_stm})
    mh_lbl = f"บ่อพักน้ำฝน\\PRW-MH ({mh_rw_count} บ่อ)" if mh_rw_count else "บ่อพักน้ำฝน\\PRW-MH"
    ctx.msp.add_mtext(mh_lbl, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.15 * u, "width": 2.4 * u}).set_location(
        (x_rw, y_rw_mh - 0.60 * u), attachment_point=2
    )

    # Underground storm pipe RW-MH -> MH-01 (passing cleanly below DRAIN Ø600 label)
    ctx.msp.add_line((x_rw - 0.9 * u, y_rw_mh), (x_rw - 1.3 * u, y_rw_mh), dxfattribs={"layer": l_stm})
    ctx.msp.add_line((x_rw - 1.3 * u, y_rw_mh), (x_rw - 1.3 * u, y_gnd - 2.05 * u), dxfattribs={"layer": l_stm})
    ctx.msp.add_line((x_rw - 1.3 * u, y_gnd - 2.05 * u), (x_waste + 1.0 * u, y_gnd - 2.05 * u), dxfattribs={"layer": l_stm})
    ctx.msp.add_line((x_waste + 1.0 * u, y_gnd - 2.05 * u), (x_waste + 1.0 * u, y_gnd - 1.6 * u), dxfattribs={"layer": l_stm})
    ctx.msp.add_text(f"ท่อระบายน้ำฝน {mat_rw_drn} Ø300 → เข้าบ่อพัก MH-01", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
        ((x_waste + 1.0 * u + x_rw - 1.3 * u) * 0.5, y_gnd - 2.22 * u), align=TextEntityAlignment.TOP_CENTER
    )


def _pair_ac_units(ctx: DxfRenderContext) -> List[Dict[str, Any]]:
    proxies = [p for p in (ctx.resolved.get("proxies", []) or []) if isinstance(p, dict)]
    pipes = [p for p in (ctx.resolved.get("pipes", []) or []) if isinstance(p, dict)]
    ac_units = [p for p in proxies if p.get("class") == "IfcUnitaryEquipment"]
    by_stem: Dict[str, Dict[str, Any]] = {}
    for p in ac_units:
        tag = str(p.get("tag", ""))
        stem = re.sub(r"-(IN|OUT)$", "", tag, flags=re.IGNORECASE)
        rec = by_stem.setdefault(stem, {"stem": stem, "in": None, "out": None, "ref": None, "cond": None})
        if tag.upper().endswith("-OUT"):
            rec["out"] = p
        else:
            rec["in"] = p

    for pipe in pipes:
        ptag = str(pipe.get("tag", "")).upper()
        sys_t = str(pipe.get("system_type", "")).upper()
        for stem, rec in by_stem.items():
            key = stem.upper().replace("AC-", "")
            if key in ptag:
                if sys_t == "REFRIGERANT":
                    rec["ref"] = pipe
                elif sys_t == "CONDENSATE":
                    rec["cond"] = pipe

    return [by_stem[k] for k in sorted(by_stem)]


def draw_ac_equipment_schedule(ctx: DxfRenderContext) -> None:
    """Render AC-601: Air-Conditioning Equipment Schedule Table."""
    u = ctx.unit_scale
    l_eq = _ensure_layer(ctx, ctx.layer_map.get("hvac", "AC-EQUIP"), color=6, lw=25)
    l_txt = _ensure_layer(ctx, ctx.layer_map.get("ac_text", "AC-ANNO-TEXT"), color=2, lw=18)

    pairs = _pair_ac_units(ctx)
    col_widths = [3.0, 1.5, 2.7, 3.6, 3.6, 2.0, 2.0]
    headers = ["TAG / ROOM", "STOREY", "CAPACITY", "FCU (WxDxH m)", "CDU (WxDxH m)", "REF PIPE", "DRAIN PIPE"]
    total_w = sum(col_widths) * u
    row_h = 0.85 * u
    y_top = (len(pairs) + 3) * row_h

    hdr = ctx.msp.add_text(
        "ตารางรายการเครื่องปรับอากาศ (AC EQUIPMENT SCHEDULE)  [NTS]",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.36 * u},
    )
    hdr.set_placement((total_w * 0.5, y_top + 0.45 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    # Outer table + header row
    y0 = y_top - (len(pairs) + 2) * row_h
    _draw_box(ctx, 0.0, y0, total_w, y_top, l_eq)

    x_cur = 0.0
    for cw, htxt in zip(col_widths, headers):
        w_u = cw * u
        if x_cur > 0:
            ctx.msp.add_line((x_cur, y0), (x_cur, y_top), dxfattribs={"layer": l_eq})
        t = ctx.msp.add_text(htxt, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.20 * u})
        t.set_placement((x_cur + w_u * 0.5, y_top - row_h * 0.5), align=TextEntityAlignment.MIDDLE_CENTER)
        x_cur += w_u

    ctx.msp.add_line((0.0, y_top - row_h), (total_w, y_top - row_h), dxfattribs={"layer": l_eq})

    total_btu = 0
    for r_idx, rec in enumerate(pairs):
        ry_mid = y_top - (r_idx + 1.5) * row_h
        ry_bot = y_top - (r_idx + 2) * row_h
        in_u = rec["in"] or {}
        out_u = rec["out"] or {}
        btu = _parse_btu(str(in_u.get("name", out_u.get("name", ""))))
        total_btu += btu
        fcu_dim = f"{in_u.get('width', '-')}x{in_u.get('depth', '-')}x{in_u.get('height', '-')}" if in_u else "-"
        cdu_dim = f"{out_u.get('width', '-')}x{out_u.get('depth', '-')}x{out_u.get('height', '-')}" if out_u else "-"
        ref_dn = f"Ø{int(round(float(rec['ref'].get('nominal_diameter', 0.013)) * 1000))}mm" if rec["ref"] else "-"
        cnd_dn = f"Ø{int(round(float(rec['cond'].get('nominal_diameter', 0.02)) * 1000))}mm" if rec["cond"] else "-"

        vals = [
            rec["stem"],
            str(in_u.get("storey", out_u.get("storey", "-"))),
            f"{btu:,} BTU/hr",
            fcu_dim,
            cdu_dim,
            ref_dn,
            cnd_dn,
        ]
        x_cur = 0.0
        for cw, val in zip(col_widths, vals):
            w_u = cw * u
            t = ctx.msp.add_text(val, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.19 * u})
            t.set_placement((x_cur + w_u * 0.5, ry_mid), align=TextEntityAlignment.MIDDLE_CENTER)
            x_cur += w_u
        ctx.msp.add_line((0.0, ry_bot), (total_w, ry_bot), dxfattribs={"layer": l_eq})

    # Summary row
    tons = total_btu / 12000.0
    summary = f"รวมทั้งหมด (TOTAL): {len(pairs)} ชุด (FCU {len(pairs)} / CDU {len(pairs)})  |  ความเย็นรวม {total_btu:,} BTU/hr ({tons:.2f} TR)"
    ts = ctx.msp.add_text(summary, dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.21 * u})
    ts.set_placement((0.30 * u, y0 + row_h * 0.5), align=TextEntityAlignment.MIDDLE_LEFT)


def draw_ac_riser_diagram(ctx: DxfRenderContext) -> None:
    """Render AC-602: HVAC Refrigerant & Condensate Schematic / Riser Diagram."""
    u = ctx.unit_scale
    l_eq = _ensure_layer(ctx, ctx.layer_map.get("hvac", "AC-EQUIP"), color=6, lw=25)
    l_ref = _ensure_layer(ctx, ctx.layer_map.get("ac_pipe", "AC-PIPE"), color=5, lw=25)
    l_cnd = _ensure_layer(ctx, ctx.layer_map.get("ac_drain", "AC-COND"), color=4, ltype="DASHED", lw=20)
    l_txt = _ensure_layer(ctx, ctx.layer_map.get("ac_text", "AC-ANNO-TEXT"), color=2, lw=18)
    l_diag = _ensure_layer(ctx, ctx.layer_map.get("ac_diag", "AC-DIAG"), color=7, lw=15)

    pairs = _pair_ac_units(ctx)
    storeys = sorted(ctx.resolved.get("storeys", []) or [], key=lambda s: float(s.get("elevation", 0.0) or 0.0))
    if not storeys:
        storeys = [{"id": "FL1", "elevation": 0.5}, {"id": "FL2", "elevation": 3.5}]

    col_w = 3.8 * u
    total_w = max(12.0 * u, len(pairs) * col_w + 1.0 * u)
    y_levels = {str(s["id"]): idx * 2.8 * u for idx, s in enumerate(storeys)}
    y_top = max(y_levels.values()) + 2.4 * u

    hdr = ctx.msp.add_text(
        "ผังระบบท่อน้ำยาและท่อน้ำทิ้งแอร์ (AC REFRIGERANT & DRAIN RISER)  [NTS]",
        dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.36 * u},
    )
    hdr.set_placement((total_w * 0.5, y_top + 0.35 * u), align=TextEntityAlignment.BOTTOM_CENTER)

    for st in storeys:
        sid = str(st["id"])
        sy = y_levels[sid]
        elev = float(st.get("elevation", 0.0) or 0.0)
        ctx.msp.add_line((0.0, sy), (total_w, sy), dxfattribs={"layer": l_diag, "linetype": "DASHED"})
        ctx.msp.add_text(f"{sid} ({elev:+.2f}m)", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.21 * u}).set_placement(
            (-0.25 * u, sy), align=TextEntityAlignment.MIDDLE_RIGHT
        )

    for i, rec in enumerate(pairs):
        cx = (i + 0.5) * col_w + 0.5 * u
        in_u = rec["in"] or {}
        st = str(in_u.get("storey", "FL1"))
        btu = _parse_btu(str(in_u.get("name", "")))
        y_fcu = y_levels.get(st, 0.0) + 1.8 * u
        y_cdu = y_levels.get(st, 0.0) + 0.55 * u

        # Indoor FCU box
        _draw_box(ctx, cx - 1.15 * u, y_fcu - 0.32 * u, cx + 1.15 * u, y_fcu + 0.32 * u, l_eq, tag=str(in_u.get("tag", rec["stem"])))
        ctx.msp.add_mtext(f"FCU {btu // 1000}k BTU\\P{rec['stem']}", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "char_height": 0.16 * u, "width": 2.2 * u}).set_location(
            (cx, y_fcu), attachment_point=5
        )

        # Outdoor CDU box
        _draw_box(ctx, cx - 0.95 * u, y_cdu - 0.32 * u, cx + 0.95 * u, y_cdu + 0.32 * u, l_eq, tag=f"{rec['stem']}-OUT")
        ctx.msp.add_circle((cx - 0.45 * u, y_cdu), 0.20 * u, dxfattribs={"layer": l_eq})
        ctx.msp.add_text("CDU", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.19 * u}).set_placement(
            (cx + 0.25 * u, y_cdu), align=TextEntityAlignment.MIDDLE_CENTER
        )

        # REF pipe (solid blue)
        ref_dn = int(round(float(rec["ref"].get("nominal_diameter", 0.013)) * 1000)) if rec["ref"] else 13
        ctx.msp.add_line((cx - 0.35 * u, y_fcu - 0.32 * u), (cx - 0.35 * u, y_cdu + 0.32 * u), dxfattribs={"layer": l_ref})
        ctx.msp.add_text(f"REF Ø{ref_dn}", dxfattribs={"layer": l_txt, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
            (cx - 0.45 * u, (y_fcu + y_cdu) * 0.5), align=TextEntityAlignment.MIDDLE_RIGHT
        )

        # CONDENSATE drain pipe (dashed cyan)
        cnd_dn = int(round(float(rec["cond"].get("nominal_diameter", 0.02)) * 1000)) if rec["cond"] else 20
        ctx.msp.add_line((cx + 0.65 * u, y_fcu - 0.32 * u), (cx + 0.65 * u, y_cdu - 0.55 * u), dxfattribs={"layer": l_cnd})
        ctx.msp.add_text(f"CD Ø{cnd_dn}", dxfattribs={"layer": l_cnd, "style": ctx.ts_name, "height": 0.15 * u}).set_placement(
            (cx + 0.78 * u, (y_fcu + y_cdu) * 0.5), align=TextEntityAlignment.MIDDLE_LEFT
        )
