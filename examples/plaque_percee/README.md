# Une plaque STEP percée, du fichier CAO au chargement Cast3M

Le fichier fourni décrit un parallélépipède de 60 × 40 × 8 mm percé d’un cylindre traversant de rayon 6 mm, centré en (26, 18) mm. En mode automatique, Mailleur rc13 reconnaît le trou et construit les hexaèdres quadratiques autour de sa paroi. L’export en millimètres comporte un groupe de faces nommé `ALESAGE`. [Pièce STEP](plaque.step) · [Réglages de génération](projet.json)

## Reproduire sur son poste

Depuis le dossier de Mailleur, dans l’environnement Python du projet, lancer la génération et l’export.

```sh
python -m atelier mesh examples/plaque_percee/projet.json --source examples/plaque_percee/plaque.step -o output/plaque_percee --formats cast3m
```

Copier `examples/plaque_percee/verifier.dgibi` à côté de `output/plaque_percee/exports/mesh.unv`. Depuis ce dernier dossier, exécuter `castem26 verifier.dgibi` avec le lanceur Cast3M installé. Le test utilise `DOMAIN` pour le volume et `ALESAGE` pour imposer à la paroi cylindrique une traction axiale uniforme de 1 N/mm². Le marqueur de réussite est `ALESAGE_MAILLEUR_OK`. [Jeu de données Cast3M](verifier.dgibi)

## Valeurs de vérification

Essai du 7 décembre 2026 avec Mailleur rc13 et Cast3M 2026.0 sur Mac Apple Silicon. Le système est en mm et N. Cast3M relit 144 HEX20 et 240 QUA8 de frontière. Parmi ces faces, 48 forment la paroi de l’alésage.

| Grandeur | Référence géométrique ou mécanique | Valeur affichée par Cast3M |
| --- | ---: | ---: |
| Volume de matière | (60 × 40 − π × 6²) × 8 = 18 295,22 mm³ | 18 299,8 mm³ |
| Aire de la paroi de l’alésage | 2π × 6 × 8 = 301,593 mm² | 301,336 mm² |
| Force axiale totale sur la paroi | traction × aire = 301,593 N | 301,590 N |

Les trois écarts relatifs doivent être inférieurs à 0,1 %. Le chargement démontre que le groupe peut recevoir une condition mécanique après import. Le contrôle qualité natif a relevé zéro élément invalide et un minSICN minimal de 0,2514. Cast3M a terminé au niveau d’erreur 0. Le lanceur Fortran a aussi affiché `IEEE_INVALID_FLAG` à sa fermeture. [Résultat et empreintes des entrées](resultat.json) · [Périmètre de la reconnaissance STEP](../../docs/IMPORTS_NATIFS.md)
