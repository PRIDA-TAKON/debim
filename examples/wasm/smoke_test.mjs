/**
 * Node.js smoke test for @debim/core (debim-wasm built with `--target nodejs`).
 *
 * Build first:
 *   wasm-pack build debim-rs/crates/debim-wasm --target nodejs --out-dir ../../../examples/wasm/pkg-node
 * Run:
 *   node examples/wasm/smoke_test.mjs
 */

import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const debim = require("./pkg-node/debim_wasm.js");

const yamlBefore = `
project: { id: P-WASM, name: WASM Demo }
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
  - class: IfcWall
    tag: W1
    thickness: 0.2
    height: 3.5
    placement: { from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L1 }
`;

const yamlAfter = yamlBefore.replace("width: 0.4, depth: 0.4", "width: 0.5, depth: 0.5");

console.log("debim-wasm version:", debim.coreVersion());

const report = debim.validateYaml(yamlBefore, false);
assert.equal(report.valid, true);
assert.equal(report.error_count, 0);

const qto = debim.qtoYaml(yamlBefore);
assert.ok(qto.total_concrete_m3 > 0, "Expected positive concrete volume");
console.log("QTO concrete (m3):", qto.total_concrete_m3.toFixed(3));

const ifc4 = debim.compileIfc4(yamlBefore, false);
assert.ok(ifc4.includes("ISO-10303-21;"), "Expected valid IFC4 STEP output");

const imported = debim.importIfcString(ifc4, { projectName: "Roundtrip WASM" });
assert.ok(imported.yaml.includes("Roundtrip WASM"));
console.log("IFC roundtrip elements:", imported.stats.extracted_elements);

const diff = debim.diffYaml(yamlBefore, yamlAfter);
assert.ok(diff.modified.length >= 1, "Expected modified column in diff");

console.log("All @debim/core WASM smoke tests passed!");
