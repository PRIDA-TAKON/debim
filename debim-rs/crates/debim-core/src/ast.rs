use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectUnits {
    #[serde(default = "default_meter")]
    pub length: String,
    #[serde(default = "default_sqm")]
    pub area: String,
    #[serde(default = "default_cum")]
    pub volume: String,
}

fn default_meter() -> String { "METER".to_string() }
fn default_sqm() -> String { "SQUARE_METER".to_string() }
fn default_cum() -> String { "CUBIC_METER".to_string() }

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectInfo {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub crs: Option<String>,
    #[serde(default)]
    pub units: ProjectUnits,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Storey {
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub elevation: f64,
    #[serde(default = "default_storey_height")]
    pub height: f64,
}

fn default_storey_height() -> f64 { 3.5 }

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SpatialStructure {
    #[serde(default)]
    pub storeys: Vec<Storey>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct RadialGrid {
    #[serde(default)]
    pub origin: [f64; 2],
    #[serde(default)]
    pub axes_r: HashMap<String, serde_json::Value>,
    #[serde(default)]
    pub axes_theta: HashMap<String, serde_json::Value>,
    #[serde(default)]
    pub sub_grids: Option<SubGrids>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SubGrids {
    #[serde(default)]
    pub axes_x: HashMap<String, serde_json::Value>,
    #[serde(default)]
    pub axes_y: HashMap<String, serde_json::Value>,
    #[serde(default)]
    pub axes_r: HashMap<String, serde_json::Value>,
    #[serde(default)]
    pub axes_theta: HashMap<String, serde_json::Value>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct Grids {
    #[serde(default)]
    pub axes_x: HashMap<String, f64>,
    #[serde(default)]
    pub axes_y: HashMap<String, f64>,
    #[serde(default)]
    pub sub_grids: Option<SubGrids>,
    #[serde(default)]
    pub radial: Option<RadialGrid>,
    #[serde(default)]
    pub radial_grids: HashMap<String, RadialGrid>,
}

impl RadialGrid {
    /// Resolve primary radial R axes (supports numeric values and axis arithmetic).
    pub fn resolved_main_axes_r(&self) -> HashMap<String, f64> {
        let empty = HashMap::new();
        merge_sub_axes(&empty, Some(&self.axes_r))
    }

    /// Resolve primary radial theta axes (supports numeric values and axis arithmetic).
    pub fn resolved_main_axes_theta(&self) -> HashMap<String, f64> {
        let empty = HashMap::new();
        merge_sub_axes(&empty, Some(&self.axes_theta))
    }

    /// Resolve radial R axes including `self.sub_grids` and optional global `sub_grids`.
    pub fn resolved_axes_r(&self, extra_sub: Option<&HashMap<String, serde_json::Value>>) -> HashMap<String, f64> {
        let main = self.resolved_main_axes_r();
        let with_local = merge_sub_axes(&main, self.sub_grids.as_ref().map(|sg| &sg.axes_r));
        merge_sub_axes(&with_local, extra_sub)
    }

    /// Resolve radial theta axes including `self.sub_grids` and optional global `sub_grids`.
    pub fn resolved_axes_theta(&self, extra_sub: Option<&HashMap<String, serde_json::Value>>) -> HashMap<String, f64> {
        let main = self.resolved_main_axes_theta();
        let with_local = merge_sub_axes(&main, self.sub_grids.as_ref().map(|sg| &sg.axes_theta));
        merge_sub_axes(&with_local, extra_sub)
    }
}

impl Grids {
    /// Merge main axes with resolved `sub_grids` (supports numbers or `"AXIS + offset"` expressions).
    pub fn merged_axes_x(&self) -> HashMap<String, f64> {
        merge_sub_axes(&self.axes_x, self.sub_grids.as_ref().map(|sg| &sg.axes_x))
    }

    /// Merge main axes with resolved `sub_grids` (supports numbers or `"AXIS + offset"` expressions).
    pub fn merged_axes_y(&self) -> HashMap<String, f64> {
        merge_sub_axes(&self.axes_y, self.sub_grids.as_ref().map(|sg| &sg.axes_y))
    }

    /// Resolve primary `radial` grid merged with `radial.sub_grids` and `grids.sub_grids`.
    pub fn merged_radial(&self) -> Option<([f64; 2], HashMap<String, f64>, HashMap<String, f64>)> {
        let extra_r = self.sub_grids.as_ref().map(|sg| &sg.axes_r);
        let extra_t = self.sub_grids.as_ref().map(|sg| &sg.axes_theta);
        if let Some(rg) = &self.radial {
            Some((
                rg.origin,
                rg.resolved_axes_r(extra_r),
                rg.resolved_axes_theta(extra_t),
            ))
        } else if self
            .sub_grids
            .as_ref()
            .map(|sg| !sg.axes_r.is_empty() || !sg.axes_theta.is_empty())
            .unwrap_or(false)
        {
            let empty = HashMap::new();
            Some((
                [0.0, 0.0],
                merge_sub_axes(&empty, extra_r),
                merge_sub_axes(&empty, extra_t),
            ))
        } else {
            None
        }
    }

    /// Resolve a named radial grid from `radial_grids`.
    pub fn merged_radial_named(&self, name: &str) -> Option<([f64; 2], HashMap<String, f64>, HashMap<String, f64>)> {
        self.radial_grids.get(name).map(|rg| {
            (
                rg.origin,
                rg.resolved_axes_r(None),
                rg.resolved_axes_theta(None),
            )
        })
    }
}

fn can_resolve_grid_value(val: &serde_json::Value, grid_axes: &HashMap<String, f64>) -> bool {
    if val.as_f64().is_some() {
        return true;
    }
    if let Some(s) = val.as_str() {
        let s_trim = s.trim();
        if grid_axes.contains_key(s_trim) || s_trim.parse::<f64>().is_ok() {
            return true;
        }
        if let Some((axis, offset_str)) = s_trim.split_once('+') {
            return grid_axes.contains_key(axis.trim()) && offset_str.trim().parse::<f64>().is_ok();
        }
        if let Some((axis, offset_str)) = s_trim.split_once('-') {
            let a = axis.trim();
            return !a.is_empty() && grid_axes.contains_key(a) && offset_str.trim().parse::<f64>().is_ok();
        }
    }
    false
}

fn merge_sub_axes(
    main: &HashMap<String, f64>,
    sub: Option<&HashMap<String, serde_json::Value>>,
) -> HashMap<String, f64> {
    let mut merged = main.clone();
    if let Some(sub_map) = sub {
        let mut pending: Vec<(&String, &serde_json::Value)> = sub_map.iter().collect();
        pending.sort_by(|a, b| a.0.cmp(b.0));
        while !pending.is_empty() {
            let mut next_pending = Vec::new();
            let mut progressed = false;
            for (k, v) in pending {
                if can_resolve_grid_value(v, &merged) {
                    let resolved = crate::spatial::resolve_grid_value(v, &merged);
                    merged.insert(k.clone(), resolved);
                    progressed = true;
                } else {
                    next_pending.push((k, v));
                }
            }
            if !progressed {
                for (k, v) in next_pending {
                    let resolved = crate::spatial::resolve_grid_value(v, &merged);
                    merged.insert(k.clone(), resolved);
                }
                break;
            }
            pending = next_pending;
        }
    }
    merged
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Material {
    pub id: String,
    pub name: String,
    #[serde(default)]
    pub category: Option<String>,
    #[serde(default)]
    pub unit_cost_ref: Option<String>,
    #[serde(default)]
    pub unit_cost: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Profile {
    #[serde(default)]
    pub shape: Option<String>,
    #[serde(default)]
    pub width: Option<f64>,
    #[serde(default)]
    pub depth: Option<f64>,
    #[serde(default)]
    pub diameter: Option<f64>,
    #[serde(default)]
    pub thickness: Option<f64>,
    #[serde(default)]
    pub dimension: Option<f64>,
    #[serde(default)]
    pub section: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct Dimensions {
    #[serde(default)]
    pub width: Option<f64>,
    #[serde(default)]
    pub depth: Option<f64>,
    #[serde(default)]
    pub height: Option<f64>,
    #[serde(default)]
    pub length: Option<f64>,
    #[serde(default)]
    pub thickness: Option<f64>,
    #[serde(default)]
    pub dimension: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct RoofOverhangMap {
    #[serde(default, alias = "south", alias = "min_y")]
    pub front: Option<f64>,
    #[serde(default, alias = "back", alias = "north", alias = "max_y")]
    pub rear: Option<f64>,
    #[serde(default, alias = "west", alias = "min_x")]
    pub left: Option<f64>,
    #[serde(default, alias = "east", alias = "max_x")]
    pub right: Option<f64>,
    #[serde(default)]
    pub default: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(untagged)]
pub enum RoofOverhang {
    Uniform(f64),
    PerEdge(RoofOverhangMap),
}

impl RoofOverhang {
    /// Resolve overhang into [left (-X), right (+X), front (-Y), rear (+Y)] in meters.
    pub fn resolve_edges(&self) -> [f64; 4] {
        match self {
            RoofOverhang::Uniform(v) => [*v, *v, *v, *v],
            RoofOverhang::PerEdge(m) => {
                let d = m.default.unwrap_or(0.0);
                [
                    m.left.unwrap_or(d),
                    m.right.unwrap_or(d),
                    m.front.unwrap_or(d),
                    m.rear.unwrap_or(d),
                ]
            }
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct Placement {
    pub grid: Option<serde_json::Value>,
    pub radial: Option<String>,
    pub grid_anchor: Option<serde_json::Value>,
    pub position: Option<Vec<f64>>,
    pub from_grid: Option<serde_json::Value>,
    pub to_grid: Option<serde_json::Value>,
    pub from_pos: Option<Vec<f64>>,
    pub to_pos: Option<Vec<f64>>,
    pub boundary: Option<Vec<serde_json::Value>>,
    pub boundary_points: Option<Vec<[f64; 2]>>,
    pub storey: Option<String>,
    pub base_storey: Option<String>,
    pub top_storey: Option<String>,
    pub from_storey: Option<String>,
    pub to_storey: Option<String>,
    #[serde(default)]
    pub offset_x: f64,
    #[serde(default)]
    pub offset_y: f64,
    #[serde(default)]
    pub offset_z: f64,
    #[serde(default)]
    pub to_offset_z: Option<f64>,
    pub height: Option<f64>,
    pub offset_base: Option<Vec<f64>>,
    #[serde(default)]
    pub rotation_deg: f64,
    #[serde(default)]
    pub rotation: Option<serde_json::Value>,
    pub inset: Option<f64>,
    // Optional curved-wall (circular arc) parameters
    pub radius: Option<f64>,
    pub arc_direction: Option<String>,
    #[serde(default)]
    pub large_arc: bool,
    pub bulge: Option<f64>,
    pub mid_grid: Option<serde_json::Value>,
    pub mid_pos: Option<Vec<f64>>,
    pub arc_segments: Option<usize>,
    // Optional roof placement parameters
    #[serde(default)]
    pub overhang: Option<RoofOverhang>,
    #[serde(default)]
    pub ridge_orientation: Option<String>,
    // Optional stair / railing placement parameters
    #[serde(default)]
    pub orientation: Option<String>,
    #[serde(default)]
    pub path: Option<Vec<serde_json::Value>>,
    #[serde(default)]
    pub points: Option<Vec<serde_json::Value>>,
    #[serde(default)]
    pub from_offset: Option<[f64; 3]>,
    #[serde(default)]
    pub to_offset: Option<[f64; 3]>,
    #[serde(default)]
    pub host_wall: Option<String>,
    #[serde(default)]
    pub offset_distance: Option<f64>,
    // Optional pipe / MEP placement parameters
    #[serde(default)]
    pub slope: Option<f64>,
    #[serde(default)]
    pub routing: Option<String>,
}

impl Placement {
    /// Returns scalar Z-rotation in degrees from `rotation_deg` or `rotation` (scalar or `[rx, ry, rz]`).
    pub fn effective_rotation_deg(&self) -> f64 {
        if self.rotation_deg.abs() > 1e-12 {
            return self.rotation_deg;
        }
        if let Some(rot) = &self.rotation {
            if let Some(v) = rot.as_f64() {
                return v;
            }
            if let Some(arr) = rot.as_array() {
                if let Some(rz) = arr.get(2).and_then(|v| v.as_f64()) {
                    return rz;
                }
            }
        }
        0.0
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WallLayer {
    #[serde(default)]
    pub name: String,
    pub material: String,
    pub thickness: f64,
    #[serde(default)]
    pub function: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RoofFraming {
    #[serde(default)]
    pub rafter_spacing: Option<f64>,
    #[serde(default)]
    pub purlin_spacing: Option<f64>,
    #[serde(default)]
    pub material: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Element {
    pub class: String,
    #[serde(default)]
    pub tag: Option<String>,
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub material: Option<String>,
    #[serde(default)]
    pub profile: Option<Profile>,
    #[serde(default)]
    pub placement: Option<Placement>,
    #[serde(default)]
    pub height: Option<f64>,
    #[serde(default)]
    pub height_start: Option<f64>,
    #[serde(default)]
    pub height_end: Option<f64>,
    #[serde(default)]
    pub top_profile: Option<Vec<[f64; 2]>>,
    #[serde(default)]
    pub clip_to_roof: Option<String>,
    #[serde(default)]
    pub thickness: Option<f64>,
    #[serde(default)]
    pub width: Option<f64>,
    #[serde(default)]
    pub depth: Option<f64>,
    #[serde(default)]
    pub layers: Option<Vec<WallLayer>>,
    #[serde(default)]
    pub roof_type: Option<String>,
    #[serde(default)]
    pub pitch_deg: Option<f64>,
    #[serde(default)]
    pub framing: Option<RoofFraming>,
    #[serde(default)]
    pub stair_type: Option<String>,
    #[serde(default)]
    pub flight_steps: Option<Vec<usize>>,
    #[serde(default)]
    pub landing_elevation: Option<f64>,
    #[serde(default)]
    pub waist_thickness: Option<f64>,
    #[serde(default)]
    pub host_wall: Option<String>,
    #[serde(default)]
    pub sill_height: Option<f64>,
    #[serde(default)]
    pub overall_width: Option<f64>,
    #[serde(default)]
    pub overall_height: Option<f64>,
    #[serde(default)]
    pub frame_material: Option<String>,
    #[serde(default)]
    pub predefined_type: Option<String>,
    #[serde(default)]
    pub operation_type: Option<String>,
    #[serde(default)]
    pub drop_elevation: Option<f64>,
    #[serde(default)]
    pub frame_width: Option<f64>,
    #[serde(default)]
    pub system_type: Option<String>,
    #[serde(default)]
    pub nominal_diameter: Option<f64>,
    #[serde(default)]
    pub fixture_type: Option<String>,
    #[serde(default)]
    pub terminal_type: Option<String>,
    #[serde(default)]
    pub fixture_name_th: Option<String>,
    #[serde(default)]
    pub mullion_spacing_h: Option<f64>,
    #[serde(default)]
    pub mullion_spacing_v: Option<f64>,
    #[serde(default)]
    pub surface_detail: Option<serde_json::Value>,
    #[serde(default)]
    pub dimensions: Option<Dimensions>,
    #[serde(default)]
    pub offset_distance: Option<f64>,
    #[serde(default)]
    pub children: Vec<Element>,
    #[serde(default)]
    pub component: Option<String>,
    #[serde(default)]
    pub properties: Option<serde_json::Value>,
    #[serde(default)]
    pub piles: Option<PileGroupSpec>,
    #[serde(flatten)]
    pub extra: HashMap<String, serde_json::Value>,
}

/// Pile group specification nested under `IfcFooting.piles`.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PileGroupSpec {
    #[serde(default)]
    pub count: usize,
    #[serde(default)]
    pub spacing: Option<f64>,
    #[serde(default = "default_pile_length")]
    pub length: f64,
    #[serde(default)]
    pub profile: Option<Profile>,
    #[serde(default)]
    pub material: Option<String>,
}

fn default_pile_length() -> f64 {
    6.0
}

/// Definition of a reusable parametric component (e.g. standard bathroom, hotel room, core).
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ComponentDefinition {
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub elements: Vec<Element>,
}

/// Typical-floor repetition rule for compressing multi-storey buildings (e.g. L3..L20).
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct RepeatStoreyRule {
    /// Source storey ID whose elements are cloned onto target storeys
    pub template_storey: String,
    /// Explicit list of target storey IDs (e.g. ["L3", "L4", "L5"])
    #[serde(default)]
    pub targets: Vec<String>,
    /// Optional range shorthand prefix (e.g. "L") combined with `from`..=`to`
    #[serde(default)]
    pub prefix: Option<String>,
    /// Optional inclusive start floor number for range shorthand
    #[serde(default)]
    pub from: Option<usize>,
    /// Optional inclusive end floor number for range shorthand
    #[serde(default)]
    pub to: Option<usize>,
    /// Floor-to-floor height for auto-generated storeys (defaults to template storey height)
    #[serde(default)]
    pub height: Option<f64>,
    /// Optional starting elevation for the first auto-generated target storey
    #[serde(default)]
    pub start_elevation: Option<f64>,
    /// Optional tag pattern using {tag} and {storey} placeholders (default: "{tag}_{storey}")
    #[serde(default)]
    pub tag_pattern: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SiteBoundary {
    #[serde(default)]
    pub boundary: Option<Vec<[f64; 2]>>,
    #[serde(default)]
    pub bounding_box: Option<[f64; 4]>,
    #[serde(default)]
    pub front_road_width: Option<f64>,
    #[serde(default)]
    pub front_axis: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectManifest {
    #[serde(default)]
    pub schema: Option<String>,
    pub project: ProjectInfo,
    #[serde(default)]
    pub site: Option<SiteBoundary>,
    #[serde(default)]
    pub spatial_structure: SpatialStructure,
    #[serde(default)]
    pub grids: Grids,
    #[serde(default)]
    pub materials: Vec<Material>,
    #[serde(default)]
    pub components: HashMap<String, ComponentDefinition>,
    #[serde(default)]
    pub repeat_storeys: Vec<RepeatStoreyRule>,
    #[serde(default)]
    pub elements: Vec<Element>,
    #[serde(default)]
    pub includes: Option<Vec<String>>,
}
