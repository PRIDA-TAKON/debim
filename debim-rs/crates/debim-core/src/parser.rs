use crate::ast::ProjectManifest;
use serde_yaml::{Mapping, Value};
use std::collections::HashMap;
#[cfg(feature = "native")]
use std::fs::File;
#[cfg(feature = "native")]
use std::io::Read;
#[cfg(feature = "native")]
use std::path::Path;
use thiserror::Error;
#[cfg(feature = "native")]
use walkdir::WalkDir;

#[derive(Error, Debug)]
pub enum ParserError {
    #[error("I/O error reading manifest: {0}")]
    Io(#[from] std::io::Error),
    #[error("YAML deserialization error: {0}")]
    Yaml(#[from] serde_yaml::Error),
    #[error("JSON deserialization error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("Missing or invalid project section in manifest: {0}")]
    Validation(String),
}

fn value_to_display(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}

fn substitute_yaml_value(val: &Value, ctx: &HashMap<String, Value>) -> Value {
    match val {
        Value::String(s) => {
            let trimmed = s.trim();
            if trimmed.starts_with('{') && trimmed.ends_with('}') && trimmed.len() > 2 {
                let inner = &trimmed[1..trimmed.len() - 1];
                if !inner.contains('{') && !inner.contains('}') {
                    if let Some(exact) = ctx.get(inner) {
                        return exact.clone();
                    }
                }
            }
            let mut out = s.clone();
            for (k, v) in ctx {
                let pat = format!("{{{}}}", k);
                if out.contains(&pat) {
                    out = out.replace(&pat, &value_to_display(v));
                }
            }
            Value::String(out)
        }
        Value::Sequence(seq) => Value::Sequence(
            seq.iter().map(|item| substitute_yaml_value(item, ctx)).collect(),
        ),
        Value::Mapping(map) => {
            let mut out = Mapping::new();
            for (k, v) in map {
                out.insert(k.clone(), substitute_yaml_value(v, ctx));
            }
            Value::Mapping(out)
        }
        other => other.clone(),
    }
}

fn finalize_expanded_elem(base: &Mapping, ctx: &HashMap<String, Value>) -> Value {
    let mut substituted = match substitute_yaml_value(&Value::Mapping(base.clone()), ctx) {
        Value::Mapping(m) => m,
        other => return other,
    };
    let tag_tpl_key = Value::String("tag_template".to_string());
    let tag_key = Value::String("tag".to_string());
    if let Some(tag_val) = substituted.remove(&tag_tpl_key) {
        if !substituted.contains_key(&tag_key) {
            substituted.insert(tag_key, Value::String(value_to_display(&tag_val)));
        }
    }
    Value::Mapping(substituted)
}

fn get_f64(map: &Mapping, key: &str, default: f64) -> f64 {
    map.get(Value::String(key.to_string()))
        .and_then(|v| v.as_f64())
        .unwrap_or(default)
}

fn get_usize(map: &Mapping, key: &str, default: usize) -> usize {
    map.get(Value::String(key.to_string()))
        .and_then(|v| v.as_u64())
        .map(|n| n as usize)
        .unwrap_or(default)
}

fn round6(x: f64) -> f64 {
    (x * 1_000_000.0).round() / 1_000_000.0
}

fn expand_repeat_block_yaml(map: &Mapping) -> Vec<Value> {
    let Some(Value::Mapping(repeat_cfg)) = map.get(Value::String("repeat".to_string())) else {
        return vec![Value::Mapping(map.clone())];
    };
    let mut base = map.clone();
    base.remove(Value::String("repeat".to_string()));

    let rows_cfg = repeat_cfg
        .get(Value::String("rows".to_string()))
        .and_then(|v| v.as_mapping());
    let cols_cfg = repeat_cfg
        .get(Value::String("cols".to_string()))
        .and_then(|v| v.as_mapping());

    let mut out = Vec::new();
    if rows_cfg.is_some() || cols_cfg.is_some() {
        let empty = Mapping::new();
        let r_cfg = rows_cfg.unwrap_or(&empty);
        let c_cfg = cols_cfg.unwrap_or(&empty);
        let r_count = get_usize(r_cfg, "count", 1);
        let c_count = get_usize(c_cfg, "count", 1);
        let r_start = get_f64(r_cfg, "start", get_f64(r_cfg, "start_x", 0.0));
        let c_start = get_f64(c_cfg, "start", get_f64(c_cfg, "start_y", 0.0));
        let r_step_x = get_f64(r_cfg, "step_x", get_f64(r_cfg, "step", 0.0));
        let r_step_y = get_f64(r_cfg, "step_y", 0.0);
        let c_step_x = get_f64(c_cfg, "step_x", 0.0);
        let c_step_y = get_f64(c_cfg, "step_y", get_f64(c_cfg, "step", 0.0));
        let z_start = get_f64(repeat_cfg, "start_z", 0.0);
        let z_step = get_f64(repeat_cfg, "step_z", 0.0);

        let mut idx = 0usize;
        for r in 0..r_count {
            for c in 0..c_count {
                let mut ctx = HashMap::new();
                ctx.insert("i".to_string(), Value::from((idx + 1) as u64));
                ctx.insert("index".to_string(), Value::from(idx as u64));
                ctx.insert("row".to_string(), Value::from((r + 1) as u64));
                ctx.insert("col".to_string(), Value::from((c + 1) as u64));
                ctx.insert("x".to_string(), Value::from(round6(r_start + (r as f64) * r_step_x + (c as f64) * c_step_x)));
                ctx.insert("y".to_string(), Value::from(round6(c_start + (c as f64) * c_step_y + (r as f64) * r_step_y)));
                ctx.insert("z".to_string(), Value::from(round6(z_start + (idx as f64) * z_step)));
                out.push(finalize_expanded_elem(&base, &ctx));
                idx += 1;
            }
        }
        return out;
    }

    let count = get_usize(repeat_cfg, "count", 0);
    if count == 0 {
        return vec![Value::Mapping(base)];
    }
    let sx = get_f64(repeat_cfg, "start_x", get_f64(repeat_cfg, "start", 0.0));
    let sy = get_f64(repeat_cfg, "start_y", 0.0);
    let sz = get_f64(repeat_cfg, "start_z", 0.0);
    let dx = get_f64(repeat_cfg, "step_x", get_f64(repeat_cfg, "step", 0.0));
    let dy = get_f64(repeat_cfg, "step_y", 0.0);
    let dz = get_f64(repeat_cfg, "step_z", 0.0);

    for idx in 0..count {
        let mut ctx = HashMap::new();
        ctx.insert("i".to_string(), Value::from((idx + 1) as u64));
        ctx.insert("index".to_string(), Value::from(idx as u64));
        ctx.insert("row".to_string(), Value::from((idx + 1) as u64));
        ctx.insert("col".to_string(), Value::from(1u64));
        ctx.insert("x".to_string(), Value::from(round6(sx + (idx as f64) * dx)));
        ctx.insert("y".to_string(), Value::from(round6(sy + (idx as f64) * dy)));
        ctx.insert("z".to_string(), Value::from(round6(sz + (idx as f64) * dz)));
        out.push(finalize_expanded_elem(&base, &ctx));
    }
    out
}

fn expand_repeat_grid_block_yaml(map: &Mapping) -> Vec<Value> {
    let Some(Value::Mapping(rg_cfg)) = map.get(Value::String("repeat_grid".to_string())) else {
        return vec![Value::Mapping(map.clone())];
    };
    let Some(Value::Sequence(points)) = rg_cfg.get(Value::String("points".to_string())) else {
        return vec![Value::Mapping(map.clone())];
    };

    let mut base = map.clone();
    base.remove(Value::String("repeat_grid".to_string()));
    let mut out = Vec::new();

    for (idx, pt) in points.iter().enumerate() {
        let Some(pair) = pt.as_sequence() else { continue };
        if pair.len() < 2 {
            continue;
        }
        let gx = value_to_display(&pair[0]);
        let gy = value_to_display(&pair[1]);
        let mut ctx = HashMap::new();
        ctx.insert("gx".to_string(), Value::String(gx.clone()));
        ctx.insert("gy".to_string(), Value::String(gy.clone()));
        ctx.insert("i".to_string(), Value::from((idx + 1) as u64));
        ctx.insert("index".to_string(), Value::from(idx as u64));

        if let Value::Mapping(mut inst) = finalize_expanded_elem(&base, &ctx) {
            let placement_key = Value::String("placement".to_string());
            let mut placement = match inst.remove(&placement_key) {
                Some(Value::Mapping(pm)) => pm,
                _ => Mapping::new(),
            };
            let grid_key = Value::String("grid".to_string());
            if !placement.contains_key(&grid_key) {
                placement.insert(
                    grid_key,
                    Value::Sequence(vec![Value::String(gx), Value::String(gy)]),
                );
            }
            for k in ["storey", "base_storey", "top_storey"] {
                let kv = Value::String(k.to_string());
                if let Some(sv) = rg_cfg.get(&kv) {
                    if !placement.contains_key(&kv) {
                        placement.insert(kv, sv.clone());
                    }
                }
            }
            inst.insert(placement_key, Value::Mapping(placement));
            out.push(Value::Mapping(inst));
        }
    }
    out
}

fn cartesian_combos(lists: &[Vec<Value>]) -> Vec<Vec<Value>> {
    let mut acc = vec![Vec::new()];
    for list in lists {
        let mut next = Vec::new();
        for prefix in &acc {
            for item in list {
                let mut row = prefix.clone();
                row.push(item.clone());
                next.push(row);
            }
        }
        acc = next;
    }
    acc
}

fn expand_for_block_yaml(map: &Mapping) -> Vec<Value> {
    let Some(Value::Mapping(for_map)) = map.get(Value::String("$for".to_string())) else {
        return vec![Value::Mapping(map.clone())];
    };
    let Some(Value::Mapping(template)) = map.get(Value::String("template".to_string())) else {
        return vec![Value::Mapping(map.clone())];
    };

    let mut keys = Vec::new();
    let mut lists = Vec::new();
    for (k, v) in for_map {
        keys.push(value_to_display(k));
        let seq = match v {
            Value::Sequence(s) => s.clone(),
            other => vec![other.clone()],
        };
        lists.push(seq);
    }

    let combos = cartesian_combos(&lists);
    let mut out = Vec::new();
    for (idx, combo) in combos.into_iter().enumerate() {
        let mut ctx = HashMap::new();
        ctx.insert("i".to_string(), Value::from((idx + 1) as u64));
        ctx.insert("index".to_string(), Value::from(idx as u64));
        for (k, v) in keys.iter().zip(combo.into_iter()) {
            ctx.insert(k.clone(), v);
        }
        out.push(finalize_expanded_elem(template, &ctx));
    }
    out
}

/// Pre-expands declarative `repeat`, `repeat_grid`, and `$for` blocks inside `elements`
/// on raw YAML values before deserializing into `ProjectManifest`.
pub fn expand_declarative_loops_yaml(root: &mut Value) {
    let Some(root_map) = root.as_mapping_mut() else {
        return;
    };
    let elems_key = Value::String("elements".to_string());
    let Some(Value::Sequence(elems)) = root_map.get_mut(&elems_key) else {
        return;
    };

    let mut expanded = Vec::with_capacity(elems.len());
    for entry in elems.iter() {
        if let Value::Mapping(map) = entry {
            if map.contains_key(Value::String("$for".to_string()))
                && map.contains_key(Value::String("template".to_string()))
            {
                expanded.extend(expand_for_block_yaml(map));
            } else if map.contains_key(Value::String("repeat".to_string())) {
                expanded.extend(expand_repeat_block_yaml(map));
            } else if map.contains_key(Value::String("repeat_grid".to_string())) {
                expanded.extend(expand_repeat_grid_block_yaml(map));
            } else {
                expanded.push(entry.clone());
            }
        } else {
            expanded.push(entry.clone());
        }
    }
    *elems = expanded;
}

/// Parses a YAML `.debim` string with declarative `repeat` / `repeat_grid` / `$for` expansion.
pub fn parse_manifest_yaml_str(contents: &str) -> Result<ProjectManifest, serde_yaml::Error> {
    let mut val: Value = serde_yaml::from_str(contents)?;
    expand_declarative_loops_yaml(&mut val);
    serde_yaml::from_value(val)
}

/// Parses a `.debim` YAML or JSON string directly from memory (WASM-safe),
/// expanding declarative `repeat` / `repeat_grid` / `$for` blocks.
pub fn parse_manifest_str(contents: &str) -> Result<ProjectManifest, ParserError> {
    Ok(parse_manifest_yaml_str(contents)?)
}

/// Loads a `.debim` or `project.yaml` manifest from disk and resolves `includes`.
#[cfg(feature = "native")]
pub fn load_manifest<P: AsRef<Path>>(path: P) -> Result<ProjectManifest, ParserError> {
    let path = path.as_ref();
    let mut file = File::open(path)?;
    let mut contents = String::new();
    file.read_to_string(&mut contents)?;

    let mut manifest: ProjectManifest = if path.extension().and_then(|s| s.to_str()) == Some("json") {
        let mut val: Value = serde_yaml::from_str(&contents)?;
        expand_declarative_loops_yaml(&mut val);
        serde_yaml::from_value(val)?
    } else {
        parse_manifest_yaml_str(&contents)?
    };

    // Process includes if present
    if let Some(includes) = &manifest.includes {
        let parent_dir = path.parent().unwrap_or_else(|| Path::new("."));
        let mut included_elements = Vec::new();

        for pattern in includes {
            // Simple glob-like scanner for subfiles
            let is_recursive = pattern.contains("**");
            let clean_dir = pattern.split('*').next().unwrap_or("").trim_end_matches('/');
            let target_dir = parent_dir.join(clean_dir);

            if target_dir.exists() && target_dir.is_dir() {
                let max_depth = if is_recursive { 10 } else { 1 };
                for entry in WalkDir::new(&target_dir).max_depth(max_depth).into_iter().filter_map(|e| e.ok()) {
                    let p = entry.path();
                    if p.is_file() {
                        let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("");
                        if ext == "yaml" || ext == "yml" || ext == "debim" || ext == "json" {
                            if let Ok(mut sub_file) = File::open(p) {
                                let mut sub_content = String::new();
                                if sub_file.read_to_string(&mut sub_content).is_ok() {
                                    if let Ok(elems) = serde_yaml::from_str::<Vec<crate::ast::Element>>(&sub_content) {
                                        included_elements.extend(elems);
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        if !included_elements.is_empty() {
            manifest.elements.extend(included_elements);
        }
    }

    Ok(manifest)
}
