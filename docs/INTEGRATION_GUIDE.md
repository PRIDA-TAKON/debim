# deBIM Cross-Language & Sidecar Integration Guide

This guide documents how to embed `debim` into Go, C#, Node.js, Revit/Rhino/Blender plugins, or microservices using stable, versioned JSON contracts (`schema_version: "2.1"`).

## 1. Versioned JSON Contracts (`spec/json/`)

All machine-readable JSON outputs include a top-level `"schema_version": "2.1"` field and are formally specified under `spec/json/`:

| Command / API | JSON Schema File |
|---|---|
| `debim validate --format json` | `spec/json/diagnostics.schema.json` |
| `debim qto -f json` | `spec/json/qto.schema.json` |
| `debim boq -f json` | `spec/json/boq.schema.json` |
| `debim audit -f json` | `spec/json/audit.schema.json` |
| `debim diff -f json` | `spec/json/diff.schema.json` |
| `debim calc -f json` | `spec/json/calc.schema.json` |
| `debim ir` | `spec/json/ir.schema.json` |
| `debim import --format json` / `import_ifc_fast` | `spec/json/import_result.schema.json` |

### Compatibility Guarantee
- Minor releases (`2.x`) may **add** optional fields but will never remove or rename required fields in the same `schema_version`.
- Breaking contract changes increment `schema_version`.

## 2. Pattern A: Static CLI Subprocess (Go / C# / Node.js / Desktop Plugins)

Download the single static `debim` Rust binary from GitHub Releases and invoke it as a subprocess:

### Node.js / TypeScript
```ts
import { execFileSync } from "node:child_process";

const raw = execFileSync("debim", ["qto", "project.debim", "-f", "json"], { encoding: "utf8" });
const qto = JSON.parse(raw);
if (qto.schema_version !== "2.1") throw new Error(`Unsupported schema: ${qto.schema_version}`);
console.log("Total concrete (m3):", qto.total_concrete_m3);
```

### Go
```go
out, err := exec.Command("debim", "validate", "project.debim", "--format", "json").Output()
if err != nil { /* inspect diagnostics in out */ }
```

### C# (.NET / Revit Add-in)
```csharp
var psi = new ProcessStartInfo("debim.exe", "ir project.debim") { RedirectStandardOutput = true, UseShellExecute = false };
using var proc = Process.Start(psi)!;
var json = proc.StandardOutput.ReadToEnd();
```

## 3. Pattern B: Docker Sidecar Container

Run `debim` as a stateless sidecar sharing a mounted volume:

```bash
docker run --rm -v "$PWD:/work" ghcr.io/prida-takon/debim:latest qto /work/project.debim -f json
```

## 4. Pattern C: Model Context Protocol (MCP) Server

For AI copilots and LLM orchestrators, launch the built-in MCP server over stdio:

```bash
debim mcp
```

Every tool response returns structured JSON aligned with the `spec/json/` contracts.
