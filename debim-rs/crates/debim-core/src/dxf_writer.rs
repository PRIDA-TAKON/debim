//! Pure-Rust Native DXF R2010 (`AC1024`) UTF-8 Floor-Plan Writer for `debim-core`.
//!
//! Emits clean, CAD-native, editable 2D architectural floor plans (1 storey = 1 `.dxf` file)
//! with TrueType (`.ttf`) Thai/Unicode font support tailored for CADCraft and standard CAD editors.

use crate::spatial::ResolvedManifest;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fmt::Write;

/// Output unit system for DXF coordinates and `$INSUNITS`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum DxfUnits {
    /// Millimeters (`$INSUNITS = 4`, scale = 1000.0 from meters).
    Mm,
    /// Meters (`$INSUNITS = 6`, scale = 1.0).
    M,
}

impl DxfUnits {
    pub fn scale_from_meters(self) -> f64 {
        match self {
            DxfUnits::Mm => 1000.0,
            DxfUnits::M => 1.0,
        }
    }

    pub fn insunits_code(self) -> i32 {
        match self {
            DxfUnits::Mm => 4,
            DxfUnits::M => 6,
        }
    }

    pub fn dim_decimals(self) -> i32 {
        match self {
            DxfUnits::Mm => 0,
            DxfUnits::M => 2,
        }
    }

    pub fn from_str_loose(s: &str) -> Result<Self, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "mm" | "millimeter" | "millimeters" => Ok(DxfUnits::Mm),
            "m" | "meter" | "meters" | "metre" | "metres" => Ok(DxfUnits::M),
            other => Err(format!("Unsupported DXF units '{}'. Use 'mm' or 'm'.", other)),
        }
    }
}

/// Architectural floor-plan background mode for MEP & RCP sheets
/// (`A-121/122`, `E-101/102`, `E-111/112`, `SN-111/112`, `SN-121/122`, `AC-101/102`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ArchBgMode {
    /// Draw simplified architectural shell entities directly in Model Space (legacy inline mode).
    Inline,
    /// Embed the architectural floor plan as an internal DXF `BLOCK` (`ARCH_BG_FL1` / `ARCH_BG_FL2`)
    /// on halftone `A-XREF-*` layers and place an `INSERT` at `(0, 0)` on `A-XREF-INS`.
    #[default]
    Block,
    /// Reference an external DXF floor-plan file (`<prefix>_ARCH_FL1.dxf` / `<prefix>_ARCH_FL2.dxf`)
    /// via a DXF XREF `BLOCK_RECORD` + `BLOCK` (`70 = 4`, group code `1` = relative path)
    /// and place an `INSERT` at `(0, 0)` on `A-XREF-INS`.
    Xref,
}

impl ArchBgMode {
    pub fn from_str_loose(s: &str) -> Result<Self, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "inline" => Ok(ArchBgMode::Inline),
            "block" | "embed" | "embedded" => Ok(ArchBgMode::Block),
            "xref" | "external" => Ok(ArchBgMode::Xref),
            other => Err(format!(
                "Unsupported --arch-bg mode '{}'. Use 'inline', 'block', or 'xref'.",
                other
            )),
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            ArchBgMode::Inline => "inline",
            ArchBgMode::Block => "block",
            ArchBgMode::Xref => "xref",
        }
    }
}

/// Configuration options for native DXF R2010 generation.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DxfOptions {
    /// Output drawing units (`Mm` default for architectural CAD).
    pub units: DxfUnits,
    /// TrueType font file name written to the `STYLE` table (e.g. `THSarabunNew.ttf`).
    pub font_file: String,
    /// Font family name stored in `ACAD` XDATA for TrueType resolution (e.g. `TH Sarabun New`).
    pub font_family: String,
    /// Text style name referenced by `TEXT`, `MTEXT`, and `DIMSTYLE`.
    pub text_style_name: String,
    /// Architectural drawing scale denominator (default `100` for 1:100).
    pub scale: f64,
    /// Include solid/pattern hatches for columns and walls.
    pub include_hatches: bool,
    /// Include linear grid dimensions (`DIMENSION` entities with pre-rendered blocks).
    pub include_dimensions: bool,
    /// Omit structural slab/beam overlays (`S-SLAB`, `S-BEAM`) for clean architectural floor plans.
    pub arch_only: bool,
    /// Optional directory containing external DXF block files (`<fixture_type>.dxf` or `<tag>.dxf`) overriding built-in procedural symbols.
    pub blocks_dir: Option<std::path::PathBuf>,
    /// Grid line extension beyond outer grid axes in mm at 1:100 (default `1500.0`, scaled by `anno_scale`).
    pub grid_ext_mm: f64,
    /// Inner (bay) grid dimension line offset from outer grid axis in mm at 1:100 (default `1125.0`, scaled by `anno_scale`).
    pub dim_offset_1_mm: f64,
    /// Outer (overall) grid dimension line offset from outer grid axis in mm at 1:100 (default `2175.0`, scaled by `anno_scale`).
    pub dim_offset_2_mm: f64,
    /// Architectural background mode for MEP & RCP sheets (`inline`, `block`, or `xref`).
    pub arch_bg_mode: ArchBgMode,
    /// Optional filename prefix used to build relative XREF paths (`<prefix>_ARCH_FL1.dxf`).
    pub xref_prefix: Option<String>,
}

impl Default for DxfOptions {
    fn default() -> Self {
        Self {
            units: DxfUnits::Mm,
            font_file: "THSarabunNew.ttf".to_string(),
            font_family: "TH Sarabun New".to_string(),
            text_style_name: "THAI_STD".to_string(),
            scale: 100.0,
            include_hatches: true,
            include_dimensions: true,
            arch_only: false,
            blocks_dir: None,
            grid_ext_mm: 1500.0,
            dim_offset_1_mm: 1125.0,
            dim_offset_2_mm: 2175.0,
            arch_bg_mode: ArchBgMode::Block,
            xref_prefix: None,
        }
    }
}

/// Layer definition for DXF `LAYER` table.
#[derive(Debug, Clone)]
struct LayerDef {
    name: &'static str,
    color: i32,
    linetype: &'static str,
    /// Lineweight in 1/100 mm (e.g. 50 = 0.50mm, 25 = 0.25mm, 18 = 0.18mm).
    lineweight: i32,
}

