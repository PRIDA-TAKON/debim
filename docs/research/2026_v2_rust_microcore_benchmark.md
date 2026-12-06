# deBIM v2.0.0: A Sub-Millisecond Rust Micro-Core & PRISMA-Stratified OpenBIM Benchmark Across 407 Real-World IFC Models

**Author:** Prida Takon  
**Release Evaluated:** `debim==2.0.0` (PyPI Hybrid Wheel: Static Rust CLI + PyO3 `abi3-py311` Native Core)  
**Date:** December 2026  
**License:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)  
**Reproducible Artifacts:**
- **GitHub Repository & Release:** [PRIDA-TAKON/debim v2.0.0](https://github.com/PRIDA-TAKON/debim/releases/tag/v2.0.0)
- **PyPI Package:** [`pip install debim==2.0.0`](https://pypi.org/project/debim/2.0.0/)
- **Kaggle Stress Test Notebook (v12):** [pridatakon/debim-ifc-stress-test](https://www.kaggle.com/code/pridatakon/debim-ifc-stress-test)
- **Kaggle 3D Visual Regression Notebook (v4):** [pridatakon/debim-3d-visual-regression](https://www.kaggle.com/code/pridatakon/debim-3d-visual-regression)

---

## Abstract

Imperative OpenBIM files (ISO-10303-21 IFC STEP) routinely span tens to hundreds of megabytes, creating severe token-budget bottlenecks for Large Language Models (LLMs) and slow feedback loops for autonomous AI coding agents. In **deBIM v2.0.0**, we introduce a zero-dependency **Rust Micro-Core (`debim-core`)** distributed as both a static CLI binary and an in-memory PyO3 (`abi3-py311`) Python extension backing an `ezdxf`-style parametric SDK.

We validate v2.0.0 on Kaggle Cloud (Linux, Python 3.12, 4 vCPUs) using a **PRISMA-style stratified evaluation methodology** across **407 raw real-world IFC files** and an exhaustive **255-model / 17,634-element 3D Visual Regression suite**:
1. **1,051x Faster Validation & Sub-4ms Native IFC4 Compilation:** Prebuilt Rust v2.0 validates manifests in **1.86 ms** (vs 1,955.81 ms in Python), computes QTO in **2.07 ms** (**954x faster**), compiles zero-defect radial-grid IFC4 STEP in **3.94 ms** (`0 errors` in `ifcopenshell.validate`), and generates a standalone Three.js `InstancedMesh` 3D HTML viewer in **1.44 ms**.
2. **PRISMA-Stratified 407-Model Corpus Fidelity:** After transparently classifying and excluding 172 invalid/out-of-scope raw files (132 Git LFS 129-byte stubs + 40 legacy pre-IFC2X3 schemas) with **100% graceful rejection**, deBIM achieved **87.2% completion (205/235)** on valid IFC2X3/IFC4/IFC4X3 models (with 600s adaptive timeout for $\ge 20\text{ MB}$ models), **99.6% Mean Retention (100.0% Median)**, **86.5% Mean Compression**, and **393,174,671 LLM tokens saved**.
3. **90.0% 3D Visual Element Pass Rate:** Across **17,634 physical 3D elements** in 255 models (2,976 visual diff inspection panels), v2.0.0 achieved **90.22% Mean Visual Match (91.85% Median)**.

---

## 1. Architecture Evolution: From Python Prototype (v1.x) to Dual-Surface Rust Micro-Core (v2.0.0)

```mermaid
flowchart TD
    Core["debim-core (Pure Rust)<br/>AST · Cartesian/Radial Grids · repeat_storeys/components<br/>Strict Diagnostics (E001–E113, W201–W204) · QTO/BOQ · Diff · Calc · Spec · IFC4 STEP"]
    Core --> CLI["Static Rust CLI (debim)<br/>1.86ms validate · 3.94ms IFC4 · 1.44ms 3D HTML"]
    Core --> PyO3["PyO3 Native Extension (debim._core, abi3-py311)<br/>Zero-Copy In-Memory Calls for Python 3.11–3.13+"]
    PyO3 --> SDK["ezdxf-style Python SDK<br/>debim.new() · readfile() · import_ifc() · Document"]
    CLI --> YAML["7 User-Customizable YAML Templates<br/>prices · formulas · rules · calc_structural · calc_electrical · spec_map · dxf_style"]
```

### Strict Compiler Diagnostics for Zero-Shot AI Self-Healing
To eliminate silent failures when untrained AI agents author `.debim` files, v2.0.0 enforces strict semantic checks (`--strict` mode promotes warnings to errors) and emits machine-readable JSON diagnostics with **Levenshtein `"Did you mean ...?"` suggestions**:
- **Syntax & Schema:** `E001_YAML_SYNTAX` (exact `line`/`column`), `E111_DUPLICATE_STOREY_ID`, `E112_INVALID_STOREY_HEIGHT`, `E113_UNKNOWN_ELEMENT_CLASS`
- **Spatial & Geometry:** `E101_UNKNOWN_GRID_AXIS`, `E102_UNKNOWN_STOREY`, `E103_NEGATIVE_RADIUS`, `E104_ZERO_LENGTH_ELEMENT`, `E105_INVALID_BOUNDARY`, `E106_MISSING_PLACEMENT`, `E107_UNKNOWN_COMPONENT`, `E108_INVALID_DIMENSION`, `E109_UNKNOWN_HOST_WALL`, `E110_OPENING_EXCEEDS_WALL`
- **Strict Quality Warnings (`--strict`):** `W201_DUPLICATE_TAG`, `W202_UNKNOWN_MATERIAL`, `W203_CW_POLYGON_WINDING` (enforces CCW vertices), `W204_UNREFERENCED_STOREY`

---

## 2. PRISMA Dataset Filtering Funnel (407-Model Corpus)

To ensure transparent, reproducible academic evaluation without cherry-picking, every discovered file is cataloged in `dataset_manifest.csv` before execution:

```mermaid
flowchart TD
    Raw["Raw Discovered Corpus: 407 IFC Files"] --> Screen{"Header & Schema Pre-Screen"}
    Screen -->|"132 files (129B LFS stubs)"| Ex1["EXCLUDED_LFS_POINTER<br/>100% Graceful Rejection"]
    Screen -->|"40 files (IFC20/IFC2X/IFC2X2)"| Ex2["EXCLUDED_LEGACY_SCHEMA<br/>100% Graceful Rejection"]
    Screen -->|"235 Valid IFC2X3 / IFC4 / IFC4X3"| Valid["Valid In-Scope Benchmark Set: 235 Models<br/>(199 Standard <20MB · 36 Large-Scale ≥20MB)"]
    Valid -->|"Adaptive Timeout: 60s / 600s"| Done["Completed: 205 / 235 (87.2%)<br/>99.6% Mean / 100.0% Median Retention<br/>393,174,671 LLM Tokens Saved"]
    Valid -->|"29 Mega-Models (>70MB)"| TO["TIMEOUT (60s: 16 · 600s: 13)"]
    Valid -->|"1 Malformed STEP File"| Err["ERROR: Source Syntax Error (1)"]
```

| Dataset Tier | Count | Outcome |
|---|---:|---|
| `VALID_STANDARD` (< 20 MB, 60s timeout) | 199 | Executed in isolated 4-worker pool |
| `VALID_LARGE_SCALE` ($\ge$ 20 MB, 600s / 10-min timeout) | 36 | Executed with extended 10-minute budget |
| `EXCLUDED_LFS_POINTER` (129B stub, no SPF header) | 132 | Gracefully rejected (`0` crashes) |
| `EXCLUDED_LEGACY_SCHEMA` (`IFC20`/`IFC2X`/`IFC2X2`) | 40 | Gracefully rejected (`0` crashes) |
| **Total Raw Corpus** | **407** | **100% accounted for in `dataset_manifest.csv`** |

---

## 3. Empirical Results on Kaggle Cloud (Prebuilt PyPI Hybrid Wheel)

### 3.1 Rust Micro-Core v2.0 vs Python CLI Head-to-Head (`hybrid_v2_benchmark.csv`)

| Task | Python CLI (Median) | Rust v2.0 Prebuilt (Median) | Speedup | Exit Code |
|---|---:|---:|---:|---:|
| `validate` (Cartesian Office) | 1,955.81 ms | **1.86 ms** | **1,051x** | `0` |
| `qto` (JSON output) | 1,975.51 ms | **2.07 ms** | **954x** | `0` |
| `radial validate` (42 cols + 6 arc walls) | — | **3.39 ms** | — | `0` |
| `radial compile IFC4` (Native STEP) | — | **3.94 ms** | — | `0` (`0` schema errors) |
| `audit --rules custom_rules.yaml` | — | **3.33 ms** | — | `1` (caught 2.50m < 2.60m rule) |

### 3.2 407-Model Round-Trip Stress Test (v12 — Adaptive 60s/600s Timeout)

| Metric | v1.x Baseline (45s) | **v2.0.0 PRISMA (60s / 600s)** |
|---|---|---|
| **Valid In-Scope Completed** | 175 models | **205 / 235 models (87.2%)** |
| **Average Element Retention** | 99.7% | **99.6%** |
| **Median Element Retention** | 100.0% | **100.0%** |
| **Average File Compression** | 84.9% | **86.5%** |
| **Total LLM Tokens Saved** | 47,126,645 | **393,174,671 tokens (~393M)** |

### 3.3 3D Visual Regression Suite (v4 — 255 Unique Models)

| Metric | Result |
|---|---|
| **Unique Models Evaluated** | 255 models (353.4 min total, 4 vCPUs) |
| **Models with Tested 3D Elements** | 206 models (`PASS`: 95, `PARTIAL`: 111) |
| **Total Physical Elements Verified** | **17,634 elements** |
| **Element Visual Pass Rate** | **90.0% (15,865 / 17,634)** |
| **Mean / Median Visual Match** | **90.22% / 91.85%** |
| **Visual Diff Inspection Panels** | **2,976 panels** |

---

## 4. Reproducing These Results

```bash
# Install prebuilt Hybrid Wheel (Python + Rust CLI + PyO3 _core)
pip install debim==2.0.0

# Verify native Rust core & CLI
python -c "import debim; from debim import _core; from debim.rust_bridge import find_rust_binary; print(debim.__version__, _core.core_version(), find_rust_binary())"

# Run zero-shot project workflow
debim init demo --template radial
debim validate -m demo/project.debim --strict --format json
debim compile  -m demo/project.debim -o demo.ifc --strict
debim view     -m demo/project.debim -o demo_3d.html
```
