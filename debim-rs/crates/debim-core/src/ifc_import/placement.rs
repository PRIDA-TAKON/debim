use std::collections::HashMap;
use std::sync::RwLock;

use super::step_parser::{parse_arg_list, EntityId, StepModel, StepValue};

/// Row-major 4x4 affine transformation matrix (translation in column 3, units in meters).
#[derive(Debug, Clone, Copy)]
pub struct Mat4(pub [[f64; 4]; 4]);

impl Mat4 {
    pub const fn identity() -> Self {
        Mat4([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    }

    pub fn mul(&self, rhs: &Mat4) -> Mat4 {
        let a = &self.0;
        let b = &rhs.0;
        let mut out = [[0.0; 4]; 4];
        for i in 0..4 {
            for j in 0..4 {
                out[i][j] = a[i][0] * b[0][j]
                    + a[i][1] * b[1][j]
                    + a[i][2] * b[2][j]
                    + a[i][3] * b[3][j];
            }
        }
        Mat4(out)
    }

    #[inline]
    pub fn transform_point(&self, p: [f64; 3]) -> [f64; 3] {
        let m = &self.0;
        [
            m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
            m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3],
        ]
    }

    #[inline]
    pub fn transform_vec(&self, v: [f64; 3]) -> [f64; 3] {
        let m = &self.0;
        [
            m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
        ]
    }

    #[inline]
    pub fn translation(&self) -> [f64; 3] {
        [self.0[0][3], self.0[1][3], self.0[2][3]]
    }

    #[inline]
    pub fn x_axis(&self) -> [f64; 3] {
        [self.0[0][0], self.0[1][0], self.0[2][0]]
    }

    #[inline]
    pub fn y_axis(&self) -> [f64; 3] {
        [self.0[0][1], self.0[1][1], self.0[2][1]]
    }

    #[inline]
    pub fn z_axis(&self) -> [f64; 3] {
        [self.0[0][2], self.0[1][2], self.0[2][2]]
    }

    /// Invert a rigid-body transform (orthonormal 3x3 rotation + translation).
    pub fn invert_rigid(&self) -> Mat4 {
        let m = &self.0;
        let r00 = m[0][0];
        let r01 = m[1][0];
        let r02 = m[2][0];
        let r10 = m[0][1];
        let r11 = m[1][1];
        let r12 = m[2][1];
        let r20 = m[0][2];
        let r21 = m[1][2];
        let r22 = m[2][2];
        let tx = m[0][3];
        let ty = m[1][3];
        let tz = m[2][3];
        Mat4([
            [r00, r01, r02, -(r00 * tx + r01 * ty + r02 * tz)],
            [r10, r11, r12, -(r10 * tx + r11 * ty + r12 * tz)],
            [r20, r21, r22, -(r20 * tx + r21 * ty + r22 * tz)],
            [0.0, 0.0, 0.0, 1.0],
        ])
    }

    /// Extract Euler angles (rx, ry, rz) in radians matching Python `_extract_euler_angles`.
    pub fn euler_angles(&self) -> (f64, f64, f64) {
        let r = &self.0;
        let sy = (r[0][0] * r[0][0] + r[1][0] * r[1][0]).sqrt();
        let (rx, ry, rz) = if sy >= 1e-6 {
            (
                r[2][1].atan2(r[2][2]),
                (-r[2][0]).atan2(sy),
                r[1][0].atan2(r[0][0]),
            )
        } else {
            ((-r[1][2]).atan2(r[1][1]), (-r[2][0]).atan2(sy), 0.0)
        };
        (round4(rx), round4(ry), round4(rz))
    }

    /// Extract yaw angle (rotation around Z) in radians.
    pub fn yaw(&self) -> f64 {
        self.0[1][0].atan2(self.0[0][0])
    }
}

#[inline]
fn round4(v: f64) -> f64 {
    let r = (v * 10000.0).round() / 10000.0;
    if r == 0.0 { 0.0 } else { r }
}

#[inline]
pub fn vec3_norm(v: [f64; 3]) -> f64 {
    (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()
}

#[inline]
pub fn vec3_normalize(v: [f64; 3]) -> Option<[f64; 3]> {
    let n = vec3_norm(v);
    if n < 1e-12 {
        None
    } else {
        Some([v[0] / n, v[1] / n, v[2] / n])
    }
}

#[inline]
pub fn vec3_dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline]
pub fn vec3_cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

/// Thread-safe memoized cache for `IfcLocalPlacement` -> world 4x4 matrix.
pub struct PlacementCache {
    cache: RwLock<HashMap<EntityId, Mat4>>,
}

impl PlacementCache {
    pub fn new() -> Self {
        Self {
            cache: RwLock::new(HashMap::with_capacity(4096)),
        }
    }

