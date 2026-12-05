"""Controlled rc11/rc12 comparison, including native writes and Python transport.

Run with the same installed Gmsh library. The first worker call is cold; retained
runtime calls are reported separately. CAD is rebuilt on every request.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import statistics
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def signature(result):
    report = result["report"]
    return {key: report[key] for key in ("nodes", "elements", "cell_counts", "quality", "groups", "correspondences")}


def geometric_signature(path):
    from atelier.formats import read_mesh
    mesh = read_mesh(path)
    coordinates = [tuple(float(x) for x in point) for point in mesh.points]
    rows = []
    for index, block in enumerate(mesh.cells):
        entities = mesh.cell_data.get("gmsh:geometrical", [])[index]
        for entity, row in zip(entities, block.data):
            rows.append((block.type, int(entity), tuple(sorted(coordinates[int(node)] for node in row))))
    data = (sorted(coordinates), sorted(rows))
    return hashlib.sha256(repr(data).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path, help="directory of a rc11 archive for this platform")
    parser.add_argument("--calls", default=5, type=int)
    parser.add_argument("--output", default=ROOT / "output/1.0.0rc12/worker_benchmark.json", type=Path)
    args = parser.parse_args()
    if args.calls < 2:
        parser.error("at least two calls distinguish cold and warm runtimes")
    from atelier import native
    current_binary = native.core_path()
    from atelier.core_locator import bundled_core_path
    baseline_binary = (args.baseline / bundled_core_path()).resolve()
    if not baseline_binary.is_file():
        parser.error(f"Missing rc11 binary: {baseline_binary}")
    spec = importlib.util.spec_from_file_location("atelier._native_rc11_benchmark", args.baseline / "atelier/native.py")
    baseline_native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline_native)
    baseline_native.core_path = lambda: baseline_binary
    modes = {
        "rc11_isolated_full": (baseline_native.NativeSession, baseline_binary, {}),
        "rc12_isolated_full": (native.NativeSession, current_binary, {}),
        "rc12_isolated_compact": (native.NativeSession, current_binary, {"artifacts": {"preview": False, "geometry": False, "project": False}}),
        "rc12_worker_compact": (native.NativeSession, current_binary, {"persistent": True, "artifacts": {"preview": False, "geometry": False, "project": False}}),
    }
    cases = {name: json.loads((ROOT / "examples" / filename).read_text()) for name, filename in
             (("quad8_48", "atelier_direct_quad.json"), ("hex20_72", "atelier_direct_hex.json"),
              ("tet10_perforated", "atelier_solid.json"))}
    cases["hex20_2160"] = json.loads(json.dumps(cases["hex20_72"]))
    cases["hex20_2160"]["mesh"]["structured"]["divisions"] = [18, 12, 10]
    report = {"schema": "atelier.benchmark.worker.rc12", "platform": platform.platform(),
              "python": sys.version.split()[0], "gmsh_library": str(native.gmsh_library()),
              "calls_per_case": args.calls, "cad_reused": False,
              "scope": "wall clock through native artifacts, Python transport and report/preview parsing; no exports",
              "baseline_binary_sha256": digest(baseline_binary), "current_binary_sha256": digest(current_binary), "cases": {}}
    previous_core = os.environ.get("ATELIER_CORE")
    try:
        with tempfile.TemporaryDirectory(prefix="mailleur-rc7-benchmark-") as temporary:
            if not os.access(baseline_binary, os.X_OK):
                executable = Path(temporary) / "baseline-mailleur-core"
                shutil.copyfile(baseline_binary, executable)
                executable.chmod(0o755)
                baseline_native.core_path = lambda: executable
                modes["rc11_isolated_full"] = (baseline_native.NativeSession, executable, {})
            for name, project in cases.items():
                rows, expected, mesh_hash, geometry_hash = {}, None, None, None
                for mode, (session_type, binary, options) in modes.items():
                    os.environ["ATELIER_CORE"] = str(binary)
                    session = session_type(Path(temporary) / name / mode, timeout=120, **options)
                    samples, native_times, hashes, geometric_hashes, bytes_written = [], [], [], [], []
                    try:
                        for _ in range(args.calls):
                            started = time.perf_counter()
                            result = session.generate(project)
                            samples.append(time.perf_counter() - started)
                            current = signature(result)
                            if expected is None:
                                expected = current
                            if current != expected:
                                raise AssertionError(f"quality/groups/nodes/connectivity counts changed: {name}/{mode}")
                            mesh_file = Path(result["directory"]) / "mesh.msh"
                            hashes.append(digest(mesh_file))
                            if mesh_hash is None:
                                mesh_hash = hashes[-1]
                            geometric_hashes.append(geometric_signature(mesh_file))
                            if geometry_hash is None:
                                geometry_hash = geometric_hashes[-1]
                            if geometric_hashes[-1] != geometry_hash:
                                raise AssertionError(f"geometric connectivity changed: {name}/{mode}")
                            native_times.append(result["report"]["timings"])
                            bytes_written.append(sum(p.stat().st_size for p in Path(result["directory"]).rglob("*") if p.is_file()))
                        rows[mode] = {"wall_seconds": samples, "cold_seconds": samples[0],
                                      "median_seconds": statistics.median(samples),
                                      "warm_median_seconds": statistics.median(samples[1:]),
                                      "native_timings": native_times, "mesh_sha256": hashes[0],
                                      "median_artifact_bytes": statistics.median(bytes_written),
                                      "mesh_bytes_equal_to_rc11": all(value == mesh_hash for value in hashes),
                                      "geometric_connectivity_sha256": geometric_hashes[0],
                                      "geometric_connectivity_equal_to_rc11": True, "quality_groups_equal_to_rc11": True}
                    finally:
                        if hasattr(session, "close"):
                            session.close()
                report["cases"][name] = {"nodes": expected["nodes"], "elements": expected["elements"], "modes": rows,
                    "worker_warm_speedup_vs_rc11_median": rows["rc11_isolated_full"]["median_seconds"] / rows["rc12_worker_compact"]["warm_median_seconds"]}
    finally:
        if previous_core is None:
            os.environ.pop("ATELIER_CORE", None)
        else:
            os.environ["ATELIER_CORE"] = previous_core
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({name: {mode: round(row["warm_median_seconds"] * 1000, 3)
                           for mode, row in case["modes"].items()} for name, case in report["cases"].items()}, indent=2))


if __name__ == "__main__":
    main()
