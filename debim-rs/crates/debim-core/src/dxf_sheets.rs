//! Pure-Rust Native DXF R2010 (`AC1024`) Sheet Renderers for `debim-core`.
//!
//! Parity port of the Python `ezdxf` renderers for:
//! - `S-101`: Foundation & Pile Plan (`draw_footings` + `draw_structural_labels_and_legend`)
//! - `A-201..204`: Building Elevations (`elevations.py`: South, North, West, East)
//! - `A-301/A-302`: Building Sections (`sections.py`: Section A-A, Section B-B)

use super::*;
use crate::spatial::{ResolvedFooting, ResolvedOpening, ResolvedRailing, ResolvedRoof, ResolvedStair, ResolvedWall};
use std::collections::{BTreeMap, HashMap};

/// Summary statistics for a single exported sheet (`S-101`, `A-201..204`, `A-301/302`).
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct DxfSheetStats {
    pub sheet_id: String,
    pub footings: usize,
    pub piles: usize,
    pub columns: usize,
    pub beams: usize,
    pub slabs: usize,
    pub walls: usize,
    pub openings: usize,
    pub railings: usize,
    pub roofs: usize,
    pub stairs: usize,
    pub spaces: usize,
    pub dimensions: usize,
    pub wipeouts: usize,
}

/// Output payload for a single compiled DXF sheet.
#[derive(Debug, Clone)]
pub struct DxfSheetOutput {
    pub sheet_id: String,
    pub title_th: String,
    pub title_en: String,
    pub dxf_content: String,
    pub stats: DxfSheetStats,
}

#[path = "dxf_mep_details.rs"]
mod dxf_mep_details;
pub use dxf_mep_details::*;

#[path = "dxf_index_diagrams.rs"]
mod dxf_index_diagrams;
pub use dxf_index_diagrams::*;

/// Compiles any supported sheet (all 42 sheets across A, S, E, SN, AC).
pub fn compile_sheet_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    match su.as_str() {
        "A-001" | "S-001" | "E-001" | "SN-001" | "AC-001" => compile_drawing_index_to_dxf(resolved, &su, opts),
        "S-101" => Ok(compile_foundation_plan_to_dxf(resolved, opts)),
        "S-102" | "S-103" => compile_structural_framing_plan_to_dxf(resolved, &su, opts),
        "S-110" => Ok(compile_roof_framing_plan_to_dxf(resolved, opts)),
        "S-501" => Ok(compile_footing_details_to_dxf(resolved, opts)),
        "S-502" => Ok(compile_column_details_to_dxf(resolved, opts)),
        "S-503" => Ok(compile_beam_details_to_dxf(resolved, opts)),
        "S-505" => Ok(compile_stair_struct_details_to_dxf(resolved, opts)),
        "A-110" => Ok(compile_roof_plan_to_dxf(resolved, opts)),
        "A-121" | "A-122" => compile_ceiling_plan_to_dxf(resolved, &su, opts),
        "A-401" => Ok(compile_bathroom_details_to_dxf(resolved, opts)),
        "A-402" => Ok(compile_stair_arch_details_to_dxf(resolved, opts)),
        "A-601" => Ok(compile_door_window_schedule_to_dxf(resolved, opts)),
        "A-201" | "A-202" | "A-203" | "A-204" => compile_elevation_to_dxf(resolved, &su, opts),
        "A-301" | "A-302" => compile_section_to_dxf(resolved, &su, opts),
        "E-101" | "E-102" | "E-111" | "E-112" => compile_electrical_plan_to_dxf(resolved, &su, opts),
        "E-601" => Ok(compile_electrical_sld_to_dxf(resolved, opts)),
        "E-602" => Ok(compile_electrical_load_schedule_to_dxf(resolved, opts)),
        "SN-111" | "SN-112" | "SN-121" | "SN-122" => compile_sanitary_plan_to_dxf(resolved, &su, opts),
        "SN-601" => Ok(compile_sanitary_riser_to_dxf(resolved, opts)),
        "AC-101" | "AC-102" => compile_hvac_plan_to_dxf(resolved, &su, opts),
        "AC-601" => Ok(compile_ac_equipment_schedule_to_dxf(resolved, opts)),
        "AC-602" => Ok(compile_ac_riser_diagram_to_dxf(resolved, opts)),
        "A-101" | "A-102" => {
            let mut sorted_storeys: Vec<&crate::ast::Storey> = resolved.storeys.iter().collect();
            sorted_storeys.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
            let non_gnd: Vec<&crate::ast::Storey> = sorted_storeys
                .iter()
                .copied()
                .filter(|s| {
                    let id_l = s.id.to_ascii_lowercase();
                    !matches!(id_l.as_str(), "ground" | "gnd" | "subgrade" | "foundation" | "l0" | "s0")
                })
                .collect();
            let target = if su == "A-102" {
                non_gnd
                    .get(1)
                    .or_else(|| non_gnd.first())
                    .or_else(|| sorted_storeys.last())
                    .map(|s| s.id.as_str())
                    .unwrap_or("L2")
            } else {
                non_gnd
                    .first()
                    .or_else(|| sorted_storeys.first())
                    .map(|s| s.id.as_str())
                    .unwrap_or("L1")
            };
            let mut arch_opts = opts.clone();
            arch_opts.arch_only = true;
            let st_out = compile_storey_to_dxf(resolved, target, &arch_opts);
            Ok(DxfSheetOutput {
                sheet_id: su.clone(),
                title_th: if su == "A-101" { "แปลนพื้นชั้น 1".to_string() } else { "แปลนพื้นชั้น 2".to_string() },
                title_en: if su == "A-101" { "FLOOR PLAN 1".to_string() } else { "FLOOR PLAN 2".to_string() },
                dxf_content: st_out.dxf_content,
                stats: DxfSheetStats {
                    sheet_id: su,
                    columns: st_out.stats.columns,
                    beams: st_out.stats.beams,
                    slabs: st_out.stats.slabs,
                    walls: st_out.stats.walls,
                    openings: st_out.stats.openings,
                    roofs: st_out.stats.roofs,
                    stairs: st_out.stats.stairs,
                    spaces: st_out.stats.spaces,
                    dimensions: st_out.stats.dimensions,
                    ..DxfSheetStats::default()
                },
            })
        }
        other => Err(format!(
            "Unsupported sheet '{}'. All 42 sheets supported: A-001, A-101..102, A-110, A-121..122, A-201..204, A-301..302, A-401..402, A-601, S-001, S-101..103, S-110, S-501..503, S-505, E-001, E-101..102, E-111..112, E-601..602, SN-001, SN-111..112, SN-121..122, SN-601, AC-001, AC-101..102, AC-601..602.",
            other
        )),
    }
}

/// Compiles all 42 production DXF sheets across A, S, E, SN, and AC disciplines.
pub fn compile_default_sheets_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> Vec<DxfSheetOutput> {
    let ids = [
        "A-001", "A-101", "A-102", "A-110", "A-121", "A-122", "A-201", "A-202", "A-203", "A-204", "A-301", "A-302", "A-401", "A-402", "A-601",
        "S-001", "S-101", "S-102", "S-103", "S-110", "S-501", "S-502", "S-503", "S-505",
        "E-001", "E-101", "E-102", "E-111", "E-112", "E-601", "E-602",
        "SN-001", "SN-111", "SN-112", "SN-121", "SN-122", "SN-601",
        "AC-001", "AC-101", "AC-102", "AC-601", "AC-602",
    ];
    ids.iter()
        .filter_map(|id| compile_sheet_to_dxf(resolved, id, opts).ok())
        .collect()
}

// ===========================================================================
// SHARED PROJECTION, GRID, DATUM & COMPONENT HELPERS
// ===========================================================================

type Point2 = (f64, f64);
type Point3 = (f64, f64, f64);

#[derive(Debug, Clone)]
struct ViewBasis {
    title_th: &'static str,
    title_en: &'static str,
    /// `"x"` (looking along +/-Y) or `"y"` (looking along +/-X)
    axis: char,
    /// `+1.0` for +Y / +X, `-1.0` for -Y / -X
    look_sign: f64,
    /// `min + max` used when flipping `u` so drawing stays in positive coords
    ref_sum: f64,
    /// World Y (for `axis == 'x'`) or world X (for `axis == 'y'`) for sections
    cut_coord: Option<f64>,
}

impl ViewBasis {
    fn project(&self, x: f64, y: f64, z: f64) -> (f64, f64, f64) {
        if self.axis == 'x' {
            if self.look_sign > 0.0 {
                (x, z, y - self.cut_coord.unwrap_or(0.0))
            } else {
                (self.ref_sum - x, z, -y)
            }
        } else if self.look_sign > 0.0 {
            (self.ref_sum - y, z, x - self.cut_coord.unwrap_or(0.0))
        } else {
            (y, z, -x)
        }
    }

    fn grid_u_map(&self, resolved: &ResolvedManifest) -> Vec<(String, f64)> {
        let src = if self.axis == 'x' {
            &resolved.grids.axes_x
        } else {
            &resolved.grids.axes_y
        };
        let mut out: Vec<(String, f64)> = src
            .iter()
            .map(|(lbl, &v)| {
                let u_val = if self.axis == 'x' {
                    if self.look_sign > 0.0 { v } else { self.ref_sum - v }
                } else if self.look_sign > 0.0 {
                    self.ref_sum - v
                } else {
                    v
                };
                (lbl.clone(), u_val)
            })
            .collect();
        out.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        out
    }

    fn plane_signed_dist(&self, x: f64, y: f64) -> f64 {
        let c = self.cut_coord.unwrap_or(0.0);
        if self.axis == 'x' { y - c } else { x - c }
    }
}

fn compute_grid_bounds(resolved: &ResolvedManifest) -> (f64, f64, f64, f64) {
    let mut xs: Vec<f64> = resolved.grids.axes_x.values().copied().collect();
    let mut ys: Vec<f64> = resolved.grids.axes_y.values().copied().collect();
    if !xs.is_empty() && !ys.is_empty() {
        xs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        ys.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        return (xs[0], xs[xs.len() - 1], ys[0], ys[ys.len() - 1]);
    }
    let mut wx = Vec::new();
    let mut wy = Vec::new();
    for w in &resolved.walls {
        wx.push(w.start[0]);
        wx.push(w.end[0]);
        wy.push(w.start[1]);
        wy.push(w.end[1]);
    }
    for sl in &resolved.slabs {
        for p in &sl.boundary {
            wx.push(p[0]);
            wy.push(p[1]);
        }
    }
    if !wx.is_empty() && !wy.is_empty() {
        let x0 = wx.iter().copied().fold(f64::INFINITY, f64::min);
        let x1 = wx.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let y0 = wy.iter().copied().fold(f64::INFINITY, f64::min);
        let y1 = wy.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        return (x0, x1, y0, y1);
    }
    (0.0, 10.0, 0.0, 10.0)
}

fn build_elevation_basis(resolved: &ResolvedManifest, sheet_id: &str) -> Result<ViewBasis, String> {
    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    match sheet_id.to_ascii_uppercase().as_str() {
        "A-201" => Ok(ViewBasis {
            title_th: "รูปด้านหน้า",
            title_en: "SOUTH / FRONT ELEVATION",
            axis: 'x',
            look_sign: 1.0,
            ref_sum: gx0 + gx1,
            cut_coord: None,
        }),
        "A-202" => Ok(ViewBasis {
            title_th: "รูปด้านหลัง",
            title_en: "NORTH / REAR ELEVATION",
            axis: 'x',
            look_sign: -1.0,
            ref_sum: gx0 + gx1,
            cut_coord: None,
        }),
        "A-203" => Ok(ViewBasis {
            title_th: "รูปด้านข้างซ้าย",
            title_en: "WEST / LEFT ELEVATION",
            axis: 'y',
            look_sign: 1.0,
            ref_sum: gy0 + gy1,
            cut_coord: None,
        }),
        "A-204" => Ok(ViewBasis {
            title_th: "รูปด้านข้างขวา",
            title_en: "EAST / RIGHT ELEVATION",
            axis: 'y',
            look_sign: -1.0,
            ref_sum: gy0 + gy1,
            cut_coord: None,
        }),
        other => Err(format!("Unsupported elevation sheet '{}'. Use A-201..A-204.", other)),
    }
}

fn build_section_basis(resolved: &ResolvedManifest, sheet_id: &str) -> Result<ViewBasis, String> {
    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    let mut mid_x = 0.5 * (gx0 + gx1);
    let mut mid_y = 0.5 * (gy0 + gy1);
    // Keep section cut plane clear of structural grid axes (matches dxf_style_v2.yaml e.g. X5 + 1.50)
    if resolved.grids.axes_x.values().any(|&ax| (ax - mid_x).abs() < 0.35) && mid_x + 1.50 < gx1 - 0.35 {
        mid_x += 1.50;
    }
    if resolved.grids.axes_y.values().any(|&ay| (ay - mid_y).abs() < 0.35) && mid_y - 0.90 > gy0 + 0.35 {
        mid_y -= 0.90;
    }
    match sheet_id.to_ascii_uppercase().as_str() {
        "A-301" => Ok(ViewBasis {
            title_th: "รูปตัด A-A",
            title_en: "SECTION A-A",
            axis: 'x',
            look_sign: 1.0,
            ref_sum: gx0 + gx1,
            cut_coord: Some(mid_y),
        }),
        "A-302" => Ok(ViewBasis {
            title_th: "รูปตัด B-B",
            title_en: "SECTION B-B",
            axis: 'y',
            look_sign: 1.0,
            ref_sum: gy0 + gy1,
            cut_coord: Some(mid_x),
        }),
        other => Err(format!("Unsupported section sheet '{}'. Use A-301 or A-302.", other)),
    }
}

fn storey_elev_map(resolved: &ResolvedManifest) -> HashMap<String, f64> {
    resolved
        .storeys
        .iter()
        .map(|s| (s.id.clone(), s.elevation))
        .collect()
}

fn assign_stagger_lanes(coords: &[f64], min_gap: f64) -> Vec<usize> {
    let mut lane_last: Vec<f64> = Vec::new();
    let mut lanes = Vec::with_capacity(coords.len());
    for &c in coords {
        let mut placed = None;
        for (i, last) in lane_last.iter_mut().enumerate() {
            if c - *last >= min_gap {
                *last = c;
                placed = Some(i);
                break;
            }
        }
        match placed {
            Some(i) => lanes.push(i),
            None => {
                lane_last.push(c);
                lanes.push(lane_last.len() - 1);
            }
        }
    }
    lanes
}

fn poly_area_2d(pts: &[Point2]) -> f64 {
    if pts.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0;
    for i in 0..pts.len() {
        let (x1, y1) = pts[i];
        let (x2, y2) = pts[(i + 1) % pts.len()];
        sum += x1 * y2 - x2 * y1;
    }
    sum.abs() * 0.5
}

fn fmt_size_key(w: f64, d: f64) -> (i64, i64) {
    ((w * 1000.0).round() as i64, (d * 1000.0).round() as i64)
}

fn wall_3d_profile(wall: &ResolvedWall, storey_elevs: &HashMap<String, f64>) -> Vec<Point3> {
    let (sx, sy) = (wall.start[0], wall.start[1]);
    let (ex, ey) = (wall.end[0], wall.end[1]);
    let z0 = if wall.start[2].abs() > 1e-9 || !storey_elevs.contains_key(&wall.storey) {
        wall.start[2]
    } else {
        storey_elevs.get(&wall.storey).copied().unwrap_or(0.0)
    };
    let wlen = (ex - sx).hypot(ey - sy);
    if wlen < 1e-6 {
        return Vec::new();
    }
    let h_default = if wall.height > 0.0 { wall.height } else { 3.0 };
    let mut pts = vec![(sx, sy, z0), (ex, ey, z0)];
    if let Some(ref prof) = wall.top_profile {
        if prof.len() >= 2 {
            let mut sorted = prof.clone();
            sorted.sort_by(|a, b| b[0].partial_cmp(&a[0]).unwrap_or(std::cmp::Ordering::Equal));
            for p in sorted {
                let t = (p[0] / wlen).clamp(0.0, 1.0);
                pts.push((sx + (ex - sx) * t, sy + (ey - sy) * t, z0 + p[1].max(0.0)));
            }
            return pts;
        }
    }
    pts.push((ex, ey, z0 + h_default));
    pts.push((sx, sy, z0 + h_default));
    pts
}

fn roof_eave_bounds(rf: &ResolvedRoof) -> Option<(f64, f64, f64, f64, f64)> {
    if rf.boundary.len() < 3 {
        return None;
    }
    let bx0 = rf.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
    let bx1 = rf.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
    let by0 = rf.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let by1 = rf.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    let oh = rf.overhang;
    let (ol, or, of, ob) = if let Some(ref oe) = rf.overhang_edges {
        (oe.left, oe.right, oe.front, oe.rear)
    } else {
        (oh, oh, oh, oh)
    };
    Some((bx0 - ol, bx1 + or, by0 - of, by1 + ob, rf.elevation))
}

