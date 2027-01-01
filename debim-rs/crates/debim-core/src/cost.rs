use crate::qto::QtoSummary;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs::File;
#[cfg(feature = "native")]
use std::io::Read;
#[cfg(feature = "native")]
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PriceItemStandards {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub masterformat: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub uniformat: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unspsc: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PriceItem {
    pub name: String,
    pub unit: String,
    #[serde(default)]
    pub material_cost: f64,
    #[serde(default)]
    pub labor_cost: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub currency: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub standards: Option<PriceItemStandards>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct PriceCatalog {
    #[serde(default = "default_currency")]
    pub currency: String,
    #[serde(default)]
    pub includes: Vec<String>,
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

/// Thai Comptroller General's Department (กรมบัญชีกลาง ว480) Official Building Construction Factor F Table.
/// Direct Cost (THB) -> Factor F (Interest 6.0%, Advance 0%, Retention 0%, VAT 7%).
pub const FACTOR_F_BUILDING_TABLE: &[(f64, f64)] = &[
    (500_000.0, 1.3073),
    (1_000_000.0, 1.3045),
    (2_000_000.0, 1.2982),
    (5_000_000.0, 1.2858),
    (10_000_000.0, 1.2726),
    (15_000_000.0, 1.2584),
    (20_000_000.0, 1.2483),
    (25_000_000.0, 1.2389),
    (30_000_000.0, 1.2298),
    (40_000_000.0, 1.2185),
    (50_000_000.0, 1.2087),
    (60_000_000.0, 1.1996),
    (70_000_000.0, 1.1908),
    (80_000_000.0, 1.1824),
    (90_000_000.0, 1.1743),
    (100_000_000.0, 1.1666),
    (150_000_000.0, 1.1542),
    (200_000_000.0, 1.1432),
    (300_000_000.0, 1.1325),
    (400_000_000.0, 1.1221),
    (500_000_000.0, 1.1120),
];

/// Calculate official CGD ว480 Factor F for building construction using linear interpolation.
pub fn calculate_factor_f(direct_cost: f64) -> f64 {
    if direct_cost <= FACTOR_F_BUILDING_TABLE[0].0 {
        return FACTOR_F_BUILDING_TABLE[0].1;
    }
    if let Some(&(last_c, last_f)) = FACTOR_F_BUILDING_TABLE.last() {
        if direct_cost >= last_c {
            return last_f;
        }
    }
    for win in FACTOR_F_BUILDING_TABLE.windows(2) {
        let (c1, f1) = win[0];
        let (c2, f2) = win[1];
        if direct_cost >= c1 && direct_cost <= c2 {
            let t = (direct_cost - c1) / (c2 - c1);
            return ((f1 + t * (f2 - f1)) * 10_000.0).round() / 10_000.0;
        }
    }
    1.2726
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

// ============================================================================
// Final BOQ Engine (100% parity with Python src/debim/final_boq.py)
// ============================================================================

use crate::ast::{Element, ProjectManifest};
use crate::qto::{resolve_assemblies, ComputedIndirects, FormulasConfig, ResolvedAssembly};
use crate::spatial::ResolvedManifest;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FinalBoqRow {
    pub section: String,
    pub code: String,
    pub description: String,
    pub unit: String,
    pub raw_qty: f64,
    #[serde(default)]
    pub waste_pct: f64,
    #[serde(default)]
    pub mat_rate: f64,
    #[serde(default)]
    pub lab_rate: f64,
    /// "IN_SCOPE" | "OUT_OF_SCOPE"
    pub scope: String,
    #[serde(default)]
    pub notes: String,
    #[serde(default)]
    pub tags: Vec<String>,
}

impl FinalBoqRow {
    pub fn qty(&self) -> f64 {
        if self.scope != "IN_SCOPE" || self.waste_pct <= 0.0 {
            self.raw_qty
        } else {
            self.raw_qty * (1.0 + self.waste_pct / 100.0)
        }
    }

    pub fn mat_total(&self) -> f64 {
        if self.scope == "IN_SCOPE" {
            self.qty() * self.mat_rate
        } else {
            0.0
        }
    }

    pub fn lab_total(&self) -> f64 {
        if self.scope == "IN_SCOPE" {
            self.qty() * self.lab_rate
        } else {
            0.0
        }
    }

    pub fn total(&self) -> f64 {
        self.mat_total() + self.lab_total()
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct FinalBoqMeta {
    pub total_qto_elements: usize,
    pub accounted_elements: usize,
    pub unmatched_tags: Vec<String>,
    pub space_count: usize,
    pub space_area_m2: f64,
    pub excluded_conc_vol: f64,
    pub excluded_fw_area: f64,
    pub excluded_rebar_kg: f64,
    pub roof_purlin_length_m: f64,
    pub roof_rafter_length_m: f64,
    pub needs_review_items: Vec<String>,
    pub unused_declared_materials: Vec<String>,
    pub resolved_assemblies_count: usize,
    pub indirects_mode: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FinalBoqResult {
    pub project_id: String,
    pub project_name: String,
    pub currency: String,
    pub in_scope_rows: Vec<FinalBoqRow>,
    pub out_of_scope_rows: Vec<FinalBoqRow>,
    pub subtotal_material: f64,
    pub subtotal_labor: f64,
    pub direct_cost: f64,
    pub factor_f: f64,
    pub grand_total: f64,
    pub gfa_m2: f64,
    pub indirects: ComputedIndirects,
    pub resolved_assemblies: Vec<ResolvedAssembly>,
    pub meta: FinalBoqMeta,
}

fn parse_steel_linear_mass(section: &str) -> Option<f64> {
    let clean = section.trim().to_uppercase().replace(' ', "");
    match clean.as_str() {
        "H500X300X11X18" => Some(128.0),
        "H500X200X10X16" => Some(89.6),
        "H450X200X9X14" => Some(76.0),
        "H400X200X8X13" => Some(66.0),
        "H350X175X7X11" => Some(49.6),
        "H300X150X6.5X9" => Some(36.7),
        "H250X125X6X9" => Some(29.6),
        "H200X200X8X12" => Some(49.9),
        "H200X100X5.5X8" => Some(21.3),
        "H150X75X5X7" => Some(14.0),
        "H125X60X6X8" => Some(13.2),
        "H100X50X5X7" => Some(9.3),
        "C200X80X7.5X11" => Some(24.6),
        "C200X90X8X13.5" => Some(30.3),
        "C150X75X6.5X10" => Some(18.6),
        "C100X50X5X7.5" => Some(9.36),
        _ => None,
    }
}

fn bar_unit_weight(bar_type: &str) -> f64 {
    let clean = bar_type.trim().to_uppercase();
    match clean.as_str() {
        "RB6" => 0.222,
        "RB9" => 0.499,
        "DB12" => 0.888,
        "DB16" => 1.578,
        "DB20" => 2.466,
        "DB25" => 3.853,
        _ => {
            let digits: String = clean
                .chars()
                .skip_while(|c| !c.is_ascii_digit())
                .take_while(|c| c.is_ascii_digit())
                .collect();
            if let Ok(d) = digits.parse::<f64>() {
                (d * d) / 162.0
            } else {
                0.0
            }
        }
    }
}

fn parse_main_bars(spec: &str, element_length: f64) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    for raw_term in spec.split(|c| c == '+' || c == ',') {
        let term = raw_term.trim();
        if term.is_empty() {
            continue;
        }
        if let Some(dash_pos) = term.find('-') {
            let lhs = term[..dash_pos].trim();
            let rhs = term[dash_pos + 1..].trim();
            let count_str: String = lhs
                .chars()
                .rev()
                .take_while(|c| c.is_ascii_digit())
                .collect::<String>()
                .chars()
                .rev()
                .collect();
            let bar_str: String = rhs
                .chars()
                .take_while(|c| c.is_ascii_alphanumeric())
                .collect();
            if let Ok(cnt) = count_str.parse::<f64>() {
                if !bar_str.is_empty() {
                    let bt = bar_str.to_uppercase();
                    let wt = cnt * element_length * bar_unit_weight(&bt);
                    *out.entry(bt).or_insert(0.0) += wt;
                }
            }
        }
    }
    out
}

fn parse_at_spacing(spec: &str) -> Option<(String, f64)> {
    let at_pos = spec.find('@')?;
    let lhs = spec[..at_pos].trim();
    let rhs = spec[at_pos + 1..].trim();
    let bar_str: String = lhs
        .chars()
        .rev()
        .take_while(|c| c.is_ascii_alphanumeric())
        .collect::<String>()
        .chars()
        .rev()
        .collect();
    let sp_str: String = rhs
        .chars()
        .take_while(|c| c.is_ascii_digit() || *c == '.')
        .collect();
    let spacing = sp_str.parse::<f64>().ok()?;
    if bar_str.is_empty() || spacing <= 0.0 {
        return None;
    }
    Some((bar_str.to_uppercase(), spacing))
}

fn parse_stirrups(spec: &str, element_length: f64, perimeter: f64) -> HashMap<String, f64> {
    let mut out = HashMap::new();
    if let Some((bt, spacing)) = parse_at_spacing(spec) {
        let num = (element_length / spacing) as i64 + 1;
        let wt = num as f64 * perimeter * bar_unit_weight(&bt);
        out.insert(bt, wt);
    }
    out
}

fn parse_footing_mesh(spec: &str, bar_length: f64, dist_length: f64) -> HashMap<String, f64> {
    if let Some((bt, spacing)) = parse_at_spacing(spec) {
        let num = (dist_length / spacing) as i64 + 1;
        let wt = num as f64 * bar_length * bar_unit_weight(&bt);
        let mut out = HashMap::new();
        out.insert(bt, wt);
        return out;
    }
    parse_main_bars(spec, bar_length)
}

fn merge_weights(dst: &mut HashMap<String, f64>, src: HashMap<String, f64>) {
    for (k, v) in src {
        if v > 0.0 {
            *dst.entry(k).or_insert(0.0) += v;
        }
    }
}

fn flatten_manifest_elements<'a>(elements: &'a [Element], out: &mut HashMap<String, &'a Element>) {
    for el in elements {
        if let Some(ref tag) = el.tag {
            out.insert(tag.clone(), el);
        }
        if !el.children.is_empty() {
            flatten_manifest_elements(&el.children, out);
        }
    }
}

fn elem_extra_str<'a>(el: Option<&&'a Element>, key: &str, sub: &str) -> Option<&'a str> {
    el?.extra.get(key)?.get(sub)?.as_str()
}

fn elem_extra_bool(el: Option<&&Element>, key: &str, sub: &str) -> Option<bool> {
    el?.extra.get(key)?.get(sub)?.as_bool()
}

fn elem_extra_f64(el: Option<&&Element>, key: &str, sub: &str) -> Option<f64> {
    el?.extra.get(key)?.get(sub)?.as_f64()
}

fn tag_preview(tags: &[String], limit: usize) -> String {
    if tags.is_empty() {
        return String::new();
    }
    if tags.len() <= limit {
        tags.join(", ")
    } else {
        format!(
            "{} (+{})",
            tags[..limit].join(", "),
            tags.len() - limit
        )
    }
}

fn infer_section(code: &str) -> &'static str {
    let c = code.to_uppercase();
    if c.contains("PILE") || c.contains("LEAN") || c.contains("SAND") {
        return "1. Substructure & Foundation";
    }
    if c.contains("CONC") || c.contains("FORMWORK") || c.contains("REBAR") {
        return "2. Structural Concrete";
    }
    if c.contains("STEEL") || c.contains("SS-304") || c.contains("GATE") {
        return "3. Structural Steel & Metals";
    }
    if c.contains("ROOF") || c.contains("RIDGE") || c.contains("FASCIA") || c.contains("INSUL") {
        return "5. Roofing & Accessories";
    }
    if c.contains("DOOR") || c.contains("WIN") || c.contains("ALUM") || c.contains("MIRROR") || c.contains("LOUVER") {
        return "6. Doors, Windows & Glazing";
    }
    if (c.contains("PIPE")
        || c.contains("MANHOLE")
        || c.contains("SANITARY")
        || c.contains("CHROME")
        || c.contains("SINK")
        || c.contains("BRASS")
        || c.contains("PUMP")
        || c.contains("TANK"))
        && !c.contains("COPPER")
        && !c.contains("CONDUIT")
    {
        return "7. Plumbing, Sanitary & Drainage";
    }
    if c.contains("HVAC") || c.contains("COPPER-REF") {
        return "8. HVAC & Ventilation";
    }
    if c.contains("ELEC") || c.contains("CONDUIT") || c.contains("DOWNLIGHT") || c.contains("WOOD-POLE") {
        return "9. Electrical Systems";
    }
    "4. Architecture & Finishes"
}

fn resolve_special_code<'a>(
    cls: &str,
    mat: &str,
    catalog: &'a PriceCatalog,
    default_ref: Option<&str>,
) -> Option<String> {
    if cls == "IfcDoor" && mat == "STEEL_SS400" && catalog.items.contains_key("MAT-GATE-FRONT") {
        return Some("MAT-GATE-FRONT".to_string());
    }
    if cls == "IfcWindow" && mat == "PLASTIC_PVC" && catalog.items.contains_key("MAT-LOUVER-PVC") {
        return Some("MAT-LOUVER-PVC".to_string());
    }
    if cls == "IfcDistributionChamberElement" && catalog.items.contains_key("MAT-MANHOLE-RC") {
        return Some("MAT-MANHOLE-RC".to_string());
    }
    if cls == "IfcPump" && catalog.items.contains_key("MAT-PUMP-AUTO") {
        return Some("MAT-PUMP-AUTO".to_string());
    }
    if let Some(dref) = default_ref {
        if catalog.items.contains_key(dref) {
            return Some(dref.to_string());
        }
    }
    if catalog.items.contains_key(mat) {
        return Some(mat.to_string());
    }
    None
}

fn compute_roof_metrics(roof: &crate::spatial::ResolvedRoof, el: Option<&&Element>) -> (f64, f64, f64, f64, f64) {
    // Returns (sloped_area, ridge_len, hip_len, eaves_len, insul_area)
    let pitch_rad = roof.pitch_deg.to_radians();
    let cos_p = pitch_rad.cos().max(0.001);
    let tan_p = pitch_rad.tan();

    let (min_x, max_x, min_y, max_y) = if roof.boundary.is_empty() {
        (0.0, 0.0, 0.0, 0.0)
    } else {
        let mut mx0 = f64::INFINITY;
        let mut mx1 = f64::NEG_INFINITY;
        let mut my0 = f64::INFINITY;
        let mut my1 = f64::NEG_INFINITY;
        for p in &roof.boundary {
            mx0 = mx0.min(p[0]);
            mx1 = mx1.max(p[0]);
            my0 = my0.min(p[1]);
            my1 = my1.max(p[1]);
        }
        (mx0, mx1, my0, my1)
    };

    let (oh_l, oh_r, oh_f, oh_b) = if let Some(ref oe) = roof.overhang_edges {
        (oe.left, oe.right, oe.front, oe.rear)
    } else {
        (roof.overhang, roof.overhang, roof.overhang, roof.overhang)
    };

    let w = (max_x - min_x) + oh_l + oh_r;
    let l = (max_y - min_y) + oh_f + oh_b;
    let footprint = if w > 0.0 && l > 0.0 {
        w * l
    } else {
        roof.projected_area
    };
    let sloped_area = footprint / cos_p;
    let eaves_len = 2.0 * (w + l);

    let rtype = roof.roof_type.to_uppercase();
    let (ridge_len, hip_len) = if rtype.contains("HIP") {
        let short_s = w.min(l);
        let long_s = w.max(l);
        let ridge = (long_s - short_s).max(0.0);
        let half = short_s * 0.5;
        let rise = half * tan_p;
        let hip_each = (half * half + half * half + rise * rise).sqrt();
        (ridge, 4.0 * hip_each)
    } else if rtype.contains("GABLE") {
        let orient = roof
            .ridge_orientation
            .as_deref()
            .unwrap_or("X")
            .to_uppercase();
        let ridge = if orient == "Y" { l } else { w };
        (ridge, 0.0)
    } else {
        (0.0, 0.0)
    };

    let has_insul = elem_extra_bool(el, "covering", "insulation").unwrap_or(false);
    let insul_area = if has_insul { sloped_area } else { 0.0 };

    (sloped_area, ridge_len, hip_len, eaves_len, insul_area)
}

fn fmt_num(val: f64, decimals: usize) -> String {
    let neg = val < 0.0;
    let s = format!("{:.*}", decimals, val.abs());
    let mut parts = s.split('.');
    let int_part = parts.next().unwrap_or("0");
    let frac_part = parts.next();

    let mut out = String::new();
    let bytes = int_part.as_bytes();
    let n = bytes.len();
    for (i, &b) in bytes.iter().enumerate() {
        if i > 0 && (n - i) % 3 == 0 {
            out.push(',');
        }
        out.push(b as char);
    }
    if let Some(fp) = frac_part {
        if decimals > 0 {
            out.push('.');
            out.push_str(fp);
        }
    }
    if neg {
        format!("-{}", out)
    } else {
        out
    }
}

fn csv_escape(s: &str) -> String {
    if s.contains(',') || s.contains('"') || s.contains('\n') || s.contains('\r') {
        format!("\"{}\"", s.replace('"', "\"\""))
    } else {
        s.to_string()
    }
}

#[allow(clippy::too_many_arguments)]
fn record_in_scope(
    qty_by_code: &mut HashMap<String, f64>,
    tags_by_code: &mut HashMap<String, Vec<String>>,
    notes_by_code: &mut HashMap<String, BTreeSet<String>>,
    section_by_code: &mut HashMap<String, String>,
    code: String,
    qty: f64,
    tag: &str,
    hint: &str,
    section: &str,
) {
    *qty_by_code.entry(code.clone()).or_insert(0.0) += qty;
    tags_by_code.entry(code.clone()).or_default().push(tag.to_string());
    if !hint.is_empty() {
        notes_by_code.entry(code.clone()).or_default().insert(hint.to_string());
    }
    section_by_code
        .entry(code)
        .or_insert_with(|| section.to_string());
}

fn compute_element_unit_qty(
    unit: &str,
    cls: &str,
    mat: &str,
    tag: &str,
    screed_mats: &BTreeSet<String>,
    thickness: f64,
    concrete_vol: f64,
    formwork_area: f64,
    area_m2: f64,
    length_m: f64,
    steel_wt: f64,
    rebar_wt: f64,
    width: f64,
    height: f64,
    roof_sloped_area: f64,
    is_covering: bool,
    is_earthworks: bool,
    earth_vol: f64,
) -> (f64, &'static str) {
    let u = unit.trim().to_lowercase();

    if cls == "IfcSlab" && screed_mats.contains(mat) {
        let th = if thickness > 0.0 { thickness } else { 0.05 };
        if matches!(u.as_str(), "m2" | "sqm" | "square_meter") {
            let q = if concrete_vol > 0.0 {
                concrete_vol / th
            } else {
                0.0
            };
            return (q, "Screed topping (no structural rebar/formwork)");
        }
        return (concrete_vol, "Screed topping (no structural rebar/formwork)");
    }

    match u.as_str() {
        "m3" | "cubic_meter" => {
            if is_earthworks {
                (earth_vol, "")
            } else {
                (concrete_vol, "")
            }
        }
        "m2" | "sqm" | "square_meter" => {
            if roof_sloped_area > 0.0 {
                return (roof_sloped_area, "");
            }
            if is_covering {
                if area_m2 > 0.0 {
                    return (area_m2, "");
                }
                if concrete_vol > 0.0 {
                    let th = if thickness > 0.0 { thickness } else { 0.012 };
                    return (concrete_vol / th, "");
                }
            }
            if matches!(cls, "IfcDoor" | "IfcWindow") && width > 0.0 && height > 0.0 {
                return (width * height, "");
            }
            if cls == "IfcWall" {
                if tag == "GABLE-BACKING-FRONT" && height <= 0.0 {
                    return (0.5 * 6.0 * 1.60, "Triangular gable backing area");
                }
                if area_m2 > 0.0 {
                    return (area_m2, "");
                }
                if length_m > 0.0 && height > 0.0 {
                    return (length_m * height, "");
                }
            }
            if thickness > 0.0 && concrete_vol > 0.0 {
                return (concrete_vol / thickness, "");
            }
            (formwork_area, "")
        }
        "kg" | "kilogram" => {
            if steel_wt > 0.0 {
                (steel_wt, "")
            } else {
                (rebar_wt, "")
            }
        }
        "m" | "meter" | "linear_meter" => (length_m.max(0.0), ""),
        "set" | "item" | "ea" | "ชุด" | "จุด" | "ตัว" | "ชิ้น" | "ต้น" => (1.0, ""),
        _ => (1.0, ""),
    }
}

pub fn compute_final_boq_rows(
    manifest: &ProjectManifest,
    resolved: &ResolvedManifest,
    catalog: &PriceCatalog,
    formulas: &FormulasConfig,
) -> (Vec<FinalBoqRow>, Vec<FinalBoqRow>, FinalBoqMeta) {
    let mut elem_by_tag: HashMap<String, &Element> = HashMap::new();
    flatten_manifest_elements(&manifest.elements, &mut elem_by_tag);

    let mat_to_ref: HashMap<String, String> = manifest
        .materials
        .iter()
        .map(|m| (m.id.clone(), m.unit_cost_ref.clone().unwrap_or_else(|| m.id.clone())))
        .collect();

    let excl_classes: BTreeSet<String> = formulas.boq.exclude_classes.iter().cloned().collect();
    let excl_mats: BTreeSet<String> = formulas.boq.exclude_materials.iter().cloned().collect();
    let screed_mats: BTreeSet<String> = formulas
        .boq
        .treat_slab_materials_as_screed
        .iter()
        .cloned()
        .collect();
    let out_note = &formulas.boq.out_of_scope_note;

    let mut qty_by_code: HashMap<String, f64> = HashMap::new();
    let mut tags_by_code: HashMap<String, Vec<String>> = HashMap::new();
    let mut notes_by_code: HashMap<String, BTreeSet<String>> = HashMap::new();
    let mut section_by_code: HashMap<String, String> = HashMap::new();

    let mut str_formwork_area = 0.0_f64;
    let mut str_rebar_by_type: HashMap<String, f64> = HashMap::new();

    let mut total_sand_bedding = 0.0_f64;
    let mut total_lean_conc = 0.0_f64;
    let mut total_pile_count = 0usize;
    let mut total_pile_length = 0.0_f64;
    let mut total_pile_chipping = 0usize;
    let mut total_roof_ridge = 0.0_f64;
    let mut total_roof_hip = 0.0_f64;
    let mut total_roof_eaves = 0.0_f64;
    let mut total_roof_insul = 0.0_f64;

    // (code, label, unit) -> (qty, tags)
    let mut out_buckets: BTreeMap<(String, String, String), (f64, Vec<String>)> = BTreeMap::new();
    let mut space_count = 0usize;
    let mut space_area_total = 0.0_f64;
    let mut accounted_tags: BTreeSet<String> = BTreeSet::new();
    let mut unmatched_tags: Vec<String> = Vec::new();
    let mut used_materials: BTreeSet<String> = BTreeSet::new();

    let mut excluded_conc_vol = 0.0_f64;
    let mut excluded_fw_area = 0.0_f64;
    let mut excluded_rebar_kg = 0.0_f64;
    let mut total_qto_elements = 0usize;

    macro_rules! handle_excluded {
        ($cls:expr, $mat:expr, $tag:expr, $conc_vol:expr, $fw_area:expr, $rebar_kg:expr, $road_area:expr, $soil_area:expr) => {{
            let cls: &str = $cls;
            let mat: &str = $mat;
            let tag: &str = $tag;
            let conc_vol: f64 = $conc_vol;
            let fw_area: f64 = $fw_area;
            let rebar_kg: f64 = $rebar_kg;
            let road_area: f64 = $road_area;
            let soil_area: f64 = $soil_area;
            if conc_vol > 0.0 {
                excluded_conc_vol += conc_vol;
            }
            if fw_area > 0.0 {
                excluded_fw_area += fw_area;
            }
            if rebar_kg > 0.0 {
                excluded_rebar_kg += rebar_kg;
            }

            if cls == "IfcRoad" || (cls == "IfcSlab" && mat == "CONCRETE_ROAD") {
                let key = (
                    "EXCL-ROAD".to_string(),
                    "Public Concrete Front Road (IfcRoad + Road Slab)".to_string(),
                    "m2".to_string(),
                );
                let entry = out_buckets.entry(key).or_insert((0.0, Vec::new()));
                entry.0 += road_area;
                entry.1.push(tag.to_string());
            } else if cls == "IfcSoil" || mat == "GROUND_SOIL" {
                let key = (
                    "EXCL-SOIL".to_string(),
                    "Existing Site Ground Plane (IfcSoil)".to_string(),
                    "m2".to_string(),
                );
                let entry = out_buckets.entry(key).or_insert((0.0, Vec::new()));
                entry.0 += soil_area;
                entry.1.push(tag.to_string());
            } else {
                let label = if cls == "IfcFurniture" {
                    match mat {
                        "KITCHEN_COUNTER_MAT" => {
                            "L-Shaped Kitchen Counter & Granite Top (IfcFurniture)".to_string()
                        }
                        "WOOD_FURNITURE" => {
                            "Loose Wood Furniture — Tables/Chairs (IfcFurniture)".to_string()
                        }
                        "UPHOLSTERY_FABRIC" => {
                            "Upholstered Furniture — Sofa/Beds (IfcFurniture)".to_string()
                        }
                        "STAINLESS_SINK" => "Kitchen Appliance / Refrigerator (IfcFurniture)".to_string(),
                        _ => format!("Furniture — {} (IfcFurniture)", mat),
                    }
                } else {
                    format!(
                        "{} — {} (Out of Scope)",
                        cls,
                        if mat.is_empty() { "N/A" } else { mat }
                    )
                };
                let key = (
                    format!(
                        "EXCL-{}-{}",
                        cls.to_uppercase(),
                        if mat.is_empty() { "NA" } else { mat }
                    ),
                    label,
                    "ea".to_string(),
                );
                let entry = out_buckets.entry(key).or_insert((0.0, Vec::new()));
                entry.0 += 1.0;
                entry.1.push(tag.to_string());
            }
            accounted_tags.insert(tag.to_string());
        }};
    }

    // --- 1. Spaces ---
    for sp in &resolved.spaces {
        total_qto_elements += 1;
        space_count += 1;
        space_area_total += sp.area;
        accounted_tags.insert(sp.tag.clone());
    }

    // --- 2. Columns ---
    for col in &resolved.columns {
        total_qto_elements += 1;
        let cls = "IfcColumn";
        let mat = col.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&col.tag);
        let (area, perim) = if col.is_circle {
            let r = col.width * 0.5;
            (std::f64::consts::PI * r * r, 2.0 * std::f64::consts::PI * r)
        } else {
            (col.width * col.depth, 2.0 * (col.width + col.depth))
        };
        let is_steel = mat.to_uppercase().contains("STEEL");
        let vol = area * col.height;
        let fw = if is_steel { 0.0 } else { perim * col.height };
        let steel_wt = if is_steel { vol * 7850.0 } else { 0.0 };
        let mut rebar_map = HashMap::new();
        if !is_steel {
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, col.height));
            }
            if let Some(s_str) = elem_extra_str(el, "reinforcement", "stirrups") {
                merge_weights(&mut rebar_map, parse_stirrups(s_str, col.height, perim));
            }
            if rebar_map.is_empty() {
                rebar_map.insert("DB16_20".to_string(), vol * 135.0);
                rebar_map.insert("RB6_9".to_string(), vol * 25.0);
            }
        }
        let rebar_tot: f64 = rebar_map.values().sum();
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &col.tag, vol, fw, rebar_tot, 0.0, 0.0);
            continue;
        }
        str_formwork_area += fw;
        merge_weights(&mut str_rebar_by_type, rebar_map);

        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &col.tag, &screed_mats, 0.0, vol, fw, area, col.height, steel_wt,
                rebar_tot, col.width, col.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &col.tag, h, infer_section(&code),
            );
            accounted_tags.insert(col.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", col.tag, cls, mat));
        }
    }

    // --- 3. Beams ---
    for beam in &resolved.beams {
        total_qto_elements += 1;
        let cls = "IfcBeam";
        let mat = beam.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&beam.tag);
        let is_steel = mat.to_uppercase().contains("STEEL");
        let vol = beam.width * beam.depth * beam.length;
        let fw = if is_steel {
            0.0
        } else {
            let mut raw_fw = (2.0 * beam.depth + beam.width) * beam.length;
            let beam_face = beam.width * beam.depth;
            let mut deduct = 0.0;
            for col in &resolved.columns {
                let z_min = col.z - 0.1;
                let z_max = col.z + col.height + 0.1;
                if (beam.start[0] - col.x).hypot(beam.start[1] - col.y) < 0.25
                    && beam.start[2] >= z_min
                    && beam.start[2] <= z_max
                {
                    deduct += beam_face;
                }
                if (beam.end[0] - col.x).hypot(beam.end[1] - col.y) < 0.25
                    && beam.end[2] >= z_min
                    && beam.end[2] <= z_max
                {
                    deduct += beam_face;
                }
            }
            raw_fw = (raw_fw - deduct).max(0.0);
            raw_fw
        };
        let steel_wt = if is_steel {
            let sec_mass = el
                .and_then(|e| e.profile.as_ref())
                .and_then(|p| p.section.as_deref())
                .and_then(parse_steel_linear_mass);
            if let Some(m) = sec_mass {
                m * beam.length
            } else {
                vol * 7850.0
            }
        } else {
            0.0
        };
        let perim = 2.0 * (beam.width + beam.depth);
        let mut rebar_map = HashMap::new();
        if !is_steel {
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, beam.length));
            }
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main_top") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, beam.length));
            }
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main_bottom") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, beam.length));
            }
            if let Some(s_str) = elem_extra_str(el, "reinforcement", "stirrups") {
                merge_weights(&mut rebar_map, parse_stirrups(s_str, beam.length, perim));
            }
            if rebar_map.is_empty() {
                rebar_map.insert("DB12_20".to_string(), vol * 110.0);
                rebar_map.insert("RB6_9".to_string(), vol * 20.0);
            }
        }
        let rebar_tot: f64 = rebar_map.values().sum();
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &beam.tag, vol, fw, rebar_tot, 0.0, 0.0);
            continue;
        }
        str_formwork_area += fw;
        merge_weights(&mut str_rebar_by_type, rebar_map);

        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &beam.tag, &screed_mats, 0.0, vol, fw, beam.width * beam.length,
                beam.length, steel_wt, rebar_tot, beam.width, beam.depth, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &beam.tag, h, infer_section(&code),
            );
            accounted_tags.insert(beam.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", beam.tag, cls, mat));
        }
    }

    // --- 4. Walls ---
    for wall in &resolved.walls {
        total_qto_elements += 1;
        let cls = "IfcWall";
        let mat = wall.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let opening_area: f64 = resolved
            .openings
            .iter()
            .filter(|op| op.host_wall.as_deref() == Some(&wall.tag))
            .map(|op| op.area)
            .sum();
        let gross_area = match &wall.top_profile {
            Some(tp) if tp.len() >= 2 && wall.tag != "GABLE-BACKING-FRONT" => tp
                .windows(2)
                .map(|w| 0.5 * (w[0][1] + w[1][1]) * (w[1][0] - w[0][0]).max(0.0))
                .sum(),
            _ => wall.height * wall.length,
        };
        let net_area = (gross_area - opening_area).max(0.0);
        let vol = net_area * wall.thickness;
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &wall.tag, vol, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &wall.tag, &screed_mats, wall.thickness, vol, 2.0 * net_area,
                net_area, wall.length, 0.0, 0.0, wall.thickness, wall.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &wall.tag, h, infer_section(&code),
            );
            accounted_tags.insert(wall.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", wall.tag, cls, mat));
        }
    }

    // --- 5. Slabs ---
    for slab in &resolved.slabs {
        total_qto_elements += 1;
        let cls = "IfcSlab";
        let mat = slab.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&slab.tag);
        let slab_type = el
            .and_then(|e| e.extra.get("slab_type"))
            .and_then(|v| v.as_str())
            .unwrap_or("");
        let vol = slab.area * slab.thickness;
        let fw = if matches!(slab_type, "PRECAST_PLANK" | "GROUND_SLAB") {
            0.0
        } else {
            slab.area
        };
        let mut rebar_map = HashMap::new();
        let has_reinf = el.map(|e| e.extra.contains_key("reinforcement")).unwrap_or(false);
        if has_reinf {
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "mesh") {
                let rm = parse_stirrups(m_str, slab.area, 4.0);
                if !rm.is_empty() {
                    merge_weights(&mut rebar_map, rm);
                } else if m_str.to_lowercase().contains("wire") || m_str.to_lowercase().contains("mesh") {
                    rebar_map.insert("WIRE_MESH".to_string(), slab.area * 1.5);
                }
            }
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main_bottom") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, slab.area.sqrt()));
            }
            if let Some(m_str) = elem_extra_str(el, "reinforcement", "main_top") {
                merge_weights(&mut rebar_map, parse_main_bars(m_str, slab.area.sqrt()));
            }
        } else if slab_type == "GROUND_SLAB" {
            rebar_map.insert("WIRE_MESH".to_string(), slab.area * 3.5);
        } else {
            rebar_map.insert("DB10_12".to_string(), vol * 70.0);
            rebar_map.insert("RB9".to_string(), vol * 20.0);
        }
        let rebar_tot: f64 = rebar_map.values().sum();

        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            let th = if slab.thickness > 0.0 { slab.thickness } else { 0.15 };
            let road_area = if cls == "IfcSlab" && mat == "CONCRETE_ROAD" {
                vol / th
            } else {
                0.0
            };
            handle_excluded!(cls, mat, &slab.tag, vol, fw, rebar_tot, road_area, 0.0);
            continue;
        }

        let is_screed = screed_mats.contains(mat);
        if is_screed {
            excluded_conc_vol += vol;
            excluded_fw_area += fw;
            excluded_rebar_kg += rebar_tot;
        } else {
            str_formwork_area += fw;
            merge_weights(&mut str_rebar_by_type, rebar_map);
            if slab_type == "GROUND_SLAB" {
                total_sand_bedding += slab.area * 0.10;
            }
        }

        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &slab.tag, &screed_mats, slab.thickness, vol, fw, slab.area, 0.0,
                0.0, rebar_tot, 0.0, 0.0, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &slab.tag, h, infer_section(&code),
            );
            accounted_tags.insert(slab.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", slab.tag, cls, mat));
        }
    }

    // --- 6. Stairs ---
    for stair in &resolved.stairs {
        total_qto_elements += 1;
        let cls = "IfcStair";
        let mat = stair.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let landing_vol = stair
            .landing_polygon
            .as_ref()
            .filter(|p| p.len() >= 3)
            .map(|poly| {
                let pts2d: Vec<[f64; 2]> = poly.iter().map(|p| [p[0], p[1]]).collect();
                crate::spatial::calc_shoelace_area(&pts2d) * stair.landing_thickness
            })
            .unwrap_or(0.0);
        let vol = stair.concrete_volume + landing_vol;
        let fw = vol * formulas.stair_formwork_m2_per_m3;
        let mut rebar_map = HashMap::new();
        rebar_map.insert("DB12".to_string(), vol * 85.0);
        rebar_map.insert("RB9".to_string(), vol * 25.0);
        let rebar_tot: f64 = rebar_map.values().sum();
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &stair.tag, vol, fw, rebar_tot, 0.0, 0.0);
            continue;
        }
        str_formwork_area += fw;
        merge_weights(&mut str_rebar_by_type, rebar_map);
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &stair.tag, &screed_mats, 0.0, vol, fw, 0.0, 0.0, 0.0, rebar_tot,
                stair.width, stair.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &stair.tag, h, infer_section(&code),
            );
            accounted_tags.insert(stair.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", stair.tag, cls, mat));
        }
    }

    // --- 7. Footings ---
    for ft in &resolved.footings {
        total_qto_elements += 1;
        let cls = "IfcFooting";
        let mat = ft.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&ft.tag);
        let vol = ft.area * ft.thickness;
        let perim = if ft.boundary.len() >= 3 {
            polygon_perimeter(&ft.boundary)
        } else {
            2.0 * (ft.width + ft.depth)
        };
        let raw_fw = perim * ft.thickness;
        let mut ft_deduct = 0.0;
        for col in &resolved.columns {
            if (col.x - ft.position[0]).hypot(col.y - ft.position[1]) < 0.50
                && (col.z - ft.position[2]).abs() < 0.80
            {
                ft_deduct += col.width * col.depth;
            }
        }
        let fw = (raw_fw - ft_deduct).max(0.0);
        let mut rebar_map = HashMap::new();
        if let Some(mx) = elem_extra_str(el, "reinforcement", "mesh_x") {
            merge_weights(&mut rebar_map, parse_footing_mesh(mx, ft.width, ft.depth));
        }
        if let Some(my) = elem_extra_str(el, "reinforcement", "mesh_y") {
            merge_weights(&mut rebar_map, parse_footing_mesh(my, ft.depth, ft.width));
        }
        if rebar_map.is_empty() {
            rebar_map.insert("DB12_16".to_string(), vol * 95.0);
            rebar_map.insert("RB9".to_string(), vol * 15.0);
        }
        let rebar_tot: f64 = rebar_map.values().sum();

        let pile_cnt = el
            .and_then(|e| e.piles.as_ref())
            .map(|p| p.count)
            .unwrap_or(0);
        let pile_len = el
            .and_then(|e| e.piles.as_ref())
            .map(|p| p.length)
            .unwrap_or(0.0);
        if pile_cnt > 0 || el.map(|e| e.extra.contains_key("substructure")).unwrap_or(false) {
            let (def_lean, def_sand) = if pile_cnt > 0 {
                (0.10, 0.05)
            } else {
                (0.05, 0.10)
            };
            let lean_th = elem_extra_f64(el, "substructure", "lean_thickness").unwrap_or(def_lean);
            let sand_th = elem_extra_f64(el, "substructure", "sand_thickness").unwrap_or(def_sand);
            let do_lean = elem_extra_bool(el, "substructure", "lean_concrete").unwrap_or(true);
            let do_sand = elem_extra_bool(el, "substructure", "sand_bedding").unwrap_or(true);
            if do_lean {
                total_lean_conc += ft.width * ft.depth * lean_th;
            }
            if do_sand {
                total_sand_bedding += ft.width * ft.depth * sand_th;
            }
            if pile_cnt > 0 {
                total_pile_count += pile_cnt;
                total_pile_length += pile_cnt as f64 * pile_len;
                total_pile_chipping += pile_cnt;
            }
        }

        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &ft.tag, vol, fw, rebar_tot, 0.0, 0.0);
            continue;
        }
        str_formwork_area += fw;
        merge_weights(&mut str_rebar_by_type, rebar_map);

        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &ft.tag, &screed_mats, ft.thickness, vol, fw, ft.area, ft.width,
                0.0, rebar_tot, ft.width, ft.depth, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &ft.tag, h, infer_section(&code),
            );
            accounted_tags.insert(ft.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", ft.tag, cls, mat));
        }
    }

    // --- 8. Roofs ---
    for roof in &resolved.roofs {
        total_qto_elements += 1;
        let cls = "IfcRoof";
        let mat = roof.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&roof.tag);
        let (sloped_area, ridge_l, hip_l, eaves_l, insul_a) = compute_roof_metrics(roof, el);
        total_roof_ridge += ridge_l;
        total_roof_hip += hip_l;
        total_roof_eaves += eaves_l;
        total_roof_insul += insul_a;
        let steel_wt = sloped_area * formulas.roof_steel_kg_per_m2;
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &roof.tag, 0.0, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &roof.tag, &screed_mats, 0.0, 0.0, 0.0, sloped_area, 0.0,
                steel_wt, 0.0, 0.0, 0.0, sloped_area, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &roof.tag, h, infer_section(&code),
            );
            accounted_tags.insert(roof.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", roof.tag, cls, mat));
        }
    }

    // --- 9. Coverings ---
    for cov in &resolved.coverings {
        total_qto_elements += 1;
        let cls = "IfcCovering";
        let mat = cov.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let el = elem_by_tag.get(&cov.tag);
        let is_wall_cladding_proxy = el
            .and_then(|e| e.predefined_type.as_deref())
            .map(|s| s.eq_ignore_ascii_case("CLADDING"))
            .unwrap_or(false)
            && cov.boundary.len() < 3;
        if is_wall_cladding_proxy {
            accounted_tags.insert(cov.tag.clone());
            continue;
        }
        let vol = cov.area * cov.thickness;
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &cov.tag, vol, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &cov.tag, &screed_mats, cov.thickness, vol, 0.0, cov.area,
                cov.width, 0.0, 0.0, cov.width, cov.depth, 0.0, true, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &cov.tag, h, infer_section(&code),
            );
            accounted_tags.insert(cov.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", cov.tag, cls, mat));
        }
    }

    // --- 10. Doors & Windows ---
    for op in &resolved.openings {
        total_qto_elements += 1;
        let cls = op.class.as_str();
        let mat = elem_by_tag
            .get(&op.tag)
            .and_then(|e| e.material.as_deref())
            .unwrap_or("");
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &op.tag, 0.0, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &op.tag, &screed_mats, op.thickness, 0.0, 0.0, op.area, op.width,
                0.0, 0.0, op.width, op.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &op.tag, h, infer_section(&code),
            );
            accounted_tags.insert(op.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", op.tag, cls, mat));
        }
    }

    // --- 11. Furniture ---
    for furn in &resolved.furniture {
        total_qto_elements += 1;
        let cls = furn.class.as_str();
        let mat = furn.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &furn.tag, 0.0, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &furn.tag, &screed_mats, 0.0, 0.0, 0.0, furn.width * furn.depth,
                furn.width, 0.0, 0.0, furn.width, furn.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &furn.tag, h, infer_section(&code),
            );
            accounted_tags.insert(furn.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", furn.tag, cls, mat));
        }
    }

    // --- 12. Proxies / MEP Devices / Road / Soil ---
    for px in &resolved.proxies {
        // Skip auto-generated penetration sleeves not explicitly modeled in manifest
        if px.material == "MAT_STEEL_SLEEVE" || !elem_by_tag.contains_key(&px.tag) {
            continue;
        }
        total_qto_elements += 1;
        let cls = elem_by_tag
            .get(&px.tag)
            .map(|e| {
                e.extra
                    .get("ifc_class")
                    .and_then(|v| v.as_str())
                    .unwrap_or(e.class.as_str())
            })
            .unwrap_or(px.class.as_str());
        let is_wall_cladding_proxy = cls == "IfcCovering"
            && elem_by_tag
                .get(&px.tag)
                .and_then(|e| e.predefined_type.as_deref())
                .map(|s| s.eq_ignore_ascii_case("CLADDING"))
                .unwrap_or(false)
            && px.boundary.len() < 3;
        if is_wall_cladding_proxy {
            accounted_tags.insert(px.tag.clone());
            continue;
        }
        let mat = px.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let area = if px.boundary.len() >= 3 {
            crate::spatial::calc_shoelace_area(&px.boundary)
        } else {
            px.width * px.depth
        };
        let vol = area * px.height;
        let is_steel = mat.to_uppercase().contains("STEEL");
        let steel_wt = if is_steel { vol * 7850.0 } else { 0.0 };
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            let soil_area = if cls == "IfcSoil" || mat == "GROUND_SOIL" {
                if px.boundary.len() >= 3 {
                    crate::spatial::calc_shoelace_area(&px.boundary)
                } else {
                    0.0
                }
            } else {
                0.0
            };
            handle_excluded!(cls, mat, &px.tag, 0.0, 0.0, 0.0, 0.0, soil_area);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let len = if cls == "IfcPile" {
                px.height
            } else {
                px.width.max(px.depth).max(px.height)
            };
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &px.tag, &screed_mats, px.thickness, vol, 0.0, area, len,
                steel_wt, 0.0, px.width, px.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &px.tag, h, infer_section(&code),
            );
            accounted_tags.insert(px.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", px.tag, cls, mat));
        }
    }

    // --- 13. Pipes & Cable Carriers ---
    for pipe in &resolved.pipes {
        total_qto_elements += 1;
        let cls = pipe.class.as_str();
        let mat = pipe.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &pipe.tag, 0.0, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &pipe.tag, &screed_mats, 0.0, 0.0, 0.0, 0.0, pipe.length,
                0.0, 0.0, pipe.nominal_diameter, pipe.nominal_diameter, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &pipe.tag, h, infer_section(&code),
            );
            accounted_tags.insert(pipe.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", pipe.tag, cls, mat));
        }
    }

    // --- 14. Railings ---
    for rail in &resolved.railings {
        total_qto_elements += 1;
        let cls = "IfcRailing";
        let mat = rail.material.as_str();
        if !mat.is_empty() {
            used_materials.insert(mat.to_string());
        }
        let seg_len = |a: &[f64; 3], b: &[f64; 3]| -> f64 {
            let dx = b[0] - a[0];
            let dy = b[1] - a[1];
            let dz = b[2] - a[2];
            (dx * dx + dy * dy + dz * dz).sqrt()
        };
        let r_len: f64 = rail.rails.iter().map(|(a, b)| seg_len(a, b)).sum();
        let p_len: f64 = rail.posts.iter().map(|(a, b)| seg_len(a, b)).sum();
        let post_vol: f64 = p_len * 0.04 * 0.04;
        let rail_vol = r_len * 0.04 * 0.05;
        let vol = post_vol + rail_vol;
        let linear_m = r_len + p_len;
        let el = elem_by_tag.get(&rail.tag);
        let steel_wt = if let Some(hp) = el.and_then(|e| e.extra.get("handrail_profile")) {
            let diam = hp
                .get("diameter")
                .and_then(|v| v.as_f64())
                .or_else(|| hp.get("radius").and_then(|v| v.as_f64()).map(|r| r * 2.0));
            if let Some(d) = diam {
                let r = d * 0.5;
                let area = std::f64::consts::PI * r * r;
                // Python resolved.total_length is horizontal path length of rails
                let path_len = if !rail.rails.is_empty() {
                    let top_z = rail
                        .rails
                        .iter()
                        .map(|(a, b)| a[2].max(b[2]))
                        .fold(f64::NEG_INFINITY, f64::max);
                    let top_len: f64 = rail
                        .rails
                        .iter()
                        .filter(|(a, b)| (a[2].max(b[2]) - top_z).abs() < 0.05)
                        .map(|(a, b)| seg_len(a, b))
                        .sum();
                    if top_len > 0.0 { top_len } else { r_len }
                } else {
                    r_len
                };
                area * 7850.0 * path_len
            } else {
                linear_m * 8.50
            }
        } else {
            let path_len = if !rail.rails.is_empty() {
                let top_z = rail
                    .rails
                    .iter()
                    .map(|(a, b)| a[2].max(b[2]))
                    .fold(f64::NEG_INFINITY, f64::max);
                let top_len: f64 = rail
                    .rails
                    .iter()
                    .filter(|(a, b)| (a[2].max(b[2]) - top_z).abs() < 0.05)
                    .map(|(a, b)| seg_len(a, b))
                    .sum();
                if top_len > 0.0 { top_len } else { r_len }
            } else {
                r_len
            };
            path_len * 8.50
        };
        if excl_classes.contains(cls) || excl_mats.contains(mat) {
            handle_excluded!(cls, mat, &rail.tag, 0.0, 0.0, 0.0, 0.0, 0.0);
            continue;
        }
        if let Some(code) = resolve_special_code(cls, mat, catalog, mat_to_ref.get(mat).map(|s| s.as_str())) {
            let unit = &catalog.items[&code].unit;
            let (q, h) = compute_element_unit_qty(
                unit, cls, mat, &rail.tag, &screed_mats, 0.0, vol, 0.0, r_len * rail.height,
                r_len, steel_wt, 0.0, 0.0, rail.height, 0.0, false, false, 0.0,
            );
            record_in_scope(
                &mut qty_by_code, &mut tags_by_code, &mut notes_by_code, &mut section_by_code,
                code.clone(), q, &rail.tag, h, infer_section(&code),
            );
            accounted_tags.insert(rail.tag.clone());
        } else {
            unmatched_tags.push(format!("{} ({}:{})", rail.tag, cls, mat));
        }
    }

    // --- Project-level derived QTO items ---
    macro_rules! add_project_item {
        ($code:expr, $qty:expr, $section:expr, $note:expr $(,)?) => {{
            let code: &str = $code;
            let qty: f64 = $qty;
            let section: &str = $section;
            let note: String = $note;
            if qty > 0.0 && catalog.items.contains_key(code) {
                if !qty_by_code.contains_key(code) || code == "MAT-FORMWORK" {
                    *qty_by_code.entry(code.to_string()).or_insert(0.0) += qty;
                    section_by_code
                        .entry(code.to_string())
                        .or_insert_with(|| section.to_string());
                    if !note.is_empty() {
                        notes_by_code
                            .entry(code.to_string())
                            .or_default()
                            .insert(note);
                    }
                }
            }
        }};
    }

    let s1 = "1. Substructure & Foundation";
    add_project_item!("MAT-SAND-BEDDING", total_sand_bedding, s1, "From foundation QTO".to_string());
    add_project_item!("MAT-LEAN-CONC", total_lean_conc, s1, "From foundation QTO".to_string());
    add_project_item!(
        "MAT-PILE-HEX20",
        total_pile_length,
        s1,
        format!("{} piles", total_pile_count),
    );
    add_project_item!(
        "MAT-PILE-DRIVE",
        total_pile_count as f64,
        s1,
        "Incl. rig mobilization".to_string(),
    );
    add_project_item!(
        "MAT-PILE-CHIP",
        total_pile_chipping as f64,
        s1,
        String::new(),
    );

    let s2 = "2. Structural Concrete";
    if str_formwork_area > 0.0 && catalog.items.contains_key("MAT-FORMWORK") {
        *qty_by_code.entry("MAT-FORMWORK".to_string()).or_insert(0.0) += str_formwork_area;
        section_by_code.insert("MAT-FORMWORK".to_string(), s2.to_string());
        if excluded_fw_area > 0.0 {
            notes_by_code
                .entry("MAT-FORMWORK".to_string())
                .or_default()
                .insert(format!(
                    "Excl. out-of-scope/screed formwork ({:.2} m2)",
                    excluded_fw_area
                ));
        }
    }

    let mut rebar_keys: Vec<String> = str_rebar_by_type.keys().cloned().collect();
    rebar_keys.sort();
    for bt in rebar_keys {
        let wt = str_rebar_by_type[&bt];
        if wt <= 0.0 {
            continue;
        }
        let code = format!("MAT-REBAR-{}", bt);
        if catalog.items.contains_key(&code) {
            *qty_by_code.entry(code.clone()).or_insert(0.0) += wt;
            section_by_code.insert(code.clone(), s2.to_string());
            notes_by_code
                .entry(code)
                .or_default()
                .insert("Building RC structure only".to_string());
        }
    }

    let s5 = "5. Roofing & Accessories";
    add_project_item!(
        "MAT-RIDGE-CAP",
        total_roof_ridge + total_roof_hip,
        s5,
        format!("Ridge {:.2} m + Hip {:.2} m", total_roof_ridge, total_roof_hip),
    );
    add_project_item!("MAT-FASCIA", total_roof_eaves, s5, "Perimeter eaves".to_string());
    add_project_item!(
        "MAT-INSULATION",
        total_roof_insul,
        s5,
        "Under-roof foil insulation".to_string(),
    );

    // Apply waste percentages
    let mut in_scope_rows: Vec<FinalBoqRow> = Vec::new();
    for (code, raw_qty) in qty_by_code {
        if raw_qty <= 0.0 {
            continue;
        }
        let p_item = &catalog.items[&code];
        let sec = section_by_code
            .get(&code)
            .cloned()
            .unwrap_or_else(|| infer_section(&code).to_string());
        let c_up = code.to_uppercase();
        let waste = if c_up.contains("CONC") && !c_up.contains("PILE") && !c_up.contains("LEAN") {
            formulas.concrete_waste_pct
        } else if c_up.contains("FORMWORK") {
            formulas.formwork_waste_pct
        } else if c_up.contains("REBAR") {
            formulas.rebar_waste_pct
        } else {
            0.0
        };

        let mut note_parts: Vec<String> = notes_by_code
            .get(&code)
            .map(|s| s.iter().cloned().collect())
            .unwrap_or_default();
        if waste > 0.0 {
            note_parts.push(format!("Waste +{:.1}% (raw {})", waste, fmt_num(raw_qty, 2)));
        }
        if c_up.contains("TBD") || p_item.name.contains("needs_review") {
            note_parts.push("[needs_review] Provisional estimate".to_string());
        }
        let tags = tags_by_code.remove(&code).unwrap_or_default();
        let tp = tag_preview(&tags, 5);
        if !tp.is_empty() {
            note_parts.push(tp);
        }

        in_scope_rows.push(FinalBoqRow {
            section: sec,
            code,
            description: p_item.name.clone(),
            unit: p_item.unit.clone(),
            raw_qty,
            waste_pct: waste,
            mat_rate: p_item.material_cost,
            lab_rate: p_item.labor_cost,
            scope: "IN_SCOPE".to_string(),
            notes: note_parts.join(" — "),
            tags,
        });
    }
    in_scope_rows.sort_by(|a, b| a.section.cmp(&b.section).then_with(|| a.code.cmp(&b.code)));

    let mut out_of_scope_rows: Vec<FinalBoqRow> = Vec::new();
    for ((ecode, elabel, eunit), (qty, tags)) in out_buckets {
        let notes = format!("{} — {}", out_note, tag_preview(&tags, 5));
        out_of_scope_rows.push(FinalBoqRow {
            section: "Out of Scope".to_string(),
            code: ecode,
            description: elabel,
            unit: eunit,
            raw_qty: qty,
            waste_pct: 0.0,
            mat_rate: 0.0,
            lab_rate: 0.0,
            scope: "OUT_OF_SCOPE".to_string(),
            notes,
            tags,
        });
    }

    let declared_mats: BTreeSet<String> = manifest.materials.iter().map(|m| m.id.clone()).collect();
    let unused_declared_materials: Vec<String> = declared_mats
        .difference(&used_materials)
        .cloned()
        .collect();
    let needs_review_items: Vec<String> = in_scope_rows
        .iter()
        .filter(|r| r.notes.contains("needs_review"))
        .map(|r| r.code.clone())
        .collect();

    let meta = FinalBoqMeta {
        total_qto_elements,
        accounted_elements: accounted_tags.len(),
        unmatched_tags,
        space_count,
        space_area_m2: space_area_total,
        excluded_conc_vol,
        excluded_fw_area,
        excluded_rebar_kg,
        roof_purlin_length_m: 0.0,
        roof_rafter_length_m: 0.0,
        needs_review_items,
        unused_declared_materials,
        resolved_assemblies_count: 0,
        indirects_mode: String::new(),
    };

    (in_scope_rows, out_of_scope_rows, meta)
}

