# DASH-01 — Plan : retrouver le zéro au démarrage avec une cale (« Set ref »)

Branche `feat/boot-zero-restore` du repo `code/dash-sim2real`. Mesures et raisonnement : journal du
02/12/2026, §8 (`DASH01_journal_2026-12-02.md`). Statut : **plan, rien d'implémenté**.

Ce plan est écrit pour qu'un agent Claude l'exécute seul. Il donne les choix déjà faits (§2), les
fichiers et fonctions à toucher (§5), l'ordre des incréments et leurs tests (§6), ce que l'agent ne
doit jamais faire (§7) et la procédure git (§8). Un agent qui trouve une contradiction entre ce plan
et le code s'arrête et la signale ; il ne devine pas.

## 1. Objectif et process (validé par Tim, journal §8.4)

1. **Référence, une fois, refaisable** : robot sur les cales, on associe la lecture brute de chaque
   moteur à un angle connu dans le repère de la policy. La cale est prévue pour tenir le robot dans
   la pose du modèle (`STAND_POSE_DEG`), réglée au rapporteur.
2. **À chaque allumage** : cales remises, bouton **« Set ref »** dans la web UI. Le logiciel corrige
   les secteurs de 45° perdus, contrôle, et écrit le **même** `session_calibration.json` que le
   wizard. Le reste du code (daemon, policy, workspace) ne change pas.
3. Tant que le robot reste allumé, la drive compte les tours : on peut enlever les cales.
4. Si un contrôle échoue : rien n'est écrit, message clair, on fait le wizard normal.

## 2. Choix faits (valeurs par défaut, modifiables par une constante)

| # | Question | Choix | Où |
|---|---|---|---|
| D1 | D'où viennent les angles de référence ? | De la **calibration du moment**, faite au wizard **sur la cale** (la cale tient `STAND_POSE_DEG` = `ZERO_POSE_DEG`, donc « Set zero » du wizard capture exactement la pose de la policy). Capture possible seulement si la calibration est `complete`. Pas de saisie d'angles en v1. | `bootref.capture()` |
| D2 | Après « Set ref », faut-il revérifier les directions ? | **Oui en v1** (`BOOTREF_REQUIRE_DIRECTION_CHECK = True`) : la calibration restaurée reste au stade `zero_set`, signes pré-remplis, et l'opérateur confirme chaque joint dans l'étape « direction » existante du wizard. Tim pourra passer la constante à `False` après la validation sur robot (incrément 7) : « Set ref » donnera alors directement `complete`. | `bootref.py` |
| D3 | Tolérance de la cale | Refus si le résidu `|r| > 7°` (cale ± 5° au moteur + 2° de marge). | `BOOTREF_JIG_TOL_DEG = 7.0` |
| D4 | Abd (AK60-39) | Pas de correction de secteur ; refus si `|d| > 3°`. Tim : « les abd on s'en fout un peu » ; aucun saut observé. | `BOOTREF_ABD_TOL_DEG = 3.0` |

## 3. Principe et repères

Repères : **brut drive** (`pos_raw`, la trame CAN 0x29, sortie moteur, en degrés) ; **normalisé UI**
(`norm = s × (brut − offset)`, celui du wizard et de tout le web UI) ; **modèle MuJoCo** (via
`deploy/deploy_map.json`, non touché ici).

Pour un AKE90-8 (`cam`, `thigh`), secteur `S = 360/8 = 45°` :

```
référence (capture)   : brut_ref, norm_ref = calib.norm(brut_ref), s, offset_ref = brut_ref − s × norm_ref
au démarrage          : d = brut_now − brut_ref
                        k = round(d / S)            # secteurs perdus
                        r = d − k × S               # écart réel du à la cale
contrôle              : |r| ≤ BOOTREF_JIG_TOL_DEG
résultat              : offset_now = offset_ref + k × S
                        norm_now  = norm_ref + s × r   (pose actuelle sur la cale, au codeur près)
```

