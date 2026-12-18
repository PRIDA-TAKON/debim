use std::collections::HashMap;
use std::sync::RwLock;

#[cfg(feature = "parallel")]
use rayon::prelude::*;

use super::placement::{
    resolve_axis2_placement, resolve_cartesian_point, resolve_cartesian_transform,
    resolve_direction, vec3_normalize, Mat4, PlacementCache,
};
use super::step_parser::{parse_arg_list, EntityId, StepModel, StepValue};

/// Axis-Aligned Bounding Box in meters (either local or world space).
#[derive(Debug, Clone, Copy)]
pub struct BBox3D {
    pub min: [f64; 3],
    pub max: [f64; 3],
}

impl BBox3D {
    pub fn empty() -> Self {
        Self {
            min: [f64::INFINITY; 3],
            max: [f64::NEG_INFINITY; 3],
        }
    }

    #[inline]
    pub fn is_valid(&self) -> bool {
        self.min[0].is_finite()
            && self.min[1].is_finite()
            && self.min[2].is_finite()
            && self.max[0].is_finite()
            && self.max[1].is_finite()
            && self.max[2].is_finite()
            && self.max[0] >= self.min[0]
            && self.max[1] >= self.min[1]
            && self.max[2] >= self.min[2]
    }

    #[inline]
    pub fn expand_point(&mut self, p: [f64; 3]) {
        for i in 0..3 {
            if p[i] < self.min[i] {
                self.min[i] = p[i];
            }
            if p[i] > self.max[i] {
                self.max[i] = p[i];
            }
        }
    }

    #[inline]
    pub fn merge(&mut self, other: &BBox3D) {
        if !other.is_valid() {
            return;
        }
        self.expand_point(other.min);
        self.expand_point(other.max);
    }

    #[inline]
    pub fn expand_radius(&mut self, r: f64) {
        if !self.is_valid() || r <= 0.0 {
            return;
        }
        for i in 0..3 {
            self.min[i] -= r;
            self.max[i] += r;
        }
    }

    #[inline]
    pub fn center(&self) -> [f64; 3] {
        [
            (self.min[0] + self.max[0]) * 0.5,
            (self.min[1] + self.max[1]) * 0.5,
            (self.min[2] + self.max[2]) * 0.5,
        ]
    }

    #[inline]
    pub fn extents(&self) -> [f64; 3] {
        [
            (self.max[0] - self.min[0]).max(0.0),
            (self.max[1] - self.min[1]).max(0.0),
            (self.max[2] - self.min[2]).max(0.0),
        ]
    }

    /// Transform all 8 corners of this AABB by `mat` and return the enclosing AABB.
    pub fn transform(&self, mat: &Mat4) -> BBox3D {
        if !self.is_valid() {
            return BBox3D::empty();
        }
        let mut out = BBox3D::empty();
        for &x in &[self.min[0], self.max[0]] {
            for &y in &[self.min[1], self.max[1]] {
                for &z in &[self.min[2], self.max[2]] {
                    out.expand_point(mat.transform_point([x, y, z]));
                }
            }
        }
        out
    }
}

/// Parametric info extracted from an element's primary `IfcExtrudedAreaSolid`.
#[derive(Debug, Clone)]
pub struct ExtrudedSolidInfo {
    pub depth: f64,
    pub x_dim: Option<f64>,
    pub y_dim: Option<f64>,
    pub is_rect_profile: bool,
    pub is_circle: bool,
    pub profile_offset_x: f64,
    /// Extrusion direction already rotated by the solid's own `Position` matrix.
    pub ext_dir_in_elem: [f64; 3],
}

#[derive(Debug, Clone)]
pub struct ElementGeometry {
    pub placement: Mat4,
    pub local_bbox: Option<BBox3D>,
    pub world_bbox: Option<BBox3D>,
    pub extruded: Option<ExtrudedSolidInfo>,
    /// Swept disk solid `(directrix_arc_length_m, radius_m)` when present.
    pub swept_disk: Option<(f64, f64)>,
    /// Start & end points of the `Axis` representation in element local space (meters).
    pub axis_local: Option<([f64; 3], [f64; 3])>,
    /// 2D polygon footprint in world XY (for horizontal slabs/spaces) or un-foreshortened local XY (for tilted slabs).
    pub footprint_xy: Option<Vec<[f64; 2]>>,
    /// Variable wall height profile `[[s, height], ...]` along local X when Z varies along the wall.
    pub wall_top_profile: Option<Vec<[f64; 2]>>,
    pub needs_fallback: bool,
}

#[derive(Debug, Clone, Default)]
struct MappedResult {
    bbox: Option<BBox3D>,
    extruded: Option<ExtrudedSolidInfo>,
    swept_disk: Option<(f64, f64)>,
    footprint_xy: Option<Vec<[f64; 2]>>,
    wall_top_profile: Option<Vec<[f64; 2]>>,
    needs_fallback: bool,
}

/// Thread-safe O(1) cache for `IfcRepresentationMap` geometry.
pub struct MappedGeomCache {
    cache: RwLock<HashMap<EntityId, MappedResult>>,
}

impl MappedGeomCache {
    pub fn new() -> Self {
        Self {
            cache: RwLock::new(HashMap::with_capacity(1024)),
        }
    }
}

/// Extract placement + direct geometry for a batch of element IDs (parallel via `rayon` when `parallel` feature is enabled).
pub fn extract_geometries_parallel(
    model: &StepModel<'_>,
    elem_ids: &[EntityId],
    placements: &PlacementCache,
    mapped_cache: &MappedGeomCache,
    strict_geometry: bool,
) -> HashMap<EntityId, ElementGeometry> {
    #[cfg(feature = "parallel")]
    let iter = elem_ids.par_iter();
    #[cfg(not(feature = "parallel"))]
    let iter = elem_ids.iter();

    iter.map(|&eid| {
        let geom = extract_element_geometry(
            model,
            eid,
            placements,
            mapped_cache,
            strict_geometry,
        );
        (eid, geom)
    })
    .collect()
}

