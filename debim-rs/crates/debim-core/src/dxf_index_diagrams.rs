//! Pure-Rust Native DXF R2010 (`AC1024`) Renderers for Index & Diagram/Schedule Sheets:
//! - `A-001`, `S-001`, `E-001`, `SN-001`, `AC-001`: Cover & Drawing Index Sheets
//! - `E-601`: Electrical Single-Line Diagram (SLD)
//! - `E-602`: Electrical Panel Load Schedule
//! - `SN-601`: Sanitary & Plumbing Riser Diagram
//! - `AC-601`: AC Equipment Schedule Table
//! - `AC-602`: HVAC Refrigerant & Condensate Riser Diagram

use super::*;
use crate::spatial::ResolvedProxy;

// ===========================================================================
// DRAWING INDEX SHEETS (A-001, S-001, E-001, SN-001, AC-001)
// ===========================================================================

struct SheetIndexRow {
    disc: &'static str,
    sheet_no: &'static str,
    title_th: &'static str,
    title_en: &'static str,
    scale: &'static str,
    status: &'static str,
}

const ALL_42_SHEETS: &[SheetIndexRow] = &[
    // A (15)
    SheetIndexRow { disc: "A", sheet_no: "A-001", title_th: "สารบัญแบบสถาปัตยกรรมและแบบรวม", title_en: "MASTER DRAWING INDEX", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-101", title_th: "แปลนพื้นชั้น 1", title_en: "FLOOR PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-102", title_th: "แปลนพื้นชั้น 2", title_en: "FLOOR PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-110", title_th: "แปลนหลังคาและทางระบายน้ำฝน", title_en: "ROOF PLAN", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-121", title_th: "แปลนฝ้าเพดานชั้น 1", title_en: "REFLECTED CEILING PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-122", title_th: "แปลนฝ้าเพดานชั้น 2", title_en: "REFLECTED CEILING PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-201", title_th: "รูปด้านหน้า (ทิศใต้)", title_en: "SOUTH / FRONT ELEVATION", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-202", title_th: "รูปด้านหลัง (ทิศเหนือ)", title_en: "NORTH / REAR ELEVATION", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-203", title_th: "รูปด้านซ้าย (ทิศตะวันตก)", title_en: "WEST / LEFT ELEVATION", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-204", title_th: "รูปด้านขวา (ทิศตะวันออก)", title_en: "EAST / RIGHT ELEVATION", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-301", title_th: "รูปตัด A-A", title_en: "SECTION A-A", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-302", title_th: "รูปตัด B-B", title_en: "SECTION B-B", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-401", title_th: "แบบขยายห้องน้ำ", title_en: "ENLARGED BATHROOM DETAILS", scale: "1:25", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-402", title_th: "แบบขยายบันได", title_en: "ENLARGED STAIR DETAILS", scale: "1:25", status: "IFC" },
    SheetIndexRow { disc: "A", sheet_no: "A-601", title_th: "แบบขยายและตารางประตู-หน้าต่าง", title_en: "DOOR & WINDOW SCHEDULE", scale: "1:25", status: "IFC" },
    // S (9)
    SheetIndexRow { disc: "S", sheet_no: "S-001", title_th: "สารบัญแบบวิศวกรรมโครงสร้าง", title_en: "STRUCTURAL DRAWING INDEX", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-101", title_th: "แปลนฐานรากและเสาเข็ม", title_en: "FOUNDATION & PILE PLAN", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-102", title_th: "แปลนโครงสร้างพื้นชั้น 1", title_en: "STRUCTURAL FRAMING FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-103", title_th: "แปลนโครงสร้างพื้นชั้น 2", title_en: "STRUCTURAL FRAMING FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-110", title_th: "แปลนโครงสร้างหลังคา", title_en: "ROOF FRAMING PLAN", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-501", title_th: "แบบขยายฐานรากและเสาเข็ม", title_en: "FOOTING & PILE CAP DETAILS", scale: "1:20", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-502", title_th: "แบบขยายหน้าตัดเสา", title_en: "COLUMN DETAILS & SCHEDULE", scale: "1:20", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-503", title_th: "แบบขยายหน้าตัดคาน", title_en: "BEAM DETAILS & SCHEDULE", scale: "1:20", status: "IFC" },
    SheetIndexRow { disc: "S", sheet_no: "S-505", title_th: "แบบขยายโครงสร้างบันได ค.ส.ล.", title_en: "STRUCTURAL STAIR DETAILS", scale: "1:25", status: "IFC" },
    // E (7)
    SheetIndexRow { disc: "E", sheet_no: "E-001", title_th: "สารบัญแบบระบบไฟฟ้า", title_en: "ELECTRICAL DRAWING INDEX", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-101", title_th: "แปลนไฟฟ้าแสงสว่างชั้น 1", title_en: "LIGHTING PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-102", title_th: "แปลนไฟฟ้าแสงสว่างชั้น 2", title_en: "LIGHTING PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-111", title_th: "แปลนไฟฟ้ากำลังและเต้ารับชั้น 1", title_en: "POWER & RECEPTACLE PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-112", title_th: "แปลนไฟฟ้ากำลังและเต้ารับชั้น 2", title_en: "POWER & RECEPTACLE PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-601", title_th: "ผังเส้นเดียวไฟฟ้า", title_en: "SINGLE-LINE DIAGRAM", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "E", sheet_no: "E-602", title_th: "ตารางโหลดตู้ไฟฟ้า", title_en: "PANEL LOAD SCHEDULE", scale: "NTS", status: "IFC" },
    // SN (6)
    SheetIndexRow { disc: "SN", sheet_no: "SN-001", title_th: "สารบัญแบบระบบสุขาภิบาล", title_en: "SANITARY DRAWING INDEX", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "SN", sheet_no: "SN-111", title_th: "แปลนระบบท่อน้ำดีชั้น 1", title_en: "WATER SUPPLY PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "SN", sheet_no: "SN-112", title_th: "แปลนระบบท่อน้ำดีชั้น 2", title_en: "WATER SUPPLY PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "SN", sheet_no: "SN-121", title_th: "แปลนระบบท่อระบายน้ำและโสโครกชั้น 1", title_en: "DRAINAGE & SEWER PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "SN", sheet_no: "SN-122", title_th: "แปลนระบบท่อระบายน้ำและโสโครกชั้น 2", title_en: "DRAINAGE & SEWER PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "SN", sheet_no: "SN-601", title_th: "ไดอะแกรมแนวดิ่งระบบสุขาภิบาล", title_en: "PLUMBING RISER DIAGRAM", scale: "NTS", status: "IFC" },
    // AC (5)
    SheetIndexRow { disc: "AC", sheet_no: "AC-001", title_th: "สารบัญแบบระบบปรับอากาศ", title_en: "HVAC DRAWING INDEX", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "AC", sheet_no: "AC-101", title_th: "แปลนระบบปรับอากาศชั้น 1", title_en: "HVAC PLAN FL.1", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "AC", sheet_no: "AC-102", title_th: "แปลนระบบปรับอากาศชั้น 2", title_en: "HVAC PLAN FL.2", scale: "1:100", status: "IFC" },
    SheetIndexRow { disc: "AC", sheet_no: "AC-601", title_th: "ตารางรายการเครื่องปรับอากาศ", title_en: "AC EQUIPMENT SCHEDULE", scale: "NTS", status: "IFC" },
    SheetIndexRow { disc: "AC", sheet_no: "AC-602", title_th: "ไดอะแกรมระบบท่อน้ำยาและน้ำทิ้งแอร์", title_en: "HVAC SCHEMATIC / RISER DIAGRAM", scale: "NTS", status: "IFC" },
];

fn disc_labels(disc: &str) -> (&'static str, &'static str, &'static str) {
    match disc {
        "S" => ("วิศวกรรมโครงสร้าง", "STRUCTURAL", "S-ANNO-TEXT"),
        "E" => ("ระบบไฟฟ้า", "ELECTRICAL", "E-ANNO-TEXT"),
        "SN" => ("ระบบสุขาภิบาล", "SANITARY", "SN-ANNO-TEXT"),
        "AC" => ("ระบบปรับอากาศ", "HVAC", "AC-ANNO-TEXT"),
        _ => ("สถาปัตยกรรม", "ARCHITECTURAL", "A-ANNO-TEXT"),
    }
}

/// Compiles `A-001`, `S-001`, `E-001`, `SN-001`, or `AC-001` Cover & Drawing Index sheets.
pub fn compile_drawing_index_to_dxf(
    _resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let disc = su.split('-').next().unwrap_or("A");
    let (disc_th, disc_en, txt_layer) = disc_labels(disc);
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: su.clone(), ..DxfSheetStats::default() };

    let h_title = 420.0 * anno_scale;
    let h_sub = 224.0 * anno_scale;
    let h_hdr = 220.0 * anno_scale;
    let h_row = 185.0 * anno_scale;
    let row_h = (0.58 * u).max(h_row * 2.5);
    let hdr_h = (0.75 * u).max(h_hdr * 2.8);

    let col_ws = [2.2 * u, 9.2 * u, 7.6 * u, 2.2 * u, 2.2 * u];
    let total_w: f64 = col_ws.iter().sum();
    let mut col_xs = vec![0.0_f64];
    for cw in &col_ws {
        col_xs.push(col_xs.last().copied().unwrap_or(0.0) + cw);
    }

    let title_text = if disc == "A" {
        "สารบัญแบบรวม (MASTER DRAWING INDEX)".to_string()
    } else {
        format!("สารบัญแบบ{} ({} DRAWING INDEX)", disc_th, disc_en)
    };
    write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, total_w * 0.5, 1.2 * u, h_title, &title_text);
    write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, total_w * 0.5, 0.45 * u, h_sub,
        &format!("SHEET {}  |  SCALE: NTS  |  DEBIM v2.3.0 PURE-RUST COMPILER", su));

    let headers = ["เลขแผ่น", "ชื่อแบบ (ภาษาไทย)", "DRAWING TITLE (ENGLISH)", "สเกล", "สถานะ"];
    let y_bot = -hdr_h;
    write_lwpolyline(&mut entities, &mut hgen, owner, "G-ANNO-TTLB", &rect_pts_2d(0.0, y_bot, total_w, 0.0), true);
    for (i, lbl) in headers.iter().enumerate() {
        if i > 0 {
            write_line(&mut entities, &mut hgen, owner, "G-ANNO-TTLB", col_xs[i], y_bot, col_xs[i], 0.0);
        }
        write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, 0.5 * (col_xs[i] + col_xs[i + 1]), 0.5 * y_bot, h_hdr, lbl);
    }

    let disc_order: &[&str] = if disc == "A" { &["A", "S", "E", "SN", "AC"] } else { &[disc] };
    let mut y_cur = y_bot;
    let mut total_count = 0usize;

    for &d_key in disc_order {
        let rows: Vec<&SheetIndexRow> = ALL_42_SHEETS.iter().filter(|r| r.disc == d_key).collect();
        if rows.is_empty() { continue; }
        let (d_th, d_en, _) = disc_labels(d_key);
        let yn = y_cur - row_h;
        write_lwpolyline(&mut entities, &mut hgen, owner, "G-ANNO-TTLB", &rect_pts_2d(0.0, yn, total_w, y_cur), true);
        write_text_aligned(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, 0.35 * u, 0.5 * (y_cur + yn), h_row * 1.05,
            &format!("{}  —  {} ({}) [{} แผ่น]", d_key, d_th, d_en, rows.len()), 0, 2);
        y_cur = yn;

        for row in rows {
            total_count += 1;
            let yn = y_cur - row_h;
            write_lwpolyline(&mut entities, &mut hgen, owner, "G-ANNO-TTLB", &rect_pts_2d(0.0, yn, total_w, y_cur), true);
            for &cxl in &col_xs[1..col_xs.len() - 1] {
                write_line(&mut entities, &mut hgen, owner, "G-ANNO-TTLB", cxl, yn, cxl, y_cur);
            }
            let yc = 0.5 * (y_cur + yn);
            write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, 0.5 * (col_xs[0] + col_xs[1]), yc, h_row, row.sheet_no);
            write_text_aligned(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, col_xs[1] + 0.25 * u, yc, h_row, row.title_th, 0, 2);
            write_text_aligned(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, col_xs[2] + 0.25 * u, yc, h_row, row.title_en, 0, 2);
            write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, 0.5 * (col_xs[3] + col_xs[4]), yc, h_row, row.scale);
            write_text_centered(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, 0.5 * (col_xs[4] + col_xs[5]), yc, h_row, row.status);
            y_cur = yn;
        }
    }

    write_text_aligned(&mut entities, &mut hgen, owner, txt_layer, &opts.text_style_name, total_w, y_cur - 0.55 * u, h_hdr,
        &format!("รวมทั้งหมด {} แผ่น (TOTAL SHEETS: {})", total_count, total_count), 2, 3);

    bbox.include(0.0, y_cur - 1.0 * u);
    bbox.include(total_w, 1.8 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    let title_th = if disc == "A" { "สารบัญแบบรวม".to_string() } else { format!("สารบัญแบบ{}", disc_th) };
    let title_en = if disc == "A" { "MASTER DRAWING INDEX".to_string() } else { format!("{} DRAWING INDEX", disc_en) };
    Ok(DxfSheetOutput {
        sheet_id: su,
        title_th,
        title_en,
        dxf_content,
        stats,
    })
}

