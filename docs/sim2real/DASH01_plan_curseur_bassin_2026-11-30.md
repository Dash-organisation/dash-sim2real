# DASH-01 — Plan : curseur « bassin avant / arrière » dans le contrôle manuel de la web UI

Rédigé le 30/11/2026 pour Claude Code (exécution, session parallèle) et Tim (relecture).
Contexte : `DASH01_journal_2026-11-30.md` §5.8–5.13 (le robot debout dans la pose de départ a son
centre de gravité trop en arrière et bascule ; la jambe en X amplifie ≈ 5 × les écarts articulaires).

> **À Claude Code.**
> - Avant toute lecture de code : `graphify query "<question>"` depuis `Dash-01/` (règle du `CLAUDE.md`).
> - Une autre session Claude Code travaille en même temps dans ce dépôt (branche `twin/measured-com`).
>   Ne pas changer de branche dans le même dossier : travailler dans un **worktree** séparé :
>   `git worktree add ../dash-sim2real-pelvis -b webui/pelvis-slider hw/mit_bench`.
> - Aucune commande au robot depuis cette session ; l'essai sur le robot est fait par Tim (§7).
> - Petits commits, un par étape ; tests à chaque étape.

## 1. Ce que Tim veut (spécification validée par QCM le 30/11)

| Choix | Décision |
|---|---|
| But | Robot debout, pieds à plat au sol : avancer / reculer le **bassin** par rapport aux pieds, torse à plat, pour trouver où il tient en équilibre (SET_POS puis MIT hold à kp / kd donnés). |
| Loi | **Pied à plat et torse à plat** (pied parallèle au torse). Avec 2 moteurs par jambe, la hauteur du bassin varie le long de la course : elle est calculée et affichée, pas imposée. |
| Source de la loi | **Table pré-calculée sur le modèle MuJoCo** (chaîne fermée de `stand_xshape`), en JSON, interpolée en direct. |
| Mode | **SET_POS et MIT hold** : le curseur décale la cible du mode MANUAL actif, avec la loi de maintien choisie (`hold_settings`). |
| Jambes | **Un seul curseur commun**, les deux jambes symétriques ; abductions inchangées. |
| Unité, course | **mm de bassin**, **± 80 mm**, **pas de 2 mm** ; 0 = pose de départ (`_stand_targets()`, trims inclus). |
| Garde-fous | **Rampe de vitesse**, **gel sur tangage** (\|tangage IMU\| > 15°), **gel sur courant** (came ou cuisse > 15 A), **bouton « retour à 0 »** (en rampe). |
| Mesures | **Bouton « Capturer ce point »** : moyenne sur 3 s, écrit un JSON. |
| Affichage | **Prédiction du modèle** : centre de gravité prédit par rapport aux patins (talon → pointe), couples / courants d'appui prédits, hauteur du bassin ; à côté des valeurs mesurées en direct. |

## 2. Architecture

```
tools/twin/pelvis_lut.py  (hors ligne, MuJoCo)  ──►  controller/fixed_gait/webui/data/pelvis_lut.json
                                                          │
daemon.py : pelvis_slider (rampe, garde-fous, cible MANUAL)  ◄── server.py : /api/manual/pelvis*
                                                          │
static/index.html + app.js : curseur, boutons, affichage prédit / mesuré
```

La rampe et les garde-fous sont **dans le daemon** (boucle 100 Hz), pas dans le navigateur : un onglet
qui rame ou se ferme ne doit pas pouvoir laisser une cible courir.

## 3. Étape 1 — la table (`tools/twin/pelvis_lut.py`)

**Modèle.** `BalanceRL/model/stand_xshape_measured.xml` s'il existe (plan
`DASH01_plan_jumeau_build_2026-11-30.md`), sinon `stand_xshape.xml` ; la cinématique est la même, seule
la prédiction de centre de gravité change. Le chemin et le sha256 du modèle vont dans le JSON.
Maillages : même contournement que `tools/twin/mit_hold_sim.py` (`load()`).

**Repère.** Torse fixe et à plat, base aux valeurs du keyframe `stand`. Offset 0 = `nominal_ctrl` du
plant (positions du keyframe `stand`, = 0 rad en `STAND_POSE_DEG` à quelques dixièmes de degré près :
**vérifier et documenter l'écart**, et prendre comme référence 0 la pose que la web UI appelle
« stand », c'est-à-dire les angles modèle de `STAND_POSE_DEG` via `deploy/deploy_map.json`).

**Cinématique fermée.** Pour (came, cuisse) donnés, résoudre les articulations passives (rod, knee,
ankle, achilles) qui ferment les deux boucles (`equality/connect` `loop_knee_*`, `loop_achilles_*`) :
Gauss-Newton sur le résidu des sites (`mj_jacSite`), ou réutiliser `RLframework/model/make_cad_v2_plant.py`
(`solve_pose`) s'il accepte des angles actionnés imposés. Critère : résidu < 0,05 mm.

**Loi.** Pour chaque offset Δx de −80 à +80 mm, pas de 2 mm : trouver (came, cuisse) de chaque jambe
tels que
- l'orientation du pied par rapport au torse = celle de la référence (tangage pied − tangage torse
  inchangé, à < 0,05°) ;
