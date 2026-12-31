use debim_core::{
    calculate_qto, calculate_qto_with_formulas, compile_spec_markdown, compile_to_native_ifc4,
    diff_manifests, export_qto_csv, format_diff_markdown, generate_boq, import_ifc_file,
    resolve_manifest, run_calc, run_full_audit, run_full_audit_with_rules, to_json_ir_string,
    validate_manifest_with_options, validate_yaml_str, CalcConfig, ComplianceRules, ImportOptions,
    PriceCatalog, ProjectManifest, QtoFormulas, SpecMap,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::path::Path;

fn parse_manifest_str(yaml_str: &str) -> PyResult<ProjectManifest> {
    serde_yaml::from_str::<ProjectManifest>(yaml_str)
        .map_err(|e| PyValueError::new_err(format!("Failed to parse .debim YAML: {}", e)))
}

#[pyfunction]
fn core_version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[pyfunction]
#[pyo3(signature = (yaml_str, strict=false))]
fn validate_yaml(yaml_str: &str, strict: bool) -> PyResult<String> {
    let report = validate_yaml_str(yaml_str, strict);
    serde_json::to_string(&report)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, formulas_yaml=None))]
fn qto_yaml(yaml_str: &str, formulas_yaml: Option<&str>) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let summary = if let Some(f_str) = formulas_yaml {
        let formulas: QtoFormulas = serde_yaml::from_str(f_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid formulas YAML: {}", e)))?;
        calculate_qto_with_formulas(&resolved, &formulas)
    } else {
        calculate_qto(&resolved)
    };
    serde_json::to_string(&summary)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, formulas_yaml=None))]
fn qto_csv_yaml(yaml_str: &str, formulas_yaml: Option<&str>) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let summary = if let Some(f_str) = formulas_yaml {
        let formulas: QtoFormulas = serde_yaml::from_str(f_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid formulas YAML: {}", e)))?;
        calculate_qto_with_formulas(&resolved, &formulas)
    } else {
        calculate_qto(&resolved)
    };
    Ok(export_qto_csv(&summary))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, prices_yaml=None, factor_f=None))]
fn boq_yaml(
    yaml_str: &str,
    prices_yaml: Option<&str>,
    factor_f: Option<f64>,
) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let qto = calculate_qto(&resolved);
    let catalog = if let Some(p_str) = prices_yaml {
        let c: PriceCatalog = serde_yaml::from_str(p_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid prices YAML: {}", e)))?;
        Some(c)
    } else {
        None
    };
    let boq = generate_boq(&qto, catalog.as_ref(), factor_f);
    serde_json::to_string(&boq)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, rules_yaml=None))]
fn audit_yaml(yaml_str: &str, rules_yaml: Option<&str>) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let report = if let Some(r_str) = rules_yaml {
        let rules: ComplianceRules = serde_yaml::from_str(r_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid rules YAML: {}", e)))?;
        run_full_audit_with_rules(&resolved, &rules)
    } else {
        run_full_audit(&resolved)
    };
    serde_json::to_string(&report)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, pretty=false))]