Pour un abd (AK60-39) : `k = 0`, contrôle `|d| ≤ BOOTREF_ABD_TOL_DEG`, `offset_now = offset_ref`.

Vérification : `s × (brut_now − offset_now) = s × (brut_ref + kS + r − brut_ref + s·norm_ref − kS) = norm_ref + s·r`. ✓

## 4. Contrôles de « Set ref » (tous obligatoires)

1. `boot_reference.json` existe, `version` connue, 6 moteurs.
2. Mode daemon `LIMP` ou `ESTOPPED` (comme `api_calibration_zero`).
3. Les 6 moteurs répondent ; lecture = médiane de ~1 s d'échantillons de
   `daemon.latest_raw_positions()` (≈ 50 échantillons), écart-type < 0,2° par moteur (robot immobile).
4. Mêmes noms, bus et IDs que la référence (`paths.SIDE_CHANNEL`, `paths.ROLE_ID`).
5. AKE90-8 : `|r| ≤ 7°` ; abd : `|d| ≤ 3°`.
6. Pose restaurée plausible : pour chaque joint, `norm_now` dans `daemon._hard_bounds(side, role)`
   (même borne que le contrôle de plage de `_premove_guard`).
7. Aucun code d'erreur drive non nul dans la fenêtre de lecture (si disponible dans le daemon ;
   sinon le noter dans le rapport et ne pas inventer).

Rien n'est marqué « vérifié » automatiquement : la restauration appelle `_invalidate_fk_map()` comme
le wizard (v1 prudente). Le firmware n'est pas lisible par le CAN : on ne le stocke pas, la note libre
de la référence sert à ça.

## 5. Ce qui existe déjà (à lire avant de coder)

Règle du repo : `graphify query "<question>"` avant de lire des fichiers source (voir `CLAUDE.md`).

| Élément | Où | À savoir |
|---|---|---|
| Calibration du wizard | `controller/fixed_gait/webui/calibration.py` : `Calibration` (`set_zero`, `_offset_for`, `set_sign`, `confirm`, `complete_now`, `save`, `load_or_new`, `snapshot`) | `zero_raw` = empreinte brute au repos, `zero_pose` = pose normalisée de la capture, `zero_epoch` incrémenté à chaque capture. `set_sign` recalcule l'offset depuis `zero_raw` et `zero_pose`. `set_zero_one` refuse si `zero_pose` n'est pas la pose debout. |
| Fichier écrit | `paths.CALIB_FILE` = `webui/data/session_calibration.json` (`paths.py` l. 35) | gitignoré, local au Pi |
| API du wizard | `server.py` : `api_calibration_zero` (l. ~638), `_invalidate_fk_map` (l. ~621), `/api/calibration/sign|confirm|complete|reset` | LIMP exigé ; `d.latest_raw_positions()` |
| Positions brutes | `daemon.py` : `latest_raw_positions()` (l. ~2121) | `{nom: pos_raw ou None}` |
| Garde pré-mouvement | `daemon.py` : `_premove_guard()` (l. ~2593), `_hard_bounds()` (l. ~891) | compare `pos_raw` à `zero_raw` / `PoseAnchor` ; après « Set ref », `zero_raw` = brut actuel sur la cale, donc le garde passe |
| UI du wizard | `static/index.html` (bouton `btn-set-zero`, l. ~68), `static/app.js` (section « calibration wizard », l. ~335, handler l. ~417) | |
| Mock | `canio.MockBus` : origines aléatoires par process, `shift_origin(cid, delta_deg)` simule un saut d'origine | parfait pour simuler `k × 45` |
| Fixtures de test | `tests/test_blackbox.py` : `robot`, `capture_zero` ; `tests/test_thermal_api.py` : `client` (Flask câblé) | exemple : `tests/test_calibration_zero_one.py` |
| Mesures | `controller/tools/boot_probe.py`, `boot_probe_analyze.py` | réutilisés pour la validation |

## 6. Incréments (un commit chacun, tests verts avant de passer au suivant)

