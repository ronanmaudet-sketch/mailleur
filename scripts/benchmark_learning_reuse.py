#!/usr/bin/env python3
"""Compare repeated native learning with rc6, retaining quality and all artifacts.

Supply the original rc6 executable; the script never modifies it or the fixture.
The explicit one-trial reuse policy is reported separately from equal search work.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atelier.native import core_path, gmsh_library


def run(baseline, core, output, repetitions=7, epochs=80):
    fixtures = ROOT / "tests" / "fixtures"
    baseline_fixture = fixtures / "experience_rc6"
    version = subprocess.check_output([str(core), "--version"], text=True).strip()
    current_fixture = baseline_fixture if version.endswith("-rc.7") else fixtures / "experience_rc11"
    project = json.loads((baseline_fixture / "reference_project.json").read_text())
    result = {"schema": "atelier.learning_latency_comparison.v1",
              "date_utc": datetime.now(timezone.utc).isoformat(),
              "platform": platform.platform(), "runs_per_variant": repetitions,
              "warmups_per_variant": 1, "requested_epochs": epochs, "max_trials": 4,
              "geometry": "4x3 mm rectangle, direct QUAD8 structured 8x6x1 uniform",
              "source_binary_rc6_sha256": hashlib.sha256(baseline.read_bytes()).hexdigest(),
              "candidate_version": version,
              "source_binary_candidate_sha256": hashlib.sha256(core.read_bytes()).hexdigest(),
              "notes": ["CLI subprocess, recalculation, quality, all default artifacts and durability included.",
                        "reuse_if_admissible validates one exact saved recipe; search evaluates four recipes.",
                        "No model accuracy, Mac performance or industrial workload claim is inferred."],
              "variants": {}}
    library = gmsh_library()
    with tempfile.TemporaryDirectory(prefix="atelier-learning-bench-") as temporary:
        root = Path(temporary)
        for label, executable, mode in (("rc6_search", baseline, "search"),
                                        ("rc7_search", core, "search"),
                                        ("rc7_reuse_if_admissible", core, "reuse_if_admissible")):
            memory = root / f"{label}-memory"
            shutil.copytree(baseline_fixture if executable == baseline else current_fixture, memory)
            rows = []
            for index in range(repetitions + 1):
                directory = root / f"{label}-{index}"
                request = {"operation": "learn", "response_mode": "summary", "project": project,
                           "memory_dir": str(memory), "output_dir": str(directory),
                           "gmsh_library": str(library),
                           "search": {"max_trials": 4, "epochs": epochs, "seed": 42, "mode": mode}}
                path = root / "request.json"
                path.write_text(json.dumps(request))
                before = len(list((memory / "models").glob("model-*.json")))
                started = time.perf_counter()
                completed = subprocess.run([str(executable), "--request", str(path)],
                                           capture_output=True, text=True, timeout=120)
                elapsed = time.perf_counter() - started
                if completed.returncode:
                    raise RuntimeError(completed.stderr)
                report = json.loads((directory / "report.json").read_text())
                experience = report["experience"]
                if not report["quality"]["accepted"]:
                    raise RuntimeError("A benchmark mesh failed native admissibility checks")
                expected_trials = 1 if mode == "reuse_if_admissible" else 4
                if experience["executed_trials"] != expected_trials:
                    raise RuntimeError(f"Unexpected work in {label}: {experience['executed_trials']}")
                rows.append({"wall_seconds": elapsed, "trials": experience["executed_trials"],
                             "accepted": True,
                             "new_model_archives": len(list((memory / "models").glob("model-*.json"))) - before,
                             "executed_epochs": experience.get("training_update", {}).get("executed_epochs", epochs),
                             "score": next(trial["score"] for trial in experience["trials"]
                                           if trial["recipe_id"] == experience["chosen_recipe_id"])})
            measured = rows[1:]
            result["variants"][label] = {"warmup": rows[0], "runs": measured,
                "median_wall_seconds": statistics.median(row["wall_seconds"] for row in measured),
                "median_trials": statistics.median(row["trials"] for row in measured), "all_accepted": True}
    baseline_time = result["variants"]["rc6_search"]["median_wall_seconds"]
    result["ratios"] = {label: baseline_time / data["median_wall_seconds"]
                        for label, data in result["variants"].items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-core", required=True, type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--epochs", type=int, default=80)
    args = parser.parse_args()
    if not 1 <= args.runs <= 100 or not 1 <= args.epochs <= 200:
        parser.error("runs must be 1..100 and epochs 1..200")
    result = run(args.baseline_core.resolve(), (args.core or core_path()).resolve(),
                 args.output.resolve(), args.runs, args.epochs)
    print(json.dumps({label: data["median_wall_seconds"] for label, data in result["variants"].items()}))