fn roof_3d_faces(rf: &ResolvedRoof) -> (Vec<(&'static str, Vec<Point3>)>, f64) {
    let Some((x0, x1, y0, y1, eave_z)) = roof_eave_bounds(rf) else {
        return (Vec::new(), rf.elevation);
    };
    let w = x1 - x0;
    let h = y1 - y0;
    let pitch_deg = rf.pitch_deg;
    let rtype = rf.roof_type.to_ascii_uppercase();
    let orient = match rf.ridge_orientation.as_deref().map(|s| s.to_ascii_uppercase()).as_deref() {
        Some("X") => 'X',
        Some("Y") => 'Y',
        _ => if w >= h { 'X' } else { 'Y' },
    };

    let mut faces: Vec<(&'static str, Vec<Point3>)> = Vec::new();
    if pitch_deg <= 0.1 || rtype == "FLAT" {
        faces.push((
            "slope",
            vec![(x0, y0, eave_z), (x1, y0, eave_z), (x1, y1, eave_z), (x0, y1, eave_z)],
        ));
        return (faces, eave_z);
    }

    let tan_p = pitch_deg.to_radians().tan();
    let ridge_z: f64;
    if rtype == "GABLE" {
        if orient == 'Y' {
            let xm = 0.5 * (x0 + x1);
            ridge_z = eave_z + 0.5 * w * tan_p;
            faces.push(("slope", vec![(x0, y0, eave_z), (xm, y0, ridge_z), (xm, y1, ridge_z), (x0, y1, eave_z)]));
            faces.push(("slope", vec![(x1, y0, eave_z), (x1, y1, eave_z), (xm, y1, ridge_z), (xm, y0, ridge_z)]));
            faces.push(("gable", vec![(x0, y0, eave_z), (x1, y0, eave_z), (xm, y0, ridge_z)]));
            faces.push(("gable", vec![(x0, y1, eave_z), (x1, y1, eave_z), (xm, y1, ridge_z)]));
        } else {
            let ym = 0.5 * (y0 + y1);
            ridge_z = eave_z + 0.5 * h * tan_p;
            faces.push(("slope", vec![(x0, y0, eave_z), (x1, y0, eave_z), (x1, ym, ridge_z), (x0, ym, ridge_z)]));
            faces.push(("slope", vec![(x0, y1, eave_z), (x0, ym, ridge_z), (x1, ym, ridge_z), (x1, y1, eave_z)]));
            faces.push(("gable", vec![(x0, y0, eave_z), (x0, y1, eave_z), (x0, ym, ridge_z)]));
            faces.push(("gable", vec![(x1, y0, eave_z), (x1, y1, eave_z), (x1, ym, ridge_z)]));
        }
    } else if rtype == "SHED" {
        if orient == 'Y' {
            ridge_z = eave_z + w * tan_p;
            faces.push(("slope", vec![(x0, y0, eave_z), (x1, y0, ridge_z), (x1, y1, ridge_z), (x0, y1, eave_z)]));
            faces.push(("gable", vec![(x0, y0, eave_z), (x1, y0, eave_z), (x1, y0, ridge_z)]));
            faces.push(("gable", vec![(x0, y1, eave_z), (x1, y1, eave_z), (x1, y1, ridge_z)]));
        } else {
            ridge_z = eave_z + h * tan_p;
            faces.push(("slope", vec![(x0, y0, eave_z), (x1, y0, eave_z), (x1, y1, ridge_z), (x0, y1, ridge_z)]));
            faces.push(("gable", vec![(x0, y0, eave_z), (x0, y1, eave_z), (x0, y1, ridge_z)]));
            faces.push(("gable", vec![(x1, y0, eave_z), (x1, y1, eave_z), (x1, y1, ridge_z)]));
        }
    } else {
        // HIP
        let inset = 0.5 * w.min(h);
        ridge_z = eave_z + inset * tan_p;
        if w >= h {
            let ym = 0.5 * (y0 + y1);
            let r0 = (x0 + inset, ym, ridge_z);
            let r1 = (x1 - inset, ym, ridge_z);
            faces.push(("slope", vec![(x0, y0, eave_z), (x1, y0, eave_z), r1, r0]));
            faces.push(("slope", vec![(x1, y1, eave_z), (x0, y1, eave_z), r0, r1]));
            faces.push(("slope", vec![(x0, y1, eave_z), (x0, y0, eave_z), r0]));
            faces.push(("slope", vec![(x1, y0, eave_z), (x1, y1, eave_z), r1]));
        } else {
            let xm = 0.5 * (x0 + x1);
            let r0 = (xm, y0 + inset, ridge_z);
            let r1 = (xm, y1 - inset, ridge_z);
            faces.push(("slope", vec![(x0, y0, eave_z), r0, r1, (x0, y1, eave_z)]));
            faces.push(("slope", vec![(x1, y1, eave_z), r1, r0, (x1, y0, eave_z)]));
            faces.push(("slope", vec![(x1, y0, eave_z), (x0, y0, eave_z), r0]));
            faces.push(("slope", vec![(x0, y1, eave_z), (x1, y1, eave_z), r1]));
        }
    }

    let fascia_h = 0.16;
    let ez_b = eave_z - fascia_h;
    for (a, b) in [
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    ] {
        faces.push((
            "fascia",
            vec![
                (a.0, a.1, ez_b),
                (b.0, b.1, ez_b),
                (b.0, b.1, eave_z),
                (a.0, a.1, eave_z),
            ],
        ));
    }

    (faces, ridge_z)
}

fn roof_ridge_hip_edges(rf: &ResolvedRoof) -> Vec<(Point3, Point3)> {
    let Some((x0, x1, y0, y1, eave_z)) = roof_eave_bounds(rf) else {
        return Vec::new();
    };
    let w = x1 - x0;
    let h = y1 - y0;
    if rf.pitch_deg <= 0.1 || rf.roof_type.eq_ignore_ascii_case("FLAT") {
        return Vec::new();
    }
    let tan_p = rf.pitch_deg.to_radians().tan();
    let rtype = rf.roof_type.to_ascii_uppercase();
    let orient = match rf.ridge_orientation.as_deref().map(|s| s.to_ascii_uppercase()).as_deref() {
        Some("X") => 'X',
        Some("Y") => 'Y',
        _ => if w >= h { 'X' } else { 'Y' },
    };
    let mut edges = Vec::new();
    if rtype == "GABLE" {
        if orient == 'Y' {
            let xm = 0.5 * (x0 + x1);
            let rz = eave_z + 0.5 * w * tan_p;
            edges.push(((xm, y0, rz), (xm, y1, rz)));
            edges.push(((x0, y0, eave_z), (xm, y0, rz)));
            edges.push(((x1, y0, eave_z), (xm, y0, rz)));
            edges.push(((x0, y1, eave_z), (xm, y1, rz)));
            edges.push(((x1, y1, eave_z), (xm, y1, rz)));
        } else {
            let ym = 0.5 * (y0 + y1);
            let rz = eave_z + 0.5 * h * tan_p;
            edges.push(((x0, ym, rz), (x1, ym, rz)));
            edges.push(((x0, y0, eave_z), (x0, ym, rz)));
            edges.push(((x0, y1, eave_z), (x0, ym, rz)));
            edges.push(((x1, y0, eave_z), (x1, ym, rz)));
            edges.push(((x1, y1, eave_z), (x1, ym, rz)));
        }
    } else if rtype == "HIP" {
        let inset = 0.5 * w.min(h);
        let rz = eave_z + inset * tan_p;
        if w >= h {
            let ym = 0.5 * (y0 + y1);
            let r0 = (x0 + inset, ym, rz);
            let r1 = (x1 - inset, ym, rz);
            edges.push((r0, r1));
            edges.push(((x0, y0, eave_z), r0));
            edges.push(((x0, y1, eave_z), r0));
            edges.push(((x1, y0, eave_z), r1));
            edges.push(((x1, y1, eave_z), r1));
        } else {
            let xm = 0.5 * (x0 + x1);
            let r0 = (xm, y0 + inset, rz);
            let r1 = (xm, y1 - inset, rz);
            edges.push((r0, r1));
            edges.push(((x0, y0, eave_z), r0));
            edges.push(((x1, y0, eave_z), r0));
            edges.push(((x0, y1, eave_z), r1));
            edges.push(((x1, y1, eave_z), r1));
        }
    }
    edges
}

fn roof_surface_z_at(rf: &ResolvedRoof, x: f64, y: f64) -> Option<f64> {
    let (x0, x1, y0, y1, eave_z) = roof_eave_bounds(rf)?;
    if x < x0 - 0.05 || x > x1 + 0.05 || y < y0 - 0.05 || y > y1 + 0.05 {
        return None;
    }
    let tan_p = rf.pitch_deg.to_radians().tan();
    if rf.pitch_deg <= 0.1 || rf.roof_type.eq_ignore_ascii_case("FLAT") {
        return Some(eave_z);
    }
    let w = x1 - x0;
    let h = y1 - y0;
    let rtype = rf.roof_type.to_ascii_uppercase();
    let orient = match rf.ridge_orientation.as_deref().map(|s| s.to_ascii_uppercase()).as_deref() {
        Some("X") => 'X',
        Some("Y") => 'Y',
        _ => if w >= h { 'X' } else { 'Y' },
    };
    if rtype == "GABLE" {
        let d = if orient == 'Y' { (x - x0).min(x1 - x) } else { (y - y0).min(y1 - y) };
        Some(eave_z + d.max(0.0) * tan_p)
    } else if rtype == "SHED" {
        let d = if orient == 'Y' { x - x0 } else { y - y0 };
        Some(eave_z + d.max(0.0) * tan_p)
    } else {
        let d = (x - x0).min(x1 - x).min(y - y0).min(y1 - y);
        Some(eave_z + d.max(0.0) * tan_p)
    }
}

fn column_roof_cap_z(cx: f64, cy: f64, roofs: &[ResolvedRoof]) -> Option<f64> {
    let mut best: Option<f64> = None;
    for rf in roofs {
        if let Some(z) = roof_surface_z_at(rf, cx, cy) {
            best = Some(match best {
                Some(b) => b.min(z),
                None => z,
            });
        }
    }
    best
}

fn roof_tile_course_lines(face_pts: &[Point3], spacing_m: f64) -> Vec<(Point3, Point3)> {
    if face_pts.len() < 3 || spacing_m <= 0.05 {
        return Vec::new();
    }
    let z_min = face_pts.iter().map(|p| p.2).fold(f64::INFINITY, f64::min);
    let z_max = face_pts.iter().map(|p| p.2).fold(f64::NEG_INFINITY, f64::max);
    if z_max - z_min < 0.25 {
        return Vec::new();
    }
    let mut lines = Vec::new();
    let step_z = spacing_m * 0.42;
    let mut z = z_min + step_z;
    while z < z_max - 0.05 {
        let mut hits: Vec<Point3> = Vec::new();
        for i in 0..face_pts.len() {
            let a = face_pts[i];
            let b = face_pts[(i + 1) % face_pts.len()];
            if (a.2 <= z && b.2 >= z) || (b.2 <= z && a.2 >= z) {
                let dz = b.2 - a.2;
                if dz.abs() > 1e-6 {
                    let t = ((z - a.2) / dz).clamp(0.0, 1.0);
                    hits.push((a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t, z));
                }
            }
        }
        if hits.len() >= 2 {
            lines.push((hits[0], hits[hits.len() - 1]));
        }
        z += step_z;
    }
    lines
}

fn is_exhaust_fan_opening(op: &ResolvedOpening) -> bool {
    let t = op.tag.to_ascii_uppercase();
    t.contains("FAN") || t.contains("EXHAUST") || t.contains("EF-") || t.starts_with("EF")
}

fn is_exterior_wall_candidate(w: &ResolvedWall) -> bool {
    let tu = w.tag.to_ascii_uppercase();
    let mu = w.material.to_ascii_uppercase();
    if tu.contains("FENCE") || tu.contains("GATE") {
        return false;
    }
    if tu.contains("-EXT-")
        || tu.contains("EXT_")
        || tu.contains("GABLE")
        || tu.contains("PARAPET")
        || tu.contains("FACADE")
        || mu.contains("EXT")
    {
        return true;
    }
    if w.top_profile.is_some() {
        return true;
    }
    !tu.contains("INT")
}

fn build_opening_code_map(openings: &[ResolvedOpening]) -> HashMap<String, String> {
    let mut doors: HashMap<(i64, i64, String), Vec<String>> = HashMap::new();
    let mut wins: HashMap<(i64, i64, String), Vec<String>> = HashMap::new();
    let mut fans: HashMap<(i64, i64, String), Vec<String>> = HashMap::new();
    for op in openings {
        if op.tag.is_empty() || op.tag.to_ascii_uppercase().contains("GATE") {
            continue;
        }
        let (w_mm, h_mm) = fmt_size_key(op.width, op.height);
        let op_type = op.operation_type.clone().unwrap_or_default().to_ascii_uppercase();
        let key = (w_mm, h_mm, op_type);
        if is_exhaust_fan_opening(op) {
            fans.entry(key).or_default().push(op.tag.clone());
        } else if op.class.eq_ignore_ascii_case("IfcDoor") {
            doors.entry(key).or_default().push(op.tag.clone());
        } else {
            wins.entry(key).or_default().push(op.tag.clone());
        }
    }
    let mut map = HashMap::new();
    for (pfx, bucket) in [("D", doors), ("W", wins), ("EF", fans)] {
        let mut keys: Vec<_> = bucket.keys().cloned().collect();
        keys.sort_by(|a, b| b.0.cmp(&a.0).then(b.1.cmp(&a.1)).then(a.2.cmp(&b.2)));
        for (idx, k) in keys.into_iter().enumerate() {
            let code = format!("{}{}", pfx, idx + 1);
            if let Some(tags) = bucket.get(&k) {
                for t in tags {
                    map.insert(t.clone(), code.clone());
                }
            }
        }
    }
    map
}

fn draw_double_line_strip(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    a: Point2,
    b: Point2,
    width: f64,
    layer: &str,
    use_wipeout: bool,
    wipeout_count: &mut usize,
) {
    let dx = b.0 - a.0;
    let dy = b.1 - a.1;
    let len = dx.hypot(dy);
    if len < 1e-6 {
        return;
    }
    let nx = -dy / len * (width * 0.5);
    let ny = dx / len * (width * 0.5);
    let pts = vec![
        (a.0 + nx, a.1 + ny),
        (b.0 + nx, b.1 + ny),
        (b.0 - nx, b.1 - ny),
        (a.0 - nx, a.1 - ny),
    ];
    if use_wipeout {
        write_wipeout(entities, hgen, owner, layer, &pts);
        *wipeout_count += 1;
    }
    write_lwpolyline(entities, hgen, owner, layer, &pts, true);
}

fn draw_glass_sheen(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    cx: f64,
    cy: f64,
    sz: f64,
    layer: &str,
) {
    let d1 = sz * 0.65;
    let d2 = sz * 0.35;
    write_line(entities, hgen, owner, layer, cx - d1, cy - d1 * 0.55, cx + d1 * 0.25, cy + d1 * 0.70);
    write_line(entities, hgen, owner, layer, cx - d2 * 0.2, cy - d2 * 0.85, cx + d2 * 1.15, cy + d2 * 0.50);
}

fn draw_half_arrow(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    cx: f64,
    cy: f64,
    len: f64,
    dir_x: f64,
    layer: &str,
) {
    let x0 = cx - dir_x * len * 0.5;
    let x1 = cx + dir_x * len * 0.5;
    write_line(entities, hgen, owner, layer, x0, cy, x1, cy);
    let b = len * 0.22;
    write_line(entities, hgen, owner, layer, x1, cy, x1 - dir_x * b, cy - b * 0.55);
}

fn normalize_opening_kind(op: &ResolvedOpening) -> &'static str {
    let ot = op.operation_type.clone().unwrap_or_default().to_ascii_uppercase();
    let tag = op.tag.to_ascii_uppercase();
    let combined = format!("{} {}", ot, tag);
    if combined.contains("BIFOLD") || combined.contains("FOLD") {
        "BIFOLD"
    } else if combined.contains("BYPASS") {
        "SLIDING_BYPASS"
    } else if combined.contains("SLID") {
        "SLIDING"
    } else if combined.contains("LOUV") {
        "LOUVER"
    } else if combined.contains("AWN") || combined.contains("TOP_HUNG") {
        "AWNING"
    } else if combined.contains("PIVOT") {
        "PIVOT"
    } else if combined.contains("FIX") || combined.contains("PICTURE") || combined.contains("DOUBLE_PANEL") {
        "FIXED"
    } else if op.class.eq_ignore_ascii_case("IfcWindow") {
        "FIXED"
    } else {
        "SWING"
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_opening_projected(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    style: &str,
    op: &ResolvedOpening,
    basis: &ViewBasis,
    open_layer: &str,
    fine_layer: &str,
    lbl_layer: &str,
    u: f64,
    anno_scale: f64,
    code_label: Option<&str>,
    bbox: &mut BBox2D,
) {
    let (px, py, pz) = (op.position[0], op.position[1], op.position[2]);
    let w = if op.width > 0.0 { op.width } else { 0.9 };
    let h = if op.height > 0.0 { op.height } else { 2.0 };
    let rad = op.rotation_deg.to_radians();
    let dx = rad.cos() * w * 0.5;
    let dy = rad.sin() * w * 0.5;
    let p_l = basis.project(px - dx, py - dy, pz);
    let p_r = basis.project(px + dx, py + dy, pz);
    let u0 = p_l.0.min(p_r.0);
    let u1 = p_l.0.max(p_r.0);
    if u1 - u0 < 0.08 {
        return;
    }
    let x0 = u0 * u;
    let x1 = u1 * u;
    let y0 = pz * u;
    let y1 = (pz + h) * u;
    let pw = x1 - x0;
    let ph = y1 - y0;
    let is_door = op.class.eq_ignore_ascii_case("IfcDoor");
    let op_u = op.operation_type.clone().unwrap_or_default().to_ascii_uppercase();
    let fw = (0.05 * u).min(pw * 0.14).min(ph * 0.14);

    if is_exhaust_fan_opening(op) {
        let cx = 0.5 * (x0 + x1);
        let cz = 0.5 * (y0 + y1);
        let hw = pw * 0.5;
        let hh = ph * 0.5;
        let outer = rect_pts_2d(cx - hw, cz - hh, cx + hw, cz + hh);
        write_wipeout(entities, hgen, owner, open_layer, &outer);
        write_lwpolyline(entities, hgen, owner, open_layer, &outer, true);
        let r_fan = hw.min(hh) * 0.72;
        write_circle(entities, hgen, owner, open_layer, cx, cz, r_fan);
        for ang in [45.0_f64, 135.0, 225.0, 315.0] {
            let rad_b = ang.to_radians();
            write_line(entities, hgen, owner, fine_layer, cx, cz, cx + r_fan * 0.85 * rad_b.cos(), cz + r_fan * 0.85 * rad_b.sin());
        }
        let ext = 0.08 * u;
        write_line_lt(entities, hgen, owner, fine_layer, cx - hw - ext, cz, cx + hw + ext, cz, "CENTER");
        write_line_lt(entities, hgen, owner, fine_layer, cx, cz - hh - ext, cx, cz + hh + ext, "CENTER");
        if code_label.is_some() {
            let txt_h = 122.0 * anno_scale;
            let land_x = cx - 0.85 * u;
            let land_y = cz + 0.50 * u;
            let shoulder_x = land_x - 0.40 * u;
            write_circle(entities, hgen, owner, lbl_layer, cx - hw * 0.7, cz + hh * 0.7, 0.03 * u);
            write_lwpolyline(entities, hgen, owner, lbl_layer, &[(cx - hw * 0.7, cz + hh * 0.7), (land_x, land_y), (shoulder_x, land_y)], false);
            write_text_aligned(entities, hgen, owner, lbl_layer, style, shoulder_x - 0.06 * u, land_y, txt_h, "พัดลมดูดอากาศ", 2, 1);
        }
        bbox.include(x0, y0);
        bbox.include(x1, y1);
        return;
    }

    // Outer frame
    write_lwpolyline(entities, hgen, owner, open_layer, &rect_pts_2d(x0, y0, x1, y1), true);
    bbox.include(x0, y0);
    bbox.include(x1, y1);

    // Inner sash frame
    let ix0 = x0 + fw;
    let ix1 = x1 - fw;
    let iy0 = y0 + if is_door { 0.0 } else { fw };
    let iy1 = y1 - fw;
    let iw = ix1 - ix0;
    let ih = iy1 - iy0;
    if iw > 1e-3 && ih > 1e-3 {
        write_lwpolyline(entities, hgen, owner, open_layer, &rect_pts_2d(ix0, iy0, ix1, iy1), true);
        let sheen_sz = iw.min(ih) * 0.16;
        let sheen_sz = sheen_sz.min(0.16 * u).max(0.06 * u);
        let kind = normalize_opening_kind(op);

        match kind {
            "SWING" => {
                if op_u.contains("DOUBLE") && is_door {
                    let mid = 0.5 * (ix0 + ix1);
                    write_line(entities, hgen, owner, open_layer, mid, iy0, mid, iy1);
                    for (px0, px1, hl) in [(ix0, mid, true), (mid, ix1, false)] {
                        let (hx, lx) = if hl { (px0, px1) } else { (px1, px0) };
                        let my = 0.5 * (iy0 + iy1);
                        write_line_lt(entities, hgen, owner, fine_layer, hx, iy0, lx, my, "DASHED");
                        write_line_lt(entities, hgen, owner, fine_layer, hx, iy1, lx, my, "DASHED");
                        draw_glass_sheen(entities, hgen, owner, 0.5 * (px0 + px1), my, sheen_sz * 0.85, fine_layer);
                    }
                } else {
                    let swing_left = op_u.contains("LEFT");
                    let (hx, lx) = if swing_left { (ix0, ix1) } else { (ix1, ix0) };
                    let my = 0.5 * (iy0 + iy1);
                    write_line_lt(entities, hgen, owner, fine_layer, hx, iy0, lx, my, "DASHED");
                    write_line_lt(entities, hgen, owner, fine_layer, hx, iy1, lx, my, "DASHED");
                    draw_glass_sheen(entities, hgen, owner, 0.5 * (ix0 + ix1), my, sheen_sz, fine_layer);
                }
            }
            "SLIDING" => {
                let n = if iw >= 2.2 * u { 4usize } else { 2usize };
                let leaf_w = iw / n as f64;
                for i in 0..n {
                    let px0 = ix0 + leaf_w * i as f64;
                    let px1 = px0 + leaf_w;
                    if i > 0 {
                        write_line(entities, hgen, owner, open_layer, px0, iy0, px0, iy1);
                    }
                    let sf = (fw * 0.55).min(leaf_w * 0.12);
                    write_lwpolyline(entities, hgen, owner, fine_layer, &rect_pts_2d(px0 + sf, iy0 + sf, px1 - sf, iy1 - sf), true);
                    let cx = 0.5 * (px0 + px1);
                    let cy = 0.5 * (iy0 + iy1);
                    draw_glass_sheen(entities, hgen, owner, cx, cy, sheen_sz.min(leaf_w * 0.22), fine_layer);
                    if n >= 4 {
                        if i == 1 {
                            draw_half_arrow(entities, hgen, owner, cx, cy - sheen_sz * 1.15, leaf_w * 0.30, -1.0, fine_layer);
                        } else if i == n - 2 {
                            draw_half_arrow(entities, hgen, owner, cx, cy - sheen_sz * 1.15, leaf_w * 0.30, 1.0, fine_layer);
                        }
                    } else if i == 0 {
                        draw_half_arrow(entities, hgen, owner, cx, cy - sheen_sz * 1.10, leaf_w * 0.34, 1.0, fine_layer);
                    }
                }
            }
            "AWNING" => {
                let n = if iw >= 1.5 * u { 3usize } else { 1usize };
                let bw = iw / n as f64;
                for i in 0..n {
                    let bx0 = ix0 + bw * i as f64;
                    let bx1 = bx0 + bw;
                    if i > 0 {
                        write_line(entities, hgen, owner, open_layer, bx0, iy0, bx0, iy1);
                    }
                    let mid_x = 0.5 * (bx0 + bx1);
                    write_line_lt(entities, hgen, owner, fine_layer, bx0, iy1, mid_x, iy0, "DASHED");
                    write_line_lt(entities, hgen, owner, fine_layer, bx1, iy1, mid_x, iy0, "DASHED");
                    draw_glass_sheen(entities, hgen, owner, mid_x, 0.5 * (iy0 + iy1), sheen_sz * 0.85, fine_layer);
                }
            }
            "LOUVER" => {
                let n = if iw >= 0.9 * u { 2usize } else { 1usize };
                let bw = iw / n as f64;
                let step = (0.09 * u).max(ih / 12.0);
                for i in 0..n {
                    let bx0 = ix0 + bw * i as f64;
                    let bx1 = bx0 + bw;
                    if i > 0 {
                        write_line(entities, hgen, owner, open_layer, bx0, iy0, bx0, iy1);
                    }
                    let mut yy = iy0 + step;
                    while yy < iy1 - step * 0.35 {
                        write_line(entities, hgen, owner, fine_layer, bx0, yy, bx1, yy);
                        yy += step;
                    }
                }
            }
            _ => {
                // FIXED / BIFOLD / default
                draw_glass_sheen(entities, hgen, owner, 0.5 * (ix0 + ix1), 0.5 * (iy0 + iy1), sheen_sz, fine_layer);
                if code_label.is_some() && !is_door && iw >= 0.45 * u && ih >= 0.45 * u {
                    let fix_h = 115.0 * anno_scale;
                    write_text_aligned(
                        entities, hgen, owner, lbl_layer, style,
                        ix1 - 0.08 * u, iy0 + 0.08 * u, fix_h, "FIX", 2, 1,
                    );
                }
            }
        }
    }

    // Window sill extension
    if !is_door {
        let sill_ext = 0.06 * u;
        write_line(entities, hgen, owner, open_layer, x0 - sill_ext, y0, x1 + sill_ext, y0);
    }

    // Circular short door/window badge (D1, D2, W1...) with WIPEOUT
    if let Some(code) = code_label {
        if !code.is_empty() && pw >= 0.40 * u && ph >= 0.50 * u {
            let th = 145.0 * anno_scale;
            let badge_r = (th * 1.05).max(th * (0.42 * code.len() as f64 + 0.45));
            let cy = if is_door { y1 - fw - badge_r * 1.45 } else { 0.5 * (y0 + y1) };
            let mut cx = 0.5 * (x0 + x1);
            if (!is_door && pw >= 1.1 * u) || op_u.contains("DOUBLE") || op_u.contains("SLID") {
                cx = x0 + pw * 0.28;
            }
            let circ_pts: Vec<Point2> = (0..12)
                .map(|i| {
                    let a = (i as f64 * 30.0).to_radians();
                    (cx + badge_r * a.cos(), cy + badge_r * a.sin())
                })
                .collect();
            write_wipeout(entities, hgen, owner, lbl_layer, &circ_pts);
            write_circle(entities, hgen, owner, lbl_layer, cx, cy, badge_r);
            write_text_centered(entities, hgen, owner, lbl_layer, style, cx, cy, th, code);
        }
    }
}

fn rect_pts_2d(x0: f64, y0: f64, x1: f64, y1: f64) -> Vec<Point2> {
    vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
}

#[allow(clippy::too_many_arguments)]
fn draw_railing_projected(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    rl: &ResolvedRailing,
    basis: &ViewBasis,
    rail_layer: &str,
    fine_layer: &str,
    u: f64,
    wipeout_count: &mut usize,
) {
    if !rl.posts.is_empty() {
        let mut u_min = f64::INFINITY;
        let mut u_max = f64::NEG_INFINITY;
        let mut z_min = f64::INFINITY;
        let mut z_max = f64::NEG_INFINITY;
        for &(p0, p1) in &rl.posts {
            let a = basis.project(p0[0], p0[1], p0[2]);
            let b = basis.project(p1[0], p1[1], p1[2]);
            u_min = u_min.min(a.0);
            u_max = u_max.max(a.0);
            z_min = z_min.min(a.1.min(b.1));
            z_max = z_max.max(a.1.max(b.1));
        }
        let span_m = u_max - u_min;
        let height_m = z_max - z_min;
        if span_m >= 0.12 && height_m >= 0.2 {
            let u0 = u_min * u;
            let u1 = u_max * u;
            let z_base = z_min * u;
            let z_top = z_max * u;
            let span = u1 - u0;
            let height = z_top - z_base;
            let post_w = 0.045 * u;
            let rail_h = 0.050 * u;
            let mid_h = 0.030 * u;
            let ext_l = u0 - post_w * 0.5;
            let ext_r = u1 + post_w * 0.5;

            let top_pts = rect_pts_2d(ext_l, z_top - rail_h, ext_r, z_top);
            write_wipeout(entities, hgen, owner, rail_layer, &top_pts);
            *wipeout_count += 1;
            write_lwpolyline(entities, hgen, owner, rail_layer, &top_pts, true);

            let bot_pts = rect_pts_2d(ext_l, z_base, ext_r, z_base + mid_h);
            write_lwpolyline(entities, hgen, owner, rail_layer, &bot_pts, true);

            // 2 mid-rails at 0.36 and 0.68 height
            for frac in [0.36, 0.68] {
                let zm = z_base + height * frac;
                let mr = rect_pts_2d(u0, zm - mid_h * 0.4, u1, zm + mid_h * 0.4);
                write_lwpolyline(entities, hgen, owner, fine_layer, &mr, true);
            }

            // Structural posts spaced ~0.90m
            let n_posts = ((span / (0.90 * u)).round() as usize + 1).max(2);
            let post_xs: Vec<f64> = (0..n_posts)
                .map(|i| u0 + span * (i as f64 / (n_posts - 1) as f64))
                .collect();

            // Vertical balusters spaced 0.15m between posts
            let bal_step = 0.15 * u;
            let mut bx = u0 + bal_step;
            while bx < u1 - bal_step * 0.5 {
                if post_xs.iter().all(|&px| (bx - px).abs() > post_w * 0.8) {
                    write_line(entities, hgen, owner, fine_layer, bx, z_base + mid_h, bx, z_top - rail_h);
                }
                bx += bal_step;
            }

            // Posts drawn on top with WIPEOUT
            for px in post_xs {
                let p_pts = rect_pts_2d(px - post_w * 0.5, z_base, px + post_w * 0.5, z_top - rail_h);
                write_wipeout(entities, hgen, owner, rail_layer, &p_pts);
                *wipeout_count += 1;
                write_lwpolyline(entities, hgen, owner, rail_layer, &p_pts, true);
            }
            return;
        }
    }

    for &(p0, p1) in &rl.posts {
        let a = basis.project(p0[0], p0[1], p0[2]);
        let b = basis.project(p1[0], p1[1], p1[2]);
        if (b.0 - a.0).hypot(b.1 - a.1) > 1e-4 {
            write_line(entities, hgen, owner, rail_layer, a.0 * u, a.1 * u, b.0 * u, b.1 * u);
        }
    }
    for &(r0, r1) in &rl.rails {
        let a = basis.project(r0[0], r0[1], r0[2]);
        let b = basis.project(r1[0], r1[1], r1[2]);
        if (b.0 - a.0).hypot(b.1 - a.1) > 1e-4 {
            write_line(entities, hgen, owner, rail_layer, a.0 * u, a.1 * u, b.0 * u, b.1 * u);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_ground_line(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    style: &str,
    u_min_m: f64,
    u_max_m: f64,
    ground_z_m: f64,
    u: f64,
    anno_scale: f64,
    bbox: &mut BBox2D,
) {
    let x0 = (u_min_m - 2.2) * u;
    let x1 = (u_max_m + 2.2) * u;
    let gy = ground_z_m * u;
    write_line(entities, hgen, owner, "A-GL", x0, gy, x1, gy);
    let d = 0.35 * u;
    let step = 0.45 * u;
    let mut xx = x0;
    while xx + d <= x1 {
        write_line(entities, hgen, owner, "S-SOIL", xx, gy, xx - d * 0.65, gy - d);
        xx += step;
    }
    let lbl_h = 160.0 * anno_scale;
    write_text_aligned(
        entities, hgen, owner, "A-ANNO-TEXT", style,
        (u_min_m - 2.0) * u,
        gy - d - lbl_h * 0.85,
        lbl_h,
        &format!("GL {:+.2}", ground_z_m),
        0, 3,
    );
    bbox.include(x0, gy - d - lbl_h * 1.6);
    bbox.include(x1, gy);
}

#[allow(clippy::too_many_arguments)]
fn draw_datum_levels_and_height_dims(
    entities: &mut String,
    dim_blocks: &mut Vec<DimBlockDef>,
    dim_counter: &mut usize,
    hgen: &mut HandleGen,
    owner: &str,
    style: &str,
    resolved: &ResolvedManifest,
    basis: &ViewBasis,
    u_min_m: f64,
    u_max_m: f64,
    ridge_z_m: Option<f64>,
    lowest_z_m: f64,
    u: f64,
    anno_scale: f64,
    opts: &DxfOptions,
    bbox: &mut BBox2D,
) {
    let bubble_h = 250.0 * anno_scale;
    let dim_h = 200.0 * anno_scale;
    let lbl_h = dim_h * 0.82;

    let mut storeys_sorted = resolved.storeys.clone();
    storeys_sorted.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));

    let mut levels: Vec<(f64, String)> = Vec::new();
    for st in &storeys_sorted {
        if !levels.iter().any(|(ev, _)| (ev - st.elevation).abs() < 0.02) {
            let lbl = if !st.id.is_empty() { st.id.clone() } else { st.name.clone() };
            levels.push((st.elevation, lbl));
        }
    }
    if let Some(rz) = ridge_z_m {
        if levels.is_empty() || rz > levels.last().unwrap().0 + 0.15 {
            levels.push((rz, "ยอดหลังคา (RIDGE)".to_string()));
        }
    }
    levels.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));

    let highest_storey_top = storeys_sorted
        .iter()
        .map(|s| s.elevation + s.height.max(0.0))
        .fold(6.0_f64, f64::max);
    let top_ref_z = levels
        .last()
        .map(|l| l.0)
        .unwrap_or(6.0)
        .max(ridge_z_m.unwrap_or(0.0))
        .max(highest_storey_top);
    let top_z_m = top_ref_z + 1.15;
    let bot_z_m = lowest_z_m.min(0.0) - 0.55;

    // Vertical grid lines + staggered bubbles
    let u_map = basis.grid_u_map(resolved);
    if !u_map.is_empty() {
        let max_lbl_len = u_map.iter().map(|(l, _)| l.len()).max().unwrap_or(2) as f64;
        let uniform_br = (350.0 * anno_scale).max(bubble_h * (0.42 * max_lbl_len + 0.55));
        let coords: Vec<f64> = u_map.iter().map(|(_, um)| um * u).collect();
        let lanes = assign_stagger_lanes(&coords, 2.25 * uniform_br);
        let bubble_step = 2.35 * uniform_br;
        for ((lbl, um), lane) in u_map.iter().zip(lanes.into_iter()) {
            let x = um * u;
            let by = top_z_m * u + uniform_br + (lane as f64) * bubble_step;
            write_line_lt(entities, hgen, owner, "A-GRID", x, bot_z_m * u, x, by - uniform_br, "CENTER");
            write_circle(entities, hgen, owner, "A-GRID", x, by, uniform_br);
            write_text_centered(entities, hgen, owner, "A-GRID", style, x, by, bubble_h, lbl);
            bbox.include(x - uniform_br, by + uniform_br);
            bbox.include(x + uniform_br, by + uniform_br);
        }
    }

    // Horizontal datum level lines + triangles + labels
    let line_x0 = (u_min_m - 2.6) * u;
    let line_x1 = (u_max_m + 1.8) * u;
    let tri_h = 0.28 * u;
    let tri_w = 0.34 * u;
    let mut prev_y_txt: Option<f64> = None;
    for (ev, name) in &levels {
        let yy = ev * u;
        write_line_lt(entities, hgen, owner, "A-GRID", line_x0, yy, line_x1, yy, "CENTER");
        let tx = line_x0 + tri_w * 0.5;
        write_lwpolyline(
            entities, hgen, owner, "A-ANNO-TEXT",
            &[(tx, yy), (tx - tri_w * 0.5, yy + tri_h), (tx + tri_w * 0.5, yy + tri_h)],
            true,
        );
        write_line(entities, hgen, owner, "A-ANNO-TEXT", tx - tri_w * 0.8, yy, tx + tri_w * 1.4, yy);
        let mut txt_y = yy + tri_h * 0.45;
        if let Some(prev) = prev_y_txt {
            if txt_y - prev < lbl_h * 1.35 {
                txt_y = prev + lbl_h * 1.35;
            }
        }
        prev_y_txt = Some(txt_y);
        let sign_str = if ev.abs() < 0.005 { "±0.00".to_string() } else { format!("{:+.2}", ev) };
        write_text_aligned(
            entities, hgen, owner, "A-ANNO-TEXT", style,
            line_x0 - 0.18 * u, txt_y, lbl_h,
            &format!("{} {}", name, sign_str),
            2, 2,
        );
        bbox.include(line_x0 - 2.2 * u, yy);
        bbox.include(line_x1, yy);
    }

    // Tier 1 & Tier 2 vertical height dimensions
    if opts.include_dimensions && levels.len() >= 2 {
        let anchor_x = (u_max_m + 1.2) * u;
        let tier1_x = (u_max_m + 2.4) * u;
        let tier2_x = tier1_x + dim_h * 3.8;
        for i in 0..levels.len() - 1 {
            let z0 = levels[i].0 * u;
            let z1 = levels[i + 1].0 * u;
            if z1 - z0 > 0.05 * u {
                *dim_counter += 1;
                emit_linear_dimension(
                    entities, dim_blocks, hgen, owner, "A-ANNO-DIMS", style,
                    *dim_counter, (anchor_x, z0), (anchor_x, z1), (tier1_x, z0),
                    true, anno_scale, opts.units,
                );
            }
        }
        let z_bot = levels.first().unwrap().0 * u;
        let z_top = levels.last().unwrap().0 * u;
        if z_top - z_bot > 0.05 * u {
            *dim_counter += 1;
            emit_linear_dimension(
                entities, dim_blocks, hgen, owner, "A-ANNO-DIMS", style,
                *dim_counter, (anchor_x, z_bot), (anchor_x, z_top), (tier2_x, z_bot),
                true, anno_scale, opts.units,
            );
        }
        bbox.include(tier2_x + dim_h * 2.0, z_bot);
        bbox.include(tier2_x + dim_h * 2.0, z_top);
    }
}

fn intersect_2d_lines(p1: Point2, d1: Point2, p2: Point2, d2: Point2) -> Option<Point2> {
    let det = d1.0 * d2.1 - d1.1 * d2.0;
    if det.abs() < 1e-8 {
        return None;
    }
    let dx = p2.0 - p1.0;
    let dy = p2.1 - p1.1;
    let t = (dx * d2.1 - dy * d2.0) / det;
    Some((p1.0 + d1.0 * t, p1.1 + d1.1 * t))
}

#[allow(clippy::too_many_arguments)]
fn chain_and_offset_polylines(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    segments_2d: &[(Point2, Point2)],
    width: f64,
    layer: &str,
    u: f64,
    wipeout_count: &mut usize,
) {
    if segments_2d.is_empty() || width <= 1e-5 {
        return;
    }
    let tol = 0.08 * u;
    let hw = width * 0.5;
    let mut remaining: Vec<(Point2, Point2)> = Vec::new();
    for &(a, b) in segments_2d {
        if (b.0 - a.0).hypot(b.1 - a.1) < 0.05 * u {
            continue;
        }
        let dup = remaining.iter().any(|&(ua, ub)| {
            ((a.0 - ua.0).hypot(a.1 - ua.1) < 1e-2 && (b.0 - ub.0).hypot(b.1 - ub.1) < 1e-2)
                || ((a.0 - ub.0).hypot(a.1 - ub.1) < 1e-2 && (b.0 - ua.0).hypot(b.1 - ua.1) < 1e-2)
        });
        if !dup {
            remaining.push((a, b));
        }
    }

    let mut chains: Vec<Vec<Point2>> = Vec::new();
    while !remaining.is_empty() {
        let (sa, sb) = remaining.remove(0);
        let mut chain = vec![sa, sb];
        let mut extended = true;
        while extended {
            extended = false;
            let last = *chain.last().unwrap();
            let first = chain[0];
            for i in 0..remaining.len() {
                let (pa, pb) = remaining[i];
                if (pa.0 - last.0).hypot(pa.1 - last.1) <= tol {
                    chain.push(pb);
                    remaining.remove(i);
                    extended = true;
                    break;
                }
                if (pb.0 - last.0).hypot(pb.1 - last.1) <= tol {
                    chain.push(pa);
                    remaining.remove(i);
                    extended = true;
                    break;
                }
                if (pb.0 - first.0).hypot(pb.1 - first.1) <= tol {
                    chain.insert(0, pa);
                    remaining.remove(i);
                    extended = true;
                    break;
                }
                if (pa.0 - first.0).hypot(pa.1 - first.1) <= tol {
                    chain.insert(0, pb);
                    remaining.remove(i);
                    extended = true;
                    break;
                }
            }
        }
        chains.push(chain);
    }

    for pts in chains {
        if pts.len() < 2 {
            continue;
        }
        let mut segs_u: Vec<Point2> = Vec::with_capacity(pts.len() - 1);
        let mut segs_n: Vec<Point2> = Vec::with_capacity(pts.len() - 1);
        for i in 0..pts.len() - 1 {
            let dx = pts[i + 1].0 - pts[i].0;
            let dy = pts[i + 1].1 - pts[i].1;
            let ln = dx.hypot(dy);
            let uv = if ln > 1e-9 { (dx / ln, dy / ln) } else { (1.0, 0.0) };
            segs_u.push(uv);
            segs_n.push((-uv.1, uv.0));
        }
        let mut left_side = Vec::with_capacity(pts.len());
        let mut right_side = Vec::with_capacity(pts.len());
        for (i, &p) in pts.iter().enumerate() {
            if i == 0 {
                let n0 = segs_n[0];
                left_side.push((p.0 + n0.0 * hw, p.1 + n0.1 * hw));
                right_side.push((p.0 - n0.0 * hw, p.1 - n0.1 * hw));
            } else if i == pts.len() - 1 {
                let n1 = segs_n[segs_n.len() - 1];
                left_side.push((p.0 + n1.0 * hw, p.1 + n1.1 * hw));
                right_side.push((p.0 - n1.0 * hw, p.1 - n1.1 * hw));
            } else {
                let (u_prev, n_prev) = (segs_u[i - 1], segs_n[i - 1]);
                let (u_next, n_next) = (segs_u[i], segs_n[i]);
                let il = intersect_2d_lines(
                    (p.0 + n_prev.0 * hw, p.1 + n_prev.1 * hw), u_prev,
                    (p.0 + n_next.0 * hw, p.1 + n_next.1 * hw), u_next,
                );
                let ir = intersect_2d_lines(
                    (p.0 - n_prev.0 * hw, p.1 - n_prev.1 * hw), u_prev,
                    (p.0 - n_next.0 * hw, p.1 - n_next.1 * hw), u_next,
                );
                left_side.push(match il {
                    Some(pt) if (pt.0 - p.0).hypot(pt.1 - p.1) <= width * 2.4 => pt,
                    _ => (p.0 + n_prev.0 * hw, p.1 + n_prev.1 * hw),
                });
                right_side.push(match ir {
                    Some(pt) if (pt.0 - p.0).hypot(pt.1 - p.1) <= width * 2.4 => pt,
                    _ => (p.0 - n_prev.0 * hw, p.1 - n_prev.1 * hw),
                });
            }
        }
        let mut poly = left_side;
        poly.extend(right_side.into_iter().rev());
        write_wipeout(entities, hgen, owner, layer, &poly);
        *wipeout_count += 1;
        write_lwpolyline(entities, hgen, owner, layer, &poly, true);
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_view_title(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    style: &str,
    sheet_id: &str,
    title_th: &str,
    title_en: &str,
    u_min_m: f64,
    u_max_m: f64,
    base_z_m: f64,
    scale_den: f64,
    u: f64,
    anno_scale: f64,
    bbox: &mut BBox2D,
) {
    let layer = if sheet_id.to_ascii_uppercase().starts_with('S') { "S-ANNO-TEXT" } else { "A-ANNO-TEXT" };
    let th = 320.0 * anno_scale;
    let sub_h = th * 0.68;
    let cx = 0.5 * (u_min_m + u_max_m) * u;
    let ty = (base_z_m - 1.15) * u;
    write_text_centered(
        entities, hgen, owner, layer, style,
        cx, ty, th,
        &format!("{} ({})", title_th, title_en),
    );
    write_text_centered(
        entities, hgen, owner, layer, style,
        cx, ty - th * 1.35, sub_h,
        &format!("{}  |  SCALE 1:{:.0}", sheet_id, scale_den),
    );
    bbox.include(cx, ty - th * 2.0);
}

fn draw_cut_rect_hatch(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    x0: f64,
    x1: f64,
    y0: f64,
    y1: f64,
    layer: &str,
    u: f64,
) {
    let w = x1 - x0;
    let h = y1 - y0;
    if w <= 0.02 * u || h <= 0.02 * u {
        return;
    }
    let step = (0.18 * u).max(w.min(h) * 1.1);
    let mut c = -h;
    while c < w {
        let mut pts = Vec::new();
        // x - y = c -> intersect with [x0,x1] x [y0,y1] shifted to local [0,w] x [0,h]
        let lx1 = c;
        if lx1 >= 0.0 && lx1 <= w {
            pts.push((x0 + lx1, y0));
        }
        let lx2 = c + h;
        if lx2 >= 0.0 && lx2 <= w {
            pts.push((x0 + lx2, y1));
        }
        let ly1 = -c;
        if ly1 > 0.0 && ly1 < h {
            pts.push((x0, y0 + ly1));
        }
        let ly2 = w - c;
        if ly2 > 0.0 && ly2 < h {
            pts.push((x1, y0 + ly2));
        }
        if pts.len() >= 2 {
            write_line(entities, hgen, owner, layer, pts[0].0, pts[0].1, pts[1].0, pts[1].1);
        }
        c += step;
    }
}

// ===========================================================================
// S-101: FOUNDATION & PILE PLAN
// ===========================================================================

/// Compiles `S-101` (Foundation & Pile Plan) targeting the lowest storey.
pub fn compile_foundation_plan_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats {
        sheet_id: "S-101".to_string(),
        ..DxfSheetStats::default()
    };

    let target_storey = resolved
        .storeys
        .iter()
        .min_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal))
        .map(|s| s.id.clone())
        .unwrap_or_else(|| "Ground".to_string());

    let tag_h = 150.0 * anno_scale;
    let small_h = tag_h * 0.88;

    // 1. Footings (S-FNDN, continuous outline) + marks F1/F2 + elevation
    let footings: Vec<&ResolvedFooting> = resolved
        .footings
        .iter()
        .filter(|f| f.storey.is_empty() || f.storey == target_storey)
        .collect();
    let mut uniq_f: Vec<(i64, i64, i64)> = footings
        .iter()
        .map(|f| {
            (
                (f.width * 1000.0).round() as i64,
                (f.depth * 1000.0).round() as i64,
                (f.thickness * 1000.0).round() as i64,
            )
        })
        .collect();
    uniq_f.sort_by_key(|k| (k.0 * k.1, k.2));
    uniq_f.dedup();
    let footing_codes: HashMap<(i64, i64, i64), String> = uniq_f
        .iter()
        .enumerate()
        .map(|(i, k)| (*k, format!("F{}", i + 1)))
        .collect();

    for f in &footings {
        let (cx, cy, fz) = (f.position[0] * u, f.position[1] * u, f.position[2]);
        let rect = if f.boundary.len() >= 3 {
            f.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect::<Vec<_>>()
        } else {
            rect_corners(cx, cy, f.width * u, f.depth * u, 0.0)
        };
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-FNDN", &rect, true);
        for &(px, py) in &rect {
            bbox.include(px, py);
        }
        stats.footings += 1;

        let key = (
            (f.width * 1000.0).round() as i64,
            (f.depth * 1000.0).round() as i64,
            (f.thickness * 1000.0).round() as i64,
        );
        let code = footing_codes.get(&key).map(|s| s.as_str()).unwrap_or("F1");
        let lx = cx + (f.width * 0.5 + 0.22) * u;
        let ly = cy - (f.depth * 0.5 + 0.12) * u;
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            lx, ly, tag_h, code, 0, 2,
        );
        let el_str = if fz.abs() < 0.005 { "±0.00m".to_string() } else { format!("{:+.2}m", fz) };
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            lx, ly - tag_h * 1.15, small_h * 0.85, &el_str, 0, 2,
        );
    }

    // 2. Piles (S-PILE) from proxies with class IfcPile
    for px in &resolved.proxies {
        if !px.class.eq_ignore_ascii_case("IfcPile") {
            continue;
        }
        let cx = px.position[0] * u;
        let cy = px.position[1] * u;
        let r = (px.width.max(0.15) * 0.5) * u;
        write_circle(&mut entities, &mut hgen, owner, "S-PILE", cx, cy, r);
        write_line(&mut entities, &mut hgen, owner, "S-PILE", cx - r, cy, cx + r, cy);
        write_line(&mut entities, &mut hgen, owner, "S-PILE", cx, cy - r, cx, cy + r);
        bbox.include(cx - r, cy - r);
        bbox.include(cx + r, cy + r);
        stats.piles += 1;
    }

    // 3. Stub Columns on lowest storey (S-COLS) skipping wood/utility poles
    let cols: Vec<_> = resolved
        .columns
        .iter()
        .filter(|c| {
            let st_ok = c.storey.is_empty() || c.storey == target_storey;
            let mat_u = c.material.to_ascii_uppercase();
            let tag_u = c.tag.to_ascii_uppercase();
            st_ok && !mat_u.contains("WOOD") && !tag_u.contains("POLE-ELEC")
        })
        .collect();
    let mut uniq_c: Vec<(i64, i64, String)> = cols
        .iter()
        .map(|c| {
            let (kw, kd) = fmt_size_key(c.width, c.depth);
            (kw, kd, c.material.clone())
        })
        .collect();
    uniq_c.sort();
    uniq_c.dedup();
    let col_codes: HashMap<(i64, i64, String), String> = uniq_c
        .iter()
        .enumerate()
        .map(|(i, k)| (k.clone(), format!("C{}", i + 1)))
        .collect();

    for c in &cols {
        let (cx, cy) = (c.x * u, c.y * u);
        let corners = rect_corners(cx, cy, c.width * u, c.depth * u, c.rotation_deg);
        if opts.include_hatches {
            write_solid_hatch(&mut entities, &mut hgen, owner, "A-HATCH", &corners);
        }
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &corners, true);
        for &(px, py) in &corners {
            bbox.include(px, py);
        }
        let (kw, kd) = fmt_size_key(c.width, c.depth);
        let code = col_codes.get(&(kw, kd, c.material.clone())).map(|s| s.as_str()).unwrap_or("C1");
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            cx + (c.width * 0.5 + 0.14) * u,
            cy + (c.depth * 0.5 + 0.14) * u,
            small_h, code, 0, 1,
        );
        stats.columns += 1;
    }

    // 4. Grids & Dimensions (S-GRID, S-ANNO-DIMS)
    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    let mut xs: Vec<(String, f64)> = resolved.grids.axes_x.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
    let mut ys: Vec<(String, f64)> = resolved.grids.axes_y.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
    xs.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
    ys.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

    let grid_ext = opts.grid_ext_mm.max(0.0) * anno_scale;
    let dim_off_1 = opts.dim_offset_1_mm.max(0.0) * anno_scale;
    let dim_off_2 = opts.dim_offset_2_mm.max(opts.dim_offset_1_mm).max(0.0) * anno_scale;
    let max_lbl_len = xs.iter().chain(ys.iter()).map(|(l, _)| l.len()).max().unwrap_or(2) as f64;
    let bubble_h = 250.0 * anno_scale;
    let bubble_r = (350.0 * anno_scale).max(bubble_h * (0.42 * max_lbl_len + 0.55));

    if !xs.is_empty() && !ys.is_empty() {
        let (x_min, x_max) = (gx0 * u, gx1 * u);
        let (y_min, y_max) = (gy0 * u, gy1 * u);
        for (lbl, x) in &xs {
            write_line_lt(&mut entities, &mut hgen, owner, "S-GRID", *x, y_min - grid_ext, *x, y_max + grid_ext, "CENTER");
            let by = y_max + grid_ext + bubble_r;
            write_circle(&mut entities, &mut hgen, owner, "S-GRID", *x, by, bubble_r);
            write_text_centered(&mut entities, &mut hgen, owner, "S-GRID", &opts.text_style_name, *x, by, bubble_h, lbl);
            bbox.include(*x, by + bubble_r);
            bbox.include(*x, y_min - grid_ext);
        }
        for (lbl, y) in &ys {
            write_line_lt(&mut entities, &mut hgen, owner, "S-GRID", x_min - grid_ext, *y, x_max + grid_ext, *y, "CENTER");
            let bx = x_min - grid_ext - bubble_r;
            write_circle(&mut entities, &mut hgen, owner, "S-GRID", bx, *y, bubble_r);
            write_text_centered(&mut entities, &mut hgen, owner, "S-GRID", &opts.text_style_name, bx, *y, bubble_h, lbl);
            bbox.include(bx - bubble_r, *y);
            bbox.include(x_max + grid_ext, *y);
        }

        if opts.include_dimensions {
            for i in 0..xs.len().saturating_sub(1) {
                dim_counter += 1;
                emit_linear_dimension(
                    &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
                    dim_counter, (xs[i].1, y_min), (xs[i + 1].1, y_min), (xs[i].1, y_min - dim_off_1),
                    false, anno_scale, opts.units,
                );
                stats.dimensions += 1;
            }
            if xs.len() >= 2 {
                dim_counter += 1;
                emit_linear_dimension(
                    &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
                    dim_counter, (xs[0].1, y_min), (xs[xs.len() - 1].1, y_min), (xs[0].1, y_min - dim_off_2),
                    false, anno_scale, opts.units,
                );
                stats.dimensions += 1;
            }
            for i in 0..ys.len().saturating_sub(1) {
                dim_counter += 1;
                emit_linear_dimension(
                    &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
                    dim_counter, (x_max, ys[i].1), (x_max, ys[i + 1].1), (x_max + dim_off_1, ys[i].1),
                    true, anno_scale, opts.units,
                );
                stats.dimensions += 1;
            }
            if ys.len() >= 2 {
                dim_counter += 1;
                emit_linear_dimension(
                    &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
                    dim_counter, (x_max, ys[0].1), (x_max, ys[ys.len() - 1].1), (x_max + dim_off_2, ys[0].1),
                    true, anno_scale, opts.units,
                );
                stats.dimensions += 1;
            }
        }
    }

    // 5. STRUCTURAL LEGEND (F1/F2..., C1/C2...)
    let mut leg_lines: Vec<String> = Vec::new();
    for (i, &(kw, kd, kt)) in uniq_f.iter().enumerate() {
        leg_lines.push(format!("F{} : ฐานราก {:.2} x {:.2} x {:.2} m", i + 1, kw as f64 / 1000.0, kd as f64 / 1000.0, kt as f64 / 1000.0));
    }
    for (i, (kw, kd, mat)) in uniq_c.iter().enumerate() {
        leg_lines.push(format!("C{} : เสา {:.2} x {:.2} m ({})", i + 1, *kw as f64 / 1000.0, *kd as f64 / 1000.0, mat));
    }
    if !leg_lines.is_empty() {
        let lx = (gx1 + 3.2) * u;
        let mut ly = gy1 * u;
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            lx, ly, tag_h * 1.15, "STRUCTURAL LEGEND", 0, 2,
        );
        ly -= tag_h * 1.9;
        for line in leg_lines {
            write_text_aligned(
                &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
                lx, ly, small_h, &line, 0, 2,
            );
            ly -= small_h * 1.65;
        }
        bbox.include(lx + 4.0 * u, ly);
    }

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        "S-101", "แปลนฐานรากและเสาเข็ม", "PILE & FOUNDATION PLAN",
        gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput {
        sheet_id: "S-101".to_string(),
        title_th: "แปลนฐานรากและเสาเข็ม".to_string(),
        title_en: "PILE & FOUNDATION PLAN".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// A-201..204: BUILDING ELEVATIONS
// ===========================================================================

enum ElevItem {
    Plinth { pts: Vec<Point2> },
    Slab { pts: Vec<Point2> },
    Beam { pts: Vec<Point2> },
    EdgeWall { pts: Vec<Point2> },
    Wall { pts: Vec<Point2>, openings: Vec<ResolvedOpening> },
    OrphanOpening { op: ResolvedOpening },
    Column { pts: Vec<Point2> },
    Railing { rl: ResolvedRailing },
    RoofFace { pts: Vec<Point2>, course_lines: Vec<(Point3, Point3)> },
    RoofCap { segs: Vec<(Point2, Point2)>, width: f64 },
    PipeStrip { segs: Vec<(Point2, Point2)>, width: f64 },
}

/// Compiles an orthographic architectural elevation (`A-201`, `A-202`, `A-203`, `A-204`).
pub fn compile_elevation_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let basis = build_elevation_basis(resolved, &su)?;
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(65536);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats {
        sheet_id: su.clone(),
        ..DxfSheetStats::default()
    };

    let storey_elevs = storey_elev_map(resolved);
    let opening_codes = build_opening_code_map(&resolved.openings);

    let mut items: Vec<(f64, i32, ElevItem)> = Vec::new();
    let mut u_vals: Vec<f64> = Vec::new();
    let mut wall_tag_candidates: Vec<(f64, f64, f64)> = Vec::new();

    let mut openings_by_wall: HashMap<String, Vec<ResolvedOpening>> = HashMap::new();
    let mut orphan_openings: Vec<ResolvedOpening> = Vec::new();
    for op in &resolved.openings {
        if op.tag.to_ascii_uppercase().contains("GATE") {
            continue;
        }
        if let Some(ref hw) = op.host_wall {
            openings_by_wall.entry(hw.clone()).or_default().push(op.clone());
        } else {
            orphan_openings.push(op.clone());
        }
    }

    // 1. Slabs (collapse ground floor into crisp plinth band)
    let mut sorted_storeys = resolved.storeys.clone();
    sorted_storeys.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
    let first_hab_elev = if sorted_storeys.len() >= 2 && sorted_storeys[0].elevation <= 0.05 {
        sorted_storeys[1].elevation
    } else {
        sorted_storeys.first().map(|s| s.elevation).unwrap_or(0.0)
    };
    let mut plinth_us: Vec<f64> = Vec::new();
    for sl in &resolved.slabs {
        let tu = sl.tag.to_ascii_uppercase();
        let mu = sl.material.to_ascii_uppercase();
        if tu.contains("ROAD") || tu.contains("APRON") || mu.contains("CONCRETE_ROAD") || mu.contains("FLOOR_FINISH") {
            continue;
        }
        if sl.boundary.len() < 3 || sl.elevation <= 0.05 {
            continue;
        }
        let projs: Vec<_> = sl.boundary.iter().map(|p| basis.project(p[0], p[1], sl.elevation)).collect();
        let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
        let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
        if u1 - u0 < 0.08 {
            continue;
        }
        u_vals.push(u0);
        u_vals.push(u1);
        let is_step = tu.contains("STEP");
        if sl.elevation <= first_hab_elev + 0.06 && !is_step {
            plinth_us.push(u0);
            plinth_us.push(u1);
            continue;
        }
        let depth = projs.iter().map(|p| p.2).fold(f64::INFINITY, f64::min);
        let pts = vec![
            (u0 * u, (sl.elevation - sl.thickness) * u),
            (u1 * u, (sl.elevation - sl.thickness) * u),
            (u1 * u, sl.elevation * u),
            (u0 * u, sl.elevation * u),
        ];
        items.push((depth, 1, ElevItem::Slab { pts }));
    }
    if !plinth_us.is_empty() && first_hab_elev > 0.05 {
        let pu0 = plinth_us.iter().copied().fold(f64::INFINITY, f64::min) * u;
        let pu1 = plinth_us.iter().copied().fold(f64::NEG_INFINITY, f64::max) * u;
        items.push((1e6, 0, ElevItem::Plinth {
            pts: vec![(pu0, 0.0), (pu1, 0.0), (pu1, first_hab_elev * u), (pu0, first_hab_elev * u)],
        }));
    }

    // 2. Beams (z_top > 0.55)
    for bm in &resolved.beams {
        if bm.tag.to_ascii_uppercase().contains("CURB") {
            continue;
        }
        let z_top = bm.start[2].max(bm.end[2]);
        if z_top <= 0.55 {
            continue;
        }
        let p1 = basis.project(bm.start[0], bm.start[1], z_top);
        let p2 = basis.project(bm.end[0], bm.end[1], z_top);
        let mut u0 = p1.0.min(p2.0);
        let mut u1 = p1.0.max(p2.0);
        if u1 - u0 < 0.05 {
            let cu = 0.5 * (u0 + u1);
            u0 = cu - bm.width * 0.5;
            u1 = cu + bm.width * 0.5;
        }
        u_vals.push(u0);
        u_vals.push(u1);
        let depth = p1.2.min(p2.2);
        let pts = vec![
            (u0 * u, (z_top - bm.depth) * u),
            (u1 * u, (z_top - bm.depth) * u),
            (u1 * u, z_top * u),
            (u0 * u, z_top * u),
        ];
        items.push((depth, 2, ElevItem::Beam { pts }));
    }

    // 3. Exterior Walls + hosted openings
    for w in &resolved.walls {
        if !is_exterior_wall_candidate(w) {
            continue;
        }
        let prof3 = wall_3d_profile(w, &storey_elevs);
        if prof3.len() < 3 {
            continue;
        }
        let projs: Vec<_> = prof3.iter().map(|p| basis.project(p.0, p.1, p.2)).collect();
        let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
        let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
        let ds: Vec<f64> = projs.iter().map(|p| p.2).collect();
        if u1 - u0 < 0.05 {
            let z0 = w.start[2];
            let cu = 0.5 * (u0 + u1);
            let hw = w.thickness * 0.5;
            let pts = vec![
                ((cu - hw) * u, z0 * u),
                ((cu + hw) * u, z0 * u),
                ((cu + hw) * u, (z0 + w.height) * u),
                ((cu - hw) * u, (z0 + w.height) * u),
            ];
            let depth = ds.iter().copied().fold(f64::INFINITY, f64::min);
            items.push((depth, 2, ElevItem::EdgeWall { pts }));
            continue;
        }
        u_vals.push(u0);
        u_vals.push(u1);
        let pts_2d = projs.iter().map(|p| (p.0 * u, p.1 * u)).collect();
        let depth = ds.iter().sum::<f64>() / ds.len() as f64;
        let z0_w = projs.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
        let z1_w = projs.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
        if u1 - u0 >= 1.8 && z1_w - z0_w >= 1.8 {
            wall_tag_candidates.push((depth, 0.5 * (u0 + u1), z0_w + (z1_w - z0_w) * 0.72));
        }
        let hosted = openings_by_wall.remove(&w.tag).unwrap_or_default();
        items.push((depth, 2, ElevItem::Wall { pts: pts_2d, openings: hosted }));
    }
    for op in orphan_openings {
        let d = basis.project(op.position[0], op.position[1], op.position[2]).2;
        items.push((d, 3, ElevItem::OrphanOpening { op }));
    }

    // 4. Columns (skip buried stubs, poles & attic columns under roofs)
    for col in &resolved.columns {
        let mu = col.material.to_ascii_uppercase();
        let tu = col.tag.to_ascii_uppercase();
        if mu.contains("WOOD_POLE") || tu.contains("POLE-ELEC") {
            continue;
        }
        let cz = col.z;
        if cz + col.height <= 0.02 {
            continue;
        }
        let (cx, cy) = (col.x, col.y);
        let cap_z = column_roof_cap_z(cx, cy, &resolved.roofs);
        if cap_z.is_some()
            && resolved
                .roofs
                .iter()
                .any(|rf| roof_surface_z_at(rf, cx, cy).is_some() && cz >= rf.elevation - 0.5)
        {
            continue;
        }
        let half = if basis.axis == 'x' { col.width * 0.5 } else { col.depth * 0.5 };
        let proj = basis.project(cx, cy, cz.max(0.0));
        let u0 = proj.0 - half;
        let u1 = proj.0 + half;
        let z0 = cz.max(0.0);
        let z1 = match cap_z {
            Some(c) => (cz + col.height).min(c),
            None => cz + col.height,
        };
        if z1 <= z0 + 0.05 {
            continue;
        }
        u_vals.push(u0);
        u_vals.push(u1);
        let pts = vec![(u0 * u, z0 * u), (u1 * u, z0 * u), (u1 * u, z1 * u), (u0 * u, z1 * u)];
        items.push((proj.2, 3, ElevItem::Column { pts }));
    }

    // 5. Railings
    for rl in &resolved.railings {
        if rl.posts.is_empty() {
            continue;
        }
        let depth = rl
            .posts
            .iter()
            .map(|p| basis.project(p.0[0], p.0[1], p.0[2]).2)
            .fold(f64::INFINITY, f64::min);
        items.push((depth, 4, ElevItem::Railing { rl: rl.clone() }));
    }

    // 6. Roofs
    let mut max_ridge_z: Option<f64> = None;
    let mut roof_notes: Vec<(f64, f64, String)> = Vec::new();
    for rf in &resolved.roofs {
        let (faces, ridge_z) = roof_3d_faces(rf);
        max_ridge_z = Some(max_ridge_z.map_or(ridge_z, |m| m.max(ridge_z)));
        stats.roofs += 1;
        for (kind, f3) in faces {
            let projs: Vec<_> = f3.iter().map(|p| basis.project(p.0, p.1, p.2)).collect();
            let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
            let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
            if u1 - u0 < 0.04 {
                continue;
            }
            u_vals.push(u0);
            u_vals.push(u1);
            let pts_2d: Vec<Point2> = projs.iter().map(|p| (p.0 * u, p.1 * u)).collect();
            if poly_area_2d(&pts_2d) < 1e-4 * u * u {
                continue;
            }
            let depth = if kind == "fascia" {
                projs.iter().map(|p| p.2).fold(f64::INFINITY, f64::min)
            } else {
                projs.iter().map(|p| p.2).sum::<f64>() / projs.len() as f64
            };
            let course_lines = if kind == "slope" { roof_tile_course_lines(&f3, 0.42) } else { Vec::new() };
            let prio = if kind == "fascia" { 7 } else { 4 };
            items.push((depth, prio, ElevItem::RoofFace { pts: pts_2d, course_lines }));
        }
        let mut cap_segs = Vec::new();
        let mut cap_depths = Vec::new();
        for (e0, e1) in roof_ridge_hip_edges(rf) {
            let pa = basis.project(e0.0, e0.1, e0.2);
            let pb = basis.project(e1.0, e1.1, e1.2);
            if (pb.0 - pa.0).hypot(pb.1 - pa.1) > 0.10 {
                cap_segs.push(((pa.0 * u, pa.1 * u), (pb.0 * u, pb.1 * u)));
                cap_depths.push(pa.2.min(pb.2));
            }
        }
        if !cap_segs.is_empty() {
            let d = cap_depths.iter().copied().fold(f64::INFINITY, f64::min) - 0.06;
            items.push((d, 5, ElevItem::RoofCap { segs: cap_segs, width: 0.14 * u }));
        }
        if !rf.boundary.is_empty() {
            let bx0 = rf.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
            let bx1 = rf.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
            let by0 = rf.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
            let by1 = rf.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
            let cm = basis.project(0.5 * (bx0 + bx1), 0.5 * (by0 + by1), ridge_z);
            roof_notes.push((cm.0, ridge_z, format!("{} {:.0}°", rf.roof_type.to_ascii_uppercase(), rf.pitch_deg)));
        }
    }

    // 7. Gutters & Rainwater Downspouts
    let mut gutter_segs = Vec::new();
    let mut ds_segs = Vec::new();
    let mut gutter_depth = f64::INFINITY;
    let mut ds_depth = f64::INFINITY;
    for pipe in &resolved.pipes {
        let tu = pipe.tag.to_ascii_uppercase();
        if !tu.contains("GUTTER") && !tu.contains("RW-DS") {
            continue;
        }
        let (x0, y0, mut z0) = (pipe.start_point[0], pipe.start_point[1], pipe.start_point[2]);
        let (x1, y1, mut z1) = (pipe.end_point[0], pipe.end_point[1], pipe.end_point[2]);
        if z0 <= 0.0 && z1 <= 0.0 {
            continue;
        }
        if z0 < 0.0 { z0 = 0.0; }
        if z1 < 0.0 { z1 = 0.0; }
        let pa = basis.project(x0, y0, z0);
        let pb = basis.project(x1, y1, z1);
        if (pb.0 - pa.0).hypot(pb.1 - pa.1) < 0.08 {
            continue;
        }
        let seg = ((pa.0 * u, pa.1 * u), (pb.0 * u, pb.1 * u));
        let d = pa.2.min(pb.2) - 0.08;
        if tu.contains("GUTTER") {
            gutter_segs.push(seg);
            gutter_depth = gutter_depth.min(d);
        } else {
            ds_segs.push(seg);
            ds_depth = ds_depth.min(d);
        }
    }
    if !ds_segs.is_empty() {
        items.push((ds_depth, 6, ElevItem::PipeStrip { segs: ds_segs, width: 0.085 * u }));
    }
    if !gutter_segs.is_empty() {
        items.push(((if ds_depth.is_finite() { ds_depth } else { gutter_depth }) - 0.5, 8, ElevItem::PipeStrip { segs: gutter_segs, width: 0.14 * u }));
    }

    // Paint strictly back-to-front (largest depth first)
    items.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
    for (_, _, item) in items {
        match item {
            ElevItem::Plinth { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV", &pts, true);
                stats.wipeouts += 1;
                stats.slabs += 1;
            }
            ElevItem::Slab { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV", &pts, true);
                stats.wipeouts += 1;
                stats.slabs += 1;
            }
            ElevItem::Beam { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV", &pts, true);
                stats.wipeouts += 1;
                stats.beams += 1;
            }
            ElevItem::EdgeWall { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-CUT", &pts, true);
                stats.wipeouts += 1;
                stats.walls += 1;
            }
            ElevItem::Wall { pts, openings } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-CUT", &pts, true);
                stats.wipeouts += 1;
                stats.walls += 1;
                for op in openings {
                    let code = opening_codes.get(&op.tag).map(|s| s.as_str());
                    draw_opening_projected(
                        &mut entities, &mut hgen, owner, &opts.text_style_name,
                        &op, &basis, "A-DOOR-WIND", "A-ELEV-FINE", "A-ANNO-TEXT",
                        u, anno_scale, code, &mut bbox,
                    );
                    stats.openings += 1;
                }
            }
            ElevItem::OrphanOpening { op } => {
                let code = opening_codes.get(&op.tag).map(|s| s.as_str());
                draw_opening_projected(
                    &mut entities, &mut hgen, owner, &opts.text_style_name,
                    &op, &basis, "A-DOOR-WIND", "A-ELEV-FINE", "A-ANNO-TEXT",
                    u, anno_scale, code, &mut bbox,
                );
                stats.openings += 1;
            }
            ElevItem::Column { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ELEV", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV", &pts, true);
                stats.wipeouts += 1;
                stats.columns += 1;
            }
            ElevItem::Railing { rl } => {
                draw_railing_projected(&mut entities, &mut hgen, owner, &rl, &basis, "A-RAIL", "A-ELEV-FINE", u, &mut stats.wipeouts);
                stats.railings += 1;
            }
            ElevItem::RoofFace { pts, course_lines } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-ROOF", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-ROOF", &pts, true);
                stats.wipeouts += 1;
                for (a3, b3) in course_lines {
                    let pa = basis.project(a3.0, a3.1, a3.2);
                    let pb = basis.project(b3.0, b3.1, b3.2);
                    write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", pa.0 * u, pa.1 * u, pb.0 * u, pb.1 * u);
                }
            }
            ElevItem::RoofCap { segs, width } => {
                for (a, b) in segs {
                    draw_double_line_strip(&mut entities, &mut hgen, owner, a, b, width, "A-ROOF", true, &mut stats.wipeouts);
                }
            }
            ElevItem::PipeStrip { segs, width } => {
                chain_and_offset_polylines(&mut entities, &mut hgen, owner, &segs, width, "A-GUTTER", u, &mut stats.wipeouts);
            }
        }
    }

    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    let u_min_m = if u_vals.is_empty() { if basis.axis == 'x' { gx0 } else { gy0 } } else { u_vals.iter().copied().fold(f64::INFINITY, f64::min) };
    let u_max_m = if u_vals.is_empty() { if basis.axis == 'x' { gx1 } else { gy1 } } else { u_vals.iter().copied().fold(f64::NEG_INFINITY, f64::max) };

    // Wall finish triangles (▲1) on clear foreground walls (matching elevations.py)
    let open_pts_2d: Vec<Point2> = resolved
        .openings
        .iter()
        .map(|op| {
            let p = basis.project(op.position[0], op.position[1], op.position[2] + op.height * 0.5);
            (p.0, p.1)
        })
        .collect();
    let roof_note_pts: Vec<Point2> = roof_notes.iter().map(|(ru, rz, _)| (*ru, *rz + 0.3)).collect();
    wall_tag_candidates.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let mut placed_tri: Vec<Point2> = Vec::new();
    let tri_th = 165.0 * anno_scale;
    let tri_h = tri_th * 2.35;
    let tri_hb = tri_h * 0.72;
    for (_, um, zm) in wall_tag_candidates {
        if placed_tri.len() >= 2 {
            break;
        }
        let mut chosen = None;
        for (du, dz) in [(0.0, 0.35), (-1.2, 0.0), (1.2, 0.0), (0.0, 0.65), (-1.2, 0.35), (1.2, 0.35)] {
            let (cu, cz) = (um + du, zm + dz);
            if placed_tri.iter().all(|&(pu, pz)| (cu - pu).hypot(cz - pz) > 2.2)
                && open_pts_2d.iter().all(|&(ou, oz)| (cu - ou).hypot(cz - oz) > 1.35)
                && roof_note_pts.iter().all(|&(ru, rz)| (cu - ru).hypot(cz - rz) > 1.3)
            {
                chosen = Some((cu, cz));
                break;
            }
        }
        if let Some((cu, cz)) = chosen {
            let (cx, cy) = (cu * u, cz * u);
            let pts = vec![
                (cx, cy + tri_h * 0.65),
                (cx - tri_hb, cy - tri_h * 0.35),
                (cx + tri_hb, cy - tri_h * 0.35),
            ];
            write_wipeout(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &pts);
            write_lwpolyline(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &pts, true);
            write_text_centered(
                &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
                cx, cy - tri_h * 0.02, tri_th * 0.92, "1",
            );
            stats.wipeouts += 1;
            placed_tri.push((cu, cz));
        }
    }

    draw_ground_line(&mut entities, &mut hgen, owner, &opts.text_style_name, u_min_m, u_max_m, 0.0, u, anno_scale, &mut bbox);
    draw_datum_levels_and_height_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner, &opts.text_style_name,
        resolved, &basis, u_min_m, u_max_m, max_ridge_z, 0.0, u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    let note_h = 150.0 * anno_scale;
    for (ru, rz, rnote) in roof_notes {
        write_text_aligned(
            &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            ru * u, (rz + 0.25) * u, note_h,
            &format!("หลังคากระเบื้อง ({})", rnote),
            1, 1,
        );
    }

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        &su, basis.title_th, basis.title_en,
        u_min_m, u_max_m, 0.0, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    Ok(DxfSheetOutput {
        sheet_id: su,
        title_th: basis.title_th.to_string(),
        title_en: basis.title_en.to_string(),
        dxf_content,
        stats,
    })
}