### Incrément 1 — module pur `bootref.py`
Fichier `controller/fixed_gait/webui/bootref.py`, sans dépendance au daemon ni à Flask.
- Constantes : `SECTOR_DEG = {"cam": 45.0, "thigh": 45.0, "abd": None}`,
  `BOOTREF_JIG_TOL_DEG = 7.0`, `BOOTREF_ABD_TOL_DEG = 3.0`, `BOOTREF_REQUIRE_DIRECTION_CHECK = True`,
  `STILL_STD_DEG = 0.2`, `BOOTREF_VERSION = 1`.
- `capture(raw_by_name, calib_snapshot, note="") -> dict` : refuse si calibration non `complete` ou
  moteur manquant ; renvoie le contenu du fichier (cf. format ci-dessous).
- `plan_restore(ref, raw_by_name, std_by_name, bounds_by_name) -> dict` : calcule `k`, `r`,
  `offset_now`, `norm_now` et un verdict par moteur, plus `ok` global et `reasons`. Pure.
- `load(path)`, `save(ref, path, archive_dir)` : écriture atomique (`.tmp` + `os.replace`, comme
  `Calibration.save`) ; l'ancienne référence est copiée dans `archive_dir` avec sa date.

Format de `boot_reference.json` :
```json
{"version": 1, "ref_id": "2026-12-03T10:00:00", "created": "...", "note": "...",
 "jig_tol_deg": 7.0, "abd_tol_deg": 3.0,
 "calib_created": "...", "calib_zero_epoch": 12,
 "motors": {"right.cam": {"bus": "can0", "motor_id": 105, "model": "AKE90-8", "sector_deg": 45.0,
            "raw_ref_deg": -53.0, "norm_ref_deg": 55.25, "sign": 1, "offset_ref_deg": -108.25}, "...": {}}}
```

Tests `tests/test_bootref.py` : sauts `k × 45` (k = −4…+4) plus écart de cale ±5° → `offset_now`
exact ; `r = 8°` → refus ; abd `d = 4°` → refus ; abd `d = 45°` → refus ; moteur manquant ; ID
différent ; `std > 0.2` ; hors bornes ; calibration non complète à la capture ; aller-retour
`save`/`load` ; archive créée.

Commit : `webui: add bootref, sector-aware zero restore from a jig reference`

### Incrément 2 — `Calibration.restore_from_reference()`
Dans `calibration.py`, une méthode qui reçoit le résultat de `plan_restore` (déjà `ok`) :
- `offsets = offset_now`, `signs = sign` de la référence, `zero_raw = brut_now`,
  `zero_pose = norm_now`, `zero_epoch += 1`, `created = maintenant`, `restored_from_disk = False`,
  nouveau champ persistant `source = "bootref"` (et `"wizard"` pour `set_zero`).
- Si `BOOTREF_REQUIRE_DIRECTION_CHECK` : `confirmed` tout à `False`, `stage = "zero_set"` ; sinon
  `confirmed` tout à `True`, `stage = "complete"`.
- `save()`, événement blackbox `calib.bootref_restore` (k, r, ref_id par moteur).
- Garde-fous : sur une calibration `source == "bootref"`, `set_sign()` qui **change** un signe annule
  la restauration (stage `none`, message « signe différent de la référence : refaire le wizard ») ;
  `set_zero_one()` refuse avec un message qui parle de « Set ref » (pas de « kneeling »).
- Mettre à jour le docstring du module et la note de `calib.load` : l'origine n'est plus
  « aléatoire », elle est exacte modulo 45° (journal §8).

Tests (fixture `robot`, `MockBus.shift_origin`) : wizard → capture → sauts simulés `k × 45` + petit
décalage → restauration → `calib.norm()` de chaque joint égale la pose réelle à 1e-6 près ; le
`_premove_guard` du daemon passe ; changement de signe → calibration annulée ; `set_zero_one` refuse.

Commit : `webui: Calibration.restore_from_reference (bootref)`