    /// Resolve world 4x4 placement matrix for an element's `ObjectPlacement` (attr 5 on IfcProduct).
    pub fn resolve_element(&self, model: &StepModel<'_>, elem_id: EntityId) -> Mat4 {
        match model.get_arg(elem_id, 5).and_then(|v| v.as_ref()) {
            Some(pl_id) => self.resolve_placement(model, pl_id, 0),
            None => Mat4::identity(),
        }
    }

    /// Resolve an `IfcLocalPlacement` chain with memoization and cycle guard.
    pub fn resolve_placement(
        &self,
        model: &StepModel<'_>,
        placement_id: EntityId,
        depth: usize,
    ) -> Mat4 {
        if depth > 32 {
            return Mat4::identity();
        }
        if let Ok(guard) = self.cache.read() {
            if let Some(&m) = guard.get(&placement_id) {
                return m;
            }
        }

        let ent = match model.get(placement_id) {
            Some(e) => e,
            None => return Mat4::identity(),
        };
        let tname = ent.type_name.to_ascii_uppercase();
        let mat = if tname == "IFCLOCALPLACEMENT" {
            // IFCLOCALPLACEMENT(PlacementRelTo[0], RelativePlacement[1])
            let args = parse_arg_list(ent.raw_args);
            let parent_mat = match args.first().and_then(|v| v.as_ref()) {
                Some(parent_id) => self.resolve_placement(model, parent_id, depth + 1),
                None => Mat4::identity(),
            };
            let local_mat = match args.get(1).and_then(|v| v.as_ref()) {
                Some(ax_id) => resolve_axis2_placement(model, ax_id, model.length_scale),
                None => Mat4::identity(),
            };
            parent_mat.mul(&local_mat)
        } else {
            resolve_axis2_placement(model, placement_id, model.length_scale)
        };

        if let Ok(mut guard) = self.cache.write() {
            guard.insert(placement_id, mat);
        }
        mat
    }
}

/// Resolve `IfcAxis2Placement3D` or `IfcAxis2Placement2D` into a 4x4 matrix (in meters).
pub fn resolve_axis2_placement(model: &StepModel<'_>, id: EntityId, scale: f64) -> Mat4 {
    let ent = match model.get(id) {
        Some(e) => e,
        None => return Mat4::identity(),
    };
    let tname = ent.type_name.to_ascii_uppercase();
    let args = parse_arg_list(ent.raw_args);

    if tname == "IFCAXIS2PLACEMENT3D" {
        // IFCAXIS2PLACEMENT3D(Location[0], Axis[1], RefDirection[2])
        let loc = args
            .first()
            .and_then(|v| v.as_ref())
            .map(|pid| resolve_cartesian_point(model, pid, scale))
            .unwrap_or([0.0, 0.0, 0.0]);

        let z_raw = args
            .get(1)
            .and_then(|v| v.as_ref())
            .and_then(|did| resolve_direction(model, did))
            .unwrap_or([0.0, 0.0, 1.0]);
        let z = vec3_normalize(z_raw).unwrap_or([0.0, 0.0, 1.0]);

        let ref_raw = args
            .get(2)
            .and_then(|v| v.as_ref())
            .and_then(|did| resolve_direction(model, did))
            .unwrap_or_else(|| {
                if z[0].abs() < 0.9 {
                    [1.0, 0.0, 0.0]
                } else {
                    [0.0, 1.0, 0.0]
                }
            });

        // Gram-Schmidt orthogonalization: x = normalize(ref - (ref.z)*z)
        let dot = vec3_dot(ref_raw, z);
        let x_proj = [
            ref_raw[0] - dot * z[0],
            ref_raw[1] - dot * z[1],
            ref_raw[2] - dot * z[2],
        ];
        let x = vec3_normalize(x_proj).unwrap_or_else(|| {
            let fallback = if z[0].abs() < 0.9 {
                [1.0, 0.0, 0.0]
            } else {
                [0.0, 1.0, 0.0]
            };
            let d = vec3_dot(fallback, z);
            vec3_normalize([
                fallback[0] - d * z[0],
                fallback[1] - d * z[1],
                fallback[2] - d * z[2],
            ])
            .unwrap_or([1.0, 0.0, 0.0])
        });
        let y = vec3_cross(z, x);

        Mat4([
            [x[0], y[0], z[0], loc[0]],
            [x[1], y[1], z[1], loc[1]],
            [x[2], y[2], z[2], loc[2]],
            [0.0, 0.0, 0.0, 1.0],
        ])
    } else if tname == "IFCAXIS2PLACEMENT2D" {
        // IFCAXIS2PLACEMENT2D(Location[0], RefDirection[1])
        let loc = args
            .first()
            .and_then(|v| v.as_ref())
            .map(|pid| resolve_cartesian_point(model, pid, scale))
            .unwrap_or([0.0, 0.0, 0.0]);
        let ref_raw = args
            .get(1)
            .and_then(|v| v.as_ref())
            .and_then(|did| resolve_direction(model, did))
            .unwrap_or([1.0, 0.0, 0.0]);
        let x2 = vec3_normalize([ref_raw[0], ref_raw[1], 0.0]).unwrap_or([1.0, 0.0, 0.0]);
        let y2 = [-x2[1], x2[0], 0.0];
        Mat4([
            [x2[0], y2[0], 0.0, loc[0]],
            [x2[1], y2[1], 0.0, loc[1]],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    } else {
        Mat4::identity()
    }
}

/// Resolve `IfcCartesianTransformationOperator3D` / `NonUniform` / `2D` into a 4x4 matrix.
pub fn resolve_cartesian_transform(model: &StepModel<'_>, id: EntityId, scale: f64) -> Mat4 {
    let ent = match model.get(id) {
        Some(e) => e,
        None => return Mat4::identity(),
    };
    let tname = ent.type_name.to_ascii_uppercase();
    let args = parse_arg_list(ent.raw_args);
    // IFCCARTESIANTRANSFORMATIONOPERATOR(Axis1[0], Axis2[1], LocalOrigin[2], Scale[3], Axis3[4], Scale2[5], Scale3[6])
    let loc = args
        .get(2)
        .and_then(|v| v.as_ref())
        .map(|pid| resolve_cartesian_point(model, pid, scale))
        .unwrap_or([0.0, 0.0, 0.0]);
    let s1 = args.get(3).and_then(|v| v.as_f64()).unwrap_or(1.0);
    let (s2, s3) = if tname.contains("NONUNIFORM") {
        (
            args.get(5).and_then(|v| v.as_f64()).unwrap_or(s1),
            args.get(6).and_then(|v| v.as_f64()).unwrap_or(s1),
        )
    } else {
        (s1, s1)
    };

    let x_raw = args
        .first()
        .and_then(|v| v.as_ref())
        .and_then(|did| resolve_direction(model, did))
        .unwrap_or([1.0, 0.0, 0.0]);
    let x = vec3_normalize(x_raw).unwrap_or([1.0, 0.0, 0.0]);

    let z_opt = args
        .get(4)
        .and_then(|v| v.as_ref())
        .and_then(|did| resolve_direction(model, did))
        .and_then(vec3_normalize);

    let y_opt = args
        .get(1)
        .and_then(|v| v.as_ref())
        .and_then(|did| resolve_direction(model, did))
        .and_then(vec3_normalize);

    let (y, z) = match (y_opt, z_opt) {
        (Some(yv), Some(zv)) => (yv, zv),
        (Some(yv), None) => {
            let zv = vec3_normalize(vec3_cross(x, yv)).unwrap_or([0.0, 0.0, 1.0]);
            (yv, zv)
        }
        (None, Some(zv)) => {
            let yv = vec3_normalize(vec3_cross(zv, x)).unwrap_or([0.0, 1.0, 0.0]);
            (yv, zv)
        }
        (None, None) => {
            let fallback_z = if x[2].abs() < 0.9 {
                [0.0, 0.0, 1.0]
            } else {
                [0.0, 1.0, 0.0]
            };
            let yv = vec3_normalize(vec3_cross(fallback_z, x)).unwrap_or([0.0, 1.0, 0.0]);
            let zv = vec3_normalize(vec3_cross(x, yv)).unwrap_or([0.0, 0.0, 1.0]);
            (yv, zv)
        }
    };

    Mat4([
        [x[0] * s1, y[0] * s2, z[0] * s3, loc[0]],
        [x[1] * s1, y[1] * s2, z[1] * s3, loc[1]],
        [x[2] * s1, y[2] * s2, z[2] * s3, loc[2]],
        [0.0, 0.0, 0.0, 1.0],
    ])
}

pub fn resolve_cartesian_point(model: &StepModel<'_>, id: EntityId, scale: f64) -> [f64; 3] {
    if let Some(StepValue::List(coords)) = model.get_arg(id, 0) {
        let x = coords.first().and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
        let y = coords.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
        let z = coords.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0) * scale;
        return [x, y, z];
    }
    [0.0, 0.0, 0.0]
}

pub fn resolve_direction(model: &StepModel<'_>, id: EntityId) -> Option<[f64; 3]> {
    if let Some(StepValue::List(ratios)) = model.get_arg(id, 0) {
        let x = ratios.first().and_then(|v| v.as_f64()).unwrap_or(0.0);
        let y = ratios.get(1).and_then(|v| v.as_f64()).unwrap_or(0.0);
        let z = ratios.get(2).and_then(|v| v.as_f64()).unwrap_or(0.0);
        return Some([x, y, z]);
    }
    None
}