// ===========================================================================
// A-301 / A-302: BUILDING SECTIONS
// ===========================================================================

fn intersect_poly_with_plane(bnd: &[[f64; 2]], basis: &ViewBasis) -> Vec<(f64, f64)> {
    let n = bnd.len();
    if n < 3 {
        return Vec::new();
    }
    let mut us_hit: Vec<f64> = Vec::new();
    for i in 0..n {
        let p1 = bnd[i];
        let p2 = bnd[(i + 1) % n];
        let d1 = basis.plane_signed_dist(p1[0], p1[1]);
        let d2 = basis.plane_signed_dist(p2[0], p2[1]);
        if d1.abs() < 1e-6 && d2.abs() < 1e-6 {
            us_hit.push(basis.project(p1[0], p1[1], 0.0).0);
            us_hit.push(basis.project(p2[0], p2[1], 0.0).0);
        } else if (d1 <= 0.0 && d2 >= 0.0) || (d2 <= 0.0 && d1 >= 0.0) {
            let denom = d2 - d1;
            if denom.abs() > 1e-9 {
                let t = (0.0 - d1) / denom;
                if (0.0..=1.0).contains(&t) {
                    let ix = p1[0] + t * (p2[0] - p1[0]);
                    let iy = p1[1] + t * (p2[1] - p1[1]);
                    us_hit.push(basis.project(ix, iy, 0.0).0);
                }
            }
        }
    }
    if us_hit.len() < 2 {
        return Vec::new();
    }
    us_hit.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mut uniq: Vec<f64> = Vec::new();
    for uv in us_hit {
        if uniq.is_empty() || (uv - *uniq.last().unwrap()).abs() > 1e-3 {
            uniq.push(uv);
        }
    }
    let mut out = Vec::new();
    let mut i = 0;
    while i + 1 < uniq.len() {
        if uniq[i + 1] - uniq[i] > 0.05 {
            out.push((uniq[i], uniq[i + 1]));
        }
        i += 2;
    }
    out
}