// ===========================================================================
// ELECTRICAL DIAGRAMS (E-601 SLD & E-602 PANEL LOAD SCHEDULE)
// ===========================================================================

struct ElecCircuit {
    id: String,
    desc: String,
    va: f64,
    cb_amp: i32,
    wire: &'static str,
}

fn collect_elec_circuits(resolved: &ResolvedManifest) -> (String, Vec<ElecCircuit>) {
    let db_tag = resolved
        .proxies
        .iter()
        .find(|p| p.class == "IfcDistributionBoard" || p.tag.to_ascii_uppercase().contains("DB-"))
        .map(|p| p.tag.clone())
        .unwrap_or_else(|| "DB-FL1-MAIN".to_string());

    let n_light = resolved.proxies.iter().filter(|p| p.class == "IfcLightFixture").count();
    let n_out = resolved.proxies.iter().filter(|p| p.class == "IfcOutlet").count();
    let ac_units: Vec<&ResolvedProxy> = resolved.proxies.iter().filter(|p| p.class == "IfcUnitaryEquipment" && !p.tag.to_ascii_uppercase().contains("OUT") && !p.tag.to_ascii_uppercase().contains("CDU")).collect();

    let mut circuits = Vec::new();
    let l1_cnt = (n_light / 2).max(1);
    let l2_cnt = n_light.saturating_sub(l1_cnt).max(1);
    circuits.push(ElecCircuit { id: "C1".into(), desc: format!("แสงสว่างชั้น 1 ({} จุด)", l1_cnt), va: l1_cnt as f64 * 100.0, cb_amp: 16, wire: "THW 2x1.5+G1.5" });
    circuits.push(ElecCircuit { id: "C2".into(), desc: format!("แสงสว่างชั้น 2 ({} จุด)", l2_cnt), va: l2_cnt as f64 * 100.0, cb_amp: 16, wire: "THW 2x1.5+G1.5" });

    let o1_cnt = (n_out / 2).max(1);
    let o2_cnt = n_out.saturating_sub(o1_cnt).max(1);
    circuits.push(ElecCircuit { id: "C3".into(), desc: format!("เต้ารับชั้น 1 ({} จุด)", o1_cnt), va: o1_cnt as f64 * 180.0, cb_amp: 20, wire: "THW 2x2.5+G2.5" });
    circuits.push(ElecCircuit { id: "C4".into(), desc: format!("เต้ารับชั้น 2 ({} จุด)", o2_cnt), va: o2_cnt as f64 * 180.0, cb_amp: 20, wire: "THW 2x2.5+G2.5" });

    for (i, ac) in ac_units.iter().enumerate() {
        circuits.push(ElecCircuit {
            id: format!("C{}", 5 + i),
            desc: format!("แอร์ {}", ac.tag),
            va: 1800.0,
            cb_amp: 20,
            wire: "THW 2x4.0+G2.5",
        });
    }
    circuits.push(ElecCircuit { id: format!("C{}", 5 + ac_units.len()), desc: "เครื่องทำน้ำอุ่น/ปั๊มน้ำ".into(), va: 3500.0, cb_amp: 32, wire: "THW 2x6.0+G4.0" });
    circuits.push(ElecCircuit { id: "SP1".into(), desc: "สำรอง (SPARE)".into(), va: 0.0, cb_amp: 20, wire: "-" });

    (db_tag, circuits)
}

