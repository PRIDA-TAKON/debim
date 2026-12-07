use crate::ir::{to_intermediate_representation, IntermediateRepresentation};
use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs;
#[cfg(feature = "native")]
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct LoadFactors {
    pub dead: f64,
    pub live: f64,
}
impl Default for LoadFactors {
    fn default() -> Self {
        Self { dead: 1.4, live: 1.7 }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct UnitWeights {
    pub concrete: f64,
    pub masonry: f64,
    pub steel: f64,
}
impl Default for UnitWeights {
    fn default() -> Self {
        Self { concrete: 24.0, masonry: 18.0, steel: 78.5 }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct SurfaceLoads {
    pub superimposed_dead: f64,
    pub default_live: f64,
    pub roof_live: f64,
    pub space_live_overrides: HashMap<String, f64>,
}
impl Default for SurfaceLoads {
    fn default() -> Self {
        Self {
            superimposed_dead: 1.5,
            default_live: 2.0,
            roof_live: 0.5,
            space_live_overrides: HashMap::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct MaterialStrengths {
    pub fc_prime: f64,
    pub fy: f64,
}
impl Default for MaterialStrengths {
    fn default() -> Self {
        Self { fc_prime: 24.0, fy: 400.0 }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct StructuralLimits {
    pub max_beam_span_to_depth_ratio: f64,
    pub min_column_capacity_ratio: f64,
    pub column_axial_phi: f64,
}
impl Default for StructuralLimits {
    fn default() -> Self {
        Self {
            max_beam_span_to_depth_ratio: 16.0,
            min_column_capacity_ratio: 1.0,
            column_axial_phi: 0.65,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DemandTier {
    pub up_to_va: f64,
    pub factor: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct CalcConfig {
    pub standard: String,
    pub discipline: String,
    // Structural fields
    pub load_factors: LoadFactors,
    pub unit_weights_kn_per_m3: UnitWeights,
    pub surface_loads_kn_per_m2: SurfaceLoads,
    pub material_strengths_mpa: MaterialStrengths,
    pub limits: StructuralLimits,
    // Electrical fields
    pub voltage_v: f64,
    pub phase: u8,
    pub power_factor: f64,
    pub safety_margin: f64,
    pub va_per_sqm: HashMap<String, f64>,
    pub demand_factors: Vec<DemandTier>,
    pub standard_breaker_amps: Vec<f64>,
    pub standard_transformer_kva: Vec<f64>,
}

impl Default for CalcConfig {
    fn default() -> Self {
        let mut va_map = HashMap::new();
        va_map.insert("default".to_string(), 35.0);
        Self {
            standard: "EIT / ACI-318".to_string(),
            discipline: "structural".to_string(),
            load_factors: LoadFactors::default(),
            unit_weights_kn_per_m3: UnitWeights::default(),
            surface_loads_kn_per_m2: SurfaceLoads::default(),
            material_strengths_mpa: MaterialStrengths::default(),
            limits: StructuralLimits::default(),
            voltage_v: 230.0,
            phase: 3,
            power_factor: 0.85,
            safety_margin: 1.25,
            va_per_sqm: va_map,
            demand_factors: vec![
                DemandTier { up_to_va: 3000.0, factor: 1.0 },
                DemandTier { up_to_va: 120000.0, factor: 0.35 },
                DemandTier { up_to_va: 1e9, factor: 0.25 },
            ],
            standard_breaker_amps: vec![16.0, 20.0, 32.0, 40.0, 50.0, 63.0, 100.0, 125.0, 160.0, 200.0, 250.0, 400.0, 630.0],
            standard_transformer_kva: vec![50.0, 100.0, 160.0, 250.0, 315.0, 400.0, 500.0, 630.0, 800.0, 1000.0],
        }
    }
}

#[cfg(feature = "native")]
pub fn load_calc_config<P: AsRef<Path>>(path: P) -> Result<CalcConfig, String> {
    let path = path.as_ref();
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read calc config '{}': {}", path.display(), e))?;
    if path.extension().and_then(|s| s.to_str()) == Some("json") {
        serde_json::from_str(&content)
            .map_err(|e| format!("Invalid JSON in calc config '{}': {}", path.display(), e))
    } else {
        serde_yaml::from_str(&content)
            .map_err(|e| format!("Invalid YAML in calc config '{}': {}", path.display(), e))
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CalcCheckItem {
    pub element: String,
    pub metric: String,
    pub actual: f64,
    pub limit: f64,
    pub unit: String,
    pub status: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct CalcReport {
    #[serde(default = "crate::default_json_schema_version")]
    pub schema_version: String,
    pub project_name: String,
    pub discipline: String,
    pub standard: String,
    pub passed: bool,
    pub summary: HashMap<String, f64>,
    pub checks: Vec<CalcCheckItem>,
    pub notes: Vec<String>,
}

pub fn run_calc_over_ir(ir: &IntermediateRepresentation, cfg: &CalcConfig) -> CalcReport {
    match cfg.discipline.to_ascii_lowercase().as_str() {
        "electrical" | "elec" => run_electrical_calc(ir, cfg),
        _ => run_structural_calc(ir, cfg),
    }
}

pub fn run_calc(resolved: &ResolvedManifest, cfg: &CalcConfig) -> CalcReport {
    let ir = to_intermediate_representation(resolved);
    run_calc_over_ir(&ir, cfg)
}

fn run_structural_calc(ir: &IntermediateRepresentation, cfg: &CalcConfig) -> CalcReport {
    let mut summary = HashMap::new();
    let mut checks = Vec::new();
    let mut notes = Vec::new();

    let dead_concrete_kn = ir.qto.total_concrete_m3 * cfg.unit_weights_kn_per_m3.concrete;
    let sdl_kn = ir.qto.total_slab_area_m2 * cfg.surface_loads_kn_per_m2.superimposed_dead;
    let total_dead_kn = dead_concrete_kn + sdl_kn;

    let mut total_live_kn = 0.0;
    if !ir.resolved.spaces.is_empty() {
        for sp in &ir.resolved.spaces {
            let mut rate = cfg.surface_loads_kn_per_m2.default_live;
            let sp_lower = sp.name.to_ascii_lowercase();
            for (k, &v) in &cfg.surface_loads_kn_per_m2.space_live_overrides {
                if sp_lower.contains(&k.to_ascii_lowercase()) {
                    rate = v;
                    break;
                }
            }
            total_live_kn += sp.area * rate;
        }
    } else {
        total_live_kn = ir.qto.total_slab_area_m2 * cfg.surface_loads_kn_per_m2.default_live;
    }
    total_live_kn += ir.qto.total_roof_area_m2 * cfg.surface_loads_kn_per_m2.roof_live;

    let ultimate_load_kn =
        cfg.load_factors.dead * total_dead_kn + cfg.load_factors.live * total_live_kn;

    summary.insert("total_dead_load_kn".into(), (total_dead_kn * 100.0).round() / 100.0);
    summary.insert("total_live_load_kn".into(), (total_live_kn * 100.0).round() / 100.0);
    summary.insert("ultimate_gravity_load_kn".into(), (ultimate_load_kn * 100.0).round() / 100.0);

    // Beam span-to-depth checks
    for b in &ir.resolved.beams {
        if b.depth > 1e-6 {
            let ratio = b.length / b.depth;
            let ok = ratio <= cfg.limits.max_beam_span_to_depth_ratio;
            checks.push(CalcCheckItem {
                element: b.tag.clone(),
                metric: "Beam L/d ratio".to_string(),
                actual: (ratio * 100.0).round() / 100.0,
                limit: cfg.limits.max_beam_span_to_depth_ratio,
                unit: "L/d".to_string(),
                status: if ok { "PASS".to_string() } else { "FAIL".to_string() },
            });
        }
    }

    // Column axial load capacity check (tributary average on lowest storey columns)
    let base_cols: Vec<_> = ir
        .resolved
        .columns
        .iter()
        .filter(|c| c.z <= 0.1)
        .collect();
    let col_count = base_cols.len().max(1) as f64;
    let pu_per_col = ultimate_load_kn / col_count;

    for col in &base_cols {
        // Ag in mm^2 = (w * 1000) * (d * 1000); fc' in MPa (N/mm^2) -> kN = N / 1000
        let ag_mm2 = (col.width * 1000.0) * (col.depth * 1000.0);
        let phi_pn_kn = cfg.limits.column_axial_phi * 0.80 * 0.85 * cfg.material_strengths_mpa.fc_prime * ag_mm2 / 1000.0;
        let util = if phi_pn_kn > 1e-6 { pu_per_col / phi_pn_kn } else { 999.0 };
        let ok = util <= 1.0 / cfg.limits.min_column_capacity_ratio.max(1e-6);
        checks.push(CalcCheckItem {
            element: col.tag.clone(),
            metric: format!("Column axial DCR (Pu={:.1}kN / phiPn={:.1}kN)", pu_per_col, phi_pn_kn),
            actual: (util * 1000.0).round() / 1000.0,
            limit: 1.0,
            unit: "DCR".to_string(),
            status: if ok { "PASS".to_string() } else { "FAIL".to_string() },
        });
    }

    notes.push(format!(
        "Load combination: {:.2}DL + {:.2}LL ({})",
        cfg.load_factors.dead, cfg.load_factors.live, cfg.standard
    ));

    let passed = checks.iter().all(|c| c.status == "PASS");
    CalcReport {
        schema_version: crate::default_json_schema_version(),
        project_name: ir.project_name.clone(),
        discipline: "structural".to_string(),
        standard: cfg.standard.clone(),
        passed,
        summary,
        checks,
        notes,
    }
}

fn run_electrical_calc(ir: &IntermediateRepresentation, cfg: &CalcConfig) -> CalcReport {
    let mut summary = HashMap::new();
    let mut checks = Vec::new();
    let mut notes = Vec::new();

    let default_va = cfg.va_per_sqm.get("default").copied().unwrap_or(35.0);
    let mut total_connected_va = 0.0;

    if !ir.resolved.spaces.is_empty() {
        for sp in &ir.resolved.spaces {
            let mut va_rate = default_va;
            let sp_lower = sp.name.to_ascii_lowercase();
            for (k, &v) in &cfg.va_per_sqm {
                if k != "default" && sp_lower.contains(&k.to_ascii_lowercase()) {
                    va_rate = v;
                    break;
                }
            }
            let space_va = sp.area * va_rate;
            total_connected_va += space_va;
            checks.push(CalcCheckItem {
                element: format!("{} ({})", sp.tag, sp.name),
                metric: format!("Space load ({:.0} VA/m²)", va_rate),
                actual: (space_va * 10.0).round() / 10.0,
                limit: space_va,
                unit: "VA".to_string(),
                status: "PASS".to_string(),
            });
        }
    } else {
        total_connected_va = ir.qto.total_slab_area_m2 * default_va;
    }

    // Apply tiered demand factors
    let mut remaining = total_connected_va;
    let mut prev_cap = 0.0;
    let mut demand_va = 0.0;
    for tier in &cfg.demand_factors {
        if remaining <= 0.0 {
            break;
        }
        let band = (tier.up_to_va - prev_cap).max(0.0);
        let applied = remaining.min(band);
        demand_va += applied * tier.factor;
        remaining -= applied;
        prev_cap = tier.up_to_va;
    }
    if remaining > 0.0 {
        demand_va += remaining * 0.25;
    }

    let demand_kva = demand_va / 1000.0;
    let design_va = demand_va * cfg.safety_margin;
    let line_voltage = if cfg.phase == 3 {
        cfg.voltage_v * 3.0_f64.sqrt()
    } else {
        cfg.voltage_v
    };
    let design_current_a = if cfg.phase == 3 {
        design_va / (3.0_f64.sqrt() * line_voltage * cfg.power_factor.max(0.1))
    } else {
        design_va / (line_voltage * cfg.power_factor.max(0.1))
    };

    let selected_breaker = cfg
        .standard_breaker_amps
        .iter()
        .copied()
        .find(|&a| a >= design_current_a)
        .unwrap_or(*cfg.standard_breaker_amps.last().unwrap_or(&630.0));

    let required_kva = demand_kva * cfg.safety_margin;
    let selected_tx_kva = cfg
        .standard_transformer_kva
        .iter()
        .copied()
        .find(|&k| k >= required_kva)
        .unwrap_or(*cfg.standard_transformer_kva.last().unwrap_or(&1000.0));

    summary.insert("total_connected_va".into(), (total_connected_va * 10.0).round() / 10.0);
    summary.insert("total_demand_va".into(), (demand_va * 10.0).round() / 10.0);
    summary.insert("total_demand_kva".into(), (demand_kva * 100.0).round() / 100.0);
    summary.insert("design_current_a".into(), (design_current_a * 100.0).round() / 100.0);
    summary.insert("selected_main_breaker_a".into(), selected_breaker);
    summary.insert("selected_transformer_kva".into(), selected_tx_kva);

    notes.push(format!(
        "{}-phase {:.0}V (PF={:.2}, margin={:.2}x) -> Main Breaker {:.0}A, Transformer {:.0} kVA",
        cfg.phase, cfg.voltage_v, cfg.power_factor, cfg.safety_margin, selected_breaker, selected_tx_kva
    ));

    CalcReport {
        schema_version: crate::default_json_schema_version(),
        project_name: ir.project_name.clone(),
        discipline: "electrical".to_string(),
        standard: cfg.standard.clone(),
        passed: true,
        summary,
        checks,
        notes,
    }
}

pub fn format_calc_markdown(report: &CalcReport) -> String {
    let mut md = String::new();
    md.push_str(&format!(
        "# Engineering Calculation Report ({})\n\n",
        report.discipline.to_uppercase()
    ));
    md.push_str(&format!(
        "- **Project:** {}\n- **Standard:** {}\n- **Overall Status:** {}\n\n",
        report.project_name,
        report.standard,
        if report.passed { "PASS" } else { "FAIL" }
    ));
    md.push_str("## Summary\n\n| Parameter | Value |\n|---|---:|\n");
    let mut keys: Vec<_> = report.summary.keys().collect();
    keys.sort();
    for k in keys {
        md.push_str(&format!("| `{}` | {:.2} |\n", k, report.summary[k]));
    }
    if !report.checks.is_empty() {
        md.push_str("\n## Element Checks\n\n| Element | Metric | Actual | Limit | Unit | Status |\n|---|---|---:|---:|---|---|\n");
        for c in &report.checks {
            md.push_str(&format!(
                "| {} | {} | {:.3} | {:.2} | {} | **{}** |\n",
                c.element, c.metric, c.actual, c.limit, c.unit, c.status
            ));
        }
    }
    if !report.notes.is_empty() {
        md.push_str("\n## Notes\n\n");
        for n in &report.notes {
            md.push_str(&format!("- {}\n", n));
        }
    }
    md
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::ProjectManifest;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_structural_and_electrical_calc_over_ir() {
        let manifest_yaml = r#"
project: { name: "Calc Test Building" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.5 }]
grids:
  axes_x: { "1": 0.0, "2": 6.0 }
  axes_y: { "A": 0.0, "B": 5.0 }
elements:
  - { class: IfcColumn, tag: C1, profile: { width: 0.30, depth: 0.30 }, placement: { grid: ["1", "A"], storey: L1 } }
  - { class: IfcColumn, tag: C2, profile: { width: 0.30, depth: 0.30 }, placement: { grid: ["2", "A"], storey: L1 } }
  - { class: IfcBeam, tag: B1, profile: { width: 0.20, depth: 0.40 }, placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 } }
  - { class: IfcSlab, tag: S1, thickness: 0.15, placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: L1 } }
  - { class: IfcSpace, tag: SP1, name: "Office", height: 3.0, placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: L1 } }
"#;
        let m: ProjectManifest = serde_yaml::from_str(manifest_yaml).unwrap();
        let resolved = resolve_manifest(&m);

        // Structural
        let struct_cfg = CalcConfig::default();
        let s_rep = run_calc(&resolved, &struct_cfg);
        assert_eq!(s_rep.discipline, "structural");
        assert!(s_rep.passed); // B1 L/d = 6.0 / 0.40 = 15.0 <= 16.0
        assert!(s_rep.summary["ultimate_gravity_load_kn"] > 0.0);

        // Electrical
        let mut elec_cfg = CalcConfig::default();
        elec_cfg.discipline = "electrical".to_string();
        elec_cfg.va_per_sqm.insert("Office".to_string(), 50.0);
        let e_rep = run_calc(&resolved, &elec_cfg);
        assert_eq!(e_rep.discipline, "electrical");
        assert!((e_rep.summary["total_connected_va"] - 1500.0).abs() < 1e-3); // 30m2 * 50 VA/m2
        assert!(e_rep.summary["selected_main_breaker_a"] >= 16.0);
    }
}
