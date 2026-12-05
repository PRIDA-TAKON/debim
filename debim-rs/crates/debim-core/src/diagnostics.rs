use crate::ast::{Grids, ProjectManifest};
use crate::spatial::{calc_shoelace_area, expand_manifest, resolve_point2d};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum DiagnosticLevel {
    Error,
    Warning,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Diagnostic {
    pub code: String,
    pub level: DiagnosticLevel,
    pub element: Option<String>,
    pub field: String,
    pub message: String,
    pub hint: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ValidationReport {
    pub valid: bool,
    pub error_count: usize,
    pub warning_count: usize,
    pub diagnostics: Vec<Diagnostic>,
}

fn sorted_keys(map: &std::collections::HashMap<String, f64>) -> Vec<String> {
    let mut keys: Vec<String> = map.keys().cloned().collect();
    keys.sort();
    keys
}

fn extract_base_axis(val: &serde_json::Value) -> Option<String> {
    let s = val.as_str()?.trim();
    if s.parse::<f64>().is_ok() {
        // Still return string so we can check if it's a numeric axis name like "1"
        return Some(s.to_string());
    }
    if let Some((axis, _)) = s.split_once('+') {
        Some(axis.trim().to_string())
    } else if let Some((axis, _)) = s.split_once('-') {
        let a = axis.trim();
        if a.is_empty() {
            None
        } else {
            Some(a.to_string())
        }
    } else {
        Some(s.to_string())
    }
}

fn validate_point_ref(
    point_val: &serde_json::Value,
    grids: &Grids,
    elem_tag: &str,
    field: &str,
    diags: &mut Vec<Diagnostic>,
) {
    // 1. Explicit radial object syntax: { r, theta, radial? }
    if let Some(obj) = point_val.as_object() {
        if let (Some(r_val), Some(t_val)) = (obj.get("r"), obj.get("theta")) {
            let rg = if let Some(name) = obj.get("radial").and_then(|v| v.as_str()) {
                match grids.radial_grids.get(name) {
                    Some(g) => Some(g),
                    None => {
                        let avail: Vec<String> = grids.radial_grids.keys().cloned().collect();
                        diags.push(Diagnostic {
                            code: "E101_UNKNOWN_RADIAL_GRID".to_string(),
                            level: DiagnosticLevel::Error,
                            element: Some(elem_tag.to_string()),
                            field: format!("{}.radial", field),
                            message: format!("Named radial grid '{}' is not defined.", name),
                            hint: format!("Available radial_grids: {:?}", avail),
                        });
                        return;
                    }
                }
            } else {
                grids.radial.as_ref()
            };

            if let Some(rg) = rg {
                if let Some(r_axis) = extract_base_axis(r_val) {
                    if r_axis.parse::<f64>().is_err() && !rg.axes_r.contains_key(&r_axis) {
                        diags.push(Diagnostic {
                            code: "E101_UNKNOWN_GRID_AXIS".to_string(),
                            level: DiagnosticLevel::Error,
                            element: Some(elem_tag.to_string()),
                            field: format!("{}.r", field),
                            message: format!("Radial axis '{}' not found in radial.axes_r.", r_axis),
                            hint: format!("Available radial.axes_r: {:?}", sorted_keys(&rg.axes_r)),
                        });
                    }
                }
                if let Some(t_axis) = extract_base_axis(t_val) {
                    if t_axis.parse::<f64>().is_err() && !rg.axes_theta.contains_key(&t_axis) {
                        diags.push(Diagnostic {
                            code: "E101_UNKNOWN_GRID_AXIS".to_string(),
                            level: DiagnosticLevel::Error,
                            element: Some(elem_tag.to_string()),
                            field: format!("{}.theta", field),
                            message: format!("Angle axis '{}' not found in radial.axes_theta.", t_axis),
                            hint: format!("Available radial.axes_theta: {:?}", sorted_keys(&rg.axes_theta)),
                        });
                    }
                }
            }
            return;
        }
    }

    // 2. Tuple syntax: [GX, GY] or [GR, GT]
    if let Some(arr) = point_val.as_array() {
        if arr.len() < 2 {
            diags.push(Diagnostic {
                code: "E101_INVALID_GRID_TUPLE".to_string(),
                level: DiagnosticLevel::Error,
                element: Some(elem_tag.to_string()),
                field: field.to_string(),
                message: format!("Grid coordinate tuple must have 2 items, found {}.", arr.len()),
                hint: "Use [axis_x, axis_y] or { r: 'R1', theta: 'T1' }.".to_string(),
            });
            return;
        }

        let a0 = extract_base_axis(&arr[0]);
        let a1 = extract_base_axis(&arr[1]);

        let in_cart_x = a0.as_ref().map(|k| grids.axes_x.contains_key(k)).unwrap_or(false);
        let in_cart_y = a1.as_ref().map(|k| grids.axes_y.contains_key(k)).unwrap_or(false);
        let in_rad_r = grids
            .radial
            .as_ref()
            .and_then(|rg| a0.as_ref().map(|k| rg.axes_r.contains_key(k)))
            .unwrap_or(false);
        let in_rad_t = grids
            .radial
            .as_ref()
            .and_then(|rg| a1.as_ref().map(|k| rg.axes_theta.contains_key(k)))
            .unwrap_or(false);

        // Any string axis name not found in Cartesian or Radial axes -> report error
        // (Raw numeric coordinates should be YAML numbers, not quoted strings)
        if let Some(k0) = &a0 {
            if !in_cart_x && !in_rad_r {
                diags.push(Diagnostic {
                    code: "E101_UNKNOWN_GRID_AXIS".to_string(),
                    level: DiagnosticLevel::Error,
                    element: Some(elem_tag.to_string()),
                    field: format!("{}[0]", field),
                    message: format!("Grid axis '{}' not found in axes_x or radial.axes_r.", k0),
                    hint: format!(
                        "Available axes_x: {:?}{}",
                        sorted_keys(&grids.axes_x),
                        grids
                            .radial
                            .as_ref()
                            .map(|rg| format!(", radial.axes_r: {:?}", sorted_keys(&rg.axes_r)))
                            .unwrap_or_default()
                    ),
                });
            }
        }
        if let Some(k1) = &a1 {
            if !in_cart_y && !in_rad_t {
                diags.push(Diagnostic {
                    code: "E101_UNKNOWN_GRID_AXIS".to_string(),
                    level: DiagnosticLevel::Error,
                    element: Some(elem_tag.to_string()),
                    field: format!("{}[1]", field),
                    message: format!("Grid axis '{}' not found in axes_y or radial.axes_theta.", k1),
                    hint: format!(
                        "Available axes_y: {:?}{}",
                        sorted_keys(&grids.axes_y),
                        grids
                            .radial
                            .as_ref()
                            .map(|rg| format!(", radial.axes_theta: {:?}", sorted_keys(&rg.axes_theta)))
                            .unwrap_or_default()
                    ),
                });
            }
        }
    }
}

/// Performs deep semantic validation on a ProjectManifest and produces AI-actionable diagnostics.
pub fn validate_manifest(manifest: &ProjectManifest) -> ValidationReport {
    let mut diags: Vec<Diagnostic> = Vec::new();

    // 0. Validate component references and repeat_storeys before expansion
    let declared_storeys: HashSet<&str> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| s.id.as_str())
        .collect();
    for (idx, elem) in manifest.elements.iter().enumerate() {
        if let Some(comp_name) = &elem.component {
            if !manifest.components.contains_key(comp_name) {
                let mut avail: Vec<&str> = manifest.components.keys().map(|s| s.as_str()).collect();
                avail.sort();
                let tag = elem
                    .tag
                    .clone()
                    .unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));
                diags.push(Diagnostic {
                    code: "E107_UNKNOWN_COMPONENT".to_string(),
                    level: DiagnosticLevel::Error,
                    element: Some(tag),
                    field: "component".to_string(),
                    message: format!("Component '{}' is not defined in manifest.components.", comp_name),
                    hint: format!("Declared components: {:?}", avail),
                });
            }
        }
    }
    if !declared_storeys.is_empty() {
        for (r_idx, rule) in manifest.repeat_storeys.iter().enumerate() {
            if !declared_storeys.contains(rule.template_storey.as_str()) {
                let mut avail: Vec<&str> = declared_storeys.iter().copied().collect();
                avail.sort();
                diags.push(Diagnostic {
                    code: "E102_UNKNOWN_STOREY".to_string(),
                    level: DiagnosticLevel::Error,
                    element: None,
                    field: format!("repeat_storeys[{}].template_storey", r_idx),
                    message: format!(
                        "Template storey '{}' not found in spatial_structure.storeys.",
                        rule.template_storey
                    ),
                    hint: format!("Available storeys: {:?}", avail),
                });
            }
        }
    }

    let expanded_owned;
    let manifest = if !manifest.components.is_empty() || !manifest.repeat_storeys.is_empty() {
        expanded_owned = expand_manifest(manifest);
        &expanded_owned
    } else {
        manifest
    };

    // 1. Validate Radial Grid radii >= 0
    if let Some(rg) = &manifest.grids.radial {
        for (axis, &r) in &rg.axes_r {
            if r < 0.0 {
                diags.push(Diagnostic {
                    code: "E103_NEGATIVE_RADIUS".to_string(),
                    level: DiagnosticLevel::Error,
                    element: None,
                    field: format!("grids.radial.axes_r.{}", axis),
                    message: format!("Radial axis '{}' has negative radius ({:.3}m).", axis, r),
                    hint: "Set radius to a non-negative value (>= 0.0).".to_string(),
                });
            }
        }
    }
    for (grid_name, rg) in &manifest.grids.radial_grids {
        for (axis, &r) in &rg.axes_r {
            if r < 0.0 {
                diags.push(Diagnostic {
                    code: "E103_NEGATIVE_RADIUS".to_string(),
                    level: DiagnosticLevel::Error,
                    element: None,
                    field: format!("grids.radial_grids.{}.axes_r.{}", grid_name, axis),
                    message: format!(
                        "Radial grid '{}' axis '{}' has negative radius ({:.3}m).",
                        grid_name, axis, r
                    ),
                    hint: "Set radius to a non-negative value (>= 0.0).".to_string(),
                });
            }
        }
    }

    // Collect known storeys & materials
    let storey_ids: Vec<String> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| s.id.clone())
        .collect();
    let storey_set: HashSet<&str> = storey_ids.iter().map(|s| s.as_str()).collect();
    let material_ids: HashSet<&str> = manifest.materials.iter().map(|m| m.id.as_str()).collect();
    let mut seen_tags: HashSet<String> = HashSet::new();

    // 2. Validate every element
    for (idx, elem) in manifest.elements.iter().enumerate() {
        let tag = elem
            .tag
            .clone()
            .unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));

        if let Some(explicit_tag) = &elem.tag {
            if !seen_tags.insert(explicit_tag.clone()) {
                diags.push(Diagnostic {
                    code: "W201_DUPLICATE_TAG".to_string(),
                    level: DiagnosticLevel::Warning,
                    element: Some(tag.clone()),
                    field: "tag".to_string(),
                    message: format!("Duplicate element tag '{}'.", explicit_tag),
                    hint: "Assign a unique tag per element for deterministic QTO and IFC tracking.".to_string(),
                });
            }
        }

        if !material_ids.is_empty() {
            if let Some(mat) = &elem.material {
                if !material_ids.contains(mat.as_str()) {
                    let mut avail: Vec<&str> = material_ids.iter().copied().collect();
                    avail.sort();
                    diags.push(Diagnostic {
                        code: "W202_UNKNOWN_MATERIAL".to_string(),
                        level: DiagnosticLevel::Warning,
                        element: Some(tag.clone()),
                        field: "material".to_string(),
                        message: format!("Material '{}' is not declared in manifest.materials.", mat),
                        hint: format!("Declared materials: {:?}", avail),
                    });
                }
            }
        }

        let Some(placement) = &elem.placement else {
            if matches!(
                elem.class.as_str(),
                "IfcColumn" | "IfcBeam" | "IfcWall" | "IfcSlab" | "IfcSpace" | "IfcRoof"
            ) {
                diags.push(Diagnostic {
                    code: "E106_MISSING_PLACEMENT".to_string(),
                    level: DiagnosticLevel::Error,
                    element: Some(tag.clone()),
                    field: "placement".to_string(),
                    message: format!("Element '{}' ({}) is missing 'placement'.", tag, elem.class),
                    hint: "Add a placement block with storey and grid/from_grid/to_grid/boundary.".to_string(),
                });
            }
            continue;
        };

        // Check storey reference if storeys are declared
        if !storey_set.is_empty() {
            for (field_name, st_opt) in [
                ("placement.storey", &placement.storey),
                ("placement.base_storey", &placement.base_storey),
                ("placement.top_storey", &placement.top_storey),
            ] {
                if let Some(st_id) = st_opt {
                    if !storey_set.contains(st_id.as_str()) {
                        diags.push(Diagnostic {
                            code: "E102_UNKNOWN_STOREY".to_string(),
                            level: DiagnosticLevel::Error,
                            element: Some(tag.clone()),
                            field: field_name.to_string(),
                            message: format!("Storey '{}' not found in spatial_structure.storeys.", st_id),
                            hint: format!("Available storeys: {:?}", storey_ids),
                        });
                    }
                }
            }
        }

        match elem.class.as_str() {
            "IfcColumn" => {
                if let Some(g) = &placement.grid {
                    validate_point_ref(g, &manifest.grids, &tag, "placement.grid", &mut diags);
                } else {
                    diags.push(Diagnostic {
                        code: "E106_MISSING_PLACEMENT".to_string(),
                        level: DiagnosticLevel::Error,
                        element: Some(tag.clone()),
                        field: "placement.grid".to_string(),
                        message: format!("IfcColumn '{}' is missing 'placement.grid'.", tag),
                        hint: "Specify placement.grid: ['1', 'A'] or { r: 'R1', theta: 'T1' }.".to_string(),
                    });
                }
            }
            "IfcBeam" | "IfcWall" => {
                if let Some(fg) = &placement.from_grid {
                    validate_point_ref(fg, &manifest.grids, &tag, "placement.from_grid", &mut diags);
                }
                if let Some(tg) = &placement.to_grid {
                    validate_point_ref(tg, &manifest.grids, &tag, "placement.to_grid", &mut diags);
                }
                if let (Some(fg), Some(tg)) = (&placement.from_grid, &placement.to_grid) {
                    let p1 = resolve_point2d(fg, &manifest.grids);
                    let p2 = resolve_point2d(tg, &manifest.grids);
                    let len = ((p2[0] - p1[0]).powi(2) + (p2[1] - p1[1]).powi(2)).sqrt();
                    if len < 1e-4 {
                        diags.push(Diagnostic {
                            code: "E104_ZERO_LENGTH_ELEMENT".to_string(),
                            level: DiagnosticLevel::Error,
                            element: Some(tag.clone()),
                            field: "placement.from_grid / to_grid".to_string(),
                            message: format!(
                                "{} '{}' resolves to zero length (start == end at [{:.3}, {:.3}]).",
                                elem.class, tag, p1[0], p1[1]
                            ),
                            hint: "Ensure from_grid and to_grid resolve to two distinct 2D points.".to_string(),
                        });
                    }
                }
            }
            "IfcSlab" | "IfcSpace" | "IfcRoof" => {
                let pts: Vec<[f64; 2]> = if let Some(bp) = &placement.boundary_points {
                    bp.clone()
                } else if let Some(b) = &placement.boundary {
                    for (bi, pt) in b.iter().enumerate() {
                        validate_point_ref(
                            pt,
                            &manifest.grids,
                            &tag,
                            &format!("placement.boundary[{}]", bi),
                            &mut diags,
                        );
                    }
                    b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                } else {
                    Vec::new()
                };

                if pts.len() < 3 {
                    diags.push(Diagnostic {
                        code: "E105_INVALID_BOUNDARY".to_string(),
                        level: DiagnosticLevel::Error,
                        element: Some(tag.clone()),
                        field: "placement.boundary".to_string(),
                        message: format!(
                            "{} '{}' boundary requires at least 3 points, found {}.",
                            elem.class,
                            tag,
                            pts.len()
                        ),
                        hint: "Provide at least 3 non-collinear vertices in placement.boundary or boundary_points.".to_string(),
                    });
                } else if calc_shoelace_area(&pts) < 1e-4 {
                    diags.push(Diagnostic {
                        code: "E105_INVALID_BOUNDARY".to_string(),
                        level: DiagnosticLevel::Error,
                        element: Some(tag.clone()),
                        field: "placement.boundary".to_string(),
                        message: format!("{} '{}' has degenerate zero-area boundary polygon.", elem.class, tag),
                        hint: "Check that boundary vertices are not duplicated or collinear.".to_string(),
                    });
                }
            }
            _ => {}
        }
    }

    let error_count = diags
        .iter()
        .filter(|d| d.level == DiagnosticLevel::Error)
        .count();
    let warning_count = diags
        .iter()
        .filter(|d| d.level == DiagnosticLevel::Warning)
        .count();

    ValidationReport {
        valid: error_count == 0,
        error_count,
        warning_count,
        diagnostics: diags,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ai_diagnostics_catches_bad_grid_storey_and_zero_length() {
        let yaml = r#"
project:
  name: "Broken AI Draft"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.5 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
elements:
  - class: IfcColumn
    tag: C-BAD-GRID
    placement: { grid: ["99", "Z"], storey: L1 }
  - class: IfcColumn
    tag: C-BAD-STOREY
    placement: { grid: ["1", "A"], storey: L9 }
  - class: IfcWall
    tag: W-ZERO
    placement: { from_grid: ["1", "A"], to_grid: ["1", "A"], storey: L1 }
  - class: IfcSlab
    tag: S-BAD
    placement: { boundary: [["1", "A"], ["2", "A"]], storey: L1 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
        let report = validate_manifest(&manifest);
        assert!(!report.valid);
        assert!(report.error_count >= 5);
        assert!(report.diagnostics.iter().any(|d| d.code == "E101_UNKNOWN_GRID_AXIS"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E102_UNKNOWN_STOREY"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E104_ZERO_LENGTH_ELEMENT"));
        assert!(report.diagnostics.iter().any(|d| d.code == "E105_INVALID_BOUNDARY"));
    }
}
