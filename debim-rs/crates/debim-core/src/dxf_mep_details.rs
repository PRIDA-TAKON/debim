//! Pure-Rust Native DXF R2010 (`AC1024`) Renderers for Details & MEP Sheets:
//! - `A-401`: Enlarged Bathroom Plan (1:25) + 4 Interior Elevations + Fixture Schedule
//! - `A-402`: Enlarged Architectural Stair Plan (1:25) + Section A-A
//! - `S-505`: Structural RC Stair Section & Rebar Details
//! - `E-101` / `E-102`: Electrical Lighting Plans
//! - `E-111` / `E-112`: Electrical Power & Receptacle Plans
//! - `SN-111` / `SN-112`: Sanitary Cold Water Supply Plans
//! - `SN-121` / `SN-122`: Sanitary Soil, Waste, Vent & Storm Drainage Plans
//! - `AC-101` / `AC-102`: Air Conditioning / HVAC Plans

use super::*;
use crate::spatial::{ResolvedPipeSegment, ResolvedProxy};

// ===========================================================================
// SHARED HELPERS FOR DETAIL SHEETS
// ===========================================================================

fn pick_target_storey_id(resolved: &ResolvedManifest, is_f2: bool) -> (String, f64, String) {
    let mut sorted = resolved.storeys.clone();
    sorted.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
    let non_gnd: Vec<_> = sorted
        .iter()
        .filter(|s| {
            let l = s.id.to_ascii_lowercase();
            !matches!(l.as_str(), "ground" | "gnd" | "subgrade" | "foundation" | "l0" | "s0")
        })
        .collect();
    let target = if is_f2 {
        non_gnd.get(1).or_else(|| non_gnd.first()).copied().unwrap_or(&sorted[0])
    } else {
        non_gnd.first().copied().unwrap_or(&sorted[0])
    };
    let first_id = non_gnd.first().map(|s| s.id.clone()).unwrap_or_else(|| target.id.clone());
    let h = if target.height > 0.0 { target.height } else { 3.0 };
    (target.id.clone(), h, first_id)
}

fn is_ground_sub_storey(storey: &str, first_floor_id: &str) -> bool {
    if storey == first_floor_id {
        return false;
    }
    let l = storey.to_ascii_lowercase();
    matches!(l.as_str(), "ground" | "gnd" | "subgrade" | "foundation" | "l0" | "s0")
}

fn write_badge_circle(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    cx: f64,
    cy: f64,
    label: &str,
    text_h: f64,
    r: f64,
) {
    let pts: Vec<Point2> = (0..12)
        .map(|k| {
            let a = (k as f64 * 30.0).to_radians();
            (cx + r * a.cos(), cy + r * a.sin())
        })
        .collect();
    write_wipeout(entities, hgen, owner, layer, &pts);
    write_circle(entities, hgen, owner, layer, cx, cy, r);
    write_text_centered(entities, hgen, owner, layer, style, cx, cy, text_h, label);
}

fn write_wall_finish_triangle(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    cx: f64,
    cy: f64,
    code: &str,
    sz: f64,
) {
    let pts = [(cx, cy + sz), (cx - sz * 0.9, cy - sz * 0.7), (cx + sz * 0.9, cy - sz * 0.7)];
    write_lwpolyline(entities, hgen, owner, layer, &pts, true);
    write_text_centered(entities, hgen, owner, layer, style, cx, cy - sz * 0.12, sz * 0.85, code);
}

// ===========================================================================
// A-401: ENLARGED BATHROOM DETAILS (1:25)
// ===========================================================================

struct BathSpec {
    _tag: String,
    name: String,
    width: f64,
    depth: f64,
    ceil_h: f64,
    drop_m: f64,
    floor_tile_m: f64,
    wall_tile_w_m: f64,
    wall_tile_h_m: f64,
    wall_tile_top_m: f64,
}

fn extract_bathroom(resolved: &ResolvedManifest) -> BathSpec {
    let best = resolved.spaces.iter().find(|s| {
        let low = format!("{} {}", s.name, s.tag).to_ascii_lowercase();
        low.contains("bath") || low.contains("wc") || low.contains("toilet") || low.contains("ห้องน้ำ")
    });
    let (tag, name, w, d) = if let Some(sp) = best {
        let xs: Vec<f64> = sp.boundary.iter().map(|p| p[0]).collect();
        let ys: Vec<f64> = sp.boundary.iter().map(|p| p[1]).collect();
        let w = if xs.len() >= 2 {
            let lo = xs.iter().copied().fold(f64::INFINITY, f64::min);
            let hi = xs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            (hi - lo).clamp(1.5, 4.5)
        } else {
            2.4
        };
        let d = if ys.len() >= 2 {
            let lo = ys.iter().copied().fold(f64::INFINITY, f64::min);
            let hi = ys.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            (hi - lo).clamp(1.5, 4.5)
        } else {
            2.0
        };
        (sp.tag.clone(), sp.name.clone(), w, d)
    } else {
        ("BATH-01".to_string(), "ห้องน้ำ".to_string(), 2.4, 2.0)
    };
    BathSpec {
        _tag: tag,
        name,
        width: w,
        depth: d,
        ceil_h: 2.40,
        drop_m: -0.05,
        floor_tile_m: 0.30,
        wall_tile_w_m: 0.30,
        wall_tile_h_m: 0.60,
        wall_tile_top_m: 2.20,
    }
}

