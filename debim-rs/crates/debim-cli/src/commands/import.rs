use colored::Colorize;
use std::path::Path;
use std::process::Command;
use std::time::Instant;

pub fn execute_import(input_path: &Path, output_path: &Path) -> Result<(), String> {
    let t0 = Instant::now();

    if !input_path.exists() {
        return Err(format!("Input IFC file not found: {}", input_path.display()));
    }

    let args = vec![
        "import".to_string(),
        input_path.to_string_lossy().to_string(),
        "-o".to_string(),
        output_path.to_string_lossy().to_string(),
    ];

    // 1. Try installed debim-ifc extension first
    match crate::extension::run_extension("ifc", &args) {
        Ok(0) => {
            let elapsed = t0.elapsed();
            println!("{}", "-------------------------------------------------------------------------".dimmed());
            println!("Import completed in {}{}", format!("{:.2?}", elapsed).bold().green(), " via debim-ext-ifc".dimmed());
            println!("{}", "=========================================================================".dimmed());
            return Ok(());
        }
        Ok(code) => {
            return Err(format!("Extension debim-ifc import failed with code {}", code));
        }
        Err(_) => {
            // 2. Fallback to Python debim.import_ifc bridge (IfcOpenShell)
            let py_bin = if which::which("python").is_ok() { "python" } else { "python3" };
            let script = "import sys, debim; debim.import_ifc(sys.argv[1], sys.argv[2])";
            let status = Command::new(py_bin)
                .arg("-c")
                .arg(script)
                .arg(input_path)
                .arg(output_path)
                .status()
                .map_err(|e| format!("Failed to invoke Python IFC import bridge: {}", e))?;

            if !status.success() {
                return Err(format!(
                    "IFC import failed (exit code {:?}). Ensure `ifcopenshell` and `debim` are installed.",
                    status.code()
                ));
            }
        }
    }

    let elapsed = t0.elapsed();
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!(
        "{} Imported {} -> {} in {}",
        "✓".green().bold(),
        input_path.display(),
        output_path.display().to_string().cyan(),
        format!("{:.2?}", elapsed).bold().green()
    );
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