/// Compiles `E-601` (Single-Line Diagram).
pub fn compile_electrical_sld_to_dxf(resolved: &ResolvedManifest, opts: &DxfOptions) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: "E-601".to_string(), ..DxfSheetStats::default() };

    let (db_tag, circuits) = collect_elec_circuits(resolved);
    let total_va: f64 = circuits.iter().map(|c| c.va).sum();
    let design_amp = (total_va * 0.75 / 220.0).max(32.0);
    let main_cb = if design_amp <= 45.0 { 50 } else if design_amp <= 58.0 { 63 } else { 80 };

    let col_w = 2.05 * u;
    let total_w = (14.0 * u).max(circuits.len() as f64 * col_w);
    let cx_main = total_w * 0.5;
    let bus_y = 6.2 * u;

    write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, cx_main, 11.4 * u, 0.42 * u,
        &format!("ผังเส้นเดียวไฟฟ้า (SINGLE-LINE DIAGRAM) — {}  [NTS]", db_tag));
    write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, cx_main, 10.4 * u, 0.24 * u,
        "PEA / MEA 230V, 1Ph, 2W, 50Hz");

    let mtr_y = 8.9 * u;
    let cb_y = 7.5 * u;
    write_line(&mut entities, &mut hgen, owner, "E-POWER", cx_main, 10.2 * u, cx_main, mtr_y + 0.45 * u);
    write_circle(&mut entities, &mut hgen, owner, "E-DIAG", cx_main, mtr_y, 0.45 * u);
    write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, cx_main, mtr_y, 0.24 * u, "kWh");
    write_text_aligned(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, cx_main + 0.65 * u, mtr_y, 0.20 * u,
        "มิเตอร์ 15(45)A  |  เมน THW 2x16+G10 sq.mm (PVC Ø32mm)", 0, 2);

    write_line(&mut entities, &mut hgen, owner, "E-POWER", cx_main, mtr_y - 0.45 * u, cx_main, cb_y + 0.40 * u);
    write_lwpolyline(&mut entities, &mut hgen, owner, "E-POWER", &rect_pts_2d(cx_main - 0.40 * u, cb_y - 0.40 * u, cx_main + 0.40 * u, cb_y + 0.40 * u), true);
    write_line(&mut entities, &mut hgen, owner, "E-POWER", cx_main - 0.25 * u, cb_y - 0.25 * u, cx_main + 0.25 * u, cb_y + 0.25 * u);
    write_text_aligned(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, cx_main + 0.60 * u, cb_y, 0.22 * u,
        &format!("MAIN CB 2P {}A (10kA)", main_cb), 0, 2);

    write_line(&mut entities, &mut hgen, owner, "E-POWER", cx_main, cb_y - 0.40 * u, cx_main, bus_y);
    // Double copper busbar
    write_line(&mut entities, &mut hgen, owner, "E-POWER", 0.0, bus_y, total_w, bus_y);
    write_line(&mut entities, &mut hgen, owner, "E-POWER", 0.0, bus_y - 0.08 * u, total_w, bus_y - 0.08 * u);
    write_text_aligned(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, 0.0, bus_y + 0.14 * u, 0.20 * u,
        &format!("CU BUSBAR 1Ph+N+G  |  TOTAL LOAD: {:.0} VA", total_va), 0, 1);

    for (i, c) in circuits.iter().enumerate() {
        let bx = (i as f64 + 0.5) * col_w;
        write_line(&mut entities, &mut hgen, owner, "E-DIAG", bx, bus_y - 0.08 * u, bx, 4.9 * u);
        // Branch CB box
        write_lwpolyline(&mut entities, &mut hgen, owner, "E-DIAG", &rect_pts_2d(bx - 0.22 * u, 4.46 * u, bx + 0.22 * u, 4.9 * u), true);
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, bx, 4.68 * u, 0.14 * u, &format!("{}A", c.cb_amp));
        write_line(&mut entities, &mut hgen, owner, "E-DIAG", bx, 4.46 * u, bx, 3.0 * u);
        // Arrow
        write_lwpolyline(&mut entities, &mut hgen, owner, "E-DIAG", &[(bx - 0.12 * u, 3.25 * u), (bx, 3.0 * u), (bx + 0.12 * u, 3.25 * u)], false);
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, bx, 2.55 * u, 0.19 * u, &c.id);
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, bx, 2.15 * u, 0.13 * u, &c.desc);
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, bx, 1.80 * u, 0.13 * u, &format!("{:.0} VA", c.va));
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, bx, 1.45 * u, 0.11 * u, c.wire);
    }

    bbox.include(0.0, 1.0 * u);
    bbox.include(total_w, 12.0 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "E-601".to_string(), title_th: "ผังเส้นเดียวไฟฟ้า".to_string(), title_en: "SINGLE-LINE DIAGRAM".to_string(), dxf_content, stats }
}

