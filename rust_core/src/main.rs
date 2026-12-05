#![recursion_limit = "256"]

mod adaptation;
mod advisor;
mod backend;
mod corpus;
mod dataset_model;
mod direct_cells;
mod experience;
mod gmsh;
mod learning;
mod metrics;
mod quality;
mod representation;
mod step_extrusion;

use serde_json::{json, Value};
use std::{
    env, fs,
    io::{self, BufRead, Write},
    path::PathBuf,
    time::Instant,
};

fn save_operation_report(request: &Value, report: Value) -> Result<Value, String> {
    if let Some(path) = request.get("output_dir").and_then(Value::as_str) {
        let directory = PathBuf::from(path);
        fs::create_dir_all(&directory).map_err(|e| e.to_string())?;
        fs::write(
            directory.join("report.json"),
            serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
    }
    Ok(report)
}

fn process_inner(request: &Value) -> Result<Value, String> {
    let operation = request
        .get("operation")
        .and_then(Value::as_str)
        .unwrap_or("mesh");
    if operation == "capabilities" {
        return save_operation_report(request, adaptation::capabilities());
    }
    if operation == "adapt_plan" {
        return save_operation_report(request, adaptation::plan(request)?);
    }
    if operation == "metrics" {
        return save_operation_report(request, metrics::analyze_preview(&request["preview"])?);
    }
    if operation == "advisor_features" {
        return save_operation_report(
            request,
            json!({"features":advisor::extract_features(&request["project"])?}),
        );
    }
    if operation == "advisor_choose" {
        return save_operation_report(
            request,
            advisor::choose(&request["project"], &request["model"])?,
        );
    }
    if operation == "advisor_default_cases" {
        return save_operation_report(request, json!({"cases":learning::default_cases()}));
    }
    if operation.starts_with("corpus_") {
        return save_operation_report(request, corpus::process(request)?);
    }
    if operation == "memory_info" {
        let report = experience::memory_info(request)?;
        let directory = PathBuf::from(
            request["output_dir"]
                .as_str()
                .ok_or("Dossier de résultat absent")?,
        );
        fs::create_dir_all(&directory).map_err(|e| e.to_string())?;
        fs::write(
            directory.join("report.json"),
            serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        return Ok(report);
    }
    if operation == "train" {
        let mut report = learning::train(request)?;
        report["native_kernel"] = json!({"language":"rust","version":env!("CARGO_PKG_VERSION"),"training":"rust SGD and native evaluations"});
        let directory = PathBuf::from(
            request["output_dir"]
                .as_str()
                .ok_or("Dossier d'entraînement absent")?,
        );
        fs::write(
            directory.join("report.json"),
            serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        return Ok(report);
    }
    if operation == "export_unv" {
        let library = request["gmsh_library"]
            .as_str()
            .ok_or("Bibliothèque Gmsh absente")?;
        let source = PathBuf::from(
            request["source_mesh"]
                .as_str()
                .ok_or("Maillage source absent")?,
        );
        let output = PathBuf::from(
            request["output_mesh"]
                .as_str()
                .ok_or("Destination UNV absente")?,
        );
        let api = gmsh::Gmsh::new(library)?;
        api.open(&source)?;
        if api.elements(0, -1)?.iter().any(|b| !b.tags.is_empty()) {
            return Err("L'export UNV de mailles ponctuelles 0D n'est pas pris en charge ; utiliser MED ou régénérer le maillage public sans cellules 0D".into());
        }
        let inventory = |api: &gmsh::Gmsh| -> Result<std::collections::BTreeMap<i32, usize>, String> {
            Ok(api.elements(-1, -1)?.into_iter().filter(|b| !b.tags.is_empty())
                .map(|b| (b.element_type, b.tags.len())).collect())
        };
        let before = inventory(&api)?;
        if let Some(kind) = before.keys().find(|kind| !matches!(kind, 1 | 2 | 3 | 4 | 5 | 6 | 8 | 9 | 11 | 16 | 17 | 18)) {
            return Err(format!("Type Gmsh {kind} non pris en charge en UNV sans perte de forme ou d’ordre. Utiliser MSH."));
        }
        api.set_number("Mesh.SaveGroupsOfNodes", 1.0)?;
        api.set_number("Mesh.SaveGroupsOfElements", 1.0)?;
        api.write(&output)?;
        drop(api);
        let api = gmsh::Gmsh::new(library)?;
        api.open(&output)?;
        let after = inventory(&api)?;
        if before != after {
            return Err(format!("La relecture UNV a changé les types ou effectifs d’éléments : {before:?} → {after:?}"));
        }
        let after: usize = after.values().sum();
        return Ok(
            json!({"readback":true,"groups_readback":false,"reader":"Rust / Gmsh UNV","elements_read":after,"physical_names_read":[],"native_kernel":"rust"}),
        );
    }
    if operation == "rescale" {
        let library = request
            .get("gmsh_library")
            .and_then(Value::as_str)
            .ok_or("Bibliothèque Gmsh absente")?;
        let source = PathBuf::from(
            request
                .get("source_mesh")
                .and_then(Value::as_str)
                .ok_or("Maillage source absent")?,
        );
        let output = PathBuf::from(
            request
                .get("output_mesh")
                .and_then(Value::as_str)
                .ok_or("Maillage de sortie absent")?,
        );
        if source.canonicalize().ok() == output.canonicalize().ok() && output.exists() {
            return Err("La sortie doit être distincte du maillage source".into());
        }
        let factor = request
            .get("factor")
            .and_then(Value::as_f64)
            .ok_or("Facteur d'unité absent")?;
        if !factor.is_finite() || factor <= 0.0 {
            return Err("Facteur d'unité invalide".into());
        }
        let api = gmsh::Gmsh::new(library)?;
        api.open(&source)?;
        let mut periodic = Vec::new();
        for dimension in 1..=2 {
            for (_, tag) in api.entities(dimension)? {
                let (master, slaves, _, mut affine) =
                    api.mesh_get_periodic_nodes(dimension, tag)?;
                if master != tag && !slaves.is_empty() && affine.len() == 16 {
                    for index in [3, 7, 11] {
                        affine[index] *= factor;
                    }
                    periodic.push((dimension, tag, master, affine));
                }
            }
        }
        let (tags, points) = api.nodes()?;
        for point in &points {
            let scaled = [point[0] * factor, point[1] * factor, point[2] * factor];
            if scaled.iter().any(|x| !x.is_finite()) {
                return Err("Coordonnées exportées hors plage".into());
            }
        }
        // Transform all nodes in one native call instead of crossing the C ABI
        // once per node. Validate the complete coordinate range before mutation.
        let affine = [
            factor, 0., 0., 0., 0., factor, 0., 0., 0., 0., factor, 0., 0., 0., 0., 1.,
        ];
        api.mesh_affine_transform(&affine, &[])?;
        for (dimension, slave, master, affine) in periodic {
            api.mesh_set_periodic(dimension, &[slave], &[master], &affine)?;
        }
        if let Some(parent) = output.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        api.set_number("Mesh.MshFileVersion", 4.1)?;
        api.write(&output)?;
        return Ok(
            json!({"operation":"rescale","backend":"rust","nodes":tags.len(),"factor":factor,"file":output}),
        );
    }
    let mut native_request = request.clone();
    let mut advice = None;
    if operation == "mesh" {
        if let Some(path) = request.get("advisor_model").and_then(Value::as_str) {
            let result = fs::read(path)
                .map_err(|e| e.to_string())
                .and_then(|bytes| {
                    if bytes.len() > 2 * 1024 * 1024 {
                        return Err("Guide trop volumineux".into());
                    }
                    serde_json::from_slice::<Value>(&bytes).map_err(|e| e.to_string())
                })
                .and_then(|model| advisor::choose(&native_request["project"], &model));
            let outcome = match result {
                Ok(value) => value,
                Err(error) => {
                    json!({"algorithm":native_request["project"]["mesh"]["algorithm"],"use_model":false,"reason":format!("Guide refusé : {error}")})
                }
            };
            if outcome["use_model"].as_bool() == Some(true) {
                native_request["project"]["mesh"]["algorithm"] = outcome["algorithm"].clone();
            }
            advice = Some(outcome);
        }
    }
    let mut report = if operation == "learn" {
        experience::learn(&native_request)?
    } else {
        backend::run(&native_request)?
    };
    if operation == "learn" {
        report["operation"] = json!("learn");
    }
    if let Some(value) = advice {
        report["advisor"] = value;
    }
    if let Some(output) = request.get("output_dir").and_then(Value::as_str) {
        let directory = PathBuf::from(output);
        report["native_kernel"] = json!({"language":"rust","version":env!("CARGO_PKG_VERSION"),
            "geometry_mesher":report["backend"]["mesher"],"engine_id":"mailleur.structured-direct.quad-hex.v1"});
        fs::write(
            directory.join("report.json"),
            serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
    }
    Ok(report)
}

fn process(request: &Value) -> Result<Value, String> {
    let started = Instant::now();
    let mut report = process_inner(request)?;
    if [
        "mesh",
        "inspect",
        "remesh",
        "learn",
        "rescale",
        "export_unv",
        "train",
        "corpus_run",
        "corpus_train",
    ]
    .contains(&request["operation"].as_str().unwrap_or("mesh"))
        && request["output_dir"].is_string()
    {
        // All CAD, meshing, assessment, preview and native artifact writes have
        // completed. Only this final timing stamp is outside the measured scope.
        report["timings"]["native_operation_seconds"] = json!(started.elapsed().as_secs_f64());
        report["timings"]["total_seconds"] = json!(started.elapsed().as_secs_f64());
        report["timings"]["scope"] =
            json!("complete_native_operation_excluding_final_timing_record");
        save_operation_report(request, report.clone())?;
    }
    Ok(report)
}

fn worker() -> Result<(), String> {
    gmsh::set_persistent(true);
    let stdin = io::stdin();
    let mut stdout = io::stdout().lock();
    for line in stdin.lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        if line.trim().is_empty() {
            continue;
        }
        let envelope: Result<Value, _> = serde_json::from_str(&line);
        let (id, request) = match envelope {
            Ok(value) => (value["id"].clone(), value.get("request").cloned()),
            Err(error) => {
                writeln!(
                    stdout,
                    "{}",
                    json!({"id":null,"ok":false,"error":format!("JSON invalide : {error}")})
                )
                .map_err(|e| e.to_string())?;
                stdout.flush().map_err(|e| e.to_string())?;
                continue;
            }
        };
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            process(
                request
                    .as_ref()
                    .filter(|v| v.is_object())
                    .ok_or("Requête objet absente")?,
            )
        }));
        let response = match result {
            Ok(Ok(_report))
                if request
                    .as_ref()
                    .is_some_and(|r| r["response_mode"] == "summary") =>
            {
                json!({"id":id,"ok":true,"worker_pid":std::process::id()})
            }
            Ok(Ok(report)) => {
                json!({"id":id,"ok":true,"result":report,"worker_pid":std::process::id()})
            }
            Ok(Err(error)) => {
                json!({"id":id,"ok":false,"error":error,"worker_pid":std::process::id()})
            }
            Err(_) => {
                // Discard native state after a Rust unwind. Native crashes are
                // handled by the client restarting a new process next time.
                gmsh::set_persistent(false);
                gmsh::set_persistent(true);
                json!({"id":id,"ok":false,"error":"Panique du noyau ; session native réinitialisée"})
            }
        };
        writeln!(stdout, "{response}").map_err(|e| e.to_string())?;
        stdout.flush().map_err(|e| e.to_string())?;
    }
    gmsh::set_persistent(false);
    Ok(())
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args == ["--engine-id"] {
        println!("mailleur.structured-direct.quad-hex.v1");
        return;
    }
    if args == ["--worker"] {
        if let Err(error) = worker() {
            eprintln!("{error}");
            std::process::exit(2);
        }
        return;
    }
    if args == ["--version"] {
        println!("mailleur-core {}", env!("CARGO_PKG_VERSION"));
        return;
    }
    let path = match args.as_slice() {
        [flag, path] if flag == "--request" => path,
        [path] => path,
        _ => {
            eprintln!("Usage : mailleur-core --request requete.json | --worker");
            std::process::exit(2);
        }
    };
    let request = fs::read(path)
        .map_err(|e| e.to_string())
        .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).map_err(|e| e.to_string()));
    // The GUI reads the authoritative artifacts. Avoid serializing the same
    // potentially large result a second time into its diagnostic log.
    let summary_response = request
        .as_ref()
        .is_ok_and(|value| value["response_mode"] == "summary");
    let result = request.and_then(|request| process(&request));
    match result {
        Ok(_) if summary_response => println!("{}", json!({"ok":true})),
        Ok(report) => println!("{}", json!({"ok":true,"result":report})),
        Err(error) => {
            eprintln!("{}", json!({"ok":false,"error":error}));
            std::process::exit(2);
        }
    }
}
