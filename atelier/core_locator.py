"""Sélection du noyau direct, commune au lanceur et au client Python."""
from functools import lru_cache
import os
from pathlib import Path
import platform
import subprocess
import sys

from . import __version__

ENGINE_ID = "mailleur.structured-direct.quad-hex.v1"
CORE_VERSION = "mailleur-core " + __version__.replace("rc", "-rc.")


@lru_cache(maxsize=16)
def _identifies_as_direct(path, identity):
    # Le stat dans la clé invalide le résultat après un remplacement du binaire.
    probe = subprocess.run([str(path), "--engine-id"], capture_output=True, timeout=5)
    if probe.returncode != 0 or probe.stdout.strip() != ENGINE_ID.encode("ascii"):
        return False
    version = subprocess.run([str(path), "--version"], capture_output=True, timeout=5)
    return version.returncode == 0 and version.stdout.strip() == CORE_VERSION.encode("ascii")


def bundled_core_path() -> Path:
    """Chemin relatif du noyau de l’archive pour le poste courant."""
    name = "mailleur-core.exe" if sys.platform == "win32" else "mailleur-core"
    system = f"{sys.platform}-{platform.machine().lower()}"
    return Path("rust_core", "bin", system, name)


def find_core(root: Path) -> Path | None:
    override = os.environ.get("ATELIER_CORE")
    bundled = bundled_core_path()
    candidates = [Path(override).expanduser()] if override else [
        root / "rust_core" / "target" / "release" / bundled.name,
        root / bundled,
    ]
    for path in candidates:
        try:
            path = path.resolve(strict=True)
            stat = path.stat()
            if _identifies_as_direct(path, (stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_size)):
                return path
        except (OSError, subprocess.TimeoutExpired):
            pass
    if override:
        raise ValueError(f"ATELIER_CORE doit désigner le noyau à génération directe {CORE_VERSION} : {override}")
    return None