/// Compiles `A-401` (Enlarged Bathroom Plan 1:25 + 4 Interior Elevations + Sanitary Fixture Schedule).
pub fn compile_bathroom_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let scale_den = if (opts.scale - 100.0).abs() < 1e-3 { 25.0 } else { opts.scale };
    let dim_anno = (scale_den / 100.0) * (u / 1000.0);
    let h_title = 3.8 * scale_den * (u / 1000.0);
    let h_sub = 2.4 * scale_den * (u / 1000.0);
    let h_txt = 1.75 * scale_den * (u / 1000.0);

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "A-401".to_string(), ..DxfSheetStats::default() };

    let bath = extract_bathroom(resolved);
    let w = bath.width * u;
    let d = bath.depth * u;
    let ch = bath.ceil_h * u;
    let wt = 0.12 * u;

    write_text_aligned(
        &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        0.0, w.max(d).max(ch) + 3.85 * u, h_title,
        &format!("แบบขยายห้องน้ำ (ENLARGED BATHROOM DETAILS — {})", bath.name),
        0, 1,
    );

    // --- 1. LEFT: ENLARGED BATHROOM PLAN (1:25) ---
    let px0 = 0.0;
    let py0 = 0.8 * u;
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-WALL", &rect_pts_2d(px0 - wt, py0 - wt, px0 + w + wt, py0 + d + wt), true);
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-WALL", &rect_pts_2d(px0, py0, px0 + w, py0 + d), true);

    // Floor tile grid (30x30cm)
    let ft = bath.floor_tile_m * u;
    let mut fx = px0 + ft;
    while fx < px0 + w - 0.04 * u {
        write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", fx, py0, fx, py0 + d);
        fx += ft;
    }
    let mut fy = py0 + ft;
    while fy < py0 + d - 0.04 * u {
        write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", px0, fy, px0 + w, fy);
        fy += ft;
    }
    // Starting tile dot
    write_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", px0 + 0.06 * u, py0 + 0.06 * u, 0.025 * u);

    // Door on bottom wall (Wall A)
    let door_w = (0.75 * u).min(w * 0.45);
    draw_opening_plan_symbol(
        &mut entities, &mut hgen, owner, "SWING",
        px0 + door_w * 0.5 + 0.18 * u, py0 - wt * 0.5, door_w, wt,
        "A-DOOR-WIND", "A-ELEV-FINE", true, 1.0, u, &mut stats.wipeouts,
    );

    // Sanitary fixtures: WC, Basin, Shower + Floor drain
    let wc_x = px0 + w - 0.34 * u;
    let wc_y = py0 + d * 0.44;
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(wc_x - 0.12 * u, wc_y - 0.18 * u, wc_x + 0.22 * u, wc_y + 0.18 * u), true);
    let bowl_pts: Vec<Point2> = (0..16).map(|i| {
        let a = (i as f64 / 16.0) * std::f64::consts::TAU;
        (wc_x - 0.18 * u + 0.20 * u * a.cos(), wc_y + 0.144 * u * a.sin())
    }).collect();
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &bowl_pts, true);
    let badge_r = 0.09 * u;
    write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, wc_x - 0.24 * u, wc_y + 0.26 * u, "WC", h_txt * 0.65, badge_r);

    let bs_x = px0 + 0.24 * u;
    let bs_y = py0 + d * 0.52;
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(px0, bs_y - 0.25 * u, bs_x + 0.18 * u, bs_y + 0.25 * u), true);
    write_circle(&mut entities, &mut hgen, owner, "SN-FIXT", bs_x - 0.02 * u, bs_y, 0.03 * u);
    write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, bs_x + 0.26 * u, bs_y + 0.22 * u, "LAV", h_txt * 0.62, badge_r);

    // Shower zone divider & floor drain
    let sh_y = py0 + d - (0.90 * u).min(d * 0.38);
    write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", px0, sh_y, px0 + w, sh_y, "DASHED");
    let fd_x = px0 + w * 0.5;
    let fd_y = 0.5 * (sh_y + py0 + d);
    write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(fd_x - 0.06 * u, fd_y - 0.06 * u, fd_x + 0.06 * u, fd_y + 0.06 * u), true);
    write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", fd_x - 0.06 * u, fd_y - 0.06 * u, fd_x + 0.06 * u, fd_y + 0.06 * u);
    write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", fd_x - 0.06 * u, fd_y + 0.06 * u, fd_x + 0.06 * u, fd_y - 0.06 * u);
    write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, fd_x + 0.22 * u, fd_y, "FD", h_txt * 0.65, badge_r);
    write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + 0.32 * u, sh_y + 0.30 * u, "SHW", h_txt * 0.58, badge_r);

    // Interior elevation key circle (A/B/C/D)
    let kx = px0 + w * 0.5;
    let ky = py0 + d * 0.30;
    let kr = 0.07 * u;
    write_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", kx, ky, kr);
    for (lbl, dx, dy) in [("A", 0.0, -1.0), ("B", 1.0, 0.0), ("C", 0.0, 1.0), ("D", -1.0, 0.0)] {
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, kx + dx * kr * 1.9, ky + dy * kr * 1.9, h_txt * 0.85, lbl);
    }

    let ft_cm = (bath.floor_tile_m * 100.0).round() as i32;
    let wt_w_cm = (bath.wall_tile_w_m * 100.0).round() as i32;
    let wt_h_cm = (bath.wall_tile_h_m * 100.0).round() as i32;
    write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + w * 0.5, py0 + d * 0.14, h_txt * 0.72,
        &format!("F3  FL {:.2}m  (กระเบื้อง {}x{}cm)", bath.drop_m, ft_cm, ft_cm));
    write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + w * 0.5, py0 + d * 0.07, h_txt * 0.68,
        &format!("ฝ้าเพดาน +{:.2}m (C2 กันชื้น)", bath.ceil_h));
    write_wall_finish_triangle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + w * 0.5, py0 + d - 0.22 * u, "3", 0.06 * u);

    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (px0, py0 - wt), (px0 + w, py0 - wt), (px0, py0 - 0.52 * u), false, dim_anno, opts.units, None);
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (px0 - wt, py0), (px0 - wt, py0 + d), (px0 - 0.52 * u, py0), true, dim_anno, opts.units, None);
    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        px0 + w * 0.5, py0 - 0.98 * u, h_sub, "แปลนขยายห้องน้ำ (1:25)", 1, 3);

    // --- 2. RIGHT (2x2 GRID): 4 INTERIOR ELEVATIONS (A, B, C, D) ---
    let elev_specs = [
        ("A", "รูปด้านใน A (ประตู / พัดลม)", w),
        ("B", "รูปด้านใน B (สุขภัณฑ์ WC)", d),
        ("C", "รูปด้านใน C (ฝักบัว / อาบน้ำ)", w),
        ("D", "รูปด้านใน D (อ่างล้างหน้า)", d),
    ];
    let ex_base = px0 + w + 1.55 * u;
    let col_step = w.max(d) + 1.25 * u;
    let row_step = ch + 1.15 * u;
    let max_x = ex_base + col_step * 2.0;
    let mut min_y = py0 - 1.3 * u;

    for (idx, (code, label, span)) in elev_specs.iter().enumerate() {
        let col = idx % 2;
        let row = idx / 2;
        let ox = ex_base + col as f64 * col_step;
        let oy = (1 - row) as f64 * row_step;
        min_y = min_y.min(oy - 0.65 * u);

        let tile_top = ch.min(bath.wall_tile_top_m * u);
        write_lwpolyline(&mut entities, &mut hgen, owner, "A-WALL", &rect_pts_2d(ox, oy, ox + span, oy + ch), true);
        let tw_step = bath.wall_tile_w_m * u;
        let th_step = bath.wall_tile_h_m * u;
        let mut tx = ox + tw_step;
        while tx < ox + span - 0.04 * u {
            write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", tx, oy, tx, oy + tile_top);
            tx += tw_step;
        }
        let mut ty = oy + th_step;
        while ty < oy + tile_top - 0.04 * u {
            write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", ox, ty, ox + span, ty);
            ty += th_step;
        }
        write_line(&mut entities, &mut hgen, owner, "A-WALL", ox, oy + tile_top, ox + span, oy + tile_top);
        write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", ox - 0.18 * u, oy + ch, ox + span + 0.18 * u, oy + ch, "DASHED");
        write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            ox + span * 0.5, oy + ch + 0.08 * u, h_txt * 0.66,
            &format!("ฝ้า +{:.2}m | กระเบื้องผนัง {}x{}cm ถึง +{:.2}m", bath.ceil_h, wt_h_cm, wt_w_cm, tile_top / u), 1, 1);
        write_wall_finish_triangle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, ox + span * 0.14, oy + tile_top - 0.24 * u, "3", 0.06 * u);

        match *code {
            "A" => {
                // Door + exhaust fan
                let dh = (2.0 * u).min(ch - 0.25 * u);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-DOOR-WIND", &rect_pts_2d(ox + 0.18 * u, oy, ox + 0.18 * u + door_w, oy + dh), true);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-DOOR-WIND", &rect_pts_2d(ox + 0.23 * u, oy, ox + 0.13 * u + door_w, oy + dh - 0.05 * u), true);
                write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", ox + 0.23 * u, oy, ox + 0.13 * u + door_w, oy + dh * 0.5, "DASHED");
                write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", ox + 0.23 * u, oy + dh - 0.05 * u, ox + 0.13 * u + door_w, oy + dh * 0.5, "DASHED");
                let fx = ox + span - 0.42 * u;
                let fy = oy + ch - 0.48 * u;
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-DOOR-WIND", &rect_pts_2d(fx - 0.15 * u, fy - 0.15 * u, fx + 0.15 * u, fy + 0.15 * u), true);
                write_circle(&mut entities, &mut hgen, owner, "A-ELEV-FINE", fx, fy, 0.11 * u);
                write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, fx, oy + ch - 0.80 * u, "EF", h_txt * 0.65, badge_r);
            }
            "B" => {
                // WC elevation
                let wx = ox + span * 0.48;
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(wx - 0.18 * u, oy + 0.42 * u, wx + 0.18 * u, oy + 0.78 * u), true);
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(wx - 0.14 * u, oy, wx + 0.14 * u, oy + 0.42 * u), true);
                write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, wx, oy + 1.00 * u, "WC", h_txt * 0.65, badge_r);
            }
            "C" => {
                // Shower + soap niche
                let sx = ox + span * 0.50;
                write_line(&mut entities, &mut hgen, owner, "SN-FIXT", sx, oy + 0.90 * u, sx, oy + 2.00 * u);
                write_line(&mut entities, &mut hgen, owner, "SN-FIXT", sx - 0.10 * u, oy + 1.98 * u, sx + 0.10 * u, oy + 1.98 * u);
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(sx - 0.08 * u, oy + 0.88 * u, sx + 0.08 * u, oy + 1.02 * u), true);
                write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, sx + 0.36 * u, oy + 1.80 * u, "SHW", h_txt * 0.58, badge_r);
                let nx = sx - 0.46 * u;
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-FINE", &rect_pts_2d(nx - 0.16 * u, oy + 1.00 * u, nx + 0.16 * u, oy + 1.28 * u), true);
            }
            _ => {
                // Basin + mirror
                let bx = ox + span * 0.52;
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(bx - 0.25 * u, oy + 0.68 * u, bx + 0.25 * u, oy + 0.84 * u), true);
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(bx - 0.06 * u, oy, bx + 0.06 * u, oy + 0.68 * u), true);
                write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, bx + 0.44 * u, oy + 0.85 * u, "LAV", h_txt * 0.62, badge_r);
                let mx = bx;
                let my = oy + 1.44 * u;
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-DOOR-WIND", &rect_pts_2d(mx - 0.32 * u, my - 0.40 * u, mx + 0.32 * u, my + 0.40 * u), true);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-FINE", &rect_pts_2d(mx - 0.29 * u, my - 0.37 * u, mx + 0.29 * u, my + 0.37 * u), true);
                write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", mx - 0.12 * u, my - 0.08 * u, mx + 0.08 * u, my + 0.14 * u);
                write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", mx - 0.06 * u, my - 0.12 * u, mx + 0.12 * u, my + 0.08 * u);
                write_badge_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, mx + 0.48 * u, my, "MR", h_txt * 0.62, badge_r);
            }
        }

        dim_counter += 1;
        emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (ox + span, oy), (ox + span, oy + ch), (ox + span + 0.30 * u, oy), true, dim_anno, opts.units, None);
        write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            ox + span * 0.5, oy - 0.28 * u, h_txt, &format!("{} (1:25)", label), 1, 3);
    }

    // --- 3. SANITARY FIXTURE SCHEDULE TABLE BELOW ---
    let sched_rows = [
        ("WC", "โถสุขภัณฑ์ชักโครก (Water Closet)", "Two-piece S-trap 305mm / COTTO", "1"),
        ("LAV", "อ่างล้างหน้าพร้อมก๊อก (Lavatory)", "Basin 500x420mm + P-trap / COTTO", "1"),
        ("SHW", "ชุดฝักบัวอาบน้ำ (Shower Set)", "Hand & Rain Shower + Mixer", "1"),
        ("FD", "ตะแกรงน้ำทิ้งกันกลิ่น (Floor Drain)", "SS304 120x120mm Ø50mm", "1"),
        ("MR", "กระจกเงาเจียรปลี (Mirror)", "Beveled Mirror 640x800mm", "1"),
        ("EF", "พัดลมดูดอากาศติดผนัง (Exhaust Fan)", "8\" 220V ABS / Panasonic", "1"),
    ];
    let tbl_y = min_y - 0.45 * u;
    let col_ws = [1.05 * u, 3.00 * u, 4.10 * u, 0.90 * u];
    let tbl_w: f64 = col_ws.iter().sum();
    let mut col_xs = vec![px0];
    for cw in &col_ws {
        col_xs.push(col_xs.last().copied().unwrap_or(0.0) + cw);
    }
    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        px0, tbl_y + 0.16 * u, h_sub * 0.92, "ตารางรายการสุขภัณฑ์และอุปกรณ์ (SANITARY FIXTURE SCHEDULE)", 0, 1);

    let row_h = (0.32 * u).max(h_txt * 2.2);
    let y_hdr_bot = tbl_y - row_h;
    let headers = ["ตัวย่อ", "รายการสุขภัณฑ์ / อุปกรณ์", "รุ่น / สเปก (MODEL / SPEC)", "จำนวน"];
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-WALL", &rect_pts_2d(px0, y_hdr_bot, px0 + tbl_w, tbl_y), true);
    for (i, lbl) in headers.iter().enumerate() {
        if i > 0 {
            write_line(&mut entities, &mut hgen, owner, "A-WALL", col_xs[i], y_hdr_bot, col_xs[i], tbl_y);
        }
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            0.5 * (col_xs[i] + col_xs[i + 1]), 0.5 * (tbl_y + y_hdr_bot), h_txt * 0.88, lbl);
    }
    let mut y_cur = y_hdr_bot;
    for (code_s, desc_s, model_s, qty_s) in &sched_rows {
        let yn = y_cur - row_h;
        write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-FINE", &rect_pts_2d(px0, yn, px0 + tbl_w, y_cur), true);
        for &cxl in &col_xs[1..col_xs.len() - 1] {
            write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", cxl, yn, cxl, y_cur);
        }
        let yc = 0.5 * (y_cur + yn);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, 0.5 * (col_xs[0] + col_xs[1]), yc, h_txt * 0.88, code_s);
        write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, col_xs[1] + 0.14 * u, yc, h_txt * 0.84, desc_s, 0, 2);
        write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, col_xs[2] + 0.14 * u, yc, h_txt * 0.82, model_s, 0, 2);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, 0.5 * (col_xs[3] + col_xs[4]), yc, h_txt * 0.88, qty_s);
        y_cur = yn;
    }

    stats.dimensions = dim_counter;
    stats.spaces = 1;
    bbox.include(px0 - 1.0 * u, y_cur - 0.4 * u);
    bbox.include(max_x.max(px0 + tbl_w), w.max(d).max(ch) + 4.4 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
    DxfSheetOutput {
        sheet_id: "A-401".to_string(),
        title_th: "แบบขยายห้องน้ำ".to_string(),
        title_en: "BATHROOM DETAILS".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// A-402 & S-505: STAIR ARCHITECTURAL & STRUCTURAL DETAILS
// ===========================================================================

struct StairSpec {
    tag: String,
    width: f64,
    tread_d: f64,
    riser_h: f64,
    landing_d: f64,
    waist_t: f64,
    railing_h: f64,
    n_risers: usize,
    n_f1: usize,
    n_f2: usize,
    rise_total: f64,
    split_landing: bool,
}

fn extract_stair_spec(resolved: &ResolvedManifest) -> StairSpec {
    if let Some(st) = resolved.stairs.first() {
        let n_risers = st.total_risers.max(6);
        let width = if st.width > 0.4 { st.width } else { 0.9 };
        let waist_t = if st.waist_thickness > 0.08 { st.waist_thickness } else { 0.15 };
        let rise_total = if st.height > 1.0 { st.height } else { 3.0 };
        let split = st.flights.len() >= 2;
        let (n_f1, n_f2, tread_d, riser_h) = if split {
            let f1 = &st.flights[0];
            let f2 = &st.flights[1];
            (
                f1.n_risers.max(3),
                f2.n_risers.max(3),
                if f1.tread > 0.15 { f1.tread } else { 0.25 },
                if f1.riser > 0.10 { f1.riser } else { rise_total / n_risers as f64 },
            )
        } else {
            let td = st.flights.first().map(|f| f.tread).filter(|&v| v > 0.15).unwrap_or(0.25);
            let rh = rise_total / n_risers as f64;
            (n_risers, 0, td, rh)
        };
        let railing_h = st.railing.as_ref().map(|r| r.height).filter(|&v| v > 0.5).unwrap_or(0.90);
        StairSpec {
            tag: st.tag.clone(),
            width,
            tread_d,
            riser_h,
            landing_d: 1.00,
            waist_t,
            railing_h,
            n_risers,
            n_f1,
            n_f2,
            rise_total,
            split_landing: split,
        }
    } else {
        StairSpec {
            tag: "ST-01".to_string(),
            width: 0.90,
            tread_d: 0.25,
            riser_h: 0.1875,
            landing_d: 1.00,
            waist_t: 0.15,
            railing_h: 0.90,
            n_risers: 16,
            n_f1: 8,
            n_f2: 8,
            rise_total: 3.00,
            split_landing: true,
        }
    }
}

fn draw_sawtooth_stair_section(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    x0: f64,
    z0: f64,
    x1: f64,
    z1: f64,
    n_risers: usize,
    waist_t: f64,
    layer: &str,
) {
    let n = n_risers.max(2);
    let dx = (x1 - x0) / n as f64;
    let dz = (z1 - z0) / n as f64;
    let len = (x1 - x0).hypot(z1 - z0).max(1e-6);
    let dir_sign = if x1 >= x0 { 1.0 } else { -1.0 };
    let (mut nx, mut nz) = (-(z1 - z0) / len, (x1 - x0) / len);
    if nz > 0.0 {
        nx = -nx;
        nz = -nz;
    }
    let mut pts: Vec<Point2> = Vec::with_capacity(n * 2 + 4);
    pts.push((x0, z0));
    for i in 0..n {
        let sx = x0 + i as f64 * dx;
        let sz = z0 + i as f64 * dz;
        pts.push((sx, sz + dz));
        if i < n - 1 {
            pts.push((sx + dx, sz + dz));
        } else {
            pts.push((x1, z1));
        }
    }
    pts.push((x1 + nx * waist_t, z1 + nz * waist_t));
    pts.push((x0 + nx * waist_t - dir_sign * 0.0, z0 + nz * waist_t));
    write_lwpolyline(entities, hgen, owner, layer, &pts, true);
}

#[allow(clippy::too_many_arguments)]
fn draw_detail_railing_elev(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    x0: f64,
    z0: f64,
    x1: f64,
    z1: f64,
    rail_h: f64,
    layer: &str,
    fine_layer: &str,
    u: f64,
) {
    // Top handrail double-line
    let mut dummy = 0usize;
    draw_double_line_strip(entities, hgen, owner, (x0, z0 + rail_h), (x1, z1 + rail_h), 0.04 * u, layer, false, &mut dummy);
    // Mid rail
    draw_double_line_strip(entities, hgen, owner, (x0, z0 + rail_h * 0.50), (x1, z1 + rail_h * 0.50), 0.02 * u, fine_layer, false, &mut dummy);
    // Posts & balusters
    let span = (x1 - x0).hypot(z1 - z0).max(1e-6);
    let n_bal = ((span / (0.18 * u)).round() as usize).max(2);
    for i in 0..=n_bal {
        let t = i as f64 / n_bal as f64;
        let bx = x0 + (x1 - x0) * t;
        let bz = z0 + (z1 - z0) * t;
        let lyr = if i == 0 || i == n_bal { layer } else { fine_layer };
        write_line(entities, hgen, owner, lyr, bx, bz, bx, bz + rail_h);
    }
}

/// Compiles `A-402` (Enlarged Architectural Stair Plan 1:25 & Section A-A).
pub fn compile_stair_arch_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let scale_den = if (opts.scale - 100.0).abs() < 1e-3 { 25.0 } else { opts.scale };
    let dim_anno = (scale_den / 100.0) * (u / 1000.0);
    let h_title = 3.8 * scale_den * (u / 1000.0);
    let h_sub = 2.4 * scale_den * (u / 1000.0);
    let h_txt = 1.75 * scale_den * (u / 1000.0);

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "A-402".to_string(), ..DxfSheetStats::default() };

    let st = extract_stair_spec(resolved);
    let w = st.width * u;
    let td = st.tread_d * u;
    let ld = st.landing_d * u;
    let rh = st.riser_h * u;
    let rise_t = st.rise_total * u;
    let waist_t = st.waist_t * u;
    let rail_h = st.railing_h * u;
    let n1 = st.n_f1;
    let n2 = st.n_f2;
    let n_treads_1 = n1.saturating_sub(1).max(1);
    let run1 = n_treads_1 as f64 * td;
    let gap = 0.12 * u;

    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        0.0, 4.35 * u, h_title,
        &format!("แบบขยายบันไดและราวกันตก (ENLARGED STAIR & RAILING DETAILS — {})", st.tag), 0, 1);

    // --- 1. LEFT: ENLARGED STAIR PLAN ---
    let px0 = 0.0;
    let py0 = 0.4 * u;
    let tot_plan_w = run1 + ld;
    let tot_plan_h = if st.split_landing { 2.0 * w + gap } else { w };

    write_lwpolyline(&mut entities, &mut hgen, owner, "A-WALL", &rect_pts_2d(px0 - 0.15 * u, py0 - 0.15 * u, px0 + tot_plan_w + 0.15 * u, py0 + tot_plan_h + 0.15 * u), true);
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-STAIR", &rect_pts_2d(px0, py0, px0 + tot_plan_w, py0 + tot_plan_h), true);

    for i in 0..=n_treads_1 {
        let tx = px0 + i as f64 * td;
        write_line(&mut entities, &mut hgen, owner, "A-STAIR", tx, py0, tx, py0 + w);
        if i < n_treads_1 {
            write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, tx + td * 0.5, py0 + w * 0.22, h_txt * 0.72, &(i + 1).to_string());
        }
    }
    let cy1 = py0 + w * 0.52;
    let ax_end = px0 + run1 - td * 0.2;
    write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", px0 + td * 0.3, cy1, ax_end, cy1);
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-FINE", &[(ax_end - 0.18 * u, cy1 + 0.10 * u), (ax_end, cy1), (ax_end - 0.18 * u, cy1 - 0.10 * u)], false);
    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + td * 0.4, cy1 + 0.14 * u, h_txt * 0.8, "UP / ขึ้น", 0, 1);

    if st.split_landing && n2 > 0 {
        let fy2 = py0 + w + gap;
        write_line(&mut entities, &mut hgen, owner, "A-RAIL", px0, py0 + w, px0 + run1, py0 + w);
        write_line(&mut entities, &mut hgen, owner, "A-RAIL", px0, fy2, px0 + run1, fy2);
        let n_treads_2 = n2.saturating_sub(1).max(1);
        for i in 0..=n_treads_2 {
            let tx = px0 + run1 - i as f64 * td;
            if tx >= px0 - 1e-4 {
                write_line(&mut entities, &mut hgen, owner, "A-STAIR", tx, fy2, tx, fy2 + w);
                if i < n_treads_2 {
                    write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, tx - td * 0.5, fy2 + w * 0.78, h_txt * 0.72, &(n1 + i + 1).to_string());
                }
            }
        }
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, px0 + run1 + ld * 0.5, py0 + tot_plan_h * 0.5, h_txt * 0.85, "ชานพัก");
    }

    // Section cut A-A
    write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", px0 - 0.35 * u, py0 + w * 0.5, px0 + tot_plan_w + 0.35 * u, py0 + w * 0.5, "CENTER");
    for sx in [px0 - 0.48 * u, px0 + tot_plan_w + 0.48 * u] {
        write_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", sx, py0 + w * 0.5, 0.16 * u);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, sx, py0 + w * 0.5, h_txt * 0.9, "A");
    }

    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (px0, py0), (px0 + run1, py0), (px0, py0 - 0.45 * u), false, dim_anno, opts.units, None);
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (px0 + run1, py0), (px0 + tot_plan_w, py0), (px0 + run1, py0 - 0.45 * u), false, dim_anno, opts.units, None);
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (px0, py0), (px0, py0 + w), (px0 - 0.45 * u, py0), true, dim_anno, opts.units, None);
    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        px0 + tot_plan_w * 0.5, py0 - 0.95 * u, h_sub, "แปลนขยายบันได (1:25)", 1, 3);

    // --- 2. RIGHT: SECTION A-A ---
    let sx0 = px0 + tot_plan_w + 1.8 * u;
    let sz0 = 0.0;
    let z_mid = n1 as f64 * rh;
    draw_sawtooth_stair_section(&mut entities, &mut hgen, owner, sx0, sz0, sx0 + run1, z_mid, n1, waist_t, "A-STAIR");
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-STAIR", &rect_pts_2d(sx0 + run1, z_mid - waist_t, sx0 + run1 + ld, z_mid), true);
    write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", sx0 - 0.4 * u, sz0, sx0 + run1 + ld + 0.4 * u, sz0, "CENTER");
    write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", sx0 + run1 - 0.2 * u, z_mid, sx0 + run1 + ld + 0.4 * u, z_mid, "CENTER");

    draw_detail_railing_elev(&mut entities, &mut hgen, owner, sx0 + run1, z_mid, sx0 + run1 + ld, z_mid, rail_h, "A-RAIL", "A-ELEV-FINE", u);
    draw_detail_railing_elev(&mut entities, &mut hgen, owner, sx0, sz0, sx0 + run1, z_mid, rail_h, "A-RAIL", "A-ELEV-FINE", u);
    if st.split_landing && n2 > 0 {
        draw_sawtooth_stair_section(&mut entities, &mut hgen, owner, sx0 + run1, z_mid, sx0, rise_t, n2, waist_t, "A-ELEV-FINE");
        draw_detail_railing_elev(&mut entities, &mut hgen, owner, sx0 + run1, z_mid, sx0, rise_t, rail_h, "A-RAIL", "A-ELEV-FINE", u);
        draw_detail_railing_elev(&mut entities, &mut hgen, owner, sx0, rise_t, sx0 + 0.9 * u, rise_t, rail_h, "A-RAIL", "A-ELEV-FINE", u);
    }

    let sec_r = sx0 + run1 + ld;
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (sec_r, sz0), (sec_r, z_mid), (sec_r + 0.45 * u, sz0), true, dim_anno, opts.units, None);
    if st.split_landing && n2 > 0 {
        dim_counter += 1;
        emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (sec_r, sz0), (sec_r, rise_t), (sec_r + 0.95 * u, sz0), true, dim_anno, opts.units, None);
    }
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (sec_r, z_mid), (sec_r, z_mid + rail_h), (sx0 + run1 + ld * 0.5, z_mid), true, dim_anno, opts.units, None);
    write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        sx0 + 0.5 * (run1 + ld), -0.95 * u, h_sub, "รูปตัดบันได A-A (1:25)", 1, 3);

    // Summary note lines
    let info_lines = [
        if st.split_landing {
            format!("จำนวนขั้นทั้งหมด: {} ขั้น (ช่วง 1: {}, ช่วง 2: {})", st.n_risers, n1, n2)
        } else {
            format!("จำนวนขั้นทั้งหมด: {} ขั้น", st.n_risers)
        },
        format!("ลูกตั้ง (Riser): {:.1} cm  |  ลูกนอน (Tread): {:.1} cm", st.riser_h * 100.0, st.tread_d * 100.0),
        format!("ความกว้างบันได: {:.2} m  |  ชานพัก: {:.2} m", st.width, st.landing_d),
        format!("ความสูงราวกันตก: {:.2} m  |  ความสูงชั้น: {:.2} m", st.railing_h, st.rise_total),
    ];
    let ny = -2.45 * u;
    for (idx, line) in info_lines.iter().enumerate() {
        write_text_aligned(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            px0, ny + (info_lines.len() - 1 - idx) as f64 * h_txt * 1.6, h_txt, line, 0, 1);
    }

    stats.dimensions = dim_counter;
    stats.stairs = 1;
    bbox.include(px0 - 0.8 * u, ny - 0.35 * u);
    bbox.include(sec_r + 1.4 * u, (rise_t + rail_h + 0.6 * u).max(4.9 * u));
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
    DxfSheetOutput {
        sheet_id: "A-402".to_string(),
        title_th: "แบบขยายบันได".to_string(),
        title_en: "STAIR DETAILS".to_string(),
        dxf_content,
        stats,
    }
}

