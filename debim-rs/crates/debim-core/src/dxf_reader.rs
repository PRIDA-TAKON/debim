//! Pure-Rust ASCII DXF reader (zero external CAD dependencies).
//!
//! Parses ASCII DXF group-code/value pairs from `HEADER` (`$INSUNITS`, `$ACADVER`),
//! `TABLES`/`LAYER`, and `ENTITIES` sections, supporting `LINE`, `LWPOLYLINE`,
//! `POLYLINE`/`VERTEX`/`SEQEND`, `CIRCLE`, `ARC`, `TEXT`, `MTEXT`, and `INSERT`.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

/// A 2D polyline vertex with optional DXF bulge (`tan(sweep / 4)`).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct DxfVertex {
    pub x: f64,
    pub y: f64,
    #[serde(default)]
    pub bulge: f64,
}

/// Metadata for a DXF layer from the `TABLES`/`LAYER` section.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct DxfLayer {
    pub name: String,
    #[serde(default = "default_layer_color")]
    pub color: i32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub linetype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub lineweight: Option<i32>,
    #[serde(default)]
    pub flags: i32,
}

fn default_layer_color() -> i32 {
    7
}

/// Supported geometric and annotation entities extracted from a DXF `ENTITIES` section.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type")]
pub enum DxfEntity {
    #[serde(rename = "LINE")]
    Line {
        layer: String,
        start: [f64; 3],
        end: [f64; 3],
    },
    #[serde(rename = "LWPOLYLINE")]
    LwPolyline {
        layer: String,
        vertices: Vec<DxfVertex>,
        closed: bool,
        elevation: f64,
    },
    #[serde(rename = "POLYLINE")]
    Polyline {
        layer: String,
        vertices: Vec<DxfVertex>,
        closed: bool,
    },
    #[serde(rename = "CIRCLE")]
    Circle {
        layer: String,
        center: [f64; 3],
        radius: f64,
    },
    #[serde(rename = "ARC")]
    Arc {
        layer: String,
        center: [f64; 3],
        radius: f64,
        start_angle_deg: f64,
        end_angle_deg: f64,
    },
    #[serde(rename = "TEXT")]
    Text {
        layer: String,
        text: String,
        position: [f64; 3],
        height: f64,
        rotation_deg: f64,
    },
    #[serde(rename = "MTEXT")]
    MText {
        layer: String,
        text: String,
        position: [f64; 3],
        height: f64,
        rotation_deg: f64,
    },
    #[serde(rename = "INSERT")]
    Insert {
        layer: String,
        block_name: String,
        position: [f64; 3],
        scale: [f64; 3],
        rotation_deg: f64,
    },
}

