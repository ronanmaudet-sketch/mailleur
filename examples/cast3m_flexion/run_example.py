#!/usr/bin/env python3
"""Mesurer la flexion d’une poutre sur trois maillages directs HEX20 dans Cast3M."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from itertools import product
import json
from math import isclose, prod, sqrt
from pathlib import Path
import platform
import re
import sys
from time import perf_counter

from atelier import __version__
from atelier.api import MeshingClient
from atelier.core_locator import CORE_VERSION, ENGINE_ID
from atelier.native import core_path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cast3m_pilot"))
from verifier_calcul import FLOAT, executable, execute_deck, sha256

LENGTH, HEIGHT, WIDTH = 40., 8., 4.  # mm
YOUNG = 210000.  # N/mm²
FORCE = 100.  # N, orientée vers -y
GRIDS = [(5, 1, 1), (10, 2, 2), (20, 4, 4)]


def analytical_tip():
    inertia = WIDTH * HEIGHT**3 / 12.
    return -FORCE * LENGTH * (2 * LENGTH**2 + HEIGHT**2) / (6 * YOUNG * inertia)


# Coordonnées naturelles des quatre sommets, puis des quatre milieux d'arêtes.
FACE_NODES = [(-1, -1), (1, -1), (1, 1), (-1, 1), (0, -1), (1, 0), (0, 1), (-1, 0)]


def nodal_loads(ny, nz):
    """Intégrer N_i * t_y sur les QUA8 d'extrémité, par quadrature de Gauss 3 × 3."""
    gauss = [(-sqrt(3/5), 5/9), (0., 8/9), (sqrt(3/5), 5/9)]
    dy, dz = HEIGHT / ny, WIDTH / nz
    inertia = WIDTH * HEIGHT**3 / 12
    loads = defaultdict(float)
    for ey, ez in product(range(ny), range(nz)):
        for (u, wu), (v, wv) in product(gauss, repeat=2):
            y = dy * (ey + (1 + u) / 2) - HEIGHT / 2
            traction = FORCE * (y**2 - (HEIGHT / 2)**2) / (2 * inertia)
            weight = wu * wv * dy * dz * traction / 4
            for a, b in FACE_NODES:
                if a == 0:
                    shape = (1 - u**2) * (1 + b*v) / 2
                elif b == 0:
                    shape = (1 - v**2) * (1 + a*u) / 2
                else:
                    shape = (1 + a*u) * (1 + b*v) * (a*u + b*v - 1) / 4
                loads[2*ey + 1 + a, 2*ez + 1 + b] += weight * shape
    if not isclose(sum(loads.values()), -FORCE, rel_tol=1e-12):
        raise ValueError("La résultante des forces nodales est incorrecte")
    return {(iy*dy/2, iz*dz/2): value for (iy, iz), value in loads.items()}


def load_commands(ny, nz):
    commands = []
    for index, ((y, z), force) in enumerate(sorted(nodal_loads(ny, nz).items())):
        commands.append(f"PT = POIN DRO 'PROC' (LONGU {y:.12e} {z:.12e});")
        line = f"FORC 'FY' ({force:.14e}) PT"
        commands.append(f"FO = {line};" if index == 0 else f"FO = FO ET ({line});")
    return "\n".join(commands)