/// Compiles `S-505` (Structural RC Stair Section & Rebar Details).
pub fn compile_stair_struct_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let scale_den = if (opts.scale - 100.0).abs() < 1e-3 { 25.0 } else { opts.scale };
    let dim_anno = (scale_den / 100.0) * (u / 1000.0);
    let h_title = 3.8 * scale_den * (u / 1000.0);
    let h_txt = 1.75 * scale_den * (u / 1000.0);

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(16384);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "S-505".to_string(), ..DxfSheetStats::default() };

    let st = extract_stair_spec(resolved);
    let n_steps = st.n_f1.max(6);
    let td = st.tread_d * u;
    let rh = st.riser_h * u;
    let run = n_steps as f64 * td;
    let rise = n_steps as f64 * rh;
    let wt = st.waist_t * u;
    let ld = st.landing_d * u;
    let bw = 0.25 * u;
    let bd = 0.45 * u;
    let cover = 0.025 * u;

    write_text_aligned(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        0.0, rise + 1.25 * u, h_title,
        &format!("แบบขยายโครงสร้างบันได ค.ส.ล. ({} — STRUCTURAL STAIR DETAILS)", st.tag), 0, 1);

    // Concrete profile
    draw_sawtooth_stair_section(&mut entities, &mut hgen, owner, 0.0, 0.0, run, rise, n_steps, wt, "S-STRS");
    write_lwpolyline(&mut entities, &mut hgen, owner, "S-STRS", &rect_pts_2d(run, rise - wt, run + ld, rise), true);

    // Bottom & top support beams with stirrups & main bars
    for (bx0, by0, bx1, by1) in [
        (-bw * 0.5, -bd, bw * 0.5, 0.0),
        (run + ld - bw * 0.5, rise - bd, run + ld + bw * 0.5, rise),
    ] {
        let bp = rect_pts_2d(bx0, by0, bx1, by1);
        write_wipeout(&mut entities, &mut hgen, owner, "S-BEAM", &bp);
        stats.wipeouts += 1;
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-BEAM", &bp, true);
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-REBR", &rect_pts_2d(bx0 + cover, by0 + cover, bx1 - cover, by1 - cover), true);
        for fx in [0.22, 0.78] {
            write_circle(&mut entities, &mut hgen, owner, "S-REBR", bx0 + (bx1 - bx0) * fx, by1 - cover - 0.015 * u, 0.012 * u);
        }
        for fx in [0.20, 0.50, 0.80] {
            write_circle(&mut entities, &mut hgen, owner, "S-REBR", bx0 + (bx1 - bx0) * fx, by0 + cover + 0.015 * u, 0.012 * u);
        }
        stats.beams += 1;
    }

    // Bottom & top main longitudinal steel
    let ang = rise.atan2(run);
    let (nx, ny) = (-ang.sin(), ang.cos());
    let land_bot_z = rise - wt + cover;
    let land_top_z = rise - cover;
    let beam_anchor_x = run + ld + bw * 0.32;
    let hook_len = 0.14 * u;

    write_lwpolyline(
        &mut entities, &mut hgen, owner, "S-REBR",
        &[
            (-bw * 0.32, -cover),
            (0.0, -wt + cover),
            (run, land_bot_z),
            (beam_anchor_x, land_bot_z),
            (beam_anchor_x, (land_bot_z + hook_len).min(land_top_z)),
        ],
        false,
    );
    write_lwpolyline(
        &mut entities, &mut hgen, owner, "S-REBR",
        &[
            (run - td + cover, land_top_z),
            (beam_anchor_x, land_top_z),
            (beam_anchor_x, (land_top_z - hook_len).max(land_bot_z)),
        ],
        false,
    );

    // Waist slab distribution dots
    let slope_len = run.hypot(rise);
    let n_dots = ((slope_len / (0.22 * u)) as usize).max(4);
    for i in 1..n_dots {
        let frac = i as f64 / n_dots as f64;
        write_circle(&mut entities, &mut hgen, owner, "S-REBR",
            run * frac - nx * (wt - cover * 1.6), rise * frac - ny * (wt - cover * 1.6), 0.011 * u);
    }

    // Stepped nosing rebar
    let mut step_pts = vec![(cover, -hook_len)];
    for i in 0..n_steps {
        let sx = i as f64 * td;
        let sz = i as f64 * rh;
        let rx = sx + cover;
        let rz_bot = sz + cover;
        let rz_top = sz + rh - cover;
        step_pts.push((rx, rz_bot));
        step_pts.push((rx, rz_top));
        step_pts.push((sx + td - cover, rz_top));
        write_circle(&mut entities, &mut hgen, owner, "S-REBR", rx + 0.016 * u, rz_top - 0.016 * u, 0.010 * u);
    }
    write_lwpolyline(&mut entities, &mut hgen, owner, "S-REBR", &step_pts, false);

    // Landing distribution dots
    let mut lx = run + 0.15 * u;
    while lx < run + ld - 0.10 * u {
        write_circle(&mut entities, &mut hgen, owner, "S-REBR", lx, land_bot_z + 0.015 * u, 0.011 * u);
        write_circle(&mut entities, &mut hgen, owner, "S-REBR", lx, land_top_z - 0.015 * u, 0.011 * u);
        lx += 0.20 * u;
    }

    // Dimensions
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (0.0, -bd), (run, 0.0), (0.0, -0.82 * u), false, dim_anno, opts.units, None);
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (run, rise - wt), (run + ld, rise - wt), (run, -0.82 * u), false, dim_anno, opts.units, None);
    dim_counter += 1;
    emit_linear_dimension_text(&mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
        dim_counter, (0.0, 0.0), (run + ld, rise), (run + ld + 0.65 * u, 0.0), true, dim_anno, opts.units, None);

    // 5 Thai callout leaders
    draw_detail_leader(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        (run * 0.50, rise * 0.50 - wt + cover), (run * 0.50 + 0.45 * u, rise * 0.50 - 0.45 * u), (run + ld + 1.15 * u, rise * 0.50 - 0.45 * u),
        &format!("เหล็กหลัก DB12 @0.15m  เอวบันได t = {:.2} m", st.waist_t), h_txt, u);
    draw_detail_leader(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        (run * 0.32, rise * 0.32 - wt * 0.5), (run * 0.32 - 0.35 * u, rise * 0.32 + 1.15 * u), (run * 0.32 - 1.05 * u, rise * 0.32 + 1.15 * u),
        "เหล็กกันร้าว/กระจายแรง RB9 @0.20m", h_txt, u);
    draw_detail_leader(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        (td * 2.0 + cover, rh * 3.0 - cover), (td * 2.0 - 0.35 * u, rh * 3.0 + 0.32 * u), (td * 2.0 - 1.15 * u, rh * 3.0 + 0.32 * u),
        "เหล็กเสริมลูกขั้น/จมูกบันได RB9 @0.20m", h_txt, u);
    draw_detail_leader(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        (run + ld * 0.55, land_top_z), (run + ld * 0.55 + 0.25 * u, rise + 0.55 * u), (run + ld + 1.15 * u, rise + 0.55 * u),
        "เหล็กเสริมชานพัก DB12 @0.15m (บน/ล่าง)", h_txt, u);
    draw_detail_leader(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        (-bw * 0.5, -bd * 0.5), (-0.55 * u, -bd * 0.35), (-1.15 * u, -bd * 0.35),
        "คานหัว-ท้ายบันได 0.25x0.45m", h_txt, u);

    write_text_aligned(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        0.5 * (run + ld), -1.55 * u, h_txt * 1.1,
        &format!("รูปตัดโครงสร้างบันได {}  (เอวหนา {:.2}m | ลูกตั้ง {:.1}cm | ลูกนอน {:.1}cm)", st.tag, st.waist_t, st.riser_h * 100.0, st.tread_d * 100.0), 1, 3);

    stats.dimensions = dim_counter;
    stats.stairs = 1;
    bbox.include(-3.8 * u, -1.95 * u);
    bbox.include(run + ld + 3.8 * u, rise + 1.8 * u);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
    DxfSheetOutput {
        sheet_id: "S-505".to_string(),
        title_th: "แบบขยายโครงสร้างบันได".to_string(),
        title_en: "STRUCTURAL STAIR DETAILS".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// MEP PLAN HELPERS (E-101/102/111/112, SN-111/112/121/122, AC-101/102)
// ===========================================================================

// Architectural floor-plan underlay for all MEP & RCP sheets lives in its own dedicated file:
include!("dxf_mep_arch_bg.rs");

fn draw_mep_legend_box(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    gx1: f64,
    gy1: f64,
    u: f64,
    anno_scale: f64,
    title: &str,
    lines: &[String],
    bbox: &mut BBox2D,
) {
    let ch_h = 145.0 * anno_scale;
    let box_w = 5.6 * u;
    let box_h = (2.2 * u).max((lines.len() as f64 + 2.0) * ch_h * 1.65);
    let lx = (gx1 + 5.5) * u;
    let ly = (gy1 - 4.2) * u;
    let mut body = title.to_string();
    for l in lines {
        body.push_str("\\P");
        body.push_str(l);
    }
    write_mtext(entities, hgen, owner, layer, style, lx, ly, ch_h, &body);
    let r = rect_pts_2d(lx - box_w * 0.5, ly - box_h * 0.5, lx + box_w * 0.5, ly + box_h * 0.5);
    write_lwpolyline(entities, hgen, owner, layer, &r, true);
    bbox.include(lx - box_w * 0.5, ly - box_h * 0.5);
    bbox.include(lx + box_w * 0.5, ly + box_h * 0.5);
}

fn pipe_pts_2d(pipe: &ResolvedPipeSegment, u: f64) -> (Vec<Point2>, bool) {
    let raw: Vec<[f64; 3]> = if pipe.waypoints.len() >= 2 {
        pipe.waypoints.clone()
    } else {
        vec![pipe.start_point, pipe.end_point]
    };
    let mut pts: Vec<Point2> = Vec::with_capacity(raw.len());
    for p in &raw {
        let pt = (p[0] * u, p[1] * u);
        if pts.last().map_or(true, |prev| (pt.0 - prev.0).hypot(pt.1 - prev.1) > 1e-3 * u) {
            pts.push(pt);
        }
    }
    let is_vert = pts.len() < 2;
    (pts, is_vert)
}

/// Offsets a 2D polyline laterally by `offset` with clamped miter joins (for double-line DN>=100mm pipes).
fn offset_polyline_miter(pts: &[Point2], offset: f64) -> Vec<Point2> {
    if pts.len() < 2 {
        return pts.to_vec();
    }
    let n = pts.len();
    let mut normals: Vec<(f64, f64)> = Vec::with_capacity(n - 1);
    for i in 0..n - 1 {
        let dx = pts[i + 1].0 - pts[i].0;
        let dy = pts[i + 1].1 - pts[i].1;
        let len = dx.hypot(dy).max(1e-9);
        normals.push((-dy / len, dx / len));
    }
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        if i == 0 {
            let (nx, ny) = normals[0];
            out.push((pts[0].0 + nx * offset, pts[0].1 + ny * offset));
        } else if i == n - 1 {
            let (nx, ny) = normals[n - 2];
            out.push((pts[i].0 + nx * offset, pts[i].1 + ny * offset));
        } else {
            let (n1x, n1y) = normals[i - 1];
            let (n2x, n2y) = normals[i];
            let bx = n1x + n2x;
            let by = n1y + n2y;
            let blen = bx.hypot(by);
            if blen < 1e-6 {
                out.push((pts[i].0 + n1x * offset, pts[i].1 + n1y * offset));
            } else {
                let (ux, uy) = (bx / blen, by / blen);
                let dot = (ux * n1x + uy * n1y).max(0.4); // clamp miter factor <= 2.5
                let scale = offset / dot;
                out.push((pts[i].0 + ux * scale, pts[i].1 + uy * scale));
            }
        }
    }
    out
}

