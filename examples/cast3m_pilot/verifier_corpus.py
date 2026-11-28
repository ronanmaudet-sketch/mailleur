"""Comparer à la solution de traction les réglages acceptés d’une famille tenue à l’écart."""
import argparse
from datetime import datetime, timezone
import gzip
import json
from math import isclose
from pathlib import Path
import re
import tempfile

from atelier import __version__
from atelier.api import MeshingClient
from atelier.native import core_path
from verifier_calcul import FLOAT, executable, execute_deck, sha256

HERE = Path(__file__).resolve().parent
FAMILY = "hex_tapered_extrusion"


def evaluate_action(case, action, launcher, material):
    project = {**case["project"], "mesh": action["mesh_settings"]}
    geometry = project["geometry"]
    polygon = geometry["outer"]
    area = abs(sum(x * v - y * u for (x, y), (u, v) in zip(polygon, polygon[1:] + polygon[:1]))) / 2
    # Section in mm², R in N and u in mm. Include absolute tolerances for the exact-zero errors.
    expected = {"DX": 0., "DY": 0., "DZ": 0., "UZ": 10. * geometry["thickness"] / 210000.,
                "SMIN": 10., "SMAX": 10., "FORCE": 10. * area, "REACTION": -10. * area}
    with tempfile.TemporaryDirectory(prefix="mailleur-traction-corpus-") as folder:
        folder = Path(folder)
        with MeshingClient(folder / "generation") as client:
            mesh = client.generate(project)
            if not mesh.report["quality"]["accepted"] or mesh.report["elements"] != action["elements"]:
                raise ValueError(f"Le réglage du cas {case['index']} ne reproduit pas son maillage")
            client.export(mesh, folder / "import_cast3m.dgibi", format_name="cast3m", units="mm")
        bridge = (folder / "import_cast3m.dgibi").read_text(encoding="ascii")
        (folder / "traction.dgibi").write_text("OPTI 'DIME' 3 'ECHO' 0;\n" + bridge + "\n" + material, encoding="ascii")
        code, log = execute_deck(launcher, folder, "traction.dgibi", 1024, 60)
    values = {key: float(value.replace("D", "E").replace("d", "e")) for key, value in
              re.findall(r"^MAILLEUR_([A-Z]+)=\s*(" + FLOAT + r")\s*$", log, re.M)}
    levels = [int(s) for s in re.findall(r"Niveau d.erreur:\s*(\d+)", log)]
    # Cast3M prints six significant digits in MESS.
    passed = (code == 0 and levels and max(levels) == 0 and "MAILLEUR_VALIDATION_OK" in log
              and all(key in values and isclose(values[key], want, rel_tol=5e-6, abs_tol=1e-10)
                      for key, want in expected.items()))
    if not passed:
        raise ValueError(f"Cas {case['index']}, {action['strategy_id']}: valeurs {values}, référence {expected}, journal {log[-1500:]}")
    return {"case": case["index"], "geometry_id": case["geometry_id"], "strategy": action["strategy_id"],
            "elements": action["elements"], "expected": expected, "actual": values, "passed": True,
            "fortran_flags": sorted(set(re.findall(r"IEEE_[A-Z0-9_]+", log)))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--castem", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    launcher = executable(args.castem)
    material = (HERE / "traction_corpus.dgibi").read_text(encoding="ascii")
    with gzip.open(args.observations, "rt", encoding="utf-8") as stream:
        cases = [case for line in stream if (case := json.loads(line))["family"] == FAMILY]
    if len(cases) != 10 or any(c["split"] != "test" or len(c["actions"]) != 4 for c in cases):
        raise ValueError("Ce protocole attend les dix prismes du test rc11 et leurs quatre réglages")
    results = [evaluate_action(case, action, launcher, material) for case in cases
               for action in case["actions"] if action["accepted"]]
    if not results:
        raise ValueError("La campagne ne contient aucun réglage accepté pour cette famille")
    report = {"version": __version__, "family": FAMILY, "cases": len(cases), "accepted_meshes_checked": len(results),
              "relative_tolerance": 5e-6, "absolute_tolerance": 1e-10,
              "observations_sha256": sha256(args.observations), "kernel_sha256": sha256(core_path()),
              "cast3m_launcher_sha256": sha256(launcher), "checked_utc": datetime.now(timezone.utc).isoformat(),
              "units": "mm, N, MPa", "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(results)} calculs de traction vérifiés sur {len(cases)} géométries.")


if __name__ == "__main__":
    main()
