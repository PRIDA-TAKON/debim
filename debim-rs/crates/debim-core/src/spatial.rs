use crate::ast::{Grids, ProjectManifest, RadialGrid, Storey};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedColumn {
    pub tag: String,
    pub storey: String,
    pub x: f64,
    pub y: f64,
    pub z: f64,
    pub width: f64,
    pub depth: f64,
    pub height: f64,
    #[serde(default)]
    pub rotation_deg: f64,
    #[serde(default)]
    pub is_circle: bool,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedBeam {
    pub tag: String,
    pub storey: String,
    pub start: [f64; 3],
    pub end: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub length: f64,
    pub material: String,
}

#[derive(Debug, Clone, Copy)]
pub struct ArcGeometry {
    pub center: [f64; 2],
    pub radius: f64,
    pub start_angle: f64,
    pub end_angle: f64,
    pub sweep_angle: f64,
    pub arc_length: f64,
    pub segments: usize,
}

fn norm_angle_pos(a: f64) -> f64 {
    let twopi = std::f64::consts::TAU;
    let r = a % twopi;
    if r >= 0.0 { r } else { r + twopi }
}

pub fn compute_arc_geometry(
    p1: [f64; 2],
    p2: [f64; 2],
    radius: Option<f64>,
    arc_direction: Option<&str>,
    large_arc: bool,
    bulge: Option<f64>,
    mid_point: Option<[f64; 2]>,
    segments: Option<usize>,
) -> Option<ArcGeometry> {
    let dx = p2[0] - p1[0];
    let dy = p2[1] - p1[1];
    let chord = dx.hypot(dy);
    let seg = segments.unwrap_or(24).clamp(3, 256);
    if chord < 1e-9 {
        return None;
    }

    if let Some(mp) = mid_point {
        let denom = 2.0 * (p1[0] * (mp[1] - p2[1]) + mp[0] * (p2[1] - p1[1]) + p2[0] * (p1[1] - mp[1]));
        if denom.abs() < 1e-9 {
            return None;
        }
        let s1 = p1[0] * p1[0] + p1[1] * p1[1];
        let sm = mp[0] * mp[0] + mp[1] * mp[1];
        let s2 = p2[0] * p2[0] + p2[1] * p2[1];
        let cx = (s1 * (mp[1] - p2[1]) + sm * (p2[1] - p1[1]) + s2 * (p1[1] - mp[1])) / denom;
        let cy = (s1 * (p2[0] - mp[0]) + sm * (p1[0] - p2[0]) + s2 * (mp[0] - p1[0])) / denom;
        let r = (p1[0] - cx).hypot(p1[1] - cy);
        let a1 = (p1[1] - cy).atan2(p1[0] - cx);
        let am = (mp[1] - cy).atan2(mp[0] - cx);
        let a2 = (p2[1] - cy).atan2(p2[0] - cx);
        let mut d_ccw = norm_angle_pos(a2 - a1);
        if d_ccw < 1e-9 {
            d_ccw = std::f64::consts::TAU;
        }
        let dm_ccw = norm_angle_pos(am - a1);
        let sweep = if dm_ccw <= d_ccw { d_ccw } else { d_ccw - std::f64::consts::TAU };
        return Some(ArcGeometry {
            center: [cx, cy],
            radius: r,
            start_angle: a1,
            end_angle: a1 + sweep,
            sweep_angle: sweep,
            arc_length: r * sweep.abs(),
            segments: seg,
        });
    }

    if let Some(b) = bulge {
        if b.abs() < 1e-9 {
            return None;
        }
        let sweep = 4.0 * b.atan();
        let r = chord * (1.0 + b * b) / (4.0 * b.abs());
        let h = (chord * 0.5) * (1.0 - b * b) / (2.0 * b);
        let mx = 0.5 * (p1[0] + p2[0]);
        let my = 0.5 * (p1[1] + p2[1]);
        let nx = -dy / chord;
        let ny = dx / chord;
        let cx = mx + h * nx;
        let cy = my + h * ny;
        let a1 = (p1[1] - cy).atan2(p1[0] - cx);
        return Some(ArcGeometry {
            center: [cx, cy],
            radius: r,
            start_angle: a1,
            end_angle: a1 + sweep,
            sweep_angle: sweep,
            arc_length: r * sweep.abs(),
            segments: seg,
        });
    }

    if let Some(r) = radius {
        let half_chord = 0.5 * chord;
        if r <= 0.0 || r < half_chord - 1e-6 {
            return None;
        }
        let h0 = (r * r - half_chord * half_chord).max(0.0).sqrt();
        let is_ccw = !arc_direction.unwrap_or("ccw").eq_ignore_ascii_case("cw");
        let side = if is_ccw ^ large_arc { 1.0 } else { -1.0 };
        let mx = 0.5 * (p1[0] + p2[0]);
        let my = 0.5 * (p1[1] + p2[1]);
        let nx = -dy / chord;
        let ny = dx / chord;
        let cx = mx + side * h0 * nx;
        let cy = my + side * h0 * ny;
        let a1 = (p1[1] - cy).atan2(p1[0] - cx);
        let a2 = (p2[1] - cy).atan2(p2[0] - cx);
        let sweep = if is_ccw {
            let s = norm_angle_pos(a2 - a1);
            if s < 1e-9 { std::f64::consts::TAU } else { s }
        } else {
            let cw_mag = norm_angle_pos(a1 - a2);
            if cw_mag < 1e-9 { -std::f64::consts::TAU } else { -cw_mag }
        };
        return Some(ArcGeometry {
            center: [cx, cy],
            radius: r,
            start_angle: a1,
            end_angle: a1 + sweep,
            sweep_angle: sweep,
            arc_length: r * sweep.abs(),
            segments: seg,
        });
    }

    None
}

pub fn sample_arc_points(
    center: [f64; 2],
    radius: f64,
    start_angle: f64,
    sweep_angle: f64,
    segments: usize,
    radius_offset: f64,
) -> Vec<[f64; 2]> {
    let n = segments.clamp(3, 256);
    let r = (radius + radius_offset).max(0.005);
    let mut pts = Vec::with_capacity(n + 1);
    for i in 0..=n {
        let t = i as f64 / n as f64;
        let ang = start_angle + sweep_angle * t;
        pts.push([center[0] + r * ang.cos(), center[1] + r * ang.sin()]);
    }
    pts
}

pub fn arc_wall_footprint(
    center: [f64; 2],
    radius: f64,
    start_angle: f64,
    sweep_angle: f64,
    thickness: f64,
    segments: usize,
) -> Vec<[f64; 2]> {
    let half_t = 0.5 * thickness;
    let mut outer = sample_arc_points(center, radius, start_angle, sweep_angle, segments, half_t);
    let mut inner = sample_arc_points(center, radius, start_angle, sweep_angle, segments, -half_t);
    inner.reverse();
    outer.extend(inner);
    outer
}

pub fn arc_point_and_tangent_at_distance(arc: &ArcGeometry, distance: f64) -> ([f64; 2], f64) {
    let sign = if arc.sweep_angle >= 0.0 { 1.0 } else { -1.0 };
    let d_ang = if arc.radius > 1e-9 { sign * (distance / arc.radius) } else { 0.0 };
    let ang = arc.start_angle + d_ang;
    let x = arc.center[0] + arc.radius * ang.cos();
    let y = arc.center[1] + arc.radius * ang.sin();
    let tan_deg = (ang + sign * std::f64::consts::FRAC_PI_2).to_degrees();
    ([x, y], tan_deg)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedWall {
    pub tag: String,
    pub storey: String,
    pub start: [f64; 3],
    pub end: [f64; 3],
    pub thickness: f64,
    pub height: f64,
    pub length: f64,
    pub material: String,
    #[serde(default)]
    pub is_curved: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub arc_center: Option<[f64; 2]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub arc_radius: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub arc_start_angle: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub arc_sweep_rad: Option<f64>,
    #[serde(default = "default_arc_segments")]
    pub arc_segments: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub top_profile: Option<Vec<[f64; 2]>>,
}

fn default_arc_segments() -> usize {
    24
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedCurtainWall {
    pub tag: String,
    pub storey: String,
    pub start: [f64; 3],
    pub end: [f64; 3],
    pub thickness: f64,
    pub height: f64,
    pub length: f64,
    pub material: String,
    pub frame_material: Option<String>,
    pub predefined_type: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedSlab {
    pub tag: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub elevation: f64,
    pub thickness: f64,
    pub area: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedSpace {
    pub tag: String,
    pub name: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub height: f64,
    pub area: f64,
    pub volume: f64,
    #[serde(default)]
    pub drop_elevation: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ResolvedOverhangEdges {
    pub left: f64,
    pub right: f64,
    pub front: f64,
    pub rear: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedRoof {
    pub tag: String,
    pub storey: String,
    pub roof_type: String,
    pub pitch_deg: f64,
    pub boundary: Vec<[f64; 2]>,
    pub elevation: f64,
    pub projected_area: f64,
    pub actual_area: f64,
    pub material: String,
    #[serde(default)]
    pub overhang: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub overhang_edges: Option<ResolvedOverhangEdges>,
    #[serde(default)]
    pub ridge_orientation: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub rafter_spacing: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub purlin_spacing: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ResolvedStairFlight {
    pub tag: String,
    pub start_point: [f64; 3],
    pub end_point: [f64; 3],
    pub width: f64,
    pub waist_thickness: f64,
    pub n_risers: usize,
    pub tread: f64,
    pub riser: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ResolvedRailing {
    pub tag: String,
    #[serde(default)]
    pub storey: String,
    pub predefined_type: String,
    pub height: f64,
    pub posts: Vec<([f64; 3], [f64; 3])>,
    pub rails: Vec<([f64; 3], [f64; 3])>,
    pub layout: String,
    pub post_asset: Option<String>,
    pub post_scale: Option<[f64; 3]>,
    pub infill_type: Option<String>,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedStair {
    pub tag: String,
    pub storey: String,
    pub stair_type: String,
    pub width: f64,
    pub total_risers: usize,
    pub waist_thickness: f64,
    pub concrete_volume: f64,
    pub material: String,
    #[serde(default)]
    pub position: [f64; 3],
    #[serde(default)]
    pub height: f64,
    #[serde(default)]
    pub flights: Vec<ResolvedStairFlight>,
    #[serde(default)]
    pub landing_polygon: Option<Vec<[f64; 3]>>,
    #[serde(default)]
    pub landing_thickness: f64,
    #[serde(default)]
    pub railing: Option<ResolvedRailing>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedFurniture {
    pub tag: String,
    #[serde(default = "default_furniture_class")]
    pub class: String,
    pub name: String,
    pub storey: String,
    pub position: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub height: f64,
    pub rotation_deg: f64,
    pub material: String,
}

fn default_furniture_class() -> String { "IfcFurniture".to_string() }

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedFooting {
    pub tag: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub position: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub thickness: f64,
    pub area: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedCovering {
    pub tag: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub position: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub elevation: f64,
    pub thickness: f64,
    pub area: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedProxy {
    pub tag: String,
    pub name: String,
    pub class: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub position: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub height: f64,
    pub elevation: f64,
    pub thickness: f64,
    pub material: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub predefined_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fixture_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fixture_name_th: Option<String>,
    #[serde(default)]
    pub rotation_deg: f64,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub parts: Vec<([f64; 3], f64, f64, f64)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub direction: Option<[f64; 3]>,
}

fn default_pipe_class() -> String {
    "IfcPipeSegment".to_string()
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedPipeSegment {
    pub tag: String,
    #[serde(default = "default_pipe_class")]
    pub class: String,
    pub storey: String,
    pub system_type: String,
    pub nominal_diameter: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub width: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub height: Option<f64>,
    pub length: f64,
    pub slope: f64,
    pub start_point: [f64; 3],
    pub end_point: [f64; 3],
    pub waypoints: Vec<[f64; 3]>,
    pub color: String,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedOpening {
    pub tag: String,
    pub class: String,
    pub storey: String,
    pub host_wall: Option<String>,
    pub width: f64,
    pub height: f64,
    pub sill_height: f64,
    pub area: f64,
    #[serde(default)]
    pub position: [f64; 3],
    #[serde(default)]
    pub thickness: f64,
    #[serde(default)]
    pub rotation_deg: f64,
    #[serde(default = "default_frame_width")]
    pub frame_width: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub operation_type: Option<String>,
}

fn default_frame_width() -> f64 {
    0.05
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ResolvedManifest {
    pub project_name: String,
    #[serde(default)]
    pub site: Option<crate::ast::SiteBoundary>,
    pub storeys: Vec<Storey>,
    #[serde(default)]
    pub grids: Grids,
    #[serde(default)]
    pub material_categories: HashMap<String, String>,
    pub columns: Vec<ResolvedColumn>,
    pub beams: Vec<ResolvedBeam>,
    pub walls: Vec<ResolvedWall>,
    #[serde(default)]
    pub curtain_walls: Vec<ResolvedCurtainWall>,
    pub slabs: Vec<ResolvedSlab>,
    pub spaces: Vec<ResolvedSpace>,
    pub roofs: Vec<ResolvedRoof>,
    pub stairs: Vec<ResolvedStair>,
    #[serde(default)]
    pub railings: Vec<ResolvedRailing>,
    #[serde(default)]
    pub furniture: Vec<ResolvedFurniture>,
    #[serde(default)]
    pub footings: Vec<ResolvedFooting>,
    #[serde(default)]
    pub coverings: Vec<ResolvedCovering>,
    #[serde(default)]
    pub proxies: Vec<ResolvedProxy>,
    #[serde(default)]
    pub pipes: Vec<ResolvedPipeSegment>,
    pub openings: Vec<ResolvedOpening>,
}

/// Computes the 2D polygon area using the Shoelace formula (Counter-Clockwise order).
pub fn calc_shoelace_area(polygon: &[[f64; 2]]) -> f64 {
    let n = polygon.len();
    if n < 3 {
        return 0.0;
    }
    let mut area = 0.0;
    for i in 0..n {
        let j = (i + 1) % n;
        area += polygon[i][0] * polygon[j][1];
        area -= polygon[j][0] * polygon[i][1];
    }
    (area / 2.0).abs()
}

/// Extracts the base axis name from an expression like "R1 + 0.50" -> Some("R1").
fn extract_axis_name(val: &serde_json::Value) -> Option<&str> {
    let s = val.as_str()?.trim();
    if let Some((axis, _)) = s.split_once('+') {
        Some(axis.trim())
    } else if let Some((axis, _)) = s.split_once('-') {
        let a = axis.trim();
        if a.is_empty() {
            None
        } else {
            Some(a)
        }
    } else {
        Some(s)
    }
}

/// Resolves a grid expression like "1", "A", "1 + 0.20", "B - 0.50" into exact coordinate.
pub fn resolve_grid_value(val: &serde_json::Value, grid_axes: &HashMap<String, f64>) -> f64 {
    if let Some(num) = val.as_f64() {
        return num;
    }
    if let Some(s) = val.as_str() {
        let s_trim = s.trim();
        // Exact axis lookup first (handles numeric axis names like "1", "2")
        if let Some(&axis_val) = grid_axes.get(s_trim) {
            return axis_val;
        }
        // Fallback to literal number string (e.g. "-30", "12.5")
        if let Ok(num) = s_trim.parse::<f64>() {
            return num;
        }
        // Check for arithmetic expression: "AXIS + OFFSET" or "AXIS - OFFSET"
        if let Some((axis, offset_str)) = s_trim.split_once('+') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base + offset;
        } else if let Some((axis, offset_str)) = s_trim.split_once('-') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base - offset;
        }
    }
    0.0
}

/// Resolves a polar (r, theta_deg) coordinate given origin and resolved axis maps into Cartesian [x, y] and angle (deg).
pub fn resolve_radial_point_axes(
    r_val: &serde_json::Value,
    theta_val: &serde_json::Value,
    origin: [f64; 2],
    axes_r: &HashMap<String, f64>,
    axes_theta: &HashMap<String, f64>,
) -> ([f64; 2], f64) {
    let r = resolve_grid_value(r_val, axes_r);
    let theta_deg = resolve_grid_value(theta_val, axes_theta);
    let theta_rad = theta_deg.to_radians();
    let x = origin[0] + r * theta_rad.cos();
    let y = origin[1] + r * theta_rad.sin();
    ([x, y], theta_deg)
}

/// Resolves a polar (r, theta_deg) coordinate on a RadialGrid into Cartesian [x, y] and angle (deg).
pub fn resolve_radial_point(
    r_val: &serde_json::Value,
    theta_val: &serde_json::Value,
    radial: &RadialGrid,
) -> ([f64; 2], f64) {
    let axes_r = radial.resolved_axes_r(None);
    let axes_theta = radial.resolved_axes_theta(None);
    resolve_radial_point_axes(r_val, theta_val, radial.origin, &axes_r, &axes_theta)
}

/// Resolves a 2D point from either Cartesian [GX, GY] or Radial ({ r, theta, radial? } / [GR, GT]).
/// Returns ([x, y], Some(theta_deg)) for radial placements, or ([x, y], None) for Cartesian placements.
pub fn resolve_point2d_with_angle(point_val: &serde_json::Value, grids: &Grids) -> ([f64; 2], Option<f64>) {
    // 1. Explicit object syntax: { "r": "R1", "theta": "T2" } or { "radial": "atrium", "r": "R1", "theta": "T2" }
    if let Some(obj) = point_val.as_object() {
        if let (Some(r_val), Some(theta_val)) = (obj.get("r"), obj.get("theta")) {
            let target_radial = if let Some(name) = obj.get("radial").and_then(|v| v.as_str()) {
                grids.merged_radial_named(name)
            } else {
                grids.merged_radial()
            };

            if let Some((origin, axes_r, axes_theta)) = target_radial {
                let (pt, angle) = resolve_radial_point_axes(r_val, theta_val, origin, &axes_r, &axes_theta);
                return (pt, Some(angle));
            } else {
                // Allow pure numeric polar { r: 5.0, theta: 45.0 } around origin [0, 0]
                let default_rg = RadialGrid::default();
                let (pt, angle) = resolve_radial_point(r_val, theta_val, &default_rg);
                return (pt, Some(angle));
            }
        }
    }

    // 2. Tuple syntax: [GX, GY] or [GR, GT]
    if let Some(arr) = point_val.as_array() {
        if arr.len() >= 2 {
            let axes_x = grids.merged_axes_x();
            let axes_y = grids.merged_axes_y();

            let in_cartesian_x = extract_axis_name(&arr[0])
                .map(|a| axes_x.contains_key(a))
                .unwrap_or(false);
            let in_cartesian_y = extract_axis_name(&arr[1])
                .map(|a| axes_y.contains_key(a))
                .unwrap_or(false);

            if !(in_cartesian_x && in_cartesian_y) {
                if let Some((origin, axes_r, axes_theta)) = grids.merged_radial() {
                    let in_radial_r = extract_axis_name(&arr[0])
                        .map(|a| axes_r.contains_key(a))
                        .unwrap_or(false);
                    let in_radial_t = extract_axis_name(&arr[1])
                        .map(|a| axes_theta.contains_key(a))
                        .unwrap_or(false);

                    if (in_radial_r && in_radial_t) || (!in_cartesian_x && !in_cartesian_y && (in_radial_r || in_radial_t)) {
                        let (pt, angle) = resolve_radial_point_axes(&arr[0], &arr[1], origin, &axes_r, &axes_theta);
                        return (pt, Some(angle));
                    }
                }
            }

            let x = resolve_grid_value(&arr[0], &axes_x);
            let y = resolve_grid_value(&arr[1], &axes_y);
            return ([x, y], None);
        }
    }

    ([0.0, 0.0], None)
}

/// Resolves a 2D point with an optional explicit named radial grid override.
pub fn resolve_point2d_with_radial_name(
    point_val: &serde_json::Value,
    grids: &Grids,
    radial_name: Option<&str>,
) -> ([f64; 2], Option<f64>) {
    if let Some(name) = radial_name {
        if let Some(arr) = point_val.as_array() {
            if arr.len() >= 2 {
                if let Some((origin, axes_r, axes_theta)) = grids.merged_radial_named(name) {
                    let (pt, angle) = resolve_radial_point_axes(&arr[0], &arr[1], origin, &axes_r, &axes_theta);
                    return (pt, Some(angle));
                }
            }
        }
    }
    resolve_point2d_with_angle(point_val, grids)
}

/// Resolves a [GX, GY] or radial coordinate tuple into [x, y].
pub fn resolve_point2d(point_val: &serde_json::Value, grids: &Grids) -> [f64; 2] {
    resolve_point2d_with_angle(point_val, grids).0
}

/// Transforms a local 2D point by rotation (deg) and translation (origin).
fn transform_local_pt(pt: [f64; 2], origin: [f64; 2], rotation_deg: f64) -> [f64; 2] {
    let rad = rotation_deg.to_radians();
    let (sin_r, cos_r) = rad.sin_cos();
    let rx = pt[0] * cos_r - pt[1] * sin_r;
    let ry = pt[0] * sin_r + pt[1] * cos_r;
    [origin[0] + rx, origin[1] + ry]
}

fn transform_point_value(
    val: &serde_json::Value,
    grids: &Grids,
    origin: [f64; 2],
    rotation_deg: f64,
) -> serde_json::Value {
    let local = resolve_point2d(val, grids);
    let world = transform_local_pt(local, origin, rotation_deg);
    serde_json::json!([world[0], world[1]])
}

/// Expands reusable `components` and `repeat_storeys` rules into a flat, concrete ProjectManifest.
pub fn expand_manifest(manifest: &ProjectManifest) -> ProjectManifest {
    if manifest.components.is_empty() && manifest.repeat_storeys.is_empty() {
        return manifest.clone();
    }

    let mut out = manifest.clone();

    // 1. Expand Component instances into concrete elements
    if !manifest.components.is_empty() {
        let mut expanded_elements = Vec::with_capacity(manifest.elements.len());
        for (idx, elem) in manifest.elements.iter().enumerate() {
            if let Some(comp_name) = &elem.component {
                if let Some(comp_def) = manifest.components.get(comp_name) {
                    let inst_tag = elem
                        .tag
                        .clone()
                        .unwrap_or_else(|| format!("{}-{}", comp_name, idx + 1));
                    let inst_placement = elem.placement.clone().unwrap_or_default();
                    let (base_origin, radial_angle) = inst_placement
                        .grid
                        .as_ref()
                        .map(|g| resolve_point2d_with_angle(g, &manifest.grids))
                        .unwrap_or(([0.0, 0.0], None));
                    let origin = [
                        base_origin[0] + inst_placement.offset_x,
                        base_origin[1] + inst_placement.offset_y,
                    ];
                    let rot_deg = inst_placement.rotation_deg + radial_angle.unwrap_or(0.0);
                    let inst_storey = inst_placement
                        .storey
                        .clone()
                        .or_else(|| inst_placement.base_storey.clone());

                    for (c_idx, child) in comp_def.elements.iter().enumerate() {
                        let mut cloned = child.clone();
                        let child_tag = child
                            .tag
                            .clone()
                            .unwrap_or_else(|| format!("{}-{}", child.class, c_idx + 1));
                        cloned.tag = Some(format!("{}_{}", inst_tag, child_tag));
                        if let Some(hw) = &child.host_wall {
                            cloned.host_wall = Some(format!("{}_{}", inst_tag, hw));
                        }

                        let mut cp = child.placement.clone().unwrap_or_default();
                        if cp.storey.is_none() && cp.base_storey.is_none() {
                            cp.storey = inst_storey.clone();
                        }
                        cp.offset_z += inst_placement.offset_z;
                        cp.rotation_deg += rot_deg;

                        if let Some(g) = &cp.grid {
                            cp.grid = Some(transform_point_value(g, &manifest.grids, origin, rot_deg));
                        }
                        if let Some(fg) = &cp.from_grid {
                            cp.from_grid = Some(transform_point_value(fg, &manifest.grids, origin, rot_deg));
                        }
                        if let Some(tg) = &cp.to_grid {
                            cp.to_grid = Some(transform_point_value(tg, &manifest.grids, origin, rot_deg));
                        }
                        if let Some(pts) = &cp.boundary_points {
                            cp.boundary_points = Some(
                                pts.iter()
                                    .map(|&p| transform_local_pt(p, origin, rot_deg))
                                    .collect(),
                            );
                        } else if let Some(b) = &cp.boundary {
                            cp.boundary_points = Some(
                                b.iter()
                                    .map(|v| {
                                        let local = resolve_point2d(v, &manifest.grids);
                                        transform_local_pt(local, origin, rot_deg)
                                    })
                                    .collect(),
                            );
                            cp.boundary = None;
                        }

                        cloned.placement = Some(cp);
                        expanded_elements.push(cloned);
                    }
                    continue;
                }
            }
            expanded_elements.push(elem.clone());
        }
        out.elements = expanded_elements;
    }

    // 2. Expand repeat_storeys rules
    if !manifest.repeat_storeys.is_empty() {
        for rule in &manifest.repeat_storeys {
            let mut target_ids: Vec<String> = rule.targets.clone();
            if let (Some(from_n), Some(to_n)) = (rule.from, rule.to) {
                let prefix = rule.prefix.as_deref().unwrap_or("L");
                if from_n <= to_n {
                    for n in from_n..=to_n {
                        let sid = format!("{}{}", prefix, n);
                        if !target_ids.contains(&sid) {
                            target_ids.push(sid);
                        }
                    }
                }
            }

            if target_ids.is_empty() {
                continue;
            }

            // Look up template storey metadata
            let tpl_storey = out
                .spatial_structure
                .storeys
                .iter()
                .find(|s| s.id == rule.template_storey)
                .cloned();
            let step_height = rule
                .height
                .or_else(|| tpl_storey.as_ref().map(|s| s.height))
                .unwrap_or(3.5);
            let mut next_elev = rule.start_elevation.unwrap_or_else(|| {
                tpl_storey
                    .as_ref()
                    .map(|s| s.elevation + s.height)
                    .unwrap_or(step_height)
            });

            // Collect template elements snapshot before mutating out.elements
            let template_elems: Vec<crate::ast::Element> = out
                .elements
                .iter()
                .filter(|e| {
                    e.placement.as_ref().map_or(false, |p| {
                        p.storey.as_deref() == Some(rule.template_storey.as_str())
                            || p.base_storey.as_deref() == Some(rule.template_storey.as_str())
                    })
                })
                .cloned()
                .collect();

            let pattern = rule.tag_pattern.as_deref().unwrap_or("{tag}_{storey}");

            for target_id in &target_ids {
                if !out.spatial_structure.storeys.iter().any(|s| &s.id == target_id) {
                    out.spatial_structure.storeys.push(Storey {
                        id: target_id.clone(),
                        name: format!("Storey {}", target_id),
                        elevation: next_elev,
                        height: step_height,
                    });
                    next_elev += step_height;
                } else if let Some(existing) = out.spatial_structure.storeys.iter().find(|s| &s.id == target_id) {
                    next_elev = existing.elevation + existing.height;
                }

                for (t_idx, tpl_el) in template_elems.iter().enumerate() {
                    let mut cloned = tpl_el.clone();
                    let base_tag = tpl_el
                        .tag
                        .clone()
                        .unwrap_or_else(|| format!("{}-{}", tpl_el.class, t_idx + 1));
                    let new_tag = pattern
                        .replace("{tag}", &base_tag)
                        .replace("{storey}", target_id);
                    cloned.tag = Some(new_tag);

                    if let Some(hw) = &tpl_el.host_wall {
                        cloned.host_wall = Some(
                            pattern
                                .replace("{tag}", hw)
                                .replace("{storey}", target_id),
                        );
                    }

                    if let Some(p) = &mut cloned.placement {
                        if p.storey.as_deref() == Some(rule.template_storey.as_str()) {
                            p.storey = Some(target_id.clone());
                        }
                        if p.base_storey.as_deref() == Some(rule.template_storey.as_str()) {
                            p.base_storey = Some(target_id.clone());
                        }
                    }

                    out.elements.push(cloned);
                }
            }
        }
    }

    out.components.clear();
    out.repeat_storeys.clear();
    out
}

fn compute_roof_planes(roof: &ResolvedRoof) -> Vec<Vec<[f64; 3]>> {
    let b = &roof.boundary;
    if b.len() < 3 {
        return Vec::new();
    }
    let min_x = b.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
    let max_x = b.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
    let min_y = b.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let max_y = b.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    let [oh_left, oh_right, oh_front, oh_rear] = match &roof.overhang_edges {
        Some(oe) => [oe.left, oe.right, oe.front, oe.rear],
        None => [roof.overhang; 4],
    };
    let x0 = min_x - oh_left;
    let x1 = max_x + oh_right;
    let y0 = min_y - oh_front;
    let y1 = max_y + oh_rear;
    let width = x1 - x0;
    let length = y1 - y0;
    let z0 = roof.elevation;
    let pitch_rad = roof.pitch_deg.to_radians();
    let orient = roof
        .ridge_orientation
        .as_deref()
        .unwrap_or("")
        .to_uppercase();
    let rt = roof.roof_type.to_uppercase();
    let c1 = [x0, y0, z0];
    let c2 = [x1, y0, z0];
    let c3 = [x1, y1, z0];
    let c4 = [x0, y1, z0];

    let mut planes = Vec::new();
    match rt.as_str() {
        "GABLE" => {
            if orient == "Y" || (orient == "ALONG_LENGTH" && length >= width) {
                let zr = z0 + (width / 2.0) * pitch_rad.tan();
                let x_mid = (x0 + x1) / 2.0;
                let r1 = [x_mid, y0, zr];
                let r2 = [x_mid, y1, zr];
                planes.push(vec![c1, r1, r2, c4]);
                planes.push(vec![c2, c3, r2, r1]);
            } else {
                let zr = z0 + (length / 2.0) * pitch_rad.tan();
                let y_mid = (y0 + y1) / 2.0;
                let r1 = [x0, y_mid, zr];
                let r2 = [x1, y_mid, zr];
                planes.push(vec![c1, c2, r2, r1]);
                planes.push(vec![c4, r1, r2, c3]);
            }
        }
        "GABLE_HIP" => {
            if orient == "Y" || (orient == "ALONG_LENGTH" && length > width) {
                let half_span = width / 2.0;
                let zr = z0 + half_span * pitch_rad.tan();
                let x_mid = (x0 + x1) / 2.0;
                let (mut y_a, mut y_b) = (y0 + half_span, y1 - half_span);
                if y_b < y_a {
                    y_a = (y0 + y1) / 2.0;
                    y_b = y_a;
                }
                let r1 = [x_mid, y_a, zr];
                let r2 = [x_mid, y_b, zr];
                let d_g = half_span / 2.0;
                let z_g = z0 + d_g * pitch_rad.tan();
                let gh1_s = [x0 + d_g, y0 + d_g, z_g];
                let gh1_n = [x1 - d_g, y0 + d_g, z_g];
                let gh2_s = [x0 + d_g, y1 - d_g, z_g];
                let gh2_n = [x1 - d_g, y1 - d_g, z_g];
                planes.push(vec![c1, c2, gh1_n, gh1_s]);
                planes.push(vec![gh1_s, gh1_n, r1]);
                planes.push(vec![c3, c4, gh2_s, gh2_n]);
                planes.push(vec![gh2_n, gh2_s, r2]);
                planes.push(vec![c2, c3, r2, r1]);
                planes.push(vec![c4, c1, r1, r2]);
            } else {
                let half_span = length / 2.0;
                let zr = z0 + half_span * pitch_rad.tan();
                let y_mid = (y0 + y1) / 2.0;
                let (mut x_a, mut x_b) = (x0 + half_span, x1 - half_span);
                if x_b < x_a {
                    x_a = (x0 + x1) / 2.0;
                    x_b = x_a;
                }
                let r1 = [x_a, y_mid, zr];
                let r2 = [x_b, y_mid, zr];
                let d_g = half_span / 2.0;
                let z_g = z0 + d_g * pitch_rad.tan();
                let gh1_w = [x0 + d_g, y0 + d_g, z_g];
                let gh1_e = [x0 + d_g, y1 - d_g, z_g];
                let gh2_w = [x1 - d_g, y0 + d_g, z_g];
                let gh2_e = [x1 - d_g, y1 - d_g, z_g];
                planes.push(vec![c1, c4, gh1_e, gh1_w]);
                planes.push(vec![gh1_w, gh1_e, r1]);
                planes.push(vec![c2, gh2_w, gh2_e, c3]);
                planes.push(vec![gh2_w, r2, gh2_e]);
                planes.push(vec![c1, c2, r2, r1]);
                planes.push(vec![c4, r1, r2, c3]);
            }
        }
        "HIP" => {
            if orient == "Y" || (orient == "ALONG_LENGTH" && length > width) {
                let half_span = width / 2.0;
                let zr = z0 + half_span * pitch_rad.tan();
                let x_mid = (x0 + x1) / 2.0;
                let (mut y_a, mut y_b) = (y0 + half_span, y1 - half_span);
                if y_b < y_a {
                    y_a = (y0 + y1) / 2.0;
                    y_b = y_a;
                }
                let r1 = [x_mid, y_a, zr];
                let r2 = [x_mid, y_b, zr];
                let ridge_len = y_b - y_a;
                planes.push(vec![c1, c2, r1]);
                planes.push(vec![c3, c4, r2]);
                if ridge_len > 0.01 {
                    planes.push(vec![c2, c3, r2, r1]);
                    planes.push(vec![c4, c1, r1, r2]);
                } else {
                    planes.push(vec![c2, c3, r1]);
                    planes.push(vec![c4, c1, r1]);
                }
            } else {
                let half_span = length / 2.0;
                let zr = z0 + half_span * pitch_rad.tan();
                let y_mid = (y0 + y1) / 2.0;
                let (mut x_a, mut x_b) = (x0 + half_span, x1 - half_span);
                if x_b < x_a {
                    x_a = (x0 + x1) / 2.0;
                    x_b = x_a;
                }
                let r1 = [x_a, y_mid, zr];
                let r2 = [x_b, y_mid, zr];
                let ridge_len = x_b - x_a;
                planes.push(vec![c1, r1, c4]);
                planes.push(vec![c2, c3, r2]);
                if ridge_len > 0.01 {
                    planes.push(vec![c1, c2, r2, r1]);
                    planes.push(vec![c4, r1, r2, c3]);
                } else {
                    planes.push(vec![c1, c2, r1]);
                    planes.push(vec![c4, r1, c3]);
                }
            }
        }
        "SHED" => {
            let zr = z0 + length * pitch_rad.tan();
            planes.push(vec![c1, c2, [x1, y1, zr], [x0, y1, zr]]);
        }
        _ => {
            planes.push(vec![c1, c2, c3, c4]);
        }
    }
    planes
}

fn plane_z_at_xy(poly3d: &[[f64; 3]], x: f64, y: f64) -> Option<f64> {
    if poly3d.len() < 3 {
        return None;
    }
    let p0 = poly3d[0];
    let p1 = poly3d[1];
    for p2 in &poly3d[2..] {
        let (ux, uy, uz) = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]);
        let (vx, vy, vz) = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]);
        let nx = uy * vz - uz * vy;
        let ny = uz * vx - ux * vz;
        let nz = ux * vy - uy * vx;
        if nz.abs() > 1e-8 {
            let d = -(nx * p0[0] + ny * p0[1] + nz * p0[2]);
            return Some(-(nx * x + ny * y + d) / nz);
        }
    }
    None
}

fn point_in_poly2d_tol(x: f64, y: f64, poly2d: &[[f64; 2]], tol: f64) -> bool {
    let n = poly2d.len();
    if n < 3 {
        return false;
    }
    for i in 0..n {
        let [ax, ay] = poly2d[i];
        let [bx, by] = poly2d[(i + 1) % n];
        let (abx, aby) = (bx - ax, by - ay);
        let ab2 = abx * abx + aby * aby;
        if ab2 > 1e-12 {
            let t = (((x - ax) * abx + (y - ay) * aby) / ab2).clamp(0.0, 1.0);
            let (cx, cy) = (ax + t * abx, ay + t * aby);
            if (x - cx).hypot(y - cy) <= tol {
                return true;
            }
        }
    }
    let mut inside = false;
    let mut j = n - 1;
    for i in 0..n {
        let [xi, yi] = poly2d[i];
        let [xj, yj] = poly2d[j];
        if ((yi > y) != (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi) {
            inside = !inside;
        }
        j = i;
    }
    inside
}

fn apply_wall_roof_clipping(resolved: &mut ResolvedManifest, wall_clips: &[(usize, String)]) {
    if wall_clips.is_empty() {
        return;
    }
    let roof_planes_by_tag: HashMap<&str, Vec<Vec<[f64; 3]>>> = resolved
        .roofs
        .iter()
        .map(|r| (r.tag.as_str(), compute_roof_planes(r)))
        .collect();

    for (w_idx, roof_tag) in wall_clips {
        let Some(r_wall) = resolved.walls.get_mut(*w_idx) else {
            continue;
        };
        if r_wall.is_curved || r_wall.length <= 1e-6 {
            continue;
        }
        let Some(planes) = roof_planes_by_tag.get(roof_tag.as_str()) else {
            continue;
        };

        let [x1, y1, z_base] = r_wall.start;
        let [x2, y2, _] = r_wall.end;
        let (dx, dy) = (x2 - x1, y2 - y1);

        let mut t_vals: Vec<f64> = vec![0.0, 1.0];
        let mut plane_polys2d: Vec<(&Vec<[f64; 3]>, Vec<[f64; 2]>)> = Vec::new();
        for poly3d in planes {
            if poly3d.len() < 3 {
                continue;
            }
            let poly2d: Vec<[f64; 2]> = poly3d.iter().map(|p| [p[0], p[1]]).collect();
            let n = poly2d.len();
            for i in 0..n {
                let [ax, ay] = poly2d[i];
                let [bx, by] = poly2d[(i + 1) % n];
                let (ex, ey) = (bx - ax, by - ay);
                let denom = dx * ey - dy * ex;
                if denom.abs() > 1e-10 {
                    let t = ((ax - x1) * ey - (ay - y1) * ex) / denom;
                    let u = ((ax - x1) * dy - (ay - y1) * dx) / denom;
                    if (-1e-5..=1.0 + 1e-5).contains(&t) && (-1e-5..=1.0 + 1e-5).contains(&u) {
                        t_vals.push(t.clamp(0.0, 1.0));
                    }
                }
            }
            plane_polys2d.push((poly3d, poly2d));
        }

        if plane_polys2d.is_empty() {
            continue;
        }

        t_vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mut dedup_t: Vec<f64> = Vec::new();
        for t in t_vals {
            if dedup_t.last().map_or(true, |&prev| (t - prev).abs() > 1e-5) {
                dedup_t.push(t);
            }
        }

        let mut profile_pts: Vec<[f64; 2]> = Vec::with_capacity(dedup_t.len());
        for t in dedup_t {
            let px = x1 + t * dx;
            let py = y1 + t * dy;
            let mut z_min: Option<f64> = None;
            for (poly3d, poly2d) in &plane_polys2d {
                if point_in_poly2d_tol(px, py, poly2d, 1e-3) {
                    if let Some(pz) = plane_z_at_xy(poly3d, px, py) {
                        z_min = Some(z_min.map_or(pz, |cur| cur.min(pz)));
                    }
                }
            }
            let h_val = match z_min {
                Some(z_roof) => (z_roof - z_base).max(0.0),
                None => r_wall.height,
            };
            let s_round = ((t * r_wall.length) * 1e6).round() / 1e6;
            let h_round = (h_val * 1e6).round() / 1e6;
            profile_pts.push([s_round, h_round]);
        }

        if profile_pts.len() >= 2 {
            let max_h = profile_pts.iter().map(|p| p[1]).fold(0.0_f64, f64::max);
            r_wall.top_profile = Some(profile_pts);
            r_wall.height = max_h;
        }
    }
}

fn deduplicate_stair_railing_posts(resolved: &mut ResolvedManifest) {
    let railing_post_bases: Vec<[f64; 3]> = resolved
        .railings
        .iter()
        .flat_map(|r| r.posts.iter().map(|(pb, _)| *pb))
        .collect();
    if railing_post_bases.is_empty() {
        return;
    }
    for st in &mut resolved.stairs {
        if let Some(rail) = &mut st.railing {
            rail.posts.retain(|(p_base, _)| {
                !railing_post_bases.iter().any(|rb| {
                    (p_base[0] - rb[0]).hypot(p_base[1] - rb[1]) <= 0.03
                        && (p_base[2] - rb[2]).abs() <= 0.05
                })
            });
        }
    }
}

fn mep_pipe_color(system_type: &str) -> &'static str {
    match system_type.to_uppercase().as_str() {
        "COLD_WATER" => "#0284C7",
        "HOT_WATER" => "#EA580C",
        "SOIL" => "#78350F",
        "WASTE" => "#475569",
        "VENT" => "#65A30D",
        "DRAINAGE" => "#7C3AED",
        "REFRIGERANT" => "#06B6D4",
        "CONDENSATE" => "#38BDF8",
        _ => "#0284C7",
    }
}

fn generate_orthogonal_waypoints(p1: [f64; 3], p2: [f64; 3], strategy: &str) -> Vec<[f64; 3]> {
    let (x1, y1, z1) = (p1[0], p1[1], p1[2]);
    let (x2, y2, z2) = (p2[0], p2[1], p2[2]);
    let dx = (x2 - x1).abs();
    let dy = (y2 - y1).abs();
    let dz = (z2 - z1).abs();
    if (dx < 1e-4 && dy < 1e-4) || (dx < 1e-4 && dz < 1e-4) || (dy < 1e-4 && dz < 1e-4) {
        return vec![p1, p2];
    }
    let mut wps = vec![p1];
    match strategy.to_uppercase().as_str() {
        "ORTHOGONAL" | "X_THEN_Y" => {
            if dx > 1e-4 { wps.push([x2, y1, z1]); }
            if dy > 1e-4 { wps.push([x2, y2, z1]); }
            if dz > 1e-4 { wps.push([x2, y2, z2]); }
        }
        "Y_THEN_X" => {
            if dy > 1e-4 { wps.push([x1, y2, z1]); }
            if dx > 1e-4 { wps.push([x2, y2, z1]); }
            if dz > 1e-4 { wps.push([x2, y2, z2]); }
        }
        _ => return vec![p1, p2],
    }
    let mut cleaned = vec![wps[0]];
    for pt in wps.into_iter().skip(1) {
        let prev = *cleaned.last().unwrap();
        let dist = ((pt[0] - prev[0]).powi(2) + (pt[1] - prev[1]).powi(2) + (pt[2] - prev[2]).powi(2)).sqrt();
        if dist > 1e-4 {
            cleaned.push(pt);
        }
    }
    cleaned
}

fn resolve_railing_posts_and_rails(
    waypoints: &[[f64; 3]],
    height: f64,
    post_spacing: f64,
) -> (Vec<([f64; 3], [f64; 3])>, Vec<([f64; 3], [f64; 3])>) {
    let mut posts = Vec::new();
    let mut rails = Vec::new();
    if waypoints.len() < 2 {
        return (posts, rails);
    }
    let sp = if post_spacing > 0.0 { post_spacing } else { 1.50 };
    for i in 0..(waypoints.len() - 1) {
        let wp1 = waypoints[i];
        let wp2 = waypoints[i + 1];
        let dx = wp2[0] - wp1[0];
        let dy = wp2[1] - wp1[1];
        let dz = wp2[2] - wp1[2];
        let seg_len = (dx * dx + dy * dy + dz * dz).sqrt();
        rails.push(([wp1[0], wp1[1], wp1[2] + height], [wp2[0], wp2[1], wp2[2] + height]));
        let n_posts = ((seg_len / sp).round() as usize).max(1);
        let end_k = if i + 1 == waypoints.len() - 1 { n_posts + 1 } else { n_posts };
        for k in 0..end_k {
            let t = k as f64 / n_posts as f64;
            let px = wp1[0] + t * dx;
            let py = wp1[1] + t * dy;
            let pz = wp1[2] + t * dz;
            posts.push(([px, py, pz], [px, py, pz + height]));
        }
    }
    (posts, rails)
}

pub fn resolve_manifest(manifest: &ProjectManifest) -> ResolvedManifest {
    let expanded_owned;
    let manifest = if !manifest.components.is_empty() || !manifest.repeat_storeys.is_empty() {
        expanded_owned = expand_manifest(manifest);
        &expanded_owned
    } else {
        manifest
    };

    let material_categories: HashMap<String, String> = manifest
        .materials
        .iter()
        .map(|m| (m.id.clone(), m.category.clone().unwrap_or_default().to_lowercase()))
        .collect();

    let mut resolved = ResolvedManifest {
        project_name: manifest.project.name.clone(),
        site: manifest.site.clone(),
        storeys: manifest.spatial_structure.storeys.clone(),
        grids: manifest.grids.clone(),
        material_categories,
        ..Default::default()
    };

    let storey_map: HashMap<String, &Storey> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| (s.id.clone(), s))
        .collect();
    let mut wall_clips: Vec<(usize, String)> = Vec::new();

    for (idx, elem) in manifest.elements.iter().enumerate() {
        let tag = elem.tag.clone().unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));
        let material = elem.material.clone().unwrap_or_else(|| "DEFAULT_MAT".to_string());

        match elem.class.as_str() {
            "IfcColumn" => {
                if let Some(placement) = &elem.placement {
                    let (point, pos_z, angle_opt) = if let Some(pos) = &placement.position {
                        let px = pos.first().copied().unwrap_or(0.0);
                        let py = pos.get(1).copied().unwrap_or(0.0);
                        let pz = pos.get(2).copied().unwrap_or(0.0);
                        ([px, py], pz, None)
                    } else if let Some(g) = placement.grid.as_ref().or(placement.grid_anchor.as_ref()) {
                        let (pt, ang) = resolve_point2d_with_angle(g, &manifest.grids);
                        (pt, 0.0, ang)
                    } else {
                        ([0.0, 0.0], 0.0, None)
                    };
                    let storey_id = placement.base_storey.as_deref().or(placement.storey.as_deref()).unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.5);

                    let is_circle = elem
                        .profile
                        .as_ref()
                        .and_then(|p| p.shape.as_deref())
                        .map(|s| s.eq_ignore_ascii_case("CIRCLE") || s.eq_ignore_ascii_case("CIRCULAR"))
                        .unwrap_or(false);
                    let (w, d) = if let Some(prof) = &elem.profile {
                        if is_circle {
                            let dia = prof.diameter.or(prof.width).or(prof.depth).unwrap_or(0.3);
                            (dia, dia)
                        } else {
                            (prof.width.unwrap_or(0.3), prof.depth.unwrap_or(0.3))
                        }
                    } else {
                        (elem.width.unwrap_or(0.3), elem.depth.unwrap_or(0.3))
                    };
                    let base_dx = placement.offset_base.as_ref().and_then(|v| v.first().copied()).unwrap_or(0.0);
                    let base_dy = placement.offset_base.as_ref().and_then(|v| v.get(1).copied()).unwrap_or(0.0);
                    let base_dz = placement.offset_base.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(0.0);
                    let base_z = storey_elev + placement.offset_z + pos_z + base_dz;
                    let h = if let Some(eh) = elem.height.or(placement.height) {
                        eh
                    } else if let Some(top_st) = placement.top_storey.as_deref() {
                        let top_elev = storey_map.get(top_st).map(|s| s.elevation).unwrap_or(storey_elev + storey_h);
                        let diff = top_elev - base_z;
                        if diff > 1e-4 { diff } else { storey_h }
                    } else {
                        storey_h
                    };

                    resolved.columns.push(ResolvedColumn {
                        tag,
                        storey: storey_id.to_string(),
                        x: point[0] + placement.offset_x + base_dx,
                        y: point[1] + placement.offset_y + base_dy,
                        z: base_z,
                        width: w,
                        depth: d,
                        height: h,
                        rotation_deg: angle_opt.unwrap_or(0.0) + placement.rotation_deg,
                        is_circle,
                        material,
                    });
                }
            }
            "IfcBeam" | "IfcMember" => {
                if let Some(placement) = &elem.placement {
                    let p1 = if let Some(fp) = &placement.from_pos {
                        [fp.first().copied().unwrap_or(0.0), fp.get(1).copied().unwrap_or(0.0)]
                    } else {
                        placement.from_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0])
                    };
                    let p2 = if let Some(tp) = &placement.to_pos {
                        [tp.first().copied().unwrap_or(0.0), tp.get(1).copied().unwrap_or(0.0)]
                    } else {
                        placement.to_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0])
                    };
                    let z1_pos = placement.from_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(0.0);
                    let z2_pos = placement.to_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(z1_pos);
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);

                    let (w, d) = if let Some(prof) = &elem.profile {
                        let parsed = prof.section.as_deref().and_then(|sec| {
                            let s = sec.trim().to_ascii_uppercase().replace(' ', "").replace('-', "");
                            let rest = s.strip_prefix(['H', 'I', 'W', 'C', 'U', 'L'])?;
                            let nums: Vec<f64> = rest
                                .split(['X', '*'])
                                .filter_map(|p| p.parse::<f64>().ok())
                                .collect();
                            if nums.len() >= 2 {
                                // Section format: Depth x Width (in mm) -> (width_m, depth_m)
                                Some((nums[1] / 1000.0, nums[0] / 1000.0))
                            } else {
                                None
                            }
                        });
                        (
                            prof.width.or_else(|| parsed.map(|p| p.0)).unwrap_or(0.2),
                            prof.depth.or_else(|| parsed.map(|p| p.1)).unwrap_or(0.4),
                        )
                    } else {
                        (elem.width.unwrap_or(0.2), elem.depth.unwrap_or(0.4))
                    };

                    let start_z = storey_elev + z1_pos + placement.offset_z;
                    let end_storey_elev = placement
                        .to_storey
                        .as_deref()
                        .and_then(|sid| storey_map.get(sid))
                        .map(|s| s.elevation)
                        .unwrap_or(storey_elev);
                    let end_offset_z = placement.to_offset_z.unwrap_or(placement.offset_z);
                    let end_z = if placement.to_storey.is_some() || placement.to_offset_z.is_some() {
                        end_storey_elev + z2_pos + end_offset_z
                    } else {
                        storey_elev + z2_pos + placement.offset_z
                    };

                    let dx = p2[0] - p1[0];
                    let dy = p2[1] - p1[1];
                    let dz = end_z - start_z;
                    let length = (dx * dx + dy * dy + dz * dz).sqrt();

                    resolved.beams.push(ResolvedBeam {
                        tag,
                        storey: storey_id.to_string(),
                        start: [p1[0] + placement.offset_x, p1[1] + placement.offset_y, start_z],
                        end: [p2[0] + placement.offset_x, p2[1] + placement.offset_y, end_z],
                        width: w,
                        depth: d,
                        length,
                        material,
                    });
                }
            }
            "IfcWall" => {
                if let Some(placement) = &elem.placement {
                    let p1 = if let Some(fp) = &placement.from_pos {
                        [fp.first().copied().unwrap_or(0.0) + placement.offset_x, fp.get(1).copied().unwrap_or(0.0) + placement.offset_y]
                    } else {
                        let base = placement.from_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                        [base[0] + placement.offset_x, base[1] + placement.offset_y]
                    };
                    let p2 = if let Some(tp) = &placement.to_pos {
                        [tp.first().copied().unwrap_or(0.0) + placement.offset_x, tp.get(1).copied().unwrap_or(0.0) + placement.offset_y]
                    } else {
                        let base = placement.to_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                        [base[0] + placement.offset_x, base[1] + placement.offset_y]
                    };
                    let mid_pt = if let Some(mp) = &placement.mid_pos {
                        Some([mp.first().copied().unwrap_or(0.0) + placement.offset_x, mp.get(1).copied().unwrap_or(0.0) + placement.offset_y])
                    } else {
                        placement.mid_grid.as_ref().map(|g| {
                            let base = resolve_point2d(g, &manifest.grids);
                            [base[0] + placement.offset_x, base[1] + placement.offset_y]
                        })
                    };
                    let z1_pos = placement.from_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(0.0);
                    let z2_pos = placement.to_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(z1_pos);
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.0);

                    let dx = p2[0] - p1[0];
                    let dy = p2[1] - p1[1];
                    let chord_length = (dx * dx + dy * dy).sqrt();
                    let arc = compute_arc_geometry(
                        p1,
                        p2,
                        placement.radius,
                        placement.arc_direction.as_deref(),
                        placement.large_arc,
                        placement.bulge,
                        mid_pt,
                        placement.arc_segments,
                    );
                    let length = arc.map(|a| a.arc_length).unwrap_or(chord_length);
                    let thickness = elem.thickness.unwrap_or(0.15);
                    let default_h = elem.height.unwrap_or(storey_h);
                    let (top_profile, height) = if let Some(tp) = &elem.top_profile {
                        if tp.len() >= 2 {
                            let mut pts_p: Vec<[f64; 2]> = tp
                                .iter()
                                .map(|&[s, h]| [s.clamp(0.0, length), h.max(0.0)])
                                .collect();
                            pts_p.sort_by(|a, b| a[0].partial_cmp(&b[0]).unwrap_or(std::cmp::Ordering::Equal));
                            if pts_p[0][0] > 1e-6 {
                                pts_p.insert(0, [0.0, pts_p[0][1]]);
                            }
                            if length - pts_p.last().unwrap()[0] > 1e-6 {
                                pts_p.push([length, pts_p.last().unwrap()[1]]);
                            }
                            let max_h = pts_p.iter().map(|p| p[1]).fold(0.0_f64, f64::max);
                            (Some(pts_p), max_h)
                        } else if elem.height_start.is_some() || elem.height_end.is_some() {
                            let hs = elem.height_start.unwrap_or(default_h).max(0.0);
                            let he = elem.height_end.unwrap_or(default_h).max(0.0);
                            (Some(vec![[0.0, hs], [length, he]]), hs.max(he))
                        } else {
                            (None, default_h)
                        }
                    } else if elem.height_start.is_some() || elem.height_end.is_some() {
                        let hs = elem.height_start.unwrap_or(default_h).max(0.0);
                        let he = elem.height_end.unwrap_or(default_h).max(0.0);
                        (Some(vec![[0.0, hs], [length, he]]), hs.max(he))
                    } else {
                        (None, default_h)
                    };

                    let wall_tag = tag.clone();
                    let wall_idx = resolved.walls.len();
                    if let Some(clip_roof) = &elem.clip_to_roof {
                        if !clip_roof.is_empty() {
                            wall_clips.push((wall_idx, clip_roof.clone()));
                        }
                    }
                    resolved.walls.push(ResolvedWall {
                        tag,
                        storey: storey_id.to_string(),
                        start: [p1[0], p1[1], storey_elev + z1_pos],
                        end: [p2[0], p2[1], storey_elev + z2_pos],
                        thickness,
                        height,
                        length,
                        material,
                        is_curved: arc.is_some(),
                        arc_center: arc.map(|a| a.center),
                        arc_radius: arc.map(|a| a.radius),
                        arc_start_angle: arc.map(|a| a.start_angle),
                        arc_sweep_rad: arc.map(|a| a.sweep_angle),
                        arc_segments: arc.map(|a| a.segments).unwrap_or(24),
                        top_profile,
                    });

                    let dir_x = if chord_length > 1e-6 { dx / chord_length } else { 1.0 };
                    let dir_y = if chord_length > 1e-6 { dy / chord_length } else { 0.0 };
                    let wall_rot_deg = dy.atan2(dx).to_degrees();
                    for (cidx, child) in elem.children.iter().enumerate() {
                        if matches!(child.class.as_str(), "IfcDoor" | "IfcWindow") {
                            let ctag = child.tag.clone().unwrap_or_else(|| format!("{}-{}", child.class, cidx + 1));
                            let w = child.overall_width
                                .or(child.width)
                                .or_else(|| child.dimensions.as_ref().and_then(|d| d.width))
                                .unwrap_or(0.9);
                            let h = child.overall_height
                                .or(child.height)
                                .or_else(|| child.dimensions.as_ref().and_then(|d| d.height))
                                .unwrap_or(if child.class == "IfcWindow" { 1.2 } else { 2.1 });
                            let sill = child.sill_height.unwrap_or(if child.class == "IfcWindow" { 0.9 } else { 0.0 });
                            let off = child.offset_distance.unwrap_or(length * 0.5);
                            let ([ox, oy], rot_deg) = if let Some(a) = &arc {
                                arc_point_and_tangent_at_distance(a, off)
                            } else {
                                ([p1[0] + dir_x * off, p1[1] + dir_y * off], wall_rot_deg)
                            };
                            let oz = storey_elev + z1_pos + sill;
                            resolved.openings.push(ResolvedOpening {
                                tag: ctag,
                                class: child.class.clone(),
                                storey: storey_id.to_string(),
                                host_wall: Some(wall_tag.clone()),
                                width: w,
                                height: h,
                                sill_height: sill,
                                area: w * h,
                                position: [ox, oy, oz],
                                thickness,
                                rotation_deg: rot_deg,
                                frame_width: child.frame_width.unwrap_or(0.05),
                                operation_type: child.operation_type.clone(),
                            });
                        }
                    }
                }
            }
            "IfcCurtainWall" => {
                if let Some(placement) = &elem.placement {
                    let p1 = if let Some(fp) = &placement.from_pos {
                        [fp.first().copied().unwrap_or(0.0), fp.get(1).copied().unwrap_or(0.0)]
                    } else {
                        placement.from_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0])
                    };
                    let p2 = if let Some(tp) = &placement.to_pos {
                        [tp.first().copied().unwrap_or(0.0), tp.get(1).copied().unwrap_or(0.0)]
                    } else {
                        placement.to_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0])
                    };
                    let z1_pos = placement.from_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(0.0);
                    let z2_pos = placement.to_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(z1_pos);
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.0);

                    let dx = p2[0] - p1[0];
                    let dy = p2[1] - p1[1];
                    let dz = z2_pos - z1_pos;
                    let length = (dx * dx + dy * dy + dz * dz).sqrt();
                    let thickness = elem.thickness.unwrap_or(0.10);
                    let height = elem.height.unwrap_or(storey_h);

                    resolved.curtain_walls.push(ResolvedCurtainWall {
                        tag,
                        storey: storey_id.to_string(),
                        start: [p1[0], p1[1], storey_elev + z1_pos],
                        end: [p2[0], p2[1], storey_elev + z2_pos],
                        thickness,
                        height,
                        length,
                        material,
                        frame_material: elem.frame_material.clone(),
                        predefined_type: elem.predefined_type.clone().unwrap_or_else(|| "NOTDEFINED".to_string()),
                    });
                }
            }
            "IfcSlab" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let thickness = elem.thickness.unwrap_or(0.15);

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let area = calc_shoelace_area(&boundary);

                    resolved.slabs.push(ResolvedSlab {
                        tag,
                        storey: storey_id.to_string(),
                        boundary,
                        elevation: storey_elev + placement.offset_z,
                        thickness,
                        area,
                        material,
                    });
                }
            }
            "IfcSpace" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let height = elem.height.unwrap_or(2.8);

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let area = calc_shoelace_area(&boundary);
                    let volume = area * height;

                    resolved.spaces.push(ResolvedSpace {
                        tag,
                        name: elem.name.clone().unwrap_or_else(|| "Room".to_string()),
                        storey: storey_id.to_string(),
                        boundary,
                        height,
                        area,
                        volume,
                        drop_elevation: elem.drop_elevation.unwrap_or(0.0),
                    });
                }
            }
            "IfcRoof" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let pitch_deg = elem.pitch_deg.unwrap_or(30.0);
                    let pitch_rad = pitch_deg.to_radians();

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let proj_area = calc_shoelace_area(&boundary);
                    let actual_area = if pitch_rad.cos().abs() > 0.001 {
                        proj_area / pitch_rad.cos()
                    } else {
                        proj_area
                    };

                    let (overhang_scalar, overhang_edges) = match &placement.overhang {
                        Some(oh) => {
                            let [left, right, front, rear] = oh.resolve_edges();
                            (
                                (left + right + front + rear) / 4.0,
                                Some(ResolvedOverhangEdges { left, right, front, rear }),
                            )
                        }
                        None => (0.0, None),
                    };

                    let roof_tag = tag.clone();
                    let roof_elev = storey_elev + placement.offset_z;
                    let roof_thickness = elem.thickness.unwrap_or(0.15);
                    let boundary_centroid = if boundary.is_empty() {
                        [0.0, 0.0]
                    } else {
                        let n = boundary.len() as f64;
                        let sx: f64 = boundary.iter().map(|p| p[0]).sum();
                        let sy: f64 = boundary.iter().map(|p| p[1]).sum();
                        [sx / n, sy / n]
                    };

                    resolved.roofs.push(ResolvedRoof {
                        tag,
                        storey: storey_id.to_string(),
                        roof_type: elem.roof_type.clone().unwrap_or_else(|| "GABLE".to_string()),
                        pitch_deg,
                        boundary: boundary.clone(),
                        elevation: roof_elev,
                        projected_area: proj_area,
                        actual_area,
                        material,
                        overhang: overhang_scalar,
                        overhang_edges,
                        ridge_orientation: placement.ridge_orientation.clone(),
                        rafter_spacing: elem.framing.as_ref().and_then(|f| f.rafter_spacing),
                        purlin_spacing: elem.framing.as_ref().and_then(|f| f.purlin_spacing),
                    });

                    for (cidx, child) in elem.children.iter().enumerate() {
                        if matches!(child.class.as_str(), "IfcDoor" | "IfcWindow") {
                            let ctag = child
                                .tag
                                .clone()
                                .unwrap_or_else(|| format!("{}-{}", child.class, cidx + 1));
                            let w = child
                                .overall_width
                                .or(child.width)
                                .or_else(|| child.dimensions.as_ref().and_then(|d| d.width))
                                .unwrap_or(0.9);
                            let h = child
                                .overall_height
                                .or(child.height)
                                .or_else(|| child.dimensions.as_ref().and_then(|d| d.height))
                                .unwrap_or(if child.class == "IfcWindow" { 1.2 } else { 2.1 });
                            let sill = child.sill_height.unwrap_or(0.0);
                            let mut ox = boundary_centroid[0] + child.offset_distance.unwrap_or(0.0);
                            let mut oy = boundary_centroid[1];
                            let mut oz = roof_elev + sill;
                            let mut rot_deg = 0.0;
                            if let Some(cp) = &child.placement {
                                rot_deg = cp.rotation_deg;
                                if let Some(pos) = &cp.position {
                                    ox = pos.first().copied().unwrap_or(ox);
                                    oy = pos.get(1).copied().unwrap_or(oy);
                                    if let Some(pz) = pos.get(2).copied() {
                                        oz = storey_elev + pz + sill;
                                    } else {
                                        oz = roof_elev + cp.offset_z + sill;
                                    }
                                } else if let Some(g) = &cp.grid {
                                    let xy = resolve_point2d(g, &manifest.grids);
                                    ox = xy[0] + cp.offset_x;
                                    oy = xy[1] + cp.offset_y;
                                    oz = roof_elev + cp.offset_z + sill;
                                } else {
                                    oz = roof_elev + cp.offset_z + sill;
                                }
                            }
                            resolved.openings.push(ResolvedOpening {
                                tag: ctag,
                                class: child.class.clone(),
                                storey: storey_id.to_string(),
                                host_wall: Some(roof_tag.clone()),
                                width: w,
                                height: h,
                                sill_height: sill,
                                area: w * h,
                                position: [ox, oy, oz],
                                thickness: roof_thickness,
                                rotation_deg: rot_deg,
                                frame_width: child.frame_width.unwrap_or(0.05),
                                operation_type: child.operation_type.clone(),
                            });
                        }
                    }
                }
            }
            "IfcStair" => {
                let storey_id = elem
                    .placement
                    .as_ref()
                    .and_then(|p| p.storey.as_deref().or(p.from_storey.as_deref()))
                    .unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.5);
                let to_elev = elem
                    .placement
                    .as_ref()
                    .and_then(|p| p.to_storey.as_deref())
                    .and_then(|ts| storey_map.get(ts).map(|s| s.elevation))
                    .unwrap_or(storey_elev + storey_h);
                let width = elem.width.unwrap_or(1.10);
                let waist = elem.waist_thickness.unwrap_or(0.15);
                let tread = elem.extra.get("tread_depth").and_then(|v| v.as_f64()).unwrap_or(0.25);
                let target_riser = elem.extra.get("riser_height").and_then(|v| v.as_f64()).unwrap_or(0.1875);
                let landing_depth = elem.extra.get("landing_depth").and_then(|v| v.as_f64()).unwrap_or(width);
                let stair_type = elem.stair_type.clone().unwrap_or_else(|| "DOG_LEG".to_string());

                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut orient = "+Y".to_string();
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    if let Some(o) = &p.orientation {
                        orient = o.clone();
                    }
                    if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                    } else if let Some(g) = p.grid.as_ref().or(p.grid_anchor.as_ref()) {
                        pos_xy = resolve_point2d(g, &manifest.grids);
                    } else if let Some(fg) = &p.from_grid {
                        pos_xy = resolve_point2d(fg, &manifest.grids);
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }

                let z_bottom = storey_elev + offset_z;
                let total_rise = (to_elev - z_bottom).max(0.2);
                let default_n = ((total_rise / target_riser).round() as usize).max(2);
                let steps = elem.flight_steps.clone().unwrap_or_else(|| {
                    if stair_type == "DOG_LEG" {
                        let n1 = default_n / 2;
                        vec![n1.max(1), (default_n - n1).max(1)]
                    } else {
                        vec![default_n]
                    }
                });
                let total_risers: usize = steps.iter().sum();

                let mut flights = Vec::new();
                let mut landing_polygon = None;

                if stair_type == "DOG_LEG" && steps.len() >= 2 {
                    let n1 = steps[0].max(1);
                    let n2 = steps[1].max(1);
                    let z_mid = elem.landing_elevation.map(|le| z_bottom + le).unwrap_or(z_bottom + total_rise * (n1 as f64 / (n1 + n2) as f64));
                    let r1 = (z_mid - z_bottom) / n1 as f64;
                    let r2 = (z_bottom + total_rise - z_mid) / n2 as f64;
                    let run1 = if n1 > 1 { (n1 - 1) as f64 * tread } else { tread };
                    let run2 = if n2 > 1 { (n2 - 1) as f64 * tread } else { tread };
                    let (bx, by) = (pos_xy[0], pos_xy[1]);

                    let (p1s, p1e, p2s, p2e, lpoly) = match orient.as_str() {
                        "-Y" => (
                            [bx + width * 0.5, by, z_bottom],
                            [bx + width * 0.5, by - run1, z_mid],
                            [bx + width * 1.5, by - run1, z_mid],
                            [bx + width * 1.5, by - run1 + run2, z_bottom + total_rise],
                            vec![
                                [bx, by - run1, z_mid],
                                [bx + 2.0 * width, by - run1, z_mid],
                                [bx + 2.0 * width, by - run1 - landing_depth, z_mid],
                                [bx, by - run1 - landing_depth, z_mid],
                            ],
                        ),
                        "+X" => (
                            [bx, by + width * 0.5, z_bottom],
                            [bx + run1, by + width * 0.5, z_mid],
                            [bx + run1, by + width * 1.5, z_mid],
                            [bx + run1 - run2, by + width * 1.5, z_bottom + total_rise],
                            vec![
                                [bx + run1, by, z_mid],
                                [bx + run1 + landing_depth, by, z_mid],
                                [bx + run1 + landing_depth, by + 2.0 * width, z_mid],
                                [bx + run1, by + 2.0 * width, z_mid],
                            ],
                        ),
                        "-X" => (
                            [bx, by + width * 0.5, z_bottom],
                            [bx - run1, by + width * 0.5, z_mid],
                            [bx - run1, by + width * 1.5, z_mid],
                            [bx - run1 + run2, by + width * 1.5, z_bottom + total_rise],
                            vec![
                                [bx - run1, by, z_mid],
                                [bx - run1 - landing_depth, by, z_mid],
                                [bx - run1 - landing_depth, by + 2.0 * width, z_mid],
                                [bx - run1, by + 2.0 * width, z_mid],
                            ],
                        ),
                        _ => ( // "+Y"
                            [bx + width * 0.5, by, z_bottom],
                            [bx + width * 0.5, by + run1, z_mid],
                            [bx + width * 1.5, by + run1, z_mid],
                            [bx + width * 1.5, by + run1 - run2, z_bottom + total_rise],
                            vec![
                                [bx, by + run1, z_mid],
                                [bx + 2.0 * width, by + run1, z_mid],
                                [bx + 2.0 * width, by + run1 + landing_depth, z_mid],
                                [bx, by + run1 + landing_depth, z_mid],
                            ],
                        ),
                    };
                    flights.push(ResolvedStairFlight {
                        tag: format!("{}-F1", tag),
                        start_point: p1s,
                        end_point: p1e,
                        width,
                        waist_thickness: waist,
                        n_risers: n1,
                        tread,
                        riser: r1,
                    });
                    flights.push(ResolvedStairFlight {
                        tag: format!("{}-F2", tag),
                        start_point: p2s,
                        end_point: p2e,
                        width,
                        waist_thickness: waist,
                        n_risers: n2,
                        tread,
                        riser: r2,
                    });
                    landing_polygon = Some(lpoly);
                } else {
                    let n = total_risers.max(1);
                    let run = if n > 1 { (n - 1) as f64 * tread } else { tread };
                    let r = total_rise / n as f64;
                    let (bx, by) = (pos_xy[0], pos_xy[1]);
                    let (ps, pe) = match orient.as_str() {
                        "-Y" => ([bx + width * 0.5, by, z_bottom], [bx + width * 0.5, by - run, z_bottom + total_rise]),
                        "+X" => ([bx, by + width * 0.5, z_bottom], [bx + run, by + width * 0.5, z_bottom + total_rise]),
                        "-X" => ([bx, by + width * 0.5, z_bottom], [bx - run, by + width * 0.5, z_bottom + total_rise]),
                        _ => ([bx + width * 0.5, by, z_bottom], [bx + width * 0.5, by + run, z_bottom + total_rise]),
                    };
                    flights.push(ResolvedStairFlight {
                        tag: format!("{}-F1", tag),
                        start_point: ps,
                        end_point: pe,
                        width,
                        waist_thickness: waist,
                        n_risers: n,
                        tread,
                        riser: r,
                    });
                }

                let resolved_railing = elem.extra.get("railing").and_then(|rv| {
                    let rh = rv.get("height").and_then(|v| v.as_f64()).unwrap_or(0.90);
                    let rtype = rv.get("type").and_then(|v| v.as_str()).unwrap_or("STEEL_HANDRAIL").to_string();
                    let layout = rv.get("layout").and_then(|v| v.as_str()).unwrap_or("SINGLE").to_string();
                    let side = rv.get("side").and_then(|v| v.as_str()).unwrap_or("INNER");
                    let post_asset = rv.get("post_asset").and_then(|v| v.as_str()).map(|s| s.to_string());
                    let infill_type = rv.get("infill_type").and_then(|v| v.as_str()).map(|s| s.to_string());
                    let post_scale = rv.get("post_scale").and_then(|v| v.as_array()).and_then(|arr| {
                        if arr.len() == 3 {
                            Some([arr[0].as_f64().unwrap_or(1.0), arr[1].as_f64().unwrap_or(1.0), arr[2].as_f64().unwrap_or(1.0)])
                        } else { None }
                    });

                    let mut posts: Vec<([f64; 3], [f64; 3])> = Vec::new();
                    let mut rails: Vec<([f64; 3], [f64; 3])> = Vec::new();
                    let mut flight_top_endpoints: Vec<([f64; 3], [f64; 3])> = Vec::new();
                    let (lat_x, lat_y) = if orient == "+X" || orient == "-X" {
                        (0.0_f64, 1.0_f64)
                    } else {
                        (1.0_f64, 0.0_f64)
                    };

                    for (f_idx, fl) in flights.iter().enumerate() {
                        let n_s = fl.n_risers;
                        if n_s == 0 {
                            continue;
                        }
                        let fdx = fl.end_point[0] - fl.start_point[0];
                        let fdy = fl.end_point[1] - fl.start_point[1];
                        let fhoriz = fdx.hypot(fdy).max(1e-9);
                        let (ux, uy) = (fdx / fhoriz, fdy / fhoriz);
                        let step_center = |s_idx: usize| -> [f64; 3] {
                            let k = s_idx as f64 + 0.5;
                            [
                                fl.start_point[0] + k * fl.tread * ux,
                                fl.start_point[1] + k * fl.tread * uy,
                                fl.start_point[2] + k * fl.riser,
                            ]
                        };

                        let is_return_flight = stair_type == "DOG_LEG" && f_idx == 1;
                        let side_offsets: Vec<f64> = if layout == "DOUBLE" {
                            vec![-fl.width / 2.0 + 0.05, fl.width / 2.0 - 0.05]
                        } else if side == "OUTER" {
                            let sign = if is_return_flight { 1.0 } else { -1.0 };
                            vec![sign * (fl.width / 2.0 - 0.05)]
                        } else {
                            let sign = if is_return_flight { -1.0 } else { 1.0 };
                            vec![sign * (fl.width / 2.0 - 0.05)]
                        };

                        let mut post_indices: Vec<usize> = vec![0];
                        if n_s > 1 {
                            let mut idx = 3usize;
                            while idx < n_s - 1 {
                                post_indices.push(idx);
                                idx += 3;
                            }
                            post_indices.push(n_s - 1);
                        }
                        post_indices.sort_unstable();
                        post_indices.dedup();

                        let first_pos = step_center(0);
                        let last_pos = step_center(n_s - 1);

                        for &lat_off in &side_offsets {
                            for &s_idx in &post_indices {
                                let st_pos = step_center(s_idx);
                                let p_base = [
                                    st_pos[0] + lat_off * lat_x,
                                    st_pos[1] + lat_off * lat_y,
                                    st_pos[2] + fl.riser / 2.0,
                                ];
                                let p_top = [p_base[0], p_base[1], p_base[2] + rh];
                                posts.push((p_base, p_top));
                            }
                            let p1_top = [
                                first_pos[0] + lat_off * lat_x,
                                first_pos[1] + lat_off * lat_y,
                                first_pos[2] + fl.riser / 2.0 + rh,
                            ];
                            let p2_top = [
                                last_pos[0] + lat_off * lat_x,
                                last_pos[1] + lat_off * lat_y,
                                last_pos[2] + fl.riser / 2.0 + rh,
                            ];
                            rails.push((p1_top, p2_top));
                            if side_offsets.len() == 1 {
                                flight_top_endpoints.push((p1_top, p2_top));
                            }
                        }
                    }

                    // Connect Flight 1 top handrail to Flight 2 bottom handrail via a landing corner post
                    if stair_type == "DOG_LEG" && layout != "DOUBLE" && flight_top_endpoints.len() == 2 {
                        let f1_end_top = flight_top_endpoints[0].1;
                        let f2_start_top = flight_top_endpoints[1].0;
                        let dir_y = if orient == "+Y" { 1.0 } else if orient == "-Y" { -1.0 } else { 0.0 };
                        let dir_x = if orient == "+X" { 1.0 } else if orient == "-X" { -1.0 } else { 0.0 };
                        let (p_turn_1, p_turn_2_top, p_turn_2_base) = if dir_y != 0.0 {
                            let land_y = f1_end_top[1] + dir_y * tread;
                            (
                                [f1_end_top[0], land_y, f1_end_top[2]],
                                [f2_start_top[0], land_y, f1_end_top[2]],
                                [f2_start_top[0], land_y, f1_end_top[2] - rh],
                            )
                        } else {
                            let land_x = f1_end_top[0] + dir_x * tread;
                            (
                                [land_x, f1_end_top[1], f1_end_top[2]],
                                [land_x, f2_start_top[1], f1_end_top[2]],
                                [land_x, f2_start_top[1], f1_end_top[2] - rh],
                            )
                        };
                        posts.push((p_turn_2_base, p_turn_2_top));
                        rails.push((f1_end_top, p_turn_1));
                        rails.push((p_turn_1, p_turn_2_top));
                        rails.push((p_turn_2_top, f2_start_top));
                    }

                    Some(ResolvedRailing {
                        tag: format!("{}-Railing", tag),
                        storey: storey_id.to_string(),
                        predefined_type: rtype,
                        height: rh,
                        posts,
                        rails,
                        layout,
                        post_asset,
                        post_scale,
                        infill_type,
                        material: material.clone(),
                    })
                });

                // Approximate stair concrete volume: waist slab + step triangles
                let run_length = (total_risers as f64) * 0.25;
                let slope_length = (run_length * run_length + storey_h * storey_h).sqrt();
                let waist_vol = slope_length * width * waist;
                let steps_vol = (total_risers as f64) * (0.25 * (storey_h / total_risers.max(1) as f64) / 2.0) * width;
                let concrete_vol = waist_vol + steps_vol;

                resolved.stairs.push(ResolvedStair {
                    tag,
                    storey: storey_id.to_string(),
                    stair_type,
                    width,
                    total_risers,
                    waist_thickness: waist,
                    concrete_volume: concrete_vol,
                    material,
                    position: [pos_xy[0], pos_xy[1], z_bottom],
                    height: elem.height.unwrap_or(storey_h),
                    flights,
                    landing_polygon,
                    landing_thickness: waist,
                    railing: resolved_railing,
                });
            }
            "IfcRailing" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let rh = elem.height.unwrap_or(1.00);
                let post_sp = elem.extra.get("post_spacing").and_then(|v| v.as_f64()).unwrap_or(1.50);
                let predefined = elem.predefined_type.clone().unwrap_or_else(|| "HANDRAIL".to_string());
                let post_asset = elem.extra.get("post_asset").and_then(|v| v.as_str()).map(|s| s.to_string());
                let infill_type = elem.extra.get("infill_type").and_then(|v| v.as_str()).map(|s| s.to_string());
                let post_scale = elem.extra.get("post_scale").and_then(|v| v.as_array()).and_then(|arr| {
                    if arr.len() == 3 {
                        Some([arr[0].as_f64().unwrap_or(1.0), arr[1].as_f64().unwrap_or(1.0), arr[2].as_f64().unwrap_or(1.0)])
                    } else { None }
                });

                let mut waypoints: Vec<[f64; 3]> = Vec::new();
                if let Some(p) = &elem.placement {
                    if let Some(path) = &p.path {
                        for pt in path {
                            if let (Some(x), Some(y)) = (pt.get("x").and_then(|v| v.as_f64()), pt.get("y").and_then(|v| v.as_f64())) {
                                let z = pt.get("z").and_then(|v| v.as_f64()).unwrap_or_else(|| storey_elev + pt.get("offset_z").and_then(|v| v.as_f64()).unwrap_or(0.0));
                                waypoints.push([x, y, z]);
                            } else if let Some(g) = pt.get("grid") {
                                let xy = resolve_point2d(g, &manifest.grids);
                                let ox = pt.get("offset_x").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                let oy = pt.get("offset_y").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                let oz = pt.get("offset_z").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                waypoints.push([xy[0] + ox, xy[1] + oy, storey_elev + oz]);
                            }
                        }
                    } else if let (Some(fg), Some(tg)) = (&p.from_grid, &p.to_grid) {
                        let p1 = resolve_point2d(fg, &manifest.grids);
                        let p2 = resolve_point2d(tg, &manifest.grids);
                        let fo = p.from_offset.unwrap_or([0.0, 0.0, 0.0]);
                        let to = p.to_offset.unwrap_or([0.0, 0.0, 0.0]);
                        waypoints.push([p1[0] + fo[0], p1[1] + fo[1], storey_elev + fo[2]]);
                        waypoints.push([p2[0] + to[0], p2[1] + to[1], storey_elev + to[2]]);
                    }
                }

                if waypoints.len() >= 2 {
                    let (posts, rails) = resolve_railing_posts_and_rails(&waypoints, rh, post_sp);
                    resolved.railings.push(ResolvedRailing {
                        tag,
                        storey: storey_id.to_string(),
                        predefined_type: predefined,
                        height: rh,
                        posts,
                        rails,
                        layout: "SINGLE".to_string(),
                        post_asset,
                        post_scale,
                        infill_type,
                        material,
                    });
                }
            }
            "IfcFurniture" | "IfcFurnishingElement" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut rotation_deg = 0.0;
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    rotation_deg = p.effective_rotation_deg();
                    if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                        if let Some(pz) = pos.get(2) {
                            offset_z += *pz;
                        }
                    } else if let Some(g) = &p.grid {
                        pos_xy = resolve_point2d_with_radial_name(g, &manifest.grids, p.radial.as_deref()).0;
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }
                let width = elem.width
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.width))
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.width))
                    .unwrap_or(0.8);
                let depth = elem.depth
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.depth))
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.depth))
                    .unwrap_or(0.8);
                let height = elem.height
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.height))
                    .unwrap_or(0.8);
                resolved.furniture.push(ResolvedFurniture {
                    tag: tag.clone(),
                    class: elem.class.clone(),
                    name: elem.name.clone().unwrap_or(tag),
                    storey: storey_id.to_string(),
                    position: [pos_xy[0], pos_xy[1], storey_elev + offset_z],
                    width,
                    depth,
                    height,
                    rotation_deg,
                    material,
                });
            }
            "IfcFooting" => {
                let storey_id = elem
                    .placement
                    .as_ref()
                    .and_then(|p| p.storey.as_deref().or(p.base_storey.as_deref()))
                    .unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut boundary = Vec::new();
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    if let Some(pts) = &p.boundary_points {
                        boundary = pts.clone();
                    } else if let Some(b) = &p.boundary {
                        boundary = b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect();
                    } else if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                        if let Some(pz) = pos.get(2) {
                            offset_z += *pz;
                        }
                    } else if let Some(g) = &p.grid {
                        pos_xy = resolve_point2d_with_radial_name(g, &manifest.grids, p.radial.as_deref()).0;
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }
                let width = elem.width
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.width))
                    .unwrap_or(1.2);
                let depth = elem.depth
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.depth))
                    .unwrap_or(1.2);
                let thickness = elem.thickness
                    .or(elem.height)
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.thickness))
                    .unwrap_or(0.40);
                let area = if boundary.len() >= 3 {
                    calc_shoelace_area(&boundary)
                } else {
                    width * depth
                };
                let footing_bottom_z = storey_elev + offset_z;
                resolved.footings.push(ResolvedFooting {
                    tag: tag.clone(),
                    storey: storey_id.to_string(),
                    boundary,
                    position: [pos_xy[0], pos_xy[1], footing_bottom_z],
                    width,
                    depth,
                    thickness,
                    area,
                    material: material.clone(),
                });
                if let Some(piles) = &elem.piles {
                    if piles.count > 0 {
                        let p_count = piles.count;
                        let p_len = if piles.length > 0.0 { piles.length } else { 6.0 };
                        let p_dim = piles
                            .profile
                            .as_ref()
                            .and_then(|pr| pr.dimension.or(pr.diameter).or(pr.width))
                            .unwrap_or(0.15);
                        let p_mat = piles.material.clone().unwrap_or(material);
                        let spacing = piles.spacing.unwrap_or_else(|| (p_dim * 3.0).max(0.50));
                        let half_s = spacing * 0.5;
                        let mut offsets: Vec<[f64; 2]> = Vec::with_capacity(p_count);
                        match p_count {
                            1 => offsets.push([0.0, 0.0]),
                            2 => {
                                offsets.push([0.0, -half_s]);
                                offsets.push([0.0, half_s]);
                            }
                            3 => {
                                let r = spacing / 3.0_f64.sqrt();
                                offsets.push([0.0, r]);
                                offsets.push([-half_s, -r * 0.5]);
                                offsets.push([half_s, -r * 0.5]);
                            }
                            4 => {
                                offsets.push([-half_s, -half_s]);
                                offsets.push([half_s, -half_s]);
                                offsets.push([-half_s, half_s]);
                                offsets.push([half_s, half_s]);
                            }
                            5 => {
                                offsets.push([-half_s, -half_s]);
                                offsets.push([half_s, -half_s]);
                                offsets.push([-half_s, half_s]);
                                offsets.push([half_s, half_s]);
                                offsets.push([0.0, 0.0]);
                            }
                            6 => {
                                offsets.push([-half_s, -spacing]);
                                offsets.push([-half_s, 0.0]);
                                offsets.push([-half_s, spacing]);
                                offsets.push([half_s, -spacing]);
                                offsets.push([half_s, 0.0]);
                                offsets.push([half_s, spacing]);
                            }
                            _ => {
                                let radius = spacing * 0.75;
                                for i in 0..p_count {
                                    let angle = 2.0 * std::f64::consts::PI * (i as f64) / (p_count as f64);
                                    offsets.push([radius * angle.cos(), radius * angle.sin()]);
                                }
                            }
                        }
                        let pile_base_z = footing_bottom_z - p_len;
                        for (idx, [ox, oy]) in offsets.into_iter().enumerate() {
                            let p_tag = format!("{}-P{}", tag, idx + 1);
                            resolved.proxies.push(ResolvedProxy {
                                tag: p_tag.clone(),
                                name: p_tag,
                                class: "IfcPile".to_string(),
                                storey: storey_id.to_string(),
                                boundary: Vec::new(),
                                position: [pos_xy[0] + ox, pos_xy[1] + oy, pile_base_z],
                                width: p_dim,
                                depth: p_dim,
                                height: p_len,
                                elevation: pile_base_z,
                                thickness: p_dim,
                                material: p_mat.clone(),
                                predefined_type: Some("DRIVEN".to_string()),
                                fixture_type: None,
                                fixture_name_th: None,
                                rotation_deg: 0.0,
                                parts: Vec::new(),
                                direction: None,
                            });
                        }
                    }
                }
            }
            "IfcCovering" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut boundary = Vec::new();
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    if let Some(pts) = &p.boundary_points {
                        boundary = pts.clone();
                    } else if let Some(b) = &p.boundary {
                        boundary = b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect();
                    } else if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                    } else if let Some(g) = &p.grid {
                        pos_xy = resolve_point2d_with_radial_name(g, &manifest.grids, p.radial.as_deref()).0;
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }
                let thickness = elem.thickness.unwrap_or(0.02);
                let width = elem.width.unwrap_or(1.0);
                let depth = elem.depth.unwrap_or(1.0);
                let area = if boundary.len() >= 3 {
                    calc_shoelace_area(&boundary)
                } else {
                    width * depth
                };
                resolved.coverings.push(ResolvedCovering {
                    tag,
                    storey: storey_id.to_string(),
                    boundary,
                    position: [pos_xy[0], pos_xy[1], storey_elev + offset_z],
                    width,
                    depth,
                    elevation: storey_elev + offset_z,
                    thickness,
                    area,
                    material,
                });
            }
            "IfcDoor" | "IfcWindow" => {
                let host_wall = elem
                    .host_wall
                    .clone()
                    .or_else(|| elem.placement.as_ref().and_then(|p| p.host_wall.clone()));
                let mut storey_id = elem
                    .placement
                    .as_ref()
                    .and_then(|p| p.storey.as_deref())
                    .unwrap_or("L1")
                    .to_string();
                let w = elem.overall_width
                    .or(elem.width)
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.width))
                    .unwrap_or(0.9);
                let h = elem.overall_height
                    .or(elem.height)
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.height))
                    .unwrap_or(if elem.class == "IfcWindow" { 1.2 } else { 2.0 });
                let sill = elem.sill_height.unwrap_or(if elem.class == "IfcWindow" { 0.9 } else { 0.0 });
                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut rot_deg = elem.placement.as_ref().map(|p| p.rotation_deg).unwrap_or(0.0);
                let mut wall_thickness = elem.thickness.unwrap_or(0.15);
                let mut has_explicit_xy = false;
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                        has_explicit_xy = true;
                    } else if let Some(g) = &p.grid {
                        pos_xy = resolve_point2d_with_radial_name(g, &manifest.grids, p.radial.as_deref()).0;
                        has_explicit_xy = true;
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }
                if !has_explicit_xy {
                    if let Some(hw_tag) = host_wall.as_deref() {
                        if let Some(hw) = resolved.walls.iter().find(|wl| wl.tag == hw_tag) {
                            storey_id = hw.storey.clone();
                            wall_thickness = elem.thickness.unwrap_or(hw.thickness);
                            let dx = hw.end[0] - hw.start[0];
                            let dy = hw.end[1] - hw.start[1];
                            let len = (dx * dx + dy * dy).sqrt().max(1e-9);
                            let off = elem
                                .offset_distance
                                .or_else(|| elem.placement.as_ref().and_then(|p| p.offset_distance))
                                .unwrap_or(len * 0.5);
                            pos_xy = [hw.start[0] + (dx / len) * off, hw.start[1] + (dy / len) * off];
                            if rot_deg.abs() <= 1e-9 {
                                rot_deg = dy.atan2(dx).to_degrees();
                            }
                        }
                    }
                }
                let storey_elev = storey_map.get(storey_id.as_str()).map(|s| s.elevation).unwrap_or(0.0);

                resolved.openings.push(ResolvedOpening {
                    tag,
                    class: elem.class.clone(),
                    storey: storey_id,
                    host_wall,
                    width: w,
                    height: h,
                    sill_height: sill,
                    area: w * h,
                    position: [pos_xy[0], pos_xy[1], storey_elev + offset_z + sill],
                    thickness: wall_thickness,
                    rotation_deg: rot_deg,
                    frame_width: elem.frame_width.unwrap_or(0.05),
                    operation_type: elem.operation_type.clone(),
                });
            }
            "IfcPipeSegment" | "IfcDuctSegment" | "IfcCableCarrierSegment" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let mut waypoints: Vec<[f64; 3]> = Vec::new();
                let mut slope = 0.0;
                if let Some(p) = &elem.placement {
                    slope = p.slope.unwrap_or(0.0);
                    if let Some(path) = &p.path {
                        if path.len() >= 2 {
                            for pt in path {
                                if let (Some(x), Some(y)) = (pt.get("x").and_then(|v| v.as_f64()), pt.get("y").and_then(|v| v.as_f64())) {
                                    let z = pt.get("z").and_then(|v| v.as_f64()).unwrap_or_else(|| {
                                        storey_elev + pt.get("offset_z").and_then(|v| v.as_f64()).unwrap_or(0.0)
                                    });
                                    waypoints.push([x, y, z]);
                                } else if let Some(g) = pt.get("grid") {
                                    let xy = resolve_point2d(g, &manifest.grids);
                                    let ox = pt.get("offset_x").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                    let oy = pt.get("offset_y").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                    let oz = pt.get("offset_z").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                    waypoints.push([xy[0] + ox, xy[1] + oy, storey_elev + oz]);
                                } else {
                                    let oz = pt.get("offset_z").and_then(|v| v.as_f64()).unwrap_or(0.0);
                                    waypoints.push([0.0, 0.0, storey_elev + oz]);
                                }
                            }
                        }
                    }
                    if waypoints.is_empty() {
                        let p1_xy = if let Some(fp) = &p.from_pos {
                            [fp.first().copied().unwrap_or(0.0), fp.get(1).copied().unwrap_or(0.0)]
                        } else if let Some(fg) = &p.from_grid {
                            resolve_point2d(fg, &manifest.grids)
                        } else {
                            [0.0, 0.0]
                        };
                        let p2_xy = if let Some(tp) = &p.to_pos {
                            [tp.first().copied().unwrap_or(0.0), tp.get(1).copied().unwrap_or(0.0)]
                        } else if let Some(tg) = &p.to_grid {
                            resolve_point2d(tg, &manifest.grids)
                        } else {
                            p1_xy
                        };
                        let z1_pos = p.from_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(0.0);
                        let z2_pos = p.to_pos.as_ref().and_then(|v| v.get(2).copied()).unwrap_or(z1_pos);
                        let fo = p.from_offset.unwrap_or([0.0, 0.0, 0.0]);
                        let to = p.to_offset.unwrap_or([0.0, 0.0, 0.0]);
                        let p1 = [p1_xy[0] + fo[0], p1_xy[1] + fo[1], storey_elev + z1_pos + fo[2]];
                        let mut p2 = [p2_xy[0] + to[0], p2_xy[1] + to[1], storey_elev + z2_pos + to[2]];
                        if slope != 0.0 {
                            let dist_xy = (p2[0] - p1[0]).hypot(p2[1] - p1[1]);
                            p2[2] -= dist_xy * slope;
                        }
                        let routing = p.routing.as_deref().unwrap_or("DIRECT");
                        if !routing.eq_ignore_ascii_case("DIRECT") {
                            waypoints = generate_orthogonal_waypoints(p1, p2, routing);
                        } else {
                            waypoints = vec![p1, p2];
                        }
                    }
                } else {
                    waypoints = vec![[0.0, 0.0, storey_elev], [0.0, 0.0, storey_elev]];
                }
                let total_length: f64 = waypoints
                    .windows(2)
                    .map(|w| {
                        let dx = w[1][0] - w[0][0];
                        let dy = w[1][1] - w[0][1];
                        let dz = w[1][2] - w[0][2];
                        (dx * dx + dy * dy + dz * dz).sqrt()
                    })
                    .sum();
                let is_duct = elem.class == "IfcDuctSegment";
                let is_cable = elem.class == "IfcCableCarrierSegment";
                let is_rect_mep = is_duct || is_cable;
                let sys_type = elem
                    .system_type
                    .clone()
                    .unwrap_or_else(|| {
                        if is_duct {
                            "EXHAUST_AIR"
                        } else if is_cable {
                            "ELECTRICAL"
                        } else {
                            "COLD_WATER"
                        }
                        .to_string()
                    });
                let diam = elem
                    .nominal_diameter
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.diameter))
                    .unwrap_or(if is_rect_mep { 0.0 } else { 0.05 });
                let duct_w = if is_rect_mep {
                    elem.width
                        .or_else(|| elem.dimensions.as_ref().and_then(|d| d.width))
                        .or_else(|| elem.profile.as_ref().and_then(|pr| pr.width))
                } else {
                    None
                };
                let duct_h = if is_rect_mep {
                    elem.height
                        .or_else(|| elem.dimensions.as_ref().and_then(|d| d.height))
                        .or_else(|| elem.profile.as_ref().and_then(|pr| pr.depth))
                } else {
                    None
                };
                let color = mep_pipe_color(&sys_type).to_string();
                let start_point = *waypoints.first().unwrap_or(&[0.0, 0.0, storey_elev]);
                let end_point = *waypoints.last().unwrap_or(&[0.0, 0.0, storey_elev]);
                resolved.pipes.push(ResolvedPipeSegment {
                    tag,
                    class: elem.class.clone(),
                    storey: storey_id.to_string(),
                    system_type: sys_type,
                    nominal_diameter: diam,
                    width: duct_w,
                    height: duct_h,
                    length: total_length,
                    slope,
                    start_point,
                    end_point,
                    waypoints,
                    color,
                    material,
                });
            }
            _ => {
                // Generic fallback for IfcGeographicElement, IfcBuildingElementProxy,
                // MEP (IfcElectricDistributionBoard, IfcWasteTerminal, IfcAirTerminal, etc.),
                // Civil/Infrastructure (IFC4.3), Structural Member/Plate/Ramp/Railing, Custom, etc.
                let storey_id = elem
                    .placement
                    .as_ref()
                    .and_then(|p| p.storey.as_deref().or(p.base_storey.as_deref()))
                    .unwrap_or("L1");
                let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                let mut pos_xy = [0.0, 0.0];
                let mut offset_z = 0.0;
                let mut boundary = Vec::new();
                let mut span_len: Option<f64> = None;
                let mut auto_rot_deg: Option<f64> = None;
                if let Some(p) = &elem.placement {
                    offset_z = p.offset_z;
                    if let Some(pts) = &p.boundary_points {
                        boundary = pts.clone();
                    } else if let Some(b) = &p.boundary {
                        boundary = b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect();
                    } else if let Some(pts) = &p.points {
                        if pts.len() >= 2 {
                            let get_xy = |v: &serde_json::Value| -> [f64; 2] {
                                if let (Some(x), Some(y)) = (
                                    v.get("x").and_then(|n| n.as_f64()),
                                    v.get("y").and_then(|n| n.as_f64()),
                                ) {
                                    [x, y]
                                } else if let Some(arr) = v.as_array() {
                                    [
                                        arr.first().and_then(|n| n.as_f64()).unwrap_or(0.0),
                                        arr.get(1).and_then(|n| n.as_f64()).unwrap_or(0.0),
                                    ]
                                } else {
                                    [0.0, 0.0]
                                }
                            };
                            let p1 = get_xy(&pts[0]);
                            let p2 = get_xy(&pts[pts.len() - 1]);
                            pos_xy = [(p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5];
                            let dx = p2[0] - p1[0];
                            let dy = p2[1] - p1[1];
                            let dist = (dx * dx + dy * dy).sqrt();
                            if dist > 1e-6 {
                                span_len = Some(dist);
                                auto_rot_deg = Some(dy.atan2(dx).to_degrees());
                            }
                        }
                    } else if let (Some(fg), Some(tg)) = (&p.from_grid, &p.to_grid) {
                        let p1 = resolve_point2d(fg, &manifest.grids);
                        let p2 = resolve_point2d(tg, &manifest.grids);
                        pos_xy = [(p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5];
                        let dx = p2[0] - p1[0];
                        let dy = p2[1] - p1[1];
                        let dist = (dx * dx + dy * dy).sqrt();
                        span_len = Some(dist);
                        if dist > 1e-6 {
                            auto_rot_deg = Some(dy.atan2(dx).to_degrees());
                        }
                    } else if let (Some(fp), Some(tp)) = (&p.from_pos, &p.to_pos) {
                        let p1 = [fp.first().copied().unwrap_or(0.0), fp.get(1).copied().unwrap_or(0.0)];
                        let p2 = [tp.first().copied().unwrap_or(0.0), tp.get(1).copied().unwrap_or(0.0)];
                        pos_xy = [(p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5];
                        let dx = p2[0] - p1[0];
                        let dy = p2[1] - p1[1];
                        let dist = (dx * dx + dy * dy).sqrt();
                        span_len = Some(dist);
                        if dist > 1e-6 {
                            auto_rot_deg = Some(dy.atan2(dx).to_degrees());
                        }
                    } else if let Some(pos) = &p.position {
                        pos_xy = [pos.first().copied().unwrap_or(0.0), pos.get(1).copied().unwrap_or(0.0)];
                        if let Some(pz) = pos.get(2) {
                            offset_z += *pz;
                        }
                    } else if let Some(g) = &p.grid {
                        pos_xy = resolve_point2d_with_radial_name(g, &manifest.grids, p.radial.as_deref()).0;
                    }
                    pos_xy[0] += p.offset_x;
                    pos_xy[1] += p.offset_y;
                }
                let thickness = elem.thickness
                    .or_else(|| elem.extra.get("pavement_surface_thickness").and_then(|v| v.as_f64()))
                    .unwrap_or(0.20);
                let width = span_len
                    .or(elem.width)
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.width))
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.width))
                    .unwrap_or(1.0);
                let depth = elem.depth
                    .or_else(|| elem.extra.get("road_width").and_then(|v| v.as_f64()))
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.depth))
                    .or_else(|| elem.profile.as_ref().and_then(|pr| pr.depth))
                    .or_else(|| if span_len.is_none() { elem.extra.get("length").and_then(|v| v.as_f64()) } else { None })
                    .unwrap_or(1.0);
                let height = elem.height
                    .or_else(|| elem.dimensions.as_ref().and_then(|d| d.height))
                    .unwrap_or(thickness);
                let fixture_type = elem
                    .fixture_type
                    .clone()
                    .or_else(|| elem.terminal_type.clone())
                    .or_else(|| elem.extra.get("board_type").and_then(|v| v.as_str()).map(|s| s.to_string()));
                let explicit_rot = elem.placement.as_ref().map(|p| p.effective_rotation_deg()).unwrap_or(0.0);
                let rotation_deg = if explicit_rot.abs() > 1e-12 {
                    explicit_rot
                } else {
                    auto_rot_deg.unwrap_or(0.0)
                };

                // Civil IFC4.3 multi-part expansion for 1:1 HTML/IFC mesh parity
                let parts = match elem.class.as_str() {
                    "IfcBridge" => {
                        let span = span_len
                            .filter(|&s| s > 1e-4)
                            .or_else(|| elem.extra.get("span_length").and_then(|v| v.as_f64()))
                            .unwrap_or(10.0);
                        let deck_w = elem.extra.get("deck_width").and_then(|v| v.as_f64()).or(elem.depth).unwrap_or(8.0);
                        let deck_t = elem.extra.get("deck_thickness").and_then(|v| v.as_f64()).or(elem.thickness).unwrap_or(0.60);
                        let pier_cnt = elem.extra.get("pier_count").and_then(|v| v.as_u64()).unwrap_or(2).max(1) as usize;
                        let pier_h = elem.extra.get("pier_height").and_then(|v| v.as_f64()).unwrap_or(5.0);
                        let pier_dia = elem.extra.get("pier_diameter").and_then(|v| v.as_f64()).unwrap_or(1.0);
                        let pier_w = elem.extra.get("pier_width").and_then(|v| v.as_f64()).unwrap_or(pier_dia);
                        let pier_d = elem.extra.get("pier_depth").and_then(|v| v.as_f64()).unwrap_or(pier_dia);
                        let mut p = Vec::with_capacity(1 + pier_cnt);
                        p.push(([0.0, 0.0, -deck_t * 0.5], span, deck_w, deck_t));
                        for i in 0..pier_cnt {
                            let frac = if pier_cnt == 1 { 0.5 } else { i as f64 / (pier_cnt - 1) as f64 };
                            let px = (frac - 0.5) * span;
                            let pz = -deck_t * 0.5 - pier_h;
                            p.push(([px, 0.0, pz], pier_w, pier_d, pier_h));
                        }
                        p
                    }
                    "IfcRetainingWall" => {
                        let wall_len = span_len
                            .filter(|&s| s > 1e-4)
                            .or_else(|| elem.extra.get("length").and_then(|v| v.as_f64()))
                            .unwrap_or(5.0);
                        let stem_h = elem.extra.get("stem_height").and_then(|v| v.as_f64()).unwrap_or(3.0);
                        let stem_t = elem.extra.get("stem_thickness").and_then(|v| v.as_f64()).unwrap_or(0.40);
                        let footing_w = elem.extra.get("footing_base_width").and_then(|v| v.as_f64()).unwrap_or(2.0);
                        let footing_t = elem.extra.get("footing_thickness").and_then(|v| v.as_f64()).unwrap_or(0.40);
                        vec![
                            ([0.0, 0.0, 0.0], wall_len, footing_w, footing_t),
                            ([0.0, 0.0, footing_t], wall_len, stem_t, stem_h),
                        ]
                    }
                    "IfcTrackElement" => {
                        let track_len = span_len
                            .filter(|&s| s > 1e-4)
                            .or_else(|| elem.extra.get("length").and_then(|v| v.as_f64()))
                            .unwrap_or(10.0);
                        let gauge = elem.extra.get("gauge").and_then(|v| v.as_f64()).unwrap_or(1.435);
                        let spacing = elem.extra.get("sleeper_spacing").and_then(|v| v.as_f64()).filter(|&s| s > 0.0).unwrap_or(0.60);
                        let sleeper_len = elem.extra.get("sleeper_length").and_then(|v| v.as_f64()).unwrap_or(2.50);
                        let sleeper_w = elem.extra.get("sleeper_width").and_then(|v| v.as_f64()).unwrap_or(0.25);
                        let sleeper_h = elem.extra.get("sleeper_height").and_then(|v| v.as_f64()).unwrap_or(0.20);
                        let half_g = gauge * 0.5;
                        let n_sleepers = (track_len / spacing).round().max(1.0) as usize;
                        let mut p = Vec::with_capacity(2 + n_sleepers);
                        p.push(([0.0, -half_g, 0.0], track_len, 0.07, 0.172));
                        p.push(([0.0, half_g, 0.0], track_len, 0.07, 0.172));
                        for k in 0..n_sleepers {
                            let sx = (k as f64 / n_sleepers as f64 - 0.5) * track_len;
                            p.push(([sx, 0.0, -sleeper_h], sleeper_w, sleeper_len, sleeper_h));
                        }
                        p
                    }
                    _ => Vec::new(),
                };

                resolved.proxies.push(ResolvedProxy {
                    tag: tag.clone(),
                    name: elem.name.clone().unwrap_or(tag),
                    class: elem.class.clone(),
                    storey: storey_id.to_string(),
                    boundary,
                    position: [pos_xy[0], pos_xy[1], storey_elev + offset_z],
                    width,
                    depth,
                    height,
                    elevation: storey_elev + offset_z,
                    thickness,
                    material,
                    predefined_type: elem.predefined_type.clone(),
                    fixture_type,
                    fixture_name_th: elem.fixture_name_th.clone(),
                    rotation_deg,
                    parts,
                    direction: None,
                });
            }
        }
    }

    apply_wall_roof_clipping(&mut resolved, &wall_clips);
    deduplicate_stair_railing_posts(&mut resolved);
    detect_penetration_sleeves(&mut resolved);

    resolved
}