pub fn extract_element_geometry(
    model: &StepModel<'_>,
    elem_id: EntityId,
    placements: &PlacementCache,
    mapped_cache: &MappedGeomCache,
    strict_geometry: bool,
) -> ElementGeometry {
    let placement = placements.resolve_element(model, elem_id);
    // IfcProduct.Representation is attr 6
    let rep_id = match model.get_arg(elem_id, 6).and_then(|v| v.as_ref()) {
        Some(id) => id,
        None => {
            return ElementGeometry {
                placement,
                local_bbox: None,
                world_bbox: None,
                extruded: None,
                swept_disk: None,
                axis_local: None,
                footprint_xy: None,
                wall_top_profile: None,
                needs_fallback: false,
            };
        }
    };

    // IfcProductDefinitionShape(Name[0], Description[1], Representations[2])
    let rep_list = match model.get_arg(rep_id, 2).and_then(|v| v.as_list().map(|l| l.to_vec())) {
        Some(l) => l,
        None => {
            return ElementGeometry {
                placement,
                local_bbox: None,
                world_bbox: None,
                extruded: None,
                swept_disk: None,
                axis_local: None,
                footprint_xy: None,
                wall_top_profile: None,
                needs_fallback: false,
            };
        }
    };

    let mut body_bbox = BBox3D::empty();
    let mut fallback_bbox = BBox3D::empty();
    let mut extruded: Option<ExtrudedSolidInfo> = None;
    let mut swept_disk: Option<(f64, f64)> = None;
    let mut axis_local: Option<([f64; 3], [f64; 3])> = None;
    let mut footprint_local: Option<Vec<[f64; 2]>> = None;
    let mut wall_top_profile: Option<Vec<[f64; 2]>> = None;
    let mut needs_fallback = false;

    for rep_ref in rep_list {
        let sr_id = match rep_ref.as_ref() {
            Some(id) => id,
            None => continue,
        };
        let sr_ent = match model.get(sr_id) {
            Some(e) => e,
            None => continue,
        };
        // IfcShapeRepresentation(ContextOfItems[0], RepresentationIdentifier[1], RepresentationType[2], Items[3])
        let sr_args = parse_arg_list(sr_ent.raw_args);
        let rep_ident = sr_args
            .get(1)
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_uppercase();
        let rep_type = sr_args
            .get(2)
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_uppercase();
        let items = match sr_args.get(3).and_then(|v| v.as_list()) {
            Some(l) => l,
            None => continue,
        };

        // Handle Axis representation for walls/beams
        if rep_ident == "AXIS" {
            for it in items {
                if let Some(item_id) = it.as_ref() {
                    let pts = extract_curve_points(model, item_id, model.length_scale);
                    if pts.len() >= 2 {
                        axis_local = Some((pts[0], *pts.last().unwrap()));
                        break;
                    }
                }
            }
            continue;
        }

        // Skip pure 2D footprint/annotation if we have 3D Body, but keep as fallback if needed
        let is_body = rep_ident == "BODY"
            || rep_ident == "FACETATION"
            || rep_ident == "SOLIDMODEL"
            || rep_type == "SWEPTSOLID"
            || rep_type == "BREP"
            || rep_type == "TESSELLATION"
            || rep_type == "SURFACEMODEL"
            || rep_type == "CSG"
            || rep_type == "CLIPPING"
            || rep_type == "MAPPEDREPRESENTATION"
            || rep_ident.is_empty();

        let is_bbox_rep = rep_ident == "BOX" || rep_type == "BOUNDINGBOX";

        for it in items {
            let item_id = match it.as_ref() {
                Some(id) => id,
                None => continue,
            };
            let res = extract_item_geometry(model, item_id, mapped_cache, strict_geometry, 0);
            if res.needs_fallback {
                needs_fallback = true;
            }
            if extruded.is_none() && res.extruded.is_some() {
                extruded = res.extruded;
            }
            if swept_disk.is_none() && res.swept_disk.is_some() {
                swept_disk = res.swept_disk;
            }
            if is_body && footprint_local.is_none() && res.footprint_xy.is_some() {
                footprint_local = res.footprint_xy;
            }
            if is_body && wall_top_profile.is_none() && res.wall_top_profile.is_some() {
                wall_top_profile = res.wall_top_profile;
            }
            if let Some(bb) = res.bbox {
                if is_body {
                    body_bbox.merge(&bb);
                } else if is_bbox_rep || !fallback_bbox.is_valid() {
                    fallback_bbox.merge(&bb);
                }
            }
            // Also capture axis if no explicit Axis rep existed
            if axis_local.is_none() && !is_bbox_rep {
                let pts = extract_curve_points(model, item_id, model.length_scale);
                if pts.len() >= 2 {
                    axis_local = Some((pts[0], *pts.last().unwrap()));
                }
            }
        }
    }

    let final_local = if body_bbox.is_valid() {
        Some(body_bbox)
    } else if fallback_bbox.is_valid() {
        Some(fallback_bbox)
    } else {
        None
    };

    let world_bbox = final_local.map(|lb| lb.transform(&placement));
    let footprint_xy = footprint_local.map(|poly| {
        if placement.z_axis()[2].abs() >= 0.99 {
            poly.into_iter()
                .map(|p| {
                    let wp = placement.transform_point([p[0], p[1], 0.0]);
                    [wp[0], wp[1]]
                })
                .collect()
        } else {
            let tr = placement.translation();
            poly.into_iter().map(|p| [tr[0] + p[0], tr[1] + p[1]]).collect()
        }
    });

    ElementGeometry {
        placement,
        local_bbox: final_local,
        world_bbox,
        extruded,
        swept_disk,
        axis_local,
        footprint_xy,
        wall_top_profile,
        needs_fallback,
    }
}

