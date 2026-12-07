//! Solver-neutral adaptation planning. No solver, process or physical state is
//! inferred here: the caller supplies measured indicators for one exact mesh.
use serde_json::{json, Value};

type R<T> = Result<T, String>;

fn finite(v: &Value, name: &str, default: Option<f64>, positive: bool) -> R<f64> {
    let n = match v.get(name) {
        Some(x) => x
            .as_f64()
            .ok_or_else(|| format!("{name} doit être numérique"))?,
        None => default.ok_or_else(|| format!("{name} absent"))?,
    };
    if !n.is_finite() || (positive && n <= 0.) || (!positive && n < 0.) {
        return Err(format!("{name} est hors limites"));
    }
    Ok(n)
}

fn unit(name: &str) -> R<f64> {
    match name {
        "m" => Ok(1.),
        "cm" => Ok(0.01),
        "mm" => Ok(0.001),
        "in" => Ok(0.0254),
        _ => Err("Unité attendue : m, cm, mm ou in".into()),
    }
}

fn identity(value: &Value, name: &str) -> R<String> {
    let s = value[name]
        .as_str()
        .filter(|s| s.len() == 64 && s.bytes().all(|c| c.is_ascii_hexdigit()))
        .ok_or_else(|| format!("{name} doit être une empreinte SHA-256 de maillage"))?;
    Ok(s.to_ascii_lowercase())
}

