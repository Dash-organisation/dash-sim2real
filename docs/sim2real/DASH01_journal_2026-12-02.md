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
