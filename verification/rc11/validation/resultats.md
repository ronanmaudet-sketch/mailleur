# Résultats mesurés sur le poste d’essai

12 mesures par version et par cas, un fil de maillage. Les temps A correspondent à la rc10 et les temps B à la rc11.

| Cas | API médiane A → B (ms) | Validation médiane A → B (ms) | API P95 A → B (ms) |
| --- | ---: | ---: | ---: |
| Bloc régulier | 337,32 → 313,20 | 107,80 → 104,12 | 352,16 → 327,06 |
| Bloc à trois faces protégées | 345,17 → 317,96 | 109,90 → 108,44 | 355,36 → 332,09 |
| Plaque refusée | 53,29 → 52,45 | 0,31 → 0,28 | 53,86 → 54,02 |
| Plaque corrigée | 54,28 → 53,88 | 0,28 → 0,27 | 61,54 → 59,13 |

Sur le bloc régulier de 4 608 HEX20, le pic des allocations Python pendant l’appel API passe de 12,57 à 0,61 Mo. Cette mesure distincte exclut le processus Rust et sa bibliothèque Gmsh.

Le volume à trois zones compte 813 éléments protégés et 960 cellules sous le seuil indicatif de 0,8. La plaque à progression 1,4 est refusée avec 12 cellules sur 48 sous le seuil de 0,65. La cellule 73 est retrouvée dans les deux versions. Après correction, 0 cellule sous le seuil et 173 nœuds relus dans le VTU.

Les décisions et les rapports qualité coïncident pour les quatre projets. Pour les maillages acceptés, les groupes, les coordonnées, les connectivités et les aperçus coïncident également. Le P95 décrit le petit échantillon mesuré et peut augmenter sur certaines séries. Le chronométrage exclut le calcul physique.

[Détail des contrôles et empreintes](resultats.json) · [Observations individuelles](observations.csv)
