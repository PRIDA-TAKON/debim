use colored::Colorize;
use debim_core::{
    calculate_qto, generate_boq, load_manifest, load_price_catalog, resolve_manifest,
};
use serde::Serialize;
use std::collections::BTreeMap;
use std::path::Path;
use std::time::Instant;

#[derive(Serialize)]
struct SummaryBudget {
    grand_total: f64,
    currency: String,
}

#[derive(Serialize)]
struct SummaryUnits {
    length: String,
    area: String,
    volume: String,
}

#[derive(Serialize)]
struct SummaryProject {
    id: String,
    name: String,
    units: SummaryUnits,
}

#[derive(Serialize)]
struct SummaryFootprint {
    span_x: f64,
    span_y: f64,
    bounding_area: f64,
}

#[derive(Serialize)]
struct SummaryQto {
    element_count: usize,
    total_concrete_m3: f64,
    total_formwork_m2: f64,
    total_rebar_kg: f64,
    total_slab_area_m2: f64,
    total_wall_net_area_m2: f64,
}

#[derive(Serialize)]
struct SummaryPayload {
    status: &'static str,
    manifest: String,
    project: SummaryProject,
    storey_count: usize,
    footprint: SummaryFootprint,
    class_counts: BTreeMap<String, usize>,
    qto: SummaryQto,
    #[serde(skip_serializing_if = "Option::is_none")]
    budget: Option<SummaryBudget>,
}

fn round2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

pub fn execute_summary(
    manifest_path: &Path,
    prices_path: Option<&Path>,
    format: &str,
) -> Result<(), String> {
    let t0 = Instant::now();
    let is_json = format.eq_ignore_ascii_case("json");

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let qto = calculate_qto(&resolved);

    let (min_x, max_x) = manifest
        .grids
        .axes_x
        .values()
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(lo, hi), &v| {
            (lo.min(v), hi.max(v))
        });
    let (min_y, max_y) = manifest
        .grids
        .axes_y
        .values()
        .fold((f64::INFINITY, f64::NEG_INFINITY), |(lo, hi), &v| {
            (lo.min(v), hi.max(v))
        });
    let span_x = if min_x.is_finite() { max_x - min_x } else { 0.0 };
    let span_y = if min_y.is_finite() { max_y - min_y } else { 0.0 };
    let bounding_area = span_x * span_y;

    let mut class_counts: BTreeMap<String, usize> = BTreeMap::new();
    for elem in &manifest.elements {
        *class_counts.entry(elem.class.clone()).or_insert(0) += 1;
    }

    let mut door_count = 0usize;
    let mut window_count = 0usize;
    for op in &resolved.openings {
        if op.class == "IfcDoor" {
            door_count += 1;
        } else if op.class == "IfcWindow" {
            window_count += 1;
        }
    }
    if door_count > 0 {
        class_counts.insert("IfcDoor".to_string(), door_count);
    }
    if window_count > 0 {
        class_counts.insert("IfcWindow".to_string(), window_count);
    }

    let budget = prices_path
        .filter(|p| p.exists())
        .and_then(|p| load_price_catalog(p).ok())
        .map(|cat| {
            let boq = generate_boq(&qto, Some(&cat), None);
            SummaryBudget {
                grand_total: round2(boq.grand_total),
                currency: boq.currency,
            }
        });

    let elapsed = t0.elapsed();

    if is_json {
        let payload = SummaryPayload {
            status: "ok",
            manifest: manifest_path.display().to_string(),
            project: SummaryProject {
                id: manifest.project.id.clone(),
                name: manifest.project.name.clone(),
                units: SummaryUnits {
                    length: manifest.project.units.length.clone(),
                    area: manifest.project.units.area.clone(),
                    volume: manifest.project.units.volume.clone(),
                },
            },
            storey_count: manifest.spatial_structure.storeys.len(),
            footprint: SummaryFootprint {
                span_x: round2(span_x),
                span_y: round2(span_y),
                bounding_area: round2(bounding_area),
            },
            class_counts,
            qto: SummaryQto {
                element_count: qto.element_count,
                total_concrete_m3: round2(qto.total_concrete_m3),
                total_formwork_m2: round2(qto.total_formwork_m2),
                total_rebar_kg: round2(qto.total_rebar_kg),
                total_slab_area_m2: round2(qto.total_slab_area_m2),
                total_wall_net_area_m2: round2(qto.total_wall_net_area_m2),
            },
            budget,
        };
        let json = serde_json::to_string_pretty(&payload).map_err(|e| e.to_string())?;
        println!("{}", json);
        return Ok(());
    }

    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!(
        "{} Project Summary: {} ({})",
        "📋".bold(),
        manifest.project.name.bold().cyan(),
        manifest.project.id.dimmed()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!(
        "  • Manifest      : {}",
        manifest_path.display().to_string().cyan()
    );
    println!(
        "  • Storeys       : {}",
        manifest.spatial_structure.storeys.len()
    );
    println!(
        "  • Grid Span     : {:.2} m × {:.2} m ({:.2} m² bounding)",
        span_x, span_y, bounding_area
    );
    println!(
        "  • Concrete      : {:.2} m³ | Formwork: {:.2} m² | Rebar: {:.2} kg",
        qto.total_concrete_m3, qto.total_formwork_m2, qto.total_rebar_kg
    );
    println!(
        "  • Slab Area     : {:.2} m² | Net Wall Area: {:.2} m²",
        qto.total_slab_area_m2, qto.total_wall_net_area_m2
    );
    if let Some(b) = &budget {
        println!(
            "  • Est. Budget   : {} {}",
            format!("{:.2}", b.grand_total).bold().green(),
            b.currency
        );
    } else {
        println!("  • Est. Budget   : {}", "N/A (no prices catalog)".dimmed());
    }
    println!(
        "{}",
        "-------------------------------------------------------------------------".dimmed()
    );
    println!("  Elements by IFC Class:");
    for (cls, count) in &class_counts {
        println!("    {:<24} {:>6}", cls.dimmed(), count.to_string().bold());
    }
    println!(
        "{}",
        "-------------------------------------------------------------------------".dimmed()
    );
    println!(
        "Summarized in {}{}",
        format!("{:.2?}", elapsed).bold().green(),
        " (Rust Micro-Core)".dimmed()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );

    Ok(())
}