fn circle_wipeout_pts(cx: f64, cy: f64, r: f64, segs: usize) -> Vec<Point2> {
    (0..segs)
        .map(|k| {
            let a = (k as f64 / segs as f64) * std::f64::consts::TAU;
            (cx + r * a.cos(), cy + r * a.sin())
        })
        .collect()
}

#[allow(clippy::too_many_arguments)]
fn draw_pipe_run(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    pipe: &ResolvedPipeSegment,
    layer: &str,
    linetype: &str,
    text_layer: &str,
    style: &str,
    u: f64,
    anno_scale: f64,
    draw_flow_arrow: bool,
    riser_label: Option<&str>,
) {
    let (pts, is_vert) = pipe_pts_2d(pipe, u);
    let is_double_line = pipe.nominal_diameter >= 0.10 - 1e-6;
    if is_vert {
        let cx = pipe.start_point[0] * u;
        let cy = pipe.start_point[1] * u;
        let r = (0.14 * u).max(pipe.nominal_diameter * 0.5 * u);
        write_circle(entities, hgen, owner, layer, cx, cy, r);
        if is_double_line {
            write_circle(entities, hgen, owner, layer, cx, cy, r * 0.80);
        }
        write_line(entities, hgen, owner, layer, cx - r, cy, cx + r, cy);
        write_line(entities, hgen, owner, layer, cx, cy - r, cx, cy + r);
        if let Some(lbl) = riser_label {
            write_text_aligned(entities, hgen, owner, text_layer, style, cx + r + 0.08 * u, cy, 110.0 * anno_scale, lbl, 0, 2);
        }
        return;
    }
    if is_double_line {
        // Pipes >= 10 cm (DN100+): solid double lines offset +/- DN/2 from centerline, centerline removed
        let hw = pipe.nominal_diameter * 0.5 * u;
        let left = offset_polyline_miter(&pts, hw);
        let right = offset_polyline_miter(&pts, -hw);
        write_lwpolyline(entities, hgen, owner, layer, &left, false);
        write_lwpolyline(entities, hgen, owner, layer, &right, false);
        write_line(entities, hgen, owner, layer, left[0].0, left[0].1, right[0].0, right[0].1);
        let last = left.len() - 1;
        write_line(entities, hgen, owner, layer, left[last].0, left[last].1, right[last].0, right[last].1);
    } else if linetype.eq_ignore_ascii_case("CONTINUOUS") {
        write_lwpolyline(entities, hgen, owner, layer, &pts, false);
    } else {
        write_lwpolyline_lt(entities, hgen, owner, layer, &pts, false, linetype);
    }
    if draw_flow_arrow && pts.len() >= 2 {
        let a = pts[0];
        let b = pts[1];
        let mx = 0.5 * (a.0 + b.0);
        let my = 0.5 * (a.1 + b.1);
        let dx = b.0 - a.0;
        let dy = b.1 - a.1;
        let len = dx.hypot(dy);
        if len > 0.6 * u {
            let (ux, uy) = (dx / len, dy / len);
            let (nx, ny) = (-uy, ux);
            let al = 0.16 * u;
            write_line(entities, hgen, owner, layer, mx + ux * al * 0.5, my + uy * al * 0.5, mx - ux * al * 0.5 + nx * al * 0.35, my - uy * al * 0.5 + ny * al * 0.35);
            write_line(entities, hgen, owner, layer, mx + ux * al * 0.5, my + uy * al * 0.5, mx - ux * al * 0.5 - nx * al * 0.35, my - uy * al * 0.5 - ny * al * 0.35);
        }
    }
    if let Some(lbl) = riser_label {
        let p = pts[pts.len() / 2];
        write_text_aligned(entities, hgen, owner, text_layer, style, p.0 + 0.12 * u, p.1 + 0.10 * u, 110.0 * anno_scale, lbl, 0, 1);
    }
}

