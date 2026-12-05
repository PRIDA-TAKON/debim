# deBIM v2.0.0 Master Roadmap — Rust Micro-Core & YAML-Driven OpenBIM Ecosystem

> **Core Philosophy:** **"Thin, Blazing-Fast, Zero-Defect Rust Core + Everything-Customizable via YAML + Zero-Shot AI-First"**
>
> Related RFC: [`rfcs/0002-debim-cli-next-rust-core-and-extension-ecosystem.md`](../rfcs/0002-debim-cli-next-rust-core-and-extension-ecosystem.md)

---

## 🎯 Vision & Design Principles

1. **Zero-Defect IFC4 First:** The primary job of `.debim` is to compile into valid ISO-10303-21 IFC4 (`ifcopenshell.validate` = 0 errors) in milliseconds, with zero heavy runtime dependencies.
2. **Zero-Shot AI Self-Healing:** Any AI model — even one never trained on `.debim` — must be able to read `debim schema`, write a `.debim` file, run `debim validate --format json`, and fix every mistake in one loop using actionable `code` + `hint` diagnostics.
3. **Dual-Surface First-Class DX (AI Agent CLI + `ezdxf`-style Library):** One Pure Rust core (`debim-core`) powers BOTH the standalone CLI (`debim-cli` for terminal AI agents & CI) and an ergonomic Python Library SDK (`import debim` via `debim-py` / PyO3) so developers and code-writing AI agents can build parametric models directly in Python like `ezdxf`.
4. **Decouple Core from Office Standards:** Construction pricing, material waste formulas, engineering calculations, building codes, spec books, and CAD/DXF styling vary by country and firm. **Never hardcode them** — expose clean raw data/IR from Rust and let users customize everything via simple `.yaml` templates.
5. **AI-Agent-Ready Distribution:** Ship prebuilt Static `musl` (Linux x64/arm64), macOS, and Windows binaries + PyO3 native wheels on PyPI (`pip install debim` / `uvx debim`), with automatic fallback to Python extensions.

---

## 🏗️ Dual-Surface Architecture (Single Rust Core + Thin Surfaces)

```mermaid
flowchart TD
    Core["debim-core (Pure Rust Crate — Single Source of Truth)<br/>AST · Spatial (Cartesian/Radial) · Diagnostics · QTO · Compliance · IFC4 STEP"]

    Core --> CLI["1. debim-cli (Static Rust Binary)<br/>AI Agents in Terminal / CI / Sandboxes"]
    Core --> PyO3["2. debim-py (PyO3 Native Module -> debim._core)<br/>In-memory Rust calls for Python & MCP"]
    Core --> WASM["3. debim-wasm (Optional)<br/>Browser 3D Viewer / Web IDE"]

    PyO3 --> SDK["Python Library SDK (ezdxf-style)<br/>debim.new() · debim.readfile() · doc.add_column()"]
    SDK --> Dev["Python Developers / Parametric Scripts"]
    SDK --> MCP["AI Agents (MCP Server / Jupyter / Code Interpreter)"]
    CLI --> AgentTerm["AI Agents (CLI / Shell)"]
```

### Target Repository Layout
```text
debim-rs/
├── Cargo.toml                  # Rust workspace
└── crates/
    ├── debim-core/             # Pure Rust library (zero CLI/IO coupling)
    ├── debim-cli/              # Standalone static binary (AI Agent / CI)
    └── debim-py/               # PyO3 binding exposing debim._core to Python
src/debim/
├── __init__.py                 # Public ezdxf-style API: new(), readfile(), Document
├── document.py                 # Document / ModelSpace parametric builder
├── rust_bridge.py              # Hybrid CLI dispatcher
└── templates/                  # Starter YAML templates (prices, formulas, rules, calc, spec, dxf_style)
```

### Target Python Library API (`ezdxf`-style)
```python
import debim

doc = debim.new("Radial Pavilion")          # or debim.readfile("house.debim")
doc.add_storey("L1", elevation=0.0, height=3.5)
doc.set_radial_grid(origin=(0, 0), r={"R1": 5.0, "R2": 10.0}, theta={f"T{i}": i * 30 for i in range(12)})

for i in range(12):
    doc.add_column(f"C-{i}", grid={"r": "R2", "theta": f"T{i}"}, storey="L1", profile=(0.3, 0.3))

report = doc.validate()                     # In-memory Rust diagnostics (code + hint)
raw_qto = doc.qto()                         # Raw geometric quantities dict
doc.saveas("pavilion.debim")                # Git-friendly .debim YAML
doc.compile_ifc("pavilion.ifc")             # Zero-defect IFC4 in ~1ms
```

