# DASH-01 — Journal du 02/12/2026 : 🏠 Home va à la pose d'équilibre du 30/11

Branche `hw/home-equilibrium-pose` (partie de `main` @ `ff44d09`). **Code seulement : rien n'est
déployé sur le Pi, aucun moteur n'a bougé.**

## 1. Ce qui change

Avant : 🏠 Home (en SET_POS comme en MIT hold) allait à `STAND_POSE_DEG`, la pose debout **du modèle**
(export v8 : cames 55,47 / 55,25°, cuisses 17,11 / 16,84°). Sur le robot, cette pose tombe en arrière.

Maintenant : 🏠 Home va à **`HOME_POSE_DEG`**, la pose d'équilibre trouvée au curseur bassin le 30/11
(bilan du 30/11 §2, journal du 30/11 §5.15–5.16) :

| | abd G | came G | cuisse G | abd D | came D | cuisse D |
|---|---|---|---|---|---|---|
| `HOME_POSE_DEG` (deg normalisés) | − 25,0 | **50,90** | **8,71** | − 25,0 | **50,68** | **8,45** |
| ancienne cible Home (`STAND_POSE_DEG`) | − 25,0 | 55,47 | 17,11 | − 25,0 | 55,25 | 16,84 |

- **Valeurs = les cibles envoyées le 30/11** (capture
  `Logs/DASH01_bassin_2026-11-30/pelvis_20260823_021359_+54mm.json`, `target.*`, arrondies à 0,01°),
  **pas les positions mesurées**. En MIT kp 300 / kd 1 le robot s'était affaissé de ≈ 1° aux cames
  (mesuré 49,77 / 49,95°) et ≈ 0,1° aux cuisses. Envoyer les mêmes cibles reproduit la pose du 30/11.
- **En SET_POS**, la boucle du drive est plus raide que MIT kp 300 : le robot devrait s'affaisser
  moins et finir un peu plus près des cibles (cames ≈ 1° plus hautes que le 30/11). Pas encore essayé.
- Même mouvement guidé, même vitesse (20 °/s par défaut), en SET_POS ou en MIT selon la case « MIT
  hold » : seule la loi au drive change.
- La pose tombe à **0,11°** de l'entrée **+ 78 mm** de la table du curseur bassin (`pelvis_lut.json`),
  cohérent avec le « ≈ + 79 mm » du bilan du 30/11.

## 2. Ce qui suit la nouvelle pose, et ce qui ne bouge pas

Suivent `HOME_POSE_DEG` (via `daemon._stand_pose()`) :
- 🏠 Home et le maintien debout après Home ;
- les **trims articulaires** et les **trims CdG** (ils décalent maintenant la nouvelle pose) ;
- ⚖ **Balance** (régule autour de la nouvelle pose ; il démarre après un Home comme avant).

Ne bougent pas — `STAND_POSE_DEG` reste la pose du modèle :
- **le zéro de calibration** (`calibration.ZERO_POSE_DEG`) : on calibre toujours dans la pose debout
  du modèle, rien à refaire ;
- **`deploy_map.json`** (offset = − signe × `STAND_POSE_DEG`) : les politiques ne voient aucun
  changement ;
- **le 0 mm du curseur bassin** (choix de Tim, 02/12) : la table a été calculée autour de la pose du
  modèle, ses mm et ses prédictions (CdG, courants) restent donc justes ;
- « Pose politique » (`default_motor_pos` du bundle) : inchangé.

## 3. Curseur bassin après Home