def run_grid(folder, divisions, launcher, deck, memory_mib, timeout):
    folder.mkdir()
    nx, ny, nz = divisions
    project = {"name": "Flexion de la poutre", "mode": "volume",
               "geometry": {"kind": "box", "width": LENGTH, "height": HEIGHT, "depth": WIDTH},
               "units": {"input": "mm", "internal": "m"},
               "mesh": {"size": min(LENGTH/nx, HEIGHT/ny, WIDTH/nz), "order": 2,
                        "element_shape": "automatic", "quadratic_layout": "serendipity", "threads": 1,
                        "structured": {"divisions": list(divisions)}}}
    with MeshingClient(folder / "generation") as client:
        started = perf_counter()
        mesh = client.generate(project)
        generation_s = perf_counter() - started
        generation = mesh.report["generation"]
        if not (mesh.report["quality"]["accepted"] and generation["method"] == "rust_direct_structured"
                and generation["direct_high_order_nodes"]):
            raise ValueError(f"Génération quadratique directe refusée pour {divisions}")
        started = perf_counter()
        bridge = folder / "mesh.dgibi"
        client.export(mesh, bridge, format_name="cast3m", units="mm")
        export_s = perf_counter() - started
    params = f"LONGU = {LENGTH}; HAUT = {HEIGHT}; LARG = {WIDTH}; YOUNG = {YOUNG}; CHARGE = {FORCE};"
    compiled_deck = "\n".join(["OPTI 'DIME' 3 'ECHO' 0;", bridge.read_text(encoding="ascii"), params,
                                deck.replace("@FORCES_NODALES@", load_commands(ny, nz))])
    (folder / "flexion.dgibi").write_text(compiled_deck, encoding="ascii")
    started = perf_counter()
    code, log = execute_deck(launcher, folder, "flexion.dgibi", memory_mib, timeout)
    cast3m_s = perf_counter() - started
    (folder / "cast3m.log").write_text(log, encoding="utf-8")
    levels = [int(s) for s in re.findall(r"Niveau d.erreur:\s*(\d+)", log)]
    markers = {key: float(value.replace('D', 'E').replace('d', 'e')) for key, value in
               re.findall(r"^FLEX_([A-Z0-9_]+)=\s*(" + FLOAT + r")\s*$", log, re.M)}
    required = {"FORCE": -FORCE, "REACTION": FORCE, "HEX20": prod(divisions), "DOMAIN": prod(divisions),
                "QUA8": 2 * (nx * ny + nx * nz + ny * nz), "TIP_X": LENGTH, "TIP_Y": HEIGHT / 2, "TIP_Z": 0,
                "NODES": mesh.report["nodes"]}
    failed = [key for key, expected in required.items()
              if key not in markers or not isclose(markers[key], expected, rel_tol=5e-6, abs_tol=1e-10)]
    version = re.search(r"VERSION ANNUELLE\s+([\d.]+)", log)
    if code or not levels or max(levels) or "FLEXION_OK" not in log.splitlines() or "UY" not in markers or failed:
        raise ValueError(f"Calcul invalide pour {divisions}, contrôles {failed}, mesures {markers}. Voir {folder / 'cast3m.log'}")
    return {"divisions": list(divisions), "elements_hex20": int(markers["HEX20"]),
            "faces_qua8": int(markers["QUA8"]), "nodes": int(markers["NODES"]),
            "deflection_mm": markers["UY"], "relative_error_percent": 100 * abs(markers["UY"] / analytical_tip() - 1),
            "applied_N": markers["FORCE"], "reaction_N": markers["REACTION"], "cast3m_error_levels": levels,
            "cast3m_fortran_flags": sorted(set(re.findall(r"IEEE_[A-Z_]+", log))),
            "cast3m_version": version[1] if version else None, "gmsh": mesh.report["backend"]["gmsh_version"],
            "generation_s": generation_s, "export_s": export_s, "cast3m_s": cast3m_s,
            "unv_sha256": sha256(folder / "mesh.unv")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--castem", default="castem26", help="Nom ou chemin du lanceur Cast3M")
    parser.add_argument("--output", type=Path, default=Path("output/cast3m_flexion"), help="Dossier de sortie neuf ou vide")
    parser.add_argument("--memory-mib", type=int, default=1024)
    parser.add_argument("--timeout", type=int, default=120, help="Délai maximum par calcul Cast3M en secondes")
    args = parser.parse_args()
    if args.timeout < 1 or args.memory_mib < 1:
        parser.error("Le délai et la mémoire doivent être positifs")
    launcher = executable(args.castem)
    target = args.output.resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        parser.error("Choisir un nouveau répertoire pour conserver les résultats précédents")
    target.mkdir(parents=True, exist_ok=True)
    deck = (HERE / "flexion.dgibi").read_text(encoding="ascii")
    rows = [run_grid(target / f"grille-{i}", grid, launcher, deck, args.memory_mib, args.timeout)
            for i, grid in enumerate(GRIDS, start=1)]
    errors = [row["relative_error_percent"] for row in rows]
    converged = all(fine < coarse for coarse, fine in zip(errors, errors[1:])) and errors[-1] < 0.01
    report = {"schema": "mailleur.cast3m.flexion.v1", "passed": converged, "mailleur": __version__, "utc": datetime.now(timezone.utc).isoformat(),
              "system": platform.system(), "architecture": platform.machine(), "kernel": CORE_VERSION,
              "engine": ENGINE_ID, "kernel_sha256": sha256(core_path()),
              "deck_sha256": sha256(HERE / "flexion.dgibi"), "runner_sha256": sha256(Path(__file__)),
              "launcher_sha256": sha256(launcher), "python": platform.python_version(),
              "cast3m_memory_mib": args.memory_mib, "cast3m_cpus": 1,
              "length_mm": LENGTH, "height_mm": HEIGHT, "width_mm": WIDTH, "young_MPa": YOUNG,
              "poisson": 0., "force_y_N": -FORCE, "maximum_fine_error_percent": 0.01,
              "reference_mm": analytical_tip(), "results": rows}
    (target / "resultats.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for row in rows:
        print(f"{row['elements_hex20']:5d} HEX20  {row['deflection_mm']:.9g} mm "
              f" écart {row['relative_error_percent']:.5g} %  Cast3M {row['cast3m_s']:.3f} s")

    if not converged:
        raise SystemExit("La convergence de la flèche ne satisfait pas le critère annoncé")


if __name__ == "__main__":
    main()