/// Compiles `E-602` (Panel Load Schedule).
pub fn compile_electrical_load_schedule_to_dxf(resolved: &ResolvedManifest, opts: &DxfOptions) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: "E-602".to_string(), ..DxfSheetStats::default() };

    let (db_tag, circuits) = collect_elec_circuits(resolved);
    let col_ws = [1.4 * u, 5.2 * u, 2.2 * u, 2.0 * u, 2.2 * u, 3.8 * u];
    let headers = ["CKT", "CIRCUIT DESCRIPTION (รายการวงจร)", "LOAD (VA)", "CURRENT (A)", "BREAKER (AF/AT)", "WIRE / CONDUIT"];
    let total_w: f64 = col_ws.iter().sum();
    let row_h = 0.72 * u;
    let y_top = (circuits.len() + 2) as f64 * row_h;
    let y0 = 0.0;

    write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, total_w * 0.5, y_top + 0.45 * u, 0.36 * u,
        &format!("ตารางโหลดตู้ไฟฟ้า (PANEL LOAD SCHEDULE) — {}  [NTS]", db_tag));

    write_lwpolyline(&mut entities, &mut hgen, owner, "E-DIAG", &rect_pts_2d(0.0, y0, total_w, y_top), true);
    let mut x_cur = 0.0;
    for (cw, htxt) in col_ws.iter().zip(headers.iter()) {
        if x_cur > 0.0 {
            write_line(&mut entities, &mut hgen, owner, "E-DIAG", x_cur, y0, x_cur, y_top);
        }
        write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, x_cur + cw * 0.5, y_top - row_h * 0.5, 0.19 * u, htxt);
        x_cur += cw;
    }
    write_line(&mut entities, &mut hgen, owner, "E-DIAG", 0.0, y_top - row_h, total_w, y_top - row_h);

    let mut total_va = 0.0_f64;
    for (i, c) in circuits.iter().enumerate() {
        total_va += c.va;
        let ry_mid = y_top - (i as f64 + 1.5) * row_h;
        let ry_bot = y_top - (i as f64 + 2.0) * row_h;
        let amp = c.va / 220.0;
        let vals = [c.id.clone(), c.desc.clone(), format!("{:.0}", c.va), format!("{:.1}", amp), format!("1P {}A", c.cb_amp), c.wire.to_string()];
        let mut xc = 0.0;
        for (cw, val) in col_ws.iter().zip(vals.iter()) {
            write_text_centered(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, xc + cw * 0.5, ry_mid, 0.18 * u, val);
            xc += cw;
        }
        write_line(&mut entities, &mut hgen, owner, "E-DIAG", 0.0, ry_bot, total_w, ry_bot);
    }

    write_text_aligned(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, 0.30 * u, row_h * 0.5, 0.21 * u,
        &format!("รวมโหลดติดตั้ง (CONNECTED LOAD): {:.0} VA  |  กระแสประมาณ {:.1} A (220V)  |  Demand (DF 0.75) = {:.0} VA",
            total_va, total_va / 220.0, total_va * 0.75), 0, 2);

    bbox.include(0.0, y0);
    bbox.include(total_w, y_top + 1.0 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "E-602".to_string(), title_th: "ตารางโหลดตู้ไฟฟ้า".to_string(), title_en: "PANEL LOAD SCHEDULE".to_string(), dxf_content, stats }
}

