use colored::Colorize;
use debim_core::{
    compile_to_native_ifc4, load_manifest, resolve_manifest, validate_manifest_with_options,
    DiagnosticLevel,
};
use std::fs;
use std::path::Path;
use std::time::Instant;

pub fn execute_compile(
    manifest_path: &Path,
    output_path: &Path,
    backend: &str,
    strict: bool,
) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    if backend == "ifcopenshell" {
        // Dispatch to debim-ifc extension
        println!("Dispatching to {} backend...", "ifcopenshell".cyan().bold());
        let args = vec![
            manifest_path.to_string_lossy().to_string(),
            "-o".to_string(),
            output_path.to_string_lossy().to_string(),
        ];
        let code = crate::extension::run_extension("ifc", &args)?;
        if code != 0 {
            return Err(format!("Extension debim-ifc failed with code {}", code));
        }
        return Ok(());
    }

    // Default: High-Performance Native Rust STEP compiler
    let manifest = load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let diag_report = validate_manifest_with_options(&manifest, strict);
    if !diag_report.valid {
        for d in &diag_report.diagnostics {
            if d.level == DiagnosticLevel::Error {
                let elem_str = d.element.as_deref().map(|e| format!(" [{}]", e)).unwrap_or_default();
                eprintln!("{} [{}]{} ({}): {}", "✖ ERROR".red().bold(), d.code.bold(), elem_str, d.field.dimmed(), d.message);
                eprintln!("    {} {}", "↳ Hint:".cyan(), d.hint);
            }
        }
        return Err(format!(
            "IFC compilation aborted: {} validation error(s) found. Run `debim validate -m {} --format json` for full AI diagnostics.",
            diag_report.error_count,
            manifest_path.display()
        ));
    }

    let resolved = resolve_manifest(&manifest);
    let step_content = compile_to_native_ifc4(&resolved);

    fs::write(output_path, step_content).map_err(|e| format!("Failed to write IFC file: {}", e))?;
    let elapsed = t0.elapsed();

    println!("{}", "=========================================================================".dimmed());
    println!("{} IFC4 COMPILATION SUCCESSFUL: {}", "🏛️ ".green().bold(), resolved.project_name.bold().cyan());
    println!("{}", "=========================================================================".dimmed());
    println!("  • Output File    : {}", output_path.display().to_string().bold());
    println!("  • Backend        : {} (Zero-Dependency ISO-10303-21 STEP)", "Native Rust".green().bold());
    println!("  • Total Columns  : {}", resolved.columns.len());
    println!("  • Total Beams    : {}", resolved.beams.len());
    println!("  • Total Walls    : {}", resolved.walls.len());
    println!("  • Total CurtainW : {}", resolved.curtain_walls.len());
    println!("  • Total Slabs    : {}", resolved.slabs.len());
    println!("  • Total Roofs    : {}", resolved.roofs.len());
    println!("  • Total Stairs   : {}", resolved.stairs.len());
    println!("  • Total Furniture: {}", resolved.furniture.len());
    println!("  • Total Spaces   : {}", resolved.spaces.len());
    println!("  • Total Storeys  : {}", resolved.storeys.len());
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!("Compiled in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