/// Insert complete coordinate planes, never hanging nodes. This intentionally
/// propagates a local request across the tensor grid; it is not a multiblock
/// local patch algorithm. The old coordinates are retained exactly.
#[derive(Clone)]
struct TensorGrid {
    closed: bool,
    dimension: usize,
    lengths: [f64; 3],
    origin: [f64; 3],
    axes: [Vec<f64>; 3],
}
fn tensor_grid(project: &Value) -> R<Option<TensorGrid>> {
    let g = &project["geometry"];
    let kind = g["kind"].as_str().unwrap_or("");
    if !["plate", "box"].contains(&kind)
        || g["holes"].as_array().is_some_and(|a| !a.is_empty())
        || g["corner_radius"].as_f64().unwrap_or(0.) != 0.
        || g["chamfer"].as_f64().unwrap_or(0.) != 0.
        || g["transform"]["rotation_degrees"].as_f64().unwrap_or(0.) != 0.
    {
        return Ok(None);
    }
    let closed = kind == "box" && project["mode"] == "surface";
    let dimension = if project["mode"] == "volume" || closed {
        3
    } else {
        2
    };
    let scale = finite(&g["transform"], "scale", Some(1.), true)?;
    let lengths = [
        finite(g, "width", Some(10.), true)? * scale,
        finite(g, "height", Some(6.), true)? * scale,
        finite(
            g,
            if kind == "box" { "depth" } else { "thickness" },
            Some(if kind == "box" { 4. } else { 2. }),
            true,
        )? * scale,
    ];
    if lengths.iter().any(|v| !v.is_finite()) {
        return Err("Dimensions hors plage".into());
    }
    let mut origin = [0.; 3];
    if let Some(v) = g["transform"].get("translation") {
        let a = v
            .as_array()
            .filter(|a| a.len() == 3)
            .ok_or("Translation invalide")?;
        for i in 0..3 {
            origin[i] = a[i]
                .as_f64()
                .filter(|v| v.is_finite())
                .ok_or("Translation invalide")?;
        }
    }
    if (0..3).any(|i| {
        !lengths[i].is_finite()
            || lengths[i] <= 0.
            || !(origin[i] + lengths[i]).is_finite()
            || (i < dimension && origin[i] + lengths[i] <= origin[i])
    }) {
        return Err("Étendue du bloc hors précision flottante".into());
    }
    let grid = &project["mesh"]["structured"];
    let current = project["mesh"]["size"].as_f64().unwrap();
    let mut axes: [Vec<f64>; 3] = std::array::from_fn(|_| Vec::new());
    if let Some(v) = grid.get("knots") {
        let a = v
            .as_array()
            .filter(|a| a.len() == 3)
            .ok_or("structured.knots attend trois axes")?;
        for i in 0..3 {
            axes[i] = a[i]
                .as_array()
                .ok_or("Axe knots invalide")?
                .iter()
                .map(|v| {
                    v.as_f64()
                        .filter(|x| x.is_finite())
                        .ok_or_else(|| "Coordonnée knots invalide".into())
                })
                .collect::<R<_>>()?;
            if !(2..=2001).contains(&axes[i].len())
                || axes[i][0] != 0.
                || *axes[i].last().unwrap() != 1.
                || axes[i].windows(2).any(|w| w[0] >= w[1])
            {
                return Err("Axe knots non croissant de 0 à 1".into());
            }
            if let Some(d) = grid.get("divisions") {
                if d[i].as_u64() != Some((axes[i].len() - 1) as u64) {
                    return Err("Divisions et knots incompatibles".into());
                }
            }
        }
    } else {
        for i in 0..3 {
            let n = if grid["divisions"].is_null() {
                if i < dimension {
                    (lengths[i] / current).ceil().max(1.) as usize
                } else {
                    1
                }
            } else {
                grid["divisions"][i]
                    .as_u64()
                    .ok_or("Division structurée invalide")? as usize
            };
            if !(1..=2000).contains(&n) {
                return Err("Division structurée hors limites".into());
            }
            let ratio = grid["grading"][i].as_f64().unwrap_or(1.);
            if !ratio.is_finite() || ratio <= 0. {
                return Err("Progression structurée invalide".into());
            }
            axes[i] = crate::direct_cells::coordinates(n, ratio)?;
        }
    }
    if dimension == 2 && axes[2].len() != 2 {
        return Err("Une surface ouverte demande nz=1".into());
    }
    Ok(Some(TensorGrid {
        closed,
        dimension,
        lengths,
        origin,
        axes,
    }))
}
fn grid_distance(grid: &TensorGrid, point: &[f64], face: Option<(usize, f64)>) -> f64 {
    let mut result: f64 = 0.;
    for i in 0..3 {
        let upper = grid.origin[i]
            + if i < grid.dimension {
                grid.lengths[i]
            } else {
                0.
            };
        let delta = if let Some((normal, position)) = face.filter(|(normal, _)| *normal == i) {
            let _ = normal;
            (point[i] - position).abs()
        } else {
            (grid.origin[i] - point[i]).max(0.).max(point[i] - upper)
        };
        result = result.hypot(delta);
    }
    result
}
fn grid_intersects(grid: &TensorGrid, point: &[f64], radius: f64) -> bool {
    if grid.closed {
        (0..3).any(|i| {
            [grid.origin[i], grid.origin[i] + grid.lengths[i]]
                .into_iter()
                .any(|p| grid_distance(grid, point, Some((i, p))) <= radius)
        })
    } else {
        grid_distance(grid, point, None) <= radius
    }
}
fn grid_axis_intersects(grid: &TensorGrid, point: &[f64], radius: f64, axis: usize) -> bool {
    if !grid.closed {
        return grid_intersects(grid, point, radius);
    }
    // Refining the normal direction does not improve a boundary face.
    (0..3).filter(|normal| *normal != axis).any(|normal| {
        [
            grid.origin[normal],
            grid.origin[normal] + grid.lengths[normal],
        ]
        .into_iter()
        .any(|p| grid_distance(grid, point, Some((normal, p))) <= radius)
    })
}
fn tensor_support_size(grid: &TensorGrid, point: &[f64], radius: f64) -> f64 {
    if !grid_intersects(grid, point, radius) {
        return 0.;
    }
    let mut support: f64 = 0.;
    for i in 0..grid.dimension {
        if !grid_axis_intersects(grid, point, radius, i) {
            continue;
        }
        for w in grid.axes[i].windows(2) {
            let lo = grid.origin[i] + grid.lengths[i] * w[0];
            let hi = grid.origin[i] + grid.lengths[i] * w[1];
            if hi > point[i] - radius && lo < point[i] + radius {
                support = support.max(hi - lo);
            }
        }
    }
    support
}
fn tensor_refinement(
    project: &Value,
    regions: &[Value],
    minimum: f64,
    grid: &TensorGrid,
) -> R<Value> {
    let TensorGrid {
        closed,
        dimension,
        lengths,
        origin,
        mut axes,
    } = grid.clone();
    let previous: Vec<_> = axes.iter().map(|a| a.len() - 1).collect();
    let mut intersecting = Vec::new();
    for r in regions {
        let radius = r["radius"].as_f64().unwrap();
        let point: Vec<_> = (0..3).map(|i| r["center"][i].as_f64().unwrap()).collect();
        if grid_intersects(grid, &point, radius) {
            intersecting.push(r);
        }
    }
    for i in 0..dimension {
        let old = &axes[i];
        let mut next = Vec::with_capacity(old.len());
        next.push(0.);
        for w in old.windows(2) {
            let lo = origin[i] + lengths[i] * w[0];
            let hi = origin[i] + lengths[i] * w[1];
            let width = hi - lo;
            let target = intersecting
                .iter()
                .filter(|r| {
                    let c = r["center"][i].as_f64().unwrap();
                    let radius = r["radius"].as_f64().unwrap();
                    let point: Vec<_> = (0..3)
                        .map(|axis| r["center"][axis].as_f64().unwrap())
                        .collect();
                    hi > c - radius
                        && lo < c + radius
                        && grid_axis_intersects(grid, &point, radius, i)
                })
                .filter_map(|r| r["size"].as_f64())
                .fold(f64::INFINITY, f64::min);
            let wanted = if target.is_finite() {
                (width / target * (1. - 1e-12)).ceil().max(1.) as usize
            } else {
                1
            };
            let pieces = wanted.min((width / minimum + 1e-10).floor().max(1.) as usize);
            if pieces > 2000 || next.len().checked_add(pieces).is_none_or(|n| n > 2001) {
                return Err("Le raffinement dépasserait 2000 divisions par axe".into());
            }
            for part in 1..pieces {
                next.push(w[0] + (w[1] - w[0]) * part as f64 / pieces as f64);
            }
            next.push(w[1]);
        }
        axes[i] = next;
    }
    let divisions: Vec<_> = axes.iter().map(|a| a.len() - 1).collect();
    let [nx, ny, nz] = [
        divisions[0] as u64,
        divisions[1] as u64,
        divisions[2] as u64,
    ];
    let base = if closed {
        2 * (nx * ny + nx * nz + ny * nz)
    } else {
        nx * ny * if dimension == 3 { nz } else { 1 }
    };
    let count = base
        * match project["mesh"]["element_shape"].as_str().unwrap_or("") {
            "pyramid" | "tetrahedron" => 6,
            "prism" | "triangle" => 2,
            _ => 1,
        };
    if count > project["mesh"]["max_elements"].as_u64().unwrap_or(200000) {
        return Err("Le raffinement structuré dépasserait le budget d'éléments".into());
    }
    Ok(
        json!({"knots":axes,"divisions":divisions,"grading":[1.,1.,1.],
        "previous_divisions":previous,"top_elements":count,"changed":previous!=divisions,
        "intersecting_regions":intersecting.len(),"propagation":"complete parameter planes; cells outside the indicator support may also be refined"}),
    )
}

