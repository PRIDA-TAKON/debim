// Dedicated Architectural Background Underlay module for MEP & RCP DXF sheets.
//
// Used by `A-121/122`, `E-101/102`, `E-111/112`, `SN-111/112`, `SN-121/122`, and `AC-101/102`.
// Brings over the COMPLETE architectural floor plan from `crate::dxf_writer::render_storey_entities`
// (including ALL text, room labels, opening bubbles, stairs, furniture, sanitary fixtures,
// hatches, and `WIPEOUT`s), and recolors every background entity to uniform gray (ACI 8, 0.09mm)
// so it prints lightly behind the MEP layers.
//
// Editing this single file updates the architectural underlay across all 12 MEP/RCP sheets.

/// Uniform ACI color used for all architectural background entities under MEP plans (gray ACI 8).
const ARCH_BG_GRAY_ACI: i32 = 8;
/// Uniform thin lineweight (1/100 mm) for architectural background entities (`9` = 0.09 mm).
const ARCH_BG_LINEWEIGHT: i32 = 9;

/// Overrides color (`62`) and lineweight (`370`) on every DXF entity in `raw_entities`
/// so the entire architectural underlay plots in a single light gray tone behind MEP layers.
/// Preserves layer names, geometry, text, and `WIPEOUT` entities untouched.
fn recolor_entities_to_gray(raw_entities: &str, aci: i32, lineweight: i32) -> String {
    let mut lines = raw_entities.lines();
    let mut out = String::with_capacity(raw_entities.len() + raw_entities.len() / 8);
    let mut current_entity = String::new();
    let mut skip_override = false;
    let mut injected = false;

    while let (Some(code_line), Some(val_line)) = (lines.next(), lines.next()) {
        let code = code_line.trim();
        let val = val_line.trim();

        if code == "0" {
            current_entity.clear();
            current_entity.push_str(val);
            skip_override = matches!(val, "WIPEOUT" | "ENDBLK" | "SEQEND");
            injected = false;
            let _ = writeln!(out, "{}\n{}", code_line, val_line);
            continue;
        }

        // Strip any existing explicit color (62) or lineweight (370) so our override is unique
        if !skip_override && matches!(code, "62" | "370") {
            continue;
        }

        let _ = writeln!(out, "{}\n{}", code_line, val_line);

        // Inject uniform gray color (62) & thin lineweight (370) right after the layer code (8)
        if !skip_override && !injected && code == "8" && !current_entity.is_empty() {
            pair_i(&mut out, 62, aci);
            pair_i(&mut out, 370, lineweight);
            injected = true;
        }
    }

    out
}

/// Builds the relative filename used for an external DXF XREF architectural background.
pub fn arch_bg_xref_filename(opts: &DxfOptions, project_name: &str, storey_label: &str) -> String {
    let raw_prefix = opts.xref_prefix.as_deref().unwrap_or(project_name);
    let mut prefix = String::with_capacity(raw_prefix.len());
    let mut prev_us = false;
    for c in raw_prefix.chars() {
        let bad = matches!(
            c,
            '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*' | '(' | ')' | '[' | ']'
        ) || c.is_control()
            || c.is_whitespace();
        if bad {
            if !prev_us && !prefix.is_empty() {
                prefix.push('_');
                prev_us = true;
            }
        } else {
            prefix.push(c);
            prev_us = c == '_';
        }
    }
    let clean_prefix = prefix.trim_matches('_');
    let clean_prefix = if clean_prefix.is_empty() { "project" } else { clean_prefix };
    format!("{}_ARCH_{}.dxf", clean_prefix, storey_label.to_ascii_uppercase())
}

