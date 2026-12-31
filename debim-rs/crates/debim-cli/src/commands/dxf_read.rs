use debim_core::dxf_reader::{parse_dxf_file, DxfDocument};
use std::fs;
use std::path::Path;

fn format_text_summary(input: &Path, doc: &DxfDocument) -> String {
    let mut out = String::new();
    out.push_str(&format!("DXF Summary: {}\n", input.display()));
    if let Some(ref ver) = doc.acad_ver {
        out.push_str(&format!("  Version : {}\n", ver));
    }
    out.push_str(&format!(
        "  Units   : {} ($INSUNITS={}, scale_to_m={})\n",
        doc.units_name, doc.insunits, doc.scale_to_meters
    ));
    out.push_str(&format!("  Layers  : {}\n", doc.layers.len()));
    if !doc.layers.is_empty() {
        let names: Vec<&str> = doc.layers.iter().map(|l| l.name.as_str()).collect();
        out.push_str(&format!("            {}\n", names.join(", ")));
    }
    out.push_str(&format!("  Entities: {}\n", doc.entities.len()));
    for (etype, count) in &doc.entity_counts {
        out.push_str(&format!("            {:12} {}\n", etype, count));
    }
    if let Some([min_x, min_y, max_x, max_y]) = doc.bbox_2d {
        out.push_str(&format!(
            "  BBox 2D : [{:.3}, {:.3}] -> [{:.3}, {:.3}]\n",
            min_x, min_y, max_x, max_y
        ));
    } else {
        out.push_str("  BBox 2D : (none)\n");
    }
    out
}

pub fn execute_dxf_read(input: &Path, format: &str, output: Option<&Path>) -> Result<(), String> {
    if !input.exists() {
        return Err(format!("Input DXF file not found: {}", input.display()));
    }

    let doc = parse_dxf_file(input)?;
    let rendered = match format.trim().to_ascii_lowercase().as_str() {
        "json" => serde_json::to_string_pretty(&doc)
            .map_err(|e| format!("Failed to serialize DXF document to JSON: {}", e))?,
        _ => format_text_summary(input, &doc),
    };

    if let Some(out_path) = output {
        if let Some(parent) = out_path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)
                    .map_err(|e| format!("Failed to create output directory: {}", e))?;
            }
        }
        fs::write(out_path, rendered.as_bytes())
            .map_err(|e| format!("Failed to write '{}': {}", out_path.display(), e))?;
    } else {
        print!("{}", rendered);
        if !rendered.ends_with('\n') {
            println!();
        }
    }

    Ok(())
}
