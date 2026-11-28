//! Recognize a single convex polygonal prism from the exact imported OCC topology.
//! Vertex positions alone cannot rule out fillets, bulging faces, holes or cavities.
use crate::gmsh::Gmsh;
use std::collections::{BTreeMap, BTreeSet};

type Point = [f64; 3];
type R<T> = Result<T, String>;
const MAX_SIDES: usize = 32;
const OUTSIDE: &str = "CAO importée hors du domaine direct : une extrusion d'un polygone strictement convexe, à faces planes et arêtes droites, sans trou, est requise";

fn sub(a: Point, b: Point) -> Point {
    std::array::from_fn(|k| a[k] - b[k])
}
fn dot(a: Point, b: Point) -> f64 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}
fn norm(p: Point) -> f64 {
    dot(p, p).sqrt()
}
fn cross(a: Point, b: Point) -> Point {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
fn unit(p: Point) -> Point {
    let len = norm(p);
    p.map(|x| x / len)
}

pub struct Extrusion {
    pub section: Vec<[f64; 2]>,
    pub origin: Point,
    pub x_axis: Point,
    pub y_axis: Point,
    pub sweep: Point,
    pub caps: [i32; 2],
    pub volume: f64,
}
impl Extrusion {
    pub fn length(&self) -> f64 {
        norm(self.sweep)
    }
    pub fn point(&self, x: f64, y: f64, w: f64) -> Point {
        std::array::from_fn(|k| {
            self.origin[k] + self.x_axis[k] * x + self.y_axis[k] * y + self.sweep[k] * w
        })
    }
}

/// The cap must consist of exactly one loop. Follow adjacency, independent of
/// STEP edge order and orientation. Reject disconnected cycles (e.g. a hole).
fn face_loop(edges: &[i32], ends: &BTreeMap<i32, [i32; 2]>) -> Option<Vec<i32>> {
    let mut adjacent = BTreeMap::<i32, Vec<i32>>::new();
    for edge in edges {
        let &[a, b] = ends.get(edge)?;
        adjacent.entry(a).or_default().push(b);
        adjacent.entry(b).or_default().push(a);
    }
    if adjacent.len() != edges.len() || adjacent.values().any(|n| n.len() != 2 || n[0] == n[1]) {
        return None;
    }
    let start = *adjacent.keys().next()?;
    let mut ring = vec![start];
    let mut next = adjacent[&start][0];
    while next != start {
        if ring.contains(&next) {
            return None;
        }
        let previous = *ring.last()?;
        ring.push(next);
        let choices = &adjacent[&next];
        next = if choices[0] == previous {
            choices[1]
        } else {
            choices[0]
        };
    }
    (ring.len() == adjacent.len()).then_some(ring)
}

fn match_caps(
    caps: [i32; 2],
    base: &[i32],
    top: &[i32],
    neighbours: &BTreeMap<i32, Vec<i32>>,
    vertices: &BTreeMap<i32, Point>,
    eps: f64,
    volume: f64,
) -> Option<Extrusion> {
    let mut polygon = base.to_vec();
    // Stable logical origin for grading even if a STEP writer renumbers vertices.
    let start = (0..polygon.len()).min_by(|a, b| {
        vertices[&polygon[*a]]
            .partial_cmp(&vertices[&polygon[*b]])
            .unwrap()
    })?;
    polygon.rotate_left(start);
    let mut offsets = Vec::new();
    let mut matched = BTreeSet::new();
    for vertex in &polygon {
        let other = neighbours[vertex]
            .iter()
            .find(|other| top.contains(other))?;
        if !matched.insert(*other) {
            return None;
        }
        offsets.push(sub(vertices[other], vertices[vertex]));
    }
    let sweep = offsets[0];
    let dominant = (0..3).max_by(|&a, &b| sweep[a].abs().total_cmp(&sweep[b].abs()))?;
    if sweep[dominant] <= eps || offsets.iter().any(|p| norm(sub(*p, sweep)) > eps) {
        return None;
    }
    let origin = vertices[&polygon[0]];
    let first = sub(vertices[&polygon[1]], origin);
    let last = sub(vertices[polygon.last()?], origin);
    let normal = cross(first, last);
    if norm(normal) <= eps * norm(first).max(norm(last)) {
        return None;
    }
    let mut normal = unit(normal);
    if dot(normal, sweep).abs() <= eps {
        return None;
    }
    if dot(normal, sweep) < 0. {
        polygon[1..].reverse();
        normal = normal.map(|x| -x);
    }
    let x_axis = unit(sub(vertices[&polygon[1]], origin));
    let y_axis = cross(normal, x_axis);
    let mut section = Vec::new();
    for id in polygon {
        let delta = sub(vertices[&id], origin);
        if dot(normal, delta).abs() > eps {
            return None;
        }
        section.push([dot(delta, x_axis), dot(delta, y_axis)]);
    }
    let n = section.len();
    let mut twice_area = 0.;
    for i in 0..n {
        let a = section[i];
        let b = section[(i + 1) % n];
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        // Every other vertex must lie strictly to the left of this edge.
        for (j, p) in section.iter().enumerate() {
            if j != i
                && j != (i + 1) % n
                && dx * (p[1] - a[1]) - dy * (p[0] - a[0]) <= eps * dx.hypot(dy)
            {
                return None;
            }
        }
        twice_area += a[0] * b[1] - a[1] * b[0];
    }
    let reconstructed_volume = twice_area * 0.5 * dot(normal, sweep);
    if (reconstructed_volume - volume).abs() > volume * 1e-7 {
        return None;
    }
    Some(Extrusion {
        section,
        origin,
        x_axis,
        y_axis,
        sweep,
        caps,
        volume,
    })
}

pub fn recognize(api: &Gmsh, extent: f64) -> R<Extrusion> {
    let solids = api.entities(3)?;
    if solids.len() != 1 {
        return Err(format!("{OUTSIDE} (un seul solide requis)"));
    }
    let faces = api.entities(2)?;
    if !(5..=MAX_SIDES + 2).contains(&faces.len()) {
        return Err(format!("{OUTSIDE} (nombre de faces)"));
    }
    let boundary = api
        .boundary(&solids, false, false, false)?
        .into_iter()
        .collect::<BTreeSet<_>>();
    if boundary != faces.iter().copied().collect() {
        return Err(format!("{OUTSIDE} (face extérieure au solide)"));
    }
    let sides = faces.len() - 2;
    let edges = api.entities(1)?;
    let points = api.entities(0)?;
    if edges.len() != 3 * sides || points.len() != 2 * sides {
        return Err(format!("{OUTSIDE} (topologie incompatible)"));
    }
    let mut vertices = BTreeMap::new();
    for (_, point) in points {
        let bounds = api.bbox(0, point)?;
        let p: Point = std::array::from_fn(|k| (bounds[k] + bounds[k + 3]) * 0.5);
        if p.iter().any(|x| !x.is_finite()) {
            return Err(OUTSIDE.into());
        }
        vertices.insert(point, p);
    }
    let mut neighbours = BTreeMap::<i32, Vec<i32>>::new();
    let mut ends = BTreeMap::new();
    for (_, edge) in edges {
        if api.entity_type(1, edge)? != "Line" {
            return Err(format!("{OUTSIDE} (arête {edge} courbe)"));
        }
        let endpoints = api.boundary(&[(1, edge)], false, false, false)?;
        if endpoints.len() != 2 {
            return Err(OUTSIDE.into());
        }
        let [a, b] = [endpoints[0].1, endpoints[1].1];
        if a == b || !vertices.contains_key(&a) || !vertices.contains_key(&b) {
            return Err(OUTSIDE.into());
        }
        neighbours.entry(a).or_default().push(b);
        neighbours.entry(b).or_default().push(a);
        ends.insert(edge, [a, b]);
    }
    if neighbours.len() != vertices.len() || neighbours.values().any(|n| n.len() != 3) {
        return Err(OUTSIDE.into());
    }
    let mut rings = BTreeMap::new();
    let mut uses = BTreeMap::<i32, usize>::new();
    for (_, face) in faces {
        if api.entity_type(2, face)? != "Plane" {
            return Err(format!("{OUTSIDE} (face {face} non plane)"));
        }
        let edges: Vec<i32> = api
            .boundary(&[(2, face)], false, false, false)?
            .iter()
            .map(|e| e.1)
            .collect();
        for edge in &edges {
            *uses.entry(*edge).or_default() += 1;
        }
        let ring = face_loop(&edges, &ends).ok_or(OUTSIDE)?;
        rings.insert(face, ring);
    }
    if uses.len() != ends.len() || uses.values().any(|n| *n != 2) {
        return Err(OUTSIDE.into());
    }
    let volume = api.occ_mass(3, solids[0].1)?;
    if !volume.is_finite() || volume <= 0. {
        return Err(OUTSIDE.into());
    }
    let eps = (extent * 1e-9).max(1e-12);
    let mut candidates = Vec::new();
    for (&a, base) in &rings {
        if base.len() != sides {
            continue;
        }
        for (&b, top) in &rings {
            if top.len() != sides || top.iter().any(|id| base.contains(id)) {
                continue;
            }
            if rings.iter().any(|(&tag, r)| {
                tag != a
                    && tag != b
                    && (r.len() != 4 || r.iter().filter(|id| base.contains(id)).count() != 2)
            }) {
                continue;
            }
            if let Some(prism) = match_caps([a, b], base, top, &neighbours, &vertices, eps, volume)
            {
                candidates.push(prism);
            }
        }
    }
    // A parallelepiped admits three sweep directions; prefer the most vertical.
    candidates
        .into_iter()
        .max_by(|a, b| {
            let x = unit(a.sweep);
            let y = unit(b.sweep);
            x[2].abs()
                .total_cmp(&y[2].abs())
                .then_with(|| x[1].abs().total_cmp(&y[1].abs()))
        })
        .ok_or_else(|| format!("{OUTSIDE} (absence de sections convexes exactement translatées)"))
}
