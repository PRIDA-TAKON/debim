use colored::Colorize;
use debim_core::{load_manifest, resolve_manifest};
use std::path::Path;
use std::time::Instant;

pub fn execute_validate(manifest_path: &Path) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Schema validation failed: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let elapsed = t0.elapsed();

    println!("{}", "==================================================".dimmed());
    println!("{} Manifest is valid!", "✓".green().bold());
    println!("  Project Name : {}", resolved.project_name.bold().cyan());
    println!("  Storeys      : {}", resolved.storeys.len());
    println!("  Axes (X / Y) : {} / {}", manifest.grids.axes_x.len(), manifest.grids.axes_y.len());
    println!("  Total Elements: {}", manifest.elements.len());
    println!("    • Columns  : {}", resolved.columns.len());
    println!("    • Beams    : {}", resolved.beams.len());
    println!("    • Walls    : {}", resolved.walls.len());
    println!("    • Slabs    : {}", resolved.slabs.len());
    println!("    • Spaces   : {}", resolved.spaces.len());
    println!("{}", "--------------------------------------------------".dimmed());
    println!("Validation completed in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "==================================================".dimmed());

    Ok(())
}
