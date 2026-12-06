use colored::Colorize;
use debim_core::{import_ifc_file, ImportOptions};
use std::fs;
use std::path::Path;
use std::process::Command;
use std::time::Instant;

pub fn execute_import(
    input_path: &Path,
    output_path: &Path,
    engine: &str,
    strict_geometry: bool,
) -> Result<(), String> {
    let t0 = Instant::now();

    if !input_path.exists() {
        return Err(format!("Input IFC file not found: {}", input_path.display()));
    }

    let engine_norm = engine.trim().to_ascii_lowercase();
    match engine_norm.as_str() {
        "rust" | "native" => {
            let opts = ImportOptions {
                strict_geometry,
                ..ImportOptions::default()
            };
            let res = import_ifc_file(input_path, &opts).map_err(|e| e.to_string())?;
            if let Some(parent) = output_path.parent() {
                if !parent.as_os_str().is_empty() {
                    fs::create_dir_all(parent)
                        .map_err(|e| format!("Failed to create output directory: {}", e))?;
                }
            }
            fs::write(output_path, &res.yaml)
                .map_err(|e| format!("Failed to write {}: {}", output_path.display(), e))?;

            let elapsed = t0.elapsed();
            println!(
                "{}",
                "-------------------------------------------------------------------------".dimmed()
            );
            println!(
                "{} Imported {} -> {} in {} {}",
                "✓".green().bold(),
                input_path.display(),
                output_path.display().to_string().cyan(),
                format!("{:.2?}", elapsed).bold().green(),
                format!(
                    "[Rust Native | {} | {} elements | {} fallback]",
                    res.stats.schema, res.stats.extracted_elements, res.stats.fallback_elements
                )
                .dimmed()
            );
            println!(
                "{}",
                "=========================================================================".dimmed()
            );
            Ok(())
        }
        "hybrid" | "auto" => run_python_bridge(input_path, output_path, "auto", strict_geometry, t0),
        "python" => {
            let args = vec![
                "import".to_string(),
                input_path.to_string_lossy().to_string(),
                "-o".to_string(),
                output_path.to_string_lossy().to_string(),
            ];
            if let Ok(0) = crate::extension::run_extension("ifc", &args) {
                let elapsed = t0.elapsed();
                println!(
                    "{}",
                    "-------------------------------------------------------------------------"
                        .dimmed()
                );
                println!(
                    "Import completed in {}{}",
                    format!("{:.2?}", elapsed).bold().green(),
                    " via debim-ext-ifc".dimmed()
                );
                println!(
                    "{}",
                    "========================================================================="
                        .dimmed()
                );
                return Ok(());
            }
            run_python_bridge(input_path, output_path, "python", strict_geometry, t0)
        }
        other => Err(format!(
            "Unknown import engine '{}'. Supported engines: rust, hybrid, python.",
            other
        )),
    }
}

fn run_python_bridge(
    input_path: &Path,
    output_path: &Path,
    py_engine: &str,
    strict_geometry: bool,
    t0: Instant,
) -> Result<(), String> {
    let py_bin = if which::which("python").is_ok() {
        "python"
    } else {
        "python3"
    };
    let script = r#"
import sys, yaml
from debim.importer import import_ifc_to_manifest
m = import_ifc_to_manifest(sys.argv[1], engine=sys.argv[3], strict_geometry=(sys.argv[4] == "1"))
raw = m.model_dump(mode="json", by_alias=True, exclude_none=True)
with open(sys.argv[2], "w", encoding="utf-8") as f:
    yaml.safe_dump(raw, f, sort_keys=False, allow_unicode=True)
"#;
    let status = Command::new(py_bin)
        .arg("-c")
        .arg(script)
        .arg(input_path)
        .arg(output_path)
        .arg(py_engine)
        .arg(if strict_geometry { "1" } else { "0" })
        .status()
        .map_err(|e| format!("Failed to invoke Python IFC import bridge: {}", e))?;

    if !status.success() {
        return Err(format!(
            "IFC import failed (exit code {:?}). Ensure `ifcopenshell` and `debim` are installed.",
            status.code()
        ));
    }

    let elapsed = t0.elapsed();
    println!(
        "{}",
        "-------------------------------------------------------------------------".dimmed()
    );
    println!(
        "{} Imported {} -> {} in {} {}",
        "✓".green().bold(),
        input_path.display(),
        output_path.display().to_string().cyan(),
        format!("{:.2?}", elapsed).bold().green(),
        format!("[engine={}]", py_engine).dimmed()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    Ok(())
}