fn intersect_3d_poly_with_plane(pts3: &[Point3], basis: &ViewBasis) -> Option<(Point2, Point2)> {
    let n = pts3.len();
    if n < 3 {
        return None;
    }
    let mut hits: Vec<Point2> = Vec::new();
    for i in 0..n {
        let a = pts3[i];
        let b = pts3[(i + 1) % n];
        let da = basis.plane_signed_dist(a.0, a.1);
        let db = basis.plane_signed_dist(b.0, b.1);
        if (da <= 0.0 && db >= 0.0) || (db <= 0.0 && da >= 0.0) {
            let denom = db - da;
            if denom.abs() > 1e-9 {
                let t = ((0.0 - da) / denom).clamp(0.0, 1.0);
                let p = basis.project(a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t, a.2 + (b.2 - a.2) * t);
                hits.push((p.0, p.1));
            }
        }
    }
    if hits.len() < 2 {
        return None;
    }
    hits.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    let p0 = hits[0];
    let p1 = hits[hits.len() - 1];
    if (p1.0 - p0.0).hypot(p1.1 - p0.1) > 0.05 {
        Some((p0, p1))
    } else {
        None
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_stair_section(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    st: &ResolvedStair,
    basis: &ViewBasis,
    cut_layer: &str,
    beyond_layer: &str,
    rail_layer: &str,
    u: f64,
    wipeout_count: &mut usize,
) {
    for fl in &st.flights {
        let p0 = basis.project(fl.start_point[0], fl.start_point[1], fl.start_point[2]);
        let p1 = basis.project(fl.end_point[0], fl.end_point[1], fl.end_point[2]);
        let fw = if fl.width > 0.0 { fl.width } else { st.width.max(0.9) };
        if p0.2 < -fw * 0.5 && p1.2 < -fw * 0.5 {
            continue;
        }
        let is_cut = p0.2.min(p1.2) <= fw * 0.5 && p0.2.max(p1.2) >= -fw * 0.5;
        let lyr = if is_cut { cut_layer } else { beyond_layer };
        let n = fl.n_risers.max(1);
        let waist = fl.waist_thickness.max(0.15) * u;
        let (u0, z0, u1, z1) = (p0.0 * u, p0.1 * u, p1.0 * u, p1.1 * u);
        let du = (u1 - u0) / n as f64;
        let dz = (z1 - z0) / n as f64;

        if (u1 - u0).abs() > 0.15 * u {
            // Side view (A-302): stepped sawtooth treads/risers + sloped waist slab
            let mut pts = Vec::with_capacity(n * 2 + 3);
            pts.push((u0, z0));
            for i in 0..n {
                let uc = u0 + du * i as f64;
                let zc = z0 + dz * i as f64;
                pts.push((uc, zc + dz));
                pts.push((uc + du, zc + dz));
            }
            pts.push((u1, z1 - waist));
            pts.push((u0, z0 - waist));
            write_lwpolyline(entities, hgen, owner, lyr, &pts, true);
        } else {
            // Front view (A-301): rectangular flight width + horizontal riser lines
            let fw_s = fw * u;
            let uc = 0.5 * (u0 + u1);
            let rect = rect_pts_2d(uc - fw_s * 0.5, z0.min(z1), uc + fw_s * 0.5, z0.max(z1));
            write_lwpolyline(entities, hgen, owner, lyr, &rect, true);
            for i in 1..n {
                let zy = z0 + dz * i as f64;
                write_line(entities, hgen, owner, lyr, uc - fw_s * 0.5, zy, uc + fw_s * 0.5, zy);
            }
        }
    }

    // Landing slab
    if let Some(ref land) = st.landing_polygon {
        if land.len() >= 3 {
            let projs: Vec<_> = land.iter().map(|p| basis.project(p[0], p[1], p[2])).collect();
            let d_max = projs.iter().map(|p| p.2).fold(f64::NEG_INFINITY, f64::max);
            let d_min = projs.iter().map(|p| p.2).fold(f64::INFINITY, f64::min);
            if d_max >= -0.05 {
                let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min) * u;
                let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max) * u;
                let lz = projs[0].1;
                let lt = st.landing_thickness.max(0.15) * u;
                let lyr = if d_min <= 0.05 { cut_layer } else { beyond_layer };
                let pts = rect_pts_2d(u0, lz * u - lt, u1, lz * u);
                write_lwpolyline(entities, hgen, owner, lyr, &pts, true);
            }
        }
    }

    // Stair railing: exact 3D projected double-line strips along posts & sloped rails (matching sections.py)
    if let Some(ref rl) = st.railing {
        for &(p0, p1) in &rl.posts {
            let a = basis.project(p0[0], p0[1], p0[2]);
            let b = basis.project(p1[0], p1[1], p1[2]);
            draw_double_line_strip(entities, hgen, owner, (a.0 * u, a.1 * u), (b.0 * u, b.1 * u), 0.04 * u, rail_layer, true, wipeout_count);
        }
        for &(r0, r1) in &rl.rails {
            let a = basis.project(r0[0], r0[1], r0[2]);
            let b = basis.project(r1[0], r1[1], r1[2]);
            draw_double_line_strip(entities, hgen, owner, (a.0 * u, a.1 * u), (b.0 * u, b.1 * u), 0.055 * u, rail_layer, true, wipeout_count);
        }
    }
}

struct FramingMember3D {
    kind: &'static str,
    start: Point3,
    end: Point3,
    width: f64,
    depth: f64,
    pitch_deg: f64,
}

