<p align="center">
  <img src="docs/assets/logo.svg" alt="debim logo" width="740" />
</p>

<p align="center">
  <strong>A minimal, Git-native, declarative BIM engine & Model Context Protocol (MCP) Server for AI agents and humans.</strong>
</p>

<p align="center">
  <a href="https://pypi.org/project/debim/"><img src="https://img.shields.io/pypi/v/debim.svg?color=blue" alt="PyPI Version" /></a>
  <a href="https://github.com/PRIDA-TAKON/debim/releases/tag/v2.1.1"><img src="https://img.shields.io/badge/release-v2.1.1-brightgreen.svg" alt="Release v2.1.1" /></a>
  <a href="https://doi.org/10.34740/kaggle/w/130833"><img src="https://img.shields.io/badge/DOI-10.34740%2Fkaggle%2Fw%2F130833-007ec6.svg" alt="DOI 10.34740/kaggle/w/130833" /></a>
  <a href="debim-rs/"><img src="https://img.shields.io/badge/Rust%20Core-1.86ms%20(1051x)-orange.svg?logo=rust" alt="Rust Micro-Core 1.86ms" /></a>
  <a href="https://github.com/osama-ata/Awesome-AECO"><img src="https://awesome.re/mentioned-badge.svg" alt="Mentioned in Awesome AECO" /></a>
  <a href="https://github.com/PRIDA-TAKON/homebrew-debim"><img src="https://img.shields.io/badge/Homebrew-debim-FBB040.svg?logo=homebrew&logoColor=white" alt="Homebrew Tap" /></a>
  <a href="https://glama.ai/mcp/servers/PRIDA-TAKON/debim"><img src="https://glama.ai/mcp/servers/PRIDA-TAKON/debim/badges/score.svg" alt="Glama MCP Server Score" /></a>
  <a href="#-model-context-protocol-mcp-server"><img src="https://img.shields.io/badge/MCP-FastMCP%20Server-purple.svg?logo=anthropic" alt="MCP Server" /></a>
  <a href="https://github.com/PRIDA-TAKON/debim/pkgs/container/debim"><img src="https://img.shields.io/badge/Docker-GHCR%20Image-2496ED.svg?logo=docker&logoColor=white" alt="Docker GHCR" /></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python: 3.11+" /></a>
  <a href="https://technical.buildingsmart.org/"><img src="https://img.shields.io/badge/BIM-IFC4--Minimal-brightgreen.svg" alt="BIM: IFC4" /></a>
  <a href="tests/"><img src="https://img.shields.io/badge/tests-988%20passed-success.svg" alt="Tests: 988 Passed" /></a>
  <a href="https://www.kaggle.com/code/pridatakon/debim-3d-visual-regression"><img src="https://img.shields.io/badge/visual%20match-92.90%25%20median-brightgreen.svg" alt="Visual Match: 92.90% Median" /></a>
  <a href="https://prida-takon.github.io/debim/demo.html"><img src="https://img.shields.io/badge/Live%203D%20Demo-Interactive%20Viewer-2ea44f.svg?logo=three.js" alt="Live 3D Demo" /></a>
</p>

<p align="center">
  <a href="https://prida-takon.github.io/debim/demo.html">
    <img src="https://img.shields.io/badge/🔴%20Click%20Here-Open%20Live%203D%20Viewer%20(No%20Install)-2ea44f?style=for-the-badge&logo=three.js" alt="Open Live 3D Demo" />
  </a>
</p>

---

<p align="center">
  <table width="100%">
    <tr>
      <td width="50%" align="center" valign="top">
        <b>💻 Modern CLI, QTO & Costing Engine</b><br>
        <img src="docs/assets/terminal_preview.png" alt="debim Terminal CLI - Farnsworth House" width="100%" />
      </td>
      <td width="50%" align="center" valign="top">
        <b>🌐 Zero-Install 3D Web Viewer (<a href="https://prida-takon.github.io/debim/demo.html">Try Live Demo</a>)</b><br>
        <a href="https://prida-takon.github.io/debim/demo.html"><img src="docs/assets/custom_house_10x20_preview.png" alt="debim 3D HTML Viewer - Custom Design Residence (10m x 20m)" width="100%" /></a>
      </td>
    </tr>
  </table>
  <sub>🏛️ <i>Official Single Example Project: <b>Custom Design Residence (10m × 20m, 2-Storey House + Full MEP &amp; Infrastructure)</b> — compiled from declarative .debim (<a href="examples/custom_house_10x20/project.debim">examples/custom_house_10x20/project.debim</a>) into standard IFC4 and rendered in real-time in a lightweight 3D web viewer.</i></sub>
</p>

> [!TIP]
> **🤖 Authored &amp; Audited by AI Agent (Antigravity):**  
> This complete 2-storey residential building (`examples/custom_house_10x20/project.debim`) — including architectural spaces, RC structure &amp; piles, roof framing, full MEP (Electrical, Plumbing, Sanitary, Stormwater, HVAC), perimeter fence, and front road — was authored and verified deterministically using `debim validate`, `debim physics`, `debim audit`, and `debim view`. Other directories under `examples/` are retained solely as internal `pytest` regression fixtures and are no longer showcased as user examples.

---

## ⚡ What's New in v2.0.0 — Rust Micro-Core, `ezdxf`-style Python SDK & YAML Ecosystem

**deBIM v2.0.0** is powered by a zero-dependency **Rust Micro-Core (`debim-core`)** shipped inside prebuilt PyPI Hybrid Wheels (Windows, Linux x64/arm64 `musl`, macOS arm64/x64) with both a static CLI (`debim`) and an in-memory PyO3 native module (`debim._core`, `abi3-py311`).

