use colored::Colorize;

const GUIDE_RULES: &str = r#"# Guide: Law & Zoning Rule Templates (rules.yaml)

Check built-in templates:
  debim audit --list-rules
  debim audit -m project.debim -r bkk_zone_y3
  debim audit -m project.debim -r ./my_local_law.yaml -f json

Built-in Template IDs (sample templates — verify against official regulations):
  - th_mr55_full        TH Building Control Act / MR55 (full sample + disclaimer)
  - bma_ordinance_2544  Bangkok Ordinance 2544 (extends th_mr55_full)
  - bkk_zone_y3         BKK Y.3 (FAR<=2.5, BCR<=70%, OSR>=12.5% to_gfa)
  - bkk_zone_y5         BKK Y.5 (FAR<=4.0, BCR<=70%, OSR>=7.5% to_gfa)
  - bkk_zone_p3         BKK P.3 (FAR<=7.0, BCR<=80%, OSR>=4.5% to_gfa)
  - bkk_zone_k1         BKK K.1 (FAR<=0.5, BCR<=25%, OSR>=70% to_site, 3m setback)

Minimal Custom Template (using `extends:`):
```yaml
extends: "th_mr55_full"
profile: "MY_MUNICIPALITY_2026"
name: "Local Ordinance Example"
jurisdiction: "TH-LOCAL"
disclaimer: "Sample only — verify with local authority."

# Zoning (FAR = GFA/Site, BCR = Footprint/Site, OSR = OpenSpace/Site or /GFA)
max_far: 2.0
max_bcr: 0.65
min_osr: 0.30
osr_mode: "to_site"        # "to_site" | "to_gfa"

# Setbacks (meters)
check_setbacks: true
setback_blind_wall_min_m: 0.50
setback_opening_low_min_m: 2.00
setback_opening_high_min_m: 3.00
setback_rear_min_m: 2.00
setback_front_by_road_width:
  - max_road_width_m: 6.0
    min_from_centerline_m: 3.0
    min_from_boundary_m: 0.0

# Envelope / Spaces / Openings / Stairs
max_building_height_m: 15.0
min_ceiling_height_m: 2.60
min_ceiling_height_bath_m: 2.00
min_room_area_sqm: 9.0
min_room_width_m: 2.50
min_corridor_width_m: 1.00
min_natural_ventilation_ratio: 0.10
bathroom_slab_drop_max_m: -0.10
min_door_width_m: 0.80
min_door_height_m: 1.90
min_stair_width_m: 0.90
max_stair_riser_m: 0.20
min_stair_tread_m: 0.22

# Override severity per rule_id: Error | Warning | Pass
severity_overrides:
  SETBACK_REAR: "Warning"
```
"#;

const GUIDE_PRICES: &str = r#"# Guide: Unit Price Catalog (prices.yaml)

Generate a project-scoped starter catalog (only active materials):
  debim cost template -m project.debim -o prices.yaml

Run BOQ with custom prices:
  debim boq -m project.debim -p prices.yaml --formulas formulas.yaml -o out_boq/

Format:
```yaml
currency: THB
items:
  MAT-CONC-01:
    name: "Ready-Mix Concrete 240 ksc"
    unit: "m³"
    material_cost: 2150.0
    labor_cost: 395.0
  MAT-FORMWORK:
    name: "Concrete Formwork"
    unit: "m²"
    material_cost: 350.0
    labor_cost: 133.0
  MAT-REBAR-DB12:
    name: "Structural Rebar + Tie Wire"
    unit: "kg"
    material_cost: 28.5
    labor_cost: 4.3
```
Tips:
  - Keep unit rates in Git-friendly YAML for transparent diffs.
  - For API/ERP feeds, pass JSON or stdin (`-p -`).
  - Use `debim boq --factor-f 1.25` to override Factor F (default: auto Thai CGD v480).
"#;

