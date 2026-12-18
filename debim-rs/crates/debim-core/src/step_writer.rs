use crate::ast::RadialGrid;
use crate::spatial::{
    ResolvedBeam, ResolvedColumn, ResolvedManifest, ResolvedRoof, ResolvedSlab, ResolvedSpace,
    ResolvedWall,
};
use std::collections::HashMap;
use std::fmt::Write;

/// Generates a deterministic, collision-free 22-character IFC base64 GUID.
pub fn generate_ifc_guid(counter: usize) -> String {
    const CHARS: &[u8] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$";
    // Mix counter with a simple SplitMix64-style bijective hash for unique 128-bit-like spread
    let mut x = (counter as u64).wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut s = String::with_capacity(22);
    // First char in IFC GUID is limited to '0'..'3' (2 bits)
    s.push(CHARS[(x & 0x3) as usize] as char);
    for _ in 0..21 {
        x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        x = x ^ (x >> 31);
        s.push(CHARS[(x & 0x3F) as usize] as char);
    }
    s
}

fn escape_step_str(s: &str) -> String {
    s.replace('\'', "''")
}

pub fn compile_to_native_ifc4(resolved: &ResolvedManifest) -> String {
    let mut out = String::with_capacity(65536);
    let mut id: usize = 1;
    let mut guid_counter: usize = 1;
    let mut next_guid = || {
        let g = generate_ifc_guid(guid_counter);
        guid_counter += 1;
        g
    };

    let proj_name = escape_step_str(&resolved.project_name);

    // STEP Header
    out.push_str("ISO-10303-21;\nHEADER;\n");
    out.push_str("FILE_DESCRIPTION(('ViewDefinition [CoordinationView_V2.0]'),'2;1');\n");
    let _ = writeln!(
        out,
        "FILE_NAME('{}.ifc','2026-12-05T00:00:00',('deBIM Rust Core'),('deBIM'),'debim-rs 2.0.0','debim-rs','');",
        proj_name
    );
    out.push_str("FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n");

    // Standard Project Preamble
    let org_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCORGANIZATION($,'deBIM Team',$,$,$);", org_id);

    let app_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCAPPLICATION(#{},'2.0.0','debim','debim-rs');", app_id, org_id);

    let person_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCPERSON($,'Engineer',$,$,$,$,$,$);", person_id);

    let person_org_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCPERSONANDORGANIZATION(#{},#{},$);", person_org_id, person_id, org_id);

    let owner_hist_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCOWNERHISTORY(#{},#{},$,.ADDED.,$,$,$,0);", owner_hist_id, person_org_id, app_id);

    let unit_l = id; id += 1;
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);", unit_l);
    let unit_a = id; id += 1;
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);", unit_a);
    let unit_v = id; id += 1;
    let _ = writeln!(out, "#{}=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);", unit_v);
    let units_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCUNITASSIGNMENT((#{},#{},#{}));", units_id, unit_l, unit_a, unit_v);

    let dir_z = id; id += 1;
    let _ = writeln!(out, "#{}=IFCDIRECTION((0.,0.,1.));", dir_z);
    let dir_x = id; id += 1;
    let _ = writeln!(out, "#{}=IFCDIRECTION((1.,0.,0.));", dir_x);
    let pt_orig = id; id += 1;
    let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,0.));", pt_orig);
    let axis3d = id; id += 1;
    let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", axis3d, pt_orig, dir_z, dir_x);

    let ctx_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{},$);", ctx_id, axis3d);

    let proj_id = id; id += 1;
    let _ = writeln!(
        out,
        "#{}=IFCPROJECT('{}',#{},'{}',$,$,$,$,(#{}),#{});",
        proj_id, next_guid(), owner_hist_id, proj_name, ctx_id, units_id
    );

    let site_loc = id; id += 1;
    let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", site_loc, axis3d);
    let site_id = id; id += 1;
    let _ = writeln!(
        out,
        "#{}=IFCSITE('{}',#{},'Default Site',$,$,#{},$,$,.ELEMENT.,$,$,$,$,$);",
        site_id, next_guid(), owner_hist_id, site_loc
    );

    let bldg_loc = id; id += 1;
    let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", bldg_loc, site_loc, axis3d);
    let bldg_id = id; id += 1;
    let _ = writeln!(
        out,
        "#{}=IFCBUILDING('{}',#{},'Default Building',$,$,#{},$,$,.ELEMENT.,$,$,$);",
        bldg_id, next_guid(), owner_hist_id, bldg_loc
    );

    // Spatial Hierarchy: Project -> Site -> Building
    let rel_proj_site = id; id += 1;
    let _ = writeln!(
        out,
        "#{}=IFCRELAGGREGATES('{}',#{},'ProjectSite',$,#{},(#{}));",
        rel_proj_site, next_guid(), owner_hist_id, proj_id, site_id
    );
    let rel_site_bldg = id; id += 1;
    let _ = writeln!(
        out,
        "#{}=IFCRELAGGREGATES('{}',#{},'SiteBuilding',$,#{},(#{}));",
        rel_site_bldg, next_guid(), owner_hist_id, site_id, bldg_id
    );

    // Building Storeys
    let mut storey_ids: Vec<usize> = Vec::new();
    let mut storey_id_map: HashMap<String, usize> = HashMap::new();
    let mut storey_elements: HashMap<usize, Vec<usize>> = HashMap::new();
    let mut storey_spaces: HashMap<usize, Vec<usize>> = HashMap::new();

    if resolved.storeys.is_empty() {
        let s_loc = id; id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", s_loc, bldg_loc, axis3d);
        let s_id = id; id += 1;
        let _ = writeln!(
            out,
            "#{}=IFCBUILDINGSTOREY('{}',#{},'L1',$,$,#{},$,$,.ELEMENT.,0.);",
            s_id, next_guid(), owner_hist_id, s_loc
        );
        storey_ids.push(s_id);
        storey_id_map.insert("L1".to_string(), s_id);
    } else {
        for s in &resolved.storeys {
            let pt_s = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,{:.3}));", pt_s, s.elevation);
            let ax_s = id; id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", ax_s, pt_s, dir_z, dir_x);
            let s_loc = id; id += 1;
            let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", s_loc, bldg_loc, ax_s);
            let s_id = id; id += 1;
            let s_name = if s.name.is_empty() { &s.id } else { &s.name };
            let _ = writeln!(
                out,
                "#{}=IFCBUILDINGSTOREY('{}',#{},'{}',$,$,#{},$,$,.ELEMENT.,{:.3});",
                s_id, next_guid(), owner_hist_id, escape_step_str(s_name), s_loc, s.elevation
            );
            storey_ids.push(s_id);
            storey_id_map.insert(s.id.clone(), s_id);
        }
    }

    let default_storey_id = storey_ids[0];
    let rel_bldg_storeys = id; id += 1;
    let storey_refs: Vec<String> = storey_ids.iter().map(|sid| format!("#{}", sid)).collect();
    let _ = writeln!(
        out,
        "#{}=IFCRELAGGREGATES('{}',#{},'BuildingStoreys',$,#{},({}));",
        rel_bldg_storeys, next_guid(), owner_hist_id, bldg_id, storey_refs.join(",")
    );

    // Helper: write extruded polygon solid from 2D boundary
    let write_polygon_extrusion =
        |out: &mut String, id: &mut usize, boundary: &[[f64; 2]], elevation: f64, depth: f64| -> Option<(usize, usize)> {
            if boundary.len() < 3 || depth.abs() < 1e-6 {
                return None;
            }
            let pt = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,{:.3}));", pt, elevation);
            let pl_axis = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
            let loc = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

            let mut pt_ids: Vec<usize> = Vec::with_capacity(boundary.len() + 1);
            for p in boundary {
                let pid = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3}));", pid, p[0], p[1]);
                pt_ids.push(pid);
            }
            // Close the polyline
            pt_ids.push(pt_ids[0]);
            let pt_refs: Vec<String> = pt_ids.iter().map(|pid| format!("#{}", pid)).collect();
            let poly = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCPOLYLINE(({}));", poly, pt_refs.join(","));

            let prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,#{});", prof, poly);

            let solid = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, depth);

            let shape_rep = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

            let prod_shape = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
            Some((loc, prod_shape))
        };

    // 1. Columns
    let write_column = |out: &mut String, id: &mut usize, guid: String, col: &ResolvedColumn| -> usize {
        let pt = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, col.x, col.y, col.z);
        let col_dir_x = if col.rotation_deg.abs() > 1e-6 {
            let rad = col.rotation_deg.to_radians();
            let d_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", d_id, rad.cos(), rad.sin());
            d_id
        } else {
            dir_x
        };
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, col_dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let pt_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
        let ax_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);

        let prof = *id; *id += 1;
        if col.is_circle {
            let _ = writeln!(out, "#{}=IFCCIRCLEPROFILEDEF(.AREA.,'ColProfile',#{},{:.4});", prof, ax_prof, col.width * 0.5);
        } else {
            let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'ColProfile',#{},{:.3},{:.3});", prof, ax_prof, col.width, col.depth);
        }

        let solid = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, col.height);

        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

        let col_id = *id; *id += 1;
        let tag = escape_step_str(&col.tag);
        let _ = writeln!(
            out,
            "#{}=IFCCOLUMN('{}',#{},'{}',$,$,#{},#{},'{}',.COLUMN.);",
            col_id, guid, owner_hist_id, tag, loc, prod_shape, tag
        );
        col_id
    };

    for col in &resolved.columns {
        let cid = write_column(&mut out, &mut id, next_guid(), col);
        let sid = storey_id_map.get(&col.storey).copied().unwrap_or(default_storey_id);
        storey_elements.entry(sid).or_default().push(cid);
    }

    // 2. Beams
    let write_beam = |out: &mut String, id: &mut usize, guid: String, b: &ResolvedBeam| -> Option<usize> {
        if b.length < 1e-4 {
            return None;
        }
        let dx = b.end[0] - b.start[0];
        let dy = b.end[1] - b.start[1];
        let pt = *id; *id += 1;
        // Beam top sits at storey elevation, extrude downwards by depth via local Z offset
        let _ = writeln!(
            out,
            "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));",
            pt, b.start[0], b.start[1], b.start[2] - b.depth
        );
        let beam_dir_x = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", beam_dir_x, dx / b.length, dy / b.length);
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, beam_dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        // Shift profile center to (length/2, 0) so beam starts at start_point and ends at end_point
        let pt_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},0.));", pt_prof, b.length / 2.0);
        let ax_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);

        let prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'BeamProfile',#{},{:.3},{:.3});", prof, ax_prof, b.length, b.width);

        let solid = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, b.depth);

        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

        let beam_id = *id; *id += 1;
        let tag = escape_step_str(&b.tag);
        let _ = writeln!(
            out,
            "#{}=IFCBEAM('{}',#{},'{}',$,$,#{},#{},'{}',.BEAM.);",
            beam_id, guid, owner_hist_id, tag, loc, prod_shape, tag
        );
        Some(beam_id)
    };

    for beam in &resolved.beams {
        if let Some(bid) = write_beam(&mut out, &mut id, next_guid(), beam) {
            let sid = storey_id_map.get(&beam.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(bid);
        }
    }

    // 3. Walls
    let write_wall = |out: &mut String, id: &mut usize, guid: String, w: &ResolvedWall| -> Option<usize> {
        if w.length < 1e-4 {
            return None;
        }
        if w.is_curved {
            if let (Some(center), Some(radius), Some(a0), Some(sweep)) =
                (w.arc_center, w.arc_radius, w.arc_start_angle, w.arc_sweep_rad)
            {
                let pt = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,{:.3}));", pt, w.start[2]);
                let pl_axis = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
                let loc = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

                let footprint = crate::spatial::arc_wall_footprint(
                    center,
                    radius,
                    a0,
                    sweep,
                    w.thickness,
                    w.arc_segments,
                );
                let mut pt_ids: Vec<usize> = Vec::with_capacity(footprint.len() + 1);
                for p in &footprint {
                    let pid = *id; *id += 1;
                    let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.4},{:.4}));", pid, p[0], p[1]);
                    pt_ids.push(pid);
                }
                if let Some(&first_id) = pt_ids.first() {
                    pt_ids.push(first_id);
                }
                let pt_refs: Vec<String> = pt_ids.iter().map(|pid| format!("#{}", pid)).collect();
                let poly = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCPOLYLINE(({}));", poly, pt_refs.join(","));

                let prof = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'WallProfile',#{});", prof, poly);

                let solid = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, w.height);

                let shape_rep = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

                let prod_shape = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

                let wall_id = *id; *id += 1;
                let tag = escape_step_str(&w.tag);
                let _ = writeln!(
                    out,
                    "#{}=IFCWALL('{}',#{},'{}',$,$,#{},#{},'{}',.STANDARD.);",
                    wall_id, guid, owner_hist_id, tag, loc, prod_shape, tag
                );
                return Some(wall_id);
            }
        }
        let pt = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, w.start[0], w.start[1], w.start[2]);
        let dx = w.end[0] - w.start[0];
        let dy = w.end[1] - w.start[1];
        let wall_dir_x = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", wall_dir_x, dx / w.length, dy / w.length);
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, wall_dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let has_sloped_profile = w.top_profile.as_ref().map_or(false, |tp| {
            if tp.len() < 2 {
                return false;
            }
            let min_h = tp.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
            let max_h = tp.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
            (max_h - min_h) > 1e-4
        });

        let solid = if has_sloped_profile {
            let tp = w.top_profile.as_ref().unwrap();
            let mut poly_pts: Vec<[f64; 2]> = vec![[tp[0][0], 0.0], [tp.last().unwrap()[0], 0.0]];
            for pt in tp.iter().rev() {
                let prev = *poly_pts.last().unwrap();
                if (pt[0] - prev[0]).hypot(pt[1] - prev[1]) > 1e-6 {
                    poly_pts.push(*pt);
                }
            }
            let mut pt_ids: Vec<usize> = Vec::with_capacity(poly_pts.len() + 1);
            for p in &poly_pts {
                let pid = *id; *id += 1;
                let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.4},{:.4}));", pid, p[0], p[1]);
                pt_ids.push(pid);
            }
            if let Some(&first_id) = pt_ids.first() {
                pt_ids.push(first_id);
            }
            let pt_refs: Vec<String> = pt_ids.iter().map(|pid| format!("#{}", pid)).collect();
            let poly = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCPOLYLINE(({}));", poly, pt_refs.join(","));
            let prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'WallProfile',#{});", prof, poly);

            let solid_pt = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,{:.4},0.));", solid_pt, w.thickness / 2.0);
            let dir_neg_y = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION((0.,-1.,0.));", dir_neg_y);
            let solid_axis = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", solid_axis, solid_pt, dir_neg_y, dir_x);
            let s_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", s_id, prof, solid_axis, dir_z, w.thickness);
            s_id
        } else {
            let pt_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},0.));", pt_prof, w.length / 2.0);
            let ax_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);

            let prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'WallProfile',#{},{:.3},{:.3});", prof, ax_prof, w.length, w.thickness);

            let s_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", s_id, prof, axis3d, dir_z, w.height);
            s_id
        };

        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

        let wall_id = *id; *id += 1;
        let tag = escape_step_str(&w.tag);
        let _ = writeln!(
            out,
            "#{}=IFCWALL('{}',#{},'{}',$,$,#{},#{},'{}',.STANDARD.);",
            wall_id, guid, owner_hist_id, tag, loc, prod_shape, tag
        );
        Some(wall_id)
    };

    let mut wall_id_map: HashMap<String, usize> = HashMap::new();
    for wall in &resolved.walls {
        if let Some(wid) = write_wall(&mut out, &mut id, next_guid(), wall) {
            wall_id_map.insert(wall.tag.clone(), wid);
            let sid = storey_id_map.get(&wall.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(wid);
        }
    }

    // 3b. Curtain Walls
    for cw in &resolved.curtain_walls {
        let wall_equiv = ResolvedWall {
            tag: cw.tag.clone(),
            storey: cw.storey.clone(),
            start: cw.start,
            end: cw.end,
            thickness: cw.thickness,
            height: cw.height,
            length: cw.length,
            material: cw.material.clone(),
            is_curved: false,
            arc_center: None,
            arc_radius: None,
            arc_start_angle: None,
            arc_sweep_rad: None,
            arc_segments: 24,
            top_profile: None,
        };
        if wall_equiv.length >= 1e-4 {
            let dx = wall_equiv.end[0] - wall_equiv.start[0];
            let dy = wall_equiv.end[1] - wall_equiv.start[1];
            let pt = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, wall_equiv.start[0], wall_equiv.start[1], wall_equiv.start[2]);
            let dir = id; id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", dir, dx / wall_equiv.length, dy / wall_equiv.length);
            let pl_axis = id; id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir);
            let loc = id; id += 1;
            let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

            let pt_prof = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},0.));", pt_prof, wall_equiv.length / 2.0);
            let ax_prof = id; id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);
            let prof = id; id += 1;
            let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'CurtainWallProfile',#{},{:.3},{:.3});", prof, ax_prof, wall_equiv.length, wall_equiv.thickness);
            let solid = id; id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, wall_equiv.height);
            let shape_rep = id; id += 1;
            let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);
            let prod_shape = id; id += 1;
            let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

            let cw_id = id; id += 1;
            let tag = escape_step_str(&cw.tag);
            let ptype = match cw.predefined_type.to_uppercase().as_str() {
                "USERDEFINED" | "POST_AND_BEAM" | "UNITIZED" | "STICK" => ".USERDEFINED.",
                _ => ".NOTDEFINED.",
            };
            let _ = writeln!(
                out,
                "#{}=IFCCURTAINWALL('{}',#{},'{}',$,$,#{},#{},'{}',{});",
                cw_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag, ptype
            );
            let sid = storey_id_map.get(&cw.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(cw_id);
        }
    }

    // 4. Slabs
    for slab in &resolved.slabs {
        let s: &ResolvedSlab = slab;
        if let Some((loc, prod_shape)) = write_polygon_extrusion(&mut out, &mut id, &s.boundary, s.elevation - s.thickness, s.thickness) {
            let slab_id = id; id += 1;
            let tag = escape_step_str(&s.tag);
            let _ = writeln!(
                out,
                "#{}=IFCSLAB('{}',#{},'{}',$,$,#{},#{},'{}',.FLOOR.);",
                slab_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag
            );
            let sid = storey_id_map.get(&s.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(slab_id);
        }
    }

    // 5. Roofs
    for roof in &resolved.roofs {
        let r: &ResolvedRoof = roof;
        let roof_enum = match r.roof_type.to_uppercase().as_str() {
            "HIP" => ".HIP_ROOF.",
            "GABLE" => ".GABLE_ROOF.",
            "SHED" | "MONO_PITCH" => ".SHED_ROOF.",
            "FLAT" => ".FLAT_ROOF.",
            _ => if r.pitch_deg > 0.5 { ".HIP_ROOF." } else { ".FLAT_ROOF." },
        };
        let shape_opt = if r.pitch_deg > 0.5 && r.boundary.len() >= 3 {
            let n = r.boundary.len();
            let cx = r.boundary.iter().map(|p| p[0]).sum::<f64>() / (n as f64);
            let cy = r.boundary.iter().map(|p| p[1]).sum::<f64>() / (n as f64);
            let xs_min = r.boundary.iter().map(|p| p[0]).fold(f64::INFINITY, f64::min);
            let xs_max = r.boundary.iter().map(|p| p[0]).fold(f64::NEG_INFINITY, f64::max);
            let ys_min = r.boundary.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
            let ys_max = r.boundary.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
            let half_span = ((xs_max - xs_min).min(ys_max - ys_min) * 0.5).max(0.5);
            let apex_z = r.elevation + half_span * r.pitch_deg.to_radians().tan();

            let loc = id; id += 1;
            let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, axis3d);

            let mut eave_pts: Vec<usize> = Vec::with_capacity(n);
            for p in &r.boundary {
                let pid = id; id += 1;
                let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pid, p[0], p[1], r.elevation);
                eave_pts.push(pid);
            }
            let apex_pt = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", apex_pt, cx, cy, apex_z);

            let mut face_ids: Vec<usize> = Vec::with_capacity(n + 1);
            let base_refs: Vec<String> = eave_pts.iter().rev().map(|p| format!("#{}", p)).collect();
            let base_loop = id; id += 1;
            let _ = writeln!(out, "#{}=IFCPOLYLOOP(({}));", base_loop, base_refs.join(","));
            let base_bound = id; id += 1;
            let _ = writeln!(out, "#{}=IFCFACEOUTERBOUND(#{},.T.);", base_bound, base_loop);
            let base_face = id; id += 1;
            let _ = writeln!(out, "#{}=IFCFACE((#{}));", base_face, base_bound);
            face_ids.push(base_face);

            for i in 0..n {
                let p_a = eave_pts[i];
                let p_b = eave_pts[(i + 1) % n];
                let lp = id; id += 1;
                let _ = writeln!(out, "#{}=IFCPOLYLOOP((#{},#{},#{}));", lp, p_a, p_b, apex_pt);
                let bd = id; id += 1;
                let _ = writeln!(out, "#{}=IFCFACEOUTERBOUND(#{},.T.);", bd, lp);
                let fc = id; id += 1;
                let _ = writeln!(out, "#{}=IFCFACE((#{}));", fc, bd);
                face_ids.push(fc);
            }

            let face_refs: Vec<String> = face_ids.iter().map(|f| format!("#{}", f)).collect();
            let shell = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCLOSEDSHELL(({}));", shell, face_refs.join(","));
            let brep = id; id += 1;
            let _ = writeln!(out, "#{}=IFCFACETEDBREP(#{});", brep, shell);
            let shape_rep = id; id += 1;
            let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','Brep',(#{}));", shape_rep, ctx_id, brep);
            let prod_shape = id; id += 1;
            let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
            Some((loc, prod_shape))
        } else {
            write_polygon_extrusion(&mut out, &mut id, &r.boundary, r.elevation, 0.20)
        };
        if let Some((loc, prod_shape)) = shape_opt {
            let roof_id = id; id += 1;
            let tag = escape_step_str(&r.tag);
            let _ = writeln!(
                out,
                "#{}=IFCROOF('{}',#{},'{}',$,$,#{},#{},'{}',{});",
                roof_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag, roof_enum
            );
            let sid = storey_id_map.get(&r.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(roof_id);
        }
    }

    // 5b. Stairs
    let write_box_product = |out: &mut String, id: &mut usize, pos: [f64; 3], w: f64, d: f64, h: f64, rot_deg: f64, prof_name: &str| -> (usize, usize) {
        let pt = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, pos[0], pos[1], pos[2]);
        let box_dir_x = if rot_deg.abs() > 1e-6 {
            let rad = rot_deg.to_radians();
            let d_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", d_id, rad.cos(), rad.sin());
            d_id
        } else {
            dir_x
        };
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, box_dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let pt_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
        let ax_prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);
        let prof = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'{}',#{},{:.4},{:.4});", prof, prof_name, ax_prof, w.max(0.001), d.max(0.001));
        let solid = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.4});", solid, prof, axis3d, dir_z, h.max(0.001));
        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);
        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
        (loc, prod_shape)
    };

    let write_multi_box_product = |out: &mut String, id: &mut usize, pos: [f64; 3], rot_deg: f64, parts: &[([f64; 3], f64, f64, f64)], prof_prefix: &str| -> (usize, usize) {
        let pt = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, pos[0], pos[1], pos[2]);
        let box_dir_x = if rot_deg.abs() > 1e-6 {
            let rad = rot_deg.to_radians();
            let d_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},0.));", d_id, rad.cos(), rad.sin());
            d_id
        } else {
            dir_x
        };
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, box_dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let mut solid_refs: Vec<String> = Vec::with_capacity(parts.len());
        for (idx, (off, w, d, h)) in parts.iter().enumerate() {
            let pt_s = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt_s, off[0], off[1], off[2]);
            let ax_s = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", ax_s, pt_s, dir_z, dir_x);
            let pt_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
            let ax_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);
            let prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'{}_{}',#{},{:.3},{:.3});", prof, prof_prefix, idx, ax_prof, w.max(0.01), d.max(0.01));
            let solid = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, ax_s, dir_z, h.max(0.01));
            solid_refs.push(format!("#{}", solid));
        }

        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',({}));", shape_rep, ctx_id, solid_refs.join(","));
        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
        (loc, prod_shape)
    };

    let write_segment_solids = |out: &mut String, id: &mut usize, origin: [f64; 3], segments: &[([f64; 3], [f64; 3], f64, f64, bool)]| -> (usize, usize) {
        let pt = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, origin[0], origin[1], origin[2]);
        let pl_axis = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
        let loc = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let mut solid_refs: Vec<String> = Vec::with_capacity(segments.len());
        let total = segments.len();
        for (p0, p1, dim1, dim2, is_circle) in segments {
            let dx = p1[0] - p0[0];
            let dy = p1[1] - p0[1];
            let dz = p1[2] - p0[2];
            let seg_len = (dx * dx + dy * dy + dz * dz).sqrt();
            if seg_len < 1e-6 && total > 1 && !solid_refs.is_empty() {
                continue;
            }
            let (u, eff_len) = if seg_len >= 1e-6 {
                ([dx / seg_len, dy / seg_len, dz / seg_len], seg_len)
            } else {
                ([1.0, 0.0, 0.0], 0.05)
            };
            let ref_dir = if u[2].abs() < 0.99 {
                let rx = u[1];
                let ry = -u[0];
                let rl = (rx * rx + ry * ry).sqrt();
                [rx / rl, ry / rl, 0.0]
            } else {
                [1.0, 0.0, 0.0]
            };

            let pt_s = *id; *id += 1;
            let _ = writeln!(
                out,
                "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));",
                pt_s, p0[0] - origin[0], p0[1] - origin[1], p0[2] - origin[2]
            );
            let u_dir_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},{:.6}));", u_dir_id, u[0], u[1], u[2]);
            let ref_dir_id = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCDIRECTION(({:.6},{:.6},{:.6}));", ref_dir_id, ref_dir[0], ref_dir[1], ref_dir[2]);
            let ax_s = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", ax_s, pt_s, u_dir_id, ref_dir_id);

            let pt_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
            let ax_prof = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);
            let prof = *id; *id += 1;
            if *is_circle {
                let _ = writeln!(
                    out,
                    "#{}=IFCCIRCLEPROFILEDEF(.AREA.,'PipeProfile',#{},{:.4});",
                    prof, ax_prof, dim1.max(0.01)
                );
            } else {
                let _ = writeln!(
                    out,
                    "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'SegmentProfile',#{},{:.3},{:.3});",
                    prof, ax_prof, dim1.max(0.01), dim2.max(0.01)
                );
            }
            let solid = *id; *id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, ax_s, dir_z, eff_len.max(0.01));
            solid_refs.push(format!("#{}", solid));
        }

        let shape_rep = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',({}));", shape_rep, ctx_id, solid_refs.join(","));
        let prod_shape = *id; *id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
        (loc, prod_shape)
    };

    let emit_railing = |out: &mut String, id: &mut usize, guid: String, rail: &crate::spatial::ResolvedRailing, sid: usize, storey_elements: &mut HashMap<usize, Vec<usize>>| {
        let mut segs: Vec<([f64; 3], [f64; 3], f64, f64, bool)> = Vec::with_capacity(rail.posts.len() + rail.rails.len());
        for (p_base, p_top) in &rail.posts {
            segs.push((*p_base, *p_top, 0.04, 0.04, false));
        }
        for (p0, p1) in &rail.rails {
            segs.push((*p0, *p1, 0.04, 0.05, false));
        }
        let (loc, prod_shape) = if let Some(first) = segs.first() {
            write_segment_solids(out, id, first.0, &segs)
        } else {
            write_box_product(
                out,
                id,
                [0.0, 0.0, 0.0],
                1.0,
                0.05,
                rail.height.max(0.1),
                0.0,
                "RailingProfile",
            )
        };
        let rail_id = *id; *id += 1;
        let tag = escape_step_str(&rail.tag);
        let rail_enum = match rail.predefined_type.to_uppercase().as_str() {
            "HANDRAIL" => ".HANDRAIL.",
            "GUARDRAIL" => ".GUARDRAIL.",
            "BALUSTRADE" => ".BALUSTRADE.",
            _ => ".NOTDEFINED.",
        };
        let _ = writeln!(
            out,
            "#{}=IFCRAILING('{}',#{},'{}',$,$,#{},#{},'{}',{});",
            rail_id, guid, owner_hist_id, tag, loc, prod_shape, tag, rail_enum
        );
        storey_elements.entry(sid).or_default().push(rail_id);
    };

    for stair in &resolved.stairs {
        let n_steps = stair.total_risers.clamp(2, 40);
        let total_h = stair.height.max(0.5);
        let riser_h = total_h / (n_steps as f64);
        let tread_d = 0.25;
        let run_len = (n_steps as f64) * tread_d;
        let slope_len = (run_len * run_len + total_h * total_h).sqrt().max(1e-6);
        let waist = stair.waist_thickness.max(0.05);
        let nx = total_h / slope_len;
        let ny = -run_len / slope_len;
        let stair_w = stair.width.max(0.5);

        let pt = id; id += 1;
        let _ = writeln!(
            out,
            "#{}=IFCCARTESIANPOINT(({:.4},{:.4},{:.4}));",
            pt,
            stair.position[0] - stair_w * 0.5,
            stair.position[1],
            stair.position[2]
        );
        let stair_dir_y = id; id += 1;
        let _ = writeln!(out, "#{}=IFCDIRECTION((0.,1.,0.));", stair_dir_y);
        let pl_axis = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_x, stair_dir_y);
        let loc = id; id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let mut poly_pts: Vec<[f64; 2]> = Vec::with_capacity(2 * n_steps + 3);
        poly_pts.push([0.0, 0.0]);
        for i in 0..n_steps {
            let x0 = (i as f64) * tread_d;
            let x1 = ((i + 1) as f64) * tread_d;
            let y1 = ((i + 1) as f64) * riser_h;
            poly_pts.push([x0, y1]);
            poly_pts.push([x1, y1]);
        }
        poly_pts.push([run_len + waist * nx, total_h + waist * ny]);
        poly_pts.push([waist * nx, waist * ny]);

        let mut pt_ids: Vec<String> = Vec::with_capacity(poly_pts.len() + 1);
        for [px, py] in &poly_pts {
            let pid = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.4},{:.4}));", pid, px, py);
            pt_ids.push(format!("#{}", pid));
        }
        if let Some(first_pt) = pt_ids.first().cloned() {
            pt_ids.push(first_pt);
        }
        let pline = id; id += 1;
        let _ = writeln!(out, "#{}=IFCPOLYLINE(({}));", pline, pt_ids.join(","));
        let prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'StairProfile',#{});", prof, pline);
        let solid = id; id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.4});", solid, prof, axis3d, dir_z, stair_w);
        let shape_rep = id; id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);
        let prod_shape = id; id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
        let stair_id = id; id += 1;
        let tag = escape_step_str(&stair.tag);
        let st_enum = match stair.stair_type.to_uppercase().as_str() {
            "SPIRAL" | "SPIRAL_STAIR" => ".SPIRAL_STAIR.",
            "STRAIGHT" | "STRAIGHT_RUN_STAIR" => ".STRAIGHT_RUN_STAIR.",
            "DOG_LEG" | "TWO_STRAIGHT_RUN_STAIR" => ".TWO_STRAIGHT_RUN_STAIR.",
            _ => ".NOTDEFINED.",
        };
        let _ = writeln!(
            out,
            "#{}=IFCSTAIR('{}',#{},'{}',$,$,#{},#{},'{}',{});",
            stair_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag, st_enum
        );
        let sid = storey_id_map.get(&stair.storey).copied().unwrap_or(default_storey_id);
        storey_elements.entry(sid).or_default().push(stair_id);
        if let Some(ref stair_rail) = stair.railing {
            emit_railing(&mut out, &mut id, next_guid(), stair_rail, sid, &mut storey_elements);
        }
    }

    // 5b-bis. Railings
    for rail in &resolved.railings {
        let sid = storey_id_map.get(&rail.storey).copied().unwrap_or(default_storey_id);
        emit_railing(&mut out, &mut id, next_guid(), rail, sid, &mut storey_elements);
    }

    // 5c. Furniture
    for furn in &resolved.furniture {
        let (loc, prod_shape) = write_box_product(
            &mut out,
            &mut id,
            furn.position,
            furn.width,
            furn.depth,
            furn.height,
            furn.rotation_deg,
            "FurnitureProfile",
        );
        let furn_id = id; id += 1;
        let tag = escape_step_str(&furn.tag);
        let name = escape_step_str(&furn.name);
        let _ = writeln!(
            out,
            "#{}=IFCFURNITURE('{}',#{},'{}',$,$,#{},#{},'{}',.NOTDEFINED.);",
            furn_id, next_guid(), owner_hist_id, name, loc, prod_shape, tag
        );
        let sid = storey_id_map.get(&furn.storey).copied().unwrap_or(default_storey_id);
        storey_elements.entry(sid).or_default().push(furn_id);
    }

    // 5c-bis. Doors & Windows (openings + void/fill relationships)
    for op in &resolved.openings {
        let (loc_op, shape_op) = write_box_product(
            &mut out,
            &mut id,
            op.position,
            op.width,
            op.thickness.max(0.15) + 0.04,
            op.height,
            op.rotation_deg,
            "OpeningProfile",
        );
        let op_elem_id = id; id += 1;
        let op_tag = escape_step_str(&format!("OP_{}", op.tag));
        let _ = writeln!(
            out,
            "#{}=IFCOPENINGELEMENT('{}',#{},'{}',$,$,#{},#{},'{}',.OPENING.);",
            op_elem_id, next_guid(), owner_hist_id, op_tag, loc_op, shape_op, op_tag
        );
        if let Some(hw) = &op.host_wall {
            if let Some(&wall_step_id) = wall_id_map.get(hw) {
                let rel_void_id = id; id += 1;
                let _ = writeln!(
                    out,
                    "#{}=IFCRELVOIDSELEMENT('{}',#{},$,$,#{},#{});",
                    rel_void_id, next_guid(), owner_hist_id, wall_step_id, op_elem_id
                );
            }
        }

        let fw = op.frame_width.clamp(0.03, 0.10);
        let frame_d = op.thickness.max(0.08) + 0.02;
        let w = op.width.max(0.20);
        let h = op.height.max(0.20);
        let inner_w = (w - 2.0 * fw).max(0.05);
        let half_w = w * 0.5;
        let is_window = op.class == "IfcWindow";
        let bot_fw = if is_window { fw } else { 0.0 };
        let panel_h = (h - fw - bot_fw).max(0.05);
        let panel_d = if is_window { 0.015 } else { 0.035 };

        let mut parts = vec![
            ([-half_w + fw * 0.5, 0.0, 0.0], fw, frame_d, h),
            ([half_w - fw * 0.5, 0.0, 0.0], fw, frame_d, h),
            ([0.0, 0.0, h - fw], inner_w, frame_d, fw),
            ([0.0, 0.0, bot_fw], inner_w, panel_d, panel_h),
        ];
        if is_window {
            parts.push(([0.0, 0.0, 0.0], inner_w, frame_d, fw));
        }

        let (loc_fill, shape_fill) = write_multi_box_product(
            &mut out,
            &mut id,
            op.position,
            op.rotation_deg,
            &parts,
            if is_window { "WindowPart" } else { "DoorPart" },
        );
        let fill_id = id; id += 1;
        let tag = escape_step_str(&op.tag);
        if op.class == "IfcWindow" {
            let _ = writeln!(
                out,
                "#{}=IFCWINDOW('{}',#{},'{}',$,$,#{},#{},'{}',{:.3},{:.3},.WINDOW.,.NOTDEFINED.);",
                fill_id, next_guid(), owner_hist_id, tag, loc_fill, shape_fill, tag, op.height, op.width
            );
        } else {
            let _ = writeln!(
                out,
                "#{}=IFCDOOR('{}',#{},'{}',$,$,#{},#{},'{}',{:.3},{:.3},.DOOR.,.NOTDEFINED.);",
                fill_id, next_guid(), owner_hist_id, tag, loc_fill, shape_fill, tag, op.height, op.width
            );
        }
        let rel_fill_id = id; id += 1;
        let _ = writeln!(
            out,
            "#{}=IFCRELFILLSELEMENT('{}',#{},$,$,#{},#{});",
            rel_fill_id, next_guid(), owner_hist_id, op_elem_id, fill_id
        );
        let sid = storey_id_map.get(&op.storey).copied().unwrap_or(default_storey_id);
        storey_elements.entry(sid).or_default().push(fill_id);
    }

    // 5c-ter. Footings
    for ft in &resolved.footings {
        let shape_opt = if ft.boundary.len() >= 3 {
            write_polygon_extrusion(&mut out, &mut id, &ft.boundary, ft.position[2], ft.thickness)
        } else {
            Some(write_box_product(
                &mut out,
                &mut id,
                ft.position,
                ft.width,
                ft.depth,
                ft.thickness,
                0.0,
                "FootingProfile",
            ))
        };
        if let Some((loc, prod_shape)) = shape_opt {
            let ft_id = id; id += 1;
            let tag = escape_step_str(&ft.tag);
            let _ = writeln!(
                out,
                "#{}=IFCFOOTING('{}',#{},'{}',$,$,#{},#{},'{}',.PAD_FOOTING.);",
                ft_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag
            );
            let sid = storey_id_map.get(&ft.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(ft_id);
        }
    }

    // 5c-quater. Coverings
    for cov in &resolved.coverings {
        let shape_opt = if cov.boundary.len() >= 3 {
            write_polygon_extrusion(&mut out, &mut id, &cov.boundary, cov.elevation, cov.thickness)
        } else {
            Some(write_box_product(
                &mut out,
                &mut id,
                cov.position,
                cov.width,
                cov.depth,
                cov.thickness,
                0.0,
                "CoveringProfile",
            ))
        };
        if let Some((loc, prod_shape)) = shape_opt {
            let cov_id = id; id += 1;
            let tag = escape_step_str(&cov.tag);
            let _ = writeln!(
                out,
                "#{}=IFCCOVERING('{}',#{},'{}',$,$,#{},#{},'{}',.NOTDEFINED.);",
                cov_id, next_guid(), owner_hist_id, tag, loc, prod_shape, tag
            );
            let sid = storey_id_map.get(&cov.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(cov_id);
        }
    }

    // 5d. Geographic / BuildingElementProxy / Generic IFC4 & IFC4.3 classes
    for px in &resolved.proxies {
        let shape_opt = if px.boundary.len() >= 3 {
            write_polygon_extrusion(&mut out, &mut id, &px.boundary, px.elevation - px.thickness, px.thickness)
        } else if !px.parts.is_empty() {
            Some(write_multi_box_product(
                &mut out,
                &mut id,
                px.position,
                px.rotation_deg,
                &px.parts,
                "CivilPart",
            ))
        } else if px.predefined_type.as_deref() == Some("PROT_SLEEVE") {
            let pt = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, px.position[0], px.position[1], px.position[2]);
            let pl_axis = id; id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
            let loc = id; id += 1;
            let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

            let pt_prof = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
            let ax_prof = id; id += 1;
            let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);
            let prof = id; id += 1;
            let radius = (px.width * 0.5).max(0.01);
            let _ = writeln!(out, "#{}=IFCCIRCLEPROFILEDEF(.AREA.,'SleeveProfile',#{},{:.3});", prof, ax_prof, radius);
            let solid = id; id += 1;
            let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, px.height.max(0.05));
            let shape_rep = id; id += 1;
            let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);
            let prod_shape = id; id += 1;
            let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);
            Some((loc, prod_shape))
        } else {
            Some(write_box_product(
                &mut out,
                &mut id,
                px.position,
                px.width,
                px.depth,
                px.height,
                px.rotation_deg,
                "ProxyProfile",
            ))
        };
        if let Some((loc, prod_shape)) = shape_opt {
            let px_id = id; id += 1;
            let tag = escape_step_str(&px.tag);
            let name = escape_step_str(&px.name);
            let ifc_entity = match px.class.as_str() {
                "IfcCustomElement" | "IfcBuildingElementProxy" => "IFCBUILDINGELEMENTPROXY".to_string(),
                other => other.to_uppercase(),
            };
            let _ = writeln!(
                out,
                "#{}={}('{}',#{},'{}',$,$,#{},#{},'{}',.NOTDEFINED.);",
                px_id, ifc_entity, next_guid(), owner_hist_id, name, loc, prod_shape, tag
            );
            let sid = storey_id_map.get(&px.storey).copied().unwrap_or(default_storey_id);
            storey_elements.entry(sid).or_default().push(px_id);
        }
    }

    // 5e. Pipe & Duct Segments
    for pipe in &resolved.pipes {
        let pts: Vec<[f64; 3]> = if pipe.waypoints.len() >= 2 {
            pipe.waypoints.clone()
        } else {
            vec![pipe.start_point, pipe.end_point]
        };
        let is_duct = pipe.class == "IfcDuctSegment";
        let is_cable = pipe.class == "IfcCableCarrierSegment";
        let segs: Vec<([f64; 3], [f64; 3], f64, f64, bool)> = if (is_duct || is_cable)
            && (pipe.width.is_some() || pipe.height.is_some() || pipe.nominal_diameter <= 0.0)
        {
            let w = pipe.width.unwrap_or(0.30).max(0.02);
            let h = pipe.height.unwrap_or(if is_cable { 0.05 } else { 0.20 }).max(0.02);
            pts.windows(2).map(|pt| (pt[0], pt[1], w, h, false)).collect()
        } else {
            let radius = pipe.nominal_diameter.max(0.02) * 0.5;
            pts.windows(2).map(|pt| (pt[0], pt[1], radius, 0.0, true)).collect()
        };
        let (loc, prod_shape) = write_segment_solids(&mut out, &mut id, pts[0], &segs);
        let pipe_id = id; id += 1;
        let tag = escape_step_str(&pipe.tag);
        let ifc_entity = if is_duct {
            "IFCDUCTSEGMENT"
        } else if is_cable {
            "IFCCABLECARRIERSEGMENT"
        } else {
            "IFCPIPESEGMENT"
        };
        let _ = writeln!(
            out,
            "#{}={}('{}',#{},'{}',$,$,#{},#{},'{}',.RIGIDSEGMENT.);",
            pipe_id, ifc_entity, next_guid(), owner_hist_id, tag, loc, prod_shape, tag
        );
        let sid = storey_id_map.get(&pipe.storey).copied().unwrap_or(default_storey_id);
        storey_elements.entry(sid).or_default().push(pipe_id);
    }

    // 6. Spaces (aggregated into Storeys per IFC4 schema)
    let storey_elev_map: HashMap<String, f64> = resolved
        .storeys
        .iter()
        .map(|s| (s.id.clone(), s.elevation))
        .collect();
    for space in &resolved.spaces {
        let sp: &ResolvedSpace = space;
        let elev = storey_elev_map.get(&sp.storey).copied().unwrap_or(0.0);
        if let Some((loc, prod_shape)) = write_polygon_extrusion(&mut out, &mut id, &sp.boundary, elev, sp.height) {
            let sp_id = id; id += 1;
            let tag = escape_step_str(&sp.tag);
            let name = escape_step_str(&sp.name);
            let _ = writeln!(
                out,
                "#{}=IFCSPACE('{}',#{},'{}',$,$,#{},#{},'{}',.ELEMENT.,.INTERNAL.,{:.3});",
                sp_id, next_guid(), owner_hist_id, tag, loc, prod_shape, name, elev
            );
            let sid = storey_id_map.get(&sp.storey).copied().unwrap_or(default_storey_id);
            storey_spaces.entry(sid).or_default().push(sp_id);
        }
    }

    // 7. Radial Grids (contained in Building)
    let mut grid_ids: Vec<usize> = Vec::new();
    let mut write_radial_grid = |grid_name: &str, origin: [f64; 2], axes_r: &HashMap<String, f64>, axes_theta: &HashMap<String, f64>| {
        if axes_r.is_empty() && axes_theta.is_empty() {
            return;
        }
        let max_r = axes_r.values().copied().fold(0.0_f64, f64::max).max(1.0);

        let origin_2d = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3}));", origin_2d, origin[0], origin[1]);
        let ax_2d = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_2d, origin_2d);

        let mut u_axes: Vec<String> = Vec::new();
        let mut r_entries: Vec<(&String, &f64)> = axes_r.iter().collect();
        r_entries.sort_by(|a, b| a.1.partial_cmp(b.1).unwrap_or(std::cmp::Ordering::Equal));
        for (label, &radius) in r_entries {
            if radius <= 0.0 {
                continue;
            }
            let circle_id = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCIRCLE(#{},{:.3});", circle_id, ax_2d, radius);
            let axis_id = id; id += 1;
            let _ = writeln!(out, "#{}=IFCGRIDAXIS('{}',#{},.T.);", axis_id, escape_step_str(label), circle_id);
            u_axes.push(format!("#{}", axis_id));
        }

        let mut v_axes: Vec<String> = Vec::new();
        let mut t_entries: Vec<(&String, &f64)> = axes_theta.iter().collect();
        t_entries.sort_by(|a, b| a.1.partial_cmp(b.1).unwrap_or(std::cmp::Ordering::Equal));
        for (label, &angle_deg) in t_entries {
            let rad = angle_deg.to_radians();
            let ex = origin[0] + max_r * rad.cos();
            let ey = origin[1] + max_r * rad.sin();
            let end_pt = id; id += 1;
            let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3}));", end_pt, ex, ey);
            let poly_id = id; id += 1;
            let _ = writeln!(out, "#{}=IFCPOLYLINE((#{},#{}));", poly_id, origin_2d, end_pt);
            let axis_id = id; id += 1;
            let _ = writeln!(out, "#{}=IFCGRIDAXIS('{}',#{},.T.);", axis_id, escape_step_str(label), poly_id);
            v_axes.push(format!("#{}", axis_id));
        }

        if u_axes.is_empty() || v_axes.is_empty() {
            return;
        }

        let grid_loc = id; id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT(#{},#{});", grid_loc, bldg_loc, axis3d);
        let grid_id = id; id += 1;
        let _ = writeln!(
            out,
            "#{}=IFCGRID('{}',#{},'{}',$,$,#{},$,({}),({}),$,.RADIAL.);",
            grid_id,
            next_guid(),
            owner_hist_id,
            escape_step_str(grid_name),
            grid_loc,
            u_axes.join(","),
            v_axes.join(",")
        );
        grid_ids.push(grid_id);
    };

    if let Some((origin, axes_r, axes_theta)) = resolved.grids.merged_radial() {
        write_radial_grid("RadialGrid", origin, &axes_r, &axes_theta);
    }
    let mut named_radials: Vec<(&String, &RadialGrid)> = resolved.grids.radial_grids.iter().collect();
    named_radials.sort_by(|a, b| a.0.cmp(b.0));
    for (name, rg) in named_radials {
        let axes_r = rg.resolved_axes_r(None);
        let axes_theta = rg.resolved_axes_theta(None);
        write_radial_grid(name, rg.origin, &axes_r, &axes_theta);
    }

    // 8. Spatial Containment & Space Aggregation Relationships
    for &sid in &storey_ids {
        if let Some(elems) = storey_elements.get(&sid) {
            if !elems.is_empty() {
                let rel_id = id; id += 1;
                let refs: Vec<String> = elems.iter().map(|eid| format!("#{}", eid)).collect();
                let _ = writeln!(
                    out,
                    "#{}=IFCRELCONTAINEDINSPATIALSTRUCTURE('{}',#{},'StoreyElements',$,({}),#{});",
                    rel_id, next_guid(), owner_hist_id, refs.join(","), sid
                );
            }
        }
        if let Some(spaces) = storey_spaces.get(&sid) {
            if !spaces.is_empty() {
                let rel_id = id; id += 1;
                let refs: Vec<String> = spaces.iter().map(|eid| format!("#{}", eid)).collect();
                let _ = writeln!(
                    out,
                    "#{}=IFCRELAGGREGATES('{}',#{},'StoreySpaces',$,#{},({}));",
                    rel_id, next_guid(), owner_hist_id, sid, refs.join(",")
                );
            }
        }
    }

    if !grid_ids.is_empty() {
        let rel_id = id;
        let refs: Vec<String> = grid_ids.iter().map(|gid| format!("#{}", gid)).collect();
        let _ = writeln!(
            out,
            "#{}=IFCRELCONTAINEDINSPATIALSTRUCTURE('{}',#{},'BuildingGrids',$,({}),#{});",
            rel_id, next_guid(), owner_hist_id, refs.join(","), bldg_id
        );
    }

    out.push_str("ENDSEC;\nEND-ISO-10303-21;\n");
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse_manifest_str;
    use crate::spatial::resolve_manifest;

    #[test]
    fn test_step_writer_space_pipe_railing_and_mep_parity() {
        let yaml = r#"
project:
  name: "ParityTest"
grids:
  axes_x: { "1": 0.0, "2": 6.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
spatial_structure:
  storeys:
    - { id: "L1", name: "Level 1", elevation: 0.0, height: 3.0 }
elements:
  - { class: IfcSpace, tag: "SP-101", name: "Living Room", height: 2.8, placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: "L1" } }
  - { class: IfcPipeSegment, tag: "P-01", nominal_diameter: 0.10, placement: { from_grid: ["1","A"], to_grid: ["2","B"], routing: "ORTHOGONAL_XY", storey: "L1" } }
  - { class: IfcRailing, tag: "RL-01", predefined_type: "GUARDRAIL", height: 1.0, placement: { from_grid: ["1","A"], to_grid: ["2","A"], storey: "L1" } }
  - { class: IfcLightFixture, tag: "LT-01", name: "Downlight", width: 0.2, depth: 0.2, height: 0.1, placement: { grid: ["1","A"], rotation_deg: 45.0, storey: "L1" } }
  - { class: IfcPile, tag: "PL-01", width: 0.4, depth: 0.4, height: 6.0, placement: { grid: ["2","A"], storey: "L1" } }
  - { class: IfcCableCarrierSegment, tag: "CT-01", width: 0.3, depth: 0.1, height: 0.05, placement: { from_grid: ["1","B"], to_grid: ["2","B"], storey: "L1" } }
"#;
        let manifest = parse_manifest_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        let ifc = compile_to_native_ifc4(&resolved);

        // 1. IfcSpace tag alignment (sp.tag in Name, sp.name in LongName)
        assert!(
            ifc.contains("IFCSPACE(") && ifc.contains("'SP-101'") && ifc.contains("'Living Room'"),
            "IFCSPACE should include sp.tag and sp.name"
        );
        // 2. IfcPipeSegment circular profile
        assert!(
            ifc.contains("IFCCIRCLEPROFILEDEF(.AREA.,'PipeProfile'") && ifc.contains("IFCPIPESEGMENT("),
            "IFCPIPESEGMENT should use IFCCIRCLEPROFILEDEF"
        );
        // 3. IfcRailing multi-part geometry (multiple solids in SweptSolid)
        assert!(
            ifc.contains("IFCRAILING(") && ifc.contains("'RL-01'"),
            "IFCRAILING should be emitted"
        );
        let has_multi_solid_railing = ifc.lines().any(|line| {
            line.contains("IFCSHAPEREPRESENTATION")
                && line.contains("'SweptSolid'")
                && line.matches('#').count() >= 5
        });
        assert!(has_multi_solid_railing, "Expected multi-solid SweptSolid for railing/pipe");
        // 4. Proxies / MEP / Piles / Cable carriers
        assert!(ifc.contains("IFCLIGHTFIXTURE("));
        assert!(ifc.contains("IFCPILE("));
        assert!(ifc.contains("IFCCABLECARRIERSEGMENT("));
    }

    #[test]
    fn test_footing_piles_and_penetration_sleeves_in_ifc4() {
        let yaml = r#"
project:
  name: "PileAndSleeveTest"
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
spatial_structure:
  storeys:
    - { id: "L1", name: "Level 1", elevation: 0.0, height: 3.0 }
elements:
  - class: IfcFooting
    tag: "F1"
    profile: { shape: BOX, width: 1.0, depth: 1.0, thickness: 0.5 }
    placement: { grid: ["1", "A"], storey: "L1", offset_z: -0.5 }
    piles: { count: 2, spacing: 0.6, profile: { shape: HEXAGONAL, dimension: 0.2 }, length: 6.0 }
  - class: IfcSlab
    tag: "SL-01"
    thickness: 0.15
    placement: { boundary: [["1","A"],["2","A"],["2","B"],["1","B"]], storey: "L1" }
  - class: IfcPipeSegment
    tag: "P-VERT"
    nominal_diameter: 0.10
    placement:
      from_pos: [1.0, 1.0, -0.5]
      to_pos: [1.0, 1.0, 1.0]
      storey: "L1"
"#;
        let manifest = parse_manifest_str(yaml).expect("parse yaml");
        let resolved = resolve_manifest(&manifest);
        let ifc = compile_to_native_ifc4(&resolved);

        assert!(ifc.contains("IFCPILE(") && ifc.contains("'F1-P1'") && ifc.contains("'F1-P2'"));
        assert!(ifc.contains("IFCBUILDINGELEMENTPROXY(") && ifc.contains("'SLEEVE-P-VERT-SL-01'"));
        assert!(ifc.contains("IFCCIRCLEPROFILEDEF(.AREA.,'SleeveProfile'"));
    }

    #[test]
    fn test_mep_and_civil_ifc43_classes_resolution_and_step() {
        let yaml = r#"
project:
  name: "MepAndCivilParityTest"
grids:
  axes_x: { "1": 0.0, "2": 6.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
spatial_structure:
  storeys:
    - { id: "L1", name: "Level 1", elevation: 0.0, height: 3.5 }
elements:
  - { class: IfcElectricDistributionBoard, tag: "DB-01", board_type: "CONSUMER_UNIT", width: 0.45, depth: 0.15, height: 0.60, placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcWasteTerminal, tag: "SAN-02", terminal_type: "FLOOR_DRAIN", width: 0.15, depth: 0.15, height: 0.10, placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcAirTerminal, tag: "AIR-03", terminal_type: "DIFFUSER", width: 0.60, depth: 0.60, height: 0.15, placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcDuctSegment, tag: "DUCT-04", system_type: "EXHAUST_AIR", width: 0.30, height: 0.20, placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcAlignment, tag: "CIV-05", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcBridge, tag: "CIV-06", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcEarthworksCut, tag: "EW-07", predefined_type: "CUT", placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcEarthworksElement, tag: "EW-08", predefined_type: "RETAINING_STRUCTURE", placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcEarthworksFill, tag: "EW-09", predefined_type: "EMBANKMENT", placement: { storey: "L1", grid: ["1", "A"] } }
  - { class: IfcRailway, tag: "CIV-10", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcRailwayPart, tag: "CIV-11", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcRetainingWall, tag: "CIV-12", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
  - { class: IfcTrackElement, tag: "CIV-13", placement: { storey: "L1", from_grid: ["1", "A"], to_grid: ["2", "A"] } }
"#;
        let manifest = parse_manifest_str(yaml).expect("parse yaml");
        let diags = crate::diagnostics::validate_manifest(&manifest);
        assert_eq!(diags.error_count, 0, "Diagnostics errors: {:?}", diags.diagnostics);
        let resolved = resolve_manifest(&manifest);

        let duct = resolved.pipes.iter().find(|p| p.tag == "DUCT-04").expect("duct");
        assert_eq!(duct.class, "IfcDuctSegment");
        assert!((duct.length - 6.0).abs() < 1e-6);
        assert_eq!(duct.width, Some(0.30));
        assert_eq!(duct.height, Some(0.20));

        let bridge = resolved.proxies.iter().find(|p| p.tag == "CIV-06").expect("bridge");
        assert_eq!(bridge.parts.len(), 3, "Bridge should have 1 deck + 2 piers");
        let rwall = resolved.proxies.iter().find(|p| p.tag == "CIV-12").expect("retaining wall");
        assert_eq!(rwall.parts.len(), 2, "RetainingWall should have footing + stem");
        let track = resolved.proxies.iter().find(|p| p.tag == "CIV-13").expect("track");
        assert_eq!(track.parts.len(), 12, "TrackElement (6m / 0.6m) should have 2 rails + 10 sleepers");

        let ifc = compile_to_native_ifc4(&resolved);
        for entity in [
            "IFCELECTRICDISTRIBUTIONBOARD(",
            "IFCWASTETERMINAL(",
            "IFCAIRTERMINAL(",
            "IFCDUCTSEGMENT(",
            "IFCRECTANGLEPROFILEDEF(.AREA.,'SegmentProfile'",
            "IFCALIGNMENT(",
            "IFCBRIDGE(",
            "IFCEARTHWORKSCUT(",
            "IFCEARTHWORKSELEMENT(",
            "IFCEARTHWORKSFILL(",
            "IFCRAILWAY(",
            "IFCRAILWAYPART(",
            "IFCRETAININGWALL(",
            "IFCTRACKELEMENT(",
        ] {
            assert!(ifc.contains(entity), "Missing IFC entity: {}", entity);
        }
    }
}
