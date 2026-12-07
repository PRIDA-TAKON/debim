# `debim-core`

Pure Rust declarative BIM (Building-as-Code) library crate powering `debim`, `debim-py`, and `debim-wasm`.

## Modular Cargo Features

All features are enabled by default. Cherry-pick only the capabilities you need:

```toml
[dependencies]
debim-core = { version = "2.1", default-features = false, features = ["qto", "step-writer"] }
```

| Feature | Description |
|---|---|
| `native` | File-system loaders (`load_manifest`, `import_ifc_file`, `walkdir` includes) |
| `parallel` | Multi-threaded Rayon geometry extraction inside `ifc-import` |
| `ifc-import` | Fast-path IFC STEP parser, O(1) graph, direct geometry & `.debim` emitter |
| `step-writer` | Deterministic native IFC4 STEP compiler (`compile_to_native_ifc4`) |
| `qto` | Quantitative Take-Off, BOQ (`cost`), CSV export, and JSON IR (`ir`) |
| `compliance` | Rule-based building code & clash auditor |
| `diff` | Semantic manifest, QTO, and BOQ diffing (enables `qto`) |
| `calc` | Structural & electrical engineering calculations over IR (enables `qto`) |
| `spec` | Specification book Markdown compiler (enables `qto`) |

## Quick Example

```rust
use debim_core::{resolve_manifest, validate_yaml_str, ProjectManifest};

let yaml = r#"
project: { id: P-1, name: Demo }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.5 }]
grids:
  axes_x: { A: 0.0, B: 6.0 }
  axes_y: { "1": 0.0, "2": 4.0 }
elements:
  - class: IfcColumn
    tag: C1
    profile: { shape: BOX, width: 0.4, depth: 0.4 }
    placement: { grid: ["A", "1"], base_storey: L1 }
"#;

let report = validate_yaml_str(yaml, false);
assert!(report.valid);

let manifest: ProjectManifest = serde_yaml::from_str(yaml).unwrap();
let resolved = resolve_manifest(&manifest);
assert_eq!(resolved.columns.len(), 1);
```
