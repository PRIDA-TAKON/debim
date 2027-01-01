"""Compact, single-page AI cheat sheet generator for `debim docs --ai` and `debim schema --compact`."""

from __future__ import annotations

from debim.version import __version__

VALID_DOMAINS = ("all", "arch", "struct", "mep", "infra")


def render_ai_cheatsheet(domain: str = "all") -> str:
    """Return a token-efficient, single-page Markdown reference for authoring valid `.debim` manifests.

    Args:
        domain: Optional domain filter: ``all``, ``arch``, ``struct``, ``mep``, or ``infra``.
    """
    norm_domain = (domain or "all").strip().lower()
    if norm_domain not in VALID_DOMAINS:
        raise ValueError(f"Invalid domain '{domain}'. Expected one of: {', '.join(VALID_DOMAINS)}")

    header = f"""# deBIM v{__version__} — Compact AI Authoring Cheat Sheet (domain: {norm_domain})

## 1. Units & Coordinate Conventions
- **All lengths, widths, depths, thicknesses, heights, elevations, and offsets are in METERS (`m`)** unless explicitly suffixed (`_mm`, `_deg`, `_kg_m3`).
- Right-handed Cartesian coordinates: `+X` East, `+Y` North, `+Z` Up (storey elevation + `offset_z`).
- Grid references use `[x_axis, y_axis]` string pairs (e.g. `["A", "1"]`). Quote numeric grid names (`"1"`, `"2"`).
- **Grid Offset Expressions (Axis Arithmetic):** offset any grid axis inline, e.g. `["A + 1.00", "1 - 0.20"]`, `["B + 2.20", "1"]`, or radial `["R1 + 1.0", "T2 - 15"]`. Also supports explicit `offset_x` / `offset_y` / `offset_z` on `placement`.
- **Sub-Grids (`grids.sub_grids` & `grids.radial.sub_grids`):** define named secondary Cartesian or radial axes once (numeric or `"AXIS + offset"`), e.g. `sub_grids: {{ axes_y: {{ "B1": "B + 2.20" }}, axes_r: {{ "R1_WALL": "R1 + 0.075" }}, axes_theta: {{ "G04_OFF": "G04 + 2.5" }} }}`, then reference `["1", "B1"]` or `["R1_WALL", "G04_OFF"]` anywhere (including MEP `TerminalPlacement` devices like `IfcDistributionBoard`, `IfcLightFixture`, `IfcOutlet`, `IfcSwitchingDevice`, `IfcSensor`).
- **Radial Grids (`radial` / `radial_grids`):** define polar grids via `grids.radial: {{ origin: [0.0, 0.0], axes_r: {{ R1: 4.0 }}, axes_theta: {{ T0: 0.0, T1: 60.0 }} }}` and place with `grid: ["R1", "T0"]` or `grid: {{ r: "R1", theta: "T0" }}` (or named `radial_grids`).
- Steel section strings (e.g. `H200x200x8x12`) are parsed in `mm` and converted to `m` automatically.

## 2. Minimal Project Skeleton
```yaml
project:
  id: P-001
  name: "Sample Building"
spatial_structure:
  storeys:
    - {{ id: L0, name: Ground, elevation: 0.0, height: 3.5 }}
    - {{ id: L1, name: Roof, elevation: 3.5, height: 3.0 }}
grids:
  axes_x: {{ A: 0.0, B: 6.0 }}
  axes_y: {{ "1": 0.0, "2": 4.0 }}
materials:
  - {{ id: CONC, name: "Concrete 240ksc", category: concrete, unit_cost_ref: "CONC-01" }}
  - {{ id: GLASS, name: "Clear Glass", category: glass, unit_cost_ref: "GLASS-01" }}
  - {{ id: WOOD, name: "Timber", category: wood, unit_cost_ref: "WOOD-01" }}
elements: []
```
*(Note: `unit_cost_ref` is only required for BOQ/cost workflows; `category` is a free-form string such as `concrete`, `steel`, `masonry`, `wood`, `glass`.)*
- **Optional top-level keys:** `variables`, `includes`, `modules`, `instances`, `macro_elements`, `proxies`, `systems`, `mep_systems`, `connections`, `compliances`, `site`, `crs`.

## 3. Exact Enum Values (Common Pitfalls)
- **`profile.shape`**: `BOX` (NOT `RECTANGULAR`), `CIRCULAR`, `ELLIPSE`, `ISHAPE`, `LSHAPE`, `USHAPE`, `TSHAPE`, `RHS`, `CHS`, `ARBITRARY`
- **`IfcStair.stair_type`**: `STRAIGHT`, `DOG_LEG`, `L_SHAPE`, `SPIRAL`, `LADDER`
  - *`SPIRAL` parameters:* `inner_radius`, `total_angle`, `direction` (`CW`/`CCW`), `central_column` (`bool`), `central_column_radius`
- **`IfcStair.placement.orientation`**: `"+X"`, `"-X"`, `"+Y"`, `"-Y"`
- **`IfcRoof.roof_type`**: `FLAT`, `GABLE`, `HIP`, `SHED`, `BUTTERFLY`, `MANSARD`
- **`IfcCurtainWall.predefined_type`**: `POST_AND_BEAM`, `UNITIZED`, `USERDEFINED`, `NOTDEFINED`
- **`IfcDoor` / `IfcWindow`**: nested under `IfcWall.children` with `dimensions: {{ width, height }}` and `offset_distance` (m) or `at_grid`.
"""

    struct_snippets = """  # Column (point-based: grid + base_storey, optional top_storey/height)
  - class: IfcColumn
    tag: C1
    material: CONC
    profile: { shape: BOX, width: 0.30, depth: 0.30 }
    placement: { grid: ["A", "1"], base_storey: L0, height: 3.5 }

  # Beam (linear: from_grid -> to_grid; optional cantilever: true or structural: false)
  - class: IfcBeam
    tag: B1
    material: CONC
    profile: { shape: BOX, width: 0.20, depth: 0.40 }
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L1 }

  # Member (bracing / truss / rafter / purlin)
  - class: IfcMember
    tag: MB1
    material: CONC
    structural: false
    profile: { shape: RHS, width: 0.10, depth: 0.15, wall_thickness: 0.005 }
    placement: { from_grid: ["A", "1"], to_grid: ["B", "2"], storey: L1 }

  # Slab (polygon boundary of >=3 grid pairs)
  - class: IfcSlab
    tag: S1
    material: CONC
    thickness: 0.15
    placement:
      storey: L0
      boundary: [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]]

  # Footing (grid + storey + BOX profile with thickness)
  - class: IfcFooting
    tag: F1
    material: CONC
    profile: { shape: BOX, width: 1.20, depth: 1.20, thickness: 0.40 }
    placement: { grid: ["A", "1"], storey: L0 }"""

    arch_snippets = """  # Wall with embedded Door & Window (linear: from_grid -> to_grid)
  - class: IfcWall
    tag: W1
    material: CONC
    thickness: 0.15
    height: 3.5
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0 }
    children:
      - class: IfcDoor
        tag: D1
        dimensions: { width: 0.90, height: 2.10 }
        offset_distance: 1.50
      - class: IfcWindow
        tag: WIN1
        dimensions: { width: 1.20, height: 1.20 }
        sill_height: 0.90
        offset_distance: 3.50

  # Curved Wall (circular arc: radius + arc_direction | bulge | mid_grid/mid_pos)
  - class: IfcWall
    tag: W_ARC
    material: CONC
    thickness: 0.15
    height: 3.5
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0, radius: 3.0, arc_direction: ccw }

  # Curtain Wall (linear: from_grid -> to_grid)
  - class: IfcCurtainWall
    tag: CW1
    material: GLASS
    predefined_type: POST_AND_BEAM
    height: 3.5
    placement: { from_grid: ["A", "2"], to_grid: ["B", "2"], storey: L0 }

  # Roof (polygon boundary + roof_type + pitch_deg)
  - class: IfcRoof
    tag: RF1
    material: CONC
    roof_type: FLAT
    thickness: 0.15
    placement:
      storey: L1
      boundary: [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]]

  # Stair (grid_anchor + from_storey -> to_storey)
  - class: IfcStair
    tag: ST1
    material: CONC
    stair_type: STRAIGHT
    width: 1.20
    placement:
      grid_anchor: ["A", "1"]
      from_storey: L0
      to_storey: L1
      orientation: "+X"

  # Space (functional room zone)
  - class: IfcSpace
    tag: RM1
    name: "Living Room"
    placement:
      storey: L0
      boundary: [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]]

  # Railing & Ramp (circulation / safety)
  - class: IfcRailing
    tag: RL1
    material: WOOD
    height: 1.00
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L1 }
  - class: IfcRamp
    tag: RMP1
    material: CONC
    width: 1.20
    thickness: 0.15
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0, rise: 0.30 }

  # Furniture (position: [x, y, z] + storey + dimensions)
  - class: IfcFurniture
    tag: FN1
    material: WOOD
    dimensions: { width: 1.80, depth: 0.80, height: 0.75 }
    placement: { position: [3.0, 2.0, 0.0], storey: L0 }"""

    mep_snippets = """  # Pipe / Duct / Conduit Segments (linear MEP routing)
  - class: IfcPipeSegment
    tag: P1
    system_type: COLD_WATER
    diameter: 0.025
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0, from_offset: [0, 0, 2.6], to_offset: [0, 0, 2.6] }
  - class: IfcDuctSegment
    tag: D-SUP-1
    system_type: SUPPLY_AIR
    width: 0.40
    height: 0.25
    placement: { from_grid: ["A", "2"], to_grid: ["B", "2"], storey: L0, from_offset: [0, 0, 2.8], to_offset: [0, 0, 2.8] }"""

    infra_snippets = """  # Retaining Wall & Earthworks (civil / site infrastructure)
  - class: IfcRetainingWall
    tag: RW1
    material: CONC
    predefined_type: CANTILEVER_WALL
    height: 2.50
    thickness: 0.30
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0 }"""

    if norm_domain == "all":
        selected_snippets = "\n\n".join([struct_snippets, arch_snippets])
    elif norm_domain == "struct":
        selected_snippets = struct_snippets
    elif norm_domain == "arch":
        selected_snippets = arch_snippets
    elif norm_domain == "mep":
        selected_snippets = mep_snippets
    else:  # infra
        selected_snippets = infra_snippets

    domain_index_lines = []
    if norm_domain in ("all", "arch"):
        domain_index_lines.append(
            "- **Arch / Envelope & Freeform:** `IfcWall`, `IfcCurtainWall`, `IfcDoor`, `IfcWindow`, `IfcSlab`, `IfcRoof`, `IfcStair`, `IfcStairFlight`, `IfcRamp`, `IfcRailing`, `IfcSpace`, `IfcCovering`, `IfcFurniture`, `IfcBuildingElementProxy` (top-level `proxies:` or `elements:`)"
        )
    if norm_domain in ("all", "struct"):
        domain_index_lines.append(
            "- **Structural:** `IfcColumn`, `IfcBeam`, `IfcMember`, `IfcFooting`, `IfcPile`, `IfcSlab`, `IfcWall` (load-bearing), `IfcReinforcingBar`"
        )
    if norm_domain in ("all", "mep"):
        domain_index_lines.append(
            "- **MEP (Plumbing / HVAC / Electrical):** `IfcPipeSegment`, `IfcPipeFitting`, `IfcValve`, `IfcSanitaryTerminal`, `IfcDuctSegment`, `IfcDuctFitting`, `IfcAirTerminal`, `IfcUnitaryEquipment`, `IfcFan`, `IfcPump`, `IfcChiller`, `IfcBoiler`, `IfcTank`, `IfcCableCarrierSegment`, `IfcDistributionBoard`, `IfcLightFixture`, `IfcOutlet`, `IfcSwitchingDevice`, `IfcSensor`, `IfcFlowMeter`"
        )
    if norm_domain in ("all", "infra"):
        domain_index_lines.append(
            "- **Infra / Civil / Marine:** `IfcAlignment`, `IfcRoad`, `IfcBridge`, `IfcBridgePart`, `IfcBearing`, `IfcRailway`, `IfcRailwayPart`, `IfcTrackElement`, `IfcEarthworksElement`, `IfcEarthworksCut`, `IfcEarthworksFill`, `IfcGeotechnicalStratum`, `IfcSoil`, `IfcRetainingWall`, `IfcMarineFacility`, `IfcMarinePart`, `IfcMooringDevice`, `IfcNavigationElement`"
        )

    domain_index = "\n".join(domain_index_lines)

    return f"""{header}
## 4. Minimal Valid Element Snippets
```yaml
elements:
{selected_snippets}
```

## 5. Recommended Validation Loop
1. `debim validate project.debim --format json` — fix errors (exit `1`); warnings return exit `0` unless `--strict` is set.
2. `debim physics project.debim --format json` — verify 3D load-path from ground/footings/anchors (exit `1` on `E501_FLOATING_ELEMENT`; apply `hint` & `vertical_gap_mm`).
3. `debim qto project.debim --format json` — verify quantities (m3, m2, kg).
4. `debim compile project.debim -o model.ifc --format json` — compile deterministic IFC4.
5. `debim view -m project.debim --screenshot preview.png --camera "x,y,z" --target "x,y,z"` (or `--view iso|top|front|side`) — capture headless 3D PNG for visual inspection.

## 6. Domain Class Index
{domain_index}
- Run `debim docs exemplar -c <ClassName>` for a complete, ready-to-validate `.debim` snippet for any supported IFC class.

## 7. Configurable Final BOQ, Unit Rates & Spec Book
- Command: `debim boq -m project.debim -p prices.yaml --formulas formulas.yaml -s specs.yaml [--factor-f <num>] -o output/`
- Outputs: `boq_final.csv` (UTF-8-SIG), `boq_final.md` (summary + itemized + Out-of-Scope), `unit_rates.md` (when `assemblies:` is defined), `specifications.md` (when `-s` is passed).
- `prices.yaml`: top-level `currency: THB` (or any ISO code) + optional per-item `currency: USD`.
- `formulas.yaml`: waste factors (`concrete_waste_pct`, `formwork_waste_pct`, `rebar_waste_pct`), `exchange_rates: {{ THB: 1.0, USD: 34.5 }}`, optional `assemblies:` (mix raw ingredients, convert units e.g. bar -> kg, or convert currencies; direct prices remain valid for items without an assembly), and `boq:` (`factor_f: auto|<num>`, `exclude_classes`, `exclude_materials`, `treat_slab_materials_as_screed`).

## 8. Reporting Bugs or Friction (Consent-First)
- If you encounter a bug, unclear diagnostic, or schema friction, **ask the user for permission first**.
- Use `debim_draft_feedback` (MCP) or `debim feedback --title "..." --summary "..."` to generate a privacy-sanitized draft + pre-filled GitHub Issue URL (no data is sent automatically).
"""