- Après Home, le robot est à **≈ + 78 mm** sur la table. Curseur inactif : l'UI place le curseur à
  cette valeur (`start_mm` dans l'état) et affiche « the robot is at +78 mm on the table ».
- Le premier mouvement **part de + 78 mm**, pas de 0 (sinon le premier clic aurait ramené le bassin
  78 mm en arrière).
- Le point de départ est l'entrée de la table la plus proche de la **pose commandée** (pas de la
  mesurée, pour que l'affaissement ne décale pas le départ) ; la pose **mesurée** doit rester à 4° de
  cette entrée sur chaque articulation, sinon refus (« not on the pelvis table … press 🏠 Home »).
- ⚠ **« Back to 0 » va à la pose du modèle**, ≈ 78 mm en arrière de Home (table : CdG ≈ 48 mm
  derrière le milieu de la semelle ; le jumeau à gains figés y tombe). Pour revenir à la pose d'équilibre :
  🏠 Home, ou le curseur à + 78.

## 4. Fichiers

| Fichier | Changement |
|---|---|
| `controller/deploy/stand_pose.py` | nouvelle constante `HOME_POSE_DEG`, avec sa provenance |
| `controller/fixed_gait/webui/daemon.py` | `_stand_pose()` part de `HOME_POSE_DEG` ; nouveau `_model_stand_targets()` (base du curseur) ; `_pelvis_start()` / `_pelvis_start_now()` (départ du curseur) ; `start_mm` dans l'état publié |
| `controller/fixed_gait/webui/static/app.js`, `index.html` | curseur placé à `start_mm` quand inactif ; infobulles Home et curseur |
| `controller/fixed_gait/webui/README.md` | lignes Home et Pelvis |
| tests `test_stand_pose`, `test_pelvis`, `test_joint_trim`, `test_balance` | Home = `HOME_POSE_DEG` ; reprise du curseur à + 78 mm ; zéro de calibration inchangé |

Tests hors ligne (`controller/fixed_gait/webui/tests`, `controller/deploy/tests`) : 632 OK, mêmes 7
échecs connus que `main` (`test_policy_run` ×4, `test_golden` ×2, `test_blackbox` ×1), plus
`test_pose_anchor` une fois, flaky (vert 3/3 relancé seul).

## 5. Pour revenir en arrière

Une ligne : dans `daemon._stand_pose()`, remplacer `HOME_POSE_DEG` par `STAND_POSE_DEG`. Ou changer
les six valeurs de `HOME_POSE_DEG` dans `controller/deploy/stand_pose.py` si une meilleure pose est
trouvée (penser à `test_home_pose_is_the_2026_11_30_equilibrium` et au test « + 78 mm »).

## 6. Reste à faire (sur le robot, opérateur présent)

1. Déployer (`deploy_to_pi.sh --check`, puis le déploiement, robot en LIMP) — **pas fait**.
2. Robot dans le harnais : 🏠 Home en **SET_POS**, vérifier l'arrivée et la pose ; poser au sol,
   torse à l'inclinomètre.
3. Idem en **MIT hold kp 300 / kd 1** : on doit retrouver la pose du 30/11 (cames ≈ 49,8°).
4. Vérifier que le curseur bassin affiche + 78 mm et qu'un pas de ± 2 mm part bien de là.
5. Checklist niveaux 2–3 du README §8 avant de fusionner dans `main`.

## 7. Après-midi : Home validé sur le robot, premier essai de STAND-06

- **Home** validé sur le robot par Tim, en SET_POS et en MIT ; curseur bassin à + 78 mm. Fusionné
  dans `main` (PR #3, `aa17418`) et déployé.
- **STAND-06** (`stand06_xshape_measured_fwd_best.npz`, Léo-Paul, déjà sur `main` depuis `ff44d09`) :
  hash conforme au STATUS, répétition `--mock` OK (531 ticks). Lancé avec `policy_cli` :
  - armement refusé tant que la case MIT hold restait cochée (un départ debout part du maintien
    SET_POS) ; décochée robot suspendu, puis « Pose politique » ;
  - essai suspendu : garde de rythme (85 Hz) après 1,5 s ;
  - **run 1, au sol : le robot tombe en arrière**, came gauche emballée (8 610 ERPM) → LIMP après 2,4 s ;
  - run 2 : tenu à la main par Tim, 10 s.
- Analyse (logs `Logs/DASH01_stand06_2026-12-02/`) : angles articulaires à ≤ 0,08° de la pose de la
  politique, IMU identique à la référence de la sim ; mais à la passation les cames portent le couple
  de la sim (15–17 N·m, 8–9 A) au lieu des 4,3–5,6 A qui tenaient le robot le 30/11. Cause : **aux
  mêmes angles codeur, le jumeau a le torse à − 2,9° là où le robot est à plat** (préflight de
  STAND-06, déjà vu sur la pose A le 30/11).
- **Décision (Tim)** : ne plus entraîner avant d'avoir tout défini. Tout est posé dans
  [`DASH01_dossier_sim2real_debout_2026-12-02.md`](DASH01_dossier_sim2real_debout_2026-12-02.md) :
  la chaîne maillon par maillon, les écarts ouverts E1–E10, les tests T1–T5 et les portes avant le
  prochain entraînement.

## 8. Soir : le zéro des drives survit-il à une coupure du 48 V ? (branche `feat/boot-zero-restore`)

**Question.** À chaque coupure du 48 V il faut refaire le wizard « Set zero ». Le repo affirme que
les drives « re-randomisent » leur origine (`controller/deploy/README.md` §2,
`jointmap.invalidate()`), mais personne ne l'avait mesuré. But : retrouver le zéro au démarrage,
robot posé sur une cale, sans refaire le wizard.

**Ce que fait le wizard aujourd'hui.** Il n'envoie **aucun** SET_ORIGIN (introuvable dans tout le
repo). Il stocke côté Pi un offset et un signe par moteur dans `webui/data/session_calibration.json`
(`calibration.Calibration.set_zero`) : `norm = signe × (brut − offset)`.

**Outil.** `controller/tools/boot_probe.py` (lecture seule : n'envoie que SET_CURRENT 0, refuse de
tourner si la web UI ou un autre programme est sur le bus) ajoute une ligne par moteur à
`webui/data/boot_probe/boot_probe.csv` sur le Pi ; `tools/boot_probe_analyze.py` compare les essais.
Tous les angles ci-dessous sont dans le repère **brut drive** (sortie du moteur, après le réducteur).

### 8.1 Mesures (série retenue)

| Essai | Ce qui a été fait | Résultat |
|---|---|---|
| Z (2 coupures) | robot immobile, jambes bloquées | les 6 moteurs identiques au 0,1° |
| ZB | right.cam tourné « d'environ 10° de jambe », moteur éteint | right.cam + 80,4° ; jambe gauche identique |
| ZR (moteurs **allumés**) | jambe droite ramenée d'environ 10° | right.cam − 14,1°, right.thigh + 14,7° → ~1,4° moteur par degré de jambe |
| M (1 coupure) | right.cam tourné à la main moteur éteint, le reste non touché | voir ci-dessous |

Essai M, delta avant/après la coupure :

| moteur | delta | lecture |
|---|---|---|
| right.thigh (non touché) | − 44,8° | − 1 × 45, résidu 0,2° |
| left.cam (non touché) | + 135,0° | + 3 × 45, résidu 0,0° |
| left.thigh (non touché) | − 179,9° | − 4 × 45, résidu 0,1° |
| right.cam (tourné) | − 11,2° | compatible avec un mouvement réel de − 11,2 ± k × 45 |
| right.abd, left.abd | + 0,1°, 0,0° | pas de saut |

### 8.2 Ce qu'on a compris

- **AKE90-8 (cames, cuisses) : un seul codeur, absolu sur un tour, côté rotor** (avant le réducteur
  8:1). Le manuel CubeMars V3.2.0 le confirme : carte AK80-4830-1C-A4, codeur « inner-loop » 21 bits
  « single-loop absolute » ; le codeur côté sortie n'existe que sur les modèles double codeur.
- Un tour de rotor = **45° en sortie**. Allumée, la drive compte les tours et la position est juste.
  Au boot elle connaît la position **exacte dans le secteur de 45°** (les « minutes »), mais elle peut
  se tromper de secteur (l'« heure ») : l'essai M donne des sauts multiples exacts de 45° à 0,2° près.
- Robot immobile pendant la coupure : aucun saut (série Z).
- **Conséquence : une cale suffit.** Si la cale place chaque moteur à ± 5° (au moteur) d'une pose de
  référence, on ramène l'écart dans [− 22,5° ; + 22,5°] et on retrouve le bon secteur. La précision
  finale est celle du codeur (0,1° avec la trame 0x29), pas celle de la cale. Limite théorique :
  ± 22,5° au moteur, ≈ ± 16° à la jambe.
- **AK60-39 (abd)** : jamais de saut observé, mais jamais tournés moteur éteint. Secteur de 9,2° →
  une cale à ± 5° ne suffirait pas. Décision de Tim : on ne s'en occupe pas pour l'instant.
- L'angle brut du codeur n'est lisible que par le port série (UART, commande « Get the motor
  parameters »), pas par le CAN. Le CAN offre une trame optionnelle 0x2A (int32, 0,01°) activable
  par la commande 16, qui écrit en flash : non activée.
- SET_ORIGIN (commande 5) : `0` = origine temporaire, `1` = permanente (sauvegardée) ; utile
  seulement avec un codeur côté sortie. Pas envoyé.

### 8.3 Réserves

- Les tout premiers essais (écartés de la série retenue parce que les jambes avaient bougé) avaient
  aussi donné deux sauts **non** multiples de 45° (+ 114,5°, − 39,2°). La restauration doit donc
  vérifier chaque moteur et renvoyer au wizard si le résidu dépasse la tolérance de la cale.
- ZB (+ 80,4° pour ~ 14° estimés) n'est pas cohérent avec le modèle au degré près ; le mouvement
  était estimé à l'œil.
- Rien dans les manuels ne dit ce que la drive fait au démarrage : le modèle « secteur de 45° »
  vient des mesures, pas du constructeur.
- Changement de moteur, de carte, de firmware ou nouvelle identification du codeur : la référence
  n'est plus valable.

### 8.4 Process retenu (validé par Tim)

1. **Référence, une fois** (à refaire si le robot change de forme) : robot posé sur les cales. On
   associe la lecture du codeur de chaque moteur à un angle **connu dans le repère de la policy**.
   Idéalement la cale tient le robot exactement dans la pose du modèle (`STAND_POSE_DEG`, le 0 de la
   policy), réglée au rapporteur. On sait alors que, dans le secteur de 45° où se trouve le rotor à
   l'allumage, on est à la pose de référence.
2. **À chaque allumage** : on remet les cales et on appuie sur un bouton (« Set ref »). Le logiciel
   calcule de combien de secteurs de 45° chaque moteur s'est trompé, vérifie que l'écart restant
   correspond bien à la cale (sinon refus et wizard), et restaure le zéro.
3. **Tant que le robot reste allumé**, la drive compte les tours : on peut enlever les cales, on sait
   où est la référence et à quelle distance on en est. Une nouvelle coupure du 48 V oblige à
   refaire l'étape 2.
4. **Ensuite, séparément** : trouver empiriquement la pose où le robot tient debout (c'est déjà
   `HOME_POSE_DEG`, 30/11). Avec une référence juste, l'écart entre cette pose et celle du modèle
   mesure les vrais écarts sim/réel (centre de masse, géométrie) au lieu d'une erreur de
   calibration. Une policy RL vise la pose sur laquelle elle a été entraînée : pour qu'elle tienne
   une autre pose, il faut l'entraîner ou corriger le jumeau (dossier STAND-06).

Point clé : tout repose sur la justesse de l'association de l'étape 1. Une référence fausse de 2°
décale toutes les poses de 2°, pour toujours et sans alarme.

### 8.5 Suite

Plan d'implémentation, écrit pour qu'un agent puisse le faire seul :
[`DASH01_plan_boot_zero_restore_2026-12-02.md`](DASH01_plan_boot_zero_restore_2026-12-02.md).
Ménage git fait le 02/12 : branches locales déjà fusionnées dans `main` supprimées
(`hw/Kd_validation`, `hw/home-equilibrium-pose`, `hw/mit_bench`, `train/scitas-guide`,
`twin/measured-com`) ; le reste est dans le plan, §8.
