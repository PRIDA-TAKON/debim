use colored::Colorize;
use debim_core::{load_manifest, resolve_manifest, to_json_ir_string};
use std::borrow::Cow;
use std::env;
use std::fs;
use std::path::Path;
use std::time::Instant;

const VIEWER_HTML_TEMPLATE: &str = include_str!("../../../../../src/debim/templates/viewer_3d.html");
const LOWPOLY_PRIMITIVES_JS: &str = include_str!("../../../../../src/debim/templates/lowpoly_primitives.js");
const DEV_VIEWER_TEMPLATE_REL: &str = "src/debim/templates/viewer_3d.html";

fn resolve_viewer_template(
    template_arg: Option<&Path>,
    env_override: Option<&str>,
    dev_template_path: &Path,
) -> Result<Cow<'static, str>, String> {
    if let Some(path) = template_arg {
        let content = fs::read_to_string(path)
            .map_err(|e| format!("Failed to read viewer template '{}': {}", path.display(), e))?;
        return Ok(Cow::Owned(content));
    }

    if let Some(env_path) = env_override.map(str::trim).filter(|s| !s.is_empty()) {
        let path = Path::new(env_path);
        let content = fs::read_to_string(path).map_err(|e| {
            format!(
                "Failed to read viewer template from DEBIM_VIEWER_TEMPLATE '{}': {}",
                path.display(),
                e
            )
        })?;
        return Ok(Cow::Owned(content));
    }

    if dev_template_path.is_file() {
        let content = fs::read_to_string(dev_template_path).map_err(|e| {
            format!(
                "Failed to read dev viewer template '{}': {}",
                dev_template_path.display(),
                e
            )
        })?;
        return Ok(Cow::Owned(content));
    }

    Ok(Cow::Borrowed(VIEWER_HTML_TEMPLATE))
}

pub fn execute_view(
    manifest_path: &Path,
    output_path: &Path,
    template_path: Option<&Path>,
) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let env_override = env::var("DEBIM_VIEWER_TEMPLATE").ok();
    let template_html = resolve_viewer_template(
        template_path,
        env_override.as_deref(),
        Path::new(DEV_VIEWER_TEMPLATE_REL),
    )?;

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let ir_json = to_json_ir_string(&resolved, false)
        .map_err(|e| format!("Failed to serialize IR JSON: {}", e))?;

    let html = template_html
        .replace("__PROJECT_NAME__", &resolved.project_name)
        .replace("__LOWPOLY_PRIMITIVES_JS__", LOWPOLY_PRIMITIVES_JS)
        .replace("__IR_JSON__", &ir_json);

    if let Some(parent) = output_path.parent() {
        if !parent.as_os_str().is_empty() && !parent.exists() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output dir: {}", e))?;
        }
    }

    fs::write(output_path, &html)
        .map_err(|e| format!("Failed to write HTML viewer '{}': {}", output_path.display(), e))?;

    let elapsed = t0.elapsed();
    println!("{}", "=========================================================================".dimmed());
    println!(
        "{} 3D HTML Viewer generated (Three.js InstancedMesh): {}",
        "🌐".bold(),
        resolved.project_name.bold().cyan()
    );
    println!("  • Output File : {}", output_path.display().to_string().green());
    println!(
        "  • Geometry    : {} cols, {} beams, {} walls, {} slabs, {} roofs, {} spaces",
        resolved.columns.len(),
        resolved.beams.len(),
        resolved.walls.len(),
        resolved.slabs.len(),
        resolved.roofs.len(),
        resolved.spaces.len()
    );
    println!(
        "  • Generated in {}{}",
        format!("{:.2?}", elapsed).bold().green(),
        " (Rust Micro-Core — Zero Python)".dimmed()
    );
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn unique_temp_dir(name: &str) -> PathBuf {
        let dir = env::temp_dir().join(format!(
            "debim_view_test_{}_{}_{}",
            name,
            std::process::id(),
            Instant::now().elapsed().as_nanos()
        ));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn template_resolution_priority() {
        let dir = unique_temp_dir("priority");
        let cli_tpl = dir.join("cli.html");
        let env_tpl = dir.join("env.html");
        let dev_tpl = dir.join("dev.html");
        fs::write(&cli_tpl, "CLI_TEMPLATE").unwrap();
        fs::write(&env_tpl, "ENV_TEMPLATE").unwrap();
        fs::write(&dev_tpl, "DEV_TEMPLATE").unwrap();

        // 1. CLI --template wins over everything
        let res = resolve_viewer_template(
            Some(&cli_tpl),
            Some(env_tpl.to_str().unwrap()),
            &dev_tpl,
        )
        .unwrap();
        assert_eq!(res.as_ref(), "CLI_TEMPLATE");

        // 2. DEBIM_VIEWER_TEMPLATE wins over dev & embedded
        let res = resolve_viewer_template(
            None,
            Some(env_tpl.to_str().unwrap()),
            &dev_tpl,
        )
        .unwrap();
        assert_eq!(res.as_ref(), "ENV_TEMPLATE");

        // 3. Empty env var falls through to dev auto-override
        let res = resolve_viewer_template(None, Some("   "), &dev_tpl).unwrap();
        assert_eq!(res.as_ref(), "DEV_TEMPLATE");

        // 4. Missing dev file falls back to embedded VIEWER_HTML_TEMPLATE
        let missing_dev = dir.join("missing_dev.html");
        let res = resolve_viewer_template(None, None, &missing_dev).unwrap();
        assert_eq!(res.as_ref(), VIEWER_HTML_TEMPLATE);

        // 5. Missing CLI --template returns an error
        let missing_cli = dir.join("does_not_exist.html");
        let err = resolve_viewer_template(Some(&missing_cli), None, &missing_dev).unwrap_err();
        assert!(err.contains("Failed to read viewer template"));

        let _ = fs::remove_dir_all(&dir);
    }
}
