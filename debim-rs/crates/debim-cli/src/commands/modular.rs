use colored::Colorize;
use debim_core::{load_manifest, Element};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

fn sanitize_name(raw: &str) -> String {
    let mut out = String::with_capacity(raw.len());
    for ch in raw.chars() {
        if ch.is_ascii_alphanumeric() || ch == '_' || ch == '-' {
            out.push(ch.to_ascii_lowercase());
        } else if ch.is_whitespace() || ch == '/' || ch == '\\' || ch == '.' {
            out.push('_');
        }
    }
    if out.is_empty() {
        "unassigned".to_string()
    } else {
        out
    }
}

fn element_group_key(elem: &Element, by: &str) -> String {
    match by {
        "class" => sanitize_name(&elem.class),
        _ => {
            let storey = elem
                .placement
                .as_ref()
                .and_then(|p| {
                    p.base_storey
                        .as_deref()
                        .or(p.storey.as_deref())
                        .or(p.from_storey.as_deref())
                })
                .unwrap_or("shared");
            sanitize_name(storey)
        }
    }
}

pub fn execute_bundle(manifest_path: &Path, output_path: Option<&Path>) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let mut manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to load manifest: {}", e))?;
    let elem_count = manifest.elements.len();
    let storey_count = manifest.spatial_structure.storeys.len();
    let mat_count = manifest.materials.len();

    // Clear includes so the bundled manifest is fully self-contained.
    manifest.includes = None;

    let yaml = serde_yaml::to_string(&manifest)
        .map_err(|e| format!("Failed to serialize bundled manifest: {}", e))?;

    if let Some(out) = output_path {
        if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output directory: {}", e))?;
        }
        fs::write(out, &yaml).map_err(|e| format!("Failed to write bundled manifest: {}", e))?;
        println!(
            "{} Bundled {} elements, {} storeys, {} materials -> {}",
            "✔".green().bold(),
            elem_count,
            storey_count,
            mat_count,
            out.display().to_string().cyan()
        );
    } else {
        print!("{}", yaml);
    }

    Ok(())
}

pub fn execute_split(
    manifest_path: &Path,
    output_dir: Option<&Path>,
    by: &str,
    backup: bool,
    dry_run: bool,
) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let strategy = by.to_ascii_lowercase();
    if strategy != "storey" && strategy != "class" {
        return Err(format!(
            "Invalid split strategy '{}'. Supported values: storey, class.",
            by
        ));
    }

    let mut manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to load manifest: {}", e))?;

    let base_dir: PathBuf = output_dir
        .map(Path::to_path_buf)
        .or_else(|| manifest_path.parent().filter(|p| !p.as_os_str().is_empty()).map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."));

    let mut groups: BTreeMap<String, Vec<Element>> = BTreeMap::new();
    for elem in manifest.elements.drain(..) {
        let key = element_group_key(&elem, &strategy);
        groups.entry(key).or_default().push(elem);
    }

    let total_elements: usize = groups.values().map(Vec::len).sum();
    let models_dir = base_dir.join("models");

    println!(
        "{} {} (strategy: {})",
        if dry_run { "Preview" } else { "Split" }.bold().cyan(),
        manifest_path.display().to_string().cyan(),
        strategy
    );
    println!("{:<36} {:>10}", "Module File", "Elements");
    println!("{}", "-".repeat(48).dimmed());

    for (key, elems) in &groups {
        let rel_path = format!("models/{}.yaml", key);
        println!("{:<36} {:>10}", rel_path.yellow(), elems.len());

        if !dry_run {
            fs::create_dir_all(&models_dir)
                .map_err(|e| format!("Failed to create '{}': {}", models_dir.display(), e))?;
            let target_file = models_dir.join(format!("{}.yaml", key));
            let yaml = serde_yaml::to_string(elems)
                .map_err(|e| format!("Failed to serialize module '{}': {}", rel_path, e))?;
            fs::write(&target_file, yaml)
                .map_err(|e| format!("Failed to write '{}': {}", target_file.display(), e))?;
        }
    }

    if dry_run {
        println!(
            "{} Dry-run complete: {} elements across {} module(s). Run without --dry-run to write files.",
            "ℹ".yellow().bold(),
            total_elements,
            groups.len()
        );
        return Ok(());
    }

    let root_file = base_dir.join(
        manifest_path
            .file_name()
            .unwrap_or_else(|| std::ffi::OsStr::new("project.debim")),
    );

    if backup && root_file.exists() {
        let bak_path = root_file.with_extension("bak");
        fs::copy(&root_file, &bak_path)
            .map_err(|e| format!("Failed to create backup '{}': {}", bak_path.display(), e))?;
    }

    manifest.includes = Some(vec!["models/**/*.yaml".to_string()]);
    let root_yaml = serde_yaml::to_string(&manifest)
        .map_err(|e| format!("Failed to serialize root manifest: {}", e))?;
    fs::write(&root_file, root_yaml)
        .map_err(|e| format!("Failed to write root manifest '{}': {}", root_file.display(), e))?;

    println!(
        "{} Decomposed {} elements into {} module(s). Updated root manifest: {}",
        "✔".green().bold(),
        total_elements,
        groups.len(),
        root_file.display().to_string().cyan()
    );

    Ok(())
}
