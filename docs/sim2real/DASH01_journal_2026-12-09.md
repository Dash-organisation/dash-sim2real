# DASH-01 — Journal du 09/12/2026 : STAND-08 tient debout 20 s sans être touché

Branche `hw/stand08-per-joint-gains` (locale, part de `feat/boot-zero-restore` `a6b6e11`). Robot : Tim,
depuis le terminal (`policy_cli`). Code et analyse : Claude. Politique : Léo-Paul.
Données : [`Logs/DASH01_runs_2026-12-09/`](Logs/DASH01_runs_2026-12-09/) (runs S1–S14, boîte noire de S15, profil workspace du Pi,
figures). Vidéos de S8 à S15, dans l'ordre : IMG_4903 à IMG_4910, dans le même dossier sous le nom `video_S*`
(non versionnées, sur le Mac de Tim seulement).

**En une phrase :** avec des planchers de raideur par moteur et un départ torse droit, STAND-08 **tient debout
20 s, cordes du harnais détendues et sans être touché** (S8, vidéo et log). Sur les huit essais de 20 s, deux
autres tiennent 13 s sans être touchés avant d'être coupés par la lenteur du Pi ; les cinq derniers tombent ou
sont retenus à la main, et le robot s'éteint pendant S15.

**À retenir pour le rapport :** deux limites matérielles, le Raspberry Pi 3B trop lent et les cames qui
bougent : [§6](#6-deux-limites-matérielles-à-mettre-dans-le-rapport).

**À confirmer par Tim :** robot touché ou non pendant S5–S7 (pas de vidéo) ; calibration IMU complète, ou sans
la séquence d'inclinaisons ; tension et alarmes de la batterie après S15.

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
| `7226215` | `policy_cli run` : jusqu'à 20 s (`--seconds`), toujours 10 s par défaut |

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

Positions articulaires de S5–S7, mesure et consigne : [figure](Logs/DASH01_runs_2026-12-09/fig_positions_S5-S7.png).
Index de tous les fichiers : [README du dossier](Logs/DASH01_runs_2026-12-09/README.md).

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

### 4.3 Essais de 20 s (12 h), logs et vidéos

Vidéos calées sur les logs par la chute de S10 (à ≈ 1 s près).

| Run | Vidéo | Tangage au départ | Durée | Touché ? | Ce qu'on voit |
|---|---|---|---|---|---|
| **S8 12:01** | IMG_4903 | − 0,5° | **20 s** | **non** | **tient seul** : − 3,1 à − 1,8° de 5 à 20 s |
| S9 12:02 | IMG_4904 | − 2,5° | 20 s | **oui**, dès ≈ 3 s | part en arrière (− 13,6°), redressé à la main |
| S10 12:03 | IMG_4905 | **+ 3,5°** | 1,9 s | non | **tombe en avant** (+ 14°) ; coupé par la télémétrie (53 ms, limite 50) |
| **S11 12:04** | IMG_4906 | 0,0° | 12,95 s | **non** | stable (− 2,7 à − 1,9° après 5 s) ; **coupé à 89,1 Hz** |
| **S12 12:05** | IMG_4907 | − 0,9° | 12,99 s | **non** | stable (− 3,7 à − 3,0° après 5 s) ; **coupé à 89,7 Hz** |
| S13 12:11 | IMG_4908 | − 0,9° | 20 s | **oui**, dès ≈ 3–4 s | part en arrière, oscille entre − 13,6 et + 8,2° |
| S14 12:12 | IMG_4909 | − 0,6° | 20 s | **oui**, dès ≈ 5 s | part en arrière, oscille entre − 10,3 et + 4,3° |
| S15 12:13 | IMG_4910 | ≈ + 3° | ≈ 14 s | **oui**, dès ≈ 3 s | **le robot s'éteint** (§4.4) |

![Tangage des essais de 20 s](Logs/DASH01_runs_2026-12-09/fig_runs_stand08_20s.png)

![S8, robot non touché pendant 20 s](Logs/DASH01_runs_2026-12-09/frames_S8_20s.jpg)

- **S8 est le résultat du jour.** Les deux cordes pendent et personne n'est en contact avec le robot sur les
  images prises toutes les 0,5 s. Dans S11 et S12, une des cordes paraît plus droite : harnais détendu non certain.
- **S9, S13 et S14 vont au bout des 20 s mais ne comptent pas comme des tenues** : Tim les a retenus.
- **Le départ compte, mais n'explique pas tout.** Départs à − 2,5 et + 3,5° : le robot part en arrière ou en
  avant. Mais S13 et S14 partent comme S8 et S12 (− 0,6 et − 0,9°, mêmes angles codeur à ≈ 0,2° près) et
  partent en arrière. Quelque chose que ni les codeurs ni le tangage de départ ne montrent a donc changé : appui
  des pieds ou jeu des cames (§6.2) sont possibles, non démontrés.

### 4.4 S15 : le robot s'éteint pendant le run

- **Fait :** à ≈ 14 s, le torse bascule d'un coup (vidéo à 24,9 s) et le Pi s'arrête en même temps. La boîte noire
  n'a ni erreur moteur ni arrêt de sécurité. C'est donc **très probablement une coupure d'alimentation de tout le robot**.
- **Courants avant la coupure :** 37 A au total en somme des courants moteur (ce n'est pas le courant batterie),
  rien d'anormal : S13 est monté à 78 A sans couper. Les 2 à 3 dernières secondes n'ont pas été écrites, un
  pic à cet instant n'est donc pas exclu.
- **Cause probable : batterie basse et BMS qui coupe** (hypothèse de Tim), non prouvée sans la tension. Un
  connecteur reste possible. Précédent : run A du 24/11, jamais expliqué.
- **Hypothèse de Tim pour les chutes : moins de force dans les moteurs.** **Les logs ne la confirment pas** : le
  couple mesuré aux cames vaut 98–102 % du couple demandé dans S8 comme dans S14 (couple déduit du courant
  annoncé par les drives). Et S9 et S10 partent déjà, avant S11 et S12 qui tiennent.
- **Avant tout nouveau run debout :** lire tension, %, cellule la plus basse et alarmes dans l'app DALY, vérifier
  les connecteurs, recharger à 50–51 V. Ensuite, noter la tension avant chaque série. À la coupure, plus aucune
  sécurité logicielle n'agit.

## 5. Rythme de la boucle (E5) : toujours ouvert

- S5–S7 : **93,4–93,5 Hz** en moyenne, ≈ 670 ms perdues en 10 s, aux trois quarts par de petits
  dépassements (< 5 ms). Page web arrêtée, pas de sous-tension (`get_throttled` = 0x0).
- **Un blocage unique au départ** coupe les runs courts : 73 ms (S1), 74 ms (S3), 69 ms (S4), 0,01 à
  0,16 s après le départ et hors du calcul de la politique. S5–S7 ne l'ont pas et passent la garde.
- **Ce n'est pas le ramasse-miettes.** `6e09f29` était actif dès S4 (`gc_ms` = 121 dans la boîte noire) et S4 a
  quand même un blocage de 69 ms. Cause toujours inconnue ; aucun trou de plus de 30 ms dans S5–S14.
- La garde à 90 % n'a pas été touchée. Elle juge chaque fenêtre de 100 ticks : **une seule seconde lente
  suffit à couper**, et à 91–95 Hz de rythme normal la marge n'est que de quelques Hz.

## 6. Deux limites matérielles à mettre dans le rapport

Constats de Tim pendant la séance.

### 6.1 Le Raspberry Pi 3B est trop lent → changer de Raspberry Pi

- **Fait :** la loi de commande suppose 100 Hz ; le robot tourne à 91–95 Hz, avec 35–41 % de ticks en retard
  dans S8–S14. **S11 et S12 ont été coupés à 89,1 et 89,7 Hz, juste sous la limite de 90 Hz**, après 13 s.
- **Où part le temps :** un tick prend 7,5–7,8 ms en médiane sur 10 (p90 : 9,0–9,5 ; max : 14–20), dont ≈ 4 ms
  pour la politique, 1,3–1,4 pour le gouverneur de sécurité et 1,1–1,2 pour l'envoi CAN. Il ne reste presque
  rien pour absorber un retard.
- **Décision proposée :** passer à un Pi plus rapide. Le journal du 20/11 (§3.7) le gardait en dernier recours
  et estimait un Pi 4 ou 5 à 2–3 fois plus rapide, **non mesuré**. Depuis, le worker et le plan C ont été faits
  et le rythme reste insuffisant.
- **À vérifier avant :** compatibilité de la carte CAN et du Sense HAT, alimentation, puis le même run avant /
  après. Critère : ≥ 99 Hz et p90 < 10 ms.
- Un Pi plus rapide ne règle pas forcément l'arrêt de S10 (télémétrie), dont la cause n'est pas connue.

### 6.2 Les cames bougent → les fixer

- **Constat :** les cames bougent mécaniquement, ce qui rend la position de départ du robot incertaine.
  Amplitude **non mesurée**.
- **Pourquoi c'est important :** `pose` annonce chaque articulation à ≤ 0,1° de sa cible, mais c'est l'angle
  **du codeur**. Si la came bouge après le codeur, la jambe réelle est ailleurs et le logiciel ne le voit pas.
- **Ce que ça pourrait expliquer** (hypothèse, pas démontré) : le tangage de départ qui varie à angles codeur
  identiques (4,7° le 06/12 ; − 0,1 à + 2,1° dans S4–S7), une partie de l'écart E1 entre robot et simulation
  (H1 et H2 du [dossier du 02/12](DASH01_dossier_sim2real_debout_2026-12-02.md)), et la dispersion entre runs.
- **Décision proposée :** fixer les cames (colle, adhésif ou fixation mécanique, à choisir).
- **Pour avoir un chiffre dans le rapport :** mesurer le jeu de chaque came **avant** et après, moteur tenu en
  position, et le tangage de 3 à 5 déposes à la même pose `pose`.
- **Après fixation : refaire la référence du zéro**, puis Home ; les anciennes valeurs ne seront plus sûres.

## 7. Synthèse

1. **Le robot tient debout 20 s sans être touché, cordes détendues** (S8). C'est une première, mais une seule
   fois sur huit essais ; S11 et S12 tiennent 13 s avant d'être coupés par la lenteur du Pi.
2. Par rapport à STAND-06, deux choses ont changé : **plancher de kp à 125** et **départ torse droit, IMU
   recalibrée**. Les runs du jour ne permettent pas de dire laquelle compte le plus.
3. **Pas encore répétable** : quatre essais sur huit partent nettement en arrière ou en avant, plus S15, retenu
   à la main avant de s'éteindre.
4. Les deux priorités sont matérielles : **un Pi plus rapide et des cames fixées** (§6), après la batterie (§4.4).

## 8. Suite proposée

1. **Batterie et connecteurs d'abord (§4.4).** Tim : répondre aux points du début, archiver les vidéos.
2. **Cames : mesurer le jeu, les fixer, refaire le zéro** (§6.2).
3. **Raspberry Pi : choisir le modèle, vérifier les cartes, comparer avant / après** (§6.1).
4. Répéter ensuite : 5 runs de 20 s, harnais détendu, filmés, tangage de départ noté (entre − 1 et + 1°, roulis
   ≤ 2°). Compter seulement ceux où personne ne touche le robot.
5. Chercher la cause de l'arrêt télémétrie de S10 et du blocage au départ.
6. Léo-Paul : rejouer S8 à S14 dans le jumeau depuis leurs départs mesurés (tient-il à − 0,5°, part-il à + 3,5° ?),
   puis seulement les poussées légères prévues pour la suite de STAND-08.
7. Avant `main` : checklist du `README.md` §8 ; la branche n'est pas poussée, le commit déployé pas tagué.

---

## English summary

**STAND-08 (`stand08_planted_hold_s2`, per-joint kp floors: 125 N·m/rad on cams and thighs, 20 on hip roll) stood
for 20 s untouched, with the harness cords slack** (S8, video and log; pitch −3.1 to −1.8° from 5 s on). Of eight
20 s attempts (S8–S15), two more stood untouched for 13 s until the rate guard cut them at 89.1 and 89.7 Hz (S11,
S12); three reached 20 s only because Tim held the robot (S9, S13, S14); one fell forward (S10); and the robot
switched off during the last one (S15), which was also hand-held. Earlier, three 10 s runs completed (S5–S7, no
video, contact unknown).

Starting at −2.5° or +3.5° of pitch leads to a fall, but S13 and S14 started like S8 and still went backward, so
something the encoders do not show also matters. The shutdown looks like a power loss, probably a low battery
(voltage not recorded). The motors did not lose torque: measured cam torque is 98–102 % of the request in both S8
and S14.

**Two hardware limits for the report:** (1) the Raspberry Pi 3B is too slow (median tick 7.5–7.8 ms of a 10 ms
budget, 35–41 % late ticks), so a faster Pi is proposed; (2) the cams move mechanically, which makes the real
start pose uncertain even when the encoders read within 0.1° of the target. The play is not measured yet.

`policy_cli run` now requires `--standing` or `--hung` and accepts up to 20 s. A ~70 ms stall at the start cut three
short runs; garbage collection is ruled out as its cause. Next: battery and connectors, measure and fix the cams,
a faster Pi, five filmed untouched repeats, and a replay of S8–S14 in the twin.
