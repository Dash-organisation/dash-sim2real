# DASH-01 — Journal du 09/12/2026 : STAND-08 tourne 10 s au sol, trois fois de suite

Branche `hw/stand08-per-joint-gains` (locale, part de `feat/boot-zero-restore` `a6b6e11`). Robot : Tim,
depuis le terminal (`policy_cli`). Code et analyse : Claude. Politique : Léo-Paul.
Données : [`Logs/DASH01_runs_2026-12-09/`](Logs/DASH01_runs_2026-12-09/) (7 runs, profil workspace du Pi, figure).

**En une phrase :** avec des planchers de raideur par moteur et un départ torse droit, STAND-08 fait
trois runs complets de 10 s au sol, dont un (S6) **immobile à ± 0,2° pendant les 5 dernières
secondes** ; les deux autres dérivent en arrière, et la boucle reste à 93 Hz.

**À confirmer par Tim** (pas visible dans les logs) : harnais détendu et robot non touché pendant S5–S7 ?
calibration IMU complète, ou sans la séquence d'inclinaisons ? correctif `6e09f29` déployé avant S4 ?
Tant que le premier point n'est pas confirmé, on écrit « 10 s au sol », pas « tient seul ».

---

## 1. La politique

`stand08_planted_hold_s2_best_3284663.npz` (run `stand08_planted_hold_s2`, job Izar 3284663, meilleur
point à 22 118 400 pas). Sur le jeu de test : 94/96 tenues de 30 s en simulation, sans poussée.

- **Nouveau : un plancher de kp par moteur**, 20 N·m/rad pour les abductions et **125 pour les cames et
  les cuisses** (20 partout avant). C'est la réponse à la cuisse gauche relâchée de STAND-06 (journal du 06/12, §4.3).
- Pose de départ presque égale à Home : cames 51,43 / 51,08°, cuisses 8,98 / 8,47° (G / D).
- Le fichier reçu et celui de `train/stand08-sim2real` ont un sha256 différent : seule la compression
  change, poids et métadonnées sont identiques. Le bundle du repo est utilisé.
- **Workspace (E8)** : la pose de repos échoue dans les profils du repo (− 8,9° et − 12°) mais a
  **+ 6,6°** de marge dans le profil actif du Pi, `xshape_sans_protege_genoux` (consigne : + 3,7°). Ce
  profil est maintenant versionné avec les logs.

## 2. Code

| Commit | Contenu |
|---|---|
| `a4bf5fa` | kp / kd min et max par moteur (patch de Léo-Paul, `e429d87`) ; les anciens bundles marchent toujours |
| `6280774` | le bundle STAND-08 |
| `7021cb0` | `policy_cli run` exige **`--standing`** ou **`--hung`** (§3) |
| `6e09f29` | pas de ramasse-miettes Python pendant un run, `keepalive` léger (§5) |

Tests hors ligne : 729 réussis, 7 échecs, tous déjà présents avant ces changements. Répétition `--mock` de
STAND-08 et STAND-06 faite avec `a4bf5fa`.

## 3. Debout ou suspendu : le daemon pouvait se tromper

Avant un run, le daemon pesait le robot par le couple des cames : au-dessus de 5 N·m (≈ 2,7 A),
« debout » ; en dessous, « suspendu », et il amenait les jambes à la pose avec **kp 40, trop peu pour
porter le robot**.

Près de Home, les cames d'un robot debout peuvent être presque déchargées (06/12 : − 0,5 / + 0,3 A). Le
09/12, à la pose de STAND-08, elles donnaient 1,5 / 0,1 A (état du harnais non noté) : le daemon aurait choisi kp 40.

Décision de Tim : l'opérateur le dit dans la commande.
- `--standing` : départ direct sur la politique, quel que soit le couple des cames. La pose doit toujours
  être à ≤ 1° de celle de la politique. En fin de run normale, le robot garde sa pose (SET_POS, `MANUAL`).
- `--hung` : pieds déchargés. **Jamais avec le robot sur ses pieds.**
- La web UI n'a pas changé : elle choisit toujours selon le couple.

## 4. Les runs

Heures = horloge du Pi. Tangage = `asin(grav_x)`, **négatif = torse en arrière**.

| Run | Conditions | Tangage départ → fin | Durée | Fin |
|---|---|---|---|---|
| S0 10:53 | départ « suspendu » | — | 0 s | l'approche kp 40 n'arrive pas à la pose |
| S1 10:55 | sur le stand | − 7,1 → − 7,3° | 1,5 s | garde de rythme (84 Hz) |
| S2 10:57 | sur le stand | − 7,5 → − 7,5° | 5 s | durée max |
| S3 11:17 | **au sol**, départ penché (roulis + 4,0°) | − 6,1 → **− 9,2°** | 1,1 s | garde de rythme (88 Hz) |
| S4 11:38 | au sol, torse droit | + 2,1 → + 4,4° | 1,1 s | garde de rythme (89,7 Hz) |
| **S5 11:39** | au sol, torse droit | + 1,6 → − 3,2° | **10 s** | durée max, pose tenue |
| **S6 11:40** | au sol, torse droit | + 1,0 → **− 0,8°** | **10 s** | durée max, pose tenue |
| **S7 11:41** | au sol, torse droit | − 0,1 → − 5,1° | **10 s** | durée max, pose tenue |

