//! Pure-Rust stdio JSON-RPC 2.0 MCP (Model Context Protocol) server for `debim`.
//!
//! Zero extra dependencies (uses only `std::io` + `serde_json` + `debim-core`),
//! allowing AI agents on lightweight cloud sandboxes to run BIM validation,
//! physics load-path checks, QTO, audit, space-to-walls, framing, diff, and
//! IFC4 STEP compilation from a single static binary.

use debim_core::{
    compile_to_native_ifc4, diff_manifests, generate_framing_yaml,
    generate_walls_from_spaces_yaml, physics_check_yaml, resolve_manifest,
    run_full_audit_with_rules, validate_yaml_str, ComplianceRules, FrameOptions, PhysicsOptions,
    ProjectManifest, SpaceToWallsOptions,
};
use serde_json::{json, Value};
use std::fs;
use std::io::{self, BufRead, Write};
use std::path::Path;

fn tools_list() -> Value {
    json!({
        "tools": [
            {
                "name": "debim_validate",
                "description": "Validate a .debim YAML manifest string with structured AI diagnostics.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string", "description": ".debim YAML manifest content" },
                        "strict": { "type": "boolean", "default": false }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_physics",
                "description": "Verify 3D contact and load-path continuity (detect floating/unsupported elements) in pure Rust.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" },
                        "tol": { "type": "number", "default": 0.005 },
                        "ground_z": { "type": "number" },
                        "allow_lateral": { "type": "boolean", "default": true }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_qto",
                "description": "Compute deterministic Quantitative Take-Off (concrete, formwork, rebar, slabs, walls).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_audit",
                "description": "Run building code, zoning (FAR/BCR/OSR), setback, and structural continuity audit. Pass optional 'rules' as a built-in template ID (th_mr55_full, bma_ordinance_2544, bkk_zone_y3, bkk_zone_y5, bkk_zone_p3, bkk_zone_k1) or raw YAML/JSON rules string.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" },
                        "rules": { "type": "string", "description": "Optional built-in rule template ID or raw YAML/JSON rules string (supports extends)." }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_space_to_walls",
                "description": "Convert settled IfcSpace boxes into deduplicated IfcWall, IfcDoor, and optional IfcStair YAML.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" },
                        "auto_doors": { "type": "boolean", "default": true },
                        "with_stairs": { "type": "boolean", "default": false },
                        "ext_thickness": { "type": "number", "default": 0.20 },
                        "int_thickness": { "type": "number", "default": 0.12 }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_frame",
                "description": "Generate radial or orthogonal grid framing IfcBeam elements for IfcSlab and IfcRoof.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" },
                        "target": { "type": "string", "default": "both" },
                        "floor_mode": { "type": "string", "default": "grid" },
                        "roof_mode": { "type": "string", "default": "radial" },
                        "spacing": { "type": "number", "default": 1.0 },
                        "spoke_count": { "type": "integer", "default": 12 },
                        "ring_step": { "type": "number", "default": 1.5 }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_compile_ifc4",
                "description": "Compile a .debim YAML manifest to ISO 10303-21 IFC4 STEP file (native Rust writer).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "yaml": { "type": "string" },
                        "output_path": { "type": "string", "description": "Optional path to write .ifc file" }
                    },
                    "required": ["yaml"]
                }
            },
            {
                "name": "debim_diff",
                "description": "Compute semantic element, QTO, and BOQ diff between two .debim YAML manifests.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "base_yaml": { "type": "string" },
                        "target_yaml": { "type": "string" }
                    },
                    "required": ["base_yaml", "target_yaml"]
                }
            }
        ]
    })
}