### Incrément 3 — API
Dans `server.py`, à côté des routes `/api/calibration/*` ; `paths.py` : `BOOT_REF_FILE =
data/boot_reference.json`, `BOOT_REF_ARCHIVE_DIR = data/boot_reference/` (créé comme les autres).
- `GET /api/bootref` : référence actuelle (ou `null`) + `ref_id`, date, note.
- `POST /api/bootref/capture` `{note}` : LIMP exigé, calibration `complete`, lecture 1 s, écrit la
  référence (archive l'ancienne). Événement blackbox `bootref.capture`.
- `POST /api/bootref/preview` : lecture 1 s + `plan_restore`, **n'écrit rien**, renvoie le tableau.
- `POST /api/bootref/restore` : même chose puis, si `ok`, `restore_from_reference` +
  `_invalidate_fk_map()`. Si refus : 409 + raisons, événement `bootref.refused`.
- La lecture « 1 s » ne doit pas bloquer la boucle CAN : la faire dans le thread de la requête en
  échantillonnant `latest_raw_positions()` (~50 Hz).

Tests avec la fixture `client` : capture refusée sans calibration complète ; capture → shift_origin →
preview (rien d'écrit) → restore OK ; restore refusé si un moteur a bougé de 10° ; refus hors LIMP.

Commit : `webui: bootref API (capture, preview, restore)`

### Incrément 4 — UI
- Carte du wizard : bouton **« 🎯 Set ref (robot sur la cale) »** à côté de « Set zero ». Il appelle
  `preview`, affiche le tableau (moteur, k, r, verdict), puis un bouton « Appliquer » appelle
  `restore`. Refus : message en rouge + rappel « faire le wizard ».
- Panneau **« Calibration de référence »** (repliable) : référence actuelle (date, note), bouton
  « Capturer la référence » (confirm() : « Robot sur la cale ? Calibration complète faite sur la
  cale ? »), champ note.
- Suivre le style existant de `app.js` (`api()`, `$()`), pas de nouvelle dépendance.

Tests : un test JS existe pour d'autres panneaux (`tests/js`) ; sinon vérification manuelle en
`python controller/fixed_gait/webui/server.py --mock` (voir `webui/README.md`), décrite dans le
message de fin.

Commit : `webui: Set ref button and reference calibration panel`

### Incrément 5 — documentation
- `controller/deploy/README.md` §2 : dire **explicitement** qu'on s'écarte de la règle « ne pas faire
  confiance à une calibration restaurée », pourquoi (journal §8), et à quelles conditions (cale,
  contrôles, repli sur le wizard).
- `jointmap.invalidate()` : corriger le docstring (« re-randomise » → exact modulo 45°).
- `controller/fixed_gait/webui/README.md` : procédure référence + « Set ref ».
- `docs/sim2real/README.md` : une ligne en anglais.

Commit : `docs: Set ref (bootref) procedure and the 45-degree sector finding`

### Incrément 6 — revue
Lancer toute la suite de tests du robot (§8.3), comparer au nombre d'échecs connus (7–9), relire le
diff complet. Pas de commit si rien à corriger.

### Incrément 7 — validation sur le robot (Tim, opérateur présent)
Pas pour l'agent. Procédure à proposer à Tim :
1. Wizard soigné sur la cale (rapporteur), direction check, « Capturer la référence ».
2. N = 5 fois : couper le 48 V, bouger les jambes, remettre les cales, rallumer, « Set ref » ; puis
   comparer à un wizard fait juste après (ou à `boot_probe` + calcul) : écart < 0,5° par joint.
3. `check_stance` passe ; Home OK.
4. Si tout passe : Tim décide de `BOOTREF_REQUIRE_DIRECTION_CHECK = False`.

## 7. Interdits pour l'agent

- Aucune commande moteur, aucun appel à l'API du robot (`curl …:8081`), pas de `ssh`/`scp` vers le
  Pi sans demande explicite de Tim, `deploy_to_pi.sh` seulement avec `--check`.
- Jamais de SET_ORIGIN, jamais de trame 0x2A / commande 16 (écriture flash).
- Ne pas modifier `deploy_map.json`, `stand_pose.py`, les seuils du `_premove_guard`.
- Ne jamais marquer un joint vérifié / une calibration `complete` en dehors du chemin décrit (D2).
- Pas de `git push`, pas de PR, pas de suppression de branche distante sans l'accord de Tim.

## 8. Git

### 8.1 État au 02/12 (ménage fait)
- Local : `main` (= `origin/main`, `aa17418`), `feat/boot-zero-restore` (1 commit : `1faac89`
  boot_probe), `webui/pelvis-slider` (fusionnée dans `main`, encore utilisée par le worktree
  `code/dash-sim2real-pelvis`).
- Supprimées en local (toutes déjà dans `origin/main`) : `hw/Kd_validation`, `hw/home-equilibrium-pose`,
  `hw/mit_bench`, `train/scitas-guide`, `twin/measured-com`.
- Distantes déjà fusionnées dans `main`, **à supprimer par Tim quand il a le réseau** :
  `origin/hw/home-equilibrium-pose`, `origin/hw/mit_bench` (`git push origin --delete <branche>`).
  `origin/retrain_adjusted_COM` et `origin/standing_sim_test` sont fusionnées aussi, mais sont à
  Léo-Paul : lui demander.
- Worktree pelvis (optionnel, Tim) : il ne contient plus que des fichiers ignorés (mock
  `webui/data/*.json`, `graphify-out/`) → `git worktree remove ../dash-sim2real-pelvis` puis
  `git branch -d webui/pelvis-slider`.

### 8.2 Fichiers non commités dans l'arbre de travail (à trier AVANT l'incrément 1)
- **STAND-06 (travail du 02/12 après-midi, sans rapport avec cette branche)** :
  `docs/sim2real/DASH01_dossier_sim2real_debout_2026-12-02.md`, §7 du journal, lignes STAND-06 du
  `docs/sim2real/README.md`, `docs/sim2real/Logs/DASH01_stand06_2026-12-02/`.
- **Cette branche** : §8 du journal, ce plan, lignes §8/plan du README.
- **Gros fichiers non suivis** (`*.m4a`, `policyrun_*.npz`, spectrogrammes) : ne jamais les commiter
  ici (hook > 1 MiB) ; ils vont dans `dash-reports` via `tools/sync_reports.sh`.

Proposition (à faire par Tim, ou par l'agent avec son accord) : un commit docs sur cette branche qui
contient journal (§7 + §8), README, dossier STAND-06, logs STAND-06 légers et ce plan :
`docs(sim2real): 2026-12-02 journal (STAND-06, boot zero), standing dossier, Set ref plan`.
Si Tim préfère séparer, mettre STAND-06 sur une branche `docs/stand06-dossier` depuis `main`.

### 8.3 Pendant l'implémentation
- Avant de commencer : `git status`, `git branch --show-current` = `feat/boot-zero-restore`,
  `git config core.hooksPath` = `tools/hooks` (sinon proposer `tools/install-hooks.sh`).
- Tests à chaque incrément :
  ```bash
  python -m pytest controller/fixed_gait/webui/tests controller/deploy/tests -q
  ```
  7 à 9 échecs connus (`test_policy_run`, `test_pose_anchor` instables) : seul un **nouvel** échec
  compte. Noter le nombre d'échecs avant l'incrément 1.
- Un commit par incrément, format `area: what changes`, en anglais, terminé par la ligne
  `Co-Authored-By` demandée par la session. Ne jamais commiter `webui/data/*`, ni `--no-verify`.
- Les hooks git rafraîchissent le graphe graphify ; sinon `graphify update .`.

### 8.4 Fin de branche (Tim)
1. Niveau 1 de la checklist `README.md` §8 (tests, `verify_export`, replay du run 9).
2. Niveau 2 sur le Pi : `deploy_to_pi.sh --check`, puis déploiement par Tim.
3. Niveau 3 : incrément 7 ci-dessus.
4. `git push -u origin feat/boot-zero-restore`, PR vers `main` (`gh pr create`), fusion par Tim ;
   ensuite supprimer la branche locale et distante.