- la position avant / arrière du milieu de la semelle par rapport au torse = référence − Δx (le bassin
  avance de Δx quand le pied recule de Δx sous lui) ;
- la hauteur est libre : la noter (Δz).

Résolution : 2 équations, 2 inconnues par jambe, Newton amorcé par le point précédent (continuation
depuis 0 vers ± 80). La jambe en X a un point mort près de la pose de départ : surveiller le
conditionnement ; si la jacobienne devient singulière ou qu'une limite articulaire (`range` du MJCF)
est atteinte, **arrêter la table là** dans ce sens et le noter (`feasible_mm: [lo, hi]`).

**Prédiction par point** (robot posé au sol, pieds à plat, torse à plat, CoM du plant) :
- `com_x_mm` du robot entier par rapport aux patins : bord arrière du talon, bord avant de la pointe
  (`heel_*_col`, `foot_*_col`), et `margin_heel_mm`, `margin_toe_mm` ;
- couples d'appui statiques (N·m) et courants équivalents (A = couple / (kt × 0,85)) aux cames et aux
  cuisses : base libre posée au sol, articulations tenues raides à la pose de la table, laisser
  converger, lire les couples (même méthode que `mit_hold_sim.py`, kp drive 2000 / kd 10) ;
- `dz_mm` du bassin.

**Sortie** `controller/fixed_gait/webui/data/pelvis_lut.json` :
```json
{"model": "...", "model_sha256": "...", "deploy_map_sha256": "...", "generated": "...",
 "ref": "STAND_POSE_DEG", "step_mm": 2, "feasible_mm": [-80, 80],
 "offset_mm": [...],
 "dnorm_deg": {"left.cam": [...], "left.thigh": [...], "right.cam": [...], "right.thigh": [...]},
 "dmodel_rad": {"cam_L": [...], "thigh_L": [...], "cam_R": [...], "thigh_R": [...]},
 "dz_mm": [...], "com_x_mm": [...], "margin_heel_mm": [...], "margin_toe_mm": [...],
 "amps": {"left.cam": [...], ...}, "nm": {...}}
```
`dnorm_deg` = écarts en **degrés normalisés** (ce que manipule la web UI), obtenus par
`deploy/jointmap.py` (`to_norm_deg`) depuis `deploy_map.json` : la table dépend des signes de cette
carte, d'où son sha256 ; le daemon refuse une table dont le sha ne correspond plus.

**Tests** (`tools/twin/test_pelvis_lut.py`) : résidu de fermeture, orientation du pied tenue, Δx
atteint à < 0,1 mm, symétrie gauche / droite (signes opposés des axes), offset 0 = 0 partout,
continuité (pas de saut > 3° entre deux pas de 2 mm).

## 4. Étape 2 — le daemon (`controller/fixed_gait/webui/daemon.py`)

Nouvel état, sous `self.lock` : `self._pelvis = {"active", "req_mm", "cur_mm", "frozen", "why",
"base"}`.

- `pelvis_set(req_mm)` : refuse si mode ≠ MANUAL, si la table est absente / périmée (sha), si
  `req_mm` hors `feasible_mm`. Arrondi au pas de 2 mm. À la première activation, `base` =
  `_stand_targets()` (la pose de départ, trims inclus) — **pas** la pose courante, pour que l'offset ait
  toujours le même sens.
- Dans le tick (100 Hz), si actif et non gelé : `cur_mm` avance vers `req_mm` d'au plus
  **5 mm/s × dt** (constante `PELVIS_RATE_MM_S = 5.0`) ; cibles cames / cuisses = `base` +
  interpolation linéaire de `dnorm_deg` à `cur_mm` ; abductions = `base`. Passer ces cibles par le
  même chemin que `manual_update` (validation `_validate_pose` comprise) ; une cible refusée gèle le
  curseur avec la raison.
- **Gel** (pas de LIMP : on garde la pose tenue, on arrête de bouger) si |tangage IMU| > 15°
  (`PELVIS_PITCH_STOP_DEG`) ou |courant| came / cuisse > 15 A (`PELVIS_AMP_STOP`), ou IMU périmée
  (`BALANCE_IMU_STALE_S`). `frozen = True`, `why` affiché ; déblocage par l'opérateur (« reprendre »
  ou « retour à 0 »).
- `pelvis_home()` : `req_mm = 0`, même rampe.
- Sortie de MANUAL (LIMP, E-STOP, politique) : `active = False`, rien d'autre.
- `blackbox` : un événement à chaque requête, gel, reprise, capture.
- Le mode de maintien (SET_POS / MIT, gains) reste celui de `hold_settings` ; le curseur ne le change
  jamais. **Rappel** : les gains du MIT hold manuel sont en **unités du drive** (A/rad, A·s/rad), le
  docstring `N*m/rad` de `HOLD_KP_MAX` / `api_manual_hold_law` est faux depuis la mesure du 30/11
  (journal §5.10) : le corriger (texte seulement), et afficher l'équivalent N·m à côté dans l'interface
  (× 1,85 cames / cuisses, × 3,96 abductions).