fn extract_item_geometry(
    model: &StepModel<'_>,
    item_id: EntityId,
    mapped_cache: &MappedGeomCache,
    strict_geometry: bool,
    depth: usize,
) -> MappedResult {
    if depth > 16 {
        return MappedResult {
            needs_fallback: true,
            ..Default::default()
        };
    }
    let ent = match model.get(item_id) {
        Some(e) => e,
        None => {
            return MappedResult::default();
        }
    };
    let tname = ent.type_name.to_ascii_uppercase();
    let scale = model.length_scale;

    match tname.as_str() {
        "IFCEXTRUDEDAREASOLID" => extract_extruded_area_solid(model, ent.raw_args, scale),

        "IFCFACETEDBREP" | "IFCFACETEDBREPWITHVOIDS" => {
            // IFCFACETEDBREP(Outer[0], ...)
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            let mut fp: Option<Vec<[f64; 2]>> = None;
            if let Some(shell_id) = args.first().and_then(|v| v.as_ref()) {
                fp = collect_shell_bbox_and_footprint(model, shell_id, scale, &mut bb);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                footprint_xy: fp,
                ..Default::default()
            }
        }

        "IFCSHELLBASEDSURFACEMODEL" | "IFCFACEBASEDSURFACEMODEL" => {
            // SbsmBoundary / FbsmFaces is attr 0 (list of shells/face sets)
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            let mut best_fp: Option<Vec<[f64; 2]>> = None;
            let mut best_area = 0.0f64;
            if let Some(list) = args.first().and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(sid) = item.as_ref() {
                        if let Some(fp) = collect_shell_bbox_and_footprint(model, sid, scale, &mut bb) {
                            let a = shoelace_area_2d(&fp);
                            if a > best_area {
                                best_area = a;
                                best_fp = Some(fp);
                            }
                        }
                    }
                }
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                footprint_xy: best_fp,
                ..Default::default()
            }
        }

        "IFCTRIANGULATEDFACESET" | "IFCPOLYGONALFACESET" => {
            // Coordinates (IfcCartesianPointList3D) is attr 0
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            let mut pts = Vec::new();
            if let Some(plist_id) = args.first().and_then(|v| v.as_ref()) {
                pts = collect_point_list_3d_bbox(model, plist_id, scale, &mut bb);
            }
            let (footprint_xy, wall_top_profile) = if bb.is_valid() && !pts.is_empty() {
                let fp = if tname == "IFCTRIANGULATEDFACESET" {
                    extract_triangulated_footprint(&pts, &bb, ent.raw_args)
                } else {
                    None
                };
                let wp = extract_wall_top_profile_from_pts(&pts, &bb);
                (fp, wp)
            } else {
                (None, None)
            };
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                footprint_xy,
                wall_top_profile,
                ..Default::default()
            }
        }

        "IFCSWEPTDISKSOLID" | "IFCSWEPTDISKSOLIDPOLYGONAL" => {
            // IFCSWEPTDISKSOLID(Directrix[0], Radius[1], InnerRadius[2], StartParam[3], EndParam[4])
            let args = parse_arg_list(ent.raw_args);
            let radius = args.get(1).and_then(|v| v.as_f64()).unwrap_or(0.05) * scale;
            let mut bb = BBox3D::empty();
            let mut arc_len = 0.0;
            if let Some(dir_id) = args.first().and_then(|v| v.as_ref()) {
                let pts = extract_curve_points(model, dir_id, scale);
                for win in pts.windows(2) {
                    let dx = win[1][0] - win[0][0];
                    let dy = win[1][1] - win[0][1];
                    let dz = win[1][2] - win[0][2];
                    arc_len += (dx * dx + dy * dy + dz * dz).sqrt();
                }
                for p in pts {
                    bb.expand_point(p);
                }
                bb.expand_radius(radius);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                swept_disk: if arc_len > 0.0 && radius > 0.0 {
                    Some((arc_len, radius))
                } else {
                    None
                },
                ..Default::default()
            }
        }

        "IFCPOLYLINE" | "IFCINDEXEDPOLYCURVE" | "IFCCOMPOSITECURVE" | "IFCTRIMMEDCURVE"
        | "IFCLINE" => {
            let pts = extract_curve_points(model, item_id, scale);
            let mut bb = BBox3D::empty();
            for p in pts {
                bb.expand_point(p);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                ..Default::default()
            }
        }

        "IFCBOUNDINGBOX" => {
            // IFCBOUNDINGBOX(Corner[0], XDim[1], YDim[2], ZDim[3])
            let args = parse_arg_list(ent.raw_args);
            let corner = args
                .first()
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_cartesian_point(model, pid, scale))
                .unwrap_or([0.0, 0.0, 0.0]);
            let xdim = args.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
            let ydim = args.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
            let zdim = args.get(3).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
            let mut bb = BBox3D::empty();
            bb.expand_point(corner);
            bb.expand_point([corner[0] + xdim, corner[1] + ydim, corner[2] + zdim]);
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                ..Default::default()
            }
        }

        "IFCMAPPEDITEM" => {
            // IFCMAPPEDITEM(MappingSource[0], MappingTarget[1])
            let args = parse_arg_list(ent.raw_args);
            let src_id = match args.first().and_then(|v| v.as_ref()) {
                Some(id) => id,
                None => {
                    return MappedResult::default();
                }
            };
            let target_mat = args
                .get(1)
                .and_then(|v| v.as_ref())
                .map(|tid| resolve_cartesian_transform(model, tid, scale))
                .unwrap_or_else(Mat4::identity);

            // O(1) cache lookup for MappingSource (IfcRepresentationMap)
            let cached = mapped_cache
                .cache
                .read()
                .ok()
                .and_then(|g| g.get(&src_id).cloned());

            let src_res = match cached {
                Some(r) => r,
                None => {
                    let computed = extract_representation_map(
                        model,
                        src_id,
                        mapped_cache,
                        strict_geometry,
                        depth + 1,
                    );
                    if let Ok(mut g) = mapped_cache.cache.write() {
                        g.insert(src_id, computed.clone());
                    }
                    computed
                }
            };

            let extruded = src_res.extruded.map(|mut ext| {
                ext.ext_dir_in_elem = target_mat.transform_vec(ext.ext_dir_in_elem);
                ext
            });
            let footprint_xy = src_res.footprint_xy.map(|poly| {
                poly.into_iter()
                    .map(|p| {
                        let tp = target_mat.transform_point([p[0], p[1], 0.0]);
                        [tp[0], tp[1]]
                    })
                    .collect()
            });
            MappedResult {
                bbox: src_res.bbox.map(|bb| bb.transform(&target_mat)),
                extruded,
                swept_disk: src_res.swept_disk,
                footprint_xy,
                wall_top_profile: src_res.wall_top_profile,
                needs_fallback: src_res.needs_fallback,
            }
        }

        "IFCBOOLEANCLIPPINGRESULT" | "IFCBOOLEANRESULT" => {
            // IFCBOOLEANRESULT(Operator[0], FirstOperand[1], SecondOperand[2])
            let args = parse_arg_list(ent.raw_args);
            let first = args.get(1).and_then(|v| v.as_ref());
            let mut res = match first {
                Some(fid) => {
                    extract_item_geometry(model, fid, mapped_cache, strict_geometry, depth + 1)
                }
                None => MappedResult {
                    needs_fallback: true,
                    ..Default::default()
                },
            };
            if strict_geometry || res.bbox.is_none() {
                res.needs_fallback = true;
            }
            res
        }

        "IFCADVANCEDBREP"
        | "IFCADVANCEDBREPWITHVOIDS"
        | "IFCREVOLVEDAREASOLID"
        | "IFCSURFACECURVESWEPTAREASOLID"
        | "IFCEXTRUDEDAREASOLIDTAPERED" => {
            // Complex NURBS / B-Spline / revolved geometry -> flag for targeted Python fallback
            MappedResult {
                needs_fallback: true,
                ..Default::default()
            }
        }

        "IFCGEOMETRICSET" | "IFCGEOMETRICCURVESET" => {
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            let mut needs_fb = false;
            if let Some(elems) = args.first().and_then(|v| v.as_list()) {
                for e in elems {
                    if let Some(eid) = e.as_ref() {
                        let sub = extract_item_geometry(
                            model,
                            eid,
                            mapped_cache,
                            strict_geometry,
                            depth + 1,
                        );
                        if let Some(sbb) = sub.bbox {
                            bb.merge(&sbb);
                        }
                        needs_fb |= sub.needs_fallback;
                    }
                }
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                needs_fallback: needs_fb,
                ..Default::default()
            }
        }

        _ => MappedResult::default(),
    }
}

