//! Pure-Rust 3D Contact & Load-Path Physics Verification Engine for `debim-core`.
//!
//! Replaces Python `shapely`-backed `debim/physics.py` for CLI & cloud AI agents:
//! detects floating / unsupported elements using 2D polygon/OBB footprints +
//! `[z_min, z_max]` elevation intervals and a BFS load-path graph rooted at
//! physical anchors (`ground_z`, `SUBGRADE`, `IfcFooting`, `IfcPile`, or `--anchors`).

use crate::geom2d::Polygon2D;
use crate::spatial::{arc_wall_footprint, resolve_manifest, ResolvedManifest};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet, VecDeque};

#[derive(Debug, Clone)]
pub struct PhysicsOptions {
    pub tol: f64,
    pub ground_z: Option<f64>,
    pub anchors: Vec<String>,
    pub allow_lateral: bool,
    pub overhang_warn_ratio: f64,
}

impl Default for PhysicsOptions {
    fn default() -> Self {
        Self {
            tol: 0.005,
            ground_z: None,
            anchors: Vec::new(),
            allow_lateral: true,
            overhang_warn_ratio: 0.5,
        }
    }
}

#[derive(Debug, Clone)]
struct PhysicsBody {
    tag: String,
    ifc_class: String,
    storey: Option<String>,
    polygon_2d: Polygon2D,
    z_min: f64,
    z_max: f64,
    can_support: bool,
    is_linear_inclined: bool,
    p1_3d: Option<[f64; 3]>,
    p2_3d: Option<[f64; 3]>,
    profile_depth: f64,
    host_wall_tag: Option<String>,
    layer: String,
}

