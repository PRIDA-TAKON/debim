use crate::ast::{Grids, ProjectManifest, RadialGrid, Storey};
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
    #[serde(default)]
    pub rotation_deg: f64,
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
    #[serde(default)]
    pub grids: Grids,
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

/// Extracts the base axis name from an expression like "R1 + 0.50" -> Some("R1").
fn extract_axis_name(val: &serde_json::Value) -> Option<&str> {
    let s = val.as_str()?.trim();
    if let Some((axis, _)) = s.split_once('+') {
        Some(axis.trim())
    } else if let Some((axis, _)) = s.split_once('-') {
        let a = axis.trim();
        if a.is_empty() {
            None
        } else {
            Some(a)
        }
    } else {
        Some(s)
    }
}

/// Resolves a grid expression like "1", "A", "1 + 0.20", "B - 0.50" into exact coordinate.
pub fn resolve_grid_value(val: &serde_json::Value, grid_axes: &HashMap<String, f64>) -> f64 {
    if let Some(num) = val.as_f64() {
        return num;
    }
    if let Some(s) = val.as_str() {
        let s_trim = s.trim();
        // Exact axis lookup first (handles numeric axis names like "1", "2")
        if let Some(&axis_val) = grid_axes.get(s_trim) {
            return axis_val;
        }
        // Fallback to literal number string (e.g. "-30", "12.5")
        if let Ok(num) = s_trim.parse::<f64>() {
            return num;
        }
        // Check for arithmetic expression: "AXIS + OFFSET" or "AXIS - OFFSET"
        if let Some((axis, offset_str)) = s_trim.split_once('+') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base + offset;
        } else if let Some((axis, offset_str)) = s_trim.split_once('-') {
            let base = grid_axes.get(axis.trim()).copied().unwrap_or(0.0);
            let offset: f64 = offset_str.trim().parse().unwrap_or(0.0);
            return base - offset;
        }
    }
    0.0
}

/// Resolves a polar (r, theta_deg) coordinate on a RadialGrid into Cartesian [x, y] and angle (deg).
pub fn resolve_radial_point(
    r_val: &serde_json::Value,
    theta_val: &serde_json::Value,
    radial: &RadialGrid,
) -> ([f64; 2], f64) {
    let r = resolve_grid_value(r_val, &radial.axes_r);
    let theta_deg = resolve_grid_value(theta_val, &radial.axes_theta);
    let theta_rad = theta_deg.to_radians();
    let x = radial.origin[0] + r * theta_rad.cos();
    let y = radial.origin[1] + r * theta_rad.sin();
    ([x, y], theta_deg)
}

/// Resolves a 2D point from either Cartesian [GX, GY] or Radial ({ r, theta, radial? } / [GR, GT]).
/// Returns ([x, y], Some(theta_deg)) for radial placements, or ([x, y], None) for Cartesian placements.
pub fn resolve_point2d_with_angle(point_val: &serde_json::Value, grids: &Grids) -> ([f64; 2], Option<f64>) {
    // 1. Explicit object syntax: { "r": "R1", "theta": "T2" } or { "radial": "atrium", "r": "R1", "theta": "T2" }
    if let Some(obj) = point_val.as_object() {
        if let (Some(r_val), Some(theta_val)) = (obj.get("r"), obj.get("theta")) {
            let target_radial = obj
                .get("radial")
                .and_then(|v| v.as_str())
                .and_then(|name| grids.radial_grids.get(name))
                .or(grids.radial.as_ref());

            if let Some(rg) = target_radial {
                let (pt, angle) = resolve_radial_point(r_val, theta_val, rg);
                return (pt, Some(angle));
            } else {
                // Allow pure numeric polar { r: 5.0, theta: 45.0 } around origin [0, 0]
                let default_rg = RadialGrid::default();
                let (pt, angle) = resolve_radial_point(r_val, theta_val, &default_rg);
                return (pt, Some(angle));
            }
        }
    }

    // 2. Tuple syntax: [GX, GY] or [GR, GT]
    if let Some(arr) = point_val.as_array() {
        if arr.len() >= 2 {
            // Check if this tuple matches a radial grid when not present in Cartesian axes
            let in_cartesian_x = extract_axis_name(&arr[0])
                .map(|a| grids.axes_x.contains_key(a))
                .unwrap_or(false);
            let in_cartesian_y = extract_axis_name(&arr[1])
                .map(|a| grids.axes_y.contains_key(a))
                .unwrap_or(false);

            if !in_cartesian_x && !in_cartesian_y {
                if let Some(rg) = &grids.radial {
                    let in_radial_r = extract_axis_name(&arr[0])
                        .map(|a| rg.axes_r.contains_key(a))
                        .unwrap_or(false);
                    let in_radial_t = extract_axis_name(&arr[1])
                        .map(|a| rg.axes_theta.contains_key(a))
                        .unwrap_or(false);

                    if in_radial_r || in_radial_t {
                        let (pt, angle) = resolve_radial_point(&arr[0], &arr[1], rg);
                        return (pt, Some(angle));
                    }
                }
            }

            let x = resolve_grid_value(&arr[0], &grids.axes_x);
            let y = resolve_grid_value(&arr[1], &grids.axes_y);
            return ([x, y], None);
        }
    }

    ([0.0, 0.0], None)
}

