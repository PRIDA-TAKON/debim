//! WebAssembly bindings (`@debim/core`) wrapping `debim-core` for Browser, Node.js, and Edge Workers.

use debim_core::{
    calculate_qto, calculate_qto_with_formulas, compile_to_native_ifc4, diff_manifests,
    import_ifc_str, parse_manifest_str, resolve_manifest, validate_manifest_with_options,
    validate_yaml_str, ImportOptions, QtoFormulas,
};
use serde::Deserialize;
use wasm_bindgen::prelude::*;

fn to_js_err(msg: impl ToString) -> JsValue {
    JsValue::from_str(&msg.to_string())
}

#[derive(Debug, Default, Deserialize)]
#[serde(rename_all = "camelCase")]
struct JsImportOptions {
    #[serde(default)]
    strict_geometry: bool,
    #[serde(default = "default_true")]
    include_spaces: bool,
    #[serde(default = "default_true")]
    include_mep: bool,
    #[serde(default)]
    project_name: Option<String>,
}

fn default_true() -> bool {
    true
}

/// Returns the `@debim/core` crate version string.
#[wasm_bindgen(js_name = coreVersion)]
pub fn core_version() -> String {
    env!("CARGO_PKG_VERSION").to_string()
}

/// Validates a `.debim` YAML string and returns a structured ValidationReport JS object.
#[wasm_bindgen(js_name = validateYaml)]
pub fn validate_yaml(yaml: &str, strict: Option<bool>) -> Result<JsValue, JsValue> {
    let report = validate_yaml_str(yaml, strict.unwrap_or(false));
    serde_wasm_bindgen::to_value(&report).map_err(to_js_err)
}

/// Computes Quantitative Take-Off (QTO) from a `.debim` YAML string and optional formulas YAML.
#[wasm_bindgen(js_name = qtoYaml)]
pub fn qto_yaml(yaml: &str, formulas_yaml: Option<String>) -> Result<JsValue, JsValue> {
    let manifest = parse_manifest_str(yaml).map_err(to_js_err)?;
    let resolved = resolve_manifest(&manifest);
    let summary = if let Some(f_str) = formulas_yaml {
        let formulas: QtoFormulas = serde_yaml::from_str(&f_str).map_err(to_js_err)?;
        calculate_qto_with_formulas(&resolved, &formulas)
    } else {
        calculate_qto(&resolved)
    };
    serde_wasm_bindgen::to_value(&summary).map_err(to_js_err)
}

/// Compiles a `.debim` YAML string into an ISO 19650 IFC4 STEP string.
#[wasm_bindgen(js_name = compileIfc4)]
pub fn compile_ifc4(yaml: &str, strict: Option<bool>) -> Result<String, JsValue> {
    let manifest = parse_manifest_str(yaml).map_err(to_js_err)?;
    let report = validate_manifest_with_options(&manifest, strict.unwrap_or(false));
    if !report.valid {
        let err_json = serde_json::to_string(&report).unwrap_or_default();
        return Err(to_js_err(format!(
            "Validation failed with {} errors: {}",
            report.error_count, err_json
        )));
    }
    let resolved = resolve_manifest(&manifest);
    Ok(compile_to_native_ifc4(&resolved))
}

/// Imports an IFC STEP text string into a structured `.debim` ImportResult JS object.
#[wasm_bindgen(js_name = importIfcString)]
pub fn import_ifc_string(step_text: &str, options: Option<JsValue>) -> Result<JsValue, JsValue> {
    let js_opts: JsImportOptions = match options {
        Some(v) if !v.is_undefined() && !v.is_null() => {
            serde_wasm_bindgen::from_value(v).map_err(to_js_err)?
        }
        _ => JsImportOptions {
            strict_geometry: false,
            include_spaces: true,
            include_mep: true,
            project_name: None,
        },
    };
    let opts = ImportOptions {
        strict_geometry: js_opts.strict_geometry,
        include_spaces: js_opts.include_spaces,
        include_mep: js_opts.include_mep,
        project_name: js_opts.project_name,
    };
    let res = import_ifc_str(step_text, &opts).map_err(to_js_err)?;
    serde_wasm_bindgen::to_value(&res).map_err(to_js_err)
}

/// Semantically diffs two `.debim` YAML manifests and returns a DiffReport JS object.
#[wasm_bindgen(js_name = diffYaml)]
pub fn diff_yaml(before_yaml: &str, after_yaml: &str) -> Result<JsValue, JsValue> {
    let base_m = parse_manifest_str(before_yaml).map_err(to_js_err)?;
    let target_m = parse_manifest_str(after_yaml).map_err(to_js_err)?;
    let report = diff_manifests(&resolve_manifest(&base_m), &resolve_manifest(&target_m), None);
    serde_wasm_bindgen::to_value(&report).map_err(to_js_err)
}