fn draw_light_symbol(entities: &mut String, hgen: &mut HandleGen, owner: &str, layer: &str, cx: f64, cy: f64, r: f64) {
    write_circle(entities, hgen, owner, layer, cx, cy, r);
    write_line(entities, hgen, owner, layer, cx - r, cy, cx + r, cy);
    write_line(entities, hgen, owner, layer, cx, cy - r, cx, cy + r);
}

fn draw_switch_symbol(entities: &mut String, hgen: &mut HandleGen, owner: &str, layer: &str, style: &str, cx: f64, cy: f64, r: f64, anno_scale: f64) {
    write_circle(entities, hgen, owner, layer, cx, cy, r * 0.7);
    write_line(entities, hgen, owner, layer, cx + r * 0.5, cy + r * 0.5, cx + r * 1.4, cy + r * 1.4);
    write_line(entities, hgen, owner, layer, cx + r * 1.4, cy + r * 1.4, cx + r * 1.9, cy + r * 1.0);
    write_text_aligned(entities, hgen, owner, layer, style, cx + r * 1.8, cy + r * 1.3, 95.0 * anno_scale, "S", 0, 2);
}

fn draw_outlet_symbol(entities: &mut String, hgen: &mut HandleGen, owner: &str, layer: &str, cx: f64, cy: f64, r: f64) {
    write_circle(entities, hgen, owner, layer, cx, cy, r);
    write_line(entities, hgen, owner, layer, cx - r * 0.45, cy - r * 0.85, cx - r * 0.45, cy + r * 0.85);
    write_line(entities, hgen, owner, layer, cx + r * 0.45, cy - r * 0.85, cx + r * 0.45, cy + r * 0.85);
}

