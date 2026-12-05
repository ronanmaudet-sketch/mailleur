# Télécharger et lancer Mailleur

Sur la [page de la rc12](https://github.com/ronanmaudet-sketch/mailleur/releases/tag/v1.0.0-rc12), choisir dans **Assets** le ZIP portant le nom du système et de l’architecture du poste. Il contient les exemples, les sources et le noyau Rust déjà compilé. La première ouverture installe les dépendances Python dans le dossier extrait et demande une connexion Internet. Pour utiliser Cast3M, le solveur s’installe séparément.

| Poste | Archive à choisir lorsqu’elle figure dans Assets | Démarrage après extraction |
| --- | --- | --- |
| Mac avec une puce Apple M1, M2, M3 ou ultérieure | `macOS-arm64.zip` | Ouvrir `Lancer.command` |
| Mac avec un processeur Intel | `macOS-x86_64.zip` | Ouvrir `Lancer.command` |
| Windows 64 bits sur processeur Intel ou AMD | `Windows-x86_64.zip` | Ouvrir `Lancer_windows.bat` |
| Linux 64 bits sur processeur Intel ou AMD | `Linux-x86_64.zip` | Exécuter `sh Lancer_linux.sh` |

1. Installer un **Python 64 bits de la même architecture**, en version 3.11, 3.12 ou 3.13. Sur Mac, le menu Pomme → À propos de ce Mac indique le processeur. La commande `python -c "import platform; print(platform.machine())"` indique l’architecture de l’interpréteur utilisé. [Télécharger Python](https://www.python.org/downloads/)
2. Extraire l’ensemble du ZIP dans un dossier personnel accessible en écriture. Ouvrir le dossier `atelier_mailleur` et démarrer le lanceur indiqué. Conserver le noyau dans `rust_core/bin`. Sur Mac, le noyau du paquet est signé localement lors de la compilation. Une politique imposant une signature Developer ID ou la notarisation Apple peut exiger l’intervention de l’administrateur du poste.
3. Une fois l’installation terminée, ouvrir l’exemple du dépôt ou suivre le guide de l’essai Cast3M dans le [README](../README.md). Pour relancer l’atelier, utiliser le même lanceur et le même dossier.

Si plusieurs versions de Python coexistent et que le lanceur détecte un interpréteur incompatible, lancer explicitement `python3.13 scripts/install.py` sur Mac/Linux ou `py -3.13 scripts/install.py` sur Windows depuis le dossier extrait. Puis rouvrir le lanceur. Sur Linux, les bibliothèques graphiques Gmsh/Qt doivent être installées par le système. Le ZIP source générique et les archives GitHub « Source code » demandent Cargo pour compiler le noyau. [Installation depuis les sources](../README.md#installation-et-lancement)

## Contrôler le téléchargement

Comparer l’empreinte SHA-256 du ZIP à la valeur dans le fichier `.zip.sha256` publié à côté de lui. Par exemple, depuis le dossier où se trouvent les deux fichiers sur un Mac Apple Silicon, utiliser la commande suivante.

```sh
shasum -a 256 -c Mailleur-1.0.0-rc12-macOS-arm64.zip.sha256
```

Sur Linux, utiliser `sha256sum -c` avec le nom du fichier de contrôle Linux. Sur Windows, `Get-FileHash .\Mailleur-1.0.0-rc12-Windows-x86_64.zip -Algorithm SHA256` dans PowerShell affiche la valeur à comparer. Le manifeste inclus donne aussi l’empreinte de chaque fichier, noyau compris.

## Refaire une archive sur une autre machine

Depuis le répertoire des sources et avec l’environnement Python du projet activé, compiler sur la plateforme de destination. Exemple pour macOS Apple Silicon. Adapter le nom de sortie pour les autres plateformes.

```sh
cargo test --locked --manifest-path rust_core/Cargo.toml
cargo build --locked --release --manifest-path rust_core/Cargo.toml
python scripts/package_native_release.py --with-native --output dist/Mailleur-1.0.0-rc12-macOS-arm64.zip
python scripts/check_release_archive.py dist/Mailleur-1.0.0-rc12-macOS-arm64.zip
```

La construction vérifie l’identité et la version du noyau. La vérification compare les empreintes du paquet aux fichiers de construction, extrait le contenu dans un dossier neuf, confirme que l’installeur y trouve le binaire livré et exerce le maillage automatique en quadrilatères et en hexaèdres aux ordres 1 et 2. Elle relit les quatre maillages écrits. Le paquet est propre à la plateforme et à ses bibliothèques système.
