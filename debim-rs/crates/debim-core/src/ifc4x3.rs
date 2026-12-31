//! Pure-Rust IFC4X3 civil alignment STEP writer (`ISO-10303-21`).
//!
//! Supports horizontal alignments (`LINE`, `CIRCULARARC`, `CLOTHOID`),
//! vertical profiles (`LINE`, `PARABOLA`, `CIRCULARARC`), exact station
//! evaluation `(x, y, z, tangent_rad)`, and native IFC4X3 entities including
//! `IfcRoad`, `IfcAlignment`, `IfcAlignmentHorizontal`, `IfcAlignmentVertical`,
//! `IfcAlignmentSegment`, `IfcPointByDistanceExpression`,
//! `IfcAxis2PlacementLinear`, and `IfcLinearPlacement`.

use serde::{Deserialize, Serialize};
use std::fmt::Write;

fn default_project_name() -> String {
    "Civil Alignment Project".to_string()
}

fn default_alignment_name() -> String {
    "Main Alignment".to_string()
}

fn default_road_name() -> String {
    "Main Road".to_string()
}

fn default_site_name() -> String {
    "Default Site".to_string()
}

fn default_station_element_class() -> String {
    "IfcBuiltElementProxy".to_string()
}

fn default_sample_step() -> f64 {
    10.0
}

/// Horizontal alignment segment type matching IFC4X3 `IfcAlignmentHorizontalSegmentTypeEnum`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum HorizontalSegmentType {
    #[default]
    Line,
    #[serde(alias = "ARC", alias = "circular_arc", alias = "CircularArc")]
    CircularArc,
    #[serde(alias = "SPIRAL", alias = "clothoid", alias = "Clothoid")]
    Clothoid,
}

impl HorizontalSegmentType {
    fn as_ifc_enum(self) -> &'static str {
        match self {
            Self::Line => "LINE",
            Self::CircularArc => "CIRCULARARC",
            Self::Clothoid => "CLOTHOID",
        }
    }
}

/// Vertical alignment segment type matching IFC4X3 `IfcAlignmentVerticalSegmentTypeEnum`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum VerticalSegmentType {
    #[default]
    #[serde(alias = "CONSTANTGRADIENT", alias = "line", alias = "Line")]
    Line,
    #[serde(alias = "PARABOLICARC", alias = "parabola", alias = "Parabola")]
    Parabola,
    #[serde(alias = "ARC", alias = "circular_arc", alias = "CircularArc")]
    CircularArc,
}

impl VerticalSegmentType {
    fn as_ifc_enum(self) -> &'static str {
        match self {
            Self::Line => "CONSTANTGRADIENT",
            Self::Parabola => "PARABOLICARC",
            Self::CircularArc => "ARC",
        }
    }
}

/// Declarative specification of a horizontal alignment segment.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HorizontalSegmentSpec {
    #[serde(default, alias = "type")]
    pub segment_type: HorizontalSegmentType,
    #[serde(default)]
    pub start_point: [f64; 2],
    /// Start tangent heading angle in radians (CCW from +X).
    #[serde(default)]
    pub start_direction: f64,
    /// Start radius of curvature in metres (`None` or `0.0` denotes straight / infinite radius).
    #[serde(default)]
    pub start_radius_of_curvature: Option<f64>,
    /// End radius of curvature in metres (`None` or `0.0` denotes straight / infinite radius).
    #[serde(default)]
    pub end_radius_of_curvature: Option<f64>,
    /// Segment arc length along the horizontal curve in metres.
    pub segment_length: f64,
    /// Optional clothoid parameter `A` where `A^2 = R * L`.
    #[serde(default)]
    pub clothoid_constant: Option<f64>,
    #[serde(default)]
    pub start_tag: Option<String>,
    #[serde(default)]
    pub end_tag: Option<String>,
}

/// Declarative specification of a vertical alignment segment.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VerticalSegmentSpec {
    #[serde(default, alias = "type")]
    pub segment_type: VerticalSegmentType,
    /// Station / distance along the horizontal alignment where this segment starts (m).
    #[serde(default)]
    pub start_dist_along: f64,
    /// Horizontal projection length of this vertical segment (m).
    pub horizontal_length: f64,
    /// Elevation at `start_dist_along` (m).
    #[serde(default)]
    pub start_height: f64,
    /// Starting slope `dz/ds` (ratio, e.g. `0.02` for +2%).
    #[serde(default)]
    pub start_gradient: f64,
    /// Ending slope `dz/ds` for parabolic transitions.
    #[serde(default)]
    pub end_gradient: Option<f64>,
    /// Vertical radius of curvature (m) for `CircularArc` segments.
    #[serde(default)]
    pub radius_of_curvature: Option<f64>,
    #[serde(default)]
    pub start_tag: Option<String>,
    #[serde(default)]
    pub end_tag: Option<String>,
}