### 1. CLI Quickstart (Zero-Shot AI & Terminal Workflow)
```bash
pip install -U debim

debim init my-house --template house        # Scaffolds project.debim + 7 customizable YAML templates
debim schema                                # Prints compact zero-shot .debim spec for AI agents
debim validate -m my-house/project.debim --strict --format json   # Strict diagnostics + "Did you mean?" hints
debim physics  -m my-house/project.debim --format json            # 3D load-path & floating element check (E501/W501)
debim compile  -m my-house/project.debim -o house.ifc             # Zero-defect IFC4 STEP in ~3.9 ms
debim view     -m my-house/project.debim -o viewer.html           # Zero-Python Three.js InstancedMesh 3D viewer (~1.4 ms)
debim qto      -m my-house/project.debim --formulas my-house/formulas.yaml -f csv
debim audit    -m my-house/project.debim --rules my-house/rules.yaml
debim calc     -m my-house/project.debim --config my-house/calc_structural.yaml
debim spec compile -m my-house/project.debim --map my-house/spec_map.yaml -o spec_book.md
debim draw dxf -m my-house/project.debim --style my-house/dxf_style.yaml -o plan.dxf
debim diff     v1.debim v2.debim --format markdown
```

### 2. `ezdxf`-style Python SDK (In-Memory Rust via PyO3)
```python
import debim

doc = debim.new("Radial Pavilion")          # or debim.readfile("house.debim") / debim.import_ifc("model.ifc")
doc.add_storey("L1", elevation=0.0, height=3.5)
doc.set_radial_grid(origin=(0, 0), r={"R1": 5.0, "R2": 10.0}, theta={f"T{i}": i * 30 for i in range(12)})

for i in range(12):
    doc.add_column(f"C-{i}", grid={"r": "R2", "theta": f"T{i}"}, storey="L1", profile=(0.3, 0.3))

report = doc.validate(strict=True)          # In-memory Rust diagnostics (code + hint + suggestion)
qto    = doc.qto()                          # Raw geometric quantities dict
doc.saveas("pavilion.debim")                # Git-friendly .debim YAML
doc.compile_ifc("pavilion.ifc")             # Zero-defect IFC4 in ~2ms (0 ifcopenshell.validate errors)
doc.export_html_3d("pavilion_3d.html")      # Standalone Three.js InstancedMesh 3D viewer
```

### 3. Everything-Customizable via YAML Templates (`debim init`)
| Template File | Purpose | Command |
|---|---|---|
| `prices.yaml` | Unit material & labor rates + Factor F | `debim boq -p prices.yaml` |
| `formulas.yaml` | Waste %, rebar `kg/m³`, brick/mortar/plaster/paint ratios | `debim qto --formulas formulas.yaml` |
| `rules.yaml` / `rules/*.yaml` | Swappable building-code & zoning templates (`th_mr55_full`, `bma_ordinance_2544`, `bkk_zone_y3`, `bkk_zone_y5`, `bkk_zone_p3`, `bkk_zone_k1`, supports `extends:`). *Sample templates — verify against official law before submission.* | `debim audit --list-rules` / `debim audit -m project.debim -r bkk_zone_y3` |
| `calc_structural.yaml` | Factored gravity loads (`1.4DL+1.7LL`), beam L/d, column DCR | `debim calc -c calc_structural.yaml` |
| `calc_electrical.yaml` | VA/m² by space, tiered demand factors, breaker & transformer kVA | `debim calc -c calc_electrical.yaml` |
| `spec_map.yaml` | Material/class → CSI MasterFormat Markdown Specification Book | `debim spec compile --map spec_map.yaml` |
| `dxf_style.yaml` | Units, Thai/Unicode fonts, CTB layers, hatches & office DXF blocks | `debim draw dxf --style dxf_style.yaml` |

