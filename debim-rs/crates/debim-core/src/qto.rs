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
        rebar_ratio.insert("IfcBeam".to_string(), 130.0);
        rebar_ratio.insert("IfcWall".to_string(), 80.0);
        rebar_ratio.insert("IfcSlab".to_string(), 90.0);
        rebar_ratio.insert("IfcStair".to_string(), 110.0);
        rebar_ratio.insert("IfcFooting".to_string(), 110.0);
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

// ============================================================================
// Final BOQ Formulas, FX Conversion, Composite Assemblies & Flexible Markups
// (100% parity with Python src/debim/formulas.py)
// ============================================================================

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AssemblyComponent {
    #[serde(rename = "ref")]
    pub item_ref: String,
    #[serde(default = "default_one")]
    pub qty_per_unit: f64,
    #[serde(default)]
    pub waste_pct: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub currency: Option<String>,
    #[serde(default)]
    pub note: String,
}

fn default_one() -> f64 {
    1.0
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct AssemblyRecipe {
    pub unit: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub material_cost: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub labor_cost: Option<f64>,
    #[serde(default)]
    pub components: Vec<AssemblyComponent>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MarkupItem {
    pub name: String,
    #[serde(default)]
    pub pct: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub amount: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(untagged)]
pub enum FactorFSpec {
    Fixed(f64),
    Label(String),
}

impl Default for FactorFSpec {
    fn default() -> Self {
        FactorFSpec::Label("auto".to_string())
    }
}

impl std::fmt::Display for FactorFSpec {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            FactorFSpec::Fixed(v) => write!(f, "{}", v),
            FactorFSpec::Label(s) => write!(f, "{}", s),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ComputedIndirects {
    /// "factor_f" | "markups"
    pub mode: String,
    pub factor_f: f64,
    /// (label, pct_or_factor, amount)
    pub lines: Vec<(String, f64, f64)>,
    pub total_indirects: f64,
    pub tax_label: String,
    pub tax_pct: f64,
    pub tax_amount: f64,
    pub grand_total: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct BoqRules {
    pub factor_f: FactorFSpec,
    pub markups: Vec<MarkupItem>,
    pub tax_pct: Option<f64>,
    pub tax_label: String,
    pub compound_markups: bool,
    pub exclude_classes: Vec<String>,
    pub exclude_materials: Vec<String>,
    pub treat_slab_materials_as_screed: Vec<String>,
    pub out_of_scope_note: String,
}

impl Default for BoqRules {
    fn default() -> Self {
        Self {
            factor_f: FactorFSpec::Label("auto".to_string()),
            markups: Vec::new(),
            tax_pct: None,
            tax_label: "VAT".to_string(),
            compound_markups: false,
            exclude_classes: vec![
                "IfcFurniture".to_string(),
                "IfcRoad".to_string(),
                "IfcSoil".to_string(),
            ],
            exclude_materials: vec![
                "CONCRETE_ROAD".to_string(),
                "GROUND_SOIL".to_string(),
            ],
            treat_slab_materials_as_screed: vec!["FLOOR_FINISH".to_string()],
            out_of_scope_note: "Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items)".to_string(),
        }
    }
}

impl BoqRules {
    pub fn resolve_factor_f<F>(&self, direct_cost: f64, calculate_auto_fn: F) -> f64
    where
        F: Fn(f64) -> f64,
    {
        match &self.factor_f {
            FactorFSpec::Fixed(v) => *v,
            FactorFSpec::Label(s) => {
                let val = s.trim().to_lowercase();
                if val.is_empty() || matches!(val.as_str(), "auto" | "v480" | "cg-v480") {
                    calculate_auto_fn(direct_cost)
                } else {
                    val.parse::<f64>().unwrap_or_else(|_| calculate_auto_fn(direct_cost))
                }
            }
        }
    }

    pub fn compute_indirects<F>(
        &self,
        direct_cost: f64,
        calculate_auto_fn: F,
        factor_f_override: Option<f64>,
    ) -> ComputedIndirects
    where
        F: Fn(f64) -> f64,
    {
        let use_markups = factor_f_override.is_none()
            && (!self.markups.is_empty() || self.tax_pct.is_some());
        if use_markups {
            let mut running = direct_cost;
            let mut lines: Vec<(String, f64, f64)> = Vec::new();
            let mut markup_total = 0.0;
            for m in &self.markups {
                let (amt, pct_disp) = if let Some(fixed) = m.amount {
                    let pd = if direct_cost > 0.0 {
                        fixed / direct_cost * 100.0
                    } else {
                        0.0
                    };
                    (fixed, pd)
                } else {
                    let base = if self.compound_markups {
                        running
                    } else {
                        direct_cost
                    };
                    let a = base * (m.pct / 100.0);
                    (a, m.pct)
                };
                markup_total += amt;
                running += amt;
                lines.push((m.name.clone(), pct_disp, amt));
            }
            let subtotal_before_tax = direct_cost + markup_total;
            let tax_pct = self.tax_pct.unwrap_or(0.0);
            let tax_amount = if tax_pct > 0.0 {
                subtotal_before_tax * (tax_pct / 100.0)
            } else {
                0.0
            };
            let grand_total = subtotal_before_tax + tax_amount;
            let eff_factor = if direct_cost > 0.0 {
                grand_total / direct_cost
            } else {
                1.0
            };
            return ComputedIndirects {
                mode: "markups".to_string(),
                factor_f: eff_factor,
                lines,
                total_indirects: markup_total,
                tax_label: self.tax_label.clone(),
                tax_pct,
                tax_amount,
                grand_total,
            };
        }

        let ff = factor_f_override
            .unwrap_or_else(|| self.resolve_factor_f(direct_cost, calculate_auto_fn));
        let grand_total = direct_cost * ff;
        ComputedIndirects {
            mode: "factor_f".to_string(),
            factor_f: ff,
            lines: vec![("Factor F".to_string(), ff, grand_total - direct_cost)],
            total_indirects: grand_total - direct_cost,
            tax_label: String::new(),
            tax_pct: 0.0,
            tax_amount: 0.0,
            grand_total,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct FormulasConfig {
    pub concrete_waste_pct: f64,
    pub formwork_waste_pct: f64,
    pub rebar_waste_pct: f64,
    pub rebar_ratio_kg_per_m3: HashMap<String, f64>,
    pub roof_steel_kg_per_m2: f64,
    pub stair_formwork_m2_per_m3: f64,
    pub wall_masonry: WallMasonryFormulas,
    pub exchange_rates: std::collections::BTreeMap<String, f64>,
    pub assemblies: std::collections::BTreeMap<String, AssemblyRecipe>,
    pub boq: BoqRules,
}

impl Default for FormulasConfig {
    fn default() -> Self {
        Self {
            concrete_waste_pct: 0.0,
            formwork_waste_pct: 0.0,
            rebar_waste_pct: 0.0,
            rebar_ratio_kg_per_m3: HashMap::new(),
            roof_steel_kg_per_m2: 18.0,
            stair_formwork_m2_per_m3: 8.5,
            wall_masonry: WallMasonryFormulas::default(),
            exchange_rates: std::collections::BTreeMap::new(),
            assemblies: std::collections::BTreeMap::new(),
            boq: BoqRules::default(),
        }
    }
}

impl FormulasConfig {
    pub fn concrete_multiplier(&self) -> f64 {
        1.0 + self.concrete_waste_pct.max(0.0) / 100.0
    }
    pub fn formwork_multiplier(&self) -> f64 {
        1.0 + self.formwork_waste_pct.max(0.0) / 100.0
    }
    pub fn rebar_multiplier(&self) -> f64 {
        1.0 + self.rebar_waste_pct.max(0.0) / 100.0
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedComponentLine {
    #[serde(rename = "ref")]
    pub item_ref: String,
    pub name: String,
    pub unit: String,
    pub qty_per_unit: f64,
    pub waste_pct: f64,
    pub effective_qty: f64,
    pub source_currency: String,
    pub fx_rate: f64,
    pub mat_rate: f64,
    pub mat_cost: f64,
    pub lab_rate: f64,
    pub lab_cost: f64,
    #[serde(default)]
    pub note: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedAssembly {
    pub code: String,
    pub description: String,
    pub unit: String,
    pub target_currency: String,
    pub material_cost: f64,
    pub labor_cost: f64,
    pub total_unit_cost: f64,
    pub components: Vec<ResolvedComponentLine>,
}

/// Compute multiplier to convert 1 unit of `source_currency` into `target_currency`.
pub fn get_fx_rate(
    source_currency: &str,
    target_currency: &str,
    exchange_rates: &std::collections::BTreeMap<String, f64>,
) -> Result<f64, String> {
    let tgt = if target_currency.trim().is_empty() {
        "THB".to_string()
    } else {
        target_currency.trim().to_uppercase()
    };
    let src = if source_currency.trim().is_empty() {
        tgt.clone()
    } else {
        source_currency.trim().to_uppercase()
    };
    if src == tgt {
        return Ok(1.0);
    }
    let norm: HashMap<String, f64> = exchange_rates
        .iter()
        .map(|(k, &v)| (k.trim().to_uppercase(), v))
        .collect();
    let src_val = *norm.get(&src).ok_or_else(|| {
        format!(
            "Missing exchange_rates entry for currency '{}' (needed to convert {} -> {}).",
            src, src, tgt
        )
    })?;
    let tgt_val = norm.get(&tgt).copied().unwrap_or(1.0);
    if tgt_val <= 0.0 {
        return Err(format!(
            "Invalid exchange rate for target currency '{}': {}",
            tgt, tgt_val
        ));
    }
    Ok(src_val / tgt_val)
}

/// Convert any foreign-currency PriceItems into `catalog.currency`, then recursively
/// resolve all `formulas.assemblies` into `catalog.items` (with cycle detection).
pub fn resolve_assemblies(
    catalog: &mut crate::cost::PriceCatalog,
    formulas: &FormulasConfig,
) -> Result<Vec<ResolvedAssembly>, String> {
    use std::collections::BTreeSet;

    let target_cur = if catalog.currency.trim().is_empty() {
        "THB".to_string()
    } else {
        catalog.currency.trim().to_uppercase()
    };
    let fx_map = &formulas.exchange_rates;

    // 1. Convert raw PriceItems priced in foreign currency into target_cur.
    //    Skip unused foreign-currency raw items when no FX rate is supplied.
    let referenced_refs: BTreeSet<&str> = formulas
        .assemblies
        .values()
        .flat_map(|r| r.components.iter().map(|c| c.item_ref.as_str()))
        .collect();
    let fx_norm: BTreeSet<String> = fx_map.keys().map(|k| k.trim().to_uppercase()).collect();

    let mut codes: Vec<String> = catalog.items.keys().cloned().collect();
    codes.sort();
    for code in codes {
        let should_convert = if let Some(item) = catalog.items.get(&code) {
            if let Some(ref cur) = item.currency {
                let src_cur = cur.trim().to_uppercase();
                !src_cur.is_empty()
                    && src_cur != target_cur
                    && (fx_norm.contains(&src_cur) || referenced_refs.contains(code.as_str()))
            } else {
                false
            }
        } else {
            false
        };
        if should_convert {
            let src_cur = catalog.items[&code]
                .currency
                .clone()
                .unwrap_or_default()
                .trim()
                .to_uppercase();
            let rate = get_fx_rate(&src_cur, &target_cur, fx_map)?;
            if let Some(item) = catalog.items.get_mut(&code) {
                item.material_cost *= rate;
                item.labor_cost *= rate;
                item.currency = Some(target_cur.clone());
            }
        }
    }

    if formulas.assemblies.is_empty() {
        return Ok(Vec::new());
    }

    fn resolve_one(
        code: &str,
        catalog: &mut crate::cost::PriceCatalog,
        formulas: &FormulasConfig,
        target_cur: &str,
        resolved_map: &mut HashMap<String, ResolvedAssembly>,
        visiting: &mut BTreeSet<String>,
    ) -> Result<ResolvedAssembly, String> {
        if let Some(existing) = resolved_map.get(code) {
            return Ok(existing.clone());
        }
        if visiting.contains(code) {
            return Err(format!(
                "Circular assembly dependency detected involving '{}'.",
                code
            ));
        }
        let recipe = formulas.assemblies.get(code).ok_or_else(|| {
            format!("Unknown assembly recipe '{}'.", code)
        })?;
        visiting.insert(code.to_string());

        let mut comp_lines: Vec<ResolvedComponentLine> = Vec::new();
        let mut mat_sum = 0.0;
        let mut lab_sum = 0.0;

        for comp in &recipe.components {
            let (ref_name, ref_unit, ref_mat, ref_lab, src_cur) =
                if formulas.assemblies.contains_key(&comp.item_ref) {
                    let sub = resolve_one(
                        &comp.item_ref,
                        catalog,
                        formulas,
                        target_cur,
                        resolved_map,
                        visiting,
                    )?;
                    (
                        sub.description,
                        sub.unit,
                        sub.material_cost,
                        sub.labor_cost,
                        sub.target_currency,
                    )
                } else if let Some(it) = catalog.items.get(&comp.item_ref) {
                    let sc = it
                        .currency
                        .as_deref()
                        .unwrap_or(target_cur)
                        .trim()
                        .to_uppercase();
                    let sc = if sc.is_empty() {
                        target_cur.to_string()
                    } else {
                        sc
                    };
                    (it.name.clone(), it.unit.clone(), it.material_cost, it.labor_cost, sc)
                } else {
                    visiting.remove(code);
                    return Err(format!(
                        "Assembly '{}' references unknown price/assembly item '{}'.",
                        code, comp.item_ref
                    ));
                };

            let fx = if src_cur != target_cur {
                get_fx_rate(&src_cur, target_cur, &formulas.exchange_rates)?
            } else {
                1.0
            };
            let eff_qty = comp.qty_per_unit * (1.0 + comp.waste_pct.max(0.0) / 100.0);
            let c_mat_rate = ref_mat * fx;
            let c_lab_rate = ref_lab * fx;
            let c_mat_cost = eff_qty * c_mat_rate;
            let c_lab_cost = eff_qty * c_lab_rate;
            mat_sum += c_mat_cost;
            lab_sum += c_lab_cost;

            comp_lines.push(ResolvedComponentLine {
                item_ref: comp.item_ref.clone(),
                name: ref_name,
                unit: ref_unit,
                qty_per_unit: comp.qty_per_unit,
                waste_pct: comp.waste_pct,
                effective_qty: eff_qty,
                source_currency: src_cur,
                fx_rate: fx,
                mat_rate: c_mat_rate,
                mat_cost: c_mat_cost,
                lab_rate: c_lab_rate,
                lab_cost: c_lab_cost,
                note: comp.note.clone(),
            });
        }

        let final_mat = recipe.material_cost.unwrap_or(mat_sum);
        let final_lab = recipe.labor_cost.unwrap_or(lab_sum);
        let existing_item = catalog.items.get(code).cloned();
        let desc = recipe
            .description
            .clone()
            .or_else(|| existing_item.as_ref().map(|e| e.name.clone()))
            .unwrap_or_else(|| code.to_string());
        let standards = existing_item.and_then(|e| e.standards);

        catalog.items.insert(
            code.to_string(),
            crate::cost::PriceItem {
                name: desc.clone(),
                unit: recipe.unit.clone(),
                material_cost: final_mat,
                labor_cost: final_lab,
                currency: Some(target_cur.to_string()),
                standards,
            },
        );

        let rec = ResolvedAssembly {
            code: code.to_string(),
            description: desc,
            unit: recipe.unit.clone(),
            target_currency: target_cur.to_string(),
            material_cost: final_mat,
            labor_cost: final_lab,
            total_unit_cost: final_mat + final_lab,
            components: comp_lines,
        };
        visiting.remove(code);
        resolved_map.insert(code.to_string(), rec.clone());
        Ok(rec)
    }

    let mut resolved_map: HashMap<String, ResolvedAssembly> = HashMap::new();
    let mut visiting: BTreeSet<String> = BTreeSet::new();
    let mut ordered: Vec<ResolvedAssembly> = Vec::new();
    for code in formulas.assemblies.keys() {
        ordered.push(resolve_one(
            code,
            catalog,
            formulas,
            &target_cur,
            &mut resolved_map,
            &mut visiting,
        )?);
    }
    Ok(ordered)
}

#[cfg(feature = "native")]
pub fn load_formulas<P: AsRef<Path>>(path: Option<P>) -> Result<FormulasConfig, String> {
    let Some(path) = path else {
        return Ok(FormulasConfig::default());
    };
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
    pub net_area_m2: f64,
    #[serde(default)]
    pub net_volume_m3: f64,
    #[serde(default)]
    pub perimeter_m: f64,
    pub concrete_m3: f64,
    pub formwork_m2: f64,
    pub rebar_kg: f64,
    #[serde(default)]
    pub steel_kg: f64,
    #[serde(default)]
    pub glazing_area_m2: f64,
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
    #[serde(default)]
    pub total_steel_kg: f64,
    #[serde(default)]
    pub total_glazing_area_m2: f64,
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

fn classify_material(material_id: &str, categories: &HashMap<String, String>) -> &'static str {
    if let Some(cat) = categories.get(material_id) {
        let c = cat.trim().to_lowercase();
        if !c.is_empty() {
            if c.contains("steel") {
                return "steel";
            }
            if c.contains("alum") || c.contains("metal") {
                return "metal";
            }
            if c.contains("glass") || c.contains("glaz") {
                return "glass";
            }
            if c.contains("water") || c.contains("liquid") {
                return "water";
            }
            if c.contains("timber") || c.contains("wood") {
                return "timber";
            }
            if c.contains("masonry") || c.contains("brick") {
                return "masonry";
            }
            if c.contains("concrete") || c.contains("conc") {
                return "concrete";
            }
        }
    }
    let up = material_id.to_uppercase();
    if up.contains("STEEL") {
        "steel"
    } else if up.contains("ALUM") || up.contains("METAL") {
        "metal"
    } else if up.contains("GLASS") || up.contains("GLAZ") {
        "glass"
    } else if up.contains("WATER") || up.contains("POND") {
        "water"
    } else if up.contains("TIMBER") || up.contains("WOOD") {
        "timber"
    } else if up.contains("BRICK") || up.contains("MASONRY") {
        "masonry"
    } else {
        "concrete"
    }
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

fn emit_railing_qto(
    rail: &crate::spatial::ResolvedRailing,
    fallback_storey: &str,
    summary: &mut QtoSummary,
) {
    let seg_len = |a: &[f64; 3], b: &[f64; 3]| -> f64 {
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        let dz = b[2] - a[2];
        (dx * dx + dy * dy + dz * dz).sqrt()
    };
    let length_m: f64 = rail.rails.iter().map(|(a, b)| seg_len(a, b)).sum();
    let post_vol: f64 = rail.posts.iter().map(|(a, b)| seg_len(a, b) * 0.04 * 0.04).sum();
    let rail_vol: f64 = length_m * 0.04 * 0.05;
    let net_area_m2 = length_m * rail.height;
    let storey = if rail.storey.is_empty() {
        fallback_storey.to_string()
    } else {
        rail.storey.clone()
    };

    summary.items.push(QtoItem {
        tag: rail.tag.clone(),
        class: "IfcRailing".to_string(),
        storey,
        material: rail.material.clone(),
        length_m,
        area_m2: net_area_m2,
        net_area_m2,
        net_volume_m3: post_vol + rail_vol,
        perimeter_m: length_m,
        concrete_m3: 0.0,
        formwork_m2: 0.0,
        rebar_kg: 0.0,
        steel_kg: 0.0,
        glazing_area_m2: 0.0,
    });
}

    // 1. Columns
    for col in &resolved.columns {
        let mat_kind = classify_material(&col.material, &resolved.material_categories);
        let (area, perim) = if col.is_circle {
            let rx = col.width * 0.5;
            let ry = col.depth * 0.5;
            let a = std::f64::consts::PI * rx * ry;
            let p = if (rx - ry).abs() < 1e-9 {
                2.0 * std::f64::consts::PI * rx
            } else {
                std::f64::consts::PI * (3.0 * (rx + ry) - ((3.0 * rx + ry) * (rx + 3.0 * ry)).sqrt())
            };
            (a, p)
        } else {
            (col.width * col.depth, 2.0 * (col.width + col.depth))
        };
        let raw_vol = area * col.height;
        let raw_form = perim * col.height;
        let (vol, form, rebar, steel_kg) = match mat_kind {
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0),
            "glass" | "water" | "timber" => (0.0, 0.0, 0.0, 0.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcColumn", 160.0) * rebar_mult,
                0.0,
            ),
        };

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;

        summary.items.push(QtoItem {
            tag: col.tag.clone(),
            class: "IfcColumn".to_string(),
            storey: col.storey.clone(),
            material: col.material.clone(),
            length_m: col.height,
            area_m2: area,
            net_area_m2: area,
            net_volume_m3: raw_vol,
            perimeter_m: perim,
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: 0.0,
        });
    }

    // 2. Beams
    for beam in &resolved.beams {
        let mat_kind = classify_material(&beam.material, &resolved.material_categories);
        let raw_vol = beam.width * beam.depth * beam.length;
        let raw_form = (2.0 * beam.depth + beam.width) * beam.length;
        let (vol, form, rebar, steel_kg) = match mat_kind {
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0),
            "glass" | "water" | "timber" => (0.0, 0.0, 0.0, 0.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcBeam", 180.0) * rebar_mult,
                0.0,
            ),
        };

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;

        summary.items.push(QtoItem {
            tag: beam.tag.clone(),
            class: "IfcBeam".to_string(),
            storey: beam.storey.clone(),
            material: beam.material.clone(),
            length_m: beam.length,
            area_m2: beam.width * beam.length,
            net_area_m2: beam.width * beam.length,
            net_volume_m3: raw_vol,
            perimeter_m: 2.0 * (beam.width + beam.depth),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: 0.0,
        });
    }

    // 3. Walls (with opening deduction + masonry/plaster/paint derived quantities)
    for wall in &resolved.walls {
        let mat_kind = classify_material(&wall.material, &resolved.material_categories);
        let opening_area: f64 = resolved
            .openings
            .iter()
            .filter(|op| op.host_wall.as_deref() == Some(&wall.tag))
            .map(|op| op.area)
            .sum();

        let gross_area = match &wall.top_profile {
            Some(tp) if tp.len() >= 2 => tp
                .windows(2)
                .map(|w| 0.5 * (w[0][1] + w[1][1]) * (w[1][0] - w[0][0]).max(0.0))
                .sum(),
            _ => wall.height * wall.length,
        };
        let net_area = (gross_area - opening_area).max(0.0);
        let raw_vol = wall.thickness * net_area;
        let raw_form = 2.0 * net_area;

        let (vol, form, rebar, steel_kg, glazing_area) = match mat_kind {
            "glass" => (0.0, 0.0, 0.0, 0.0, net_area),
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0, 0.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0, 0.0),
            "water" | "timber" => (0.0, 0.0, 0.0, 0.0, 0.0),
            "masonry" => (0.0, 0.0, 0.0, 0.0, 0.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcWall", 80.0) * rebar_mult,
                0.0,
                0.0,
            ),
        };

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;
        summary.total_glazing_area_m2 += glazing_area;

        if mat_kind == "concrete" || mat_kind == "masonry" {
            summary.total_wall_net_area_m2 += net_area;
            let plaster_area = net_area * formulas.wall_masonry.plaster_sides;
            summary.total_bricks_pcs += net_area * formulas.wall_masonry.bricks_per_sqm;
            summary.total_mortar_m3 += net_area * formulas.wall_masonry.mortar_m3_per_sqm;
            summary.total_plaster_m2 += plaster_area;
            if formulas.wall_masonry.paint_m2_per_liter > 0.0 {
                summary.total_paint_liters +=
                    (plaster_area * formulas.wall_masonry.paint_coats) / formulas.wall_masonry.paint_m2_per_liter;
            }
        }

        summary.items.push(QtoItem {
            tag: wall.tag.clone(),
            class: "IfcWall".to_string(),
            storey: wall.storey.clone(),
            material: wall.material.clone(),
            length_m: wall.length,
            area_m2: net_area,
            net_area_m2: net_area,
            net_volume_m3: raw_vol,
            perimeter_m: 2.0 * (wall.length + wall.height),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: glazing_area,
        });
    }

    // 3b. Curtain Walls (always glazing / metal, never concrete or masonry)
    for cw in &resolved.curtain_walls {
        let area = cw.length * cw.height;
        let raw_vol = area * cw.thickness;
        summary.total_glazing_area_m2 += area;
        summary.items.push(QtoItem {
            tag: cw.tag.clone(),
            class: "IfcCurtainWall".to_string(),
            storey: cw.storey.clone(),
            material: cw.material.clone(),
            length_m: cw.length,
            area_m2: area,
            net_area_m2: area,
            net_volume_m3: raw_vol,
            perimeter_m: 2.0 * (cw.length + cw.height),
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: area,
        });
    }

    // 4. Slabs
    for slab in &resolved.slabs {
        let mat_kind = classify_material(&slab.material, &resolved.material_categories);
        let raw_vol = slab.area * slab.thickness;
        let raw_form = slab.area;
        let (vol, form, rebar, steel_kg) = match mat_kind {
            "water" | "glass" | "timber" => (0.0, 0.0, 0.0, 0.0),
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcSlab", 100.0) * rebar_mult,
                0.0,
            ),
        };

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;
        if mat_kind != "water" {
            summary.total_slab_area_m2 += slab.area;
        }

        summary.items.push(QtoItem {
            tag: slab.tag.clone(),
            class: "IfcSlab".to_string(),
            storey: slab.storey.clone(),
            material: slab.material.clone(),
            length_m: 0.0,
            area_m2: slab.area,
            net_area_m2: slab.area,
            net_volume_m3: raw_vol,
            perimeter_m: polygon_perimeter(&slab.boundary),
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: 0.0,
        });
    }

    // 5. Stairs
    for stair in &resolved.stairs {
        let mat_kind = classify_material(&stair.material, &resolved.material_categories);
        let raw_vol = stair.concrete_volume;
        let raw_form = raw_vol * formulas.stair_formwork_m2_per_m3;
        let (vol, form, rebar, steel_kg) = match mat_kind {
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0),
            "timber" | "glass" | "water" => (0.0, 0.0, 0.0, 0.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcStair", 120.0) * rebar_mult,
                0.0,
            ),
        };

        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;

        let stair_len: f64 = stair
            .flights
            .iter()
            .map(|fl| {
                let dx = fl.end_point[0] - fl.start_point[0];
                let dy = fl.end_point[1] - fl.start_point[1];
                (dx * dx + dy * dy).sqrt()
            })
            .sum();
        let stair_area: f64 = stair
            .flights
            .iter()
            .map(|fl| {
                let dx = fl.end_point[0] - fl.start_point[0];
                let dy = fl.end_point[1] - fl.start_point[1];
                (dx * dx + dy * dy).sqrt() * fl.width
            })
            .sum();

        summary.items.push(QtoItem {
            tag: stair.tag.clone(),
            class: "IfcStair".to_string(),
            storey: stair.storey.clone(),
            material: stair.material.clone(),
            length_m: stair_len,
            area_m2: 0.0,
            net_area_m2: stair_area,
            net_volume_m3: raw_vol,
            perimeter_m: 0.0,
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: 0.0,
        });
        if let Some(ref stair_rail) = stair.railing {
            emit_railing_qto(stair_rail, &stair.storey, &mut summary);
        }
    }

    // 6. Roofs
    for roof in &resolved.roofs {
        let steel_weight = roof.actual_area * formulas.roof_steel_kg_per_m2 * rebar_mult;
        summary.total_steel_kg += steel_weight;
        summary.total_roof_area_m2 += roof.actual_area;

        summary.items.push(QtoItem {
            tag: roof.tag.clone(),
            class: "IfcRoof".to_string(),
            storey: roof.storey.clone(),
            material: roof.material.clone(),
            length_m: 0.0,
            area_m2: roof.actual_area,
            net_area_m2: roof.actual_area,
            net_volume_m3: 0.0,
            perimeter_m: polygon_perimeter(&roof.boundary),
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: steel_weight,
            glazing_area_m2: 0.0,
        });
    }

    // 7. Spaces (gross floor area)
    for sp in &resolved.spaces {
        summary.total_space_area_m2 += sp.area;
        summary.items.push(QtoItem {
            tag: sp.tag.clone(),
            class: "IfcSpace".to_string(),
            storey: sp.storey.clone(),
            material: String::new(),
            length_m: 0.0,
            area_m2: sp.area,
            net_area_m2: sp.area,
            net_volume_m3: sp.area * sp.height,
            perimeter_m: polygon_perimeter(&sp.boundary),
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: 0.0,
        });
    }

    // 8. Footings
    for ft in &resolved.footings {
        let mat_kind = classify_material(&ft.material, &resolved.material_categories);
        let raw_vol = ft.area * ft.thickness;
        let raw_form = if ft.boundary.len() >= 3 {
            polygon_perimeter(&ft.boundary) * ft.thickness
        } else {
            2.0 * (ft.width + ft.depth) * ft.thickness
        };
        let (vol, form, rebar, steel_kg) = match mat_kind {
            "steel" => (0.0, 0.0, 0.0, raw_vol * 7850.0),
            "metal" => (0.0, 0.0, 0.0, raw_vol * 2700.0),
            "glass" | "water" | "timber" => (0.0, 0.0, 0.0, 0.0),
            _ => (
                raw_vol * conc_mult,
                raw_form * form_mult,
                raw_vol * rebar_ratio("IfcFooting", 100.0) * rebar_mult,
                0.0,
            ),
        };
        summary.total_concrete_m3 += vol;
        summary.total_formwork_m2 += form;
        summary.total_rebar_kg += rebar;
        summary.total_steel_kg += steel_kg;

        summary.items.push(QtoItem {
            tag: ft.tag.clone(),
            class: "IfcFooting".to_string(),
            storey: ft.storey.clone(),
            material: ft.material.clone(),
            length_m: ft.width,
            area_m2: ft.area,
            net_area_m2: ft.area,
            net_volume_m3: raw_vol,
            perimeter_m: if ft.boundary.len() >= 3 {
                polygon_perimeter(&ft.boundary)
            } else {
                2.0 * (ft.width + ft.depth)
            },
            concrete_m3: vol,
            formwork_m2: form,
            rebar_kg: rebar,
            steel_kg,
            glazing_area_m2: 0.0,
        });
    }

    // 9. Coverings
    for cov in &resolved.coverings {
        summary.items.push(QtoItem {
            tag: cov.tag.clone(),
            class: "IfcCovering".to_string(),
            storey: cov.storey.clone(),
            material: cov.material.clone(),
            length_m: cov.width,
            area_m2: cov.area,
            net_area_m2: cov.area,
            net_volume_m3: cov.area * cov.thickness,
            perimeter_m: if cov.boundary.len() >= 3 {
                polygon_perimeter(&cov.boundary)
            } else {
                2.0 * (cov.width + cov.depth)
            },
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: 0.0,
        });
    }

    // 10. Doors & Windows
    for op in &resolved.openings {
        summary.items.push(QtoItem {
            tag: op.tag.clone(),
            class: op.class.clone(),
            storey: op.storey.clone(),
            material: String::new(),
            length_m: op.width,
            area_m2: op.area,
            net_area_m2: op.area,
            net_volume_m3: op.width * op.height * op.thickness,
            perimeter_m: 2.0 * (op.width + op.height),
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: if op.class == "IfcWindow" { op.area } else { 0.0 },
        });
    }

    // 11. Furniture / FurnishingElement
    for furn in &resolved.furniture {
        let area = furn.width * furn.depth;
        summary.items.push(QtoItem {
            tag: furn.tag.clone(),
            class: furn.class.clone(),
            storey: furn.storey.clone(),
            material: furn.material.clone(),
            length_m: furn.width,
            area_m2: area,
            net_area_m2: area,
            net_volume_m3: area * furn.height,
            perimeter_m: 2.0 * (furn.width + furn.depth),
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: 0.0,
        });
    }

    // 12. Geographic / BuildingElementProxy / Generic Elements
    for px in &resolved.proxies {
        let (area, net_vol, length_m, perim) = if !px.parts.is_empty() {
            let mut sum_area = 0.0;
            let mut sum_vol = 0.0;
            let mut max_span = 0.0_f64;
            for &(_, w, d, h) in &px.parts {
                sum_area += w * d;
                sum_vol += w * d * h;
                max_span = max_span.max(w.max(d));
            }
            let len = if px.class == "IfcPile" {
                px.height
            } else {
                max_span
            };
            (sum_area, sum_vol, len, 2.0 * (px.width + px.depth))
        } else if px.boundary.len() >= 3 {
            let a = crate::spatial::calc_shoelace_area(&px.boundary);
            let p = polygon_perimeter(&px.boundary);
            let len = if px.class == "IfcPile" { px.height } else { 0.0 };
            (a, a * px.height, len, p)
        } else {
            let a = px.width * px.depth;
            let p = 2.0 * (px.width + px.depth);
            let len = if px.class == "IfcPile" {
                px.height
            } else {
                px.width.max(px.depth).max(px.height)
            };
            (a, a * px.height, len, p)
        };
        summary.items.push(QtoItem {
            tag: px.tag.clone(),
            class: px.class.clone(),
            storey: px.storey.clone(),
            material: px.material.clone(),
            length_m,
            area_m2: area,
            net_area_m2: area,
            net_volume_m3: net_vol,
            perimeter_m: perim,
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: 0.0,
        });
    }

    // 13. Pipe, Duct & Cable Carrier Segments
    for pipe in &resolved.pipes {
        let is_rect = matches!(pipe.class.as_str(), "IfcDuctSegment" | "IfcCableCarrierSegment");
        let (perim, cross_area) = if is_rect && (pipe.width.is_some() || pipe.height.is_some()) {
            let w = pipe.width.unwrap_or(0.30);
            let h = pipe.height.unwrap_or(if pipe.class == "IfcCableCarrierSegment" { 0.05 } else { 0.20 });
            (2.0 * (w + h), w * h)
        } else {
            let r = pipe.nominal_diameter * 0.5;
            (std::f64::consts::PI * pipe.nominal_diameter, std::f64::consts::PI * r * r)
        };
        summary.items.push(QtoItem {
            tag: pipe.tag.clone(),
            class: pipe.class.clone(),
            storey: pipe.storey.clone(),
            material: pipe.material.clone(),
            length_m: pipe.length,
            area_m2: 0.0,
            net_area_m2: perim * pipe.length,
            net_volume_m3: cross_area * pipe.length,
            perimeter_m: perim,
            concrete_m3: 0.0,
            formwork_m2: 0.0,
            rebar_kg: 0.0,
            steel_kg: 0.0,
            glazing_area_m2: 0.0,
        });
    }

    // 14. Railings
    for rail in &resolved.railings {
        emit_railing_qto(rail, "", &mut summary);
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

    #[test]
    fn test_github_issues_590_591_592_593() {
        let yaml = r#"
project:
  id: P-590-593
  name: "Church on the Water Repro"
spatial_structure:
  storeys:
    - { id: L0, name: Ground, elevation: 0.0, height: 5.6 }
grids:
  axes_x: { A: 0.0, B: 10.0 }
  axes_y: { "1": 0.0, "2": 10.0 }
materials:
  - { id: CONC, name: "Concrete", category: concrete }
  - { id: STEEL, name: "Structural Steel", category: steel }
  - { id: ALUM, name: "Aluminum", category: metal }
  - { id: GLASS, name: "Clear Glass", category: glass }
  - { id: WATER, name: "Pond Water", category: water }
elements:
  - class: IfcCurtainWall
    tag: CW1
    material: GLASS
    frame_material: ALUM
    predefined_type: POST_AND_BEAM
    height: 5.6
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0 }
  - class: IfcStair
    tag: ST1
    material: CONC
    stair_type: SPIRAL
    width: 1.2
    flight_steps: [12]
    placement: { grid: ["A", "1"], storey: L0 }
  - class: IfcFurniture
    tag: BENCH1
    name: "Pew Bench"
    width: 2.0
    depth: 0.5
    height: 0.45
    placement: { position: [5.0, 5.0], storey: L0 }
  - class: IfcColumn
    tag: STEEL_CROSS_VERT
    material: STEEL
    profile: { width: 0.2, depth: 0.2 }
    placement: { grid: ["A", "2"], storey: L0 }
  - class: IfcBeam
    tag: CROSS_CENTER_V
    material: STEEL
    profile: { width: 0.2, depth: 0.2 }
    placement: { from_pos: [5.0, 0.0], to_pos: [5.0, 10.0], storey: L0 }
  - class: IfcBeam
    tag: CROSS_CENTER_H
    material: STEEL
    profile: { width: 0.2, depth: 0.2 }
    placement: { from_pos: [0.0, 5.0], to_pos: [10.0, 5.0], storey: L0 }
  - class: IfcWall
    tag: CW_CUBE_1
    material: GLASS
    thickness: 0.05
    height: 4.0
    placement: { from_grid: ["A", "1"], to_grid: ["A", "2"], storey: L0 }
  - class: IfcSlab
    tag: POND_WATER_1
    material: WATER
    thickness: 0.2
    placement:
      boundary: [[1.0, 1.0], [9.0, 1.0], [9.0, 9.0], [1.0, 9.0]]
      storey: L0
      offset_z: -0.2
  - class: IfcGeographicElement
    tag: POND_SITE
    material: WATER
    thickness: 0.2
    placement:
      boundary: [[1.0, 1.0], [9.0, 1.0], [9.0, 9.0], [1.0, 9.0]]
      storey: L0
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();

        // #590: IfcCurtainWall & #593: numeric slab boundary + IfcGeographicElement pass validation
        let diag = crate::diagnostics::validate_manifest_with_options(&manifest, true);
        assert!(diag.valid, "Expected valid manifest, got: {:?}", diag.diagnostics);

        let resolved = resolve_manifest(&manifest);
        assert_eq!(resolved.curtain_walls.len(), 1);
        assert_eq!(resolved.stairs.len(), 1);
        assert_eq!(resolved.furniture.len(), 1);
        assert_eq!(resolved.proxies.len(), 1);

        // #590 & #591 & #593: IFC4 STEP output contains IFCCURTAINWALL, IFCSTAIR, IFCFURNITURE, IFCGEOGRAPHICELEMENT
        let ifc = crate::step_writer::compile_to_native_ifc4(&resolved);
        assert!(ifc.contains("IFCCURTAINWALL("), "Missing IFCCURTAINWALL");
        assert!(ifc.contains("IFCSTAIR("), "Missing IFCSTAIR");
        assert!(ifc.contains("IFCFURNITURE("), "Missing IFCFURNITURE");
        assert!(ifc.contains("IFCGEOGRAPHICELEMENT("), "Missing IFCGEOGRAPHICELEMENT");

        // #592: STEEL, GLASS, WATER must not inflate Concrete / Rebar / Bricks / Slab Area
        let qto = calculate_qto(&resolved);
        assert_eq!(qto.total_bricks_pcs, 0.0);
        assert_eq!(qto.total_slab_area_m2, 0.0);
        assert!(qto.total_steel_kg > 0.0);
        assert!(qto.total_glazing_area_m2 > 0.0);
        // Only the concrete stair contributes to total_concrete_m3
        assert!((qto.total_concrete_m3 - resolved.stairs[0].concrete_volume).abs() < 1e-6);

        // #593: Perpendicular crossing beams should not trigger GEOMETRY_AABB_CLASH
        let audit = crate::compliance::run_full_audit(&resolved);
        assert!(
            !audit.issues.iter().any(|i| i.rule_id == "GEOMETRY_AABB_CLASH"),
            "Unexpected clash warning: {:?}",
            audit.issues
        );
    }

    #[test]
    fn test_base_quantities_all_classes_and_materials() {
        let yaml = r#"
project:
  name: "Base Quantities Test"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: BRICK, name: "Clay Brick", category: masonry }
  - { id: STEEL, name: "Structural Steel", category: steel }
elements:
  - class: IfcColumn
    tag: COL_STEEL
    material: STEEL
    profile: { width: 0.30, depth: 0.30 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcWall
    tag: WALL_BRICK
    material: BRICK
    thickness: 0.20
    height: 3.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
  - class: IfcDoor
    tag: D1
    host_wall: WALL_BRICK
    width: 1.0
    height: 2.0
    placement: { offset_distance: 1.0, storey: L1 }
  - class: IfcWindow
    tag: WIN1
    host_wall: WALL_BRICK
    width: 1.5
    height: 1.0
    sill_height: 1.0
    placement: { offset_distance: 3.0, storey: L1 }
  - class: IfcSpace
    tag: SP1
    name: "Living Room"
    height: 3.0
    placement:
      boundary_points: [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0], [0.0, 4.0]]
      storey: L1
  - class: IfcCustomElement
    tag: CUST1
    dimensions: { width: 2.0, depth: 1.5, height: 0.5 }
    placement: { position: [2.5, 2.0], storey: L1 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
        let resolved = resolve_manifest(&manifest);
        let qto = calculate_qto(&resolved);

        let by_tag: HashMap<&str, &QtoItem> =
            qto.items.iter().map(|i| (i.tag.as_str(), i)).collect();

        // Steel column: concrete_m3 == 0, net_volume_m3 = 0.3 * 0.3 * 3.0 = 0.27
        let col = by_tag["COL_STEEL"];
        assert_eq!(col.concrete_m3, 0.0);
        assert!((col.net_volume_m3 - 0.27).abs() < 1e-6);
        assert!((col.net_area_m2 - 0.09).abs() < 1e-6);
        assert!((col.length_m - 3.0).abs() < 1e-6);

        // Brick wall: length=5, height=3 -> gross=15, openings=1*2 + 1.5*1 = 3.5 -> net_area=11.5, net_vol=2.3
        let wall = by_tag["WALL_BRICK"];
        assert_eq!(wall.concrete_m3, 0.0);
        assert!((wall.length_m - 5.0).abs() < 1e-6);
        assert!((wall.net_area_m2 - 11.5).abs() < 1e-6);
        assert!((wall.net_volume_m3 - 2.3).abs() < 1e-6);

        // Door & Window
        let door = by_tag["D1"];
        assert_eq!(door.concrete_m3, 0.0);
        assert!((door.length_m - 1.0).abs() < 1e-6);
        assert!((door.net_area_m2 - 2.0).abs() < 1e-6);
        assert!(door.net_volume_m3 > 0.0);

        let win = by_tag["WIN1"];
        assert_eq!(win.concrete_m3, 0.0);
        assert!((win.length_m - 1.5).abs() < 1e-6);
        assert!((win.net_area_m2 - 1.5).abs() < 1e-6);
        assert!(win.net_volume_m3 > 0.0);

        // Space: 5 * 4 = 20 m2, height 3m -> 60 m3
        let sp = by_tag["SP1"];
        assert_eq!(sp.concrete_m3, 0.0);
        assert_eq!(sp.length_m, 0.0);
        assert!((sp.net_area_m2 - 20.0).abs() < 1e-6);
        assert!((sp.net_volume_m3 - 60.0).abs() < 1e-6);

        // Custom element: 2.0 * 1.5 * 0.5 = 1.5 m3, area = 3.0 m2, length = 2.0 m
        let cust = by_tag["CUST1"];
        assert_eq!(cust.concrete_m3, 0.0);
        assert!((cust.length_m - 2.0).abs() < 1e-6);
        assert!((cust.net_area_m2 - 3.0).abs() < 1e-6);
        assert!((cust.net_volume_m3 - 1.5).abs() < 1e-6);

        // Verify JSON serialization includes the new fields
        let json = serde_json::to_string(&qto).unwrap();
        assert!(json.contains("\"net_volume_m3\""));
        assert!(json.contains("\"net_area_m2\""));
    }

    #[test]
    fn test_railing_and_roof_children_qto() {
        let yaml = r#"
project:
  name: "Railing and Roof Children QTO"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: STEEL, name: "Steel", category: steel }
  - { id: ROOF_METAL, name: "Metal Sheet", category: steel }
elements:
  - class: IfcRailing
    tag: RL_1
    material: STEEL
    height: 1.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
  - class: IfcRoof
    tag: ROOF_1
    material: ROOF_METAL
    pitch_deg: 0.0
    placement:
      boundary: [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]]
      storey: L1
    children:
      - class: IfcWindow
        tag: SKYLIGHT_1
        width: 1.2
        height: 1.0
  - class: IfcCableCarrierSegment
    tag: CT_1
    material: STEEL
    width: 0.30
    height: 0.05
    placement: { from_grid: ["1", "B"], to_grid: ["2", "B"], storey: L1 }
"#;
        let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
        let resolved = resolve_manifest(&manifest);
        let qto = calculate_qto(&resolved);

        let by_tag: HashMap<&str, &QtoItem> =
            qto.items.iter().map(|i| (i.tag.as_str(), i)).collect();

        let rl = by_tag["RL_1"];
        assert_eq!(rl.class, "IfcRailing");
        assert_eq!(rl.storey, "L1");
        assert!((rl.length_m - 5.0).abs() < 1e-6);
        assert!((rl.net_area_m2 - 5.0).abs() < 1e-6);
        assert!(rl.net_volume_m3 > 0.0);

        let sky = by_tag["SKYLIGHT_1"];
        assert_eq!(sky.class, "IfcWindow");
        assert_eq!(sky.storey, "L1");
        assert!((sky.net_area_m2 - 1.2).abs() < 1e-6);

        let ct = by_tag["CT_1"];
        assert_eq!(ct.class, "IfcCableCarrierSegment");
        assert!((ct.length_m - 5.0).abs() < 1e-6);
        assert!((ct.net_volume_m3 - 5.0 * 0.30 * 0.05).abs() < 1e-6);
    }
}