fn extract_representation_map(
    model: &StepModel<'_>,
    map_id: EntityId,
    mapped_cache: &MappedGeomCache,
    strict_geometry: bool,
    depth: usize,
) -> MappedResult {
    // IFCREPRESENTATIONMAP(MappingOrigin[0], MappedRepresentation[1])
    let args = model.parse_args(map_id);
    let origin_mat = args
        .first()
        .and_then(|v| v.as_ref())
        .map(|oid| resolve_axis2_placement(model, oid, model.length_scale))
        .unwrap_or_else(Mat4::identity);
    let inv_origin = origin_mat.invert_rigid();

    let rep_id = match args.get(1).and_then(|v| v.as_ref()) {
        Some(id) => id,
        None => {
            return MappedResult::default();
        }
    };

    // IfcShapeRepresentation.Items is attr 3
    let items = match model
        .get_arg(rep_id, 3)
        .and_then(|v| v.as_list().map(|l| l.to_vec()))
    {
        Some(l) => l,
        None => {
            return MappedResult::default();
        }
    };

    let mut bb = BBox3D::empty();
    let mut extruded = None;
    let mut swept_disk = None;
    let mut footprint_xy = None;
    let mut wall_top_profile = None;
    let mut needs_fallback = false;

    for it in items {
        if let Some(item_id) = it.as_ref() {
            let sub =
                extract_item_geometry(model, item_id, mapped_cache, strict_geometry, depth + 1);
            if let Some(sbb) = sub.bbox {
                bb.merge(&sbb.transform(&inv_origin));
            }
            if extruded.is_none() {
                extruded = sub.extruded.map(|mut ext| {
                    ext.ext_dir_in_elem = inv_origin.transform_vec(ext.ext_dir_in_elem);
                    ext
                });
            }
            if swept_disk.is_none() {
                swept_disk = sub.swept_disk;
            }
            if footprint_xy.is_none() {
                footprint_xy = sub.footprint_xy.map(|poly| {
                    poly.into_iter()
                        .map(|p| {
                            let tp = inv_origin.transform_point([p[0], p[1], 0.0]);
                            [tp[0], tp[1]]
                        })
                        .collect()
                });
            }
            if wall_top_profile.is_none() {
                wall_top_profile = sub.wall_top_profile;
            }
            needs_fallback |= sub.needs_fallback;
        }
    }

    MappedResult {
        bbox: if bb.is_valid() { Some(bb) } else { None },
        extruded,
        swept_disk,
        footprint_xy,
        wall_top_profile,
        needs_fallback,
    }
}

