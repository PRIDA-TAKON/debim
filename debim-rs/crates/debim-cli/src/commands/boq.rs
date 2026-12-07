use colored::Colorize;
use debim_core::{calculate_qto, generate_boq, export_boq_csv, load_manifest, load_price_catalog, resolve_manifest};
use std::fs;
use std::path::Path;
use std::time::Instant;

pub fn execute_boq(
    manifest_path: &Path,
    prices_path: Option<&Path>,
    factor_f: Option<f64>,
    output_path: Option<&Path>,
    format: &str,
) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let qto = calculate_qto(&resolved);

    let catalog_opt = if let Some(p_path) = prices_path {
        Some(load_price_catalog(p_path)?)
    } else {
        None
    };

    let boq = generate_boq(&qto, catalog_opt.as_ref(), factor_f);
    let elapsed = t0.elapsed();

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&boq).map_err(|e| e.to_string())?;
        if let Some(out_p) = output_path {
            fs::write(out_p, &json).map_err(|e| format!("Failed to write JSON: {}", e))?;
        } else {
            println!("{}", json);
        }
        return Ok(());
    }

    if let Some(out_p) = output_path {
        let csv_data = export_boq_csv(&boq);
        fs::write(out_p, csv_data).map_err(|e| format!("Failed to write CSV: {}", e))?;
        println!("{} Exported BOQ to {}", "✓".green().bold(), out_p.display());
        return Ok(());
    }

    println!("{}", "=========================================================================================".dimmed());
    println!("{} BILL OF QUANTITIES (BOQ / ปร.4 & ปร.5) : {}", "💰".yellow().bold(), resolved.project_name.bold().cyan());
    println!("{}", "=========================================================================================".dimmed());
    println!(
        "{:<10} {:<32} {:>10} {:<5} {:>12} {:>12} {:>15}",
        "Code", "Description", "Quantity", "Unit", "Mat Rate", "Lab Rate", "Total (THB)"
    );
    println!("{}", "-----------------------------------------------------------------------------------------".dimmed());

    for item in &boq.items {
        println!(
            "{:<10} {:<32} {:>10.2} {:<5} {:>12.2} {:>12.2} {:>15}",
            item.code.dimmed(),
            if item.description.len() > 30 { format!("{}...", &item.description[..27]) } else { item.description.clone() },
            item.quantity,
            item.unit,
            item.material_unit_rate,
            item.labor_unit_rate,
            format!("{:.2}", item.total_cost).bold()
        );
    }

    println!("{}", "=========================================================================================".dimmed());
    println!("{} SUMMARY BREAKDOWN:", "📑".bold());
    println!("  • Direct Material Cost : {:>18.2} {}", boq.subtotal_material, boq.currency.dimmed());
    println!("  • Direct Labor Cost    : {:>18.2} {}", boq.subtotal_labor, boq.currency.dimmed());
    println!("  • Total Direct Cost    : {:>18} {}", format!("{:.2}", boq.direct_cost).bold(), boq.currency.dimmed());
    println!("  • Factor F Multiplier  : {:>18.4} {}", boq.factor_f, "(กรมบัญชีกลาง ว480)".dimmed());
    println!("  • GRAND TOTAL BOQ      : {:>18} {}", format!("{:.2}", boq.grand_total).bold().green(), boq.currency.bold());
    println!("{}", "-----------------------------------------------------------------------------------------".dimmed());
    println!("Calculated in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "=========================================================================================".dimmed());

    Ok(())
}
