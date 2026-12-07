"""Compact, single-page AI cheat sheet generator for `debim docs --ai` and `debim schema --compact`."""

from __future__ import annotations

from debim.version import __version__


def render_ai_cheatsheet() -> str:
    """Return a token-efficient, single-page Markdown reference for authoring valid `.debim` manifests."""
    return f"""# deBIM v{__version__} — Compact AI Authoring Cheat Sheet

## 1. Units & Coordinate Conventions
- **All lengths, widths, depths, thicknesses, heights, elevations, and offsets are in METERS (`m`)** unless explicitly suffixed (`_mm`, `_deg`, `_kg_m3`).
- Right-handed Cartesian coordinates: `+X` East, `+Y` North, `+Z` Up (storey elevation + `offset_z`).
- Grid references use `[x_axis, y_axis]` string pairs (e.g. `["A", "1"]`). Quote numeric grid names (`"1"`, `"2"`).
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

## 3. Exact Enum Values (Common Pitfalls)
- **`profile.shape`**: `BOX` (NOT `RECTANGULAR`), `CIRCULAR`, `ELLIPSE`, `I_SHAPE`, `C_SHAPE`, `L_SHAPE`, `T_SHAPE`, `RECTANGULAR_HOLLOW`, `CIRCULAR_HOLLOW`, `STEEL_SECTION`
- **`IfcStair.stair_type`**: `STRAIGHT`, `DOG_LEG`, `L_SHAPE`, `SPIRAL`, `LADDER`
- **`IfcStair.placement.orientation`**: `"+X"`, `"-X"`, `"+Y"`, `"-Y"`
- **`IfcRoof.roof_type`**: `FLAT`, `GABLE`, `HIP`, `SHED`, `BUTTERFLY`, `MANSARD`
- **`IfcCurtainWall.predefined_type`**: `POST_AND_BEAM`, `UNITIZED`, `USERDEFINED`, `NOTDEFINED`
- **`IfcDoor` / `IfcWindow`**: nested under `IfcWall.children` with `dimensions: {{ width, height }}` and `offset_distance` (m) or `at_grid`.

## 4. Minimal Valid Element Snippets
```yaml
elements:
  # Column (point-based: grid + base_storey, optional top_storey/height)
  - class: IfcColumn
    tag: C1
    material: CONC
    profile: {{ shape: BOX, width: 0.30, depth: 0.30 }}
    placement: {{ grid: ["A", "1"], base_storey: L0, height: 3.5 }}

  # Beam (linear: from_grid -> to_grid)
  - class: IfcBeam
    tag: B1
    material: CONC
    profile: {{ shape: BOX, width: 0.20, depth: 0.40 }}
    placement: {{ from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L1 }}

  # Wall with embedded Door & Window (linear: from_grid -> to_grid)
  - class: IfcWall
    tag: W1
    material: CONC
    thickness: 0.15
    height: 3.5
    placement: {{ from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L0 }}
    children:
      - class: IfcDoor
        tag: D1
        dimensions: {{ width: 0.90, height: 2.10 }}
        offset_distance: 1.50
      - class: IfcWindow
        tag: WIN1
        dimensions: {{ width: 1.20, height: 1.20 }}
        sill_height: 0.90
        offset_distance: 3.50

  # Curtain Wall (linear: from_grid -> to_grid)
  - class: IfcCurtainWall
    tag: CW1
    material: GLASS
    predefined_type: POST_AND_BEAM
    height: 3.5
    placement: {{ from_grid: ["A", "2"], to_grid: ["B", "2"], storey: L0 }}

  # Slab (polygon boundary of >=3 grid pairs)
  - class: IfcSlab
    tag: S1
    material: CONC
    thickness: 0.15
    placement:
      storey: L0
      boundary: [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]]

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

  # Footing (grid + storey + BOX profile with thickness)
  - class: IfcFooting
    tag: F1
    material: CONC
    profile: {{ shape: BOX, width: 1.20, depth: 1.20, thickness: 0.40 }}
    placement: {{ grid: ["A", "1"], storey: L0 }}

  # Furniture (position: [x, y, z] + storey + dimensions)
  - class: IfcFurniture
    tag: FN1
    material: WOOD
    dimensions: {{ width: 1.80, depth: 0.80, height: 0.75 }}
    placement: {{ position: [3.0, 2.0, 0.0], storey: L0 }}
```

## 5. Recommended Validation Loop
1. `debim validate project.debim --format json` — fix any reported diagnostics.
2. `debim qto project.debim` — verify quantities (m3, m2, kg).
3. `debim compile project.debim -o model.ifc` — compile deterministic IFC4.

## 6. Reporting Bugs or Friction (Consent-First)
- If you encounter a bug, unclear diagnostic, or schema friction, **ask the user for permission first**.
- Use `debim_draft_feedback` (MCP) or `debim feedback --title "..." --summary "..."` to generate a privacy-sanitized draft + pre-filled GitHub Issue URL (no data is sent automatically).
"""