/// Extract exact local AABB + parametric info from `IfcExtrudedAreaSolid`.
fn extract_extruded_area_solid(
    model: &StepModel<'_>,
    raw_args: &str,
    scale: f64,
) -> MappedResult {
    // IFCEXTRUDEDAREASOLID(SweptArea[0], Position[1], ExtrudedDirection[2], Depth[3])
    let args = parse_arg_list(raw_args);
    let profile_id = match args.first().and_then(|v| v.as_ref()) {
        Some(id) => id,
        None => {
            return MappedResult::default();
        }
    };
    let pos_mat = args
        .get(1)
        .and_then(|v| v.as_ref())
        .map(|pid| resolve_axis2_placement(model, pid, scale))
        .unwrap_or_else(Mat4::identity);

    let ext_dir_raw = args
        .get(2)
        .and_then(|v| v.as_ref())
        .and_then(|did| resolve_direction(model, did))
        .unwrap_or([0.0, 0.0, 1.0]);
    let ext_dir = vec3_normalize(ext_dir_raw).unwrap_or([0.0, 0.0, 1.0]);
    let depth = args.get(3).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;

    let mut prof = extract_profile_2d(model, profile_id, scale);
    let ext_dir_in_elem = pos_mat.transform_vec(ext_dir);

    let extruded_info = ExtrudedSolidInfo {
        depth,
        x_dim: prof.as_ref().map(|p| p.max_x - p.min_x),
        y_dim: prof.as_ref().map(|p| p.max_y - p.min_y),
        is_rect_profile: prof.as_ref().map(|p| p.is_rect).unwrap_or(false),
        is_circle: prof.as_ref().map(|p| p.is_circle).unwrap_or(false),
        profile_offset_x: prof.as_ref().map(|p| p.offset_x).unwrap_or(0.0),
        ext_dir_in_elem,
    };

    let footprint_xy = if ext_dir_in_elem[2].abs() > 0.7 {
        prof.as_mut()
            .and_then(|p| p.polygon.take())
            .map(|poly| {
                poly.into_iter()
                    .map(|pt| {
                        let tp = pos_mat.transform_point([pt[0], pt[1], 0.0]);
                        [tp[0], tp[1]]
                    })
                    .collect()
            })
    } else {
        None
    };

    let bbox = prof.map(|p| {
        let mut bb = BBox3D::empty();
        let corners_2d = [
            [p.min_x, p.min_y, 0.0],
            [p.max_x, p.min_y, 0.0],
            [p.max_x, p.max_y, 0.0],
            [p.min_x, p.max_y, 0.0],
        ];
        for c in corners_2d {
            let base = pos_mat.transform_point(c);
            let top = pos_mat.transform_point([
                c[0] + ext_dir[0] * depth,
                c[1] + ext_dir[1] * depth,
                c[2] + ext_dir[2] * depth,
            ]);
            bb.expand_point(base);
            bb.expand_point(top);
        }
        bb
    });

    MappedResult {
        bbox,
        extruded: Some(extruded_info),
        swept_disk: None,
        footprint_xy,
        wall_top_profile: None,
        needs_fallback: false,
    }
}

struct Profile2DBox {
    min_x: f64,
    max_x: f64,
    min_y: f64,
    max_y: f64,
    is_rect: bool,
    is_circle: bool,
    offset_x: f64,
    polygon: Option<Vec<[f64; 2]>>,
}

fn extract_profile_2d(model: &StepModel<'_>, profile_id: EntityId, scale: f64) -> Option<Profile2DBox> {
    let ent = model.get(profile_id)?;
    let tname = ent.type_name.to_ascii_uppercase();
    let args = parse_arg_list(ent.raw_args);

    match tname.as_str() {
        "IFCRECTANGLEPROFILEDEF" | "IFCRECTANGLEHOLLOWPROFILEDEF" => {
            // (ProfileType[0], ProfileName[1], Position[2], XDim[3], YDim[4], ...)
            let xdim = args.get(3).and_then(|v| v.as_f64())? * scale;
            let ydim = args.get(4).and_then(|v| v.as_f64())? * scale;
            let pmat = args
                .get(2)
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_axis2_placement(model, pid, scale))
                .unwrap_or_else(Mat4::identity);
            let offset_x = pmat.translation()[0];
            let (min_x, max_x, min_y, max_y) = transform_2d_rect(&pmat, xdim, ydim);
            let hx = xdim * 0.5;
            let hy = ydim * 0.5;
            let rect_poly = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
                .iter()
                .map(|&(cx, cy)| {
                    let p = pmat.transform_point([cx, cy, 0.0]);
                    [p[0], p[1]]
                })
                .collect();
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: true,
                is_circle: false,
                offset_x,
                polygon: Some(rect_poly),
            })
        }
        "IFCCIRCLEPROFILEDEF" | "IFCCIRCLEHOLLOWPROFILEDEF" => {
            // (ProfileType[0], ProfileName[1], Position[2], Radius[3], ...)
            let r = args.get(3).and_then(|v| v.as_f64())? * scale;
            let pmat = args
                .get(2)
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_axis2_placement(model, pid, scale))
                .unwrap_or_else(Mat4::identity);
            let t = pmat.translation();
            Some(Profile2DBox {
                min_x: t[0] - r,
                max_x: t[0] + r,
                min_y: t[1] - r,
                max_y: t[1] + r,
                is_rect: false,
                is_circle: true,
                offset_x: t[0],
                polygon: None,
            })
        }
        "IFCELLIPSEPROFILEDEF" => {
            let rx = args.get(3).and_then(|v| v.as_f64())? * scale;
            let ry = args.get(4).and_then(|v| v.as_f64())? * scale;
            let pmat = args
                .get(2)
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_axis2_placement(model, pid, scale))
                .unwrap_or_else(Mat4::identity);
            let (min_x, max_x, min_y, max_y) = transform_2d_rect(&pmat, rx * 2.0, ry * 2.0);
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: false,
                is_circle: false,
                offset_x: pmat.translation()[0],
                polygon: None,
            })
        }
        "IFCISHAPEPROFILEDEF"
        | "IFCLSHAPEPROFILEDEF"
        | "IFCUSHAPEPROFILEDEF"
        | "IFCTSHAPEPROFILEDEF"
        | "IFCCSHAPEPROFILEDEF"
        | "IFCZSHAPEPROFILEDEF" => {
            // Standard parameterized steel sections: OverallWidth[3], OverallDepth[4] (or Depth[3], Width[4])
            let d1 = args.get(3).and_then(|v| v.as_f64())? * scale;
            let d2 = args.get(4).and_then(|v| v.as_f64()).unwrap_or(d1 / scale) * scale;
            let pmat = args
                .get(2)
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_axis2_placement(model, pid, scale))
                .unwrap_or_else(Mat4::identity);
            let (min_x, max_x, min_y, max_y) = transform_2d_rect(&pmat, d1, d2);
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: false,
                is_circle: false,
                offset_x: pmat.translation()[0],
                polygon: None,
            })
        }
        "IFCARBITRARYCLOSEDPROFILEDEF" | "IFCARBITRARYPROFILEDEFWITHVOIDS" => {
            // (ProfileType[0], ProfileName[1], OuterCurve[2], ...)
            let curve_id = args.get(2).and_then(|v| v.as_ref())?;
            let pts = extract_curve_points(model, curve_id, scale);
            if pts.is_empty() {
                return None;
            }
            let mut min_x = f64::INFINITY;
            let mut max_x = f64::NEG_INFINITY;
            let mut min_y = f64::INFINITY;
            let mut max_y = f64::NEG_INFINITY;
            let mut poly: Vec<[f64; 2]> = Vec::with_capacity(pts.len());
            for p in &pts {
                min_x = min_x.min(p[0]);
                max_x = max_x.max(p[0]);
                min_y = min_y.min(p[1]);
                max_y = max_y.max(p[1]);
                if let Some(last) = poly.last() {
                    let dx: f64 = p[0] - last[0];
                    let dy: f64 = p[1] - last[1];
                    if dx * dx + dy * dy < 1e-8 {
                        continue;
                    }
                }
                poly.push([p[0], p[1]]);
            }
            if poly.len() >= 2 {
                let first = poly[0];
                let last = poly[poly.len() - 1];
                if (first[0] - last[0]).hypot(first[1] - last[1]) < 1e-4 {
                    poly.pop();
                }
            }
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: false,
                is_circle: false,
                offset_x: (min_x + max_x) * 0.5,
                polygon: if poly.len() >= 3 { Some(poly) } else { None },
            })
        }
        "IFCDERIVEDPROFILEDEF" => {
            // (ProfileType[0], ProfileName[1], ParentProfile[2], Operator[3], Label[4])
            let parent_id = args.get(2).and_then(|v| v.as_ref())?;
            extract_profile_2d(model, parent_id, scale)
        }
        _ => None,
    }
}

