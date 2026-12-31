//! Pure-Rust 2D computational geometry kernel for `debim-core`.
//!
//! Replaces `shapely` for core CLI tasks (physics load-path checking, OBB/polygon
//! overlap, distance queries, and winding normalization) with zero external crates.

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Aabb2D {
    pub min_x: f64,
    pub min_y: f64,
    pub max_x: f64,
    pub max_y: f64,
}

impl Aabb2D {
    #[inline]
    pub fn intersects(&self, other: &Aabb2D, tol: f64) -> bool {
        self.min_x <= other.max_x + tol
            && self.max_x >= other.min_x - tol
            && self.min_y <= other.max_y + tol
            && self.max_y >= other.min_y - tol
    }

    #[inline]
    pub fn min_distance_lower_bound(&self, other: &Aabb2D) -> f64 {
        let dx = if self.max_x < other.min_x {
            other.min_x - self.max_x
        } else if other.max_x < self.min_x {
            self.min_x - other.max_x
        } else {
            0.0
        };
        let dy = if self.max_y < other.min_y {
            other.min_y - self.max_y
        } else if other.max_y < self.min_y {
            self.min_y - other.max_y
        } else {
            0.0
        };
        dx.hypot(dy)
    }
}

#[derive(Debug, Clone)]
pub struct Polygon2D {
    /// Closed-implicit ring of vertices (last vertex NOT duplicated unless caller did so).
    pub pts: Vec<[f64; 2]>,
    pub aabb: Aabb2D,
}

impl Polygon2D {
    pub fn new(mut pts: Vec<[f64; 2]>) -> Self {
        // Strip trailing duplicate closing vertex if present
        while pts.len() >= 2 {
            let first = pts[0];
            let last = pts[pts.len() - 1];
            if (first[0] - last[0]).hypot(first[1] - last[1]) < 1e-12 {
                pts.pop();
            } else {
                break;
            }
        }
        let aabb = compute_aabb(&pts);
        Self { pts, aabb }
    }

