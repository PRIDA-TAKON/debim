use colored::Colorize;
use debim_core::{
    diff_manifests, load_manifest, load_price_catalog, resolve_manifest, run_full_audit,
    AuditReport, DiffReport,
};
use serde::Serialize;
use std::fs;
use std::path::Path;

#[derive(Serialize)]
struct CiReportJson {
    status: &'static str,
    base: String,
    head: String,
    diff: DiffReport,
    compliance: AuditReport,
}

fn fmt_pct(pct: f64) -> String {
    if pct > 1e-4 {
        format!("+{:.1}%", pct)
    } else if pct < -1e-4 {
        format!("{:.1}%", pct)
    } else {
        "0.0%".to_string()
    }
}

fn fmt_delta_val(val: f64, unit: &str) -> String {
    let suffix = if unit.is_empty() {
        String::new()
    } else {
        format!(" {}", unit)
    };
    if val > 1e-4 {
        format!("+{:.2}{}", val, suffix)
    } else if val < -1e-4 {
        format!("{:.2}{}", val, suffix)
    } else {
        format!("0.00{}", suffix)
    }
}

fn pct_of(before: f64, delta: f64, after: f64) -> f64 {
    if before.abs() > 1e-9 {
        (delta / before) * 100.0
    } else if after.abs() > 1e-9 {
        100.0
    } else {
        0.0
    }
}

fn compliance_status(audit: &AuditReport) -> &'static str {
    if audit.error_count > 0 {
        "FAIL"
    } else if audit.warning_count > 0 {
        "WARNING"
    } else {
        "PASS"
    }
}

fn render_markdown(diff: &DiffReport, audit: &AuditReport) -> String {
    let status = compliance_status(audit);
    let comp_badge = match status {
        "PASS" => "![Compliance](https://img.shields.io/badge/Building_Compliance-PASS-brightgreen)",
        "WARNING" => "![Compliance](https://img.shields.io/badge/Building_Compliance-WARNING-yellow)",
        _ => "![Compliance](https://img.shields.io/badge/Building_Compliance-FAIL-red)",
    };

    let q = &diff.qto_delta;
    let b = &diff.boq_delta;
    let d_cost_str = if b.grand_total_delta.abs() > 1e-2 {
        format!("{:+.0}_{}", b.grand_total_delta, b.currency)
    } else {
        format!("0_{}", b.currency)
    };
    let cost_badge = if b.grand_total_delta > 1e-2 {
        format!("![Cost Delta](https://img.shields.io/badge/Cost_Delta-{}-red)", d_cost_str)
    } else if b.grand_total_delta < -1e-2 {
        format!("![Cost Delta](https://img.shields.io/badge/Cost_Delta-{}-brightgreen)", d_cost_str)
    } else {
        format!("![Cost Delta](https://img.shields.io/badge/Cost_Delta-{}-blue)", d_cost_str)
    };

    let mut lines = vec![
        "## 🏢 Building-as-Code CI Audit & Cost Diff Report".to_string(),
        String::new(),
        format!("{} {}", comp_badge, cost_badge),
        String::new(),
        "### 📊 Material Quantities & Estimated Cost Variance".to_string(),
        String::new(),
        "| Material / Cost Metric | Base Branch | PR Branch | Net Change (Δ) | Variance (%) |".to_string(),
        "| :--- | :---: | :---: | :---: | :---: |".to_string(),
        format!(
            "| **Concrete Volume** | {:.2} m³ | {:.2} m³ | `{}` | `{}` |",
            q.concrete_m3_before,
            q.concrete_m3_after,
            fmt_delta_val(q.concrete_m3_delta, "m³"),
            fmt_pct(pct_of(q.concrete_m3_before, q.concrete_m3_delta, q.concrete_m3_after))
        ),
        format!(
            "| **Steel Reinforcement** | {:.2} kg | {:.2} kg | `{}` | `{}` |",
            q.rebar_kg_before,
            q.rebar_kg_after,
            fmt_delta_val(q.rebar_kg_delta, "kg"),
            fmt_pct(pct_of(q.rebar_kg_before, q.rebar_kg_delta, q.rebar_kg_after))
        ),
        format!(
            "| **Formwork Area** | {:.2} m² | {:.2} m² | `{}` | `{}` |",
            q.formwork_m2_before,
            q.formwork_m2_after,
            fmt_delta_val(q.formwork_m2_delta, "m²"),
            fmt_pct(pct_of(q.formwork_m2_before, q.formwork_m2_delta, q.formwork_m2_after))
        ),
        format!(
            "| **Total Estimated Cost** | {:.2} {} | {:.2} {} | `{}` | `{}` |",
            b.grand_total_before,
            b.currency,
            b.grand_total_after,
            b.currency,
            fmt_delta_val(b.grand_total_delta, &b.currency),
            fmt_pct(b.grand_total_pct)
        ),
        String::new(),
        "### 🛡️ Architectural & Engineering Compliance Summary".to_string(),
        String::new(),
        format!("- **Overall Audit Status**: `{}`", status),
        format!("- **Total Rules Checked**: `{}`", audit.total_checks),
        format!(
            "- **Violations Found**: `{}` (`{}` Errors, `{}` Warnings)",
            audit.error_count + audit.warning_count,
            audit.error_count,
            audit.warning_count
        ),
    ];

    if !audit.issues.is_empty() {
        lines.extend([
            String::new(),
            "#### ⚠️ Detected Non-Compliance Issues".to_string(),
            String::new(),
            "| Code | Severity | Element | Message |".to_string(),
            "| :--- | :---: | :--- | :--- |".to_string(),
        ]);
        for issue in &audit.issues {
            lines.push(format!(
                "| `{}` | `{:?}` | {} | {} |",
                issue.rule_id,
                issue.severity,
                issue.element_tag.as_deref().unwrap_or("-"),
                issue.message
            ));
        }
    }

    if !diff.added.is_empty() || !diff.removed.is_empty() || !diff.modified.is_empty() {
        lines.extend([
            String::new(),
            "<details>".to_string(),
            format!(
                "<summary>🔍 Element Delta Breakdown (+{} added, -{} removed, ~{} modified)</summary>",
                diff.added.len(),
                diff.removed.len(),
                diff.modified.len()
            ),
            String::new(),
            "| Change | Class | Tag | Storey | Details |".to_string(),
            "| :---: | :--- | :--- | :--- | :--- |".to_string(),
        ]);
        for e in &diff.added {
            lines.push(format!("| ➕ Added | `{}` | `{}` | {} | {} |", e.class, e.tag, e.storey, e.summary));
        }
        for e in &diff.removed {
            lines.push(format!("| ➖ Removed | `{}` | `{}` | {} | {} |", e.class, e.tag, e.storey, e.summary));
        }
        for e in &diff.modified {
            lines.push(format!(
                "| ✏️ Modified | `{}` | `{}` | {} | {} |",
                e.class,
                e.tag,
                e.storey,
                e.changes.join("; ")
            ));
        }
        lines.extend([String::new(), "</details>".to_string()]);
    }

    lines.extend([
        String::new(),
        "---".to_string(),
        "🌐 *Generated automatically by [debim](https://github.com/PRIDA-TAKON/debim) Rust CI Engine*".to_string(),
    ]);

    lines.join("\n") + "\n"
}