fn draw_db_symbol(entities: &mut String, hgen: &mut HandleGen, owner: &str, layer: &str, text_layer: &str, style: &str, el: &ResolvedProxy, u: f64, anno_scale: f64) {
    let cx = el.position[0] * u;
    let cy = el.position[1] * u;
    let hw = (el.width.max(0.45) * 0.5) * u;
    let hd = (el.depth.max(0.20) * 0.5) * u;
    let r = rect_pts_2d(cx - hw, cy - hd, cx + hw, cy + hd);
    write_lwpolyline(entities, hgen, owner, layer, &r, true);
    write_line(entities, hgen, owner, layer, cx - hw, cy - hd, cx + hw, cy + hd);
    write_text_aligned(entities, hgen, owner, text_layer, style, cx, cy + hd + 0.14 * u, 115.0 * anno_scale, &el.tag, 1, 1);
}

// ===========================================================================
// E-101 / E-102 / E-111 / E-112: ELECTRICAL PLANS
// ===========================================================================

/// Compiles `E-101`/`E-102` (Lighting) or `E-111`/`E-112` (Power & Receptacle).
pub fn compile_electrical_plan_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let is_f2 = matches!(su.as_str(), "E-102" | "E-112");
    let is_power = matches!(su.as_str(), "E-111" | "E-112");
    let (title_th, title_en) = match (is_power, is_f2) {
        (false, false) => ("แปลนไฟฟ้าแสงสว่างชั้น 1", "LIGHTING PLAN FL.1"),
        (false, true) => ("แปลนไฟฟ้าแสงสว่างชั้น 2", "LIGHTING PLAN FL.2"),
        (true, false) => ("แปลนไฟฟ้ากำลังและเต้ารับชั้น 1", "POWER & RECEPTACLE PLAN FL.1"),
        (true, true) => ("แปลนไฟฟ้ากำลังและเต้ารับชั้น 2", "POWER & RECEPTACLE PLAN FL.2"),
    };

    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut custom_blocks: Vec<CustomBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: su.clone(), ..DxfSheetStats::default() };

    let (target_st, _, _) = pick_target_storey_id(resolved, is_f2);
    let storey_label = if is_f2 { "FL2" } else { "FL1" };
    emit_arch_bg_for_storey(
        &mut entities, &mut custom_blocks, &mut hgen, owner,
        resolved, &target_st, storey_label, true, true,
        u, opts, anno_scale, &mut bbox, &mut stats,
    );
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "A-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    if !is_power {
        let mut l_cnt = 0usize;
        let mut sw_cnt = 0usize;
        for p in resolved.proxies.iter().filter(|p| p.storey == target_st) {
            let cx = p.position[0] * u;
            let cy = p.position[1] * u;
            match p.class.as_str() {
                "IfcLightFixture" => { draw_light_symbol(&mut entities, &mut hgen, owner, "E-LIGHT", cx, cy, 0.16 * u); l_cnt += 1; }
                "IfcSwitchingDevice" => { draw_switch_symbol(&mut entities, &mut hgen, owner, "E-LIGHT", &opts.text_style_name, cx, cy, 0.12 * u, anno_scale); sw_cnt += 1; }
                "IfcDistributionBoard" => draw_db_symbol(&mut entities, &mut hgen, owner, "E-PANEL", "E-ANNO-TEXT", &opts.text_style_name, p, u, anno_scale),
                _ => {}
            }
        }
        for pipe in resolved.pipes.iter().filter(|p| p.storey == target_st) {
            let st_u = pipe.system_type.to_ascii_uppercase();
            if st_u == "LIGHTING" {
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "E-WIRE", "DASHED", "E-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, None);
            } else if st_u == "MAIN_FEEDER" {
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "E-PANEL", "CONTINUOUS", "E-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, Some("MAIN"));
            }
        }
        let lines = vec![
            format!("⊕  LED Downlight ({} จุด)", l_cnt),
            format!("S  สวิตช์ไฟฟ้า ({} จุด)", sw_cnt),
            "---  ท่อร้อยสาย PVC Ø16-20mm".to_string(),
            "DB  ตู้ควบคุมไฟฟ้าหลัก".to_string(),
        ];
        draw_mep_legend_box(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, gx1, gy1, u, anno_scale, &format!("LIGHTING LEGEND ({})", target_st), &lines, &mut bbox);
    } else {
        let mut out_cnt = 0usize;
        for p in resolved.proxies.iter().filter(|p| p.storey == target_st) {
            let cx = p.position[0] * u;
            let cy = p.position[1] * u;
            match p.class.as_str() {
                "IfcOutlet" => { draw_outlet_symbol(&mut entities, &mut hgen, owner, "E-POWER", cx, cy, 0.12 * u); out_cnt += 1; }
                "IfcDistributionBoard" => draw_db_symbol(&mut entities, &mut hgen, owner, "E-PANEL", "E-ANNO-TEXT", &opts.text_style_name, p, u, anno_scale),
                _ => {}
            }
        }
        for pipe in resolved.pipes.iter().filter(|p| p.storey == target_st) {
            let st_u = pipe.system_type.to_ascii_uppercase();
            if st_u == "POWER" {
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "E-WIRE", "DASHED", "E-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, None);
            } else if st_u == "MAIN_FEEDER" {
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "E-PANEL", "CONTINUOUS", "E-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, Some("MAIN"));
            }
        }
        let lines = vec![
            format!("⊙  เต้ารับคู่มีกราวด์ ({} จุด)", out_cnt),
            "---  ท่อร้อยสายกำลัง PVC Ø20mm".to_string(),
            "DB  ตู้ควบคุมไฟฟ้าหลัก".to_string(),
        ];
        draw_mep_legend_box(&mut entities, &mut hgen, owner, "E-ANNO-TEXT", &opts.text_style_name, gx1, gy1, u, anno_scale, &format!("POWER LEGEND ({})", target_st), &lines, &mut bbox);
    }

    draw_view_title(&mut entities, &mut hgen, owner, &opts.text_style_name, &su, title_th, title_en, gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox);
    let dxf_content = assemble_dxf_document_with_blocks(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, &custom_blocks, anno_scale);
    Ok(DxfSheetOutput { sheet_id: su, title_th: title_th.to_string(), title_en: title_en.to_string(), dxf_content, stats })
}

