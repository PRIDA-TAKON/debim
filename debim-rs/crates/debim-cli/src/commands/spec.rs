use colored::Colorize;
use debim_core::{compile_spec_markdown, load_manifest, load_spec_map, resolve_manifest};
use std::fs;
use std::path::Path;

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
    let spec_map = load_spec_map(map_path)?;
    let md = compile_spec_markdown(&manifest, &resolved, &spec_map);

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
