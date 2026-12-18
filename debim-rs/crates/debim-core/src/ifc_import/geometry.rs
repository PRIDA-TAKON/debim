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
    /// Start & end points of the `Axis` representation in element local space (meters).
    pub axis_local: Option<([f64; 3], [f64; 3])>,
    pub needs_fallback: bool,
}

#[derive(Debug, Clone)]
struct MappedResult {
    bbox: Option<BBox3D>,
    extruded: Option<ExtrudedSolidInfo>,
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
                axis_local: None,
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
                axis_local: None,
                needs_fallback: false,
            };
        }
    };

    let mut body_bbox = BBox3D::empty();
    let mut fallback_bbox = BBox3D::empty();
    let mut extruded: Option<ExtrudedSolidInfo> = None;
    let mut axis_local: Option<([f64; 3], [f64; 3])> = None;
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

    ElementGeometry {
        placement,
        local_bbox: final_local,
        world_bbox,
        extruded,
        axis_local,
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
            bbox: None,
            extruded: None,
            needs_fallback: true,
        };
    }
    let ent = match model.get(item_id) {
        Some(e) => e,
        None => {
            return MappedResult {
                bbox: None,
                extruded: None,
                needs_fallback: false,
            };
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
            if let Some(shell_id) = args.first().and_then(|v| v.as_ref()) {
                collect_shell_bbox(model, shell_id, scale, &mut bb);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                extruded: None,
                needs_fallback: false,
            }
        }

        "IFCSHELLBASEDSURFACEMODEL" | "IFCFACEBASEDSURFACEMODEL" => {
            // SbsmBoundary / FbsmFaces is attr 0 (list of shells/face sets)
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            if let Some(list) = args.first().and_then(|v| v.as_list()) {
                for item in list {
                    if let Some(sid) = item.as_ref() {
                        collect_shell_bbox(model, sid, scale, &mut bb);
                    }
                }
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                extruded: None,
                needs_fallback: false,
            }
        }

        "IFCTRIANGULATEDFACESET" | "IFCPOLYGONALFACESET" => {
            // Coordinates (IfcCartesianPointList3D) is attr 0
            let args = parse_arg_list(ent.raw_args);
            let mut bb = BBox3D::empty();
            if let Some(plist_id) = args.first().and_then(|v| v.as_ref()) {
                collect_point_list_3d_bbox(model, plist_id, scale, &mut bb);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                extruded: None,
                needs_fallback: false,
            }
        }

        "IFCSWEPTDISKSOLID" | "IFCSWEPTDISKSOLIDPOLYGONAL" => {
            // IFCSWEPTDISKSOLID(Directrix[0], Radius[1], InnerRadius[2], StartParam[3], EndParam[4])
            let args = parse_arg_list(ent.raw_args);
            let radius = args.get(1).and_then(|v| v.as_f64()).unwrap_or(0.05) * scale;
            let mut bb = BBox3D::empty();
            if let Some(dir_id) = args.first().and_then(|v| v.as_ref()) {
                let pts = extract_curve_points(model, dir_id, scale);
                for p in pts {
                    bb.expand_point(p);
                }
                bb.expand_radius(radius);
            }
            MappedResult {
                bbox: if bb.is_valid() { Some(bb) } else { None },
                extruded: None,
                needs_fallback: false,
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
                extruded: None,
                needs_fallback: false,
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
                extruded: None,
                needs_fallback: false,
            }
        }

        "IFCMAPPEDITEM" => {
            // IFCMAPPEDITEM(MappingSource[0], MappingTarget[1])
            let args = parse_arg_list(ent.raw_args);
            let src_id = match args.first().and_then(|v| v.as_ref()) {
                Some(id) => id,
                None => {
                    return MappedResult {
                        bbox: None,
                        extruded: None,
                        needs_fallback: false,
                    };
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
            MappedResult {
                bbox: src_res.bbox.map(|bb| bb.transform(&target_mat)),
                extruded,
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
                    bbox: None,
                    extruded: None,
                    needs_fallback: true,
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
                bbox: None,
                extruded: None,
                needs_fallback: true,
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
                extruded: None,
                needs_fallback: needs_fb,
            }
        }

        _ => MappedResult {
            bbox: None,
            extruded: None,
            needs_fallback: false,
        },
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
            return MappedResult {
                bbox: None,
                extruded: None,
                needs_fallback: false,
            };
        }
    };

    // IfcShapeRepresentation.Items is attr 3
    let items = match model
        .get_arg(rep_id, 3)
        .and_then(|v| v.as_list().map(|l| l.to_vec()))
    {
        Some(l) => l,
        None => {
            return MappedResult {
                bbox: None,
                extruded: None,
                needs_fallback: false,
            };
        }
    };

    let mut bb = BBox3D::empty();
    let mut extruded = None;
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
            needs_fallback |= sub.needs_fallback;
        }
    }

    MappedResult {
        bbox: if bb.is_valid() { Some(bb) } else { None },
        extruded,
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
            return MappedResult {
                bbox: None,
                extruded: None,
                needs_fallback: false,
            };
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

    let prof = extract_profile_2d(model, profile_id, scale);
    let ext_dir_in_elem = pos_mat.transform_vec(ext_dir);

    let extruded_info = ExtrudedSolidInfo {
        depth,
        x_dim: prof.as_ref().map(|p| p.max_x - p.min_x),
        y_dim: prof.as_ref().map(|p| p.max_y - p.min_y),
        is_rect_profile: prof.as_ref().map(|p| p.is_rect).unwrap_or(false),
        profile_offset_x: prof.as_ref().map(|p| p.offset_x).unwrap_or(0.0),
        ext_dir_in_elem,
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
        needs_fallback: false,
    }
}

