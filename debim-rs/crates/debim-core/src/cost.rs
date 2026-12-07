use crate::qto::QtoSummary;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs::File;
#[cfg(feature = "native")]
use std::io::Read;
#[cfg(feature = "native")]
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PriceItem {
    pub name: String,
    pub unit: String,
    #[serde(default)]
    pub material_cost: f64,
    #[serde(default)]
    pub labor_cost: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PriceCatalog {
    #[serde(default = "default_currency")]
    pub currency: String,
    #[serde(default)]
    pub items: HashMap<String, PriceItem>,
}

fn default_currency() -> String {
    "THB".to_string()
}

#[cfg(feature = "native")]
pub fn load_price_catalog<P: AsRef<Path>>(path: P) -> Result<PriceCatalog, String> {
    let mut file = File::open(path).map_err(|e| format!("Cannot open price catalog: {}", e))?;
    let mut contents = String::new();
    file.read_to_string(&mut contents).map_err(|e| format!("Cannot read price catalog: {}", e))?;

    let catalog: PriceCatalog = serde_yaml::from_str(&contents)
        .or_else(|_| serde_json::from_str(&contents))
        .map_err(|e| format!("Cannot parse price catalog: {}", e))?;
    Ok(catalog)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BoqLineItem {
    pub code: String,
    pub description: String,
    pub quantity: f64,
    pub unit: String,
    pub material_unit_rate: f64,
    pub material_total: f64,
    pub labor_unit_rate: f64,
    pub labor_total: f64,
    pub total_cost: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct BoqSummary {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub currency: String,
    pub items: Vec<BoqLineItem>,
    pub subtotal_material: f64,
    pub subtotal_labor: f64,
    pub direct_cost: f64,
    pub factor_f: f64,
    pub grand_total: f64,
}

/// Estimates Thai Government Factor F based on Direct Cost (Cost of Works)
/// Based on Comptroller General's Department (กรมบัญชีกลาง ว480) standard ranges for building construction
pub fn calculate_factor_f(direct_cost: f64) -> f64 {
    // VAT 7% included in standard table
    if direct_cost <= 500_000.0 {
        1.3054
    } else if direct_cost <= 1_000_000.0 {
        1.3021
    } else if direct_cost <= 2_000_000.0 {
        1.2988
    } else if direct_cost <= 5_000_000.0 {
        1.2931
    } else if direct_cost <= 10_000_000.0 {
        1.2842
    } else if direct_cost <= 20_000_000.0 {
        1.2721
    } else if direct_cost <= 50_000_000.0 {
        1.2483
    } else {
        1.2052
    }
}

pub fn generate_boq(
    qto: &QtoSummary,
    catalog: Option<&PriceCatalog>,
    custom_factor_f: Option<f64>,
) -> BoqSummary {
    let mut boq = BoqSummary {
        schema_version: crate::default_json_schema_version(),
        currency: catalog.map(|c| c.currency.clone()).unwrap_or_else(|| "THB".to_string()),
        ..Default::default()
    };

    // Helper lookup with default standard market benchmarks if catalog missing or item not present
    let get_price = |code: &str, def_name: &str, def_unit: &str, def_mat: f64, def_lab: f64| {
        if let Some(cat) = catalog {
            if let Some(item) = cat.items.get(code) {
                return (item.name.clone(), item.unit.clone(), item.material_cost, item.labor_cost);
            }
        }
        (def_name.to_string(), def_unit.to_string(), def_mat, def_lab)
    };

    // 1. Concrete Line Item
    if qto.total_concrete_m3 > 0.0 {
        let (name, unit, mat_rate, lab_rate) = get_price("MAT-CONC-01", "งานคอนกรีตผสมเสร็จ 240 ksc", "m³", 2100.0, 395.0);
        let mat_total = qto.total_concrete_m3 * mat_rate;
        let lab_total = qto.total_concrete_m3 * lab_rate;
        boq.items.push(BoqLineItem {
            code: "CONC-01".to_string(),
            description: name,
            quantity: qto.total_concrete_m3,
            unit,
            material_unit_rate: mat_rate,
            material_total: mat_total,
            labor_unit_rate: lab_rate,
            labor_total: lab_total,
            total_cost: mat_total + lab_total,
        });
    }

    // 2. Formwork Line Item
    if qto.total_formwork_m2 > 0.0 {
        let (name, unit, mat_rate, lab_rate) = get_price("MAT-FORMWORK", "งานไม้แบบหล่อคอนกรีต (หักส่วนลดการใช้ซ้ำ)", "m²", 350.0, 133.0);
        let mat_total = qto.total_formwork_m2 * mat_rate;
        let lab_total = qto.total_formwork_m2 * lab_rate;
        boq.items.push(BoqLineItem {
            code: "FORM-01".to_string(),
            description: name,
            quantity: qto.total_formwork_m2,
            unit,
            material_unit_rate: mat_rate,
            material_total: mat_total,
            labor_unit_rate: lab_rate,
            labor_total: lab_total,
            total_cost: mat_total + lab_total,
        });
    }

    // 3. Rebar Line Item
    if qto.total_rebar_kg > 0.0 {
        let (name, unit, mat_rate, lab_rate) = get_price("MAT-REBAR-DB12", "งานเหล็กเสริมโครงสร้าง คสล. (รวมลวดผูกเหล็ก)", "kg", 28.5, 4.3);
        let mat_total = qto.total_rebar_kg * mat_rate;
        let lab_total = qto.total_rebar_kg * lab_rate;
        boq.items.push(BoqLineItem {
            code: "REBAR-01".to_string(),
            description: name,
            quantity: qto.total_rebar_kg,
            unit,
            material_unit_rate: mat_rate,
            material_total: mat_total,
            labor_unit_rate: lab_rate,
            labor_total: lab_total,
            total_cost: mat_total + lab_total,
        });
    }

    // Calculate totals
    for item in &boq.items {
        boq.subtotal_material += item.material_total;
        boq.subtotal_labor += item.labor_total;
    }

    boq.direct_cost = boq.subtotal_material + boq.subtotal_labor;
    boq.factor_f = custom_factor_f.unwrap_or_else(|| calculate_factor_f(boq.direct_cost));
    boq.grand_total = boq.direct_cost * boq.factor_f;

    boq
}

pub fn export_boq_csv(boq: &BoqSummary) -> String {
    let mut out = String::new();
    out.push_str("Code,Description,Quantity,Unit,Material Rate,Material Total,Labor Rate,Labor Total,Total Cost\n");
    for item in &boq.items {
        out.push_str(&format!(
            "\"{}\",\"{}\",{:.2},\"{}\",{:.2},{:.2},{:.2},{:.2},{:.2}\n",
            item.code,
            item.description,
            item.quantity,
            item.unit,
            item.material_unit_rate,
            item.material_total,
            item.labor_unit_rate,
            item.labor_total,
            item.total_cost
        ));
    }
    out.push_str(&format!(
        "\nDirect Cost Material Subtotal,{:.2}\nDirect Cost Labor Subtotal,{:.2}\nTotal Direct Cost,{:.2}\nFactor F,{:.4}\nGrand Total ({}),{:.2}\n",
        boq.subtotal_material,
        boq.subtotal_labor,
        boq.direct_cost,
        boq.factor_f,
        boq.currency,
        boq.grand_total
    ));
    out
}