// ===========================================================================
// SN-111 / SN-112 / SN-121 / SN-122: SANITARY & PLUMBING PLANS
// ===========================================================================

/// Compiles `SN-111`/`SN-112` (Cold Water Supply) or `SN-121`/`SN-122` (Drainage/Soil/Waste/Vent/Storm).
pub fn compile_sanitary_plan_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let is_f2 = matches!(su.as_str(), "SN-112" | "SN-122");
    let is_drain = matches!(su.as_str(), "SN-121" | "SN-122");
    let (title_th, title_en) = match (is_drain, is_f2) {
        (false, false) => ("แปลนระบบท่อน้ำดีชั้น 1", "WATER SUPPLY PLAN FL.1"),
        (false, true) => ("แปลนระบบท่อน้ำดีชั้น 2", "WATER SUPPLY PLAN FL.2"),
        (true, false) => ("แปลนระบบท่อระบายน้ำและโสโครกชั้น 1", "DRAINAGE & SEWER PLAN FL.1"),
        (true, true) => ("แปลนระบบท่อระบายน้ำและโสโครกชั้น 2", "DRAINAGE & SEWER PLAN FL.2"),
    };

    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut custom_blocks: Vec<CustomBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: su.clone(), ..DxfSheetStats::default() };

    let (target_st, _, first_id) = pick_target_storey_id(resolved, is_f2);
    let is_first = target_st == first_id;
    let matches_st = |s: &str| s == target_st || (is_first && is_ground_sub_storey(s, &first_id));
    let storey_label = if is_f2 { "FL2" } else { "FL1" };

    emit_arch_bg_for_storey(
        &mut entities, &mut custom_blocks, &mut hgen, owner,
        resolved, &target_st, storey_label, true, true,
        u, opts, anno_scale, &mut bbox, &mut stats,
    );
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "A-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    // Draw sanitary fixtures on current storey
    for p in resolved.proxies.iter().filter(|p| p.storey == target_st && p.class == "IfcSanitaryTerminal") {
        let cx = p.position[0] * u;
        let cy = p.position[1] * u;
        let hw = (p.width.max(0.35) * 0.5) * u;
        let hd = (p.depth.max(0.35) * 0.5) * u;
        write_lwpolyline(&mut entities, &mut hgen, owner, "SN-FIXT", &rect_pts_2d(cx - hw, cy - hd, cx + hw, cy + hd), true);
    }

    if !is_drain {
        // 1) Draw all water supply pipes first (solid CONTINUOUS)
        let mut cw_cnt = 0usize;
        for pipe in resolved.pipes.iter().filter(|p| matches_st(&p.storey) && p.system_type.eq_ignore_ascii_case("COLD_WATER")) {
            let dn = (pipe.nominal_diameter * 1000.0).round() as i32;
            let lbl = if pipe.tag.to_ascii_uppercase().contains("RISER") { Some(format!("CW Ø{}", dn)) } else { None };
            draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "SN-SUPPLY", "CONTINUOUS", "SN-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, lbl.as_deref());
            cw_cnt += 1;
        }
        // 2) Draw equipment on TOP of pipes with WIPEOUT masks
        for p in resolved.proxies.iter().filter(|p| matches_st(&p.storey)) {
            let tu = p.tag.to_ascii_uppercase();
            let cx = p.position[0] * u;
            let cy = p.position[1] * u;
            if tu.contains("TANK") && tu.contains("WATER") {
                let r = p.width.max(0.8) * 0.5 * u;
                write_wipeout(&mut entities, &mut hgen, owner, "SN-SUPPLY", &circle_wipeout_pts(cx, cy, r, 16));
                stats.wipeouts += 1;
                write_circle(&mut entities, &mut hgen, owner, "SN-SUPPLY", cx, cy, r);
                write_circle(&mut entities, &mut hgen, owner, "SN-SUPPLY", cx, cy, r * 0.72);
                write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, cx, cy, 115.0 * anno_scale, "TANK");
            } else if tu.starts_with("PUMP-") {
                let r = 0.22 * u;
                write_wipeout(&mut entities, &mut hgen, owner, "SN-SUPPLY", &circle_wipeout_pts(cx, cy, r, 12));
                stats.wipeouts += 1;
                write_circle(&mut entities, &mut hgen, owner, "SN-SUPPLY", cx, cy, r);
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-SUPPLY", &[(cx - r * 0.6, cy - r * 0.5), (cx + r * 0.7, cy), (cx - r * 0.6, cy + r * 0.5)], true);
                write_text_aligned(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, cx, cy + r + 0.1 * u, 105.0 * anno_scale, "PUMP", 1, 1);
            } else if tu.contains("VALVE") && tu.contains("WTR") {
                let s = 0.14 * u;
                write_wipeout(&mut entities, &mut hgen, owner, "SN-SUPPLY", &rect_pts_2d(cx - s, cy - s * 0.6, cx + s, cy + s * 0.6));
                stats.wipeouts += 1;
                write_lwpolyline(&mut entities, &mut hgen, owner, "SN-SUPPLY", &[(cx - s, cy - s * 0.6), (cx + s, cy + s * 0.6), (cx + s, cy - s * 0.6), (cx - s, cy + s * 0.6)], true);
            } else if tu.contains("METER") && tu.contains("WTR") {
                let r = 0.16 * u;
                write_wipeout(&mut entities, &mut hgen, owner, "SN-SUPPLY", &circle_wipeout_pts(cx, cy, r, 12));
                stats.wipeouts += 1;
                write_circle(&mut entities, &mut hgen, owner, "SN-SUPPLY", cx, cy, r);
                write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, cx, cy, 105.0 * anno_scale, "WM");
            }
        }
        let lines = vec![
            format!("───  ท่อน้ำดี PVC/PPR ({} ช่วง)", cw_cnt),
            "⊕  ท่อน้ำดีขึ้น-ลง (CW Riser)".to_string(),
            "⊙  ถังเก็บน้ำดี (TANK)".to_string(),
            "▷  ปั๊มน้ำอัตโนมัติ (PUMP)".to_string(),
            "⋈  วาล์วตัดน้ำ (VALVE)".to_string(),
            "WM  มิเตอร์น้ำประปา".to_string(),
        ];
        draw_mep_legend_box(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, gx1, gy1, u, anno_scale, &format!("WATER SUPPLY LEGEND ({})", target_st), &lines, &mut bbox);
    } else {
        let mut dr_cnt = 0usize;
        let mut rw_cnt = 0usize;
        let mut mhs: Vec<&ResolvedProxy> = Vec::new();
        let mut sats: Vec<&ResolvedProxy> = Vec::new();
        for p in resolved.proxies.iter().filter(|p| matches_st(&p.storey)) {
            let tu = p.tag.to_ascii_uppercase();
            if tu.contains("SEPTIC") || tu.contains("-SAT") {
                sats.push(p);
            } else if tu.contains("-MH-") || tu.starts_with("MH-") {
                mhs.push(p);
            }
        }
        // 1) Draw all drainage/sewer/vent/storm pipes FIRST (all solid CONTINUOUS; DN>=100mm double-line w/o centerline)
        for pipe in resolved.pipes.iter().filter(|p| matches_st(&p.storey)) {
            let sys_u = pipe.system_type.to_ascii_uppercase();
            let tu = pipe.tag.to_ascii_uppercase();
            let is_pub = is_first && is_ground_sub_storey(&pipe.storey, &first_id) && tu.starts_with("DRAIN-PUB");
            let is_rw = is_first && is_ground_sub_storey(&pipe.storey, &first_id) && (tu.starts_with("RW-DRAIN-") || (tu.starts_with("RW-DS-") && !tu.ends_with("-ELBOW45")));
            if !matches!(sys_u.as_str(), "SOIL" | "WASTE" | "VENT") && !is_pub && !is_rw {
                continue;
            }
            let dn = (pipe.nominal_diameter * 1000.0).round() as i32;
            if is_rw {
                let lbl = if tu.ends_with("-VERT") { Some(format!("DS Ø{}", dn)) } else { None };
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "SN-STORM", "CONTINUOUS", "SN-ANNO-TEXT", &opts.text_style_name, u, anno_scale, tu.starts_with("RW-DRAIN-"), lbl.as_deref());
                rw_cnt += 1;
            } else {
                let lyr = if sys_u == "VENT" { "SN-VENT" } else { "SN-DRAIN" };
                let pfx = if sys_u == "VENT" { "V" } else if sys_u == "SOIL" { "S" } else if is_pub { "D" } else { "W" };
                let lbl = if tu.contains("STACK") || tu.contains("DROP") { Some(format!("{}-Ø{}", pfx, dn)) } else { None };
                draw_pipe_run(&mut entities, &mut hgen, owner, pipe, lyr, "CONTINUOUS", "SN-ANNO-TEXT", &opts.text_style_name, u, anno_scale, true, lbl.as_deref());
                dr_cnt += 1;
            }
        }
        // 2) Draw Septic Tank (SAT) with WIPEOUT AFTER pipes
        for sat in &sats {
            let cx = sat.position[0] * u;
            let cy = sat.position[1] * u;
            let hw = sat.width.max(1.2) * 0.5 * u;
            let hd = sat.depth.max(1.2) * 0.5 * u;
            let pts = rect_pts_2d(cx - hw, cy - hd, cx + hw, cy + hd);
            write_wipeout(&mut entities, &mut hgen, owner, "SN-DRAIN", &pts);
            stats.wipeouts += 1;
            write_lwpolyline(&mut entities, &mut hgen, owner, "SN-DRAIN", &pts, true);
            write_text_centered(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, cx, cy, 120.0 * anno_scale, "SAT");
        }
        // 3) Draw Manhole (MH) with WIPEOUT AFTER pipes
        for mh in &mhs {
            let cx = mh.position[0] * u;
            let cy = mh.position[1] * u;
            let hs = 0.25 * u;
            let pts = rect_pts_2d(cx - hs, cy - hs, cx + hs, cy + hs);
            write_wipeout(&mut entities, &mut hgen, owner, "SN-DRAIN", &pts);
            stats.wipeouts += 1;
            write_lwpolyline(&mut entities, &mut hgen, owner, "SN-DRAIN", &pts, true);
            write_line(&mut entities, &mut hgen, owner, "SN-DRAIN", cx - hs, cy - hs, cx + hs, cy + hs);
            write_line(&mut entities, &mut hgen, owner, "SN-DRAIN", cx - hs, cy + hs, cx + hs, cy - hs);
            write_text_aligned(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, cx, cy + hs + 0.08 * u, 100.0 * anno_scale, "MH", 1, 1);
        }
        let mut lines = vec![
            format!("- -  ท่อโสโครก/น้ำทิ้ง ({} ช่วง)", dr_cnt),
            "S-Ø100  ท่อโสโครก (WC -> SAT)".to_string(),
            "W-Ø40-75  ท่อน้ำทิ้ง (Basin/Sink/FD)".to_string(),
            "V-Ø50  ท่ออากาศ (Vent Stack)".to_string(),
            format!("☒  บ่อพักระบายน้ำ ({} บ่อ)", mhs.len()),
            "▣  ถังบำบัดน้ำเสีย (SAT)".to_string(),
        ];
        if rw_cnt > 0 {
            lines.push(format!("───  ท่อระบายน้ำฝน RW ({} ช่วง)", rw_cnt));
        }
        draw_mep_legend_box(&mut entities, &mut hgen, owner, "SN-ANNO-TEXT", &opts.text_style_name, gx1, gy1, u, anno_scale, &format!("DRAINAGE LEGEND ({})", target_st), &lines, &mut bbox);
    }

    draw_view_title(&mut entities, &mut hgen, owner, &opts.text_style_name, &su, title_th, title_en, gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox);
    let dxf_content = assemble_dxf_document_with_blocks(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, &custom_blocks, anno_scale);
    Ok(DxfSheetOutput { sheet_id: su, title_th: title_th.to_string(), title_en: title_en.to_string(), dxf_content, stats })
}

