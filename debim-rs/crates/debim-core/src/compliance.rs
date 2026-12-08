use crate::spatial::{
    ResolvedBeam, ResolvedColumn, ResolvedManifest, ResolvedOpening, ResolvedSpace, ResolvedStair,
    ResolvedWall,
};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs;
#[cfg(feature = "native")]
use std::path::Path;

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
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ComplianceRules {
    pub profile: String,
    pub min_ceiling_height_m: f64,
    pub min_room_area_sqm: Option<f64>,
    pub min_stair_width_m: Option<f64>,
    pub min_door_width_m: Option<f64>,
    pub floating_column_tolerance_m: f64,
    pub clash_volume_threshold_m3: f64,
    pub check_ceiling_height: bool,
    pub check_floating_columns: bool,
    pub check_clashes: bool,
    pub severity_overrides: HashMap<String, IssueSeverity>,
}

impl Default for ComplianceRules {
    fn default() -> Self {
        Self {
            profile: "TH_MR55".to_string(),
            min_ceiling_height_m: 2.40,
            min_room_area_sqm: None,
            min_stair_width_m: Some(0.90),
            min_door_width_m: Some(0.70),
            floating_column_tolerance_m: 0.20,
            clash_volume_threshold_m3: 0.05,
            check_ceiling_height: true,
            check_floating_columns: true,
            check_clashes: true,
            severity_overrides: HashMap::new(),
        }
    }
}

/// Loads custom compliance rules from a YAML or JSON file (missing fields fall back to TH_MR55 defaults).
#[cfg(feature = "native")]
pub fn load_compliance_rules<P: AsRef<Path>>(path: P) -> Result<ComplianceRules, String> {
    let path = path.as_ref();
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read rules file '{}': {}", path.display(), e))?;

    if path.extension().and_then(|s| s.to_str()) == Some("json") {
        serde_json::from_str(&content)
            .map_err(|e| format!("Invalid JSON in rules file '{}': {}", path.display(), e))
    } else {
        serde_yaml::from_str(&content)
            .map_err(|e| format!("Invalid YAML in rules file '{}': {}", path.display(), e))
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct AuditReport {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub profile: String,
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

/// Checks Thai Ministerial Regulation No. 55: Minimum clear ceiling height >= 2.40m for habitable spaces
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
            });
        }
    }
    issues
}

/// Checks minimum habitable room area if configured in rules
pub fn check_minimum_room_area(spaces: &[ResolvedSpace], min_area: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for sp in spaces {
        if sp.area > 0.0 && sp.area < min_area {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "MIN_ROOM_AREA".to_string(),
                message: format!(
                    "ห้อง '{}' (Tag: {}) มีพื้นที่ {:.2} ตร.ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ตร.ม.",
                    sp.name, sp.tag, sp.area, min_area
                ),
                element_tag: Some(sp.tag.clone()),
            });
        }
    }
    issues
}

/// Checks minimum stair width (e.g. Thai MR 55 >= 0.90m for residential)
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
            });
        }
    }
    issues
}

