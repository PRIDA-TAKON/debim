use crate::ast::{Grids, ProjectManifest, Storey};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedColumn {
    pub tag: String,
    pub storey: String,
    pub x: f64,
    pub y: f64,
    pub z: f64,
    pub width: f64,
    pub depth: f64,
    pub height: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedBeam {
    pub tag: String,
    pub storey: String,
    pub start: [f64; 3],
    pub end: [f64; 3],
    pub width: f64,
    pub depth: f64,
    pub length: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedWall {
    pub tag: String,
    pub storey: String,
    pub start: [f64; 3],
    pub end: [f64; 3],
    pub thickness: f64,
    pub height: f64,
    pub length: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedSlab {
    pub tag: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub elevation: f64,
    pub thickness: f64,
    pub area: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedSpace {
    pub tag: String,
    pub name: String,
    pub storey: String,
    pub boundary: Vec<[f64; 2]>,
    pub height: f64,
    pub area: f64,
    pub volume: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedRoof {
    pub tag: String,
    pub storey: String,
    pub roof_type: String,
    pub pitch_deg: f64,
    pub boundary: Vec<[f64; 2]>,
    pub elevation: f64,
    pub projected_area: f64,
    pub actual_area: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedStair {
    pub tag: String,
    pub storey: String,
    pub stair_type: String,
    pub width: f64,
    pub total_risers: usize,
    pub waist_thickness: f64,
    pub concrete_volume: f64,
    pub material: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResolvedOpening {
    pub tag: String,
    pub class: String,
    pub storey: String,
    pub host_wall: Option<String>,
    pub width: f64,
    pub height: f64,
    pub sill_height: f64,
    pub area: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ResolvedManifest {
    pub project_name: String,
    pub storeys: Vec<Storey>,
    pub columns: Vec<ResolvedColumn>,
    pub beams: Vec<ResolvedBeam>,
    pub walls: Vec<ResolvedWall>,
    pub slabs: Vec<ResolvedSlab>,
    pub spaces: Vec<ResolvedSpace>,
    pub roofs: Vec<ResolvedRoof>,
    pub stairs: Vec<ResolvedStair>,
    pub openings: Vec<ResolvedOpening>,
}

/// Computes the 2D polygon area using the Shoelace formula (Counter-Clockwise order).
pub fn calc_shoelace_area(polygon: &[[f64; 2]]) -> f64 {
    let n = polygon.len();
    if n < 3 {
        return 0.0;
    }
    let mut area = 0.0;
    for i in 0..n {
        let j = (i + 1) % n;
        area += polygon[i][0] * polygon[j][1];
        area -= polygon[j][0] * polygon[i][1];
    }
    (area / 2.0).abs()
}

/// Resolves a grid expression like "1", "A", "1 + 0.20", "B - 0.50" into exact coordinate.
pub fn resolve_grid_value(val: &serde_json::Value, grid_axes: &HashMap<String, f64>) -> f64 {
    if let Some(num) = val.as_f64() {
        return num;
    }
    if let Some(s) = val.as_str() {
        let s_trim = s.trim();
        // Check for arithmetic expression: "AXIS + OFFSET" or "AXIS - OFFSET"
        if let Some((axis, offset_str)) = s_trim.split_once('+') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base + offset;
        } else if let Some((axis, offset_str)) = s_trim.split_once('-') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base - offset;
        } else {
            return grid_axes.get(s_trim).copied().unwrap_or(0.0);
        }
    }
    0.0
}

/// Resolves a [GX, GY] coordinate tuple
pub fn resolve_point2d(point_val: &serde_json::Value, grids: &Grids) -> [f64; 2] {
    if let Some(arr) = point_val.as_array() {
        if arr.len() >= 2 {
            let x = resolve_grid_value(&arr[0], &grids.axes_x);
            let y = resolve_grid_value(&arr[1], &grids.axes_y);
            return [x, y];
        }
    }
    [0.0, 0.0]
}

pub fn resolve_manifest(manifest: &ProjectManifest) -> ResolvedManifest {
    let mut resolved = ResolvedManifest {
        project_name: manifest.project.name.clone(),
        storeys: manifest.spatial_structure.storeys.clone(),
        ..Default::default()
    };

    let storey_map: HashMap<String, &Storey> = manifest
        .spatial_structure
        .storeys
        .iter()
        .map(|s| (s.id.clone(), s))
        .collect();

    for (idx, elem) in manifest.elements.iter().enumerate() {
        let tag = elem.tag.clone().unwrap_or_else(|| format!("{}-{}", elem.class, idx + 1));
        let material = elem.material.clone().unwrap_or_else(|| "DEFAULT_MAT".to_string());

        match elem.class.as_str() {
            "IfcColumn" => {
                if let Some(placement) = &elem.placement {
                    let point = placement.grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                    let storey_id = placement.base_storey.as_deref().or(placement.storey.as_deref()).unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.5);

                    let (w, d) = if let Some(prof) = &elem.profile {
                        (prof.width.unwrap_or(0.3), prof.depth.unwrap_or(0.3))
                    } else {
                        (elem.width.unwrap_or(0.3), elem.depth.unwrap_or(0.3))
                    };
                    let h = elem.height.unwrap_or(storey_h);

                    resolved.columns.push(ResolvedColumn {
                        tag,
                        storey: storey_id.to_string(),
                        x: point[0] + placement.offset_x,
                        y: point[1] + placement.offset_y,
                        z: storey_elev + placement.offset_z,
                        width: w,
                        depth: d,
                        height: h,
                        material,
                    });
                }
            }
            "IfcBeam" => {
                if let Some(placement) = &elem.placement {
                    let p1 = placement.from_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                    let p2 = placement.to_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);

                    let (w, d) = if let Some(prof) = &elem.profile {
                        (prof.width.unwrap_or(0.2), prof.depth.unwrap_or(0.4))
                    } else {
                        (elem.width.unwrap_or(0.2), elem.depth.unwrap_or(0.4))
                    };

                    let dx = p2[0] - p1[0];
                    let dy = p2[1] - p1[1];
                    let length = (dx * dx + dy * dy).sqrt();

                    resolved.beams.push(ResolvedBeam {
                        tag,
                        storey: storey_id.to_string(),
                        start: [p1[0], p1[1], storey_elev],
                        end: [p2[0], p2[1], storey_elev],
                        width: w,
                        depth: d,
                        length,
                        material,
                    });
                }
            }
            "IfcWall" => {
                if let Some(placement) = &elem.placement {
                    let p1 = placement.from_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                    let p2 = placement.to_grid.as_ref().map(|g| resolve_point2d(g, &manifest.grids)).unwrap_or([0.0, 0.0]);
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.0);

                    let dx = p2[0] - p1[0];
                    let dy = p2[1] - p1[1];
                    let length = (dx * dx + dy * dy).sqrt();
                    let thickness = elem.thickness.unwrap_or(0.15);
                    let height = elem.height.unwrap_or(storey_h);

                    resolved.walls.push(ResolvedWall {
                        tag,
                        storey: storey_id.to_string(),
                        start: [p1[0], p1[1], storey_elev],
                        end: [p2[0], p2[1], storey_elev],
                        thickness,
                        height,
                        length,
                        material,
                    });
                }
            }
            "IfcSlab" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let thickness = elem.thickness.unwrap_or(0.15);

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let area = calc_shoelace_area(&boundary);

                    resolved.slabs.push(ResolvedSlab {
                        tag,
                        storey: storey_id.to_string(),
                        boundary,
                        elevation: storey_elev + placement.offset_z,
                        thickness,
                        area,
                        material,
                    });
                }
            }
            "IfcSpace" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let height = elem.height.unwrap_or(2.8);

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let area = calc_shoelace_area(&boundary);
                    let volume = area * height;

                    resolved.spaces.push(ResolvedSpace {
                        tag,
                        name: elem.name.clone().unwrap_or_else(|| "Room".to_string()),
                        storey: storey_id.to_string(),
                        boundary,
                        height,
                        area,
                        volume,
                    });
                }
            }
            "IfcRoof" => {
                if let Some(placement) = &elem.placement {
                    let storey_id = placement.storey.as_deref().unwrap_or("L1");
                    let storey_elev = storey_map.get(storey_id).map(|s| s.elevation).unwrap_or(0.0);
                    let pitch_deg = elem.pitch_deg.unwrap_or(30.0);
                    let pitch_rad = pitch_deg.to_radians();

                    let boundary: Vec<[f64; 2]> = if let Some(pts) = &placement.boundary_points {
                        pts.clone()
                    } else if let Some(b) = &placement.boundary {
                        b.iter().map(|pt| resolve_point2d(pt, &manifest.grids)).collect()
                    } else {
                        Vec::new()
                    };

                    let proj_area = calc_shoelace_area(&boundary);
                    let actual_area = if pitch_rad.cos().abs() > 0.001 {
                        proj_area / pitch_rad.cos()
                    } else {
                        proj_area
                    };

                    resolved.roofs.push(ResolvedRoof {
                        tag,
                        storey: storey_id.to_string(),
                        roof_type: elem.roof_type.clone().unwrap_or_else(|| "GABLE".to_string()),
                        pitch_deg,
                        boundary,
                        elevation: storey_elev + placement.offset_z,
                        projected_area: proj_area,
                        actual_area,
                        material,
                    });
                }
            }
            "IfcStair" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let width = elem.width.unwrap_or(1.10);
                let waist = elem.waist_thickness.unwrap_or(0.15);
                let steps = elem.flight_steps.clone().unwrap_or_else(|| vec![18]);
                let total_risers: usize = steps.iter().sum();

                // Approximate stair concrete volume: waist slab + step triangles
                let storey_h = storey_map.get(storey_id).map(|s| s.height).unwrap_or(3.5);
                let run_length = (total_risers as f64) * 0.25;
                let slope_length = (run_length * run_length + storey_h * storey_h).sqrt();
                let waist_vol = slope_length * width * waist;
                let steps_vol = (total_risers as f64) * (0.25 * (storey_h / total_risers as f64) / 2.0) * width;
                let concrete_vol = waist_vol + steps_vol;

                resolved.stairs.push(ResolvedStair {
                    tag,
                    storey: storey_id.to_string(),
                    stair_type: elem.stair_type.clone().unwrap_or_else(|| "DOG_LEG".to_string()),
                    width,
                    total_risers,
                    waist_thickness: waist,
                    concrete_volume: concrete_vol,
                    material,
                });
            }
            "IfcDoor" | "IfcWindow" => {
                let storey_id = elem.placement.as_ref().and_then(|p| p.storey.as_deref()).unwrap_or("L1");
                let w = elem.overall_width.or(elem.width).unwrap_or(0.9);
                let h = elem.overall_height.or(elem.height).unwrap_or(2.0);
                let sill = elem.sill_height.unwrap_or(0.0);

                resolved.openings.push(ResolvedOpening {
                    tag,
                    class: elem.class.clone(),
                    storey: storey_id.to_string(),
                    host_wall: elem.host_wall.clone(),
                    width: w,
                    height: h,
                    sill_height: sill,
                    area: w * h,
                });
            }
            _ => {}
        }
    }

    resolved
}