struct Profile2DBox {
    min_x: f64,
    max_x: f64,
    min_y: f64,
    max_y: f64,
    is_rect: bool,
    offset_x: f64,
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
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: true,
                offset_x,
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
                offset_x: t[0],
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
                offset_x: pmat.translation()[0],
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
                offset_x: pmat.translation()[0],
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
            for p in pts {
                min_x = min_x.min(p[0]);
                max_x = max_x.max(p[0]);
                min_y = min_y.min(p[1]);
                max_y = max_y.max(p[1]);
            }
            Some(Profile2DBox {
                min_x,
                max_x,
                min_y,
                max_y,
                is_rect: false,
                offset_x: (min_x + max_x) * 0.5,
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

/// Collect vertices from `IfcClosedShell` / `IfcOpenShell` / `IfcConnectedFaceSet` -> `IfcFace` -> `IfcPolyLoop`.
fn collect_shell_bbox(model: &StepModel<'_>, shell_id: EntityId, scale: f64, bb: &mut BBox3D) {
    // CfsFaces is attr 0 on IfcConnectedFaceSet (parent of ClosedShell / OpenShell)
    let faces = match model.get_arg(shell_id, 0) {
        Some(StepValue::List(l)) => l,
        _ => return,
    };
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
        for b_ref in bounds {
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
                for p_ref in pts {
                    if let Some(pid) = p_ref.as_ref() {
                        bb.expand_point(resolve_cartesian_point(model, pid, scale));
                    }
                }
            }
        }
    }
}

/// Collect vertices from `IfcCartesianPointList3D` or `IfcCartesianPointList2D`.
fn collect_point_list_3d_bbox(
    model: &StepModel<'_>,
    plist_id: EntityId,
    scale: f64,
    bb: &mut BBox3D,
) {
    // CoordList is attr 0: ((x1,y1,z1),(x2,y2,z2),...)
    let ent = match model.get(plist_id) {
        Some(e) => e,
        None => return,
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
                    }
                }
                i = j + 1;
                continue;
            }
        }
        i += 1;
    }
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
