use colored::Colorize;
use debim_core::{generate_walls_from_spaces_yaml, SpaceToWallsOptions};
use std::fs;
use std::path::Path;

pub fn execute_space_to_walls(
    manifest_path: &Path,
    output_path: Option<&Path>,
    ext_thickness: f64,
    int_thickness: f64,
    auto_doors: bool,
    with_stairs: bool,
    format: &str,
) -> Result<(), String> {
    let content = fs::read_to_string(manifest_path)
        .map_err(|e| format!("Failed to read '{}': {e}", manifest_path.display()))?;

    let opts = SpaceToWallsOptions {
        exterior_thickness: ext_thickness,
        interior_thickness: int_thickness,
        auto_doors,
        with_stairs,
        ..SpaceToWallsOptions::default()
    };

    let (out_yaml, report) = generate_walls_from_spaces_yaml(&content, &opts)?;
    let target = output_path.unwrap_or(manifest_path);
    fs::write(target, &out_yaml)
        .map_err(|e| format!("Failed to write '{}': {e}", target.display()))?;

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report)
            .map_err(|e| format!("JSON serialization error: {e}"))?;
        println!("{json}");
    } else {
        println!(
            "{} Generated {} wall(s) ({} ext, {} int), {} door(s), {} stair(s) from {} space(s) -> {}",
            "OK".green().bold(),
            report.walls_created,
            report.exterior_walls,
            report.interior_walls,
            report.doors_created,
            report.stairs_created,
            report.spaces_processed,
            target.display()
        );
        for w in &report.warnings {
            println!("  {} {}", "!".yellow().bold(), w);
        }
    }
    Ok(())
}
