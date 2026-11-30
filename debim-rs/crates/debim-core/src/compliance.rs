use crate::spatial::{ResolvedBeam, ResolvedColumn, ResolvedManifest, ResolvedSpace, ResolvedWall};
use serde::{Deserialize, Serialize};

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

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct AuditReport {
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

/// Checks structural continuity: upper columns must be supported by lower columns, beams, or ground
pub fn check_floating_columns(columns: &[ResolvedColumn], beams: &[ResolvedBeam]) -> Vec<AuditIssue> {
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
            let is_under = (col.z - (c_below.z + c_below.height)).abs() < 0.2;
            dx < (col.width / 2.0) && dy < (col.depth / 2.0) && is_under
        });

        // Or check if column base sits on a beam
        let supported_by_beam = beams.iter().any(|b| {
            let is_on_z = (col.z - b.start[2]).abs() < 0.2;
            let min_x = b.start[0].min(b.end[0]) - 0.2;
            let max_x = b.start[0].max(b.end[0]) + 0.2;
            let min_y = b.start[1].min(b.end[1]) - 0.2;
            let max_y = b.start[1].max(b.end[1]) + 0.2;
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

    let mut issues = Vec::new();
    let n = bboxes.len();
    for i in 0..n {
        for j in (i + 1)..n {
            // Check clash only between same classes (e.g. duplicate elements) or unexpected intersections
            if bboxes[i].intersects(&bboxes[j]) {
                // If two identical classes intersect heavily, it's likely a duplicate placement
                let overlap_x = (bboxes[i].max[0].min(bboxes[j].max[0]) - bboxes[i].min[0].max(bboxes[j].min[0])).max(0.0);
                let overlap_y = (bboxes[i].max[1].min(bboxes[j].max[1]) - bboxes[i].min[1].max(bboxes[j].min[1])).max(0.0);
                let overlap_z = (bboxes[i].max[2].min(bboxes[j].max[2]) - bboxes[i].min[2].max(bboxes[j].min[2])).max(0.0);
                let overlap_vol = overlap_x * overlap_y * overlap_z;

                // Threshold: significant volumetric clash (> 0.05 m3)
                if overlap_vol > 0.05 && bboxes[i].class == bboxes[j].class {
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
    let mut report = AuditReport::default();

    // 1. Ceiling Height Check
    let h_issues = check_minimum_ceiling_height(&resolved.spaces, 2.40);
    report.issues.extend(h_issues);

    // 2. Floating Column Check
    let float_issues = check_floating_columns(&resolved.columns, &resolved.beams);
    report.issues.extend(float_issues);

    // 3. AABB Clash Detection
    let clash_issues = check_clashes(&resolved.columns, &resolved.beams, &resolved.walls);
    report.issues.extend(clash_issues);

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