const STANDARD_LAYERS: &[LayerDef] = &[
    LayerDef { name: "0", color: 7, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "A-GRID", color: 8, linetype: "CENTER", lineweight: 18 },
    LayerDef { name: "A-WALL", color: 7, linetype: "CONTINUOUS", lineweight: 35 },
    LayerDef { name: "A-CURTAIN", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "S-COLS", color: 1, linetype: "CONTINUOUS", lineweight: 50 },
    LayerDef { name: "S-BEAM", color: 3, linetype: "DASHED", lineweight: 25 },
    LayerDef { name: "S-SLAB", color: 9, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-SLAB", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "S-FOOTING", color: 5, linetype: "DASHED", lineweight: 25 },
    LayerDef { name: "A-ROOF", color: 30, linetype: "DASHED", lineweight: 18 },
    LayerDef { name: "A-GUTTER", color: 4, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-RAIL", color: 4, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-STAIR", color: 7, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "A-DOOR-WIND", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "ID-FURN", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "SN-FIXT", color: 5, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-HATCH", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "A-ANNO-TEXT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-ANNO-DIMS", color: 6, linetype: "CONTINUOUS", lineweight: 18 },
    // Structural sheet layers (S-101)
    LayerDef { name: "S-GRID", color: 8, linetype: "CENTER", lineweight: 15 },
    LayerDef { name: "S-FNDN", color: 5, linetype: "CONTINUOUS", lineweight: 35 },
    LayerDef { name: "S-PILE", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "S-ANNO-TEXT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "S-ANNO-DIMS", color: 6, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "S-TRUSS", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "S-SOIL", color: 8, linetype: "CONTINUOUS", lineweight: 15 },
    LayerDef { name: "S-REBR", color: 1, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "S-STRS", color: 7, linetype: "CONTINUOUS", lineweight: 35 },
    // Ceiling & Electrical lighting/power layers (A-121/122, E-101..112)
    LayerDef { name: "A-CLNG", color: 8, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "E-LIGHT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "E-POWER", color: 1, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "E-WIRE", color: 3, linetype: "DASHED", lineweight: 18 },
    LayerDef { name: "E-PANEL", color: 6, linetype: "CONTINUOUS", lineweight: 35 },
    LayerDef { name: "E-DIAG", color: 7, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "E-ANNO-TEXT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "G-ANNO-TTLB", color: 7, linetype: "CONTINUOUS", lineweight: 25 },
    // Sanitary & Plumbing layers (SN-111..122)
    LayerDef { name: "SN-SUPPLY", color: 5, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "SN-DRAIN", color: 30, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "SN-VENT", color: 3, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "SN-STORM", color: 140, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "SN-ANNO-TEXT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    // HVAC / Air Conditioning layers (AC-101/102)
    LayerDef { name: "AC-EQUIP", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "AC-PIPE", color: 3, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "AC-COND", color: 5, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "AC-ANNO-TEXT", color: 2, linetype: "CONTINUOUS", lineweight: 18 },
    // Elevation & Section sheet layers (A-201..204, A-301/302)
    LayerDef { name: "A-ELEV-CUT", color: 7, linetype: "CONTINUOUS", lineweight: 35 },
    LayerDef { name: "A-ELEV", color: 7, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "A-ELEV-FINE", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "A-SECT-CUT", color: 7, linetype: "CONTINUOUS", lineweight: 50 },
    LayerDef { name: "A-SECT-BEYOND", color: 8, linetype: "CONTINUOUS", lineweight: 18 },
    LayerDef { name: "A-SECT-HATCH", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "A-TRUSS", color: 4, linetype: "CONTINUOUS", lineweight: 25 },
    LayerDef { name: "A-GL", color: 7, linetype: "CONTINUOUS", lineweight: 50 },
    LayerDef { name: "A-SOIL", color: 8, linetype: "CONTINUOUS", lineweight: 15 },
    // Architectural background halftone layers for MEP & RCP BLOCK/XREF underlays
    LayerDef { name: "A-XREF-WALL", color: 8, linetype: "CONTINUOUS", lineweight: 9 },
    LayerDef { name: "A-XREF-COLS", color: 8, linetype: "CONTINUOUS", lineweight: 13 },
    LayerDef { name: "A-XREF-OPEN", color: 9, linetype: "CONTINUOUS", lineweight: 9 },
    LayerDef { name: "A-XREF-HATCH", color: 9, linetype: "CONTINUOUS", lineweight: 5 },
    LayerDef { name: "A-XREF-TEXT", color: 9, linetype: "CONTINUOUS", lineweight: 9 },
    LayerDef { name: "A-XREF-INS", color: 8, linetype: "CONTINUOUS", lineweight: 9 },
];

#[path = "dxf_sheets.rs"]
mod dxf_sheets;
pub use dxf_sheets::*;

/// Summary statistics for a single exported storey DXF file.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DxfStoreyStats {
    pub storey_id: String,
    pub storey_name: String,
    pub elevation: f64,
    pub columns: usize,
    pub walls: usize,
    pub curtain_walls: usize,
    pub beams: usize,
    pub slabs: usize,
    pub openings: usize,
    pub spaces: usize,
    pub stairs: usize,
    pub furniture: usize,
    pub footings: usize,
    pub roofs: usize,
    pub dimensions: usize,
}

/// Output payload for a single storey's DXF file.
#[derive(Debug, Clone)]
pub struct DxfStoreyOutput {
    pub storey_id: String,
    pub storey_name: String,
    pub dxf_content: String,
    pub stats: DxfStoreyStats,
}

/// Helper to emit DXF group code + value pairs cleanly.
fn pair(out: &mut String, code: i32, val: &str) {
    let _ = writeln!(out, "{:>3}\n{}", code, val);
}

fn pair_i(out: &mut String, code: i32, val: i32) {
    let _ = writeln!(out, "{:>3}\n{}", code, val);
}

fn pair_f(out: &mut String, code: i32, val: f64) {
    // Normalize -0.0 to 0.0 for deterministic clean output
    let clean = if val.abs() < 1e-12 { 0.0 } else { val };
    let _ = writeln!(out, "{:>3}\n{:.6}", code, clean);
}

/// Deterministic hexadecimal handle allocator.
struct HandleGen {
    next: u64,
}

impl HandleGen {
    fn new(start: u64) -> Self {
        Self { next: start }
    }

    fn alloc(&mut self) -> String {
        let h = format!("{:X}", self.next);
        self.next += 1;
        h
    }

    fn seed(&self) -> String {
        format!("{:X}", self.next + 16)
    }
}

/// Tracks 2D bounding box in output drawing units.
struct BBox2D {
    min_x: f64,
    min_y: f64,
    max_x: f64,
    max_y: f64,
    initialized: bool,
}

impl BBox2D {
    fn new() -> Self {
        Self {
            min_x: 0.0,
            min_y: 0.0,
            max_x: 0.0,
            max_y: 0.0,
            initialized: false,
        }
    }

    fn include(&mut self, x: f64, y: f64) {
        if !self.initialized {
            self.min_x = x;
            self.max_x = x;
            self.min_y = y;
            self.max_y = y;
            self.initialized = true;
        } else {
            if x < self.min_x { self.min_x = x; }
            if x > self.max_x { self.max_x = x; }
            if y < self.min_y { self.min_y = y; }
            if y > self.max_y { self.max_y = y; }
        }
    }
}

/// Anonymous dimension block definition stored before emitting the BLOCKS section.
struct DimBlockDef {
    name: String,
    block_record_handle: String,
    body: String,
}

/// Embedded block or external reference (XREF) definition stored before emitting `BLOCK_RECORD` & `BLOCKS`.
struct CustomBlockDef {
    name: String,
    block_record_handle: String,
    /// DXF `BLOCK` group code `70`: `0` = embedded block, `4` = external reference (XREF).
    flags: i32,
    /// DXF `BLOCK` group code `1`: empty for embedded blocks, relative `.dxf` path for XREFs.
    xref_path: String,
    /// Pre-rendered entity body (empty for XREFs; entities must use `block_record_handle` as owner `330`).
    body: String,
}

/// Compiles every storey in `resolved` into its own standalone DXF R2010 file (1 storey = 1 DXF).
pub fn compile_all_storeys_to_dxf(
    resolved: &ResolvedManifest,
    opts: &DxfOptions,
) -> Vec<DxfStoreyOutput> {
    if resolved.storeys.is_empty() {
        // Fallback: single default storey "L1"
        return vec![compile_storey_to_dxf(resolved, "L1", opts)];
    }

    resolved
        .storeys
        .iter()
        .map(|st| compile_storey_to_dxf(resolved, &st.id, opts))
        .collect()
}

/// Renders a storey's complete architectural entities into `out_entities` (with `WIPEOUT`s on
/// wall junctions, doors/windows, columns, and roofs). When `is_mep_bg` is `true`, omits only
/// floor/wall finish codes (`F:...`, Finish Legend), arch sheet keys, and duplicate grid lines
/// (MEP/RCP sheets emit grids/dims and MEP overlays on top).
#[allow(clippy::too_many_arguments)]
fn render_storey_entities(
    resolved: &ResolvedManifest,
    storey_id: &str,
    opts: &DxfOptions,
    mut hgen: &mut HandleGen,
    owner: &str,
    out_entities: &mut String,
    out_dim_blocks: &mut Vec<DimBlockDef>,
    out_dim_counter: &mut usize,
    out_bbox: &mut BBox2D,
    is_mep_bg: bool,
    include_room_labels: bool,
) -> DxfStoreyStats {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);

    let storey_info = resolved.storeys.iter().find(|s| s.id == storey_id);
    let storey_name = storey_info
        .map(|s| if s.name.is_empty() { s.id.clone() } else { s.name.clone() })
        .unwrap_or_else(|| storey_id.to_string());
    let storey_elev = storey_info.map(|s| s.elevation).unwrap_or(0.0);

    let model_space_br_h = owner.to_string();
    let mut entities = std::mem::take(out_entities);
    let mut dim_blocks = std::mem::take(out_dim_blocks);
    let mut dim_counter = *out_dim_counter;
    let mut bbox = BBox2D {
        min_x: out_bbox.min_x,
        min_y: out_bbox.min_y,
        max_x: out_bbox.max_x,
        max_y: out_bbox.max_y,
        initialized: out_bbox.initialized,
    };

    let mut stats = DxfStoreyStats {
        storey_id: storey_id.to_string(),
        storey_name: storey_name.clone(),
        elevation: storey_elev,
        columns: 0,
        walls: 0,
        curtain_walls: 0,
        beams: 0,
        slabs: 0,
        openings: 0,
        spaces: 0,
        stairs: 0,
        furniture: 0,
        footings: 0,
        roofs: 0,
        dimensions: 0,
    };

    // -----------------------------------------------------------------------
    // 1. GRIDS (Cartesian + sub_grids + Radial) & GRID DIMENSIONS
    // -----------------------------------------------------------------------
    let axes_x = &resolved.grids.axes_x;
    let axes_y = &resolved.grids.axes_y;

    let bubble_r = 350.0 * anno_scale;
    let bubble_text_h = 250.0 * anno_scale;
    let grid_ext = opts.grid_ext_mm.max(0.0) * anno_scale;
    let dim_off_1 = opts.dim_offset_1_mm.max(0.0) * anno_scale;
    let dim_off_2 = opts.dim_offset_2_mm.max(opts.dim_offset_1_mm.max(0.0)) * anno_scale;

    let mut xs: Vec<(String, f64)> = Vec::new();
    let mut ys: Vec<(String, f64)> = Vec::new();
    let mut grid_bounds: Option<(f64, f64, f64, f64)> = None;

    if !axes_x.is_empty() && !axes_y.is_empty() {
        xs = axes_x.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
        ys = axes_y.iter().map(|(k, &v)| (k.clone(), v * u)).collect();
        xs.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        ys.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

        let min_x = xs.first().unwrap().1;
        let max_x = xs.last().unwrap().1;
        let min_y = ys.first().unwrap().1;
        let max_y = ys.last().unwrap().1;
        grid_bounds = Some((min_x, max_x, min_y, max_y));
        // (Grid lines, bubbles, and linear grid dimensions emitted after ROOFS in section 9c so roof WIPEOUT never hides them)
    }

    // Radial grids
    if let Some((origin, axes_r, axes_theta)) = resolved.grids.merged_radial() {
        emit_radial_grid(&mut entities, &mut hgen, &model_space_br_h, origin, &axes_r, &axes_theta, u, grid_ext, &mut bbox);
    }
    for rg in resolved.grids.radial_grids.values() {
        let axes_r = rg.resolved_axes_r(None);
        let axes_theta = rg.resolved_axes_theta(None);
        emit_radial_grid(&mut entities, &mut hgen, &model_space_br_h, rg.origin, &axes_r, &axes_theta, u, grid_ext, &mut bbox);
    }

    // -----------------------------------------------------------------------
    // 2. SLABS (S-SLAB for structural, A-SLAB for architectural exterior/steps)
    // -----------------------------------------------------------------------
    if !opts.arch_only {
        for slab in &resolved.slabs {
            if slab.storey != storey_id || slab.boundary.len() < 3 {
                continue;
            }
            let pts: Vec<(f64, f64)> = slab.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect();
            for &(x, y) in &pts {
                bbox.include(x, y);
            }
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "S-SLAB", &pts, true);
            stats.slabs += 1;
        }
    } else {
        let is_first_floor = storey_id.eq_ignore_ascii_case("FL1") || storey_id.eq_ignore_ascii_case("L1");
        for slab in &resolved.slabs {
            if slab.boundary.len() < 3 {
                continue;
            }
            let tag_u = slab.tag.to_ascii_uppercase();
            if tag_u.starts_with("STR-") || tag_u.contains("ROAD") {
                continue;
            }
            let same_storey = slab.storey == storey_id;
            let ground_ext_for_fl1 = is_first_floor
                && slab.storey.eq_ignore_ascii_case("Ground")
                && (tag_u.contains("PARK")
                    || tag_u.contains("APRON")
                    || tag_u.contains("STEP")
                    || tag_u.contains("PORCH")
                    || tag_u.contains("REAR"));
            if !same_storey && !ground_ext_for_fl1 {
                continue;
            }
            let is_arch_ext = tag_u.contains("PARK")
                || tag_u.contains("APRON")
                || tag_u.contains("STEP")
                || tag_u.contains("PORCH")
                || tag_u.contains("REAR")
                || tag_u.contains("BALC");
            if !is_arch_ext {
                continue;
            }
            let pts: Vec<(f64, f64)> = slab.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect();
            for &(x, y) in &pts {
                bbox.include(x, y);
            }
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-SLAB", &pts, true);
            stats.slabs += 1;
        }
    }

    // -----------------------------------------------------------------------
    // 3. FOOTINGS (S-FOOTING)
    // -----------------------------------------------------------------------
    for ft in &resolved.footings {
        if ft.storey != storey_id {
            continue;
        }
        let pts: Vec<(f64, f64)> = if ft.boundary.len() >= 3 {
            ft.boundary.iter().map(|p| (p[0] * u, p[1] * u)).collect()
        } else {
            rect_corners(ft.position[0] * u, ft.position[1] * u, ft.width * u, ft.depth * u, 0.0)
        };
        for &(x, y) in &pts {
            bbox.include(x, y);
        }
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "S-FOOTING", &pts, true);
        stats.footings += 1;
    }

    // (ROOFS moved to section 9b after Columns so gable roofs mask lower carport columns/walls)

    // -----------------------------------------------------------------------
    // 5. BEAMS OVERHEAD (S-BEAM)
    // -----------------------------------------------------------------------
    if !opts.arch_only {
        for beam in &resolved.beams {
            if beam.storey != storey_id {
                continue;
            }
            let x1 = beam.start[0] * u;
            let y1 = beam.start[1] * u;
            let x2 = beam.end[0] * u;
            let y2 = beam.end[1] * u;
            bbox.include(x1, y1);
            bbox.include(x2, y2);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "S-BEAM", x1, y1, x2, y2);
            stats.beams += 1;
        }
    }

    // -----------------------------------------------------------------------
    // 6. WALLS (A-WALL) & WALL HATCHES (A-HATCH)
    // -----------------------------------------------------------------------
    let mut wall_lookup: HashMap<&str, &crate::spatial::ResolvedWall> = HashMap::new();
    for wall in &resolved.walls {
        if wall.storey != storey_id {
            continue;
        }
        // Skip thin horizontal gable siding planks / trim boards in floor-plan cut plane
        if wall.height < 0.50 || wall.tag.to_ascii_uppercase().contains("SIDING") {
            continue;
        }
        wall_lookup.insert(wall.tag.as_str(), wall);
        let t = wall.thickness.max(0.05) * u;

        if wall.is_curved {
            if let (Some(center), Some(radius), Some(a0), Some(sweep)) =
                (wall.arc_center, wall.arc_radius, wall.arc_start_angle, wall.arc_sweep_rad)
            {
                let cx = center[0] * u;
                let cy = center[1] * u;
                let r = radius * u;
                let r_out = r + 0.5 * t;
                let r_in = (r - 0.5 * t).max(0.005 * u);
                let a1 = a0 + sweep;
                let bulge = (sweep / 4.0).tan();

                let p_out_s = (cx + r_out * a0.cos(), cy + r_out * a0.sin());
                let p_out_e = (cx + r_out * a1.cos(), cy + r_out * a1.sin());
                let p_in_e = (cx + r_in * a1.cos(), cy + r_in * a1.sin());
                let p_in_s = (cx + r_in * a0.cos(), cy + r_in * a0.sin());

                let bulged_pts = [
                    (p_out_s.0, p_out_s.1, bulge),
                    (p_out_e.0, p_out_e.1, 0.0),
                    (p_in_e.0, p_in_e.1, -bulge),
                    (p_in_s.0, p_in_s.1, 0.0),
                ];
                write_lwpolyline_bulged(&mut entities, &mut hgen, &model_space_br_h, "A-WALL", &bulged_pts, true);

                let footprint: Vec<(f64, f64)> = crate::spatial::arc_wall_footprint(
                    center,
                    radius,
                    a0,
                    sweep,
                    wall.thickness.max(0.05),
                    wall.arc_segments,
                )
                .into_iter()
                .map(|p| (p[0] * u, p[1] * u))
                .collect();
                for &(px, py) in &footprint {
                    bbox.include(px, py);
                }
                if opts.include_hatches {
                    write_solid_hatch(&mut entities, &mut hgen, &model_space_br_h, "A-HATCH", &footprint);
                }
                stats.walls += 1;
                continue;
            }
        }

        let x1 = wall.start[0] * u;
        let y1 = wall.start[1] * u;
        let x2 = wall.end[0] * u;
        let y2 = wall.end[1] * u;

        if let Some(pts) = segment_rect(x1, y1, x2, y2, t) {
            for &(px, py) in &pts {
                bbox.include(px, py);
            }
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-WALL", &pts, true);
            if opts.include_hatches {
                write_solid_hatch(&mut entities, &mut hgen, &model_space_br_h, "A-HATCH", &pts);
            }
            stats.walls += 1;
        }
    }

    // -----------------------------------------------------------------------
    // 7. CURTAIN WALLS (A-CURTAIN)
    // -----------------------------------------------------------------------
    for cw in &resolved.curtain_walls {
        if cw.storey != storey_id {
            continue;
        }
        let x1 = cw.start[0] * u;
        let y1 = cw.start[1] * u;
        let x2 = cw.end[0] * u;
        let y2 = cw.end[1] * u;
        let t = cw.thickness.max(0.05) * u;
        if let Some(pts) = segment_rect(x1, y1, x2, y2, t) {
            for &(px, py) in &pts {
                bbox.include(px, py);
            }
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-CURTAIN", &pts, true);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-CURTAIN", x1, y1, x2, y2);
            stats.curtain_walls += 1;
        }
    }

    // -----------------------------------------------------------------------
    // 7b. WALL-TO-WALL JUNCTION CAPS (A-WALL) — WIPEOUT + min-thickness square
    // -----------------------------------------------------------------------
    {
        let mut wall_segs: Vec<(f64, f64, f64, f64, f64)> = Vec::new();
        for wall in &resolved.walls {
            if wall.storey != storey_id || wall.is_curved {
                continue;
            }
            let tag_u = wall.tag.to_ascii_uppercase();
            if wall.height < 0.50 || tag_u.contains("SIDING") {
                continue;
            }
            let t = wall.thickness.max(0.05) * u;
            wall_segs.push((wall.start[0] * u, wall.start[1] * u, wall.end[0] * u, wall.end[1] * u, t));
        }
        let mut junctions: Vec<(f64, f64, f64)> = Vec::new();
        for i in 0..wall_segs.len() {
            let (x1, y1, x2, y2, t1) = wall_segs[i];
            let dx1 = x2 - x1;
            let dy1 = y2 - y1;
            let len1 = (dx1 * dx1 + dy1 * dy1).sqrt();
            if len1 < 1e-3 {
                continue;
            }
            for j in (i + 1)..wall_segs.len() {
                let (x3, y3, x4, y4, t2) = wall_segs[j];
                let dx2 = x4 - x3;
                let dy2 = y4 - y3;
                let len2 = (dx2 * dx2 + dy2 * dy2).sqrt();
                if len2 < 1e-3 {
                    continue;
                }
                let denom = dx1 * dy2 - dy1 * dx2;
                // Skip nearly parallel/collinear walls
                if denom.abs() < 1e-3 * len1 * len2 {
                    continue;
                }
                let s_min = t1.min(t2);
                let tol_u = (0.5 * t1.max(t2) + 0.02 * u) / len1;
                let tol_v = (0.5 * t1.max(t2) + 0.02 * u) / len2;
                let p = ((x3 - x1) * dy2 - (y3 - y1) * dx2) / denom;
                let q = ((x3 - x1) * dy1 - (y3 - y1) * dx1) / denom;
                if p >= -tol_u && p <= 1.0 + tol_u && q >= -tol_v && q <= 1.0 + tol_v {
                    let ix = x1 + p * dx1;
                    let iy = y1 + p * dy1;
                    if !junctions.iter().any(|&(jx, jy, _)| (jx - ix).hypot(jy - iy) < s_min * 0.6) {
                        junctions.push((ix, iy, s_min));
                    }
                }
            }
        }
        for (jx, jy, s) in junctions {
            let sq_pts = rect_corners(jx, jy, s, s, 0.0);
            let pad = 0.005 * u;
            let mask_pts = rect_corners(jx, jy, s + pad * 2.0, s + pad * 2.0, 0.0);
            write_wipeout(&mut entities, &mut hgen, &model_space_br_h, "A-WALL", &mask_pts);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-WALL", &sq_pts, true);
        }
    }

    // -----------------------------------------------------------------------
    // 8. OPENINGS: DOORS & WINDOWS (A-DOOR-WIND) — WIPEOUT + visible jambs
    //    Drawn BEFORE columns so columns ALWAYS sit on top.
    // -----------------------------------------------------------------------
    let mut opening_code_map: HashMap<String, String> = HashMap::new();
    let mut door_code_counter: usize = 0;
    let mut win_code_counter: usize = 0;
    for op in &resolved.openings {
        if op.storey != storey_id {
            continue;
        }
        let ow = op.width.max(0.3) * u;
        let mut ox = op.position[0] * u;
        let mut oy = op.position[1] * u;
        let mut rot = op.rotation_deg;
        let mut thick = if op.thickness > 0.01 { op.thickness * u } else { 0.15 * u };

        // If position is [0,0,0] and host_wall exists, place at host wall midpoint
        if ox.abs() < 1e-6 && oy.abs() < 1e-6 {
            if let Some(hw_tag) = op.host_wall.as_deref() {
                if let Some(w) = wall_lookup.get(hw_tag) {
                    ox = 0.5 * (w.start[0] + w.end[0]) * u;
                    oy = 0.5 * (w.start[1] + w.end[1]) * u;
                    rot = (w.end[1] - w.start[1]).atan2(w.end[0] - w.start[0]).to_degrees();
                    thick = w.thickness.max(0.1) * u;
                }
            }
        }

        bbox.include(ox, oy);
        let rad = rot.to_radians();
        let ca = rad.cos();
        let sa = rad.sin();
        let xform = |lx: f64, ly: f64| -> (f64, f64) {
            (ox + lx * ca - ly * sa, oy + lx * sa + ly * ca)
        };
        let rect_loc = |x0: f64, y0: f64, x1: f64, y1: f64| -> Vec<(f64, f64)> {
            vec![xform(x0, y0), xform(x1, y0), xform(x1, y1), xform(x0, y1)]
        };

        let hw = 0.5 * ow;
        let ht = 0.5 * thick;
        let fw = (0.05 * u).min(ow * 0.08);
        let ix0 = -hw + fw;
        let ix1 = hw - fw;
        let iw = (ow - 2.0 * fw).max(0.1 * u);

        // 1) WIPEOUT full opening width (plus tiny pad) to mask wall lines underneath
        let mask_pad = (thick * 0.08).max(0.005 * u);
        let mask_pts = rect_loc(-hw, -(ht + mask_pad), hw, ht + mask_pad);
        write_wipeout(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &mask_pts);

        // 2) Visible left & right jamb frames (วงกบ)
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(-hw, -ht, ix0, ht), true);
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(ix1, -ht, hw, ht), true);

        let op_up = op.operation_type.as_deref().unwrap_or("").to_ascii_uppercase();
        let tag_up = op.tag.to_ascii_uppercase();

        if op.class == "IfcDoor" {
            let is_sliding = op_up.contains("SLID") || (op_up.is_empty() && (tag_up.contains("SLID") || tag_up.contains("BALC") || tag_up.contains("GATE")));
            let is_double = !is_sliding && (op_up.contains("DOUBLE") || tag_up.contains("DOUBLE"));
            if is_sliding {
                // Outer rail box + two staggered overlapping panels + slide direction half-arrow
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(-hw, -ht, hw, ht), true);
                let panel_w = iw * 0.54;
                let panel_t = (ht * 0.42).max(0.015 * u);
                write_lwpolyline(
                    &mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND",
                    &rect_loc(ix0, -panel_t * 1.1, ix0 + panel_w, -panel_t * 0.1), true,
                );
                write_lwpolyline(
                    &mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND",
                    &rect_loc(ix1 - panel_w, panel_t * 0.1, ix1, panel_t * 1.1), true,
                );
                let dir_sign = if op_up.contains("LEFT") { -1.0 } else { 1.0 };
                let ar_y = -(ht + 0.16 * u);
                let ar_l = (iw * 0.22).min(0.45 * u);
                let ah = ar_l * 0.25;
                let (a0x, a0y) = xform(-dir_sign * ar_l * 0.5, ar_y);
                let (a1x, a1y) = xform(dir_sign * ar_l * 0.5, ar_y);
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", a0x, a0y, a1x, a1y);
                let head = vec![
                    xform(dir_sign * (ar_l * 0.5 - ah), ar_y + ah * 0.55),
                    xform(dir_sign * ar_l * 0.5, ar_y),
                    xform(dir_sign * (ar_l * 0.5 - ah), ar_y - ah * 0.55),
                ];
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &head, false);
            } else if is_double {
                let leaf_w = iw * 0.5;
                let leaf_t = (0.04 * u).min(thick * 0.3);
                // Left leaf hinged at ix0
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(ix0, 0.0, ix0 + leaf_t, leaf_w), true);
                let (hc1x, hc1y) = xform(ix0, 0.0);
                write_arc(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", hc1x, hc1y, leaf_w, rot, rot + 90.0);
                // Right leaf hinged at ix1
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(ix1 - leaf_t, 0.0, ix1, leaf_w), true);
                let (hc2x, hc2y) = xform(ix1, 0.0);
                write_arc(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", hc2x, hc2y, leaf_w, rot + 90.0, rot + 180.0);
            } else {
                // Strictly follow door swing side specified in .debim (Single Source of Truth)
                let is_right = op_up.contains("RIGHT");
                let leaf_t = (0.04 * u).min(thick * 0.3);
                if is_right {
                    write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(ix1 - leaf_t, 0.0, ix1, iw), true);
                    let (hcx, hcy) = xform(ix1, 0.0);
                    write_arc(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", hcx, hcy, iw, rot + 90.0, rot + 180.0);
                } else {
                    write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(ix0, 0.0, ix0 + leaf_t, iw), true);
                    let (hcx, hcy) = xform(ix0, 0.0);
                    write_arc(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", hcx, hcy, iw, rot, rot + 90.0);
                }
            }
        } else {
            // Window: outer frame + jambs + glazing lines (or sliding panels)
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", &rect_loc(-hw, -ht, hw, ht), true);
            if op_up.contains("SLID") {
                let panel_w = iw * 0.54;
                let panel_t = (ht * 0.38).max(0.012 * u);
                write_lwpolyline(
                    &mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND",
                    &rect_loc(ix0, -panel_t * 1.1, ix0 + panel_w, -panel_t * 0.1), true,
                );
                write_lwpolyline(
                    &mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND",
                    &rect_loc(ix1 - panel_w, panel_t * 0.1, ix1, panel_t * 1.1), true,
                );
            } else {
                let (c0x, c0y) = xform(ix0, 0.0);
                let (c1x, c1y) = xform(ix1, 0.0);
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", c0x, c0y, c1x, c1y);
                let (g0x, g0y) = xform(ix0, ht * 0.35);
                let (g1x, g1y) = xform(ix1, ht * 0.35);
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", g0x, g0y, g1x, g1y);
                let (h0x, h0y) = xform(ix0, -ht * 0.35);
                let (h1x, h1y) = xform(ix1, -ht * 0.35);
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-DOOR-WIND", h0x, h0y, h1x, h1y);
            }
        }

        if !op.tag.is_empty() {
            let prefix = if op.class == "IfcDoor" { "D" } else { "W" };
            let key = format!("{}:{:.0}:{:.0}", prefix, op.width * 1000.0, op.height * 1000.0);
            let code = if let Some(existing) = opening_code_map.get(&key) {
                existing.clone()
            } else {
                let next_idx = if op.class == "IfcDoor" {
                    door_code_counter += 1;
                    door_code_counter
                } else {
                    win_code_counter += 1;
                    win_code_counter
                };
                let c = format!("{}{}", prefix, next_idx);
                opening_code_map.insert(key, c.clone());
                c
            };
            let bubble_r_op = 190.0 * anno_scale;
            let op_text_h = 130.0 * anno_scale;
            let off = thick * 0.5 + bubble_r_op + 120.0 * anno_scale;
            let bx = ox - rad.sin() * off;
            let by = oy + rad.cos() * off;
            write_circle(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", bx, by, bubble_r_op);
            write_text_centered(
                &mut entities,
                &mut hgen,
                &model_space_br_h,
                "A-ANNO-TEXT",
                &opts.text_style_name,
                bx,
                by,
                op_text_h,
                &code,
            );
        }
        stats.openings += 1;
    }

    // -----------------------------------------------------------------------
    // 9. COLUMNS (S-COLS) & SOLID HATCH (A-HATCH)
    //    Drawn AFTER walls, wall junctions, and openings so columns ALWAYS sit on top.
    // -----------------------------------------------------------------------
    for col in &resolved.columns {
        if col.storey != storey_id {
            continue;
        }
        let cx = col.x * u;
        let cy = col.y * u;
        let w = col.width.max(0.1) * u;
        let d = col.depth.max(0.1) * u;
        let pts = rect_corners(cx, cy, w, d, col.rotation_deg);
        for &(px, py) in &pts {
            bbox.include(px, py);
        }
        write_wipeout(&mut entities, &mut hgen, &model_space_br_h, "S-COLS", &pts);
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "S-COLS", &pts, true);
        if opts.include_hatches {
            write_solid_hatch(&mut entities, &mut hgen, &model_space_br_h, "A-HATCH", &pts);
        }
        stats.columns += 1;
    }

    // -----------------------------------------------------------------------
    // 9b. ROOFS (A-ROOF) & GUTTERS (A-GUTTER) — drawn AFTER columns with WIPEOUT
    //     so lower carport columns & gable walls under the roof plane stay hidden.
    // -----------------------------------------------------------------------
    for roof in &resolved.roofs {
        if roof.storey != storey_id || roof.boundary.len() < 3 {
            continue;
        }
        let min_x = roof.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
        let max_x = roof.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
        let min_y = roof.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
        let max_y = roof.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
        let (ol, or_, of, ob) = if let Some(oe) = &roof.overhang_edges {
            (oe.left, oe.right, oe.front, oe.rear)
        } else {
            (roof.overhang, roof.overhang, roof.overhang, roof.overhang)
        };
        let x0 = (min_x - ol) * u;
        let x1 = (max_x + or_) * u;
        let y0 = (min_y - of) * u;
        let y1 = (max_y + ob) * u;
        let pts = vec![(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
        for &(x, y) in &pts {
            bbox.include(x, y);
        }

        // WIPEOUT mask to hide carport columns/walls underneath the roof plane.
        // Keep a 0.15m margin along the rear edge if adjoining an upper-floor wall (e.g. FL2 Y8).
        let is_roof_level = storey_id.to_ascii_uppercase().contains("ROOF");
        if opts.arch_only && !is_roof_level {
            let wy1 = y1 - 0.15 * u;
            if wy1 > y0 {
                let mask_pts = vec![(x0, y0), (x1, y0), (x1, wy1), (x0, wy1)];
                write_wipeout(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", &mask_pts);
            }
        }

        // Roof outline (solid for clean architectural plan appearance)
        write_lwpolyline_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", &pts, true, "CONTINUOUS");

        // Ridge centerline + gutters along eaves + slope arrows
        let orient = roof.ridge_orientation.as_deref().unwrap_or("").to_ascii_uppercase();
        let along_y = orient == "Y" || (orient.is_empty() && (y1 - y0) >= (x1 - x0));
        let gutter_w = 0.15 * u;
        let slope_lbl = format!("SLOPE {:.0}°", roof.pitch_deg.max(0.0));
        let ah = 0.25 * u;
        if along_y {
            let xm = 0.5 * (x0 + x1);
            let ym = 0.5 * (y0 + y1);
            write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", xm, y0, xm, y1, "CONTINUOUS");
            // Double-ridge line accent
            let rw = 0.04 * u;
            write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", xm - rw, y0, xm - rw, y1, "CONTINUOUS");
            write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", xm + rw, y0, xm + rw, y1, "CONTINUOUS");
            // Gutters on left and right eaves
            let gl = vec![(x0 - gutter_w, y0), (x0, y0), (x0, y1), (x0 - gutter_w, y1)];
            let gr = vec![(x1, y0), (x1 + gutter_w, y0), (x1 + gutter_w, y1), (x1, y1)];
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-GUTTER", &gl, true);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-GUTTER", &gr, true);
            // Left slope arrow (pointing -X)
            let sx_l1 = xm - 0.5 * u;
            let sx_l2 = x0 + 0.6 * u;
            if sx_l1 > sx_l2 {
                write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", sx_l1, ym, sx_l2, ym, "CONTINUOUS");
                let h_l = vec![(sx_l2 + ah, ym + ah * 0.5), (sx_l2, ym), (sx_l2 + ah, ym - ah * 0.5)];
                write_lwpolyline_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", &h_l, false, "CONTINUOUS");
                write_text_centered(
                    &mut entities, &mut hgen, &model_space_br_h,
                    "A-ROOF", &opts.text_style_name, 0.5 * (sx_l1 + sx_l2), ym + 0.25 * u, 160.0 * anno_scale, &slope_lbl,
                );
            }
            // Right slope arrow (pointing +X)
            let sx_r1 = xm + 0.5 * u;
            let sx_r2 = x1 - 0.6 * u;
            if sx_r2 > sx_r1 {
                write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", sx_r1, ym, sx_r2, ym, "CONTINUOUS");
                let h_r = vec![(sx_r2 - ah, ym + ah * 0.5), (sx_r2, ym), (sx_r2 - ah, ym - ah * 0.5)];
                write_lwpolyline_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", &h_r, false, "CONTINUOUS");
                write_text_centered(
                    &mut entities, &mut hgen, &model_space_br_h,
                    "A-ROOF", &opts.text_style_name, 0.5 * (sx_r1 + sx_r2), ym + 0.25 * u, 160.0 * anno_scale, &slope_lbl,
                );
            }
        } else {
            let ym = 0.5 * (y0 + y1);
            write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ROOF", x0, ym, x1, ym, "CONTINUOUS");
            let gb = vec![(x0, y0 - gutter_w), (x1, y0 - gutter_w), (x1, y0), (x0, y0)];
            let gt = vec![(x0, y1), (x1, y1), (x1, y1 + gutter_w), (x0, y1 + gutter_w)];
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-GUTTER", &gb, true);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-GUTTER", &gt, true);
        }
        stats.roofs += 1;
    }

    // -----------------------------------------------------------------------
    // 9c. GRIDS (A-GRID) & LINEAR GRID DIMENSIONS (A-ANNO-DIMS) — emitted AFTER
    //     ROOFS so roof WIPEOUT never hides grid lines or dimension text.
    // -----------------------------------------------------------------------
    if !is_mep_bg {
    if let Some((min_x, max_x, min_y, max_y)) = grid_bounds {
        for (label, x) in &xs {
            let y1 = min_y - grid_ext;
            let y2 = max_y + grid_ext;
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-GRID", *x, y1, *x, y2);
            let cy = y2 + bubble_r;
            write_circle_lt(&mut entities, &mut hgen, &model_space_br_h, "A-GRID", *x, cy, bubble_r, "CONTINUOUS");
            write_text_centered(
                &mut entities,
                &mut hgen,
                &model_space_br_h,
                "A-GRID",
                &opts.text_style_name,
                *x,
                cy,
                bubble_text_h,
                label,
            );
            bbox.include(*x - bubble_r, y1);
            bbox.include(*x + bubble_r, cy + bubble_r);
        }

        for (label, y) in &ys {
            let x1 = min_x - grid_ext;
            let x2 = max_x + grid_ext;
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-GRID", x1, *y, x2, *y);
            let cx = x1 - bubble_r;
            write_circle_lt(&mut entities, &mut hgen, &model_space_br_h, "A-GRID", cx, *y, bubble_r, "CONTINUOUS");
            write_text_centered(
                &mut entities,
                &mut hgen,
                &model_space_br_h,
                "A-GRID",
                &opts.text_style_name,
                cx,
                *y,
                bubble_text_h,
                label,
            );
            bbox.include(cx - bubble_r, *y - bubble_r);
            bbox.include(x2, *y + bubble_r);
        }
    }

    if opts.include_dimensions {
        if let Some((min_x, max_x, min_y, max_y)) = grid_bounds {
            let dim_offset_1 = min_y - dim_off_1;
            let dim_offset_2 = min_y - dim_off_2;
            if xs.len() >= 2 {
                // Individual bay dimensions along X (bottom)
                for w in xs.windows(2) {
                    if (w[1].1 - w[0].1).abs() > 1e-3 {
                        dim_counter += 1;
                        emit_linear_dimension(
                            &mut entities,
                            &mut dim_blocks,
                            &mut hgen,
                            &model_space_br_h,
                            "A-ANNO-DIMS",
                            &opts.text_style_name,
                            dim_counter,
                            (w[0].1, min_y),
                            (w[1].1, min_y),
                            (w[0].1, dim_offset_1),
                            false,
                            anno_scale,
                            opts.units,
                        );
                        stats.dimensions += 1;
                    }
                }
                // Overall X dimension (if >2 axes)
                if xs.len() > 2 && (max_x - min_x).abs() > 1e-3 {
                    dim_counter += 1;
                    emit_linear_dimension(
                        &mut entities,
                        &mut dim_blocks,
                        &mut hgen,
                        &model_space_br_h,
                        "A-ANNO-DIMS",
                        &opts.text_style_name,
                        dim_counter,
                        (min_x, min_y),
                        (max_x, min_y),
                        (min_x, dim_offset_2),
                        false,
                        anno_scale,
                        opts.units,
                    );
                    stats.dimensions += 1;
                    bbox.include(min_x, dim_offset_2 - 300.0 * anno_scale);
                }
            }

            let dim_x_1 = max_x + dim_off_1;
            let dim_x_2 = max_x + dim_off_2;
            if ys.len() >= 2 {
                // Individual bay dimensions along Y (right)
                for w in ys.windows(2) {
                    if (w[1].1 - w[0].1).abs() > 1e-3 {
                        dim_counter += 1;
                        emit_linear_dimension(
                            &mut entities,
                            &mut dim_blocks,
                            &mut hgen,
                            &model_space_br_h,
                            "A-ANNO-DIMS",
                            &opts.text_style_name,
                            dim_counter,
                            (max_x, w[0].1),
                            (max_x, w[1].1),
                            (dim_x_1, w[0].1),
                            true,
                            anno_scale,
                            opts.units,
                        );
                        stats.dimensions += 1;
                    }
                }
                // Overall Y dimension
                if ys.len() > 2 && (max_y - min_y).abs() > 1e-3 {
                    dim_counter += 1;
                    emit_linear_dimension(
                        &mut entities,
                        &mut dim_blocks,
                        &mut hgen,
                        &model_space_br_h,
                        "A-ANNO-DIMS",
                        &opts.text_style_name,
                        dim_counter,
                        (max_x, min_y),
                        (max_x, max_y),
                        (dim_x_2, min_y),
                        true,
                        anno_scale,
                        opts.units,
                    );
                    stats.dimensions += 1;
                    bbox.include(dim_x_2 + 300.0 * anno_scale, max_y);
                }
            }
        }
    }

    } else if let Some((min_x, max_x, min_y, max_y)) = grid_bounds {
        // Keep exact A-101 bbox extent so FINISH LEGEND lands at identical world coordinates
        bbox.include(min_x - grid_ext - bubble_r * 2.0, min_y - grid_ext);
        bbox.include(max_x + grid_ext, max_y + grid_ext + bubble_r * 2.0);
        if opts.include_dimensions {
            let dim_outer_off = opts.dim_offset_2_mm * anno_scale;
            bbox.include(min_x, min_y - dim_outer_off - 300.0 * anno_scale);
            bbox.include(max_x + dim_outer_off + 300.0 * anno_scale, max_y);
        }
    } // end if !is_mep_bg

    // -----------------------------------------------------------------------
    // 10. STAIRS (A-STAIR) — render actual flights & landing on start & arrival storeys
    // -----------------------------------------------------------------------
    for st in &resolved.stairs {
        let top_z = st.position[2] + st.height;
        let is_start = st.storey == storey_id;
        let is_arrival = (top_z - storey_elev).abs() < 0.25 && st.storey != storey_id;
        if !is_start && !is_arrival {
            continue;
        }
        if !st.flights.is_empty() {
            for (fidx, fl) in st.flights.iter().enumerate() {
                let dx = fl.end_point[0] - fl.start_point[0];
                let dy = fl.end_point[1] - fl.start_point[1];
                let len = (dx * dx + dy * dy).sqrt().max(1e-4);
                let ux = dx / len;
                let uy = dy / len;
                let nx = -uy;
                let ny = ux;
                let hw = fl.width.max(0.4) * 0.5;
                let pts = vec![
                    ((fl.start_point[0] - nx * hw) * u, (fl.start_point[1] - ny * hw) * u),
                    ((fl.end_point[0] - nx * hw) * u, (fl.end_point[1] - ny * hw) * u),
                    ((fl.end_point[0] + nx * hw) * u, (fl.end_point[1] + ny * hw) * u),
                    ((fl.start_point[0] + nx * hw) * u, (fl.start_point[1] + ny * hw) * u),
                ];
                for &(px, py) in &pts {
                    bbox.include(px, py);
                }
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", &pts, true);
                let risers = fl.n_risers.max(1);
                for i in 1..risers {
                    let frac = (i as f64) / (risers as f64);
                    let cx = fl.start_point[0] + dx * frac;
                    let cy = fl.start_point[1] + dy * frac;
                    write_line(
                        &mut entities, &mut hgen, &model_space_br_h, "A-STAIR",
                        (cx - nx * hw) * u, (cy - ny * hw) * u,
                        (cx + nx * hw) * u, (cy + ny * hw) * u,
                    );
                }
                // Centerline + direction arrowhead (UP on start floor, reversed DOWN on arrival/top floor)
                let sx = fl.start_point[0] * u;
                let sy = fl.start_point[1] * u;
                let ex = fl.end_point[0] * u;
                let ey = fl.end_point[1] * u;
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", sx, sy, ex, ey);
                let ah_len = 180.0 * anno_scale;
                let ah_w = 100.0 * anno_scale;
                if is_arrival {
                    // Top/arrival floor: arrow points DOWN (end -> start)
                    write_line(
                        &mut entities, &mut hgen, &model_space_br_h, "A-STAIR",
                        sx, sy, sx + ux * ah_len + nx * ah_w, sy + uy * ah_len + ny * ah_w,
                    );
                    write_line(
                        &mut entities, &mut hgen, &model_space_br_h, "A-STAIR",
                        sx, sy, sx + ux * ah_len - nx * ah_w, sy + uy * ah_len - ny * ah_w,
                    );
                } else {
                    // Start floor: arrow points UP (start -> end)
                    write_line(
                        &mut entities, &mut hgen, &model_space_br_h, "A-STAIR",
                        ex, ey, ex - ux * ah_len + nx * ah_w, ey - uy * ah_len + ny * ah_w,
                    );
                    write_line(
                        &mut entities, &mut hgen, &model_space_br_h, "A-STAIR",
                        ex, ey, ex - ux * ah_len - nx * ah_w, ey - uy * ah_len - ny * ah_w,
                    );
                }
                if (is_start && fidx == 0) || (is_arrival && fidx + 1 == st.flights.len()) {
                    let lbl = if is_start { "UP" } else { "DOWN" };
                    let lx = if is_start { sx + ux * 220.0 * anno_scale } else { ex - ux * 220.0 * anno_scale };
                    let ly = if is_start { sy + uy * 220.0 * anno_scale } else { ey - uy * 220.0 * anno_scale };
                    write_text_centered(
                        &mut entities, &mut hgen, &model_space_br_h,
                        "A-ANNO-TEXT", &opts.text_style_name, lx, ly,
                        130.0 * anno_scale, lbl,
                    );
                }
            }
            if let Some(lp) = &st.landing_polygon {
                if lp.len() >= 3 {
                    let lpts: Vec<(f64, f64)> = lp.iter().map(|p| (p[0] * u, p[1] * u)).collect();
                    for &(px, py) in &lpts {
                        bbox.include(px, py);
                    }
                    write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", &lpts, true);
                    let n = lp.len() as f64;
                    let lx = (lp.iter().map(|p| p[0]).sum::<f64>() / n) * u;
                    let ly = (lp.iter().map(|p| p[1]).sum::<f64>() / n) * u;
                    let lz = lp.iter().map(|p| p[2]).sum::<f64>() / n;
                    write_text_centered(
                        &mut entities, &mut hgen, &model_space_br_h,
                        "A-ANNO-TEXT", &opts.text_style_name, lx, ly,
                        130.0 * anno_scale, &format!("{:+.2}m", lz),
                    );
                }
            }
        } else {
            let w = st.width.max(0.9) * u;
            let risers = st.total_risers.max(2);
            let tread_depth = 0.28 * u;
            let run_len = (risers as f64) * tread_depth;
            let sx = st.position[0] * u;
            let sy = st.position[1] * u;
            let pts = vec![(sx, sy), (sx + run_len, sy), (sx + run_len, sy + w), (sx, sy + w)];
            for &(px, py) in &pts {
                bbox.include(px, py);
            }
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", &pts, true);
            for i in 1..risers {
                let tx = sx + (i as f64) * tread_depth;
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", tx, sy, tx, sy + w);
            }
            let cx1 = sx + tread_depth * 0.5;
            let cx2 = sx + run_len - tread_depth * 0.5;
            let cy = sy + w * 0.5;
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", cx1, cy, cx2, cy);
            let ah_len = 180.0 * anno_scale;
            let ah_w = 100.0 * anno_scale;
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", cx2, cy, cx2 - ah_len, cy + ah_w);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-STAIR", cx2, cy, cx2 - ah_len, cy - ah_w);
            write_text_centered(
                &mut entities, &mut hgen, &model_space_br_h,
                "A-ANNO-TEXT", &opts.text_style_name, cx1 + 180.0 * anno_scale, cy,
                130.0 * anno_scale, if is_start { "UP" } else { "DN" },
            );
        }
        if let Some(rlg) = &st.railing {
            let hr = 0.025 * u;
            for (s, e) in &rlg.rails {
                let (x1, y1, x2, y2) = (s[0] * u, s[1] * u, e[0] * u, e[1] * u);
                let dx = x2 - x1;
                let dy = y2 - y1;
                let len = (dx * dx + dy * dy).sqrt();
                if len > 1e-3 {
                    let (nx, ny) = (-dy / len * hr, dx / len * hr);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "A-RAIL", x1 + nx, y1 + ny, x2 + nx, y2 + ny);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "A-RAIL", x1 - nx, y1 - ny, x2 - nx, y2 - ny);
                }
                bbox.include(x1, y1);
                bbox.include(x2, y2);
            }
        }
        stats.stairs += 1;
    }

    // -----------------------------------------------------------------------
    // 11. FURNITURE (ID-FURN) — detailed rotated architectural symbols
    // -----------------------------------------------------------------------
    for furn in &resolved.furniture {
        if furn.storey != storey_id {
            continue;
        }
        let cx = furn.position[0] * u;
        let cy = furn.position[1] * u;
        let w = furn.width.max(0.2) * u;
        let d = furn.depth.max(0.2) * u;
        let hw = 0.5 * w;
        let hd = 0.5 * d;
        let rad = furn.rotation_deg.to_radians();
        let ca = rad.cos();
        let sa = rad.sin();
        let xform = |lx: f64, ly: f64| -> (f64, f64) {
            (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
        };
        let rect_loc = |x0: f64, y0: f64, x1: f64, y1: f64| -> Vec<(f64, f64)> {
            vec![xform(x0, y0), xform(x1, y0), xform(x1, y1), xform(x0, y1)]
        };
        let pts = rect_corners(cx, cy, w, d, furn.rotation_deg);
        for &(px, py) in &pts {
            bbox.include(px, py);
        }
        // Outer footprint
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &pts, true);

        let tag_u = furn.tag.to_ascii_uppercase();
        if tag_u.contains("CHAIR") {
            // Local convention: backrest along -Y, seat facing +Y.
            // rot = -90° faces +X; rot = +90° faces -X.
            let back_t = (d * 0.18).max(0.05 * u);
            let back_rect = rect_loc(-hw, -hd, hw, -hd + back_t);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &back_rect, true);
            // Seat inner cushion line
            let pad = (w.min(d) * 0.08).max(0.02 * u);
            let seat_rect = rect_loc(-hw + pad, -hd + back_t + pad * 0.5, hw - pad, hd - pad);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &seat_rect, true);
        } else if tag_u.contains("BED") {
            // Local convention: headboard along -Y, feet toward +Y.
            // rot = 180° puts headboard against North (+Y) wall.
            let hb_t = (d * 0.08).max(0.06 * u);
            let hb_rect = rect_loc(-hw, -hd, hw, -hd + hb_t);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &hb_rect, true);
            // Two pillows
            let pil_y0 = -hd + hb_t + d * 0.05;
            let pil_y1 = pil_y0 + d * 0.18;
            let pil_gap = w * 0.06;
            let pil_w = (w - pil_gap * 3.0) * 0.5;
            if pil_w > 0.05 * u {
                let p1 = rect_loc(-hw + pil_gap, pil_y0, -hw + pil_gap + pil_w, pil_y1);
                let p2 = rect_loc(pil_gap * 0.5, pil_y0, pil_gap * 0.5 + pil_w, pil_y1);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &p1, true);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &p2, true);
            }
            // Duvet / blanket fold line + turned-down corner
            let fold_y = -hd + d * 0.42;
            let (fx0, fy0) = xform(-hw, fold_y);
            let (fx1, fy1) = xform(hw, fold_y);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", fx0, fy0, fx1, fy1);
            let (dx0, dy0) = xform(-hw, fold_y);
            let (dx1, dy1) = xform(-hw + w * 0.25, fold_y + d * 0.14);
            let (dx2, dy2) = xform(-hw, fold_y + d * 0.14);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", dx0, dy0, dx1, dy1);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", dx1, dy1, dx2, dy2);
        } else if tag_u.contains("SOFA") {
            if d > w {
                // Vertical sofa (e.g. 0.85 x 2.00 against East wall): backrest along +X, facing -X
                let back_t = (w * 0.24).max(0.12 * u);
                let arm_t = (d * 0.08).max(0.10 * u);
                let back = rect_loc(hw - back_t, -hd, hw, hd);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &back, true);
                let arm_s = rect_loc(-hw, -hd, hw - back_t, -hd + arm_t);
                let arm_n = rect_loc(-hw, hd - arm_t, hw - back_t, hd);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &arm_s, true);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &arm_n, true);
                // 3 seat cushion dividers
                let inner_d = d - 2.0 * arm_t;
                for i in 1..=2 {
                    let cy_i = -hd + arm_t + inner_d * (i as f64 / 3.0);
                    let (a0x, a0y) = xform(-hw, cy_i);
                    let (a1x, a1y) = xform(hw - back_t, cy_i);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", a0x, a0y, a1x, a1y);
                }
            } else {
                // Horizontal sofa: backrest along -Y, facing +Y
                let back_t = (d * 0.24).max(0.12 * u);
                let arm_t = (w * 0.08).max(0.10 * u);
                let back = rect_loc(-hw, -hd, hw, -hd + back_t);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &back, true);
                let arm_l = rect_loc(-hw, -hd + back_t, -hw + arm_t, hd);
                let arm_r = rect_loc(hw - arm_t, -hd + back_t, hw, hd);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &arm_l, true);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &arm_r, true);
                let inner_w = w - 2.0 * arm_t;
                for i in 1..=2 {
                    let cx_i = -hw + arm_t + inner_w * (i as f64 / 3.0);
                    let (a0x, a0y) = xform(cx_i, -hd + back_t);
                    let (a1x, a1y) = xform(cx_i, hd);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", a0x, a0y, a1x, a1y);
                }
            }
        } else if tag_u.contains("TABLE") {
            let inset = (w.min(d) * 0.07).max(0.03 * u);
            if w > inset * 2.5 && d > inset * 2.5 {
                let inner = rect_loc(-hw + inset, -hd + inset, hw - inset, hd - inset);
                write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", &inner, true);
            }
        } else if tag_u.contains("FRIDGE") {
            let (ax0, ay0) = xform(-hw, -hd);
            let (ax1, ay1) = xform(hw, hd);
            let (bx0, by0) = xform(-hw, hd);
            let (bx1, by1) = xform(hw, -hd);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", ax0, ay0, ax1, ay1);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "ID-FURN", bx0, by0, bx1, by1);
        }
        stats.furniture += 1;
    }

    // -----------------------------------------------------------------------
    // 11b. RAILINGS (A-RAIL) — double-line handrail (±25mm)
    // -----------------------------------------------------------------------
    {
        let hr = 0.025 * u;
        for rlg in &resolved.railings {
            if rlg.storey != storey_id {
                continue;
            }
            for (s, e) in &rlg.rails {
                let (x1, y1, x2, y2) = (s[0] * u, s[1] * u, e[0] * u, e[1] * u);
                let dx = x2 - x1;
                let dy = y2 - y1;
                let len = (dx * dx + dy * dy).sqrt();
                if len > 1e-3 {
                    let (nx, ny) = (-dy / len * hr, dx / len * hr);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "A-RAIL", x1 + nx, y1 + ny, x2 + nx, y2 + ny);
                    write_line(&mut entities, &mut hgen, &model_space_br_h, "A-RAIL", x1 - nx, y1 - ny, x2 - nx, y2 - ny);
                }
                bbox.include(x1, y1);
                bbox.include(x2, y2);
            }
        }
    }

    // -----------------------------------------------------------------------
    // 11c. SANITARY FIXTURES (SN-FIXT) — BYO DXF block override or Python-parity procedural symbols
    // -----------------------------------------------------------------------
    let mut loaded_ext_blocks: HashMap<String, String> = HashMap::new();
    for px in &resolved.proxies {
        if px.storey != storey_id || !px.class.eq_ignore_ascii_case("IfcSanitaryTerminal") {
            continue;
        }
        let cx = px.position[0] * u;
        let cy = px.position[1] * u;
        let w = px.width.max(0.25) * u;
        let d = px.depth.max(0.25) * u;
        bbox.include(cx - w * 0.5, cy - d * 0.5);
        bbox.include(cx + w * 0.5, cy + d * 0.5);

        let ftype = px.fixture_type.as_deref()
            .or(px.predefined_type.as_deref())
            .unwrap_or("FIXTURE")
            .to_ascii_uppercase();

        // Try BYO external DXF block from --blocks-dir first
        let mut used_external = false;
        if let Some(dir) = &opts.blocks_dir {
            let candidates = [
                dir.join(format!("{}.dxf", px.tag)),
                dir.join(format!("{}.dxf", ftype)),
                dir.join(format!("{}.dxf", ftype.to_ascii_lowercase())),
            ];
            for cand in &candidates {
                if cand.is_file() {
                    let bname = cand.file_stem()
                        .and_then(|s| s.to_str())
                        .unwrap_or("EXT_BLK")
                        .to_ascii_uppercase();
                    if !loaded_ext_blocks.contains_key(&bname) {
                        if let Ok(raw) = std::fs::read_to_string(cand) {
                            if let Some(blk_body) = extract_dxf_entities_section(&raw) {
                                let blk_h = hgen.alloc();
                                dim_blocks.push(DimBlockDef {
                                    name: bname.clone(),
                                    block_record_handle: blk_h,
                                    body: blk_body,
                                });
                                loaded_ext_blocks.insert(bname.clone(), bname.clone());
                            }
                        }
                    }
                    if loaded_ext_blocks.contains_key(&bname) {
                        write_insert(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &bname, cx, cy, 1.0, 1.0, px.rotation_deg);
                        used_external = true;
                        break;
                    }
                }
            }
        }
        if used_external {
            continue;
        }

        // Built-in procedural CAD symbols matching Python elements.py (local frame rotated by px.rotation_deg)
        let rad = px.rotation_deg.to_radians();
        let (cs, sn) = (rad.cos(), rad.sin());
        let tr = |lx: f64, ly: f64| -> (f64, f64) { (cx + lx * cs - ly * sn, cy + lx * sn + ly * cs) };
        let ellipse_pts = |ecx: f64, ecy: f64, rx: f64, ry: f64, segs: usize| -> Vec<(f64, f64)> {
            (0..segs)
                .map(|i| {
                    let a = (i as f64) * std::f64::consts::TAU / (segs as f64);
                    tr(ecx + rx * a.cos(), ecy + ry * a.sin())
                })
                .collect()
        };
        let hw = w * 0.5;
        let hd = d * 0.5;

        let tag_up = px.tag.to_ascii_uppercase();
        if ftype.contains("WATER") || ftype.contains("TOILET") || ftype.contains("CLOSET") || tag_up.contains("WC") {
            // Match Python elements.py:167-179: tank on -X side, oval bowl projecting toward +X
            let tank_w = w * 0.30;
            let tank = vec![
                tr(-hw, -hd * 0.85),
                tr(-hw + tank_w, -hd * 0.85),
                tr(-hw + tank_w, hd * 0.85),
                tr(-hw, hd * 0.85),
            ];
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &tank, true);
            let rx = w * 0.32;
            let ratio = ((d * 0.72) / (w * 0.64).max(1e-6)).clamp(0.45, 0.95);
            let ry = rx * ratio;
            let bowl = ellipse_pts(hw * 0.25, 0.0, rx, ry, 20);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &bowl, true);
        } else if ftype.contains("BASIN") || ftype.contains("SINK") || ftype.contains("WASH") || tag_up.contains("BASIN") {
            // Match Python elements.py:180-188: outer box + centered oval basin + center drain circle
            let pts = rect_corners(cx, cy, w, d, px.rotation_deg);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &pts, true);
            let rx = hw * 0.72;
            let ratio = (hd / hw.max(1e-6)).clamp(0.45, 0.95);
            let ry = rx * ratio;
            let basin = ellipse_pts(0.0, 0.0, rx, ry, 20);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &basin, true);
            write_circle(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", cx, cy, w.min(d) * 0.07);
        } else if ftype.contains("SHOWER") || tag_up.contains("SHOWER") {
            // Match Python elements.py:189-193: tray + diagonal X + center drain circle (0.14)
            let pts = rect_corners(cx, cy, w, d, px.rotation_deg);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &pts, true);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", pts[0].0, pts[0].1, pts[2].0, pts[2].1);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", pts[1].0, pts[1].1, pts[3].0, pts[3].1);
            write_circle(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", cx, cy, w.min(d) * 0.14);
        } else if ftype.contains("BIDET") || tag_up.contains("BIDET") {
            let r = (w.min(d) * 0.25).max(40.0 * anno_scale);
            write_circle(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", cx, cy, r);
            let p1 = tr(-r * 1.1, -r);
            let p2 = tr(-r * 1.1, r);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", p1.0, p1.1, p2.0, p2.1);
        } else {
            let pts = rect_corners(cx, cy, w, d, px.rotation_deg);
            write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", &pts, true);
            let a = tr(-w * 0.3, 0.0); let b = tr(w * 0.3, 0.0);
            let c = tr(0.0, -d * 0.3); let e = tr(0.0, d * 0.3);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", a.0, a.1, b.0, b.1);
            write_line(&mut entities, &mut hgen, &model_space_br_h, "SN-FIXT", c.0, c.1, e.0, e.1);
        }
    }

    // -----------------------------------------------------------------------
    // 11d. RAIN GUTTERS (A-GUTTER)
    // -----------------------------------------------------------------------
    for pipe in &resolved.pipes {
        if pipe.storey != storey_id {
            continue;
        }
        let tag_up = pipe.tag.to_ascii_uppercase();
        if !tag_up.contains("GUTTER") {
            continue;
        }
        let (x1, y1, x2, y2) = (
            pipe.start_point[0] * u, pipe.start_point[1] * u,
            pipe.end_point[0] * u, pipe.end_point[1] * u,
        );
        bbox.include(x1, y1);
        bbox.include(x2, y2);
        write_line(&mut entities, &mut hgen, &model_space_br_h, "A-GUTTER", x1, y1, x2, y2);
    }

    // -----------------------------------------------------------------------
    // 12. SPACES / ROOM LABELS (A-ANNO-TEXT via UTF-8 MTEXT)
    // -----------------------------------------------------------------------
    // Annotative paper height: 1.5mm on paper at any scale (model_size = 1.5 * scale_den * mm_to_model)
    let room_text_h = 150.0 * anno_scale;
    if include_room_labels {
    for sp in &resolved.spaces {
        if sp.storey != storey_id || sp.boundary.is_empty() {
            continue;
        }
        let n = sp.boundary.len() as f64;
        let cx = (sp.boundary.iter().map(|p| p[0]).sum::<f64>() / n) * u;
        let cy = (sp.boundary.iter().map(|p| p[1]).sum::<f64>() / n) * u;
        bbox.include(cx, cy);

        let raw_name = if sp.name.is_empty() { &sp.tag } else { &sp.name };
        let short_name = raw_name.split(" (").next().unwrap_or(raw_name).trim();
        let cat_hay = format!("{} {}", raw_name, sp.tag).to_ascii_lowercase();
        let finish_code = if cat_hay.contains("park") || cat_hay.contains("carport") || cat_hay.contains("garage") || raw_name.contains("จอดรถ") {
            "F2"
        } else if cat_hay.contains("bath") || cat_hay.contains("toilet") || cat_hay.contains("wc") || cat_hay.contains("restroom") || raw_name.contains("ห้องน้ำ") {
            "F3"
        } else {
            "F1"
        };
        let mtext_str = format!("{}\\P{:+.2}m\\PF:{}", short_name, storey_elev, finish_code);
        write_mtext(
            &mut entities,
            &mut hgen,
            &model_space_br_h,
            "A-ANNO-TEXT",
            &opts.text_style_name,
            cx,
            cy,
            room_text_h,
            &mtext_str,
        );
        stats.spaces += 1;
    }
    }

    // -----------------------------------------------------------------------
    // 12b. FINISH LEGEND (A-ANNO-TEXT) — matching Python annotations.py
    // -----------------------------------------------------------------------
    if stats.spaces > 0 && bbox.max_x.is_finite() && bbox.max_y.is_finite() {
        let leg_x = bbox.max_x + 3.0 * u;
        let leg_y = bbox.max_y - 1.0 * u;
        let legend_text = [
            "FINISH LEGEND (สัญลักษณ์ผิว)",
            "F1 : พื้นปูกระเบื้องแกรนิตโต 60x60 cm",
            "F2 : พื้นผิวคอนกรีตขัดหยาบ (จอดรถ)",
            "F3 : พื้นกระเบื้องกันลื่น (ห้องน้ำ)",
            "▲1 : อิฐมวลเบาฉาบปูนทาสีภายนอก",
            "▲2 : อิฐมวลเบาฉาบปูนทาสีภายใน",
            "▲3 : อิฐมวลเบาปูกระเบื้องผนัง (ห้องน้ำ)",
        ]
        .join("\\P");
        write_mtext(
            &mut entities,
            &mut hgen,
            &model_space_br_h,
            "A-ANNO-TEXT",
            &opts.text_style_name,
            leg_x,
            leg_y,
            180.0 * anno_scale,
            &legend_text,
        );
        bbox.include(leg_x + 6.0 * u, leg_y - 2.5 * u);
    }

    // -----------------------------------------------------------------------
    // 12c. ARCH SYMBOLS: NORTH ARROW, 4-WAY ELEVATION KEY, SECTION CUT LINES
    // -----------------------------------------------------------------------
    if opts.arch_only && !axes_x.is_empty() && !axes_y.is_empty() {
        let gx_min = axes_x.values().copied().fold(f64::INFINITY, f64::min) * u;
        let gx_max = axes_x.values().copied().fold(f64::NEG_INFINITY, f64::max) * u;
        let gy_min = axes_y.values().copied().fold(f64::INFINITY, f64::min) * u;
        let gy_max = axes_y.values().copied().fold(f64::NEG_INFINITY, f64::max) * u;
        let g_cx = 0.5 * (gx_min + gx_max);
        let g_cy = 0.5 * (gy_min + gy_max);
        let tag_h = 180.0 * anno_scale * 0.85;

        // North Arrow (bottom-right)
        let na_x = gx_max + 5.8 * u;
        let na_y = gy_min + 0.8 * u;
        let na_r = 0.65 * u;
        write_circle(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", na_x, na_y, na_r);
        let arrow_pts = vec![
            (na_x, na_y + na_r),
            (na_x - na_r * 0.32, na_y - na_r * 0.25),
            (na_x, na_y - na_r * 0.05),
            (na_x + na_r * 0.32, na_y - na_r * 0.25),
        ];
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", &arrow_pts, true);
        let half_tri = vec![
            (na_x, na_y + na_r),
            (na_x, na_y - na_r * 0.05),
            (na_x + na_r * 0.32, na_y - na_r * 0.25),
        ];
        write_solid_hatch(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", &half_tri);
        write_text_centered(
            &mut entities, &mut hgen, &model_space_br_h,
            "A-ANNO-TEXT", &opts.text_style_name,
            na_x, na_y + na_r + bubble_text_h * 0.75, bubble_text_h * 1.1, "N",
        );

        // 4-Way Elevation Key (1/A-201, 2/A-202, 3/A-203, 4/A-204)
        let ek_x = na_x + 3.0 * u;
        let ek_y = na_y;
        let elev_r = (bubble_text_h * 1.25).max(0.42 * u);
        let box_h = elev_r * std::f64::consts::SQRT_2;
        let ek_box = vec![
            (ek_x - box_h, ek_y - box_h),
            (ek_x + box_h, ek_y - box_h),
            (ek_x + box_h, ek_y + box_h),
            (ek_x - box_h, ek_y + box_h),
        ];
        write_lwpolyline(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", &ek_box, true);
        write_line(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", ek_x - box_h, ek_y - box_h, ek_x + box_h, ek_y + box_h);
        write_line(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", ek_x - box_h, ek_y + box_h, ek_x + box_h, ek_y - box_h);
        for (dx, dy, code, sheet) in [
            (0.0, -box_h, "1", "A-201"),
            (box_h, 0.0, "2", "A-202"),
            (0.0, box_h, "3", "A-203"),
            (-box_h, 0.0, "4", "A-204"),
        ] {
            let ex = ek_x + dx;
            let ey = ek_y + dy;
            // Polygon wipeout approximating the circle so X-cross stays behind the bubble
            let mask: Vec<(f64, f64)> = (0..16)
                .map(|i| {
                    let a = (i as f64) * std::f64::consts::TAU / 16.0;
                    (ex + elev_r * a.cos(), ey + elev_r * a.sin())
                })
                .collect();
            write_wipeout(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", &mask);
            write_circle_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", ex, ey, elev_r, "CONTINUOUS");
            write_line(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", ex - elev_r, ey, ex + elev_r, ey);
            write_text_centered(
                &mut entities, &mut hgen, &model_space_br_h,
                "A-ANNO-TEXT", &opts.text_style_name,
                ex, ey + elev_r * 0.42, tag_h * 0.90, code,
            );
            write_text_centered(
                &mut entities, &mut hgen, &model_space_br_h,
                "A-ANNO-TEXT", &opts.text_style_name,
                ex, ey - elev_r * 0.42, tag_h * 0.62, sheet,
            );
        }
        bbox.include(ek_x + box_h + elev_r, ek_y + box_h + elev_r);

        // Section Cut Lines: A / A-301 (horizontal at g_cy), B / A-302 (vertical at g_cx)
        let sr = (bubble_text_h * 1.2).max(0.40 * u);
        let tick = sr * 0.70;
        let sec_clear = 0.85 * u;
        let dim_outer = (grid_ext * 1.85).max(dim_off_2 + 600.0 * anno_scale);
        let mut draw_section_line = |p1: (f64, f64), p2: (f64, f64), label: &str, sheet: &str, look: (f64, f64)| {
            write_line_lt(&mut entities, &mut hgen, &model_space_br_h, "A-GRID", p1.0, p1.1, p2.0, p2.1, "CENTER");
            for (px, py) in [p1, p2] {
                let rx = px - look.0 * tick;
                let ry = py - look.1 * tick;
                let cx = rx - look.0 * sr;
                let cy = ry - look.1 * sr;
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", rx, ry, px, py);
                write_circle_lt(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", cx, cy, sr, "CONTINUOUS");
                write_line(&mut entities, &mut hgen, &model_space_br_h, "A-ANNO-TEXT", cx - sr, cy, cx + sr, cy);
                write_text_centered(
                    &mut entities, &mut hgen, &model_space_br_h,
                    "A-ANNO-TEXT", &opts.text_style_name,
                    cx, cy + sr * 0.42, tag_h * 0.90, label,
                );
                write_text_centered(
                    &mut entities, &mut hgen, &model_space_br_h,
                    "A-ANNO-TEXT", &opts.text_style_name,
                    cx, cy - sr * 0.42, tag_h * 0.62, sheet,
                );
                bbox.include(cx - sr, cy - sr);
                bbox.include(cx + sr, cy + sr);
            }
        };
        draw_section_line(
            (gx_min - grid_ext - bubble_r * 2.0 - sec_clear, g_cy),
            (gx_max + dim_outer + sec_clear, g_cy),
            "A",
            "A-301",
            (0.0, 1.0),
        );
        draw_section_line(
            (g_cx, gy_min - dim_outer - sec_clear),
            (g_cx, gy_max + grid_ext + bubble_r * 2.0 + sec_clear),
            "B",
            "A-302",
            (1.0, 0.0),
        );
    }

    *out_entities = entities;
    *out_dim_blocks = dim_blocks;
    *out_dim_counter = dim_counter;
    *out_bbox = bbox;
    stats
}

/// Compiles a single storey from `resolved` into a standalone DXF R2010 (`AC1024`) UTF-8 string.
pub fn compile_storey_to_dxf(
    resolved: &ResolvedManifest,
    storey_id: &str,
    opts: &DxfOptions,
) -> DxfStoreyOutput {
    let u = opts.units.scale_from_meters();
    let anno_scale = (opts.scale / 100.0) * (u / 1000.0);

    let storey_info = resolved.storeys.iter().find(|s| s.id == storey_id);
    let storey_name = storey_info
        .map(|s| if s.name.is_empty() { s.id.clone() } else { s.name.clone() })
        .unwrap_or_else(|| storey_id.to_string());

    let mut hgen = HandleGen::new(0x100);
    let root_dict_h = "C".to_string();
    let group_dict_h = "D".to_string();
    let plotstyle_dict_h = "E".to_string();
    let plotstyle_placeholder_h = "F".to_string();

    let vport_table_h = "8".to_string();
    let ltype_table_h = "5".to_string();
    let layer_table_h = "2".to_string();
    let style_table_h = "3".to_string();
    let view_table_h = "6".to_string();
    let ucs_table_h = "7".to_string();
    let appid_table_h = "9".to_string();
    let dimstyle_table_h = "A".to_string();
    let block_record_table_h = "1".to_string();

    let model_space_br_h = "1F".to_string();
    let paper_space_br_h = "1B".to_string();
    let thai_style_h = hgen.alloc();
    let std_style_h = hgen.alloc();
    let door_block_br_h = hgen.alloc();
    let window_block_br_h = hgen.alloc();

    let mut bbox = BBox2D::new();
    let mut entities = String::with_capacity(65536);
    let mut dim_blocks: Vec<DimBlockDef> = Vec::new();
    let mut dim_counter: usize = 0;

    let stats = render_storey_entities(
        resolved,
        storey_id,
        opts,
        &mut hgen,
        &model_space_br_h,
        &mut entities,
        &mut dim_blocks,
        &mut dim_counter,
        &mut bbox,
        false,
        true,
    );

    // -----------------------------------------------------------------------
    // ASSEMBLE COMPLETE DXF R2010 (AC1024) DOCUMENT
    // -----------------------------------------------------------------------
    let mut out = String::with_capacity(entities.len() + 16384);

    // Pre-allocate remaining handles for HEADER/TABLES/BLOCKS/OBJECTS before computing HANDSEED
    let mut tables = String::with_capacity(8192);
    write_tables_section(
        &mut tables,
        &mut hgen,
        opts,
        &bbox,
        &vport_table_h,
        &ltype_table_h,
        &layer_table_h,
        &style_table_h,
        &view_table_h,
        &ucs_table_h,
        &appid_table_h,
        &dimstyle_table_h,
        &block_record_table_h,
        &model_space_br_h,
        &paper_space_br_h,
        &door_block_br_h,
        &window_block_br_h,
        &std_style_h,
        &thai_style_h,
        &plotstyle_placeholder_h,
        &dim_blocks,
        &[],
        anno_scale,
    );

    let mut blocks = String::with_capacity(4096);
    write_blocks_section(
        &mut blocks,
        &mut hgen,
        &model_space_br_h,
        &paper_space_br_h,
        &door_block_br_h,
        &window_block_br_h,
        &dim_blocks,
        &[],
    );

    let mut objects = String::with_capacity(1024);
    write_objects_section(
        &mut objects,
        &root_dict_h,
        &group_dict_h,
        &plotstyle_dict_h,
        &plotstyle_placeholder_h,
    );

    // Now write HEADER with exact $HANDSEED
    write_header_section(&mut out, opts, &bbox, &hgen.seed());
    // CLASSES section (declare WIPEOUT for AutoCAD/CADCraft/ezdxf compatibility)
    pair(&mut out, 0, "SECTION");
    pair(&mut out, 2, "CLASSES");
    pair(&mut out, 0, "CLASS");
    pair(&mut out, 1, "WIPEOUT");
    pair(&mut out, 2, "AcDbWipeout");
    pair(&mut out, 3, "WipeOut");
    pair_i(&mut out, 90, 127);
    pair_i(&mut out, 91, 0);
    pair_i(&mut out, 280, 0);
    pair_i(&mut out, 281, 1);
    pair(&mut out, 0, "ENDSEC");
    out.push_str(&tables);
    out.push_str(&blocks);

    // ENTITIES section
    pair(&mut out, 0, "SECTION");
    pair(&mut out, 2, "ENTITIES");
    out.push_str(&entities);
    pair(&mut out, 0, "ENDSEC");

    // OBJECTS section
    out.push_str(&objects);

    // EOF
    pair(&mut out, 0, "EOF");

    DxfStoreyOutput {
        storey_id: storey_id.to_string(),
        storey_name,
        dxf_content: out,
        stats,
    }
}

/// Well-known structural handles shared by sheet renderers (`S-101`, `A-201..204`, `A-301/302`).
struct DxfDocHandles {
    root_dict_h: String,
    group_dict_h: String,
    plotstyle_dict_h: String,
    plotstyle_placeholder_h: String,
    vport_table_h: String,
    ltype_table_h: String,
    layer_table_h: String,
    style_table_h: String,
    view_table_h: String,
    ucs_table_h: String,
    appid_table_h: String,
    dimstyle_table_h: String,
    block_record_table_h: String,
    model_space_br_h: String,
    paper_space_br_h: String,
    thai_style_h: String,
    std_style_h: String,
    door_block_br_h: String,
    window_block_br_h: String,
}

impl DxfDocHandles {
    fn new(hgen: &mut HandleGen) -> Self {
        Self {
            root_dict_h: "C".to_string(),
            group_dict_h: "D".to_string(),
            plotstyle_dict_h: "E".to_string(),
            plotstyle_placeholder_h: "F".to_string(),
            vport_table_h: "8".to_string(),
            ltype_table_h: "5".to_string(),
            layer_table_h: "2".to_string(),
            style_table_h: "3".to_string(),
            view_table_h: "6".to_string(),
            ucs_table_h: "7".to_string(),
            appid_table_h: "9".to_string(),
            dimstyle_table_h: "A".to_string(),
            block_record_table_h: "1".to_string(),
            model_space_br_h: "1F".to_string(),
            paper_space_br_h: "1B".to_string(),
            thai_style_h: hgen.alloc(),
            std_style_h: hgen.alloc(),
            door_block_br_h: hgen.alloc(),
            window_block_br_h: hgen.alloc(),
        }
    }
}

/// Assembles a complete DXF R2010 (`AC1024`) UTF-8 document with `CLASSES`/`WIPEOUT` support.
fn assemble_dxf_document(
    opts: &DxfOptions,
    hgen: &mut HandleGen,
    handles: &DxfDocHandles,
    bbox: &BBox2D,
    entities: &str,
    dim_blocks: &[DimBlockDef],
    anno_scale: f64,
) -> String {
    assemble_dxf_document_with_blocks(opts, hgen, handles, bbox, entities, dim_blocks, &[], anno_scale)
}

/// Assembles a complete DXF R2010 (`AC1024`) UTF-8 document including optional embedded blocks / XREFs.
#[allow(clippy::too_many_arguments)]
fn assemble_dxf_document_with_blocks(
    opts: &DxfOptions,
    hgen: &mut HandleGen,
    handles: &DxfDocHandles,
    bbox: &BBox2D,
    entities: &str,
    dim_blocks: &[DimBlockDef],
    custom_blocks: &[CustomBlockDef],
    anno_scale: f64,
) -> String {
    let mut out = String::with_capacity(entities.len() + 16384);
    let mut tables = String::with_capacity(8192);
    write_tables_section(
        &mut tables,
        hgen,
        opts,
        bbox,
        &handles.vport_table_h,
        &handles.ltype_table_h,
        &handles.layer_table_h,
        &handles.style_table_h,
        &handles.view_table_h,
        &handles.ucs_table_h,
        &handles.appid_table_h,
        &handles.dimstyle_table_h,
        &handles.block_record_table_h,
        &handles.model_space_br_h,
        &handles.paper_space_br_h,
        &handles.door_block_br_h,
        &handles.window_block_br_h,
        &handles.std_style_h,
        &handles.thai_style_h,
        &handles.plotstyle_placeholder_h,
        dim_blocks,
        custom_blocks,
        anno_scale,
    );

    let mut blocks = String::with_capacity(4096);
    write_blocks_section(
        &mut blocks,
        hgen,
        &handles.model_space_br_h,
        &handles.paper_space_br_h,
        &handles.door_block_br_h,
        &handles.window_block_br_h,
        dim_blocks,
        custom_blocks,
    );

    let mut objects = String::with_capacity(1024);
    write_objects_section(
        &mut objects,
        &handles.root_dict_h,
        &handles.group_dict_h,
        &handles.plotstyle_dict_h,
        &handles.plotstyle_placeholder_h,
    );

    write_header_section(&mut out, opts, bbox, &hgen.seed());
    pair(&mut out, 0, "SECTION");
    pair(&mut out, 2, "CLASSES");
    pair(&mut out, 0, "CLASS");
    pair(&mut out, 1, "WIPEOUT");
    pair(&mut out, 2, "AcDbWipeout");
    pair(&mut out, 3, "WipeOut");
    pair_i(&mut out, 90, 127);
    pair_i(&mut out, 91, 0);
    pair_i(&mut out, 280, 0);
    pair_i(&mut out, 281, 1);
    pair(&mut out, 0, "ENDSEC");
    out.push_str(&tables);
    out.push_str(&blocks);

    pair(&mut out, 0, "SECTION");
    pair(&mut out, 2, "ENTITIES");
    out.push_str(entities);
    pair(&mut out, 0, "ENDSEC");

    out.push_str(&objects);
    pair(&mut out, 0, "EOF");
    out
}

/// Emits a `TEXT` entity with explicit DXF horizontal (`halign`: 0=left, 1=center, 2=right)
/// and vertical (`valign`: 0=baseline, 1=bottom, 2=middle, 3=top) alignment.
#[allow(clippy::too_many_arguments)]
fn write_text_aligned(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    x: f64,
    y: f64,
    height: f64,
    text: &str,
    halign: i32,
    valign: i32,
) {
    let h = hgen.alloc();
    pair(out, 0, "TEXT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbText");
    pair_f(out, 10, x);
    pair_f(out, 20, y);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, height);
    pair(out, 1, text);
    pair(out, 7, style);
    pair_i(out, 72, halign);
    pair_f(out, 11, x);
    pair_f(out, 21, y);
    pair_f(out, 31, 0.0);
    pair(out, 100, "AcDbText");
    pair_i(out, 73, valign);
}

// ===========================================================================
// SECTION WRITERS
// ===========================================================================

fn write_header_section(out: &mut String, opts: &DxfOptions, bbox: &BBox2D, handseed: &str) {
    pair(out, 0, "SECTION");
    pair(out, 2, "HEADER");

    pair(out, 9, "$ACADVER");
    pair(out, 1, "AC1024");

    pair(out, 9, "$DWGCODEPAGE");
    pair(out, 3, "ANSI_1252");

    pair(out, 9, "$INSUNITS");
    pair_i(out, 70, opts.units.insunits_code());

    pair(out, 9, "$MEASUREMENT");
    pair_i(out, 70, 1);

    pair(out, 9, "$LTSCALE");
    pair_f(out, 40, opts.units.scale_from_meters() * 0.5);

    pair(out, 9, "$TEXTSTYLE");
    pair(out, 7, &opts.text_style_name);

    pair(out, 9, "$DIMSTYLE");
    pair(out, 2, "DEBIM_DIM");

    pair(out, 9, "$HANDSEED");
    pair(out, 5, handseed);

    let (min_x, min_y, max_x, max_y) = if bbox.initialized {
        (bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y)
    } else {
        (0.0, 0.0, 10000.0, 10000.0)
    };

    pair(out, 9, "$EXTMIN");
    pair_f(out, 10, min_x);
    pair_f(out, 20, min_y);
    pair_f(out, 30, 0.0);

    pair(out, 9, "$EXTMAX");
    pair_f(out, 10, max_x);
    pair_f(out, 20, max_y);
    pair_f(out, 30, 0.0);

    pair(out, 0, "ENDSEC");
}

#[allow(clippy::too_many_arguments)]
fn write_tables_section(
    out: &mut String,
    hgen: &mut HandleGen,
    opts: &DxfOptions,
    bbox: &BBox2D,
    vport_table_h: &str,
    ltype_table_h: &str,
    layer_table_h: &str,
    style_table_h: &str,
    view_table_h: &str,
    ucs_table_h: &str,
    appid_table_h: &str,
    dimstyle_table_h: &str,
    block_record_table_h: &str,
    model_space_br_h: &str,
    paper_space_br_h: &str,
    door_block_br_h: &str,
    window_block_br_h: &str,
    std_style_h: &str,
    thai_style_h: &str,
    plotstyle_placeholder_h: &str,
    dim_blocks: &[DimBlockDef],
    custom_blocks: &[CustomBlockDef],
    anno_scale: f64,
) {
    pair(out, 0, "SECTION");
    pair(out, 2, "TABLES");

    // 1. VPORT (*Active centered on storey)
    let cx = if bbox.initialized { 0.5 * (bbox.min_x + bbox.max_x) } else { 5000.0 };
    let cy = if bbox.initialized { 0.5 * (bbox.min_y + bbox.max_y) } else { 5000.0 };
    let vh = if bbox.initialized {
        ((bbox.max_y - bbox.min_y).max(bbox.max_x - bbox.min_x) * 1.15).max(1000.0 * anno_scale)
    } else {
        12000.0
    };
    pair(out, 0, "TABLE");
    pair(out, 2, "VPORT");
    pair(out, 5, vport_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 1);
    {
        let h = hgen.alloc();
        pair(out, 0, "VPORT");
        pair(out, 5, &h);
        pair(out, 330, vport_table_h);
        pair(out, 100, "AcDbSymbolTableRecord");
        pair(out, 100, "AcDbViewportTableRecord");
        pair(out, 2, "*Active");
        pair_i(out, 70, 0);
        pair_f(out, 10, 0.0);
        pair_f(out, 20, 0.0);
        pair_f(out, 11, 1.0);
        pair_f(out, 21, 1.0);
        pair_f(out, 12, cx);
        pair_f(out, 22, cy);
        pair_f(out, 40, vh);
        pair_f(out, 41, 1.5);
    }
    pair(out, 0, "ENDTAB");

    // 2. LTYPE
    pair(out, 0, "TABLE");
    pair(out, 2, "LTYPE");
    pair(out, 5, ltype_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 5);
    write_ltype(out, hgen, ltype_table_h, "ByBlock", "", &[]);
    write_ltype(out, hgen, ltype_table_h, "ByLayer", "", &[]);
    write_ltype(out, hgen, ltype_table_h, "CONTINUOUS", "Solid line", &[]);
    write_ltype(out, hgen, ltype_table_h, "DASHED", "Dashed __ __ __", &[0.5, -0.25]);
    write_ltype(out, hgen, ltype_table_h, "CENTER", "Center ____ _ ____", &[1.25, -0.25, 0.25, -0.25]);
    pair(out, 0, "ENDTAB");

    // 3. LAYER
    pair(out, 0, "TABLE");
    pair(out, 2, "LAYER");
    pair(out, 5, layer_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, STANDARD_LAYERS.len() as i32);
    for lyr in STANDARD_LAYERS {
        let h = hgen.alloc();
        pair(out, 0, "LAYER");
        pair(out, 5, &h);
        pair(out, 330, layer_table_h);
        pair(out, 100, "AcDbSymbolTableRecord");
        pair(out, 100, "AcDbLayerTableRecord");
        pair(out, 2, lyr.name);
        pair_i(out, 70, 0);
        pair_i(out, 62, lyr.color);
        pair(out, 6, lyr.linetype);
        pair_i(out, 370, lyr.lineweight);
        pair(out, 390, plotstyle_placeholder_h);
    }
    pair(out, 0, "ENDTAB");

    // 4. STYLE (Standard + Thai/Unicode TrueType .ttf style)
    pair(out, 0, "TABLE");
    pair(out, 2, "STYLE");
    pair(out, 5, style_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 2);
    write_text_style(out, std_style_h, style_table_h, "Standard", "txt", None);
    write_text_style(
        out,
        thai_style_h,
        style_table_h,
        &opts.text_style_name,
        &opts.font_file,
        Some(&opts.font_family),
    );
    pair(out, 0, "ENDTAB");

    // 5. VIEW (empty)
    pair(out, 0, "TABLE");
    pair(out, 2, "VIEW");
    pair(out, 5, view_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 0);
    pair(out, 0, "ENDTAB");

    // 6. UCS (empty)
    pair(out, 0, "TABLE");
    pair(out, 2, "UCS");
    pair(out, 5, ucs_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 0);
    pair(out, 0, "ENDTAB");

    // 7. APPID (ACAD)
    pair(out, 0, "TABLE");
    pair(out, 2, "APPID");
    pair(out, 5, appid_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 1);
    {
        let h = hgen.alloc();
        pair(out, 0, "APPID");
        pair(out, 5, &h);
        pair(out, 330, appid_table_h);
        pair(out, 100, "AcDbSymbolTableRecord");
        pair(out, 100, "AcDbRegAppTableRecord");
        pair(out, 2, "ACAD");
        pair_i(out, 70, 0);
    }
    pair(out, 0, "ENDTAB");

    // 8. DIMSTYLE
    pair(out, 0, "TABLE");
    pair(out, 2, "DIMSTYLE");
    pair(out, 5, dimstyle_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, 2);
    pair(out, 100, "AcDbDimStyleTable");
    write_dimstyle(out, hgen, dimstyle_table_h, "Standard", std_style_h, anno_scale, opts.units);
    write_dimstyle(out, hgen, dimstyle_table_h, "DEBIM_DIM", thai_style_h, anno_scale, opts.units);
    pair(out, 0, "ENDTAB");

    // 9. BLOCK_RECORD
    let total_br = 4 + dim_blocks.len() + custom_blocks.len();
    pair(out, 0, "TABLE");
    pair(out, 2, "BLOCK_RECORD");
    pair(out, 5, block_record_table_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbSymbolTable");
    pair_i(out, 70, total_br as i32);
    write_block_record(out, model_space_br_h, block_record_table_h, "*Model_Space");
    write_block_record(out, paper_space_br_h, block_record_table_h, "*Paper_Space");
    write_block_record(out, door_block_br_h, block_record_table_h, "DEBIM_DOOR_1M");
    write_block_record(out, window_block_br_h, block_record_table_h, "DEBIM_WINDOW_1M");
    for db in dim_blocks {
        write_block_record(out, &db.block_record_handle, block_record_table_h, &db.name);
    }
    for cb in custom_blocks {
        write_block_record(out, &cb.block_record_handle, block_record_table_h, &cb.name);
    }
    pair(out, 0, "ENDTAB");

    pair(out, 0, "ENDSEC");
}

fn write_ltype(out: &mut String, hgen: &mut HandleGen, owner: &str, name: &str, desc: &str, pattern: &[f64]) {
    let h = hgen.alloc();
    pair(out, 0, "LTYPE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbSymbolTableRecord");
    pair(out, 100, "AcDbLinetypeTableRecord");
    pair(out, 2, name);
    pair_i(out, 70, 0);
    pair(out, 3, desc);
    pair_i(out, 72, 65);
    pair_i(out, 73, pattern.len() as i32);
    let total_len: f64 = pattern.iter().map(|v| v.abs()).sum();
    pair_f(out, 40, total_len);
    for &seg in pattern {
        pair_f(out, 49, seg);
        pair_i(out, 74, 0);
    }
}

fn write_text_style(
    out: &mut String,
    handle: &str,
    owner: &str,
    name: &str,
    font_file: &str,
    ttf_family: Option<&str>,
) {
    pair(out, 0, "STYLE");
    pair(out, 5, handle);
    pair(out, 330, owner);
    pair(out, 100, "AcDbSymbolTableRecord");
    pair(out, 100, "AcDbTextStyleTableRecord");
    pair(out, 2, name);
    pair_i(out, 70, 0);
    pair_f(out, 40, 0.0);
    pair_f(out, 41, 1.0);
    pair_f(out, 50, 0.0);
    pair_i(out, 71, 0);
    pair_f(out, 42, 2.5);
    pair(out, 3, font_file);
    pair(out, 4, "");
    if let Some(family) = ttf_family {
        // Extended TrueType font metadata recognized by AutoCAD & CADCraft
        pair(out, 1001, "ACAD");
        pair(out, 1000, family);
        pair_i(out, 1071, 34);
    }
}

fn write_dimstyle(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    name: &str,
    text_style_h: &str,
    anno_scale: f64,
    units: DxfUnits,
) {
    let h = hgen.alloc();
    pair(out, 0, "DIMSTYLE");
    pair(out, 105, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbSymbolTableRecord");
    pair(out, 100, "AcDbDimStyleTableRecord");
    pair(out, 2, name);
    pair_i(out, 70, 0);
    pair_f(out, 40, 1.0); // DIMSCALE
    pair_f(out, 41, 120.0 * anno_scale); // DIMASZ
    pair_f(out, 42, 100.0 * anno_scale); // DIMEXO
    pair_f(out, 44, 120.0 * anno_scale); // DIMEXE
    pair_f(out, 140, 180.0 * anno_scale); // DIMTXT
    pair_f(out, 147, 80.0 * anno_scale); // DIMGAP
    pair_i(out, 77, 1); // DIMTAD = above
    pair_i(out, 271, units.dim_decimals()); // DIMDEC
    pair(out, 340, text_style_h); // DIMTXSTY
}

fn write_block_record(out: &mut String, handle: &str, owner: &str, name: &str) {
    pair(out, 0, "BLOCK_RECORD");
    pair(out, 5, handle);
    pair(out, 330, owner);
    pair(out, 100, "AcDbSymbolTableRecord");
    pair(out, 100, "AcDbBlockTableRecord");
    pair(out, 2, name);
}

#[allow(clippy::too_many_arguments)]
fn write_blocks_section(
    out: &mut String,
    hgen: &mut HandleGen,
    model_space_br_h: &str,
    paper_space_br_h: &str,
    door_block_br_h: &str,
    window_block_br_h: &str,
    dim_blocks: &[DimBlockDef],
    custom_blocks: &[CustomBlockDef],
) {
    pair(out, 0, "SECTION");
    pair(out, 2, "BLOCKS");

    // *Model_Space
    write_empty_block(out, hgen, model_space_br_h, "*Model_Space");
    // *Paper_Space
    write_empty_block(out, hgen, paper_space_br_h, "*Paper_Space");

    // DEBIM_DOOR_1M: unit 1.0 door leaf + 90 deg swing arc (origin at hinge)
    write_block_begin(out, hgen, door_block_br_h, "DEBIM_DOOR_1M");
    let leaf_pts = vec![(0.0, 0.0), (0.04, 0.0), (0.04, 1.0), (0.0, 1.0)];
    write_lwpolyline(out, hgen, door_block_br_h, "0", &leaf_pts, true);
    write_arc(out, hgen, door_block_br_h, "0", 0.0, 0.0, 1.0, 0.0, 90.0);
    write_block_end(out, hgen, door_block_br_h);

    // DEBIM_WINDOW_1M: unit 1.0 x 1.0 window centered at (0,0)
    write_block_begin(out, hgen, window_block_br_h, "DEBIM_WINDOW_1M");
    let frame_pts = vec![(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)];
    write_lwpolyline(out, hgen, window_block_br_h, "0", &frame_pts, true);
    write_line(out, hgen, window_block_br_h, "0", -0.5, -0.15, 0.5, -0.15);
    write_line(out, hgen, window_block_br_h, "0", -0.5, 0.15, 0.5, 0.15);
    write_block_end(out, hgen, window_block_br_h);

    // Anonymous dimension geometry blocks (*D1, *D2, ...)
    for db in dim_blocks {
        write_block_begin(out, hgen, &db.block_record_handle, &db.name);
        out.push_str(&db.body);
        write_block_end(out, hgen, &db.block_record_handle);
    }

    // Custom embedded blocks (flags=0) and external references / XREFs (flags=4, xref_path != "")
    for cb in custom_blocks {
        write_block_begin_ex(out, hgen, &cb.block_record_handle, &cb.name, cb.flags, &cb.xref_path);
        if cb.flags & 4 == 0 && !cb.body.is_empty() {
            out.push_str(&cb.body);
        }
        write_block_end(out, hgen, &cb.block_record_handle);
    }

    pair(out, 0, "ENDSEC");
}

fn write_empty_block(out: &mut String, hgen: &mut HandleGen, owner_br: &str, name: &str) {
    write_block_begin(out, hgen, owner_br, name);
    write_block_end(out, hgen, owner_br);
}

fn write_block_begin(out: &mut String, hgen: &mut HandleGen, owner_br: &str, name: &str) {
    let flags = if name.starts_with("*D") { 1 } else { 0 };
    write_block_begin_ex(out, hgen, owner_br, name, flags, "");
}

fn write_block_begin_ex(
    out: &mut String,
    hgen: &mut HandleGen,
    owner_br: &str,
    name: &str,
    flags: i32,
    xref_path: &str,
) {
    let h = hgen.alloc();
    pair(out, 0, "BLOCK");
    pair(out, 5, &h);
    pair(out, 330, owner_br);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, "0");
    pair(out, 100, "AcDbBlockBegin");
    pair(out, 2, name);
    pair_i(out, 70, flags);
    pair_f(out, 10, 0.0);
    pair_f(out, 20, 0.0);
    pair_f(out, 30, 0.0);
    pair(out, 3, name);
    pair(out, 1, xref_path);
}

fn write_block_end(out: &mut String, hgen: &mut HandleGen, owner_br: &str) {
    let h = hgen.alloc();
    pair(out, 0, "ENDBLK");
    pair(out, 5, &h);
    pair(out, 330, owner_br);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, "0");
    pair(out, 100, "AcDbBlockEnd");
}

fn write_objects_section(
    out: &mut String,
    root_dict_h: &str,
    group_dict_h: &str,
    plotstyle_dict_h: &str,
    plotstyle_placeholder_h: &str,
) {
    pair(out, 0, "SECTION");
    pair(out, 2, "OBJECTS");

    // Root DICTIONARY
    pair(out, 0, "DICTIONARY");
    pair(out, 5, root_dict_h);
    pair(out, 330, "0");
    pair(out, 100, "AcDbDictionary");
    pair_i(out, 281, 1);
    pair(out, 3, "ACAD_GROUP");
    pair(out, 350, group_dict_h);
    pair(out, 3, "ACAD_PLOTSTYLENAME");
    pair(out, 350, plotstyle_dict_h);

    // ACAD_GROUP dictionary
    pair(out, 0, "DICTIONARY");
    pair(out, 5, group_dict_h);
    pair(out, 330, root_dict_h);
    pair(out, 100, "AcDbDictionary");
    pair_i(out, 281, 1);

    // ACAD_PLOTSTYLENAME dictionary with default Normal placeholder
    pair(out, 0, "ACDBDICTIONARYWDFLT");
    pair(out, 5, plotstyle_dict_h);
    pair(out, 330, root_dict_h);
    pair(out, 100, "AcDbDictionary");
    pair_i(out, 281, 1);
    pair(out, 3, "Normal");
    pair(out, 350, plotstyle_placeholder_h);
    pair(out, 100, "AcDbDictionaryWithDefault");
    pair(out, 340, plotstyle_placeholder_h);

    pair(out, 0, "ACDBPLACEHOLDER");
    pair(out, 5, plotstyle_placeholder_h);
    pair(out, 330, plotstyle_dict_h);

    pair(out, 0, "ENDSEC");
}

// ===========================================================================
// ENTITY WRITERS
// ===========================================================================

#[allow(clippy::too_many_arguments)]
fn write_line_lt(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    linetype: &str,
) {
    let h = hgen.alloc();
    pair(out, 0, "LINE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 6, linetype);
    pair(out, 100, "AcDbLine");
    pair_f(out, 10, x1);
    pair_f(out, 20, y1);
    pair_f(out, 30, 0.0);
    pair_f(out, 11, x2);
    pair_f(out, 21, y2);
    pair_f(out, 31, 0.0);
}

#[allow(clippy::too_many_arguments)]
fn write_circle_lt(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    cx: f64,
    cy: f64,
    radius: f64,
    linetype: &str,
) {
    let h = hgen.alloc();
    pair(out, 0, "CIRCLE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 6, linetype);
    pair(out, 100, "AcDbCircle");
    pair_f(out, 10, cx);
    pair_f(out, 20, cy);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, radius);
}

fn write_wipeout(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    pts: &[(f64, f64)],
) {
    if pts.len() < 3 {
        return;
    }
    let min_x = pts.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
    let max_x = pts.iter().map(|p| p.0).fold(f64::NEG_INFINITY, f64::max);
    let min_y = pts.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
    let max_y = pts.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
    let w = (max_x - min_x).max(1e-6);
    let h_dim = (max_y - min_y).max(1e-6);

    let h = hgen.alloc();
    pair(out, 0, "WIPEOUT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbWipeout");
    pair_i(out, 90, 0);
    pair_f(out, 10, min_x);
    pair_f(out, 20, min_y);
    pair_f(out, 30, 0.0);
    pair_f(out, 11, w);
    pair_f(out, 21, 0.0);
    pair_f(out, 31, 0.0);
    pair_f(out, 12, 0.0);
    pair_f(out, 22, h_dim);
    pair_f(out, 32, 0.0);
    pair_f(out, 13, 1.0);
    pair_f(out, 23, 1.0);
    pair(out, 340, "0");
    pair_i(out, 70, 7);
    pair_i(out, 280, 1);
    pair_i(out, 281, 50);
    pair_i(out, 282, 50);
    pair_i(out, 283, 0);
    pair(out, 360, "0");
    pair_i(out, 71, 2);
    pair_i(out, 91, (pts.len() + 1) as i32);
    for &(px, py) in pts {
        let u = (px - min_x) / w - 0.5;
        let v = 0.5 - (py - min_y) / h_dim;
        pair_f(out, 14, u);
        pair_f(out, 24, v);
    }
    let first = pts[0];
    pair_f(out, 14, (first.0 - min_x) / w - 0.5);
    pair_f(out, 24, 0.5 - (first.1 - min_y) / h_dim);
    pair_i(out, 290, 0);
}

fn write_line(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
) {
    let h = hgen.alloc();
    pair(out, 0, "LINE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbLine");
    pair_f(out, 10, x1);
    pair_f(out, 20, y1);
    pair_f(out, 30, 0.0);
    pair_f(out, 11, x2);
    pair_f(out, 21, y2);
    pair_f(out, 31, 0.0);
}

fn write_circle(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    cx: f64,
    cy: f64,
    radius: f64,
) {
    let h = hgen.alloc();
    pair(out, 0, "CIRCLE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbCircle");
    pair_f(out, 10, cx);
    pair_f(out, 20, cy);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, radius);
}

#[allow(clippy::too_many_arguments)]
fn write_arc(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    cx: f64,
    cy: f64,
    radius: f64,
    start_deg: f64,
    end_deg: f64,
) {
    let h = hgen.alloc();
    pair(out, 0, "ARC");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbCircle");
    pair_f(out, 10, cx);
    pair_f(out, 20, cy);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, radius);
    pair(out, 100, "AcDbArc");
    pair_f(out, 50, start_deg);
    pair_f(out, 51, end_deg);
}

#[allow(clippy::too_many_arguments)]
fn write_lwpolyline_lt(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    pts: &[(f64, f64)],
    closed: bool,
    linetype: &str,
) {
    if pts.len() < 2 {
        return;
    }
    let h = hgen.alloc();
    pair(out, 0, "LWPOLYLINE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 6, linetype);
    pair(out, 100, "AcDbPolyline");
    pair_i(out, 90, pts.len() as i32);
    pair_i(out, 70, if closed { 1 } else { 0 });
    for &(x, y) in pts {
        pair_f(out, 10, x);
        pair_f(out, 20, y);
    }
}

fn write_lwpolyline(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    pts: &[(f64, f64)],
    closed: bool,
) {
    if pts.len() < 2 {
        return;
    }
    let h = hgen.alloc();
    pair(out, 0, "LWPOLYLINE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbPolyline");
    pair_i(out, 90, pts.len() as i32);
    pair_i(out, 70, if closed { 1 } else { 0 });
    for &(x, y) in pts {
        pair_f(out, 10, x);
        pair_f(out, 20, y);
    }
}

fn write_lwpolyline_bulged(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    pts: &[(f64, f64, f64)],
    closed: bool,
) {
    if pts.len() < 2 {
        return;
    }
    let h = hgen.alloc();
    pair(out, 0, "LWPOLYLINE");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbPolyline");
    pair_i(out, 90, pts.len() as i32);
    pair_i(out, 70, if closed { 1 } else { 0 });
    for &(x, y, bulge) in pts {
        pair_f(out, 10, x);
        pair_f(out, 20, y);
        if bulge.abs() > 1e-9 {
            pair_f(out, 42, bulge);
        }
    }
}

fn write_solid_hatch(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    pts: &[(f64, f64)],
) {
    if pts.len() < 3 {
        return;
    }
    let h = hgen.alloc();
    pair(out, 0, "HATCH");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbHatch");
    pair_f(out, 10, 0.0);
    pair_f(out, 20, 0.0);
    pair_f(out, 30, 0.0);
    pair_f(out, 210, 0.0);
    pair_f(out, 220, 0.0);
    pair_f(out, 230, 1.0);
    pair(out, 2, "SOLID");
    pair_i(out, 70, 1); // solid fill flag
    pair_i(out, 71, 0); // non-associative
    pair_i(out, 91, 1); // 1 boundary path
    // Polyline boundary path (bit 2 = polyline)
    pair_i(out, 92, 2);
    pair_i(out, 72, 0); // no bulge
    pair_i(out, 73, 1); // closed
    pair_i(out, 93, pts.len() as i32);
    for &(x, y) in pts {
        pair_f(out, 10, x);
        pair_f(out, 20, y);
    }
    pair_i(out, 97, 0); // 0 source boundary objects
    pair_i(out, 75, 0); // normal hatch style
    pair_i(out, 76, 1); // predefined pattern
    pair_i(out, 98, 0); // 0 seed points
}

#[allow(clippy::too_many_arguments)]
fn write_insert(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    block_name: &str,
    x: f64,
    y: f64,
    scale_x: f64,
    scale_y: f64,
    rotation_deg: f64,
) {
    let h = hgen.alloc();
    pair(out, 0, "INSERT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbBlockReference");
    pair(out, 2, block_name);
    pair_f(out, 10, x);
    pair_f(out, 20, y);
    pair_f(out, 30, 0.0);
    pair_f(out, 41, scale_x);
    pair_f(out, 42, scale_y);
    pair_f(out, 43, 1.0);
    pair_f(out, 50, rotation_deg);
}

#[allow(clippy::too_many_arguments)]
fn write_text_centered(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    x: f64,
    y: f64,
    height: f64,
    text: &str,
) {
    let h = hgen.alloc();
    pair(out, 0, "TEXT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbText");
    pair_f(out, 10, x);
    pair_f(out, 20, y);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, height);
    pair(out, 1, text);
    pair(out, 7, style);
    pair_i(out, 72, 1); // Horizontal center
    pair_f(out, 11, x);
    pair_f(out, 21, y);
    pair_f(out, 31, 0.0);
    pair(out, 100, "AcDbText");
    pair_i(out, 73, 2); // Vertical middle
}

#[allow(clippy::too_many_arguments)]
fn write_mtext(
    out: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    x: f64,
    y: f64,
    height: f64,
    text: &str,
) {
    let h = hgen.alloc();
    pair(out, 0, "MTEXT");
    pair(out, 5, &h);
    pair(out, 330, owner);
    pair(out, 100, "AcDbEntity");
    pair(out, 8, layer);
    pair(out, 100, "AcDbMText");
    pair_f(out, 10, x);
    pair_f(out, 20, y);
    pair_f(out, 30, 0.0);
    pair_f(out, 40, height);
    pair_f(out, 41, 0.0); // no fixed wrap box
    pair_i(out, 71, 5); // Middle Center attachment
    pair_i(out, 72, 1); // Left-to-right
    pair(out, 1, text);
    pair(out, 7, style);
}

/// Emits a native rotated linear `DIMENSION` entity AND its pre-rendered anonymous `*D<n>` block
/// so both AutoCAD and CADCraft display it accurately on open while keeping it natively editable.
/// Extract the raw inner body of the `ENTITIES` section from an external DXF file
/// so BYO CAD blocks (`--blocks-dir`) can be embedded directly as native DXF `BLOCK` definitions.
fn extract_dxf_entities_section(raw: &str) -> Option<String> {
    let lines: Vec<&str> = raw.lines().collect();
    let mut i = 0;
    while i + 3 < lines.len() {
        if lines[i].trim() == "0"
            && lines[i + 1].trim().eq_ignore_ascii_case("SECTION")
            && lines[i + 2].trim() == "2"
            && lines[i + 3].trim().eq_ignore_ascii_case("ENTITIES")
        {
            let start = i + 4;
            let mut j = start;
            while j + 1 < lines.len() {
                if lines[j].trim() == "0" && lines[j + 1].trim().eq_ignore_ascii_case("ENDSEC") {
                    if j > start {
                        let mut out = lines[start..j].join("\n");
                        out.push('\n');
                        return Some(out);
                    }
                    return None;
                }
                j += 2;
            }
            return None;
        }
        i += 1;
    }
    None
}

#[allow(clippy::too_many_arguments)]
fn emit_linear_dimension(
    entities: &mut String,
    dim_blocks: &mut Vec<DimBlockDef>,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    dim_idx: usize,
    p1: (f64, f64),
    p2: (f64, f64),
    dim_line_pt: (f64, f64),
    vertical: bool,
    anno_scale: f64,
    units: DxfUnits,
) {
    emit_linear_dimension_text(
        entities,
        dim_blocks,
        hgen,
        owner,
        layer,
        style,
        dim_idx,
        p1,
        p2,
        dim_line_pt,
        vertical,
        anno_scale,
        units,
        None,
    );
}

#[allow(clippy::too_many_arguments)]
fn emit_linear_dimension_text(
    entities: &mut String,
    dim_blocks: &mut Vec<DimBlockDef>,
    hgen: &mut HandleGen,
    owner: &str,
    layer: &str,
    style: &str,
    dim_idx: usize,
    p1: (f64, f64),
    p2: (f64, f64),
    dim_line_pt: (f64, f64),
    vertical: bool,
    anno_scale: f64,
    units: DxfUnits,
    text_override: Option<&str>,
) {
    let block_name = format!("*D{}", dim_idx);
    let block_br_h = hgen.alloc();

    let (d1, d2, mid, value, rot_deg) = if vertical {
        let x = dim_line_pt.0;
        let d1 = (x, p1.1);
        let d2 = (x, p2.1);
        let mid = (x - 140.0 * anno_scale, 0.5 * (p1.1 + p2.1));
        let val = (p2.1 - p1.1).abs();
        (d1, d2, mid, val, 90.0)
    } else {
        let y = dim_line_pt.1;
        let d1 = (p1.0, y);
        let d2 = (p2.0, y);
        let mid = (0.5 * (p1.0 + p2.0), y + 140.0 * anno_scale);
        let val = (p2.0 - p1.0).abs();
        (d1, d2, mid, val, 0.0)
    };

    let default_label = match units {
        DxfUnits::Mm => format!("{:.2}", value / 1000.0),
        DxfUnits::M => format!("{:.2}", value),
    };
    let label = text_override.unwrap_or(&default_label);

    // Build pre-rendered geometry inside *D<n> block
    let mut blk_body = String::with_capacity(512);
    let tick = 80.0 * anno_scale;
    // Extension lines
    write_line(&mut blk_body, hgen, &block_br_h, "0", p1.0, p1.1, d1.0, d1.1);
    write_line(&mut blk_body, hgen, &block_br_h, "0", p2.0, p2.1, d2.0, d2.1);
    // Dimension line
    write_line(&mut blk_body, hgen, &block_br_h, "0", d1.0, d1.1, d2.0, d2.1);
    // Architectural 45-degree ticks at endpoints
    write_line(&mut blk_body, hgen, &block_br_h, "0", d1.0 - tick, d1.1 - tick, d1.0 + tick, d1.1 + tick);
    write_line(&mut blk_body, hgen, &block_br_h, "0", d2.0 - tick, d2.1 - tick, d2.0 + tick, d2.1 + tick);
    // Dimension text
    write_mtext(
        &mut blk_body,
        hgen,
        &block_br_h,
        "0",
        style,
        mid.0,
        mid.1,
        180.0 * anno_scale,
        label,
    );

    dim_blocks.push(DimBlockDef {
        name: block_name.clone(),
        block_record_handle: block_br_h,
        body: blk_body,
    });

    // Emit DIMENSION entity in model space
    let h = hgen.alloc();
    pair(entities, 0, "DIMENSION");
    pair(entities, 5, &h);
    pair(entities, 330, owner);
    pair(entities, 100, "AcDbEntity");
    pair(entities, 8, layer);
    pair(entities, 100, "AcDbDimension");
    pair(entities, 2, &block_name);
    pair_f(entities, 10, d2.0);
    pair_f(entities, 20, d2.1);
    pair_f(entities, 30, 0.0);
    pair_f(entities, 11, mid.0);
    pair_f(entities, 21, mid.1);
    pair_f(entities, 31, 0.0);
    pair_i(entities, 70, 32); // Rotated/linear dimension + unique block flag
    pair_i(entities, 71, 5); // Middle center attachment
    if let Some(txt) = text_override {
        pair(entities, 1, txt);
    }
    pair(entities, 3, "DEBIM_DIM");
    pair(entities, 100, "AcDbAlignedDimension");
    pair_f(entities, 13, p1.0);
    pair_f(entities, 23, p1.1);
    pair_f(entities, 33, 0.0);
    pair_f(entities, 14, p2.0);
    pair_f(entities, 24, p2.1);
    pair_f(entities, 34, 0.0);
    pair_f(entities, 50, rot_deg);
    pair(entities, 100, "AcDbRotatedDimension");
}

// ===========================================================================
// GEOMETRY HELPERS
// ===========================================================================

fn emit_radial_grid(
    entities: &mut String,
    hgen: &mut HandleGen,
    owner: &str,
    origin: [f64; 2],
    axes_r: &HashMap<String, f64>,
    axes_theta: &HashMap<String, f64>,
    u: f64,
    ext: f64,
    bbox: &mut BBox2D,
) {
    let ox = origin[0] * u;
    let oy = origin[1] * u;
    let max_r = axes_r.values().copied().fold(0.0_f64, f64::max) * u;

    for &r in axes_r.values() {
        let ru = r * u;
        if ru > 1e-6 {
            write_circle(entities, hgen, owner, "A-GRID", ox, oy, ru);
            bbox.include(ox - ru, oy - ru);
            bbox.include(ox + ru, oy + ru);
        }
    }
    for &theta_deg in axes_theta.values() {
        let rad = theta_deg.to_radians();
        let ex = ox + (max_r + ext) * rad.cos();
        let ey = oy + (max_r + ext) * rad.sin();
        write_line(entities, hgen, owner, "A-GRID", ox, oy, ex, ey);
        bbox.include(ex, ey);
    }
}

/// Computes the 4 corners of a thick wall/curtain-wall segment centered on `(x1,y1)->(x2,y2)`.
fn segment_rect(x1: f64, y1: f64, x2: f64, y2: f64, thickness: f64) -> Option<Vec<(f64, f64)>> {
    let dx = x2 - x1;
    let dy = y2 - y1;
    let len = (dx * dx + dy * dy).sqrt();
    if len < 1e-6 {
        return None;
    }
    let nx = -dy / len * (thickness * 0.5);
    let ny = dx / len * (thickness * 0.5);
    Some(vec![
        (x1 + nx, y1 + ny),
        (x2 + nx, y2 + ny),
        (x2 - nx, y2 - ny),
        (x1 - nx, y1 - ny),
    ])
}

/// Computes the 4 corners of a rectangle centered at `(cx, cy)` rotated by `rotation_deg`.
fn rect_corners(cx: f64, cy: f64, w: f64, d: f64, rotation_deg: f64) -> Vec<(f64, f64)> {
    let hw = w * 0.5;
    let hd = d * 0.5;
    let rad = rotation_deg.to_radians();
    let cos = rad.cos();
    let sin = rad.sin();
    let local = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)];
    local
        .iter()
        .map(|&(lx, ly)| (cx + lx * cos - ly * sin, cy + lx * sin + ly * cos))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse_manifest_str;
    use crate::spatial::resolve_manifest;

    const SAMPLE_THAI_YAML: &str = r#"
project:
  id: TH-HOUSE-01
  name: บ้านพักอาศัย 2 ชั้น
spatial_structure:
  storeys:
    - id: L1
      name: ชั้น 1
      elevation: 0.0
      height: 3.2
    - id: L2
      name: ชั้น 2
      elevation: 3.2
      height: 3.0
grids:
  axes_x: { A: 0.0, B: 4.0, C: 8.0 }
  axes_y: { "1": 0.0, "2": 5.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { shape: BOX, width: 0.25, depth: 0.25 }
    placement: { grid: ["A", "1"], base_storey: L1 }
  - class: IfcWall
    tag: W1
    thickness: 0.15
    placement: { from_grid: ["A", "1"], to_grid: ["C", "1"], storey: L1 }
  - class: IfcDoor
    tag: D1
    host_wall: W1
    overall_width: 0.90
    overall_height: 2.05
    placement: { storey: L1 }
  - class: IfcSpace
    tag: RM1
    name: ห้องน้ำ
    placement:
      storey: L1
      boundary: [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]]
  - class: IfcColumn
    tag: C2
    profile: { shape: BOX, width: 0.25, depth: 0.25 }
    placement: { grid: ["B", "2"], base_storey: L2 }
"#;

    #[test]
    fn test_compile_all_storeys_produces_one_dxf_per_storey() {
        let manifest = parse_manifest_str(SAMPLE_THAI_YAML).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        let outputs = compile_all_storeys_to_dxf(&resolved, &DxfOptions::default());

        assert_eq!(outputs.len(), 2);
        assert_eq!(outputs[0].storey_id, "L1");
        assert_eq!(outputs[1].storey_id, "L2");

        let l1 = &outputs[0].dxf_content;
        assert!(l1.contains("AC1024"));
        assert!(l1.contains("THSarabunNew.ttf"));
        assert!(l1.contains("TH Sarabun New"));
        assert!(l1.contains("ห้องน้ำ\\P+0.00m\\PF:F3"));
        assert!(l1.contains("DEBIM_DOOR_1M"));
        assert!(l1.contains("DIMENSION"));
        assert!(l1.contains("HATCH"));
        assert!(l1.ends_with("EOF\n"));
        assert_eq!(outputs[0].stats.columns, 1);
        assert_eq!(outputs[0].stats.walls, 1);
        assert_eq!(outputs[0].stats.openings, 1);
        assert_eq!(outputs[0].stats.spaces, 1);

        // L2 should only have C2, not L1's wall or room
        let l2 = &outputs[1].dxf_content;
        assert_eq!(outputs[1].stats.columns, 1);
        assert_eq!(outputs[1].stats.walls, 0);
        assert!(!l2.contains("ห้องน้ำ"));
    }
}