/// Checks minimum door width (e.g. Thai MR 55 >= 0.70m)
pub fn check_minimum_door_width(openings: &[ResolvedOpening], min_width: f64) -> Vec<AuditIssue> {
    let mut issues = Vec::new();
    for op in openings {
        if op.class == "IfcDoor" && op.width < min_width {
            issues.push(AuditIssue {
                severity: IssueSeverity::Error,
                rule_id: "MIN_DOOR_WIDTH".to_string(),
                message: format!(
                    "ประตู '{}' มีความกว้าง {:.2} ม. ต่ำกว่าเกณฑ์ขั้นต่ำ {:.2} ม.",
                    op.tag, op.width, min_width
                ),
                element_tag: Some(op.tag.clone()),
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
        // If column is at base elevation (z == 0.0), it sits on ground/foundation -> OK
        if col.z <= 0.05 {
            continue;
        }

        // Check if there is another column directly beneath it
        let supported_by_col = columns.iter().any(|c_below| {
            let dx = (c_below.x - col.x).abs();
            let dy = (c_below.y - col.y).abs();
            let is_under = (col.z - (c_below.z + c_below.height)).abs() < tol;
            dx < (col.width / 2.0) && dy < (col.depth / 2.0) && is_under
        });

        // Or check if column base sits on a beam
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

    // 1. Column Bounding Boxes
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

    // 2. Beam Bounding Boxes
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

    // 3. Wall Bounding Boxes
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
            // Non-collinear beams (cross/tee) or walls (L-corner/T-junction)
            dot < 0.7
        } else {
            false
        }
    };

    let mut issues = Vec::new();
    let n = bboxes.len();
    for i in 0..n {
        for j in (i + 1)..n {
            // Check clash only between same classes (e.g. duplicate elements) or unexpected intersections
            if bboxes[i].intersects(&bboxes[j]) {
                if is_intentional_junction(&bboxes[i], &bboxes[j]) {
                    continue;
                }
                // If two identical classes intersect heavily, it's likely a duplicate placement
                let overlap_x = (bboxes[i].max[0].min(bboxes[j].max[0]) - bboxes[i].min[0].max(bboxes[j].min[0])).max(0.0);
                let overlap_y = (bboxes[i].max[1].min(bboxes[j].max[1]) - bboxes[i].min[1].max(bboxes[j].min[1])).max(0.0);
                let overlap_z = (bboxes[i].max[2].min(bboxes[j].max[2]) - bboxes[i].min[2].max(bboxes[j].min[2])).max(0.0);
                let overlap_vol = overlap_x * overlap_y * overlap_z;

                // Threshold: significant volumetric clash
                if overlap_vol > clash_threshold_m3 && bboxes[i].class == bboxes[j].class {
                    issues.push(AuditIssue {
                        severity: IssueSeverity::Warning,
                        rule_id: "GEOMETRY_AABB_CLASH".to_string(),
                        message: format!(
                            "พบการชนกันเชิงมิติ (Clash) ระหว่าง {} '{}' และ {} '{}' (ปริมาตรทับซ้อน {:.3} m³)",
                            bboxes[i].class, bboxes[i].tag, bboxes[j].class, bboxes[j].tag, overlap_vol
                        ),
                        element_tag: Some(bboxes[i].tag.clone()),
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
    let mut report = AuditReport {
        schema_version: crate::default_json_schema_version(),
        profile: rules.profile.clone(),
        ..Default::default()
    };

    // 1. Ceiling Height Check
    if rules.check_ceiling_height {
        report
            .issues
            .extend(check_minimum_ceiling_height(&resolved.spaces, rules.min_ceiling_height_m));
    }

    // 2. Room Area Check (optional)
    if let Some(min_area) = rules.min_room_area_sqm {
        report
            .issues
            .extend(check_minimum_room_area(&resolved.spaces, min_area));
    }

    // 3. Stair Width Check (optional)
    if let Some(min_stair_w) = rules.min_stair_width_m {
        report
            .issues
            .extend(check_minimum_stair_width(&resolved.stairs, min_stair_w));
    }

    // 4. Door Width Check (optional)
    if let Some(min_door_w) = rules.min_door_width_m {
        report
            .issues
            .extend(check_minimum_door_width(&resolved.openings, min_door_w));
    }

    // 5. Floating Column Check
    if rules.check_floating_columns {
        report.issues.extend(check_floating_columns_with_tolerance(
            &resolved.columns,
            &resolved.beams,
            rules.floating_column_tolerance_m,
        ));
    }

    // 6. AABB Clash Detection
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

        // Under default TH_MR55 (2.40m ceiling, no room area limit, 0.70m door), only stair (0.85 < 0.90) fails
        let default_report = run_full_audit(&resolved);
        assert_eq!(default_report.profile, "TH_MR55");
        assert_eq!(default_report.error_count, 1);

        // Under custom rules: ceiling (2.50 < 2.60 -> Error), area (6.0 < 8.0 -> Error),
        // stair (0.85 < 0.90 -> Error), door (0.75 < 0.80 -> overridden to Warning)
        let custom_report = run_full_audit_with_rules(&resolved, &rules);
        assert_eq!(custom_report.profile, "CUSTOM_CONDO_2026");
        assert_eq!(custom_report.error_count, 3);
        assert_eq!(custom_report.warning_count, 1);
    }
}