impl DxfEntity {
    /// Returns the uppercase DXF entity type name.
    pub fn entity_type(&self) -> &'static str {
        match self {
            DxfEntity::Line { .. } => "LINE",
            DxfEntity::LwPolyline { .. } => "LWPOLYLINE",
            DxfEntity::Polyline { .. } => "POLYLINE",
            DxfEntity::Circle { .. } => "CIRCLE",
            DxfEntity::Arc { .. } => "ARC",
            DxfEntity::Text { .. } => "TEXT",
            DxfEntity::MText { .. } => "MTEXT",
            DxfEntity::Insert { .. } => "INSERT",
        }
    }

    /// Returns the entity's layer name.
    pub fn layer(&self) -> &str {
        match self {
            DxfEntity::Line { layer, .. }
            | DxfEntity::LwPolyline { layer, .. }
            | DxfEntity::Polyline { layer, .. }
            | DxfEntity::Circle { layer, .. }
            | DxfEntity::Arc { layer, .. }
            | DxfEntity::Text { layer, .. }
            | DxfEntity::MText { layer, .. }
            | DxfEntity::Insert { layer, .. } => layer.as_str(),
        }
    }

    /// Computes the 2D axis-aligned bounding box `[min_x, min_y, max_x, max_y]` of this entity.
    pub fn bbox_2d(&self) -> Option<[f64; 4]> {
        match self {
            DxfEntity::Line { start, end, .. } => Some([
                start[0].min(end[0]),
                start[1].min(end[1]),
                start[0].max(end[0]),
                start[1].max(end[1]),
            ]),
            DxfEntity::LwPolyline { vertices, .. } | DxfEntity::Polyline { vertices, .. } => {
                if vertices.is_empty() {
                    return None;
                }
                let mut min_x = f64::INFINITY;
                let mut min_y = f64::INFINITY;
                let mut max_x = f64::NEG_INFINITY;
                let mut max_y = f64::NEG_INFINITY;
                for v in vertices {
                    if v.x < min_x {
                        min_x = v.x;
                    }
                    if v.y < min_y {
                        min_y = v.y;
                    }
                    if v.x > max_x {
                        max_x = v.x;
                    }
                    if v.y > max_y {
                        max_y = v.y;
                    }
                }
                Some([min_x, min_y, max_x, max_y])
            }
            DxfEntity::Circle { center, radius, .. } => {
                let r = radius.abs();
                Some([center[0] - r, center[1] - r, center[0] + r, center[1] + r])
            }
            DxfEntity::Arc {
                center,
                radius,
                start_angle_deg,
                end_angle_deg,
                ..
            } => {
                let r = radius.abs();
                let s = start_angle_deg.to_radians();
                let e = end_angle_deg.to_radians();
                let mut min_x = (center[0] + r * s.cos()).min(center[0] + r * e.cos());
                let mut min_y = (center[1] + r * s.sin()).min(center[1] + r * e.sin());
                let mut max_x = (center[0] + r * s.cos()).max(center[0] + r * e.cos());
                let mut max_y = (center[1] + r * s.sin()).max(center[1] + r * e.sin());

                for &cardinal in &[0.0_f64, 90.0, 180.0, 270.0] {
                    if angle_in_ccw_arc(cardinal, *start_angle_deg, *end_angle_deg) {
                        let rad = cardinal.to_radians();
                        let px = center[0] + r * rad.cos();
                        let py = center[1] + r * rad.sin();
                        min_x = min_x.min(px);
                        min_y = min_y.min(py);
                        max_x = max_x.max(px);
                        max_y = max_y.max(py);
                    }
                }
                Some([min_x, min_y, max_x, max_y])
            }
            DxfEntity::Text { position, .. }
            | DxfEntity::MText { position, .. }
            | DxfEntity::Insert { position, .. } => {
                Some([position[0], position[1], position[0], position[1]])
            }
        }
    }
}

/// Parsed ASCII DXF document summary and extracted entities.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DxfDocument {
    pub insunits: i32,
    pub units_name: String,
    pub scale_to_meters: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub acad_ver: Option<String>,
    pub layers: Vec<DxfLayer>,
    pub entities: Vec<DxfEntity>,
    pub entity_counts: BTreeMap<String, usize>,
    pub bbox_2d: Option<[f64; 4]>,
}

fn normalize_angle_360(angle_deg: f64) -> f64 {
    let m = angle_deg % 360.0;
    if m < 0.0 {
        m + 360.0
    } else {
        m
    }
}

fn angle_in_ccw_arc(angle_deg: f64, start_deg: f64, end_deg: f64) -> bool {
    let a = normalize_angle_360(angle_deg);
    let s = normalize_angle_360(start_deg);
    let e = normalize_angle_360(end_deg);
    let sweep = normalize_angle_360(e - s);
    let delta = normalize_angle_360(a - s);
    if (sweep - 0.0).abs() < 1e-9 && (end_deg - start_deg).abs() > 1e-9 {
        return true;
    }
    delta <= sweep + 1e-9
}

fn insunits_info(code: i32) -> (&'static str, f64) {
    match code {
        0 => ("UNITLESS", 0.001),
        1 => ("INCHES", 0.0254),
        2 => ("FEET", 0.3048),
        3 => ("MILES", 1609.344),
        4 => ("MILLIMETERS", 0.001),
        5 => ("CENTIMETERS", 0.01),
        6 => ("METERS", 1.0),
        7 => ("KILOMETERS", 1000.0),
        _ => ("UNKNOWN", 0.001),
    }
}