impl PhysicsBody {
    fn z_range_at_xy(&self, x: f64, y: f64) -> (f64, f64) {
        if !self.is_linear_inclined {
            return (self.z_min, self.z_max);
        }
        let (Some(p1), Some(p2)) = (self.p1_3d, self.p2_3d) else {
            return (self.z_min, self.z_max);
        };
        let dx = p2[0] - p1[0];
        let dy = p2[1] - p1[1];
        let len2 = dx * dx + dy * dy;
        if len2 <= 1e-12 {
            return (self.z_min, self.z_max);
        }
        let t = (((x - p1[0]) * dx + (y - p1[1]) * dy) / len2).clamp(0.0, 1.0);
        let z_top = p1[2] + t * (p2[2] - p1[2]);
        (z_top - self.profile_depth, z_top)
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PhysicsDiagnostic {
    pub code: String,
    pub severity: String,
    pub tag: String,
    #[serde(rename = "class")]
    pub ifc_class: String,
    pub storey: Option<String>,
    pub z_min: f64,
    pub z_max: f64,
    pub nearest_element: Option<String>,
    pub vertical_gap_mm: f64,
    pub xy_distance_m: Option<f64>,
    pub hint: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PhysicsReport {
    pub status: String,
    pub valid: bool,
    pub manifest: Option<String>,
    pub ground_z: f64,
    pub tol: f64,
    pub allow_lateral: bool,
    pub anchors: Vec<String>,
    pub total_elements: usize,
    pub anchored_count: usize,
    pub supported_count: usize,
    #[serde(default)]
    pub anchored_elements: Vec<String>,
    #[serde(default)]
    pub supported_elements: Vec<String>,
    pub error_count: usize,
    pub warning_count: usize,
    pub errors: Vec<PhysicsDiagnostic>,
    pub warnings: Vec<PhysicsDiagnostic>,
}

fn glob_match(pattern: &str, text: &str) -> bool {
    let p = pattern.to_ascii_lowercase();
    let t = text.to_ascii_lowercase();
    let pb = p.as_bytes();
    let tb = t.as_bytes();
    let (mut pi, mut ti) = (0usize, 0usize);
    let mut star_pi: Option<usize> = None;
    let mut star_ti = 0usize;

    while ti < tb.len() {
        if pi < pb.len() && (pb[pi] == b'?' || pb[pi] == tb[ti]) {
            pi += 1;
            ti += 1;
        } else if pi < pb.len() && pb[pi] == b'*' {
            star_pi = Some(pi);
            star_ti = ti;
            pi += 1;
        } else if let Some(sp) = star_pi {
            pi = sp + 1;
            star_ti += 1;
            ti = star_ti;
        } else {
            return false;
        }
    }
    while pi < pb.len() && pb[pi] == b'*' {
        pi += 1;
    }
    pi == pb.len()
}

fn is_anchor_body(body: &PhysicsBody, ground_z: f64, tol: f64, selectors: &[String]) -> bool {
    if body.ifc_class == "IfcFooting" || body.ifc_class == "IfcPile" {
        return true;
    }
    if let Some(st) = &body.storey {
        let su = st.to_ascii_uppercase();
        if su == "SUBGRADE" || su == "FOUNDATION" || su == "GROUND" {
            if body.z_min <= ground_z + tol {
                return true;
            }
        }
    }
    if body.z_min <= ground_z + tol && body.can_support {
        return true;
    }
    for sel in selectors {
        let s = sel.trim();
        if s.is_empty() {
            continue;
        }
        if let Some((k, v)) = s.split_once(':') {
            match k.trim().to_ascii_lowercase().as_str() {
                "tag" => {
                    if glob_match(v.trim(), &body.tag) {
                        return true;
                    }
                }
                "class" => {
                    if glob_match(v.trim(), &body.ifc_class) {
                        return true;
                    }
                }
                "storey" => {
                    if let Some(st) = &body.storey {
                        if glob_match(v.trim(), st) {
                            return true;
                        }
                    }
                }
                "layer" => {
                    if !body.layer.is_empty() && glob_match(v.trim(), &body.layer) {
                        return true;
                    }
                }
                _ => {}
            }
        } else if glob_match(s, &body.tag) || glob_match(s, &body.ifc_class) {
            return true;
        }
    }
    false
}

fn round_n(v: f64, digits: i32) -> f64 {
    let f = 10_f64.powi(digits);
    (v * f).round() / f
}

fn build_physics_bodies(resolved: &ResolvedManifest) -> Vec<PhysicsBody> {
    let mut bodies = Vec::new();

    for c in &resolved.columns {
        let poly = if c.is_circle {
            Polygon2D::from_circle(c.x, c.y, c.width * 0.5, 16)
        } else {
            Polygon2D::from_obb(c.x, c.y, c.width, c.depth, c.rotation_deg.to_radians())
        };
        bodies.push(PhysicsBody {
            tag: c.tag.clone(),
            ifc_class: "IfcColumn".to_string(),
            storey: Some(c.storey.clone()),
            polygon_2d: poly,
            z_min: c.z,
            z_max: c.z + c.height,
            can_support: true,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: c.height,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for b in &resolved.beams {
        let poly = Polygon2D::from_segment([b.start[0], b.start[1]], [b.end[0], b.end[1]], b.width);
        let inclined = (b.start[2] - b.end[2]).abs() > 0.01;
        let z_top_max = b.start[2].max(b.end[2]);
        let z_top_min = b.start[2].min(b.end[2]);
        bodies.push(PhysicsBody {
            tag: b.tag.clone(),
            ifc_class: "IfcBeam".to_string(),
            storey: Some(b.storey.clone()),
            polygon_2d: poly,
            z_min: z_top_min - b.depth,
            z_max: z_top_max,
            can_support: true,
            is_linear_inclined: inclined,
            p1_3d: Some(b.start),
            p2_3d: Some(b.end),
            profile_depth: b.depth,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for w in &resolved.walls {
        let poly = if w.is_curved {
            if let (Some(center), Some(radius), Some(start_angle), Some(sweep)) =
                (w.arc_center, w.arc_radius, w.arc_start_angle, w.arc_sweep_rad)
            {
                let pts = arc_wall_footprint(
                    center,
                    radius,
                    start_angle,
                    sweep,
                    w.thickness,
                    w.arc_segments.clamp(8, 64),
                );
                Polygon2D::new(pts)
            } else {
                Polygon2D::from_segment([w.start[0], w.start[1]], [w.end[0], w.end[1]], w.thickness)
            }
        } else {
            Polygon2D::from_segment([w.start[0], w.start[1]], [w.end[0], w.end[1]], w.thickness)
        };
        let z_min = w.start[2].min(w.end[2]);
        bodies.push(PhysicsBody {
            tag: w.tag.clone(),
            ifc_class: "IfcWall".to_string(),
            storey: Some(w.storey.clone()),
            polygon_2d: poly,
            z_min,
            z_max: z_min + w.height,
            can_support: true,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: w.height,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for cw in &resolved.curtain_walls {
        let poly = Polygon2D::from_segment([cw.start[0], cw.start[1]], [cw.end[0], cw.end[1]], cw.thickness);
        let z_min = cw.start[2].min(cw.end[2]);
        bodies.push(PhysicsBody {
            tag: cw.tag.clone(),
            ifc_class: "IfcCurtainWall".to_string(),
            storey: Some(cw.storey.clone()),
            polygon_2d: poly,
            z_min,
            z_max: z_min + cw.height,
            can_support: false,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: cw.height,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for s in &resolved.slabs {
        if s.boundary.len() < 3 {
            continue;
        }
        bodies.push(PhysicsBody {
            tag: s.tag.clone(),
            ifc_class: "IfcSlab".to_string(),
            storey: Some(s.storey.clone()),
            polygon_2d: Polygon2D::new(s.boundary.clone()),
            z_min: s.elevation - s.thickness,
            z_max: s.elevation,
            can_support: true,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: s.thickness,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for f in &resolved.footings {
        let poly = if f.boundary.len() >= 3 {
            Polygon2D::new(f.boundary.clone())
        } else {
            Polygon2D::from_obb(f.position[0], f.position[1], f.width, f.depth, 0.0)
        };
        bodies.push(PhysicsBody {
            tag: f.tag.clone(),
            ifc_class: "IfcFooting".to_string(),
            storey: Some(f.storey.clone()),
            polygon_2d: poly,
            z_min: f.position[2],
            z_max: f.position[2] + f.thickness,
            can_support: true,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: f.thickness,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for r in &resolved.roofs {
        if r.boundary.len() < 3 {
            continue;
        }
        let max_span = {
            let mut min_x = f64::INFINITY;
            let mut max_x = f64::NEG_INFINITY;
            let mut min_y = f64::INFINITY;
            let mut max_y = f64::NEG_INFINITY;
            for p in &r.boundary {
                min_x = min_x.min(p[0]);
                max_x = max_x.max(p[0]);
                min_y = min_y.min(p[1]);
                max_y = max_y.max(p[1]);
            }
            (max_x - min_x).min(max_y - min_y) * 0.5
        };
        let rise = if r.pitch_deg > 0.1 {
            max_span * r.pitch_deg.to_radians().tan()
        } else {
            0.20
        };
        bodies.push(PhysicsBody {
            tag: r.tag.clone(),
            ifc_class: "IfcRoof".to_string(),
            storey: Some(r.storey.clone()),
            polygon_2d: Polygon2D::new(r.boundary.clone()),
            z_min: r.elevation - 0.15,
            z_max: r.elevation + rise,
            can_support: false,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: rise.max(0.2),
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    for st in &resolved.stairs {
        if !st.flights.is_empty() {
            let mut pts = Vec::new();
            let mut z_min = f64::INFINITY;
            let mut z_max = f64::NEG_INFINITY;
            for fl in &st.flights {
                pts.push([fl.start_point[0], fl.start_point[1]]);
                pts.push([fl.end_point[0], fl.end_point[1]]);
                z_min = z_min.min(fl.start_point[2]).min(fl.end_point[2]);
                z_max = z_max.max(fl.start_point[2]).max(fl.end_point[2]);
            }
            let p0 = st.flights[0].start_point;
            let p1 = st.flights[st.flights.len() - 1].end_point;
            let poly = Polygon2D::from_segment([p0[0], p0[1]], [p1[0], p1[1]], st.width.max(0.9));
            bodies.push(PhysicsBody {
                tag: st.tag.clone(),
                ifc_class: "IfcStair".to_string(),
                storey: Some(st.storey.clone()),
                polygon_2d: poly,
                z_min,
                z_max: z_max.max(z_min + 0.15),
                can_support: true,
                is_linear_inclined: false,
                p1_3d: None,
                p2_3d: None,
                profile_depth: st.waist_thickness,
                host_wall_tag: None,
            layer: String::new(),
            });
        } else {
            let poly = Polygon2D::from_obb(st.position[0], st.position[1], st.width, 3.0, 0.0);
            bodies.push(PhysicsBody {
                tag: st.tag.clone(),
                ifc_class: "IfcStair".to_string(),
                storey: Some(st.storey.clone()),
                polygon_2d: poly,
                z_min: st.position[2],
                z_max: st.position[2] + st.height.max(0.15),
                can_support: true,
                is_linear_inclined: false,
                p1_3d: None,
                p2_3d: None,
                profile_depth: st.waist_thickness,
                host_wall_tag: None,
            layer: String::new(),
            });
        }
    }

    for op in &resolved.openings {
        let poly = Polygon2D::from_obb(
            op.position[0],
            op.position[1],
            op.width,
            op.thickness.max(0.1),
            op.rotation_deg.to_radians(),
        );
        let z_min = op.position[2];
        bodies.push(PhysicsBody {
            tag: op.tag.clone(),
            ifc_class: op.class.clone(),
            storey: Some(op.storey.clone()),
            polygon_2d: poly,
            z_min,
            z_max: z_min + op.height,
            can_support: false,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: op.height,
            host_wall_tag: op.host_wall.clone(),
            layer: String::new(),
        });
    }

    for fur in &resolved.furniture {
        let poly = Polygon2D::from_obb(
            fur.position[0],
            fur.position[1],
            fur.width,
            fur.depth,
            fur.rotation_deg.to_radians(),
        );
        bodies.push(PhysicsBody {
            tag: fur.tag.clone(),
            ifc_class: fur.class.clone(),
            storey: Some(fur.storey.clone()),
            polygon_2d: poly,
            z_min: fur.position[2],
            z_max: fur.position[2] + fur.height,
            can_support: false,
            is_linear_inclined: false,
            p1_3d: None,
            p2_3d: None,
            profile_depth: fur.height,
            host_wall_tag: None,
            layer: String::new(),
        });
    }

    bodies
}

fn vertical_contact(upper: &PhysicsBody, lower: &PhysicsBody, tol: f64) -> Option<bool> {
    if !upper.polygon_2d.intersects_within(&lower.polygon_2d, tol) {
        return None;
    }
    let (dist, p_up, p_lo) = upper.polygon_2d.nearest_points(&lower.polygon_2d);
    if dist > tol {
        return None;
    }
    let (uz_min, uz_max) = if upper.is_linear_inclined {
        upper.z_range_at_xy(p_up[0], p_up[1])
    } else {
        (upper.z_min, upper.z_max)
    };
    let (lz_min, lz_max) = if lower.is_linear_inclined {
        lower.z_range_at_xy(p_lo[0], p_lo[1])
    } else {
        (lower.z_min, lower.z_max)
    };

    // Vertical overlap or resting on top within tolerance
    let vertical_touch = uz_min <= lz_max + tol && uz_max >= lz_min - tol;
    Some(vertical_touch)
}

/// Runs the 3D load-path & floating-element physics check on a resolved manifest.
pub fn run_physics_check(
    resolved: &ResolvedManifest,
    manifest_path: Option<&str>,
    opts: &PhysicsOptions,
) -> PhysicsReport {
    run_physics_check_with_layers(resolved, manifest_path, opts, &HashMap::new())
}

fn run_physics_check_with_layers(
    resolved: &ResolvedManifest,
    manifest_path: Option<&str>,
    opts: &PhysicsOptions,
    layer_by_tag: &HashMap<String, String>,
) -> PhysicsReport {
    let mut bodies = build_physics_bodies(resolved);
    for b in &mut bodies {
        if let Some(layer) = layer_by_tag.get(&b.tag) {
            b.layer = layer.clone();
        }
    }
    let n = bodies.len();
    let tol = opts.tol.max(1e-5);

    let ground_z = opts.ground_z.unwrap_or_else(|| {
        resolved
            .storeys
            .iter()
            .map(|s| s.elevation)
            .fold(f64::INFINITY, f64::min)
            .min(0.0)
            .max(-1000.0)
    });
    let ground_z = if ground_z.is_finite() { ground_z } else { 0.0 };

    let mut tag_to_idx: HashMap<&str, usize> = HashMap::with_capacity(n);
    for (i, b) in bodies.iter().enumerate() {
        tag_to_idx.insert(b.tag.as_str(), i);
    }

    // Build adjacency graph: adj[lower] -> Vec<upper> and reverse supporters_map[upper] -> Vec<lower>
    let mut adj: Vec<Vec<usize>> = vec![Vec::new(); n];
    let mut supporters_map: Vec<Vec<usize>> = vec![Vec::new(); n];
    for i in 0..n {
        if let Some(host) = &bodies[i].host_wall_tag {
            if let Some(&h_idx) = tag_to_idx.get(host.as_str()) {
                adj[h_idx].push(i);
                supporters_map[i].push(h_idx);
                continue;
            }
        }
        if !bodies[i].can_support {
            continue;
        }
        for j in 0..n {
            if i == j {
                continue;
            }
            // Fast Z cull before 2D geometry
            if bodies[j].z_min > bodies[i].z_max + tol || bodies[j].z_max < bodies[i].z_min - tol {
                continue;
            }
            if !bodies[i].polygon_2d.aabb.intersects(&bodies[j].polygon_2d.aabb, tol) {
                continue;
            }
            if vertical_contact(&bodies[j], &bodies[i], tol) == Some(true) {
                // Direct vertical bearing (j sits on top of or overlaps i)
                if bodies[j].z_min >= bodies[i].z_min - tol
                    || bodies[j].ifc_class == "IfcBeam"
                    || bodies[j].ifc_class == "IfcSlab"
                    || bodies[j].ifc_class == "IfcRoof"
                {
                    adj[i].push(j);
                    supporters_map[j].push(i);
                } else if opts.allow_lateral
                    && (bodies[i].ifc_class == "IfcBeam" || bodies[i].ifc_class == "IfcWall")
                {
                    adj[i].push(j);
                    supporters_map[j].push(i);
                }
            }
        }
    }

    // Seed BFS from physical anchors
    let mut anchored_set: HashSet<usize> = HashSet::new();
    let mut supported: HashSet<usize> = HashSet::new();
    let mut queue: VecDeque<usize> = VecDeque::new();
    let mut anchored_elements: Vec<String> = Vec::new();

    for (i, b) in bodies.iter().enumerate() {
        if is_anchor_body(b, ground_z, tol, &opts.anchors) {
            anchored_set.insert(i);
            anchored_elements.push(b.tag.clone());
            supported.insert(i);
            queue.push_back(i);
        }
    }

    while let Some(u) = queue.pop_front() {
        for &v in &adj[u] {
            if supported.insert(v) {
                queue.push_back(v);
            }
        }
    }

    let anchored_count = anchored_elements.len();
    let supported_elements: Vec<String> = bodies
        .iter()
        .enumerate()
        .filter(|(i, _)| supported.contains(i))
        .map(|(_, b)| b.tag.clone())
        .collect();

    let mut errors = Vec::new();
    let mut warnings = Vec::new();

    for (i, b) in bodies.iter().enumerate() {
        if supported.contains(&i) {
            continue;
        }
        // Find nearest supported element for AI-actionable diagnostic hint
        let mut best_tag: Option<String> = None;
        let mut best_xy = f64::INFINITY;
        let mut best_vgap = 0.0;
        let mut best_score = f64::INFINITY;

        for &s_idx in &supported {
            let sb = &bodies[s_idx];
            if !sb.can_support {
                continue;
            }
            let xy = b.polygon_2d.distance_to(&sb.polygon_2d);
            let vgap = if b.z_min > sb.z_max {
                b.z_min - sb.z_max
            } else if sb.z_min > b.z_max {
                -(sb.z_min - b.z_max)
            } else {
                0.0
            };
            let score = xy * 2.0 + vgap.abs();
            if score < best_score {
                best_score = score;
                best_xy = xy;
                best_vgap = vgap;
                best_tag = Some(sb.tag.clone());
            }
        }

        let gap_mm = best_vgap * 1000.0;
        let hint = if let Some(ref nt) = best_tag {
            if best_xy <= tol && gap_mm.abs() > 0.5 {
                format!(
                    "Adjust placement.offset_z by {:+.1}mm to seat '{}' on '{}'",
                    -gap_mm, b.tag, nt
                )
            } else {
                format!(
                    "Move '{}' closer to '{}' (XY distance {:.3}m, vertical gap {:+.1}mm) or add supporting column/wall",
                    b.tag, nt, best_xy, gap_mm
                )
            }
        } else {
            format!(
                "No supporting element found below '{}' (z_min={:.3}m). Ground elevation is {:.3}m.",
                b.tag, b.z_min, ground_z
            )
        };

        let message = format!(
            "{} '{}' ({}) is floating / disconnected from load path (z=[{:.3}, {:.3}]m).",
            b.ifc_class,
            b.tag,
            b.storey.as_deref().unwrap_or("-"),
            b.z_min,
            b.z_max
        );

        errors.push(PhysicsDiagnostic {
            code: "E501_FLOATING_ELEMENT".to_string(),
            severity: "ERROR".to_string(),
            tag: b.tag.clone(),
            ifc_class: b.ifc_class.clone(),
            storey: b.storey.clone(),
            z_min: round_n(b.z_min, 6),
            z_max: round_n(b.z_max, 6),
            nearest_element: best_tag,
            vertical_gap_mm: round_n(gap_mm, 2),
            xy_distance_m: if best_xy.is_finite() {
                Some(round_n(best_xy, 4))
            } else {
                None
            },
            hint,
            message,
        });
    }

    // Check large overhangs on roofs (warning)
    for r in &resolved.roofs {
        if r.overhang > 1.8 {
            warnings.push(PhysicsDiagnostic {
                code: "W501_LARGE_OVERHANG".to_string(),
                severity: "WARNING".to_string(),
                tag: r.tag.clone(),
                ifc_class: "IfcRoof".to_string(),
                storey: Some(r.storey.clone()),
                z_min: round_n(r.elevation, 6),
                z_max: round_n(r.elevation, 6),
                nearest_element: None,
                vertical_gap_mm: 0.0,
                xy_distance_m: None,
                hint: format!(
                    "Roof overhang {:.2}m exceeds 1.80m; verify cantilever rafters/eaves support.",
                    r.overhang
                ),
                message: format!(
                    "IfcRoof '{}' has a large overhang of {:.2}m.",
                    r.tag, r.overhang
                ),
            });
        }
    }

    // Check cantilevered beams/members (parity with Python _check_large_overhangs)
    for (i, b) in bodies.iter().enumerate() {
        if anchored_set.contains(&i) || !supported.contains(&i) {
            continue;
        }
        if b.ifc_class != "IfcBeam" && b.ifc_class != "IfcMember" {
            continue;
        }
        let sups = &supporters_map[i];
        if sups.is_empty() {
            continue;
        }
        let mut max_dist = 0.0_f64;
        for pt in &b.polygon_2d.pts {
            let mut min_to_sup = f64::INFINITY;
            for &s_idx in sups {
                let d = bodies[s_idx].polygon_2d.distance_to(&Polygon2D::new(vec![*pt]));
                if d < min_to_sup {
                    min_to_sup = d;
                }
            }
            if min_to_sup.is_finite() && min_to_sup > max_dist {
                max_dist = min_to_sup;
            }
        }
        let span = match (b.p1_3d, b.p2_3d) {
            (Some(p1), Some(p2)) => ((p2[0] - p1[0]).powi(2) + (p2[1] - p1[1]).powi(2)).sqrt(),
            _ => 0.0,
        };
        let limit = (0.35 * span).max(1.5);
        if max_dist > limit {
            warnings.push(PhysicsDiagnostic {
                code: "W501_LARGE_OVERHANG".to_string(),
                severity: "WARNING".to_string(),
                tag: b.tag.clone(),
                ifc_class: b.ifc_class.clone(),
                storey: b.storey.clone(),
                z_min: round_n(b.z_min, 6),
                z_max: round_n(b.z_max, 6),
                nearest_element: None,
                vertical_gap_mm: 0.0,
                xy_distance_m: Some(round_n(max_dist, 4)),
                hint: format!(
                    "Add column/beam support within {:.2}m of '{}' cantilever end.",
                    max_dist, b.tag
                ),
                message: format!(
                    "{} '{}' cantilevers {:.2}m beyond its nearest support (threshold {:.2}m).",
                    b.ifc_class, b.tag, max_dist, limit
                ),
            });
        }
    }

    let valid = errors.is_empty();
    PhysicsReport {
        status: if valid { "ok" } else { "error" }.to_string(),
        valid,
        manifest: manifest_path.map(|s| s.to_string()),
        ground_z: round_n(ground_z, 6),
        tol,
        allow_lateral: opts.allow_lateral,
        anchors: opts.anchors.clone(),
        total_elements: n,
        anchored_count,
        supported_count: supported.len(),
        anchored_elements,
        supported_elements,
        error_count: errors.len(),
        warning_count: warnings.len(),
        errors,
        warnings,
    }
}

/// Parses a YAML `.debim` manifest string and runs the physics load-path check.
pub fn physics_check_yaml(
    yaml_str: &str,
    manifest_path: Option<&str>,
    opts: &PhysicsOptions,
) -> Result<PhysicsReport, String> {
    let manifest: crate::ast::ProjectManifest =
        serde_yaml::from_str(yaml_str).map_err(|e| format!("YAML parse error: {e}"))?;
    let mut layer_by_tag: HashMap<String, String> = HashMap::new();
    if let Ok(val) = serde_yaml::from_str::<serde_yaml::Value>(yaml_str) {
        if let Some(elems) = val.get("elements").and_then(|v| v.as_sequence()) {
            for el in elems {
                if let (Some(tag), Some(layer)) = (
                    el.get("tag").and_then(|v| v.as_str()),
                    el.get("layer").and_then(|v| v.as_str()),
                ) {
                    layer_by_tag.insert(tag.to_string(), layer.to_string());
                }
            }
        }
    }
    let resolved = resolve_manifest(&manifest);
    Ok(run_physics_check_with_layers(&resolved, manifest_path, opts, &layer_by_tag))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_grounded_column_and_beam_pass() {
        let yaml = r#"
project: { id: P-1, name: Physics OK }
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
    - { id: L2, name: Upper, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { A: 0.0, B: 4.0 }
  axes_y: { "1": 0.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { shape: BOX, width: 0.3, depth: 0.3 }
    placement: { grid: ["A", "1"], base_storey: L1 }
  - class: IfcColumn
    tag: C2
    profile: { shape: BOX, width: 0.3, depth: 0.3 }
    placement: { grid: ["B", "1"], base_storey: L1 }
  - class: IfcBeam
    tag: B1
    profile: { shape: BOX, width: 0.2, depth: 0.4 }
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L2 }
"#;
        let report = physics_check_yaml(yaml, None, &PhysicsOptions::default()).unwrap();
        assert!(report.valid, "Expected valid, got: {:?}", report.errors);
        assert_eq!(report.error_count, 0);
        assert_eq!(report.anchored_count, 2);
        assert_eq!(report.supported_count, 3);
    }

    #[test]
    fn test_floating_column_detected() {
        let yaml = r#"
project: { id: P-2, name: Floating }
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
    - { id: L2, name: Upper, elevation: 3.0, height: 3.0 }
grids:
  axes_x: { A: 0.0, B: 5.0 }
  axes_y: { "1": 0.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { shape: BOX, width: 0.3, depth: 0.3 }
    placement: { grid: ["A", "1"], base_storey: L1 }
  - class: IfcColumn
    tag: C_FLOAT
    profile: { shape: BOX, width: 0.3, depth: 0.3 }
    placement: { grid: ["B", "1"], base_storey: L2, offset_base: [0.0, 0.0, 1.5] }
"#;
        let report = physics_check_yaml(yaml, None, &PhysicsOptions::default()).unwrap();
        assert!(!report.valid);
        assert_eq!(report.error_count, 1);
        assert_eq!(report.errors[0].code, "E501_FLOATING_ELEMENT");
        assert_eq!(report.errors[0].tag, "C_FLOAT");
    }
}
