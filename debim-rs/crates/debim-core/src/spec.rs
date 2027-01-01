use crate::ast::ProjectManifest;
use crate::qto::calculate_qto;
use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};
#[cfg(feature = "native")]
use std::fs;
#[cfg(feature = "native")]
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct SpecDocumentMeta {
    pub title: String,
    pub standard: String,
    pub author: String,
}

impl Default for SpecDocumentMeta {
    fn default() -> Self {
        Self {
            title: "Architectural & Structural Specification Book".to_string(),
            standard: "CSI MasterFormat".to_string(),
            author: "deBIM Spec Compiler".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SpecSection {
    #[serde(default)]
    pub division: String,
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub standard: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub execution: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct SpecMap {
    pub document: SpecDocumentMeta,
    pub materials: HashMap<String, SpecSection>,
    pub classes: HashMap<String, SpecSection>,
}

#[cfg(feature = "native")]
pub fn load_spec_map<P: AsRef<Path>>(path: P) -> Result<SpecMap, String> {
    let path = path.as_ref();
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read spec map '{}': {}", path.display(), e))?;
    if path.extension().and_then(|s| s.to_str()) == Some("json") {
        serde_json::from_str(&content)
            .map_err(|e| format!("Invalid JSON in spec map '{}': {}", path.display(), e))
    } else {
        serde_yaml::from_str(&content)
            .map_err(|e| format!("Invalid YAML in spec map '{}': {}", path.display(), e))
    }
}

pub fn compile_spec_markdown(
    manifest: &ProjectManifest,
    resolved: &ResolvedManifest,
    spec_map: &SpecMap,
) -> String {
    let qto = calculate_qto(resolved);

    // Collect active materials & element tags per material/class
    let mut mat_tags: HashMap<String, Vec<String>> = HashMap::new();
    let mut class_tags: HashMap<String, Vec<String>> = HashMap::new();

    for m in &manifest.materials {
        mat_tags.entry(m.id.clone()).or_default();
    }
    for item in &qto.items {
        if !item.material.is_empty() && item.material != "DEFAULT_MAT" {
            mat_tags
                .entry(item.material.clone())
                .or_default()
                .push(item.tag.clone());
        }
        class_tags
            .entry(item.class.clone())
            .or_default()
            .push(item.tag.clone());
    }
    for op in &resolved.openings {
        class_tags
            .entry(op.class.clone())
            .or_default()
            .push(op.tag.clone());
    }

    // Sort matched sections by (division, key)
    let mut ordered_sections: BTreeMap<(String, String), (&SpecSection, Vec<String>)> = BTreeMap::new();
    let mut unmapped_materials: BTreeSet<String> = BTreeSet::new();

    for (mat_id, tags) in &mat_tags {
        if let Some(sec) = spec_map.materials.get(mat_id) {
            ordered_sections.insert(
                (sec.division.clone(), format!("MAT:{}", mat_id)),
                (sec, tags.clone()),
            );
        } else {
            unmapped_materials.insert(mat_id.clone());
        }
    }

    for (cls, tags) in &class_tags {
        if let Some(sec) = spec_map.classes.get(cls) {
            ordered_sections.insert(
                (sec.division.clone(), format!("CLS:{}", cls)),
                (sec, tags.clone()),
            );
        }
    }

    let mut md = String::new();
    md.push_str(&format!("# {}\n\n", spec_map.document.title));
    md.push_str(&format!(
        "- **Project:** {} (`{}`)\n- **Standard:** {}\n- **Author:** {}\n- **Storeys:** {} | **Elements:** {}\n\n---\n\n",
        manifest.project.name,
        manifest.project.id,
        spec_map.document.standard,
        spec_map.document.author,
        resolved.storeys.len(),
        qto.element_count + resolved.openings.len()
    ));

    // Table of Contents
    md.push_str("## Table of Contents\n\n");
    for ((div, _), (sec, _)) in &ordered_sections {
        md.push_str(&format!("- **Section {}** — {}\n", div, sec.title));
    }
    md.push_str("\n---\n\n");

    // Sections
    for ((div, key), (sec, tags)) in &ordered_sections {
        md.push_str(&format!("## Section {} — {}\n\n", div, sec.title));
        if !sec.standard.is_empty() {
            md.push_str(&format!("**Reference Standard:** `{}`  \n", sec.standard));
        }
        md.push_str(&format!("**Source Key:** `{}`\n\n", key));
        if !sec.description.is_empty() {
            md.push_str(&format!("### Part 1 — General & Materials\n\n{}\n\n", sec.description));
        }
        if !sec.execution.is_empty() {
            md.push_str("### Part 2 — Execution & Quality Control\n\n");
            for step in &sec.execution {
                md.push_str(&format!("- {}\n", step));
            }
            md.push('\n');
        }
        if !tags.is_empty() {
            let preview: Vec<&str> = tags.iter().take(20).map(|s| s.as_str()).collect();
            let suffix = if tags.len() > 20 {
                format!(" (+{} more)", tags.len() - 20)
            } else {
                String::new()
            };
            md.push_str(&format!(
                "**Applicable Model Elements ({}):** `{}`{}\n\n",
                tags.len(),
                preview.join("`, `"),
                suffix
            ));
        }
        md.push_str("---\n\n");
    }

    if !unmapped_materials.is_empty() {
        md.push_str("## Unmapped Materials (Action Required)\n\n");
        for m in &unmapped_materials {
            md.push_str(&format!("- `{}` — not found in `spec_map.yaml`\n", m));
        }
        md.push('\n');
    }

    md
}

// ============================================================================
// CSI MasterFormat Specification Book (`specs.yaml` / `specifications:` schema)
// (Matches Python src/debim/spec/schema.py & src/debim/spec/builder.py)
// ============================================================================

fn masterformat_division_title(code: &str) -> &'static str {
    match code {
        "00" => "Procurement and Contracting Requirements",
        "01" => "General Requirements",
        "02" => "Existing Conditions",
        "03" => "Concrete",
        "04" => "Masonry",
        "05" => "Metals",
        "06" => "Wood, Plastics, and Composites",
        "07" => "Thermal and Moisture Protection",
        "08" => "Openings",
        "09" => "Finishes",
        "10" => "Specialties",
        "11" => "Equipment",
        "12" => "Furnishings",
        "13" => "Special Construction",
        "14" => "Conveying Equipment",
        "21" => "Fire Suppression",
        "22" => "Plumbing",
        "23" => "Heating, Ventilating, and Air Conditioning (HVAC)",
        "25" => "Integrated Automation",
        "26" => "Electrical",
        "27" => "Communications",
        "28" => "Electronic Safety and Security",
        "31" => "Earthwork",
        "32" => "Exterior Improvements",
        "33" => "Utilities",
        "34" => "Transportation",
        "35" => "Waterway and Marine Construction",
        "40" => "Process Interconnections",
        "41" => "Material Processing and Handling Equipment",
        "42" => "Process Heating, Cooling, and Drying Equipment",
        "43" => "Process Gas and Liquid Handling, Purification and Storage Equipment",
        "44" => "Pollution and Waste Control Equipment",
        "45" => "Industry-Specific Manufacturing Equipment",
        "48" => "Electrical Power Generation",
        _ => "General / Unassigned Specifications",
    }
}

pub fn get_masterformat_division(masterformat: Option<&str>) -> (String, String) {
    let s = masterformat.unwrap_or("").trim();
    if s.is_empty() {
        return ("99".to_string(), "General / Unassigned Specifications".to_string());
    }
    let bytes = s.as_bytes();
    for i in 0..bytes.len().saturating_sub(1) {
        if bytes[i].is_ascii_digit() && bytes[i + 1].is_ascii_digit() {
            let code = format!("{}{}", bytes[i] as char, bytes[i + 1] as char);
            let title = masterformat_division_title(&code);
            return (code.clone(), format!("Division {} - {}", code, title));
        }
    }
    ("99".to_string(), "General / Unassigned Specifications".to_string())
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct MaterialSpecEntry {
    pub id: String,
    pub name: String,
    #[serde(default)]
    pub category: Option<String>,
    #[serde(default)]
    pub manufacturer: Option<String>,
    #[serde(default)]
    pub masterformat: Option<String>,
    #[serde(default)]
    pub warranty_years: Option<i64>,
    #[serde(default)]
    pub out_of_scope: bool,
    #[serde(default)]
    pub needs_review: bool,
    #[serde(default)]
    pub standards: BTreeMap<String, String>,
    #[serde(default)]
    pub general_properties: Option<serde_json::Value>,
    #[serde(default)]
    pub surface_preparation: Option<serde_json::Value>,
    #[serde(default)]
    pub application_system: Option<serde_json::Value>,
    #[serde(default)]
    pub clauses: Option<serde_json::Value>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SpecificationManifest {
    #[serde(default, alias = "specs")]
    pub specifications: Vec<MaterialSpecEntry>,
}

fn format_clause_value(val: &serde_json::Value) -> String {
    match val {
        serde_json::Value::Null => String::new(),
        serde_json::Value::String(s) => s.trim().to_string(),
        serde_json::Value::Array(arr) => {
            let mut lines = Vec::new();
            for item in arr {
                match item {
                    serde_json::Value::String(s) => lines.push(format!("- {}", s.trim())),
                    serde_json::Value::Object(map) => {
                        for (k, v) in map {
                            let vs = match v {
                                serde_json::Value::String(s) => s.clone(),
                                _ => v.to_string(),
                            };
                            lines.push(format!("- **{}**: {}", k, vs));
                        }
                    }
                    _ => lines.push(format!("- {}", item)),
                }
            }
            lines.join("\n")
        }
        serde_json::Value::Object(map) => map
            .iter()
            .map(|(k, v)| {
                let vs = match v {
                    serde_json::Value::String(s) => s.clone(),
                    _ => v.to_string(),
                };
                format!("- **{}**: {}", k.replace('_', " "), vs)
            })
            .collect::<Vec<_>>()
            .join("\n"),
        other => other.to_string(),
    }
}

fn collect_element_materials_recursive(
    elements: &[crate::ast::Element],
    referenced: &mut BTreeSet<String>,
    elem_map: &mut BTreeMap<String, Vec<String>>,
) {
    for el in elements {
        let tag = el.tag.as_deref().unwrap_or("");
        if let Some(ref mat) = el.material {
            let m = mat.trim();
            if !m.is_empty() && m != "DEFAULT_MAT" {
                referenced.insert(m.to_string());
                if !tag.is_empty() {
                    elem_map
                        .entry(m.to_string())
                        .or_default()
                        .push(tag.to_string());
                }
            }
        }
        if !el.children.is_empty() {
            collect_element_materials_recursive(&el.children, referenced, elem_map);
        }
    }
}

#[cfg(feature = "native")]
pub fn load_spec_manifest<P: AsRef<Path>>(path: P) -> Result<SpecificationManifest, String> {
    let path = path.as_ref();
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read specs file '{}': {}", path.display(), e))?;
    parse_spec_manifest_str(&content)
        .map_err(|e| format!("Invalid specs file '{}': {}", path.display(), e))
}

pub fn parse_spec_manifest_str(content: &str) -> Result<SpecificationManifest, String> {
    if let Ok(m) = serde_json::from_str::<SpecificationManifest>(content) {
        if !m.specifications.is_empty() {
            return Ok(m);
        }
    }
    serde_yaml::from_str::<SpecificationManifest>(content).map_err(|e| e.to_string())
}

pub fn compile_specification_book_markdown(
    manifest: &ProjectManifest,
    spec_manifest: &SpecificationManifest,
    title: &str,
) -> String {
    let mut referenced_mats: BTreeSet<String> = BTreeSet::new();
    let mut mat_elem_map: BTreeMap<String, Vec<String>> = BTreeMap::new();
    collect_element_materials_recursive(
        &manifest.elements,
        &mut referenced_mats,
        &mut mat_elem_map,
    );

    let mut included_specs: Vec<MaterialSpecEntry> = Vec::new();
    let mut seen_ids: BTreeSet<String> = BTreeSet::new();

    for spec in &spec_manifest.specifications {
        if referenced_mats.contains(&spec.id) && seen_ids.insert(spec.id.clone()) {
            included_specs.push(spec.clone());
        }
    }

    // Create stubs for any active material missing from specs.yaml
    let declared_names: HashMap<&str, &str> = manifest
        .materials
        .iter()
        .map(|m| (m.id.as_str(), m.name.as_str()))
        .collect();
    for mat_id in &referenced_mats {
        if !seen_ids.contains(mat_id) {
            let name = declared_names
                .get(mat_id.as_str())
                .copied()
                .filter(|s| !s.is_empty())
                .unwrap_or(mat_id.as_str())
                .to_string();
            included_specs.push(MaterialSpecEntry {
                id: mat_id.clone(),
                name,
                masterformat: Some("99 00 00".to_string()),
                ..Default::default()
            });
            seen_ids.insert(mat_id.clone());
        }
    }

    // Group by MasterFormat division code
    let mut div_groups: BTreeMap<String, (String, Vec<MaterialSpecEntry>)> = BTreeMap::new();
    for spec in included_specs {
        let (div_code, div_title) = get_masterformat_division(spec.masterformat.as_deref());
        let entry = div_groups
            .entry(div_code)
            .or_insert_with(|| (div_title, Vec::new()));
        entry.1.push(spec);
    }
    for (_, (_, list)) in div_groups.iter_mut() {
        list.sort_by(|a, b| {
            a.masterformat
                .as_deref()
                .unwrap_or("")
                .cmp(b.masterformat.as_deref().unwrap_or(""))
                .then_with(|| a.id.cmp(&b.id))
        });
    }

    let total_included: usize = div_groups.values().map(|(_, v)| v.len()).sum();
    let mut lines: Vec<String> = vec![
        format!("# {}", title),
        String::new(),
        format!("**Project Name:** {}", manifest.project.name),
        format!("**Project ID:** {}", manifest.project.id),
        "**Engine:** debim Specification Compiler v2.0 (Rust)".to_string(),
        String::new(),
        "---".to_string(),
        String::new(),
        "## Project Information".to_string(),
        String::new(),
        format!(
            "- **Building Name:** {} (`{}`)",
            manifest.project.name, manifest.project.id
        ),
    ];
    if !manifest.spatial_structure.storeys.is_empty() {
        let names: Vec<&str> = manifest
            .spatial_structure
            .storeys
            .iter()
            .map(|s| s.name.as_str())
            .collect();
        lines.push(format!("- **Storeys/Levels:** {}", names.join(", ")));
    }
    lines.push(format!("- **Active Specification Packages:** {}", total_included));
    lines.push(format!("- **Referenced Materials Count:** {}", referenced_mats.len()));
    lines.extend([
        String::new(),
        "---".to_string(),
        String::new(),
        "## Table of Contents".to_string(),
        String::new(),
    ]);

    let mut div_idx = 1usize;
    for (_, (div_title, specs)) in &div_groups {
        lines.push(format!("{}. **{}**", div_idx, div_title));
        for (s_i, spec) in specs.iter().enumerate() {
            let spec_idx = s_i + 1;
            lines.push(format!(
                "   - {}.{} [{} - {}](#section-{}-{})",
                div_idx, spec_idx, spec.id, spec.name, div_idx, spec_idx
            ));
        }
        div_idx += 1;
    }
    lines.extend([
        String::new(),
        "---".to_string(),
        String::new(),
        "## Detailed Material Specifications".to_string(),
        String::new(),
    ]);

    div_idx = 1;
    for (div_code, (div_title, specs)) in &div_groups {
        lines.push(format!("### Division {}: {}", div_code, div_title));
        lines.push(String::new());
        for (s_i, spec) in specs.iter().enumerate() {
            let spec_idx = s_i + 1;
            let anchor = format!("section-{}-{}", div_idx, spec_idx);
            lines.push(format!(
                "#### <a id='{}'></a>{}.{} {} - {}",
                anchor, div_idx, spec_idx, spec.id, spec.name
            ));
            lines.push(String::new());
            lines.push(format!("- **Specification ID:** `{}`", spec.id));
            lines.push(format!("- **Material Name:** {}", spec.name));
            if let Some(ref mf) = spec.masterformat {
                if !mf.is_empty() {
                    lines.push(format!("- **MasterFormat Code:** `{}`", mf));
                }
            }
            if let Some(ref mfr) = spec.manufacturer {
                if !mfr.is_empty() {
                    lines.push(format!("- **Manufacturer:** {}", mfr));
                }
            }
            if let Some(wy) = spec.warranty_years {
                lines.push(format!("- **Warranty Period:** {} Years", wy));
            }
            if let Some(tags) = mat_elem_map.get(&spec.id) {
                if !tags.is_empty() {
                    let tags_str = tags
                        .iter()
                        .map(|t| format!("`{}`", t))
                        .collect::<Vec<_>>()
                        .join(", ");
                    lines.push(format!("- **Installed Elements:** {}", tags_str));
                }
            }
            if !spec.standards.is_empty() {
                lines.push(String::new());
                lines.push("**Industry Standards & Compliance:**".to_string());
                for (k, v) in &spec.standards {
                    lines.push(format!("  - **{}:** {}", k.to_uppercase(), v));
                }
            }

            let gen_prop = spec
                .general_properties
                .as_ref()
                .or_else(|| spec.clauses.as_ref().and_then(|c| c.get("general_properties")))
                .map(format_clause_value)
                .unwrap_or_default();
            let surf_prep = spec
                .surface_preparation
                .as_ref()
                .or_else(|| spec.clauses.as_ref().and_then(|c| c.get("surface_preparation")))
                .map(format_clause_value)
                .unwrap_or_default();
            let app_sys = spec
                .application_system
                .as_ref()
                .or_else(|| spec.clauses.as_ref().and_then(|c| c.get("application_system")))
                .map(format_clause_value)
                .unwrap_or_default();

            if !gen_prop.is_empty() || !surf_prep.is_empty() || !app_sys.is_empty() {
                lines.push(String::new());
                lines.push("**Execution & Specification Clauses:**".to_string());
                if !gen_prop.is_empty() {
                    lines.push("##### General Properties".to_string());
                    lines.push(gen_prop);
                }
                if !surf_prep.is_empty() {
                    lines.push("##### Surface Preparation".to_string());
                    lines.push(surf_prep);
                }
                if !app_sys.is_empty() {
                    lines.push("##### Application System".to_string());
                    lines.push(app_sys);
                }
            }

            lines.push(String::new());
            lines.push("---".to_string());
            lines.push(String::new());
        }
        div_idx += 1;
    }

    lines.join("\n")
}

/// Automatically detects whether `spec_yaml` is a CSI MasterFormat `specs.yaml`
/// (`specifications:` / `specs:`) or a legacy `spec_map.yaml`, and compiles Markdown.
pub fn compile_spec_yaml_auto(
    manifest: &ProjectManifest,
    resolved: &ResolvedManifest,
    spec_yaml: &str,
    title: &str,
) -> Result<String, String> {
    if let Ok(val) = serde_yaml::from_str::<serde_yaml::Value>(spec_yaml) {
        if val.get("specifications").is_some() || val.get("specs").is_some() {
            let sm = parse_spec_manifest_str(spec_yaml)?;
            return Ok(compile_specification_book_markdown(manifest, &sm, title));
        }
    }
    let spec_map: SpecMap = serde_yaml::from_str(spec_yaml)
        .map_err(|e| format!("Invalid spec_map YAML: {}", e))?;
    Ok(compile_spec_markdown(manifest, resolved, &spec_map))
}


#[cfg(test)]
mod tests {
    use super::*;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_spec_compile_markdown() {
        let manifest_yaml = r#"
project: { id: H1, name: "Spec House" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.2 }]
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: CONC_240, name: "Concrete 240 ksc" }
  - { id: UNKNOWN_MAT, name: "Mystery Finish" }
elements:
  - { class: IfcColumn, tag: C1, material: CONC_240, profile: { width: 0.3, depth: 0.3 }, placement: { grid: ["1","A"], storey: L1 } }
  - { class: IfcDoor, tag: D1, overall_width: 0.9, overall_height: 2.1, placement: { storey: L1 } }
"#;
        let spec_yaml = r#"
document:
  title: "Project Outline Spec"
  standard: "CSI MasterFormat"
materials:
  CONC_240:
    division: "03 30 00"
    title: "Cast-in-Place Concrete"
    standard: "TIS 213"
    description: "240 ksc structural concrete."
    execution:
      - "Cure for 7 days."
classes:
  IfcDoor:
    division: "08 11 00"
    title: "Doors and Frames"
    description: "Standard timber door."
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(manifest_yaml).unwrap();
        let resolved = resolve_manifest(&manifest);
        let spec_map: SpecMap = serde_yaml::from_str(spec_yaml).unwrap();

        let md = compile_spec_markdown(&manifest, &resolved, &spec_map);
        assert!(md.contains("Section 03 30 00"));
        assert!(md.contains("Section 08 11 00"));
        assert!(md.contains("`C1`"));
        assert!(md.contains("`D1`"));
        assert!(md.contains("`UNKNOWN_MAT`"));
    }

    #[test]
    fn test_specs_yaml_csi_masterformat_auto() {
        let manifest_yaml = r#"
project: { id: H2, name: "CSI House" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.2 }]
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: CONC_240, name: "Concrete 240 ksc" }
elements:
  - { class: IfcColumn, tag: C1, material: CONC_240, profile: { width: 0.3, depth: 0.3 }, placement: { grid: ["1","A"], storey: L1 } }
"#;
        let specs_yaml = r#"
specifications:
  - id: CONC_240
    name: "Cast-in-Place Structural Concrete 240 ksc"
    masterformat: "03 30 00 - Cast-in-Place Concrete"
    standards:
      tis: "TIS 213-2560"
    general_properties:
      - "fc' = 240 ksc"
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(manifest_yaml).unwrap();
        let resolved = resolve_manifest(&manifest);
        let md = compile_spec_yaml_auto(&manifest, &resolved, specs_yaml, "Material Specifications — CSI House").unwrap();
        assert!(md.contains("Division 03 - Concrete"));
        assert!(md.contains("CONC_240 - Cast-in-Place Structural Concrete 240 ksc"));
        assert!(md.contains("TIS 213-2560"));
        assert!(md.contains("fc' = 240 ksc"));
        assert!(md.contains("`C1`"));
    }
}

