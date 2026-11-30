use debim_core::{load_manifest, resolve_manifest, to_json_ir_string};
use std::fs;
use std::path::Path;

pub fn execute_ir(manifest_path: &Path, output_path: Option<&Path>, pretty: bool) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let json_ir = to_json_ir_string(&resolved, pretty).map_err(|e| e.to_string())?;

    if let Some(out_p) = output_path {
        fs::write(out_p, json_ir).map_err(|e| format!("Failed to write to {}: {}", out_p.display(), e))?;
        println!("Emitted JSON IR to {}", out_p.display());
    } else {
        println!("{}", json_ir);
    }

    Ok(())
}
