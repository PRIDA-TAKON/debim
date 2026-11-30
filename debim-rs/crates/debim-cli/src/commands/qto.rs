use colored::Colorize;
use debim_core::{calculate_qto, load_manifest, resolve_manifest};
use std::path::Path;
use std::time::Instant;

pub fn execute_qto(manifest_path: &Path, format: &str) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let qto = calculate_qto(&resolved);
    let elapsed = t0.elapsed();

    if format == "json" {
        let json = serde_json::to_string_pretty(&qto).map_err(|e| e.to_string())?;
        println!("{}", json);
        return Ok(());
    }

    println!("{}", "=========================================================================".dimmed());
    println!("{} Quantitative Take-Off (QTO) Summary: {}", "⚡".yellow().bold(), resolved.project_name.bold().cyan());
    println!("{}", "=========================================================================".dimmed());
    println!(
        "{:<15} {:<15} {:<10} {:>12} {:>12} {:>12}",
        "Class", "Tag", "Storey", "Concrete(m³)", "Formwork(m²)", "Rebar(kg)"
    );
    println!("{}", "-------------------------------------------------------------------------".dimmed());

    // Print first 25 items to avoid flooding terminal if model is large
    let display_limit = 25;
    for item in qto.items.iter().take(display_limit) {
        println!(
            "{:<15} {:<15} {:<10} {:>12.2} {:>12.2} {:>12.2}",
            item.class.dimmed(),
            item.tag.bold(),
            item.storey,
            item.concrete_m3,
            item.formwork_m2,
            item.rebar_kg
        );
    }

    if qto.items.len() > display_limit {
        println!("... and {} more elements", (qto.items.len() - display_limit).to_string().cyan());
    }

    println!("{}", "=========================================================================".dimmed());
    println!("{} TOTALS:", "📊".bold());
    println!("  • Total Concrete Volume : {} m³", format!("{:.2}", qto.total_concrete_m3).bold().green());
    println!("  • Total Formwork Surface: {} m²", format!("{:.2}", qto.total_formwork_m2).bold().green());
    println!("  • Total Rebar Weight    : {} kg ({:.2} Tons)", format!("{:.2}", qto.total_rebar_kg).bold().green(), qto.total_rebar_kg / 1000.0);
    println!("  • Total Slab Floor Area : {} m²", format!("{:.2}", qto.total_slab_area_m2).bold().green());
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!("Computed in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
