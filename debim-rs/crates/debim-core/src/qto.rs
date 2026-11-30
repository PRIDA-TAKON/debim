use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct QtoItem {
    pub tag: String,
    pub class: String,
    pub storey: String,
    pub concrete_m3: f64,
    pub formwork_m2: f64,
    pub rebar_kg: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct QtoSummary {
    pub total_concrete_m3: f64,
    pub total_formwork_m2: f64,
    pub total_rebar_kg: f64,
    pub total_slab_area_m2: f64,
    pub items: Vec<QtoItem>,
}

pub fn calculate_qto(resolved: &ResolvedManifest) -> QtoSummary {
    let mut summary = QtoSummary::default();

    // 1. Columns
    for col in &resolved.columns {
        let vol = col.width * col.depth * col.height;
        let form = 2.0 * (col.width + col.depth) * col.height;
        let rebar = vol * 160.0; // Standard average ~160 kg/m3 for columns

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: col.tag.clone(),
            class: "IfcColumn".to_string(),
            storey: col.storey.clone(),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 2. Beams
    for beam in &resolved.beams {
        let vol = beam.width * beam.depth * beam.length;
        let form = (2.0 * beam.depth + beam.width) * beam.length; // bottom + 2 sides
        let rebar = vol * 180.0; // Standard average ~180 kg/m3 for beams

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: beam.tag.clone(),
            class: "IfcBeam".to_string(),
            storey: beam.storey.clone(),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 3. Walls (with opening deduction)
    for wall in &resolved.walls {
        // Find openings on this wall
        let opening_area: f64 = resolved
            .openings
            .iter()
            .filter(|op| op.host_wall.as_deref() == Some(&wall.tag))
            .map(|op| op.area)
            .sum();

        let net_length_height_area = (wall.height * wall.length - opening_area).max(0.0);
        let vol = wall.thickness * net_length_height_area;
        let form = 2.0 * net_length_height_area; // both sides deducted
        let rebar = vol * 80.0; // Light reinforcement ~80 kg/m3

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: wall.tag.clone(),
            class: "IfcWall".to_string(),
            storey: wall.storey.clone(),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 4. Slabs
    for slab in &resolved.slabs {
        let vol = slab.area * slab.thickness;
        let form = slab.area; // Soffit contact area
        let rebar = vol * 100.0; // Standard floor slab rebar ~100 kg/m3

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_slab_area_m2 += slab.area;

        summary.items.push(QtoItem {
            tag: slab.tag.clone(),
            class: "IfcSlab".to_string(),
            storey: slab.storey.clone(),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 5. Stairs
    for stair in &resolved.stairs {
        let vol = stair.concrete_volume;
        let form = vol * 8.5; // Average formwork ratio for stairs
        let rebar = vol * 120.0;

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;

        summary.items.push(QtoItem {
            tag: stair.tag.clone(),
            class: "IfcStair".to_string(),
            storey: stair.storey.clone(),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
        });
    }

    // 6. Roofs
    for roof in &resolved.roofs {
        let steel_weight = roof.actual_area * 18.0; // Standard light gauge steel truss ~18 kg/m2
        summary.total_rebar_kg += steel_weight;

        summary.items.push(QtoItem {
            tag: roof.tag.clone(),
            class: "IfcRoof".to_string(),
            storey: roof.storey.clone(),
            concrete_m3: 0.0,
            formwork_m2: roof.actual_area,
            rebar_kg: steel_weight,
        });
    }

    summary
}
