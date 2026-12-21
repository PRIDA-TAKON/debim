# Roadmap v2.3.0 — Production DXF & Vendor Package Ecosystem

> **Language:** English | [ภาษาไทย](ROADMAP_V2.3.0_ECOSYSTEM_DXF.th.md)  
> **Status:** Planned  
> **Base version:** `v2.2.9` ([pyproject.toml](../pyproject.toml), [Cargo.toml](../debim-rs/Cargo.toml))  
> **Target version:** `v2.3.0` (Minor release — **100% Backward Compatible** with existing `.debim` schemas)

---

## Why `v2.3.0` (Not `v3.0.0`)

- No breaking changes to `ProjectManifest`.
- All new capabilities are **additive only** (optional keys/fields such as `packages:`, `dxf_block`, and `debim.lock`).
- Existing `v2.2.x` projects continue to pass `validate`, `compile`, `view`, and `qto` unchanged.

---

## Design Principles (Scope Discipline)

`debim` focuses on being an accurate, neutral **Core Compiler** (following the Unix philosophy), rather than maintaining opinionated document templates that vary across every organization:

| Component | Role in `debim v2.3.0` |
|---|---|
| **IFC4 Compiler** | Production-grade (existing standard) |
| **3D HTML Viewer** | Production-grade (supports `.glb` / `.gltf` assets from packages) |
| **2D DXF Compiler** | **Upgrade to production-grade** on par with IFC and 3D HTML |
| **QTO / BOQ** | Export deterministic **QTO JSON / CSV** — users build their own BOQ scripts/spreadsheets |
| **Specifications** | Export **raw text / Markdown / JSON** for items actually used — users format their own spec books |

---

## Phases

### Phase 1: Production 2D DXF Compiler
Upgrade the DXF compiler (`src/debim/draw/dxf.py` and `debim-rs`) for real-world construction drawings:
- [ ] Add optional **`dxf_block`** field on `ComponentDefinition` / `Element` to place manufacturer 2D CAD blocks from external `.dxf` files at exact coordinates and rotation angles (vendor blocks intended to sit over hatched walls/floors should include a bottom-order `WIPEOUT` mask with hidden border `WIPEOUTFRAME = 0`).
- [ ] Standardize layers, lineweights, scale (`mm` / `m`), dimensions, and Unicode/Thai text rendering across AutoCAD, ZWCAD, and LibreCAD.
- [ ] Add automated parity tests verifying 3D geometry (IFC / Viewer) matches 2D plan projections (DXF).

### Phase 2: Vendor Package Contract (Git-Native)
Define the minimal, stable contract for manufacturer product packages (**1 repository = 1 product series with multiple models**), hostable on any free public Git repository:
- [ ] Define **`package.yaml`** (organization, series name, version, and model mapping between `components.debim`, `.glb`, `dxf_block`, `spec.yaml`, and `prices.yaml`).
- [ ] Add optional top-level **`packages:`** key to `ProjectManifest` (building on `SpecRegistryClient` in `src/debim/spec/registry.py`) so the resolver expands package data in memory prior to compilation.
- [ ] Support **`debim.lock`** (pinned version + content hash) for deterministic rebuilds when vendors publish annual price updates.

```yaml
# Example consumer usage (architect / engineer)
packages:
  - "ac-corp/split-type:2026.1"

elements:
  - class: ComponentInstance
    component: "ac-corp/split-type/MSY-18000"
    tag: "AC-LIVING"
    placement: { grid: ["2", "B"], storey: "FL1" }
```

### Phase 3: Clean Raw Data Exports (QTO & Spec)
- [ ] Ensure `debim qto` exports JSON/CSV including `package`, `component`, `model`/`sku`, and `unit_price_ref` so downstream BOQ workflows remain completely flexible.
- [ ] Provide/refine deduplicated **raw text / Markdown / JSON** spec export containing only materials and products actually instantiated in the model.

### Phase 4: `debim-vendor-template` (GitHub Template Repo)
Publish a standalone GitHub Template Repository so manufacturers can click **"Use this template"** and let an AI agent convert existing catalogs/price sheets into a validated package:
```text
debim-vendor-template/
├── AGENTS.md                   # Step-by-step instructions for AI agents (units, tags, validate loop)
├── README.md                   # 1-page quickstart + sample prompts for engineers
├── package.yaml                # Company metadata, product series, semantic version
├── components.debim            # 2–3 working sample models that pass validation
├── spec.yaml                   # Sample engineering specifications
├── prices.yaml                 # Sample annual unit prices
├── models/sample.glb           # Lightweight sample 3D asset
├── dxf/sample_blocks.dxf       # Sample 2D CAD block
└── .github/workflows/
    └── validate.yml            # Free CI: schema validation + asset size checks on push
```

---

## Non-Goals for `v2.3.0`

- No opinionated Word/PDF specification book layout engine.
- No rigid corporate Excel BOQ templates baked into the core compiler.
- No mandatory centralized hosting — packages live directly in standard Git repositories.

---

## Definition of Done

1. A sample project referencing `packages:` and `ComponentInstance` compiles cleanly into **IFC4**, **3D HTML (`.glb`)**, and **2D DXF (`dxf_block`)**.
2. `debim qto` and raw spec export produce clean, deterministic data ready for external BOQ and spec-book tooling.
3. `debim-vendor-template` is live with `AGENTS.md` and a passing GitHub Actions CI workflow.
4. All existing tests and examples in `tests/` and `examples/` continue to pass without modification.
