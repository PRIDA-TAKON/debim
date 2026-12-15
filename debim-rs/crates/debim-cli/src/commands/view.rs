use colored::Colorize;
use debim_core::{load_manifest, resolve_manifest, to_json_ir_string};
use std::fs;
use std::path::Path;
use std::time::Instant;

const VIEWER_HTML_TEMPLATE: &str = include_str!("../../../../../src/debim/templates/viewer_3d.html");
const LOWPOLY_PRIMITIVES_JS: &str = include_str!("../../../../../src/debim/templates/lowpoly_primitives.js");

pub fn execute_view(manifest_path: &Path, output_path: &Path) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let ir_json = to_json_ir_string(&resolved, false)
        .map_err(|e| format!("Failed to serialize IR JSON: {}", e))?;

    let html = VIEWER_HTML_TEMPLATE
        .replace("__PROJECT_NAME__", &resolved.project_name)
        .replace("__LOWPOLY_PRIMITIVES_JS__", LOWPOLY_PRIMITIVES_JS)
        .replace("__IR_JSON__", &ir_json);

    if let Some(parent) = output_path.parent() {
        if !parent.as_os_str().is_empty() && !parent.exists() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output dir: {}", e))?;
        }
    }

    fs::write(output_path, &html)
        .map_err(|e| format!("Failed to write HTML viewer '{}': {}", output_path.display(), e))?;

    let elapsed = t0.elapsed();
    println!("{}", "=========================================================================".dimmed());
    println!(
        "{} 3D HTML Viewer generated (Three.js InstancedMesh): {}",
        "🌐".bold(),
        resolved.project_name.bold().cyan()
    );
    println!("  • Output File : {}", output_path.display().to_string().green());
    println!(
        "  • Geometry    : {} cols, {} beams, {} walls, {} slabs, {} roofs, {} spaces",
        resolved.columns.len(),
        resolved.beams.len(),
        resolved.walls.len(),
        resolved.slabs.len(),
        resolved.roofs.len(),
        resolved.spaces.len()
    );
    println!(
        "  • Generated in {}{}",
        format!("{:.2?}", elapsed).bold().green(),
        " (Rust Micro-Core — Zero Python)".dimmed()
    );
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