fn call_tool(name: &str, args: &Value) -> Result<String, String> {
    match name {
        "debim_validate" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let strict = args.get("strict").and_then(|v| v.as_bool()).unwrap_or(false);
            let report = validate_yaml_str(yaml, strict);
            serde_json::to_string_pretty(&report).map_err(|e| e.to_string())
        }
        "debim_physics" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let opts = PhysicsOptions {
                tol: args.get("tol").and_then(|v| v.as_f64()).unwrap_or(0.005),
                ground_z: args.get("ground_z").and_then(|v| v.as_f64()),
                anchors: Vec::new(),
                allow_lateral: args
                    .get("allow_lateral")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(true),
                overhang_warn_ratio: 0.5,
            };
            let report = physics_check_yaml(yaml, None, &opts)?;
            serde_json::to_string_pretty(&report).map_err(|e| e.to_string())
        }
        "debim_qto" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let manifest: ProjectManifest =
                serde_yaml::from_str(yaml).map_err(|e| format!("YAML error: {e}"))?;
            let resolved = resolve_manifest(&manifest);
            let qto = debim_core::calculate_qto(&resolved);
            serde_json::to_string_pretty(&qto).map_err(|e| e.to_string())
        }
        "debim_audit" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let manifest: ProjectManifest =
                serde_yaml::from_str(yaml).map_err(|e| format!("YAML error: {e}"))?;
            let resolved = resolve_manifest(&manifest);
            let rules = match args.get("rules").and_then(|v| v.as_str()) {
                Some(r) if !r.trim().is_empty() => debim_core::load_compliance_rules_str(r)?,
                _ => ComplianceRules::default(),
            };
            let report = run_full_audit_with_rules(&resolved, &rules);
            serde_json::to_string_pretty(&report).map_err(|e| e.to_string())
        }
        "debim_space_to_walls" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let opts = SpaceToWallsOptions {
                auto_doors: args
                    .get("auto_doors")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(true),
                with_stairs: args
                    .get("with_stairs")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false),
                exterior_thickness: args
                    .get("ext_thickness")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.20),
                interior_thickness: args
                    .get("int_thickness")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.12),
                ..SpaceToWallsOptions::default()
            };
            let (out_yaml, report) = generate_walls_from_spaces_yaml(yaml, &opts)?;
            serde_json::to_string_pretty(&json!({ "report": report, "yaml": out_yaml }))
                .map_err(|e| e.to_string())
        }
        "debim_frame" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let opts = FrameOptions {
                target: args
                    .get("target")
                    .and_then(|v| v.as_str())
                    .unwrap_or("both")
                    .to_string(),
                floor_mode: args
                    .get("floor_mode")
                    .and_then(|v| v.as_str())
                    .unwrap_or("grid")
                    .to_string(),
                roof_mode: args
                    .get("roof_mode")
                    .and_then(|v| v.as_str())
                    .unwrap_or("radial")
                    .to_string(),
                spacing: args.get("spacing").and_then(|v| v.as_f64()).unwrap_or(1.0),
                spoke_count: args
                    .get("spoke_count")
                    .and_then(|v| v.as_u64())
                    .unwrap_or(12) as usize,
                ring_step: args.get("ring_step").and_then(|v| v.as_f64()).unwrap_or(1.5),
                ..FrameOptions::default()
            };
            let (out_yaml, report) = generate_framing_yaml(yaml, &opts)?;
            serde_json::to_string_pretty(&json!({ "report": report, "yaml": out_yaml }))
                .map_err(|e| e.to_string())
        }
        "debim_compile_ifc4" => {
            let yaml = args
                .get("yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'yaml'")?;
            let manifest: ProjectManifest =
                serde_yaml::from_str(yaml).map_err(|e| format!("YAML error: {e}"))?;
            let resolved = resolve_manifest(&manifest);
            let step = compile_to_native_ifc4(&resolved);
            if let Some(out_path) = args.get("output_path").and_then(|v| v.as_str()) {
                let p = Path::new(out_path);
                if let Some(parent) = p.parent() {
                    if !parent.as_os_str().is_empty() {
                        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
                    }
                }
                fs::write(p, &step).map_err(|e| e.to_string())?;
                Ok(serde_json::to_string_pretty(&json!({
                    "status": "ok",
                    "output_path": out_path,
                    "bytes": step.len(),
                }))
                .unwrap())
            } else {
                Ok(step)
            }
        }
        "debim_diff" => {
            let base_yaml = args
                .get("base_yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'base_yaml'")?;
            let target_yaml = args
                .get("target_yaml")
                .and_then(|v| v.as_str())
                .ok_or("Missing 'target_yaml'")?;
            let base_m: ProjectManifest =
                serde_yaml::from_str(base_yaml).map_err(|e| format!("Base YAML error: {e}"))?;
            let target_m: ProjectManifest =
                serde_yaml::from_str(target_yaml).map_err(|e| format!("Target YAML error: {e}"))?;
            let diff = diff_manifests(
                &resolve_manifest(&base_m),
                &resolve_manifest(&target_m),
                None,
            );
            serde_json::to_string_pretty(&diff).map_err(|e| e.to_string())
        }
        _ => Err(format!("Unknown tool: {name}")),
    }
}

