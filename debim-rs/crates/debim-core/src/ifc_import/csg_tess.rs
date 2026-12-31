//! Pure-Rust triangle mesh tessellator and volume/surface-area calculator for `ifc_import`.
//!
//! Provides exact closed-mesh volume (signed tetrahedron sum), surface area,
//! bounding box, transform/merge utilities, and primitive tessellators for boxes,
//! cylinders, arbitrary simple extruded polygons (ear-clipping, supporting concave
//! shapes), and walls/slabs with rectangular opening cutouts.

use serde::{Deserialize, Serialize};
use std::f64::consts::TAU;

/// Indexed triangle mesh in 3D space (meters).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct TriangleMesh {
    pub vertices: Vec<[f64; 3]>,
    pub indices: Vec<[usize; 3]>,
}

impl TriangleMesh {
    /// Creates an empty triangle mesh.
    #[inline]
    pub fn new() -> Self {
        Self {
            vertices: Vec::new(),
            indices: Vec::new(),
        }
    }

    /// Computes the exact enclosed volume of a closed, consistently wound mesh
    /// via the signed tetrahedron sum.
    pub fn volume(&self) -> f64 {
        let mut sum = 0.0_f64;
        for &[i0, i1, i2] in &self.indices {
            let v0 = self.vertices[i0];
            let v1 = self.vertices[i1];
            let v2 = self.vertices[i2];
            sum += dot3(v0, cross3(v1, v2));
        }
        (sum / 6.0).abs()
    }

    /// Computes the total surface area of all triangles in the mesh.
    pub fn surface_area(&self) -> f64 {
        let mut area = 0.0_f64;
        for &[i0, i1, i2] in &self.indices {
            let v0 = self.vertices[i0];
            let v1 = self.vertices[i1];
            let v2 = self.vertices[i2];
            let e1 = sub3(v1, v0);
            let e2 = sub3(v2, v0);
            area += 0.5 * len3(cross3(e1, e2));
        }
        area
    }

    /// Returns the axis-aligned bounding box `(min, max)`, or `None` if empty.
    pub fn bounding_box(&self) -> Option<([f64; 3], [f64; 3])> {
        let first = *self.vertices.first()?;
        let mut min = first;
        let mut max = first;
        for &v in &self.vertices[1..] {
            for k in 0..3 {
                if v[k] < min[k] {
                    min[k] = v[k];
                }
                if v[k] > max[k] {
                    max[k] = v[k];
                }
            }
        }
        Some((min, max))
    }

    /// Translates all vertices in place by `(dx, dy, dz)`.
    pub fn translate(&mut self, dx: f64, dy: f64, dz: f64) {
        for v in &mut self.vertices {
            v[0] += dx;
            v[1] += dy;
            v[2] += dz;
        }
    }

    /// Appends another mesh's vertices and offset triangle indices into `self`.
    pub fn merge(&mut self, other: &TriangleMesh) {
        let offset = self.vertices.len();
        self.vertices.extend_from_slice(&other.vertices);
        self.indices.reserve(other.indices.len());
        for &[i0, i1, i2] in &other.indices {
            self.indices.push([i0 + offset, i1 + offset, i2 + offset]);
        }
    }
}

/// Tessellates an axis-aligned box `[0, width] x [0, depth] x [0, height]`
/// with 8 vertices and 12 outward-wound triangles.
pub fn tessellate_box(width: f64, depth: f64, height: f64) -> TriangleMesh {
    if !is_pos_finite(width) || !is_pos_finite(depth) || !is_pos_finite(height) {
        return TriangleMesh::new();
    }

    let vertices = vec![
        [0.0, 0.0, 0.0],       // 0
        [width, 0.0, 0.0],     // 1
        [width, depth, 0.0],   // 2
        [0.0, depth, 0.0],     // 3
        [0.0, 0.0, height],    // 4
        [width, 0.0, height],  // 5
        [width, depth, height], // 6
        [0.0, depth, height],  // 7
    ];

    let indices = vec![
        // Bottom (-Z)
        [0, 2, 1],
        [0, 3, 2],
        // Top (+Z)
        [4, 5, 6],
        [4, 6, 7],
        // Front (-Y)
        [0, 1, 5],
        [0, 5, 4],
        // Back (+Y)
        [2, 3, 7],
        [2, 7, 6],
        // Left (-X)
        [3, 0, 4],
        [3, 4, 7],
        // Right (+X)
        [1, 2, 6],
        [1, 6, 5],
    ];

    TriangleMesh { vertices, indices }
}

