"""Contrôler un ZIP de diffusion sur sa plateforme : empreintes, noyau embarqué et maillage réel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from package_native_release import LAUNCHERS, PUBLIC_MANIFEST, ROOT, bundled_core_path, release_files, sha256_file


def check(archive):
    digest = sha256_file(archive)
    checksum_file = archive.with_suffix(".zip.sha256")
    if checksum_file.read_text(encoding="utf-8").rstrip("\n") != f"{digest}  {archive.name}":
        raise ValueError("Le ZIP et son fichier SHA-256 ne correspondent pas.")
    bundled = bundled_core_path().as_posix()
    source = {path.relative_to(ROOT).as_posix(): path for path in release_files(ROOT)}
    source[bundled] = ROOT / "rust_core/target/release" / bundled_core_path().name
    expected = set(source) | {PUBLIC_MANIFEST}
    prefix = "atelier_mailleur/"
    with tempfile.TemporaryDirectory(prefix="mailleur-archive-") as folder:
        root = Path(folder) / "atelier_mailleur"
        with zipfile.ZipFile(archive) as package:
            names = package.namelist()
            if len(names) != len(expected) or set(names) != {prefix + name for name in expected}:
                raise ValueError("Le ZIP doit contenir exactement les sources publiques et le noyau de ce poste.")
            checksums = []
            for name, path in sorted(source.items()):
                entry = package.getinfo(prefix + name)
                data = package.read(entry)
                digest_entry = hashlib.sha256(data).hexdigest()
                if digest_entry != sha256_file(path):
                    raise ValueError(f"Fichier différent de la construction locale : {name}")
                checksums.append(f"{digest_entry}  {name}\n")
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                if name in LAUNCHERS or name == bundled:
                    if (entry.external_attr >> 16) & 0o111 != 0o111:
                        raise ValueError(f"Droit d’exécution manquant dans le ZIP : {name}")
                    target.chmod(0o755)
            if package.read(prefix + PUBLIC_MANIFEST) != "".join(checksums).encode("utf-8"):
                raise ValueError("Le manifeste embarqué ne correspond pas aux fichiers extraits.")
        env = os.environ.copy()
        for key in ("ATELIER_CORE", "GMSH_LIBRARY"):
            env.pop(key, None)
        env["PYTHONPATH"] = str(root)
        # Only the delivered core can satisfy ensure_core; a build fallback fails immediately.
        probe = """
from pathlib import Path
from unittest.mock import patch
from scripts import install
from atelier.core_locator import bundled_core_path

with patch.object(install, "run", side_effect=AssertionError("Cargo appelé")):
    selected = install.ensure_core()
expected = Path.cwd() / bundled_core_path()
# Windows can spell the same temporary directory RUNNER~1 or runneradmin.
if not selected.samefile(expected):
    raise RuntimeError(f"Noyau inattendu : {selected} (noyau livré : {expected})")
"""
        subprocess.run([sys.executable, "-c", probe], cwd=root, env=env, check=True, timeout=30)
        smoke = root / "essai"
        subprocess.run([sys.executable, "scripts/check_native_smoke.py", "--output", str(smoke)],
                       cwd=root, env=env, check=True, timeout=300)
        report = json.loads((smoke / "diagnostic.json").read_text(encoding="utf-8"))
        if not report["passed"] or len(report["cases"]) != 4:
            raise ValueError("Les quatre générations directes n’ont pas toutes été vérifiées.")
        print(json.dumps({"archive": archive.name, "sha256": digest, "native": bundled,
                          "version": report["version"], "cases_verified": len(report["cases"])}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    check(parser.parse_args().archive.expanduser().resolve())