const GUIDE_FORMULAS: &str = r#"# Guide: QTO & BOQ Formulas (formulas.yaml)

Use with QTO or BOQ:
  debim qto -m project.debim --formulas formulas.yaml
  debim boq -m project.debim -p prices.yaml --formulas formulas.yaml

Format:
```yaml
concrete_waste_pct: 5.0
formwork_waste_pct: 5.0
rebar_waste_pct: 10.0

rebar_ratio_kg_per_m3:
  IfcColumn: 140.0
  IfcBeam: 120.0
  IfcSlab: 85.0
  IfcWall: 60.0
  IfcStair: 120.0

roof_steel_kg_per_m2: 18.0
stair_formwork_m2_per_m3: 8.5

wall_masonry:
  bricks_per_sqm: 140
  mortar_m3_per_sqm: 0.025
  plaster_sides: 2
  paint_coats: 2
  paint_m2_per_liter: 10.0

boq:
  factor_f: auto               # "auto" (Thai CGD v480) or float e.g. 1.25
  exclude_classes:             # Out-of-Scope (quantified, NOT priced)
    - IfcFurniture
    - IfcRoad
    - IfcSoil
  exclude_materials:
    - CONCRETE_ROAD
    - GROUND_SOIL
  treat_slab_materials_as_screed:
    - FLOOR_FINISH
```
"#;

const GUIDE_CALC: &str = r#"# Guide: Engineering Calc Configs (calc_structural.yaml / calc_electrical.yaml)

Run calculations:
  debim calc -m project.debim -c calc_structural.yaml
  debim calc -m project.debim -c calc_electrical.yaml

Starter structural config (`calc_structural.yaml`):
```yaml
standard: "EIT-1008 / ACI-318"
discipline: structural
load_factors: { dead: 1.4, live: 1.7 }
unit_weights_kn_per_m3: { concrete: 24.0, masonry: 18.0, steel: 78.5 }
surface_loads_kn_per_m2:
  superimposed_dead: 1.5
  default_live: 2.0
  roof_live: 0.5
  space_live_overrides: { Office: 2.5, Corridor: 3.0, Bedroom: 1.5 }
material_strengths_mpa: { fc_prime: 24.0, fy: 400.0 }
limits:
  max_beam_span_to_depth_ratio: 16.0
  min_column_capacity_ratio: 1.0
  column_axial_phi: 0.65
```
Scaffold full starter files (including `calc_electrical.yaml`) with: `debim init my-proj`.
"#;

const GUIDE_SPEC: &str = r#"# Guide: Specification Book Map (spec_map.yaml)

Compile spec book (CSI MasterFormat -> Markdown):
  debim spec compile -m project.debim --map spec_map.yaml

Format:
```yaml
document:
  title: "Architectural & Structural Outline Specification"
  standard: "CSI MasterFormat / DPT Thailand"
  author: "deBIM Spec Compiler"

materials:
  CONC_240:
    division: "03 30 00"
    title: "Cast-in-Place Concrete (240 ksc)"
    standard: "TIS 213-2560 / ACI 318"
    description: "Structural concrete fc' = 240 ksc (24 MPa)."
    execution:
      - "Vibrate continuously during placement."
      - "Cure for minimum 7 days."

classes:
  IfcDoor:
    division: "08 11 00"
    title: "Doors and Frames"
    standard: "TIS / ANSI A250.8"
    description: "Complete door assemblies."
```
"#;

const GUIDE_EXTRAS: &str = r#"# Guide: Rust Core vs Optional Python Extras

Zero-Python Rust Core (no pip install needed):
  init, schema, guide, validate, audit (rule templates + extends),
  physics, space-to-walls, frame, qto, boq, calc, spec, compile (IFC4),
  import, diff, dxf, dxf-read, view (3D HTML), mcp (stdio)