fn generate_roof_framing_3d(rf: &ResolvedRoof, rafter_spacing: f64, purlin_spacing: f64) -> Vec<FramingMember3D> {
    let Some((x0, x1, y0, y1, eave_z)) = roof_eave_bounds(rf) else {
        return Vec::new();
    };
    let w = x1 - x0;
    let h = y1 - y0;
    let pitch_deg = rf.pitch_deg;
    let rtype = rf.roof_type.to_ascii_uppercase();
    if w < 0.2 || h < 0.2 || pitch_deg <= 0.1 || rtype == "FLAT" {
        return Vec::new();
    }
    let orient = match rf.ridge_orientation.as_deref().map(|s| s.to_ascii_uppercase()).as_deref() {
        Some("X") => 'X',
        Some("Y") => 'Y',
        _ => if w >= h { 'X' } else { 'Y' },
    };
    let tan_p = pitch_deg.to_radians().tan();
    let cos_p = pitch_deg.to_radians().cos().max(0.05);
    let mut members = Vec::new();

    // Perimeter eave/tie beams
    let ez = eave_z - 0.12;
    for (a, b) in [
        ((x0, y0, ez), (x1, y0, ez)),
        ((x1, y0, ez), (x1, y1, ez)),
        ((x1, y1, ez), (x0, y1, ez)),
        ((x0, y1, ez), (x0, y0, ez)),
    ] {
        members.push(FramingMember3D { kind: "EAVE", start: a, end: b, width: 0.05, depth: 0.10, pitch_deg: 0.0 });
    }
    let z_off = -0.06;
    if rtype == "GABLE" {
        if orient == 'Y' {
            let xm = 0.5 * (x0 + x1);
            let rz = eave_z + 0.5 * w * tan_p;
            members.push(FramingMember3D { kind: "RIDGE", start: (xm, y0, rz + z_off), end: (xm, y1, rz + z_off), width: 0.05, depth: 0.15, pitch_deg: 0.0 });
            let n_r = ((h / rafter_spacing).round() as usize).max(2);
            for i in 0..=n_r {
                let yy = y0 + h * (i as f64 / n_r as f64);
                members.push(FramingMember3D { kind: "RAFTER", start: (x0, yy, eave_z + z_off), end: (xm, yy, rz + z_off), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
                members.push(FramingMember3D { kind: "RAFTER", start: (x1, yy, eave_z + z_off), end: (xm, yy, rz + z_off), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
            }
            let slope_len = (0.5 * w) / cos_p;
            let n_p = ((slope_len / purlin_spacing).round() as usize).max(2);
            for j in 1..=n_p {
                let t = j as f64 / n_p as f64;
                let zp = eave_z + (rz - eave_z) * t;
                let xl = x0 + (xm - x0) * t;
                let xr = x1 - (x1 - xm) * t;
                members.push(FramingMember3D { kind: "PURLIN", start: (xl, y0, zp), end: (xl, y1, zp), width: 0.04, depth: 0.05, pitch_deg });
                members.push(FramingMember3D { kind: "PURLIN", start: (xr, y0, zp), end: (xr, y1, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
            }
        } else {
            let ym = 0.5 * (y0 + y1);
            let rz = eave_z + 0.5 * h * tan_p;
            members.push(FramingMember3D { kind: "RIDGE", start: (x0, ym, rz + z_off), end: (x1, ym, rz + z_off), width: 0.05, depth: 0.15, pitch_deg: 0.0 });
            let n_r = ((w / rafter_spacing).round() as usize).max(2);
            for i in 0..=n_r {
                let xx = x0 + w * (i as f64 / n_r as f64);
                members.push(FramingMember3D { kind: "RAFTER", start: (xx, y0, eave_z + z_off), end: (xx, ym, rz + z_off), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
                members.push(FramingMember3D { kind: "RAFTER", start: (xx, y1, eave_z + z_off), end: (xx, ym, rz + z_off), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
            }
            let slope_len = (0.5 * h) / cos_p;
            let n_p = ((slope_len / purlin_spacing).round() as usize).max(2);
            for j in 1..=n_p {
                let t = j as f64 / n_p as f64;
                let zp = eave_z + (rz - eave_z) * t;
                let yf = y0 + (ym - y0) * t;
                let yb = y1 - (y1 - ym) * t;
                members.push(FramingMember3D { kind: "PURLIN", start: (x0, yf, zp), end: (x1, yf, zp), width: 0.04, depth: 0.05, pitch_deg });
                members.push(FramingMember3D { kind: "PURLIN", start: (x0, yb, zp), end: (x1, yb, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
            }
        }
    } else if rtype == "HIP" {
        let inset = 0.5 * w.min(h);
        let rz = eave_z + inset * tan_p;
        let slope_len = inset / cos_p;
        let n_p = ((slope_len / purlin_spacing).round() as usize).max(2);
        let base_z = eave_z - 0.30;
        if w >= h {
            let ym = 0.5 * (y0 + y1);
            let r0 = (x0 + inset, ym, rz + z_off);
            let r1 = (x1 - inset, ym, rz + z_off);
            members.push(FramingMember3D { kind: "RIDGE", start: r0, end: r1, width: 0.05, depth: 0.15, pitch_deg: 0.0 });
            members.push(FramingMember3D { kind: "KING_POST", start: (r0.0, r0.1, base_z), end: r0, width: 0.10, depth: 0.10, pitch_deg: 0.0 });
            members.push(FramingMember3D { kind: "KING_POST", start: (r1.0, r1.1, base_z), end: r1, width: 0.10, depth: 0.10, pitch_deg: 0.0 });
            for c in [(x0, y0, eave_z + z_off), (x0, y1, eave_z + z_off)] {
                members.push(FramingMember3D { kind: "HIP", start: c, end: r0, width: 0.05, depth: 0.12, pitch_deg: 0.0 });
            }
            for c in [(x1, y0, eave_z + z_off), (x1, y1, eave_z + z_off)] {
                members.push(FramingMember3D { kind: "HIP", start: c, end: r1, width: 0.05, depth: 0.12, pitch_deg: 0.0 });
            }
            let n_r = ((w / rafter_spacing).round() as usize).max(2);
            for i in 0..=n_r {
                let xx = x0 + w * (i as f64 / n_r as f64);
                let d_edge = (xx - x0).min(x1 - xx).min(inset);
                let z_top = eave_z + d_edge * tan_p + z_off;
                members.push(FramingMember3D { kind: "RAFTER", start: (xx, y0, eave_z + z_off), end: (xx, y0 + d_edge, z_top), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
                members.push(FramingMember3D { kind: "RAFTER", start: (xx, y1, eave_z + z_off), end: (xx, y1 - d_edge, z_top), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
            }
            for j in 1..=n_p {
                let d_in = inset * (j as f64 / n_p as f64);
                let zp = eave_z + d_in * tan_p;
                let (px0, px1, py0, py1) = (x0 + d_in, x1 - d_in, y0 + d_in, y1 - d_in);
                if px1 >= px0 {
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py0, zp), end: (px1, py0, zp), width: 0.04, depth: 0.05, pitch_deg });
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py1, zp), end: (px1, py1, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
                }
                if py1 >= py0 {
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py0, zp), end: (px0, py1, zp), width: 0.04, depth: 0.05, pitch_deg });
                    members.push(FramingMember3D { kind: "PURLIN", start: (px1, py0, zp), end: (px1, py1, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
                }
            }
        } else {
            let xm = 0.5 * (x0 + x1);
            let r0 = (xm, y0 + inset, rz + z_off);
            let r1 = (xm, y1 - inset, rz + z_off);
            members.push(FramingMember3D { kind: "RIDGE", start: r0, end: r1, width: 0.05, depth: 0.15, pitch_deg: 0.0 });
            members.push(FramingMember3D { kind: "KING_POST", start: (r0.0, r0.1, base_z), end: r0, width: 0.10, depth: 0.10, pitch_deg: 0.0 });
            members.push(FramingMember3D { kind: "KING_POST", start: (r1.0, r1.1, base_z), end: r1, width: 0.10, depth: 0.10, pitch_deg: 0.0 });
            for c in [(x0, y0, eave_z + z_off), (x1, y0, eave_z + z_off)] {
                members.push(FramingMember3D { kind: "HIP", start: c, end: r0, width: 0.05, depth: 0.12, pitch_deg: 0.0 });
            }
            for c in [(x0, y1, eave_z + z_off), (x1, y1, eave_z + z_off)] {
                members.push(FramingMember3D { kind: "HIP", start: c, end: r1, width: 0.05, depth: 0.12, pitch_deg: 0.0 });
            }
            let n_r = ((h / rafter_spacing).round() as usize).max(2);
            for i in 0..=n_r {
                let yy = y0 + h * (i as f64 / n_r as f64);
                let d_edge = (yy - y0).min(y1 - yy).min(inset);
                let z_top = eave_z + d_edge * tan_p + z_off;
                members.push(FramingMember3D { kind: "RAFTER", start: (x0, yy, eave_z + z_off), end: (x0 + d_edge, yy, z_top), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
                members.push(FramingMember3D { kind: "RAFTER", start: (x1, yy, eave_z + z_off), end: (x1 - d_edge, yy, z_top), width: 0.05, depth: 0.10, pitch_deg: 0.0 });
            }
            for j in 1..=n_p {
                let d_in = inset * (j as f64 / n_p as f64);
                let zp = eave_z + d_in * tan_p;
                let (px0, px1, py0, py1) = (x0 + d_in, x1 - d_in, y0 + d_in, y1 - d_in);
                if px1 >= px0 {
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py0, zp), end: (px1, py0, zp), width: 0.04, depth: 0.05, pitch_deg });
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py1, zp), end: (px1, py1, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
                }
                if py1 >= py0 {
                    members.push(FramingMember3D { kind: "PURLIN", start: (px0, py0, zp), end: (px0, py1, zp), width: 0.04, depth: 0.05, pitch_deg });
                    members.push(FramingMember3D { kind: "PURLIN", start: (px1, py0, zp), end: (px1, py1, zp), width: 0.04, depth: 0.05, pitch_deg: -pitch_deg });
                }
            }
        }
    }
    members
}

enum BeyondItem {
    Wall { pts: Vec<Point2> },
    Opening { op: ResolvedOpening },
    Column { pts: Vec<Point2> },
    Railing { rl: ResolvedRailing },
}

/// Compiles an orthographic building section (`A-301` Section A-A or `A-302` Section B-B).
pub fn compile_section_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let basis = build_section_basis(resolved, &su)?;
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(65536);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats {
        sheet_id: su.clone(),
        ..DxfSheetStats::default()
    };

    let storey_elevs = storey_elev_map(resolved);
    let mut u_vals: Vec<f64> = Vec::new();
    let mut lowest_z_m = 0.0_f64;

    // -----------------------------------------------------------------------
    // 1. BEYOND elements (sorted back-to-front by depth with WIPEOUT)
    // -----------------------------------------------------------------------
    let mut beyond: Vec<(f64, i32, BeyondItem)> = Vec::new();
    for w in &resolved.walls {
        let prof3 = wall_3d_profile(w, &storey_elevs);
        if prof3.len() < 3 {
            continue;
        }
        let projs: Vec<_> = prof3.iter().map(|p| basis.project(p.0, p.1, p.2)).collect();
        let d_min = projs.iter().map(|p| p.2).fold(f64::INFINITY, f64::min);
        let d_max = projs.iter().map(|p| p.2).fold(f64::NEG_INFINITY, f64::max);
        if d_max <= 0.05 || d_min <= 0.05 {
            continue;
        }
        let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
        let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
        if u1 - u0 >= 0.05 {
            u_vals.push(u0);
            u_vals.push(u1);
            let d = projs.iter().map(|p| p.2).sum::<f64>() / projs.len() as f64;
            let pts_2d = projs.iter().map(|p| (p.0 * u, p.1 * u)).collect();
            beyond.push((d, 1, BeyondItem::Wall { pts: pts_2d }));
        }
    }
    for op in &resolved.openings {
        let d = basis.plane_signed_dist(op.position[0], op.position[1]);
        if d > 0.05 {
            beyond.push((d - 0.02, 2, BeyondItem::Opening { op: op.clone() }));
        }
    }
    for col in &resolved.columns {
        if col.material.to_ascii_uppercase().contains("WOOD_POLE") || col.tag.to_ascii_uppercase().contains("POLE-ELEC") {
            continue;
        }
        let (cx, cy, cz) = (col.x, col.y, col.z);
        let cap_z = column_roof_cap_z(cx, cy, &resolved.roofs);
        let z_top = match cap_z { Some(c) => (cz + col.height).min(c), None => cz + col.height };
        let half_perp = if basis.axis == 'x' { col.depth * 0.5 } else { col.width * 0.5 };
        let d = basis.plane_signed_dist(cx, cy);
        if d > half_perp + 0.05 && z_top > cz.max(0.0) + 0.05 {
            let half_u = if basis.axis == 'x' { col.width * 0.5 } else { col.depth * 0.5 };
            let um = basis.project(cx, cy, cz).0;
            let pts = vec![
                ((um - half_u) * u, cz.max(0.0) * u),
                ((um + half_u) * u, cz.max(0.0) * u),
                ((um + half_u) * u, z_top * u),
                ((um - half_u) * u, z_top * u),
            ];
            beyond.push((d, 3, BeyondItem::Column { pts }));
        }
    }
    for rl in &resolved.railings {
        let ds: Vec<f64> = rl.posts.iter().map(|p| basis.plane_signed_dist(p.0[0], p.0[1])).collect();
        if let Some(&d_max) = ds.iter().max_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal)) {
            if d_max >= -0.05 {
                let d_min = ds.iter().copied().fold(f64::INFINITY, f64::min);
                beyond.push((d_min, 4, BeyondItem::Railing { rl: rl.clone() }));
            }
        }
    }

    beyond.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
    for (_, _, item) in beyond {
        match item {
            BeyondItem::Wall { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-BEYOND", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-BEYOND", &pts, true);
                stats.wipeouts += 1;
                stats.walls += 1;
            }
            BeyondItem::Opening { op } => {
                draw_opening_projected(
                    &mut entities, &mut hgen, owner, &opts.text_style_name,
                    &op, &basis, "A-SECT-BEYOND", "A-SECT-BEYOND", "A-ANNO-TEXT",
                    u, anno_scale, None, &mut bbox,
                );
                stats.openings += 1;
            }
            BeyondItem::Column { pts } => {
                write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-BEYOND", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-BEYOND", &pts, true);
                stats.wipeouts += 1;
                stats.columns += 1;
            }
            BeyondItem::Railing { rl } => {
                draw_railing_projected(&mut entities, &mut hgen, owner, &rl, &basis, "A-RAIL", "A-SECT-BEYOND", u, &mut stats.wipeouts);
                stats.railings += 1;
            }
        }
    }

    // Stairs
    for st in &resolved.stairs {
        draw_stair_section(&mut entities, &mut hgen, owner, st, &basis, "A-SECT-CUT", "A-SECT-BEYOND", "A-RAIL", u, &mut stats.wipeouts);
        stats.stairs += 1;
    }

    // -----------------------------------------------------------------------
    // 2. CUT elements (Columns -> Walls -> Slabs -> Beams -> Roof)
    // -----------------------------------------------------------------------
    for col in &resolved.columns {
        if col.material.to_ascii_uppercase().contains("WOOD_POLE") || col.tag.to_ascii_uppercase().contains("POLE-ELEC") {
            continue;
        }
        let (cx, cy, cz) = (col.x, col.y, col.z);
        let half_perp = if basis.axis == 'x' { col.depth * 0.5 } else { col.width * 0.5 };
        if basis.plane_signed_dist(cx, cy).abs() <= half_perp + 0.15 {
            let cap_z = column_roof_cap_z(cx, cy, &resolved.roofs);
            let z_top = match cap_z { Some(c) => (cz + col.height).min(c), None => cz + col.height };
            if z_top <= cz + 0.05 {
                continue;
            }
            let half_u = if basis.axis == 'x' { col.width * 0.5 } else { col.depth * 0.5 };
            let um = basis.project(cx, cy, cz).0;
            u_vals.push(um - half_u);
            u_vals.push(um + half_u);
            let (x0, x1, y0, y1) = ((um - half_u) * u, (um + half_u) * u, cz * u, z_top * u);
            let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
            write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts);
            write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts, true);
            draw_cut_rect_hatch(&mut entities, &mut hgen, owner, x0, x1, y0, y1, "A-SECT-HATCH", u);
            lowest_z_m = lowest_z_m.min(cz);
            stats.wipeouts += 1;
            stats.columns += 1;
        }
    }

    for w in &resolved.walls {
        let prof3 = wall_3d_profile(w, &storey_elevs);
        if prof3.len() < 3 {
            continue;
        }
        let projs: Vec<_> = prof3.iter().map(|p| basis.project(p.0, p.1, p.2)).collect();
        let d_min = projs.iter().map(|p| p.2).fold(f64::INFINITY, f64::min);
        let d_max = projs.iter().map(|p| p.2).fold(f64::NEG_INFINITY, f64::max);
        if !(d_min <= 0.05 && d_max >= -0.05) {
            continue;
        }
        let u0 = projs.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
        let u1 = projs.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
        let z0 = projs.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
        let z1 = projs.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
        u_vals.push(u0);
        u_vals.push(u1);
        if u1 - u0 < 0.05 {
            let uc = 0.5 * (u0 + u1);
            let hw = w.thickness * 0.5;
            let (x0, x1, y0, y1) = ((uc - hw) * u, (uc + hw) * u, z0 * u, z1 * u);
            let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
            write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts);
            write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts, true);
            draw_cut_rect_hatch(&mut entities, &mut hgen, owner, x0, x1, y0, y1, "A-SECT-HATCH", u);
        } else {
            let pts_2d: Vec<Point2> = projs.iter().map(|p| (p.0 * u, p.1 * u)).collect();
            write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts_2d);
            write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts_2d, true);
        }
        stats.wipeouts += 1;
        stats.walls += 1;
    }

    for sl in &resolved.slabs {
        let tu = sl.tag.to_ascii_uppercase();
        let mu = sl.material.to_ascii_uppercase();
        if tu.contains("ROAD") || mu.contains("CONCRETE_ROAD") || mu.contains("FLOOR_FINISH") {
            continue;
        }
        for (u0, u1) in intersect_poly_with_plane(&sl.boundary, &basis) {
            u_vals.push(u0);
            u_vals.push(u1);
            let (x0, x1, y0, y1) = (u0 * u, u1 * u, (sl.elevation - sl.thickness) * u, sl.elevation * u);
            let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
            write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts);
            write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts, true);
            draw_cut_rect_hatch(&mut entities, &mut hgen, owner, x0, x1, y0, y1, "A-SECT-HATCH", u);
            lowest_z_m = lowest_z_m.min(sl.elevation - sl.thickness);
            stats.wipeouts += 1;
            stats.slabs += 1;
        }
    }

    for bm in &resolved.beams {
        let d1 = basis.plane_signed_dist(bm.start[0], bm.start[1]);
        let d2 = basis.plane_signed_dist(bm.end[0], bm.end[1]);
        let z_top = bm.start[2].max(bm.end[2]);
        if d1.abs() <= 0.22 && d2.abs() <= 0.22 {
            let u1 = basis.project(bm.start[0], bm.start[1], z_top).0;
            let u2 = basis.project(bm.end[0], bm.end[1], z_top).0;
            let (ua, ub) = (u1.min(u2), u1.max(u2));
            if ub - ua > 0.05 {
                let (x0, x1, y0, y1) = (ua * u, ub * u, (z_top - bm.depth) * u, z_top * u);
                let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
                write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts, true);
                draw_cut_rect_hatch(&mut entities, &mut hgen, owner, x0, x1, y0, y1, "A-SECT-HATCH", u);
                lowest_z_m = lowest_z_m.min(z_top - bm.depth);
                stats.wipeouts += 1;
                stats.beams += 1;
            }
        } else if (d1 <= 0.0 && d2 >= 0.0) || (d2 <= 0.0 && d1 >= 0.0) {
            let denom = d2 - d1;
            if denom.abs() > 1e-9 {
                let t = (0.0 - d1) / denom;
                let ix = bm.start[0] + t * (bm.end[0] - bm.start[0]);
                let iy = bm.start[1] + t * (bm.end[1] - bm.start[1]);
                let uc = basis.project(ix, iy, z_top).0;
                let (x0, x1, y0, y1) = ((uc - bm.width * 0.5) * u, (uc + bm.width * 0.5) * u, (z_top - bm.depth) * u, z_top * u);
                let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
                write_wipeout(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts);
                write_lwpolyline(&mut entities, &mut hgen, owner, "A-SECT-CUT", &pts, true);
                draw_cut_rect_hatch(&mut entities, &mut hgen, owner, x0, x1, y0, y1, "A-SECT-HATCH", u);
                lowest_z_m = lowest_z_m.min(z_top - bm.depth);
                stats.wipeouts += 1;
                stats.beams += 1;
            }
        }
    }

    // Cut Roof profile + rafters + purlin markers + eave gutters
    let mut max_ridge_z: Option<f64> = None;
    for rf in &resolved.roofs {
        let (faces, ridge_z) = roof_3d_faces(rf);
        max_ridge_z = Some(max_ridge_z.map_or(ridge_z, |m| m.max(ridge_z)));
        let Some((rx0, rx1, ry0, ry1, _)) = roof_eave_bounds(rf) else {
            continue;
        };
        let cut_c = basis.cut_coord.unwrap_or(0.0);
        let (d_lo, d_hi, peak_cut) = if basis.axis == 'x' {
            (ry0 - cut_c, ry1 - cut_c, 0.5 * (ry0 + ry1))
        } else {
            (rx0 - cut_c, rx1 - cut_c, 0.5 * (rx0 + rx1))
        };
        if !(d_lo <= 0.05 && d_hi >= -0.05) {
            continue;
        }
        let roof_basis = ViewBasis {
            cut_coord: Some(peak_cut),
            ..basis.clone()
        };
        stats.roofs += 1;
        let mut slope_callout_pt: Option<Point2> = None;
        let mut tile_callout_pt: Option<Point2> = None;
        let mut gutter_callout_pt: Option<Point2> = None;
        let mut ridge_callout_pt: Option<Point2> = None;
        let mut purlin_callout_pt: Option<Point2> = None;

        for (kind, f3) in &faces {
            if *kind != "slope" {
                continue;
            }
            if let Some(((u0, z0), (u1, z1))) = intersect_3d_poly_with_plane(f3, &roof_basis) {
                u_vals.push(u0);
                u_vals.push(u1);
                let dx = u1 - u0;
                let dz = z1 - z0;
                let slen = dx.hypot(dz);
                if slen > 0.2 {
                    let (mut nx, mut nz) = (-dz / slen, dx / slen);
                    if nz < 0.0 { nx = -nx; nz = -nz; }
                    let tile_off = 0.055;
                    let (tu0, tz0) = (u0 + nx * tile_off, z0 + nz * tile_off);
                    let (tu1, tz1) = (u1 + nx * tile_off, z1 + nz * tile_off);
                    draw_double_line_strip(
                        &mut entities, &mut hgen, owner,
                        (tu0 * u, tz0 * u),
                        (tu1 * u, tz1 * u),
                        0.04 * u, "A-ROOF", true, &mut stats.wipeouts,
                    );
                    if tile_callout_pt.is_none() && dx.abs() > 1e-6 && dz.abs() > 0.25 && z0.min(z1) <= rf.elevation + 0.15 {
                        tile_callout_pt = Some(((tu0 + dx * 0.35) * u, (tz0 + dz * 0.35) * u));
                        let (low_u, low_z) = if z0 <= z1 { (u0, z0) } else { (u1, z1) };
                        let dir_out = if low_u <= 0.5 * (u0 + u1) { -1.0 } else { 1.0 };
                        let gx = (low_u + dir_out * 0.06) * u;
                        let gz = (low_z - 0.06) * u;
                        let gpts = rect_corners(gx, gz, 0.14 * u, 0.14 * u, 0.0);
                        write_wipeout(&mut entities, &mut hgen, owner, "A-GUTTER", &gpts);
                        write_lwpolyline(&mut entities, &mut hgen, owner, "A-GUTTER", &gpts, true);
                        stats.wipeouts += 1;
                        gutter_callout_pt = Some((gx, gz));
                    }
                }
            }
        }

        // Parametric 3D roof framing sliced against roof_basis (matching roof_framing.py)
        let members = generate_roof_framing_3d(rf, 1.00, 0.70);
        let mut has_in_plane_rafter = false;
        let parallel_tol = 0.52;
        for m in &members {
            let d0 = roof_basis.plane_signed_dist(m.start.0, m.start.1);
            let d1 = roof_basis.plane_signed_dist(m.end.0, m.end.1);
            if d0.abs() <= parallel_tol && d1.abs() <= parallel_tol {
                let p0 = roof_basis.project(m.start.0, m.start.1, m.start.2);
                let p1 = roof_basis.project(m.end.0, m.end.1, m.end.2);
                if (p1.0 - p0.0).hypot(p1.1 - p0.1) > 0.08 {
                    if m.kind == "RAFTER" {
                        has_in_plane_rafter = true;
                        if slope_callout_pt.is_none() {
                            slope_callout_pt = Some((0.5 * (p0.0 + p1.0) * u, 0.5 * (p0.1 + p1.1) * u));
                        }
                    } else if m.kind == "RIDGE" && ridge_callout_pt.is_none() {
                        ridge_callout_pt = Some((0.5 * (p0.0 + p1.0) * u, 0.5 * (p0.1 + p1.1) * u));
                    }
                    draw_double_line_strip(
                        &mut entities, &mut hgen, owner,
                        (p0.0 * u, p0.1 * u),
                        (p1.0 * u, p1.1 * u),
                        m.depth * u, "S-TRUSS", true, &mut stats.wipeouts,
                    );
                }
            } else if (d0 <= 0.0 && d1 >= 0.0) || (d1 <= 0.0 && d0 >= 0.0) {
                let denom = d1 - d0;
                if denom.abs() > 1e-9 {
                    let t = (0.0 - d0) / denom;
                    let ix = m.start.0 + t * (m.end.0 - m.start.0);
                    let iy = m.start.1 + t * (m.end.1 - m.start.1);
                    let iz = m.start.2 + t * (m.end.2 - m.start.2);
                    let pr = roof_basis.project(ix, iy, iz);
                    let pts = if m.kind == "PURLIN" {
                        let ang = if roof_basis.axis == 'y' && roof_basis.look_sign > 0.0 { -m.pitch_deg } else { m.pitch_deg };
                        if purlin_callout_pt.is_none() {
                            purlin_callout_pt = Some((pr.0 * u, pr.1 * u));
                        }
                        rect_corners(pr.0 * u, pr.1 * u, m.width * u, m.depth * u, ang)
                    } else {
                        if m.kind == "RIDGE" && ridge_callout_pt.is_none() {
                            ridge_callout_pt = Some((pr.0 * u, pr.1 * u));
                        }
                        rect_corners(pr.0 * u, pr.1 * u, m.width * u, m.depth * u, 0.0)
                    };
                    write_wipeout(&mut entities, &mut hgen, owner, "S-TRUSS", &pts);
                    write_lwpolyline(&mut entities, &mut hgen, owner, "S-TRUSS", &pts, true);
                    stats.wipeouts += 1;
                }
            }
        }

        if !has_in_plane_rafter {
            for (kind, f3) in &faces {
                if *kind != "slope" { continue; }
                if let Some(((u0, z0), (u1, z1))) = intersect_3d_poly_with_plane(f3, &roof_basis) {
                    if (z1 - z0).abs() > 0.25 {
                        let dx = u1 - u0;
                        let dz = z1 - z0;
                        let slen = dx.hypot(dz);
                        if slen > 0.2 {
                            let (mut nx, mut nz) = (dz / slen, -dx / slen);
                            if nz > 0.0 { nx = -nx; nz = -nz; }
                            let (ru0, rz0) = (u0 + nx * 0.06, z0 + nz * 0.06);
                            let (ru1, rz1) = (u1 + nx * 0.06, z1 + nz * 0.06);
                            draw_double_line_strip(
                                &mut entities, &mut hgen, owner,
                                (ru0 * u, rz0 * u),
                                (ru1 * u, rz1 * u),
                                0.10 * u, "S-TRUSS", true, &mut stats.wipeouts,
                            );
                            if slope_callout_pt.is_none() {
                                slope_callout_pt = Some((0.5 * (ru0 + ru1) * u, 0.5 * (rz0 + rz1) * u));
                            }
                        }
                    }
                }
            }
        }

        // 5 Roof leader callouts on highest main roof (matching sections.py)
        let is_highest = max_ridge_z.map_or(false, |m| (ridge_z - m).abs() < 1e-6);
        if is_highest {
            let ch_call = 120.0 * anno_scale;
            let dot_r = 0.045 * u;
            let mut emit_callout = |target: Option<Point2>, land: Point2, text: &str, align_right: bool| {
                if let Some(tpt) = target {
                    let sh_len = if align_right { -0.45 } else { 0.45 } * u;
                    let sh = (land.0 + sh_len, land.1);
                    write_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", tpt.0, tpt.1, dot_r);
                    write_lwpolyline(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &[tpt, land, sh], false);
                    let pad = if align_right { -0.10 } else { 0.10 } * u;
                    write_text_aligned(
                        &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
                        sh.0 + pad, sh.1, ch_call, text,
                        if align_right { 2 } else { 0 }, 2,
                    );
                }
            };
            if let Some(pt) = ridge_callout_pt {
                emit_callout(Some(pt), (pt.0 + 0.9 * u, pt.1 + 0.65 * u), "อกไก่: 2C-100x50x20x2.3mm", false);
            }
            if let Some(pt) = tile_callout_pt {
                let mat = if rf.material.is_empty() { "ROOF_TILE" } else { rf.material.as_str() };
                emit_callout(Some(pt), (pt.0 - 1.2 * u, pt.1 + 0.95 * u), &format!("วัสดุมุงหลังคา ({})", mat), true);
            }
            if let Some(pt) = purlin_callout_pt {
                emit_callout(Some(pt), (pt.0 - 1.5 * u, pt.1 + 0.35 * u), "แป: แปสำเร็จรูป/เหล็กกล่อง @0.35m", true);
            }
            if let Some(pt) = slope_callout_pt {
                emit_callout(Some(pt), (pt.0 + 1.5 * u, pt.1 - 0.65 * u), "จันทัน: C-100x50x20x2.3mm @1.00m", false);
            }
            if let Some(pt) = gutter_callout_pt {
                emit_callout(Some(pt), (pt.0 - 0.9 * u, pt.1 - 0.45 * u), "รางน้ำฝนสำเร็จรูป", true);
            }
        }
    }

    // -----------------------------------------------------------------------
    // 3. Cut Room Labels (IfcSpace strictly straddling the cut plane)
    // -----------------------------------------------------------------------
    let room_h = 165.0 * anno_scale;
    for sp in &resolved.spaces {
        if sp.boundary.len() < 3 {
            continue;
        }
        let ds: Vec<f64> = sp.boundary.iter().map(|p| basis.plane_signed_dist(p[0], p[1])).collect();
        let d_min = ds.iter().copied().fold(f64::INFINITY, f64::min);
        let d_max = ds.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        if !(d_min < -0.05 && d_max > 0.05) {
            continue;
        }
        let base_ev = storey_elevs.get(&sp.storey).copied().unwrap_or(0.0);
        let sp_h = if sp.height > 0.0 { sp.height } else { 3.0 };
        let label_z = base_ev + (sp_h - 0.55).max(0.80).min(2.15_f64.max(sp_h * 0.76));
        let clean_name = sp.name.split('(').next().unwrap_or(&sp.name).trim();
        for (u0, u1) in intersect_poly_with_plane(&sp.boundary, &basis) {
            if u1 - u0 < 0.8 {
                continue;
            }
            let cx = 0.5 * (u0 + u1) * u;
            write_mtext(
                &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
                cx, label_z * u, room_h,
                &format!("{}\\P{:+.2}m", clean_name, base_ev),
            );
            stats.spaces += 1;
        }
    }

    // -----------------------------------------------------------------------
    // 4. Ground Line, Datum Levels, Vertical Grids, Height Dims & Title
    // -----------------------------------------------------------------------
    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    let u_min_m = if u_vals.is_empty() { if basis.axis == 'x' { gx0 } else { gy0 } } else { u_vals.iter().copied().fold(f64::INFINITY, f64::min) };
    let u_max_m = if u_vals.is_empty() { if basis.axis == 'x' { gx1 } else { gy1 } } else { u_vals.iter().copied().fold(f64::NEG_INFINITY, f64::max) };

    draw_ground_line(&mut entities, &mut hgen, owner, &opts.text_style_name, u_min_m, u_max_m, 0.0, u, anno_scale, &mut bbox);
    draw_datum_levels_and_height_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner, &opts.text_style_name,
        resolved, &basis, u_min_m, u_max_m, max_ridge_z, lowest_z_m, u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        &su, basis.title_th, basis.title_en,
        u_min_m, u_max_m, lowest_z_m.min(0.0), opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    Ok(DxfSheetOutput {
        sheet_id: su,
        title_th: basis.title_th.to_string(),
        title_en: basis.title_en.to_string(),
        dxf_content,
        stats,
    })
}

// ===========================================================================
// SHARED PLAN GRID & DIMS HELPER (S-102, S-103, S-110, A-110)
// ===========================================================================

#[allow(clippy::too_many_arguments)]
fn draw_plan_grids_and_dims(
    entities: &mut String,
    dim_blocks: &mut Vec<DimBlockDef>,
    dim_counter: &mut usize,
    hgen: &mut HandleGen,
    owner: &str,
    resolved: &ResolvedManifest,
    grid_layer: &str,
    dim_layer: &str,
    u: f64,
    anno_scale: f64,
    opts: &DxfOptions,
    bbox: &mut BBox2D,
) -> (f64, f64, f64, f64, f64, f64) {
    let (gx0, gx1, gy0, gy1) = compute_grid_bounds(resolved);
    let mut xs: Vec<(String, f64)> = resolved.grids.axes_x.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
    let mut ys: Vec<(String, f64)> = resolved.grids.axes_y.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
    xs.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
    ys.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

    let grid_ext = opts.grid_ext_mm.max(0.0) * anno_scale;
    let dim_off_1 = opts.dim_offset_1_mm.max(0.0) * anno_scale;
    let dim_off_2 = opts.dim_offset_2_mm.max(opts.dim_offset_1_mm).max(0.0) * anno_scale;
    let max_lbl_len = xs.iter().chain(ys.iter()).map(|(l, _)| l.len()).max().unwrap_or(2) as f64;
    let bubble_h = 250.0 * anno_scale;
    let bubble_r = (350.0 * anno_scale).max(bubble_h * (0.42 * max_lbl_len + 0.55));

    if !xs.is_empty() && !ys.is_empty() {
        let (x_min, x_max) = (gx0 * u, gx1 * u);
        let (y_min, y_max) = (gy0 * u, gy1 * u);
        for (lbl, x) in &xs {
            write_line_lt(entities, hgen, owner, grid_layer, *x, y_min - grid_ext, *x, y_max + grid_ext, "CENTER");
            let by = y_max + grid_ext + bubble_r;
            write_circle(entities, hgen, owner, grid_layer, *x, by, bubble_r);
            write_text_centered(entities, hgen, owner, grid_layer, &opts.text_style_name, *x, by, bubble_h, lbl);
            bbox.include(*x, by + bubble_r);
            bbox.include(*x, y_min - grid_ext);
        }
        for (lbl, y) in &ys {
            write_line_lt(entities, hgen, owner, grid_layer, x_min - grid_ext, *y, x_max + grid_ext, *y, "CENTER");
            let bx = x_min - grid_ext - bubble_r;
            write_circle(entities, hgen, owner, grid_layer, bx, *y, bubble_r);
            write_text_centered(entities, hgen, owner, grid_layer, &opts.text_style_name, bx, *y, bubble_h, lbl);
            bbox.include(bx - bubble_r, *y);
            bbox.include(x_max + grid_ext, *y);
        }
        if opts.include_dimensions {
            for i in 0..xs.len().saturating_sub(1) {
                *dim_counter += 1;
                emit_linear_dimension(
                    entities, dim_blocks, hgen, owner, dim_layer, &opts.text_style_name,
                    *dim_counter, (xs[i].1, y_min), (xs[i + 1].1, y_min), (xs[i].1, y_min - dim_off_1),
                    false, anno_scale, opts.units,
                );
            }
            if xs.len() >= 2 {
                *dim_counter += 1;
                emit_linear_dimension(
                    entities, dim_blocks, hgen, owner, dim_layer, &opts.text_style_name,
                    *dim_counter, (xs[0].1, y_min), (xs[xs.len() - 1].1, y_min), (xs[0].1, y_min - dim_off_2),
                    false, anno_scale, opts.units,
                );
            }
            for i in 0..ys.len().saturating_sub(1) {
                *dim_counter += 1;
                emit_linear_dimension(
                    entities, dim_blocks, hgen, owner, dim_layer, &opts.text_style_name,
                    *dim_counter, (x_max, ys[i].1), (x_max, ys[i + 1].1), (x_max + dim_off_1, ys[i].1),
                    true, anno_scale, opts.units,
                );
            }
            if ys.len() >= 2 {
                *dim_counter += 1;
                emit_linear_dimension(
                    entities, dim_blocks, hgen, owner, dim_layer, &opts.text_style_name,
                    *dim_counter, (x_max, ys[0].1), (x_max, ys[ys.len() - 1].1), (x_max + dim_off_2, ys[0].1),
                    true, anno_scale, opts.units,
                );
            }
        }
    }
    (gx0, gx1, gy0, gy1, grid_ext, bubble_r)
}

fn trim_beam_end_to_cols(p: Point2, other: Point2, cols: &[(f64, f64, f64, f64)], u: f64) -> Point2 {
    let dx = other.0 - p.0;
    let dy = other.1 - p.1;
    let blen = dx.hypot(dy);
    if blen < 1e-6 {
        return p;
    }
    let (ux, uy) = (dx / blen, dy / blen);
    let tol = 0.08 * u;
    let mut best_shift = 0.0_f64;
    for &(cx, cy, hw, hd) in cols {
        if (p.0 - cx).hypot(p.1 - cy) <= hw.max(hd) + tol {
            let shift = ux.abs() * hw + uy.abs() * hd;
            if shift > best_shift {
                best_shift = shift;
            }
        }
    }
    if best_shift > 0.0 && best_shift < blen * 0.45 {
        (p.0 + ux * best_shift, p.1 + uy * best_shift)
    } else {
        p
    }
}

fn is_structural_slab_candidate(sl: &crate::spatial::ResolvedSlab) -> bool {
    let tu = sl.tag.to_ascii_uppercase();
    let mu = sl.material.to_ascii_uppercase();
    !mu.contains("FLOOR_FINISH")
        && !mu.contains("CONCRETE_ROAD")
        && !tu.contains("APRON")
        && !tu.contains("STEP")
        && !tu.contains("ROAD")
}

fn write_text_rotated(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    x: f64,
    y: f64,
    height: f64,
    text: &str,
    rot_deg: f64,
) {
    let h = hgen.alloc();
    pair(out, 0, "TEXT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbText");
    pair_f(out, 10, x);
    pair_f(out, 20, y);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, height);
    pair(out, 1, text);
    pair_f(out, 50, rot_deg);
    pair(out, 7, style);
    pair_i(out, 72, 1);
    pair_f(out, 11, x);
    pair_f(out, 21, y);
    pair_f(out, 31, 0.0);
    pair(out, 100, "AcDbText");
    pair_i(out, 73, 2);
}

// ===========================================================================
// S-102 / S-103: STRUCTURAL FRAMING & GROUND BEAM PLANS
// ===========================================================================

