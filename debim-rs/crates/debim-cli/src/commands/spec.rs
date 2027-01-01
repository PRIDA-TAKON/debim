use colored::Colorize;
use debim_core::{
    compile_spec_yaml_auto, load_manifest, parse_spec_manifest_str, resolve_manifest, SpecMap,
};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

#[derive(Serialize)]
struct SpecListEntry {
    id: String,
    title: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    division: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    standard: Option<String>,
    needs_review: bool,
    kind: &'static str,
}

#[derive(Serialize)]
struct SpecAuditReport {
    status: &'static str,
    manifest: String,
    spec_file: String,
    total_materials_used: usize,
    covered_materials: Vec<String>,
    missing_materials: Vec<String>,
    total_classes_used: usize,
    covered_classes: Vec<String>,
    missing_classes: Vec<String>,
    needs_review: Vec<String>,
}

fn load_spec_entries(raw: &str) -> Result<(BTreeSet<String>, BTreeSet<String>, Vec<SpecListEntry>), String> {
    let mut material_ids = BTreeSet::new();
    let mut class_ids = BTreeSet::new();
    let mut entries = Vec::new();

    if let Ok(manifest) = parse_spec_manifest_str(raw) {
        if !manifest.specifications.is_empty() {
            for s in manifest.specifications {
                material_ids.insert(s.id.clone());
                material_ids.insert(s.id.to_ascii_lowercase());
                let std_str = if s.standards.is_empty() {
                    None
                } else {
                    Some(
                        s.standards
                            .iter()
                            .map(|(k, v)| format!("{}: {}", k, v))
                            .collect::<Vec<_>>()
                            .join(", "),
                    )
                };
                entries.push(SpecListEntry {
                    id: s.id,
                    title: s.name,
                    division: s.masterformat.or(s.category),
                    standard: std_str,
                    needs_review: s.needs_review,
                    kind: "specification",
                });
            }
            return Ok((material_ids, class_ids, entries));
        }
    }

    let spec_map: SpecMap = serde_yaml::from_str(raw)
        .or_else(|_| serde_json::from_str(raw))
        .map_err(|e| format!("Failed to parse spec map / specs manifest: {}", e))?;

    let mut mats: BTreeMap<_, _> = BTreeMap::new();
    for (k, v) in spec_map.materials {
        mats.insert(k, v);
    }
    for (k, v) in mats {
        material_ids.insert(k.clone());
        material_ids.insert(k.to_ascii_lowercase());
        entries.push(SpecListEntry {
            id: k,
            title: v.title,
            division: if v.division.is_empty() { None } else { Some(v.division) },
            standard: if v.standard.is_empty() { None } else { Some(v.standard) },
            needs_review: false,
            kind: "material",
        });
    }

    let mut classes: BTreeMap<_, _> = BTreeMap::new();
    for (k, v) in spec_map.classes {
        classes.insert(k, v);
    }
    for (k, v) in classes {
        class_ids.insert(k.clone());
        class_ids.insert(k.to_ascii_lowercase());
        entries.push(SpecListEntry {
            id: k,
            title: v.title,
            division: if v.division.is_empty() { None } else { Some(v.division) },
            standard: if v.standard.is_empty() { None } else { Some(v.standard) },
            needs_review: false,
            kind: "class",
        });
    }

    Ok((material_ids, class_ids, entries))
}