/// Linearly placed station marker or element along an alignment.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StationElementSpec {
    pub name: String,
    #[serde(default)]
    pub tag: Option<String>,
    /// IFC4X3 product entity class name (e.g. `IfcSign`, `IfcVirtualElement`, `IfcBuiltElementProxy`).
    #[serde(default = "default_station_element_class")]
    pub ifc_class: String,
    /// Distance along the alignment directrix (m).
    pub distance_along: f64,
    /// Lateral offset perpendicular to the tangent (+left in plan) (m).
    #[serde(default)]
    pub offset_lateral: f64,
    /// Vertical offset above/below the alignment elevation (m).
    #[serde(default)]
    pub offset_vertical: f64,
    /// Additional longitudinal offset along the tangent (m).
    #[serde(default)]
    pub offset_longitudinal: f64,
    #[serde(default)]
    pub description: Option<String>,
}

/// Top-level civil alignment specification for pure-Rust IFC4X3 export.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AlignmentSpec {
    #[serde(default = "default_project_name")]
    pub project_name: String,
    #[serde(default = "default_alignment_name")]
    pub name: String,
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default = "default_road_name")]
    pub road_name: String,
    #[serde(default = "default_site_name")]
    pub site_name: String,
    #[serde(default)]
    pub predefined_type: Option<String>,
    #[serde(default)]
    pub horizontal_segments: Vec<HorizontalSegmentSpec>,
    #[serde(default)]
    pub vertical_segments: Vec<VerticalSegmentSpec>,
    #[serde(default)]
    pub station_elements: Vec<StationElementSpec>,
    /// Directrix polyline discretization spacing in metres.
    #[serde(default = "default_sample_step")]
    pub sample_step: f64,
}

impl Default for AlignmentSpec {
    fn default() -> Self {
        Self {
            project_name: default_project_name(),
            name: default_alignment_name(),
            description: None,
            road_name: default_road_name(),
            site_name: default_site_name(),
            predefined_type: None,
            horizontal_segments: Vec::new(),
            vertical_segments: Vec::new(),
            station_elements: Vec::new(),
            sample_step: default_sample_step(),
        }
    }
}

/// Numerically integrates position `(x, y)` and heading `theta` (radians)
/// along a clothoid spiral segment using midpoint quadrature.
///
/// Mirrors `src/debim/civil/alignment_sweeper.py::numerical_integration_clothoid`:
/// - `kappa(s) = kappa0 + (kappa1 - kappa0) * (s / length)`
/// - `theta(s) = theta0 + kappa0 * s + (kappa1 - kappa0) * s^2 / (2 * length)`
pub fn numerical_integration_clothoid(
    x0: f64,
    y0: f64,
    theta0: f64,
    kappa0: f64,
    kappa1: f64,
    length: f64,
    s_eval: f64,
    n_steps: usize,
) -> (f64, f64, f64) {
    if s_eval <= 0.0 {
        return (x0, y0, theta0);
    }

    let steps = n_steps.max(1);
    let ds = s_eval / steps as f64;
    let mut curr_x = x0;
    let mut curr_y = y0;

    let heading = |s_val: f64| -> f64 {
        if length > 1e-9 {
            theta0 + kappa0 * s_val + (kappa1 - kappa0) * s_val * s_val / (2.0 * length)
        } else {
            theta0 + kappa0 * s_val
        }
    };

    for i in 0..steps {
        let s_mid = (i as f64 + 0.5) * ds;
        let th_mid = heading(s_mid);
        curr_x += th_mid.cos() * ds;
        curr_y += th_mid.sin() * ds;
    }

    (curr_x, curr_y, heading(s_eval))
}

impl AlignmentSpec {
    /// Total horizontal length of the alignment in metres.
    pub fn total_length(&self) -> f64 {
        self.horizontal_segments
            .iter()
            .map(|s| s.segment_length.max(0.0))
            .sum()
    }

    /// Evaluates 2D horizontal position `(x, y)` and tangent heading `theta` (radians) at `station`.
    pub fn evaluate_horizontal(&self, station: f64) -> (f64, f64, f64) {
        let Some(last_seg) = self.horizontal_segments.last() else {
            return (0.0, 0.0, 0.0);
        };

        let mut cum_len = 0.0;
        let last_idx = self.horizontal_segments.len() - 1;

        for (idx, seg) in self.horizontal_segments.iter().enumerate() {
            let seg_len = seg.segment_length.max(0.0);
            if station <= cum_len + seg_len || idx == last_idx {
                let s_local = (station - cum_len).clamp(0.0, seg_len);
                let [st_x, st_y] = seg.start_point;
                let th0 = seg.start_direction;

                return match seg.segment_type {
                    HorizontalSegmentType::Line => (
                        st_x + s_local * th0.cos(),
                        st_y + s_local * th0.sin(),
                        th0,
                    ),
                    HorizontalSegmentType::CircularArc => {
                        let r = seg.start_radius_of_curvature.unwrap_or(0.0);
                        if r.abs() < 1e-6 {
                            (
                                st_x + s_local * th0.cos(),
                                st_y + s_local * th0.sin(),
                                th0,
                            )
                        } else {
                            let kappa = 1.0 / r;
                            let heading = th0 + kappa * s_local;
                            let x = st_x + (heading.sin() - th0.sin()) / kappa;
                            let y = st_y + (-heading.cos() + th0.cos()) / kappa;
                            (x, y, heading)
                        }
                    }
                    HorizontalSegmentType::Clothoid => {
                        let r0 = seg.start_radius_of_curvature.unwrap_or(0.0);
                        let r1 = seg.end_radius_of_curvature.unwrap_or(0.0);
                        let k0 = if r0.abs() > 1e-6 { 1.0 / r0 } else { 0.0 };
                        let k1 = if r1.abs() > 1e-6 { 1.0 / r1 } else { 0.0 };
                        numerical_integration_clothoid(st_x, st_y, th0, k0, k1, seg_len, s_local, 20)
                    }
                };
            }
            cum_len += seg_len;
        }

        let [st_x, st_y] = last_seg.start_point;
        let th0 = last_seg.start_direction;
        let s_local = last_seg.segment_length.max(0.0);
        (
            st_x + s_local * th0.cos(),
            st_y + s_local * th0.sin(),
            th0,
        )
    }

