# DASH-01 — Journal du 16/12/2026 : planchers de gains plus hauts sur les cames

Robot : Tim. Analyse et bundle modifié : Claude. Politique : STAND-08 (Léo-Paul), non réentraînée.
Données : [`Logs/DASH01_runs_2026-12-16/`](Logs/DASH01_runs_2026-12-16/) ; boîte noire brute (6 Mo) dans
[`dash-reports/sim2real-logs/DASH01_runs_2026-12-16/`](https://github.com/Dash-organisation/dash-reports/tree/main/sim2real-logs/DASH01_runs_2026-12-16). Les heures sont celles de l'horloge du Pi (23/08).
Tangage = `asin(grav_x)`, négatif = torse en arrière.

**En bref :** sur les trois runs perturbés comparés ici, le robot retrouve des phases calmes avec les planchers
relevés (kp 200, kd 1), et n'en a presque aucune avec les planchers d'origine (kp 125, kd 0,2). Il part encore
une fois loin en arrière (− 9,1°). Le kp et le kd ont changé ensemble : l'effet ne peut pas être attribué au kp seul.

## 1. Essais de l'après-midi avec le bundle d'origine

17 lancements de `stand08_planted_hold_s2_best_3284663`, entre 12:48 et 13:25 :

- 4 runs vont au bout (un de 10 s, trois de 20 s) ;
- 9 sont coupés par la garde de rythme, car la boucle tourne à ≈ 90 Hz au lieu de 100 ;
- 4 ne démarrent pas, l'approche n'ayant pas convergé.

Le robot partait souvent en arrière. Ces runs ne sont pas analysés un par un ici.

## 2. Modification testée

`stand08_kpcam200_kdcam1.npz` est le même réseau avec deux planchers relevés, sur les cames seulement :

| Plancher des cames | Origine | Modifié |
|---|---|---|
| kp min (N·m/rad) | 125 | **200** |
| kd min (N·m·s/rad) | 0,2 | **1** |

À observations égales, les positions demandées sont identiques. La politique d'origine passe beaucoup de temps
sur ses planchers : les relever augmente la raideur et l'amortissement réellement appliqués.

## 3. Comparaison des trois runs

| Run | Log | Bundle | Durée | Boucle |
|---|---|---|---|---|
| A | `132533` | origine | 20 s | 92,8 Hz |
| B | `135159` | modifié | 20 s | 92,5 Hz |
| C | `135241` | modifié | 20 s | 94,1 Hz |

![Tangage et couple des cames des runs A, B et C](Logs/DASH01_runs_2026-12-16/fig_kp125_kp200.png)

*En vert : phases calmes d'au moins 0,5 s (tangage lissé sur 0,5 s variant de moins de 1 °/s). Couple : moyenne gauche/droite.*

| Mesure, après les 2 premières secondes | A (kp 125) | B (kp 200) | C (kp 200) |
|---|---|---|---|
| Temps calme | 14 % | **35 %** | **48 %** |
| Plus longue phase calme | 0,5 s | **2,5 s** | **2,3 s** |
| Vitesse médiane entre − 4 et − 2° (négatif = recule) | − 1,4 °/s | **− 0,6 °/s** | **− 0,7 °/s** |
| Tangage min / max | − 4,8 / + 6,1° | − 9,1 / + 4,6° | − 6,0 / + 3,2° |
| Écart-type du tangage | 2,6° | 2,5° | 2,0° |

- **A, kp 125.** Le torse recule, est ramené brusquement vers l'avant, puis recule de nouveau, pendant tout le
  run. Il ne se stabilise jamais plus d'une demi-seconde.
- **B, kp 200.** Le robot se stabilise vers − 1,3° de 3 à 6 s, puis vers − 2,4° après deux perturbations. À partir
  de 12,5 s il recule jusqu'à − 9,1°, avant un retour brusque vers l'avant à 16 s.
- **C, kp 200.** Après les quatre secousses entre 5,6 et 10,2 s, le tangage est revenu à moins de 1° de sa valeur
  de départ une seconde plus tard. Le robot tient ensuite près de − 5,5° pendant 2 s, avec 24 N·m par came.

## 4. Limites de la comparaison

- **Kp et kd ont changé en même temps.** Pour isoler le kp, il faut un run à kp 200 avec kd 0,2.
- **Les perturbations ne sont ni mesurées ni identiques.** Celles de C sont plus brèves que celles de A. Les
  logs ne disent pas si un retour vers l'avant vient du robot, d'une main ou du harnais, en particulier à 16 s dans B
  et à 18,5 s dans C.
- **Un run contre deux.** L'amplitude du tangage ne départage pas les bundles : B va plus loin en arrière que A.
- **Le bundle d'origine peut aussi être calme :** `131655` l'est 84 % du temps autour de − 0,5°, jusqu'à sa coupure à 16 s.

## 5. Texte pour le rapport

> Les gains minimaux des cames ont été relevés de 125 à 200 N·m/rad (raideur) et de 0,2 à 1 N·m·s/rad
> (amortissement), sans réentraîner la politique. Sur trois essais perturbés de 20 s, le robot est resté calme
> 35 % et 48 % du temps avec les nouveaux gains, contre 14 % avec les gains d'origine, et sa dérive vers l'arrière entre
> − 4 et − 2° était environ deux fois plus lente. Un recul de 9° a encore été observé. Ces essais suggèrent
> un meilleur maintien, mais leur nombre, les perturbations non contrôlées et le changement simultané des deux gains
> ne permettent pas d'attribuer l'effet à la seule raideur.

## 6. Suite

1. À confirmer par Tim : que A est bien le run perturbé visé, et à quels moments le robot a été poussé ou retenu dans A, B et C.
2. Répéter en alternant trois bundles (origine ; kp 200 et kd 0,2 ; kp 200 et kd 1), avec la même poussée, en filmant.
3. Réentraîner avec des poussées, des départs penchés en arrière et les planchers retenus (Léo-Paul).

Figure et chiffres du §3 : [`make_figure_kp125_kp200.py`](Logs/DASH01_runs_2026-12-16/make_figure_kp125_kp200.py).
