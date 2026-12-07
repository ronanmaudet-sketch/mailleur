# Historique des moteurs et des essais

Les dates, machines, corpus et temps de calcul figurent dans les rapports de la version mesurée. La lignée directe publique utilise le noyau Rust de l’Atelier Mailleur depuis la rc10.

| Version | Travaux et preuves disponibles |
| --- | --- |
| rc13 directe | Plaque STEP à un perçage cylindrique traversant, groupe de faces de l’alésage dans Cast3M et poutre en flexion sur trois finesses de maillage. [Plaque percée](../examples/plaque_percee/README.md) · [Flexion](../examples/cast3m_flexion/README.md) · [Essai sur poste indépendant](essai_cast3m/README.md) |
| rc12 directe | Grilles structurées, appels successifs à l’API, exports groupés, mémoire des recettes et adaptation conforme. [Périmètre et mesures de la rc12](OPTIMISATIONS_RC12.md) |
| rc11 directe | Extrusions STEP convexes dont le prisme pentagonal oblique, mesures sur Mac M3, traction Cast3M et corpus de 150 cas. [Résultats de la rc11](../verification/rc11/README.md) |
| rc10 directe | Première publication du moteur direct, essais de maillage et premier corpus QUAD/HEX de 32 configurations. [Vérifications rc10](../verification/rc10/README.md) · [Corpus et modèle](../verification/direct_quad_hex/corpus/README.md) |
| rc9 publique | Ancienne méthode par subdivision. [Code et mesures de la rc9](https://github.com/ronanmaudet-sketch/mailleur/tree/v1.0.0-rc9) |
| rc5 et rc6 amont de l’Atelier | Comparaisons initiales des coûts, blocs directs, API et campagnes d’apprentissage. [Notes d’origine](../NOUVEAUTES.md) · [Optimisations rc5](OPTIMISATIONS_RC5.md) · [Évolutions rc6](EVOLUTIONS_RC6.md) · [Validation de l’époque](VALIDATION.md) |

L’ancienne page d’accueil intégrale conserve le détail des essais Linux des rc5 et rc6, des parcours d’interface et des indications de dépannage à la date de cette révision. [Lire la page archivée](https://github.com/ronanmaudet-sketch/mailleur/blob/9c0bbe9194a158428e7959d341adc356ba51bc3f/README.md) · [Consulter les versions publiées](https://github.com/ronanmaudet-sketch/mailleur/releases)