fn detect_penetration_sleeves(resolved: &mut ResolvedManifest) {
    let clearance_offset = 0.025;
    let mut sleeves: Vec<ResolvedProxy> = Vec::new();

    for pipe in &resolved.pipes {
        if pipe.class != "IfcPipeSegment" || pipe.waypoints.len() < 2 {
            continue;
        }
        let d_pipe = if pipe.nominal_diameter > 0.0 {
            pipe.nominal_diameter
        } else {
            0.100
        };
        let d_sleeve = d_pipe + 2.0 * clearance_offset;

        for w in pipe.waypoints.windows(2) {
            let p1 = w[0];
            let p2 = w[1];
            let seg_dx = p2[0] - p1[0];
            let seg_dy = p2[1] - p1[1];
            let seg_dz = p2[2] - p1[2];
            let seg_len = (seg_dx * seg_dx + seg_dy * seg_dy + seg_dz * seg_dz).sqrt();
            let seg_dir = if seg_len > 1e-6 {
                Some([seg_dx / seg_len, seg_dy / seg_len, seg_dz / seg_len])
            } else {
                None
            };

            // 1. Slab intersections
            for slab in &resolved.slabs {
                if slab.boundary.len() < 3 {
                    continue;
                }
                let thickness = if slab.thickness > 0.0 { slab.thickness } else { 0.15 };
                let mid_z = slab.elevation - thickness * 0.5;
                let z1 = p1[2];
                let z2 = p2[2];
                if ((z1 <= mid_z && mid_z <= z2) || (z2 <= mid_z && mid_z <= z1)) && (z2 - z1).abs() >= 1e-6 {
                    let t = (mid_z - z1) / (z2 - z1);
                    let ix = p1[0] + t * (p2[0] - p1[0]);
                    let iy = p1[1] + t * (p2[1] - p1[1]);
                    if point_in_poly2d_tol(ix, iy, &slab.boundary, 1e-6) {
                        let s_tag = format!("SLEEVE-{}-{}", pipe.tag, slab.tag);
                        sleeves.push(ResolvedProxy {
                            tag: s_tag.clone(),
                            name: s_tag,
                            class: "IfcBuildingElementProxy".to_string(),
                            storey: pipe.storey.clone(),
                            boundary: Vec::new(),
                            position: [ix, iy, mid_z - thickness * 0.5],
                            width: d_sleeve,
                            depth: d_sleeve,
                            height: thickness,
                            elevation: mid_z - thickness * 0.5,
                            thickness: d_sleeve,
                            material: "MAT_STEEL_SLEEVE".to_string(),
                            predefined_type: Some("PROT_SLEEVE".to_string()),
                            fixture_type: None,
                            fixture_name_th: None,
                            rotation_deg: 0.0,
                            parts: Vec::new(),
                            direction: seg_dir,
                        });
                    }
                }
            }

            // 2. Wall intersections
            for wall in &resolved.walls {
                let thickness = if wall.thickness > 0.0 { wall.thickness } else { 0.15 };
                let height = if wall.height > 0.0 { wall.height } else { 3.0 };
                let xmin = wall.start[0].min(wall.end[0]) - thickness;
                let xmax = wall.start[0].max(wall.end[0]) + thickness;
                let ymin = wall.start[1].min(wall.end[1]) - thickness;
                let ymax = wall.start[1].max(wall.end[1]) + thickness;
                let zmin = wall.start[2];
                let zmax = wall.start[2] + height;

                if p1[0].min(p2[0]) <= xmax
                    && p1[0].max(p2[0]) >= xmin
                    && p1[1].min(p2[1]) <= ymax
                    && p1[1].max(p2[1]) >= ymin
                    && p1[2].min(p2[2]) <= zmax
                    && p1[2].max(p2[2]) >= zmin
                {
                    let ix = ((p1[0] + p2[0]) * 0.5).clamp(xmin, xmax);
                    let iy = ((p1[1] + p2[1]) * 0.5).clamp(ymin, ymax);
                    let iz = ((p1[2] + p2[2]) * 0.5).clamp(zmin, zmax);
                    let s_tag = format!("SLEEVE-{}-{}", pipe.tag, wall.tag);
                    sleeves.push(ResolvedProxy {
                        tag: s_tag.clone(),
                        name: s_tag,
                        class: "IfcBuildingElementProxy".to_string(),
                        storey: pipe.storey.clone(),
                        boundary: Vec::new(),
                        position: [ix, iy, iz - thickness * 0.5],
                        width: d_sleeve,
                        depth: d_sleeve,
                        height: thickness,
                        elevation: iz - thickness * 0.5,
                        thickness: d_sleeve,
                        material: "MAT_STEEL_SLEEVE".to_string(),
                        predefined_type: Some("PROT_SLEEVE".to_string()),
                        fixture_type: None,
                        fixture_name_th: None,
                        rotation_deg: 0.0,
                        parts: Vec::new(),
                        direction: seg_dir,
                    });
                }
            }

            // 3. Beam intersections
            for beam in &resolved.beams {
                let width = if beam.width > 0.0 { beam.width } else { 0.20 };
                let depth = if beam.depth > 0.0 { beam.depth } else { 0.40 };
                let xmin = beam.start[0].min(beam.end[0]) - width * 0.5;
                let xmax = beam.start[0].max(beam.end[0]) + width * 0.5;
                let ymin = beam.start[1].min(beam.end[1]) - width * 0.5;
                let ymax = beam.start[1].max(beam.end[1]) + width * 0.5;
                let zmin = beam.start[2] - depth;
                let zmax = beam.start[2];

                if p1[0].min(p2[0]) <= xmax
                    && p1[0].max(p2[0]) >= xmin
                    && p1[1].min(p2[1]) <= ymax
                    && p1[1].max(p2[1]) >= ymin
                    && p1[2].min(p2[2]) <= zmax
                    && p1[2].max(p2[2]) >= zmin
                {
                    let ix = ((p1[0] + p2[0]) * 0.5).clamp(xmin, xmax);
                    let iy = ((p1[1] + p2[1]) * 0.5).clamp(ymin, ymax);
                    let iz = ((p1[2] + p2[2]) * 0.5).clamp(zmin, zmax);
                    let s_tag = format!("SLEEVE-{}-{}", pipe.tag, beam.tag);
                    sleeves.push(ResolvedProxy {
                        tag: s_tag.clone(),
                        name: s_tag,
                        class: "IfcBuildingElementProxy".to_string(),
                        storey: pipe.storey.clone(),
                        boundary: Vec::new(),
                        position: [ix, iy, iz - width * 0.5],
                        width: d_sleeve,
                        depth: d_sleeve,
                        height: width,
                        elevation: iz - width * 0.5,
                        thickness: d_sleeve,
                        material: "MAT_STEEL_SLEEVE".to_string(),
                        predefined_type: Some("PROT_SLEEVE".to_string()),
                        fixture_type: None,
                        fixture_name_th: None,
                        rotation_deg: 0.0,
                        parts: Vec::new(),
                        direction: seg_dir,
                    });
                }
            }
        }
    }

    resolved.proxies.extend(sleeves);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::step_writer::compile_to_native_ifc4;

    #[test]
    fn test_radial_grid_resolution_and_offsets() {
        let yaml = r#"
project:
  name: "Radial Dome Test"
spatial_structure:
  storeys:
    - id: L1
      name: Ground
      elevation: 0.0
      height: 4.0
grids:
  axes_x:
    "1": 0.0
    "2": 6.0
  axes_y:
    "A": 0.0
    "B": 5.0
  radial:
    origin: [10.0, 20.0]
    axes_r:
      R1: 5.0
      R2: 10.0
    axes_theta:
      T1: 0.0
      T2: 90.0
      T3: 180.0
  radial_grids:
    annex:
      origin: [50.0, 0.0]
      axes_r:
        R1: 4.0
      axes_theta:
        T1: 90.0
elements:
  - class: IfcColumn
    tag: C-CART
    placement:
      grid: ["2", "B"]
      storey: L1
  - class: IfcColumn
    tag: C-RAD-OBJ
    placement:
      grid: { r: "R1 + 1.0", theta: "T2" }
      storey: L1
  - class: IfcColumn
    tag: C-RAD-ARR
    placement:
      grid: ["R2", "T1"]
      storey: L1
  - class: IfcColumn
    tag: C-RAD-NAMED
    placement:
      grid: { radial: "annex", r: "R1", theta: "T1" }
      storey: L1
  - class: IfcWall
    tag: W-SPOKE
    placement:
      from_grid: { r: "R1", theta: "T1" }
      to_grid: { r: "R2", theta: "T2" }
      storey: L1
"#;

        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);

        assert_eq!(resolved.columns.len(), 4);

        // 1. Cartesian column still works identically
        let c_cart = &resolved.columns[0];
        assert!((c_cart.x - 6.0).abs() < 1e-6);
        assert!((c_cart.y - 5.0).abs() < 1e-6);
        assert!((c_cart.rotation_deg - 0.0).abs() < 1e-6);

        // 2. Radial object syntax with offset: origin (10,20), r=6.0, theta=90deg -> (10, 26)
        let c_rad_obj = &resolved.columns[1];
        assert!((c_rad_obj.x - 10.0).abs() < 1e-6);
        assert!((c_rad_obj.y - 26.0).abs() < 1e-6);
        assert!((c_rad_obj.rotation_deg - 90.0).abs() < 1e-6);

        // 3. Radial array shorthand: origin (10,20), r=10.0, theta=0deg -> (20, 20)
        let c_rad_arr = &resolved.columns[2];
        assert!((c_rad_arr.x - 20.0).abs() < 1e-6);
        assert!((c_rad_arr.y - 20.0).abs() < 1e-6);
        assert!((c_rad_arr.rotation_deg - 0.0).abs() < 1e-6);

        // 4. Named radial grid "annex": origin (50,0), r=4.0, theta=90deg -> (50, 4)
        let c_named = &resolved.columns[3];
        assert!((c_named.x - 50.0).abs() < 1e-6);
        assert!((c_named.y - 4.0).abs() < 1e-6);
        assert!((c_named.rotation_deg - 90.0).abs() < 1e-6);

        // 5. Wall from (15, 20) to (10, 30) -> length = sqrt(25 + 100) = sqrt(125)
        assert_eq!(resolved.walls.len(), 1);
        let wall = &resolved.walls[0];
        assert!((wall.start[0] - 15.0).abs() < 1e-6);
        assert!((wall.start[1] - 20.0).abs() < 1e-6);
        assert!((wall.end[0] - 10.0).abs() < 1e-6);
        assert!((wall.end[1] - 30.0).abs() < 1e-6);
        assert!((wall.length - 125.0_f64.sqrt()).abs() < 1e-6);

        // 6. IFC4 STEP export emits IFCGRID (.RADIAL.) and IFCCIRCLE
        let ifc = compile_to_native_ifc4(&resolved);
        assert!(ifc.contains("IFCGRID("));
        assert!(ifc.contains(".RADIAL."));
        assert!(ifc.contains("IFCCIRCLE("));
        assert!(ifc.contains("IFCGRIDAXIS('R1'"));
        assert!(ifc.contains("IFCGRIDAXIS('T2'"));
    }

    #[test]
    fn test_repeat_storeys_and_reusable_components() {
        let yaml = r#"
project:
  name: "20-Storey Tower Test"
spatial_structure:
  storeys:
    - { id: L1, name: Lobby, elevation: 0.0, height: 4.5 }
    - { id: L2, name: Typical Base, elevation: 4.5, height: 3.2 }
grids:
  axes_x: { "1": 0.0, "2": 6.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
components:
  std_bath:
    elements:
      - class: IfcWall
        tag: W-B1
        thickness: 0.10
        placement:
          from_grid: [0.0, 0.0]
          to_grid: [2.5, 0.0]
      - class: IfcSpace
        tag: SP-B1
        name: Bathroom
        height: 2.6
        placement:
          boundary_points: [[0.0, 0.0], [2.5, 0.0], [2.5, 2.0], [0.0, 2.0]]
repeat_storeys:
  - template_storey: L2
    prefix: L
    from: 3
    to: 6
    height: 3.2
elements:
  - class: IfcColumn
    tag: C1
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcColumn
    tag: C1
    placement: { grid: ["1", "A"], storey: L2 }
  - class: ComponentInstance
    tag: BATH-A
    component: std_bath
    placement:
      grid: ["2", "A"]
      storey: L2
      rotation_deg: 90.0
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);

        // Storeys: L1, L2, L3, L4, L5, L6 = 6 storeys
        assert_eq!(resolved.storeys.len(), 6);
        let l6 = resolved.storeys.iter().find(|s| s.id == "L6").unwrap();
        assert!((l6.elevation - (4.5 + 4.0 * 3.2)).abs() < 1e-6);

        // Columns: 1 on L1 + 1 on L2 + 4 repeated (L3..L6) = 6
        assert_eq!(resolved.columns.len(), 6);
        assert!(resolved.columns.iter().any(|c| c.tag == "C1_L6" && c.storey == "L6"));

        // Component walls & spaces: 1 on L2 + 4 repeated (L3..L6) = 5 each
        assert_eq!(resolved.walls.len(), 5);
        assert_eq!(resolved.spaces.len(), 5);
        // Rotated 90 deg at origin (6, 0): local (2.5, 0) -> (6, 2.5)
        let w_l2 = resolved.walls.iter().find(|w| w.tag == "BATH-A_W-B1").unwrap();
        assert!((w_l2.start[0] - 6.0).abs() < 1e-6);
        assert!((w_l2.start[1] - 0.0).abs() < 1e-6);
        assert!((w_l2.end[0] - 6.0).abs() < 1e-6);
        assert!((w_l2.end[1] - 2.5).abs() < 1e-6);
        assert!(resolved.spaces.iter().any(|s| s.tag == "BATH-A_SP-B1_L5" && (s.area - 5.0).abs() < 1e-6));
    }

    #[test]
    fn test_sub_grids_and_offset_arithmetic() {
        let yaml = r#"
project:
  id: P-SUB
  name: "SubGrid Test"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.2 }