/// Compiles `S-102` (Ground Beam & Stub Column Plan) or `S-103` (Structural Framing Plan).
pub fn compile_structural_framing_plan_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let is_gb = su == "S-102";
    let (title_th, title_en) = if is_gb {
        ("แปลนคานคอดินและเสาตอม่อ", "GROUND BEAM & STUB COLUMN PLAN")
    } else {
        ("แปลนโครงสร้างพื้นและคาน", "STRUCTURAL FRAMING & SLAB PLAN")
    };

    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: su.clone(), ..DxfSheetStats::default() };

    let mut sorted_storeys = resolved.storeys.clone();
    sorted_storeys.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
    let target_storey = sorted_storeys.first().map(|s| s.id.clone()).unwrap_or_else(|| "Ground".to_string());
    let first_floor_storey = sorted_storeys
        .iter()
        .find(|s| {
            let id_l = s.id.to_ascii_lowercase();
            !matches!(id_l.as_str(), "ground" | "gnd" | "subgrade" | "foundation" | "l0" | "s0")
        })
        .map(|s| s.id.clone())
        .unwrap_or_else(|| target_storey.clone());

    let tag_h = 150.0 * anno_scale;
    let small_h = tag_h * 0.88;

    // 1. Slabs (S-SLAB)
    let slabs: Vec<_> = resolved
        .slabs
        .iter()
        .filter(|sl| {
            if !is_structural_slab_candidate(sl) {
                return false;
            }
            if is_gb {
                sl.storey.is_empty() || sl.storey == first_floor_storey
            } else {
                sl.storey.is_empty() || sl.storey == target_storey
            }
        })
        .collect();
    let slab_pfx = if is_gb { "GS" } else { "S" };
    let mut uniq_s: Vec<(i64, String)> = slabs
        .iter()
        .map(|sl| ((sl.thickness * 1000.0).round() as i64, sl.material.clone()))
        .collect();
    uniq_s.sort();
    uniq_s.dedup();
    let slab_codes: HashMap<(i64, String), String> = uniq_s
        .iter()
        .enumerate()
        .map(|(i, k)| (k.clone(), format!("{}{}", slab_pfx, i + 1)))
        .collect();

    for sl in &slabs {
        if sl.boundary.len() < 3 {
            continue;
        }
        let pts: Vec<Point2> = sl.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect();
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-SLAB", &pts, true);
        let cx = pts.iter().map(|p| p.0).sum::<f64>() / pts.len() as f64;
        let cy = pts.iter().map(|p| p.1).sum::<f64>() / pts.len() as f64;
        // Two-way span cross tick symbol
        let sr = 0.25 * u;
        write_line(&mut entities, &mut hgen, owner, "S-SLAB", cx - sr, cy, cx + sr, cy);
        write_line(&mut entities, &mut hgen, owner, "S-SLAB", cx, cy - sr, cx, cy + sr);
        let key = ((sl.thickness * 1000.0).round() as i64, sl.material.clone());
        let code = slab_codes.get(&key).map(|s| s.as_str()).unwrap_or("S1");
        let label = format!("{} (t={:.2})\\P{:+.2}m", code, sl.thickness, sl.elevation);
        write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, cx, cy, small_h * 0.9, &label);
        for &(px, py) in &pts { bbox.include(px, py); }
        stats.slabs += 1;
    }

    // 2. Footings on S-102 (dashed reference)
    if is_gb {
        for f in &resolved.footings {
            if !f.storey.is_empty() && f.storey != target_storey {
                continue;
            }
            let rect = if f.boundary.len() >= 3 {
                f.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect()
            } else {
                rect_corners(f.position[0] * u, f.position[1] * u, f.width * u, f.depth * u, 0.0)
            };
            write_lwpolyline_lt(&mut entities, &mut hgen, owner, "S-FNDN", &rect, true, "DASHED");
            for &(px, py) in &rect { bbox.include(px, py); }
            stats.footings += 1;
        }
    }

    // 3. Columns (S-COLS, hatched + C1/C2 mark)
    let cols: Vec<_> = resolved
        .columns
        .iter()
        .filter(|c| {
            let st_ok = c.storey.is_empty() || c.storey == target_storey;
            let mu = c.material.to_ascii_uppercase();
            let tu = c.tag.to_ascii_uppercase();
            st_ok && !mu.contains("WOOD") && !tu.contains("POLE-ELEC")
        })
        .collect();
    let col_boxes: Vec<(f64, f64, f64, f64)> = cols
        .iter()
        .map(|c| (c.x * u, c.y * u, c.width * 0.5 * u, c.depth * 0.5 * u))
        .collect();
    let mut uniq_c: Vec<(i64, i64, String)> = cols
        .iter()
        .map(|c| {
            let (kw, kd) = fmt_size_key(c.width, c.depth);
            (kw, kd, c.material.clone())
        })
        .collect();
    uniq_c.sort();
    uniq_c.dedup();
    let col_codes: HashMap<(i64, i64, String), String> = uniq_c
        .iter()
        .enumerate()
        .map(|(i, k)| (k.clone(), format!("C{}", i + 1)))
        .collect();
    for c in &cols {
        let (cx, cy) = (c.x * u, c.y * u);
        let corners = rect_corners(cx, cy, c.width * u, c.depth * u, c.rotation_deg);
        if opts.include_hatches {
            write_solid_hatch(&mut entities, &mut hgen, owner, "A-HATCH", &corners);
        }
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &corners, true);
        let (kw, kd) = fmt_size_key(c.width, c.depth);
        let code = col_codes.get(&(kw, kd, c.material.clone())).map(|s| s.as_str()).unwrap_or("C1");
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            cx + (c.width * 0.5 + 0.14) * u, cy + (c.depth * 0.5 + 0.14) * u,
            small_h, code, 0, 1,
        );
        stats.columns += 1;
    }

    // 4. Beams (S-BEAM, trimmed to column faces + GB1/GB2 or B1/B2/SB1/CB1 labels)
    let beam_prefix = |b: &crate::spatial::ResolvedBeam| -> &'static str {
        let tu = b.tag.to_ascii_uppercase();
        let mu = b.material.to_ascii_uppercase();
        if tu.contains("CURB") { "CURB" }
        else if is_gb { "GB" }
        else if mu.contains("STEEL") { "SB" }
        else if tu.contains("BALC") { "CB" }
        else { "B" }
    };
    let beams: Vec<_> = resolved
        .beams
        .iter()
        .filter(|b| {
            if is_gb {
                b.storey.is_empty() || b.storey == target_storey || b.storey == first_floor_storey
            } else {
                b.storey.is_empty() || b.storey == target_storey
            }
        })
        .collect();
    let mut uniq_b: Vec<(&'static str, i64, i64, String)> = beams
        .iter()
        .filter(|b| beam_prefix(b) != "CURB")
        .map(|b| {
            let (kw, kd) = fmt_size_key(b.width, b.depth);
            (beam_prefix(b), kw, kd, b.material.clone())
        })
        .collect();
    uniq_b.sort();
    uniq_b.dedup();
    let mut pfx_counters: HashMap<&'static str, usize> = HashMap::new();
    let mut beam_codes: HashMap<(&'static str, i64, i64, String), String> = HashMap::new();
    for k in &uniq_b {
        let cnt = pfx_counters.entry(k.0).or_insert(0);
        *cnt += 1;
        beam_codes.insert(k.clone(), format!("{}{}", k.0, cnt));
    }

    let mut grouped_lbls: BTreeMap<(i64, i64, i64), (f64, f64, f64, Vec<String>)> = BTreeMap::new();
    for b in &beams {
        let p1_raw = (b.start[0] * u, b.start[1] * u);
        let p2_raw = (b.end[0] * u, b.end[1] * u);
        let p1 = trim_beam_end_to_cols(p1_raw, p2_raw, &col_boxes, u);
        let p2 = trim_beam_end_to_cols(p2_raw, p1_raw, &col_boxes, u);
        if let Some(rect) = segment_rect(p1.0, p1.1, p2.0, p2.1, b.width * u) {
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-BEAM", &rect, true);
            for &(px, py) in &rect { bbox.include(px, py); }
            stats.beams += 1;
        }
        let pfx = beam_prefix(b);
        if pfx == "CURB" {
            continue;
        }
        let dx = p2_raw.0 - p1_raw.0;
        let dy = p2_raw.1 - p1_raw.1;
        let blen = dx.hypot(dy);
        if blen < 1.2 * u {
            continue;
        }
        let (mut nx, mut ny) = (-dy / blen, dx / blen);
        let mut ang = dy.atan2(dx).to_degrees();
        if ang > 90.0 || ang < -90.0 {
            ang += 180.0;
            nx = -nx;
            ny = -ny;
        }
        let (kw, kd) = fmt_size_key(b.width, b.depth);
        let code = beam_codes.get(&(pfx, kw, kd, b.material.clone())).cloned().unwrap_or_else(|| "B1".to_string());
        let off = b.width * 0.5 * u + small_h * 0.85;
        let lx = 0.5 * (p1_raw.0 + p2_raw.0) + nx * off;
        let ly = 0.5 * (p1_raw.1 + p2_raw.1) + ny * off;
        let gkey = ((lx * 20.0 / u).round() as i64, (ly * 20.0 / u).round() as i64, ang.round() as i64);
        let entry = grouped_lbls.entry(gkey).or_insert((lx, ly, ang, Vec::new()));
        if !entry.3.contains(&code) {
            entry.3.push(code);
        }
    }
    for (lx, ly, ang, codes) in grouped_lbls.into_values() {
        write_text_rotated(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, lx, ly, small_h, &codes.join("/"), ang);
    }

    // 5. Grids & Dimensions
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "S-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    // 6. STRUCTURAL LEGEND (single MTEXT matching Python annotations.py)
    let mut leg = vec!["STRUCTURAL LEGEND (สัญลักษณ์โครงสร้าง)".to_string()];
    for (i, (kw, kd, mat)) in uniq_c.iter().enumerate() {
        let lbl = if is_gb { "เสาตอม่อ" } else { "เสา" };
        leg.push(format!("C{} : {} {:.2} x {:.2} m ({})", i + 1, lbl, *kw as f64 / 1000.0, *kd as f64 / 1000.0, mat));
    }
    for k in &uniq_b {
        if let Some(code) = beam_codes.get(k) {
            leg.push(format!("{} : คาน {:.2} x {:.2} m ({})", code, k.1 as f64 / 1000.0, k.2 as f64 / 1000.0, k.3));
        }
    }
    for (i, (kt, mat)) in uniq_s.iter().enumerate() {
        leg.push(format!("{}{} : พื้นหล่อในที่ หนา {:.2} m ({})", slab_pfx, i + 1, *kt as f64 / 1000.0, mat));
    }
    let lx = (gx1 + 3.2) * u;
    let ly = gy1 * u;
    write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, lx + 2.0 * u, ly, small_h, &leg.join("\\P"));
    bbox.include(lx + 4.5 * u, ly);

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        &su, title_th, title_en, gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    Ok(DxfSheetOutput { sheet_id: su, title_th: title_th.to_string(), title_en: title_en.to_string(), dxf_content, stats })
}

// ===========================================================================
// S-110: ROOF FRAMING PLAN
// ===========================================================================

/// Compiles `S-110` (Roof Structural Framing Plan) targeting the highest storey (`Roof`).
pub fn compile_roof_framing_plan_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "S-110".to_string(), ..DxfSheetStats::default() };

    let target_storey = resolved
        .storeys
        .iter()
        .max_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal))
        .map(|s| s.id.clone())
        .unwrap_or_else(|| "Roof".to_string());
    let small_h = 132.0 * anno_scale;

    // 1. Roof tie beams (S-BEAM)
    let cols: Vec<_> = resolved
        .columns
        .iter()
        .filter(|c| (c.storey.is_empty() || c.storey == target_storey) && !c.material.to_ascii_uppercase().contains("WOOD"))
        .collect();
    let col_boxes: Vec<(f64, f64, f64, f64)> = cols.iter().map(|c| (c.x * u, c.y * u, c.width * 0.5 * u, c.depth * 0.5 * u)).collect();
    for b in resolved.beams.iter().filter(|b| b.storey.is_empty() || b.storey == target_storey) {
        let p1 = trim_beam_end_to_cols((b.start[0] * u, b.start[1] * u), (b.end[0] * u, b.end[1] * u), &col_boxes, u);
        let p2 = trim_beam_end_to_cols((b.end[0] * u, b.end[1] * u), (b.start[0] * u, b.start[1] * u), &col_boxes, u);
        if let Some(rect) = segment_rect(p1.0, p1.1, p2.0, p2.1, b.width * u) {
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-BEAM", &rect, true);
            stats.beams += 1;
        }
    }

    // 2. Roof columns (S-COLS)
    for c in &cols {
        let corners = rect_corners(c.x * u, c.y * u, c.width * u, c.depth * u, c.rotation_deg);
        if opts.include_hatches {
            write_solid_hatch(&mut entities, &mut hgen, owner, "A-HATCH", &corners);
        }
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &corners, true);
        stats.columns += 1;
    }

    // 3. Dashed roof eave outlines (A-ROOF) + parametric 3D framing projected to XY (S-TRUSS)
    let mut callout_rafter: Option<Point2> = None;
    let mut callout_purlin: Option<Point2> = None;
    let mut callout_ridge: Option<Point2> = None;
    for rf in &resolved.roofs {
        if let Some((x0, x1, y0, y1, _)) = roof_eave_bounds(rf) {
            let eave = vec![(x0 * u, y0 * u), (x1 * u, y0 * u), (x1 * u, y1 * u), (x0 * u, y1 * u)];
            write_lwpolyline_lt(&mut entities, &mut hgen, owner, "A-ROOF", &eave, true, "DASHED");
            for &(px, py) in &eave { bbox.include(px, py); }
            stats.roofs += 1;
        }
        for m in generate_roof_framing_3d(rf, 1.00, 0.70) {
            if m.kind == "EAVE" || m.kind == "KING_POST" {
                continue;
            }
            let (ax, ay, bx, by) = (m.start.0 * u, m.start.1 * u, m.end.0 * u, m.end.1 * u);
            if (bx - ax).hypot(by - ay) < 0.05 * u {
                continue;
            }
            if m.kind == "RIDGE" || m.kind == "HIP" {
                let mut dummy = 0usize;
                draw_double_line_strip(&mut entities, &mut hgen, owner, (ax, ay), (bx, by), 0.10 * u, "S-TRUSS", false, &mut dummy);
                if callout_ridge.is_none() {
                    callout_ridge = Some((0.5 * (ax + bx), 0.5 * (ay + by)));
                }
            } else {
                write_line(&mut entities, &mut hgen, owner, "S-TRUSS", ax, ay, bx, by);
                if m.kind == "RAFTER" && callout_rafter.is_none() {
                    callout_rafter = Some((0.5 * (ax + bx), 0.5 * (ay + by)));
                } else if m.kind == "PURLIN" && callout_purlin.is_none() {
                    callout_purlin = Some((0.5 * (ax + bx), 0.5 * (ay + by)));
                }
            }
        }
    }

    // 4. Grids & Dimensions
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "S-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    // 5. Roof framing leader callouts + STRUCTURAL LEGEND
    let mut emit_callout = |pt: Option<Point2>, land: Point2, txt: &str, right: bool| {
        if let Some(t) = pt {
            let sh = (land.0 + if right { -0.4 } else { 0.4 } * u, land.1);
            write_circle(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", t.0, t.1, 0.045 * u);
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &[t, land, sh], false);
            write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, sh.0 + if right { -1.2 } else { 1.2 } * u, sh.1, small_h * 0.9, txt);
        }
    };
    emit_callout(callout_ridge, ((gx1 + 1.2) * u, (gy1 - 1.5) * u), "HR1/RG1 ตะเข้สัน/อกไก่\\P2C-100x50x20x2.3mm", false);
    emit_callout(callout_rafter, ((gx1 + 1.2) * u, (0.5 * (gy0 + gy1)) * u), "R1 จันทัน\\PC-100x50x20x2.3mm @1.00m", false);
    emit_callout(callout_purlin, ((gx0 - 1.2) * u, (gy1 - 2.0) * u), "PL1 แป\\Pแปสำเร็จรูป/เหล็กกล่อง @0.35m", true);

    let leg = [
        "STRUCTURAL LEGEND (สัญลักษณ์โครงสร้าง)",
        "R1 : จันทัน C-100x50x20x2.3mm @1.00m (S-TRUSS)",
        "PL1 : แป แปสำเร็จรูป/เหล็กกล่อง @0.35m (S-TRUSS)",
        "RG1/HR1 : อกไก่/ตะเข้สัน 2C-100x50x20x2.3mm (S-TRUSS)",
    ].join("\\P");
    write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, (gx1 + 5.0) * u, gy1 * u, small_h, &leg);
    bbox.include((gx1 + 7.0) * u, gy1 * u);

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        "S-110", "แปลนโครงสร้างหลังคา", "ROOF FRAMING PLAN", gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput {
        sheet_id: "S-110".to_string(),
        title_th: "แปลนโครงสร้างหลังคา".to_string(),
        title_en: "ROOF FRAMING PLAN".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// A-110: ARCHITECTURAL ROOF PLAN
// ===========================================================================

/// Compiles `A-110` (Architectural Roof Plan & Rainwater Drainage) targeting the highest storey.
pub fn compile_roof_plan_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "A-110".to_string(), ..DxfSheetStats::default() };

    let small_h = 132.0 * anno_scale;
    let mut leg = vec!["ROOF LEGEND (สัญลักษณ์หลังคา)".to_string()];

    // Sort lower roofs first so higher roof WIPEOUT cleanly overlaps below
    let mut roofs_sorted = resolved.roofs.clone();
    roofs_sorted.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));

    for rf in &roofs_sorted {
        let Some((x0, x1, y0, y1, eave_z)) = roof_eave_bounds(rf) else {
            continue;
        };
        let eave = vec![(x0 * u, y0 * u), (x1 * u, y0 * u), (x1 * u, y1 * u), (x0 * u, y1 * u)];
        write_wipeout(&mut entities, &mut hgen, owner, "A-ROOF", &eave);
        stats.wipeouts += 1;
        write_lwpolyline(&mut entities, &mut hgen, owner, "A-ROOF", &eave, true);
        for &(px, py) in &eave { bbox.include(px, py); }
        stats.roofs += 1;

        // Ridge & hip double-lines
        for (a, b) in roof_ridge_hip_edges(rf) {
            let mut dummy = 0usize;
            draw_double_line_strip(&mut entities, &mut hgen, owner, (a.0 * u, a.1 * u), (b.0 * u, b.1 * u), 0.14 * u, "A-ROOF", false, &mut dummy);
        }

        // Perimeter gutter DOUBLE-LINE troughs (0.14m wide) along actual eaves
        let rtype_u = rf.roof_type.to_ascii_uppercase();
        let orient = match rf.ridge_orientation.as_deref().map(|s| s.to_ascii_uppercase()).as_deref() {
            Some("X") => 'X',
            Some("Y") => 'Y',
            _ => if (x1 - x0) >= (y1 - y0) { 'X' } else { 'Y' },
        };
        let gw = 0.14 * u;
        let g_edges: Vec<(Point2, Point2)> = if rtype_u == "GABLE" {
            if orient == 'Y' {
                vec![((x0 * u, y0 * u), (x0 * u, y1 * u)), ((x1 * u, y0 * u), (x1 * u, y1 * u))]
            } else {
                vec![((x0 * u, y0 * u), (x1 * u, y0 * u)), ((x0 * u, y1 * u), (x1 * u, y1 * u))]
            }
        } else {
            vec![
                ((x0 * u, y0 * u), (x1 * u, y0 * u)),
                ((x1 * u, y0 * u), (x1 * u, y1 * u)),
                ((x1 * u, y1 * u), (x0 * u, y1 * u)),
                ((x0 * u, y1 * u), (x0 * u, y0 * u)),
            ]
        };
        let mut dummy_wp = 0usize;
        for (ga, gb) in &g_edges {
            // Offset outward from roof edge so gutter trough sits cleanly outside eave line
            let (dx, dy) = (gb.0 - ga.0, gb.1 - ga.1);
            let len = dx.hypot(dy).max(1e-6);
            let (cx_r, cy_r) = (0.5 * (x0 + x1) * u, 0.5 * (y0 + y1) * u);
            let (mx, my) = (0.5 * (ga.0 + gb.0), 0.5 * (ga.1 + gb.1));
            let (mut nx, mut ny) = (-dy / len, dx / len);
            if nx * (mx - cx_r) + ny * (my - cy_r) < 0.0 {
                nx = -nx;
                ny = -ny;
            }
            let off = gw * 0.5 + 0.01 * u;
            let pa = (ga.0 + nx * off, ga.1 + ny * off);
            let pb = (gb.0 + nx * off, gb.1 + ny * off);
            draw_double_line_strip(&mut entities, &mut hgen, owner, pa, pb, gw, "A-GUTTER", false, &mut dummy_wp);
        }
        // DS markers at outer eave corners
        let g_off = gw * 0.5 + 0.01 * u;
        for &(cx, cy) in &[
            (x0 * u - g_off, y0 * u - g_off),
            (x1 * u + g_off, y0 * u - g_off),
            (x1 * u + g_off, y1 * u + g_off),
            (x0 * u - g_off, y1 * u + g_off),
        ] {
            write_circle(&mut entities, &mut hgen, owner, "A-GUTTER", cx, cy, 0.075 * u);
            write_text_centered(&mut entities, &mut hgen, owner, "A-GUTTER", &opts.text_style_name, cx + 0.25 * u, cy, small_h * 0.72, "DS");
        }

        // Slope arrow & label on roof slope
        let (cx, cy) = (0.5 * (x0 + x1) * u, (y0 + 0.25 * (y1 - y0)) * u);
        write_line(&mut entities, &mut hgen, owner, "A-ROOF", cx, cy + 0.6 * u, cx, cy - 0.6 * u);
        write_line(&mut entities, &mut hgen, owner, "A-ROOF", cx, cy - 0.6 * u, cx - 0.15 * u, cy - 0.35 * u);
        write_line(&mut entities, &mut hgen, owner, "A-ROOF", cx, cy - 0.6 * u, cx + 0.15 * u, cy - 0.35 * u);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ROOF", &opts.text_style_name, cx, cy, small_h * 0.85, &format!("SLOPE {:.0}°", rf.pitch_deg));

        leg.push(format!("{} : {} / {:.0}° / {:+.2}m / OH {:.2}m", rf.tag, rf.roof_type.to_ascii_uppercase(), rf.pitch_deg, eave_z, rf.overhang));
    }
    leg.push("GUTTER : รางน้ำฝนรอบชายคา".to_string());
    leg.push("DS (circle) : รูท่อระบายน้ำฝนบนรางน้ำ Ø75mm".to_string());

    // Grids & Dimensions
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "A-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    write_mtext(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, (gx1 + 4.8) * u, gy1 * u, small_h, &leg.join("\\P"));
    bbox.include((gx1 + 6.8) * u, gy1 * u);

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        "A-110", "แปลนหลังคาและทางระบายน้ำฝน", "ROOF PLAN", gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput {
        sheet_id: "A-110".to_string(),
        title_th: "แปลนหลังคาและทางระบายน้ำฝน".to_string(),
        title_en: "ROOF PLAN".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// A-121 / A-122: REFLECTED CEILING PLANS (RCP)
// ===========================================================================

fn ceiling_spec_for_space(name: &str, tag: &str, storey_h: f64) -> (&'static str, &'static str, f64) {
    let low = format!("{} {}", name, tag).to_ascii_lowercase();
    let std_h = (storey_h - 0.35).min(2.80).max(2.40);
    let bath_h = (std_h - 0.20).min(2.40).max(2.20);
    if low.contains("bath") || low.contains("wc") || low.contains("toilet") || low.contains("ห้องน้ำ") {
        ("C2", "ยิปซั่มกันชื้น 9mm", (bath_h * 100.0).round() / 100.0)
    } else if low.contains("park") || low.contains("porch") || low.contains("balc") || low.contains("yard") || low.contains("terrace") || low.contains("ที่จอด") || low.contains("ระเบียง") {
        ("C3", "ฝ้าภายนอก/ระแนงกันน้ำ", (std_h * 100.0).round() / 100.0)
    } else {
        ("C1", "ยิปซั่มฉาบเรียบ 9mm", (std_h * 100.0).round() / 100.0)
    }
}

/// Compiles `A-121` (FL1 RCP) or `A-122` (FL2 RCP).
pub fn compile_ceiling_plan_to_dxf(
    resolved: &ResolvedManifest,
    sheet_id: &str,
    opts: &DxfOptions,
) -> Result<DxfSheetOutput, String> {
    let su = sheet_id.trim().to_ascii_uppercase();
    let is_f2 = su == "A-122";
    let (title_th, title_en) = if is_f2 {
        ("แปลนฝ้าเพดานชั้น 2", "REFLECTED CEILING PLAN FL.2")
    } else {
        ("แปลนฝ้าเพดานชั้น 1", "REFLECTED CEILING PLAN FL.1")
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

    let mut sorted_storeys = resolved.storeys.clone();
    sorted_storeys.sort_by(|a, b| a.elevation.partial_cmp(&b.elevation).unwrap_or(std::cmp::Ordering::Equal));
    let non_gnd: Vec<_> = sorted_storeys
        .iter()
        .filter(|s| {
            let l = s.id.to_ascii_lowercase();
            !matches!(l.as_str(), "ground" | "gnd" | "subgrade" | "foundation" | "l0" | "s0")
        })
        .collect();
    let target_st = if is_f2 {
        non_gnd.get(1).or_else(|| non_gnd.first()).copied().unwrap_or(&sorted_storeys[0])
    } else {
        non_gnd.first().copied().unwrap_or(&sorted_storeys[0])
    };
    let target_id = target_st.id.clone();
    let storey_h = if target_st.height > 0.0 { target_st.height } else { 3.0 };
    let storey_label = if is_f2 { "FL2" } else { "FL1" };

    // 1. Walls & Columns shell (inline / embedded BLOCK / external XREF)
    emit_arch_bg_for_storey(
        &mut entities, &mut custom_blocks, &mut hgen, owner,
        resolved, &target_id, storey_label, true, false,
        u, opts, anno_scale, &mut bbox, &mut stats,
    );

    // 2. Grids & Dimensions
    let (gx0, gx1, gy0, gy1, _, _) = draw_plan_grids_and_dims(
        &mut entities, &mut dim_blocks, &mut dim_counter, &mut hgen, owner,
        resolved, "A-GRID", "A-ANNO-DIMS", u, anno_scale, opts, &mut bbox,
    );
    stats.dimensions = dim_counter;

    // 3. Ceiling finish zones, wet/ext grids, downlight symbols, and room labels
    let small_h = 132.0 * anno_scale;
    let mut used_codes: BTreeMap<&'static str, (&'static str, f64)> = BTreeMap::new();
    for sp in resolved.spaces.iter().filter(|s| s.storey == target_id) {
        if sp.boundary.len() < 3 {
            continue;
        }
        let pts: Vec<Point2> = sp.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect();
        let (code, desc, ch_m) = ceiling_spec_for_space(&sp.name, &sp.tag, storey_h);
        used_codes.insert(code, (desc, ch_m));
        write_lwpolyline(&mut entities, &mut hgen, owner, "A-CLNG", &pts, true);

        let x0 = pts.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
        let x1 = pts.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
        let y0 = pts.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
        let y1 = pts.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
        let (cx, cy) = (0.5 * (x0 + x1), 0.5 * (y0 + y1));

        if code == "C2" {
            let step = 0.60 * u;
            let mut gx = x0 + step;
            while gx < x1 - 0.05 * u {
                write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", gx, y0, gx, y1, "DASHED");
                gx += step;
            }
            let mut gy = y0 + step;
            while gy < y1 - 0.05 * u {
                write_line_lt(&mut entities, &mut hgen, owner, "A-ELEV-FINE", x0, gy, x1, gy, "DASHED");
                gy += step;
            }
        } else if code == "C3" {
            let step = 0.30 * u;
            let mut gy = y0 + step;
            while gy < y1 - 0.05 * u {
                write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", x0, gy, x1, gy);
                gy += step;
            }
        }

        // Recessed downlight fixtures (1x1, 1x2, or 2x2 based on room size)
        let nx = if (x1 - x0) >= 3.2 * u { 2 } else { 1 };
        let ny = if (y1 - y0) >= 3.2 * u { 2 } else { 1 };
        let lr = 0.14 * u;
        for ix in 0..nx {
            for iy in 0..ny {
                let lx = x0 + (x1 - x0) * ((ix as f64 + 0.5) / nx as f64);
                let ly = y0 + (y1 - y0) * ((iy as f64 + 0.5) / ny as f64);
                let c_pts: Vec<Point2> = (0..12).map(|k| {
                    let a = (k as f64 * 30.0).to_radians();
                    (lx + lr * a.cos(), ly + lr * a.sin())
                }).collect();
                write_wipeout(&mut entities, &mut hgen, owner, "E-LIGHT", &c_pts);
                stats.wipeouts += 1;
                write_circle(&mut entities, &mut hgen, owner, "E-LIGHT", lx, ly, lr);
                write_line(&mut entities, &mut hgen, owner, "E-LIGHT", lx - lr, ly, lx + lr, ly);
                write_line(&mut entities, &mut hgen, owner, "E-LIGHT", lx, ly - lr, lx, ly + lr);
            }
        }

        let clean_name = sp.name.split('(').next().unwrap_or(&sp.name).trim();
        write_mtext(
            &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            cx, cy, small_h * 0.95, &format!("{}\\P{}  {:+.2}m", clean_name, code, ch_m),
        );
        stats.spaces += 1;
    }

    // 4. CEILING LEGEND
    let mut leg = vec!["CEILING LEGEND (สัญลักษณ์ฝ้าเพดาน)".to_string()];
    for (code, (desc, ch_m)) in used_codes {
        leg.push(format!("{}  :  {}  (ระดับ {:+.2} m จากระดับพื้นชั้น)", code, desc, ch_m));
    }
    write_mtext(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, (gx1 + 4.8) * u, gy1 * u, small_h, &leg.join("\\P"));
    bbox.include((gx1 + 7.0) * u, gy1 * u);

    draw_view_title(
        &mut entities, &mut hgen, owner, &opts.text_style_name,
        &su, title_th, title_en, gx0, gx1, gy0 - 3.6, opts.scale, u, anno_scale, &mut bbox,
    );

    let dxf_content = assemble_dxf_document_with_blocks(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, &custom_blocks, anno_scale);
    Ok(DxfSheetOutput { sheet_id: su, title_th: title_th.to_string(), title_en: title_en.to_string(), dxf_content, stats })
}

// ===========================================================================
// A-601: DOOR & WINDOW SCHEDULE
// ===========================================================================

fn infer_opening_spec_row(
    class: &str,
    kind: &str,
    is_fan: bool,
) -> (&'static str, &'static str, &'static str) {
    if is_fan {
        ("กรอบ ABS / PVC สีขาว", "ตะแกรงกันแมลงในตัว", "พัดลมดูดอากาศ 8\" 220V")
    } else if class.eq_ignore_ascii_case("IfcDoor") {
        if matches!(kind, "SLIDING" | "SLIDING_BYPASS" | "BIFOLD" | "PIVOT") {
            ("อลูมิเนียมอบขาว 1.5mm", "กระจกเขียวตัดแสง 6mm", "ล้อเลื่อน+มือจับ+ล็อค")
        } else {
            ("วงกบไม้เนื้อแข็ง/PVC", "บานไม้/UPVC ทึบ", "ลูกบิด+บานพับ 3 ตัว")
        }
    } else {
        ("อลูมิเนียมอบขาว 1.2mm", "กระจกเขียวตัดแสง 5mm", "มือจับล็อค+มุ้งลวด")
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_opening_plan_symbol(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    kind: &str,
    cx: f64,
    cy: f64,
    width: f64,
    thick: f64,
    layer: &str,
    fine_layer: &str,
    swing_left: bool,
    flip_side: f64,
    u: f64,
    wipeout_count: &mut usize,
) {
    let hw = width * 0.5;
    let ht = thick * 0.5;
    let fw = (0.05 * u).min(width * 0.08);
    let iw = width - 2.0 * fw;
    let ix0 = cx - hw + fw;
    let ix1 = cx + hw - fw;
    let fs = if flip_side >= 0.0 { 1.0 } else { -1.0 };

    let outer = rect_pts_2d(cx - hw, cy - ht, cx + hw, cy + ht);
    write_wipeout(entities, hgen, owner, layer, &outer);
    *wipeout_count += 1;

    // Outer jamb frames at both ends
    write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(cx - hw, cy - ht, ix0, cy + ht), true);
    write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(ix1, cy - ht, cx + hw, cy + ht), true);

    match kind {
        "SWING" => {
            let (hx, sgn) = if swing_left { (ix0, 1.0) } else { (ix1, -1.0) };
            let leaf_t = (0.04 * u).min(thick * 0.3);
            let (lx0, lx1) = if swing_left { (hx, hx + leaf_t) } else { (hx - leaf_t, hx) };
            let (ly0, ly1) = if fs >= 0.0 { (cy, cy + iw) } else { (cy - iw, cy) };
            write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(lx0, ly0, lx1, ly1), true);
            let n_seg = 12usize;
            let arc_pts: Vec<Point2> = (0..=n_seg)
                .map(|i| {
                    let a = (std::f64::consts::FRAC_PI_2) * (i as f64 / n_seg as f64);
                    (hx + sgn * iw * a.cos(), cy + fs * iw * a.sin())
                })
                .collect();
            write_lwpolyline_lt(entities, hgen, owner, fine_layer, &arc_pts, false, "DASHED");
        }
        "BIFOLD" => {
            write_line(entities, hgen, owner, layer, ix0, cy + ht * 0.4, ix1, cy + ht * 0.4);
            write_line(entities, hgen, owner, layer, ix0, cy - ht * 0.4, ix1, cy - ht * 0.4);
            let fold_d = (thick * 2.2).min(width * 0.16);
            let fold_w = iw * 0.14;
            for (side_x, sgn) in [(ix0, 1.0), (ix1, -1.0)] {
                let pts = [
                    (side_x, cy),
                    (side_x + sgn * fold_w * 0.33, cy - fs * fold_d),
                    (side_x + sgn * fold_w * 0.66, cy),
                    (side_x + sgn * fold_w, cy - fs * fold_d),
                ];
                write_lwpolyline(entities, hgen, owner, layer, &pts, false);
                let ax0 = side_x + sgn * (fold_w + iw * 0.06);
                let ax1 = ax0 + sgn * (iw * 0.12);
                write_line(entities, hgen, owner, fine_layer, ax0, cy - fs * fold_d * 0.5, ax1, cy - fs * fold_d * 0.5);
            }
        }
        "SLIDING" => {
            let n = if width >= 2.2 * u { 4usize } else { 2usize };
            let pw = iw / n as f64;
            let off = ht * 0.32;
            for i in 0..n {
                let px0 = ix0 + pw * i as f64;
                let px1 = px0 + pw;
                let yy = cy + if i % 2 == 0 { off } else { -off };
                write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(px0, yy - ht * 0.18, px1, yy + ht * 0.18), true);
            }
            let ar_y = cy - fs * (ht + 0.16 * u);
            let ar_l = (iw * 0.22).min(0.45 * u);
            let p_left = [(cx - ar_l * 1.15, ar_y), (cx - ar_l * 0.15, ar_y), (cx - ar_l * 0.35, ar_y - fs * ar_l * 0.22)];
            let p_right = [(cx + ar_l * 1.15, ar_y), (cx + ar_l * 0.15, ar_y), (cx + ar_l * 0.35, ar_y - fs * ar_l * 0.22)];
            write_lwpolyline(entities, hgen, owner, fine_layer, &p_left, false);
            write_lwpolyline(entities, hgen, owner, fine_layer, &p_right, false);
        }
        "SLIDING_BYPASS" => {
            let off = ht * 0.30;
            write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(ix0, cy + off - ht * 0.18, cx + fw * 0.3, cy + off + ht * 0.18), true);
            write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(cx - fw * 0.3, cy - off - ht * 0.18, ix1, cy - off + ht * 0.18), true);
            let ar_y = cy - fs * (ht + 0.14 * u);
            let ar_l = (iw * 0.35).min(0.45 * u);
            let p_arr = [(cx - ar_l * 0.5, ar_y), (cx + ar_l * 0.5, ar_y), (cx + ar_l * 0.30, ar_y - fs * ar_l * 0.20)];
            write_lwpolyline(entities, hgen, owner, fine_layer, &p_arr, false);
        }
        "LOUVER" => {
            write_line(entities, hgen, owner, layer, ix0, cy, ix1, cy);
            write_line(entities, hgen, owner, layer, cx, cy - ht * 0.6, cx, cy + ht * 0.6);
            for sx in [-iw * 0.25, iw * 0.25] {
                write_line(entities, hgen, owner, fine_layer, cx + sx - iw * 0.20, cy + ht * 0.35, cx + sx + iw * 0.20, cy + ht * 0.35);
            }
        }
        "AWNING" => {
            let n = if width >= 1.5 * u { 3usize } else { 1usize };
            let bw = iw / n as f64;
            let proj = (thick * 2.1).min(bw * 0.55);
            for i in 0..n {
                let bx0 = ix0 + bw * i as f64;
                let bx1 = bx0 + bw;
                let mid_x = 0.5 * (bx0 + bx1);
                write_lwpolyline(entities, hgen, owner, layer, &rect_pts_2d(bx0, cy - ht * 0.35, bx1, cy + ht * 0.35), true);
                let (py0, py1) = if fs >= 0.0 { (cy + ht * 0.35, cy + ht * 0.35 + proj) } else { (cy + ht * 0.35 - proj, cy + ht * 0.35) };
                write_lwpolyline_lt(entities, hgen, owner, fine_layer, &rect_pts_2d(bx0, py0, bx1, py1), true, "DASHED");
                write_line_lt(entities, hgen, owner, fine_layer, bx0, cy + ht * 0.35 + fs * proj, mid_x, cy + ht * 0.35, "DASHED");
                write_line_lt(entities, hgen, owner, fine_layer, bx1, cy + ht * 0.35 + fs * proj, mid_x, cy + ht * 0.35, "DASHED");
            }
        }
        "PIVOT" => {
            let n = if width >= 1.3 * u { 2usize } else { 1usize };
            let lw = iw / n as f64;
            for i in 0..n {
                let piv_x = ix0 + lw * i as f64 + lw * 0.5;
                let r = lw * 0.5;
                write_line(entities, hgen, owner, layer, piv_x, cy - r, piv_x, cy + r);
                let n_seg = 10usize;
                let arc1: Vec<Point2> = (0..=n_seg).map(|j| {
                    let a = std::f64::consts::FRAC_PI_2 * (j as f64 / n_seg as f64);
                    (piv_x + r * a.cos(), cy + r * a.sin())
                }).collect();
                let arc2: Vec<Point2> = (0..=n_seg).map(|j| {
                    let a = std::f64::consts::FRAC_PI_2 * (j as f64 / n_seg as f64);
                    (piv_x - r * a.cos(), cy - r * a.sin())
                }).collect();
                write_lwpolyline_lt(entities, hgen, owner, fine_layer, &arc1, false, "DASHED");
                write_lwpolyline_lt(entities, hgen, owner, fine_layer, &arc2, false, "DASHED");
            }
        }
        _ => {
            // FIXED
            write_line(entities, hgen, owner, layer, ix0, cy, ix1, cy);
            write_line(entities, hgen, owner, fine_layer, ix0, cy - ht * 0.35, ix1, cy - ht * 0.35);
            write_line(entities, hgen, owner, fine_layer, ix0, cy + ht * 0.35, ix1, cy + ht * 0.35);
        }
    }
}

