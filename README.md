# Atelier Mailleur

Mailleur transforme des extrusions STEP compatibles en maillages pour le calcul par éléments finis. En mode automatique, son noyau Rust construit des quadrilatères en 2D et des hexaèdres en 3D, d’ordre 2 par défaut. Le même noyau sert à l’interface de bureau, à la ligne de commande et à l’API Python. [Géométries prises en charge](docs/IMPORTS_NATIFS.md) · [Formats pour les solveurs](docs/FORMATS.md)

![Prisme pentagonal importé depuis un STEP, puis maillé en cinq blocs hexaédriques](docs/essai_cast3m/step-vers-hexaedres.png)

## Essayer le résultat dans Cast3M

**Vous avez déjà Cast3M ?** Téléchargez le kit seul, extrayez-le et ouvrez un terminal dans le dossier contenant `mesh.unv`. [Télécharger le kit Cast3M](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-essai-Cast3M.zip)

```sh
castem26 verifier.dgibi
```

Utilisez le nom de votre lanceur Cast3M. Le résultat attendu pour le prisme ci-dessus est **60 hexaèdres à 20 nœuds, 417 nœuds et le message `IMPORT_MAILLEUR_OK`**. Pour vérifier toute la chaîne sur votre poste, le deuxième essai repart de la pièce STEP. [Suivre les deux essais](docs/essai_cast3m/README.md) · [Transmettre un retour](https://github.com/ronanmaudet-sketch/mailleur/issues/new?template=retour_cast3m.yml)

## Installation et lancement

Les archives de la préversion **1.0.0rc13** contiennent le noyau compilé. Choisissez celle de votre poste. [Windows x64](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-Windows-x86_64.zip) · [Mac Apple Silicon](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-macOS-arm64.zip) · [Mac Intel](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-macOS-x86_64.zip) · [Linux x64](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-Linux-x86_64.zip)

Installez Python 3.11, 3.12 ou 3.13, extrayez le ZIP et ouvrez le lanceur de votre système dans le dossier `atelier_mailleur`. Une connexion Internet est nécessaire au premier lancement. Pour compiler depuis les sources, installez aussi Rust avec Cargo et lancez `python3 scripts/install.py` (Windows : `py -3.12 scripts/install.py`). [Guide d’installation et de vérification](docs/TELECHARGEMENTS.md)

## Documentation et résultats

- **Générer et exporter** — [API Python et exemples](docs/API_ET_COUPLAGE_SOLVEURS.md) · [Architecture](docs/ARCHITECTURE.md) · [Limites](docs/LIMITES.md)
- **Mailler une plaque percée depuis un STEP** — Le cas de référence produit 144 HEX20. Les 48 faces quadratiques de l’alésage forment un groupe sur lequel on peut appliquer un chargement dans Cast3M. [Pièce, commande et vérifications](examples/plaque_percee/README.md)
- **Vérifier le calcul dans Cast3M** — Comparez la flèche d’une poutre en flexion sur trois maillages de 5, 40 et 320 HEX20. [Poutre en flexion](examples/cast3m_flexion/README.md) · [Traction avec référence analytique](examples/cast3m_pilot/README.md)
- **Comprendre l’apprentissage** — [Recherche et validation des recettes](docs/APPRENTISSAGE_CONTINU.md) · [Corpus de 150 configurations, modèle et résultats](verification/rc11/apprentissage/README.md)
- **Contribuer** — [Mesures et historique des versions](docs/HISTORIQUE.md) · [Proposer une amélioration](https://github.com/ronanmaudet-sketch/mailleur/issues) · [Licence GPLv3 ou ultérieure](LICENSE)

## English quick start

Mailleur generates structured quadrilateral and hexahedral finite-element meshes from supported geometries, including compatible STEP extrusions. Quadratic elements are the default. To try the pentagonal prism with an existing Cast3M installation, extract the demo ZIP and run `castem26 verifier.dgibi` from the directory containing `mesh.unv`. Expect **60 HEX20 elements, 417 nodes and `IMPORT_MAILLEUR_OK`**. To generate the mesh yourself, download the package for your operating system above and follow the STEP example. [Perforated STEP plate](examples/plaque_percee/README.md) · [Beam bending on three meshes](examples/cast3m_flexion/README.md) · [Download the Cast3M demo](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-essai-Cast3M.zip) · [STEP file and commands](docs/essai_cast3m/README.md) · [Share your result](https://github.com/ronanmaudet-sketch/mailleur/issues/new?template=retour_cast3m.yml)