pub fn handle_rpc_request(req: &Value) -> Option<Value> {
    let id = req.get("id").cloned();
    let method = req.get("method").and_then(|v| v.as_str()).unwrap_or("");
    let params = req.get("params").unwrap_or(&Value::Null);

    // Notifications (no id) do not receive a response
    if id.is_none() && method.starts_with("notifications/") {
        return None;
    }

    let response = match method {
        "initialize" => json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": { "tools": {} },
                "serverInfo": {
                    "name": "debim-rs-mcp",
                    "version": env!("CARGO_PKG_VERSION")
                }
            }
        }),
        "ping" => json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": {}
        }),
        "tools/list" => json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": tools_list()
        }),
        "tools/call" => {
            let tool_name = params.get("name").and_then(|v| v.as_str()).unwrap_or("");
            let tool_args = params.get("arguments").unwrap_or(&Value::Null);
            match call_tool(tool_name, tool_args) {
                Ok(text) => json!({
                    "jsonrpc": "2.0",
                    "id": id,
                    "result": {
                        "content": [{ "type": "text", "text": text }],
                        "isError": false
                    }
                }),
                Err(err) => json!({
                    "jsonrpc": "2.0",
                    "id": id,
                    "result": {
                        "content": [{ "type": "text", "text": err }],
                        "isError": true
                    }
                }),
            }
        }
        _ => json!({
            "jsonrpc": "2.0",
            "id": id,
            "error": {
                "code": -32601,
                "message": format!("Method not found: {method}")
            }
        }),
    };

    Some(response)
}

pub fn execute_mcp() -> Result<(), String> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = stdout.lock();

    for line in stdin.lock().lines() {
        let line = line.map_err(|e| format!("stdin read error: {e}"))?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let req: Value = match serde_json::from_str(trimmed) {
            Ok(v) => v,
            Err(e) => {
                let err_resp = json!({
                    "jsonrpc": "2.0",
                    "id": Value::Null,
                    "error": { "code": -32700, "message": format!("Parse error: {e}") }
                });
                writeln!(out, "{err_resp}").map_err(|e| e.to_string())?;
                out.flush().map_err(|e| e.to_string())?;
                continue;
            }
        };
        if let Some(resp) = handle_rpc_request(&req) {
            writeln!(out, "{resp}").map_err(|e| e.to_string())?;
            out.flush().map_err(|e| e.to_string())?;
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_mcp_initialize_and_tools_list() {
        let init_req = json!({ "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {} });
        let init_resp = handle_rpc_request(&init_req).unwrap();
        assert_eq!(init_resp["result"]["serverInfo"]["name"], "debim-rs-mcp");

        let list_req = json!({ "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {} });
        let list_resp = handle_rpc_request(&list_req).unwrap();
        let tools = list_resp["result"]["tools"].as_array().unwrap();
        assert!(tools.len() >= 8);
    }

    #[test]
    fn test_mcp_validate_tool_call() {
        let req = json!({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "debim_validate",
                "arguments": {
                    "yaml": "project: { id: P-1, name: MCP }\nspatial_structure:\n  storeys: [{ id: L1, name: G, elevation: 0.0, height: 3.0 }]\ngrids:\n  axes_x: { A: 0.0 }\n  axes_y: { \"1\": 0.0 }\nelements: []\n"
                }
            }
        });
        let resp = handle_rpc_request(&req).unwrap();
        assert_eq!(resp["result"]["isError"], false);
        assert!(resp["result"]["content"][0]["text"].as_str().unwrap().contains("\"valid\": true"));
    }
}
