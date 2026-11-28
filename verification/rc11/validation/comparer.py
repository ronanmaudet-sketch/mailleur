"""Comparer deux versions déjà installées, en alternant réellement les appels API."""
import argparse
from collections import Counter
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

CASES = ("bloc", "bloc_zones", "plaque_refusee", "plaque_corrigee")


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def project_for(root, case):
    volume = case.startswith("bloc")
    name = "direct_hex.json" if volume else "direct_quad.json"
    project = json.loads((root / "examples" / name).read_bytes())
    policy = project["mesh"]
    policy.pop("element_shape", None)
    policy.pop("order", None)
    policy["threads"] = 1
    if volume:
        policy["structured"]["divisions"] = [24, 16, 12]
    if case == "bloc_zones":
        # Same volume, three separate protected faces and a graded longitudinal axis.
        policy["structured"]["grading"][0] = 1.08
        project["quality_policy"] = {"minimum_quality": .05, "poor_threshold": .8}
        project["critical_zones"] = [
            {"name": f"Face {tag}", "kind": "contact", "dimension": 2, "tags": [tag],
             "minimum_quality": .05} for tag in (1, 3, 5)]
    if not volume:
        project["quality_policy"] = {"minimum_quality": .65, "poor_threshold": .65, "strict": True}
        policy["structured"]["grading"][0] = 1.4 if case == "plaque_refusee" else 1.
    return project


def readback(path, expected, family):
    from atelier.formats import read_mesh
    mesh = read_mesh(path)
    counts = Counter()
    checksum = hashlib.sha256()

    def add(values, dtype):
        array = values.astype(dtype, copy=False)
        checksum.update(str(array.shape).encode())
        checksum.update(array.tobytes())

    add(mesh.points, "<f8")
    for block in mesh.cells:
        counts[block.type] += len(block.data)
        checksum.update(block.type.encode())
        add(block.data, "<i8")
    groups = {"fields": {k: v.tolist() for k, v in mesh.field_data.items()},
              "point_data": {k: v.tolist() for k, v in mesh.point_data.items()},
              "cell_data": {k: [v.tolist() for v in blocks] for k, blocks in mesh.cell_data.items()}}
    allowed = {family, "line3", "quad8", "vertex"}
    if counts[family] != expected or set(counts) - allowed:
        raise ValueError(f"Familles d’éléments inattendues : {counts}")
    return {"nodes": len(mesh.points), "counts": dict(counts), "geometry_hash": checksum.hexdigest(),
            "metadata_hash": digest_json(groups)}


def run_case(root, case, measure_memory=False):
    from atelier.api import MeshingClient
    volume = case.startswith("bloc")
    expected = 4608 if volume else 48
    family = "hexahedron20" if volume else "quad8"
    project = project_for(root, case)
    with tempfile.TemporaryDirectory(prefix="mailleur-parite-") as job, MeshingClient(job, timeout=90) as client:
        if measure_memory:
            import tracemalloc
            tracemalloc.start()
        t0 = perf_counter()
        try:
            result = client.generate(project)
        except RuntimeError:
            api_ms = 1000 * (perf_counter() - t0)
            if case != "plaque_refusee":
                raise
            folder = Path(job) / "native"
            rejection, = folder.glob("*/quality_rejection.json")
            directory = rejection.parent
            report = json.loads((directory / "report.json").read_bytes())
            if (directory / "mesh.msh").exists() or json.loads(rejection.read_bytes())["quality"] != report["quality"]:
                raise ValueError("Refus de qualité incohérent")
            audit = {}
        else:
            api_ms = 1000 * (perf_counter() - t0)
            if case == "plaque_refusee":
                raise ValueError("La plaque témoin doit être refusée")
            if measure_memory:
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
            report, directory = result.report, result.directory
            audit = {"msh": readback(result.mesh_file, expected, family),
                     "preview_hash": digest_json(json.loads((directory / "preview.json").read_bytes()))}
            if case == "plaque_corrigee":
                export = client.export(result, directory / "plaque.vtu", format_name="vtu", units="mm")
                audit["vtu_mm"] = readback(Path(export["file"]), expected, family)
        q = report["quality"]
        if (report["generation"]["method"] != "rust_direct_structured"
                or q["evaluated_elements"] != expected
                or q["accepted"] != (case != "plaque_refusee")
                or len(q["critical_zones"]) != (3 if case == "bloc_zones" else 0)):
            raise ValueError("Registre de qualité incomplet")
        if case == "bloc_zones" and not (q["poor_count"] > 0 and q["protected_elements"] > 0):
            raise ValueError("Le témoin zoné doit inclure des cellules médiocres et des cellules protégées")
        if not volume and q["poor_count"] != (12 if case == "plaque_refusee" else 0):
            raise ValueError("Comptage de la plaque incohérent")
        audit["domain_hash"] = digest_json({key: report[key] for key in
                                            ("groups", "units", "selection", "correspondences", "cell_counts")})
        audit.update({"quality_hash": digest_json(q), "quality_min": q["minimum"],
                      "min_det_jac": q["min_jacobian_determinant"], "poor_count": q["poor_count"],
                      "sample_count": len(q["poor_samples"]), "violations": q["violations"],
                      "protected_elements": q["protected_elements"], "elements": expected})
        if case == "plaque_refusee":
            audit["cell_73"] = next(s for s in q["poor_samples"] if s["element_tag"] == 73)
        if measure_memory:
            return {"api_python_peak_bytes": peak}
        return {"api_ms": api_ms, "validation_ms": 1000 * report["timings"]["validation_seconds"],
                "audit": audit}


