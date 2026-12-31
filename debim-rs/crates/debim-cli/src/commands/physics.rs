use colored::Colorize;
use debim_core::{physics_check_yaml, PhysicsOptions};
use std::fs;
use std::path::Path;
use std::process;

pub fn execute_physics(
    manifest_path: &Path,
    format: &str,
    tol: f64,
    ground_z: Option<f64>,
    anchors: &[String],
    allow_lateral: bool,
) -> Result<(), String> {
    let content = fs::read_to_string(manifest_path)
        .map_err(|e| format!("Failed to read '{}': {e}", manifest_path.display()))?;
    let opts = PhysicsOptions {
        tol,
        ground_z,
        anchors: anchors.to_vec(),
        allow_lateral,
        overhang_warn_ratio: 0.5,
    };
    let report = physics_check_yaml(&content, Some(&manifest_path.to_string_lossy()), &opts)
        .map_err(|e| format!("Physics check failed: {e}"))?;

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report)
            .map_err(|e| format!("JSON serialization error: {e}"))?;
        println!("{json}");
    } else {
        if report.valid {
            println!(
                "{} Physics load-path check PASSED ({}/{} supported, {} anchored, ground_z={:.3}m, tol={:.4}m)",
                "OK".green().bold(),
                report.supported_count,
                report.total_elements,
                report.anchored_count,
                report.ground_z,
                report.tol
            );
        } else {
            println!(
                "{} Physics load-path check FAILED: {} floating element(s), {} warning(s) ({}/{} supported, {} anchored)",
                "FAIL".red().bold(),
                report.error_count,
                report.warning_count,
                report.supported_count,
                report.total_elements,
                report.anchored_count
            );
            for err in &report.errors {
                println!(
                    "  {} [{}] {}: {}",
                    "x".red().bold(),
                    err.code,
                    err.tag.bold(),
                    err.message
                );
                if !err.hint.is_empty() {
                    println!("      Hint: {}", err.hint.cyan());
                }
            }
        }
        for warn in &report.warnings {
            println!(
                "  {} [{}] {}: {}",
                "!".yellow().bold(),
                warn.code,
                warn.tag.bold(),
                warn.message
            );
            if !warn.hint.is_empty() {
                println!("      Hint: {}", warn.hint.cyan());
            }
        }
    }

    if !report.valid {
        process::exit(1);
    }
    Ok(())
}
