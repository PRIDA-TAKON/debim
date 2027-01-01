use clap::{Parser, Subcommand};
use std::path::PathBuf;

#[derive(Parser, Debug)]
#[command(
    name = "debim",
    version = "2.2.4",
    about = "High-Performance Rust Core & Extensible OpenBIM CLI for AI Agents and Engineers",
    long_about = "debim CLI v2.0 - Powered by a high-performance Rust micro-core and pluggable multi-language extension ecosystem."
)]
pub struct Cli {
    #[command(subcommand)]
    pub command: Commands,
}

#[derive(Subcommand, Debug)]
pub enum Commands {
    /// Scaffolds a new deBIM v2.0 project directory with starter .debim & YAML templates
    Init {
        /// Target directory to initialize (defaults to current directory)
        #[arg(default_value = ".")]
        dir: PathBuf,

        /// Project template: house or radial
        #[arg(short = 't', long = "template", default_value = "house")]
        template: String,

        /// Overwrite existing files if present
        #[arg(long = "force", default_value_t = false)]
        force: bool,
    },

    /// Prints a compact, zero-shot AI-friendly .debim specification or JSON Schema
    Schema {
        /// Output format: text (compact AI spec) or json (JSON Schema)
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Prints authoring guides for YAML templates (rules, prices, formulas, calc, spec, extras, all)
    Guide {
        /// Guide topic: rules, prices, formulas, calc, spec, extras, or all (omit to list topics)
        topic: Option<String>,
    },

    /// Validates a .debim or project.yaml manifest for structural and schema integrity
    Validate {
        /// Path to the project manifest (e.g. project.yaml or house.debim)
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output format: text or json (machine-readable AI diagnostics)
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,

        /// Strict mode: treat all warnings (CW winding, unused storeys, unknown materials, duplicate tags) as errors
        #[arg(long = "strict", default_value_t = false)]
        strict: bool,
    },

    /// Performs structural continuity, floating column, and building code compliance audit
    Audit {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Built-in rule template name (e.g. th_mr55_full, bma_ordinance_2544, bkk_zone_y3, bkk_zone_k1) or path to YAML/JSON rules file
        #[arg(short = 'r', long = "rules")]
        rules: Option<PathBuf>,

        /// List available built-in law and zoning rule templates
        #[arg(long = "list-rules", default_value_t = false)]
        list_rules: bool,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Verifies 3D contact & load-path continuity from ground/footings (pure Rust, zero shapely)
    Physics {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,

        /// Vertical/XY contact tolerance in meters
        #[arg(long = "tol", default_value_t = 0.005)]
        tol: f64,

        /// Override ground elevation (meters)
        #[arg(long = "ground-z")]
        ground_z: Option<f64>,

        /// Additional anchor selectors (e.g. tag:F-*, class:IfcPile, storey:SUBGRADE)
        #[arg(long = "anchors")]
        anchors: Vec<String>,

        /// Allow lateral load transfer through beams/walls
        #[arg(long = "allow-lateral", default_value_t = true, action = clap::ArgAction::SetTrue)]
        allow_lateral: bool,

        /// Disable lateral load transfer
        #[arg(long = "no-allow-lateral", default_value_t = false, conflicts_with = "allow_lateral")]
        no_allow_lateral: bool,
    },

    /// Generates deduplicated IfcWall, IfcDoor, and optional IfcStair from settled IfcSpace boxes
    #[command(name = "space-to-walls")]
    SpaceToWalls {
        /// Path to the project manifest containing IfcSpace boxes
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output manifest path (overwrites input if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Exterior wall thickness in meters
        #[arg(long = "ext-thickness", default_value_t = 0.20)]
        ext_thickness: f64,

        /// Interior wall thickness in meters
        #[arg(long = "int-thickness", default_value_t = 0.12)]
        int_thickness: f64,

        /// Automatically place IfcDoor elements from must_connect adjacencies
        #[arg(long = "auto-doors", default_value_t = true)]
        auto_doors: bool,

        /// Automatically generate IfcStair for multi-storey manifests without stairs
        #[arg(long = "with-stairs", default_value_t = false)]
        with_stairs: bool,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Generates radial or orthogonal grid framing IfcBeam elements for slabs and roofs
    Frame {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output manifest path (overwrites input if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Framing target: floor, roof, or both
        #[arg(long = "target", default_value = "both")]
        target: String,

        /// Floor framing mode: grid or radial
        #[arg(long = "floor-mode", default_value = "grid")]
        floor_mode: String,

        /// Roof framing mode: radial or grid
        #[arg(long = "roof-mode", default_value = "radial")]
        roof_mode: String,

        /// Orthogonal grid spacing in meters
        #[arg(long = "spacing", default_value_t = 1.0)]
        spacing: f64,

        /// Radial spoke/rafter count
        #[arg(long = "spokes", default_value_t = 12)]
        spokes: usize,

        /// Concentric ring/purlin step in meters
        #[arg(long = "ring-step", default_value_t = 1.5)]
        ring_step: f64,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Starts the zero-dependency pure-Rust stdio MCP (Model Context Protocol) server
    Mcp,

    /// Reads and summarizes an ASCII DXF file in pure Rust (zero ezdxf dependency)
    #[command(name = "dxf-read")]
    DxfRead {
        /// Path to the input ASCII .dxf file
        #[arg(short = 'i', long = "input")]
        input: PathBuf,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,

        /// Optional output file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,
    },

    /// Computes Quantitative Take-Off (QTO) for concrete, rebar, and formwork
    Qto {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output format: table, json, csv
        #[arg(short = 'f', long = "format", default_value = "table")]
        format: String,

        /// Optional custom formulas.yaml / formulas.json for waste & material ratios
        #[arg(long = "formulas")]
        formulas: Option<PathBuf>,
    },

    /// Computes Bill of Quantities (BOQ) with pricing catalog, formulas, assemblies, FX, markups/tax & Thai Factor F
    Boq {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Path to price catalog (YAML/JSON)
        #[arg(short = 'p', long = "prices")]
        prices: Option<PathBuf>,

        /// Path to customizable formulas.yaml / formulas.json (waste, FX, assemblies, markups, scope rules)
        #[arg(long = "formulas")]
        formulas: Option<PathBuf>,

        /// Path to specs.yaml / spec_map.yaml (CSI MasterFormat specification book)
        #[arg(short = 's', long = "specs")]
        specs: Option<PathBuf>,

        /// Custom Factor F multiplier (defaults to formulas.yaml or Thai CGD v480 table)
        #[arg(long = "factor-f")]
        factor_f: Option<f64>,

        /// Output directory (for Final BOQ bundle) or CSV file path (legacy mode)
        #[arg(short = 'o', long = "output", alias = "out-dir")]
        output: Option<PathBuf>,

        /// Output format: table or json
        #[arg(short = 'f', long = "format", default_value = "table")]
        format: String,
    },

    /// Emits the Intermediate Representation (JSON IR) to STDOUT or a file
    Ir {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output path for JSON IR (defaults to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Format output with pretty indentation
        #[arg(long = "pretty", default_value_t = true)]
        pretty: bool,
    },

    /// Compiles manifest to ISO 19650 IFC4 building model (Native Rust or ifcopenshell)
    Compile {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output IFC file path
        #[arg(short = 'o', long = "output", default_value = "model.ifc")]
        output: PathBuf,

        /// Compilation backend: native (Rust fast STEP writer) or ifcopenshell (extension)
        #[arg(short = 'b', long = "backend", default_value = "native")]
        backend: String,

        /// Strict mode: abort compilation if any warnings are present
        #[arg(long = "strict", default_value_t = false)]
        strict: bool,
    },

    /// Exports 2D architectural floor plans to DXF R2010 UTF-8 (1 storey = 1 .dxf file, Native Rust)
    Dxf {
        /// Path to the project manifest (e.g. project.yaml or house.debim)
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output directory (1 storey = 1 .dxf) or single .dxf file path (when --storey is set)
        #[arg(short = 'o', long = "output", default_value = "dxf_out")]
        output: PathBuf,

        /// Export only a specific storey ID (omit to export all storeys as separate .dxf files)
        #[arg(short = 's', long = "storey")]
        storey: Option<String>,

        /// Export a named sheet (A-101, A-102, S-101, A-201..A-204, A-301, A-302, or 'all')
        #[arg(long = "sheet")]
        sheet: Option<String>,

        /// Drawing units: mm (default) or m
        #[arg(long = "units", default_value = "mm")]
        units: String,

        /// TrueType font file (.ttf) for Thai/Unicode text styles (CADCraft compatible)
        #[arg(long = "font", default_value = "THSarabunNew.ttf")]
        font: String,

        /// Optional font family name for ACAD XDATA (auto-inferred from --font if omitted)
        #[arg(long = "font-family")]
        font_family: Option<String>,

        /// Architectural drawing scale denominator (default 100 for 1:100)
        #[arg(long = "scale", default_value_t = 100.0)]
        scale: f64,

        /// Omit solid hatches on walls and columns
        #[arg(long = "no-hatch", default_value_t = false)]
        no_hatch: bool,

        /// Omit linear grid dimensions
        #[arg(long = "no-dims", default_value_t = false)]
        no_dims: bool,

        /// Omit structural slab/beam overlays (S-SLAB, S-BEAM) for clean architectural floor plans (A-101/A-102)
        #[arg(long = "arch-only", default_value_t = false)]
        arch_only: bool,

        /// Optional directory of external DXF block files (<fixture_type>.dxf or <tag>.dxf) overriding built-in procedural symbols
        #[arg(long = "blocks-dir")]
        blocks_dir: Option<PathBuf>,

        /// Grid line extension beyond outer axes in mm at 1:100 (default 1500)
        #[arg(long = "grid-ext-mm", default_value_t = 1500.0)]
        grid_ext_mm: f64,

        /// Inner (bay) grid dimension line offset from outer axis in mm at 1:100 (default 1125)
        #[arg(long = "dim-offset-1-mm", default_value_t = 1125.0)]
        dim_offset_1_mm: f64,

        /// Outer (overall) grid dimension line offset from outer axis in mm at 1:100 (default 2175)
        #[arg(long = "dim-offset-2-mm", default_value_t = 2175.0)]
        dim_offset_2_mm: f64,

        /// Architectural floor-plan background mode for MEP & RCP sheets: inline, block (default), or xref
        #[arg(long = "arch-bg", default_value = "block")]
        arch_bg: String,

        /// Strict mode: abort export if any validation warnings are present
        #[arg(long = "strict", default_value_t = false)]
        strict: bool,
    },

    /// Compares two .debim manifests and reports added/removed/modified elements, QTO & BOQ deltas
    Diff {
        /// Base manifest file (v1)
        base: PathBuf,

        /// Target manifest file (v2)
        target: PathBuf,

        /// Optional price catalog (YAML/JSON) for BOQ cost delta
        #[arg(short = 'p', long = "prices")]
        prices: Option<PathBuf>,

        /// Output format: text, markdown, json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Runs user-customizable structural or electrical calculations over JSON IR
    Calc {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Path to calc_structural.yaml or calc_electrical.yaml
        #[arg(short = 'c', long = "config")]
        config: PathBuf,

        /// Output format: text, json, markdown
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,

        /// Optional output file path
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,
    },

    /// Specification book compiler (spec_map.yaml -> Markdown)
    Spec {
        #[command(subcommand)]
        subcmd: SpecCommands,
    },

    /// Generates a standalone Three.js InstancedMesh 3D HTML viewer directly from .debim (Zero-Python)
    View {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output HTML viewer file path
        #[arg(short = 'o', long = "output", default_value = "viewer.html")]
        output: PathBuf,

        /// Optional custom HTML viewer template path (overrides DEBIM_VIEWER_TEMPLATE and built-in template)
        #[arg(long = "template")]
        template: Option<PathBuf>,
    },

    /// Imports an IFC file (IFC4/IFC2X3/IFC4X3) and converts it to declarative .debim / project.yaml
    Import {
        /// Path to the input IFC file
        #[arg(short = 'i', long = "input")]
        input: PathBuf,

        /// Output path for the converted manifest (e.g. project.yaml or model.debim)
        #[arg(short = 'o', long = "output", default_value = "project.yaml")]
        output: PathBuf,

        /// Importer engine: rust (native Zero-Python, default), hybrid (Rust + Python CSG fallback), or python (legacy IfcOpenShell)
        #[arg(long = "engine", default_value = "rust")]
        engine: String,

        /// Strict geometry mode: flag CSG boolean solids for fallback instead of base-solid approximation
        #[arg(long = "strict-geometry", default_value_t = false)]
        strict_geometry: bool,
    },

    /// Prints a high-level project summary (grid footprint, storeys, IFC counts, QTO, optional budget)
    #[command(alias = "info")]
    Summary {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Optional price catalog (YAML/JSON) to include estimated budget
        #[arg(short = 'p', long = "prices")]
        prices: Option<PathBuf>,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Splits a monolithic .debim manifest into modular files under models/
    Split {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output directory (defaults to manifest's parent directory)
        #[arg(short = 'o', long = "output-dir")]
        output_dir: Option<PathBuf>,

        /// Grouping strategy: storey or class
        #[arg(long = "by", default_value = "storey")]
        by: String,

        /// Create a .bak backup before overwriting the root manifest
        #[arg(long = "backup", default_value_t = false)]
        backup: bool,

        /// Preview split modules without writing files
        #[arg(long = "dry-run", default_value_t = false)]
        dry_run: bool,
    },

    /// Bundles a modular .debim manifest (with includes) into a single self-contained YAML file
    Bundle {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output YAML file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,
    },

    /// Price catalog utilities (e.g. generate project-scoped prices.template.yaml)
    Cost {
        #[command(subcommand)]
        subcmd: CostCommands,
    },

    /// Ingests an ASCII DXF drawing into a starter .debim manifest with extracted grids (pure Rust, zero ezdxf)
    Ingest {
        /// Path to the input ASCII .dxf file
        #[arg(short = 'i', long = "input")]
        input: PathBuf,

        /// Output .debim / YAML file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Optional project name override
        #[arg(long = "name")]
        name: Option<String>,

        /// Output format: yaml or json
        #[arg(short = 'f', long = "format", default_value = "yaml")]
        format: String,
    },

    /// GitHub Actions & PR compliance/cost diff reporting
    Ci {
        #[command(subcommand)]
        subcmd: CiCommands,
    },

    /// 4D BIM scheduling, CPM crashing, milestones, and S-Curve calculation (pure Rust, zero numpy/scipy)
    Schedule {
        #[command(subcommand)]
        subcmd: ScheduleCommands,
    },

    /// Manages debim community extensions and plugins
    Ext {
        #[command(subcommand)]
        subcmd: ExtCommands,
    },

    /// External subcommand fallback: dispatches to debim-<name> extension
    #[command(external_subcommand)]
    External(Vec<String>),
}

#[derive(Subcommand, Debug)]
pub enum CiCommands {
    /// Generates a PR compliance and QTO/Cost diff report (Markdown or JSON)
    Report {
        /// Base branch manifest path
        #[arg(long = "base")]
        base: PathBuf,

        /// Head / PR branch manifest path
        #[arg(long = "head")]
        head: PathBuf,

        /// Optional price catalog (YAML/JSON)
        #[arg(short = 'p', long = "prices")]
        prices: Option<PathBuf>,

        /// Optional output file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Output format: markdown or json
        #[arg(short = 'f', long = "format", default_value = "markdown")]
        format: String,
    },
}

#[derive(Subcommand, Debug)]
pub enum ScheduleCommands {
    /// Solves CPM time-cost crashing, evaluates milestones, and computes S-curves
    Solve {
        /// Path to schedule.yaml / schedule.json
        #[arg(short = 'i', long = "input", default_value = "schedule.yaml")]
        input: PathBuf,

        /// Optional output JSON file path
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },
}

#[derive(Subcommand, Debug)]
pub enum CostCommands {
    /// Generates a project-scoped price catalog template with only active BOQ items
    Template {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Output template file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,

        /// Currency code (default THB)
        #[arg(long = "currency", default_value = "THB")]
        currency: String,

        /// Output format: yaml or json
        #[arg(short = 'f', long = "format", default_value = "yaml")]
        format: String,
    },
}

#[derive(Subcommand, Debug)]
pub enum SpecCommands {
    /// Compiles a Markdown Specification Book from manifest materials + spec_map.yaml
    Compile {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Path to spec_map.yaml
        #[arg(long = "map", default_value = "spec_map.yaml")]
        map: PathBuf,

        /// Output Markdown file path (prints to stdout if omitted)
        #[arg(short = 'o', long = "output")]
        output: Option<PathBuf>,
    },

    /// Audits manifest materials and classes against spec_map.yaml / specs.yaml
    Audit {
        /// Path to the project manifest
        #[arg(short = 'm', long = "manifest", default_value = "project.yaml")]
        manifest: PathBuf,

        /// Path to spec_map.yaml or specs.yaml
        #[arg(long = "map", default_value = "spec_map.yaml")]
        map: PathBuf,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },

    /// Lists all specification entries defined in spec_map.yaml / specs.yaml
    List {
        /// Path to spec_map.yaml or specs.yaml
        #[arg(long = "map", default_value = "spec_map.yaml")]
        map: PathBuf,

        /// Output format: text or json
        #[arg(short = 'f', long = "format", default_value = "text")]
        format: String,
    },
}

#[derive(Subcommand, Debug)]
pub enum ExtCommands {
    /// Lists all installed extensions
    List,

    /// Installs an extension from a GitHub repository, local path, or registry
    Install {
        /// Repository (e.g. prida/debim-ext-ifc) or URL
        target: String,
    },

    /// Links a local development directory as an extension
    Link {
        /// Path to the extension directory
        #[arg(default_value = ".")]
        path: PathBuf,
    },

    /// Uninstalls an extension
    Uninstall {
        /// Name of the extension
        name: String,
    },
}