Optional Python Extras (install ONLY when needed):
  pip install "debim[cad]"    # 42-sheet Paper Space DXF (`debim draw dxf`: ezdxf, shapely)
  pip install "debim[ifc]"    # IFC schema introspection / docs / exemplar (`ifcopenshell`)
  pip install "debim[docx]"   # Word/DOCX spec book export (`to-docx`: python-docx)
  pip install "debim[excel]"  # Excel BOQ workbook export (`openpyxl`)
  pip install "debim[mcp]"    # Python FastMCP server (Rust `debim mcp` needs no install)
  pip install "debim[scan]"   # Point-cloud / 3D scan (`numpy`, `scipy`, `plyfile`)
  pip install "debim[civil]"  # Civil/GIS CRS transforms (`numpy`, `shapely`, `scipy`, `pyproj`)

Optional 5-Layer Python Audit (`debim audit` without `-r` on Python CLI):
  Adds Furniture SAT clearance, MEP drain slope / vent stack / DB home-run,
  pipe-vs-footing clash, and `--fix` remediation proposals.
"#;

pub fn execute_guide(topic: Option<&str>) -> Result<(), String> {
    let key = topic.unwrap_or("").trim().to_ascii_lowercase();
    match key.as_str() {
        "" | "list" => {
            println!("{}", "=========================================================================".dimmed());
            println!("{}", "📖 deBIM TEMPLATE & AUTHORING GUIDES".bold().cyan());
            println!("{}", "=========================================================================".dimmed());
            println!("  • {:10} — {}", "rules".green().bold(), "Swappable law & zoning templates (rules.yaml, extends, FAR/BCR/OSR)");
            println!("  • {:10} — {}", "prices".green().bold(), "Unit price catalog (prices.yaml, labor/material, cost template)");
            println!("  • {:10} — {}", "formulas".green().bold(), "QTO & BOQ formulas (waste %, rebar ratios, masonry, Factor F)");
            println!("  • {:10} — {}", "calc".green().bold(), "Structural & electrical calc configs (calc_*.yaml)");
            println!("  • {:10} — {}", "spec".green().bold(), "CSI MasterFormat specification map (spec_map.yaml)");
            println!("  • {:10} — {}", "extras".green().bold(), "Zero-Python Rust core vs optional Python extras");
            println!("  • {:10} — {}", "all".green().bold(), "Print all guides in one shot (ideal for AI onboarding)");
            println!("{}", "-------------------------------------------------------------------------".dimmed());
            println!("Usage: {}", "debim guide <topic>".bold());
            println!("Starter files: {}", "debim init <dir>".bold());
            Ok(())
        }
        "rules" | "law" | "compliance" => {
            print!("{}", GUIDE_RULES);
            Ok(())
        }
        "prices" | "price" | "boq" | "cost" => {
            print!("{}", GUIDE_PRICES);
            Ok(())
        }
        "formulas" | "formula" | "qto" => {
            print!("{}", GUIDE_FORMULAS);
            Ok(())
        }
        "calc" | "structural" | "electrical" => {
            print!("{}", GUIDE_CALC);
            Ok(())
        }
        "spec" | "specs" => {
            print!("{}", GUIDE_SPEC);
            Ok(())
        }
        "extras" | "extra" | "python" | "optional" => {
            print!("{}", GUIDE_EXTRAS);
            Ok(())
        }
        "all" => {
            print!("{}", GUIDE_RULES);
            println!("\n---\n");
            print!("{}", GUIDE_PRICES);
            println!("\n---\n");
            print!("{}", GUIDE_FORMULAS);
            println!("\n---\n");
            print!("{}", GUIDE_CALC);
            println!("\n---\n");
            print!("{}", GUIDE_SPEC);
            println!("\n---\n");
            print!("{}", GUIDE_EXTRAS);
            Ok(())
        }
        other => Err(format!(
            "Unknown guide topic '{}'. Available topics: rules, prices, formulas, calc, spec, extras, all",
            other
        )),
    }
}
