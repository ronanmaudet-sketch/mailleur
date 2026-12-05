# Optimisations de Mailleur rc12

La rc12 intègre les changements de l’archive `Atelier_Mailleur_Rust_Python_rc7.zip` du 28 novembre 2026 dans la lignée publique de Mailleur. Le portage applique les différences entre les archives amont rc6 et rc7 au code public rc11. L’empreinte SHA-256 de l’archive rc7 utilisée est `304635fd343383fb0a25217a593d103b245a33f873006bf8e24a562f1a7e19d4`. La numérotation publique suit celle de GitHub.

| Parcours | Changement en rc12 |
| --- | --- |
| Construction des grilles | Calcul direct des indices de nœuds et des frontières externes des grilles QUAD et HEX compatibles. L’ordre 2 reste généré directement. Les anneaux et certaines géométries utilisent le parcours direct générique. |
| Relances par l’API | Le client Python conserve un processus Rust et le runtime Gmsh. Chaque opération repart d’un modèle géométrique reconstruit avec les options réinitialisées. L’aperçu graphique et les copies de réouverture sont facultatifs. |
| Contrôles de qualité | L’index spatial présélectionne des éléments pour les petites zones à marge. Les contrôles finaux appliquent les mêmes critères aux candidats. |
| Exports groupés | Le paquet prépare le maillage une fois, puis applique les contrôles propres à chaque format écrit. Un export en mètres utilise directement les coordonnées natives. |
| Apprentissage | Chaque essai est inscrit dans le journal. Des exemples d’entraînement identiques évitent un nouveau calcul du modèle. En mode `reuse_if_admissible`, une recette exacte est rejouée et contrôlée avant d’être acceptée. |
| Adaptation | Sur les plaques rectangulaires et boîtes compatibles, le noyau ajoute des plans de grille dans les intervalles touchés. Les plans traversent le bloc pour conserver des nœuds communs entre les cellules. Le projet résultant mémorise les positions normalisées dans `mesh.structured.knots`. |

Le parcours automatique et l’apprentissage restent limités aux quadrilatères en 2D et aux hexaèdres en 3D. La reconnaissance des extrusions STEP développée dans la rc11 et les formats solveurs appartiennent à cette même version intégrée. Le raffinement ciblé décrit ici s’applique aux primitives compatibles. Sa précision physique dépend des indicateurs renvoyés par le solveur.

## Utiliser les nouveaux réglages

Utiliser `with MeshingClient("output/script") as client` pour enchaîner les calculs et libérer le processus Rust à la sortie du bloc. Le réglage `persistent=False` ouvre un processus par appel. Pour mémoriser le résultat d’une nouvelle recherche, appeler `client.learn(project)`. Pour autoriser l’arrêt après le recalcul d’une recette connue et jugée admissible, appeler `client.learn(project, mode="reuse_if_admissible")`. [Référence de l’API](API_ET_COUPLAGE_SOLVEURS.md)

Les rapports consignent les durées des phases exécutées et la politique d’artefacts. Les mesures réalisées sur la lignée amont comparent rc6 à rc7 sous Linux. Pour comparer rc11 et rc12, exécuter le [banc des relances](../scripts/benchmark_worker_rc7.py) et celui des [exports groupés](../scripts/benchmark_exports_rc7.py) sur les mêmes entrées et la même machine. Le [pilote du modèle rc11](../verification/rc11/apprentissage/README.md) documente ses propres données et résultats.

Sur Mac Apple Silicon, sept répétitions du paquet de sept formats, avec relectures et création de l’archive, donnent une médiane de 36,9 à 22,6 ms pour 48 QUAD8 et de 83,8 à 42,4 ms pour 72 HEX20 entre rc11 et rc12. Les deux versions ont lu les mêmes maillages. Le banc a retrouvé les mêmes groupes, les mêmes manifestes et la même copie MSH. Ces durées concernent deux petits cas sans génération de maillage ni calcul mécanique.

Le cas d’adaptation passe de 100 à 121 quadrilatères et de 1 000 à 1 331 hexaèdres. Les quatre variantes d’ordre 2 passent les contrôles de qualité. Le script vérifie aussi qu’une cible déjà atteinte ne déclenche pas une nouvelle génération et qu’un indicateur attaché à un autre maillage est refusé. [Reproduire l’essai d’adaptation](../scripts/validate_adaptation_rc7.py)
