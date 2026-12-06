# From Pure Python (v1.4) to a 1,000x Rust Micro-Core & 98.7% IFC Completion (v2.1.1): Benchmarking Declarative Building-as-Code Across 407 Real-World BIM Models

> **Suggested Kaggle Writeup Subtitle:** How migrating deBIM from Pure Python (`v1.4`) to a Dual-Surface Rust Micro-Core (`v2.0`) and Parallel Rust Fast IFC Importer (`v2.1.1`) achieved 1,051x faster validation, 98.7% completion across 235 real-world IFC models (0 standard timeouts), 92.90% median 3D visual match, and 640.3M LLM tokens saved.
>
> **Suggested Tags:** `rust`, `bim`, `ifc`, `llm`, `ai-agents`, `architecture`, `benchmark`, `open-source`, `pyo3`

---

## Links & Reproducible Artifacts
- **GitHub Repository:** [PRIDA-TAKON/debim](https://github.com/PRIDA-TAKON/debim) (`v2.1.1`)
- **PyPI Hybrid Wheel (`pip install debim==2.1.1`):** [pypi.org/project/debim](https://pypi.org/project/debim/)
- **Kaggle Stress Test Notebook (v16 — 407 Models):** [pridatakon/debim-ifc-stress-test](https://www.kaggle.com/code/pridatakon/debim-ifc-stress-test)
- **Kaggle 3D Visual Regression Notebook (v5 — 255 Models / 19,643 Elements):** [pridatakon/debim-3d-visual-regression](https://www.kaggle.com/code/pridatakon/debim-3d-visual-regression)
- **Public 407-Model IFC Corpus Dataset:** [pridatakon/debim-5000-ifc-benchmark](https://www.kaggle.com/datasets/pridatakon/debim-5000-ifc-benchmark)

---

## 1. Why We Made the Leap from `v1.4` to `v2.0` → `v2.1.1`

In **deBIM v1.4**, we proved that **Declarative Building-as-Code (`.debim` YAML)** can compress bloated ISO-10303-21 IFC files by ~85–90% while preserving semantic and geometric fidelity for Large Language Models (LLMs) and AI coding agents.

However, benchmarking `v1.4` at scale on Kaggle exposed **three hard production bottlenecks** inherent to a Pure Python + `ifcopenshell` stack:
1. **Slow Agent Feedback Loops (~2 seconds per CLI call):** Validating or running QTO on a `.debim` model in Python took **~1,956 ms** — too slow for autonomous AI agents iterating in tight compile-validate-fix loops.
2. **Single-Threaded OpenCASCADE Bottleneck on Large IFC Imports:** Importing heavy MEP hospitals, towers, and high-poly hardware models via `ifcopenshell.geom.create_shape()` ran single-threaded on 1 CPU core, causing **25%+ of valid models to time out** under `v1.4` (only 175/235 valid models completed under a 45s budget).
3. **Rigid Standards & Distribution Friction:** Pricing tables, waste formulas, and compliance rules were hardcoded in Python, and users needed a full Python environment just to validate or compile a building.

Between `v1.4` and `v2.1.1`, we re-architected deBIM around a **zero-dependency Rust Micro-Core (`debim-core`)** — shipped inside prebuilt PyPI Hybrid Wheels (Windows, Linux x64/arm64, macOS arm64/x64) powering both a static CLI binary and an in-memory PyO3 (`abi3-py311`) Python SDK.

---

## 2. Executive Comparison: `v1.4` (Pure Python) vs `v2.0.0` → `v2.1.1` (Rust Core + Rust Fast Importer)

Every release below was evaluated on the exact same **407-file real-world IFC corpus** on Kaggle Cloud (Linux, Python 3.12, 4 vCPUs) using a **PRISMA-stratified methodology** (transparently excluding 132 Git LFS 129-byte pointer stubs + 40 legacy pre-IFC2X3 schemas with 100% graceful rejection, leaving **235 valid IFC2X3 / IFC4 / IFC4X3 models**).

| Metric | **`v1.4` (Pure Python)** | `v2.0.0` (Rust Core) | `v2.0.1` (P1–P4 Fixes) | `v2.1.0` (Rust Importer) | **`v2.1.1` (Direct JSON + Coercion)** | Total Leap (`v1.4 → v2.1.1`) |
|---|---:|---:|---:|---:|---:|---|
| **CLI `validate` Latency** | ~1,955.8 ms | **1.86 ms** | 1.99 ms | 1.99 ms | **1.86–2.37 ms** | **~1,000x faster** |
| **CLI `qto` Latency** | ~1,975.5 ms | **2.07 ms** | 2.05 ms | 2.05 ms | **2.05–2.19 ms** | **~950x faster** |
| **Native IFC4 Compile** | Python `ifcopenshell` | **3.94 ms** | 3.83 ms | 3.83 ms | **3.83–4.27 ms** | **Zero-Python STEP** |
| **In-Scope Completion (235 valid)** | 74.5% (175/235) | 87.2% (205/235) | 91.1% (214/235) | 94.5% (222/235) | **98.7% (232/235)** | **+24.2% (+57 models)** |
| **Standard Tier TIMEOUT (<20 MB)** | >40 | 22 | 13 | 4 | **0 (100% cleared!)** | **Eliminated** |
| **Large-Scale TIMEOUT ($\ge$20 MB)** | — | 7 (600s) | 7 (600s) | 3 (600s) | **2 (1800s)** | **5/7 mega-models unlocked** |
| **Median Element Retention** | 100.0% | 100.0% | 100.0% | 100.0% | **100.0%** | Preserved at scale |
| **Total LLM Tokens Saved** | 47.1M | 393.1M | 465.7M | 574.9M | **640.3M tokens** | **+13.6x more tokens saved** |
| **3D Visual Match (Median)** | 85.50% | 91.85% | **92.90%** | — | **92.90%** *(v5)* | **+7.40% fidelity** |
| **3D Visual Fatal Errors** | — | 3 | **0** | — | **0** *(v5)* | **100% eliminated** |

---

## 3. Architecture: How `v2.0` + `v2.1.1` Achieved These Gains

### Phase A (`v2.0.0`): Dual-Surface Rust Micro-Core + Zero-Shot AI Diagnostics
- **Single Rust Core (`debim-core`)** drives both the static CLI (`debim`) and an in-memory PyO3 extension (`debim._core`) behind an `ezdxf`-style Python SDK (`debim.new()`, `doc.add_column()`, `doc.compile_ifc()`).
- **Strict Compiler Diagnostics (`--strict`):** Machine-readable JSON errors (`E001`, `E101`–`E113`, `W201`–`W204`) with **Levenshtein `"Did you mean?"`** hints so untrained LLMs self-heal invalid `.debim` manifests in one loop.
- **YAML-Driven Customization:** Decoupled pricing (`prices.yaml`), QTO waste formulas (`formulas.yaml`), building code rules (`rules.yaml`), structural/electrical calcs, spec books, and DXF styling from the core engine.

### Phase B (`v2.0.1`): Fixing Real-World Lab Gaps (P1–P4)
Analyzing `v2.0.0`'s Kaggle failure logs uncovered four surgical wins:
- **P1 (Long Filename Crash):** Truncated + MD5-hashed visual regression PNG names → **3 `FATAL_ERROR`s → 0**.
- **P2 (World Transform Alignment):** Fixed missing world yaw/translation for beams, columns, and hosted openings in the 3D verifier.
- **P3 (O(1) MEP Port & MappedItem Cache):** Eliminated $O(N^2)$ `IfcRelConnectsPortToElement` scans and cached shared `IfcMappedItem` bounding boxes → `WestRiverSide Hospital FireAlarm` dropped from **60s TIMEOUT → 9.0s SUCCESS (100% retention)**.
- **P4 (CurtainWall Opening Retention):** Prevented doors/windows hosted in `IfcCurtainWall` from being swallowed → `20191126AZUMA9.ifc` jumped from **84.9% → 100.0% retention**.

### Phase C (`v2.1.0` → `v2.1.1`): Hybrid Rust Fast IFC Importer
Instead of running single-threaded OpenCASCADE B-Rep tessellation on every element, `debim-core::ifc_import` introduces a **Hybrid Rust-First Fast-Path**:
1. **Zero-Copy ISO-10303-21 STEP Parser & O(1) Graph Indexer:** Parses 100 MB IFC files in `< 0.3s`, builds O(1) spatial/voids/fills/ports/psets/material maps, and gracefully rejects LFS stubs & legacy schemas.
2. **Parallel (`rayon`) Direct Geometry Extraction (~90–95% of real-world elements):** Directly extracts dimensions & local AABBs from `IfcExtrudedAreaSolid`, `IfcFacetedBrep`, `IfcTriangulatedFaceSet`, `IfcPolygonalFaceSet`, `IfcSweptDiskSolid`, `IfcPolyline`, `IfcMappedItem`, and `IfcBoundingBox` **without touching OpenCASCADE**.
3. **Targeted Multi-Threaded Fallback (~5–10%):** Only complex CSG Booleans and NURBS `IfcAdvancedBrep` GlobalIds are routed to multi-threaded `ifcopenshell.geom.iterator(num_threads=cpu_count)`.
4. **Direct JSON Manifest (`v2.1.1`):** Eliminated redundant Rust-YAML → Python `yaml.safe_load()` round-trips and added numeric-string coercion (fixing 5 models whose project names or material IDs were pure digits like `"201801"` or `"50"`).

---

## 4. Real-World Mega-Model Breakthroughs (`v2.1.1` Stress Test v16)

| Mega-Model (`VALID_LARGE_SCALE`) | `v2.0.1` (Python) | **`v2.1.1` (Rust Importer)** | Physical Elements | Retention |
|---|---|---|---:|---:|
| `20181220Holter_Tower_10.ifc` | `TIMEOUT (600s)` | **`SUCCESS` (944.8s)** | **60,499 / 60,550** | **99.92%** |
| `WestRiverSide Hospital Architecture` | `TIMEOUT (600s)` | **`SUCCESS` (195.0s)** | **14,641 / 14,641** | **100.00%** |
| `WestRiverSide Hospital Plumbing` | `TIMEOUT (600s)` | **`SUCCESS` (103.8s)** | **9,121 / 9,121** | **100.00%** |
| `161210Med_Dent_Clinic_Combined.ifc` | `TIMEOUT (600s)` | **`SUCCESS` (79.2s)** | **6,881 / 6,881** | **100.00%** |
| `20210219Architecture.ifc` | `TIMEOUT (600s)` | **`SUCCESS` (239.2s)** | **15,184 / 15,236** | **99.66%** |
| `20191126AZUMA9.ifc` | `195.26s` | **`3.11s` (62.8x faster!)** | **119 / 119** | **100.00%** |

Out of all **235 valid real-world IFC models**, only **3 files** remain incomplete:
- 2 extreme high-poly/complex models exceeding 1,800s (`2019030617043 - APHS 5-3-19.ifc`, `20200518Yangsan Pr-HARDWARE.ifc`)
- 1 malformed source STEP file (`0912106-01window_brep_ac_1.ifc`: syntax error in original IFC)

---

## 5. Reproduce in 30 Seconds

```bash
# Install prebuilt Hybrid Wheel (Python + Rust CLI + PyO3 _core + Rust Fast IFC Importer)
pip install debim==2.1.1

# 1. Import any real-world IFC into compact .debim YAML (Zero-Python Rust Fast-Path)
debim import hospital.ifc -o hospital.debim

# 2. Validate with strict AI-actionable diagnostics (~2 ms)
debim validate -m hospital.debim --strict --format json

# 3. Compute QTO & compile zero-defect IFC4 STEP (~4 ms) + 3D HTML viewer (~1.4 ms)
debim qto -m hospital.debim -f csv
debim compile -m hospital.debim -o recompiled.ifc
debim view -m hospital.debim -o viewer.html
```

Or using the `ezdxf`-style Python SDK backed by in-memory Rust (`debim._core`):
```python
import debim

doc = debim.import_ifc("hospital.ifc")   # Rust Fast-Path + targeted multi-thread fallback
print(doc.qto())                         # In-memory Rust QTO
doc.compile_ifc("recompiled.ifc")        # Zero-defect IFC4 STEP
```

---

*Feedback, issues, and benchmark reproductions are welcome on [GitHub (PRIDA-TAKON/debim)](https://github.com/PRIDA-TAKON/debim)!*