pub fn plan(request: &Value) -> R<Value> {
    let original = request
        .get("project")
        .filter(|v| v.is_object())
        .ok_or("Projet absent")?;
    let feedback = &request["indicators"];
    if feedback["schema"] != "atelier.solver.indicators.v1" {
        return Err("Schéma d'indicateurs incompatible".into());
    }
    let source_id = identity(request, "source_mesh_id")?;
    if identity(feedback, "mesh_id")? != source_id {
        return Err("Les indicateurs ne correspondent pas au maillage courant".into());
    }
    for key in ["solver", "physics"] {
        if feedback[key]
            .as_str()
            .is_none_or(|s| s.trim().is_empty() || s.len() > 160)
        {
            return Err(format!(
                "Métadonnée d'indicateurs {key} absente ou invalide"
            ));
        }
    }
    let declared_converged = feedback["converged"]
        .as_bool()
        .ok_or("converged doit être un booléen explicite")?;
    let input_units = original["units"]["input"].as_str().unwrap_or("mm");
    let indicator_units = feedback["units"]
        .as_str()
        .ok_or("Unité des indicateurs absente")?;
    let ratio = unit(indicator_units)? / unit(input_units)?;
    let options = &request["adaptation"];
    if !options.is_null() && !options.is_object() {
        return Err("adaptation doit être un objet".into());
    }
    let tolerance = finite(options, "tolerance", Some(0.05), false)?;
    let reduction = finite(options, "refinement_factor", Some(0.7), true)?;
    if !(0.1..=0.95).contains(&reduction) {
        return Err("refinement_factor doit être compris entre 0.1 et 0.95".into());
    }
    let maximum = options
        .get("max_regions")
        .map(|x| x.as_u64().ok_or("max_regions doit être entier"))
        .transpose()?
        .unwrap_or(256);
    if !(1..=256).contains(&maximum) {
        return Err("max_regions doit être compris entre 1 et 256".into());
    }
    let rows = feedback["regions"]
        .as_array()
        .ok_or("Liste regions absente")?;
    if rows.len() > maximum as usize {
        return Err("Trop de régions d'indicateurs".into());
    }
    let mesh = &original["mesh"];
    let current = finite(mesh, "size", None, true)?;
    let minimum = finite(mesh, "min_size", Some(current.min(0.1)), true)?;
    if minimum > current {
        return Err("min_size dépasse size".into());
    }
    let shape = crate::backend::requested_shape(original)?;
    let structured = crate::backend::requests_direct_cells(original)?;
    let tensor_grid = if structured {
        tensor_grid(original)?
    } else {
        None
    };
    let mut active = Vec::new();
    let mut above_tolerance = 0usize;
    let mut minimum_reached = 0usize;
    for row in rows {
        if !row.is_object() {
            return Err("Chaque région doit être un objet".into());
        }
        let center = row["center"]
            .as_array()
            .filter(|a| a.len() == 3)
            .ok_or("center doit contenir trois coordonnées")?;
        let mut point = Vec::with_capacity(3);
        for c in center {
            let x = c
                .as_f64()
                .filter(|x| x.is_finite())
                .ok_or("Coordonnée d'indicateur invalide")?
                * ratio;
            if !x.is_finite() {
                return Err("Conversion de coordonnées hors plage".into());
            }
            point.push(x);
        }
        let radius = finite(row, "radius", None, true)? * ratio;
        let error = finite(row, "error", None, false)?;
        let support_size = if let Some(grid) = &tensor_grid {
            tensor_support_size(grid, &point, radius).max(minimum)
        } else if structured {
            current
        } else {
            original["refinement_regions"]
                .as_array()
                .into_iter()
                .flatten()
                .filter(|r| r["center"] == json!(point) && r["radius"].as_f64() == Some(radius))
                .filter_map(|r| r["size"].as_f64())
                .fold(current, f64::min)
        };
        let raw_target = match row.get("target_size") {
            Some(_) => finite(row, "target_size", None, true)? * ratio,
            None => support_size * reduction,
        };
        if !radius.is_finite() || !raw_target.is_finite() {
            return Err("Conversion d'indicateur hors plage".into());
        }
        if error > tolerance {
            above_tolerance += 1;
            let target = raw_target.max(minimum);
            if target < support_size * (1. - 1e-12) {
                active.push(json!({"center":point,"radius":radius,"size":target}));
            } else {
                minimum_reached += 1;
            }
        }
    }
    if declared_converged && above_tolerance > 0 {
        return Err(
            "Le solveur déclare la convergence avec des régions au-dessus de la tolérance".into(),
        );
    }
    let mut selected = original.clone();
    let requires_remesh = !declared_converged && !active.is_empty();
    let mut strategy = "no_change";
    let mut tensor_diagnostics = Value::Null;
    if requires_remesh {
        if structured {
            if let Some(base_grid) = &tensor_grid {
                let grid = tensor_refinement(original, &active, minimum, base_grid)?;
                if grid["changed"] == true {
                    strategy = "targeted_tensor_plane_refinement";
                    for key in ["knots", "divisions", "grading"] {
                        selected["mesh"]["structured"][key] = grid[key].clone();
                    }
                    selected["mesh"]["size"] = json!(active
                        .iter()
                        .filter_map(|r| r["size"].as_f64())
                        .fold(current, f64::min));
                }
                tensor_diagnostics = grid;
            } else {
                if mesh["structured"].get("knots").is_some() {
                    return Err("L'adaptation automatique des knots exige actuellement un rectangle ou une boîte sans rotation ni trou ; fournir les nouvelles coordonnées explicitement pour cette géométrie".into());
                }
                strategy = "global_structured_refinement";
                let target = active
                    .iter()
                    .filter_map(|r| r["size"].as_f64())
                    .fold(current, f64::min);
                selected["mesh"]["size"] = json!(target);
                if let Some(values) = mesh["structured"].get("divisions") {
                    let divisions = values
                        .as_array()
                        .filter(|a| a.len() == 3)
                        .ok_or("structured.divisions doit contenir trois entiers")?;
                    let closed_surface =
                        original["mode"] == "surface" && original["geometry"]["kind"] == "box";
                    let dimension = if original["mode"] == "volume" || closed_surface {
                        3
                    } else {
                        2
                    };
                    let mut next = Vec::new();
                    let mut product = 1u64;
                    for (axis, value) in divisions.iter().enumerate() {
                        let n = value
                            .as_u64()
                            .filter(|n| (1..=2000).contains(n))
                            .ok_or("Division structurée hors limites")?;
                        let refined = if axis < dimension {
                            ((n as f64 * current / target).ceil() as u64).max(n + 1)
                        } else {
                            n
                        };
                        if refined > 2000 {
                            return Err("Le raffinement dépasserait 2000 divisions par axe".into());
                        }
                        if axis < dimension {
                            product = product
                                .checked_mul(refined)
                                .ok_or("Budget de divisions dépassé")?;
                        }
                        next.push(refined);
                    }
                    let base = if closed_surface {
                        next[0]
                            .checked_mul(next[1])
                            .and_then(|xy| {
                                next[0].checked_mul(next[2]).and_then(|xz| {
                                    next[1]
                                        .checked_mul(next[2])
                                        .and_then(|yz| xy.checked_add(xz)?.checked_add(yz))
                                })
                            })
                            .and_then(|sum| sum.checked_mul(2))
                            .ok_or("Budget de faces dépassé")?
                    } else {
                        let patches = if original["geometry"]["holes"]
                            .as_array()
                            .is_some_and(|h| h.len() == 1)
                        {
                            4
                        } else {
                            1
                        };
                        product
                            .checked_mul(patches)
                            .ok_or("Budget de blocs dépassé")?
                    };
                    let count = base
                        .checked_mul(match shape {
                            "pyramid" | "tetrahedron" => 6,
                            "prism" | "triangle" => 2,
                            _ => 1,
                        })
                        .ok_or("Budget d'éléments dépassé")?;
                    let limit = mesh["max_elements"].as_u64().unwrap_or(200000);
                    if count > limit {
                        return Err(
                            "Le raffinement structuré dépasserait le budget d'éléments".into()
                        );
                    }
                    selected["mesh"]["structured"]["divisions"] = json!(next);
                }
            }
        } else {
            strategy = "local_isotropic_refinement";
            let mut merged = original["refinement_regions"]
                .as_array()
                .cloned()
                .unwrap_or_default();
            // Replace matching supports rather than appending an identical field
            // on every callback. The smallest requested size wins.
            for region in active.iter().cloned() {
                if let Some(existing) = merged
                    .iter_mut()
                    .find(|r| r["center"] == region["center"] && r["radius"] == region["radius"])
                {
                    if existing["size"].as_f64().unwrap_or(f64::INFINITY)
                        > region["size"].as_f64().unwrap()
                    {
                        *existing = region;
                    }
                } else {
                    merged.push(region);
                }
            }
            if merged.len() > 256 {
                return Err("Le cumul de raffinements dépasse 256 régions".into());
            }
            if selected["refinement_regions"] == json!(merged) {
                strategy = "no_change";
            }
            selected["refinement_regions"] = json!(merged);
        }
    }
    let changed = requires_remesh && selected != *original;
    Ok(
        json!({"schema":"atelier.adaptation.plan.v1","rust_backend":"rust","source_mesh_id":source_id,
        "selected_project":selected,"requires_remesh":changed,"converged":declared_converged,
        "strategy":strategy,"solver":feedback["solver"],"physics":feedback["physics"],
        "diagnostics":{"indicator_regions":rows.len(),"above_tolerance":above_tolerance,"actionable_regions":active.len(),
            "minimum_size_or_no_reduction":minimum_reached,"tolerance":tolerance,"project_units":input_units,
            "state_transfer":"The solver must transfer fields and internal state before continuing its calculation",
            "tensor_refinement":tensor_diagnostics,
            "structured_refinement":"Simple axis-aligned rectangles/boxes use targeted conforming coordinate-plane insertion; refinement propagates across each plane. Other supported grids use global refinement. The mesh is regenerated; arbitrary local multiblock patches are not implemented."}}),
    )
}

