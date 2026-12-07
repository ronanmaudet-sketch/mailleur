# Convertir un document SOLIDWORKS en STEP

La passerelle s’exécute séparément de Mailleur. Elle ouvre une pièce
`.sldprt` ou un assemblage `.sldasm` dans SOLIDWORKS et lui demande d’écrire
un fichier `.step` ou `.stp`. Le STEP peut ensuite être transféré sur le Mac
et ouvert sur la page Géométrie de Mailleur.

Depuis le dossier du projet, sur un poste Windows équipé de SOLIDWORKS avec
licence, exécuter Windows PowerShell 64 bits en mode STA. Placer la pièce ou
l’assemblage et ses références dans des dossiers accessibles à SOLIDWORKS.
Choisir un nouveau fichier de destination.

```powershell
powershell.exe -NoProfile -STA -File .\scripts\converters\solidworks_to_step.ps1 `
  -InputPath 'C:\Pieces\support.sldasm' -OutputPath 'C:\Echanges\support.step'
```

L’option `-Configuration 'NomExact'` choisit la configuration de la pièce ou
de l’assemblage. Les composants supprimés dans la configuration provoquent un
refus par défaut. L’option `-AllowSuppressedComponents` autorise leur exclusion.
Une référence manquante ou un avertissement à l’ouverture doit être examiné.
Le script retourne un rapport JSON avec le résultat, la configuration et les codes
du logiciel. Le code de sortie zéro indique la création du STEP.

## Générer des hexaèdres depuis un STEP

Dans l’interface, choisir **Importer une pièce CAO**, charger le STEP ou le STP et sélectionner le mode **Volume** et la famille **Automatique**. Le même parcours existe en ligne de commande. Cette pièce de démonstration est un prisme pentagonal de 46,5 mm³ dont la section supérieure est décalée de 1 mm en X et de 0,5 mm en Y pour 3 mm de hauteur. [Pièce STEP](../examples/extrusion_pentagonale.step) · [Réglages](../examples/extrusion_pentagonale.json)

```sh
python -m atelier mesh examples/extrusion_pentagonale.json --source examples/extrusion_pentagonale.step -o output/step_pentagone --formats msh,vtu
```

Pour un prisme sans trou, le parcours direct reconnaît un solide unique extrudé par translation, même oblique. Ses deux sections doivent être identiques, strictement convexes, d’un seul contour, avec 3 à 32 arêtes droites. Toutes les faces doivent être des plans reconnus par OpenCASCADE. Le noyau vérifie les boucles et leurs incidences, la correspondance des sommets par translation et le volume reconstruit face au volume CAO. La reconnaissance précède le changement d’unité afin de conserver les types analytiques des faces. Les unités et les transformations du projet s’appliquent ensuite au maillage.

- Avec une section quadrilatérale, le noyau construit un seul bloc. Les trois divisions et progressions de grille sont réglables séparément.
- Pour les autres sections, le noyau relie le centre de la section aux milieux des arêtes, puis extrude les quadrilatères obtenus. Chaque côté donne un bloc. Ces blocs partagent les mêmes identifiants de nœuds, y compris à l’ordre 2. Pour les réglages explicites, choisir `nx = ny` et `rx = ry` afin de raccorder les interfaces. Les divisions et la progression le long de l’extrusion restent indépendantes.
- L’exemple comporte cinq blocs. Avec `[2, 2, 3]`, chaque bloc comporte douze HEX20, soit soixante éléments. Le rapport enregistre la direction d’extrusion, les deux faces terminales de la source, le nombre de côtés, le découpage et les indicateurs de qualité sous `generation.step_extrusion`, `generation.blocks` et `quality`.

## Plaque STEP à un alésage traversant

La rc13 reconnaît également une plaque rectangulaire d’épaisseur constante percée d’un cylindre normal aux grandes faces. Le perçage peut être décentré, à condition de rester entièrement à l’intérieur du rectangle. La pièce peut être orientée librement dans le STEP. Le noyau vérifie les six faces planes, la paroi cylindrique, les deux cercles entiers de même rayon, la position des deux centres, l’aire de la paroi et le volume du solide. [Pièce et essai Cast3M](../examples/plaque_percee/README.md)

Le moteur construit quatre secteurs autour du perçage. Les divisions du projet se lisent dans l’ordre radial, angulaire par secteur, puis dans l’épaisseur. L’exemple utilise `[3, 6, 2]` et produit 144 HEX20. Les nœuds de la paroi, y compris les nœuds au milieu des arêtes à l’ordre 2, suivent le cylindre. Le groupe de faces `ALESAGE` contient les 48 quadrilatères à huit nœuds de la paroi. Il conserve son nom dans le fichier UNV destiné à Cast3M. Le rapport donne le rayon, le centre dans le repère de la section et le numéro de la face cylindrique d’origine sous `generation.step_extrusion.bore`.

Un cylindre décrit par plusieurs faces, des cercles divisés en arcs, un trou borgne, un trou incliné, plusieurs trous, un congé, une cavité ou un assemblage demandent un autre découpage. Une surface analytique décrite en splines peut aussi être refusée. Sur la paroi cylindrique, la couture propre au fichier CAO peut tomber entre deux lignes de la grille. Le rapport indique les éventuels sommets de couture non échantillonnés. Pour charger le perçage dans Cast3M, utiliser le groupe surfacique `ALESAGE`. Les géométries hors de ce périmètre restent accessibles à l’inspection.

## Vérification de la passerelle

Le script `scripts/converters/test_solidworks_bridge.ps1` exerce neuf scénarios
de conversion avec une application simulée. Il couvre notamment la détection
d’une session occupée, les composants supprimés, la vérification du fichier de
sortie et la protection d’une destination existante. Les neuf scénarios ont réussi
sur le Mac arm64 le 19 novembre 2026 avec PowerShell 7.6.6. Le contrôle GitHub sous
Windows l’exécute à chaque mise à jour. L’essai avec un véritable poste
SOLIDWORKS et ses licences reste à effectuer. L’objectif 2020 et ultérieur
demande des essais sur les versions et assemblages des équipes concernées.

Les deux scripts PowerShell proviennent de la [révision publique précédant le
passage au moteur direct](https://github.com/ronanmaudet-sketch/mailleur/tree/942fe77c00022b9c254ef02d54865ae42a37e9a6/scripts/converters).
