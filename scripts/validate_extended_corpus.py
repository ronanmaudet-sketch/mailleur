"""Évaluer deux politiques à budget égal sur un corpus réel de 150 configurations."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atelier.formats import read_mesh
from atelier.native import NativeSession, core_path


def file_hash(path):
    with path.open("rb") as stream:
        digest = sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


def geometry_key(project):
    # Thickness has no geometric effect on an open planar face.
    geometry = dict(project["geometry"])
    if project["mode"] == "planar":
        geometry.pop("thickness", None)
    return json.dumps([project["mode"], geometry, project["units"]], sort_keys=True)


def verify_action(corpus, case, action):
    path = corpus / case["mesh_directory"] / action["strategy_id"] / "mesh.msh"
    if not action["success"]:
        if path.exists():
            raise ValueError("Un refus de génération a produit un maillage")
        return
    if action["generator"] != "rust_direct_structured":
        raise ValueError("Provenance du maillage inattendue")
    with redirect_stdout(io.StringIO()):
        mesh = read_mesh(path)
    shape = "hexahedron20" if case["project"]["mode"] == "volume" else "quad8"
    counts = Counter()
    for block in mesh.cells:
        counts[block.type] += len(block.data)
    if set(counts) - {"vertex", "line3", "quad8", shape} or counts[shape] != action["elements"]:
        raise ValueError(f"Relecture incohérente pour {case['index']}, {counts}")


def evaluate(destination):
    native = core_path()
    native_hash = file_hash(native)
    counts, families, geometry_ids = Counter(), {}, set()
    physical_geometries = set()
    with tempfile.TemporaryDirectory(prefix="mailleur-corpus-") as temp:
        directory = Path(temp)
        corpus = directory / "corpus"
        result = directory / "results"
        result.mkdir()
        session = NativeSession(directory / "session", timeout=480)
        plan = session.corpus_plan(corpus, profile="direct_quad_hex_extended", structured=75,
                                   random=75, seed=20261119, strategies=4, shard_size=15)
        if plan["family_count"] != 15:
            raise ValueError("Le générateur étendu à 15 familles est requis")
        # One mesh readback per successful candidate, including quality rejections.
        shard_paths = []
        for start in range(0, 150, 15):
            status = session.corpus_run(corpus, limit=15, max_seconds=420, retain_meshes=True)
            if status["completed_cases"] != start + 15:
                raise RuntimeError("Budget du lot épuisé")
            shard = corpus / "shards" / f"cases-{start // 15:06d}.jsonl"
            shard_paths.append(shard)
            for case in map(json.loads, shard.read_text(encoding="utf-8").splitlines()):
                name, split = case["family"], case["split"]
                stats = families.setdefault(name, {"split": split, "cases": 0, "accepted_actions": 0, "cases_with_accepted_mesh": 0})
                physical_key = geometry_key(case["project"])
                if (stats["split"] != split or case["geometry_id"] in geometry_ids
                        or physical_key in physical_geometries):
                    raise ValueError("Famille partagée entre partitions ou géométrie répétée")
                geometry_ids.add(case["geometry_id"])
                physical_geometries.add(physical_key)
                stats["cases"] += 1
                admissible = any(a["accepted"] for a in case["actions"])
                stats["cases_with_accepted_mesh"] += int(admissible)
                counts["cases_with_accepted_mesh"] += int(admissible)
                if not case["reference_inspection_success"]:
                    raise ValueError(f"Inspection CAO impossible sur {name}")
                for action in case["actions"]:
                    verify_action(corpus, case, action)
                    counts["actions"] += 1
                    counts["meshes_read"] += int(action["success"])
                    counts["accepted"] += int(action["accepted"])
                    if action["failure_kind"]:
                        counts[action["failure_kind"]] += 1
                    stats["accepted_actions"] += int(action["accepted"])
            # Keep disk use to one shard of candidate meshes.
            shutil.rmtree(corpus / "meshes" / f"shard-{start // 15:06d}")
        if (status["backend_evaluations"] != 750 or counts["actions"] != 600
                or len(geometry_ids) != 150 or len(families) != 15):
            raise ValueError("Campagne incomplète")
        with gzip.GzipFile(filename=str(result / "observations.jsonl.gz"), mode="wb", mtime=0) as out:
            for shard in shard_paths:
                with shard.open("rb") as stream:
                    shutil.copyfileobj(stream, out)
        # Split assignments, seed, epochs and both budgets are fixed before test evaluation.
        train = session.corpus_train(corpus, epochs=8, batch_size=32, max_records=0, max_seconds=180)
        if train["epochs_completed"] != 8 or train["test_cases"] != 40:
            raise RuntimeError("Entraînement incomplet")
        shutil.copyfile(corpus / "models/current.json", result / "modele.json")
        model = json.loads((result / "modele.json").read_text(encoding="utf-8"))
        if file_hash(native) != native_hash:
            raise RuntimeError("Le noyau a changé pendant la campagne")
        summary = {
            "profile": "direct_quad_hex_extended", "plan_id": plan["plan_id"], "seed": 20261119,
            "native_version": subprocess.check_output([str(native), "--version"], text=True).strip(),
            "engine_id": subprocess.check_output([str(native), "--engine-id"], text=True).strip(),
            "native_sha256": native_hash, "system": platform.system(), "architecture": platform.machine(),
            "backend_evaluations": status["backend_evaluations"], "counts": dict(counts),
            "unique_geometries": len(geometry_ids), "distinct_geometry_inputs_ignoring_planar_thickness": len(physical_geometries),
            "families": families,
            "dataset_fingerprint": train["dataset_fingerprint"],
            "observations_sha256": file_hash(result / "observations.jsonl.gz"),
            "model_sha256": file_hash(result / "modele.json"), "selected_weights_trained": model["weights_trained"],
            "training": {k: train[k] for k in ("training_cases", "validation_cases", "test_cases",
                "epochs_completed", "baseline_order", "initial_validation", "training", "validation", "test",
                "paired_policy_evaluation", "deploy_enabled", "validation_selection_improvement")},
            "timing_scope": "Summed durations of recorded native meshing actions with file writing, stopped at acceptance or two attempts; excludes inspection, inference, solver, human intervention.",
            "solver_error_measured": False,
        }
        (result / "bilan.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        destination.mkdir(parents=True, exist_ok=True)
        if any((destination / entry.name).exists() for entry in result.iterdir()):
            raise FileExistsError("Choisir un nouveau dossier pour conserver les mesures précédentes")
        for entry in result.iterdir():
            shutil.copyfile(entry, destination / entry.name)
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="nouveau dossier de résultats")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.output), indent=2, ensure_ascii=False))