    /// Create a 2D oriented bounding box centered at `(cx, cy)`.
    pub fn from_obb(cx: f64, cy: f64, width: f64, depth: f64, angle_rad: f64) -> Self {
        let hw = width.max(1e-4) * 0.5;
        let hd = depth.max(1e-4) * 0.5;
        let (s, c) = angle_rad.sin_cos();
        let corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)];
        let pts = corners
            .iter()
            .map(|(dx, dy)| [cx + dx * c - dy * s, cy + dx * s + dy * c])
            .collect();
        Self::new(pts)
    }

    /// Create a rectangular strip polygon around segment `p1 -> p2` with given `thickness`.
    pub fn from_segment(p1: [f64; 2], p2: [f64; 2], thickness: f64) -> Self {
        let dx = p2[0] - p1[0];
        let dy = p2[1] - p1[1];
        let len = dx.hypot(dy);
        let ht = thickness.max(1e-4) * 0.5;
        if len < 1e-9 {
            return Self::from_obb(p1[0], p1[1], ht * 2.0, ht * 2.0, 0.0);
        }
        let nx = -dy / len * ht;
        let ny = dx / len * ht;
        Self::new(vec![
            [p1[0] - nx, p1[1] - ny],
            [p2[0] - nx, p2[1] - ny],
            [p2[0] + nx, p2[1] + ny],
            [p1[0] + nx, p1[1] + ny],
        ])
    }

    /// Create a regular 16-gon approximating a circle centered at `(cx, cy)`.
    pub fn from_circle(cx: f64, cy: f64, radius: f64, segments: usize) -> Self {
        let r = radius.max(1e-4);
        let n = segments.max(8);
        let pts = (0..n)
            .map(|i| {
                let a = (i as f64 / n as f64) * std::f64::consts::TAU;
                [cx + r * a.cos(), cy + r * a.sin()]
            })
            .collect();
        Self::new(pts)
    }

    #[inline]
    pub fn is_empty(&self) -> bool {
        self.pts.is_empty()
    }

    pub fn signed_area(&self) -> f64 {
        let n = self.pts.len();
        if n < 3 {
            return 0.0;
        }
        let mut s = 0.0;
        for i in 0..n {
            let j = (i + 1) % n;
            s += self.pts[i][0] * self.pts[j][1] - self.pts[j][0] * self.pts[i][1];
        }
        s * 0.5
    }

    pub fn area(&self) -> f64 {
        self.signed_area().abs()
    }

    pub fn centroid(&self) -> [f64; 2] {
        let n = self.pts.len();
        if n == 0 {
            return [0.0, 0.0];
        }
        if n < 3 {
            let sx: f64 = self.pts.iter().map(|p| p[0]).sum();
            let sy: f64 = self.pts.iter().map(|p| p[1]).sum();
            return [sx / n as f64, sy / n as f64];
        }
        let mut cx = 0.0;
        let mut cy = 0.0;
        let mut a2 = 0.0;
        for i in 0..n {
            let j = (i + 1) % n;
            let cross = self.pts[i][0] * self.pts[j][1] - self.pts[j][0] * self.pts[i][1];
            a2 += cross;
            cx += (self.pts[i][0] + self.pts[j][0]) * cross;
            cy += (self.pts[i][1] + self.pts[j][1]) * cross;
        }
        if a2.abs() < 1e-12 {
            let sx: f64 = self.pts.iter().map(|p| p[0]).sum();
            let sy: f64 = self.pts.iter().map(|p| p[1]).sum();
            return [sx / n as f64, sy / n as f64];
        }
        [cx / (3.0 * a2), cy / (3.0 * a2)]
    }

    pub fn contains_point(&self, p: [f64; 2], tol: f64) -> bool {
        let n = self.pts.len();
        if n == 0 {
            return false;
        }
        if p[0] < self.aabb.min_x - tol
            || p[0] > self.aabb.max_x + tol
            || p[1] < self.aabb.min_y - tol
            || p[1] > self.aabb.max_y + tol
        {
            return false;
        }
        // Boundary check
        for i in 0..n {
            let j = (i + 1) % n;
            if point_to_segment_distance(p, self.pts[i], self.pts[j]) <= tol {
                return true;
            }
        }
        if n < 3 {
            return false;
        }
        // Ray casting
        let mut inside = false;
        for i in 0..n {
            let j = (i + 1) % n;
            let yi = self.pts[i][1];
            let yj = self.pts[j][1];
            let xi = self.pts[i][0];
            let xj = self.pts[j][0];
            if (yi > p[1]) != (yj > p[1]) {
                let x_int = xi + (p[1] - yi) * (xj - xi) / (yj - yi);
                if p[0] < x_int {
                    inside = !inside;
                }
            }
        }
        inside
    }

    pub fn distance_to(&self, other: &Polygon2D) -> f64 {
        self.nearest_points(other).0
    }

    /// Returns `(distance, point_on_self, point_on_other)`.
    pub fn nearest_points(&self, other: &Polygon2D) -> (f64, [f64; 2], [f64; 2]) {
        if self.is_empty() || other.is_empty() {
            return (f64::INFINITY, [0.0, 0.0], [0.0, 0.0]);
        }
        // Fast check for vertex containment (overlap => distance 0)
        for &p in &self.pts {
            if other.contains_point(p, 1e-9) {
                return (0.0, p, p);
            }
        }
        for &q in &other.pts {
            if self.contains_point(q, 1e-9) {
                return (0.0, q, q);
            }
        }
        let n1 = self.pts.len();
        let n2 = other.pts.len();
        let mut best_d = f64::INFINITY;
        let mut best_p1 = self.pts[0];
        let mut best_p2 = other.pts[0];

        for i in 0..n1 {
            let a1 = self.pts[i];
            let a2 = self.pts[(i + 1) % n1];
            for j in 0..n2 {
                let b1 = other.pts[j];
                let b2 = other.pts[(j + 1) % n2];
                if let Some(hit) = segment_intersection(a1, a2, b1, b2) {
                    return (0.0, hit, hit);
                }
                let (d, p1, p2) = segment_to_segment_nearest(a1, a2, b1, b2);
                if d < best_d {
                    best_d = d;
                    best_p1 = p1;
                    best_p2 = p2;
                }
            }
        }
        (best_d, best_p1, best_p2)
    }

    /// Returns `true` if the two polygons intersect or lie within `tol` of each other.
    pub fn intersects_within(&self, other: &Polygon2D, tol: f64) -> bool {
        if !self.aabb.intersects(&other.aabb, tol) {
            return false;
        }
        self.distance_to(other) <= tol
    }
}

fn compute_aabb(pts: &[[f64; 2]]) -> Aabb2D {
    if pts.is_empty() {
        return Aabb2D {
            min_x: 0.0,
            min_y: 0.0,
            max_x: 0.0,
            max_y: 0.0,
        };
    }
    let mut min_x = f64::INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    for p in pts {
        if p[0] < min_x {
            min_x = p[0];
        }
        if p[1] < min_y {
            min_y = p[1];
        }
        if p[0] > max_x {
            max_x = p[0];
        }
        if p[1] > max_y {
            max_y = p[1];
        }
    }
    Aabb2D {
        min_x,
        min_y,
        max_x,
        max_y,
    }
}

