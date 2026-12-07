//! Recognize a convex polygonal prism or a rectangular plate with one through bore.
//! Vertex positions alone cannot rule out fillets, bulging faces, holes or cavities.
use crate::gmsh::Gmsh;
use std::collections::{BTreeMap, BTreeSet};

type Point = [f64; 3];
type R<T> = Result<T, String>;
const MAX_SIDES: usize = 32;
const OUTSIDE: &str = "CAO importée hors du domaine direct : une extrusion d'un polygone strictement convexe, à faces planes et arêtes droites, ou une plaque rectangulaire à un alésage cylindrique traversant, est requise";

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

pub struct Bore {
    pub center: [f64; 2],
    pub radius: f64,
    pub face: i32,
}

pub struct Extrusion {
    pub bore: Option<Bore>,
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
        bore: None,
        section,
        origin,
        x_axis,
        y_axis,
        sweep,
        caps,
        volume,
    })
}

/// A full OCC cylindrical wall has two circular rims and one seam used twice.
struct CylinderWall {
    face: i32,
    centers: BTreeMap<i32, Point>,
    edges: BTreeSet<i32>,
    points: BTreeSet<i32>,
    radius: f64,
    depth: f64,
}

impl CylinderWall {
    fn read(api: &Gmsh, face: i32, eps: f64) -> R<Self> {
        let mut centers = BTreeMap::new();
        let mut edges = BTreeSet::new();
        let mut points = BTreeSet::new();
        let mut seam = Vec::new();
        let mut radii = Vec::new();
        for (_, edge) in api.boundary(&[(2, face)], false, false, false)? {
            edges.insert(edge);
            let ends = api.boundary(&[(1, edge)], false, false, false)?;
            if ends.len() != 2 {
                return Err(OUTSIDE.into());
            }
            points.extend(ends.iter().map(|p| p.1));
            match api.entity_type(1, edge)?.as_str() {
                "Circle" if ends[0] == ends[1] => {
                    centers.insert(edge, api.occ_center_of_mass(1, edge)?);
                    radii.push(api.occ_mass(1, edge)? / std::f64::consts::TAU);
                }
                "Line" if ends[0] != ends[1] => seam.push(edge),
                _ => return Err(format!("{OUTSIDE} (deux cercles entiers requis)")),
            }
        }
        if centers.len() != 2
            || radii.len() != 2
            || seam.len() != 2
            || seam[0] != seam[1]
            || points.len() != 2
            || radii[0] <= eps
            || (radii[0] - radii[1]).abs() > eps
        {
            return Err(format!("{OUTSIDE} (paroi cylindrique incomplète)"));
        }
        let mut centers_iter = centers.values().copied();
        let depth = norm(sub(
            centers_iter.next().ok_or(OUTSIDE)?,
            centers_iter.next().ok_or(OUTSIDE)?,
        ));
        let area = api.occ_mass(2, face)?;
        let expected = std::f64::consts::TAU * radii[0] * depth;
        if !expected.is_finite()
            || !area.is_finite()
            || depth <= eps
            || (expected - area).abs() > area * 1e-7
        {
            return Err(format!("{OUTSIDE} (aire cylindrique incompatible)"));
        }
        Ok(Self {
            face,
            centers,
            edges,
            points,
            radius: radii[0],
            depth,
        })
    }

    fn fit(&self, prism: &Extrusion, cap_centers: &BTreeMap<i32, Point>, eps: f64) -> Option<Bore> {
        let [a, b, c, d]: [[f64; 2]; 4] = prism.section.as_slice().try_into().ok()?;
        // In the oriented frame of the first edge, reject skew sections and oblique bores.
        if (b[0] - c[0]).abs() > eps
            || d[0].abs() > eps
            || (c[1] - d[1]).abs() > eps
            || dot(prism.sweep, prism.x_axis).abs() > eps
            || dot(prism.sweep, prism.y_axis).abs() > eps
        {
            return None;
        }
        let base = *cap_centers.get(&prism.caps[0])?;
        let top = *cap_centers.get(&prism.caps[1])?;
        let delta = sub(base, prism.origin);
        if norm(sub(sub(top, base), prism.sweep)) > eps
            || dot(delta, cross(prism.x_axis, prism.y_axis)).abs() > eps
        {
            return None;
        }
        let center = [dot(delta, prism.x_axis), dot(delta, prism.y_axis)];
        let r = self.radius + eps;
        if center[0] - r <= a[0]
            || center[1] - r <= a[1]
            || center[0] + r >= b[0]
            || center[1] + r >= d[1]
        {
            return None;
        }
        Some(Bore {
            center,
            radius: self.radius,
            face: self.face,
        })
    }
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
    let eps = (extent * 1e-9).max(1e-12);
    let mut wall = None;
    for &(_, face) in &faces {
        match api.entity_type(2, face)?.as_str() {
            "Plane" => (),
            "Cylinder" if faces.len() == 7 && wall.is_none() => {
                wall = Some(CylinderWall::read(api, face, eps)?);
            }
            _ => return Err(format!("{OUTSIDE} (face {face} incompatible)")),
        }
    }
    let sides = faces.len() - 2 - usize::from(wall.is_some());
    let edges = api.entities(1)?;
    let points = api.entities(0)?;
    let edges: Vec<_> = edges
        .into_iter()
        .filter(|(_, t)| !wall.as_ref().is_some_and(|w| w.edges.contains(t)))
        .collect();
    let points: Vec<_> = points
        .into_iter()
        .filter(|(_, t)| !wall.as_ref().is_some_and(|w| w.points.contains(t)))
        .collect();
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
    let mut cap_centers = BTreeMap::new();
    let mut used_rims = BTreeSet::new();
    for (_, face) in faces {
        if wall.as_ref().is_some_and(|w| w.face == face) {
            continue;
        }
        let edges: Vec<i32> = api
            .boundary(&[(2, face)], false, false, false)?
            .iter()
            .map(|e| e.1)
            .collect();
        let mut outer_edges = Vec::new();
        for edge in edges {
            if let Some(center) = wall.as_ref().and_then(|w| w.centers.get(&edge)) {
                if cap_centers.insert(face, *center).is_some() || !used_rims.insert(edge) {
                    return Err(OUTSIDE.into());
                }
            } else {
                outer_edges.push(edge);
            }
        }
        for edge in &outer_edges {
            *uses.entry(*edge).or_default() += 1;
        }
        let ring = face_loop(&outer_edges, &ends).ok_or(OUTSIDE)?;
        rings.insert(face, ring);
    }
    if uses.len() != ends.len() || uses.values().any(|n| *n != 2) {
        return Err(OUTSIDE.into());
    }
    let volume = api.occ_mass(3, solids[0].1)?;
    if !volume.is_finite() || volume <= 0. {
        return Err(OUTSIDE.into());
    }
    let gross_volume = volume
        + wall
            .as_ref()
            .map_or(0., |w| std::f64::consts::PI * w.radius.powi(2) * w.depth);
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
            if let Some(mut prism) =
                match_caps([a, b], base, top, &neighbours, &vertices, eps, gross_volume)
            {
                if let Some(wall) = &wall {
                    let Some(bore) = wall.fit(&prism, &cap_centers, eps) else {
                        continue;
                    };
                    prism.bore = Some(bore);
                    prism.volume = volume;
                }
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