fn transform_2d_rect(pmat: &Mat4, xdim: f64, ydim: f64) -> (f64, f64, f64, f64) {
    let hx = xdim * 0.5;
    let hy = ydim * 0.5;
    let mut min_x = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for &(cx, cy) in &[(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)] {
        let p = pmat.transform_point([cx, cy, 0.0]);
        min_x = min_x.min(p[0]);
        max_x = max_x.max(p[0]);
        min_y = min_y.min(p[1]);
        max_y = max_y.max(p[1]);
    }
    (min_x, max_x, min_y, max_y)
}

/// Collect vertices from `IfcClosedShell` / `IfcOpenShell` / `IfcConnectedFaceSet` -> `IfcFace` -> `IfcPolyLoop`,
/// and return the largest horizontal bottom-face polygon in XY (if any).
fn collect_shell_bbox_and_footprint(
    model: &StepModel<'_>,
    shell_id: EntityId,
    scale: f64,
    bb: &mut BBox3D,
) -> Option<Vec<[f64; 2]>> {
    // CfsFaces is attr 0 on IfcConnectedFaceSet (parent of ClosedShell / OpenShell)
    let faces = match model.get_arg(shell_id, 0) {
        Some(StepValue::List(l)) => l,
        _ => return None,
    };
    let mut horiz_faces: Vec<(f64, Vec<[f64; 2]>)> = Vec::new();
    for f_ref in faces {
        let fid = match f_ref.as_ref() {
            Some(id) => id,
            None => continue,
        };
        // IfcFace(Bounds[0])
        let bounds = match model.get_arg(fid, 0) {
            Some(StepValue::List(l)) => l,
            _ => continue,
        };
        for (b_idx, b_ref) in bounds.into_iter().enumerate() {
            let bid = match b_ref.as_ref() {
                Some(id) => id,
                None => continue,
            };
            // IfcFaceBound(Bound[0], Orientation[1]) -> Bound is IfcPolyLoop
            let loop_id = match model.get_arg(bid, 0).and_then(|v| v.as_ref()) {
                Some(id) => id,
                None => continue,
            };
            // IfcPolyLoop(Polygon[0])
            if let Some(StepValue::List(pts)) = model.get_arg(loop_id, 0) {
                let mut face_pts = Vec::with_capacity(pts.len());
                for p_ref in pts {
                    if let Some(pid) = p_ref.as_ref() {
                        let pt = resolve_cartesian_point(model, pid, scale);
                        bb.expand_point(pt);
                        face_pts.push(pt);
                    }
                }
                if b_idx == 0 && face_pts.len() >= 3 {
                    let z0 = face_pts[0][2];
                    if face_pts.iter().all(|p| (p[2] - z0).abs() < 0.005) {
                        let poly: Vec<[f64; 2]> = face_pts.iter().map(|p| [p[0], p[1]]).collect();
                        if shoelace_area_2d(&poly) > 1e-4 {
                            horiz_faces.push((z0, poly));
                        }
                    }
                }
            }
        }
    }
    if !bb.is_valid() || horiz_faces.is_empty() {
        return None;
    }
    horiz_faces
        .into_iter()
        .filter(|(z, _)| (*z - bb.min[2]).abs() < 0.01)
        .max_by(|a, b| {
            shoelace_area_2d(&a.1)
                .partial_cmp(&shoelace_area_2d(&b.1))
                .unwrap_or(std::cmp::Ordering::Equal)
        })
        .map(|(_, poly)| poly)
}