pub fn execute_ci_report(
    base_path: &Path,
    head_path: &Path,
    prices_path: Option<&Path>,
    output_path: Option<&Path>,
    format: &str,
) -> Result<(), String> {
    if !base_path.exists() {
        return Err(format!("Base manifest not found: {}", base_path.display()));
    }
    if !head_path.exists() {
        return Err(format!("Head manifest not found: {}", head_path.display()));
    }

    let base_manifest = load_manifest(base_path)
        .map_err(|e| format!("Failed to parse base manifest '{}': {}", base_path.display(), e))?;
    let head_manifest = load_manifest(head_path)
        .map_err(|e| format!("Failed to parse head manifest '{}': {}", head_path.display(), e))?;

    let catalog = match prices_path {
        Some(p) if p.exists() => Some(load_price_catalog(p)?),
        _ => None,
    };

    let resolved_base = resolve_manifest(&base_manifest);
    let resolved_head = resolve_manifest(&head_manifest);
    let diff = diff_manifests(&resolved_base, &resolved_head, catalog.as_ref());
    let audit = run_full_audit(&resolved_head);

    let rendered = if format.eq_ignore_ascii_case("json") {
        let payload = CiReportJson {
            status: compliance_status(&audit),
            base: base_path.display().to_string(),
            head: head_path.display().to_string(),
            diff,
            compliance: audit,
        };
        serde_json::to_string_pretty(&payload).map_err(|e| e.to_string())? + "\n"
    } else {
        render_markdown(&diff, &audit)
    };

    if let Some(out) = output_path {
        if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create output directory: {}", e))?;
        }
        fs::write(out, &rendered)
            .map_err(|e| format!("Failed to write CI report '{}': {}", out.display(), e))?;
        println!(
            "{} CI Report written to {} ({} bytes)",
            "✓".green().bold(),
            out.display().to_string().bold().cyan(),
            rendered.len()
        );
    } else {
        print!("{}", rendered);
    }

    Ok(())
}