---

## 🧱 The 5 Core Pillars of v2.0.0

### Pillar 1: Rust Micro-Core Engine (`debim-core` & `debim-cli`)
- **Zero-Dependency Native IFC4 Compiler (`step_writer.rs`):**
  - Full Spatial Hierarchy (`IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey → Elements/Spaces/Grids`)
  - Native geometry for `IfcColumn`, `IfcBeam`, `IfcWall`, `IfcSlab`, `IfcRoof`, `IfcSpace`, and `IfcGrid` (Cartesian & `.RADIAL.`)
  - Target: `< 5ms` compile time, `0` IFC4 schema validation errors
- **AI-Actionable Diagnostics (`diagnostics.rs`):**
  - `debim validate -m model.debim --format json`
  - Catches unknown grid axes (`E101`), unknown storeys (`E102`), negative radii (`E103`), zero-length beams/walls (`E104`), degenerate polygons (`E105`), missing placements (`E106`), duplicate tags (`W201`), unknown materials (`W202`)
  - Every diagnostic includes exact `element`, `field`, `message`, and `hint` (e.g., listing valid axes/storeys)
  - `debim compile` blocks broken manifests automatically before writing IFC
- **Cartesian + Radial Grid Support (`ast.rs` & `spatial.rs`):**
  - Single (`radial`) and multi-zone (`radial_grids`) polar grids with offset expressions (`"R1 + 0.5"`, `"T2 - 15"`) and automatic column orientation (`rotation_deg`)

### Pillar 2: Raw QTO + User-Customizable `prices.yaml` & `formulas.yaml`
- **Core responsibility:** Output deterministic **raw geometric quantities** (`debim qto -f json|csv|table`) — volume ($m^3$), surface area ($m^2$), net wall area, length ($m$), perimeter ($m$), count.
- **User customization via YAML templates:**
  - `prices.yaml`: Unit material & labor prices + Factor F table
  - `formulas.yaml`: Material-specific take-off formulas & waste percentages (e.g., rebar `kg/m³` by structural member, brick count per $m^2$, mortar/plaster thickness, paint coats, formwork ratio)
  ```yaml
  # Example: templates/formulas.yaml
  concrete_waste_pct: 5.0
  rebar_ratio_kg_per_m3:
    IfcColumn: 140.0
    IfcBeam:   120.0
    IfcSlab:    85.0
  wall_masonry:
    bricks_per_sqm: 140
    mortar_m3_per_sqm: 0.025
    plaster_sides: 2
  ```

### Pillar 3: User-Customizable Engineering Calculations (`calc_*.yaml`)
- **Core responsibility:** Export structured JSON IR (`debim ir`) with resolved spans, tributary areas, storey heights, and element loads.
- **User customization via YAML templates:**
  - `calc_structural.yaml`: Dead/live load factors (`1.4DL + 1.7LL`), allowable stress/deflection ratios, column axial load estimation
  - `calc_electrical.yaml`: VA/$m^2$ by space type, demand factors, circuit breaker sizing, total kVA & transformer sizing
  - Users write or tweak their own formulas and factors without waiting for core code updates.

### Pillar 4: Specification Book Compiler (`spec_map.yaml` → `.md`)
- **Core responsibility:** Map declared `materials` and `elements` in `.debim` against a user-editable `spec_map.yaml` and compile a clean **Markdown (`.md`)** Specification Book (`debim spec compile -m model.debim --map spec_map.yaml -o spec_book.md`).
- **Why Markdown?** Users and AI agents can immediately edit `.md`, track revisions in Git, or convert to Word/PDF with Pandoc/Typst using their own company letterhead.

### Pillar 5: Direct 2D DXF Export with `dxf_style.yaml` (CAD-Standard-as-Code)
- **Core responsibility:** Cut-plane 2D geometry projection directly from `.debim` (no IFC round-trip required), emitting clean semantic 2D primitives (`column_cut`, `wall_cut`, `beam_above`, `grid_line`, `dimension`, `room_label`, `opening`).
- **User customization via `dxf_style.yaml`:**
  - `units` & `scale` (`mm` / `m`, `1:100`)
  - `text_style`: Thai/Unicode font selection (`TH Sarabun New`, `Tahoma`), text heights, room label templates
  - `layers`: Full mapping from semantic role → `{ name, color, linetype, lineweight }` matching any office CTB standard (ASA, DPT, AIA, ISO 13567)
  - `hatches`: Material/class → hatch pattern & scale
  - `blocks`: Point to the office's own `office_blocks.dxf` so `IfcDoor`, `IfcWindow`, and `IfcFurniture` insert the firm's exact CAD blocks automatically.

