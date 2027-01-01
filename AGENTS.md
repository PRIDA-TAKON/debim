# AGENTS.md — Instructions for AI Agents (Jules, etc.)

Welcome to **debim** (Declarative BIM / Building-as-Code). This repository implements a minimal, Git-native, declarative BIM compiler designed for AI agents and human architects/engineers.

---

## 🏛️ Core Philosophy & Design Manifesto (เข็มทิศการออกแบบ debim)

> **"หัวใจของ debim เริ่มจากการอยากให้ AI ทำ BOQ แต่การให้ AI คำนวณตึกทั้งหลังตรงๆ AI ตายแน่ จึงต้องใช้แบบจำลองคณิตศาสตร์ (BIM) ทว่ามาตรฐาน IFC ดั้งเดิมก็ซับซ้อนเกินไป หนักสมอง AI อีก จึงกลั่นออกมาเป็น Declarative YAML — แต่ผลพลอยได้ที่ได้รับกลับยิ่งใหญ่กว่าเป้าหมายแรกเริ่ม"**

ทุกครั้งที่จะออกแบบฟีเจอร์ใหม่, ปรับปรุงสถาปัตยกรรม, หรือขยายความสามารถของระบบ **ห้ามละทิ้ง 5 เสาหลักนี้เด็ดขาด**:

1. **Building-as-Code & Git-Native (อาคารคือซอฟต์แวร์):**
   - อาคารต้องแสดงออกเป็น Text/YAML ที่กะทัดรัด (Kilobytes ไม่ใช่ Gigabytes) เพื่อให้ทำ Version Control, Git diff, และ Branching ได้อย่างโปร่งใสและเป็นมิตรกับ Context Window ของ AI
2. **Deterministic Code Compliance (กฎหมายและวิศวกรรมคือ Unit Test):**
   - กฎหมายควบคุมอาคาร, ข้อกำหนดวิศวกรรม, ระยะร่น, และตรรกะโครงสร้าง ต้องตรวจสอบได้แบบ Deterministic ผ่าน Test Automation (`pytest`) ในเสี้ยววินาที ไม่ใช่การเดาหรือกะประมาณ
3. **Zero-License & Zero-Friction Visualization (เห็นจริงโดยไม่ต้องพึ่งพาซอฟต์แวร์แพง):**
   - ผลลัพธ์ต้องตรวจสอบด้วยสายตาได้ทันทีผ่าน 3D HTML Viewer น้ำหนักเบาที่เปิดได้บนทุกอุปกรณ์โดยไม่ต้องติดตั้งซอฟต์แวร์ราคาแพง ตรวจสอบความถูกต้องได้ภายใน 2 วินาที
4. **Universal Bridge & Dual Representation (เชื่อมโยงทุกค่าย ไม่ทิ้งความประณีต):**
   - ทำหน้าที่เป็นตัวกลางเชื่อม 2D, 3D (SketchUp/Blender), และ IFC สากล โดยใช้วิธี Dual Representation (90% Primitives สำหรับคำนวณโครงสร้างและ BOQ + 10% Baked Asset GLB สำหรับชิ้นงานดีเทลประณีต)
5. **Human & AI Super-Collaboration (Explicit Uncertainty):**
   - ออกแบบโครงสร้างข้อมูลให้อ่านง่ายสำหรับทั้งมนุษย์และ AI เมื่อระบบไม่มั่นใจ ต้องมี Flag แสดงความไม่แน่นอน (`needs_review`) เพื่อให้มนุษย์และ AI ช่วยกันเติมเต็มและตรวจสอบได้อย่างไร้รอยต่อ

---

## 📂 Repository Structure

