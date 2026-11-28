"""Empaqueter les sources publiques et, au choix, le noyau de ce poste ou son historique local."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atelier.core_locator import CORE_VERSION, ENGINE_ID, bundled_core_path

PUBLIC_MANIFEST = "MANIFEST_PUBLIC.sha256"
LAUNCHERS = {"Lancer.command", "Lancer_linux.sh"}


def release_files(root):
    paths = []
    for line in (root / PUBLIC_MANIFEST).read_text(encoding="utf-8").splitlines():
        _, relative = line.split("  ", 1)
        path = root / relative
        if path.resolve() != path or not path.is_file() or not path.is_relative_to(root):
            raise ValueError(f"Entrée de manifeste invalide : {relative}")
        paths.append(path)
    return paths


def write_entry(package, relative, data, executable=False):
    # The same sources and native executable produce the same ZIP independent of
    # checkout timestamps. Preserve launch permissions even when building on Windows.
    entry = zipfile.ZipInfo("atelier_mailleur/" + relative)
    entry.create_system = 3
    mode = 0o100755 if executable else 0o100644
    entry.external_attr = mode << 16
    package.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="chemin de l’archive produite")
    content = parser.add_mutually_exclusive_group()
    content.add_argument("--include-history", action="store_true",
                         help="ajouter les résultats locaux de verification pour un archivage privé")
    content.add_argument("--with-native", action="store_true",
                         help="inclure le noyau de la plateforme compilé par Cargo en mode release")
    args = parser.parse_args()
    paths = set(release_files(ROOT))
    if args.include_history:
        paths.update(path for path in (ROOT / "verification").rglob("*")
                     if path.is_file() and path.resolve() == path and path.name != ".DS_Store")
    files = {path.relative_to(ROOT).as_posix(): path for path in paths}
    bundled = bundled_core_path()
    edition = "historique" if args.include_history else "sources"
    if args.with_native:
        binary = ROOT / "rust_core/target/release" / bundled.name
        if not binary.is_file():
            parser.error("Compiler le noyau sur le poste de construction avec cargo build --locked --release --manifest-path rust_core/Cargo.toml.")
        for option, expected in [("--engine-id", ENGINE_ID), ("--version", CORE_VERSION)]:
            result = subprocess.run([str(binary), option], capture_output=True, text=True, timeout=10)
            if result.returncode or result.stdout.strip() != expected:
                parser.error(f"Le noyau à empaqueter doit annoncer {expected}.")
        files[bundled.as_posix()] = binary
        edition = bundled.parent.name
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    name = f"Mailleur_direct_{version}_{edition}.zip"
    archive = args.output.expanduser().resolve() if args.output else ROOT.parent / name
    if archive.suffix.lower() != ".zip" or archive in files.values():
        parser.error("Choisir un fichier ZIP de sortie distinct des sources.")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=archive.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        checksums = []
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as package:
            for relative, path in sorted(files.items()):
                data = path.read_bytes()
                checksums.append(f"{hashlib.sha256(data).hexdigest()}  {relative}\n")
                write_entry(package, relative, data, relative in LAUNCHERS or relative == bundled.as_posix())
            write_entry(package, PUBLIC_MANIFEST, "".join(checksums).encode("utf-8"))
        with zipfile.ZipFile(temporary) as package:
            if package.testzip() is not None:
                raise ValueError("Erreur de lecture de l’archive produite")
        digest = sha256_file(temporary)
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    archive.with_suffix(".zip.sha256").write_bytes(f"{digest}  {archive.name}\n".encode("utf-8"))
    print(json.dumps({"archive": str(archive), "files": len(files) + 1, "bytes": archive.stat().st_size,
                      "sha256": digest, "edition": edition, "include_history": args.include_history}))


if __name__ == "__main__":
    main()
