use colored::Colorize;
use std::fs;
use std::path::Path;

const TPL_PROJECT_HOUSE: &str = include_str!("../../../../../src/debim/templates/project_house.debim");
const TPL_PROJECT_RADIAL: &str = include_str!("../../../../../src/debim/templates/project_radial.debim");
const TPL_PRICES: &str = include_str!("../../../../../src/debim/templates/prices.yaml");
const TPL_FORMULAS: &str = include_str!("../../../../../src/debim/templates/formulas.yaml");
const TPL_RULES: &str = include_str!("../../../../../src/debim/templates/rules.yaml");
const TPL_CALC_STRUCT: &str = include_str!("../../../../../src/debim/templates/calc_structural.yaml");
const TPL_CALC_ELEC: &str = include_str!("../../../../../src/debim/templates/calc_electrical.yaml");
const TPL_SPEC_MAP: &str = include_str!("../../../../../src/debim/templates/spec_map.yaml");
const TPL_DXF_STYLE: &str = include_str!("../../../../../src/debim/templates/dxf_style.yaml");

pub fn execute_init(dir: &Path, template: &str, force: bool) -> Result<(), String> {
    if !dir.exists() {
        fs::create_dir_all(dir)
            .map_err(|e| format!("Failed to create directory '{}': {}", dir.display(), e))?;
    }

    let project_content = match template.to_ascii_lowercase().as_str() {
        "radial" | "pavilion" => TPL_PROJECT_RADIAL,
        "house" | "default" => TPL_PROJECT_HOUSE,
        other => {
            return Err(format!(
                "Unknown template '{}'. Supported templates: house, radial",
                other
            ))
        }
    };

    let files: &[(&str, &str)] = &[
        ("project.debim", project_content),
        ("prices.yaml", TPL_PRICES),
        ("formulas.yaml", TPL_FORMULAS),
        ("rules.yaml", TPL_RULES),
        ("calc_structural.yaml", TPL_CALC_STRUCT),
        ("calc_electrical.yaml", TPL_CALC_ELEC),
        ("spec_map.yaml", TPL_SPEC_MAP),
        ("dxf_style.yaml", TPL_DXF_STYLE),
    ];

    println!("{}", "=========================================================================".dimmed());
    println!(
        "{} Initializing deBIM v2.0.0 workspace in {} (template: {})",
        "🚀".bold(),
        dir.display().to_string().bold().cyan(),
        template.green()
    );
    println!("{}", "=========================================================================".dimmed());

    let mut created = 0usize;
    let mut skipped = 0usize;

    for (name, content) in files {
        let target = dir.join(name);
        if target.exists() && !force {
            println!("  {} {} (already exists, use --force to overwrite)", "↷".yellow(), name);
            skipped += 1;
            continue;
        }
        fs::write(&target, content)
            .map_err(|e| format!("Failed to write '{}': {}", target.display(), e))?;
        println!("  {} {}", "✓".green().bold(), name);
        created += 1;
    }

    println!("{}", "-------------------------------------------------------------------------".dimmed());
    println!(
        "Scaffolded {} files ({} skipped). Next: run `debim validate -m {}/project.debim`",
        created.to_string().bold().green(),
        skipped,
        dir.display()
    );
    println!("{}", "=========================================================================".dimmed());

    Ok(())
}