pub fn capabilities() -> Value {
    json!({"schema":"atelier.api.capabilities.v1","api_version":"1.0","core_version":env!("CARGO_PKG_VERSION"),
        "operations":["mesh","inspect","remesh","learn","adapt_plan","capabilities","corpus_plan","corpus_status","corpus_preview","corpus_run","corpus_train"],
        "element_orders":[1,2],"default_element_order":2,
        "element_shapes":{
            "automatic":{"generation":"native_direct","dimension":[2,3],"surface_family":"quadrilateral","volume_family":"hexahedron"},
            "triangle":{"generation":"native_unstructured_or_direct_structured","direct_if":"mesh.structured explicitly supplied","dimension":[2]},
            "tetrahedron":{"generation":"native_unstructured_or_direct_structured","direct_if":"mesh.structured explicitly supplied","dimension":[3]},
            "quadrilateral":{"generation":"native_direct","dimension":[2],"geometry_scope":"compatible structured primitive blocks"},
            "hexahedron":{"generation":"native_direct","dimension":[3],"geometry_scope":"compatible structured primitive blocks and supported convex STEP extrusions"},
            "prism":{"generation":"native_direct","dimension":[3],"geometry_scope":"compatible structured primitive blocks"},
            "pyramid":{"generation":"native_direct","dimension":[3],"geometry_scope":"compatible structured primitive blocks"}},
        "recombination":false,"silent_family_fallback":false,
        "direct_structured":{"orders":[1,2],"order_two_nodes_emitted_directly":true,
            "intermediate_linear_mesh":false,"max_divisions_per_axis":2000,
            "layouts":{"serendipity":["QUAD8","HEX20","PRISM15","PYR13"],
                "complete":["QUAD9","HEX27","PRISM18","PYR14"]},
            "geometry_scope":["rectangle","box","convex four-corner polygon","plate with zero or one interior circular hole","extrusion of compatible footprint","convex polygonal STEP extrusion without holes","rectangular STEP plate with one normal through bore"],
            "arbitrary_cad_block_decomposition":false,"nonuniform_grid":"positive progression ratios or explicit normalized axis knots",
            "local_size_fields":false,"periodic_correspondences":false,"strict_local_remesh":false},
        "solver_coupling":{"solver_neutral":true,"indicator_schema":"atelier.solver.indicators.v1",
            "mesh_identity":"sha256(mesh.msh)","state_transfer":"solver_responsibility",
            "structured_adaptation":"targeted coordinate-plane insertion for axis-aligned rectangles/boxes; global refinement for other supported grids; full regeneration",
            "unstructured_adaptation":"local isotropic size fields followed by regeneration"}})
}