// ===========================================================================
// SANITARY RISER DIAGRAM (SN-601)
// ===========================================================================

/// Compiles `SN-601` (Plumbing & Sanitary Vertical Riser Diagram).
pub fn compile_sanitary_riser_to_dxf(resolved: &ResolvedManifest, opts: &DxfOptions) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: "SN-601".to_string(), ..DxfSheetStats::default() };

    let total_w = 18.0 * u;
    write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, total_w * 0.5, 11.4 * u, 0.40 * u,
        "ไดอะแกรมแนวดิ่งระบบสุขาภิบาล (PLUMBING RISER DIAGRAM)  [NTS]");

    // Storey datum lines
    let mut storeys: Vec<_> = resolved.storeys.iter().filter(|s| s.elevation >= -0.01).collect();
    storeys.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
    let mut y_levels: Vec<(String, f64)> = Vec::new();
    for (i, st) in storeys.iter().take(4).enumerate() {
        let yy = (1.5 + i as f64 * 2.6) * u;
        write_line_lt(&mut entities, &mut hgen, owner, "A-GRID", 0.0, yy, total_w, yy, "CENTER");
        write_text_aligned(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, 0.2 * u, yy + 0.14 * u, 0.20 * u,
            &format!("{} ({:+.2}m)", st.id, st.elevation), 0, 1);
        y_levels.push((st.id.clone(), yy));
    }
    let y_bot = y_levels.first().map(|p| p.1).unwrap_or(1.5 * u);
    let y_top = y_levels.last().map(|p| p.1).unwrap_or(9.3 * u);

    // 4 Vertical Riser Stacks: CW Supply, Soil (S), Waste (W), Vent (V)
    let stacks = [
        (4.0 * u, "SN-SUPPLY", "CONTINUOUS", "CW Ø25mm\n(น้ำดี)"),
        (8.0 * u, "SN-DRAIN", "DASHED", "S Ø100mm\n(โสโครก)"),
        (12.0 * u, "SN-DRAIN", "DASHED", "W Ø50-75mm\n(น้ำทิ้ง)"),
        (15.5 * u, "SN-VENT", "DASHED", "V Ø50mm\n(อากาศ)"),
    ];
    for (sx, lyr, lt, lbl) in stacks {
        if lt == "CONTINUOUS" {
            write_line(&mut entities, &mut hgen, owner, lyr, sx, y_bot - 0.8 * u, sx, y_top + 0.9 * u);
        } else {
            write_line_lt(&mut entities, &mut hgen, owner, lyr, sx, y_bot - 0.8 * u, sx, y_top + 0.9 * u, lt);
        }
        write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, sx, y_top + 1.3 * u, 0.18 * u, lbl.lines().next().unwrap_or(""));
        for (_, yy) in &y_levels {
            write_line(&mut entities, &mut hgen, owner, lyr, sx, *yy + 0.45 * u, sx + 1.3 * u, *yy + 0.45 * u);
            write_circle(&mut entities, &mut hgen, owner, lyr, sx + 1.3 * u, *yy + 0.45 * u, 0.10 * u);
        }
    }

    // Bottom tanks: Water Tank + Pump -> CW; Septic Tank -> S/W -> MH
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-SUPPLY", &rect_pts_2d(2.0 * u, y_bot - 1.5 * u, 3.6 * u, y_bot - 0.3 * u), true);
    write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, 2.8 * u, y_bot - 0.9 * u, 0.16 * u, "TANK 1500L");
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-DRAIN", &rect_pts_2d(7.0 * u, y_bot - 1.6 * u, 9.2 * u, y_bot - 0.4 * u), true);
    write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, 8.1 * u, y_bot - 1.0 * u, 0.16 * u, "SAT 1600L");
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-DRAIN", &rect_pts_2d(11.4 * u, y_bot - 1.4 * u, 12.6 * u, y_bot - 0.5 * u), true);
    write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, 12.0 * u, y_bot - 0.95 * u, 0.16 * u, "MH -> PUBLIC");

    bbox.include(0.0, y_bot - 2.0 * u);
    bbox.include(total_w, y_top + 1.8 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "SN-601".to_string(), title_th: "ไดอะแกรมแนวดิ่งระบบสุขาภิบาล".to_string(), title_en: "PLUMBING RISER DIAGRAM".to_string(), dxf_content, stats }
}

