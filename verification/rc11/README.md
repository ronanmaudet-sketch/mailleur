# Mailleur direct 1.0.0rc11 sur le Mac M3

La rc11 introduit trois évolutions par rapport à la [rc10](../rc10/README.md). Les suites locales ont réussi sur Apple Silicon avec **222 tests Python et 145 tests Rust**, tous exécutés. Cette fiche et ses relevés accompagnent la version candidate locale. Les anciens supports de présentation décrivent la rc10.

## Partir d’une extrusion STEP

La commande suivante importe le fichier STEP de démonstration, génère le maillage automatique en Rust et écrit deux formats.

```sh
python -m atelier mesh examples/extrusion_pentagonale.json --source examples/extrusion_pentagonale.step -o output/pentagone --formats msh,vtu
```

Le pentagone extrudé en oblique donne **5 blocs, 60 HEX20 et 417 nœuds**, pour un volume de **46,5 mm³**. Les tests relisent les cellules, vérifient le partage des nœuds de coins et des milieux d’arêtes entre éléments et comparent la frontière du maillage aux faces de surface exportées. Les sections à quatre côtés utilisent un seul bloc. Le générateur traite les sections strictement convexes de 3 à 32 côtés, planes, à arêtes droites et extrudées par translation. Les trous importés, surfaces courbes, sections concaves et assemblages demandent encore une autre décomposition. Les trois STEP de la présentation (vis, bielle et pièce Schenkel) sont lus puis refusés en hexaèdres. [Guide des imports](../../docs/IMPORTS_NATIFS.md) · [Trois pièces publiques et réglages exacts](pieces_STEP_publiques.json) · [Tests des interfaces et des refus](../../tests/test_step_extrusion.py)

## Accélérer les calculs en conservant le diagnostic

Le noyau conserve les deux contrôles de chaque cellule, organise l’accès aux nœuds et calcule les informations de localisation lorsqu’elles sont nécessaires. L’API évite de charger en mémoire l’aperçu graphique destiné au bureau. Le comparatif alterne les versions sur le même poste avec douze mesures par version et par cas après échauffement. Sur le bloc régulier de 4 608 HEX20, le temps médian de l’API passe de **337,32 à 313,20 ms**. La validation native passe de **107,80 à 104,12 ms** et le pic des allocations du client Python de **12,57 à 0,61 Mo**. Sur le bloc à trois faces protégées, le temps médian de l’API diminue aussi, tandis que le 95e percentile de la phase native de validation monte de 112,94 à 121,47 ms sur cette série. La plaque à progression 1,4 conserve ses douze cellules sous le seuil. Après retour à une grille uniforme, les 48 quadrilatères passent le contrôle. Le bilan donne séparément le temps total de l’API, le temps natif de validation, les temps de fin de distribution et le pic d’allocations Python. [Chiffres avant et après](validation/resultats.md) · [Méthode et comparaison des fichiers relus](validation/README.md)

## Entraîner et éprouver le modèle sur des pièces inédites

Le profil `direct_quad_hex_extended` comprend **150 pièces de 15 familles**, dont 70 pour l’entraînement, 40 pour la validation et 40 pour le test final. Chaque pièce donne lieu à quatre essais. Les observations conservent les réglages et motifs de refus, y compris sur les formes hors du domaine. Les poids du modèle et la liste des géométries sont fournis. Une politique de référence choisie sur l’entraînement sert de comparaison. Sur le jeu de test, les deux classements atteignent 17 pièces acceptées sur 40 avec un budget maximal de deux tentatives. **Le classement neuronal reste désactivé** au vu de sa validation. Le temps humain de préparation reste à mesurer sur site. [Familles, scores, modèle et observations](apprentissage/README.md)

## Vérification physique dans Cast3M 2026.0

L’éprouvette de 2 × 1 × 1 mm peut maintenant entrer par le STEP ou par la primitive paramétrée. Dans les deux cas le maillage est exporté en UNV. Le solveur compare déplacements, contraintes, efforts, groupes et effectifs aux valeurs attendues. [Exécuter le cas ou les essais du corpus](../../examples/cast3m_pilot/README.md) · [Résultats des deux entrées et suites de tests](integration.json)

Les dix extrusions trapézoïdales du jeu de test ont aussi une solution analytique en traction suivant l’épaisseur. Chaque réglage accepté est rejoué dans Cast3M. **Les 40 calculs ont réussi.** Huit grandeurs contrôlent les trois champs de déplacement, le déplacement axial maximal, les bornes de la contrainte axiale, la charge et la réaction. Ce cas de déformation uniforme vérifie toute la chaîne pour une famille donnée. La précision sur une pièce en flexion ou avec une concentration de contraintes, le temps de préparation d’un opérateur et l’usage sur un autre poste restent à qualifier avant la mise en service. [Comparaisons par géométrie et réglage](traction_corpus.json)

Cast3M termine les deux essais de l’éprouvette et les quarante calculs du corpus avec un niveau d’erreur nul. Son journal signale aussi le drapeau Fortran `IEEE_INVALID_FLAG`. La cause du drapeau reste à identifier avec l’équipe du solveur. Les écarts nodaux aux trois déplacements analytiques sont au plus de 1,98 × 10⁻¹⁷ mm sur les dix pièces du corpus.
