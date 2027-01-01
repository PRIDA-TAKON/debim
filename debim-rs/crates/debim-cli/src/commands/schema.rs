use serde_json::json;

const COMPACT_AI_SCHEMA: &str = r#"# deBIM v2.0.0 — Compact AI Specification (Zero-Shot Reference)

## Top-Level YAML Keys
- `project`: `{ id, name, crs?, units? }`
- `spatial_structure`: `{ storeys: [ { id, name, elevation, height } ] }`
- `grids`:
  - Cartesian: `axes_x: { "1": 0.0, "2": 4.0 }`, `axes_y: { "A": 0.0, "B": 4.0 }`
  - Sub-grids (optional): `sub_grids: { axes_x: { "1A": "1 + 1.50" }, axes_y: { "B1": "B + 2.20" }, axes_r: { "R1_WALL": "R1 + 0.075" }, axes_theta: { "G04_OFF": "G04 + 2.5" } }`
  - Radial (optional): `radial: { origin: [0,0], axes_r: { R1: 5.0 }, axes_theta: { T0: 0.0 }, sub_grids?: { axes_r, axes_theta } }`
  - Multi-zone radial (optional): `radial_grids: { zone_name: { origin, axes_r, axes_theta } }`
- `materials`: `[ { id, name, category? } ]`
- `components` (optional): `{ comp_id: { elements: [...] } }` — reusable parametric modules
- `repeat_storeys` (optional): `[ { template_storey: L2, prefix: L, from: 3, to: 20, height: 3.2 } ]`
- `elements`: list of IFC4 elements

## Supported Element Classes & Placements
1. `IfcColumn`: `profile: { width, depth }`, `placement: { grid: ["1","A"] | { r, theta }, storey }`
2. `IfcBeam`:   `profile: { width, depth }`, `placement: { from_grid, to_grid, storey }`
3. `IfcWall`:   `thickness`, `height?`, `placement: { from_grid, to_grid, storey, radius?, arc_direction?, large_arc?, bulge?, mid_grid?, mid_pos?, arc_segments? }`
4. `IfcCurtainWall`: `height?`, `frame_material?`, `predefined_type?`, `placement: { from_grid, to_grid, storey }`
5. `IfcSlab`:   `thickness`, `placement: { boundary: [pt1, pt2, pt3, ...], storey }`
5. `IfcSpace`:  `name`, `height`, `placement: { boundary: [pt1, pt2, pt3, ...], storey }`
6. `IfcRoof`:   `roof_type: GABLE|HIP|SHED`, `pitch_deg`, `placement: { boundary, storey }`
7. `IfcStair`:  `width`, `flight_steps: [9, 9]`, `waist_thickness`, `placement: { storey }`
8. `IfcDoor` / `IfcWindow`: `host_wall`, `overall_width`, `overall_height`, `sill_height?`, `placement: { storey }`
9. `ComponentInstance`: `component: <comp_id>`, `placement: { grid, storey, rotation_deg? }`

## Grid Offset Expressions & Sub-Grids
- Axis arithmetic (inline): `"1 + 0.50"`, `"1 - 0.20"`, `"A + 1.00"`, `"B - 0.25"`, `"R1 + 1.0"`, `"T2 - 15"`
- Explicit offsets on placement: `offset_x`, `offset_y`, `offset_z` (meters)
- Reusable sub-grids (`grids.sub_grids`): define named offset axes once (`"B1": "B + 2.20"`) and reference `["1", "B1"]` anywhere.

## 1-Page Working Example
```yaml
project: { id: P1, name: "Demo Pavilion" }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.2 }]
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: CONC_240, name: "Concrete 240 ksc", category: concrete }
elements:
  - { class: IfcColumn, tag: C1, material: CONC_240, profile: { width: 0.3, depth: 0.3 }, placement: { grid: ["1", "A"], storey: L1 } }
  - { class: IfcWall, tag: W1, material: CONC_240, thickness: 0.15, placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 } }
  - { class: IfcSlab, tag: S1, material: CONC_240, thickness: 0.15, placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: L1 } }
  - { class: IfcSpace, tag: SP1, name: Living, height: 2.8, placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: L1 } }
```