    /// Evaluates vertical elevation `z` (m) and slope `dz/ds` at `station`.
    pub fn evaluate_vertical(&self, station: f64) -> (f64, f64) {
        let Some(last_v) = self.vertical_segments.last() else {
            return (0.0, 0.0);
        };

        let last_idx = self.vertical_segments.len() - 1;
        for (idx, seg) in self.vertical_segments.iter().enumerate() {
            let s_start = seg.start_dist_along;
            let h_len = seg.horizontal_length.max(0.0);
            if station <= s_start + h_len || idx == last_idx {
                let s_local = (station - s_start).clamp(0.0, h_len);
                let g1 = seg.start_gradient;
                let z0 = seg.start_height;

                return match seg.segment_type {
                    VerticalSegmentType::Line => (z0 + g1 * s_local, g1),
                    VerticalSegmentType::Parabola => {
                        let g2 = seg.end_gradient.unwrap_or(g1);
                        if h_len > 1e-6 {
                            let grad = g1 + (g2 - g1) * (s_local / h_len);
                            let z = z0 + g1 * s_local + (g2 - g1) * s_local * s_local / (2.0 * h_len);
                            (z, grad)
                        } else {
                            (z0 + g1 * s_local, g1)
                        }
                    }
                    VerticalSegmentType::CircularArc => {
                        let r_v = seg.radius_of_curvature.unwrap_or(1000.0);
                        let r_safe = if r_v.abs() < 1e-6 { 1000.0 } else { r_v };
                        let grad = g1 + s_local / r_safe;
                        let z = z0 + g1 * s_local + s_local * s_local / (2.0 * r_safe);
                        (z, grad)
                    }
                };
            }
        }

        (
            last_v.start_height + last_v.start_gradient * last_v.horizontal_length.max(0.0),
            last_v.start_gradient,
        )
    }

    /// Evaluates world coordinates and horizontal tangent angle `(x, y, z, tangent_rad)` at `station`.
    pub fn evaluate_station(&self, station: f64) -> (f64, f64, f64, f64) {
        let (x, y, tangent_rad) = self.evaluate_horizontal(station);
        let (z, _grad) = self.evaluate_vertical(station);
        (x, y, z, tangent_rad)
    }

    /// Evaluates world coordinates `(x, y, z, tangent_rad)` applying lateral, vertical, and longitudinal offsets.
    pub fn evaluate_station_with_offsets(
        &self,
        distance_along: f64,
        offset_lateral: f64,
        offset_vertical: f64,
        offset_longitudinal: f64,
    ) -> (f64, f64, f64, f64) {
        let (x, y, z, th) = self.evaluate_station(distance_along + offset_longitudinal);
        let nx = -th.sin();
        let ny = th.cos();
        (x + offset_lateral * nx, y + offset_lateral * ny, z + offset_vertical, th)
    }
}

/// Evaluates world `(x, y, z, tangent_rad)` at `station` along `spec`.
pub fn evaluate_alignment_station(spec: &AlignmentSpec, station: f64) -> (f64, f64, f64, f64) {
    spec.evaluate_station(station)
}

/// Generates a deterministic, collision-free 22-character IFC base64 GUID.
fn make_ifc_guid(counter: usize) -> String {
    const CHARS: &[u8] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$";
    let mut x = (counter as u64).wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut s = String::with_capacity(22);
    s.push(CHARS[(x & 0x3) as usize] as char);
    for _ in 0..21 {
        x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        x = x ^ (x >> 31);
        s.push(CHARS[(x & 0x3F) as usize] as char);
    }
    s
}

fn escape_step_str(s: &str) -> String {
    s.replace('\'', "''")
}

fn fmt_opt_str(opt: &Option<String>) -> String {
    match opt {
        Some(s) => format!("'{}'", escape_step_str(s)),
        None => "$".to_string(),
    }
}

fn fmt_opt_f64(opt: Option<f64>) -> String {
    match opt {
        Some(v) => format!("{:.6}", v),
        None => "$".to_string(),
    }
}

fn sanitize_ifc_class(cls: &str) -> &'static str {
    match cls.trim().to_ascii_uppercase().as_str() {
        "IFCSIGN" => "IFCSIGN",
        "IFCVIRTUALELEMENT" => "IFCVIRTUALELEMENT",
        "IFCROADPART" => "IFCROADPART",
        "IFCBUILDINGELEMENTPROXY" | "IFCBUILTELEMENTPROXY" => "IFCBUILTELEMENTPROXY",
        _ => "IFCBUILTELEMENTPROXY",
    }
}

