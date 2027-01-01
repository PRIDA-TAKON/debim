use colored::Colorize;
use debim_core::{
    calculate_qto, compile_spec_yaml_auto, export_boq_csv, generate_boq,
    generate_final_boq_from_models, load_formulas, load_manifest, load_price_catalog,
    resolve_manifest, write_final_boq_outputs,
};
use std::fs;
use std::path::Path;
use std::time::Instant;

pub fn execute_boq(
    manifest_path: &Path,
    prices_path: Option<&Path>,
    formulas_path: Option<&Path>,
    specs_path: Option<&Path>,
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

    // Final BOQ mode when --formulas, --specs, or a directory output is given
    let out_is_dir = output_path
        .map(|p| p.extension().is_none() || p.is_dir())
        .unwrap_or(false);
    let use_final_mode = formulas_path.is_some() || specs_path.is_some() || (prices_path.is_some() && out_is_dir);

    if use_final_mode {
        let p_path = prices_path.ok_or_else(|| "Final BOQ mode requires -p/--prices <prices.yaml>".to_string())?;
        let mut catalog = load_price_catalog(p_path)?;
        let formulas = load_formulas(formulas_path)?;
        let result = generate_final_boq_from_models(&manifest, &resolved, &mut catalog, &formulas, factor_f)?;
        let elapsed = t0.elapsed();

        if format.eq_ignore_ascii_case("json") {
            let json = serde_json::to_string_pretty(&result).map_err(|e| e.to_string())?;
            if let Some(out_p) = output_path {
                if out_is_dir {
                    fs::create_dir_all(out_p).map_err(|e| e.to_string())?;
                    fs::write(out_p.join("boq_final.json"), &json).map_err(|e| e.to_string())?;
                } else {
                    fs::write(out_p, &json).map_err(|e| e.to_string())?;
                }
            } else {
                println!("{}", json);
            }
            return Ok(());
        }

        if let Some(out_dir) = output_path {
            let mut written = write_final_boq_outputs(
                out_dir,
                &manifest,
                &result,
                &formulas,
                formulas_path,
                Some(p_path),
                specs_path,
            )?;
            if let Some(s_path) = specs_path {
                if s_path.exists() {
                    let s_content = fs::read_to_string(s_path)
                        .map_err(|e| format!("Failed to read specs file '{}': {}", s_path.display(), e))?;
                    let title = format!("Material Specifications — {}", manifest.project.name);
                    let spec_md = compile_spec_yaml_auto(&manifest, &resolved, &s_content, &title)?;
                    let spec_out = out_dir.join("specifications.md");
                    fs::write(&spec_out, spec_md)
                        .map_err(|e| format!("Failed to write '{}': {}", spec_out.display(), e))?;
                    written.push(spec_out);
                }
            }
            println!(
                "{} Final BOQ compiled in {} ({}/{} elements accounted)",
                "✓".green().bold(),
                format!("{:.2?}", elapsed).bold().green(),
                result.meta.accounted_elements,
                result.meta.total_qto_elements
            );
            println!(
                "  • Direct Cost : {:.2} {} (Material {:.2} + Labor {:.2})",
                result.direct_cost, result.currency, result.subtotal_material, result.subtotal_labor
            );
            if result.indirects.mode == "markups" {
                println!(
                    "  • Indirects   : Markups {:.2} + {} ({:.2}%) {:.2} (eff. x{:.4})",
                    result.indirects.total_indirects,
                    result.indirects.tax_label,
                    result.indirects.tax_pct,
                    result.indirects.tax_amount,
                    result.factor_f
                );
            } else {
                println!("  • Factor F    : {:.4}", result.factor_f);
            }
            println!("  • Grand Total : {:.2} {}", result.grand_total, result.currency);
            for f in written {
                println!("  • Wrote {}", f.display().to_string().cyan());
            }
            return Ok(());
        }

        println!("{}", "=========================================================================================".dimmed());
        println!("{} FINAL BILL OF QUANTITIES : {}", "💰".yellow().bold(), result.project_name.bold().cyan());
        println!("{}", "=========================================================================================".dimmed());
        println!(
            "  • Coverage    : {}/{} elements (unmatched: {})",
            result.meta.accounted_elements,
            result.meta.total_qto_elements,
            result.meta.unmatched_tags.len()
        );
        println!("  • Direct Cost : {:>18.2} {}", result.direct_cost, result.currency);
        if result.indirects.mode == "markups" {
            println!("  • Markups     : {:>18.2} {}", result.indirects.total_indirects, result.currency);
            println!("  • {} ({:.2}%): {:>14.2} {}", result.indirects.tax_label, result.indirects.tax_pct, result.indirects.tax_amount, result.currency);
        } else {
            println!("  • Factor F    : {:>18.4}", result.factor_f);
        }
        println!("  • GRAND TOTAL : {:>18} {}", format!("{:.2}", result.grand_total).bold().green(), result.currency.bold());
        println!("Calculated in {} (Rust Micro-Core)", format!("{:.2?}", elapsed).bold().green());
        return Ok(());
    }

    // Legacy summary BOQ mode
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