// ===========================================================================
// AC-101 / AC-102: HVAC / AIR CONDITIONING PLANS
// ===========================================================================

/// Compiles `AC-101` (FL1 HVAC) or `AC-102` (FL2 HVAC).
pub fn compile_hvac_plan_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let is_f2 = su == "AC-102";
    let (title_th, title_en) = if is_f2 {
        ("แปลนระบบปรับอากาศชั้น 2", "HVAC PLAN FL.2")
    } else {
        ("แปลนระบบปรับอากาศชั้น 1", "HVAC PLAN FL.1")
    };

    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut custom_blocks: Vec<CustomBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: su.clone(), ..DxfSheetStats::default() };

    let (target_st, _, _) = pick_target_storey_id(resolved, is_f2);
    let storey_label = if is_f2 { "FL2" } else { "FL1" };
    emit_arch_bg_for_storey(
        &mut entities, &mut custom_blocks, &mut hgen, owner,
        resolved, &target_st, storey_label, true, true,
        u, opts, anno_scale, &mut bbox, &mut stats,
    );
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "A-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    let mut ac_cnt = 0usize;
    for p in resolved.proxies.iter().filter(|p| p.storey == target_st && p.class == "IfcUnitaryEquipment") {
        let cx = p.position[0] * u;
        let cy = p.position[1] * u;
        let hw = (p.width.max(0.75) * 0.5) * u;
        let hd = (p.depth.max(0.28) * 0.5) * u;
        let corners = rect_corners(cx, cy, hw * 2.0, hd * 2.0, p.rotation_deg);
        write_lwpolyline(&mut entities, &mut hgen, owner, "AC-EQUIP", &corners, true);
        let tu = p.tag.to_ascii_uppercase();
        if tu.contains("CDU") || tu.contains("OUT") {
            write_circle(&mut entities, &mut hgen, owner, "AC-EQUIP", cx, cy, hw.min(hd) * 0.72);
        } else {
            write_line(&mut entities, &mut hgen, owner, "AC-EQUIP", corners[0].0, corners[0].1, corners[2].0, corners[2].1);
        }
        write_text_aligned(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, cx, cy + hd + 0.14 * u, 110.0 * anno_scale, &p.tag, 1, 1);
        ac_cnt += 1;
    }

    let mut ref_cnt = 0usize;
    let mut cond_cnt = 0usize;
    for pipe in resolved.pipes.iter().filter(|p| p.storey == target_st) {
        let st_u = pipe.system_type.to_ascii_uppercase();
        if st_u == "REFRIGERANT" {
            draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "AC-PIPE", "CONTINUOUS", "AC-ANNO-TEXT", &opts.text_style_name, u, anno_scale, false, None);
            ref_cnt += 1;
        } else if st_u == "CONDENSATE" {
            draw_pipe_run(&mut entities, &mut hgen, owner, pipe, "AC-COND", "CONTINUOUS", "AC-ANNO-TEXT", &opts.text_style_name, u, anno_scale, true, None);
            cond_cnt += 1;
        }
    }

    let lines = vec![
        format!("▭  เครื่องปรับอากาศ / คอยล์ร้อน ({} ชุด)", ac_cnt),
        format!("───  ท่อน้ำยาแอร์หุ้มฉนวน ({} ช่วง)", ref_cnt),
        format!("- -  ท่อน้ำทิ้งแอร์ PVC ({} ช่วง)", cond_cnt),
    ];
    draw_mep_legend_box(&mut entities, &mut hgen, owner, "AC-ANNO-TEXT", &opts.text_style_name, gx1, gy1, u, anno_scale, &format!("HVAC LEGEND ({})", target_st), &lines, &mut bbox);

    draw_view_title(&mut entities, &mut hgen, owner, &opts.text_style_name, &su, title_th, title_en, gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox);
    let dxf_content = assemble_dxf_document_with_blocks(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, &custom_blocks, anno_scale);
    Ok(DxfSheetOutput { sheet_id: su, title_th: title_th.to_string(), title_en: title_en.to_string(), dxf_content, stats })
}