/// Compiles `A-601` (Door, Window & Exhaust Fan Schedule) with elevation + plan cards and 9-column spec table.
pub fn compile_door_window_schedule_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    // Use 1:25 schedule annotative scale matching Python door_window_schedule.py
    let scale_den = if (opts.scale - 100.0).abs() < 1e-3 { 25.0 } else { opts.scale };
    let dim_anno = (scale_den / 100.0) * (u / 1000.0);
    let h_title = 4.0 * scale_den * (u / 1000.0);
    let h_hdr = 2.4 * scale_den * (u / 1000.0);
    let h_txt = 1.8 * scale_den * (u / 1000.0);

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(65536);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "A-601".to_string(), ..DxfSheetStats::default() };

    let code_map = build_opening_code_map(&resolved.openings);
    let mut buckets: HashMap<String, (ResolvedOpening, usize, Vec<String>)> = HashMap::new();
    for op in &resolved.openings {
        let Some(code) = code_map.get(&op.tag) else { continue; };
        let entry = buckets.entry(code.clone()).or_insert_with(|| (op.clone(), 0, Vec::new()));
        entry.1 += 1;
        if !entry.2.contains(&op.storey) {
            entry.2.push(op.storey.clone());
        }
    }

    let mut items: Vec<(String, ResolvedOpening, usize, String)> = buckets
        .into_iter()
        .map(|(code, (op, qty, mut sts))| {
            sts.sort();
            (code, op, qty, sts.join(", "))
        })
        .collect();
    items.sort_by_key(|(code, _, _, _)| {
        let ord = if code.starts_with('D') { 0 } else if code.starts_with('W') { 1 } else { 2 };
        let num: usize = code.chars().filter(|c| c.is_ascii_digit()).collect::<String>().parse().unwrap_or(999);
        (ord, num, code.clone())
    });

    // Sheet title
    write_text_aligned(
        &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
        0.0, 5.2 * u, h_title,
        "แบบขยายและตารางประตู-หน้าต่าง (DOOR & WINDOW SCHEDULE)", 0, 1,
    );

    if items.is_empty() {
        write_text_aligned(
            &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            0.0, 2.0 * u, h_hdr,
            "ไม่พบรายการประตู-หน้าต่างในโมเดล", 0, 2,
        );
        bbox.include(0.0, 0.0);
        bbox.include(10.0 * u, 5.2 * u);
        let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
        return DxfSheetOutput {
            sheet_id: "A-601".to_string(),
            title_th: "ตารางประตู-หน้าต่าง".to_string(),
            title_en: "DOOR & WINDOW SCHEDULE".to_string(),
            dxf_content,
            stats,
        };
    }

    let basis = ViewBasis {
        title_th: "ตารางประตู-หน้าต่าง",
        title_en: "DOOR & WINDOW SCHEDULE",
        axis: 'x',
        look_sign: 1.0,
        ref_sum: 0.0,
        cut_coord: None,
    };

    // 1. Graphical elevation + plan cards arranged in clean grid (up to 4 cards per row)
    let cols_per_row = 4usize;
    let cell_w = 3.9 * u;
    let cell_h = 5.45 * u;
    let mut max_x = items.len().min(cols_per_row) as f64 * cell_w;
    let mut min_y = 0.0_f64;

    for (idx, (code, op, qty, _locs)) in items.iter().enumerate() {
        let row = idx / cols_per_row;
        let col = idx % cols_per_row;
        let ox = col as f64 * cell_w;
        let oy = -(row as f64 * cell_h);

        let card_top = oy + 4.55 * u;
        let card_bot = oy - 0.55 * u;
        min_y = min_y.min(card_bot - 0.35 * u);
        write_lwpolyline(
            &mut entities, &mut hgen, owner, "A-ELEV-FINE",
            &rect_pts_2d(ox, card_bot, ox + cell_w - 0.25 * u, card_top), true,
        );

        let cx = ox + (cell_w - 0.25 * u) * 0.5;
        let w_m = op.width.clamp(0.35, 2.4) * u;
        let h_m = op.height.clamp(0.35, 2.2) * u;
        let fit_s = 1.0_f64.min((2.2 * u) / w_m.max(1e-4)).min((1.95 * u) / h_m.max(1e-4));
        let dw = w_m * fit_s;
        let dh = h_m * fit_s;
        let (ex0, ex1) = (cx - dw * 0.5, cx + dw * 0.5);
        let ey0 = oy + 1.90 * u;
        let ey1 = ey0 + dh;

        let is_fan = is_exhaust_fan_opening(op);
        let kind = if is_fan { "EXHAUST_FAN" } else { normalize_opening_kind(op) };
        let op_u = op.operation_type.clone().unwrap_or_default().to_ascii_uppercase();

        let mut op_copy = op.clone();
        op_copy.width = dw / u;
        op_copy.height = dh / u;
        op_copy.rotation_deg = 0.0;
        op_copy.position = [cx / u, 0.0, ey0 / u];

        // Elevation symbol (no inline badge; card gets top-left badge)
        draw_opening_projected(
            &mut entities, &mut hgen, owner, &opts.text_style_name,
            &op_copy, &basis, "A-DOOR-WIND", "A-ELEV-FINE", "A-ANNO-TEXT",
            u, dim_anno, None, &mut bbox,
        );
        stats.openings += 1;

        // Plan symbol cleanly below elevation (swinging downward)
        if !is_fan {
            let plan_y = ey0 - 0.42 * u;
            draw_opening_plan_symbol(
                &mut entities, &mut hgen, owner, kind,
                cx, plan_y, dw, 0.14 * u,
                "A-DOOR-WIND", "A-ELEV-FINE",
                op_u.contains("LEFT"), -1.0, u, &mut stats.wipeouts,
            );
        }

        // W x H linear dimensions on elevation with true opening dimension labels
        let w_txt = format!("{:.2}", op.width);
        let h_txt_dim = format!("{:.2}", op.height);
        dim_counter += 1;
        emit_linear_dimension_text(
            &mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (ex0, ey1), (ex1, ey1), (ex0, ey1 + 0.22 * u),
            false, dim_anno, opts.units, Some(&w_txt),
        );
        dim_counter += 1;
        emit_linear_dimension_text(
            &mut entities, &mut dim_blocks, &mut hgen, owner, "A-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (ex1, ey0), (ex1, ey1), (ex1 + 0.22 * u, ey0),
            true, dim_anno, opts.units, Some(&h_txt_dim),
        );

        // Code badge at top-left of card
        let bx = ox + 0.42 * u;
        let by = card_top - 0.36 * u;
        let br = (0.24 * u).max(0.11 * u * (code.len().max(2) as f64 * 0.42 + 0.55));
        write_wipeout(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &rect_pts_2d(bx - br, by - br, bx + br, by + br));
        stats.wipeouts += 1;
        write_circle(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", bx, by, br);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, bx, by, h_hdr * 0.85, code);

        // Compact 2-line caption under card
        let sill = if op.class.eq_ignore_ascii_case("IfcDoor") { 0.0 } else { op.sill_height };
        let cap1 = format!("{:.2}x{:.2}m  |  Sill {:+.2}m", op.width, op.height, sill);
        let cap2 = format!("จำนวน {} ชุด", qty);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, cx, card_bot + 0.28 * u, h_txt * 0.78, &cap1);
        write_text_centered(&mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name, cx, card_bot + 0.10 * u, h_txt * 0.78, &cap2);
    }

    // 2. 9-column Specification summary table below cards
    let tbl_y = min_y - 0.3 * u;
    let col_ws = [1.0 * u, 2.0 * u, 1.8 * u, 1.3 * u, 1.0 * u, 1.8 * u, 2.6 * u, 2.6 * u, 2.5 * u];
    let tbl_w: f64 = col_ws.iter().sum();
    max_x = max_x.max(tbl_w);
    let mut col_xs = vec![0.0_f64];
    for cw in &col_ws {
        col_xs.push(col_xs.last().copied().unwrap_or(0.0) + cw);
    }

    let headers = ["รหัส", "ชนิดบาน", "ขนาด (กxส)", "ขอบล่าง", "จำนวน", "ชั้น/ตำแหน่ง", "กรอบ/วงกบ", "กระจก/หน้าบาน", "อุปกรณ์"];
    let row_h = (0.42 * u).max(h_txt * 2.4);
    let y_hdr_bot = tbl_y - row_h * 1.2;
    write_lwpolyline(&mut entities, &mut hgen, owner, "A-DOOR-WIND", &rect_pts_2d(0.0, y_hdr_bot, tbl_w, tbl_y), true);
    for (i, lbl) in headers.iter().enumerate() {
        if i > 0 {
            write_line(&mut entities, &mut hgen, owner, "A-DOOR-WIND", col_xs[i], y_hdr_bot, col_xs[i], tbl_y);
        }
        write_text_centered(
            &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
            0.5 * (col_xs[i] + col_xs[i + 1]), 0.5 * (tbl_y + y_hdr_bot), h_txt, lbl,
        );
    }

    let mut y_cur = y_hdr_bot;
    for (code, op, qty, locs) in &items {
        let yn = y_cur - row_h;
        write_lwpolyline(&mut entities, &mut hgen, owner, "A-ELEV-FINE", &rect_pts_2d(0.0, yn, tbl_w, y_cur), true);
        for &cx_line in &col_xs[1..col_xs.len() - 1] {
            write_line(&mut entities, &mut hgen, owner, "A-ELEV-FINE", cx_line, yn, cx_line, y_cur);
        }
        let is_fan = is_exhaust_fan_opening(op);
        let kind = if is_fan { "EXHAUST_FAN" } else { normalize_opening_kind(op) };
        let sill = if op.class.eq_ignore_ascii_case("IfcDoor") { 0.0 } else { op.sill_height };
        let (frame, glass, hw) = infer_opening_spec_row(&op.class, kind, is_fan);
        let sz_s = format!("{:.2}x{:.2}", op.width, op.height);
        let sill_s = format!("{:+.2}m", sill);
        let qty_s = qty.to_string();
        let vals = [code.as_str(), kind, sz_s.as_str(), sill_s.as_str(), qty_s.as_str(), locs.as_str(), frame, glass, hw];
        for (i, val) in vals.iter().enumerate() {
            write_text_centered(
                &mut entities, &mut hgen, owner, "A-ANNO-TEXT", &opts.text_style_name,
                0.5 * (col_xs[i] + col_xs[i + 1]), 0.5 * (y_cur + yn), h_txt * 0.90, val,
            );
        }
        y_cur = yn;
    }

    stats.dimensions = dim_counter;
    bbox.include(0.0, y_cur - 0.5 * u);
    bbox.include(max_x, 5.2 * u);

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
    DxfSheetOutput {
        sheet_id: "A-601".to_string(),
        title_th: "ตารางประตู-หน้าต่าง".to_string(),
        title_en: "DOOR & WINDOW SCHEDULE".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// S-501: FOOTING & PILE CAP DETAILS
// ===========================================================================

/// Helper: draw leader callout with small dot at target, knee, horizontal shoulder, and MTEXT label.
#[allow(clippy::too_many_arguments)]
fn draw_detail_leader(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    start: Point2,
    mid: Point2,
    end: Point2,
    text: &str,
    text_h: f64,
    u: f64,
) {
    write_circle(entities, hgen, owner, layer, start.0, start.1, 0.015 * u);
    write_lwpolyline(entities, hgen, owner, layer, &[start, mid, end], false);
    let pad = 0.04 * u;
    let (tx, halign) = if end.0 < mid.0 {
        (end.0 - pad, 2)
    } else {
        (end.0 + pad, 0)
    };
    write_text_aligned(
        entities, hgen, owner, layer, style,
        tx, end.1, text_h, text, halign, 2,
    );
}

struct FootingGroup {
    code: String,
    width: f64,
    depth: f64,
    thickness: f64,
    count: usize,
    piles: Vec<(f64, f64, f64, f64)>, // (dx_m, dy_m, pw_m, pd_m)
}

/// Compiles `S-501` (Footing & Pile Cap Details — Top View + Section) matching Python `struct_details.py`.
pub fn compile_footing_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    // 1:20 detail sheet annotative scale
    let title_h = 0.065 * u;
    let label_h = 0.040 * u;
    let dim_anno = 0.20 * (u / 1000.0); // 180 * dim_anno = 0.036 * u

    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(32768);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter = 0usize;
    let mut stats = DxfSheetStats { sheet_id: "S-501".to_string(), ..DxfSheetStats::default() };

    let piles: Vec<_> = resolved
        .proxies
        .iter()
        .filter(|el| el.class.eq_ignore_ascii_case("IfcPile"))
        .collect();

    let mut groups_map: BTreeMap<(i64, i64, i64), FootingGroup> = BTreeMap::new();
    for ft in &resolved.footings {
        let fw = ft.width;
        let fd = ft.depth;
        let ft_t = ft.thickness;
        let key = (
            (fw * 1000.0).round() as i64,
            (fd * 1000.0).round() as i64,
            (ft_t * 1000.0).round() as i64,
        );
        if let Some(g) = groups_map.get_mut(&key) {
            g.count += 1;
            continue;
        }
        let fx = ft.position[0];
        let fy = ft.position[1];
        let mut rel_piles: Vec<(f64, f64, f64, f64)> = Vec::new();
        for pl in &piles {
            let px = pl.position[0];
            let py = pl.position[1];
            if (px - fx).abs() <= fw * 0.55 && (py - fy).abs() <= fd * 0.55 {
                let pw = if pl.width > 0.0 { pl.width } else { 0.2 };
                let pd = if pl.depth > 0.0 { pl.depth } else { 0.2 };
                rel_piles.push((px - fx, py - fy, pw, pd));
            }
        }
        rel_piles.sort_by(|a, b| {
            ((a.1 * 1000.0).round() as i64)
                .cmp(&((b.1 * 1000.0).round() as i64))
                .then(((a.0 * 1000.0).round() as i64).cmp(&((b.0 * 1000.0).round() as i64)))
        });
        groups_map.insert(
            key,
            FootingGroup {
                code: String::new(),
                width: fw,
                depth: fd,
                thickness: ft_t,
                count: 1,
                piles: rel_piles,
            },
        );
    }

    let mut items: Vec<FootingGroup> = groups_map.into_values().collect();
    items.sort_by(|a, b| {
        (a.width * a.depth)
            .partial_cmp(&(b.width * b.depth))
            .unwrap_or(std::cmp::Ordering::Equal)
            .then(a.thickness.partial_cmp(&b.thickness).unwrap_or(std::cmp::Ordering::Equal))
    });
    for (idx, g) in items.iter_mut().enumerate() {
        g.code = format!("F{}", idx + 1);
    }

    if items.is_empty() {
        let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
        return DxfSheetOutput {
            sheet_id: "S-501".to_string(),
            title_th: "แบบขยายฐานราก".to_string(),
            title_en: "FOOTING & PILE CAP DETAILS".to_string(),
            dxf_content,
            stats,
        };
    }

    let cover = 0.05 * u;
    let lean_t = 0.05 * u;
    let sand_t = 0.10 * u;
    let soil_t = 0.20 * u;
    let embed = 0.10 * u;
    let stub_w = 0.20 * u;
    let stub_h = 0.55 * u;
    let pile_show_h = 0.55 * u;
    let sp_r = 0.15 * u;

    // Sheet header
    write_text_aligned(
        &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
        0.0, 2.35 * u, title_h,
        "แบบขยายฐานรากและเสาเข็ม (FOOTING & PILE CAP DETAILS)  SCALE 1:20", 0, 1,
    );

    let mut cursor_x = 0.0_f64;
    for item in &items {
        let fw = item.width * u;
        let fd = item.depth * u;
        let ft_t = item.thickness * u;
        let col_cx = cursor_x + fw.max(1.0 * u) * 0.5 + 0.35 * u;

        // --- 1. TOP VIEW (PLAN) ---
        let plan_cy = 1.35 * u;
        let x0 = col_cx - fw * 0.5;
        let x1 = col_cx + fw * 0.5;
        let y0 = plan_cy - fd * 0.5;
        let y1 = plan_cy + fd * 0.5;

        // Footing outline
        let f_rect = rect_pts_2d(x0, y0, x1, y1);
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-FNDN", &f_rect, true);
        bbox.include(x0, y0);
        bbox.include(x1, y1);

        // Center axes
        write_line_lt(&mut entities, &mut hgen, owner, "S-GRID", x0 - 0.12 * u, plan_cy, x1 + 0.12 * u, plan_cy, "CENTER");
        write_line_lt(&mut entities, &mut hgen, owner, "S-GRID", col_cx, y0 - 0.12 * u, col_cx, y1 + 0.12 * u, "CENTER");

        // Rebar grid lines (DB12 @0.15m) — both X and Y directions
        let mut rx = x0 + cover;
        while rx <= x1 - cover + 1e-6 {
            write_line(&mut entities, &mut hgen, owner, "S-REBR", rx, y0 + cover, rx, y1 - cover);
            rx += sp_r;
        }
        let mut ry = y0 + cover;
        while ry <= y1 - cover + 1e-6 {
            write_line(&mut entities, &mut hgen, owner, "S-REBR", x0 + cover, ry, x1 - cover, ry);
            ry += sp_r;
        }

        // Actual pile positions (dashed square + X diagonals on plan)
        for &(dx_m, dy_m, pw_m, pd_m) in &item.piles {
            let px = col_cx + dx_m * u;
            let py = plan_cy + dy_m * u;
            let pw = pw_m * u;
            let pd = pd_m * u;
            let pr = rect_pts_2d(px - pw * 0.5, py - pd * 0.5, px + pw * 0.5, py + pd * 0.5);
            write_lwpolyline_lt(&mut entities, &mut hgen, owner, "S-PILE", &pr, true, "DASHED");
            write_line(&mut entities, &mut hgen, owner, "S-PILE", px - pw * 0.35, py - pd * 0.35, px + pw * 0.35, py + pd * 0.35);
            write_line(&mut entities, &mut hgen, owner, "S-PILE", px - pw * 0.35, py + pd * 0.35, px + pw * 0.35, py - pd * 0.35);
        }

        // Stub column C1 at center
        let sr = rect_pts_2d(col_cx - stub_w * 0.5, plan_cy - stub_w * 0.5, col_cx + stub_w * 0.5, plan_cy + stub_w * 0.5);
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &sr, true);

        // Plan dimensions (W, D, pile spacing)
        dim_counter += 1;
        emit_linear_dimension_text(
            &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (x0, y0), (x1, y0), (x0, y0 - 0.18 * u),
            false, dim_anno, opts.units, None,
        );
        dim_counter += 1;
        emit_linear_dimension_text(
            &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (x1, y0), (x1, y1), (x1 + 0.18 * u, y0),
            true, dim_anno, opts.units, None,
        );
        if item.piles.len() >= 2 {
            let mut pys: Vec<i64> = item.piles.iter().map(|p| (p.1 * 1000.0).round() as i64).collect();
            pys.sort();
            pys.dedup();
            if pys.len() >= 2 {
                let p_lo = pys[0] as f64 / 1000.0;
                let p_hi = pys[pys.len() - 1] as f64 / 1000.0;
                dim_counter += 1;
                emit_linear_dimension_text(
                    &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
                    dim_counter, (x0, plan_cy + p_lo * u), (x0, plan_cy + p_hi * u), (x0 - 0.18 * u, plan_cy + p_lo * u),
                    true, dim_anno, opts.units, None,
                );
            }
        }

        let plan_title = format!("แปลนฐานราก {} ({} ฐาน, เข็ม {} ต้น)", item.code, item.count, item.piles.len());
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            col_cx, y1 + 0.18 * u, label_h * 1.15, &plan_title, 1, 1,
        );

        // --- 2. SECTION VIEW (CUT THROUGH PILES) ---
        let sec_bot = 0.0;
        let sec_top = ft_t;
        let pad_sub = 0.10 * u;

        // Footing body
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-FNDN", &rect_pts_2d(x0, sec_bot, x1, sec_top), true);
        // Stub column rising from top of footing
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &rect_pts_2d(col_cx - stub_w * 0.5, sec_top, col_cx + stub_w * 0.5, sec_top + stub_h), true);

        // Rebar: bottom & top mats with vertical hooks
        let bot_ry = sec_bot + cover;
        let top_ry = sec_top - cover;
        let hook_h = (0.08 * u).max(ft_t * 0.35);
        write_lwpolyline(
            &mut entities, &mut hgen, owner, "S-REBR",
            &[(x0 + cover, bot_ry + hook_h), (x0 + cover, bot_ry), (x1 - cover, bot_ry), (x1 - cover, bot_ry + hook_h)],
            false,
        );
        write_lwpolyline(
            &mut entities, &mut hgen, owner, "S-REBR",
            &[(x0 + cover, top_ry - hook_h), (x0 + cover, top_ry), (x1 - cover, top_ry), (x1 - cover, top_ry - hook_h)],
            false,
        );

        // Cross-bar dots along bottom and top mats
        let mut dx_bar = x0 + cover + 0.04 * u;
        while dx_bar < x1 - cover - 0.02 * u {
            write_circle(&mut entities, &mut hgen, owner, "S-REBR", dx_bar, bot_ry + 0.015 * u, 0.008 * u);
            write_circle(&mut entities, &mut hgen, owner, "S-REBR", dx_bar, top_ry - 0.015 * u, 0.008 * u);
            dx_bar += sp_r;
        }

        // Column dowels (L-hooks anchored on bottom mat)
        for sgn in [-1.0_f64, 1.0_f64] {
            let dx_d = col_cx + sgn * (stub_w * 0.5 - 0.03 * u);
            write_lwpolyline(
                &mut entities, &mut hgen, owner, "S-REBR",
                &[
                    (dx_d + sgn * 0.20 * u, bot_ry + 0.02 * u),
                    (dx_d, bot_ry + 0.02 * u),
                    (dx_d, sec_top + stub_h - 0.04 * u),
                ],
                false,
            );
        }

        // Subbase layers: lean concrete (5cm), sand cushion (10cm), compacted soil (20cm)
        let lx0 = x0 - pad_sub;
        let lx1 = x1 + pad_sub;
        let lean_bot = sec_bot - lean_t;
        let sand_bot = lean_bot - sand_t;
        let soil_bot = sand_bot - soil_t;
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-SOIL", &rect_pts_2d(lx0, lean_bot, lx1, sec_bot), true);
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-SOIL", &rect_pts_2d(lx0, sand_bot, lx1, lean_bot), true);
        write_lwpolyline(&mut entities, &mut hgen, owner, "S-SOIL", &rect_pts_2d(lx0 - 0.08 * u, soil_bot, lx1 + 0.08 * u, sand_bot), true);

        // Stipple/hatch lines for sand & soil differentiation
        let mut hx = lx0 + 0.06 * u;
        while hx < lx1 - 0.04 * u {
            write_circle(&mut entities, &mut hgen, owner, "S-SOIL", hx, 0.5 * (lean_bot + sand_bot), 0.006 * u);
            write_line(&mut entities, &mut hgen, owner, "S-SOIL", hx - 0.03 * u, soil_bot + 0.04 * u, hx + 0.03 * u, sand_bot - 0.04 * u);
            hx += 0.14 * u;
        }

        // Piles rising into footing (only when actual IfcPile elements exist)
        let mut sec_piles: Vec<i64> = item
            .piles
            .iter()
            .map(|p| {
                let off = if item.piles.len() >= 2 && p.1.abs() > p.0.abs() { p.1 } else { p.0 };
                (off * 1000.0).round() as i64
            })
            .collect();
        sec_piles.sort();
        sec_piles.dedup();
        let has_piles = !sec_piles.is_empty();
        for &off_mm in &sec_piles {
            let px = col_cx + (off_mm as f64 / 1000.0) * u;
            let pw = 0.20 * u;
            let by = soil_bot - pile_show_h;
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-PILE", &rect_pts_2d(px - pw * 0.5, by, px + pw * 0.5, sec_bot + embed), true);
            // Zig-zag break line at bottom of pile
            write_lwpolyline(
                &mut entities, &mut hgen, owner, "S-PILE",
                &[
                    (px - pw * 0.6, by),
                    (px - pw * 0.1, by + 0.03 * u),
                    (px + pw * 0.1, by - 0.03 * u),
                    (px + pw * 0.6, by),
                ],
                false,
            );
        }

        // Section height dim
        dim_counter += 1;
        emit_linear_dimension_text(
            &mut entities, &mut dim_blocks, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name,
            dim_counter, (x0, sec_bot), (x0, sec_top), (x0 - 0.22 * u, sec_bot),
            true, dim_anno, opts.units, None,
        );

        // 6 Leader callouts on right side of section
        let ldr_x = lx1 + 0.28 * u;
        draw_detail_leader(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            (col_cx + stub_w * 0.5, sec_top + stub_h * 0.65),
            (ldr_x - 0.08 * u, sec_top + stub_h * 0.65),
            (ldr_x, sec_top + stub_h * 0.65),
            "เสาตอม่อ C1 / 4-DB12 / RB6 @0.15m",
            label_h * 0.85, u,
        );
        draw_detail_leader(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            (x1 - 0.15 * u, bot_ry),
            (ldr_x - 0.08 * u, sec_top - 0.04 * u),
            (ldr_x, sec_top - 0.04 * u),
            "เหล็กตะแกรง DB12 @0.15m (บน/ล่าง)",
            label_h * 0.85, u,
        );
        draw_detail_leader(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            (lx1, 0.5 * (sec_bot + lean_bot)),
            (ldr_x - 0.08 * u, lean_bot + 0.06 * u),
            (ldr_x, lean_bot + 0.06 * u),
            "คอนกรีตหยาบ หนา 0.05m",
            label_h * 0.82, u,
        );
        draw_detail_leader(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            (lx1, 0.5 * (lean_bot + sand_bot)),
            (ldr_x - 0.08 * u, sand_bot - 0.04 * u),
            (ldr_x, sand_bot - 0.04 * u),
            "ทรายหยาบบดอัด หนา 0.10m",
            label_h * 0.82, u,
        );
        draw_detail_leader(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            (lx1 + 0.08 * u, 0.5 * (sand_bot + soil_bot)),
            (ldr_x - 0.08 * u, soil_bot - 0.10 * u),
            (ldr_x, soil_bot - 0.10 * u),
            "ดินถมบดอัดแน่น / ดินเดิม",
            label_h * 0.82, u,
        );
        if has_piles {
            let last_off = sec_piles[sec_piles.len() - 1] as f64 / 1000.0;
            draw_detail_leader(
                &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
                (col_cx + last_off * u + 0.10 * u, soil_bot - 0.30 * u),
                (ldr_x - 0.08 * u, soil_bot - 0.32 * u),
                (ldr_x, soil_bot - 0.32 * u),
                "เสาเข็ม ค.ส.ล. 0.20x0.20m ฝังในฐานราก 0.10m",
                label_h * 0.82, u,
            );
        }

        let cap_y = if has_piles { soil_bot - pile_show_h - 0.18 * u } else { soil_bot - 0.22 * u };
        let suffix = if has_piles { "" } else { " [ฐานแผ่]" };
        let sec_title = format!(
            "รูปตัดฐานราก {}  ({:.2}x{:.2}x{:.2} m){}",
            item.code, item.width, item.depth, item.thickness, suffix
        );
        write_text_aligned(
            &mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name,
            col_cx, cap_y, label_h * 1.15, &sec_title, 1, 3,
        );

        bbox.include(col_cx - fw * 0.75, cap_y - 0.2 * u);
        bbox.include(ldr_x + 1.45 * u, 2.45 * u);
        cursor_x = ldr_x + 1.55 * u;
        stats.footings += 1;
    }

    stats.dimensions = dim_counter;
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, dim_anno);
    DxfSheetOutput {
        sheet_id: "S-501".to_string(),
        title_th: "แบบขยายฐานราก".to_string(),
        title_en: "FOOTING & PILE CAP DETAILS".to_string(),
        dxf_content,
        stats,
    }
}

