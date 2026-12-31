//! Pure-Rust Declarative Radial & Orthogonal Grid Framing Generator (`debim frame`).
//!
//! Replaces Python `debim/framing_gen.py` for zero-Python cloud AI agents.
//! Supports `radial` (spokes + concentric rings) and `grid` (clipped orthogonal joists/purlins)
//! for `IfcSlab` and `IfcRoof` elements, including interior void subtraction.

use crate::geom2d::Polygon2D;
use serde::{Deserialize, Serialize};
use serde_yaml::{Mapping, Number, Value};

#[derive(Debug, Clone)]
pub struct FrameOptions {
    /// "floor" | "roof" | "both"
    pub target: String,
    /// "radial" | "grid"
    pub floor_mode: String,
    /// "radial" | "grid"
    pub roof_mode: String,
    pub spacing: f64,
    pub spoke_count: usize,
    pub ring_step: f64,
    pub beam_width: f64,
    pub beam_depth: f64,
    pub material: String,
}

impl Default for FrameOptions {
    fn default() -> Self {
        Self {
            target: "both".to_string(),
            floor_mode: "grid".to_string(),
            roof_mode: "radial".to_string(),
            spacing: 1.0,
            spoke_count: 12,
            ring_step: 1.5,
            beam_width: 0.05,
            beam_depth: 0.10,
            material: "STEEL_BOX".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct FrameReport {
    pub slabs_framed: usize,
    pub roofs_framed: usize,
    pub beams_created: usize,
    pub warnings: Vec<String>,
}

fn round_4(v: f64) -> f64 {
    (v * 10_000.0).round() / 10_000.0
}

fn num(v: f64) -> Value {
    Value::Number(Number::from(round_4(v)))
}

fn map_get<'a>(m: &'a Mapping, key: &str) -> Option<&'a Value> {
    m.get(Value::String(key.to_string()))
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

fn parse_pts(v: Option<&Value>) -> Vec<[f64; 2]> {
    let mut pts = Vec::new();
    let Some(seq) = v.and_then(|x| x.as_sequence()) else {
        return pts;
    };
    for p in seq {
        if let Some(ps) = p.as_sequence() {
            if ps.len() >= 2 {
                if let (Some(x), Some(y)) = (val_f64(&ps[0]), val_f64(&ps[1])) {
                    pts.push([x, y]);
                }
            }
        }
    }
    pts
}

fn clip_line_to_polygon(pts: &[[f64; 2]], axis: char, coord: f64) -> Vec<(f64, f64)> {
    let mut xs = Vec::new();
    let n = pts.len();
    for i in 0..n {
        let [x1, y1] = pts[i];
        let [x2, y2] = pts[(i + 1) % n];
        if axis == 'x' {
            if (y1 <= coord && coord < y2) || (y2 <= coord && coord < y1) {
                let t = (coord - y1) / (y2 - y1);
                xs.push(x1 + t * (x2 - x1));
            }
        } else if (x1 <= coord && coord < x2) || (x2 <= coord && coord < x1) {
            let t = (coord - x1) / (x2 - x1);
            xs.push(y1 + t * (y2 - y1));
        }
    }
    xs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let mut out = Vec::new();
    let mut i = 0;
    while i + 1 < xs.len() {
        let (a, b) = (xs[i], xs[i + 1]);
        if b - a > 1e-4 {
            out.push((a, b));
        }
        i += 2;
    }
    out
}

fn subtract_intervals(outer: Vec<(f64, f64)>, holes: &[(f64, f64)]) -> Vec<(f64, f64)> {
    let mut res = outer;
    for &(ha, hb) in holes {
        let mut next = Vec::new();
        for (oa, ob) in res {
            if hb <= oa || ha >= ob {
                next.push((oa, ob));
            } else {
                if ha > oa + 1e-4 {
                    next.push((oa, ha));
                }
                if hb < ob - 1e-4 {
                    next.push((hb, ob));
                }
            }
        }
        res = next;
    }
    res
}

fn make_beam(
    tag: String,
    material: &str,
    width: f64,
    depth: f64,
    p1: [f64; 2],
    p2: [f64; 2],
    storey: &str,
    z1: f64,
    z2: f64,
    layer: &str,
) -> Value {
    let mut m = Mapping::new();
    m.insert(Value::String("class".into()), Value::String("IfcBeam".into()));
    m.insert(Value::String("tag".into()), Value::String(tag));
    m.insert(
        Value::String("material".into()),
        Value::String(material.to_string()),
    );
    m.insert(Value::String("structural".into()), Value::Bool(false));
    m.insert(
        Value::String("layer".into()),
        Value::String(layer.to_string()),
    );

    let mut prof = Mapping::new();
    prof.insert(Value::String("shape".into()), Value::String("BOX".into()));
    prof.insert(Value::String("width".into()), num(width));
    prof.insert(Value::String("depth".into()), num(depth));
    m.insert(Value::String("profile".into()), Value::Mapping(prof));

    let mut pl = Mapping::new();
    pl.insert(
        Value::String("storey".into()),
        Value::String(storey.to_string()),
    );
    pl.insert(
        Value::String("from_pos".into()),
        Value::Sequence(vec![num(p1[0]), num(p1[1])]),
    );
    pl.insert(
        Value::String("to_pos".into()),
        Value::Sequence(vec![num(p2[0]), num(p2[1])]),
    );
    pl.insert(Value::String("offset_z".into()), num(z1));
    pl.insert(Value::String("to_offset_z".into()), num(z2));
    m.insert(Value::String("placement".into()), Value::Mapping(pl));

    Value::Mapping(m)
}

fn generate_radial_beams(
    prefix: &str,
    boundary: &[[f64; 2]],
    voids: &[Vec<[f64; 2]>],
    storey: &str,
    offset_z: f64,
    pitch_deg: f64,
    opts: &FrameOptions,
    layer: &str,
) -> Vec<Value> {
    let poly = Polygon2D::new(boundary.to_vec());
    let center = poly.centroid();
    let r_outer = boundary
        .iter()
        .map(|p| (p[0] - center[0]).hypot(p[1] - center[1]))
        .fold(0.0_f64, f64::max);
    let r_inner = voids
        .first()
        .map(|vp| {
            let sum: f64 = vp
                .iter()
                .map(|p| (p[0] - center[0]).hypot(p[1] - center[1]))
                .sum();
            if vp.is_empty() { 0.0 } else { sum / vp.len() as f64 }
        })
        .unwrap_or(0.0);

    if r_outer <= r_inner + 0.05 {
        return Vec::new();
    }

    let tan_p = pitch_deg.max(0.0).to_radians().tan();
    let z_at_r = |r: f64| offset_z + (r_outer - r) * tan_p;

    let mut beams = Vec::new();
    let n_spokes = opts.spoke_count.max(3);
    let step_angle = std::f64::consts::TAU / n_spokes as f64;

    // Radial spokes / rafters
    for i in 0..n_spokes {
        let a = i as f64 * step_angle;
        let (s, c) = a.sin_cos();
        let p1 = [center[0] + r_inner * c, center[1] + r_inner * s];
        let p2 = [center[0] + r_outer * c, center[1] + r_outer * s];
        beams.push(make_beam(
            format!("{prefix}-SP-{:02}", i + 1),
            &opts.material,
            opts.beam_width,
            opts.beam_depth,
            p1,
            p2,
            storey,
            z_at_r(r_inner),
            z_at_r(r_outer),
            layer,
        ));
    }

    // Concentric rings / purlins
    let ring_step = opts.ring_step.max(0.3);
    let mut r = r_inner + ring_step;
    let mut ring_idx = 1usize;
    while r <= r_outer + 1e-4 {
        let rr = r.min(r_outer);
        let z = z_at_r(rr);
        for i in 0..n_spokes {
            let a1 = i as f64 * step_angle;
            let a2 = (i + 1) as f64 * step_angle;
            let p1 = [center[0] + rr * a1.cos(), center[1] + rr * a1.sin()];
            let p2 = [center[0] + rr * a2.cos(), center[1] + rr * a2.sin()];
            beams.push(make_beam(
                format!("{prefix}-RG-{ring_idx:02}-{:02}", i + 1),
                &opts.material,
                opts.beam_width,
                opts.beam_depth,
                p1,
                p2,
                storey,
                z,
                z,
                layer,
            ));
        }
        ring_idx += 1;
        r += ring_step;
    }

    beams
}

fn generate_grid_beams(
    prefix: &str,
    boundary: &[[f64; 2]],
    voids: &[Vec<[f64; 2]>],
    storey: &str,
    offset_z: f64,
    opts: &FrameOptions,
    layer: &str,
) -> Vec<Value> {
    let poly = Polygon2D::new(boundary.to_vec());
    let spacing = opts.spacing.max(0.2);
    let mut beams = Vec::new();
    let mut idx = 1usize;

    // Horizontal joists (along X)
    let mut y = poly.aabb.min_y + spacing;
    while y < poly.aabb.max_y - 1e-4 {
        let mut segs = clip_line_to_polygon(boundary, 'x', y);
        for vp in voids {
            let holes = clip_line_to_polygon(vp, 'x', y);
            segs = subtract_intervals(segs, &holes);
        }
        for (x1, x2) in segs {
            beams.push(make_beam(
                format!("{prefix}-GX-{idx:02}"),
                &opts.material,
                opts.beam_width,
                opts.beam_depth,
                [x1, y],
                [x2, y],
                storey,
                offset_z,
                offset_z,
                layer,
            ));
            idx += 1;
        }
        y += spacing;
    }

    // Vertical joists (along Y)
    let mut x = poly.aabb.min_x + spacing;
    while x < poly.aabb.max_x - 1e-4 {
        let mut segs = clip_line_to_polygon(boundary, 'y', x);
        for vp in voids {
            let holes = clip_line_to_polygon(vp, 'y', x);
            segs = subtract_intervals(segs, &holes);
        }
        for (y1, y2) in segs {
            beams.push(make_beam(
                format!("{prefix}-GY-{idx:02}"),
                &opts.material,
                opts.beam_width,
                opts.beam_depth,
                [x, y1],
                [x, y2],
                storey,
                offset_z,
                offset_z,
                layer,
            ));
            idx += 1;
        }
        x += spacing;
    }

    beams
}

/// Generates framing `IfcBeam` elements for `IfcSlab` / `IfcRoof` inside a YAML manifest.
pub fn generate_framing_yaml(
    yaml_str: &str,
    opts: &FrameOptions,
) -> Result<(String, FrameReport), String> {
    let mut root: Value =
        serde_yaml::from_str(yaml_str).map_err(|e| format!("YAML parse error: {e}"))?;
    let root_map = root
        .as_mapping_mut()
        .ok_or_else(|| "Manifest root must be a YAML mapping".to_string())?;

    let elements = root_map
        .entry(Value::String("elements".to_string()))
        .or_insert_with(|| Value::Sequence(Vec::new()))
        .as_sequence_mut()
        .ok_or_else(|| "Manifest 'elements' must be a YAML list".to_string())?;

    let do_floor = opts.target.eq_ignore_ascii_case("floor") || opts.target.eq_ignore_ascii_case("both");
    let do_roof = opts.target.eq_ignore_ascii_case("roof") || opts.target.eq_ignore_ascii_case("both");

    let mut new_beams = Vec::new();
    let mut report = FrameReport::default();

    for el in elements.iter() {
        let Some(m) = el.as_mapping() else { continue };
        let cls = map_get(m, "class").and_then(val_str).unwrap_or_default();
        let tag = map_get(m, "tag").and_then(val_str).unwrap_or_else(|| "FR".into());
        let Some(pl) = map_get(m, "placement").and_then(|v| v.as_mapping()) else {
            continue;
        };
        let boundary = parse_pts(map_get(pl, "boundary"));
        if boundary.len() < 3 {
            continue;
        }
        let voids: Vec<Vec<[f64; 2]>> = map_get(pl, "voids")
            .and_then(|v| v.as_sequence())
            .map(|seq| seq.iter().map(|vv| parse_pts(Some(vv))).filter(|p| p.len() >= 3).collect())
            .unwrap_or_default();
        let storey = map_get(pl, "storey")
            .or_else(|| map_get(pl, "base_storey"))
            .and_then(val_str)
            .unwrap_or_else(|| "L1".into());
        let offset_z = map_get(pl, "offset_z").and_then(val_f64).unwrap_or(0.0);

        if cls == "IfcSlab" && do_floor {
            let prefix = format!("FR-{tag}");
            let generated = if opts.floor_mode.eq_ignore_ascii_case("radial") {
                generate_radial_beams(
                    &prefix,
                    &boundary,
                    &voids,
                    &storey,
                    offset_z,
                    0.0,
                    opts,
                    "structure/floor_framing",
                )
            } else {
                generate_grid_beams(
                    &prefix,
                    &boundary,
                    &voids,
                    &storey,
                    offset_z,
                    opts,
                    "structure/floor_framing",
                )
            };
            if !generated.is_empty() {
                report.slabs_framed += 1;
                report.beams_created += generated.len();
                new_beams.extend(generated);
            }
        } else if cls == "IfcRoof" && do_roof {
            let pitch = map_get(m, "pitch_deg").and_then(val_f64).unwrap_or(0.0);
            let prefix = format!("RF-{tag}");
            let generated = if opts.roof_mode.eq_ignore_ascii_case("radial") {
                generate_radial_beams(
                    &prefix,
                    &boundary,
                    &voids,
                    &storey,
                    offset_z,
                    pitch,
                    opts,
                    "structure/roof_framing",
                )
            } else {
                generate_grid_beams(
                    &prefix,
                    &boundary,
                    &voids,
                    &storey,
                    offset_z,
                    opts,
                    "structure/roof_framing",
                )
            };
            if !generated.is_empty() {
                report.roofs_framed += 1;
                report.beams_created += generated.len();
                new_beams.extend(generated);
            }
        }
    }

    elements.extend(new_beams);
    let out_yaml =
        serde_yaml::to_string(&root).map_err(|e| format!("YAML serialize error: {e}"))?;
    Ok((out_yaml, report))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_grid_and_radial_framing() {
        let yaml = r#"
project: { id: F-1, name: Frame Test }
spatial_structure:
  storeys: [{ id: L1, name: Ground, elevation: 0.0, height: 3.0 }]
elements:
  - class: IfcSlab
    tag: S1
    placement:
      storey: L1
      boundary: [[0, 0], [4, 0], [4, 4], [0, 4]]
  - class: IfcRoof
    tag: R1
    pitch_deg: 20.0
    placement:
      storey: L1
      offset_z: 3.0
      boundary: [[0, 0], [4, 0], [4, 4], [0, 4]]
"#;
        let opts = FrameOptions {
            target: "both".into(),
            floor_mode: "grid".into(),
            roof_mode: "radial".into(),
            spacing: 1.0,
            spoke_count: 8,
            ring_step: 1.5,
            ..FrameOptions::default()
        };
        let (out, rep) = generate_framing_yaml(yaml, &opts).unwrap();
        assert_eq!(rep.slabs_framed, 1);
        assert_eq!(rep.roofs_framed, 1);
        assert!(rep.beams_created > 10);
        assert!(out.contains("FR-S1-GX-01"));
        assert!(out.contains("RF-R1-SP-01"));
    }
}