```plaintext
debim/
├── src/
│   └── debim/
│       ├── __init__.py
│       ├── cli.py             # CLI entrypoint (debim)
│       ├── schema.py          # Pydantic v2 data models for project.yaml
│       ├── resolver.py        # Resolves relative grid & storey coordinates to 3D world vectors
│       ├── qto.py             # Quantitative Take-Off (concrete vol, formwork area, rebar)
│       ├── cost.py            # Pricing engine matching QTO with prices.yaml/prices.json
│       ├── compiler.py        # IFC4 compilation via IfcOpenShell
│       ├── viewer.py          # Standalone lightweight 3D viewer generator
│       ├── scaffold.py        # Element code generator & boilerplate scaffolder
│       ├── draw/              # 2D Architectural Blueprint & DXF Export Engine
│       │   ├── projection.py  # Horizontal cut-plane & 2D primitive slicing
│       │   ├── renderer.py    # SVG & CSS sheet renderer (Thai font support)
│       │   ├── viewer_2d.py   # Standalone 2D HTML blueprint viewer
│       │   └── dxf.py         # AutoCAD DXF export-only bridge
│       ├── spec/              # Declarative Architectural Specifications Engine
│       │   ├── schema.py      # Material specification schema (MasterFormat)
│       │   ├── audit.py       # Discrepancy auditor between 3D model & specs
│       │   ├── builder.py     # Specification book compiler (PDF/Markdown)
│       │   └── registry.py    # Open Material Registry client & cache
│       ├── cloud/             # Cloud Ephemeral Runner & Webhook Sync
│       │   ├── runner.py      # Zero-storage RAM/Temp runner for Cloud Run
│       │   ├── webhook.py     # GitHub Webhook HMAC SHA-256 verification
│       │   └── git_sync.py    # debim[bot] auto-committer
│       └── benchmark/         # Benchmarking Suites
│           ├── scalability.py # IFC generation speed & RAM scaling
│           └── cognitive.py   # Round-trip AI Vision cognitive regression benchmark
├── examples/
│   └── custom_house_10x20/
│       ├── project.debim      # Official single example (2-storey residence 10x20m + full MEP)
│       ├── function_diagram.md
│       └── viewer.html        # Lightweight 3D HTML viewer
├── tests/                     # 325+ deterministic unit & compliance tests
├── pyproject.toml
├── README.md
└── AGENTS.md
```

---

## 🛠️ Tech Stack & Conventions (v2.0.0)

- **Rust Micro-Core (`debim-rs/`):** Pure Rust `debim-core` + static `debim-cli` binary + PyO3 `abi3-py311` native Python extension (`debim._core`). Zero-defect native IFC4 STEP writer (~2–4 ms), Cartesian & Radial grids, strict AI diagnostics (`--strict`), QTO/BOQ/Diff/Calc/Spec/View.
- **Python SDK (`ezdxf`-style):** `import debim; doc = debim.new("Project")` / `debim.readfile()` / `debim.import_ifc()` backed in-memory by `debim._core`.
- **Customizable YAML Templates (`src/debim/templates/`):** `prices.yaml`, `formulas.yaml`, `rules.yaml`, `calc_structural.yaml`, `calc_electrical.yaml`, `spec_map.yaml`, `dxf_style.yaml`.
- **Language:** Rust 2021 + Python 3.11+
- **Optional Compilers & Tools:** `debim[ifc]` (`ifcopenshell`), `debim[mcp]` (`FastMCP`), `debim[docx]`, `ezdxf`.
- **Testing:** `cargo test -p debim-core -p debim-cli` + `pytest`.

---

## 🤖 Zero-Shot AI Agent Self-Healing Workflow (v2.0.0)

Every AI agent authoring or editing `.debim` manifests MUST follow this closed-loop sequence:
1. **Onboard:** Run `debim schema --compact` (compact 1-page reference) or `debim init my-proj`.
2. **Grid Offsets & Sub-Grids:** For elements off main structural column axes, use either:
   - **Inline Grid-Offset Arithmetic:** e.g. `["1 - 0.20", "A + 1.00"]` (supports `+` / `-` in `grid`, `from_grid`, `to_grid`, `boundary`) or explicit `offset_x` / `offset_y` on `placement`.
   - **Named `sub_grids`:** define `grids.sub_grids: { axes_x: { "1A": "1 + 1.50" }, axes_y: { "B1": "B + 2.20" }, axes_r: { "R1_WALL": "R1 + 0.075" }, axes_theta: { "G04_OFF": "G04 + 2.5" } }` (or `grids.radial.sub_grids`) and reference `["1A", "B1"]` or `["R1_WALL", "G04_OFF"]` repeatedly (including MEP `TerminalPlacement` devices) without cluttering main grid lines.
   - **Curved Walls (`IfcWall` arc):** Add `radius` (with `arc_direction: ccw|cw`, `large_arc: true|false`), `bulge` ($\tan(\Delta\theta/4)$), or 3-point `mid_grid`/`mid_pos` (plus optional `arc_segments`, default `24`) inside `placement`. `radius` must be $\ge \text{chord}/2$; `offset_distance` on hosted `IfcDoor`/`IfcWindow` is measured along the arc length. Python helper: `debim.geometry.create_curved_wall(...)`.
   - **Sloped / Gable Walls & Auto-Trim-to-Roof (`IfcWall`):** For triangular, pentagonal, or trapezoidal walls under pitched roofs, set either `height_start` / `height_end`, `top_profile: [[s, height], ...]` along `[0..length]`, or `clip_to_roof: "<ROOF-TAG>"` to automatically intersect the wall plane with the target `IfcRoof` planes (computing exact ridge peaks, eaves, QTO areas, 3D mesh, and IFC4 extrusion).