/// Compiles an [`AlignmentSpec`] into a pure-Rust ISO 10303-21 `IFC4X3` STEP string.
pub fn compile_alignment_ifc4x3(spec: &AlignmentSpec) -> String {
    let mut out = String::with_capacity(16384);
    let mut id: usize = 1;
    let mut guid_counter: usize = 1;
    let mut next_guid = || {
        let g = make_ifc_guid(guid_counter);
        guid_counter += 1;
        g
    };
    let mut next_id = || {
        let cur = id;
        id += 1;
        cur
    };

    let proj_name = escape_step_str(&spec.project_name);
    let align_name = escape_step_str(&spec.name);
    let road_name = escape_step_str(&spec.road_name);
    let site_name = escape_step_str(&spec.site_name);

    // STEP Header
    out.push_str("ISO-10303-21;\nHEADER;\n");
    out.push_str("FILE_DESCRIPTION(('ViewDefinition [Alignment-basedReferenceView]'),'2;1');\n");
    let _ = writeln!(
        out,
        "FILE_NAME('{}.ifc','2026-12-31T00:00:00',('deBIM Rust Core'),('deBIM'),'debim-rs 2.0.0','debim-rs','');",
        proj_name
    );
    out.push_str("FILE_SCHEMA(('IFC4X3'));\nENDSEC;\nDATA;\n");

    // Preamble: OwnerHistory, Units, Context
    let org_id = next_id();
    let _ = writeln!(out, "#{}=IFCORGANIZATION($,'deBIM Team',$,$,$);", org_id);

    let app_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCAPPLICATION(#{},'2.0.0','debim','debim-rs');",
        app_id, org_id
    );

    let person_id = next_id();
    let _ = writeln!(out, "#{}=IFCPERSON($,'Engineer',$,$,$,$,$,$);", person_id);

    let person_org_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCPERSONANDORGANIZATION(#{},#{},$);",
        person_org_id, person_id, org_id
    );

    let owner_hist_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCOWNERHISTORY(#{},#{},$,.ADDED.,$,$,$,0);",
        owner_hist_id, person_org_id, app_id
    );

    let unit_l = next_id();
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);", unit_l);
    let unit_a = next_id();
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);", unit_a);
    let unit_v = next_id();
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);", unit_v);
    let unit_ang = next_id();
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.);", unit_ang);
    let units_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCUNITASSIGNMENT((#{},#{},#{},#{}));",
        units_id, unit_l, unit_a, unit_v, unit_ang
    );

    let dir_z = next_id();
    let _ = writeln!(out, "#{}=IFCDIRECTION((0.,0.,1.));", dir_z);
    let dir_x = next_id();
    let _ = writeln!(out, "#{}=IFCDIRECTION((1.,0.,0.));", dir_x);
    let pt_orig = next_id();
    let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,0.));", pt_orig);
    let axis3d = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});",
        axis3d, pt_orig, dir_z, dir_x
    );

    let ctx_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{},$);",
        ctx_id, axis3d
    );

    // Spatial Hierarchy: IfcProject -> IfcSite -> IfcRoad
    let proj_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCPROJECT('{}',#{},'{}',$,$,$,$,(#{}),#{});",
        proj_id,
        next_guid(),
        owner_hist_id,
        proj_name,
        ctx_id,
        units_id
    );

    let site_loc = next_id();
    let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", site_loc, axis3d);
    let site_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCSITE('{}',#{},'{}',$,$,#{},$,$,.ELEMENT.,$,$,$,$,$);",
        site_id,
        next_guid(),
        owner_hist_id,
        site_name,
        site_loc
    );

    let road_loc = next_id();
    let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", road_loc, site_loc, axis3d);
    let road_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCROAD('{}',#{},'{}',$,$,#{},$,$,.ELEMENT.,$);",
        road_id,
        next_guid(),
        owner_hist_id,
        road_name,
        road_loc
    );

    let rel_proj_site = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCRELAGGREGATES('{}',#{},'ProjectSite',$,#{},(#{}));",
        rel_proj_site,
        next_guid(),
        owner_hist_id,
        proj_id,
        site_id
    );

    let rel_site_road = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCRELAGGREGATES('{}',#{},'SiteRoad',$,#{},(#{}));",
        rel_site_road,
        next_guid(),
        owner_hist_id,
        site_id,
        road_id
    );

    // Sample 3D directrix curve polyline
    let total_len = spec.total_length();
    let step = if spec.sample_step > 1e-3 {
        spec.sample_step
    } else {
        default_sample_step()
    };
    let n_samples = if total_len > 1e-6 {
        ((total_len / step).ceil() as usize + 1).max(2)
    } else {
        2
    };
    let actual_step = if total_len > 1e-6 {
        total_len / (n_samples - 1) as f64
    } else {
        0.0
    };

    let mut directrix_pt_ids = Vec::with_capacity(n_samples);
    for i in 0..n_samples {
        let s = (i as f64 * actual_step).min(total_len);
        let (x, y, z, _th) = spec.evaluate_station(s);
        let pid = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCCARTESIANPOINT(({:.6},{:.6},{:.6}));",
            pid, x, y, z
        );
        directrix_pt_ids.push(pid);
    }

    let directrix_refs: Vec<String> = directrix_pt_ids.iter().map(|p| format!("#{}", p)).collect();
    let directrix_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCPOLYLINE(({}));",
        directrix_id,
        directrix_refs.join(",")
    );

    let align_shape_rep = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCSHAPEREPRESENTATION(#{},'Axis','Curve3D',(#{}));",
        align_shape_rep, ctx_id, directrix_id
    );
    let align_prod_shape = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));",
        align_prod_shape, align_shape_rep
    );

    let align_loc = next_id();
    let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", align_loc, road_loc, axis3d);

    let align_predef = match spec.predefined_type.as_deref() {
        Some(p) if !p.trim().is_empty() => format!(".{}.", p.trim().to_ascii_uppercase()),
        _ => "$".to_string(),
    };
    let align_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCALIGNMENT('{}',#{},'{}',{},{},#{},#{},{});",
        align_id,
        next_guid(),
        owner_hist_id,
        align_name,
        fmt_opt_str(&spec.description),
        "$",
        align_loc,
        align_prod_shape,
        align_predef
    );

    // Contain alignment inside IfcRoad
    let rel_contain_align = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCRELCONTAINEDINSPATIALSTRUCTURE('{}',#{},'RoadAlignment',$,(#{}),#{});",
        rel_contain_align,
        next_guid(),
        owner_hist_id,
        align_id,
        road_id
    );

    // Horizontal alignment & segments
    let horiz_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCALIGNMENTHORIZONTAL('{}',#{},'{} Horizontal',$,$,$,$);",
        horiz_id,
        next_guid(),
        owner_hist_id,
        align_name
    );

    let mut horiz_seg_ids = Vec::with_capacity(spec.horizontal_segments.len());
    for (idx, seg) in spec.horizontal_segments.iter().enumerate() {
        let sp_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCCARTESIANPOINT(({:.6},{:.6}));",
            sp_id, seg.start_point[0], seg.start_point[1]
        );
        let h_design_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCALIGNMENTHORIZONTALSEGMENT({},{},#{},{:.6},{},{},{:.6},$,.{}.);",
            h_design_id,
            fmt_opt_str(&seg.start_tag),
            fmt_opt_str(&seg.end_tag),
            sp_id,
            seg.start_direction,
            fmt_opt_f64(seg.start_radius_of_curvature),
            fmt_opt_f64(seg.end_radius_of_curvature),
            seg.segment_length,
            seg.segment_type.as_ifc_enum()
        );
        let seg_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCALIGNMENTSEGMENT('{}',#{},'H-SEG-{}',$,$,$,$,#{});",
            seg_id,
            next_guid(),
            owner_hist_id,
            idx + 1,
            h_design_id
        );
        horiz_seg_ids.push(seg_id);
    }

    if !horiz_seg_ids.is_empty() {
        let refs: Vec<String> = horiz_seg_ids.iter().map(|s| format!("#{}", s)).collect();
        let rel_h_segs = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCRELNESTS('{}',#{},'HorizontalSegments',$,#{},({}));",
            rel_h_segs,
            next_guid(),
            owner_hist_id,
            horiz_id,
            refs.join(",")
        );
    }

    // Vertical alignment & segments
    let vert_id = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCALIGNMENTVERTICAL('{}',#{},'{} Vertical',$,$,$,$);",
        vert_id,
        next_guid(),
        owner_hist_id,
        align_name
    );

    let mut vert_seg_ids = Vec::with_capacity(spec.vertical_segments.len());
    for (idx, seg) in spec.vertical_segments.iter().enumerate() {
        let v_design_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCALIGNMENTVERTICALSEGMENT({},{},{:.6},{:.6},{:.6},{:.6},{},{},.{}.);",
            v_design_id,
            fmt_opt_str(&seg.start_tag),
            fmt_opt_str(&seg.end_tag),
            seg.start_dist_along,
            seg.horizontal_length,
            seg.start_height,
            seg.start_gradient,
            fmt_opt_f64(seg.end_gradient),
            fmt_opt_f64(seg.radius_of_curvature),
            seg.segment_type.as_ifc_enum()
        );
        let seg_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCALIGNMENTSEGMENT('{}',#{},'V-SEG-{}',$,$,$,$,#{});",
            seg_id,
            next_guid(),
            owner_hist_id,
            idx + 1,
            v_design_id
        );
        vert_seg_ids.push(seg_id);
    }

    if !vert_seg_ids.is_empty() {
        let refs: Vec<String> = vert_seg_ids.iter().map(|s| format!("#{}", s)).collect();
        let rel_v_segs = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCRELNESTS('{}',#{},'VerticalSegments',$,#{},({}));",
            rel_v_segs,
            next_guid(),
            owner_hist_id,
            vert_id,
            refs.join(",")
        );
    }

    // Nest Horizontal & Vertical alignments under IfcAlignment
    let rel_nest_align = next_id();
    let _ = writeln!(
        out,
        "#{}=IFCRELNESTS('{}',#{},'AlignmentLayouts',$,#{},(#{},#{}));",
        rel_nest_align,
        next_guid(),
        owner_hist_id,
        align_id,
        horiz_id,
        vert_id
    );

    // Station elements placed with IfcPointByDistanceExpression + IfcAxis2PlacementLinear + IfcLinearPlacement
    let mut station_el_ids = Vec::with_capacity(spec.station_elements.len());
    for elem in &spec.station_elements {
        let (wx, wy, wz, th) = spec.evaluate_station_with_offsets(
            elem.distance_along,
            elem.offset_lateral,
            elem.offset_vertical,
            elem.offset_longitudinal,
        );
        let (_z, grad) = spec.evaluate_vertical(elem.distance_along + elem.offset_longitudinal);
        let pitch = grad.atan();

        let tx = th.cos() * pitch.cos();
        let ty = th.sin() * pitch.cos();
        let tz = pitch.sin();
        let t_len = (tx * tx + ty * ty + tz * tz).sqrt();
        let (tx, ty, tz) = if t_len > 1e-9 {
            (tx / t_len, ty / t_len, tz / t_len)
        } else {
            (1.0, 0.0, 0.0)
        };

        let dist_expr_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCPOINTBYDISTANCEEXPRESSION(IFCLENGTHMEASURE({:.6}),{:.6},{:.6},{:.6},#{});",
            dist_expr_id,
            elem.distance_along,
            elem.offset_lateral,
            elem.offset_vertical,
            elem.offset_longitudinal,
            directrix_id
        );

        let ref_dir_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCDIRECTION(({:.6},{:.6},{:.6}));",
            ref_dir_id, tx, ty, tz
        );

        let axis_lin_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCAXIS2PLACEMENTLINEAR(#{},#{},#{});",
            axis_lin_id, dist_expr_id, dir_z, ref_dir_id
        );

        // Provide equivalent Cartesian fallback position on IfcLinearPlacement
        let cart_pt_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCCARTESIANPOINT(({:.6},{:.6},{:.6}));",
            cart_pt_id, wx, wy, wz
        );
        let cart_dir_x_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCDIRECTION(({:.6},{:.6},0.));",
            cart_dir_x_id,
            th.cos(),
            th.sin()
        );
        let cart_ax_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});",
            cart_ax_id, cart_pt_id, dir_z, cart_dir_x_id
        );

        let lin_pl_id = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCLINEARPLACEMENT(#{},#{},#{});",
            lin_pl_id, align_loc, axis_lin_id, cart_ax_id
        );

        let ifc_cls = sanitize_ifc_class(&elem.ifc_class);
        let el_id = next_id();
        let _ = writeln!(
            out,
            "#{}={}('{}',#{},'{}',{},$,#{},$,{},$);",
            el_id,
            ifc_cls,
            next_guid(),
            owner_hist_id,
            escape_step_str(&elem.name),
            fmt_opt_str(&elem.description),
            lin_pl_id,
            fmt_opt_str(&elem.tag)
        );
        station_el_ids.push(el_id);
    }

    if !station_el_ids.is_empty() {
        let refs: Vec<String> = station_el_ids.iter().map(|e| format!("#{}", e)).collect();
        let rel_station = next_id();
        let _ = writeln!(
            out,
            "#{}=IFCRELCONTAINEDINSPATIALSTRUCTURE('{}',#{},'RoadStationElements',$,({}),#{});",
            rel_station,
            next_guid(),
            owner_hist_id,
            refs.join(","),
            road_id
        );
    }

    out.push_str("ENDSEC;\nEND-ISO-10303-21;\n");
    out
}