/// Emits the COMPLETE architectural floor-plan background for MEP / RCP sheets by reusing
/// `render_storey_entities` (keeping ALL text, labels, columns/walls/openings/roofs `WIPEOUT`s,
/// hatches, stairs, furniture, and sanitary fixtures) recolored to uniform gray (ACI 8, 0.09mm):
/// - `Inline`: draws directly in Model Space before MEP entities (MEP always on top).
/// - `Block`: embeds a DXF `BLOCK` named `ARCH_BG_<STOREY>` and inserts it at `(0,0)` on `A-XREF-INS`.
/// - `Xref`: registers an external DXF `BLOCK_RECORD` + `BLOCK` (`70 = 4`, group code `1` = relative path) and inserts it at `(0,0)`.
#[allow(clippy::too_many_arguments)]
pub(super) fn emit_arch_bg_for_storey(
    entities: &mut String,
    custom_blocks: &mut Vec<CustomBlockDef>,
    hgen: &mut HandleGen,
    ms_owner: &str,
    resolved: &ResolvedManifest,
    target_storey: &str,
    storey_label: &str,
    _include_columns: bool,
    _include_room_labels: bool,
    _u: f64,
    opts: &DxfOptions,
    _anno_scale: f64,
    bbox: &mut BBox2D,
    stats: &mut DxfSheetStats,
) {
    let mut bg_dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut bg_dim_counter = 0usize;
    let apply_stats = |stats: &mut DxfSheetStats, st: DxfStoreyStats| {
        stats.walls += st.walls;
        stats.columns += st.columns;
        stats.openings += st.openings;
        stats.spaces += st.spaces;
        stats.slabs += st.slabs;
        stats.roofs += st.roofs;
        stats.stairs += st.stairs;
    };

    match opts.arch_bg_mode {
        ArchBgMode::Inline => {
            let mut body = String::with_capacity(65536);
            let st = crate::dxf_writer::render_storey_entities(
                resolved,
                target_storey,
                opts,
                hgen,
                ms_owner,
                &mut body,
                &mut bg_dim_blocks,
                &mut bg_dim_counter,
                bbox,
                true,
                true,
            );
            apply_stats(stats, st);
            entities.push_str(&recolor_entities_to_gray(&body, ARCH_BG_GRAY_ACI, ARCH_BG_LINEWEIGHT));
        }
        ArchBgMode::Block => {
            let block_name = format!("ARCH_BG_{}", storey_label.to_ascii_uppercase());
            let br_h = hgen.alloc();
            let mut body = String::with_capacity(65536);
            let st = crate::dxf_writer::render_storey_entities(
                resolved,
                target_storey,
                opts,
                hgen,
                &br_h,
                &mut body,
                &mut bg_dim_blocks,
                &mut bg_dim_counter,
                bbox,
                true,
                true,
            );
            apply_stats(stats, st);
            custom_blocks.push(CustomBlockDef {
                name: block_name.clone(),
                block_record_handle: br_h,
                flags: 0,
                xref_path: String::new(),
                body: recolor_entities_to_gray(&body, ARCH_BG_GRAY_ACI, ARCH_BG_LINEWEIGHT),
            });
            write_insert(entities, hgen, ms_owner, "A-XREF-INS", &block_name, 0.0, 0.0, 1.0, 1.0, 0.0);
        }
        ArchBgMode::Xref => {
            let block_name = format!("ARCH_BG_{}", storey_label.to_ascii_uppercase());
            let xref_path = arch_bg_xref_filename(opts, &resolved.project_name, storey_label);
            let br_h = hgen.alloc();
            custom_blocks.push(CustomBlockDef {
                name: block_name.clone(),
                block_record_handle: br_h,
                flags: 4,
                xref_path,
                body: String::new(),
            });
            let mut scratch = String::new();
            let mut scratch_hgen = HandleGen::new(0x9000);
            let st = crate::dxf_writer::render_storey_entities(
                resolved,
                target_storey,
                opts,
                &mut scratch_hgen,
                "1F",
                &mut scratch,
                &mut bg_dim_blocks,
                &mut bg_dim_counter,
                bbox,
                true,
                true,
            );
            apply_stats(stats, st);
            write_insert(entities, hgen, ms_owner, "A-XREF-INS", &block_name, 0.0, 0.0, 1.0, 1.0, 0.0);
        }
    }
}

/// Compiles a standalone architectural floor-plan DXF intended to be attached as an XREF
/// (`<project>_ARCH_FL1.dxf`, `<project>_ARCH_FL2.dxf`) by MEP & RCP sheets — complete
/// `A-101`/`A-102` geometry + ALL text, recolored to uniform gray (ACI 8, 0.09mm).
pub fn compile_arch_bg_to_dxf(
    resolved: &ResolvedManifest,
    is_f2: bool,
    opts: &DxfOptions,
) -> (String, String, DxfSheetOutput) {
    let (target_st, _, _) = pick_target_storey_id(resolved, is_f2);
    let storey_label = if is_f2 { "FL2" } else { "FL1" };
    let filename = arch_bg_xref_filename(opts, &resolved.project_name, storey_label);

    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);
    let mut hgen = HandleGen::new(0x100);
    let handles = DxfDocHandles::new(&mut hgen);
    let owner = &handles.model_space_br_h;
    let mut bbox = BBox2D::new();
    let mut raw_entities = String::with_capacity(65536);
    let mut bg_dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut bg_dim_counter = 0usize;
    let mut stats = DxfSheetStats {
        sheet_id: format!("ARCH_{}", storey_label),
        ..DxfSheetStats::default()
    };

    let st = crate::dxf_writer::render_storey_entities(
        resolved,
        &target_st,
        opts,
        &mut hgen,
        owner,
        &mut raw_entities,
        &mut bg_dim_blocks,
        &mut bg_dim_counter,
        &mut bbox,
        true,
        true,
    );
    stats.walls = st.walls;
    stats.columns = st.columns;
    stats.openings = st.openings;
    stats.spaces = st.spaces;
    stats.slabs = st.slabs;
    stats.roofs = st.roofs;
    stats.stairs = st.stairs;

    let entities = recolor_entities_to_gray(&raw_entities, ARCH_BG_GRAY_ACI, ARCH_BG_LINEWEIGHT);
    let dxf_content = assemble_dxf_document(opts, &mut hgen, &handles, &bbox, &entities, &[], anno_scale);
    let out = DxfSheetOutput {
        sheet_id: format!("ARCH_{}", storey_label),
        title_th: format!("แปลนพื้นสถาปัตย์อ้างอิง {}", storey_label),
        title_en: format!("ARCHITECTURAL XREF BACKGROUND {}", storey_label),
        dxf_content,
        stats,
    };
    (storey_label.to_string(), filename, out)
}