S1 et S2 ne disent rien de l'équilibre : cames à ≈ 1 N·m, c'est le stand qui portait. Entre S3 et S4, l'IMU,
qui avait bougé sur le robot, a été recalibrée (date du déplacement inconnue) : **les angles de S1–S3 sont
donc douteux**, pas leur évolution.

![Tangage, raideur et couple des cames](Logs/DASH01_runs_2026-12-09/fig_runs_stand08_sol.png)

### 4.1 Ce qui marche

- **S6 est un vrai équilibre** : de 5 à 10 s, tangage entre − 1,0 et − 0,5°, roulis ≈ + 0,2°, vitesse du
  torse ≈ 0,3 °/s. Les cames portent 8 N·m de chaque côté, presque symétriques.
- **Plus de cuisse relâchée** : kp des cuisses ≥ 127 dans S5–S7, gauche et droite à quelques N·m/rad
  près (20 contre ≈ 200 avec STAND-06).
- Roulis entre − 0,7 et + 0,8° dans S5–S7. Températures ≤ 48 °C.

### 4.2 Ce qui reste fragile

- **Dérive en arrière.** S5 est calme jusqu'à 6 s puis recule d'environ 1 °/s, et bouge encore à la fin. S7
  finit à − 5,1° avec 28 N·m sur la came gauche et 16 sur la droite. Seul S6 s'est stabilisé près de 0°.
- **S7 : deux retours brusques vers l'avant** (3,6–4,0 s et 5,6–6,0 s, de 2,5 et 3°), absents de S5 et S6.
  Main, harnais ou correction de la politique : à trancher avec Tim ou une vidéo.
- **La politique vit sur ses planchers** : après 2 s, les abductions sont à 20 et les cames à 125–143. C'est
  le plancher qui garde les cames raides, pas un choix de la politique.
- Le point d'arrivée varie (− 0,8, − 3,2, − 5,1°) pour des départs à 1,7° les uns des autres.
- Pas de poussée à l'entraînement : **ne pas pousser le robot, garder le harnais.**

## 5. Rythme de la boucle (E5) : toujours ouvert

- S5–S7 : **93,4–93,5 Hz** en moyenne, ≈ 670 ms perdues en 10 s, aux trois quarts par de petits
  dépassements (< 5 ms). Page web arrêtée, pas de sous-tension (`get_throttled` = 0x0).
- **Un blocage unique au départ** coupe les runs courts : 73 ms (S1), 74 ms (S3), 69 ms (S4), 0,01 à
  0,16 s après le départ et hors du calcul de la politique. S5–S7 ne l'ont pas et passent la garde.
- Hypothèse : le ramasse-miettes. `6e09f29` le déplace avant le run, mais **S4 a encore le blocage** : soit le
  correctif n'était pas déployé, soit l'hypothèse est fausse. À lire sur le Pi :
  `cat ~/deploy_backups/history.log`, et `gc_ms` dans les événements `policy.done` de `events.jsonl`.
- La garde à 90 % n'a pas été touchée.

## 6. Synthèse

1. **Premiers runs complets de 10 s au sol avec un équilibre immobile** (S6). STAND-06 n'en avait aucun : son
   seul run de 10 s du 06/12 était retenu à la main.
2. Deux changements coïncident avec ce résultat : **plancher de kp à 125** et **départ torse droit, IMU
   recalibrée**. Les runs du jour ne permettent pas de dire lequel compte le plus.
3. Il reste une dérive en arrière, variable d'un run à l'autre, et un rythme de 93 Hz.

## 7. Suite proposée

1. Tim : répondre aux trois points du début, ajouter les vidéos s'il y en a.
2. Répéter : 5 runs de 10 s, harnais détendu, filmés, tangage de départ noté (entre − 2 et + 3°, roulis
   ≤ 2°). Compter ceux qui finissent à moins de 2° du départ. Ne pas allonger les runs avant.
3. Rythme : vérifier le déploiement de `6e09f29`, puis chercher le blocage du départ et les petits dépassements.
4. Léo-Paul : rejouer S5–S7 dans le jumeau depuis leurs départs mesurés (la dérive en arrière y est-elle ?),
   puis seulement les poussées légères prévues pour la suite de STAND-08.
5. Avant `main` : checklist du `README.md` §8 ; la branche n'est pas poussée, le commit déployé pas tagué.

---

## English summary

STAND-08 (`stand08_planted_hold_s2`, per-joint kp floors: 125 N·m/rad on cams and thighs, 20 on hip roll)
completed three 10 s runs in a row on the ground (S5–S7), each ending in a held pose. S6 settled into a
static equilibrium: pitch within −1.0 to −0.5° over the last 5 s, torso rate about 0.3 °/s, 8 N·m on each
cam. S5 and S7 drift backward (to −3.2° and −5.1°). Whether the harness was slack and the robot untouched is
still to be confirmed by Tim, so this is not yet claimed as unassisted standing. The thigh release of
STAND-06 is gone, but the policy sits on its stiffness floors after 2 s. An earlier ground run started at −6°
and was falling backward when the rate guard cut it; the IMU had been moved and was recalibrated afterwards.
`policy_cli run` now requires `--standing` or `--hung`, because the cam-torque test can take a standing robot
for a hung one near Home. The loop still averages 93 Hz, and a single ~70 ms stall at the start cut three
runs; the garbage-collector fix (`6e09f29`) is not confirmed. Next: five filmed repeats, the stall, and a
replay of S5–S7 in the twin.