/// Collect vertices from `IfcCartesianPointList3D` or `IfcCartesianPointList2D`.
fn collect_point_list_3d_bbox(
    model: &StepModel<'_>,
    plist_id: EntityId,
    scale: f64,
    bb: &mut BBox3D,
) -> Vec<[f64; 3]> {
    // CoordList is attr 0: ((x1,y1,z1),(x2,y2,z2),...)
    let mut out = Vec::new();
    let ent = match model.get(plist_id) {
        Some(e) => e,
        None => return out,
    };
    let raw = ent.raw_args.trim();
    // Fast-path numeric scanner for large coordinate lists (avoids allocating millions of StepValues)
    let bytes = raw.as_bytes();
    let len = bytes.len();
    let mut i = 0;
    while i < len {
        if bytes[i] == b'(' {
            // Check if this is an inner tuple (not the outer list paren)
            let mut j = i + 1;
            while j < len && bytes[j].is_ascii_whitespace() {
                j += 1;
            }
            if j < len && bytes[j] != b'(' {
                // Find matching ')'
                let start = j;
                while j < len && bytes[j] != b')' {
                    j += 1;
                }
                if j < len {
                    let tuple = &raw[start..j];
                    let mut nums = [0.0f64; 3];
                    let mut count = 0usize;
                    for part in tuple.split(',') {
                        if count < 3 {
                            if let Ok(v) = part.trim().parse::<f64>() {
                                nums[count] = v * scale;
                                count += 1;
                            }
                        }
                    }
                    if count >= 2 {
                        bb.expand_point(nums);
                        out.push(nums);
                    }
                }
                i = j + 1;
                continue;
            }
        }
        i += 1;
    }
    out
}

fn shoelace_area_2d(poly: &[[f64; 2]]) -> f64 {
    if poly.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0;
    for i in 0..poly.len() {
        let p1 = poly[i];
        let p2 = poly[(i + 1) % poly.len()];
        sum += p1[0] * p2[1] - p2[0] * p1[1];
    }
    0.5 * sum.abs()
}

/// Extract the outer 2D polygon boundary of the bottom face of an `IfcTriangulatedFaceSet`.
fn extract_triangulated_footprint(
    pts: &[[f64; 3]],
    bb: &BBox3D,
    raw_args: &str,
) -> Option<Vec<[f64; 2]>> {
    if bb.extents()[2] < 0.005 || pts.len() < 3 {
        return None;
    }
    // IFCTRIANGULATEDFACESET(Coordinates[0], Normals[1], Closed[2], CoordIndex[3], ...)
    let args = parse_arg_list(raw_args);
    let idx_list = args.get(3).and_then(|v| v.as_list())?;

    let mut edge_counts: HashMap<(usize, usize), usize> = HashMap::new();
    for tri_val in idx_list {
        let tri = match tri_val.as_list() {
            Some(l) if l.len() >= 3 => l,
            _ => continue,
        };
        let i0 = match tri[0].as_i64() {
            Some(v) if v >= 1 && (v as usize) <= pts.len() => (v as usize) - 1,
            _ => continue,
        };
        let i1 = match tri[1].as_i64() {
            Some(v) if v >= 1 && (v as usize) <= pts.len() => (v as usize) - 1,
            _ => continue,
        };
        let i2 = match tri[2].as_i64() {
            Some(v) if v >= 1 && (v as usize) <= pts.len() => (v as usize) - 1,
            _ => continue,
        };
        if (pts[i0][2] - bb.min[2]).abs() < 0.005
            && (pts[i1][2] - bb.min[2]).abs() < 0.005
            && (pts[i2][2] - bb.min[2]).abs() < 0.005
        {
            for (u, v) in [(i0, i1), (i1, i2), (i2, i0)] {
                *edge_counts.entry((u, v)).or_insert(0) += 1;
            }
        }
    }

    let mut next_map: HashMap<usize, Vec<usize>> = HashMap::new();
    for &(u, v) in edge_counts.keys() {
        if !edge_counts.contains_key(&(v, u)) {
            next_map.entry(u).or_default().push(v);
        }
    }
    if next_map.is_empty() {
        return None;
    }

    let mut best_poly: Option<Vec<[f64; 2]>> = None;
    let mut best_area = 0.0f64;
    let mut visited_starts: std::collections::HashSet<usize> = std::collections::HashSet::new();
    let starts: Vec<usize> = next_map.keys().copied().collect();
    for start in starts {
        if visited_starts.contains(&start) {
            continue;
        }
        let mut loop_idx = Vec::new();
        let mut cur = start;
        for _ in 0..=pts.len() {
            if !visited_starts.insert(cur) {
                break;
            }
            loop_idx.push(cur);
            let next_opt = next_map.get_mut(&cur).and_then(|v| {
                if v.is_empty() {
                    None
                } else {
                    Some(v.remove(0))
                }
            });
            match next_opt {
                Some(nxt) if nxt == start => break,
                Some(nxt) => cur = nxt,
                None => break,
            }
        }
        if loop_idx.len() >= 3 {
            let poly: Vec<[f64; 2]> = loop_idx.iter().map(|&i| [pts[i][0], pts[i][1]]).collect();
            let area = shoelace_area_2d(&poly);
            if area > best_area {
                best_area = area;
                best_poly = Some(poly);
            }
        }
    }
    best_poly
}