/// Tessellates a vertical cylinder centered at `(0, 0)` spanning `z in [0, height]`.
///
/// `segments` is clamped to at least 3.
pub fn tessellate_cylinder(radius: f64, height: f64, segments: usize) -> TriangleMesh {
    if !is_pos_finite(radius) || !is_pos_finite(height) {
        return TriangleMesh::new();
    }

    let n = segments.max(3);
    let mut vertices = Vec::with_capacity(2 * n + 2);
    let mut indices = Vec::with_capacity(4 * n);

    for i in 0..n {
        let angle = TAU * (i as f64) / (n as f64);
        let x = radius * angle.cos();
        let y = radius * angle.sin();
        vertices.push([x, y, 0.0]);
    }
    for i in 0..n {
        let angle = TAU * (i as f64) / (n as f64);
        let x = radius * angle.cos();
        let y = radius * angle.sin();
        vertices.push([x, y, height]);
    }

    let bot_center = 2 * n;
    let top_center = 2 * n + 1;
    vertices.push([0.0, 0.0, 0.0]);
    vertices.push([0.0, 0.0, height]);

    for i in 0..n {
        let next = (i + 1) % n;
        let b0 = i;
        let b1 = next;
        let t0 = n + i;
        let t1 = n + next;

        // Bottom cap (-Z)
        indices.push([bot_center, b1, b0]);
        // Top cap (+Z)
        indices.push([top_center, t0, t1]);
        // Side wall (outward)
        indices.push([b0, b1, t1]);
        indices.push([b0, t1, t0]);
    }

    TriangleMesh { vertices, indices }
}

/// Tessellates a vertical extrusion of an arbitrary simple 2D polygon (convex or concave)
/// spanning `z in [0, height]`, using ear-clipping triangulation for the caps.
pub fn tessellate_extruded_polygon(polygon: &[[f64; 2]], height: f64) -> TriangleMesh {
    if !is_pos_finite(height) || polygon.len() < 3 {
        return TriangleMesh::new();
    }

    let mut pts = clean_polygon(polygon);
    if pts.len() < 3 {
        return TriangleMesh::new();
    }

    let signed_area = polygon_signed_area(&pts);
    if !signed_area.is_finite() || signed_area.abs() < 1e-12 {
        return TriangleMesh::new();
    }
    if signed_area < 0.0 {
        pts.reverse();
    }

    let cap_tris = ear_clip_triangulate(&pts);
    if cap_tris.is_empty() {
        return TriangleMesh::new();
    }

    let n = pts.len();
    let mut vertices = Vec::with_capacity(2 * n);
    for &[x, y] in &pts {
        vertices.push([x, y, 0.0]);
    }
    for &[x, y] in &pts {
        vertices.push([x, y, height]);
    }

    let mut indices = Vec::with_capacity(cap_tris.len() * 2 + n * 2);

    // Bottom cap (-Z: reverse CCW winding)
    for &[a, b, c] in &cap_tris {
        indices.push([a, c, b]);
    }
    // Top cap (+Z: keep CCW winding)
    for &[a, b, c] in &cap_tris {
        indices.push([n + a, n + b, n + c]);
    }
    // Side walls (outward for CCW base polygon)
    for i in 0..n {
        let next = (i + 1) % n;
        let b0 = i;
        let b1 = next;
        let t0 = n + i;
        let t1 = n + next;
        indices.push([b0, b1, t1]);
        indices.push([b0, t1, t0]);
    }

    TriangleMesh { vertices, indices }
}

