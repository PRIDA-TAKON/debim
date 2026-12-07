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
}
