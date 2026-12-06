# deBIM v2.1.0 Roadmap — Rust Fast IFC Importer (`debim import`)

> **Goal:** Eliminate the last major performance bottleneck in deBIM (`IFC → .debim YAML` import on large/MEP/high-poly IFC models) by introducing a **Hybrid Rust-First Fast-Path Importer** inside `debim-core`, backed by `rayon` multi-threading and targeted `ifcopenshell` fallback for complex CSG/NURBS geometry.

---

## 1. Problem Statement (Evidence from Kaggle Stress Test v13 — `debim==2.0.1`)

In `v2.0.1`, the write/analysis side (`validate`, `qto`, `boq`, `diff`, `compile`, `view`) already runs in Rust at **2–4 ms**. However, `debim import` (`IFC → YAML`) still runs in single-threaded Python + `ifcopenshell.geom` (OpenCASCADE B-Rep tessellation).

| Metric (v13 — `debim==2.0.1`) | Current | Target (`v2.1.0`) |
|---|---:|---:|
| **In-Scope Completion Rate (235 models)** | 91.1% (214/235) | **≥ 98.0% (230+/235)** |
| **Standard Tier TIMEOUT (60s limit)** | 13 models | **≤ 2 models** |
| **Large-Scale Tier TIMEOUT (600s limit)** | 7 models | **0 models** |
| **Large IFC Import Latency (50–150 MB)** | 60s – >600s | **1s – 15s (10x–100x faster)** |
| **Standalone `debim.exe import` (Zero-Python)** | Fallback to Python | **Native Rust Zero-Python** |

### Why OpenCASCADE Times Out on the 20 Remaining Models
1. **Single-threaded B-Rep tessellation:** `ifcopenshell.geom.create_shape()` runs one element at a time on 1 CPU core.
2. **Unnecessary 3D mesh generation:** `debim` only needs parametric profiles, world placements, and bounding boxes — NOT million-triangle CAD meshes.
3. **High-poly hardware & MEP models** (e.g., `Yangsan Pr-HARDWARE.ifc`, `Hospital_Plumbing`, `Med_Dent_Clinic_Combined`, `Duplex_MEP`, `DigitalHub_HZG/SAN`) spend >95% of runtime tessellating `IfcFacetedBrep`, `IfcTriangulatedFaceSet`, and `IfcSweptDiskSolid` that can be measured directly from STEP coordinates in microseconds.

---

## 2. Target Architecture: Hybrid Rust-First Fast-Path

```mermaid
flowchart LR
    IFC["Input .ifc (ISO-10303-21)"] --> Parser["1. Rust STEP Parser<br/>(Zero-copy + O(1) Graph)"]
    Parser --> FastPath["2. Rust Parallel Extractor (rayon)<br/>Placement 4x4 + Direct Geometry<br/>(~90-95% of all elements)"]
    FastPath --> Emitter["3. .debim YAML Emitter<br/>(ProjectManifest)"]
    FastPath -- "Complex CSG / NURBS<br/>(~5-10% GlobalIds)" --> Fallback["4. Optional Python Fallback<br/>ifcopenshell.geom.iterator<br/>(multi-threaded, targeted IDs only)"]
    Fallback --> Emitter
    Emitter --> Out["project.debim / .yaml"]
```

### Coverage Split
| IFC Geometry Representation | Handled By | Strategy |
|---|---|---|
| `IfcExtrudedAreaSolid` (`Rectangle`, `Circle`, `IShape`, `ArbitraryClosedProfile`, `WithVoids`) | **Rust (`debim-core`)** | Direct profile + `Depth` + `ExtrudedDirection` |
| `IfcFacetedBrep`, `IfcTriangulatedFaceSet`, `IfcPolygonalFaceSet`, `IfcFaceBasedSurfaceModel` | **Rust (`debim-core`)** | Direct vertex scan (`IfcCartesianPoint`) → local AABB |
| `IfcSweptDiskSolid`, `IfcPolyline`, `IfcIndexedPolyCurve` | **Rust (`debim-core`)** | Centerline start/end + radius |
| `IfcMappedItem` (`IfcRepresentationMap`) | **Rust (`debim-core`)** | O(1) cached source geometry + `CartesianTransformationOperator3D` |
| `IfcBoundingBox` | **Rust (`debim-core`)** | Direct corner + `XDim`/`YDim`/`ZDim` |
| `IfcBooleanClippingResult` / `IfcBooleanResult` | **Rust Fast-Path → Python Fallback** | Extract `FirstOperand` base solid or emit ID to `fallback_global_ids` |
| `IfcAdvancedBrep` (NURBS / B-Spline) | **Python Fallback** | Targeted multi-threaded `ifcopenshell.geom.iterator` |

---

## 3. Phased Implementation Plan

### Phase 1: Zero-Copy STEP Parser & O(1) Relationship Graph (`debim-core/src/ifc_import/`)
- [x] **`step_parser.rs`:** Fast ISO-10303-21 tokenizer & entity arena (`Vec<StepEntity>` indexed by `#id`, supporting `IFC2X3`, `IFC4`, `IFC4X3`).
  - Graceful pre-flight validation: reject Git LFS pointers (<512B), missing `ISO-10303-21;` header, and legacy schemas (`IFC20_LONGFORM`, `IFC2X_FINAL`, `IFC2X2_FINAL`).
  - Parse `IfcSIUnit` / `IfcConversionBasedUnit` to determine exact length scale (`mm → m`, `ft → m`, `m → m`).
