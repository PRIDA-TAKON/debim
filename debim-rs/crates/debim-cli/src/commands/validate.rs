use colored::Colorize;
use debim_core::{load_manifest, resolve_manifest, validate_manifest, DiagnosticLevel};
use std::path::Path;
use std::time::Instant;

pub fn execute_validate(manifest_path: &Path, format: &str) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Schema validation failed: {}", e))?;
    let report = validate_manifest(&manifest);
    let resolved = resolve_manifest(&manifest);
    let elapsed = t0.elapsed();

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?;
        println!("{}", json);
        if !report.valid {
            return Err(format!(
                "Validation failed with {} error(s) and {} warning(s).",
                report.error_count, report.warning_count
            ));
        }
        return Ok(());
    }

    println!("{}", "==================================================".dimmed());
    if report.valid {
        println!("{} Manifest is valid!", "✓".green().bold());
    } else {
        println!(
            "{} Manifest validation failed ({} error(s), {} warning(s))",
            "✖".red().bold(),
            report.error_count,
            report.warning_count
        );
    }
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
    println!("    • Roofs    : {}", resolved.roofs.len());
    println!("    • Spaces   : {}", resolved.spaces.len());

    if !report.diagnostics.is_empty() {
        println!("{}", "--------------------------------------------------".dimmed());
        println!("{}", "Diagnostics (AI-Actionable Guide):".bold());
        for d in &report.diagnostics {
            let elem_str = d
                .element
                .as_deref()
                .map(|e| format!(" [{}]", e))
                .unwrap_or_default();
            match d.level {
                DiagnosticLevel::Error => {
                    println!("  {} [{}]{} ({}): {}", "✖ ERROR".red().bold(), d.code.bold(), elem_str, d.field.dimmed(), d.message);
                }
                DiagnosticLevel::Warning => {
                    println!("  {} [{}]{} ({}): {}", "▲ WARN ".yellow().bold(), d.code.bold(), elem_str, d.field.dimmed(), d.message);
                }
            }
            println!("      {} {}", "↳ Hint:".cyan(), d.hint);
        }
    }

    println!("{}", "--------------------------------------------------".dimmed());
    println!("Validation completed in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "==================================================".dimmed());

    if !report.valid {
        return Err(format!(
            "Validation failed with {} error(s). Fix the diagnostics above and re-run.",
            report.error_count
        ));
    }

    Ok(())
}
