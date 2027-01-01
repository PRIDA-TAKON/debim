use crate::spatial::{
    calc_shoelace_area, ResolvedBeam, ResolvedColumn, ResolvedManifest, ResolvedOpening,
    ResolvedSpace, ResolvedStair, ResolvedWall,
};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
#[cfg(feature = "native")]
use std::fs;
#[cfg(feature = "native")]
use std::path::Path;

// Embedded single-source-of-truth law templates (shared with Python!)
const TMPL_TH_MR55_FULL: &str =
    include_str!("../../../../src/debim/templates/rules/th_mr55_full.yaml");
const TMPL_BMA_2544: &str =
    include_str!("../../../../src/debim/templates/rules/bma_ordinance_2544.yaml");
const TMPL_BKK_Y3: &str = include_str!("../../../../src/debim/templates/rules/bkk_zone_y3.yaml");
const TMPL_BKK_Y5: &str = include_str!("../../../../src/debim/templates/rules/bkk_zone_y5.yaml");
const TMPL_BKK_P3: &str = include_str!("../../../../src/debim/templates/rules/bkk_zone_p3.yaml");
const TMPL_BKK_K1: &str = include_str!("../../../../src/debim/templates/rules/bkk_zone_k1.yaml");

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub enum IssueSeverity {
    Pass,
    Warning,
    Error,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuditIssue {
    pub severity: IssueSeverity,
    pub rule_id: String,
    pub message: String,
    pub element_tag: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub actual: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct FrontRoadSetbackTier {
    pub max_road_width_m: f64,
    #[serde(default)]
    pub min_from_centerline_m: f64,
    #[serde(default)]
    pub min_from_boundary_m: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct BuildingMetrics {
    pub site_area_sqm: f64,
    pub footprint_area_sqm: f64,
    pub gross_floor_area_sqm: f64,
    pub open_space_area_sqm: f64,
    pub far: f64,
    pub bcr: f64,
    pub osr_to_site: f64,
    pub osr_to_gfa: f64,
    pub building_height_m: f64,
    pub num_storeys: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub front_road_width_m: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuiltinRuleTemplateInfo {
    pub id: String,
    pub jurisdiction: String,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ComplianceRules {
    pub id: String,
    pub profile: String,
    pub name: String,
    pub jurisdiction: String,
    pub authority: String,
    pub version: String,
    pub reference: String,
    pub disclaimer: String,
    pub extends: Option<String>,

    // Zoning / FAR / BCR / OSR
    pub max_far: Option<f64>,
    pub max_bcr: Option<f64>,
    pub min_osr: Option<f64>,
    pub osr_mode: String,

    // Setbacks
    pub check_setbacks: bool,
    pub setback_blind_wall_min_m: Option<f64>,
    pub setback_opening_low_min_m: Option<f64>,
    pub setback_opening_high_min_m: Option<f64>,
    pub setback_opening_height_threshold_m: f64,
    pub setback_rear_min_m: Option<f64>,
    pub setback_front_by_road_width: Vec<FrontRoadSetbackTier>,

    // Building Envelope
    pub check_building_envelope: bool,
    pub max_building_height_m: Option<f64>,
    pub max_storeys: Option<usize>,
    pub height_to_road_ratio: Option<f64>,

    // Spaces & Habitability
    pub check_ceiling_height: bool,
    pub min_ceiling_height_m: f64,
    pub min_ceiling_height_bath_m: Option<f64>,
    pub min_room_area_sqm: Option<f64>,
    pub min_room_width_m: Option<f64>,
    pub min_corridor_width_m: Option<f64>,
    pub min_natural_ventilation_ratio: Option<f64>,
    pub bathroom_slab_drop_max_m: Option<f64>,

    // Openings
    pub check_door_width: bool,
    pub min_door_width_m: Option<f64>,
    pub min_habitable_door_width_m: Option<f64>,
    pub min_door_height_m: Option<f64>,

    // Stairs
    pub check_stairs: bool,
    pub min_stair_width_m: Option<f64>,
    pub max_stair_riser_m: Option<f64>,
    pub min_stair_tread_m: Option<f64>,
    pub min_stair_headroom_m: Option<f64>,

    // Structural & Clashes
    pub check_floating_columns: bool,
    pub floating_column_tolerance_m: f64,
    pub check_clashes: bool,
    pub clash_volume_threshold_m3: f64,

    pub severity_overrides: HashMap<String, IssueSeverity>,
}

impl Default for ComplianceRules {
    fn default() -> Self {
        Self {
            id: "TH_MR55".to_string(),
            profile: "TH_MR55".to_string(),
            name: "Thai Ministerial Regulation No. 55 (Default)".to_string(),
            jurisdiction: "TH".to_string(),
            authority: String::new(),
            version: "1.0".to_string(),
            reference: String::new(),
            disclaimer: String::new(),
            extends: None,

            max_far: None,
            max_bcr: None,
            min_osr: None,
            osr_mode: "to_site".to_string(),

            check_setbacks: false,
            setback_blind_wall_min_m: Some(0.50),
            setback_opening_low_min_m: Some(2.00),
            setback_opening_high_min_m: Some(3.00),
            setback_opening_height_threshold_m: 9.00,
            setback_rear_min_m: None,
            setback_front_by_road_width: Vec::new(),

            check_building_envelope: false,
            max_building_height_m: None,
            max_storeys: None,
            height_to_road_ratio: None,

            check_ceiling_height: true,
            min_ceiling_height_m: 2.40,
            min_ceiling_height_bath_m: None,
            min_room_area_sqm: None,
            min_room_width_m: None,
            min_corridor_width_m: None,
            min_natural_ventilation_ratio: None,
            bathroom_slab_drop_max_m: None,

            check_door_width: true,
            min_door_width_m: Some(0.70),
            min_habitable_door_width_m: None,
            min_door_height_m: None,

            check_stairs: true,
            min_stair_width_m: Some(0.90),
            max_stair_riser_m: None,
            min_stair_tread_m: None,
            min_stair_headroom_m: None,

            check_floating_columns: true,
            floating_column_tolerance_m: 0.20,
            check_clashes: true,
            clash_volume_threshold_m3: 0.05,

            severity_overrides: HashMap::new(),
        }
    }
}

pub fn list_builtin_rule_templates() -> Vec<BuiltinRuleTemplateInfo> {
    let entries = [
        ("th_mr55_full", TMPL_TH_MR55_FULL),
        ("bma_ordinance_2544", TMPL_BMA_2544),
        ("bkk_zone_y3", TMPL_BKK_Y3),
        ("bkk_zone_y5", TMPL_BKK_Y5),
        ("bkk_zone_p3", TMPL_BKK_P3),
        ("bkk_zone_k1", TMPL_BKK_K1),
    ];
    entries
        .iter()
        .map(|(id, raw)| {
            let val: serde_yaml::Value = serde_yaml::from_str(raw).unwrap_or(serde_yaml::Value::Null);
            let name = val
                .get("name")
                .and_then(|v| v.as_str())
                .unwrap_or(id)
                .to_string();
            let jurisdiction = val
                .get("jurisdiction")
                .and_then(|v| v.as_str())
                .unwrap_or("TH")
                .to_string();
            BuiltinRuleTemplateInfo {
                id: id.to_string(),
                jurisdiction,
                name,
            }
        })
        .collect()
}

fn get_builtin_template_yaml(name: &str) -> Option<&'static str> {
    let key = name
        .trim()
        .trim_end_matches(".yaml")
        .trim_end_matches(".yml")
        .to_lowercase();
    match key.as_str() {
        "th_mr55_full" => Some(TMPL_TH_MR55_FULL),
        "bma_ordinance_2544" => Some(TMPL_BMA_2544),
        "bkk_zone_y3" => Some(TMPL_BKK_Y3),
        "bkk_zone_y5" => Some(TMPL_BKK_Y5),
        "bkk_zone_p3" => Some(TMPL_BKK_P3),
        "bkk_zone_k1" => Some(TMPL_BKK_K1),
        _ => None,
    }
}

fn merge_yaml_values(base: serde_yaml::Value, over: serde_yaml::Value) -> serde_yaml::Value {
    match (base, over) {
        (serde_yaml::Value::Mapping(mut b_map), serde_yaml::Value::Mapping(o_map)) => {
            for (k, v) in o_map {
                if k.as_str() == Some("extends") {
                    continue;
                }
                if let Some(bv) = b_map.remove(&k) {
                    if bv.is_mapping() && v.is_mapping() {
                        b_map.insert(k, merge_yaml_values(bv, v));
                    } else {
                        b_map.insert(k, v);
                    }
                } else {
                    b_map.insert(k, v);
                }
            }
            serde_yaml::Value::Mapping(b_map)
        }
        (_, o) => o,
    }
}

fn parse_builtin_with_extends(
    name: &str,
    seen: &mut HashSet<String>,
) -> Result<serde_yaml::Value, String> {
    let key = name
        .trim()
        .trim_end_matches(".yaml")
        .trim_end_matches(".yml")
        .to_lowercase();
    if !seen.insert(key.clone()) {
        return Err(format!("Circular 'extends' detected in rule template '{}'", name));
    }
    let raw = get_builtin_template_yaml(&key)
        .ok_or_else(|| format!("Unknown built-in rule template '{}'", name))?;
    let val: serde_yaml::Value =
        serde_yaml::from_str(raw).map_err(|e| format!("Invalid YAML in '{}': {}", name, e))?;
    if let Some(parent) = val.get("extends").and_then(|v| v.as_str()) {
        let parent_val = parse_builtin_with_extends(parent, seen)?;
        Ok(merge_yaml_values(parent_val, val))
    } else {
        Ok(val)
    }
}

#[cfg(feature = "native")]
fn parse_file_with_extends(
    path: &Path,
    seen: &mut HashSet<String>,
) -> Result<serde_yaml::Value, String> {
    let canonical = path
        .canonicalize()
        .unwrap_or_else(|_| path.to_path_buf())
        .display()
        .to_string();
    if !seen.insert(canonical.clone()) {
        return Err(format!(
            "Circular 'extends' detected in rule template '{}'",
            path.display()
        ));
    }
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read rules file '{}': {}", path.display(), e))?;
    let val: serde_yaml::Value = if path.extension().and_then(|s| s.to_str()) == Some("json") {
        let j: serde_json::Value = serde_json::from_str(&content)
            .map_err(|e| format!("Invalid JSON in rules file '{}': {}", path.display(), e))?;
        serde_yaml::to_value(j)
            .map_err(|e| format!("Failed to convert JSON rules '{}': {}", path.display(), e))?
    } else {
        serde_yaml::from_str(&content)
            .map_err(|e| format!("Invalid YAML in rules file '{}': {}", path.display(), e))?
    };

    if let Some(parent) = val.get("extends").and_then(|v| v.as_str()) {
        let parent_val = if let Some(parent_dir) = path.parent() {
            let local_parent = parent_dir.join(parent);
            if local_parent.exists() {
                parse_file_with_extends(&local_parent, seen)?
            } else {
                parse_builtin_with_extends(parent, seen)?
            }
        } else {
            parse_builtin_with_extends(parent, seen)?
        };
        Ok(merge_yaml_values(parent_val, val))
    } else {
        Ok(val)
    }
}

/// Loads compliance rules from either a built-in template name (e.g. `bkk_zone_y3`)
/// or a raw YAML/JSON string (resolving built-in `extends` inheritance automatically).
pub fn load_compliance_rules_str(name_or_yaml: &str) -> Result<ComplianceRules, String> {
    let trimmed = name_or_yaml.trim();
    let mut seen = HashSet::new();
    let val = if get_builtin_template_yaml(trimmed).is_some() {
        parse_builtin_with_extends(trimmed, &mut seen)?
    } else {
        let parsed: serde_yaml::Value = serde_yaml::from_str(trimmed)
            .map_err(|e| format!("Invalid rules YAML: {}", e))?;
        if let Some(parent) = parsed.get("extends").and_then(|v| v.as_str()) {
            let parent_val = parse_builtin_with_extends(parent, &mut seen)?;
            merge_yaml_values(parent_val, parsed)
        } else {
            parsed
        }
    };
    serde_yaml::from_value(val).map_err(|e| format!("Invalid rules schema: {}", e))
}

/// Loads custom compliance rules from a built-in template name (e.g. `bkk_zone_y3`)
/// or a YAML/JSON file path, resolving `extends` inheritance automatically.
#[cfg(feature = "native")]
pub fn load_compliance_rules<P: AsRef<Path>>(path: P) -> Result<ComplianceRules, String> {
    let p = path.as_ref();
    let mut seen = HashSet::new();
    let val = if p.exists() && p.is_file() {
        parse_file_with_extends(p, &mut seen)?
    } else if let Some(name) = p.to_str() {
        if get_builtin_template_yaml(name).is_some() {
            parse_builtin_with_extends(name, &mut seen)?
        } else {
            let available: Vec<String> = list_builtin_rule_templates()
                .into_iter()
                .map(|t| t.id)
                .collect();
            return Err(format!(
                "Rule template or file '{}' not found. Available built-in templates: {}",
                name,
                available.join(", ")
            ));
        }
    } else {
        return Err(format!("Failed to read rules file '{}'", p.display()));
    };

    serde_yaml::from_value(val).map_err(|e| format!("Invalid rules schema '{}': {}", p.display(), e))
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct AuditReport {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub profile: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub jurisdiction: String,
    #[serde(default)]
    pub reference: String,
    #[serde(default)]
    pub disclaimer: String,
    #[serde(default)]
    pub metrics: BuildingMetrics,
    pub total_checks: usize,
    pub passed_count: usize,
    pub warning_count: usize,
    pub error_count: usize,
    pub issues: Vec<AuditIssue>,
}

#[derive(Debug, Clone)]
pub struct BoundingBox3D {
    pub min: [f64; 3],
    pub max: [f64; 3],
    pub tag: String,
    pub class: String,
}

impl BoundingBox3D {
    pub fn intersects(&self, other: &BoundingBox3D) -> bool {
        self.min[0] < other.max[0]
            && self.max[0] > other.min[0]
            && self.min[1] < other.max[1]
            && self.max[1] > other.min[1]
            && self.min[2] < other.max[2]
            && self.max[2] > other.min[2]
    }
}

// --- Geometry & Classification Helpers (matching Python rules_engine.py 1:1) ---

fn point_to_segment_distance_2d(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let dx = bx - ax;
    let dy = by - ay;
    let len_sq = dx * dx + dy * dy;
    if len_sq < 1e-12 {
        return (px - ax).hypot(py - ay);
    }
    let t = (((px - ax) * dx + (py - ay) * dy) / len_sq).clamp(0.0, 1.0);
    (px - (ax + t * dx)).hypot(py - (ay + t * dy))
}

fn segment_distance_2d(a: ([f64; 2], [f64; 2]), b: ([f64; 2], [f64; 2])) -> f64 {
    let d1 = point_to_segment_distance_2d(a.0[0], a.0[1], b.0[0], b.0[1], b.1[0], b.1[1]);
    let d2 = point_to_segment_distance_2d(a.1[0], a.1[1], b.0[0], b.0[1], b.1[0], b.1[1]);
    let d3 = point_to_segment_distance_2d(b.0[0], b.0[1], a.0[0], a.0[1], a.1[0], a.1[1]);
    let d4 = point_to_segment_distance_2d(b.1[0], b.1[1], a.0[0], a.0[1], a.1[0], a.1[1]);
    d1.min(d2).min(d3).min(d4)
}

fn point_in_polygon_2d(pt: [f64; 2], poly: &[[f64; 2]]) -> bool {
    let n = poly.len();
    if n < 3 {
        return false;
    }
    let (x, y) = (pt[0], pt[1]);
    let mut inside = false;
    let mut j = n - 1;
    for i in 0..n {
        let (xi, yi) = (poly[i][0], poly[i][1]);
        let (xj, yj) = (poly[j][0], poly[j][1]);
        let intersect = ((yi > y) != (yj > y))
            && (x < (xj - xi) * (y - yi) / ((yj - yi).max(1e-12).copysign(yj - yi)) + xi);
        if intersect {
            inside = !inside;
        }
        j = i;
    }
    inside
}

fn is_non_habitable_storey(storey_id: &str, storey_name: &str) -> bool {
    let s = format!("{} {}", storey_id, storey_name).to_lowercase();
    ["roof", "parapet", "หลังคา", "footing", "foundation", "ฐานราก", "substructure"]
        .iter()
        .any(|k| s.contains(k))
}

fn is_exterior_open_space(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    [
        "rear-yard", "yard", "carport", "park", "parking", "garden", "lawn",
        "ลานซักล้าง", "จอดรถ", "สนาม", "ลานบ้าน", "ที่จอดรถ",
    ]
    .iter()
    .any(|k| s.contains(k))
}

fn is_wet_space(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    ["wc", "bath", "toilet", "washroom", "shower", "ห้องน้ำ", "ห้องส้วม"]
        .iter()
        .any(|k| s.contains(k))
}

fn is_balcony_or_service(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    [
        "balc", "balcony", "terrace", "veranda", "porch", "patio", "deck",
        "store", "storage", "mep", "shaft", "lift",
        "ระเบียง", "เฉลียง", "ชาน", "ห้องเก็บของ",
    ]
    .iter()
    .any(|k| s.contains(k))
}

fn is_bedroom(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    ["bed", "bedroom", "ห้องนอน"].iter().any(|k| s.contains(k))
}

fn is_corridor(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    ["corridor", "hall", "egress", "passage", "ทางเดิน", "โถง"]
        .iter()
        .any(|k| s.contains(k))
}

fn is_stair_space(tag: &str, name: &str) -> bool {
    let s = format!("{} {}", tag, name).to_lowercase();
    ["stair", "บันได"].iter().any(|k| s.contains(k))
}

fn get_site_boundary_segments(resolved: &ResolvedManifest) -> (Vec<([f64; 2], [f64; 2])>, f64) {
    if let Some(site) = &resolved.site {
        if let Some(pts) = &site.boundary {
            if pts.len() >= 3 {
                let area = calc_shoelace_area(pts);
                let segs = (0..pts.len())
                    .map(|i| (pts[i], pts[(i + 1) % pts.len()]))
                    .collect();
                return (segs, area);
            }
        }
        if let Some([min_x, min_y, max_x, max_y]) = site.bounding_box {
            let pts = [
                [min_x, min_y],
                [max_x, min_y],
                [max_x, max_y],
                [min_x, max_y],
            ];
            let area = (max_x - min_x).max(0.0) * (max_y - min_y).max(0.0);
            let segs = (0..4).map(|i| (pts[i], pts[(i + 1) % 4])).collect();
            return (segs, area);
        }
    }

    // Fallback to grid extent
    let xs: Vec<f64> = resolved.grids.axes_x.values().copied().collect();
    let ys: Vec<f64> = resolved.grids.axes_y.values().copied().collect();
    if xs.is_empty() || ys.is_empty() {
        return (Vec::new(), 0.0);
    }
    let min_x = xs.iter().copied().fold(f64::INFINITY, f64::min);
    let max_x = xs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let min_y = ys.iter().copied().fold(f64::INFINITY, f64::min);
    let max_y = ys.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let pts = [
        [min_x, min_y],
        [max_x, min_y],
        [max_x, max_y],
        [min_x, max_y],
    ];
    let area = (max_x - min_x).max(0.0) * (max_y - min_y).max(0.0);
    let segs = (0..4).map(|i| (pts[i], pts[(i + 1) % 4])).collect();
    (segs, area)
}

pub fn compute_building_metrics(resolved: &ResolvedManifest) -> BuildingMetrics {
    let (_, site_area) = get_site_boundary_segments(resolved);
    let storey_map: HashMap<&str, _> = resolved
        .storeys
        .iter()
        .map(|s| (s.id.as_str(), s))
        .collect();
    let habitable_storeys: Vec<_> = resolved
        .storeys
        .iter()
        .filter(|s| !is_non_habitable_storey(&s.id, &s.name) && s.height >= 1.50)
        .collect();
    let num_storeys = habitable_storeys.len();

    let mut area_by_storey: HashMap<String, f64> = HashMap::new();
    if !resolved.spaces.is_empty() {
        for sp in &resolved.spaces {
            if let Some(st) = storey_map.get(sp.storey.as_str()) {
                if is_non_habitable_storey(&st.id, &st.name) {
                    continue;
                }
            }
            if is_exterior_open_space(&sp.tag, &sp.name) {
                continue;
            }
            if sp.area <= 0.0 {
                continue;
            }
            *area_by_storey.entry(sp.storey.clone()).or_insert(0.0) += sp.area;
        }
    } else {
        let mut seen = HashSet::new();
        for slab in &resolved.slabs {
            let t = slab.tag.to_uppercase();
            if t.starts_with("STR-") || t.contains("ROAD") || t.contains("APRON") || t.contains("STEP") {
                continue;
            }
            if let Some(st) = storey_map.get(slab.storey.as_str()) {
                if is_non_habitable_storey(&st.id, &st.name) {
                    continue;
                }
            }
            if seen.insert(t) {
                *area_by_storey.entry(slab.storey.clone()).or_insert(0.0) += slab.area;
            }
        }
    }

    let footprint_area = area_by_storey
        .values()
        .copied()
        .fold(0.0_f64, f64::max);
    let gfa: f64 = area_by_storey.values().sum();
    let open_space_area = (site_area - footprint_area).max(0.0);
    let far = if site_area > 0.0 { gfa / site_area } else { 0.0 };
    let bcr = if site_area > 0.0 { footprint_area / site_area } else { 0.0 };
    let osr_to_site = if site_area > 0.0 { open_space_area / site_area } else { 0.0 };
    let osr_to_gfa = if gfa > 0.0 { open_space_area / gfa } else { 0.0 };

    let ground_z = resolved
        .storeys
        .iter()
        .map(|s| s.elevation)
        .fold(f64::INFINITY, f64::min);
    let ground_z = if ground_z.is_finite() { ground_z } else { 0.0 };
    let mut top_z = ground_z;
    for s in &habitable_storeys {
        top_z = top_z.max(s.elevation + s.height);
    }
    for r in &resolved.roofs {
        // Estimate ridge height from elevation + pitch & half minor span when ridge not stored separately
        top_z = top_z.max(r.elevation);
        if r.pitch_deg > 0.0 && r.boundary.len() >= 3 {
            let min_x = r.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
            let max_x = r.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
            let min_y = r.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
            let max_y = r.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
            let half_span = ((max_x - min_x).min(max_y - min_y)) * 0.5 + r.overhang;
            let rise = half_span * r.pitch_deg.to_radians().tan();
            top_z = top_z.max(r.elevation + rise);
        }
    }
    let building_height_m = (top_z - ground_z).max(0.0);

    BuildingMetrics {
        site_area_sqm: (site_area * 1000.0).round() / 1000.0,
        footprint_area_sqm: (footprint_area * 1000.0).round() / 1000.0,
        gross_floor_area_sqm: (gfa * 1000.0).round() / 1000.0,
        open_space_area_sqm: (open_space_area * 1000.0).round() / 1000.0,
        far: (far * 10000.0).round() / 10000.0,
        bcr: (bcr * 10000.0).round() / 10000.0,
        osr_to_site: (osr_to_site * 10000.0).round() / 10000.0,
        osr_to_gfa: (osr_to_gfa * 10000.0).round() / 10000.0,
        building_height_m: (building_height_m * 1000.0).round() / 1000.0,
        num_storeys,
        front_road_width_m: resolved.site.as_ref().and_then(|s| s.front_road_width),
    }
}

/// Checks Thai Ministerial Regulation No. 55: Minimum clear ceiling height >= min_h for habitable spaces
pub fn check_minimum_ceiling_height(spaces: &[ResolvedSpace], min_h: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for sp in spaces {
        if sp.height < min_h {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "TH_MIN_CEILING_HEIGHT_240".to_string(),
                message: format!(
                    "ห้อง '{}' (Tag: {}) มีความสูงเคลียร์ {:.2} ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ม. (กฎกระทรวงฉบับที่ 55)",
                    sp.name, sp.tag, sp.height, min_h
                ),
                element_tag: Some(sp.tag.clone()),
                actual: Some(sp.height),
                limit: Some(min_h),
            });
        }
    }
    issues
}

/// Checks minimum habitable room area if configured in rules
pub fn check_minimum_room_area(spaces: &[ResolvedSpace], min_area: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for sp in spaces {
        if sp.area > 0.0 && sp.area < min_area && is_bedroom(&sp.tag, &sp.name) && !is_balcony_or_service(&sp.tag, &sp.name) {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "MIN_ROOM_AREA".to_string(),
                message: format!(
                    "ห้องนอน '{}' (Tag: {}) มีพื้นที่ {:.2} ตร.ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ตร.ม.",
                    sp.name, sp.tag, sp.area, min_area
                ),
                element_tag: Some(sp.tag.clone()),
                actual: Some(sp.area),
                limit: Some(min_area),
            });
        }
    }
    issues
}

/// Checks minimum stair width (e.g. Thai MR 55 >= 0.80/0.90m for residential)
pub fn check_minimum_stair_width(stairs: &[ResolvedStair], min_width: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for st in stairs {
        if st.width < min_width {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "MIN_STAIR_WIDTH".to_string(),
                message: format!(
                    "บันได '{}' มีความกว้างสุทธิ {:.2} ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ม.",
                    st.tag, st.width, min_width
                ),
                element_tag: Some(st.tag.clone()),
                actual: Some(st.width),
                limit: Some(min_width),
            });
        }
    }
    issues
}