3. **Compress Multi-Storey / Repeated Modules:** Use `repeat_storeys` (`prefix`, `from`, `to`) and reusable `components` (`ComponentInstance`) to cut YAML tokens by 70–90%.
4. **Validate Strictly:** Run `debim validate -m project.debim`.
   - Fix every diagnostic using `code`, `field`, `hint`, and `suggestion` ("Did you mean ...?") until `error_count == 0`:
     - `E001_YAML_SYNTAX` (with `line` & `column`), `E101_UNKNOWN_GRID_AXIS`, `E102_UNKNOWN_STOREY`, `E103_NEGATIVE_RADIUS`, `E104_ZERO_LENGTH_ELEMENT`, `E105_INVALID_BOUNDARY`, `E106_MISSING_PLACEMENT`, `E107_UNKNOWN_COMPONENT`, `E108_INVALID_DIMENSION`, `E109_UNKNOWN_HOST_WALL`, `E110_OPENING_EXCEEDS_WALL`, `E111_DUPLICATE_STOREY_ID`, `E112_INVALID_STOREY_HEIGHT`, `E113_UNKNOWN_ELEMENT_CLASS`
     - Warnings: `W201_DUPLICATE_TAG`, `W202_UNKNOWN_MATERIAL`, `W203_CW_POLYGON_WINDING` (reverse vertices to CCW), `W204_UNREFERENCED_STOREY`.
5. **Physics Load-Path & Compliance Audit:**
   - Run `debim physics -m project.debim --format json` to verify 3D contact & load-path continuity from `ground_z` / `SUBGRADE` / `IfcFooting` / `--anchors` (using 2D OBB/Polygon + `[z_min, z_max]`, exit code `1` if floating elements exist).
   - Fix any `E501_FLOATING_ELEMENT` using `nearest_element`, `vertical_gap_mm`, and `hint` (e.g. `Adjust placement.offset_z by ...mm`), and review `W501_LARGE_OVERHANG` / `W502_VIEWER_PARITY` warnings.
   - Run `debim audit -m project.debim --physics` for combined 5-layer compliance + physics audit.
6. **Compile & Verify Visually:** Run `debim compile -m project.debim -o model.ifc` (zero-defect IFC4) and `debim view -m project.debim -e viewer.html --no-browser` (Zero-Python Three.js `InstancedMesh` 3D viewer in ~1.4 ms). To capture a headless PNG screenshot for AI visual inspection from a specific camera angle: `debim view -m project.debim --screenshot preview.png --camera "x,y,z" --target "x,y,z"` (or `--view iso|top|front|side`).

---

## 💰 Pricing Catalog Conventions (prices.yaml vs prices.json)

debim supports both YAML and JSON price catalogs with standard classification metadata (`standards: {masterformat: ..., uniformat: ...}`):

- **Default to `prices.yaml` (or modular `prices/modules/*.yaml`):**
  - Use when authoring, reviewing, or version-controlling prices with Git.
  - Allows human-readable comments (`# e.g. Q3-2026 commercial benchmark`).
  - Supports modular multi-file catalogs via `includes: ["modules/*.yaml"]` to prevent token bloat (saving up to 99% tokens for large catalogs).
- **Use `prices.json` or Stdin Pipe (`-p -`):**
  - Use when streaming raw price payloads directly from external REST APIs, ERP systems, or database queries.
- **Generate Project-Scoped Active Templates:**
  - Never parse tens of thousands of global catalog items into an agent's context.
  - Run `debim cost template -m project.yaml -o prices.template.yaml` to extract only the active items used by the building model.

