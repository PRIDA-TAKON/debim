//! Pure-Rust Space-Box-First Architectural Generator (`debim space-to-walls`).
//!
//! Converts settled multi-storey `IfcSpace` boxes into deduplicated exterior/interior
//! `IfcWall` elements (using direct `from_pos`/`to_pos`, no column grids required),
//! `IfcDoor` elements from `must_connect` adjacencies, and optional `IfcStair`.

use serde::{Deserialize, Serialize};
use serde_yaml::{Mapping, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap};

#[derive(Debug, Clone)]
pub struct SpaceToWallsOptions {
    pub exterior_thickness: f64,
    pub interior_thickness: f64,
    pub exterior_material: String,
    pub interior_material: String,
    pub auto_doors: bool,
    pub door_width: f64,
    pub door_height: f64,
    pub with_stairs: bool,
    pub min_wall_length: f64,
}

impl Default for SpaceToWallsOptions {
    fn default() -> Self {
        Self {
            exterior_thickness: 0.20,
            interior_thickness: 0.12,
            exterior_material: "CONCRETE_BLOCK".to_string(),
            interior_material: "GYPSUM_DRYWALL".to_string(),
            auto_doors: true,
            door_width: 0.90,
            door_height: 2.10,
            with_stairs: false,
            min_wall_length: 0.05,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct SpaceToWallsReport {
    pub storeys_processed: Vec<String>,
    pub spaces_processed: usize,
    pub walls_created: usize,
    pub exterior_walls: usize,
    pub interior_walls: usize,
    pub walls_skipped_existing: usize,
    pub doors_created: usize,
    pub stairs_created: usize,
    pub warnings: Vec<String>,
}

#[derive(Debug, Clone)]
struct AtomicSegment {
    p1: [f64; 2],
    p2: [f64; 2],
    covering_spaces: BTreeSet<String>,
    length: f64,
}

fn round_4(v: f64) -> f64 {
    (v * 10_000.0).round() / 10_000.0
}

fn round_2_i64(v: f64) -> i64 {
    (v * 100.0).round() as i64
}

fn round_4_i64(v: f64) -> i64 {
    (v * 10_000.0).round() as i64
}

fn val_f64(v: &Value) -> Option<f64> {
    match v {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.trim().parse::<f64>().ok(),
        _ => None,
    }
}

fn val_str(v: &Value) -> Option<String> {
    match v {
        Value::String(s) => Some(s.clone()),
        Value::Number(n) => Some(n.to_string()),
        _ => None,
    }
}

fn map_get<'a>(m: &'a Mapping, key: &str) -> Option<&'a Value> {
    m.get(Value::String(key.to_string()))
}

fn extract_space_polygon(space: &Mapping, grids: Option<&Mapping>) -> Option<Vec<[f64; 2]>> {
    let placement = map_get(space, "placement").and_then(|v| v.as_mapping())?;

    if let Some(pts_seq) = map_get(placement, "boundary_points").and_then(|v| v.as_sequence()) {
        if pts_seq.len() >= 3 {
            let mut poly = Vec::new();
            for p in pts_seq {
                let s = p.as_sequence()?;
                if s.len() >= 2 {
                    poly.push([val_f64(&s[0])?, val_f64(&s[1])?]);
                }
            }
            if poly.len() > 3 {
                let a = poly[0];
                let b = poly[poly.len() - 1];
                if (a[0] - b[0]).abs() < 1e-4 && (a[1] - b[1]).abs() < 1e-4 {
                    poly.pop();
                }
            }
            if poly.len() >= 3 {
                return Some(poly);
            }
        }
    }

    let origin = map_get(placement, "origin")
        .or_else(|| map_get(space, "origin"))
        .and_then(|v| v.as_sequence());
    let dims = map_get(placement, "dimensions")
        .or_else(|| map_get(space, "dimensions"))
        .and_then(|v| v.as_sequence());
    if let (Some(o), Some(d)) = (origin, dims) {
        if o.len() >= 2 && d.len() >= 2 {
            let (x0, y0) = (val_f64(&o[0])?, val_f64(&o[1])?);
            let (w, h) = (val_f64(&d[0])?, val_f64(&d[1])?);
            return Some(vec![[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]]);
        }
    }

    if let (Some(b_seq), Some(g)) = (
        map_get(placement, "boundary").and_then(|v| v.as_sequence()),
        grids,
    ) {
        let axes_x = map_get(g, "axes_x").and_then(|v| v.as_mapping());
        let axes_y = map_get(g, "axes_y").and_then(|v| v.as_mapping());
        if let (Some(ax), Some(ay)) = (axes_x, axes_y) {
            let mut poly = Vec::new();
            for item in b_seq {
                let s = item.as_sequence()?;
                if s.len() >= 2 {
                    let gx = val_str(&s[0])?;
                    let gy = val_str(&s[1])?;
                    let x = map_get(ax, &gx).and_then(val_f64)?;
                    let y = map_get(ay, &gy).and_then(val_f64)?;
                    poly.push([x, y]);
                }
            }
            if poly.len() >= 3 {
                return Some(poly);
            }
        }
    }

    None
}

fn polygon_centroid(poly: &[[f64; 2]]) -> [f64; 2] {
    let n = poly.len() as f64;
    if n == 0.0 {
        return [0.0, 0.0];
    }
    let sx: f64 = poly.iter().map(|p| p[0]).sum();
    let sy: f64 = poly.iter().map(|p| p[1]).sum();
    [sx / n, sy / n]
}

fn compute_door_flipped(p1: [f64; 2], p2: [f64; 2], target_poly: &[[f64; 2]]) -> bool {
    let dx = p2[0] - p1[0];
    let dy = p2[1] - p1[1];
    let len = dx.hypot(dy);
    if len < 1e-6 {
        return false;
    }
    let (nx, ny) = (-dy / len, dx / len);
    let mid = [0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1])];
    let c = polygon_centroid(target_poly);
    (c[0] - mid[0]) * nx + (c[1] - mid[1]) * ny < 0.0
}