pub fn export_final_boq_csv(
    in_rows: &[FinalBoqRow],
    out_rows: &[FinalBoqRow],
    factor_f: f64,
    indirects: Option<&ComputedIndirects>,
) -> String {
    let subtotal_mat: f64 = in_rows.iter().map(|r| r.mat_total()).sum();
    let subtotal_lab: f64 = in_rows.iter().map(|r| r.lab_total()).sum();
    let direct_cost = subtotal_mat + subtotal_lab;
    let grand_total = indirects
        .map(|i| i.grand_total)
        .unwrap_or(direct_cost * factor_f);

    let mut out = String::from("\u{feff}");
    out.push_str("Section,Code,Description,Unit,Raw Quantity,Waste (%),Final Quantity,Material Rate (THB),Material Total (THB),Labor Rate (THB),Labor Total (THB),Total Cost (THB),Scope,Notes\r\n");

    for r in in_rows {
        let fields = [
            csv_escape(&r.section),
            csv_escape(&r.code),
            csv_escape(&r.description),
            csv_escape(&r.unit),
            format!("{:.2}", r.raw_qty),
            format!("{:.1}", r.waste_pct),
            format!("{:.2}", r.qty()),
            format!("{:.2}", r.mat_rate),
            format!("{:.2}", r.mat_total()),
            format!("{:.2}", r.lab_rate),
            format!("{:.2}", r.lab_total()),
            format!("{:.2}", r.total()),
            csv_escape(&r.scope),
            csv_escape(&r.notes),
        ];
        out.push_str(&fields.join(","));
        out.push_str("\r\n");
    }

    out.push_str("\r\n");
    out.push_str(&format!(
        "SUMMARY,SUBTOTAL,Direct Cost Subtotal,,,,,,{:.2},,{:.2},{:.2},IN_SCOPE,\r\n",
        subtotal_mat, subtotal_lab, direct_cost
    ));

    if let Some(ind) = indirects {
        if ind.mode == "markups" {
            for (label, pct, amt) in &ind.lines {
                out.push_str(&format!(
                    "SUMMARY,MARKUP,{},%,,,{:.2},,,,,{:.2},IN_SCOPE,\r\n",
                    csv_escape(label),
                    pct,
                    amt
                ));
            }
            if ind.tax_pct > 0.0 {
                let tax_desc = format!("{} ({:.2}%)", ind.tax_label, ind.tax_pct);
                out.push_str(&format!(
                    "SUMMARY,TAX,{},%,,,{:.2},,,,,{:.2},IN_SCOPE,\r\n",
                    csv_escape(&tax_desc),
                    ind.tax_pct,
                    ind.tax_amount
                ));
            }
            let gt_label = format!(
                "Grand Total (incl. Markups & {})",
                if ind.tax_label.is_empty() {
                    "Tax"
                } else {
                    &ind.tax_label
                }
            );
            out.push_str(&format!(
                "SUMMARY,GRAND-TOTAL,{},,,,,,,,,{:.2},IN_SCOPE,\r\n",
                csv_escape(&gt_label),
                grand_total
            ));
        } else {
            out.push_str(&format!(
                "SUMMARY,FACTOR-F,Factor F,,,,{:.4},,,,,{:.2},IN_SCOPE,\r\n",
                factor_f,
                grand_total - direct_cost
            ));
            out.push_str(&format!(
                "SUMMARY,GRAND-TOTAL,Grand Total (incl. Factor F),,,,,,,,,{:.2},IN_SCOPE,\r\n",
                grand_total
            ));
        }
    } else {
        out.push_str(&format!(
            "SUMMARY,FACTOR-F,Factor F,,,,{:.4},,,,,{:.2},IN_SCOPE,\r\n",
            factor_f,
            grand_total - direct_cost
        ));
        out.push_str(&format!(
            "SUMMARY,GRAND-TOTAL,Grand Total (incl. Factor F),,,,,,,,,{:.2},IN_SCOPE,\r\n",
            grand_total
        ));
    }

    out.push_str("\r\n");
    for r in out_rows {
        let fields = [
            csv_escape(&r.section),
            csv_escape(&r.code),
            csv_escape(&r.description),
            csv_escape(&r.unit),
            format!("{:.2}", r.raw_qty),
            "0.0".to_string(),
            format!("{:.2}", r.raw_qty),
            "0.00".to_string(),
            "0.00".to_string(),
            "0.00".to_string(),
            "0.00".to_string(),
            "0.00".to_string(),
            csv_escape(&r.scope),
            csv_escape(&r.notes),
        ];
        out.push_str(&fields.join(","));
        out.push_str("\r\n");
    }

    out
}

