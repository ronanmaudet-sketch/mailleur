# Essayer un maillage hexaédrique dans Cast3M

Le cas d’essai est un prisme pentagonal dont le sommet est décalé par rapport à la base. Mailleur rc12 découpe sa section en **5 blocs** et construit **60 hexaèdres à 20 nœuds**. Les blocs se raccordent par des nœuds partagés. Le maillage complet contient **417 nœuds**.

![Même prisme vu sous le même angle, géométrie STEP à gauche et maillage quadratique à droite](step-vers-hexaedres.png)

## Ouvrir le maillage fourni

Ce premier essai demande seulement une installation de Cast3M. Extraire le [petit ZIP d’essai](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc12/Mailleur-1.0.0-rc12-essai-Cast3M.zip) et ouvrir un terminal dans le dossier où se trouvent `mesh.unv` et `verifier.dgibi`. Avec le téléchargement complet de Mailleur, ces deux fichiers se trouvent dans `atelier_mailleur/docs/essai_cast3m`. Depuis le dossier des deux fichiers, exécuter la commande suivante.

```sh
castem26 verifier.dgibi
```

Adapter `castem26` au nom ou au chemin du lanceur installé. Sur le Mac de l’essai, la commande complète est `/Applications/Cast3M/bin/castem26 verifier.dgibi`. Le répertoire de travail doit contenir `mesh.unv`. Le script lance l’opérateur `LIRE 'UNV'`, retrouve le groupe du domaine et celui de sa frontière, puis affiche le bilan attendu.

```text
NOEUDS=417
HEXA20=60
DOMAINE=60
QUA8=100
FRONTIERE=100
IMPORT_MAILLEUR_OK
```

Les 100 quadrilatères à huit nœuds décrivent la frontière du solide. Les coordonnées du fichier UNV sont en millimètres. Ces effectifs ont été relus dans **Cast3M 2026.0 sur Mac Apple Silicon le 28 novembre 2026**, avec un niveau d’erreur final de zéro. Le journal a aussi affiché le drapeau Fortran `IEEE_INVALID_FLAG`. Son origine reste à éclaircir. Pour un essai mécanique avec une comparaison analytique, utiliser le [cas de traction](../../examples/cast3m_pilot/README.md).

## Refaire le maillage depuis la pièce STEP

Installer Mailleur rc12 et activer son environnement Python. Depuis la racine du projet, cette commande charge la pièce, génère les cellules et écrit les fichiers MSH et Cast3M dans `output/pentagone/exports`. [Installation](../../README.md#installation-et-lancement) · [Pièce STEP](../../examples/extrusion_pentagonale.step) · [Réglages de la pièce](../../examples/extrusion_pentagonale.json)

```sh
python -m atelier mesh examples/extrusion_pentagonale.json --source examples/extrusion_pentagonale.step -o output/pentagone --formats msh,cast3m
cd output/pentagone/exports
castem26 ../../../docs/essai_cast3m/verifier.dgibi
```

Le second import doit retrouver les mêmes effectifs. Le fichier `mesh.msh` permet aussi d’inspecter la grille dans Gmsh. L’illustration utilise les faces de la géométrie STEP et les quadrilatères extérieurs relus dans le MSH calculé.

**Ton essai a-t-il abouti sur ton poste ?** Indique ton système, ta version de Cast3M et le dernier message affiché. Tu peux signaler une réussite aussi bien qu’une étape qui pose problème. [Donner mon retour sur l’essai Cast3M](https://github.com/ronanmaudet-sketch/mailleur/issues/new?template=retour_cast3m.yml)