fn ir_yaml(yaml_str: &str, pretty: bool) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    to_json_ir_string(&resolved, pretty)
        .map_err(|e| PyValueError::new_err(format!("IR serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, strict=false))]
fn compile_ifc4_yaml(yaml_str: &str, strict: bool) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let report = validate_manifest_with_options(&manifest, strict);
    if !report.valid {
        let err_json = serde_json::to_string(&report).unwrap_or_default();
        return Err(PyValueError::new_err(format!(
            "Validation failed with {} errors: {}",
            report.error_count, err_json
        )));
    }
    let resolved = resolve_manifest(&manifest);
    Ok(compile_to_native_ifc4(&resolved))
}

#[pyfunction]
#[pyo3(signature = (base_yaml, target_yaml, prices_yaml=None))]
fn diff_yaml(
    base_yaml: &str,
    target_yaml: &str,
    prices_yaml: Option<&str>,
) -> PyResult<String> {
    let base_m = parse_manifest_str(base_yaml)?;
    let target_m = parse_manifest_str(target_yaml)?;
    let catalog = if let Some(p_str) = prices_yaml {
        let c: PriceCatalog = serde_yaml::from_str(p_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid prices YAML: {}", e)))?;
        Some(c)
    } else {
        None
    };
    let report = diff_manifests(&resolve_manifest(&base_m), &resolve_manifest(&target_m), catalog.as_ref());
    serde_json::to_string(&report)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (base_yaml, target_yaml, prices_yaml=None))]
fn diff_markdown_yaml(
    base_yaml: &str,
    target_yaml: &str,
    prices_yaml: Option<&str>,
) -> PyResult<String> {
    let base_m = parse_manifest_str(base_yaml)?;
    let target_m = parse_manifest_str(target_yaml)?;
    let catalog = if let Some(p_str) = prices_yaml {
        let c: PriceCatalog = serde_yaml::from_str(p_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid prices YAML: {}", e)))?;
        Some(c)
    } else {
        None
    };
    let report = diff_manifests(&resolve_manifest(&base_m), &resolve_manifest(&target_m), catalog.as_ref());
    Ok(format_diff_markdown(&report))
}

#[pyfunction]
fn calc_yaml(yaml_str: &str, config_yaml: &str) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let cfg: CalcConfig = serde_yaml::from_str(config_yaml)
        .map_err(|e| PyValueError::new_err(format!("Invalid calc config YAML: {}", e)))?;
    let report = run_calc(&resolved, &cfg);
    serde_json::to_string(&report)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
fn spec_compile_yaml(yaml_str: &str, spec_map_yaml: &str) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let spec_map: SpecMap = serde_yaml::from_str(spec_map_yaml)
        .map_err(|e| PyValueError::new_err(format!("Invalid spec_map YAML: {}", e)))?;
    Ok(compile_spec_markdown(&manifest, &resolved, &spec_map))
}

#[pyfunction]
#[pyo3(signature = (ifc_path, strict_geometry=false, include_spaces=true, include_mep=true, project_name=None))]
fn import_ifc_fast(
    ifc_path: &str,
    strict_geometry: bool,
    include_spaces: bool,
    include_mep: bool,
    project_name: Option<String>,
) -> PyResult<String> {
    let opts = ImportOptions {
        strict_geometry,
        include_spaces,
        include_mep,
        project_name,
    };
    let result = import_ifc_file(Path::new(ifc_path), &opts)
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    serde_json::to_string(&result)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, tol=0.005, ground_z=None, anchors=None, allow_lateral=true))]
fn physics_yaml(
    yaml_str: &str,
    tol: f64,
    ground_z: Option<f64>,
    anchors: Option<Vec<String>>,
    allow_lateral: bool,
) -> PyResult<String> {
    let opts = PhysicsOptions {
        tol,
        ground_z,
        anchors: anchors.unwrap_or_default(),
        allow_lateral,
        overhang_warn_ratio: 0.5,
    };
    let report = physics_check_yaml(yaml_str, None, &opts).map_err(PyValueError::new_err)?;
    serde_json::to_string(&report)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, ext_thickness=0.20, int_thickness=0.12, auto_doors=true, with_stairs=false))]
fn space_to_walls_yaml(
    yaml_str: &str,
    ext_thickness: f64,
    int_thickness: f64,
    auto_doors: bool,
    with_stairs: bool,
) -> PyResult<String> {
    let opts = SpaceToWallsOptions {
        exterior_thickness: ext_thickness,
        interior_thickness: int_thickness,
        auto_doors,
        with_stairs,
        ..SpaceToWallsOptions::default()
    };
    let (out_yaml, report) =
        generate_walls_from_spaces_yaml(yaml_str, &opts).map_err(PyValueError::new_err)?;
    let payload = serde_json::json!({
        "yaml": out_yaml,
        "report": report,
    });
    serde_json::to_string(&payload)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
#[pyo3(signature = (yaml_str, target="both", floor_mode="grid", roof_mode="radial", spacing=1.0, spokes=12, ring_step=1.5))]
fn frame_yaml(
    yaml_str: &str,
    target: &str,
    floor_mode: &str,
    roof_mode: &str,
    spacing: f64,
    spokes: usize,
    ring_step: f64,
) -> PyResult<String> {
    let opts = FrameOptions {
        target: target.to_string(),
        floor_mode: floor_mode.to_string(),
        roof_mode: roof_mode.to_string(),
        spacing,
        spoke_count: spokes,
        ring_step,
        ..FrameOptions::default()
    };
    let (out_yaml, report) =
        generate_framing_yaml(yaml_str, &opts).map_err(PyValueError::new_err)?;
    let payload = serde_json::json!({
        "yaml": out_yaml,
        "report": report,
    });
    serde_json::to_string(&payload)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(core_version, m)?)?;
    m.add_function(wrap_pyfunction!(validate_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(qto_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(qto_csv_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(boq_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(audit_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(physics_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(space_to_walls_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(frame_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(ir_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(compile_ifc4_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(diff_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(diff_markdown_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(calc_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(spec_compile_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(import_ifc_fast, m)?)?;
    Ok(())
}
