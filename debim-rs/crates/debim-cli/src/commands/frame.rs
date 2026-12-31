use colored::Colorize;
use debim_core::{generate_framing_yaml, FrameOptions};
use std::fs;
use std::path::Path;

pub fn execute_frame(
    manifest_path: &Path,
    output_path: Option<&Path>,
    target: &str,
    floor_mode: &str,
    roof_mode: &str,
    spacing: f64,
    spoke_count: usize,
    ring_step: f64,
    format: &str,
) -> Result<(), String> {
    let content = fs::read_to_string(manifest_path)
        .map_err(|e| format!("Failed to read '{}': {e}", manifest_path.display()))?;

    let opts = FrameOptions {
        target: target.to_string(),
        floor_mode: floor_mode.to_string(),
        roof_mode: roof_mode.to_string(),
        spacing,
        spoke_count,
        ring_step,
        ..FrameOptions::default()
    };

    let (out_yaml, report) = generate_framing_yaml(&content, &opts)?;
    let target_path = output_path.unwrap_or(manifest_path);
    fs::write(target_path, &out_yaml)
        .map_err(|e| format!("Failed to write '{}': {e}", target_path.display()))?;

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report)
            .map_err(|e| format!("JSON serialization error: {e}"))?;
        println!("{json}");
    } else {
        println!(
            "{} Framed {} slab(s), {} roof(s) -> {} beam(s) written to {}",
            "OK".green().bold(),
            report.slabs_framed,
            report.roofs_framed,
            report.beams_created,
            target_path.display()
        );
    }
    Ok(())
}