fn parse_pairs(input: &str) -> Result<Vec<(i32, String)>, String> {
    let mut lines = input.lines().peekable();
    let mut pairs = Vec::new();
    let mut line_no = 0usize;

    while let Some(code_line) = lines.next() {
        line_no += 1;
        let trimmed_code = code_line.trim();
        if trimmed_code.is_empty() {
            // Allow trailing blank lines at EOF.
            if lines.peek().is_none() {
                break;
            }
            continue;
        }
        let code: i32 = trimmed_code
            .parse()
            .map_err(|e| format!("Invalid DXF group code '{}' at line {}: {}", trimmed_code, line_no, e))?;
        let val_line = lines.next().ok_or_else(|| {
            format!(
                "Unexpected EOF after DXF group code {} at line {}",
                code, line_no
            )
        })?;
        line_no += 1;
        let val = if code == 1 || code == 3 {
            val_line.trim_end_matches('\r').to_string()
        } else {
            val_line.trim().to_string()
        };
        pairs.push((code, val));
    }
    Ok(pairs)
}

fn parse_f64(val: &str) -> f64 {
    val.trim().parse::<f64>().unwrap_or(0.0)
}

fn parse_i32(val: &str) -> i32 {
    val.trim().parse::<i32>().unwrap_or(0)
}

#[derive(Default)]
struct PolylineBuilder {
    layer: String,
    closed: bool,
    vertices: Vec<DxfVertex>,
}

/// Parses an ASCII DXF file from disk.
pub fn parse_dxf_file(path: &Path) -> Result<DxfDocument, String> {
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read DXF file '{}': {}", path.display(), e))?;
    parse_dxf_str(&content)
}