#[allow(clippy::too_many_arguments)]
pub fn export_final_boq_md(
    manifest: &ProjectManifest,
    in_rows: &[FinalBoqRow],
    out_rows: &[FinalBoqRow],
    meta: &FinalBoqMeta,
    formulas: &FormulasConfig,
    factor_f: f64,
    formulas_name: Option<&str>,
    prices_name: Option<&str>,
    specs_name: Option<&str>,
    currency: &str,
    indirects: Option<&ComputedIndirects>,
) -> String {
    let subtotal_mat: f64 = in_rows.iter().map(|r| r.mat_total()).sum();
    let subtotal_lab: f64 = in_rows.iter().map(|r| r.lab_total()).sum();
    let direct_cost = subtotal_mat + subtotal_lab;
    let grand_total = indirects
        .map(|i| i.grand_total)
        .unwrap_or(direct_cost * factor_f);
    let gfa = meta.space_area_m2;

    let mut by_sec: BTreeMap<&str, [f64; 3]> = BTreeMap::new();
    for r in in_rows {
        let e = by_sec.entry(r.section.as_str()).or_insert([0.0, 0.0, 0.0]);
        e[0] += r.mat_total();
        e[1] += r.lab_total();
        e[2] += r.total();
    }

    let (indirect_label, total_note) = match indirects {
        Some(ind) if ind.mode == "markups" => (
            format!(
                "Markups + {} (effective x{:.4})",
                ind.tax_label, ind.factor_f
            ),
            format!("incl. Markups & {}", ind.tax_label),
        ),
        _ => (
            format!("Factor F {:.4} (`{}`)", factor_f, formulas.boq.factor_f),
            format!("x Factor F {:.4}", factor_f),
        ),
    };

    let mut lines: Vec<String> = vec![
        format!("# Final BOQ — {} (`{}`)", manifest.project.name, manifest.project.id),
        String::new(),
        "## Input Configuration".to_string(),
        String::new(),
        format!("- **Currency:** `{}`", currency),
        format!(
            "- **Formulas:** `{}` *(Concrete waste +{:.1}%, Formwork +{:.1}%, Rebar +{:.1}%)*",
            formulas_name.unwrap_or("default (0% waste, Factor F auto)"),
            formulas.concrete_waste_pct,
            formulas.formwork_waste_pct,
            formulas.rebar_waste_pct
        ),
        format!("- **Prices:** `{}`", prices_name.unwrap_or("default")),
        format!("- **Specs:** `{}`", specs_name.unwrap_or("none")),
        String::new(),
        "## Project Summary".to_string(),
        String::new(),
        format!(
            "- **Gross Space Area (`IfcSpace`, {} zones):** {} m2",
            meta.space_count,
            fmt_num(gfa, 2)
        ),
        format!(
            "- **Direct Cost Subtotal:** {} {} *(Material {} + Labor {})*",
            fmt_num(direct_cost, 2),
            currency,
            fmt_num(subtotal_mat, 2),
            fmt_num(subtotal_lab, 2)
        ),
        format!("- **Indirects / Tax:** {}", indirect_label),
        format!("- **Grand Total:** **{} {}**", fmt_num(grand_total, 2), currency),
    ];

    if gfa > 0.0 {
        lines.push(format!(
            "- **Unit Cost per m2 (Direct Cost):** {} {}/m2",
            fmt_num(direct_cost / gfa, 2),
            currency
        ));
        lines.push(format!(
            "- **Unit Cost per m2 ({}):** **{} {}/m2**",
            total_note,
            fmt_num(grand_total / gfa, 2),
            currency
        ));
    }
    lines.push(format!(
        "- **Model Coverage Audit:** Accounted `{}/{}` elements (unmatched: {})",
        meta.accounted_elements,
        meta.total_qto_elements,
        meta.unmatched_tags.len()
    ));
    lines.push(String::new());

    lines.extend([
        "## Summary by Division".to_string(),
        String::new(),
        format!(
            "| Division | Material ({}) | Labor ({}) | Total ({}) | Share |",
            currency, currency, currency
        ),
        "|---|---:|---:|---:|---:|".to_string(),
    ]);
    for (sec, &[m_tot, l_tot, tot]) in &by_sec {
        let pct = if direct_cost > 0.0 {
            tot / direct_cost * 100.0
        } else {
            0.0
        };
        lines.push(format!(
            "| {} | {} | {} | {} | {:.1}% |",
            sec,
            fmt_num(m_tot, 2),
            fmt_num(l_tot, 2),
            fmt_num(tot, 2),
            pct
        ));
    }
    lines.push(format!(
        "| **Direct Cost Subtotal** | **{}** | **{}** | **{}** | **100.0%** |",
        fmt_num(subtotal_mat, 2),
        fmt_num(subtotal_lab, 2),
        fmt_num(direct_cost, 2)
    ));
    if let Some(ind) = indirects {
        if ind.mode == "markups" {
            for (label, pct, amt) in &ind.lines {
                lines.push(format!(
                    "| {} ({:.2}%) | — | — | {} | — |",
                    label,
                    pct,
                    fmt_num(*amt, 2)
                ));
            }
            if ind.tax_pct > 0.0 {
                lines.push(format!(
                    "| {} ({:.2}%) | — | — | {} | — |",
                    ind.tax_label,
                    ind.tax_pct,
                    fmt_num(ind.tax_amount, 2)
                ));
            }
        }
    }
    lines.push(format!(
        "| **Grand Total ({})** | — | — | **{}** | — |",
        total_note,
        fmt_num(grand_total, 2)
    ));
    lines.push(String::new());

    lines.push("## Itemized Bill of Quantities".to_string());
    lines.push(String::new());
    let mut current_sec = "";
    for r in in_rows {
        if r.section != current_sec {
            current_sec = &r.section;
            lines.extend([
                format!("### {}", current_sec),
                String::new(),
                format!(
                    "| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total ({}) | Notes |",
                    currency
                ),
                "|---|---|---:|---|---:|---:|---:|---:|---:|---|".to_string(),
            ]);
        }
        let safe_notes = r.notes.replace('|', "—");
        lines.push(format!(
            "| `{}` | {} | {} | {} | {} | {} | {} | {} | **{}** | {} |",
            r.code,
            r.description,
            fmt_num(r.qty(), 2),
            r.unit,
            fmt_num(r.mat_rate, 2),
            fmt_num(r.mat_total(), 2),
            fmt_num(r.lab_rate, 2),
            fmt_num(r.lab_total(), 2),
            fmt_num(r.total(), 2),
            safe_notes
        ));
    }
    lines.push(String::new());

    lines.extend([
        "## Out-of-Scope Items (Excluded from Construction Cost Total)".to_string(),
        String::new(),
        "| Code | Description | Quantity | Unit | Notes |".to_string(),
        "|---|---|---:|---|---|".to_string(),
    ]);
    for r in out_rows {
        let safe_notes = r.notes.replace('|', "—");
        lines.push(format!(
            "| `{}` | {} | {} | {} | {} |",
            r.code,
            r.description,
            fmt_num(r.raw_qty, 2),
            r.unit,
            safe_notes
        ));
    }
    lines.extend([
        String::new(),
        "> **Note:** All items listed above are **excluded** from Direct Cost, Factor F, and cost per m2. They are included with quantities solely to verify 100% BIM model coverage with zero dropped elements.".to_string(),
        String::new(),
        "## Technical Notes & Review Checklist (`needs_review`)".to_string(),
        String::new(),
    ]);
    if !meta.needs_review_items.is_empty() {
        let joined: Vec<String> = meta
            .needs_review_items
            .iter()
            .map(|c| format!("`{}`", c))
            .collect();
        lines.push(format!(
            "- **Pending review (`needs_review`):** {}",
            joined.join(", ")
        ));
    }
    if !meta.unused_declared_materials.is_empty() {
        let joined: Vec<String> = meta
            .unused_declared_materials
            .iter()
            .map(|c| format!("`{}`", c))
            .collect();
        lines.push(format!(
            "- **Declared materials with no referencing elements:** {}",
            joined.join(", ")
        ));
    }
    if !meta.unmatched_tags.is_empty() {
        let joined: Vec<String> = meta
            .unmatched_tags
            .iter()
            .take(10)
            .map(|t| format!("`{}`", t))
            .collect();
        lines.push(format!(
            "- **Unmatched elements missing from `prices.yaml` ({}):** {}",
            meta.unmatched_tags.len(),
            joined.join(", ")
        ));
    }
    lines.push(format!(
        "- **Additional roof framing QTO:** Purlin length {} m | Rafter length {} m",
        fmt_num(meta.roof_purlin_length_m, 2),
        fmt_num(meta.roof_rafter_length_m, 2)
    ));
    lines.push(String::new());

    lines.join("\n")
}