/// Resolves a [GX, GY] or radial coordinate tuple into [x, y].
pub fn resolve_point2d(point_val: &serde_json::Value, grids: &Grids) -> [f64; 2] {
    resolve_point2d_with_angle(point_val, grids).0
}

pub fn resolve_manifest(manifest: &ProjectManifest) -> ResolvedManifest {
    let mut resolved = ResolvedManifest {
        project_name: manifest.project.name.clone(),
        storeys: manifest.spatial_structure.storeys.clone(),
        grids: manifest.grids.clone(),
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
                    let (point, angle_opt) = placement
                        .grid
                        .as_ref()
                        .map(|g| resolve_point2d_with_angle(g, &manifest.grids))
                        .unwrap_or(([0.0, 0.0], None));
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
                        rotation_deg: angle_opt.unwrap_or(0.0),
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::step_writer::compile_to_native_ifc4;

    #[test]
    fn test_radial_grid_resolution_and_offsets() {
        let yaml = r#"
project:
  name: "Radial Dome Test"
spatial_structure:
  storeys:
    - id: L1
      name: Ground
      elevation: 0.0
      height: 4.0
grids:
  axes_x:
    "1": 0.0
    "2": 6.0
  axes_y:
    "A": 0.0
    "B": 5.0
  radial:
    origin: [10.0, 20.0]
    axes_r:
      R1: 5.0
      R2: 10.0
    axes_theta:
      T1: 0.0
      T2: 90.0
      T3: 180.0
  radial_grids:
    annex:
      origin: [50.0, 0.0]
      axes_r:
        R1: 4.0
      axes_theta:
        T1: 90.0
elements:
  - class: IfcColumn
    tag: C-CART
    placement:
      grid: ["2", "B"]
      storey: L1
  - class: IfcColumn
    tag: C-RAD-OBJ
    placement:
      grid: { r: "R1 + 1.0", theta: "T2" }
      storey: L1
  - class: IfcColumn
    tag: C-RAD-ARR
    placement:
      grid: ["R2", "T1"]
      storey: L1
  - class: IfcColumn
    tag: C-RAD-NAMED
    placement:
      grid: { radial: "annex", r: "R1", theta: "T1" }
      storey: L1
  - class: IfcWall
    tag: W-SPOKE
    placement:
      from_grid: { r: "R1", theta: "T1" }
      to_grid: { r: "R2", theta: "T2" }
      storey: L1
"#;

        let manifest: ProjectManifest = serde_yaml::from_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);

        assert_eq!(resolved.columns.len(), 4);

        // 1. Cartesian column still works identically
        let c_cart = &resolved.columns[0];
        assert!((c_cart.x - 6.0).abs() < 1e-6);
        assert!((c_cart.y - 5.0).abs() < 1e-6);
        assert!((c_cart.rotation_deg - 0.0).abs() < 1e-6);

        // 2. Radial object syntax with offset: origin (10,20), r=6.0, theta=90deg -> (10, 26)
        let c_rad_obj = &resolved.columns[1];
        assert!((c_rad_obj.x - 10.0).abs() < 1e-6);
        assert!((c_rad_obj.y - 26.0).abs() < 1e-6);
        assert!((c_rad_obj.rotation_deg - 90.0).abs() < 1e-6);

        // 3. Radial array shorthand: origin (10,20), r=10.0, theta=0deg -> (20, 20)
        let c_rad_arr = &resolved.columns[2];
        assert!((c_rad_arr.x - 20.0).abs() < 1e-6);
        assert!((c_rad_arr.y - 20.0).abs() < 1e-6);
        assert!((c_rad_arr.rotation_deg - 0.0).abs() < 1e-6);

        // 4. Named radial grid "annex": origin (50,0), r=4.0, theta=90deg -> (50, 4)
        let c_named = &resolved.columns[3];
        assert!((c_named.x - 50.0).abs() < 1e-6);
        assert!((c_named.y - 4.0).abs() < 1e-6);
        assert!((c_named.rotation_deg - 90.0).abs() < 1e-6);

        // 5. Wall from (15, 20) to (10, 30) -> length = sqrt(25 + 100) = sqrt(125)
        assert_eq!(resolved.walls.len(), 1);
        let wall = &resolved.walls[0];
        assert!((wall.start[0] - 15.0).abs() < 1e-6);
        assert!((wall.start[1] - 20.0).abs() < 1e-6);
        assert!((wall.end[0] - 10.0).abs() < 1e-6);
        assert!((wall.end[1] - 30.0).abs() < 1e-6);
        assert!((wall.length - 125.0_f64.sqrt()).abs() < 1e-6);

        // 6. IFC4 STEP export emits IFCGRID (.RADIAL.) and IFCCIRCLE
        let ifc = compile_to_native_ifc4(&resolved);
        assert!(ifc.contains("IFCGRID("));
        assert!(ifc.contains(".RADIAL."));
        assert!(ifc.contains("IFCCIRCLE("));
        assert!(ifc.contains("IFCGRIDAXIS('R1'"));
        assert!(ifc.contains("IFCGRIDAXIS('T2'"));
    }
}
