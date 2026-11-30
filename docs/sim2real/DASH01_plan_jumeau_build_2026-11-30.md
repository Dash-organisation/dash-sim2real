# DASH-01 — Plan d'exécution : construire le plant mesuré (jumeau v2)

Rédigé le 30/11/2026 pour Claude Code (exécution) et Tim (relecture). Contexte et mesures :
`DASH01_journal_2026-11-30.md` §5.9–5.13 ; plan général : `DASH01_plan_jumeau_2026-11-30.md`.

> **Statut : exécuté le 30/11/2026** (branche `twin/measured-com`). Résultat : `BalanceRL/model/stand_xshape_measured.xml`, **le plant debout à utiliser désormais**. V1–V4, V6, V7 passent ; V5 non (le plant tient sur sa pose debout à kp 500) : journal §5.14.

> **À Claude Code.** Travail hors robot uniquement : pas de connexion au Pi, aucun moteur. Avant
> toute lecture de code, `graphify query "<question>"` depuis `Dash-01/` (règle du `CLAUDE.md`).
> Branche : `twin/measured-com`, partie de `hw/mit_bench`. Petits commits, un par étape.
> **Ne pas écraser** `BalanceRL/model/stand_xshape.xml` ni `report/data/standing03/mass-transfer-draft.json` :
> le plant mesuré est un fichier à côté.

## 0. Ce qui change, et ce qui ne change pas

| Élément | Avant (`stand_xshape.xml`) | Après (`stand_xshape_measured.xml`) | Source |
|---|---|---|---|
| CoM du torse (`EXPORT_body-v4_1`, `com_m`) | (− 2,04 ; + 0,45 ; − 57,87) mm | **(− 25,42 ; + 5,29 ; − 57,87) mm** | fil à plomb, §5.9 |
| CoM du robot entier, keyframe | (+ 6,7 ; + 0,3) mm | ≈ (− 2,0 ; + 2,1) mm | idem |
| Masses | draft (14,54 kg) | inchangées (pesée 14,4 kg, − 1 %, dans la précision) | §M1 |
| Semelle, géométrie, articulations | CAD | inchangées (semelle confirmée = CAD) | §M7 |
| `nominal_ctrl`, `nominal_cmd`, keyframe `stand` | calculés pour le CoM draft | **recalculés** par le constructeur | build |
| Loi d'actionneur du plant | N·m, `BalanceRL/drive.py` | inchangée (la conversion est au déploiement, `cc1bfa5`) | §5.10 |

Le décalage du torse : Δ_torse = Δ_robot × M_robot / m_torse = (− 8,7 ; + 1,8) mm × 14,537 / 5,409
= (− 23,38 ; + 4,84) mm. On déplace le torse seul (batterie, électronique et le kilo estimé y sont ;
les hanches sont des moteurs bien connus en CAD). z inchangé : mesuré − 105 à − 115 mm contre
− 105,4 mm dans le modèle, dans l'incertitude.

## 1. Prérequis