fn split_collinear_edges(
    space_polys: &BTreeMap<String, Vec<[f64; 2]>>,
    min_length: f64,
) -> Vec<AtomicSegment> {
    struct LineGroup {
        nx: f64,
        ny: f64,
        d: f64,
        ux: f64,
        uy: f64,
        intervals: Vec<(f64, f64, String)>,
    }

    let mut groups: BTreeMap<(i64, i64, i64), LineGroup> = BTreeMap::new();

    for (sp_tag, poly) in space_polys {
        let n = poly.len();
        for i in 0..n {
            let p1 = poly[i];
            let p2 = poly[(i + 1) % n];
            let dx = p2[0] - p1[0];
            let dy = p2[1] - p1[1];
            let len = dx.hypot(dy);
            if len < 1e-4 {
                continue;
            }
            let (mut ux, mut uy) = (dx / len, dy / len);
            if ux < -1e-9 || (ux.abs() <= 1e-9 && uy < 0.0) {
                ux = -ux;
                uy = -uy;
            }
            let (nx, ny) = (-uy, ux);
            let d = nx * p1[0] + ny * p1[1];
            let key = (round_4_i64(nx), round_4_i64(ny), round_4_i64(d));
            let group = groups.entry(key).or_insert_with(|| LineGroup {
                nx,
                ny,
                d,
                ux,
                uy,
                intervals: Vec::new(),
            });
            let t1 = ux * p1[0] + uy * p1[1];
            let t2 = ux * p2[0] + uy * p2[1];
            group.intervals.push((t1.min(t2), t1.max(t2), sp_tag.clone()));
        }
    }

    let mut segments = Vec::new();
    for g in groups.values() {
        let mut raw_ts: Vec<f64> = Vec::with_capacity(g.intervals.len() * 2);
        for (t0, t1, _) in &g.intervals {
            raw_ts.push(*t0);
            raw_ts.push(*t1);
        }
        raw_ts.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));

        let mut unique_ts: Vec<f64> = Vec::new();
        for t in raw_ts {
            if unique_ts.last().map_or(true, |prev| (t - *prev).abs() > 1e-4) {
                unique_ts.push(t);
            }
        }

        for i in 0..unique_ts.len().saturating_sub(1) {
            let ta = unique_ts[i];
            let tb = unique_ts[i + 1];
            let seg_len = tb - ta;
            if seg_len < min_length {
                continue;
            }
            let t_mid = 0.5 * (ta + tb);
            let mut covering = BTreeSet::new();
            for (s0, s1, sp_tag) in &g.intervals {
                if *s0 - 1e-4 <= t_mid && t_mid <= *s1 + 1e-4 {
                    covering.insert(sp_tag.clone());
                }
            }
            if !covering.is_empty() {
                let p1 = [round_4(g.nx * g.d + g.ux * ta), round_4(g.ny * g.d + g.uy * ta)];
                let p2 = [round_4(g.nx * g.d + g.ux * tb), round_4(g.ny * g.d + g.uy * tb)];
                segments.push(AtomicSegment {
                    p1,
                    p2,
                    covering_spaces: covering,
                    length: round_4(seg_len),
                });
            }
        }
    }

    segments
}

