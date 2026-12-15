# Issue: Rust Core (`debim-rs`) Parity for Low-Poly 3D Viewer, `gangs`, and Free-Corner Beam Joins

- **Status:** Open
- **Priority:** Medium
- **Reference Commit:** `4fdd84a`
- **Target Crates:** `debim-rs/crates/debim-core`, `debim-rs/crates/debim-cli`

---

## Summary

Python-side `debim` (`src/debim/schema.py`, `resolver.py`, `viewer.py`, `templates/lowpoly_primitives.js`) was updated to support:
1. `gangs` (`1..4`) on `IfcOutlet` and `IfcSwitchingDevice`
2. Shared low-poly procedural primitives (`createMEP`, `createRainGutter`, `createPipeRun`, `createSanitary` kitchen sink/floor drain, `createFurniture` bed/sofa/fridge)
3. Flush 90° free-corner beam joins for cantilevered U-beams and curbs (without modifying QTO/structural spans)

`debim-rs` currently passes `debim validate` / `debim audit` on manifests using these features, and `spatial.rs` already supports `boundary_points` on `IfcCovering`. However, the standalone Zero-Python `debim-cli` binary needs parity updates across the items below.

---

## Scope & Checklist

### 1. AST & IFC4 STEP Export (`ast.rs`, `step_writer.rs`)
- [ ] Add `gangs: Option<u8>` (validated `1..4`, default `1`) to `IfcOutlet` and `IfcSwitchingDevice` structs in `debim-rs/crates/debim-core/src/ast.rs`.
- [ ] Emit `gangs` in `Pset_OutletTypeCommon` / `Pset_SwitchingDeviceTypeCommon` in `step_writer.rs`.

### 2. Zero-Python 3D Viewer Low-Poly Primitives (`debim-rs` viewer)
- [ ] Embed/wire `src/debim/templates/lowpoly_primitives.js` (with `{ upAxis: 'Y' }` or matching Rust viewer coordinate frame) for:
  - `createSanitary`: `KITCHEN_SINK` (1/2 bowls + optional drainer + faucet), `FLOOR_DRAIN`
  - `createFurniture`: `BED`, `SOFA`, `FRIDGE`, `TABLE`, `CHAIR`
  - `createMEP`: `AC_INDOOR_WALL`, `AC_OUTDOOR_CONDENSER`, `OUTLET` (1–4 gangs), `SWITCH` (1–4 gangs), `DISTRIBUTION_BOARD`, `EXHAUST_FAN`, `WATER_TANK` (scalable by `capacity_liters`), `SEPTIC` / `SAT` (scalable by `capacity_liters`), `WATER_PUMP`, `FLOW_METER` (water/electric), `MANHOLE` / `CATCH_BASIN` (`IfcDistributionChamberElement`)
  - `createRainGutter`: scalable U-channel gutter (`width`, `depth`) with end caps and brackets
  - `createPipeRun`: 3D low-poly cylindrical pipe segments + elbow collars by `nominal_diameter` and `system_type`

### 3. Free-Corner Cantilever Beam Join in Rust Viewer
- [ ] Port the visual free-corner beam extension logic from `src/debim/viewer.py` (`_corner_extension`): when two perpendicular straight beams share a non-column endpoint, extend each beam's rendered length by `other.width / 2` so cantilevered U-beams and balcony curbs form flush 90° corners without notches.

---

## Verification Plan
- `cargo test -p debim-core -p debim-cli` passes with new unit tests for `gangs` AST/STEP serialization.
- `debim-cli view -m examples/custom_house_10x20/project.debim -o viewer_rs.html` renders all 457 elements cleanly with flush balcony U-beam corners, 3D gutters/pipes, and low-poly MEP/furniture.