/// Parses a YAML string into an [`AlignmentSpec`] and compiles it to an `IFC4X3` STEP string.
pub fn compile_alignment_yaml_to_ifc4x3(yaml_str: &str) -> Result<String, String> {
    let spec: AlignmentSpec =
        serde_yaml::from_str(yaml_str).map_err(|e| format!("Invalid alignment YAML: {}", e))?;
    Ok(compile_alignment_ifc4x3(&spec))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::{HashMap, HashSet};
    use std::f64::consts::FRAC_PI_2;

    fn sample_spec() -> AlignmentSpec {
        // Straight 100m along +X, then 90-degree CCW circular arc of radius 50m (length = pi * 50 / 2)
        let arc_len = FRAC_PI_2 * 50.0;
        AlignmentSpec {
            project_name: "Highway Test".to_string(),
            name: "SH-01".to_string(),
            description: Some("Test civil alignment".to_string()),
            road_name: "Main Carriageway".to_string(),
            site_name: "Corridor Site".to_string(),
            predefined_type: Some("USERDEFINED".to_string()),
            horizontal_segments: vec![
                HorizontalSegmentSpec {
                    segment_type: HorizontalSegmentType::Line,
                    start_point: [0.0, 0.0],
                    start_direction: 0.0,
                    start_radius_of_curvature: None,
                    end_radius_of_curvature: None,
                    segment_length: 100.0,
                    clothoid_constant: None,
                    start_tag: Some("STA 0+000".to_string()),
                    end_tag: Some("STA 0+100".to_string()),
                },
                HorizontalSegmentSpec {
                    segment_type: HorizontalSegmentType::CircularArc,
                    start_point: [100.0, 0.0],
                    start_direction: 0.0,
                    start_radius_of_curvature: Some(50.0),
                    end_radius_of_curvature: Some(50.0),
                    segment_length: arc_len,
                    clothoid_constant: None,
                    start_tag: Some("PC".to_string()),
                    end_tag: Some("PT".to_string()),
                },
            ],
            vertical_segments: vec![
                VerticalSegmentSpec {
                    segment_type: VerticalSegmentType::Line,
                    start_dist_along: 0.0,
                    horizontal_length: 100.0,
                    start_height: 10.0,
                    start_gradient: 0.02,
                    end_gradient: None,
                    radius_of_curvature: None,
                    start_tag: Some("PVI-0".to_string()),
                    end_tag: None,
                },
                VerticalSegmentSpec {
                    segment_type: VerticalSegmentType::Parabola,
                    start_dist_along: 100.0,
                    horizontal_length: 80.0,
                    start_height: 12.0,
                    start_gradient: 0.02,
                    end_gradient: Some(-0.02),
                    radius_of_curvature: None,
                    start_tag: Some("BVC".to_string()),
                    end_tag: Some("EVC".to_string()),
                },
            ],
            station_elements: vec![
                StationElementSpec {
                    name: "KM Post 0+050".to_string(),
                    tag: Some("KM-050".to_string()),
                    ifc_class: "IfcSign".to_string(),
                    distance_along: 50.0,
                    offset_lateral: 4.5,
                    offset_vertical: 0.5,
                    offset_longitudinal: 0.0,
                    description: Some("Right-of-way marker".to_string()),
                },
                StationElementSpec {
                    name: "Light Pole 0+120".to_string(),
                    tag: Some("LP-120".to_string()),
                    ifc_class: "IfcBuiltElementProxy".to_string(),
                    distance_along: 120.0,
                    offset_lateral: -3.5,
                    offset_vertical: 0.0,
                    offset_longitudinal: 0.0,
                    description: None,
                },
            ],
            sample_step: 25.0,
        }
    }

    fn verify_step_entity_ids(step: &str) {
        let mut defined: HashSet<usize> = HashSet::new();
        let mut in_data = false;
        let mut data_lines: Vec<&str> = Vec::new();

        for line in step.lines() {
            let trimmed = line.trim();
            if trimmed == "DATA;" {
                in_data = true;
                continue;
            }
            if trimmed == "ENDSEC;" && in_data {
                break;
            }
            if in_data && !trimmed.is_empty() {
                assert!(trimmed.starts_with('#'), "DATA line must start with '#': {}", trimmed);
                let eq_pos = trimmed.find('=').expect("DATA line must contain '='");
                let id_num: usize = trimmed[1..eq_pos]
                    .parse()
                    .expect("Entity ID must be numeric");
                assert!(
                    defined.insert(id_num),
                    "Duplicate entity definition #{}",
                    id_num
                );
                data_lines.push(&trimmed[eq_pos + 1..]);
            }
        }

        assert!(!defined.is_empty(), "DATA section must not be empty");

        // Parse every #id reference in RHS, ignoring single-quoted string literals.
        for rhs in data_lines {
            let bytes = rhs.as_bytes();
            let mut i = 0;
            let mut in_str = false;
            while i < bytes.len() {
                if bytes[i] == b'\'' {
                    in_str = !in_str;
                    i += 1;
                    continue;
                }
                if !in_str && bytes[i] == b'#' {
                    let start = i + 1;
                    let mut end = start;
                    while end < bytes.len() && bytes[end].is_ascii_digit() {
                        end += 1;
                    }
                    assert!(end > start, "Malformed '#' reference in: {}", rhs);
                    let ref_id: usize = rhs[start..end].parse().unwrap();
                    assert!(
                        defined.contains(&ref_id),
                        "Dangling reference #{} in: {}",
                        ref_id,
                        rhs
                    );
                    i = end;
                    continue;
                }
                i += 1;
            }
        }
    }

    #[test]
    fn test_station_math_straight_and_arc() {
        let spec = sample_spec();

        // Start of straight segment
        let (x, y, z, th) = spec.evaluate_station(0.0);
        assert!((x - 0.0).abs() < 1e-6);
        assert!((y - 0.0).abs() < 1e-6);
        assert!((z - 10.0).abs() < 1e-6);
        assert!((th - 0.0).abs() < 1e-6);

        // Midpoint of straight segment (+2% gradient)
        let (x, y, z, th) = spec.evaluate_station(50.0);
        assert!((x - 50.0).abs() < 1e-6);
        assert!((y - 0.0).abs() < 1e-6);
        assert!((z - 11.0).abs() < 1e-6);
        assert!((th - 0.0).abs() < 1e-6);

        // End of 90-degree circular arc of radius 50m starting at (100, 0) heading 0
        // Center is (100, 50), so end is (150, 50) with heading pi/2
        let arc_end = 100.0 + FRAC_PI_2 * 50.0;
        let (x, y, _z, th) = spec.evaluate_station(arc_end);
        assert!((x - 150.0).abs() < 1e-5, "expected x=150, got {}", x);
        assert!((y - 50.0).abs() < 1e-5, "expected y=50, got {}", y);
        assert!((th - FRAC_PI_2).abs() < 1e-5, "expected th=pi/2, got {}", th);

        // Parabola peak at s_local = 40 (station = 140), gradient crosses 0
        let (z_peak, g_peak) = spec.evaluate_vertical(140.0);
        assert!((g_peak - 0.0).abs() < 1e-6);
        assert!((z_peak - 12.4).abs() < 1e-6);

        // Offset check on straight segment
        let (ox, oy, oz, oth) = spec.evaluate_station_with_offsets(50.0, 4.5, 0.5, 0.0);
        assert!((ox - 50.0).abs() < 1e-6);
        assert!((oy - 4.5).abs() < 1e-6);
        assert!((oz - 11.5).abs() < 1e-6);
        assert!((oth - 0.0).abs() < 1e-6);
    }

    #[test]
    fn test_clothoid_integration() {
        // Zero curvature degenerates to straight line along +X
        let (x, y, th) = numerical_integration_clothoid(0.0, 0.0, 0.0, 0.0, 0.0, 50.0, 50.0, 20);
        assert!((x - 50.0).abs() < 1e-6);
        assert!(y.abs() < 1e-6);
        assert!(th.abs() < 1e-6);

        // Transition from straight (k0=0) to R=100 (k1=0.01) over L=50m -> theta_end = 0.25 rad
        let (x, y, th) = numerical_integration_clothoid(0.0, 0.0, 0.0, 0.0, 0.01, 50.0, 50.0, 40);
        assert!(x > 49.0 && x < 50.0);
        assert!(y > 4.0 && y < 4.5);
        assert!((th - 0.25).abs() < 1e-6);
    }

    #[test]
    fn test_compile_alignment_ifc4x3_entities_and_refs() {
        let spec = sample_spec();
        let step = compile_alignment_ifc4x3(&spec);

        assert!(step.starts_with("ISO-10303-21;"));
        assert!(step.contains("FILE_SCHEMA(('IFC4X3'));"));
        assert!(step.contains("IFCPROJECT("));
        assert!(step.contains("IFCUNITASSIGNMENT("));
        assert!(step.contains("IFCSITE("));
        assert!(step.contains("IFCROAD("));
        assert!(step.contains("IFCALIGNMENT("));
        assert!(step.contains("IFCALIGNMENTHORIZONTAL("));
        assert!(step.contains("IFCALIGNMENTVERTICAL("));
        assert!(step.contains("IFCALIGNMENTSEGMENT("));
        assert!(step.contains("IFCALIGNMENTHORIZONTALSEGMENT("));
        assert!(step.contains("IFCALIGNMENTVERTICALSEGMENT("));
        assert!(step.contains("IFCPOINTBYDISTANCEEXPRESSION("));
        assert!(step.contains("IFCAXIS2PLACEMENTLINEAR("));
        assert!(step.contains("IFCLINEARPLACEMENT("));
        assert!(step.contains("IFCSIGN("));
        assert!(step.contains("IFCBUILTELEMENTPROXY("));
        assert!(step.ends_with("END-ISO-10303-21;\n"));

        verify_step_entity_ids(&step);
    }

    #[test]
    fn test_compile_alignment_yaml_to_ifc4x3() {
        let yaml = r#"
project_name: Rural Road 01
name: ALN-01
road_name: Road A
horizontal_segments:
  - segment_type: LINE
    start_point: [0.0, 0.0]
    start_direction: 0.0
    segment_length: 80.0
  - segment_type: CLOTHOID
    start_point: [80.0, 0.0]
    start_direction: 0.0
    start_radius_of_curvature: 0.0
    end_radius_of_curvature: 100.0
    segment_length: 40.0
vertical_segments:
  - segment_type: LINE
    start_dist_along: 0.0
    horizontal_length: 120.0
    start_height: 5.0
    start_gradient: 0.01
station_elements:
  - name: Culvert Marker
    ifc_class: IfcVirtualElement
    distance_along: 60.0
    offset_lateral: 3.0
"#;
        let step = compile_alignment_yaml_to_ifc4x3(yaml).expect("YAML compile must succeed");
        assert!(step.contains("FILE_SCHEMA(('IFC4X3'));"));
        assert!(step.contains("IFCALIGNMENT("));
        assert!(step.contains("IFCPOINTBYDISTANCEEXPRESSION("));
        assert!(step.contains("IFCVIRTUALELEMENT("));
        assert!(step.contains(".CLOTHOID."));
        verify_step_entity_ids(&step);

        // Ensure invalid YAML returns Err
        let err = compile_alignment_yaml_to_ifc4x3("horizontal_segments: [not_a_struct");
        assert!(err.is_err());

        // Sanity check unique entity count map
        let mut counts: HashMap<&str, usize> = HashMap::new();
        for line in step.lines() {
            if let Some(pos) = line.find('=') {
                if let Some(paren) = line[pos + 1..].find('(') {
                    *counts.entry(&line[pos + 1..pos + 1 + paren]).or_insert(0) += 1;
                }
            }
        }
        assert_eq!(counts.get("IFCALIGNMENT"), Some(&1));
        assert_eq!(counts.get("IFCROAD"), Some(&1));
        assert_eq!(counts.get("IFCPOINTBYDISTANCEEXPRESSION"), Some(&1));
    }
}