**Capture** `pelvis_capture(seconds=3)` : moyenne et écart-type sur la fenêtre de `cur_mm`, cibles,
positions, courants, températures (6 moteurs), IMU (tangage, roulis, `acc_chip`), loi de maintien et
gains, prédiction de la table au même offset ; écrit
`data/measurements/pelvis_<YYYYmmdd_HHMMSS>_<offset>mm.json` ; renvoie le chemin et le résumé.

## 5. Étape 3 — l'API (`server.py`)

Même schéma que les autres routes `/api/manual/*` (`_require_calibrated`, `_acquire_control`) :
- `POST /api/manual/pelvis` `{"offset_mm": float}` ;
- `POST /api/manual/pelvis/home` ;
- `POST /api/manual/pelvis/resume` (lève un gel) ;
- `POST /api/manual/pelvis/capture` `{"seconds"?: 3}` ;
- `GET  /api/manual/pelvis` : état (`req`, `cur`, `frozen`, `why`, `feasible_mm`), plus la prédiction
  interpolée à `cur_mm` ; et l'état dans `state_hot` pour l'affichage sans requête supplémentaire.

## 6. Étape 4 — l'interface (`static/index.html`, `static/app.js`)

Dans le panneau **Manual control** :
- curseur « Bassin avant / arrière (mm) », de `feasible_mm[0]` à `feasible_mm[1]`, pas 2 mm, valeur
  demandée et valeur courante (la rampe) côte à côte ; envoi au relâchement et toutes les 200 ms
  pendant le glissement ;
- boutons **Retour à 0**, **Reprendre** (visible si gelé, avec la raison en rouge), **Capturer ce
  point** (affiche le fichier écrit) ;
- bande talon → pointe avec deux marques : CoM **prédit** (table) ; et, en texte, marges talon /
  pointe, Δz du bassin ;
- petit tableau : came G / D, cuisse G / D : **courant prédit** et **courant mesuré** ; tangage IMU ;
- rappel du mode de maintien actif (SET_POS ou MIT kp / kd, en unités drive et en N·m).

Le curseur est grisé hors MANUAL ou si la table manque / est périmée (avec la raison).

## 7. Tests et essai

**Hors robot** (Claude Code) :
1. `pytest` : table (§3), daemon avec bus factice comme les tests existants (`tests/test_stand_pose.py`,
   `tests/test_balance.py`) : rampe (5 mm/s), arrondi au pas, refus hors MANUAL, gel tangage / courant
   / IMU périmée, retour à 0, sortie de MANUAL, capture (fichier écrit, champs présents), refus d'une
   table au mauvais sha.
2. Lancer la web UI avec le bus factice (`--mock`, comme `mit_bench --mock`) : le curseur bouge les 4
   cibles dans le bon sens, la rampe se voit, les garde-fous se déclenchent sur des valeurs injectées.

**Sur le robot** (Tim, robot dans le harnais) :
1. SET_POS, pose de départ, robot suspendu pieds à quelques cm du sol : curseur à + 10 puis − 10 mm ;
   vérifier à l'œil que le pied reste parallèle au torse et que le bassin avance quand l'offset est
   positif. **Échec** : pied qui pique ou talonne → arrêter (signe de la carte ou table fausse).
2. Poser le robot au sol, harnais juste détendu, SET_POS : balayer par pas de 2 mm vers l'avant ;
   **Capturer ce point** tous les 4–6 mm ; repérer l'offset où les courants des cames passent près de
   0 et où le tangage reste stable.
3. Même balayage en MIT hold (kp 200 / kd 1 drive au départ) : repérer la plage où il tient.
4. Comparer aux prédictions de la table (CoM au-dessus des patins, courants) : c'est la validation du
   plant mesuré (journal §7 #23).

## 8. Livrables et commits suggérés

1. `tools/twin: pelvis_lut.py (closed-chain IK, foot flat, torso level) + tests + pelvis_lut.json`
2. `webui(daemon): pelvis slider (ramp, pitch/current freeze, home, capture)`
3. `webui(server): /api/manual/pelvis endpoints`
4. `webui(ui): pelvis slider with predicted CoM and currents`
5. `docs: hold gains are in drive units (A/rad); journal entry`

Puis `graphify update code` depuis `Dash-01/`, et une section dans le journal du jour de l'essai.

## 9. Hors périmètre

- Bouger les abductions, ou un curseur par jambe.
- Changer la loi de maintien, les gains ou leurs unités (seulement le texte des docstrings).
- Toute boucle d'équilibre automatique : le curseur est manuel ; `balance.py` n'est pas touché.