/// Computes exact net `(volume_m3, surface_area_m2)` for a rectangular wall/slab
/// `[0, length] x [0, thickness] x [0, height]` with rectangular opening cutouts
/// specified as `(offset_s, sill_z, width, height)`.
///
/// Uses 2D coordinate compression so overlapping openings, door openings flush with
/// the base (`sill_z == 0`), and openings extending beyond the host boundary are all
/// handled exactly without double-subtraction, including revealed jamb/sill/soffit
/// surface areas.
pub fn tessellate_box_with_openings(
    length: f64,
    thickness: f64,
    height: f64,
    openings: &[(f64, f64, f64, f64)],
) -> (f64, f64) {
    if !is_pos_finite(length) || !is_pos_finite(thickness) || !is_pos_finite(height) {
        return (0.0, 0.0);
    }

    let mut clipped: Vec<(f64, f64, f64, f64)> = Vec::new();
    let mut xs = vec![0.0_f64, length];
    let mut zs = vec![0.0_f64, height];

    for &(offset_s, sill_z, ow, oh) in openings {
        if !offset_s.is_finite()
            || !sill_z.is_finite()
            || !is_pos_finite(ow)
            || !is_pos_finite(oh)
        {
            continue;
        }
        let x0 = offset_s.max(0.0);
        let x1 = (offset_s + ow).min(length);
        let z0 = sill_z.max(0.0);
        let z1 = (sill_z + oh).min(height);
        if x1 - x0 > 1e-9 && z1 - z0 > 1e-9 {
            clipped.push((x0, z0, x1, z1));
            xs.push(x0);
            xs.push(x1);
            zs.push(z0);
            zs.push(z1);
        }
    }

    if clipped.is_empty() {
        let vol = length * thickness * height;
        let area = 2.0 * (length * thickness + length * height + thickness * height);
        return (vol, area);
    }

    dedup_sorted(&mut xs, 1e-9);
    dedup_sorted(&mut zs, 1e-9);

    let nx = xs.len().saturating_sub(1);
    let nz = zs.len().saturating_sub(1);
    if nx == 0 || nz == 0 {
        return (0.0, 0.0);
    }

    let mut solid = vec![vec![true; nz]; nx];
    for (ix, row) in solid.iter_mut().enumerate() {
        let cx = 0.5 * (xs[ix] + xs[ix + 1]);
        for (iz, cell) in row.iter_mut().enumerate() {
            let cz = 0.5 * (zs[iz] + zs[iz + 1]);
            for &(x0, z0, x1, z1) in &clipped {
                if cx > x0 && cx < x1 && cz > z0 && cz < z1 {
                    *cell = false;
                    break;
                }
            }
        }
    }

    let mut net_face_area = 0.0_f64;
    let mut perimeter_len = 0.0_f64;

    for ix in 0..nx {
        let dx = xs[ix + 1] - xs[ix];
        for iz in 0..nz {
            if !solid[ix][iz] {
                continue;
            }
            let dz = zs[iz + 1] - zs[iz];
            net_face_area += dx * dz;

            // Left edge
            if ix == 0 || !solid[ix - 1][iz] {
                perimeter_len += dz;
            }
            // Right edge
            if ix + 1 == nx || !solid[ix + 1][iz] {
                perimeter_len += dz;
            }
            // Bottom edge
            if iz == 0 || !solid[ix][iz - 1] {
                perimeter_len += dx;
            }
            // Top edge
            if iz + 1 == nz || !solid[ix][iz + 1] {
                perimeter_len += dx;
            }
        }
    }

    let volume = net_face_area * thickness;
    let surface_area = 2.0 * net_face_area + perimeter_len * thickness;
    (volume, surface_area)
}

#[inline]
fn is_pos_finite(v: f64) -> bool {
    v.is_finite() && v > 0.0
}

#[inline]
fn sub3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline]
fn cross3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

