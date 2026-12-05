use colored::Colorize;
use debim_core::{
    format_calc_markdown, load_calc_config, load_manifest, resolve_manifest, run_calc,
};
use std::fs;
use std::path::Path;

pub fn execute_calc(
    manifest_path: &Path,
    config_path: &Path,
    format: &str,
    output_path: Option<&Path>,
) -> Result<(), String> {
    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }
    if !config_path.exists() {
        return Err(format!("Calc config file not found: {}", config_path.display()));
    }

    let manifest =
        load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let cfg = load_calc_config(config_path)?;
    let report = run_calc(&resolved, &cfg);

    let rendered = if format.eq_ignore_ascii_case("json") {
        serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?
    } else if format.eq_ignore_ascii_case("markdown") || format.eq_ignore_ascii_case("md") {
        format_calc_markdown(&report)
    } else {
        let mut s = String::new();
        s.push_str(&format!(
            "{}\n{} Engineering Calculation ({}) — {}\n{}\n",
            "=========================================================================".dimmed(),
            "🧮".bold(),
            report.discipline.to_uppercase().bold().cyan(),
            report.project_name.bold(),
            "=========================================================================".dimmed()
        ));
        let mut keys: Vec<_> = report.summary.keys().collect();
        keys.sort();
        for k in keys {
            s.push_str(&format!("  • {:<28}: {:.2}\n", k, report.summary[k]));
        }
        if !report.checks.is_empty() {
            s.push_str(&format!(
                "{}\n",
                "-------------------------------------------------------------------------".dimmed()
            ));
            for c in &report.checks {
                let badge = if c.status == "PASS" {
                    "PASS".green().bold()
                } else {
                    "FAIL".red().bold()
                };
                s.push_str(&format!(
                    "  [{}] {:<16} | {} = {:.3} {} (limit {:.2})\n",
                    badge, c.element, c.metric, c.actual, c.unit, c.limit
                ));
            }
        }
        s.push_str(&format!(
            "{}\n",
            "=========================================================================".dimmed()
        ));
        s
    };

    if let Some(out) = output_path {
        fs::write(out, &rendered)
            .map_err(|e| format!("Failed to write '{}': {}", out.display(), e))?;
        println!("{} Calculation report written to {}", "✓".green().bold(), out.display());
    } else {
        print!("{}", rendered);
    }

    Ok(())
}
