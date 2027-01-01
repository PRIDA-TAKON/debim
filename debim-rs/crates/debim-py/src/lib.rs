use debim_core::{
    calculate_qto, calculate_qto_with_formulas, compile_alignment_yaml_to_ifc4x3,
    compile_spec_markdown, compile_spec_yaml_auto, compile_to_native_ifc4, diff_manifests,
    evaluate_alignment_station, export_final_boq_csv, export_final_boq_md, export_qto_csv,
    export_unit_rates_md, format_diff_markdown, generate_boq, generate_final_boq_from_models,
    generate_framing_yaml, generate_walls_from_spaces_yaml, ifc_import::csg_tess, import_ifc_file,
    parse_dxf_file, parse_dxf_str, physics_check_yaml, resolve_manifest, run_calc, run_full_audit,
    run_full_audit_with_rules, to_json_ir_string, validate_manifest_with_options,
    validate_yaml_str, AlignmentSpec, CalcConfig, ComplianceRules, FormulasConfig, FrameOptions,
    ImportOptions, PhysicsOptions, PriceCatalog, ProjectManifest, QtoFormulas, SpaceToWallsOptions,
    SpecMap,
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
        let rules: ComplianceRules = debim_core::load_compliance_rules_str(r_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid rules: {}", e)))?;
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
    let title = format!("Material Specifications — {}", manifest.project.name);
    compile_spec_yaml_auto(&manifest, &resolved, spec_map_yaml, &title).map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature = (yaml_str, prices_yaml, formulas_yaml=None, specs_yaml=None, factor_f=None, formulas_name=None, prices_name=None, specs_name=None))]
