use crate::spatial::{ResolvedColumn, ResolvedManifest, ResolvedWall};
use std::fmt::Write;

pub fn generate_ifc_guid(counter: usize) -> String {
    let chars: &[u8] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$";
    let mut val = counter;
    let mut s = String::with_capacity(22);
    s.push_str("2vJ_");
    for _ in 0..18 {
        s.push(chars[val % 64] as char);
        val = val / 64 + 7;
    }
    s
}

pub fn compile_to_native_ifc4(resolved: &ResolvedManifest) -> String {
    let mut out = String::with_capacity(65536);
    let mut id = 1;

    // STEP Header
    out.push_str("ISO-10303-21;\nHEADER;\n");
    out.push_str("FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\n");
    let _ = writeln!(out, "FILE_NAME('{}.ifc','2026-11-30',('deBIM Rust Core'),('deBIM'),'debim-next 2.0.0','debim-rs','');", resolved.project_name);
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
    let _ = writeln!(out, "#{}=IFCOWNERHISTORY(#{},#{},$,.ADDED.,$,$,$,$);", owner_hist_id, person_org_id, app_id);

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
    let _ = writeln!(out, "#{}=IFCPROJECT('{}',#{},'{}',$,$,$,$,(#{}) ,#{});", proj_id, generate_ifc_guid(1), owner_hist_id, resolved.project_name, ctx_id, units_id);

    let site_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCSITE('{}',#{},'Default Site',$,$,#{},$,$,.ELEMENT.,$,$,$,$,$);", site_id, generate_ifc_guid(2), owner_hist_id, axis3d);

    let bldg_id = id; id += 1;
    let _ = writeln!(out, "#{}=IFCBUILDING('{}',#{},'Default Building',$,$,#{},$,$,.ELEMENT.,$,$,$);", bldg_id, generate_ifc_guid(3), owner_hist_id, axis3d);

    let mut storey_ids = Vec::new();
    for (s_idx, s) in resolved.storeys.iter().enumerate() {
        let pt_s = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.,{:.3}));", pt_s, s.elevation);
        let ax_s = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", ax_s, pt_s, dir_z, dir_x);
        let s_id = id; id += 1;
        let _ = writeln!(out, "#{}=IFCBUILDINGSTOREY('{}',#{},'{}',$,$,#{},$,$,.ELEMENT.,{:.3});", s_id, generate_ifc_guid(10 + s_idx), owner_hist_id, s.name, ax_s, s.elevation);
        storey_ids.push(s_id);
    }

    let mut elem_counter = 100;

    // Helper macro for extruded solid
    let mut write_column = |col: &ResolvedColumn| {
        let pt = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, col.x, col.y, col.z);
        let pl_axis = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
        let loc = id; id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let pt_prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
        let ax_prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);

        let prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'ColProfile',#{},{:.3},{:.3});", prof, ax_prof, col.width, col.depth);

        let solid = id; id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, col.height);

        let shape_rep = id; id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

        let prod_shape = id; id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

        let col_id = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCOLUMN('{}',#{},'{}',$,$,#{},#{},$);", col_id, generate_ifc_guid(elem_counter), owner_hist_id, col.tag, loc, prod_shape);
        elem_counter += 1;
    };

    for col in &resolved.columns {
        write_column(col);
    }

    let mut write_wall = |w: &ResolvedWall| {
        let pt = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT(({:.3},{:.3},{:.3}));", pt, w.start[0], w.start[1], w.start[2]);
        let pl_axis = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT3D(#{},#{},#{});", pl_axis, pt, dir_z, dir_x);
        let loc = id; id += 1;
        let _ = writeln!(out, "#{}=IFCLOCALPLACEMENT($,#{});", loc, pl_axis);

        let pt_prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCCARTESIANPOINT((0.,0.));", pt_prof);
        let ax_prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCAXIS2PLACEMENT2D(#{},$);", ax_prof, pt_prof);

        let prof = id; id += 1;
        let _ = writeln!(out, "#{}=IFCRECTANGLEPROFILEDEF(.AREA.,'WallProfile',#{},{:.3},{:.3});", prof, ax_prof, w.length, w.thickness);

        let solid = id; id += 1;
        let _ = writeln!(out, "#{}=IFCEXTRUDEDAREASOLID(#{},#{},#{},{:.3});", solid, prof, axis3d, dir_z, w.height);

        let shape_rep = id; id += 1;
        let _ = writeln!(out, "#{}=IFCSHAPEREPRESENTATION(#{},'Body','SweptSolid',(#{}));", shape_rep, ctx_id, solid);

        let prod_shape = id; id += 1;
        let _ = writeln!(out, "#{}=IFCPRODUCTDEFINITIONSHAPE($,$,(#{}));", prod_shape, shape_rep);

        let wall_id = id; id += 1;
        let _ = writeln!(out, "#{}=IFCWALL('{}',#{},'{}',$,$,#{},#{},$);", wall_id, generate_ifc_guid(elem_counter), owner_hist_id, w.tag, loc, prod_shape);
        elem_counter += 1;
    };

    for wall in &resolved.walls {
        write_wall(wall);
    }

    out.push_str("ENDSEC;\nEND-ISO-10303-21;\n");
    out
}