grids:
  axes_x: { "1": 0.0, "2": 3.0 }
  axes_y: { "B": 5.5, "A": 10.5 }
  sub_grids:
    axes_x: { "1A": "1 + 1.50", "1B": 0.75 }
    axes_y: { "B1": "B + 2.20", "A1": "A + 1.00" }
elements:
  - class: IfcColumn
    tag: C-SUB
    placement: { grid: ["1A", "B1"], storey: L1 }
  - class: IfcColumn
    tag: C-SUB-OFFSET
    placement: { grid: ["1B", "A1 - 0.50"], storey: L1 }
  - class: IfcColumn
    tag: C-INLINE-OFFSET
    placement: { grid: ["1 - 0.20", "A + 1.00"], storey: L1 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        let report = crate::diagnostics::validate_manifest(&manifest);
        assert_eq!(report.error_count, 0);

        let c_sub = resolved.columns.iter().find(|c| c.tag == "C-SUB").unwrap();
        assert!((c_sub.x - 1.50).abs() < 1e-6);
        assert!((c_sub.y - 7.70).abs() < 1e-6);

        let c_sub_off = resolved.columns.iter().find(|c| c.tag == "C-SUB-OFFSET").unwrap();
        assert!((c_sub_off.x - 0.75).abs() < 1e-6);
        assert!((c_sub_off.y - 11.00).abs() < 1e-6);

        let c_inl = resolved.columns.iter().find(|c| c.tag == "C-INLINE-OFFSET").unwrap();
        assert!((c_inl.x - (-0.20)).abs() < 1e-6);
        assert!((c_inl.y - 11.50).abs() < 1e-6);
    }

    #[test]
    fn test_curved_wall_resolve_step_dxf_and_diagnostics() {
        let yaml = r#"
project:
  id: P-ARC
  name: "Curved Wall Test"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: CONC_240, name: "Concrete 240 ksc", category: concrete }