// ===========================================================================
// HVAC SCHEDULE & RISER (AC-601 & AC-602)
// ===========================================================================

fn pair_ac_units(resolved: &ResolvedManifest) -> Vec<(String, String, Option<&ResolvedProxy>, Option<&ResolvedProxy>)> {
    let mut stems: BTreeMap<String, (String, Option<&ResolvedProxy>, Option<&ResolvedProxy>)> = BTreeMap::new();
    for p in resolved.proxies.iter().filter(|p| p.class == "IfcUnitaryEquipment") {
        let tu = p.tag.to_ascii_uppercase();
        let is_out = tu.contains("OUT") || tu.contains("CDU");
        let stem = p.tag
            .trim_end_matches("-OUT").trim_end_matches("-IN")
            .trim_end_matches("-CDU").trim_end_matches("-FCU")
            .to_string();
        let entry = stems.entry(stem).or_insert_with(|| (p.storey.clone(), None, None));
        if is_out { entry.2 = Some(p); } else { entry.1 = Some(p); }
    }
    stems.into_iter().map(|(s, (st, i, o))| (s, st, i, o)).collect()
}

/// Compiles `AC-601` (AC Equipment Schedule Table).
pub fn compile_ac_equipment_schedule_to_dxf(resolved: &ResolvedManifest, opts: &DxfOptions) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: "AC-601".to_string(), ..DxfSheetStats::default() };

    let pairs = pair_ac_units(resolved);
    let col_ws = [3.0 * u, 1.5 * u, 2.7 * u, 3.6 * u, 3.6 * u, 2.0 * u, 2.0 * u];
    let headers = ["TAG / ROOM", "STOREY", "CAPACITY", "FCU (WxDxH m)", "CDU (WxDxH m)", "REF PIPE", "DRAIN PIPE"];
    let total_w: f64 = col_ws.iter().sum();
    let row_h = 0.85 * u;
    let y_top = (pairs.len() + 3) as f64 * row_h;

    write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, total_w * 0.5, y_top + 0.45 * u, 0.36 * u,
        "ตารางรายการเครื่องปรับอากาศ (AC EQUIPMENT SCHEDULE)  [NTS]");

    let y0 = y_top - (pairs.len() + 2) as f64 * row_h;
    write_lwpolyline(&mut entities, &mut hgen, owner, "AC-EQUIP", &rect_pts_2d(0.0, y0, total_w, y_top), true);
    let mut xc = 0.0;
    for (cw, htxt) in col_ws.iter().zip(headers.iter()) {
        if xc > 0.0 {
            write_line(&mut entities, &mut hgen, owner, "AC-EQUIP", xc, y0, xc, y_top);
        }
        write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, xc + cw * 0.5, y_top - row_h * 0.5, 0.20 * u, htxt);
        xc += cw;
    }
    write_line(&mut entities, &mut hgen, owner, "AC-EQUIP", 0.0, y_top - row_h, total_w, y_top - row_h);

    let mut total_btu = 0i32;
    for (i, (stem, st, in_u, out_u)) in pairs.iter().enumerate() {
        let ry_mid = y_top - (i as f64 + 1.5) * row_h;
        let ry_bot = y_top - (i as f64 + 2.0) * row_h;
        let btu = if stem.contains("LIV") || stem.contains("BED1") { 18000 } else { 12000 };
        total_btu += btu;
        let fcu_dim = in_u.map(|p| format!("{:.2}x{:.2}x{:.2}", p.width, p.depth, p.height)).unwrap_or_else(|| "-".into());
        let cdu_dim = out_u.map(|p| format!("{:.2}x{:.2}x{:.2}", p.width, p.depth, p.height)).unwrap_or_else(|| "-".into());
        let vals = [stem.clone(), st.clone(), format!("{} BTU/hr", btu), fcu_dim, cdu_dim, "Ø13mm".into(), "Ø20mm".into()];
        let mut xc = 0.0;
        for (cw, val) in col_ws.iter().zip(vals.iter()) {
            write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, xc + cw * 0.5, ry_mid, 0.19 * u, val);
            xc += cw;
        }
        write_line(&mut entities, &mut hgen, owner, "AC-EQUIP", 0.0, ry_bot, total_w, ry_bot);
    }

    let tons = total_btu as f64 / 12000.0;
    write_text_aligned(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, 0.30 * u, y0 + row_h * 0.5, 0.21 * u,
        &format!("รวมทั้งหมด (TOTAL): {} ชุด  |  ความเย็นรวม {} BTU/hr ({:.2} TR)", pairs.len(), total_btu, tons), 0, 2);

    bbox.include(0.0, y0);
    bbox.include(total_w, y_top + 1.0 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "AC-601".to_string(), title_th: "ตารางรายการเครื่องปรับอากาศ".to_string(), title_en: "AC EQUIPMENT SCHEDULE".to_string(), dxf_content, stats }
}