pub fn execute_spec_compile(
    manifest_path: &Path,
    map_path: &Path,
    output_path: Option<&Path>,
) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }
    if !map_path.exists() {
        return Err(format!("Spec map file not found: {}", map_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let spec_yaml = fs::read_to_string(map_path)
        .map_err(|e| format!("Failed to read spec file '{}': {}", map_path.display(), e))?;
    let title = format!("Material Specifications — {}", manifest.project.name);
    let md = compile_spec_yaml_auto(&manifest, &resolved, &spec_yaml, &title)?;

    if let Some(out) = output_path {
        if let Some(parent) = out.parent() {
            if !parent.as_os_str().is_empty() && !parent.exists() {
                fs::create_dir_all(parent)
                    .map_err(|e| format!("Failed to create output dir: {}", e))?;
            }
        }
        fs::write(out, &md)
            .map_err(|e| format!("Failed to write spec book '{}': {}", out.display(), e))?;
        println!(
            "{} Specification Book compiled to {} ({} bytes)",
            "✓".green().bold(),
            out.display().to_string().bold().cyan(),
            md.len()
        );
    } else {
        print!("{}", md);
    }

    Ok(())
}

pub fn execute_spec_list(map_path: &Path, format: &str) -> Result<(), String> {
    if !map_path.exists() {
        return Err(format!("Spec file not found: {}", map_path.display()));
    }
    let raw = fs::read_to_string(map_path)
        .map_err(|e| format!("Failed to read spec file '{}': {}", map_path.display(), e))?;
    let (_, _, entries) = load_spec_entries(&raw)?;

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&entries).map_err(|e| e.to_string())?;
        println!("{}", json);
        return Ok(());
    }

    println!(
        "{} Spec entries in {} ({} total)",
        "📚".bold(),
        map_path.display().to_string().cyan(),
        entries.len()
    );
    println!("{:<14} {:<24} {:<16} {}", "Kind", "ID", "Division", "Title");
    println!("{}", "-".repeat(78).dimmed());
    for e in &entries {
        let flag = if e.needs_review { " [needs_review]" } else { "" };
        println!(
            "{:<14} {:<24} {:<16} {}{}",
            e.kind.dimmed(),
            e.id.bold(),
            e.division.as_deref().unwrap_or("-"),
            e.title,
            flag.yellow()
        );
    }
    Ok(())
}

pub fn execute_spec_audit(
    manifest_path: &Path,
    map_path: &Path,
    format: &str,
) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }
    if !map_path.exists() {
        return Err(format!("Spec file not found: {}", map_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let raw = fs::read_to_string(map_path)
        .map_err(|e| format!("Failed to read spec file '{}': {}", map_path.display(), e))?;
    let (spec_mats, spec_classes, entries) = load_spec_entries(&raw)?;

    let mut used_mats = BTreeSet::new();
    let mut used_classes = BTreeSet::new();
    for elem in &manifest.elements {
        used_classes.insert(elem.class.clone());
        if let Some(ref m) = elem.material {
            if !m.trim().is_empty() {
                used_mats.insert(m.clone());
            }
        }
    }

    let mut covered_materials = Vec::new();
    let mut missing_materials = Vec::new();
    for m in &used_mats {
        if spec_mats.contains(m) || spec_mats.contains(&m.to_ascii_lowercase()) {
            covered_materials.push(m.clone());
        } else {
            missing_materials.push(m.clone());
        }
    }

    let mut covered_classes = Vec::new();
    let mut missing_classes = Vec::new();
    for c in &used_classes {
        if spec_classes.contains(c) || spec_classes.contains(&c.to_ascii_lowercase()) {
            covered_classes.push(c.clone());
        } else {
            missing_classes.push(c.clone());
        }
    }

    let needs_review: Vec<String> = entries
        .into_iter()
        .filter(|e| e.needs_review)
        .map(|e| e.id)
        .collect();

    let status = if missing_materials.is_empty() && needs_review.is_empty() {
        "ok"
    } else {
        "warning"
    };

    let report = SpecAuditReport {
        status,
        manifest: manifest_path.display().to_string(),
        spec_file: map_path.display().to_string(),
        total_materials_used: used_mats.len(),
        covered_materials,
        missing_materials,
        total_classes_used: used_classes.len(),
        covered_classes,
        missing_classes,
        needs_review,
    };

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?;
        println!("{}", json);
        return Ok(());
    }

    println!(
        "{} Spec Audit: {} vs {}",
        "🔍".bold(),
        manifest_path.display().to_string().cyan(),
        map_path.display().to_string().cyan()
    );
    println!(
        "  • Materials covered : {} / {}",
        report.covered_materials.len().to_string().green().bold(),
        report.total_materials_used
    );
    if !report.missing_materials.is_empty() {
        println!(
            "  • Missing materials : {}",
            report.missing_materials.join(", ").yellow()
        );
    }
    if !report.missing_classes.is_empty() && !spec_classes.is_empty() {
        println!(
            "  • Missing classes   : {}",
            report.missing_classes.join(", ").yellow()
        );
    }
    if !report.needs_review.is_empty() {
        println!(
            "  • Needs review      : {}",
            report.needs_review.join(", ").yellow()
        );
    }
    if report.missing_materials.is_empty() && report.needs_review.is_empty() {
        println!("  {} All used materials are covered by specifications.", "✓".green().bold());
    }

    Ok(())
}
