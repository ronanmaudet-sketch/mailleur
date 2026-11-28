# Validation du maillage et coût de l’API

La rc11 continue à demander à Gmsh le minSICN et le minimum du déterminant jacobien de chaque cellule du domaine. Le profil préalable du bloc régulier de 4 608 HEX20 sur Mac M3 a donné, sur un appel instrumenté de la rc10, environ 96 ms pour le déterminant et 5,5 ms pour le minSICN. L’algorithme natif de Gmsh reste le principal poste du contrôle. [Calcul des deux indicateurs dans Gmsh 4.15.2](https://gitlab.onelab.info/gmsh/gmsh/-/blob/gmsh_4_15_2/src/common/gmsh.cpp)

Le contrôle parcourt toujours la connectivité de chaque cellule. Il accède directement aux identifiants de nœuds denses et conserve une table pour les numérotations éparses. Il calcule les boîtes englobantes quand une zone critique comporte une marge, puis les centres des cellules retenues pour illustrer les défauts. Le client Python de calcul laisse l’aperçu graphique sur disque. Le bureau continue à le charger pour l’affichage.

Les temps médians, le 95e percentile et la mesure de mémoire du poste sont dans le [résumé des quatre cas](resultats.md).

## Reproduire la comparaison

Préparer deux dossiers de sources et compiler les deux noyaux en mode release, avec le même compilateur et les mêmes dépendances. La référence est la rc10 publiée, révision `e006d5a9df27738048bb8d1363ffbac43f5e7975`. Depuis les sources de la rc11, exécuter la commande ci-dessous avec l’environnement Python du projet. Adapter les chemins des sources et des deux exécutables.

```sh
python verification/rc11/validation/comparer.py \
  --avant ../atelier-rc10 --noyau-avant ../atelier-rc10/rust_core/target/release/mailleur-core \
  --apres . --noyau-apres rust_core/target/release/mailleur-core \
  --repetitions 12 --sortie verification_locale/validation
```

Deux processus Python isolent les versions de l’API. La commande alterne leur ordre de passage, utilise un fil pour le maillage et garde une génération d’échauffement par cas et version hors des douze mesures. Les appels sont séquentiels. Le chronomètre API s’arrête au retour ou au refus de la demande. Le chronomètre de validation vient du rapport Rust et inclut aussi la préparation de l’aperçu. L’export du témoin corrigé et les relectures indépendantes des MSH et du VTU se déroulent après la mesure. La mesure de mémoire Python utilise `tracemalloc` lors d’un appel distinct sur le bloc régulier.

Pour détecter une régression, le script compare sur chaque appel le rapport qualité complet, dont les décisions, les centres des défauts, les identifiants, les zones et les motifs de refus. Il relit aussi les coordonnées et les connectivités des fichiers acceptés, puis compare les aperçus enregistrés. Les empreintes des noyaux et des résultats figurent dans le [relevé JSON](resultats.json). Les observations, dont l’échauffement numéroté 0, sont dans le [fichier CSV](observations.csv).