---

## 🧪 Testing & Quality Standards

When working on any GitHub Issue or Pull Request:
1. **Always run unit tests:**
   ```bash
   pytest
   ```
2. **Surgical Updates:** Only modify lines and files relevant to your assigned task. Never perform unsolicited refactoring or file restructuring.
3. **Test-Driven:** Every new feature (QTO formula, schema validator, compliance rule, 2D projection) must include corresponding unit tests in `tests/`.
4. **Strict Schema Adherence:** Match entity names with standard buildingSMART IFC4 entities (`IfcColumn`, `IfcBeam`, `IfcWall`, `IfcDoor`, `IfcWindow`, `IfcSlab`).

---

## 🏛️ Architectural Thinking & Modeling Sequence (The Architect's Two Hemispheres)

When tasked with creating, generating, or modifying building floor plans and models, agents MUST follow the two-phase architectural methodology detailed in `docs/ARCHITECTURAL_WORKFLOW.md`:

### Phase 1: Spatial Thinking & Programming (Before Drafting)
1. **Human Scale + 30% Circulation:** Compute room net areas by summing furniture/sanitary ware footprints and adding 30% intra-room circulation:
   $$\text{Area} = \left(\sum \text{Furniture Footprints}\right) \times 1.30$$
2. **Function Diagram & Adjacency:** Determine room-to-room connectivity and negative adjacencies (e.g. restrooms must not open directly into dining spaces; master bedrooms must not share walls with pump/mechanical rooms).
3. **Volumetric Spaces (`IfcSpace`):** Model invisible functional spaces. Add +30% overall circulation for hallways, corridors, and stairs.
4. **Site Boundaries & Stacking:** Comply with Thai building regulations (setbacks: 0.50m blind wall, 2.00m openings; OSR $\ge 30\%$; FAR). When ground floor coverage is exhausted, stack spaces vertically into upper storeys (Storey 1: Public/Semi-private, Storey 2: Private).
5. **MEP Coordination Hierarchy:**
   $$\textbf{MEP relocates first} \longrightarrow \textbf{Structure adapts second} \longrightarrow \textbf{Architectural Space & Clear Height are preserved}$$

### Phase 2: Drafting & BIM Modeling Sequence (Space-Box-First, 8 Steps)
> **Critical Rule:** Do NOT define column `grids` or place `IfcWall` panels one-by-one before the `IfcSpace` boxes are settled! Always freeze the space layout first, then derive walls/doors/stairs, and extract column grids afterward.

1. **Storey Levels, Function List & Function Diagram:** Define `spatial_structure.storeys` (elevations & heights) first, list all rooms with target sizes, and establish room-to-room connectivity (`must_connect`) and negative adjacencies.
2. **Arrange & Freeze 3D Space Boxes (`IfcSpace`):** Place `IfcSpace` boxes per storey (using `boundary_points` or `origin`+`dimensions`, without column `grids`) and iterate in `debim view` until the spatial layout stabilizes.
3. **Derive Walls, Doors, Stairs & Envelope (`debim space-to-walls`):** Run `debim space-to-walls -m spaces.debim --with-stairs` (or trace settled `IfcSpace` boundaries) to generate deduplicated `IfcWall`s, `IfcDoor`s (per `must_connect`), and `IfcStair`s, then add `IfcSlab`, `IfcWindow`, `IfcRoof`, and sanitary fixtures.
4. **Furniture Fit & Clearance Check (`IfcFurniture`):** Place Human Scale furniture to verify functional clearances and circulation ($\ge 0.60$m). Adjust spaces/walls if tight.
5. **Column Grids & Structure (`grids`, `IfcColumn`, `IfcBeam`, Structural `IfcSlab`, `IfcFooting`, Roof Framing):** Derive structural column `grids` from the settled space/wall corners, then place columns, beams, structural slabs, footings, and roof framing.
6. **Electrical MEP:** Place lighting fixtures, switches, outlets, and electrical routing.
7. **Plumbing & Sanitary MEP:** Place water supply, drainage, and sanitary piping.
8. **HVAC MEP:** Place air conditioning units, refrigerant lines, and ductwork.

---

## 📋 CLI Specification

The CLI tool exposes the binary command `debim`:

| Command | Action |
|---|---|
| `debim init <dir>` | Scaffold a new project workspace |
| `debim space-to-walls -m <file> [-o out.debim] [--auto-doors] [--with-stairs]` | Generate deduplicated exterior/interior `IfcWall`, `IfcDoor` (from `must_connect`), and optional `IfcStair` from settled `IfcSpace` boxes (no `grids` required) |
| `debim schema [--compact] [-o schema.json]` | Print compact zero-shot AI `.debim` spec or export JSON Schema |
| `debim guide [rules\|prices\|formulas\|calc\|spec\|extras\|all]` | Print authoring guides for YAML templates and optional Python extras (Zero-Python) |
| `debim validate -m <file> [--bsdd \| --no-bsdd] [--strict-psets]` | Validate manifest schema, grid topology, and bSDD Psets |
| `debim physics -m <file> [--format text\|json] [--tol 0.005] [--ground-z <m>] [--anchors <sel>] [--allow-lateral \| --no-allow-lateral]` | 3D load-path & floating/unsupported element check (`E501`, `W501`, `W502`) |
| `debim audit -m <file> [-r <template\|yaml>] [--list-rules] [-f text\|json] [--physics]` | Swappable building-code & zoning audit (FAR/BCR/OSR, setbacks, envelope, spaces, stairs, doors, ventilation, bath drop, clashes). Built-in templates: `th_mr55_full`, `bma_ordinance_2544`, `bkk_zone_y3`, `bkk_zone_y5`, `bkk_zone_p3`, `bkk_zone_k1` *(sample templates — verify against official regulations)*. Without `-r` on Python CLI, runs 5-Layer Audit Matrix + optional `--physics`. |
| `debim qto -m <file>` | Deterministic raw QTO (concrete, formwork, rebar, slab, wall) |
| `debim boq -m <file> [-p prices.yaml] [--formulas formulas.yaml] [-s specs.yaml] [--factor-f <num>] [-o out_dir]` | Configurable Final BOQ (`boq_final.csv`, `boq_final.md`), Unit Rate Analysis (`unit_rates.md` with composite mixes, unit conversions & FX), and Spec Book (`specifications.md`) with Factor F (ว480) & Out-of-Scope accounting |
| `debim calc -m <file> --config <yaml>` | Physical engineering calculations (use `src/debim/templates/calc_electrical.yaml` or `calc_structural.yaml`) |
| `debim frame -m <file> [-o out.debim] [--target roof\|floor\|both] [--floor-mode radial\|grid] [--roof-mode radial\|grid]` | Generate radial or orthogonal grid framing for circular/annular slabs and roofs |
| `debim spec ...` | Material specification management & auditing |
| `debim compile -m <file> -o model.ifc` | Zero-defect native Rust IFC4 STEP compiler (Zero-Python) |
| `debim dxf -m <file> -o <dir>` | Native Rust DXF R2010 UTF-8 floor-plan exporter (1 storey = 1 `.dxf`, Zero-Python) |
| `debim dxf-read <file.dxf>` | Pure-Rust ASCII DXF reader & summary (zero `ezdxf` dependency) |
| `debim view -m <file> -o viewer.html` | Native Rust standalone Three.js `InstancedMesh` 3D HTML viewer (Zero-Python; Python CLI also supports `-e`, `--screenshot`, `--camera`, `--target`, `--view`, `--no-browser`) |
| `debim draw dxf -m <file> [--style dxf_style_v2.yaml] [--sheet ID \| --sheets A-101,S-101] [--discipline A,S,E,SN,AC] -o <out>` | Production 2D DXF Compiler v2.3.0 (42 ISO-layered sheets, Paper Space, Annotative Scale; requires `debim[cad]`) |
| `debim draw sheets [--discipline A,S,E,SN,AC] [--format text\|json]` | List all 42 supported Production DXF sheets |
| `debim diff <v1.debim> <v2.debim>` | Git-native element + QTO + BOQ cost diff |
| `debim import <model.ifc> -o <project.debim>` | Convert incoming IFC4/IFC2X3/IFC4X3 into declarative `.debim` |
| `debim mcp` | Launch zero-dependency pure-Rust stdio Model Context Protocol (MCP) server for AI coding agents |