elements:
  - class: IfcWall
    tag: W-ARC
    material: CONC_240
    thickness: 0.20
    height: 3.0
    placement:
      from_grid: ["1", "A"]
      to_grid: ["2", "A"]
      storey: L1
      radius: 2.0
      arc_direction: ccw
      arc_segments: 16
  - class: IfcWall
    tag: W-BULGE
    material: CONC_240
    thickness: 0.15
    placement:
      from_pos: [0.0, 0.0, 0.0]
      to_pos: [4.0, 0.0, 0.0]
      storey: L1
      bulge: 1.0
  - class: IfcWall
    tag: W-3PT
    material: CONC_240
    thickness: 0.15
    placement:
      from_pos: [0.0, 0.0, 0.0]
      to_pos: [4.0, 0.0, 0.0]
      mid_pos: [2.0, -2.0, 0.0]
      storey: L1
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let report = crate::diagnostics::validate_manifest(&manifest);
        assert_eq!(report.error_count, 0, "unexpected errors: {:?}", report.diagnostics);

        let resolved = resolve_manifest(&manifest);
        assert_eq!(resolved.walls.len(), 3);
        for w in &resolved.walls {
            assert!(w.is_curved);
            assert!((w.length - 2.0 * std::f64::consts::PI).abs() < 1e-4);
            assert!((w.arc_radius.unwrap() - 2.0).abs() < 1e-4);
        }

        let ifc = crate::step_writer::compile_to_native_ifc4(&resolved);
        assert!(ifc.contains("IFCARBITRARYCLOSEDPROFILEDEF"));

        let dxf = crate::dxf_writer::compile_storey_to_dxf(
            &resolved,
            "L1",
            &crate::dxf_writer::DxfOptions::default(),
        );
        assert!(dxf.dxf_content.contains("\n 42\n"));

        let bad_yaml = r#"
