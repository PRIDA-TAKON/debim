use colored::Colorize;
use debim_core::{
    compile_all_storeys_to_dxf, compile_arch_bg_to_dxf, compile_default_sheets_to_dxf,
    compile_sheet_to_dxf, compile_storey_to_dxf, load_manifest, resolve_manifest,
    validate_manifest_with_options, ArchBgMode, DiagnosticLevel, DxfOptions, DxfUnits,
};
use std::fs;
use std::path::Path;
use std::time::Instant;

fn sanitize_filename(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut prev_underscore = false;
    for c in s.chars() {
        let forbidden = matches!(
            c,
            '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*' | '(' | ')' | '[' | ']'
        ) || c.is_control()
            || c.is_whitespace();
        if forbidden {
            if !prev_underscore && !out.is_empty() {
                out.push('_');
                prev_underscore = true;
            }
        } else {
            out.push(c);
            prev_underscore = c == '_';
        }
    }
    let trimmed = out.trim_matches('_');
    if trimmed.is_empty() {
        "plan".to_string()
    } else {
        trimmed.to_string()
    }
}

fn infer_font_family(font_file: &str) -> String {
    let lower = font_file.to_ascii_lowercase();
    if lower.contains("thsarabunnew") {
        return "TH Sarabun New".to_string();
    }
    if lower.contains("thsarabunpsk") {
        return "TH SarabunPSK".to_string();
    }
    if lower.contains("notosansthai") {
        return "Noto Sans Thai".to_string();
    }
    if lower.contains("freeserif") {
        return "FreeSerif".to_string();
    }
    if lower.contains("tahoma") {
        return "Tahoma".to_string();
    }
    Path::new(font_file)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("TH Sarabun New")
        .to_string()
}