/// Parses an ASCII DXF document from an in-memory string.
pub fn parse_dxf_str(input: &str) -> Result<DxfDocument, String> {
    let pairs = parse_pairs(input)?;

    let mut insunits: i32 = 0;
    let mut acad_ver: Option<String> = None;
    let mut layers: Vec<DxfLayer> = Vec::new();
    let mut layer_names_seen: BTreeSet<String> = BTreeSet::new();
    let mut entities: Vec<DxfEntity> = Vec::new();

    let mut i = 0usize;
    let mut current_section = String::new();

    while i < pairs.len() {
        let (code, ref val) = pairs[i];
        if code == 0 && val.eq_ignore_ascii_case("SECTION") {
            if i + 1 < pairs.len() && pairs[i + 1].0 == 2 {
                current_section = pairs[i + 1].1.to_ascii_uppercase();
                i += 2;
                continue;
            }
        } else if code == 0 && val.eq_ignore_ascii_case("ENDSEC") {
            current_section.clear();
            i += 1;
            continue;
        } else if code == 0 && val.eq_ignore_ascii_case("EOF") {
            break;
        }

        match current_section.as_str() {
            "HEADER" => {
                if code == 9 {
                    let var_name = val.to_ascii_uppercase();
                    i += 1;
                    while i < pairs.len() && pairs[i].0 != 9 && pairs[i].0 != 0 {
                        let (vc, ref vv) = pairs[i];
                        match var_name.as_str() {
                            "$INSUNITS" if vc == 70 => insunits = parse_i32(vv),
                            "$ACADVER" if vc == 1 => acad_ver = Some(vv.trim().to_string()),
                            _ => {}
                        }
                        i += 1;
                    }
                    continue;
                }
                i += 1;
            }
            "TABLES" => {
                if code == 0 && val.eq_ignore_ascii_case("LAYER") {
                    i += 1;
                    let mut name = String::new();
                    let mut color = 7;
                    let mut linetype = None;
                    let mut lineweight = None;
                    let mut flags = 0;

                    while i < pairs.len() && pairs[i].0 != 0 {
                        let (lc, ref lv) = pairs[i];
                        match lc {
                            2 => name = lv.clone(),
                            6 => {
                                if !lv.is_empty() {
                                    linetype = Some(lv.clone());
                                }
                            }
                            62 => color = parse_i32(lv),
                            70 => flags = parse_i32(lv),
                            370 => lineweight = Some(parse_i32(lv)),
                            _ => {}
                        }
                        i += 1;
                    }
                    if !name.is_empty() && layer_names_seen.insert(name.clone()) {
                        layers.push(DxfLayer {
                            name,
                            color,
                            linetype,
                            lineweight,
                            flags,
                        });
                    }
                    continue;
                }
                i += 1;
            }
            "ENTITIES" => {
                if code == 0 {
                    let etype = val.to_ascii_uppercase();
                    i += 1;
                    let start = i;
                    while i < pairs.len() && pairs[i].0 != 0 {
                        i += 1;
                    }
                    let slice = &pairs[start..i];

                    match etype.as_str() {
                        "POLYLINE" => {
                            let mut poly = PolylineBuilder {
                                layer: "0".to_string(),
                                closed: false,
                                vertices: Vec::new(),
                            };
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => poly.layer = ev.clone(),
                                    70 => poly.closed = (parse_i32(ev) & 1) != 0,
                                    _ => {}
                                }
                            }
                            // Consume following VERTEX records until SEQEND (or another non-VERTEX entity).
                            while i < pairs.len() && pairs[i].0 == 0 {
                                let sub_type = pairs[i].1.to_ascii_uppercase();
                                if sub_type == "VERTEX" {
                                    i += 1;
                                    let mut vx = 0.0;
                                    let mut vy = 0.0;
                                    let mut vbulge = 0.0;
                                    while i < pairs.len() && pairs[i].0 != 0 {
                                        match pairs[i].0 {
                                            10 => vx = parse_f64(&pairs[i].1),
                                            20 => vy = parse_f64(&pairs[i].1),
                                            42 => vbulge = parse_f64(&pairs[i].1),
                                            _ => {}
                                        }
                                        i += 1;
                                    }
                                    poly.vertices.push(DxfVertex {
                                        x: vx,
                                        y: vy,
                                        bulge: vbulge,
                                    });
                                } else if sub_type == "SEQEND" {
                                    i += 1;
                                    while i < pairs.len() && pairs[i].0 != 0 {
                                        i += 1;
                                    }
                                    break;
                                } else {
                                    break;
                                }
                            }
                            entities.push(DxfEntity::Polyline {
                                layer: poly.layer,
                                vertices: poly.vertices,
                                closed: poly.closed,
                            });
                        }
                        "LINE" => {
                            let mut layer = "0".to_string();
                            let mut start_pt = [0.0; 3];
                            let mut end_pt = [0.0; 3];
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    10 => start_pt[0] = parse_f64(ev),
                                    20 => start_pt[1] = parse_f64(ev),
                                    30 => start_pt[2] = parse_f64(ev),
                                    11 => end_pt[0] = parse_f64(ev),
                                    21 => end_pt[1] = parse_f64(ev),
                                    31 => end_pt[2] = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::Line {
                                layer,
                                start: start_pt,
                                end: end_pt,
                            });
                        }
                        "LWPOLYLINE" => {
                            let mut layer = "0".to_string();
                            let mut closed = false;
                            let mut elevation = 0.0;
                            let mut vertices: Vec<DxfVertex> = Vec::new();
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    70 => closed = (parse_i32(ev) & 1) != 0,
                                    38 => elevation = parse_f64(ev),
                                    10 => vertices.push(DxfVertex {
                                        x: parse_f64(ev),
                                        y: 0.0,
                                        bulge: 0.0,
                                    }),
                                    20 => {
                                        if let Some(last) = vertices.last_mut() {
                                            last.y = parse_f64(ev);
                                        }
                                    }
                                    42 => {
                                        if let Some(last) = vertices.last_mut() {
                                            last.bulge = parse_f64(ev);
                                        }
                                    }
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::LwPolyline {
                                layer,
                                vertices,
                                closed,
                                elevation,
                            });
                        }
                        "CIRCLE" => {
                            let mut layer = "0".to_string();
                            let mut center = [0.0; 3];
                            let mut radius = 0.0;
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    10 => center[0] = parse_f64(ev),
                                    20 => center[1] = parse_f64(ev),
                                    30 => center[2] = parse_f64(ev),
                                    40 => radius = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::Circle {
                                layer,
                                center,
                                radius,
                            });
                        }
                        "ARC" => {
                            let mut layer = "0".to_string();
                            let mut center = [0.0; 3];
                            let mut radius = 0.0;
                            let mut start_angle_deg = 0.0;
                            let mut end_angle_deg = 0.0;
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    10 => center[0] = parse_f64(ev),
                                    20 => center[1] = parse_f64(ev),
                                    30 => center[2] = parse_f64(ev),
                                    40 => radius = parse_f64(ev),
                                    50 => start_angle_deg = parse_f64(ev),
                                    51 => end_angle_deg = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::Arc {
                                layer,
                                center,
                                radius,
                                start_angle_deg,
                                end_angle_deg,
                            });
                        }
                        "TEXT" => {
                            let mut layer = "0".to_string();
                            let mut text = String::new();
                            let mut position = [0.0; 3];
                            let mut height = 0.0;
                            let mut rotation_deg = 0.0;
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    1 => text = ev.clone(),
                                    10 => position[0] = parse_f64(ev),
                                    20 => position[1] = parse_f64(ev),
                                    30 => position[2] = parse_f64(ev),
                                    40 => height = parse_f64(ev),
                                    50 => rotation_deg = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::Text {
                                layer,
                                text,
                                position,
                                height,
                                rotation_deg,
                            });
                        }
                        "MTEXT" => {
                            let mut layer = "0".to_string();
                            let mut text = String::new();
                            let mut position = [0.0; 3];
                            let mut height = 0.0;
                            let mut rotation_deg = 0.0;
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    3 => text.push_str(ev),
                                    1 => text.push_str(ev),
                                    10 => position[0] = parse_f64(ev),
                                    20 => position[1] = parse_f64(ev),
                                    30 => position[2] = parse_f64(ev),
                                    40 => height = parse_f64(ev),
                                    50 => rotation_deg = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::MText {
                                layer,
                                text,
                                position,
                                height,
                                rotation_deg,
                            });
                        }
                        "INSERT" => {
                            let mut layer = "0".to_string();
                            let mut block_name = String::new();
                            let mut position = [0.0; 3];
                            let mut scale = [1.0; 3];
                            let mut rotation_deg = 0.0;
                            for (ec, ev) in slice {
                                match *ec {
                                    8 => layer = ev.clone(),
                                    2 => block_name = ev.clone(),
                                    10 => position[0] = parse_f64(ev),
                                    20 => position[1] = parse_f64(ev),
                                    30 => position[2] = parse_f64(ev),
                                    41 => scale[0] = parse_f64(ev),
                                    42 => scale[1] = parse_f64(ev),
                                    43 => scale[2] = parse_f64(ev),
                                    50 => rotation_deg = parse_f64(ev),
                                    _ => {}
                                }
                            }
                            entities.push(DxfEntity::Insert {
                                layer,
                                block_name,
                                position,
                                scale,
                                rotation_deg,
                            });
                        }
                        _ => {}
                    }
                    continue;
                }
                i += 1;
            }
            _ => {
                i += 1;
            }
        }
    }

    // Ensure any layers referenced by entities but absent from TABLES are represented.
    for entity in &entities {
        let l = entity.layer();
        if !l.is_empty() && layer_names_seen.insert(l.to_string()) {
            layers.push(DxfLayer {
                name: l.to_string(),
                color: 7,
                linetype: None,
                lineweight: None,
                flags: 0,
            });
        }
    }

    let mut entity_counts: BTreeMap<String, usize> = BTreeMap::new();
    let mut bbox: Option<[f64; 4]> = None;

    for entity in &entities {
        *entity_counts
            .entry(entity.entity_type().to_string())
            .or_insert(0) += 1;

        if let Some(eb) = entity.bbox_2d() {
            bbox = Some(match bbox {
                None => eb,
                Some([min_x, min_y, max_x, max_y]) => [
                    min_x.min(eb[0]),
                    min_y.min(eb[1]),
                    max_x.max(eb[2]),
                    max_y.max(eb[3]),
                ],
            });
        }
    }

    let (units_name, scale_to_meters) = insunits_info(insunits);

    Ok(DxfDocument {
        insunits,
        units_name: units_name.to_string(),
        scale_to_meters,
        acad_ver,
        layers,
        entities,
        entity_counts,
        bbox_2d: bbox,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_dxf() -> &'static str {
        "\
0\nSECTION\n2\nHEADER\n\
9\n$ACADVER\n1\nAC1024\n\
9\n$INSUNITS\n70\n4\n\
0\nENDSEC\n\
0\nSECTION\n2\nTABLES\n\
0\nTABLE\n2\nLAYER\n\
0\nLAYER\n2\nA-WALL\n70\n0\n62\n7\n6\nContinuous\n370\n50\n\
0\nLAYER\n2\nS-COLS\n70\n0\n62\n3\n6\nContinuous\n370\n50\n\
0\nENDTAB\n\
0\nENDSEC\n\
0\nSECTION\n2\nENTITIES\n\
0\nLINE\n8\nA-WALL\n10\n0.0\n20\n0.0\n30\n0.0\n11\n1000.0\n21\n0.0\n31\n0.0\n\
0\nLWPOLYLINE\n8\nA-WALL\n70\n1\n38\n0.0\n\
10\n0.0\n20\n0.0\n42\n0.0\n\
10\n500.0\n20\n0.0\n42\n0.5\n\
10\n500.0\n20\n400.0\n42\n0.0\n\
10\n0.0\n20\n400.0\n42\n0.0\n\
0\nPOLYLINE\n8\nS-COLS\n70\n1\n\
0\nVERTEX\n8\nS-COLS\n10\n100.0\n20\n100.0\n42\n0.0\n\
0\nVERTEX\n8\nS-COLS\n10\n300.0\n20\n100.0\n42\n0.25\n\
0\nVERTEX\n8\nS-COLS\n10\n300.0\n20\n300.0\n42\n0.0\n\
0\nSEQEND\n8\nS-COLS\n\
0\nCIRCLE\n8\nS-COLS\n10\n200.0\n20\n200.0\n30\n0.0\n40\n50.0\n\
0\nARC\n8\nA-DOOR\n10\n0.0\n20\n0.0\n30\n0.0\n40\n900.0\n50\n0.0\n51\n90.0\n\
0\nTEXT\n8\nA-ROOM-LABEL\n10\n250.0\n20\n250.0\n30\n0.0\n40\n200.0\n50\n0.0\n1\nLIVING ROOM\n\
0\nMTEXT\n8\nA-ROOM-LABEL\n10\n250.0\n20\n150.0\n30\n0.0\n40\n150.0\n50\n0.0\n3\nAREA: \n1\n20.0 m2\n\
0\nINSERT\n8\nS-COLS\n2\nCOL_200X200\n10\n-100.0\n20\n-50.0\n30\n0.0\n41\n1.0\n42\n1.0\n43\n1.0\n50\n45.0\n\
0\nENDSEC\n\
0\nEOF\n"
    }

    #[test]
    fn parses_header_layers_entities_and_bbox() {
        let doc = parse_dxf_str(sample_dxf()).expect("should parse valid DXF");

        assert_eq!(doc.insunits, 4);
        assert_eq!(doc.units_name, "MILLIMETERS");
        assert!((doc.scale_to_meters - 0.001).abs() < 1e-12);
        assert_eq!(doc.acad_ver.as_deref(), Some("AC1024"));

        // 2 declared in TABLES + 2 inferred from ENTITIES (A-DOOR, A-ROOM-LABEL)
        assert_eq!(doc.layers.len(), 4);
        assert!(doc.layers.iter().any(|l| l.name == "A-WALL" && l.color == 7));
        assert!(doc.layers.iter().any(|l| l.name == "S-COLS" && l.color == 3));
        assert!(doc.layers.iter().any(|l| l.name == "A-DOOR"));
        assert!(doc.layers.iter().any(|l| l.name == "A-ROOM-LABEL"));

        assert_eq!(doc.entities.len(), 8);
        assert_eq!(doc.entity_counts.get("LINE"), Some(&1));
        assert_eq!(doc.entity_counts.get("LWPOLYLINE"), Some(&1));
        assert_eq!(doc.entity_counts.get("POLYLINE"), Some(&1));
        assert_eq!(doc.entity_counts.get("CIRCLE"), Some(&1));
        assert_eq!(doc.entity_counts.get("ARC"), Some(&1));
        assert_eq!(doc.entity_counts.get("TEXT"), Some(&1));
        assert_eq!(doc.entity_counts.get("MTEXT"), Some(&1));
        assert_eq!(doc.entity_counts.get("INSERT"), Some(&1));

        // Verify LWPOLYLINE closed + bulge
        match &doc.entities[1] {
            DxfEntity::LwPolyline {
                vertices, closed, ..
            } => {
                assert!(*closed);
                assert_eq!(vertices.len(), 4);
                assert!((vertices[1].bulge - 0.5).abs() < 1e-9);
            }
            other => panic!("Expected LWPOLYLINE, got {:?}", other),
        }

        // Verify POLYLINE/VERTEX/SEQEND
        match &doc.entities[2] {
            DxfEntity::Polyline {
                vertices, closed, ..
            } => {
                assert!(*closed);
                assert_eq!(vertices.len(), 3);
                assert!((vertices[1].bulge - 0.25).abs() < 1e-9);
            }
            other => panic!("Expected POLYLINE, got {:?}", other),
        }

        // Verify TEXT and MTEXT chunk concatenation
        match &doc.entities[5] {
            DxfEntity::Text { text, height, .. } => {
                assert_eq!(text, "LIVING ROOM");
                assert!((height - 200.0).abs() < 1e-9);
            }
            other => panic!("Expected TEXT, got {:?}", other),
        }
        match &doc.entities[6] {
            DxfEntity::MText { text, .. } => {
                assert_eq!(text, "AREA: 20.0 m2");
            }
            other => panic!("Expected MTEXT, got {:?}", other),
        }

        // Verify INSERT
        match &doc.entities[7] {
            DxfEntity::Insert {
                block_name,
                rotation_deg,
                ..
            } => {
                assert_eq!(block_name, "COL_200X200");
                assert!((rotation_deg - 45.0).abs() < 1e-9);
            }
            other => panic!("Expected INSERT, got {:?}", other),
        }

        // Bounding box: min_x=-100 (INSERT), min_y=-50 (INSERT), max_x=1000 (LINE), max_y=900 (ARC)
        let bbox = doc.bbox_2d.expect("bbox should exist");
        assert!((bbox[0] - (-100.0)).abs() < 1e-6);
        assert!((bbox[1] - (-50.0)).abs() < 1e-6);
        assert!((bbox[2] - 1000.0).abs() < 1e-6);
        assert!((bbox[3] - 900.0).abs() < 1e-6);
    }

    #[test]
    fn handles_arc_cardinal_extents_and_json_roundtrip() {
        let dxf = "\
0\nSECTION\n2\nENTITIES\n\
0\nARC\n8\n0\n10\n10.0\n20\n20.0\n40\n5.0\n50\n45.0\n51\n225.0\n\
0\nENDSEC\n0\nEOF\n";
        let doc = parse_dxf_str(dxf).unwrap();
        let bbox = doc.bbox_2d.unwrap();
        // Crosses 90 deg (y=25) and 180 deg (x=5)
        assert!((bbox[0] - 5.0).abs() < 1e-6);
        assert!((bbox[3] - 25.0).abs() < 1e-6);

        let json = serde_json::to_string_pretty(&doc).unwrap();
        let back: DxfDocument = serde_json::from_str(&json).unwrap();
        assert_eq!(back.entities.len(), 1);
    }

    #[test]
    fn rejects_invalid_group_code() {
        let bad = "NOT_A_CODE\nVALUE\n";
        assert!(parse_dxf_str(bad).is_err());
    }
}
