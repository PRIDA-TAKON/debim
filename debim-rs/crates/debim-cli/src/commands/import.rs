use colored::Colorize;
use std::path::Path;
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

    let code = crate::extension::run_extension("ifc", &args)?;
    if code != 0 {
        return Err(format!("Extension debim-ifc import failed with code {}", code));
    }

    let elapsed = t0.elapsed();
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!("Import completed in {}{}", format!("{:.2?}", elapsed).bold().green(), " via debim-ext-ifc".dimmed());
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