/// Compiles `AC-602` (HVAC Refrigerant & Condensate Riser Diagram).
pub fn compile_ac_riser_diagram_to_dxf(resolved: &ResolvedManifest, opts: &DxfOptions) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let stats = DxfSheetStats { sheet_id: "AC-602".to_string(), ..DxfSheetStats::default() };

    let pairs = pair_ac_units(resolved);
    let col_w = 3.6 * u;
    let total_w = (12.0 * u).max(pairs.len() as f64 * col_w);
    write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, total_w * 0.5, 7.2 * u, 0.36 * u,
        "ไดอะแกรมระบบท่อน้ำยาและน้ำทิ้งแอร์ (HVAC SCHEMATIC / RISER)  [NTS]");

    for (i, (stem, st, _, _)) in pairs.iter().enumerate() {
        let cx = (i as f64 + 0.5) * col_w;
        // FCU (Indoor)
        write_lwpolyline(&mut entities, &mut hgen, owner, "AC-EQUIP", &rect_pts_2d(cx - 1.1 * u, 4.6 * u, cx + 1.1 * u, 5.5 * u), true);
        write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx, 5.05 * u, 0.17 * u, &format!("FCU ({})", st));
        write_text_centered(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx, 5.75 * u, 0.18 * u, stem);
        // CDU (Outdoor)
        write_lwpolyline(&mut entities, &mut hgen, owner, "AC-EQUIP", &rect_pts_2d(cx - 1.0 * u, 1.4 * u, cx + 1.0 * u, 2.5 * u), true);
        write_circle(&mut entities, &mut hgen, owner, "AC-EQUIP", cx - 0.3 * u, 1.95 * u, 0.38 * u);
        write_text_aligned(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx + 0.25 * u, 1.95 * u, 0.16 * u, "CDU", 0, 2);
        // Refrigerant line (solid) + Condensate drain (dashed)
        write_line(&mut entities, &mut hgen, owner, "AC-PIPE", cx - 0.35 * u, 4.6 * u, cx - 0.35 * u, 2.5 * u);
        write_text_aligned(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx - 0.45 * u, 3.55 * u, 0.13 * u, "REF", 2, 2);
        write_line_lt(&mut entities, &mut hgen, owner, "AC-COND", cx + 0.45 * u, 4.6 * u, cx + 0.45 * u, 1.1 * u, "DASHED");
        write_text_aligned(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx + 0.55 * u, 3.55 * u, 0.13 * u, "CD Ø20", 0, 2);
    }

    bbox.include(0.0, 0.8 * u);
    bbox.include(total_w, 7.8 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "AC-602".to_string(), title_th: "ไดอะแกรมระบบท่อน้ำยาและน้ำทิ้งแอร์".to_string(), title_en: "HVAC SCHEMATIC / RISER DIAGRAM".to_string(), dxf_content, stats }
}