#[allow(clippy::too_many_arguments)]
pub fn execute_dxf(
    manifest_path: &Path,
    output_path: &Path,
    storey: Option<&str>,
    sheet: Option<&str>,
    units: &str,
    font_file: &str,
    font_family: Option<&str>,
    scale: f64,
    no_hatch: bool,
    no_dims: bool,
    arch_only: bool,
    blocks_dir: Option<&Path>,
    grid_ext_mm: f64,
    dim_offset_1_mm: f64,
    dim_offset_2_mm: f64,
    arch_bg: &str,
    strict: bool,
) -> Result<(), String> {
    let t0 = Instant::now();

    if !manifest_path.exists() {
        return Err(format!("Manifest file not found: {}", manifest_path.display()));
    }

    let dxf_units = DxfUnits::from_str_loose(units)?;
    let arch_bg_mode = ArchBgMode::from_str_loose(arch_bg)?;
    let manifest = load_manifest(manifest_path)
        .map_err(|e| format!("Failed to parse manifest: {}", e))?;

    let diag_report = validate_manifest_with_options(&manifest, strict);
    if !diag_report.valid {
        for d in &diag_report.diagnostics {
            if d.level == DiagnosticLevel::Error {
                let elem_str = d.element.as_deref().map(|e| format!(" [{}]", e)).unwrap_or_default();
                eprintln!(
                    "{} [{}]{} ({}): {}",
                    "✖ ERROR".red().bold(),
                    d.code.bold(),
                    elem_str,
                    d.field.dimmed(),
                    d.message
                );
                eprintln!("    {} {}", "↳ Hint:".cyan(), d.hint);
            }
        }
        return Err(format!(
            "DXF export aborted: {} validation error(s) found.",
            diag_report.error_count
        ));
    }

    let resolved = resolve_manifest(&manifest);
    let prefix = sanitize_filename(&resolved.project_name);
    let opts = DxfOptions {
        units: dxf_units,
        font_file: font_file.to_string(),
        font_family: font_family
            .map(|s| s.to_string())
            .unwrap_or_else(|| infer_font_family(font_file)),
        scale: scale.max(1.0),
        include_hatches: !no_hatch,
        include_dimensions: !no_dims,
        arch_only,
        blocks_dir: blocks_dir.map(|p| p.to_path_buf()),
        grid_ext_mm: grid_ext_mm.max(0.0),
        dim_offset_1_mm: dim_offset_1_mm.max(0.0),
        dim_offset_2_mm: dim_offset_2_mm.max(dim_offset_1_mm.max(0.0)),
        arch_bg_mode,
        xref_prefix: Some(prefix),
        ..DxfOptions::default()
    };

    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!(
        "{} NATIVE DXF R2010 (AC1024 UTF-8) EXPORT: {}",
        "📐".green().bold(),
        resolved.project_name.bold().cyan()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );
    println!(
        "  • Engine         : {} (Zero-Python Pure Rust)",
        "Native Rust DXF Writer".green().bold()
    );
    println!(
        "  • Font Style     : {} ({} / {})",
        opts.text_style_name.cyan(),
        opts.font_file.bold(),
        opts.font_family.dimmed()
    );
    println!(
        "  • Units / Scale  : {} / 1:{:.0}",
        units.to_ascii_lowercase().bold(),
        opts.scale
    );
    println!(
        "  • Arch BG Mode   : {}",
        opts.arch_bg_mode.as_str().cyan().bold()
    );

    if let Some(sheet_id) = sheet {
        if sheet_id.trim().eq_ignore_ascii_case("all") {
            let out_dir = if output_path
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("dxf"))
                .unwrap_or(false)
            {
                output_path.parent().unwrap_or_else(|| Path::new("."))
            } else {
                output_path
            };
            fs::create_dir_all(out_dir)
                .map_err(|e| format!("Failed to create output directory {}: {}", out_dir.display(), e))?;
            if opts.arch_bg_mode == ArchBgMode::Xref {
                for is_f2 in [false, true] {
                    let (lbl, fname, bg) = compile_arch_bg_to_dxf(&resolved, is_f2, &opts);
                    let bg_path = out_dir.join(&fname);
                    fs::write(&bg_path, &bg.dxf_content)
                        .map_err(|e| format!("Failed to write XREF {}: {}", bg_path.display(), e))?;
                    println!(
                        "  • [XREF {}] {} -> {} (walls: {}, cols: {}, openings: {})",
                        lbl.bold().yellow(),
                        bg.title_en,
                        bg_path.display().to_string().cyan(),
                        bg.stats.walls,
                        bg.stats.columns,
                        bg.stats.openings,
                    );
                }
            }
            let prefix = sanitize_filename(&resolved.project_name);
            for res in compile_default_sheets_to_dxf(&resolved, &opts) {
                let file_path = out_dir.join(format!("{}_{}.dxf", prefix, sanitize_filename(&res.sheet_id)));
                fs::write(&file_path, &res.dxf_content)
                    .map_err(|e| format!("Failed to write {}: {}", file_path.display(), e))?;
                println!(
                    "  • [{}] {} -> {} (walls: {}, cols: {}, beams: {}, slabs: {}, footings: {}, roofs: {}, dims: {}, wipeouts: {})",
                    res.sheet_id.bold().green(),
                    res.title_en,
                    file_path.display().to_string().cyan(),
                    res.stats.walls,
                    res.stats.columns,
                    res.stats.beams,
                    res.stats.slabs,
                    res.stats.footings,
                    res.stats.roofs,
                    res.stats.dimensions,
                    res.stats.wipeouts,
                );
            }
        } else {
            let res = compile_sheet_to_dxf(&resolved, sheet_id, &opts)?;
            let out_file = if output_path
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("dxf"))
                .unwrap_or(false)
            {
                output_path.to_path_buf()
            } else {
                fs::create_dir_all(output_path)
                    .map_err(|e| format!("Failed to create output directory: {}", e))?;
                let prefix = sanitize_filename(&resolved.project_name);
                output_path.join(format!("{}_{}.dxf", prefix, sanitize_filename(&res.sheet_id)))
            };
            if let Some(parent) = out_file.parent() {
                if !parent.as_os_str().is_empty() {
                    fs::create_dir_all(parent)
                        .map_err(|e| format!("Failed to create output directory: {}", e))?;
                }
            }
            if opts.arch_bg_mode == ArchBgMode::Xref {
                let su = res.sheet_id.trim().to_ascii_uppercase();
                let is_mep_or_rcp = matches!(
                    su.as_str(),
                    "A-121" | "A-122" | "E-101" | "E-102" | "E-111" | "E-112"
                        | "SN-111" | "SN-112" | "SN-121" | "SN-122" | "AC-101" | "AC-102"
                );
                if is_mep_or_rcp {
                    let is_f2 = matches!(
                        su.as_str(),
                        "A-122" | "E-102" | "E-112" | "SN-112" | "SN-122" | "AC-102"
                    );
                    let (lbl, fname, bg) = compile_arch_bg_to_dxf(&resolved, is_f2, &opts);
                    let out_dir = out_file.parent().unwrap_or_else(|| Path::new("."));
                    let bg_path = out_dir.join(&fname);
                    fs::write(&bg_path, &bg.dxf_content)
                        .map_err(|e| format!("Failed to write XREF {}: {}", bg_path.display(), e))?;
                    println!(
                        "  • [XREF {}] {} -> {} (walls: {}, cols: {}, openings: {})",
                        lbl.bold().yellow(),
                        bg.title_en,
                        bg_path.display().to_string().cyan(),
                        bg.stats.walls,
                        bg.stats.columns,
                        bg.stats.openings,
                    );
                }
            }
            fs::write(&out_file, &res.dxf_content)
                .map_err(|e| format!("Failed to write {}: {}", out_file.display(), e))?;
            println!(
                "  • [{}] {} -> {} (walls: {}, cols: {}, beams: {}, slabs: {}, footings: {}, roofs: {}, dims: {}, wipeouts: {})",
                res.sheet_id.bold().green(),
                res.title_en,
                out_file.display().to_string().cyan(),
                res.stats.walls,
                res.stats.columns,
                res.stats.beams,
                res.stats.slabs,
                res.stats.footings,
                res.stats.roofs,
                res.stats.dimensions,
                res.stats.wipeouts,
            );
        }
    } else if let Some(st_id) = storey {
        if !resolved.storeys.is_empty() && !resolved.storeys.iter().any(|s| s.id == st_id) {
            let valid: Vec<&str> = resolved.storeys.iter().map(|s| s.id.as_str()).collect();
            return Err(format!(
                "Storey '{}' not found in manifest. Available storeys: {}",
                st_id,
                valid.join(", ")
            ));
        }
        let out_file = if output_path
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("dxf"))
            .unwrap_or(false)
        {
            output_path.to_path_buf()
        } else {
            fs::create_dir_all(output_path)
                .map_err(|e| format!("Failed to create output directory: {}", e))?;
            let prefix = sanitize_filename(&resolved.project_name);
            output_path.join(format!("{}_{}.dxf", prefix, sanitize_filename(st_id)))
        };

        if let Some(parent) = out_file.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)
                    .map_err(|e| format!("Failed to create output directory: {}", e))?;
            }
        }

        let res = compile_storey_to_dxf(&resolved, st_id, &opts);
        fs::write(&out_file, &res.dxf_content)
            .map_err(|e| format!("Failed to write {}: {}", out_file.display(), e))?;

        println!(
            "  • [{}] {} -> {} (walls: {}, cols: {}, beams: {}, openings: {}, rooms: {}, dims: {})",
            res.stats.storey_id.bold().green(),
            res.stats.storey_name,
            out_file.display().to_string().cyan(),
            res.stats.walls,
            res.stats.columns,
            res.stats.beams,
            res.stats.openings,
            res.stats.spaces,
            res.stats.dimensions,
        );
    } else {
        // Default: 1 storey = 1 standalone .dxf file in output directory
        let out_dir = if output_path
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.eq_ignore_ascii_case("dxf"))
            .unwrap_or(false)
        {
            output_path.parent().unwrap_or_else(|| Path::new("."))
        } else {
            output_path
        };

        fs::create_dir_all(out_dir)
            .map_err(|e| format!("Failed to create output directory {}: {}", out_dir.display(), e))?;

        let prefix = sanitize_filename(&resolved.project_name);
        let outputs = compile_all_storeys_to_dxf(&resolved, &opts);
        for res in &outputs {
            let file_path = out_dir.join(format!(
                "{}_{}.dxf",
                prefix,
                sanitize_filename(&res.storey_id)
            ));
            fs::write(&file_path, &res.dxf_content)
                .map_err(|e| format!("Failed to write {}: {}", file_path.display(), e))?;

            println!(
                "  • [{}] {} -> {} (walls: {}, cols: {}, beams: {}, openings: {}, rooms: {}, dims: {})",
                res.stats.storey_id.bold().green(),
                res.stats.storey_name,
                file_path.display().to_string().cyan(),
                res.stats.walls,
                res.stats.columns,
                res.stats.beams,
                res.stats.openings,
                res.stats.spaces,
                res.stats.dimensions,
            );
        }
    }

    let elapsed = t0.elapsed();
    println!(
        "{}",
        "-------------------------------------------------------------------------".dimmed()
    );
    println!(
        "Exported in {}{}",
        format!("{:.2?}", elapsed).bold().green(),
        " (Rust Micro-Core -> Ready for CADCraft)".dimmed()
    );
    println!(
        "{}",
        "=========================================================================".dimmed()
    );

    Ok(())
}