// ===========================================================================
// S-502: COLUMN CROSS-SECTION DETAILS
// ===========================================================================

/// Compiles `S-502` (Column Cross-Section Details & Schedule).
pub fn compile_column_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(8192);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut stats = DxfSheetStats { sheet_id: "S-502".to_string(), ..DxfSheetStats::default() };

    let mut groups: BTreeMap<(i64, i64, String), usize> = BTreeMap::new();
    for c in &resolved.columns {
        if c.tag.to_ascii_uppercase().contains("POLE-ELEC") { continue; }
        let (kw, kd) = fmt_size_key(c.width, c.depth);
        *groups.entry((kw, kd, c.material.clone())).or_insert(0) += 1;
    }

    let small_h = 90.0 * anno_scale;
    write_text_aligned(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, -0.5 * u, 0.85 * u, 160.0 * anno_scale,
        "แบบขยายหน้าตัดเสา (COLUMN DETAILS & SCHEDULE)  SCALE 1:20", 0, 2);

    for (idx, ((kw, kd, mat), qty)) in groups.iter().enumerate() {
        let w = (*kw as f64 / 1000.0) * u;
        let d = (*kd as f64 / 1000.0) * u;
        let ox = idx as f64 * 1.8 * u;
        let is_steel = mat.to_ascii_uppercase().contains("STEEL");

        write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &rect_pts_2d(ox - w * 0.5, -d * 0.5, ox + w * 0.5, d * 0.5), true);
        if is_steel {
            let t = 0.012 * u;
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-COLS", &rect_pts_2d(ox - w * 0.5 + t, -d * 0.5 + t, ox + w * 0.5 - t, d * 0.5 - t), true);
        } else {
            let cov = 0.025 * u;
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-REBR", &rect_pts_2d(ox - w * 0.5 + cov, -d * 0.5 + cov, ox + w * 0.5 - cov, d * 0.5 - cov), true);
            for (sx, sy) in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)] {
                write_circle(&mut entities, &mut hgen, owner, "S-REBR", ox + sx * (w * 0.5 - cov - 0.01 * u), sy * (d * 0.5 - cov - 0.01 * u), 0.008 * u);
            }
        }
        let code = if is_steel { format!("SC{}", idx + 1) } else { format!("C{}", idx + 1) };
        let desc = if is_steel {
            format!("{}\\Pเหล็กกล่อง {}x{}mm\\P({}, {} ต้น)", code, kw, kd, mat, qty)
        } else {
            format!("{}\\Pเหล็กยืน 4-DB12\\Pปลอก RB6 @0.15m\\P({}, {} ต้น)", code, mat, qty)
        };
        write_text_centered(&mut entities, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name, ox, d * 0.5 + 0.14 * u, small_h * 0.85,
            &format!("{:.2} x {:.2} m", *kw as f64 / 1000.0, *kd as f64 / 1000.0));
        write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, ox, -d * 0.5 - 0.35 * u, small_h * 0.85, &desc);
        bbox.include(ox - 0.6 * u, -d * 0.5 - 0.7 * u);
        bbox.include(ox + 0.6 * u, d * 0.5 + 0.4 * u);
        stats.columns += 1;
    }

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "S-502".to_string(), title_th: "แบบขยายหน้าตัดเสา".to_string(), title_en: "COLUMN DETAILS & SCHEDULE".to_string(), dxf_content, stats }
}

// ===========================================================================
// S-503: BEAM CROSS-SECTION DETAILS
// ===========================================================================

/// Compiles `S-503` (Beam Cross-Section Details & Schedule).
pub fn compile_beam_details_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> DxfSheetOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(8192);
    let dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut stats = DxfSheetStats { sheet_id: "S-503".to_string(), ..DxfSheetStats::default() };

    let mut groups: BTreeMap<(i64, i64, String), usize> = BTreeMap::new();
    for b in &resolved.beams {
        if b.tag.to_ascii_uppercase().contains("CURB") { continue; }
        let (kw, kd) = fmt_size_key(b.width, b.depth);
        *groups.entry((kw, kd, b.material.clone())).or_insert(0) += 1;
    }

    let small_h = 90.0 * anno_scale;
    write_text_aligned(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, -0.5 * u, 0.95 * u, 160.0 * anno_scale,
        "แบบขยายหน้าตัดคาน (BEAM DETAILS & SCHEDULE)  SCALE 1:20", 0, 2);

    for (idx, ((kw, kd, mat), qty)) in groups.iter().enumerate() {
        let w = (*kw as f64 / 1000.0) * u;
        let d = (*kd as f64 / 1000.0) * u;
        let ox = idx as f64 * 1.9 * u;
        let is_steel = mat.to_ascii_uppercase().contains("STEEL");

        write_lwpolyline(&mut entities, &mut hgen, owner, "S-BEAM", &rect_pts_2d(ox - w * 0.5, -d * 0.5, ox + w * 0.5, d * 0.5), true);
        if is_steel {
            let tf = 0.014 * u;
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-BEAM", &rect_pts_2d(ox - w * 0.5 + tf, -d * 0.5 + tf, ox + w * 0.5 - tf, d * 0.5 - tf), true);
        } else {
            let cov = 0.025 * u;
            write_lwpolyline(&mut entities, &mut hgen, owner, "S-REBR", &rect_pts_2d(ox - w * 0.5 + cov, -d * 0.5 + cov, ox + w * 0.5 - cov, d * 0.5 - cov), true);
            // 2 top bars
            for sx in [-1.0, 1.0] {
                write_circle(&mut entities, &mut hgen, owner, "S-REBR", ox + sx * (w * 0.5 - cov - 0.01 * u), d * 0.5 - cov - 0.01 * u, 0.008 * u);
            }
            // 3 bottom bars
            for sx in [-1.0, 0.0, 1.0] {
                write_circle(&mut entities, &mut hgen, owner, "S-REBR", ox + sx * (w * 0.5 - cov - 0.01 * u), -d * 0.5 + cov + 0.01 * u, 0.008 * u);
            }
        }
        let code = if is_steel { format!("SB{}", idx + 1) } else { format!("B{}", idx + 1) };
        let desc = if is_steel {
            format!("{}\\Pเหล็กรูปพรรณ {}x{}mm\\P({}, {} ท่อน)", code, kw, kd, mat, qty)
        } else {
            format!("{}\\Pบน: 2-DB12 / ล่าง: 3-DB12\\Pปลอก: RB6 @0.15m\\P({}, {} ท่อน)", code, mat, qty)
        };
        write_text_centered(&mut entities, &mut hgen, owner, "S-ANNO-DIMS", &opts.text_style_name, ox, d * 0.5 + 0.14 * u, small_h * 0.85,
            &format!("{:.2} x {:.2} m", *kw as f64 / 1000.0, *kd as f64 / 1000.0));
        write_mtext(&mut entities, &mut hgen, owner, "S-ANNO-TEXT", &opts.text_style_name, ox, -d * 0.5 - 0.35 * u, small_h * 0.85, &desc);
        bbox.include(ox - 0.6 * u, -d * 0.5 - 0.7 * u);
        bbox.include(ox + 0.6 * u, d * 0.5 + 0.4 * u);
        stats.beams += 1;
    }

    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &dim_blocks, anno_scale);
    DxfSheetOutput { sheet_id: "S-503".to_string(), title_th: "แบบขยายหน้าตัดคาน".to_string(), title_en: "BEAM DETAILS & SCHEDULE".to_string(), dxf_content, stats }
}

#[cfg(test)]
mod sheet_tests {
    use super::*;
    use crate::parser::load_manifest;
    use crate::spatial::resolve_manifest;
    use std::path::Path;

    fn load_custom_house() -> ResolvedManifest {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../../examples/custom_house_10x20/project.debim");
        let manifest = load_manifest(&path).expect("load custom_house_10x20/project.debim");
        resolve_manifest(&manifest)
    }

    #[test]
    fn test_custom_house_s101_a201_a204_a301_a302_parity() {
        let resolved = load_custom_house();
        let opts = DxfOptions::default();

        // S-101 Foundation Plan
        let s101 = compile_sheet_to_dxf(&resolved, "S-101", &opts).expect("S-101");
        assert!(s101.dxf_content.contains("AC1024"));
        assert!(s101.dxf_content.contains("S-FNDN"));
        assert!(s101.dxf_content.contains("S-GRID"));
        assert!(s101.dxf_content.contains("STRUCTURAL LEGEND"));
        assert!(s101.dxf_content.contains("DIMENSION"));
        assert!(s101.dxf_content.ends_with("EOF\n"));
        assert!(s101.stats.footings >= 10, "expected >= 10 footings, got {}", s101.stats.footings);
        assert!(s101.stats.columns >= 10, "expected >= 10 columns, got {}", s101.stats.columns);

        // A-201..204 Elevations
        for id in ["A-201", "A-202", "A-203", "A-204"] {
            let elev = compile_sheet_to_dxf(&resolved, id, &opts).expect(id);
            assert!(elev.dxf_content.contains("AC1024"));
            assert!(elev.dxf_content.contains("WIPEOUT"));
            assert!(elev.dxf_content.contains("A-ELEV-CUT"));
            assert!(elev.dxf_content.contains("A-ROOF"));
            assert!(elev.dxf_content.contains("GL +0.00"));
            assert!(elev.dxf_content.contains("DIMENSION"));
            assert!(elev.dxf_content.ends_with("EOF\n"));
            assert!(elev.stats.walls > 0, "{id}: expected walls");
            assert!(elev.stats.roofs >= 1, "{id}: expected roofs");
            assert!(elev.stats.wipeouts > 0, "{id}: expected wipeouts");
        }

        // A-301 / A-302 Sections
        for id in ["A-301", "A-302"] {
            let sec = compile_sheet_to_dxf(&resolved, id, &opts).expect(id);
            assert!(sec.dxf_content.contains("AC1024"));
            assert!(sec.dxf_content.contains("WIPEOUT"));
            assert!(sec.dxf_content.contains("A-SECT-CUT"));
            assert!(sec.dxf_content.contains("A-SECT-HATCH"));
            assert!(sec.dxf_content.contains("GL +0.00"));
            assert!(sec.dxf_content.contains("DIMENSION"));
            assert!(sec.dxf_content.ends_with("EOF\n"));
            assert!(sec.stats.slabs > 0, "{id}: expected cut slabs");
            assert!(sec.stats.beams > 0, "{id}: expected cut beams");
            assert!(sec.stats.roofs >= 1, "{id}: expected cut roofs");
        }

        // S-102 / S-103 Structural Framing Plans
        for id in ["S-102", "S-103"] {
            let stp = compile_sheet_to_dxf(&resolved, id, &opts).expect(id);
            assert!(stp.dxf_content.contains("S-BEAM"));
            assert!(stp.dxf_content.contains("S-SLAB"));
            assert!(stp.dxf_content.contains("S-COLS"));
            assert!(stp.dxf_content.contains("DIMENSION"));
            assert!(stp.dxf_content.ends_with("EOF\n"));
            assert!(stp.stats.beams > 0, "{id}: expected beams");
            assert!(stp.stats.columns > 0, "{id}: expected columns");
            assert!(stp.stats.slabs > 0, "{id}: expected slabs");
        }

        // S-110 Roof Framing Plan
        let s110 = compile_sheet_to_dxf(&resolved, "S-110", &opts).expect("S-110");
        assert!(s110.dxf_content.contains("S-TRUSS"));
        assert!(s110.dxf_content.contains("A-ROOF"));
        assert!(s110.dxf_content.contains("S-BEAM"));
        assert!(s110.stats.roofs >= 2);
        assert!(s110.stats.beams > 0);

        // A-110 Architectural Roof Plan
        let a110 = compile_sheet_to_dxf(&resolved, "A-110", &opts).expect("A-110");
        assert!(a110.dxf_content.contains("A-ROOF"));
        assert!(a110.dxf_content.contains("A-GUTTER"));
        assert!(a110.dxf_content.contains("WIPEOUT"));
        assert!(a110.dxf_content.contains("SLOPE 25°"));
        assert!(a110.stats.roofs >= 2);
    }

    fn count_layer_zero_in_entities(dxf: &str) -> usize {
        let lines: Vec<&str> = dxf.lines().map(|l| l.trim()).collect();
        let mut in_entities = false;
        let mut i = 0;
        let mut zero_count = 0usize;
        while i + 1 < lines.len() {
            let code = lines[i];
            let val = lines[i + 1];
            if code == "0" && val == "SECTION" && i + 3 < lines.len() && lines[i + 2] == "2" && lines[i + 3] == "ENTITIES" {
                in_entities = true;
                i += 4;
                continue;
            }
            if in_entities && code == "0" && val == "ENDSEC" {
                break;
            }
            if in_entities && code == "8" && val == "0" {
                zero_count += 1;
            }
            i += 2;
        }
        zero_count
    }

    fn find_block_flag_and_path(dxf: &str, block_name: &str) -> Option<(i32, String)> {
        let lines: Vec<&str> = dxf.lines().map(|l| l.trim()).collect();
        let mut in_blocks = false;
        let mut i = 0;
        while i + 1 < lines.len() {
            let code = lines[i];
            let val = lines[i + 1];
            if code == "0" && val == "SECTION" && i + 3 < lines.len() && lines[i + 2] == "2" && lines[i + 3] == "BLOCKS" {
                in_blocks = true;
                i += 4;
                continue;
            }
            if in_blocks && code == "0" && val == "ENDSEC" {
                break;
            }
            if in_blocks && code == "0" && val == "BLOCK" {
                let mut name = "";
                let mut flag = 0i32;
                let mut path = String::new();
                let mut j = i + 2;
                while j + 1 < lines.len() {
                    if lines[j] == "0" {
                        break;
                    }
                    match lines[j] {
                        "2" => name = lines[j + 1],
                        "70" => flag = lines[j + 1].parse().unwrap_or(0),
                        "1" => path = lines[j + 1].to_string(),
                        _ => {}
                    }
                    j += 2;
                }
                if name == block_name {
                    return Some((flag, path));
                }
                i = j;
                continue;
            }
            i += 2;
        }
        None
    }

    #[test]
    fn test_arch_bg_block_xref_and_inline_modes() {
        let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../examples/custom_house_10x20/project.debim");
        let manifest = crate::parser::load_manifest(&path).expect("load example manifest");
        let resolved = crate::spatial::resolve_manifest(&manifest);

        let sheets = ["A-121", "A-122", "E-101", "E-102", "E-111", "E-112", "SN-111", "SN-112", "SN-121", "SN-122", "AC-101", "AC-102"];

        // 1. BLOCK mode (default)
        let block_opts = DxfOptions {
            arch_bg_mode: ArchBgMode::Block,
            ..DxfOptions::default()
        };
        for id in sheets {
            let out = compile_sheet_to_dxf(&resolved, id, &block_opts).expect(id);
            let is_f2 = matches!(id, "A-122" | "E-102" | "E-112" | "SN-112" | "SN-122" | "AC-102");
            let expected_block = if is_f2 { "ARCH_BG_FL2" } else { "ARCH_BG_FL1" };
            let (flag, xpath) = find_block_flag_and_path(&out.dxf_content, expected_block)
                .unwrap_or_else(|| panic!("{id}: missing BLOCK {expected_block}"));
            assert_eq!(flag, 0, "{id}: embedded BLOCK flag must be 0");
            assert!(xpath.is_empty(), "{id}: embedded BLOCK xref_path must be empty");
            assert!(out.dxf_content.contains("A-WALL"), "{id}: expected real A-WALL geometry inside BLOCK");
            assert!(out.dxf_content.contains("WIPEOUT"), "{id}: expected WIPEOUTs from arch plan");
            assert!(out.dxf_content.contains("A-XREF-INS"), "{id}: expected INSERT on A-XREF-INS");
            assert!(out.dxf_content.contains("INSERT"), "{id}: expected INSERT entity");
            assert!(out.dxf_content.contains("FINISH LEGEND"), "{id}: full arch text/legend must be preserved");
            assert_eq!(count_layer_zero_in_entities(&out.dxf_content), 0, "{id}: found entities on layer 0");
        }

        // 2. XREF mode
        let xref_opts = DxfOptions {
            arch_bg_mode: ArchBgMode::Xref,
            xref_prefix: Some("custom_house_10x20".to_string()),
            ..DxfOptions::default()
        };
        for id in sheets {
            let out = compile_sheet_to_dxf(&resolved, id, &xref_opts).expect(id);
            let is_f2 = matches!(id, "A-122" | "E-102" | "E-112" | "SN-112" | "SN-122" | "AC-102");
            let expected_block = if is_f2 { "ARCH_BG_FL2" } else { "ARCH_BG_FL1" };
            let expected_file = if is_f2 {
                "custom_house_10x20_ARCH_FL2.dxf"
            } else {
                "custom_house_10x20_ARCH_FL1.dxf"
            };
            let (flag, xpath) = find_block_flag_and_path(&out.dxf_content, expected_block)
                .unwrap_or_else(|| panic!("{id}: missing XREF BLOCK {expected_block}"));
            assert_eq!(flag, 4, "{id}: XREF BLOCK flag must be 4");
            assert_eq!(xpath, expected_file, "{id}: XREF path mismatch");
            assert!(out.dxf_content.contains("A-XREF-INS"), "{id}: expected INSERT on A-XREF-INS");
            assert_eq!(count_layer_zero_in_entities(&out.dxf_content), 0, "{id}: found entities on layer 0");
        }
        for is_f2 in [false, true] {
            let (_, fname, bg) = compile_arch_bg_to_dxf(&resolved, is_f2, &xref_opts);
            assert!(fname.ends_with(".dxf"));
            assert!(bg.dxf_content.contains("A-WALL"));
            assert!(bg.dxf_content.contains("WIPEOUT"));
            assert!(bg.dxf_content.contains("FINISH LEGEND"));
            assert_eq!(count_layer_zero_in_entities(&bg.dxf_content), 0, "{fname}: found entities on layer 0");
        }

        // 3. INLINE mode (legacy)
        let inline_opts = DxfOptions {
            arch_bg_mode: ArchBgMode::Inline,
            ..DxfOptions::default()
        };
        let e101_inline = compile_sheet_to_dxf(&resolved, "E-101", &inline_opts).expect("E-101 inline");
        assert!(find_block_flag_and_path(&e101_inline.dxf_content, "ARCH_BG_FL1").is_none());
        assert!(e101_inline.dxf_content.contains("A-WALL"));
        assert_eq!(count_layer_zero_in_entities(&e101_inline.dxf_content), 0);
    }
}