/// Checks minimum door width (skipping exterior fence gates)
pub fn check_minimum_door_width(openings: &[ResolvedOpening], min_width: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for op in openings {
        if op.class == "IfcDoor" && !op.tag.to_uppercase().contains("GATE") && op.width < min_width {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "MIN_DOOR_WIDTH".to_string(),
                message: format!(
                    "ประตู '{}' มีความกว้าง {:.2} ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ม.",
                    op.tag, op.width, min_width
                ),
                element_tag: Some(op.tag.clone()),
                actual: Some(op.width),
                limit: Some(min_width),
            });
        }
    }
    issues
}

/// Checks structural continuity: upper columns must be supported by lower columns, beams, or ground
pub fn check_floating_columns(columns: &[ResolvedColumn], beams: &[ResolvedBeam]) -> Vec<AuditIssue> {
    check_floating_columns_with_tolerance(columns, beams, 0.20)
}

pub fn check_floating_columns_with_tolerance(
    columns: &[ResolvedColumn],
    beams: &[ResolvedBeam],
    tol: f64,
) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for col in columns {
        if col.z <= 0.05 {
            continue;
        }
        let supported_by_col = columns.iter().any(|c_below| {
            let dx = (c_below.x - col.x).abs();
            let dy = (c_below.y - col.y).abs();
            let is_under = (col.z - (c_below.z + c_below.height)).abs() < tol;
            dx < (col.width / 2.0) && dy < (col.depth / 2.0) && is_under
        });
        let supported_by_beam = beams.iter().any(|b| {
            let is_on_z = (col.z - b.start[2]).abs() < tol;
            let min_x = b.start[0].min(b.end[0]) - tol;
            let max_x = b.start[0].max(b.end[0]) + tol;
            let min_y = b.start[1].min(b.end[1]) - tol;
            let max_y = b.start[1].max(b.end[1]) + tol;
            is_on_z && col.x >= min_x && col.x <= max_x && col.y >= min_y && col.y <= max_y
        });
        if !supported_by_col && !supported_by_beam {
            issues.push(AuditIssue {
                severity: IssueSeverity::Warning,
                rule_id: "STRUCTURAL_FLOATING_COLUMN".to_string(),
                message: format!(
                    "เสา '{}' ที่ระดับ Z={:.2} ม. ไม่พบคานหรือเสาชั้นล่างรองรับ (Floating Column / เสาลอย)",
                    col.tag, col.z
                ),
                element_tag: Some(col.tag.clone()),
                actual: Some(col.z),
                limit: None,
            });
        }
    }
    issues
}