pub fn export_unit_rates_md(
    manifest: &ProjectManifest,
    assemblies: &[ResolvedAssembly],
    exchange_rates: &BTreeMap<String, f64>,
    target_currency: &str,
) -> String {
    let mut lines: Vec<String> = vec![
        format!(
            "# Unit Rate Analysis — {} (`{}`)",
            manifest.project.name, manifest.project.id
        ),
        String::new(),
        format!("- **Target Currency:** `{}`", target_currency),
    ];
    let fx_items: Vec<String> = exchange_rates
        .iter()
        .filter(|(k, _)| k.to_uppercase() != target_currency.to_uppercase())
        .map(|(k, v)| format!("1 {} = {} {}", k, fmt_num(*v, 4), target_currency))
        .collect();
    if !fx_items.is_empty() {
        lines.push(format!("- **Exchange Rates:** {}", fx_items.join(", ")));
    }
    lines.extend([String::new(), "---".to_string(), String::new()]);

    for asm in assemblies {
        lines.extend([
            format!("## `{}` — {}", asm.code, asm.description),
            String::new(),
            format!(
                "- **Unit:** `{}` | **Material/Unit:** {} {} | **Labor/Unit:** {} {} | **Total Unit Rate:** **{} {}**",
                asm.unit,
                fmt_num(asm.material_cost, 2),
                asm.target_currency,
                fmt_num(asm.labor_cost, 2),
                asm.target_currency,
                fmt_num(asm.total_unit_cost, 2),
                asm.target_currency
            ),
            String::new(),
            format!(
                "| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate ({}) | Mat Cost | Lab Cost | Notes |",
                asm.target_currency
            ),
            "|---|---|---:|---:|---:|---|---:|---:|---:|---|".to_string(),
        ]);
        for c in &asm.components {
            let fx_note = if (c.fx_rate - 1.0).abs() > 1e-12 {
                format!(
                    "FX {}->{} x{:.2}",
                    c.source_currency, asm.target_currency, c.fx_rate
                )
            } else {
                String::new()
            };
            let mut parts = Vec::new();
            if !fx_note.is_empty() {
                parts.push(fx_note);
            }
            if !c.note.is_empty() {
                parts.push(c.note.clone());
            }
            let note_combined = parts.join(" — ").replace('|', "—");
            lines.push(format!(
                "| `{}` | {} | {:.4} | {:.1}% | {:.4} | {} | {} | {} | {} | {} |",
                c.item_ref,
                c.name,
                c.qty_per_unit,
                c.waste_pct,
                c.effective_qty,
                c.unit,
                fmt_num(c.mat_rate, 2),
                fmt_num(c.mat_cost, 2),
                fmt_num(c.lab_cost, 2),
                note_combined
            ));
        }
        lines.push(String::new());
    }

    lines.join("\n")
}