#[cfg(test)]
mod tests {
    use super::*;
    fn request() -> Value {
        json!({"source_mesh_id":"a".repeat(64),"project":{"mode":"volume","units":{"input":"mm"},
            "mesh":{"size":1.,"min_size":0.1,"order":2,"element_shape":"hexahedron","structured":{"divisions":[2,3,4]},"max_elements":10000}},
            "indicators":{"schema":"atelier.solver.indicators.v1","solver":"test_adapter","physics":"thermal",
                "mesh_id":"a".repeat(64),"units":"m","converged":false,
                "regions":[{"center":[0.001,0.002,0.003],"radius":0.001,"error":0.2,"target_size":0.0005}]}})
    }
    #[test]
    fn structured_refinement_preserves_family_and_order() {
        let p = plan(&request()).unwrap();
        assert_eq!(p["selected_project"]["mesh"]["element_shape"], "hexahedron");
        assert_eq!(p["selected_project"]["mesh"]["order"], 2);
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([4, 6, 8])
        );
        assert_eq!(p["selected_project"]["mesh"]["size"], 0.5);
        assert_eq!(p["requires_remesh"], true);
    }
    #[test]
    fn targeted_tensor_planes_keep_old_coordinates_and_reduce_cell_growth() {
        let mut r = request();
        r["project"]["geometry"] = json!({"kind":"box","width":10.,"height":10.,"depth":10.});
        r["project"]["mesh"]["structured"] = json!({"divisions":[10,10,10]});
        r["indicators"]["units"] = json!("mm");
        r["indicators"]["regions"] =
            json!([{"center":[0.5,0.5,0.5],"radius":0.2,"error":0.2,"target_size":0.5}]);
        let p = plan(&r).unwrap();
        assert_eq!(p["strategy"], "targeted_tensor_plane_refinement");
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([11, 11, 11])
        );
        assert_eq!(p["diagnostics"]["tensor_refinement"]["top_elements"], 1331);
        for axis in 0..3 {
            let knots = p["selected_project"]["mesh"]["structured"]["knots"][axis]
                .as_array()
                .unwrap();
            for i in 0..=10 {
                assert!(knots.contains(&json!(i as f64 / 10.)));
            }
        }
        // An identical absolute target has no work left; the planner must not
        // add metadata alone and trigger an endless solver callback loop.
        r["project"] = p["selected_project"].clone();
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
    }
    #[test]
    fn targeted_tensor_refinement_handles_units_transform_limits_and_outside_regions() {
        let mut r = request();
        r["project"]["geometry"] = json!({"kind":"box","width":5.,"height":5.,"depth":5.,
            "transform":{"translation":[10.,20.,30.],"scale":2.}});
        r["project"]["mesh"]["structured"] = json!({"divisions":[10,10,10]});
        r["indicators"]["regions"] = json!([{"center":[0.0105,0.0205,0.0305],"radius":0.0002,"error":0.2,"target_size":0.0005}]);
        let p = plan(&r).unwrap();
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([11, 11, 11])
        );
        r["project"]["mesh"]["max_elements"] = json!(1300);
        assert!(plan(&r).is_err());
        r["project"]["mesh"]["max_elements"] = json!(10000);
        r["indicators"]["regions"][0]["center"] = json!([0., 0., 0.]);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
        r["indicators"]["regions"][0]["center"] = json!([0.0105, 0.0205, 0.0305]);
        r["project"]["mesh"]["min_size"] = json!(0.75);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
    }
    #[test]
    fn a_new_coarse_region_can_refine_after_another_region_reaches_minimum() {
        let mut r = request();
        r["project"]["geometry"] = json!({"kind":"box","width":10.,"height":10.,"depth":10.});
        r["project"]["mesh"]["size"] = json!(0.1);
        let axis = json!([0., 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.]);
        r["project"]["mesh"]["structured"] = json!({"knots":[axis,axis,axis]});
        r["indicators"]["units"] = json!("mm");
        r["indicators"]["regions"] =
            json!([{"center":[9.5,9.5,9.5],"radius":0.2,"error":0.2,"target_size":0.1}]);
        let p = plan(&r).unwrap();
        assert_eq!(p["requires_remesh"], true);
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([20, 20, 20])
        );
        r["project"] = p["selected_project"].clone();
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
    }
    #[test]
    fn closed_shell_ignores_indicators_that_only_touch_its_interior_volume() {
        let mut r = request();
        r["project"]["mode"] = json!("surface");
        r["project"]["mesh"]["element_shape"] = json!("quadrilateral");
        r["project"]["mesh"]["structured"] = json!({"divisions":[10,10,10]});
        r["project"]["geometry"] = json!({"kind":"box","width":10.,"height":10.,"depth":10.});
        r["indicators"]["units"] = json!("mm");
        r["indicators"]["regions"] =
            json!([{"center":[5.,5.,5.],"radius":0.2,"error":0.2,"target_size":0.5}]);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
        r["indicators"]["regions"][0]["center"] = json!([0., 0.5, 0.5]);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], true);
    }
    #[test]
    fn tensor_bounds_reject_unrepresentable_extent_before_allocation() {
        let mut r = request();
        r["project"]["geometry"] = json!({"kind":"box","width":1e308,"height":1.,"depth":1.,
            "transform":{"translation":[1e308,0.,0.]}});
        assert!(plan(&r).is_err());
    }
    #[test]
    fn shell_refines_only_directions_tangent_to_the_affected_faces() {
        let mut r = request();
        r["project"]["mode"] = json!("surface");
        r["project"]["geometry"] = json!({"kind":"box","width":10.,"height":10.,"depth":10.});
        r["project"]["mesh"]["element_shape"] = json!("quadrilateral");
        r["project"]["mesh"]["structured"] = json!({"divisions":[1,10,10]});
        r["indicators"]["units"] = json!("mm");
        r["indicators"]["regions"] =
            json!([{"center":[0.,5.5,5.5],"radius":0.2,"error":0.2,"target_size":1.}]);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
        r["indicators"]["regions"][0]["target_size"] = json!(0.5);
        let p = plan(&r).unwrap();
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([1, 11, 11])
        );
    }
    #[test]
    fn mesh_identity_and_contradictory_convergence_are_rejected() {
        let mut r = request();
        r["indicators"]["mesh_id"] = json!("b".repeat(64));
        assert!(plan(&r).is_err());
        let mut r = request();
        r["indicators"]["converged"] = json!(true);
        assert!(plan(&r).is_err());
    }
    #[test]
    fn converged_feedback_keeps_project_unchanged() {
        let mut r = request();
        r["indicators"]["converged"] = json!(true);
        r["indicators"]["regions"] = json!([]);
        let p = plan(&r).unwrap();
        assert_eq!(p["requires_remesh"], false);
        assert_eq!(p["selected_project"], r["project"]);
    }
    #[test]
    fn local_fields_are_converted_to_input_units_and_deduplicated() {
        let mut r = request();
        r["project"]["mesh"]["element_shape"] = json!("tetrahedron");
        r["project"]["mesh"]
            .as_object_mut()
            .unwrap()
            .remove("structured");
        let p = plan(&r).unwrap();
        let region = &p["selected_project"]["refinement_regions"][0];
        assert_eq!(region["center"], json!([1., 2., 3.]));
        assert_eq!(region["radius"], 1.);
        assert_eq!(region["size"], 0.5);
        r["project"] = p["selected_project"].clone();
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
    }
    #[test]
    fn limits_and_minimum_size_prevent_unbounded_refinement() {
        let mut r = request();
        r["project"]["mesh"]["max_elements"] = json!(5);
        assert!(plan(&r).is_err());
        let mut r = request();
        r["project"]["mesh"]["min_size"] = json!(1.);
        assert_eq!(plan(&r).unwrap()["requires_remesh"], false);
        let mut r = request();
        r["indicators"]["regions"][0]["error"] = json!(-1.);
        assert!(plan(&r).is_err());
    }
    #[test]
    fn automatic_local_refinement_uses_the_previous_support_size() {
        let mut r = request();
        r["project"]["mesh"]["element_shape"] = json!("tetrahedron");
        r["project"]["mesh"]
            .as_object_mut()
            .unwrap()
            .remove("structured");
        r["indicators"]["regions"][0]
            .as_object_mut()
            .unwrap()
            .remove("target_size");
        let first = plan(&r).unwrap();
        r["project"] = first["selected_project"].clone();
        let second = plan(&r).unwrap();
        assert_eq!(second["requires_remesh"], true);
        let h = second["selected_project"]["refinement_regions"][0]["size"]
            .as_f64()
            .unwrap();
        assert!((h - 0.49).abs() < 1e-12);
    }
    #[test]
    fn direct_simplex_plans_keep_structured_refinement_and_count_all_cells() {
        for (shape, mode, limit) in [("triangle", "planar", 47), ("tetrahedron", "volume", 1151)] {
            let mut r = request();
            r["project"]["mesh"]["element_shape"] = json!(shape);
            r["project"]["mode"] = json!(mode);
            if mode == "planar" {
                r["project"]["mesh"]["structured"]["divisions"] = json!([2, 3, 1]);
            }
            let p = plan(&r).unwrap();
            assert_eq!(p["strategy"], "global_structured_refinement");
            assert!(p["selected_project"]["refinement_regions"].is_null());
            r["project"]["mesh"]["max_elements"] = json!(limit);
            assert!(plan(&r).is_err());
        }
    }
    #[test]
    fn shell_box_and_four_patch_hole_budgets_are_not_underestimated() {
        let mut r = request();
        r["project"]["mode"] = json!("surface");
        r["project"]["geometry"] = json!({"kind":"box"});
        r["project"]["mesh"]["element_shape"] = json!("quadrilateral");
        let p = plan(&r).unwrap();
        assert_eq!(
            p["selected_project"]["mesh"]["structured"]["divisions"],
            json!([11, 9, 6])
        );
        r["project"]["mesh"]["max_elements"] = json!(207);
        assert!(plan(&r).is_err());
        r = request();
        r["project"]["geometry"] = json!({"kind":"plate","holes":[{"x":1.,"y":1.,"radius":0.1}]});
        r["project"]["mesh"]["max_elements"] = json!(767);
        assert!(plan(&r).is_err());
    }
}