project: { id: P-BAD, name: "Bad Arc" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.0 }]
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0 }
materials:
  - { id: CONC_240, name: "Concrete 240 ksc", category: concrete }
elements:
  - class: IfcWall
    tag: W-BAD
    material: CONC_240
    thickness: 0.15
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1, radius: 1.0 }
"#;
        let bad_manifest: ProjectManifest = serde_yaml::from_str(bad_yaml).expect("parse bad yaml");
        let bad_report = crate::diagnostics::validate_manifest(&bad_manifest);
        assert!(bad_report.diagnostics.iter().any(|d| d.code == "E108_INVALID_DIMENSION"));
    }

    #[test]
    fn test_stair_flights_and_railing_ir() {
        let yaml = r#"
project: { id: P-STAIR, name: "Stair & Railing IR" }
spatial_structure:
  storeys:
    - { id: FL1, name: Floor 1, elevation: 0.0, height: 3.0 }
    - { id: FL2, name: Floor 2, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
materials:
  - { id: MAT_CONC, name: "Concrete C28", category: concrete }
  - { id: STEEL_SS400, name: "Steel SS400", category: steel }
elements:
  - class: IfcStair
    tag: ST-1
    material: MAT_CONC
    stair_type: DOG_LEG
    width: 1.2
    waist_thickness: 0.15
    flight_steps: [8, 8]
    placement: { grid_anchor: ["1", "A"], from_storey: FL1, to_storey: FL2, orientation: "+Y" }
    railing: { height: 0.95, type: STEEL_HANDRAIL, layout: DOUBLE }
  - class: IfcRailing
    tag: GR-1
    material: STEEL_SS400
    predefined_type: GUARDRAIL
    height: 1.1
    post_spacing: 1.5
    post_asset: assets/post.glb
    placement: { storey: FL2, from_grid: ["1", "A"], to_grid: ["2", "A"] }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        assert_eq!(resolved.stairs.len(), 1);
        let st = &resolved.stairs[0];
        assert_eq!(st.flights.len(), 2);
        assert!(st.landing_polygon.is_some());
        let st_rail = st.railing.as_ref().expect("stair railing");
        assert_eq!(st_rail.rails.len(), 4);
        assert!(!st_rail.posts.is_empty());

        assert_eq!(resolved.railings.len(), 1);
        let gr = &resolved.railings[0];
        assert_eq!(gr.predefined_type, "GUARDRAIL");
        assert_eq!(gr.post_asset.as_deref(), Some("assets/post.glb"));
        assert!(gr.posts.len() >= 2);
    }

    #[test]
    fn test_roof_per_edge_overhang_and_inline_offset() {
        let yaml = r#"
project: { id: P-ROOF-603, name: "Roof Per-Edge Overhang Test" }
spatial_structure:
  storeys:
    - { id: FL2, name: Floor 2, elevation: 3.5, height: 3.0 }
grids:
  axes_x: { "X2": 2.0, "X8": 8.0 }
  axes_y: { "Y2_7": 2.7, "Y8": 8.0 }
materials:
  - { id: ROOF_TILE, name: "Concrete Roof Tile", category: finish }
elements:
  - class: IfcRoof
    tag: ROOF-PORCH
    material: ROOF_TILE
    roof_type: GABLE
    pitch_deg: 25.0
    placement:
      storey: FL2
      overhang: { front: 0.6, rear: 0.0, left: 0.6, right: 0.6 }
      ridge_orientation: Y
      boundary:
        - ["X2", "Y2_7"]
        - ["X8", "Y2_7"]
        - ["X8", "Y8 - 0.68"]
        - ["X2", "Y8 - 0.68"]
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let diag = crate::diagnostics::validate_manifest(&manifest);
        assert!(diag.valid, "Expected valid manifest, got: {:?}", diag.diagnostics);

        let resolved = resolve_manifest(&manifest);
        assert_eq!(resolved.roofs.len(), 1);
        let roof = &resolved.roofs[0];
        assert!((roof.boundary[2][1] - 7.32).abs() < 1e-6);
        let oe = roof.overhang_edges.as_ref().expect("overhang_edges should be populated");
        assert!((oe.front - 0.6).abs() < 1e-6);
        assert!((oe.rear - 0.0).abs() < 1e-6);
        assert!((oe.left - 0.6).abs() < 1e-6);
        assert!((oe.right - 0.6).abs() < 1e-6);
    }

    #[test]
    fn test_sloped_gable_walls_clip_to_roof_qto_and_step() {
        let yaml = r#"
project: { id: P-GABLE-604, name: "Sloped & Gable Wall Parity Test" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
    - { id: FL2, name: FL2, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { "X0": 0.0, "X3": 3.0, "X6": 6.0 }
  axes_y: { "Y0": 0.0, "Y4": 4.0 }
materials:
  - { id: WALL_EXT_BRICK, name: "Brick Wall", category: masonry }
  - { id: WALL_CONC, name: "Concrete Wall", category: concrete }
  - { id: ROOF_TILE, name: "Roof Tile", category: finish }
elements:
  - class: IfcWall
    tag: W-SLOPE
    material: WALL_EXT_BRICK
    thickness: 0.15
    height_start: 1.0
    height_end: 3.0
    placement: { storey: FL1, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
  - class: IfcWall
    tag: W-GABLE
    material: WALL_CONC
    thickness: 0.15
    top_profile: [[0.0, 0.5], [3.0, 2.5], [6.0, 0.5]]
    placement: { storey: FL2, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
  - class: IfcRoof
    tag: ROOF-GABLE
    material: ROOF_TILE
    roof_type: GABLE
    pitch_deg: 25.0
    placement:
      storey: FL2
      offset_z: 0.30
      overhang: 0.50
      ridge_orientation: Y
      boundary: [["X0", "Y0"], ["X6", "Y0"], ["X6", "Y4"], ["X0", "Y4"]]
  - class: IfcWall
    tag: W-AUTO-GABLE
    material: WALL_EXT_BRICK
    thickness: 0.15
    clip_to_roof: "ROOF-GABLE"
    placement: { storey: FL2, from_grid: ["X0", "Y4"], to_grid: ["X6", "Y4"] }
  - class: IfcWall
    tag: W-FLAT-PROFILE
    material: WALL_CONC
    thickness: 0.15
    top_profile: [[0.0, 3.0], [6.0, 3.0]]
    placement: { storey: FL1, from_grid: ["X0", "Y4"], to_grid: ["X6", "Y4"] }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let diag = crate::diagnostics::validate_manifest(&manifest);
        assert!(diag.valid, "Expected valid manifest, got: {:?}", diag.diagnostics);

        let resolved = resolve_manifest(&manifest);
        assert_eq!(resolved.walls.len(), 4);

        let w_slope = &resolved.walls[0];
        assert_eq!(w_slope.top_profile.as_deref(), Some([[0.0, 1.0], [6.0, 3.0]].as_slice()));
        assert!((w_slope.height - 3.0).abs() < 1e-6);

        let w_gable = &resolved.walls[1];
        assert_eq!(
            w_gable.top_profile.as_deref(),
            Some([[0.0, 0.5], [3.0, 2.5], [6.0, 0.5]].as_slice())
        );
        assert!((w_gable.height - 2.5).abs() < 1e-6);

        let w_auto = &resolved.walls[2];
        let auto_tp = w_auto.top_profile.as_ref().expect("clip_to_roof top_profile");
        assert_eq!(auto_tp.len(), 3);
        let pitch_rad = 25.0_f64.to_radians();
        let expected_eave = 0.30 + 0.50 * pitch_rad.tan();
        let expected_ridge = 0.30 + 3.50 * pitch_rad.tan();
        assert!((auto_tp[0][1] - expected_eave).abs() < 1e-3);
        assert!((auto_tp[1][0] - 3.0).abs() < 1e-3);
        assert!((auto_tp[1][1] - expected_ridge).abs() < 1e-3);
        assert!((auto_tp[2][1] - expected_eave).abs() < 1e-3);

        // Trapezoidal QTO area check
        let qto = crate::qto::calculate_qto(&resolved);
        let q_slope = qto.items.iter().find(|i| i.tag == "W-SLOPE").unwrap();
        assert!((q_slope.area_m2 - 12.0).abs() < 1e-5);
        let q_gable = qto.items.iter().find(|i| i.tag == "W-GABLE").unwrap();
        assert!((q_gable.area_m2 - 9.0).abs() < 1e-5);
        assert!((q_gable.concrete_m3 - 9.0 * 0.15).abs() < 1e-5);

        // STEP output: sloped walls use IFCARBITRARYCLOSEDPROFILEDEF('WallProfile'), flat profile keeps IFCRECTANGLEPROFILEDEF
        let step = compile_to_native_ifc4(&resolved);
        let arb_wall_count = step.matches("IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'WallProfile'").count();
        assert_eq!(arb_wall_count, 3, "Expected 3 sloped walls using IfcArbitraryClosedProfileDef");
        assert!(step.contains("IFCRECTANGLEPROFILEDEF(.AREA.,'WallProfile'"));
    }

    #[test]
    fn test_stair_railing_posts_flip_corner_and_dedup() {
        let yaml = r#"
project: { id: P-STAIR-604, name: "Stair Railing Enhancements Test" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
    - { id: FL2, name: FL2, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
materials:
  - { id: MAT_CONC, name: "Concrete", category: concrete }
  - { id: STEEL, name: "Steel", category: steel }
elements:
  - class: IfcStair
    tag: ST-DOG
    material: MAT_CONC
    stair_type: DOG_LEG
    width: 1.0
    waist_thickness: 0.15
    flight_steps: [8, 8]
    tread_depth: 0.25
    placement: { grid_anchor: ["1", "A"], from_storey: FL1, to_storey: FL2, orientation: "+Y" }
    railing: { height: 0.90, type: STEEL_HANDRAIL, side: INNER, layout: SINGLE }
  - class: IfcRailing
    tag: GR-TOP
    material: STEEL
    height: 0.90
    post_spacing: 1.0
    placement:
      storey: FL2
      from_grid: ["1", "A"]
      to_grid: ["1", "A"]
      from_offset: [1.05, -0.125, 0.0]
      to_offset: [1.05, -1.125, 0.0]
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        let st = &resolved.stairs[0];
        let rail = st.railing.as_ref().expect("stair railing");

        // 2 flight handrails + 3 landing turn segments = 5 rails
        assert_eq!(rail.rails.len(), 5, "Expected 2 flight rails + 3 landing turn rails");

        // Verify deduplication removed the F2 top post that coincided with GR-TOP at [1.05, -0.125, 3.0]
        let has_dup_post = rail.posts.iter().any(|(pb, _)| {
            (pb[0] - 1.05).abs() < 0.03 && (pb[1] - (-0.125)).abs() < 0.03 && (pb[2] - 3.0).abs() < 0.05
        });
        assert!(!has_dup_post, "Coincident stair railing post should be deduplicated");
        assert_eq!(rail.posts.len(), 8);

        // Without separate IfcRailing: 8 steps -> indices [0, 3, 6, 7] = 4 posts per flight * 2 + 1 landing corner = 9 posts
        let mut no_railing_manifest = manifest.clone();
        no_railing_manifest.elements.pop();
        let resolved_no_dedup = resolve_manifest(&no_railing_manifest);
        let rail_no_dedup = resolved_no_dedup.stairs[0].railing.as_ref().unwrap();
        assert_eq!(rail_no_dedup.posts.len(), 9);
        assert_eq!(rail_no_dedup.rails.len(), 5);
        // Check Flight 1 posts at x = 0.5 + (0.5 - 0.05) = 0.95 and Flight 2 posts at x = 1.5 - (0.5 - 0.05) = 1.05
        let f1_posts_x: Vec<f64> = rail_no_dedup.posts[0..4].iter().map(|(pb, _)| pb[0]).collect();
        let f2_posts_x: Vec<f64> = rail_no_dedup.posts[4..8].iter().map(|(pb, _)| pb[0]).collect();
        assert!(f1_posts_x.iter().all(|&x| (x - 0.95).abs() < 1e-6));
        assert!(f2_posts_x.iter().all(|&x| (x - 1.05).abs() < 1e-6));
    }

    #[test]
    fn test_pipe_gutter_window_and_sanitary_ir() {
        let yaml = r#"
project: { id: P-604-VIEW, name: "Gutter, Window & Sanitary IR Test" }
spatial_structure:
  storeys:
    - { id: FL1, name: FL1, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "X0": 0.0, "X6": 6.0 }
  axes_y: { "Y0": 0.0, "Y4": 4.0 }
materials:
  - { id: WALL_MAT, name: "Brick", category: masonry }
  - { id: PVC, name: "PVC", category: finish }
elements:
  - class: IfcWall
    tag: W1
    material: WALL_MAT
    thickness: 0.15
    placement: { storey: FL1, from_grid: ["X0", "Y0"], to_grid: ["X6", "Y0"] }
    children:
      - class: IfcWindow
        tag: WIN-DBL
        operation_type: DOUBLE_PANEL_VERTICAL
        frame_width: 0.06
        dimensions: { width: 1.8, height: 1.5 }
        sill_height: 0.9
        offset_distance: 2.0
      - class: IfcWindow
        tag: WIN-VOID
        operation_type: VOID_OPENING
        dimensions: { width: 0.3, height: 0.3 }
        sill_height: 2.1
        offset_distance: 4.5
  - class: IfcPipeSegment
    tag: GUTTER-WEST
    system_type: DRAINAGE
    material: PVC
    nominal_diameter: 0.40
    placement:
      storey: FL1
      from_grid: ["X0", "Y0"]
      to_grid: ["X0", "Y4"]
      slope: 0.005
  - class: IfcSanitaryTerminal
    tag: SAN-KIT-SINK
    name: "Kitchen Sink"
    terminal_type: SINK
    predefined_type: SINK
    fixture_type: KITCHEN_SINK
    fixture_name_th: "อ่างล้างจาน"
    material: PVC
    dimensions: { width: 0.78, depth: 0.46, height: 0.22 }
    placement: { storey: FL1, grid: ["X0", "Y0"], offset_x: 1.0, offset_y: 1.0, offset_z: 0.85, rotation: 90 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);

        assert_eq!(resolved.openings.len(), 2);
        let win_dbl = &resolved.openings[0];
        assert_eq!(win_dbl.operation_type.as_deref(), Some("DOUBLE_PANEL_VERTICAL"));
        assert!((win_dbl.frame_width - 0.06).abs() < 1e-6);
        let win_void = &resolved.openings[1];
        assert_eq!(win_void.operation_type.as_deref(), Some("VOID_OPENING"));

        assert_eq!(resolved.pipes.len(), 1);
        let g = &resolved.pipes[0];
        assert_eq!(g.tag, "GUTTER-WEST");
        assert!((g.nominal_diameter - 0.40).abs() < 1e-6);
        assert!((g.end_point[2] - (-0.02)).abs() < 1e-6);

        let san = resolved
            .proxies
            .iter()
            .find(|p| p.tag == "SAN-KIT-SINK")
            .expect("SAN-KIT-SINK proxy");
        assert_eq!(san.fixture_type.as_deref(), Some("KITCHEN_SINK"));
        assert_eq!(san.predefined_type.as_deref(), Some("SINK"));
        assert_eq!(san.fixture_name_th.as_deref(), Some("อ่างล้างจาน"));
        assert!((san.rotation_deg - 90.0).abs() < 1e-6);

        let ir_json = crate::ir::to_json_ir_string(&resolved, false).expect("IR JSON");
        assert!(ir_json.contains("DOUBLE_PANEL_VERTICAL"));
        assert!(ir_json.contains("GUTTER-WEST"));
        assert!(ir_json.contains("KITCHEN_SINK"));
    }

    #[test]
    fn test_radial_sub_grids_and_terminal_placement() {
        let yaml = r#"
project:
  id: P-RAD-SUB
  name: "Radial SubGrid & Terminal Test"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.5 }
grids:
  axes_x: { "1": 0.0, "2": 10.0 }
  axes_y: { "A": 0.0, "B": 10.0 }
  radial:
    origin: [5.0, 5.0]
    axes_r:
      R1: 4.0
    axes_theta:
      G01: 0.0
      G04: 90.0
    sub_grids:
      axes_r:
        R1_NESTED: "R1 + 0.50"
  sub_grids:
    axes_r:
      R1_WALL: "R1 + 0.075"
      R_CONST: 2.0
    axes_theta:
      G04_OFF: "G04 + 2.5"
elements:
  - class: IfcDistributionBoard
    tag: DB-RAD
    placement: { grid: ["R1_WALL", "G01"], storey: L1, offset_z: 1.5 }
  - class: IfcLightFixture
    tag: LF-RAD
    placement: { grid: ["R1 + 0.075", "G04 + 2.5"], storey: L1, offset_z: 3.0 }
  - class: IfcOutlet
    tag: OUT-RAD
    placement: { grid: ["R1_NESTED", "G04_OFF"], storey: L1, offset_z: 0.3 }
  - class: IfcSwitchingDevice
    tag: SW-RAD
    placement: { grid: ["R_CONST", "G04"], storey: L1, offset_z: 1.2, offset_x: 0.2 }
  - class: IfcSensor
    tag: SENS-RAD
    placement: { grid: ["R1_WALL", "G04_OFF"], storey: L1, offset_z: 2.8 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let report = crate::diagnostics::validate_manifest(&manifest);
        assert!(report.valid, "Unexpected errors: {:?}", report.diagnostics);
        assert_eq!(report.error_count, 0);

        let resolved = resolve_manifest(&manifest);
        let db = resolved.proxies.iter().find(|p| p.tag == "DB-RAD").unwrap();
        assert!((db.position[0] - (5.0 + 4.075)).abs() < 1e-6);
        assert!((db.position[1] - 5.0).abs() < 1e-6);
        assert!((db.position[2] - 1.5).abs() < 1e-6);

        let lf = resolved.proxies.iter().find(|p| p.tag == "LF-RAD").unwrap();
        let rad_lf = 92.5_f64.to_radians();
        assert!((lf.position[0] - (5.0 + 4.075 * rad_lf.cos())).abs() < 1e-6);
        assert!((lf.position[1] - (5.0 + 4.075 * rad_lf.sin())).abs() < 1e-6);

        let out = resolved.proxies.iter().find(|p| p.tag == "OUT-RAD").unwrap();
        assert!((out.position[0] - (5.0 + 4.5 * rad_lf.cos())).abs() < 1e-6);
        assert!((out.position[1] - (5.0 + 4.5 * rad_lf.sin())).abs() < 1e-6);

        let sw = resolved.proxies.iter().find(|p| p.tag == "SW-RAD").unwrap();
        assert!((sw.position[0] - 5.2).abs() < 1e-6);
        assert!((sw.position[1] - 7.0).abs() < 1e-6);

        let sens = resolved.proxies.iter().find(|p| p.tag == "SENS-RAD").unwrap();
        assert!((sens.position[0] - (5.0 + 4.075 * rad_lf.cos())).abs() < 1e-6);
        assert!((sens.position[1] - (5.0 + 4.075 * rad_lf.sin())).abs() < 1e-6);
    }
}