#[inline]
pub fn closest_point_on_segment(p: [f64; 2], a: [f64; 2], b: [f64; 2]) -> [f64; 2] {
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let len2 = dx * dx + dy * dy;
    if len2 <= 1e-18 {
        return a;
    }
    let t = (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2).clamp(0.0, 1.0);
    [a[0] + t * dx, a[1] + t * dy]
}

#[inline]
pub fn point_to_segment_distance(p: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 {
    let q = closest_point_on_segment(p, a, b);
    (p[0] - q[0]).hypot(p[1] - q[1])
}

#[inline]
fn cross2(ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    ax * by - ay * bx
}

pub fn segment_intersection(
    a1: [f64; 2],
    a2: [f64; 2],
    b1: [f64; 2],
    b2: [f64; 2],
) -> Option<[f64; 2]> {
    let rx = a2[0] - a1[0];
    let ry = a2[1] - a1[1];
    let sx = b2[0] - b1[0];
    let sy = b2[1] - b1[1];
    let denom = cross2(rx, ry, sx, sy);
    if denom.abs() < 1e-12 {
        return None;
    }
    let qpx = b1[0] - a1[0];
    let qpy = b1[1] - a1[1];
    let t = cross2(qpx, qpy, sx, sy) / denom;
    let u = cross2(qpx, qpy, rx, ry) / denom;
    if (-1e-9..=1.0 + 1e-9).contains(&t) && (-1e-9..=1.0 + 1e-9).contains(&u) {
        Some([a1[0] + t * rx, a1[1] + t * ry])
    } else {
        None
    }
}

pub fn segment_to_segment_nearest(
    a1: [f64; 2],
    a2: [f64; 2],
    b1: [f64; 2],
    b2: [f64; 2],
) -> (f64, [f64; 2], [f64; 2]) {
    if let Some(hit) = segment_intersection(a1, a2, b1, b2) {
        return (0.0, hit, hit);
    }
    let c1 = closest_point_on_segment(a1, b1, b2);
    let c2 = closest_point_on_segment(a2, b1, b2);
    let c3 = closest_point_on_segment(b1, a1, a2);
    let c4 = closest_point_on_segment(b2, a1, a2);

    let candidates = [
        ((a1[0] - c1[0]).hypot(a1[1] - c1[1]), a1, c1),
        ((a2[0] - c2[0]).hypot(a2[1] - c2[1]), a2, c2),
        ((c3[0] - b1[0]).hypot(c3[1] - b1[1]), c3, b1),
        ((c4[0] - b2[0]).hypot(c4[1] - b2[1]), c4, b2),
    ];

    candidates
        .into_iter()
        .min_by(|x, y| x.0.partial_cmp(&y.0).unwrap_or(std::cmp::Ordering::Equal))
        .unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_obb_overlap_and_distance() {
        let a = Polygon2D::from_obb(0.0, 0.0, 2.0, 2.0, 0.0);
        let b = Polygon2D::from_obb(1.5, 0.0, 2.0, 2.0, 0.0);
        assert!(a.intersects_within(&b, 1e-6));
        assert!((a.distance_to(&b) - 0.0).abs() < 1e-9);

        let c = Polygon2D::from_obb(5.0, 0.0, 2.0, 2.0, 0.0);
        assert!(!a.intersects_within(&c, 0.005));
        assert!((a.distance_to(&c) - 3.0).abs() < 1e-6);
    }

    #[test]
    fn test_rotated_obb_contains_point() {
        let a = Polygon2D::from_obb(0.0, 0.0, 4.0, 1.0, std::f64::consts::FRAC_PI_4);
        assert!(a.contains_point([0.0, 0.0], 1e-9));
        assert!(a.contains_point([1.0, 1.0], 1e-9));
        assert!(!a.contains_point([2.0, 0.0], 1e-9));
    }

    #[test]
    fn test_polygon_segment_strip() {
        let w = Polygon2D::from_segment([0.0, 0.0], [5.0, 0.0], 0.2);
        assert!((w.area() - 1.0).abs() < 1e-6);
        assert!(w.contains_point([2.5, 0.0], 1e-9));
        assert!(w.contains_point([2.5, 0.09], 1e-9));
        assert!(!w.contains_point([2.5, 0.2], 1e-9));
    }
}
