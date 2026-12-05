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

    // Validate radial grid radii are non-negative
    if let Some(rg) = &manifest.grids.radial {
        for (axis, &r) in &rg.axes_r {
            if r < 0.0 {
                return Err(format!("Invalid radial grid radius: axis '{}' has negative value {}", axis, r));
            }
        }
    }
    for (grid_name, rg) in &manifest.grids.radial_grids {
        for (axis, &r) in &rg.axes_r {
            if r < 0.0 {
                return Err(format!(
                    "Invalid radial grid '{}' radius: axis '{}' has negative value {}",
                    grid_name, axis, r
                ));
            }
        }
    }

    let resolved = resolve_manifest(&manifest);
    let elapsed = t0.elapsed();

    println!("{}", "==================================================".dimmed());
    println!("{} Manifest is valid!", "✓".green().bold());
    println!("  Project Name : {}", resolved.project_name.bold().cyan());
    println!("  Storeys      : {}", resolved.storeys.len());
    println!("  Axes (X / Y) : {} / {}", manifest.grids.axes_x.len(), manifest.grids.axes_y.len());
    if let Some(rg) = &manifest.grids.radial {
        println!(
            "  Radial (R/θ) : {} / {} (origin: [{:.2}, {:.2}])",
            rg.axes_r.len(),
            rg.axes_theta.len(),
            rg.origin[0],
            rg.origin[1]
        );
    }
    if !manifest.grids.radial_grids.is_empty() {
        println!("  Radial Zones : {}", manifest.grids.radial_grids.len());
    }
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
