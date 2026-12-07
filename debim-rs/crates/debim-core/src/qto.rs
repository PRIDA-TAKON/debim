use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs;
#[cfg(feature = "native")]
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct WallMasonryFormulas {
    pub bricks_per_sqm: f64,
    pub mortar_m3_per_sqm: f64,
    pub plaster_sides: f64,
    pub paint_coats: f64,
    pub paint_m2_per_liter: f64,
}

impl Default for WallMasonryFormulas {
    fn default() -> Self {
        Self {
            bricks_per_sqm: 140.0,
            mortar_m3_per_sqm: 0.025,
            plaster_sides: 2.0,
            paint_coats: 2.0,
            paint_m2_per_liter: 10.0,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct QtoFormulas {
    pub concrete_waste_pct: f64,
    pub formwork_waste_pct: f64,
    pub rebar_waste_pct: f64,
    pub rebar_ratio_kg_per_m3: HashMap<String, f64>,
    pub roof_steel_kg_per_m2: f64,
    pub stair_formwork_m2_per_m3: f64,
    pub wall_masonry: WallMasonryFormulas,
}

impl Default for QtoFormulas {
    fn default() -> Self {
        let mut rebar_ratio = HashMap::new();
        rebar_ratio.insert("IfcColumn".to_string(), 160.0);
        rebar_ratio.insert("IfcBeam".to_string(), 180.0);
        rebar_ratio.insert("IfcWall".to_string(), 80.0);
        rebar_ratio.insert("IfcSlab".to_string(), 100.0);
        rebar_ratio.insert("IfcStair".to_string(), 120.0);
        Self {
            concrete_waste_pct: 0.0,
            formwork_waste_pct: 0.0,
            rebar_waste_pct: 0.0,
            rebar_ratio_kg_per_m3: rebar_ratio,
            roof_steel_kg_per_m2: 18.0,
            stair_formwork_m2_per_m3: 8.5,
            wall_masonry: WallMasonryFormulas::default(),
        }
    }
}

#[cfg(feature = "native")]
pub fn load_qto_formulas<P: AsRef<Path>>(path: P) -> Result<QtoFormulas, String> {
    let path = path.as_ref();
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read formulas file '{}': {}", path.display(), e))?;
    if path.extension().and_then(|s| s.to_str()) == Some("json") {
        serde_json::from_str(&content)
            .map_err(|e| format!("Invalid JSON in formulas file '{}': {}", path.display(), e))
    } else {
        serde_yaml::from_str(&content)
            .map_err(|e| format!("Invalid YAML in formulas file '{}': {}", path.display(), e))
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct QtoItem {
    pub tag: String,
    pub class: String,
    pub storey: String,
    #[serde(default)]
    pub material: String,
    #[serde(default)]
    pub length_m: f64,
    #[serde(default)]
    pub area_m2: f64,
    #[serde(default)]
    pub perimeter_m: f64,
    pub concrete_m3: f64,
    pub formwork_m2: f64,
    pub rebar_kg: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct QtoSummary {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub element_count: usize,
    pub total_concrete_m3: f64,
    pub total_formwork_m2: f64,
    pub total_rebar_kg: f64,
    pub total_slab_area_m2: f64,
    #[serde(default)]
    pub total_wall_net_area_m2: f64,
    #[serde(default)]
    pub total_roof_area_m2: f64,
    #[serde(default)]
    pub total_space_area_m2: f64,
    #[serde(default)]
    pub total_bricks_pcs: f64,
    #[serde(default)]
    pub total_mortar_m3: f64,
    #[serde(default)]
    pub total_plaster_m2: f64,
    #[serde(default)]
    pub total_paint_liters: f64,
    pub items: Vec<QtoItem>,
}

fn polygon_perimeter(pts: &[[f64; 2]]) -> f64 {
    if pts.len() < 2 {
        return 0.0;
    }
    let mut perim = 0.0;
    for i in 0..pts.len() {
        let j = (i + 1) % pts.len();
        let dx = pts[j][0] - pts[i][0];
        let dy = pts[j][1] - pts[i][1];
        perim += (dx * dx + dy * dy).sqrt();
    }
    perim
}

pub fn calculate_qto(resolved: &ResolvedManifest) -> QtoSummary {
    calculate_qto_with_formulas(resolved, &QtoFormulas::default())
}

pub fn calculate_qto_with_formulas(resolved: &ResolvedManifest, formulas: &QtoFormulas) -> QtoSummary {
    let mut summary = QtoSummary {
        schema_version: crate::default_json_schema_version(),
        ..Default::default()
    };
    let conc_mult = 1.0 + formulas.concrete_waste_pct / 100.0;
    let form_mult = 1.0 + formulas.formwork_waste_pct / 100.0;
    let rebar_mult = 1.0 + formulas.rebar_waste_pct / 100.0;

    let rebar_ratio = |cls: &str, fallback: f64| -> f64 {
        formulas
            .rebar_ratio_kg_per_m3
            .get(cls)
            .copied()
            .unwrap_or(fallback)
    };

    // 1. Columns
    for col in &resolved.columns {
        let raw_vol = col.width * col.depth * col.height;
        let raw_form = 2.0 * (col.width + col.depth) * col.height;
        let vol = raw_vol * conc_mult;
        let form = raw_form * form_mult;
        let rebar = raw_vol * rebar_ratio("IfcColumn", 160.0) * rebar_mult;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: col.tag.clone(),
            class: "IfcColumn".to_string(),
            storey: col.storey.clone(),
            material: col.material.clone(),
            length_m: col.height,
            area_m2: col.width * col.depth,
            perimeter_m: 2.0 * (col.width + col.depth),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 2. Beams
    for beam in &resolved.beams {
        let raw_vol = beam.width * beam.depth * beam.length;
        let raw_form = (2.0 * beam.depth + beam.width) * beam.length;
        let vol = raw_vol * conc_mult;
        let form = raw_form * form_mult;
        let rebar = raw_vol * rebar_ratio("IfcBeam", 180.0) * rebar_mult;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: beam.tag.clone(),
            class: "IfcBeam".to_string(),
            storey: beam.storey.clone(),
            material: beam.material.clone(),
            length_m: beam.length,
            area_m2: beam.width * beam.length,
            perimeter_m: 2.0 * (beam.width + beam.depth),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 3. Walls (with opening deduction + masonry/plaster/paint derived quantities)
    for wall in &resolved.walls {
        let opening_area: f64 = resolved
            .openings
            .iter()
            .filter(|op| op.host_wall.as_deref() == Some(&wall.tag))
            .map(|op| op.area)
            .sum();

        let net_area = (wall.height * wall.length - opening_area).max(0.0);
        let raw_vol = wall.thickness * net_area;
        let raw_form = 2.0 * net_area;
        let vol = raw_vol * conc_mult;
        let form = raw_form * form_mult;
        let rebar = raw_vol * rebar_ratio("IfcWall", 80.0) * rebar_mult;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_wall_net_area_m2 += net_area;

        let plaster_area = net_area * formulas.wall_masonry.plaster_sides;
        summary.total_bricks_pcs += net_area * formulas.wall_masonry.bricks_per_sqm;
        summary.total_mortar_m3 += net_area * formulas.wall_masonry.mortar_m3_per_sqm;
        summary.total_plaster_m2 += plaster_area;
        if formulas.wall_masonry.paint_m2_per_liter > 0.0 {
            summary.total_paint_liters +=
                (plaster_area * formulas.wall_masonry.paint_coats) / formulas.wall_masonry.paint_m2_per_liter;
        }

        summary.items.push(QtoItem {
            tag: wall.tag.clone(),
            class: "IfcWall".to_string(),
            storey: wall.storey.clone(),
            material: wall.material.clone(),
            length_m: wall.length,
            area_m2: net_area,
            perimeter_m: 2.0 * (wall.length + wall.height),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 4. Slabs
    for slab in &resolved.slabs {
        let raw_vol = slab.area * slab.thickness;
        let raw_form = slab.area;
        let vol = raw_vol * conc_mult;
        let form = raw_form * form_mult;
        let rebar = raw_vol * rebar_ratio("IfcSlab", 100.0) * rebar_mult;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_slab_area_m2 += slab.area;

        summary.items.push(QtoItem {
            tag: slab.tag.clone(),
            class: "IfcSlab".to_string(),
            storey: slab.storey.clone(),
            material: slab.material.clone(),
            length_m: 0.0,
            area_m2: slab.area,
            perimeter_m: polygon_perimeter(&slab.boundary),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 5. Stairs
    for stair in &resolved.stairs {
        let raw_vol = stair.concrete_volume;
        let raw_form = raw_vol * formulas.stair_formwork_m2_per_m3;
        let vol = raw_vol * conc_mult;
        let form = raw_form * form_mult;
        let rebar = raw_vol * rebar_ratio("IfcStair", 120.0) * rebar_mult;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: stair.tag.clone(),
            class: "IfcStair".to_string(),
            storey: stair.storey.clone(),
            material: stair.material.clone(),
            length_m: 0.0,
            area_m2: 0.0,
            perimeter_m: 0.0,
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 6. Roofs
    for roof in &resolved.roofs {
        let steel_weight = roof.actual_area * formulas.roof_steel_kg_per_m2 * rebar_mult;
        summary.total_rebar_kg += steel_weight;
        summary.total_roof_area_m2 += roof.actual_area;

        summary.items.push(QtoItem {
            tag: roof.tag.clone(),
            class: "IfcRoof".to_string(),
            storey: roof.storey.clone(),
            material: roof.material.clone(),
            length_m: 0.0,
            area_m2: roof.actual_area,
            perimeter_m: polygon_perimeter(&roof.boundary),
            concrete_m3: 0.0,
            formwork_m2: roof.actual_area,
            rebar_kg: steel_weight,
        });
    }

    // 7. Spaces (gross floor area)
    for sp in &resolved.spaces {
        summary.total_space_area_m2 += sp.area;
    }

    summary.element_count = summary.items.len();
    summary
}

/// Exports QtoSummary to deterministic CSV format.
pub fn export_qto_csv(qto: &QtoSummary) -> String {
    let mut out = String::new();
    out.push_str("Class,Tag,Storey,Material,Length(m),Area(m2),Perimeter(m),Concrete(m3),Formwork(m2),Rebar(kg)\n");
    for item in &qto.items {
        out.push_str(&format!(
            "\"{}\",\"{}\",\"{}\",\"{}\",{:.3},{:.3},{:.3},{:.3},{:.3},{:.3}\n",
            item.class,
            item.tag,
            item.storey,
            item.material,
            item.length_m,
            item.area_m2,
            item.perimeter_m,
            item.concrete_m3,
            item.formwork_m2,
            item.rebar_kg
        ));
    }
    out.push_str(&format!(
        "\nTOTAL,,,\"{} items\",,,{:.3},{:.3},{:.3},{:.3}\n",
        qto.element_count,
        qto.total_slab_area_m2,
        qto.total_concrete_m3,
        qto.total_formwork_m2,
        qto.total_rebar_kg
    ));
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::ProjectManifest;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_qto_with_custom_formulas_and_csv() {
        let yaml = r#"
project:
  name: "QTO Formulas Test"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 3.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { width: 0.25, depth: 0.25 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcWall
    tag: W1
    thickness: 0.10
    height: 3.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
"#;
        let formulas_yaml = r#"
concrete_waste_pct: 5.0
rebar_ratio_kg_per_m3:
  IfcColumn: 140.0
  IfcWall: 50.0
wall_masonry:
  bricks_per_sqm: 140
  mortar_m3_per_sqm: 0.025
  plaster_sides: 2
  paint_coats: 2
  paint_m2_per_liter: 10.0
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
        let resolved = resolve_manifest(&manifest);
        let formulas: QtoFormulas = serde_yaml::from_str(formulas_yaml).unwrap();

        let raw = calculate_qto(&resolved);
        let custom = calculate_qto_with_formulas(&resolved, &formulas);

        // Concrete with 5% waste must be exactly 1.05x raw
        assert!((custom.total_concrete_m3 - raw.total_concrete_m3 * 1.05).abs() < 1e-6);
        // Wall net area = 4m * 3m = 12 m2 -> 12 * 140 = 1680 bricks
        assert!((custom.total_wall_net_area_m2 - 12.0).abs() < 1e-6);
        assert!((custom.total_bricks_pcs - 1680.0).abs() < 1e-6);
        assert!((custom.total_plaster_m2 - 24.0).abs() < 1e-6);

        let csv = export_qto_csv(&custom);
        assert!(csv.contains("Class,Tag,Storey,Material"));
        assert!(csv.contains("\"IfcColumn\",\"C1\""));
        assert!(csv.contains("\"IfcWall\",\"W1\""));
    }
}
