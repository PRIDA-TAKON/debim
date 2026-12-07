# deBIM Python SDK Developer Guide

The `debim` Python SDK provides an ergonomic, `ezdxf`-style API backed in-memory by the native Rust PyO3 extension (`debim._core`), with full PEP 561 static typing support (`py.typed` and `_core.pyi`).

## Installation

```bash
pip install debim
```

## Standalone Feature Recipes

### 1. IFC → Structured JSON/YAML Extraction (`debim.import_ifc`)
```python
import debim

doc = debim.import_ifc("building.ifc")
print("Project:", doc.name)
print("Elements:", len(doc.elements))
doc.saveas("building.debim")
```

### 2. Headless Validation & AI Self-Healing Diagnostics (`doc.validate()`)
```python
import debim

doc = debim.new("AI Tower")
doc.add_storey("L1", elevation=0.0, height=3.5)
doc.set_grids(axes_x={"A": 0.0, "B": 6.0}, axes_y={"1": 0.0, "2": 4.0})
doc.add_column("C1", grid=("A", "1"), storey="L1", profile=(0.4, 0.4))

report = doc.validate(strict=False)
if not report["valid"]:
    for diag in report["diagnostics"]:
        print(f"[{diag['code']}] {diag['field']}: {diag['message']} (Hint: {diag['hint']})")
```

### 3. Raw QTO & BOQ Computation (`doc.qto()`, `doc.boq()`)
```python
import debim

doc = debim.readfile("project.debim")
qto = doc.qto()
print("Concrete (m3):", qto["total_concrete_m3"])

boq = doc.boq(prices="prices.yaml", factor_f=1.25)
print("Grand Total:", boq["grand_total"], boq["currency"])
```

### 4. Zero-Defect IFC4 STEP Compilation (`doc.compile_ifc()`)
```python
import debim

doc = debim.readfile("project.debim")
ifc_text = doc.compile_ifc(strict=True)
with open("model.ifc", "w", encoding="utf-8") as f:
    f.write(ifc_text)
```

### 5. Direct In-Memory Rust Core Calls (`debim._core`)
```python
import json
from debim import _core

print("Rust core version:", _core.core_version())
qto = json.loads(_core.qto_yaml(open("project.debim", encoding="utf-8").read()))
```

## Public API Stability & SemVer Policy

`debim` follows **Semantic Versioning (`MAJOR.MINOR.PATCH`)**:

- **Public Stable API** (protected by SemVer):
  - Top-level exports in `debim.__all__`: `Document`, `new`, `readfile`, `import_ifc`, `bundle_manifest`, `split_manifest`, `parse_debim`, `load_debim_file`, `resolve_default_manifest_path`, `__version__`.
  - Native PyO3 functions typed in `debim._core.pyi`.
  - Versioned JSON contracts under `spec/json/` (`schema_version`).
- **Internal / Private Modules**:
  - Any symbol prefixed with `_` (except the typed `debim._core` extension module) and internal submodules not re-exported in `debim.__all__` may change between minor releases without notice.
- **Deprecation Window**:
  - Public API deprecations emit `DeprecationWarning` for at least one minor release before removal in the next major release.