/// Extract a gable/sloped wall `top_profile` (`[[s, height], ...]`) along local X from 3D vertices
/// when the wall's top Z height varies by more than 2 cm along its length.
fn extract_wall_top_profile_from_pts(pts: &[[f64; 3]], bb: &BBox3D) -> Option<Vec<[f64; 2]>> {
    let length = bb.extents()[0];
    let total_h = bb.extents()[2];
    if length < 0.05 || total_h < 0.05 || pts.len() < 4 {
        return None;
    }

    // Group max_z by 1mm X bucket
    let mut by_x: std::collections::BTreeMap<i64, (f64, f64)> = std::collections::BTreeMap::new();
    for p in pts {
        let key = (p[0] * 1000.0).round() as i64;
        let s = (p[0] - bb.min[0]).clamp(0.0, length);
        let h = (p[2] - bb.min[2]).max(0.0);
        by_x
            .entry(key)
            .and_modify(|e| {
                if h > e.1 {
                    *e = (s, h);
                }
            })
            .or_insert((s, h));
    }

    let samples: Vec<[f64; 2]> = by_x.into_values().map(|(s, h)| [s, h]).collect();
    if samples.len() < 2 {
        return None;
    }

    // Upper convex hull (Andrew's monotone chain upper hull) so rafter pockets/notches don't dip the envelope
    let mut hull: Vec<[f64; 2]> = Vec::new();
    for pt in samples {
        while hull.len() >= 2 {
            let a = hull[hull.len() - 2];
            let b = hull[hull.len() - 1];
            let cross = (b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0]);
            if cross >= -1e-6 {
                hull.pop();
            } else {
                break;
            }
        }
        hull.push(pt);
    }

    if hull.len() < 2 {
        return None;
    }
    let min_h = hull.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min);
    let max_h = hull.iter().map(|p| p[1]).fold(f64::NEG_INFINITY, f64::max);
    if max_h - min_h <= 0.02 {
        return None;
    }
    Some(hull)
}

/// Extract 3D polyline points (in meters) from common IFC curve entities.
pub fn extract_curve_points(
    model: &StepModel<'_>,
    curve_id: EntityId,
    scale: f64,
) -> Vec<[f64; 3]> {
    let ent = match model.get(curve_id) {
        Some(e) => e,
        None => return Vec::new(),
    };
    let tname = ent.type_name.to_ascii_uppercase();
    let args = parse_arg_list(ent.raw_args);

    match tname.as_str() {
        "IFCPOLYLINE" | "IFCPOLYLOOP" => {
            let mut pts = Vec::new();
            if let Some(list) = args.first().and_then(|v| v.as_list()) {
                for p in list {
                    if let Some(pid) = p.as_ref() {
                        pts.push(resolve_cartesian_point(model, pid, scale));
                    }
                }
            }
            pts
        }
        "IFCINDEXEDPOLYCURVE" => {
            // IFCINDEXEDPOLYCURVE(Points[0], Segments[1], SelfIntersect[2])
            let mut pts = Vec::new();
            if let Some(plist_id) = args.first().and_then(|v| v.as_ref()) {
                if let Some(StepValue::List(coords)) = model.get_arg(plist_id, 0) {
                    for c in coords {
                        if let Some(tuple) = c.as_list() {
                            let x = tuple.first().and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
                            let y = tuple.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
                            let z = tuple.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
                            pts.push([x, y, z]);
                        }
                    }
                }
            }
            pts
        }
        "IFCTRIMMEDCURVE" => {
            // IFCTRIMMEDCURVE(BasisCurve[0], Trim1[1], Trim2[2], ...)
            let mut pts = Vec::new();
            if let Some(t1) = args.get(1).and_then(|v| v.as_list()) {
                for v in t1 {
                    if let Some(pid) = v.as_ref() {
                        pts.push(resolve_cartesian_point(model, pid, scale));
                    }
                }
            }
            if let Some(t2) = args.get(2).and_then(|v| v.as_list()) {
                for v in t2 {
                    if let Some(pid) = v.as_ref() {
                        pts.push(resolve_cartesian_point(model, pid, scale));
                    }
                }
            }
            if pts.len() >= 2 {
                return pts;
            }
            if let Some(bc_id) = args.first().and_then(|v| v.as_ref()) {
                return extract_curve_points(model, bc_id, scale);
            }
            pts
        }
        "IFCCOMPOSITECURVE" => {
            // IFCCOMPOSITECURVE(Segments[0], SelfIntersect[1])
            let mut pts = Vec::new();
            if let Some(segs) = args.first().and_then(|v| v.as_list()) {
                for seg in segs {
                    if let Some(sid) = seg.as_ref() {
                        // IFCCOMPOSITECURVESEGMENT(Transition[0], SameSense[1], ParentCurve[2])
                        if let Some(pc_id) = model.get_arg(sid, 2).and_then(|v| v.as_ref()) {
                            pts.extend(extract_curve_points(model, pc_id, scale));
                        }
                    }
                }
            }
            pts
        }
        "IFCLINE" => {
            // IFCLINE(Pnt[0], Dir[1]) where Dir is IFCVECTOR(Orientation[0], Magnitude[1])
            let p0 = args
                .first()
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_cartesian_point(model, pid, scale))
                .unwrap_or([0.0, 0.0, 0.0]);
            if let Some(vec_id) = args.get(1).and_then(|v| v.as_ref()) {
                let vargs = model.parse_args(vec_id);
                let dir = vargs
                    .first()
                    .and_then(|v| v.as_ref())
                    .and_then(|did| resolve_direction(model, did))
                    .unwrap_or([1.0, 0.0, 0.0]);
                let mag = vargs.get(1).and_then(|v| v.as_f64()).unwrap_or(1.0) * scale;
                let p1 = [p0[0] + dir[0] * mag, p0[1] + dir[1] * mag, p0[2] + dir[2] * mag];
                return vec![p0, p1];
            }
            vec![p0]
        }
        "IFCCIRCLE" => {
            // IFCCIRCLE(Position[0], Radius[1])
            let mat = args
                .first()
                .and_then(|v| v.as_ref())
                .map(|pid| resolve_axis2_placement(model, pid, scale))
                .unwrap_or_else(Mat4::identity);
            let r = args.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
            vec![
                mat.transform_point([-r, -r, 0.0]),
                mat.transform_point([r, -r, 0.0]),
                mat.transform_point([r, r, 0.0]),
                mat.transform_point([-r, r, 0.0]),
            ]
        }
        _ => Vec::new(),
    }
}