/// 3D Axis-Aligned Bounding Box (AABB) Clash Detection
pub fn check_clashes(
    columns: &[ResolvedColumn],
    beams: &[ResolvedBeam],
    walls: &[ResolvedWall],
) -> Vec<AuditIssue> {
    check_clashes_with_threshold(columns, beams, walls, 0.05)
}

pub fn check_clashes_with_threshold(
    columns: &[ResolvedColumn],
    beams: &[ResolvedBeam],
    walls: &[ResolvedWall],
    clash_threshold_m3: f64,
) -> Vec<AuditIssue> {
    let mut bboxes = Vec::new();
    for c in columns {
        let hw = c.width / 2.0;
        let hd = c.depth / 2.0;
        bboxes.push(BoundingBox3D {
            min: [c.x - hw, c.y - hd, c.z],
            max: [c.x + hw, c.y + hd, c.z + c.height],
            tag: c.tag.clone(),
            class: "IfcColumn".to_string(),
        });
    }
    for b in beams {
        let min_x = b.start[0].min(b.end[0]);
        let max_x = b.start[0].max(b.end[0]);
        let min_y = b.start[1].min(b.end[1]);
        let max_y = b.start[1].max(b.end[1]);
        let hw = b.width / 2.0;
        bboxes.push(BoundingBox3D {
            min: [min_x - hw, min_y - hw, b.start[2] - b.depth],
            max: [max_x + hw, max_y + hw, b.start[2]],
            tag: b.tag.clone(),
            class: "IfcBeam".to_string(),
        });
    }
    for w in walls {
        let min_x = w.start[0].min(w.end[0]);
        let max_x = w.start[0].max(w.end[0]);
        let min_y = w.start[1].min(w.end[1]);
        let max_y = w.start[1].max(w.end[1]);
        let ht = w.thickness / 2.0;
        bboxes.push(BoundingBox3D {
            min: [min_x - ht, min_y - ht, w.start[2]],
            max: [max_x + ht, max_y + ht, w.start[2] + w.height],
            tag: w.tag.clone(),
            class: "IfcWall".to_string(),
        });
    }

    let mut beam_dirs: HashMap<String, [f64; 2]> = HashMap::new();
    for b in beams {
        let dx = b.end[0] - b.start[0];
        let dy = b.end[1] - b.start[1];
        let len = (dx * dx + dy * dy).sqrt().max(1e-6);
        beam_dirs.insert(b.tag.clone(), [dx / len, dy / len]);
    }
    let mut wall_dirs: HashMap<String, [f64; 2]> = HashMap::new();
    for w in walls {
        let dx = w.end[0] - w.start[0];
        let dy = w.end[1] - w.start[1];
        let len = (dx * dx + dy * dy).sqrt().max(1e-6);
        wall_dirs.insert(w.tag.clone(), [dx / len, dy / len]);
    }

    let is_intentional_junction = |a: &BoundingBox3D, b: &BoundingBox3D| -> bool {
        if a.class != b.class {
            return false;
        }
        let dir_map = match a.class.as_str() {
            "IfcBeam" => &beam_dirs,
            "IfcWall" => &wall_dirs,
            _ => return false,
        };
        if let (Some(d1), Some(d2)) = (dir_map.get(&a.tag), dir_map.get(&b.tag)) {
            let dot = (d1[0] * d2[0] + d1[1] * d2[1]).abs();
            dot < 0.7
        } else {
            false
        }
    };

    let mut issues = Vec::new();
    let n = bboxes.len();
    for i in 0..n {
        for j in (i + 1)..n {
            if bboxes[i].intersects(&bboxes[j]) {
                if is_intentional_junction(&bboxes[i], &bboxes[j]) {
                    continue;
                }
                let overlap_x = (bboxes[i].max[0].min(bboxes[j].max[0]) - bboxes[i].min[0].max(bboxes[j].min[0])).max(0.0);
                let overlap_y = (bboxes[i].max[1].min(bboxes[j].max[1]) - bboxes[i].min[1].max(bboxes[j].min[1])).max(0.0);
                let overlap_z = (bboxes[i].max[2].min(bboxes[j].max[2]) - bboxes[i].min[2].max(bboxes[j].min[2])).max(0.0);
                let overlap_vol = overlap_x * overlap_y * overlap_z;
                if overlap_vol > clash_threshold_m3 && bboxes[i].class == bboxes[j].class {
                    issues.push(AuditIssue {
                        severity: IssueSeverity::Warning,
                        rule_id: "GEOMETRY_AABB_CLASH".to_string(),
                        message: format!(
                            "พบการชนกันเชิงมิติ (Clash) ระหว่าง {} '{}' และ {} '{}' (ปริมาตรทับซ้อน {:.3} m³)",
                            bboxes[i].class, bboxes[i].tag, bboxes[j].class, bboxes[j].tag, overlap_vol
                        ),
                        element_tag: Some(bboxes[i].tag.clone()),
                        actual: Some(overlap_vol),
                        limit: Some(clash_threshold_m3),
                    });
                }
            }
        }
    }
    issues
}

