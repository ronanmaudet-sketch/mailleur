# Apprentissage rc11 sur quinze familles de pièces

Le moteur direct a évalué 150 configurations paramétriques, chacune avec quatre tailles de maille. La campagne utilise 80 pièces en quadrilatères QUAD8 et 70 pièces en hexaèdres HEX20. Le réseau apprend à classer les réglages avant le maillage. La qualité de chaque maillage est ensuite calculée par le moteur.

| Partition | Familles, dix variantes par famille | Cas |
| --- | --- | ---: |
| Entraînement | Rectangle, boîte compacte, plaque trapézoïdale, bloc à perçage centré, barre élancée, bande à progression de taille, plaque à deux trous | 70 |
| Validation | Tôle mince, plaque en parallélogramme, plaque à perçage excentré, plaque concave en L | 40 |
| Test final | Extrusion trapézoïdale, plaque à grand perçage centré, bloc percé avec bord étroit, volume à deux trous | 40 |

Une pièce et ses quatre variantes de maillage restent ensemble. Le script vérifie la partition de chaque famille et l’absence de géométrie répétée, y compris après avoir ignoré l’épaisseur des pièces planes. Les jeux explorent plusieurs variantes des mêmes principes géométriques. Ils permettent de juger un pilote sur blocs paramétriques.

## Décision sur les poids

Le classement fixe choisit ses quatre réglages par score moyen sur les 70 pièces d’entraînement. Sa première taille est 85 % de la taille nominale. Le modèle entraîné utilise 128 entrées, 32 neurones dans la couche cachée et 4 161 paramètres. L’entraînement a effectué huit passages. La validation a retenu des poids mis à jour par les gradients. Le test est évalué à la fin. Le fichier des poids occupe 125 299 octets. Le score de forme combine qualité minimale et moyenne, nombre et sévérité des mauvaises mailles. Une stratégie refusée reçoit zéro.

| Partition | Acceptés au premier essai, référence / réseau | Acceptés après au plus deux essais, référence / réseau | Reprises, référence / réseau | Score moyen au premier essai, référence / réseau |
| --- | ---: | ---: | ---: | ---: |
| Validation, 40 cas | 20 / 20 | 20 / 20 | 20 / 20 | 0,439180 / 0,431347 |
| Test final, 40 cas | 17 / 17 | 17 / 17 | 23 / 23 | 0,386950 / 0,385552 |

Le réseau n’améliore ni les reprises ni le score de validation. **Son classement est désactivé dans les poids livrés.** Les 40 cas de test comprennent 10 solides à deux trous, hors du domaine des primitives directes, et 10 blocs percés à faible ligament dont aucun réglage n’a satisfait les exigences qualité. Les 10 extrusions trapézoïdales et 7 des 10 plaques à grand trou ont obtenu un maillage accepté. Les paramètres et les décisions sont accessibles pièce par pièce dans les observations.

## Résultats vérifiables

Les 750 appels au moteur comprennent 150 inspections et 600 tentatives de génération. Les 479 fichiers de maillage produits ont été relus pour vérifier le type et le nombre des éléments. Parmi eux, 316 respectent les seuils et 163 sont refusés pour qualité insuffisante. Les 121 autres tentatives ont échoué avant écriture du maillage. Ce total comprend 120 refus de topologie attendus et un échec de rattachement de la courbe du trou sur une plaque excentrée. Au total, 80 des 150 pièces ont au moins un réglage accepté.

La comparaison rejoue les quatre candidats déjà mesurés pour chaque pièce. Chaque politique s’arrête au premier succès ou après deux essais. Les durées du bilan additionnent les temps enregistrés pour les candidats retenus dans cet ordre, écriture locale comprise. En utilisation interactive, la commande `learn` sur une pièce poursuit sa propre recherche suivant son budget. Son temps complet et le temps de préparation humaine restent à mesurer sur le poste de l’utilisateur. L’inspection initiale, le classement et le solveur sont exclus du temps cumulé. La cible de l’apprentissage est la qualité géométrique. Toute conclusion sur les erreurs de déplacement ou de contrainte relève d’une vérification physique dédiée.

- [Bilan numérique, empreinte du noyau, répartition détaillée et mesures par politique](bilan.json)
- [Observations compressées, une ligne JSON par pièce avec le projet, les quatre réglages, les caractéristiques, les décisions et les durées](observations.jsonl.gz)
- [Poids entraînés en JSON, partageables avec le bilan](modele.json)
- [Protocole d’utilisation et de reprise](../../../docs/CORPUS_ET_LANGAGES.md)

Depuis la racine du dépôt, avec l’environnement du projet et le binaire rc11 installé, cette commande recrée les trois fichiers dans un dossier neuf. Les maillages intermédiaires restent dans un dossier temporaire jusqu’à leur relecture. Les géométries et les réglages sont déterministes avec la graine fournie. Les durées et les dates varient d’une exécution à l’autre.

```sh
python scripts/validate_extended_corpus.py --output output/pilote_150_cas
```