1. `git switch -c twin/measured-com` depuis `hw/mit_bench`.
2. Le constructeur lit `xshape_closed/EXPORT_assembly-v8_closed.xml` à la racine du dépôt ; ce dossier
   n'est pas dans le dépôt. Le copier (pas de lien) depuis `../../MuJoCo/EXPORT_assembly-xshape/xshape_closed/`,
   vérifier qu'il est identique à `../DASH-01_leo/xshape_closed/` (`shasum` du XML et des 15 STL),
   et **ne pas le commiter** (l'ajouter à `.gitignore` s'il n'y est pas).
3. `python3 -c "import mujoco"` (≥ 3.1). MuJoCo 3.17 a servi aux tests du 30/11.
4. Reconstruire d'abord le plant **actuel** sans rien changer et vérifier que le XML produit est
   identique octet pour octet à `stand_xshape.xml` (ou expliquer chaque différence). C'est le test
   que le constructeur et ses entrées n'ont pas bougé depuis.

## 2. Fichier de masses mesurées

`report/data/standing03/mass-measured-2026-11-30.json` : copie de `mass-transfer-draft.json` avec
- `bodies["EXPORT_body-v4_1"]["com_m"]` = `[-0.025424, 0.005294, -0.057873]` (draft + (− 0,02338 ;
  + 0,00484 ; 0)), inertie inchangée ;
- `status` : `"MEASURED-COM: whole-robot CoM from plumb-line hangs 2026-11-30 (journal §5.9), applied
  to the torso; masses still the draft audit's, total within 1 % of the 14.4 kg weighing"` ;
- un bloc `measurement` : CoM mesuré (+ 1,0 ± 1,4 ; + 2,1 ± 1,2 ; − 105…− 115) mm repère torse,
  pose (SET_POS pose de départ), fichiers `docs/sim2real/Logs/DASH01_twin_2026-11-30/`, outil
  `tools/twin/hang_com.py --fit-bias`.

Commit : `twin: measured-CoM mass file (torso CoM -23.4/+4.8 mm)`.

## 3. Le constructeur

`BalanceRL/model/build_three_standing.py` : ajouter deux options, sans changer le comportement par
défaut :
- `--masses PATH` (défaut : `mass-transfer-draft.json`) ;
- `--suffix NAME` (défaut : vide) → écrit `stand_xshape_NAME.xml` et `built-xshape_NAME.json`.
Le champ d'audit `mass_estimates_provisional` reste `True` (les masses le sont) ; ajouter
`com_source` = chemin du fichier de masses.

Puis : `python3 BalanceRL/model/build_three_standing.py xshape --masses report/data/standing03/mass-measured-2026-11-30.json --suffix measured`.

Contrôles automatiques du constructeur (déjà présents) : contact sur les deux patins de chaque pied,
somme des forces normales = poids à 1 %. Ils doivent passer.

## 4. Validation (critères de réussite)

| # | Test | Commande | Critère |
|---|---|---|---|
| V1 | Seule l'inertie du torse et les valeurs calculées ont changé | `diff stand_xshape.xml stand_xshape_measured.xml` | différences limitées à l'`inertial` du torse, `nominal_ctrl`, `nominal_cmd`, keyframe |
| V2 | CoM du robot dans la pose du fil à plomb (≈ pose 0 rad, cames − 1,5°, cuisses + 2,6°) | petit script, repère torse | (+ 1,0 ± 3 ; + 2,1 ± 3) mm en x, y |
| V3 | Équilibre calculé tenu à gains d'entraînement | `tools/twin/mit_hold_sim.py --model …measured.xml --target action0 --units si --kp 200 --kd 5` | tient 5 s, tangage < 1° |
| V4 | Sensibilité : mêmes gains en unités drive | `… --units drive --kp 108 --kd 2.7` | tient ≥ 3 s (comme le draft) |
| V5 | Reproduit le robot : pose debout à kp 500 drive | `… --target stand --units drive --kp 500 --kd 1` | tombe en arrière (le robot ne tient pas) |
| V6 | Couples d'appui à l'équilibre | sortie de V3 | cames 12–16 N·m (≈ 7–9 A), cuisses 4–7 N·m |
| V7 | Variation de la pose de départ | `nominal_cmd` mesuré − draft | noter les écarts (attendu : de l'ordre du degré) |

`mit_hold_sim.py` a déjà `--model`. Si V3 échoue : le solveur de stance n'a pas convergé ;
regarder `equilibrium` dans l'audit, ne pas toucher aux gains.

## 5. Livrables

- `stand_xshape_measured.xml` + `report/data/standing03/built-xshape_measured.json` (commités) ;
- un tableau V1–V7 ajouté au journal du jour du build (`DASH01_journal_<date>.md`) ;
- `graphify update code` depuis `Dash-01/` (règle du `CLAUDE.md`) ;
- message à Léo-Paul : chemin du plant, `nominal_cmd` nouveau, renvoi à
  `DASH01_plan_config_entrainement_2026-11-30.md`.

Commit final suggéré : `twin: stand_xshape_measured plant (measured CoM), rebuilt stance, validation V1-V7`.

## 6. Hors périmètre (ne pas faire ici)

- Changer les masses des segments (pas de mesure ; M3 abandonné).
- Changer la loi d'actionneur du plant (la conversion d'unités est au déploiement).
- Corriger le tangage IMU : attendre le test `depart_setpos` (journal §7, #17).
- Toucher au robot.