pub fn run_full_audit(resolved: &ResolvedManifest) -> AuditReport {
    run_full_audit_with_rules(resolved, &ComplianceRules::default())
}

pub fn run_full_audit_with_rules(
    resolved: &ResolvedManifest,
    rules: &ComplianceRules,
) -> AuditReport {
    let metrics = compute_building_metrics(resolved);
    let mut report = AuditReport {
        schema_version: crate::default_json_schema_version(),
        profile: rules.profile.clone(),
        name: rules.name.clone(),
        jurisdiction: rules.jurisdiction.clone(),
        reference: rules.reference.clone(),
        disclaimer: rules.disclaimer.clone(),
        metrics: metrics.clone(),
        ..Default::default()
    };

    // 1. Zoning: FAR, BCR, OSR
    if let Some(max_far) = rules.max_far {
        if metrics.far > max_far + 1e-6 {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "ZONING_MAX_FAR".to_string(),
                message: format!(
                    "FAR เกินเกณฑ์: {:.2} > {:.2} (GFA {:.1} / ที่ดิน {:.1} ตร.ม.)",
                    metrics.far, max_far, metrics.gross_floor_area_sqm, metrics.site_area_sqm
                ),
                element_tag: None,
                actual: Some(metrics.far),
                limit: Some(max_far),
            });
        } else {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Pass,
                rule_id: "ZONING_MAX_FAR".to_string(),
                message: format!("FAR ผ่านเกณฑ์: {:.2} <= {:.2}", metrics.far, max_far),
                element_tag: None,
                actual: Some(metrics.far),
                limit: Some(max_far),
            });
        }
    }

    if let Some(max_bcr) = rules.max_bcr {
        if metrics.bcr > max_bcr + 1e-6 {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "ZONING_MAX_BCR".to_string(),
                message: format!(
                    "BCR เกินเกณฑ์: {:.1}% > {:.1}% (Footprint {:.1} / ที่ดิน {:.1} ตร.ม.)",
                    metrics.bcr * 100.0,
                    max_bcr * 100.0,
                    metrics.footprint_area_sqm,
                    metrics.site_area_sqm
                ),
                element_tag: None,
                actual: Some(metrics.bcr),
                limit: Some(max_bcr),
            });
        } else {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Pass,
                rule_id: "ZONING_MAX_BCR".to_string(),
                message: format!(
                    "BCR ผ่านเกณฑ์: {:.1}% <= {:.1}%",
                    metrics.bcr * 100.0,
                    max_bcr * 100.0
                ),
                element_tag: None,
                actual: Some(metrics.bcr),
                limit: Some(max_bcr),
            });
        }
    }

    if let Some(min_osr) = rules.min_osr {
        let (actual_osr, label) = if rules.osr_mode.eq_ignore_ascii_case("to_gfa") {
            (metrics.osr_to_gfa, "OSR (ที่ว่าง/GFA)")
        } else {
            (metrics.osr_to_site, "OSR (ที่ว่าง/ที่ดิน)")
        };
        if actual_osr < min_osr - 1e-6 {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "ZONING_MIN_OSR".to_string(),
                message: format!(
                    "{} ต่ำกว่าเกณฑ์: {:.1}% < {:.1}% (ที่ว่าง {:.1} ตร.ม.)",
                    label,
                    actual_osr * 100.0,
                    min_osr * 100.0,
                    metrics.open_space_area_sqm
                ),
                element_tag: None,
                actual: Some(actual_osr),
                limit: Some(min_osr),
            });
        } else {
            report.issues.push(AuditIssue {
                severity: IssueSeverity::Pass,
                rule_id: "ZONING_MIN_OSR".to_string(),
                message: format!(
                    "{} ผ่านเกณฑ์: {:.1}% >= {:.1}%",
                    label,
                    actual_osr * 100.0,
                    min_osr * 100.0
                ),
                element_tag: None,
                actual: Some(actual_osr),
                limit: Some(min_osr),
            });
        }
    }

    // 2. Building Envelope
    if rules.check_building_envelope {
        if let Some(max_h) = rules.max_building_height_m {
            if metrics.building_height_m > max_h + 1e-6 {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Error,
                    rule_id: "ENVELOPE_MAX_HEIGHT".to_string(),
                    message: format!(
                        "ความสูงอาคาร {:.2} ม. เกินเกณฑ์สูงสุด {:.2} ม.",
                        metrics.building_height_m, max_h
                    ),
                    element_tag: None,
                    actual: Some(metrics.building_height_m),
                    limit: Some(max_h),
                });
            } else {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Pass,
                    rule_id: "ENVELOPE_MAX_HEIGHT".to_string(),
                    message: format!(
                        "ความสูงอาคารผ่านเกณฑ์: {:.2} <= {:.2} ม.",
                        metrics.building_height_m, max_h
                    ),
                    element_tag: None,
                    actual: Some(metrics.building_height_m),
                    limit: Some(max_h),
                });
            }
        }
        if let Some(max_st) = rules.max_storeys {
            if metrics.num_storeys > max_st {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Error,
                    rule_id: "ENVELOPE_MAX_STOREYS".to_string(),
                    message: format!(
                        "จำนวนชั้น {} ชั้น เกินเกณฑ์สูงสุด {} ชั้น",
                        metrics.num_storeys, max_st
                    ),
                    element_tag: None,
                    actual: Some(metrics.num_storeys as f64),
                    limit: Some(max_st as f64),
                });
            }
        }
    }

    // 3. Setbacks (Front, Rear, Blind Wall, Wall with Openings)
    if rules.check_setbacks {
        let (boundary_segs, _) = get_site_boundary_segments(resolved);
        if boundary_segs.len() >= 3 {
            let front_idx = 0;
            let rear_idx = 2.min(boundary_segs.len() - 1);

            let mut front_min_req = 0.0;
            if let Some(rw) = metrics.front_road_width_m {
                let mut tiers = rules.setback_front_by_road_width.clone();
                tiers.sort_by(|a, b| a.max_road_width_m.partial_cmp(&b.max_road_width_m).unwrap_or(std::cmp::Ordering::Equal));
                for tier in tiers {
                    if rw <= tier.max_road_width_m {
                        let from_center = (tier.min_from_centerline_m - rw * 0.5).max(0.0);
                        front_min_req = tier.min_from_boundary_m.max(from_center);
                        break;
                    }
                }
            }

            let walls_with_openings: HashSet<&str> = resolved
                .openings
                .iter()
                .filter_map(|o| o.host_wall.as_deref())
                .collect();

            if rules.check_building_envelope {
                if let (Some(ratio), Some(rw)) = (rules.height_to_road_ratio, metrics.front_road_width_m) {
                    let min_front_d = resolved
                        .walls
                        .iter()
                        .filter(|w| {
                            let tu = w.tag.to_uppercase();
                            !["FENCE", "RETAIN", "BOUNDARY", "PARAPET", "GABLE"].iter().any(|k| tu.contains(k))
                        })
                        .map(|w| {
                            segment_distance_2d(
                                ([w.start[0], w.start[1]], [w.end[0], w.end[1]]),
                                boundary_segs[front_idx],
                            )
                        })
                        .fold(f64::INFINITY, f64::min);
                    let min_front_d = if min_front_d.is_finite() { min_front_d } else { 0.0 };
                    let max_h_road = ratio * (rw + min_front_d);
                    if metrics.building_height_m > max_h_road + 1e-6 {
                        report.issues.push(AuditIssue {
                            severity: IssueSeverity::Warning,
                            rule_id: "HEIGHT_TO_ROAD_RATIO".to_string(),
                            message: format!(
                                "ความสูงอาคาร {:.2} ม. เกินอัตราส่วน {:.1} เท่าของความกว้างถนน+ระยะร่น ({:.2} ม.)",
                                metrics.building_height_m, ratio, max_h_road
                            ),
                            element_tag: None,
                            actual: Some(metrics.building_height_m),
                            limit: Some(max_h_road),
                        });
                    }
                }
            }

            for w in &resolved.walls {
                let tu = w.tag.to_uppercase();
                if ["FENCE", "RETAIN", "BOUNDARY", "PARAPET", "GABLE"]
                    .iter()
                    .any(|k| tu.contains(k))
                {
                    continue;
                }
                let w_seg = ([w.start[0], w.start[1]], [w.end[0], w.end[1]]);
                let d_front = segment_distance_2d(w_seg, boundary_segs[front_idx]);
                let d_rear = segment_distance_2d(w_seg, boundary_segs[rear_idx]);
                let min_d = boundary_segs
                    .iter()
                    .map(|s| segment_distance_2d(w_seg, *s))
                    .fold(f64::INFINITY, f64::min);

                if walls_with_openings.contains(w.tag.as_str()) {
                    let min_sb = if metrics.building_height_m > rules.setback_opening_height_threshold_m {
                        rules.setback_opening_high_min_m
                    } else {
                        rules.setback_opening_low_min_m
                    };
                    if let Some(sb) = min_sb {
                        if min_d < sb - 1e-3 {
                            report.issues.push(AuditIssue {
                                severity: IssueSeverity::Error,
                                rule_id: "SETBACK_OPENING".to_string(),
                                message: format!(
                                    "ผนังมีช่องเปิด '{}' ห่างแนวเขตที่ดิน {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                                    w.tag, min_d, sb
                                ),
                                element_tag: Some(w.tag.clone()),
                                actual: Some(min_d),
                                limit: Some(sb),
                            });
                        }
                    }
                } else if let Some(sb) = rules.setback_blind_wall_min_m {
                    if min_d < sb - 1e-3 {
                        report.issues.push(AuditIssue {
                            severity: IssueSeverity::Warning,
                            rule_id: "SETBACK_BLIND_WALL".to_string(),
                            message: format!(
                                "ผนังทึบ '{}' ห่างแนวเขตที่ดิน {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม. (ต้องได้รับความยินยอมข้างเคียง)",
                                w.tag, min_d, sb
                            ),
                            element_tag: Some(w.tag.clone()),
                            actual: Some(min_d),
                            limit: Some(sb),
                        });
                    }
                }

                if front_min_req > 0.0 && d_front < front_min_req - 1e-3 && (d_front - min_d).abs() < 1e-3 {
                    report.issues.push(AuditIssue {
                        severity: IssueSeverity::Warning,
                        rule_id: "SETBACK_FRONT".to_string(),
                        message: format!(
                            "ผนังด้านหน้า '{}' ห่างแนวเขตถนน {:.2} ม. ต่ำกว่าระยะร่นด้านหน้า {:.2} ม.",
                            w.tag, d_front, front_min_req
                        ),
                        element_tag: Some(w.tag.clone()),
                        actual: Some(d_front),
                        limit: Some(front_min_req),
                    });
                }

                if let Some(rear_req) = rules.setback_rear_min_m {
                    if d_rear < rear_req - 1e-3 && (d_rear - min_d).abs() < 1e-3 {
                        report.issues.push(AuditIssue {
                            severity: IssueSeverity::Warning,
                            rule_id: "SETBACK_REAR".to_string(),
                            message: format!(
                                "ผนังด้านหลัง '{}' ห่างแนวเขตที่ดินด้านหลัง {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                                w.tag, d_rear, rear_req
                            ),
                            element_tag: Some(w.tag.clone()),
                            actual: Some(d_rear),
                            limit: Some(rear_req),
                        });
                    }
                }
            }
        }
    }

    // 4. Spaces: Ceiling Height, Room Area, Width, Corridor Width, Natural Ventilation
    let wall_midpoints: HashMap<&str, [f64; 2]> = resolved
        .walls
        .iter()
        .map(|w| {
            (
                w.tag.as_str(),
                [(w.start[0] + w.end[0]) * 0.5, (w.start[1] + w.end[1]) * 0.5],
            )
        })
        .collect();

    for sp in &resolved.spaces {
        let is_wet = is_wet_space(&sp.tag, &sp.name);
        let is_balc = is_balcony_or_service(&sp.tag, &sp.name);
        let is_open = is_exterior_open_space(&sp.tag, &sp.name);
        let is_bed = is_bedroom(&sp.tag, &sp.name);
        let is_corr = is_corridor(&sp.tag, &sp.name);
        let is_stair = is_stair_space(&sp.tag, &sp.name);

        if rules.check_ceiling_height {
            let req_h = if is_wet || is_balc || is_corr {
                rules.min_ceiling_height_bath_m.unwrap_or(rules.min_ceiling_height_m)
            } else {
                rules.min_ceiling_height_m
            };
            if sp.height > 0.0 && sp.height < req_h - 1e-3 {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Error,
                    rule_id: "TH_MIN_CEILING_HEIGHT".to_string(),
                    message: format!(
                        "ห้อง '{}' (Tag: {}) ความสูงเคลียร์ {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                        sp.name, sp.tag, sp.height, req_h
                    ),
                    element_tag: Some(sp.tag.clone()),
                    actual: Some(sp.height),
                    limit: Some(req_h),
                });
            }
        }

        if let Some(min_area) = rules.min_room_area_sqm {
            if is_bed && !is_balc && sp.area > 0.0 && sp.area < min_area - 1e-3 {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Error,
                    rule_id: "MIN_ROOM_AREA".to_string(),
                    message: format!(
                        "ห้องนอน '{}' พื้นที่ {:.2} ตร.ม. ต่ำกว่าเกณฑ์ {:.2} ตร.ม.",
                        sp.name, sp.area, min_area
                    ),
                    element_tag: Some(sp.tag.clone()),
                    actual: Some(sp.area),
                    limit: Some(min_area),
                });
            }
        }

        if !sp.boundary.is_empty() {
            let min_x = sp.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
            let max_x = sp.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
            let min_y = sp.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
            let max_y = sp.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
            let min_span = (max_x - min_x).min(max_y - min_y);

            if let Some(min_rw) = rules.min_room_width_m {
                if is_bed && !is_balc && min_span < min_rw - 1e-3 {
                    report.issues.push(AuditIssue {
                        severity: IssueSeverity::Error,
                        rule_id: "MIN_ROOM_WIDTH".to_string(),
                        message: format!(
                            "ห้องนอน '{}' ด้านแคบสุด {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                            sp.name, min_span, min_rw
                        ),
                        element_tag: Some(sp.tag.clone()),
                        actual: Some(min_span),
                        limit: Some(min_rw),
                    });
                }
            }
            if let Some(min_cw) = rules.min_corridor_width_m {
                if is_corr && min_span < min_cw - 1e-3 {
                    report.issues.push(AuditIssue {
                        severity: IssueSeverity::Error,
                        rule_id: "MIN_CORRIDOR_WIDTH".to_string(),
                        message: format!(
                            "ทางเดิน/โถง '{}' กว้าง {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                            sp.name, min_span, min_cw
                        ),
                        element_tag: Some(sp.tag.clone()),
                        actual: Some(min_span),
                        limit: Some(min_cw),
                    });
                }
            }
        }

        if let Some(max_drop) = rules.bathroom_slab_drop_max_m {
            if is_wet && sp.drop_elevation > max_drop + 1e-3 {
                report.issues.push(AuditIssue {
                    severity: IssueSeverity::Warning,
                    rule_id: "BATHROOM_SLAB_DROP".to_string(),
                    message: format!(
                        "ห้องน้ำ '{}' มีค่าระดับลดพื้น (drop_elevation) {:.2} ม. (เกณฑ์ <= {:.2} ม.)",
                        sp.name, sp.drop_elevation, max_drop
                    ),
                    element_tag: Some(sp.tag.clone()),
                    actual: Some(sp.drop_elevation),
                    limit: Some(max_drop),
                });
            }
        }

        if let Some(min_vent) = rules.min_natural_ventilation_ratio {
            if !(is_open || is_balc || is_stair || is_corr || is_wet) && sp.area > 0.0 {
                let mut win_area = 0.0;
                for op in &resolved.openings {
                    if op.class != "IfcWindow" {
                        continue;
                    }
                    let pos2 = [op.position[0], op.position[1]];
                    let inside = point_in_polygon_2d(pos2, &sp.boundary)
                        || op
                            .host_wall
                            .as_deref()
                            .and_then(|hw| wall_midpoints.get(hw))
                            .map(|mid| point_in_polygon_2d(*mid, &sp.boundary))
                            .unwrap_or(false);
                    if inside {
                        win_area += op.width * op.height;
                    }
                }
                let ratio = win_area / sp.area;
                if ratio < min_vent - 1e-4 {
                    report.issues.push(AuditIssue {
                        severity: IssueSeverity::Warning,
                        rule_id: "NATURAL_VENTILATION_RATIO".to_string(),
                        message: format!(
                            "ห้อง '{}' มีช่องแสง/ระบายอากาศ {:.2} ตร.ม. ({:.1}%) ต่ำกว่าเกณฑ์ {:.1}%",
                            sp.name,
                            win_area,
                            ratio * 100.0,
                            min_vent * 100.0
                        ),
                        element_tag: Some(sp.tag.clone()),
                        actual: Some(ratio),
                        limit: Some(min_vent),
                    });
                }
            }
        }
    }

    // 5. Doors
    if rules.check_door_width {
        if let Some(min_door_w) = rules.min_door_width_m {
            report
                .issues
                .extend(check_minimum_door_width(&resolved.openings, min_door_w));
        }
        if let Some(min_door_h) = rules.min_door_height_m {
            for op in &resolved.openings {
                if op.class == "IfcDoor"
                    && !op.tag.to_uppercase().contains("GATE")
                    && op.height > 0.0
                    && op.height < min_door_h - 1e-3
                {
                    report.issues.push(AuditIssue {
                        severity: IssueSeverity::Error,
                        rule_id: "MIN_DOOR_HEIGHT".to_string(),
                        message: format!(
                            "ประตู '{}' สูง {:.2} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                            op.tag, op.height, min_door_h
                        ),
                        element_tag: Some(op.tag.clone()),
                        actual: Some(op.height),
                        limit: Some(min_door_h),
                    });
                }
            }
        }
    }

    // 6. Stairs
    if rules.check_stairs {
        if let Some(min_stair_w) = rules.min_stair_width_m {
            report
                .issues
                .extend(check_minimum_stair_width(&resolved.stairs, min_stair_w));
        }
        for st in &resolved.stairs {
            for fl in &st.flights {
                if let Some(max_r) = rules.max_stair_riser_m {
                    if fl.riser > max_r + 1e-3 {
                        report.issues.push(AuditIssue {
                            severity: IssueSeverity::Error,
                            rule_id: "MAX_STAIR_RISER".to_string(),
                            message: format!(
                                "บันได '{}' ลูกตั้งสูง {:.3} ม. เกินเกณฑ์ {:.2} ม.",
                                st.tag, fl.riser, max_r
                            ),
                            element_tag: Some(st.tag.clone()),
                            actual: Some(fl.riser),
                            limit: Some(max_r),
                        });
                    }
                }
                if let Some(min_t) = rules.min_stair_tread_m {
                    if fl.tread > 0.0 && fl.tread < min_t - 1e-3 {
                        report.issues.push(AuditIssue {
                            severity: IssueSeverity::Error,
                            rule_id: "MIN_STAIR_TREAD".to_string(),
                            message: format!(
                                "บันได '{}' ลูกนอนกว้าง {:.3} ม. ต่ำกว่าเกณฑ์ {:.2} ม.",
                                st.tag, fl.tread, min_t
                            ),
                            element_tag: Some(st.tag.clone()),
                            actual: Some(fl.tread),
                            limit: Some(min_t),
                        });
                    }
                }
            }
        }
    }

    // 7. Floating Columns
    if rules.check_floating_columns {
        report.issues.extend(check_floating_columns_with_tolerance(
            &resolved.columns,
            &resolved.beams,
            rules.floating_column_tolerance_m,
        ));
    }

    // 8. AABB Clash Detection
    if rules.check_clashes {
        report.issues.extend(check_clashes_with_threshold(
            &resolved.columns,
            &resolved.beams,
            &resolved.walls,
            rules.clash_volume_threshold_m3,
        ));
    }

    // Apply user severity overrides
    for issue in &mut report.issues {
        if let Some(sev) = rules.severity_overrides.get(&issue.rule_id) {
            issue.severity = sev.clone();
        }
    }

    for issue in &report.issues {
        match issue.severity {
            IssueSeverity::Pass => report.passed_count += 1,
            IssueSeverity::Warning => report.warning_count += 1,
            IssueSeverity::Error => report.error_count += 1,
        }
    }

    report.total_checks = report.issues.len();
    report
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::ProjectManifest;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_custom_compliance_rules_yaml() {
        let manifest_yaml = r#"
project:
  name: "Custom Rules Test"
spatial_structure:
  storeys:
    - id: L1
      name: Ground
      elevation: 0.0
      height: 3.0
grids:
  axes_x: { "1": 0.0, "2": 2.0 }
  axes_y: { "A": 0.0, "B": 3.0 }
elements:
  - class: IfcSpace
    tag: RM-1
    name: SmallBedroom
    height: 2.50
    placement:
      storey: L1
      boundary: [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]]
  - class: IfcStair
    tag: ST-1
    width: 0.85
    placement:
      storey: L1
  - class: IfcDoor
    tag: D-1
    width: 0.75
    placement:
      storey: L1
