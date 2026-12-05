use colored::Colorize;
use debim_core::{
    diff_manifests, format_diff_markdown, load_manifest, load_price_catalog, resolve_manifest,
};
use std::path::Path;

pub fn execute_diff(
    base_path: &Path,
    target_path: &Path,
    prices_path: Option<&Path>,
    format: &str,
) -> Result<(), String> {
    if !base_path.exists() {
        return Err(format!("Base manifest not found: {}", base_path.display()));
    }
    if !target_path.exists() {
        return Err(format!("Target manifest not found: {}", target_path.display()));
    }

    let base_manifest =
        load_manifest(base_path).map_err(|e| format!("Failed to parse base manifest: {}", e))?;
    let target_manifest = load_manifest(target_path)
        .map_err(|e| format!("Failed to parse target manifest: {}", e))?;
    let catalog = if let Some(p) = prices_path {
        Some(load_price_catalog(p)?)
    } else {
        None
    };

    let report = diff_manifests(
        &resolve_manifest(&base_manifest),
        &resolve_manifest(&target_manifest),
        catalog.as_ref(),
    );

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?;
        println!("{}", json);
        return Ok(());
    }

    if format.eq_ignore_ascii_case("markdown") || format.eq_ignore_ascii_case("md") {
        print!("{}", format_diff_markdown(&report));
        return Ok(());
    }

    println!("{}", "=========================================================================".dimmed());
    println!(
        "{} deBIM Diff: {} -> {}",
        "🔀".bold(),
        report.base_project.cyan(),
        report.target_project.bold().cyan()
    );
    println!("{}", "=========================================================================".dimmed());
    println!(
        "  Elements : {} added | {} removed | {} modified",
        format!("+{}", report.added.len()).green().bold(),
        format!("-{}", report.removed.len()).red().bold(),
        format!("~{}", report.modified.len()).yellow().bold()
    );
    println!(
        "  Concrete : {:.2} -> {:.2} m³ ({:+.2} m³)",
        report.qto_delta.concrete_m3_before,
        report.qto_delta.concrete_m3_after,
        report.qto_delta.concrete_m3_delta
    );
    println!(
        "  Formwork : {:.2} -> {:.2} m² ({:+.2} m²)",
        report.qto_delta.formwork_m2_before,
        report.qto_delta.formwork_m2_after,
        report.qto_delta.formwork_m2_delta
    );
    println!(
        "  Rebar    : {:.2} -> {:.2} kg ({:+.2} kg)",
        report.qto_delta.rebar_kg_before,
        report.qto_delta.rebar_kg_after,
        report.qto_delta.rebar_kg_delta
    );
    println!(
        "  BOQ Cost : {:.2} -> {:.2} {} ({:+.2} / {:+.1}%)",
        report.boq_delta.grand_total_before,
        report.boq_delta.grand_total_after,
        report.boq_delta.currency,
        report.boq_delta.grand_total_delta,
        report.boq_delta.grand_total_pct
    );

    if !report.added.is_empty() {
        println!("\n{}", "Added Elements:".green().bold());
        for e in &report.added {
            println!("  + [{}] {} ({}) - {}", e.class, e.tag.bold(), e.storey, e.summary);
        }
    }
    if !report.removed.is_empty() {
        println!("\n{}", "Removed Elements:".red().bold());
        for e in &report.removed {
            println!("  - [{}] {} ({}) - {}", e.class, e.tag.bold(), e.storey, e.summary);
        }
    }
    if !report.modified.is_empty() {
        println!("\n{}", "Modified Elements:".yellow().bold());
        for e in &report.modified {
            println!("  ~ [{}] {} ({}) - {}", e.class, e.tag.bold(), e.storey, e.changes.join(", "));
        }
    }
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
