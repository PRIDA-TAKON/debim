use colored::Colorize;
use debim_core::{compile_to_native_ifc4, load_manifest, resolve_manifest};
use std::fs;
use std::path::Path;
use std::time::Instant;

pub fn execute_compile(
    manifest_path: &Path,
    output_path: &Path,
    backend: &str,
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
    println!("  • Total Walls    : {}", resolved.walls.len());
    println!("  • Total Storeys  : {}", resolved.storeys.len());
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!("Compiled in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
