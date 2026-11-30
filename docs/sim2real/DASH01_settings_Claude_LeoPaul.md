# DASH-01 — Réglages pour le Claude de Léo-Paul : STAND-06 sur le plant mesuré

Rédigé le 30/11/2026 (côté Tim), **mis à jour le soir après le premier équilibre debout en MIT (§9)**.
À donner tel quel à Claude Code, dans le dépôt `dash-sim2real`.
Léo-Paul relit et lance les entraînements ; Claude prépare la config, les presets et les contrôles.

---

## 0. À lire d'abord (Claude)

- Règles du dépôt : `CLAUDE.md` (graphify avant toute recherche de code, fichiers > 1 MiB interdits,
  `runs/ results/ logs/` jamais commités, messages de commit en anglais `area: what changes`).
- **Ne jamais faire bouger le robot** : pas de `policy_cli.py pose|run`, pas de `run_policy.py` sans
  `--mock`, pas d'API de la WebUI, pas de `ssh` vers le Pi. Tout ce travail est hors robot.
- Contexte, sans lire les journaux en entier (`graphify section "<titre>"`) :
  - `docs/sim2real/DASH01_plan_config_entrainement_2026-11-30.md` : **la liste des changements de config** (source de vérité) ;
  - `docs/sim2real/DASH01_journal_2026-11-30.md` §5.9 (CoM mesuré), §5.10 (unités des gains),
    §5.12 (plafond de kd), §5.13 (gains figés), **§5.14 (plant mesuré et validation)**,
    **§5.15–5.16 (le robot tient debout en MIT : la pose cible)** ;
  - `docs/sim2real/DASH01_bilan_2026-11-30.md` : le résumé de la journée ;
  - `docs/rl/EXPERIMENTS.md`, tableau « The three standing plants ».

## 1. Branche de départ

```bash
git fetch origin
git switch -c train/stand06-measured origin/main     # une fois la PR twin/measured-com -> main fusionnée
# avant la fusion : git switch -c train/stand06-measured origin/twin/measured-com
```

`twin/measured-com` (fusionnée dans `main` par PR) contient le plant mesuré, la correction d'unités au
déploiement (`cc1bfa5`), le curseur bassin de la web UI et la doc. Vérifier que `main` contient bien
`BalanceRL/model/stand_xshape_measured.xml` avant de partir de `main`.

## 2. Le plant à utiliser

| | Fichier | Usage |
|---|---|---|
| **Actuel** | `BalanceRL/model/stand_xshape_measured.xml` | **tout nouvel entraînement** |
| Ancien | `BalanceRL/model/stand_xshape.xml` | historique STAND-03/04, QUIET-01v2 ; ne pas modifier |

Différences : CoM du torse (− 25,4 ; + 5,3 ; − 57,9) mm au lieu de (− 2,0 ; + 0,5 ; − 57,9), soit le robot
entier − 8,7 / + 1,8 mm ; `nominal_ctrl`, `nominal_cmd` et keyframe `stand` recalculés. Masses,
géométrie, contacts, actionneurs : identiques. `BalanceRL/plant.py` lit `nominal_cmd` / `nominal_ctrl`
dans le XML : rien à recopier à la main.

- `nominal_cmd` (rad) : `-0.02962 0.02185 0.12281 0.02897 -0.02329 -0.11937`
- Couples d'appui à kp 200 / kd 5 N·m : cames ≈ 14,5 N·m, cuisses ≈ 5,3 N·m.
- Ne pas reconstruire le plant (il faudrait `xshape_closed/`, hors dépôt). S'il le faut :
  `python BalanceRL/model/build_three_standing.py xshape --masses report/data/standing03/mass-measured-2026-11-30.json --suffix measured`.

## 3. Presets (`BalanceRL/config.py`)

Ajouter `xshape_measured` aux deux boucles de presets (le tuple `("v1", "v2", "xshape")` du
dictionnaire `stand_*`, et la boucle `recover_ / return_ / quiet_`). Le chemin suit tout seul
(`model/stand_{name}.xml`). Pour `stand_xshape_measured`, `contact_regions_per_foot` = 2.