### 4. Verified v2.0–v2.1.1 Kaggle Benchmarks (Python 3.12 Linux)
| Benchmark | Result | Link |
|---|---|---|
| **Rust Core vs Python CLI (`validate` / `qto`)** | **1.86–2.37 ms** vs ~2,000 ms (**~1,000x faster**); IFC4 compile **3.94 ms** | [Stress Test v16](https://www.kaggle.com/code/pridatakon/debim-ifc-stress-test) |
| **407-Model IFC Stress Test (`v2.1.1` Rust Fast Importer)** | **98.7% In-Scope Completion (232/235, 0 Standard Timeouts)**, **100.0% Median Retention**, **86.7% Compression**, **640.3M LLM tokens saved** | [Kaggle Writeup (DOI)](https://doi.org/10.34740/kaggle/w/130833) · [Paper](docs/research/2026_v2_rust_microcore_benchmark.md) |
| **3D Visual Regression (255 Models / 19,643 Elements)** | **90.7% Element Pass Rate (17,815/19,643)**, **91.44% Mean / 92.90% Median Visual Match**, **0 Fatal Errors** | [Visual Regression v5](https://www.kaggle.com/code/pridatakon/debim-3d-visual-regression) |

---

## 🎯 Why debim?

> *"debim originated from a simple desire: to make AI calculate accurate Bills of Quantities (BOQ). Asking an LLM to guess building dimensions directly in text leads to fatal hallucinations. An exact mathematical model (BIM) is essential, yet traditional IFC files are bloated and overwhelm AI context windows. The solution is Declarative YAML — but the resulting Building-as-Code engine proved far more transformative than our initial goal."*

Traditional BIM tools (like Revit or Archicad) were conceived over 25 years ago for humans clicking with computer mice. They lock architectural data inside heavy, proprietary gigabyte files (`.rvt`), charge thousands of dollars in annual licenses, and remain completely opaque to modern automation and AI agents.

**debim** is built on **6 Core Architectural Tenets**:
1. **Building-as-Code & Git-Native:** Buildings are software. Expressed as compact YAML/`.debim` (Kilobytes, not Gigabytes) for transparent Version Control, line-by-line Git diffs, and branching.
2. **Deterministic Code Compliance:** Building codes and engineering regulations are treated as automated Unit Tests (`pytest`), catching setback violations and structural errors in 0.01 seconds before ground is broken.
3. **Zero-License & Zero-Friction Visualization:** Instant geometric verification through lightweight 3D HTML viewers that load in any browser or mobile device in 2 seconds without expensive licenses.
4. **Universal Bridge & Dual Representation:** Seamlessly connects 2D drafts, 3D DCC tools (Blender/SketchUp), and open IFC standards using a dual approach: 90% geometric primitives for engineering/BOQ + 10% baked GLB assets for architectural refinement.
5. **Human & AI Super-Collaboration:** Designed with explicit uncertainty flags (`review_status: needs_review`), enabling humans and autonomous AI agents to co-author and verify building models without friction.
6. **"The Mermaid.js of BIM" (Zero-Dependency & Air-Gapped Sandboxes):** Operates seamlessly inside secure enterprise environments, air-gapped VMs, and LLM Code Interpreters (ChatGPT, Claude Artifacts, Gemini Code Execution) using 100% Python Standard Library with **zero pip dependencies**.

> [!NOTE]
> **🔒 The "Mermaid.js" Philosophy for Isolated VMs & Sandboxes:**  
> Just as **Markdown** freed documentation from MS Word and **Mermaid.js** freed diagramming from Visio, **debim** frees building design from 20GB closed CAD suites. An AI agent in an offline, air-gapped VM without internet access can analyze requirements and generate an exact `.debim` file in 0.01 seconds. Downstream systems and community compilers outside the sandbox then turn that file into IFC4, AutoCAD DXF, or full bills of quantities!

### 🧪 Buildings as Unit Tests: Law, Engineering & Golden Ratio ($\varphi$)

When a building is expressed as deterministic code (`.debim`), **`pytest` becomes your universal design reviewer**. You can write automated unit tests not only for **building laws** and **structural engineering**, but even for **architectural aesthetics** like the **Golden Ratio ($\varphi \approx 1.618$)**:

```python
import math
from debim import SpatialResolver, load_manifest

PHI = (1 + math.sqrt(5)) / 2  # ≈ 1.618034

def test_building_law_engineering_and_golden_ratio():
    resolved = SpatialResolver(load_manifest("examples/custom_house_10x20/project.debim")).resolve()

    # 1. Legal Compliance: Wet rooms require >= 2.4m clear height
    for space in resolved.spaces:
        assert space.clear_height >= 2.40, f"{space.tag} violates minimum ceiling height"

    # 2. Engineering: Verify structural column height & continuity
    for col in resolved.columns:
        assert col.height >= 2.50, f"{col.tag} column too short"

    # 3. Aesthetics: Check primary living room plan against Golden Ratio (φ ≈ 1.618)
    living = next(s for s in resolved.spaces if s.tag == "SPACE-LIVING")
    w = living.bounding_box["width"]
    d = living.bounding_box["depth"]
    aspect = max(w, d) / min(w, d)
    assert abs(aspect - PHI) / PHI <= 0.30, f"Living room ratio {aspect:.2f} deviates from φ={PHI:.2f}"
```

---

## 🤖 Autonomous AI-Agent Setup

If you use an AI coding assistant (like **Antigravity, Cursor, Claude Code, Jules, or ChatGPT/Copilot**), you don't even need to install it manually!

Just copy and send this prompt to your AI:

> *"Please read https://github.com/PRIDA-TAKON/debim and `AGENTS.md`, install debim in my environment, and run `debim --help` to verify."*

Your agent will inspect the repository, install the dependencies, and verify everything automatically.

### 📋 Required AI Onboarding, Schema & Closed-Loop Workflow

Before authoring or modifying `.debim` manifests, every AI agent **must** follow this sequence:

1. **Read Agent Rules & Schema:**
   - Read [`AGENTS.md`](AGENTS.md) and [`docs/ARCHITECTURAL_WORKFLOW.md`](docs/ARCHITECTURAL_WORKFLOW.md) (Space-Box-First 8-step modeling sequence).
   - Run `debim schema --compact` for the 1-page `.debim` YAML specification, or `debim schema -o debim.schema.json` for the full JSON Schema (schema file also bundled at [`.agents/skills/debim/schemas/debim.schema.json`](.agents/skills/debim/schemas/debim.schema.json)).
2. **Key Schema Conventions:**
   - **`IfcSlab`**: uses `placement.boundary` (polygon); **`IfcSpace` / `IfcSoil` / `IfcCovering`**: use `placement.boundary_points`.
   - **`IfcColumn`**: uses `placement.offset_base: [0, 0, z]` and supports `profile.shape: "CIRCULAR"` (`diameter`) or `"BOX"` (`width`, `depth`).
   - **`IfcWall`**: uses inline grid arithmetic (`from_grid: ["X0 + 0.075", "Y0"]`), optional `layers`, curved `radius`/`bulge`, and sloped `top_profile` / `clip_to_roof`.
3. **Closed-Loop Verification Gate (Run Before Handoff):**
   ```bash
   debim validate -m project.debim              # Must reach error_count == 0
   debim physics -m project.debim --format json # 3D load-path & floating element check (E501)
   debim audit -m project.debim --physics       # 5-layer code compliance + clash + physics
   debim qto -m project.debim --format json     # IFC Base Quantities (net_volume_m3, net_area_m2, length_m)
   debim compile -m project.debim -o model.ifc  # Native Rust IFC4 STEP compiler
   debim view -m project.debim -e viewer.html --no-browser # 3D HTML viewer (~30ms)
   debim parity -m project.debim                # 3D HTML vs IFC4 triangle parity
   ```

---

## 🔌 Model Context Protocol (MCP) Server

[![Start MCP server over stdio on AI Agents Listing](https://aiagentslisting.com/start-mcp-server-over-stdio/badge.svg?claim=f00d0960b82d5893768a8a2b8596df32)](https://aiagentslisting.com/mcp/start-mcp-server-over-stdio)

`debim` natively implements the official **[Model Context Protocol (MCP)](https://modelcontextprotocol.io/)** via `FastMCP` (Python SDK). It provides LLMs and AI Agents (such as Claude Desktop, Cursor, Cline, Windsurf, Devin, and Antigravity) with deterministic tools to model, inspect, calculate, compile, and visualize buildings directly via function calling.

### Connecting to Claude Desktop / Cursor / Cline

Add `debim` to your MCP configuration (`claude_desktop_config.json` or `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "debim": {
      "command": "debim",
      "args": ["mcp"]
    }
  }
}
```

Or run via Docker:

```json
{
  "mcpServers": {
    "debim": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/prida-takon/debim:latest"]
    }
  }
}
```

### Exposed MCP Tools

| MCP Tool | Description | Input Parameters |
|---|---|---|
| `debim_validate` | Validates YAML manifest syntax, structural grid alignments, storey heights, and material references. | `manifest_yaml: str` |
| `debim_qto` | Computes deterministic Quantitative Take-Off (concrete vol, formwork area, rebar kg, structural steel, timber, masonry). | `manifest_yaml: str` |
| `debim_cost_template` | Extracts materials used by the building model and generates a minimal project-scoped price catalog template. | `manifest_yaml: str` |
| `debim_cost` | Maps QTO quantities against unit prices, calculates total project cost, and optionally exports BOQ to CSV. | `manifest_yaml: str`, `prices_yaml?: str`, `export_csv_path?: str` |
| `debim_compile_ifc` | Compiles declarative YAML into an open, standardized buildingSMART IFC4 model (`.ifc`). | `manifest_yaml: str`, `output_ifc_path: str` |
| `debim_generate_viewer` | Generates a standalone, zero-dependency interactive 3D WebGL HTML viewer with section cut and layer tree. | `manifest_yaml: str`, `output_html_path: str` |
| `debim_urban_ingest` | Ingests OpenStreetMap Overpass BBox or GeoJSON into native .debim urban manifest YAML. | `bbox?: List[float]`, `geojson_str?: str`, `crs_epsg?: int` |

### Running the MCP Server Locally

```bash
# Start MCP server over stdio
debim mcp
```

---

## 🚀 Quickstart
 
### 1. Installation

`debim` is officially available on **[PyPI](https://pypi.org/project/debim/)** and requires **Python 3.11+**.

Choose your operating system and preferred terminal:

#### 🪟 Windows (PowerShell / Command Prompt)

```powershell
# Option A: Isolated CLI (Recommended via pipx or uv tool)
pipx install "debim[all]"
# or: uv tool install "debim[all]"

# Option B: Standard pip
python -m pip install --upgrade pip
pip install "debim[all]"

# Verify installation
debim --help
```

#### 🍎 macOS (Terminal / zsh)

```bash
# Option A: Native Homebrew Tap (Recommended on macOS)
brew install PRIDA-TAKON/debim/debim

# Option B: Isolated CLI (via pipx)
brew install pipx
pipx ensurepath
pipx install "debim[all]"

# Option C: uv tool
uv tool install "debim[all]"

# Option D: Virtual Environment
python3 -m venv .venv
source .venv/bin/activate
pip install "debim[all]"

# Verify installation
debim --help
```

#### 🐧 Linux (Ubuntu / Debian / Fedora / Arch)

```bash
# Option A: Isolated CLI (Recommended on Ubuntu 23.04+ / Debian 12+)
sudo apt update && sudo apt install -y python3-pip python3-venv pipx
pipx ensurepath
pipx install "debim[all]"

# Option B: Virtual Environment
python3 -m venv .venv
source .venv/bin/activate
pip install "debim[all]"

# Option C: uv tool
uv tool install "debim[all]"

# Verify installation
debim --help
```

#### 📦 Package Extras Summary

| Package Target | Command | Included Capabilities |
|---|---|---|
| **Core (Rust + Minimal Python)** | `pip install debim` | Zero-Python Rust core CLI (`init`, `schema`, `validate`, `audit` rule templates, `physics`, `space-to-walls`, `frame`, `qto`, `boq`, `calc`, `spec`, `compile`, `import`, `diff`, `dxf`, `dxf-read`, `view`, `mcp`) + declarative YAML engine |
| **All (Recommended)** | `pip install "debim[all]"` | Full suite: Core + IFC4 (`ifcopenshell`) + FastMCP + DOCX + Excel + numerical/3D libs |
| **CAD / Production DXF** | `pip install "debim[cad]"` | 42-sheet Paper Space production DXF compiler (`debim draw dxf` via `ezdxf` + `shapely`) |
| **IFC only** | `pip install "debim[ifc]"` | IFC schema introspection, `docs`/`exemplar`, and legacy Python `ifcopenshell` compiler |
| **MCP only** | `pip install "debim[mcp]"` | Python FastMCP server *(not needed if using zero-dependency Rust `debim mcp`)* |
| **DOCX only** | `pip install "debim[docx]"` | Specification Book compiler to Microsoft Word (`python-docx`) |
| **Excel only** | `pip install "debim[excel]"` | Excel BOQ workbook export (`openpyxl`) |
| **Scan / Point Cloud** | `pip install "debim[scan]"` | Point-cloud & 3D scan processing (`numpy`, `scipy`, `plyfile`) |
| **Civil / GIS** | `pip install "debim[civil]"` | Civil alignment & CRS coordinate transforms (`numpy`, `shapely`, `scipy`, `pyproj`) |

#### 🐳 Docker Container (Zero-Install & Sandbox)

If you prefer not to install Python locally or want to run `debim` in an isolated sandbox for AI agents:

```bash
# Pull official pre-built image from GitHub Container Registry (GHCR)
docker pull ghcr.io/prida-takon/debim:latest

# Run debim MCP Server over stdio for AI Agents / Claude Desktop
docker run -i --rm ghcr.io/prida-takon/debim:latest

# Or execute CLI commands in your current directory
docker run --rm -v "${PWD}:/workspace" -w /workspace ghcr.io/prida-takon/debim:latest debim --help

# Alternatively, build the container image locally from source
docker build -t debim .
```

#### 🔒 Air-Gapped Sandboxes & Zero-Dependency Execution (Pure Standard Library)

In highly secured enterprise environments, air-gapped VMs, or LLM Code Interpreter sandboxes (e.g., **ChatGPT Advanced Data Analysis, Claude Artifacts, Gemini Code Execution, Kaggle**) where internet access and `pip install` are restricted:

```bash
# Run standalone zero-dependency engine (Pure Python Standard Library: math, json, re, argparse)
# Requires ZERO pip packages:
python skills/debim/scripts/debim_zero.py validate -m model.debim
python skills/debim/scripts/debim_zero.py qto -m model.debim
```

#### 🛠️ Install from Source (Development)

```bash
git clone https://github.com/PRIDA-TAKON/debim.git
cd debim
pip install -e ".[all,dev]"
```

### 2. Basic Commands (v1.0.0)

```bash
# Initialize a new project
debim init my-project

# Validate schema syntax, structural continuity & bounding-box clash detection
debim validate -m examples/custom_house_10x20/project.debim

# Run automated building code compliance checks (pytest)
debim test

# Calculate Quantitative Take-Off (Concrete m3, formwork m2, rebar kg)
debim qto -m examples/custom_house_10x20/project.debim

# Generate official Thai Government BOQ (CGD ว480 with Factor F & steel density)
debim boq --rules cg-v480 --province nakhon_ratchasima -m examples/custom_house_10x20/project.debim -o dist/boq_v480.csv

# Generate project-scoped price template with international classifications
debim cost template -m examples/custom_house_10x20/project.debim -o prices.template.yaml

# Estimate project budget & export commercial BOQ to CSV
debim cost -m examples/custom_house_10x20/project.debim -p prices.template.yaml -o dist/boq.csv

# Scaffold a new BIM element class boilerplate
debim scaffold element IfcRailing

# Preview 3D model in your browser (Three.js with Hierarchical Layer Explorer)
debim view -m examples/custom_house_10x20/project.debim

# Compile declarative YAML to standard IFC4 building model
debim compile -m examples/custom_house_10x20/project.debim -o dist/custom_house_10x20.ifc

# Ingest Open GIS (Overpass BBox or GeoJSON) into native .debim urban model
debim urban ingest --bbox "13.734,100.558,13.742,100.566" -o dist/asoke.debim
debim urban ingest --geojson road.geojson --crs 32647 -o dist/road.debim

# Compile urban & civil infrastructure to ISO 19650 IFC4.3
debim compile -m dist/asoke.debim -o dist/asoke.ifc

# Launch Model Context Protocol (MCP) server over stdio
debim mcp
```

---

## 🏗️ Example `project.yaml`

```yaml
schema: IFC4-Minimal
project:
  id: PRJ-2026-001
  name: "Townhouse-Feasibility"
  units: { length: METER, area: SQUARE_METER, volume: CUBIC_METER }

# 1. Spatial Structure
spatial_structure:
  storeys:
    - id: L1
      name: "Level 1"
      elevation: 0.00
      height: 3.50
    - id: L2
      name: "Level 2"
      elevation: 3.50
      height: 3.20

# 2. Reference Grid Axes
grids:
  axes_x: { A: 0.00, B: 4.00, C: 8.00 }
  axes_y: { 1: 0.00, 2: 5.00, 3: 10.00 }

# 3. Materials
materials:
  - id: CONC_240
    name: "Concrete 240 ksc"
    category: concrete
    unit_cost_ref: "MAT-CONC-01"
  - id: AAC_75
    name: "AAC Block 7.5cm"
    category: masonry
    unit_cost_ref: "MAT-AAC-01"

# 4. Elements
elements:
  # Column placed at grid intersection [A, 1]
  - class: IfcColumn
    tag: C-A1
    material: CONC_240
    profile: { shape: BOX, width: 0.20, depth: 0.20 }
    placement:
      grid: [A, 1]
      base_storey: L1
      top_storey: L2
    reinforcement:
      main: "4-DB16"
      stirrups: "RB6 @ 0.15m"

  # Beam spanning between [A, 1] and [B, 1]
  - class: IfcBeam
    tag: B-A1_B1
    material: CONC_240
    profile: { shape: BOX, width: 0.20, depth: 0.40 }
    placement:
      from_grid: [A, 1]
      to_grid: [B, 1]
      storey: L2
    reinforcement:
      main_top: "2-DB16"
      main_bottom: "3-DB20"
      stirrups: "RB9 @ 0.15m"

  # Wall with door host-child relationship
  - class: IfcWall
    tag: W-A1_A2
    material: AAC_75
    thickness: 0.075
    height: 3.10
    placement:
      from_grid: [A, 1]
      to_grid: [A, 2]
      storey: L1
    children:
      - class: IfcDoor
        tag: D1
        dimensions: { width: 0.90, height: 2.00 }
        offset_distance: 1.20
```

---

## 🔬 Empirical Research & Benchmark
 
debim prioritizes engineering precision and reproducible open science on our **Kaggle Cloud Multi-Core Benchmark Suite**:
 
### 1. ⚖️ 3D Visual Regression & Alignment Benchmark (255 Real-World Buildings)
 
<p align="center">
  <a href="https://www.kaggle.com/code/pridatakon/debim-3d-visual-balanced-benchmark">
    <img src="https://img.shields.io/badge/Kaggle-Run%20Reproducible%20Benchmark-20BEFF?logo=kaggle&style=for-the-badge" alt="Kaggle Benchmark" />
  </a>
</p>
 
Evaluating blind 3D geometric fidelity against ground-truth IFC models using **Geometry Variant Deduplication + Balanced Macro-Averaging** across 4,695 representative building elements:
 
- **🎯 85.50% Median Visual Fidelity:** Surpassing the international standard benchmark ($\ge 85\%$) across the majority of test suites.
- **🏗️ 89.07% Structural Match:** Primary load-bearing elements (columns, beams, slabs, foundations) maintain Grade-A+ geometric alignment.
- **⚡ 82.64% MEP System Match:** Ductwork, drainage, piping, and electrical fixtures align accurately in 3D coordinate planes.
 
#### 📈 Progression Across Waves:
 
| Global Metric | V1 (Baseline) | V2 (Wave 1-2) | V3 (Round 3 / Latest) | Cumulative Improvement |
|---|:---:|:---:|:---:|:---:|
| **🎯 Median Visual Match** | 80.90% | 84.90% | **85.50%** | 🏆 **+4.60% (Exceeded 85%)** |
| **⚖️ Macro Average Visual Match** | 70.57% | 77.60% | **77.71%** | 🟢 **+7.14%** |
| **📊 Micro Average Visual Match** | 72.24% | 80.35% | **80.46%** | 🟢 **+8.22%** |
| **Passing Elements ($\ge 85\%$)** | 2,865 | 3,140 | **3,135 (66.8%)** | 🟢 **+270 elements** |
| **Top Performing Disciplines** | | | | |
| • *Cable Trays (`IfcCableCarrierSegment`)* | - | - | **99.1%** | 🏆 **Near-perfect alignment** |
| • *Structural Beams (`IfcBeam`)* | 92.1% | 94.5% | **95.0%** | 🟢 **Grade-A+ Framing** |
| • *Bracing Members (`IfcMember`)* | 91.8% | 91.6% | **94.2%** | 🟢 **+2.4% (3D Vector Pitch)** |
| • *Railings (`IfcRailing`)* | 85.0% | 91.2% | **93.0%** | 🟢 **+8.0% (Passing)** |
| • *Structural Plates (`IfcPlate`)* | 10.2% | 88.9% | **87.8%** | 🟢 **+77.6% (Passing)** |
| • *Ceilings (`IfcCovering`)* | 11.4% | 89.0% | **86.4%** | 🟢 **+75.0% (Passing)** |
| • *Valves & Piping (`IfcValve`)* | 0.0% | 82.2% | **81.9%** | 🟢 **+81.9% (Zero-shot lift)** |
 
👉 *Want to inspect raw visual data or reproduce tests yourself? Explore the full dataset and code on the [Kaggle Benchmark Notebook](https://www.kaggle.com/code/pridatakon/debim-3d-visual-balanced-benchmark).*
 
---
 
### 2. 📦 Roundtrip Retention & Storage Reduction Study (407 Real-World OpenBIM Models)
 
Rigorously benchmarked against **407 real-world projects** across architectural, structural, and complex hospital MEP domains:
 
- **🎯 100.0% Median Retention Rate:** Extract and re-compile back to standard IFC4 without element loss.
- **📊 85.0% Mean Retention Rate:** +26.1% retention gain across diverse real-world models (up from 58.9% in Round 1).
- **📦 88.4% Average Storage Reduction:** Compresses raw IFC files by an average of 88.4% into compact declarative YAML.
- **⚡ 558M+ LLM Tokens Saved:** Prevented **558,629,804 tokens** from cluttering agent context windows.
- **🛡️ 100.0% Modern Schema Crash-Resilience:** Zero fatal crashes or unhandled exceptions across standard IFC2X3, IFC4, and IFC4X3 datasets.

#### 📈 Round 1 vs. Round 2 Stress Test Evolution:

| Key Performance Indicator | Round 1 Baseline (192 Models) | Round 2 Enhanced (407 Models) | Improvement / Evolution |
|---|:---:|:---:|:---|
| **Total Models Evaluated** | 192 models | **407 models** | 📈 **+112% (Scaled 2.1x dataset)** |
| **🎯 Median Element Retention** | 79.0% | **100.0%** | 🏆 **+21.0% (Reached 100%)** |
| **📊 Mean Element Retention** | 58.9% | **85.0%** | 🟢 **+26.1% retention gain** |
| **📦 Mean Storage Compression** | 94.0% | **88.4%** | High-fidelity declarative YAML |
| **🛡️ Modern Schema Crash-Resilience** | 100.0% | **100.0%** | Zero fatal crashes on IFC2X3, IFC4, IFC4X3 |
 
📖 **Read Full Research Paper:** [debim: An Empirical Study of Declarative Building-as-Code on 407 Heterogeneous Real-World OpenBIM Models](docs/research/2026_empirical_study_407_ifc_models.md)  
📦 **Kaggle Public Benchmark Dataset:** [debim-5000-ifc-benchmark](https://www.kaggle.com/datasets/pridatakon/debim-5000-ifc-benchmark)  
⚡ **Kaggle Automated Stress Test:** [debim-ifc-stress-test](https://www.kaggle.com/code/pridatakon/debim-ifc-stress-test)

---

### 3. 🤖 LLM Multi-Model QTO Anti-Hallucination Benchmark (100 Construction Scenarios)

<p align="center">
  <a href="https://www.kaggle.com/datasets/pridatakon/debim-qto-anti-hallucination-benchmark">
    <img src="https://img.shields.io/badge/Kaggle-Multi--Model%20Benchmark%20Dataset-20BEFF?logo=kaggle&style=for-the-badge" alt="Kaggle QTO Benchmark Dataset" />
  </a>
</p>

Empirically evaluating whether LLMs and Small Language Models (SLMs) hallucinate architectural and structural Quantity Take-Off (QTO) math when answering unassisted vs. compiling declarative `.debim` specifications across **100 realistic building engineering scenarios**:

- **🎯 Up to +98.0% Accuracy Lift:** Unassisted LLMs fail dramatically at 3D spatial calculations (<10% baseline accuracy). In contrast, compiling `.debim` achieves up to **100.0% zero-defect precision**.
- **🧠 SLM Empowerment:** Lightweight models (such as Qwen 14B, Gemma, and DeepSeek) achieve production-grade calculation reliability without requiring massive parameter overhead.
- **⚡ High Token & Context Efficiency:** Generates compact declarative specifications, eliminating hundreds of verbose, error-prone manual arithmetic tokens.

#### 🏆 Hexa-Model Benchmark Leaderboard (100 Test Suite):

| Rank | Model | Architecture / Type | Direct LLM Baseline | With `.debim` Engine | Accuracy Gain | Platform |
|:---:|:---|:---|:---:|:---:|:---:|:---|
| 🥇 | **Qwen2.5-Coder-14B** | Specialized Coder | 2.0% | **100.0%** | 🟢 **+98.0%** | Kaggle Tesla T4 (4-bit NF4) |
| 🥈 | **Qwen3.8-27B** | General LLM | 7.0% | **92.0%** | 🟢 **+85.0%** | Groq LPU |
| 🥉 | **Gemma 4 26B** | General LLM | 4.0% | **75.5%** | 🟢 **+71.5%** | Google AI Studio |
| 4 | **DeepSeek-R1-Distill-14B** | Reasoning Model (`<think>`) | 10.0% | **70.5%** | 🟢 **+60.5%** | Kaggle Tesla T4 (4-bit NF4) |
| 5 | **Qwen2.5-Coder-7B** | Specialized Coder | 0.5% | **47.5%** | 🟢 **+47.0%** | Kaggle Tesla T4 (4-bit NF4) |
| 6 | **OpenAI GPT-OSS-20B** | General LLM | 44.5% | **33.5%** | ⚠️ Direct math bias | Groq LPU |

> 💡 **Key Takeaway:** Foundation language models lack intrinsic spatial coordinate math. By offloading volumetric geometry to `.debim`'s declarative compiler, AI agents eliminate spatial hallucinations and produce auditable, deterministic quantities.

📦 **Kaggle Public Benchmark Dataset:** [debim-qto-anti-hallucination-benchmark](https://www.kaggle.com/datasets/pridatakon/debim-qto-anti-hallucination-benchmark)

#### 🏗️ deBIM-AEC-Bench: 4-Layer Text-to-Construction-DXF Benchmark (200 Bilingual Cases, 1,134 Sheets)

Extending the 100 QTO scenarios into **100 TH + 100 EN = 200 paired cases** evaluated end-to-end across 4 layers (`validate`+`physics`, `qto` vs ground truth ≤2% tol, DXF + `verify_dxf.py --strict-layers`, Linux `cadcraft-cli` PNG + `gemini-decision-2` Decisions API) on [Kaggle](https://www.kaggle.com/code/pridatakon/debim-aec-bench-text-to-construction-dxf):

| Model | Overall Score | L1 (Schema+Physics) | L2 (QTO ≤2% / MAPE) | L3 (DXF Strict) | L4 (`gemini-decision-2`) | All 4 Pass | TH vs EN (L4 / MAPE) |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---|
| **`gemini-3.5-flash-lite`** | **82.33 / 100** | **94.0%** | **83.0%** (`10.93%`) | **94.5%** (`0` L0 / `0` audit) | **37.5%** (`427/1,134` PASS) | **31.0%** | TH `62%` / `19.89%` · EN `13%` / `1.27%` |

- **By Category (`n=40` each):** `Single-Storey House` **`91.43`** (L2 `100%`, MAPE `0.00%`) · `Small Office Building` **`85.13`** · `Garage with Workshop` **`84.59`** · `Warehouse Facility` **`82.28`** · `Two-Storey House` **`68.21`** (L2 `42.5%`, MAPE `53.95%`).
- **Details & Runner:** [`tools/kaggle_aec_bench/README.md`](tools/kaggle_aec_bench/README.md) · [`scripts/kaggle_aec_bench.py`](scripts/kaggle_aec_bench.py).

---

### 4. 📐 3-Way Mesh Parity & Embedded IFC QTO Benchmark (378 Real-World & Adversarial IFCs)

Benchmarked on our expanded public Kaggle corpus ([debim-real-ifc-benchmark](https://www.kaggle.com/datasets/pridatakon/debim-real-ifc-benchmark) — 371 real-world & regression IFC2X3/IFC4/IFC4X3 models up to 61.1 MB + 7 explicit reference/adversarial fixtures in `06_adversarial_and_standard_suite/`):

#### A. 3D Mesh & IFC4 Export Parity (`Orig IFC ↔ .debim / New IFC4 ↔ 3D HTML`)
- **`LOST_IN_EXPORT = 0`** across all evaluated models: every element in `.debim` compiles cleanly to standard IFC4 without export loss.
- **Scale & Speed:** `351 / 363` (`<= 20 MB`) + `12 / 14` (`> 20 MB` & timeout suite, including 61.1 MB `HITOS_070308.ifc` in 67.9s and 37.8 MB `MEP.ifc`) completed `OK`; remaining `ERR`s were unsupported legacy/draft schemas (`IFC2X_FINAL`, `IFC4RC4`) or malformed source STEP syntax.
- **Rust IR Parity Fast Path (`debim parity`):** `134.3ms` on `examples/custom_house_10x20/project.debim` (`MATCH: 782, DETAIL_GAP: 0, HTML_ONLY: 0, IFC_ONLY: 1`) vs `639.1ms` on legacy Python viewer.

#### B. Raw QTO Parity (`debim qto` vs Embedded `IfcElementQuantity` across 208 Real IFCs)
- **`208 / 208` files `OK`** (`0` errors, `0` timeouts) across all models carrying embedded `Qto_*BaseQuantities`.
- **`LOST_IN_QTO = 0`** across all `8,843` embedded QTO elements (down from `4,833` in initial baseline).
- **`MATCH = 6,709 / 8,162` comparable elements (`82.2%` within ±10% `rel_tol`)**, nearly **9x** higher than baseline (`756 → 6,709`):

| Benchmark Progression (`test-qto-parity-371`) | V2 (Baseline) | V5 | V6 | **V7 (Latest)** |
|---|---:|---:|---:|---:|
| **Files `OK`** | 210 / 210 | 208 / 208 | 203 / 208 | **208 / 208 (`0 ERR`)** |
| **`LOST_IN_QTO`** | 4,833 | 495 | **0** | **0** |
| **`MATCH` (within ±10%)** | 756 | 1,778 | 3,942 | **6,709 (82.2%)** |
| **`QTO_DIFF`** | 4,680 | 6,571 | 810 | **1,453** *(after restoring 5 large models)* |

- **Representative Real-World Models (V7):** `architect.ifc` (`1,721 / 1,788` = **96.3%**, `lost = 0`), `HITOS_070308.ifc` (`1,351 / 1,742` = **77.6%**, `lost = 0`), `construction.ifc` (`240 / 315` = **76.2%**, `lost = 0`), `AC11-Institute-Var-2-IFC.ifc` (`157 / 229` = **68.6%**, `lost = 0`).

> 🛡️ **Production Readiness Scope:** The core **`.debim → IFC4` (`LOST_IN_EXPORT = 0`), `.debim → 3D HTML`, and raw `debim qto` (`LOST_IN_QTO = 0`)** pipeline is production-ready. External IFC import (`IFC → .debim`) acts as a high-coverage starter and audit bridge with explicit uncertainty (`needs_review`, `debim parity`, `qto_parity`).

📦 **Kaggle Dataset:** [debim-real-ifc-benchmark](https://www.kaggle.com/datasets/pridatakon/debim-real-ifc-benchmark)  
🧪 **Kaggle Notebooks:** [test-371-ifc-debim-html](https://www.kaggle.com/code/pridatakon/test-371-ifc-debim-html) · [test-large-timeout-ifc-debim](https://www.kaggle.com/code/pridatakon/test-large-timeout-ifc-debim) · [test-qto-parity-371](https://www.kaggle.com/code/pridatakon/test-qto-parity-371)

---

## ❓ Frequently Asked Questions (FAQ)

<details>
<summary><b>Why YAML instead of JSON, Python, or Excel?</b></summary>
<br>
YAML is clean, concise, supports nested hierarchies, and allows comments (essential for architectural notes). Unlike JSON, it has no noisy braces. Unlike Excel, it is 100% Git-friendly, diffable, and conflict-resolvable. It serves as a pure declarative DSL (Domain-Specific Language)—just like Kubernetes, Docker Compose, and GitHub Actions.
</details>

<details>
<summary><b>How do I place off-grid items (internal partitions, cantilever beams)?</b></summary>
<br>
Use relative offsets: `placement: { grid: [A, 1], offset: [1.20, 0.50] }`. Just like pulling a tape measure on site from the nearest grid line.
</details>

<details>
<summary><b>Does this replace Revit or AutoCAD?</b></summary>
<br>
No, it complements them. debim handles the early-stage upstream workload: rapid feasibility, parametric sizing, AI generation, instant QTO/costing, and automated building law validation. Once validated, run <code>debim compile</code> to export standard IFC4 and load it directly into BlenderBIM, FreeCAD, or Revit for 2D drafting and detail annotations.
</details>

---

## 📚 Citation

If you use **deBIM** or reference our 407-model IFC benchmark in your research, please cite the official Kaggle Writeup ([DOI: 10.34740/kaggle/w/130833](https://doi.org/10.34740/kaggle/w/130833)):

```bibtex
@article{prida_takon_2026,
    title={deBIM v2.1: 1,000x Faster Rust OpenBIM Engine (98.7\% IFC Benchmark)},
    url={https://www.kaggle.com/w/130833},
    DOI={10.34740/KAGGLE/W/130833},
    journal={Kaggle},
    publisher={Kaggle},
    author={Prida Takon},
    year={2026}
}
```

---

## 📄 License & Attribution

- **Software Code:** Licensed under the [MIT License](LICENSE) — Copyright (c) 2026 Prida Takon.
- **Research & Technical Reports:** Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
- **Benchmark Datasets & Sample Models:** Test fixtures in `tests/fixtures/` originate from [buildingSMART International](https://github.com/buildingSMART) and the Open IFC Model Repository under CC BY 4.0 / CC-BY-3.0.