- [x] **`graph.rs`:** Single-pass O(1) index builder:
  - Spatial tree: `IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey` + `IfcRelContainedInSpatialStructure` + `IfcRelAggregates`
  - Openings: `IfcRelVoidsElement` & `IfcRelFillsElement` (preserving P4 rule: only nest under actual `IfcWall`/`IfcRoof`, never swallow `IfcCurtainWall` hosted doors/windows)
  - MEP & Metadata: `IfcRelConnectsPortToElement`, `IfcRelDefinesByProperties` (`Pset_*`), `IfcRelDefinesByType`, `IfcRelAssociatesMaterial`
- [x] **Unit Tests:** Parse real IFC2X3/IFC4 fixtures, verify `< 300 ms` on 50 MB+ files.

### Phase 2: Placement Resolver & Parallel Direct Geometry (`placement.rs`, `geometry.rs`)
- [x] **`placement.rs`:** Memoized 4×4 affine matrix chain resolver for `IfcLocalPlacement` (`Axis`, `RefDirection`, `Location`) → world `(x, y, z)` + Euler `(rx, ry, rz)` / `yaw`.
- [x] **`geometry.rs`:** Parallel (`rayon`) direct extractors:
  - `IfcExtrudedAreaSolid` (with profile offset + extrusion direction rotation)
  - `IfcFacetedBrep` / `IfcTriangulatedFaceSet` / `IfcPolygonalFaceSet` / `IfcShellBasedSurfaceModel` (direct vertex min/max AABB)
  - `IfcSweptDiskSolid` & `IfcPolyline` (MEP pipes/ducts + wall axis `Axis` representation)
  - `IfcMappedItem` cache (`DashMap` / precomputed `HashMap<EntityId, LocalBBox>`)
  - `IfcBoundingBox`
  - `IfcBooleanResult` fast-path vs `needs_fallback` flag
- [x] **Unit Tests:** Geometry parity checks against `ifcopenshell.geom` on Walls, Columns, Beams, Slabs, Roofs, Doors, Windows, MEP Pipes, and Mapped Furniture.

### Phase 3: `.debim` YAML Emitter & PyO3 Binding (`emitter.rs`, `debim-py`)
- [x] **`emitter.rs`:** Convert extracted Rust entities into `debim` `ProjectManifest` YAML (100% compatible with existing `src/debim/schema.py` and `debim-core/src/ast.rs`).
  - Return `ImportResult { yaml: String, fallback_global_ids: Vec<String>, stats: ImportStats }`.
  - Support `ImportOptions { fallback_complex_csg: bool, include_spaces: bool, include_mep: bool }`.
- [x] **`debim-py/src/lib.rs`:** Expose `import_ifc_fast(ifc_path: &str, strict_geometry: bool = False) -> String` (JSON result with `yaml`, `fallback_global_ids`, `stats`).

### Phase 4: Hybrid Python Integration & Zero-Python Rust CLI
- [x] **`src/debim/importer.py`:**
  - Call `debim._core.import_ifc_fast()` as the default fast path (`engine="auto"` / `"rust"` / `"python"`).
  - If `fallback_global_ids` is non-empty, run **multi-threaded** `ifcopenshell.geom.iterator(settings, ifc_file, num_threads=os.cpu_count(), include=fallback_entities)` **only** for those specific IDs and patch their geometry into the manifest.
  - Keep `engine="python"` available for regression comparison & debugging.
- [x] **`debim-cli/src/main.rs`:**
  - Upgrade `debim import <file.ifc> -o <out.debim>` to run **natively in Rust (Zero-Python)** by default.
  - Add `--engine rust|hybrid|python` flag so WinGet/standalone binary users get instant IFC import without Python installed.

### Phase 5: Verification, Visual Regression & Kaggle v2.1 Benchmark
- [x] Run full test suite (`pytest` 980+ tests + `cargo test`) with zero regressions.
- [x] Add dedicated parity test suite (`tests/test_rust_importer_parity.py`) comparing Rust vs Python importer on diverse IFC2X3/IFC4 models (retention %, element counts, world coordinates, BBox tolerances).
- [ ] Release **`v2.1.0`** to PyPI + GitHub Releases + WinGet.
- [ ] Re-run Kaggle **Stress Test** (`pridatakon/debim-ifc-stress-test`) & **3D Visual Regression** (`pridatakon/debim-3d-visual-regression`) to verify:
  - All 7 previously 600s-timed-out mega-models complete.
  - In-Scope Completion Rate reaches **98%+**.
  - Mean 3D IoU & Visual Match remain equal or higher than Python importer.

---

## 4. Risk & Scope Guardrails

1. **No Full B-Rep Kernel in Rust:** Do NOT re-implement NURBS/CSG booleans from scratch. Keep `debim-core` lean (< 3,000 LOC for `ifc_import/`), zero C++ dependencies, fast compile times.
2. **Schema Parity First:** Rust-emitted YAML must pass `debim validate` and `src/debim/schema.py` (`ProjectManifest`) without schema drift.
3. **Incremental Rollout:** Phase 1 → Phase 2 → Phase 3 can be tested and benchmarked independently on local IFC fixtures before switching the default in `importer.py` (Phase 4).
