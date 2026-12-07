# Vérifier un maillage hexaédrique dans Cast3M

Le prisme de cet essai a une section pentagonale, avec une face supérieure décalée par rapport à la base. Mailleur découpe sa section en cinq blocs et extrude **60 hexaèdres à 20 nœuds (HEX20)**. Le maillage complet contient **417 nœuds** partagés par les blocs.

![Géométrie STEP à gauche et frontière quadratique du maillage à droite](step-vers-hexaedres.png)

## A. Ouvrir le maillage fourni

Il suffit d’avoir Cast3M installé. Pour mesurer le temps d’un premier essai, lancez le chronomètre au clic sur le ZIP. Extrayez les fichiers puis ouvrez un terminal dans le dossier contenant `mesh.unv` et `verifier.dgibi`. [Télécharger le kit seul](https://github.com/ronanmaudet-sketch/mailleur/releases/download/v1.0.0-rc13/Mailleur-1.0.0-rc13-essai-Cast3M.zip)

```sh
castem26 verifier.dgibi
```

Le petit kit contient aussi la géométrie `extrusion_pentagonale.step` et ses réglages JSON. Utilisez le nom ou le chemin de votre lanceur. Sur le Mac de l’essai, la commande est `/Applications/Cast3M/bin/castem26 verifier.dgibi`. Le script lit l’UNV en millimètres et contrôle le solide et sa frontière. Arrêtez le chronomètre au message de réussite ou à la première étape où vous devez abandonner.

```text
NOEUDS=417
HEXA20=60
DOMAINE=60
QUA8=100
FRONTIERE=100
IMPORT_MAILLEUR_OK
```

Les 100 quadrilatères à huit nœuds décrivent la frontière. Le 28 novembre 2026, Cast3M 2026.0 sur Mac Apple Silicon a relu ces effectifs avec un niveau d’erreur final de zéro. Le journal a également affiché le drapeau Fortran `IEEE_INVALID_FLAG`, dont l’origine reste à éclaircir. [Essai mécanique de traction avec référence analytique](../../examples/cast3m_pilot/README.md)

## B. Régénérer le maillage depuis la pièce STEP

Redémarrez le chronomètre en commençant cette étape. Téléchargez l’application pour votre système et installez-la. Si elle est déjà installée, indiquez-le dans votre retour. Ouvrez un terminal dans le dossier `atelier_mailleur` contenant `examples` et activez l’environnement Python avec `source .venv/bin/activate` (macOS/Linux) ou `.venv\Scripts\activate.bat` (Windows, Invite de commandes). [Installation](../../README.md#installation-et-lancement) · [Prisme STEP](../../examples/extrusion_pentagonale.step) · [Réglages](../../examples/extrusion_pentagonale.json)

```sh
python -m atelier mesh examples/extrusion_pentagonale.json --source examples/extrusion_pentagonale.step -o output/pentagone --formats msh,cast3m
cd output/pentagone/exports
castem26 ../../../docs/essai_cast3m/verifier.dgibi
```

Le dernier appel lit le `mesh.unv` que vous venez de produire. Arrêtez le chronomètre au résultat ou au blocage. Pour une réussite complète, le journal doit donner les mêmes effectifs et `IMPORT_MAILLEUR_OK`. Vous pouvez aussi ouvrir `mesh.msh` dans Gmsh.

## Transmettre le résultat

Une réponse dès l’étape A est utile. Copiez ces lignes dans une réponse à la personne qui vous a invité, ou utilisez le [formulaire public GitHub](https://github.com/ronanmaudet-sketch/mailleur/issues/new?template=retour_cast3m.yml).

```text
Système et versions de Cast3M / Mailleur =
A — Lecture du maillage fourni (réussi / bloqué / non tenté) =
Temps A en minutes =
B — Génération depuis le STEP et relecture (réussi / bloqué / non tenté) =
Temps B en minutes et installation de Mailleur comprise (oui / non) =
Première difficulté ou dernier message utile =
```

Si vous organisez l’essai sur trois postes, vous pouvez télécharger l’invitation et tenir une fiche de suivi en local. [Invitation à transférer](INVITATION.txt) · [Feuille de suivi pour trois essais](SUIVI.md)