fn norm_wall_key(storey: &str, p1: [f64; 2], p2: [f64; 2]) -> (String, (i64, i64), (i64, i64)) {
    let a = (round_2_i64(p1[0]), round_2_i64(p1[1]));
    let b = (round_2_i64(p2[0]), round_2_i64(p2[1]));
    if a <= b {
        (storey.to_string(), a, b)
    } else {
        (storey.to_string(), b, a)
    }
}

fn collect_must_connect(elements: &[Value]) -> (BTreeSet<(String, String)>, Vec<(String, String)>) {
    let mut pairs = BTreeSet::new();
    let mut directed = Vec::new();
    for el in elements {
        let Some(m) = el.as_mapping() else { continue };
        if map_get(m, "class").and_then(val_str).as_deref() != Some("IfcSpace") {
            continue;
        }
        let Some(tag) = map_get(m, "tag").and_then(val_str) else {
            continue;
        };
        let mut targets = Vec::new();
        if let Some(seq) = map_get(m, "must_connect").and_then(|v| v.as_sequence()) {
            for t in seq {
                if let Some(ts) = val_str(t) {
                    targets.push(ts);
                }
            }
        }
        if let Some(adj) = map_get(m, "adjacencies").and_then(|v| v.as_mapping()) {
            if let Some(seq) = map_get(adj, "must_connect").and_then(|v| v.as_sequence()) {
                for t in seq {
                    if let Some(ts) = val_str(t) {
                        targets.push(ts);
                    }
                }
            }
        }
        for t in targets {
            if t != tag {
                let pair = if tag <= t {
                    (tag.clone(), t.clone())
                } else {
                    (t.clone(), tag.clone())
                };
                pairs.insert(pair);
                directed.push((tag.clone(), t));
            }
        }
    }
    (pairs, directed)
}

fn f64_seq(a: f64, b: f64) -> Value {
    Value::Sequence(vec![
        Value::Number(serde_yaml::Number::from(round_4(a))),
        Value::Number(serde_yaml::Number::from(round_4(b))),
    ])
}