"#;

        let rules_yaml = r#"
profile: "CUSTOM_CONDO_2026"
min_ceiling_height_m: 2.60
min_room_area_sqm: 8.0
min_stair_width_m: 0.90
min_door_width_m: 0.80
severity_overrides:
  MIN_DOOR_WIDTH: Warning
"#;

        let manifest: ProjectManifest = serde_yaml::from_str(manifest_yaml).expect("parse manifest");
        let resolved = resolve_manifest(&manifest);
        let rules: ComplianceRules = serde_yaml::from_str(rules_yaml).expect("parse rules");

        let default_report = run_full_audit(&resolved);
        assert_eq!(default_report.profile, "TH_MR55");
        assert_eq!(default_report.error_count, 1);

        let custom_report = run_full_audit_with_rules(&resolved, &rules);
        assert_eq!(custom_report.profile, "CUSTOM_CONDO_2026");
        assert_eq!(custom_report.error_count, 3);
        assert_eq!(custom_report.warning_count, 1);
    }

    #[test]
    fn test_builtin_templates_extends_chain() {
        let mut seen = HashSet::new();
        let y3_val = parse_builtin_with_extends("bkk_zone_y3", &mut seen).expect("y3 extends");
        let y3: ComplianceRules = serde_yaml::from_value(y3_val).expect("deserialize y3");
        assert_eq!(y3.profile, "BKK_ZONE_Y3");
        assert_eq!(y3.max_far, Some(2.50));
        assert_eq!(y3.min_osr, Some(0.125));
        assert_eq!(y3.osr_mode, "to_gfa");
        // Inherited from bma_ordinance_2544 / th_mr55_full
        assert_eq!(y3.min_ceiling_height_m, 2.60);
        assert_eq!(y3.min_stair_width_m, Some(0.90));
        assert!(!y3.disclaimer.is_empty());

        let mut seen2 = HashSet::new();
        let k1_val = parse_builtin_with_extends("bkk_zone_k1", &mut seen2).expect("k1 extends");
        let k1: ComplianceRules = serde_yaml::from_value(k1_val).expect("deserialize k1");
        assert_eq!(k1.max_far, Some(0.50));
        assert_eq!(k1.max_bcr, Some(0.25));
        assert_eq!(k1.min_osr, Some(0.70));
    }
}