def worker(root, engine):
    sys.path.insert(0, str(root))
    os.environ["ATELIER_CORE"] = str(engine)
    from atelier import __version__
    from atelier.native import core_path
    binary = core_path()
    source_hashes = {f: hashlib.sha256((root / f).read_bytes()).hexdigest()
                     for f in ("atelier/api.py", "atelier/native.py", "atelier/core_locator.py")}
    print(json.dumps({"python_version_of_project": __version__, "python_sha256": source_hashes,
                      "binary": subprocess.check_output([str(binary), "--version"], text=True).strip(),
                      "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest()}), flush=True)
    for line in sys.stdin:
        case = line.strip()
        # meshio may print a blank line. Keep stdout reserved for this protocol.
        from contextlib import redirect_stdout
        with redirect_stdout(sys.stderr):
            row = run_case(root, "bloc" if case == "memoire" else case, measure_memory=case == "memoire")
        print(json.dumps(row, allow_nan=False), flush=True)


def p95(values):
    ordered = sorted(values)
    p = .95 * (len(ordered) - 1)
    return ordered[math.floor(p)] + (p % 1) * (ordered[math.ceil(p)] - ordered[math.floor(p)])


def write_summary(directory, result):
    labels = {"bloc": "Bloc régulier", "bloc_zones": "Bloc à trois faces protégées",
              "plaque_refusee": "Plaque refusée", "plaque_corrigee": "Plaque corrigée"}
    def number(value):
        return f"{value:.2f}".replace(".", ",")

    lines = ["# Résultats mesurés sur le poste d’essai", "",
             f"{result['protocol']['repetitions_per_version']} mesures par version et par cas, un fil de maillage. "
             "Les temps A correspondent à la rc10 et les temps B à la rc11.", "",
             "| Cas | API médiane A → B (ms) | Validation médiane A → B (ms) | API P95 A → B (ms) |",
             "| --- | ---: | ---: | ---: |"]
    for case, versions in result["results"].items():
        values = []
        for key, quantile in (("api_ms", "p50"), ("validation_ms", "p50"), ("api_ms", "p95")):
            values.append(" → ".join(number(versions[v][key][quantile]) for v in ("avant", "apres")))
        lines.append("| " + " | ".join([labels[case], *values]) + " |")
    after, before = (result["memory_bloc"][v]["api_python_peak_bytes"] for v in ("apres", "avant"))
    zoned = result["parity"]["bloc_zones"]
    bad = result["parity"]["plaque_refusee"]
    good = result["parity"]["plaque_corrigee"]
    lines.extend(["", f"Sur le bloc régulier de 4 608 HEX20, le pic des allocations Python pendant l’appel API "
                    f"passe de {number(before / 1e6)} à {number(after / 1e6)} Mo. Cette mesure distincte "
                    "exclut le processus Rust et sa bibliothèque Gmsh.", "",
                  f"Le volume à trois zones compte {zoned['protected_elements']} éléments protégés et "
                  f"{zoned['poor_count']} cellules sous le seuil indicatif de 0,8. La plaque à progression 1,4 "
                  f"est refusée avec {bad['poor_count']} cellules sur 48 sous le seuil de 0,65. "
                  f"La cellule 73 est retrouvée dans les deux versions. Après correction, "
                  f"{good['poor_count']} cellule sous le seuil et {good['vtu_mm']['nodes']} nœuds relus dans le VTU.", "",
                  "Les décisions et les rapports qualité coïncident pour les quatre projets. Pour les maillages "
                  "acceptés, les groupes, les coordonnées, les connectivités et les aperçus coïncident également. "
                  "Le P95 décrit le petit échantillon mesuré et peut augmenter sur certaines séries. "
                  "Le chronométrage exclut le calcul physique.", "",
                  "[Détail des contrôles et empreintes](resultats.json) · [Observations individuelles](observations.csv)", ""])
    (directory / "resultats.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--avant", type=Path, required=True, help="Dossier des sources de référence")
    args.add_argument("--apres", type=Path, required=True, help="Dossier des sources modifiées")
    args.add_argument("--noyau-avant", type=Path, required=True)
    args.add_argument("--noyau-apres", type=Path, required=True)
    args.add_argument("--sortie", type=Path, required=True)
    args.add_argument("--repetitions", type=int, default=12)
    opt = args.parse_args()
    if opt.repetitions < 1:
        args.error("Au moins une répétition est requise")
    roots = {"avant": (opt.avant, opt.noyau_avant), "apres": (opt.apres, opt.noyau_apres)}
    workers, provenance, observations, checks, memory = {}, {}, [], {}, {}
    try:
        for name, (root, engine) in roots.items():
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_worker",
                                        str(root.resolve()), str(engine.resolve())],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            workers[name] = process
            provenance[name] = json.loads(process.stdout.readline())
        for case in CASES:
            for repeat in range(opt.repetitions + 1):
                order = list(roots) if repeat % 2 == 0 else list(reversed(roots))
                for version in order:
                    process = workers[version]
                    process.stdin.write(case + "\n")
                    process.stdin.flush()
                    row = json.loads(process.stdout.readline())
                    audit = row.pop("audit")
                    if checks.setdefault(case, audit) != audit:
                        raise AssertionError(f"Rapport, aperçu ou maillage différent : {case} {version}")
                    observations.append({"case": case, "iteration": repeat, "version": version, **row})
            print(case, "vérifié", flush=True)
        for name, process in workers.items():
            process.stdin.write("memoire\n")
            process.stdin.flush()
            memory[name] = json.loads(process.stdout.readline())
    finally:
        for process in workers.values():
            process.stdin.close()
            process.wait()
    summaries = {}
    for case in CASES:
        summaries[case] = {}
        for name in roots:
            rows = [r for r in observations if r["case"] == case and r["version"] == name and r["iteration"] > 0]
            summaries[case][name] = {key: {"p50": median(r[key] for r in rows), "p95": p95([r[key] for r in rows])}
                                     for key in ("api_ms", "validation_ms")}
    result = {"protocol": {"threads": 1, "repetitions_per_version": opt.repetitions,
                            "warmups_per_case_per_version_excluded": 1,
                            "order": "alternating AB/BA; serial; fresh workspace per call; process/window caches warm",
                            "api_ms": "MeshingClient.generate including successful return or rejection; external readback excluded",
                            "validation_ms": "wall time in Rust report for quality, connectivity, preview and diagnostics",
                            "readback": "all accepted native MSH and on corrected plate exported VTU; full quality JSON and preview audited identically",
                            "p95": "linear interpolation, position 0.95*(n-1)"},
              "binaries": provenance, "environment": {"system": platform.system(), "macos": platform.mac_ver()[0],
                            "architecture": platform.machine(), "python": platform.python_version(),
                            "dependencies": {n: importlib.metadata.version(n) for n in ("gmsh", "meshio", "numpy")}},
              "parity": checks, "results": summaries, "memory_bloc": memory,
              "memory_method": "one separate tracemalloc measurement per version at 4608 HEX20; Python allocation peak for client.generate, excluding separate native process and independent mesh readback"}
    opt.sortie.mkdir(parents=True, exist_ok=True)
    (opt.sortie / "resultats.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    with (opt.sortie / "observations.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(observations[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(observations)
    write_summary(opt.sortie, result)


if __name__ == "__main__":
    if sys.argv[1:2] == ["_worker"]:
        worker(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
