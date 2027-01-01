use colored::Colorize;
use debim_core::dxf_reader::{parse_dxf_file, DxfEntity};
use serde::Serialize;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

#[derive(Serialize)]
struct IngestProjectUnits {
    length: &'static str,
    area: &'static str,
    volume: &'static str,
}

#[derive(Serialize)]
struct IngestProject {
    id: String,
    name: String,
    units: IngestProjectUnits,
}

#[derive(Serialize)]
struct IngestStorey {
    id: &'static str,
    name: &'static str,
    elevation: f64,
    height: f64,
}

#[derive(Serialize)]
struct IngestSpatialStructure {
    storeys: Vec<IngestStorey>,
}

#[derive(Serialize)]
struct IngestGrids {
    axes_x: BTreeMap<String, f64>,
    axes_y: BTreeMap<String, f64>,
}

#[derive(Serialize)]
struct IngestManifest {
    project: IngestProject,
    spatial_structure: IngestSpatialStructure,
    grids: IngestGrids,
    elements: Vec<serde_json::Value>,
}

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

fn clean_label(raw: &str) -> String {
    // Strip basic MTEXT formatting codes like \A1; or {\f...;X}
    let trimmed = raw.trim();
    if let Some(idx) = trimmed.rfind(';') {
        trimmed[idx + 1..].trim_matches(|c| c == '{' || c == '}' || c == ' ').to_string()
    } else {
        trimmed.trim_matches(|c| c == '{' || c == '}' || c == ' ').to_string()
    }
}

fn is_letter_axis(s: &str) -> bool {
    let len = s.len();
    (1..=2).contains(&len) && s.chars().all(|c| c.is_ascii_uppercase())
}

fn is_numeric_axis(s: &str) -> bool {
    let len = s.len();
    (1..=3).contains(&len) && s.chars().all(|c| c.is_ascii_digit())
}

pub fn execute_ingest(
    input_path: &Path,
    output_path: Option<&Path>,
    project_name: Option<&str>,
    format: &str,
) -> Result<(), String> {
    if !input_path.exists() {
        return Err(format!("Input DXF file not found: {}", input_path.display()));
    }

    let doc = parse_dxf_file(input_path)?;
    let scale = if doc.scale_to_meters > 0.0 {
        doc.scale_to_meters
    } else {
        1.0
    };

    let mut axes_x_raw: BTreeMap<String, f64> = BTreeMap::new();
    let mut axes_y_raw: BTreeMap<String, f64> = BTreeMap::new();

    for ent in &doc.entities {
        let (raw_text, pos) = match ent {
            DxfEntity::Text { text, position, .. } => (text.as_str(), *position),
            DxfEntity::MText { text, position, .. } => (text.as_str(), *position),
            _ => continue,
        };
        let label = clean_label(raw_text);
        if is_letter_axis(&label) {
            axes_x_raw.entry(label).or_insert(pos[0] * scale);
        } else if is_numeric_axis(&label) {
            axes_y_raw.entry(label).or_insert(pos[1] * scale);
        }
    }

    let mut axes_x: BTreeMap<String, f64> = BTreeMap::new();
    let mut axes_y: BTreeMap<String, f64> = BTreeMap::new();

    if axes_x_raw.len() >= 2 {
        let min_x = axes_x_raw.values().copied().fold(f64::INFINITY, f64::min);
        for (k, v) in axes_x_raw {
            axes_x.insert(k, round3(v - min_x));
        }
    } else if let Some([min_x, _, max_x, _]) = doc.bbox_2d {
        axes_x.insert("A".to_string(), 0.0);
        axes_x.insert("B".to_string(), round3(((max_x - min_x) * scale).max(1.0)));
    } else {
        axes_x.insert("A".to_string(), 0.0);
        axes_x.insert("B".to_string(), 6.0);
    }

    if axes_y_raw.len() >= 2 {
        let min_y = axes_y_raw.values().copied().fold(f64::INFINITY, f64::min);
        for (k, v) in axes_y_raw {
            axes_y.insert(k, round3(v - min_y));
        }
    } else if let Some([_, min_y, _, max_y]) = doc.bbox_2d {
        axes_y.insert("1".to_string(), 0.0);
        axes_y.insert("2".to_string(), round3(((max_y - min_y) * scale).max(1.0)));
    } else {
        axes_y.insert("1".to_string(), 0.0);
        axes_y.insert("2".to_string(), 6.0);
    }

    let stem = input_path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("ingested");
    let name = project_name
        .map(str::to_string)
        .unwrap_or_else(|| format!("Ingested from {}", stem));

    let manifest = IngestManifest {
        project: IngestProject {
            id: format!("PRJ-{}", stem.to_ascii_uppercase().replace(' ', "-")),
            name,
            units: IngestProjectUnits {
                length: "METER",
                area: "SQUARE_METER",
                volume: "CUBIC_METER",
            },
        },
        spatial_structure: IngestSpatialStructure {
            storeys: vec![IngestStorey {
                id: "L1",
                name: "Ground Floor",
                elevation: 0.0,
                height: 3.5,
            }],
        },
        grids: IngestGrids { axes_x, axes_y },
        elements: Vec::new(),
    };

    let use_json = format.eq_ignore_ascii_case("json")
        || output_path
            .and_then(|p| p.extension())
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("json"))
            .unwrap_or(false);

    let rendered = if use_json {
        serde_json::to_string_pretty(&manifest).map_err(|e| e.to_string())?
    } else {
        serde_yaml::to_string(&manifest).map_err(|e| e.to_string())?
    };

    if let Some(out) = output_path {
        if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output directory: {}", e))?;
        }
        fs::write(out, &rendered)
            .map_err(|e| format!("Failed to write '{}': {}", out.display(), e))?;
        println!(
            "{} Ingested DXF ({} entities, {} X-axes, {} Y-axes, scale={}) -> {}",
            "✓".green().bold(),
            doc.entities.len(),
            manifest.grids.axes_x.len(),
            manifest.grids.axes_y.len(),
            scale,
            out.display().to_string().bold().cyan()
        );
    } else {
        print!("{}", rendered);
    }

    Ok(())
}
