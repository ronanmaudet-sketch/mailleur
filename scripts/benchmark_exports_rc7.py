#!/usr/bin/env python3
"""Compare two versions of the bundle exporter on identical MSH inputs.

Example (run in an environment containing the project's I/O dependencies)::

    python scripts/benchmark_exports_rc7.py --baseline-root /path/atelier_mailleur_rc11 \
        --source essai=mesh.msh

All seven formats, their existing readback checks and ZIP creation are timed.
Imports and one warmup source read are excluded; no compilation is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time


def _peak_rss_kib():
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value / 1024 if sys.platform == "darwin" else value
    except ImportError:
        return None  # The Unix resource module is not available on Windows.


def _digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def _child(args):
    sys.path.insert(0, str(args.optimized_root))
    import gmsh
    import h5py
    import meshio
    import numpy
    root = args.baseline_root if args.child == "baseline" else args.optimized_root
    name = "atelier._export_benchmark_module"
    spec = importlib.util.spec_from_file_location(name, root / "atelier/formats.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    mesh, _ = module._read(args.input_mesh)
    summary = module._summary(mesh)
    del mesh
    original = module._read
    reads = 0
    def read(*values, **options):
        nonlocal reads
        reads += 1
        return original(*values, **options)
    module._read = read
    before = _digest(args.input_mesh)
    started = time.perf_counter()
    report = module.export_bundle(args.input_mesh, args.run_output)
    elapsed = time.perf_counter() - started
    if not report["complete"]:
        raise RuntimeError(f"Bundle incomplet : {report}")
    if before != _digest(args.input_mesh) or before != _digest(args.run_output / "mesh.msh"):
        raise RuntimeError("Le MSH source ou sa copie a changé.")
    print(json.dumps({"seconds": elapsed, "source_normalizations": reads,
                     "process_peak_rss_kib": _peak_rss_kib(),
                     "result_signature": hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest(),
                     "groups_sha256": _digest(args.run_output / "groups.json"),
                     "source_sha256": before, "summary": summary,
                     "versions": {"python": platform.python_version(), "gmsh": gmsh.__version__,
                                  "meshio": meshio.__version__, "h5py": h5py.__version__, "numpy": numpy.__version__}}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline-root", type=Path, required=True, help="Projet de référence extrait, contenant atelier/formats.py")
    parser.add_argument("--optimized-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output-root", type=Path, default=Path("benchmark_exports_rc7_output"))
    parser.add_argument("--source", action="append", default=[], metavar="NAME=MSH", help="Source personnalisée ; répétable")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--child", choices=("baseline", "optimized"), help=argparse.SUPPRESS)
    parser.add_argument("--input-mesh", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--run-output", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.baseline_root = args.baseline_root.expanduser().resolve()
    args.optimized_root = args.optimized_root.expanduser().resolve()
    args.output_root = args.output_root.expanduser().resolve()
    if args.child:
        _child(args)
        return
    if args.repetitions < 1:
        parser.error("--repetitions doit être positif")
    sources = {}
    for value in args.source:
        name, separator, path = value.partition("=")
        if not separator or not name or name in sources or Path(name).name != name or name in (".", ".."):
            parser.error("Chaque --source doit avoir la forme nom_unique=fichier.msh")
        sources[name] = Path(path).expanduser().resolve()
    if not sources:
        verification = args.baseline_root / "verification/rc6"
        spheres = sorted((verification / "sphere_quadratic/volume_fixed").rglob("mesh.msh"))
        if not spheres:
            parser.error("Les sources rc6 par défaut sont absentes ; fournir --source nom=fichier.msh")
        sources = {"sphere_tetra10": spheres[0],
                   "hole_hexahedron20": verification / "direct_native/hexahedron_hole_serendipity/mesh.msh",
                   "hole_quad8": verification / "direct_native/quadrilateral_hole_serendipity/mesh.msh"}
    for root in (args.baseline_root, args.optimized_root):
        if not (root / "atelier/formats.py").is_file():
            parser.error(f"Module absent : {root / 'atelier/formats.py'}")
    for source in sources.values():
        if not source.is_file():
            parser.error(f"Maillage absent : {source}")
    args.output_root.mkdir(parents=True, exist_ok=True)
    data = {"platform": platform.platform(), "repetitions": args.repetitions,
            "method": "Separate process per run; imports and one source warmup excluded; all 7 formats, readbacks and ZIP included; Python Gmsh UNV adapter; no compilation; RSS is full process peak, not isolated allocation.",
            "baseline_module_sha256": _digest(args.baseline_root / "atelier/formats.py"),
            "optimized_module_sha256": _digest(args.optimized_root / "atelier/formats.py"), "cases": {}}
    for case, source in sources.items():
        samples = {"baseline": [], "optimized": []}
        for iteration in range(args.repetitions):
            for version in samples:
                output = args.output_root / case / f"{version}_{iteration}"
                completed = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                           "--baseline-root", str(args.baseline_root),
                                           "--optimized-root", str(args.optimized_root), "--child", version,
                                           "--input-mesh", str(source), "--run-output", str(output)],
                                          check=True, capture_output=True, text=True,
                                          env={key: value for key, value in os.environ.items() if key != "ATELIER_NATIVE_EXPORT"})
                samples[version].append(json.loads(completed.stdout))
        signatures = {row["result_signature"] for rows in samples.values() for row in rows}
        groups = {row["groups_sha256"] for rows in samples.values() for row in rows}
        if len(signatures) != 1 or len(groups) != 1:
            raise RuntimeError(f"Résultats différents pour {case} ; examiner les sorties avant de comparer les temps")
        medians = {version: statistics.median(row["seconds"] for row in rows) for version, rows in samples.items()}
        try:
            source_name = str(source.relative_to(args.baseline_root))
        except ValueError:
            source_name = source.name
        data["cases"][case] = {"source": source_name, "samples": samples, "median_seconds": medians,
                               "speedup": medians["baseline"] / medians["optimized"],
                               "semantic_results_identical": True, "groups_json_identical": True}
        (args.output_root / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(case, json.dumps({"median_seconds": medians, "speedup": medians["baseline"] / medians["optimized"]}), flush=True)


if __name__ == "__main__":
    main()