pub fn generate_final_boq_from_models(
    manifest: &ProjectManifest,
    resolved: &ResolvedManifest,
    catalog: &mut PriceCatalog,
    formulas: &FormulasConfig,
    factor_f_override: Option<f64>,
) -> Result<FinalBoqResult, String> {
    let resolved_assemblies = resolve_assemblies(catalog, formulas)?;
    let (in_rows, out_rows, mut meta) =
        compute_final_boq_rows(manifest, resolved, catalog, formulas);
    meta.resolved_assemblies_count = resolved_assemblies.len();

    let subtotal_mat: f64 = in_rows.iter().map(|r| r.mat_total()).sum();
    let subtotal_lab: f64 = in_rows.iter().map(|r| r.lab_total()).sum();
    let direct_cost = subtotal_mat + subtotal_lab;
    let indirects = formulas
        .boq
        .compute_indirects(direct_cost, calculate_factor_f, factor_f_override);
    let factor_f = indirects.factor_f;
    let grand_total = indirects.grand_total;
    meta.indirects_mode = indirects.mode.clone();

    let currency = if catalog.currency.trim().is_empty() {
        "THB".to_string()
    } else {
        catalog.currency.clone()
    };

    Ok(FinalBoqResult {
        project_id: manifest.project.id.clone(),
        project_name: manifest.project.name.clone(),
        currency,
        in_scope_rows: in_rows,
        out_of_scope_rows: out_rows,
        subtotal_material: subtotal_mat,
        subtotal_labor: subtotal_lab,
        direct_cost,
        factor_f,
        grand_total,
        gfa_m2: meta.space_area_m2,
        indirects,
        resolved_assemblies,
        meta,
    })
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

#[cfg(feature = "native")]
pub fn write_final_boq_outputs(
    out_dir: &Path,
    manifest: &ProjectManifest,
    result: &FinalBoqResult,
    formulas: &FormulasConfig,
    formulas_path: Option<&Path>,
    prices_path: Option<&Path>,
    specs_path: Option<&Path>,
) -> Result<Vec<std::path::PathBuf>, String> {
    std::fs::create_dir_all(out_dir)
        .map_err(|e| format!("Failed to create output directory '{}': {}", out_dir.display(), e))?;

    let mut written = Vec::new();
    let csv_path = out_dir.join("boq_final.csv");
    let csv_content = export_final_boq_csv(
        &result.in_scope_rows,
        &result.out_of_scope_rows,
        result.factor_f,
        Some(&result.indirects),
    );
    std::fs::write(&csv_path, csv_content)
        .map_err(|e| format!("Failed to write '{}': {}", csv_path.display(), e))?;
    written.push(csv_path);

    let md_path = out_dir.join("boq_final.md");
    let md_content = export_final_boq_md(
        manifest,
        &result.in_scope_rows,
        &result.out_of_scope_rows,
        &result.meta,
        formulas,
        result.factor_f,
        formulas_path.and_then(|p| p.file_name()).and_then(|s| s.to_str()),
        prices_path.and_then(|p| p.file_name()).and_then(|s| s.to_str()),
        specs_path.and_then(|p| p.file_name()).and_then(|s| s.to_str()),
        &result.currency,
        Some(&result.indirects),
    );
    std::fs::write(&md_path, md_content)
        .map_err(|e| format!("Failed to write '{}': {}", md_path.display(), e))?;
    written.push(md_path);

    if !result.resolved_assemblies.is_empty() {
        let ur_path = out_dir.join("unit_rates.md");
        let ur_content = export_unit_rates_md(
            manifest,
            &result.resolved_assemblies,
            &formulas.exchange_rates,
            &result.currency,
        );
        std::fs::write(&ur_path, ur_content)
            .map_err(|e| format!("Failed to write '{}': {}", ur_path.display(), e))?;
        written.push(ur_path);
    }

    Ok(written)
}

#[cfg(test)]
mod final_boq_tests {
    use super::*;
    use crate::qto::{AssemblyComponent, AssemblyRecipe, BoqRules, FactorFSpec, MarkupItem};

    #[test]
    fn test_boq_rules_factor_f_auto_and_fixed() {
        let rules_auto = BoqRules {
            factor_f: FactorFSpec::Label("auto".to_string()),
            ..Default::default()
        };
        let ind_auto = rules_auto.compute_indirects(2_000_000.0, calculate_factor_f, None);
        assert_eq!(ind_auto.mode, "factor_f");
        assert!((ind_auto.factor_f - 1.2982).abs() < 1e-6);
        assert!((ind_auto.grand_total - 2_000_000.0 * 1.2982).abs() < 1e-2);

        let rules_fixed = BoqRules {
            factor_f: FactorFSpec::Fixed(1.25),
            ..Default::default()
        };
        let ind_fixed = rules_fixed.compute_indirects(2_000_000.0, calculate_factor_f, None);
        assert_eq!(ind_fixed.mode, "factor_f");
        assert!((ind_fixed.factor_f - 1.25).abs() < 1e-6);
        assert!((ind_fixed.grand_total - 2_500_000.0).abs() < 1e-2);
    }

    #[test]
    fn test_boq_rules_markups_additive_and_compound_with_tax() {
        let rules_add = BoqRules {
            markups: vec![
                MarkupItem { name: "Overhead".to_string(), pct: 10.0, amount: None },
                MarkupItem { name: "Profit".to_string(), pct: 8.0, amount: None },
            ],
            tax_pct: Some(7.0),
            tax_label: "VAT".to_string(),
            compound_markups: false,
            ..Default::default()
        };
        let ind_add = rules_add.compute_indirects(1_000_000.0, calculate_factor_f, None);
        assert_eq!(ind_add.mode, "markups");
        assert!((ind_add.total_indirects - 180_000.0).abs() < 1e-2);
        assert!((ind_add.tax_amount - 1_180_000.0 * 0.07).abs() < 1e-2);
        assert!((ind_add.grand_total - 1_262_600.0).abs() < 1e-2);

        let rules_comp = BoqRules {
            markups: vec![
                MarkupItem { name: "Overhead".to_string(), pct: 10.0, amount: None },
                MarkupItem { name: "Profit".to_string(), pct: 8.0, amount: None },
            ],
            tax_pct: Some(9.0),
            tax_label: "GST".to_string(),
            compound_markups: true,
            ..Default::default()
        };
        let ind_comp = rules_comp.compute_indirects(1_000_000.0, calculate_factor_f, None);
        assert!((ind_comp.total_indirects - 188_000.0).abs() < 1e-2);
        assert_eq!(ind_comp.tax_label, "GST");
        assert!((ind_comp.tax_amount - 1_188_000.0 * 0.09).abs() < 1e-2);
        assert!((ind_comp.grand_total - 1_294_920.0).abs() < 1e-2);
    }

    #[test]
    fn test_boq_rules_fixed_lump_sum_markup() {
        let rules = BoqRules {
            markups: vec![
                MarkupItem { name: "Preliminaries".to_string(), pct: 0.0, amount: Some(50_000.0) },
                MarkupItem { name: "Profit".to_string(), pct: 5.0, amount: None },
            ],
            tax_pct: Some(0.0),
            ..Default::default()
        };
        let ind = rules.compute_indirects(1_000_000.0, calculate_factor_f, None);
        assert!((ind.total_indirects - 100_000.0).abs() < 1e-2);
        assert!((ind.grand_total - 1_100_000.0).abs() < 1e-2);
    }

    #[test]
    fn test_resolve_assemblies_mix_unit_conversion_and_fx_no_double_convert() {
        let mut catalog = PriceCatalog {
            currency: "THB".to_string(),
            includes: Vec::new(),
            items: HashMap::from([
                ("RAW-CEMENT".to_string(), PriceItem { name: "Cement".to_string(), unit: "bag".to_string(), material_cost: 145.0, labor_cost: 0.0, currency: None, standards: None }),
                ("RAW-SAND".to_string(), PriceItem { name: "Sand".to_string(), unit: "m3".to_string(), material_cost: 520.0, labor_cost: 0.0, currency: None, standards: None }),
                ("RAW-BAR".to_string(), PriceItem { name: "DB12 10m bar".to_string(), unit: "bar".to_string(), material_cost: 253.0, labor_cost: 0.0, currency: None, standards: None }),
                ("RAW-AC-USD".to_string(), PriceItem { name: "AC Unit".to_string(), unit: "set".to_string(), material_cost: 335.0, labor_cost: 0.0, currency: Some("USD".to_string()), standards: None }),
                ("MAT-DIRECT".to_string(), PriceItem { name: "Direct item".to_string(), unit: "m2".to_string(), material_cost: 420.0, labor_cost: 220.0, currency: None, standards: None }),
            ]),
        };
        let mut formulas = FormulasConfig::default();
        formulas.exchange_rates.insert("THB".to_string(), 1.0);
        formulas.exchange_rates.insert("USD".to_string(), 34.50);
        formulas.assemblies.insert("MAT-MIX".to_string(), AssemblyRecipe {
            unit: "m2".to_string(),
            description: None,
            material_cost: None,
            labor_cost: Some(95.0),
            components: vec![
                AssemblyComponent { item_ref: "RAW-CEMENT".to_string(), qty_per_unit: 0.48, waste_pct: 5.0, currency: None, note: String::new() },
                AssemblyComponent { item_ref: "RAW-SAND".to_string(), qty_per_unit: 0.06, waste_pct: 10.0, currency: None, note: String::new() },
            ],
        });
        formulas.assemblies.insert("MAT-DB12".to_string(), AssemblyRecipe {
            unit: "kg".to_string(),
            description: None,
            material_cost: None,
            labor_cost: Some(4.5),
            components: vec![
                AssemblyComponent { item_ref: "RAW-BAR".to_string(), qty_per_unit: 1.0 / 8.88, waste_pct: 0.0, currency: None, note: String::new() },
            ],
        });
        formulas.assemblies.insert("MAT-AC".to_string(), AssemblyRecipe {
            unit: "set".to_string(),
            description: None,
            material_cost: None,
            labor_cost: Some(2200.0),
            components: vec![
                AssemblyComponent { item_ref: "RAW-AC-USD".to_string(), qty_per_unit: 1.0, waste_pct: 0.0, currency: Some("USD".to_string()), note: String::new() },
            ],
        });

        let resolved = resolve_assemblies(&mut catalog, &formulas).unwrap();
        assert_eq!(resolved.len(), 3);
        assert!((catalog.items["MAT-MIX"].material_cost - 107.40).abs() < 0.01);
        assert!((catalog.items["MAT-MIX"].labor_cost - 95.0).abs() < 1e-6);
        assert!((catalog.items["MAT-DB12"].material_cost - 253.0 / 8.88).abs() < 0.01);
        assert!((catalog.items["MAT-AC"].material_cost - 335.0 * 34.50).abs() < 0.01);
        assert!((catalog.items["MAT-DIRECT"].material_cost - 420.0).abs() < 1e-6);
    }

    #[test]
    fn test_resolve_assemblies_detects_cycle() {
        let mut catalog = PriceCatalog::default();
        let mut formulas = FormulasConfig::default();
        formulas.assemblies.insert("A".to_string(), AssemblyRecipe {
            unit: "m2".to_string(),
            components: vec![AssemblyComponent { item_ref: "B".to_string(), qty_per_unit: 1.0, waste_pct: 0.0, currency: None, note: String::new() }],
            ..Default::default()
        });
        formulas.assemblies.insert("B".to_string(), AssemblyRecipe {
            unit: "m2".to_string(),
            components: vec![AssemblyComponent { item_ref: "A".to_string(), qty_per_unit: 1.0, waste_pct: 0.0, currency: None, note: String::new() }],
            ..Default::default()
        });
        let err = resolve_assemblies(&mut catalog, &formulas).unwrap_err();
        assert!(err.contains("Circular assembly dependency"));
    }

    #[test]
    fn test_direct_mode_skips_unused_foreign_currency_raw_items() {
        let mut catalog = PriceCatalog {
            currency: "THB".to_string(),
            includes: Vec::new(),
            items: HashMap::from([
                ("RAW-AC-USD".to_string(), PriceItem { name: "Unused USD AC".to_string(), unit: "set".to_string(), material_cost: 335.0, labor_cost: 0.0, currency: Some("USD".to_string()), standards: None }),
                ("MAT-DIRECT".to_string(), PriceItem { name: "Direct item".to_string(), unit: "m2".to_string(), material_cost: 300.0, labor_cost: 0.0, currency: None, standards: None }),
            ]),
        };
        let resolved = resolve_assemblies(&mut catalog, &FormulasConfig::default()).unwrap();
        assert!(resolved.is_empty());
        assert!((catalog.items["MAT-DIRECT"].material_cost - 300.0).abs() < 1e-6);
    }

    #[test]
    fn test_factor_f_linear_interpolation_exact() {
        assert!((calculate_factor_f(2_048_373.14) - 1.2980).abs() < 1e-6);
    }
}


