use colored::Colorize;
use debim_core::{
    load_compliance_rules, load_manifest, resolve_manifest, run_full_audit_with_rules,
    ComplianceRules, IssueSeverity,
};
use std::path::Path;
use std::time::Instant;

pub fn execute_audit(manifest_path: &Path, rules_path: Option<&Path>, format: &str) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let rules = match rules_path {
        Some(p) => load_compliance_rules(p)?,
        None => ComplianceRules::default(),
    };

    let manifest = load_manifest(manifest_path).map_err(|e| format!("Failed to parse manifest: {}", e))?;
    let resolved = resolve_manifest(&manifest);
    let report = run_full_audit_with_rules(&resolved, &rules);
    let elapsed = t0.elapsed();

    if format.eq_ignore_ascii_case("json") {
        let json = serde_json::to_string_pretty(&report).map_err(|e| e.to_string())?;
        println!("{}", json);
        if report.error_count > 0 {
            std::process::exit(1);
        }
        return Ok(());
    }

    println!("{}", "=========================================================================".dimmed());
    println!("{} COMPLIANCE & CONTINUITY AUDIT: {}", "⚖️ ".yellow().bold(), resolved.project_name.bold().cyan());
    println!("  Rule Profile : {}", rules.profile.bold().cyan());
    println!("{}", "=========================================================================".dimmed());

    if report.issues.is_empty() {
        println!("{} All structural continuity and building code compliance checks passed!", "✓".green().bold());
        println!("  • No floating columns detected.");
        println!("  • No geometric AABB clashes detected.");
        println!("  • All room ceiling heights meet minimum clearance (≥ {:.2}m).", rules.min_ceiling_height_m);
    } else {
        for issue in &report.issues {
            match issue.severity {
                IssueSeverity::Error => {
                    println!("{} [{}] {}", "✖ ERROR  ".red().bold(), issue.rule_id.bold(), issue.message);
                }
                IssueSeverity::Warning => {
                    println!("{} [{}] {}", "▲ WARNING".yellow().bold(), issue.rule_id.bold(), issue.message);
                }
                IssueSeverity::Pass => {
                    println!("{} [{}] {}", "✓ PASS   ".green().bold(), issue.rule_id.bold(), issue.message);
                }
            }
        }
    }

    println!("{}", "=========================================================================".dimmed());
    println!("{} AUDIT SUMMARY:", "📊".bold());
    println!("  • Errors   : {}", if report.error_count > 0 { report.error_count.to_string().red().bold() } else { "0".green().bold() });
    println!("  • Warnings : {}", if report.warning_count > 0 { report.warning_count.to_string().yellow().bold() } else { "0".green().bold() });
    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!("Audit completed in {}{}", format!("{:.2?}", elapsed).bold().green(), " (Rust Micro-Core)".dimmed());
    println!("{}", "=========================================================================".dimmed());

    if report.error_count > 0 {
        return Err(format!("Audit failed with {} error(s).", report.error_count));
    }

    Ok(())
}