## Self-Healing AI Loop (Zero-Python Rust Core)
1. `debim validate -m project.debim --format json` -> inspect `code` + `hint`, fix errors
2. `debim audit --list-rules` -> list built-in law/zoning templates (`th_mr55_full`, `bma_ordinance_2544`, `bkk_zone_y3`, `bkk_zone_y5`, `bkk_zone_p3`, `bkk_zone_k1`)
3. `debim audit -m project.debim -r <template_id|rules.yaml> -f json` -> check FAR/BCR/OSR, setbacks, envelope, ceiling, stairs, doors, ventilation, bath drop & clashes
4. `debim physics -m project.debim --format json` -> verify 3D load-path & floating elements
5. `debim compile -m project.debim -o model.ifc` -> zero-defect IFC4 STEP output

## Optional Python Extras (Install Only When Needed)
The Rust core handles `init`, `schema`, `validate`, `audit` (rule templates), `physics`, `space-to-walls`, `frame`, `qto`, `boq`, `calc`, `spec`, `compile`, `import`, `diff`, `dxf`, `dxf-read`, `view`, and `mcp` with **zero Python required**.
Install optional Python extras only for:
- `debim[cad]` (`ezdxf`, `shapely`) — 42-sheet Paper Space production DXF (`debim draw dxf`)
- `debim[ifc]` (`ifcopenshell`) — IFC schema introspection, `docs`/`exemplar`, and legacy Python compiler
- `debim[docx]` (`python-docx`) — Word/DOCX specification book export (`to-docx`)
- `debim[excel]` (`openpyxl`) — Excel BOQ workbook export
- `debim[mcp]` (`mcp`) — Python FastMCP server (Rust `debim mcp` needs no install)
- `debim[scan]` (`numpy`, `scipy`, `plyfile`) — point-cloud / 3D scan processing
- `debim[civil]` (`numpy`, `shapely`, `scipy`, `pyproj`) — civil/GIS coordinate transforms
- `5-Layer Python Audit` (`debim audit` without `-r` on Python CLI) — adds Furniture SAT, MEP slope/vent/DB checks, pipe-vs-footing clash, and `--fix` proposals

## Template Authoring Guides
Run `debim guide` to list topics, or `debim guide <rules|prices|formulas|calc|spec|extras|all>`.
"#;

pub fn execute_schema(format: &str) -> Result<(), String> {
    if format.eq_ignore_ascii_case("json") {
        let schema = json!({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "deBIM v2.0.0 ProjectManifest",
            "type": "object",
            "required": ["project", "spatial_structure", "elements"],
            "properties": {
                "project": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "id": { "type": "string" },
                        "name": { "type": "string" },
                        "crs": { "type": "string" }
                    }
                },
                "spatial_structure": {
                    "type": "object",
                    "properties": {
                        "storeys": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["id", "elevation", "height"],
                                "properties": {
                                    "id": { "type": "string" },
                                    "name": { "type": "string" },
                                    "elevation": { "type": "number" },
                                    "height": { "type": "number" }
                                }
                            }
                        }
                    }
                },
                "grids": {
                    "type": "object",
                    "properties": {
                        "axes_x": { "type": "object", "additionalProperties": { "type": "number" } },
                        "axes_y": { "type": "object", "additionalProperties": { "type": "number" } },
                        "sub_grids": {
                            "type": "object",
                            "properties": {
                                "axes_x": { "type": "object" },
                                "axes_y": { "type": "object" },
                                "axes_r": { "type": "object" },
                                "axes_theta": { "type": "object" }
                            }
                        },
                        "radial": { "type": "object" },
                        "radial_grids": { "type": "object" }
                    }
                },
                "materials": { "type": "array" },
                "components": { "type": "object" },
                "repeat_storeys": { "type": "array" },
                "elements": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["class"],
                        "properties": {
                            "class": {
                                "type": "string",
                                "enum": ["IfcColumn", "IfcBeam", "IfcWall", "IfcCurtainWall", "IfcSlab", "IfcSpace", "IfcRoof", "IfcStair", "IfcDoor", "IfcWindow", "IfcFurniture", "IfcFurnishingElement", "IfcGeographicElement", "ComponentInstance"]
                            },
                            "tag": { "type": "string" },
                            "material": { "type": "string" },
                            "placement": { "type": "object" }
                        }
                    }
                }
            }
        });
        println!("{}", serde_json::to_string_pretty(&schema).map_err(|e| e.to_string())?);
    } else {
        print!("{}", COMPACT_AI_SCHEMA);
    }
    Ok(())
}
