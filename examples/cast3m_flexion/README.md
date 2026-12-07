# Flexion d’une poutre sur trois maillages HEX20 dans Cast3M

Sur le même problème de flexion, passer de **5 à 320 hexaèdres quadratiques** ramène l’écart de flèche de **0,0838 % à 0,000635 %**. Cet essai vérifie le passage du mailleur au solveur sur un champ de déplacement non uniforme. Il complète la [traction uniaxiale](../cast3m_pilot/README.md).

## Résultat mesuré

Mailleur 1.0.0rc13, noyau Rust direct, Gmsh 4.15.2 et Cast3M 2026.0 sur macOS Apple Silicon, le 7 décembre 2026. La flèche de référence au bout de la poutre vaut **−0,0607142857 mm**. Les déplacements négatifs correspondent à la direction de la charge.

| Divisions x × y × z | HEX20 | Nœuds | Flèche Cast3M (mm) | Écart relatif (%) | Maillage (s) | Export (s) | Cast3M (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 5 × 1 × 1 | 5 | 68 | −0,0606634 | 0,083812 | 0,089 | 0,190 | 0,402 |
| 10 × 2 × 2 | 40 | 321 | −0,0607098 | 0,007388 | 0,080 | 0,196 | 0,412 |
| 20 × 4 × 4 | 320 | 1 865 | −0,0607139 | 0,000635 | 0,106 | 0,215 | 0,537 |

Chaque ligne correspond à une exécution chronométrée sur le même poste. Le temps de maillage couvre l’appel de génération à l’API, le temps d’export couvre l’écriture UNV et du pont Gibiane. Le temps Cast3M inclut le démarrage du lanceur, la lecture du fichier, l’assemblage, la résolution et les contrôles. Ces durées dépendent du poste et de sa charge. [Mesures et empreintes des fichiers](resultats.json)

## Reproduire le calcul

Installer Mailleur et Cast3M. Depuis la racine du projet, activer l’environnement Python de Mailleur et exécuter la commande suivante avec un dossier de sortie neuf ou vide. Sur le Mac de vérification, le lanceur était `/Applications/Cast3M/bin/castem26`.

```sh
python examples/cast3m_flexion/run_example.py --castem /chemin/vers/castem26 --output output/ma_flexion
```

Le programme régénère les trois maillages en mode automatique. Pour chacun, il exporte le fichier `mesh.unv` en millimètres et crée le jeu de calcul `flexion.dgibi`. Cast3M relit l’UNV, calcule les déplacements avec un cœur et conserve sa sortie dans `grille-1/cast3m.log`, `grille-2/cast3m.log` ou `grille-3/cast3m.log`. Le fichier `resultats.json` regroupe les mesures. Les journaux complets restent dans le répertoire choisi et peuvent contenir des chemins propres au poste. [Programme de l’essai](run_example.py) · [Calcul Gibiane](flexion.dgibi)

Le contrôle exige un maillage accepté par le noyau direct. Dans le fichier relu, Cast3M doit retrouver exclusivement des CU20 dans le domaine, avec les effectifs de faces QUA8 et de nœuds attendus. Le point de mesure doit se situer en (40, 4, 0) mm. La résultante de la charge doit atteindre −100 N et la réaction +100 N dans la direction y. L’écart de flèche doit diminuer à chaque raffinement et passer sous 0,01 % sur la grille fine. Une exécution en échec renvoie un code non nul. Pendant les trois calculs publiés, Cast3M a renvoyé un niveau d’erreur de 0 et la bibliothèque Fortran a signalé `IEEE_INVALID_FLAG`. Cet indicateur figure dans le rapport pour les comparaisons entre installations.

## Géométrie, chargement et référence

Le volume est un parallélépipède de longueur $L=40$ mm suivant x, de hauteur $H=8$ mm suivant y et de largeur $b=4$ mm suivant z. Le matériau élastique isotrope a un module de Young $E=210\,000$ MPa et un coefficient de Poisson $\nu=0$. Ce choix permet de prolonger la solution plane sur toute la largeur en gardant les deux faces latérales libres. L’essai utilise les petites déformations.

On note $s=y-H/2$ l’ordonnée par rapport à la fibre neutre, $c=H/2$ et $I=bH^3/12$. À l’extrémité $x=L$, on applique un cisaillement $t_y(s)=-P(c^2-s^2)/(2I)$ avec $P=100$ N. Le script intègre cette traction contre les huit fonctions de forme de chaque face QUA8 avec une quadrature de Gauss 3 × 3. Les forces nodales ainsi obtenues ont une résultante de −100 N.

À l’extrémité $x=0$, les déplacements transversaux $u_y$ et $u_z$ sont nuls. Le déplacement axial prescrit aux nœuds vaut $u_x=P s(s^2-c^2)/(3EI)$. Cette petite déformation de la section d’appui est nécessaire pour reproduire exactement les conditions de la référence de Timoshenko–Goodier. Un encastrement rigide classique constitue un autre cas mécanique. Les quatre faces longitudinales sont libres.

Dans ces conditions, la solution d’élasticité donne au point de mesure $u_y(L)=-PL(2L^2+H^2)/(6EI)$. Le programme calcule cette valeur à partir des dimensions, du matériau et de la charge, indépendamment de la résolution numérique. L’écart relatif vaut $100\,|u_{\mathrm{EF}}-u_{\mathrm{ref}}|/|u_{\mathrm{ref}}|$. Les déplacements extraits du journal Cast3M ont six chiffres significatifs. [Étude des conditions aux limites de cette solution analytique](https://www.sciencedirect.com/science/article/abs/pii/S0168874X08000140)