#[inline]
fn dot3(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline]
fn len3(a: [f64; 3]) -> f64 {
    (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt()
}

#[inline]
fn cross2(o: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 {
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
}

fn clean_polygon(polygon: &[[f64; 2]]) -> Vec<[f64; 2]> {
    const EPS_SQ: f64 = 1e-18;
    let mut out: Vec<[f64; 2]> = Vec::with_capacity(polygon.len());
    for &p in polygon {
        if !p[0].is_finite() || !p[1].is_finite() {
            continue;
        }
        if let Some(&last) = out.last() {
            let dx = p[0] - last[0];
            let dy = p[1] - last[1];
            if dx * dx + dy * dy <= EPS_SQ {
                continue;
            }
        }
        out.push(p);
    }
    while out.len() >= 2 {
        let first = out[0];
        let last = out[out.len() - 1];
        let dx = first[0] - last[0];
        let dy = first[1] - last[1];
        if dx * dx + dy * dy <= EPS_SQ {
            out.pop();
        } else {
            break;
        }
    }
    out
}

fn polygon_signed_area(pts: &[[f64; 2]]) -> f64 {
    let n = pts.len();
    let mut sum = 0.0_f64;
    for i in 0..n {
        let p = pts[i];
        let q = pts[(i + 1) % n];
        sum += p[0] * q[1] - q[0] * p[1];
    }
    0.5 * sum
}

fn point_in_triangle_2d(p: [f64; 2], a: [f64; 2], b: [f64; 2], c: [f64; 2]) -> bool {
    const EPS: f64 = -1e-12;
    let c1 = cross2(a, b, p);
    let c2 = cross2(b, c, p);
    let c3 = cross2(c, a, p);
    c1 >= EPS && c2 >= EPS && c3 >= EPS
}

/// Ear-clipping triangulation for a simple CCW 2D polygon.
/// Returns vertex index triples into `pts`.
fn ear_clip_triangulate(pts: &[[f64; 2]]) -> Vec<[usize; 3]> {
    let n = pts.len();
    if n < 3 {
        return Vec::new();
    }
    if n == 3 {
        return vec![[0, 1, 2]];
    }

    let mut remaining: Vec<usize> = (0..n).collect();
    let mut tris: Vec<[usize; 3]> = Vec::with_capacity(n - 2);
    let mut guard = 0usize;
    let max_iters = n * n + n;

    while remaining.len() > 3 && guard < max_iters {
        guard += 1;
        let m = remaining.len();
        let mut clipped = false;

        for i in 0..m {
            let prev = remaining[(i + m - 1) % m];
            let curr = remaining[i];
            let next = remaining[(i + 1) % m];
            let a = pts[prev];
            let b = pts[curr];
            let c = pts[next];

            // Must be a strictly convex corner (CCW polygon)
            if cross2(a, b, c) <= 1e-12 {
                continue;
            }

            let mut contains_other = false;
            for &idx in &remaining {
                if idx == prev || idx == curr || idx == next {
                    continue;
                }
                if point_in_triangle_2d(pts[idx], a, b, c) {
                    contains_other = true;
                    break;
                }
            }

            if !contains_other {
                tris.push([prev, curr, next]);
                remaining.remove(i);
                clipped = true;
                break;
            }
        }

        if !clipped {
            // Remove collinear vertices if progress stalled due to T-like edges
            let mut removed_collinear = false;
            for i in 0..m {
                let prev = remaining[(i + m - 1) % m];
                let curr = remaining[i];
                let next = remaining[(i + 1) % m];
                if cross2(pts[prev], pts[curr], pts[next]).abs() <= 1e-12 {
                    remaining.remove(i);
                    removed_collinear = true;
                    break;
                }
            }
            if !removed_collinear {
                break;
            }
        }
    }

    if remaining.len() == 3 {
        tris.push([remaining[0], remaining[1], remaining[2]]);
    }

    tris
}

fn dedup_sorted(vals: &mut Vec<f64>, tol: f64) {
    vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    vals.dedup_by(|a, b| (*a - *b).abs() <= tol);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::PI;

    #[test]
    fn box_volume_area_bbox_translate_merge() {
        let mut b = tessellate_box(2.0, 3.0, 4.0);
        assert_eq!(b.vertices.len(), 8);
        assert_eq!(b.indices.len(), 12);
        assert!((b.volume() - 24.0).abs() < 1e-12);
        assert!((b.surface_area() - 52.0).abs() < 1e-12);
        assert_eq!(b.bounding_box(), Some(([0.0, 0.0, 0.0], [2.0, 3.0, 4.0])));

        b.translate(1.0, -2.0, 5.0);
        assert_eq!(b.bounding_box(), Some(([1.0, -2.0, 5.0], [3.0, 1.0, 9.0])));
        assert!((b.volume() - 24.0).abs() < 1e-12);

        let b2 = tessellate_box(1.0, 1.0, 1.0);
        b.merge(&b2);
        assert_eq!(b.vertices.len(), 16);
        assert_eq!(b.indices.len(), 24);
        assert!((b.volume() - 25.0).abs() < 1e-12);
        assert!((b.surface_area() - 58.0).abs() < 1e-12);

        let empty = tessellate_box(0.0, 3.0, 4.0);
        assert_eq!(empty.bounding_box(), None);
        assert_eq!(empty.volume(), 0.0);
        assert_eq!(empty.surface_area(), 0.0);
    }

    #[test]
    fn cylinder_volume_area_convergence() {
        let r = 1.5;
        let h = 4.0;
        let exact_vol = PI * r * r * h;
        let exact_area = 2.0 * PI * r * h + 2.0 * PI * r * r;

        let err_16 = (tessellate_cylinder(r, h, 16).volume() - exact_vol).abs() / exact_vol;
        let err_64 = (tessellate_cylinder(r, h, 64).volume() - exact_vol).abs() / exact_vol;
        let c256 = tessellate_cylinder(r, h, 256);
        let err_256_vol = (c256.volume() - exact_vol).abs() / exact_vol;
        let err_256_area = (c256.surface_area() - exact_area).abs() / exact_area;

        assert!(err_16 > err_64);
        assert!(err_64 > err_256_vol);
        assert!(err_256_vol < 1e-3, "vol rel err = {err_256_vol}");
        assert!(err_256_area < 1e-3, "area rel err = {err_256_area}");
    }

    #[test]
    fn concave_l_shape_extrusion() {
        // L-shape: 4x4 square minus 2x2 upper-right cutout -> area = 12, perimeter = 16
        let l_ccw = vec![
            [0.0, 0.0],
            [4.0, 0.0],
            [4.0, 2.0],
            [2.0, 2.0],
            [2.0, 4.0],
            [0.0, 4.0],
        ];
        let h = 3.0;
        let expected_vol = 12.0 * h;
        let expected_area = 2.0 * 12.0 + 16.0 * h;

        let mesh = tessellate_extruded_polygon(&l_ccw, h);
        assert!((mesh.volume() - expected_vol).abs() < 1e-10);
        assert!((mesh.surface_area() - expected_area).abs() < 1e-10);

        // Same polygon given clockwise with an explicit closing vertex
        let mut l_cw = l_ccw.clone();
        l_cw.reverse();
        l_cw.push(l_cw[0]);
        let mesh_cw = tessellate_extruded_polygon(&l_cw, h);
        assert!((mesh_cw.volume() - expected_vol).abs() < 1e-10);
        assert!((mesh_cw.surface_area() - expected_area).abs() < 1e-10);
    }

    #[test]
    fn wall_with_openings_net_volume_and_area() {
        // 5.0m x 0.2m x 3.0m wall (gross volume = 3.0 m3)
        // Window: offset 1.0, sill 0.9, w 1.2, h 1.2 -> cutout = 1.44 m2
        let (vol, area) = tessellate_box_with_openings(5.0, 0.2, 3.0, &[(1.0, 0.9, 1.2, 1.2)]);
        let expected_face = 5.0 * 3.0 - 1.2 * 1.2;
        let expected_vol = expected_face * 0.2;
        let expected_area = 2.0 * expected_face + (2.0 * (5.0 + 3.0) + 2.0 * (1.2 + 1.2)) * 0.2;
        assert!((vol - expected_vol).abs() < 1e-12);
        assert!((area - expected_area).abs() < 1e-12);

        // Door touching floor (sill_z = 0.0): offset 0.5, w 0.9, h 2.1
        let (d_vol, d_area) = tessellate_box_with_openings(4.0, 0.15, 3.0, &[(0.5, 0.0, 0.9, 2.1)]);
        let d_face = 4.0 * 3.0 - 0.9 * 2.1;
        // Door removes 0.9m of bottom perimeter and adds 2*2.1 + 0.9 = 5.1m of jamb/head
        let d_perim = 2.0 * (4.0 + 3.0) - 0.9 + 2.0 * 2.1 + 0.9;
        assert!((d_vol - d_face * 0.15).abs() < 1e-12);
        assert!((d_area - (2.0 * d_face + d_perim * 0.15)).abs() < 1e-12);

        // Overlapping openings must not double-subtract
        let (o_vol, _) = tessellate_box_with_openings(
            5.0,
            0.2,
            3.0,
            &[(1.0, 0.5, 2.0, 1.5), (2.0, 0.5, 2.0, 1.5)],
        );
        // Union is [1.0, 4.0] x [0.5, 2.0] -> area 3.0 * 1.5 = 4.5 m2
        assert!((o_vol - (15.0 - 4.5) * 0.2).abs() < 1e-12);
    }
}