/// Converts settled `IfcSpace` boxes in a YAML manifest string into deduplicated
/// `IfcWall`, `IfcDoor`, and optional `IfcStair` elements.
pub fn generate_walls_from_spaces_yaml(
    yaml_str: &str,
    opts: &SpaceToWallsOptions,
) -> Result<(String, SpaceToWallsReport), String> {
    let mut root: Value =
        serde_yaml::from_str(yaml_str).map_err(|e| format!("YAML parse error: {e}"))?;
    let root_map = root
        .as_mapping_mut()
        .ok_or_else(|| "Manifest root must be a YAML mapping".to_string())?;

    let grids_clone = map_get(root_map, "grids")
        .and_then(|v| v.as_mapping())
        .cloned();

    // Read storey heights & elevations
    let mut storey_heights: HashMap<String, f64> = HashMap::new();
    let mut storey_order: Vec<(String, f64, f64)> = Vec::new();
    if let Some(storeys) = map_get(root_map, "spatial_structure")
        .and_then(|v| v.as_mapping())
        .and_then(|m| map_get(m, "storeys"))
        .and_then(|v| v.as_sequence())
    {
        for st in storeys {
            if let Some(sm) = st.as_mapping() {
                if let Some(id) = map_get(sm, "id").and_then(val_str) {
                    let elev = map_get(sm, "elevation").and_then(val_f64).unwrap_or(0.0);
                    let h = map_get(sm, "height").and_then(val_f64).unwrap_or(3.0);
                    storey_heights.insert(id.clone(), h);
                    storey_order.push((id, elev, h));
                }
            }
        }
    }
    storey_order.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));

    let elements_val = root_map
        .entry(Value::String("elements".to_string()))
        .or_insert_with(|| Value::Sequence(Vec::new()));
    let elements = elements_val
        .as_sequence_mut()
        .ok_or_else(|| "Manifest 'elements' must be a YAML list".to_string())?;

    let mut report = SpaceToWallsReport::default();

    // Collect existing walls
    let mut existing_wall_keys = BTreeSet::new();
    for el in elements.iter() {
        let Some(m) = el.as_mapping() else { continue };
        if map_get(m, "class").and_then(val_str).as_deref() != Some("IfcWall") {
            continue;
        }
        let Some(pl) = map_get(m, "placement").and_then(|v| v.as_mapping()) else {
            continue;
        };
        let st = map_get(pl, "storey")
            .or_else(|| map_get(pl, "base_storey"))
            .and_then(val_str)
            .unwrap_or_default();
        if let (Some(fp), Some(tp)) = (
            map_get(pl, "from_pos").and_then(|v| v.as_sequence()),
            map_get(pl, "to_pos").and_then(|v| v.as_sequence()),
        ) {
            if fp.len() >= 2 && tp.len() >= 2 {
                if let (Some(x1), Some(y1), Some(x2), Some(y2)) = (
                    val_f64(&fp[0]),
                    val_f64(&fp[1]),
                    val_f64(&tp[0]),
                    val_f64(&tp[1]),
                ) {
                    existing_wall_keys.insert(norm_wall_key(&st, [x1, y1], [x2, y2]));
                }
            }
        }
    }

    // Group space polygons by storey
    let mut spaces_by_storey: BTreeMap<String, BTreeMap<String, Vec<[f64; 2]>>> = BTreeMap::new();
    let mut all_space_polys: HashMap<String, Vec<[f64; 2]>> = HashMap::new();
    let (must_connect_pairs, directed_edges) = collect_must_connect(elements);

    for (idx, el) in elements.iter().enumerate() {
        let Some(m) = el.as_mapping() else { continue };
        if map_get(m, "class").and_then(val_str).as_deref() != Some("IfcSpace") {
            continue;
        }
        let tag = map_get(m, "tag")
            .and_then(val_str)
            .unwrap_or_else(|| format!("SP-{idx:02}"));
        let storey = map_get(m, "placement")
            .and_then(|v| v.as_mapping())
            .and_then(|pl| map_get(pl, "storey").or_else(|| map_get(pl, "base_storey")))
            .and_then(val_str)
            .or_else(|| storey_order.first().map(|s| s.0.clone()))
            .unwrap_or_else(|| "L1".to_string());

        if let Some(poly) = extract_space_polygon(m, grids_clone.as_ref()) {
            all_space_polys.insert(tag.clone(), poly.clone());
            spaces_by_storey
                .entry(storey)
                .or_default()
                .insert(tag, poly);
            report.spaces_processed += 1;
        } else {
            report
                .warnings
                .push(format!("Skipped IfcSpace '{tag}': could not resolve 2D boundary polygon."));
        }
    }

    let mut new_elements: Vec<Value> = Vec::new();
    let mut wall_seq = 1usize;
    let mut door_seq = 1usize;
    let mut placed_door_pairs: BTreeSet<(String, String)> = BTreeSet::new();

    for (storey_id, space_polys) in &spaces_by_storey {
        report.storeys_processed.push(storey_id.clone());
        let height = *storey_heights.get(storey_id).unwrap_or(&3.0);
        let segments = split_collinear_edges(space_polys, opts.min_wall_length);

        for seg in segments {
            let key = norm_wall_key(storey_id, seg.p1, seg.p2);
            if existing_wall_keys.contains(&key) {
                report.walls_skipped_existing += 1;
                continue;
            }
            existing_wall_keys.insert(key);

            let is_shared = seg.covering_spaces.len() >= 2;
            let (thickness, material, prefix) = if is_shared {
                (opts.interior_thickness, opts.interior_material.as_str(), "W-INT")
            } else {
                (opts.exterior_thickness, opts.exterior_material.as_str(), "W-EXT")
            };
            let wall_tag = format!("{prefix}-{storey_id}-{wall_seq:02}");
            wall_seq += 1;

            let mut wall_map = Mapping::new();
            wall_map.insert(Value::String("class".into()), Value::String("IfcWall".into()));
            wall_map.insert(Value::String("tag".into()), Value::String(wall_tag.clone()));
            wall_map.insert(
                Value::String("material".into()),
                Value::String(material.to_string()),
            );

            let mut pl = Mapping::new();
            pl.insert(
                Value::String("storey".into()),
                Value::String(storey_id.clone()),
            );
            pl.insert(Value::String("from_pos".into()), f64_seq(seg.p1[0], seg.p1[1]));
            pl.insert(Value::String("to_pos".into()), f64_seq(seg.p2[0], seg.p2[1]));
            wall_map.insert(Value::String("placement".into()), Value::Mapping(pl));

            let mut dims = Mapping::new();
            dims.insert(
                Value::String("thickness".into()),
                Value::Number(serde_yaml::Number::from(thickness)),
            );
            dims.insert(
                Value::String("height".into()),
                Value::Number(serde_yaml::Number::from(height)),
            );
            wall_map.insert(Value::String("dimensions".into()), Value::Mapping(dims));

            new_elements.push(Value::Mapping(wall_map));
            report.walls_created += 1;
            if is_shared {
                report.interior_walls += 1;
            } else {
                report.exterior_walls += 1;
            }

            // Auto-place IfcDoor on shared wall if spaces are in must_connect
            if opts.auto_doors && is_shared && seg.length >= opts.door_width + 0.10 {
                let sp_vec: Vec<&String> = seg.covering_spaces.iter().collect();
                for a in 0..sp_vec.len() {
                    for b in (a + 1)..sp_vec.len() {
                        let pair = if sp_vec[a] <= sp_vec[b] {
                            (sp_vec[a].clone(), sp_vec[b].clone())
                        } else {
                            (sp_vec[b].clone(), sp_vec[a].clone())
                        };
                        if must_connect_pairs.contains(&pair) && placed_door_pairs.insert(pair.clone())
                        {
                            let target_sp = directed_edges
                                .iter()
                                .find(|(s, t)| {
                                    (s == &pair.0 && t == &pair.1) || (s == &pair.1 && t == &pair.0)
                                })
                                .map(|(_, t)| t.as_str())
                                .unwrap_or(pair.1.as_str());
                            let flipped = all_space_polys
                                .get(target_sp)
                                .map(|poly| compute_door_flipped(seg.p1, seg.p2, poly))
                                .unwrap_or(false);

                            let door_tag = format!("D-{storey_id}-{door_seq:02}");
                            door_seq += 1;
                            let mut dm = Mapping::new();
                            dm.insert(Value::String("class".into()), Value::String("IfcDoor".into()));
                            dm.insert(Value::String("tag".into()), Value::String(door_tag));
                            dm.insert(
                                Value::String("host_wall".into()),
                                Value::String(wall_tag.clone()),
                            );
                            dm.insert(
                                Value::String("width".into()),
                                Value::Number(serde_yaml::Number::from(opts.door_width)),
                            );
                            dm.insert(
                                Value::String("height".into()),
                                Value::Number(serde_yaml::Number::from(opts.door_height)),
                            );
                            dm.insert(
                                Value::String("offset_distance".into()),
                                Value::Number(serde_yaml::Number::from(round_4(seg.length * 0.5))),
                            );
                            dm.insert(Value::String("flipped".into()), Value::Bool(flipped));
                            let mut dpl = Mapping::new();
                            dpl.insert(
                                Value::String("storey".into()),
                                Value::String(storey_id.clone()),
                            );
                            dm.insert(Value::String("placement".into()), Value::Mapping(dpl));
                            new_elements.push(Value::Mapping(dm));
                            report.doors_created += 1;
                        }
                    }
                }
            }
        }
    }

    // Optional stair connecting consecutive storeys
    if opts.with_stairs && storey_order.len() >= 2 {
        let has_stair = elements
            .iter()
            .any(|el| el.as_mapping().and_then(|m| map_get(m, "class")).and_then(val_str).as_deref() == Some("IfcStair"));
        if !has_stair {
            for i in 0..(storey_order.len() - 1) {
                let (ref st_low, elev_low, _) = storey_order[i];
                let (_, elev_hi, _) = storey_order[i + 1];
                let rise = (elev_hi - elev_low).max(2.6);
                let mut sm = Mapping::new();
                sm.insert(Value::String("class".into()), Value::String("IfcStair".into()));
                sm.insert(
                    Value::String("tag".into()),
                    Value::String(format!("ST-{}", i + 1)),
                );
                let mut spl = Mapping::new();
                spl.insert(Value::String("storey".into()), Value::String(st_low.clone()));
                spl.insert(Value::String("origin".into()), f64_seq(0.0, 0.0));
                sm.insert(Value::String("placement".into()), Value::Mapping(spl));
                let mut sdims = Mapping::new();
                sdims.insert(
                    Value::String("width".into()),
                    Value::Number(serde_yaml::Number::from(1.2)),
                );
                sdims.insert(
                    Value::String("height".into()),
                    Value::Number(serde_yaml::Number::from(round_4(rise))),
                );
                sm.insert(Value::String("dimensions".into()), Value::Mapping(sdims));
                new_elements.push(Value::Mapping(sm));
                report.stairs_created += 1;
            }
        }
    }

    elements.extend(new_elements);
    let out_yaml =
        serde_yaml::to_string(&root).map_err(|e| format!("YAML serialize error: {e}"))?;
    Ok((out_yaml, report))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_two_adjacent_spaces_deduplicated_wall_and_door() {
        let yaml = r#"
project: { id: S-1, name: Space Test }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.0 }]
elements:
  - class: IfcSpace
    tag: LIVING
    must_connect: [KITCHEN]
    placement:
      storey: L1
      boundary_points: [[0, 0], [4, 0], [4, 5], [0, 5]]
  - class: IfcSpace
    tag: KITCHEN
    placement:
      storey: L1
      boundary_points: [[4, 0], [7, 0], [7, 5], [4, 5]]
"#;
        let (out, rep) =
            generate_walls_from_spaces_yaml(yaml, &SpaceToWallsOptions::default()).unwrap();
        assert_eq!(rep.spaces_processed, 2);
        // 7 unique edges: 6 exterior + 1 shared interior
        assert_eq!(rep.walls_created, 7);
        assert_eq!(rep.interior_walls, 1);
        assert_eq!(rep.exterior_walls, 6);
        assert_eq!(rep.doors_created, 1);
        assert!(out.contains("W-INT-L1"));
        assert!(out.contains("D-L1-01"));
    }
}