Les presets `quiet_xshape_measured` et `return_xshape_measured` ont besoin de
`model/quiet_xshape_measured.json` et `model/quiet_resets_xshape_measured.npz`. Ces fichiers
**n'existent pas** : la référence se construit à partir d'un checkpoint entraîné sur ce plant
(`report/scripts/build_quiet_pose_references.py`, puis `BalanceRL/tools/build_quiet_resets.py --models xshape_measured`).
Donc : d'abord `stand_xshape_measured`, ensuite seulement les presets QUIET / return.

## 4. Changements de config STAND-06

Valeurs actuelles vérifiées dans `BalanceRL/config.py` le 30/11. Les appliquer **dans le preset
STAND-06**, pas dans les valeurs par défaut de la classe, pour ne pas changer les anciennes séries.

| Paramètre | Actuel | STAND-06 | Pourquoi |
|---|---|---|---|
| `model_path` | `model/stand_xshape.xml` | `model/stand_xshape_measured.xml` | CoM mesuré |
| `kd_hi` | 5,0 (« MIT wire maximum ») | **3,5** | au-delà de kd_MIT 2 A·s/rad (= 3,7 N·m·s/rad aux jambes) les AKE90-8 sifflent ; corriger le commentaire |
| `drive_kd` (a = 0) | (4, 5, 5, 4, 5, 5) | **(3,5, 2,5, 2,5, 3,5, 2,5, 2,5)** | centre de la plage sous le plafond |
| `kd_lo` | 0,2 | 0,2 | |
| `kp_lo` / `kp_hi` | 20 / 500 | 20 / 500 | dans la plage du drive ; corriger le commentaire « MIT wire maximum » |
| `drive_kp` (a = 0) | (120, 200, 200, 120, 200, 200) | inchangé | |
| `com_shift_m` | (0,03 ; 0,03 ; 0,03) | **(0,03 ; 0,015 ; 0,015)** | incertitude de quelques mm ; marge en x |
| `dr_mass_global` / `dr_mass_body` | 0,10 / 0,10 | **0,05** / 0,10 | masse pesée à ± 1 % |
| `drive_delay_range_ms` | (6, 18) | inchangé | 7 ms mesuré |
| `reflex_enable` | True | True | le réflexe de tangage stabilise l'équilibre |
| **nouveau** : échelle de gain effective | — | kp et kd × U(0,82 ; 0,98) / 0,85, par épisode et par moteur | Kt effectif mesuré 82–98 % ; erreur restante de la conversion au déploiement |
| **nouveau** : biais de tangage IMU | bruit seulement | **constant par épisode, centré sur − 3,6°, ± 4°** (puis ± 1° centré sur 0 quand l'IMU sera recalibrée) | torse à plat à l'inclinomètre, l'IMU du robot lit − 3,6° (journal §5.16) |

Si `kd_hi` peut devenir un tuple par moteur : abductions 4,0, jambes 3,5.

**L'entraînement reste en N·m/rad et N·m·s/rad.** La conversion vers les unités du drive (A/rad) est
faite au déploiement (`cc1bfa5`) : ne rien convertir dans BalanceRL.

Ajouter des tests unitaires pour les deux nouvelles randomisations (bornes, tirage par épisode,
désactivées par défaut), à côté des tests existants de `BalanceRL/tests`.

## 5. Ce qu'il faut savoir avant d'interpréter les résultats

- À gains figés, l'équilibre debout est étroit et instable : il n'existe que pour kp 200 / kd 5 N·m
  sur `nominal_cmd`, et 0,1 % d'écart fait tomber en 3 s. **La politique doit équilibrer activement
  dès t = 0.**
- Le CoM mesuré n'explique pas, à lui seul, que le robot ne tienne pas dans l'ancienne pose de départ
  (journal §5.14). **Mise à jour du soir (§9)** : le robot tient debout seul en MIT dans une pose où le
  bassin est avancé d'≈ 80 mm, et le jumeau mesuré tient au même endroit avec les mêmes gains, avec
  des courants prédits à ≈ 1 A près. Reste un écart de tangage (IMU − 3,6°, jumeau penché de ≈ 10°).

## 6. Critères en simulation, avant tout export

| # | Critère | Seuil |
|---|---|---|
| S1 | Debout sans poussée, depuis la **pose cible du §9** (± 20 mm de bassin) | 30 s, 100 % des épisodes d'éval, et retour vers la pose cible |
| S2 | Poussées de l'éval STAND-04 | ≥ taux STAND-04 xshape |
| S3 | kd utilisé, jambes | p99 ≤ 3,5 N·m·s/rad ; noter la médiane |
| S4 | kp utilisé | médiane et p99 ; > 400 N·m/rad rare |
| S5 | Robustesse au CoM | tient aux deux bords de `com_shift_m` en x |
| S6 | Loi du drive | rejouer quelques épisodes avec kp_drive = kp / 1,85, couple = 1,85 × Iq : identique à l'arrondi |

## 7. Export et remise à Tim

1. Export du bundle, `verify_export.py` contre la politique torch.
2. Vérifier dans le bundle : `kd_hi` = 3,5 et `nominal_ctrl` du bundle = `nominal_cmd` du plant mesuré
   (valeurs du §2).
3. `python -m pytest controller/deploy/tests/test_drive_gains.py` doit passer (correction d'unités en place).
4. Ne pas déployer : Tim fait le premier essai sur le robot (run figé à l'action 0, harnais juste tendu).

## 8. Suivi

- Nouvelle série : ligne et entrée dans `docs/rl/EXPERIMENTS.md`, dossier `docs/experiments/stand06_<date>_v1/`.
- Un commit par étape (presets, randomisations + tests, config STAND-06, scripts slurm).
- Après des changements de code : `graphify update .` si les hooks git ne sont pas installés.

## 9. Mise à jour du soir : la pose cible (le robot tient debout en MIT)

Le 30/11 au soir, avec le curseur « bassin » de la web UI, **le robot tient debout seul en MIT hold
kp 300 / kd 1 (unités drive) sur les 6 moteurs**, torse à l'horizontale (inclinomètre), harnais sans
tension (journal §5.15–5.16). **C'est la pose que la politique STAND-06 doit atteindre et tenir.**

| repère du modèle (deg) | cam_L | thigh_L | cam_R | thigh_R | hip_roll |
|---|---|---|---|---|---|
| position mesurée | − 5,70 | + 8,40 | + 5,35 | − 8,55 | 0 |
| cible envoyée (avec l'affaissement à kp 300 drive) | − 4,57 | + 8,40 | + 4,57 | − 8,40 | 0 |

Courants mesurés : cames 4,3–5,6 A, cuisses 0 à − 0,4 A ; la table du curseur prédit 5,6–5,8 A et
− 0,8 à − 1,0 A à cet endroit (≈ + 80 mm de bassin depuis la pose stand), et le jumeau mesuré à gains
figés y tient (et tombe en arrière à toutes les positions moins avancées).

Ce que ça change pour STAND-06 :
1. **Pose nominale** : sur `stand_xshape_measured.xml`, poser le modèle aux positions mesurées
   ci-dessus, pieds à plat ; noter le tangage du torse (réel : 0° à l'inclinomètre ; jumeau à gains
   figés : ≈ − 10°) et le reporter à Tim avant d'aller plus loin.
2. **Action 0** : recalculer `nominal_cmd` pour cette pose aux gains d'entraînement (kp 200 / kd 2,5
   N·m aux jambes, 120 / 3,5 aux abductions), dans un fichier ou une variante du plant
   (`stand_xshape_measured_fwd.xml` par exemple), sans écraser `stand_xshape_measured.xml` ; garder
   l'ancien `nominal_cmd` dans la doc.
3. **États initiaux** : autour de cette pose (± 20 mm de bassin, ± 2° de tangage), et non du keyframe
   `stand` d'origine.
4. **Biais IMU** : centré sur − 3,6°, ± 4° (ligne du §4), tant que Tim n'a pas recalibré l'IMU.
5. Si (1) donne un tangage très différent de 0°, s'arrêter et en parler à Tim : c'est le signe d'un
   zéro articulaire à corriger avant d'entraîner.