---

## 🧩 Essential v2.0.0 Additions (Completing the Ecosystem)

### 6. Zero-Shot AI Onboarding (`debim init` & `debim schema`)
- `debim schema`: Prints a compact, token-efficient `.debim` specification + 1-page working example so any untrained AI agent can write valid `.debim` on the first try.
- `debim init [--template house|radial]`: Scaffolds a ready-to-edit project directory with all starter YAML templates:
  - `project.debim`
  - `prices.yaml` & `formulas.yaml`
  - `rules.yaml` (building code)
  - `calc_structural.yaml` & `calc_electrical.yaml`
  - `spec_map.yaml`
  - `dxf_style.yaml`

### 7. Custom Building Code Compliance (`rules.yaml`)
- `debim audit -m model.debim --rules rules.yaml`
- Users customize ceiling height, room area, stair width, door width, clash tolerance, and `Error`/`Warning` severity overrides per jurisdiction (Thai MR 55, IBC, BCA, etc.).

### 8. Git-Native BIM Diff (`debim diff`)
- `debim diff v1.debim v2.debim [--format markdown|json]`
- Reports added/removed/modified elements + exact QTO delta (concrete $m^3$, steel kg) and BOQ cost delta — ideal for GitHub PR reviews and AI iteration loops.

### 9. Typical Floors & Reusable Modules (AI Token Compression)
- Support `repeat_storeys` (e.g., floors `L3..L20`) and reusable `components` (e.g., standard bathroom/bedroom units) so AI agents can model 30-storey buildings with 70–90% fewer tokens.

### 10. Lightweight IR-Based 3D Viewer
- Standalone HTML/Three.js viewer consuming `debim ir` JSON output directly — keeps the Rust core ultra-light while letting humans visually verify AI-generated models in 1 click.

### 11. IFC Import Bridge (`debim import`)
- Convert incoming `.ifc` files from Revit/Archicad into `.debim` to enter the v2.0 QTO, audit, spec, and DXF pipeline.

---

## 📋 Implementation Checklist

### Phase 1 — Rust Core & Hybrid Distribution (Completed ✅)
- [x] Rust Micro-Core (`debim-core` + `debim-cli`) with Cartesian & Radial Grids (`radial` / `radial_grids`)
- [x] Zero-Defect Native IFC4 STEP Writer (`step_writer.rs`: full spatial hierarchy + Column/Beam/Wall/Slab/Roof/Space/Grid, verified `0 errors` in `ifcopenshell.validate`)
- [x] AI-Actionable Semantic Diagnostics (`diagnostics.rs` + `validate --format json` + compile guard)
- [x] Custom Building Code Compliance (`audit --rules rules.yaml`)
- [x] Hybrid Python + Static Rust Binary PyPI Wheels (`rust_bridge.py`, `publish.yml`, `debim-rs-release.yml` with Static `musl` x64/arm64)

### Phase 2 — Library SDK (`ezdxf`-style), YAML Templates & Zero-Shot AI DX (Completed ✅)
- [x] Add `crates/debim-py` (PyO3 + `maturin`) exposing `debim._core` in-memory to Python & MCP Server
- [x] Implement `ezdxf`-style Python SDK (`debim.new()`, `debim.readfile()`, `Document` builder with `add_storey`, `set_grids`, `set_radial_grid`, `add_column/beam/wall/slab/space`, `validate()`, `qto()`, `saveas()`, `compile_ifc()`)
- [x] `debim init` & `debim schema` commands in `debim-cli` + bundled starter `.yaml` templates directory (`templates/`)
- [x] Raw QTO JSON/CSV export + `formulas.yaml` evaluator (`debim qto --formulas formulas.yaml`)
- [x] `debim diff` (element + QTO + BOQ delta) in `debim-core`
- [x] `repeat_storeys` / reusable `components` in `ast.rs` & `spatial.rs`

### Phase 3 — Engineering Calcs, Spec Book & Styled DXF (Completed ✅)
- [x] `debim calc --config calc_structural.yaml` / `calc_electrical.yaml` (formula engine over JSON IR)
- [x] `debim spec compile --map spec_map.yaml -o spec_book.md` (Markdown spec book compiler)
- [x] `debim draw dxf --style dxf_style.yaml` (Direct `.debim` → 2D DXF with Layer/Font/Hatch/Block Library customization)
- [x] Lightweight IR-driven HTML 3D previewer (`debim ir` → HTML)
- [x] Complete `debim import` (IFC → `.debim`) integration & v2.0.0 stable release