> **Optional Python Extras (When to Install vs Rust Core):**
> The pure-Rust core (`debim` binary) runs `init`, `schema`, `validate`, `audit` (swappable rule templates + `extends`), `physics`, `space-to-walls`, `frame`, `qto`, `boq`, `calc`, `spec`, `compile`, `import`, `diff`, `dxf`, `dxf-read`, `view`, and `mcp` with **zero Python required**. Only install Python extras when a task specifically needs them:
> - `pip install "debim[cad]"` (`ezdxf`, `shapely`) — 42-sheet Paper Space production DXF (`debim draw dxf`)
> - `pip install "debim[ifc]"` (`ifcopenshell`) — IFC schema introspection (`docs`/`exemplar`) or legacy Python compiler
> - `pip install "debim[docx]"` (`python-docx`) — Word/DOCX specification book export (`to-docx`)
> - `pip install "debim[excel]"` (`openpyxl`) — Excel BOQ workbook export
> - `pip install "debim[mcp]"` (`mcp`) — Python FastMCP server (use Rust `debim mcp` when zero-dependency stdio MCP is preferred)
> - `pip install "debim[scan]"` (`numpy`, `scipy`, `plyfile`) — point-cloud / 3D scan processing
> - `pip install "debim[civil]"` (`numpy`, `shapely`, `scipy`, `pyproj`) — civil/GIS coordinate transforms
> - **Optional 5-Layer Python Audit** (`debim audit` on Python CLI *without* `-r`) — adds Furniture SAT clearance, MEP drain slope / vent stack / DB home-run checks, pipe-vs-footing clash, and `--fix` remediation proposals.

> **Schema Notes for AI Authors:**
> - `IfcSlab` uses `placement.boundary:` (while `IfcSpace`, `IfcSoil`, and `IfcCovering` use `placement.boundary_points:`).
> - `IfcWall` does not use `from_offset` / `to_offset`; use inline grid-offset arithmetic on `from_grid` / `to_grid` (e.g. `["X0 + 0.075", "Y0"]`). `IfcWall.layers` (`WallLayer[]`) is rendered per-layer in `debim view`.
> - `IfcColumn` uses `placement.offset_base: [0, 0, z]` (not `offset_z`) and supports `placement.rotation_deg` for Z-axis yaw orientation.

---

## 📐 Production 2D DXF Compiler (v2.3.0)

- **Guide:** See [docs/DXF_AI_GUIDE.md](docs/DXF_AI_GUIDE.md) and run `debim draw sheets` / `debim draw dxf --help`.
- **42 Supported Sheets:**
  - **A (15):** `A-001`, `A-101/102`, `A-110`, `A-121/122` (RCP), `A-201..204`, `A-301/302`, `A-401` (Bathroom 1:25), `A-402` (Stair 1:25), `A-601` (Door/Window Schedule)
  - **S (9):** `S-001`, `S-101`, `S-102`, `S-103`, `S-110`, `S-501`, `S-502`, `S-503`, `S-505` (Stair Rebar)
  - **E (7):** `E-001`, `E-101/102`, `E-111/112`, `E-601`, `E-602`
  - **SN (6):** `SN-001`, `SN-111/112`, `SN-121/122`, `SN-601`
  - **AC (5):** `AC-001`, `AC-101/102`, `AC-601`, `AC-602`
- **Config (`src/debim/templates/dxf_style_v2.yaml`):** Controls `units`, `paper` (`A4..A0`), `scale`, `overflow` (`warn_clip|auto_fit|error`), `title_block.mode` (`auto|builtin|byo`), `plot_style`, and generic domain defaults (`ceiling_plan`, `bathroom_details`, `stair_details`, `rebar_specs`, `opening_specs`).
- **Annotative Scale Engine (`annotative.py`):** `model_size = paper_mm × scale_den × mm_to_model` keeps text/dims/bubbles/symbols consistent across scales while enforcing ISO lineweights and **0 entities/WIPEOUT on layer `"0"`** (`python scripts/verify_dxf.py --strict-layers`).
- **Self-Healing Diagnostics:** Structured codes with `Hint:` (`W_SHEET_OVERFLOW`, `W_NO_BATHROOM_FOUND`, `W_NO_STAIR_FOUND`, `W_NO_OPENING_FOUND`, `E_TITLE_BLOCK_MISSING`).