fn final_boq_yaml(
    yaml_str: &str,
    prices_yaml: &str,
    formulas_yaml: Option<&str>,
    specs_yaml: Option<&str>,
    factor_f: Option<f64>,
    formulas_name: Option<&str>,
    prices_name: Option<&str>,
    specs_name: Option<&str>,
) -> PyResult<String> {
    let manifest = parse_manifest_str(yaml_str)?;
    let resolved = resolve_manifest(&manifest);
    let mut catalog: PriceCatalog = serde_yaml::from_str(prices_yaml)
        .map_err(|e| PyValueError::new_err(format!("Invalid prices YAML: {}", e)))?;
    let formulas: FormulasConfig = if let Some(f_str) = formulas_yaml {
        serde_yaml::from_str(f_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid formulas YAML: {}", e)))?
    } else {
        FormulasConfig::default()
    };
    let result = generate_final_boq_from_models(&manifest, &resolved, &mut catalog, &formulas, factor_f)
        .map_err(PyValueError::new_err)?;
    let csv = export_final_boq_csv(
        &result.in_scope_rows,
        &result.out_of_scope_rows,
        result.factor_f,
        Some(&result.indirects),
    );
    let md = export_final_boq_md(
        &manifest,
        &result.in_scope_rows,
        &result.out_of_scope_rows,
        &result.meta,
        &formulas,
        result.factor_f,
        formulas_name,
        prices_name,
        specs_name,
        &result.currency,
        Some(&result.indirects),
    );
    let unit_rates_md = if !result.resolved_assemblies.is_empty() {
        Some(export_unit_rates_md(
            &manifest,
            &result.resolved_assemblies,
            &formulas.exchange_rates,
            &result.currency,
        ))
    } else {
        None
    };
    let specifications_md = if let Some(s_str) = specs_yaml {
        let title = format!("Material Specifications — {}", manifest.project.name);
        Some(compile_spec_yaml_auto(&manifest, &resolved, s_str, &title).map_err(PyValueError::new_err)?)
    } else {
        None
    };
    let payload = serde_json::json!({
        "result": result,
        "boq_final_csv": csv,
        "boq_final_md": md,
        "unit_rates_md": unit_rates_md,
        "specifications_md": specifications_md,
    });
    serde_json::to_string(&payload)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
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

#[pyfunction]
fn read_dxf_file(path: &str) -> PyResult<String> {
    let doc = parse_dxf_file(Path::new(path)).map_err(PyValueError::new_err)?;
    serde_json::to_string(&doc)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
fn read_dxf_str(content: &str) -> PyResult<String> {
    let doc = parse_dxf_str(content).map_err(PyValueError::new_err)?;
    serde_json::to_string(&doc)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
fn compile_alignment_ifc4x3_yaml(yaml_str: &str) -> PyResult<String> {
    compile_alignment_yaml_to_ifc4x3(yaml_str).map_err(PyValueError::new_err)
}

#[pyfunction]
fn evaluate_alignment_station_json(spec_yaml_or_json: &str, station: f64) -> PyResult<String> {
    let spec: AlignmentSpec = serde_yaml::from_str(spec_yaml_or_json)
        .map_err(|e| PyValueError::new_err(format!("Invalid alignment spec: {}", e)))?;
    let (x, y, z, tangent_rad) = evaluate_alignment_station(&spec, station);
    let payload = serde_json::json!({
        "station": station,
        "x": x,
        "y": y,
        "z": z,
        "tangent_rad": tangent_rad,
    });
    serde_json::to_string(&payload)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

fn mesh_to_json(mesh: &csg_tess::TriangleMesh) -> PyResult<String> {
    let payload = serde_json::json!({
        "vertices": mesh.vertices,
        "indices": mesh.indices,
        "volume": mesh.volume(),
        "surface_area": mesh.surface_area(),
    });
    serde_json::to_string(&payload)
        .map_err(|e| PyValueError::new_err(format!("JSON serialization error: {}", e)))
}

#[pyfunction]
fn tessellate_box_json(width: f64, depth: f64, height: f64) -> PyResult<String> {
    mesh_to_json(&csg_tess::tessellate_box(width, depth, height))
}

#[pyfunction]
#[pyo3(signature = (radius, height, segments=32))]
fn tessellate_cylinder_json(radius: f64, height: f64, segments: usize) -> PyResult<String> {
    mesh_to_json(&csg_tess::tessellate_cylinder(radius, height, segments))
}

#[pyfunction]
fn tessellate_extruded_polygon_json(polygon_json: &str, height: f64) -> PyResult<String> {
    let polygon: Vec<[f64; 2]> = serde_json::from_str(polygon_json)
        .map_err(|e| PyValueError::new_err(format!("Invalid polygon JSON: {}", e)))?;
    mesh_to_json(&csg_tess::tessellate_extruded_polygon(&polygon, height))
}

#[pyfunction]
fn tessellate_box_with_openings_json(
    length: f64,
    thickness: f64,
    height: f64,
    openings_json: &str,
) -> PyResult<String> {
    let raw: Vec<[f64; 4]> = serde_json::from_str(openings_json)
        .map_err(|e| PyValueError::new_err(format!("Invalid openings JSON: {}", e)))?;
    let openings: Vec<(f64, f64, f64, f64)> =
        raw.into_iter().map(|o| (o[0], o[1], o[2], o[3])).collect();
    let (volume, surface_area) =
        csg_tess::tessellate_box_with_openings(length, thickness, height, &openings);
    let payload = serde_json::json!({
        "volume": volume,
        "surface_area": surface_area,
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
    m.add_function(wrap_pyfunction!(final_boq_yaml, m)?)?;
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
    m.add_function(wrap_pyfunction!(read_dxf_file, m)?)?;
    m.add_function(wrap_pyfunction!(read_dxf_str, m)?)?;
    m.add_function(wrap_pyfunction!(compile_alignment_ifc4x3_yaml, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_alignment_station_json, m)?)?;
    m.add_function(wrap_pyfunction!(tessellate_box_json, m)?)?;
    m.add_function(wrap_pyfunction!(tessellate_cylinder_json, m)?)?;
    m.add_function(wrap_pyfunction!(tessellate_extruded_polygon_json, m)?)?;
    m.add_function(wrap_pyfunction!(tessellate_box_with_openings_json, m)?)?;
    Ok(())
}
