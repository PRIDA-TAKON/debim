use colored::Colorize;
use debim_core::{calculate_qto, generate_boq, load_manifest, resolve_manifest, PriceItem};
use serde::Serialize;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

#[derive(Serialize)]
struct PriceTemplateCatalog {
    currency: String,
    project: String,
    items: BTreeMap<String, PriceItem>,
}

pub fn execute_cost_template(
    manifest_path: &Path,
    output_path: Option<&Path>,
    currency: &str,
    format: &str,
) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let qto = calculate_qto(&resolved);
    let boq = generate_boq(&qto, None, None);

    let mut items: BTreeMap<String, PriceItem> = BTreeMap::new();
    for line in &boq.items {
        if line.quantity <= 0.0 {
            continue;
        }
        items.insert(
            line.code.clone(),
            PriceItem {
                name: line.description.clone(),
                unit: line.unit.clone(),
                material_cost: (line.material_unit_rate * 100.0).round() / 100.0,
                labor_cost: (line.labor_unit_rate * 100.0).round() / 100.0,
                currency: None,
                standards: None,
            },
        );
    }

    let catalog = PriceTemplateCatalog {
        currency: currency.to_ascii_uppercase(),
        project: manifest.project.name.clone(),
        items,
    };

    let use_json = format.eq_ignore_ascii_case("json")
        || output_path
            .and_then(|p| p.extension())
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("json"))
            .unwrap_or(false);

    let rendered = if use_json {
        serde_json::to_string_pretty(&catalog)
            .map_err(|e| format!("Failed to serialize price template JSON: {}", e))?
    } else {
        serde_yaml::to_string(&catalog)
            .map_err(|e| format!("Failed to serialize price template YAML: {}", e))?
    };

    if let Some(out) = output_path {
        if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output directory: {}", e))?;
        }
        fs::write(out, &rendered)
            .map_err(|e| format!("Failed to write price template '{}': {}", out.display(), e))?;
        println!(
            "{} Generated project-scoped price template ({} active items, {}) -> {}",
            "✓".green().bold(),
            catalog.items.len(),
            catalog.currency,
            out.display().to_string().bold().cyan()
        );
    } else {
        print!("{}", rendered);
    }

    Ok(())
}
