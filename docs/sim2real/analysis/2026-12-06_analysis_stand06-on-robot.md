# STAND-06 sur DASH-01 : pourquoi ça ne tient pas, et quoi changer pour le prochain entraînement

**Pour :** Léo-Paul — **De :** Tim (rédigé avec Claude) — **Date :** 06/12/2026
**Politique testée :** `stand06_xshape_measured_fwd_best.npz` (`stand06_quiet_s2`, checkpoint 44,2 M,
preset `quiet_xshape_measured_fwd`, plant `stand_xshape_measured.xml`).
**Données :** `docs/sim2real/logs/2026-12-06_runs/` (6 logs, 4 vidéos, figure), capture Home
`logs/2026-12-06_pelvis/`, journal [`2026-12-06_journal.md`](../journal/2026-12-06_journal.md).
À lire avec le [dossier sim2real du 02/12](2026-12-02_analysis_sim2real-gaps.md) (écarts E1–E10,
portes 1–4) : ce rapport le met à jour, il ne le remplace pas.

Légende : ✅ mesuré · 🟡 déduit des mesures · ❓ hypothèse à vérifier.

---

## 0. En bref

1. ✅ **Côté robot, la calibration n'est plus en cause.** Zéro de référence au rapporteur, restauré
   à chaque allumage (Set ref) ; changer de zéro n'a déplacé l'équilibre que de < 1°.
2. ✅ **STAND-06 ne tient dans aucun des 5 runs.** Elle tombe soit **en avant à gauche** (≈ 1,3 s), soit
   **en arrière** (≈ 2–2,5 s). Le sens dépend uniquement de l'inclinaison du torse au moment où on
   pose le robot (− 2° → avant, − 6° → arrière). Les pieds ne glissent jamais.
3. ✅ **Dans tous les runs, la politique relâche la cuisse gauche au plancher `kp_lo` = 20 N·m/rad en
   0,2 s**, alors que la cuisse droite reste à 200–230. Sur le robot, la cuisse porte du poids : à
   kp 20 elle plie (10 à 18° d'écart). La politique se prive elle-même de son principal moyen de
   rattrapage.
4. 🟡 **Ce comportement est encouragé par la configuration d'entraînement** : `w_gain` et `w_torque`
   récompensent les raideurs et couples bas, `w_sym = 0` autorise une stratégie gauche ≠ droite, et
   dans le jumeau les cuisses ne portent presque rien (prédit ≈ 1,5 A contre 2,8–4,6 A mesurés).
5. 🟡 **Le domaine d'entraînement est trop étroit pour le robot réel** : départs à ± 2° de tangage
   (robot : 4,7° de dispersion), aucune poussée, pas de gigue de boucle (robot : 93–95 Hz, 1/3 de ticks
   en retard). Et même en sim, la politique est fragile (curriculum arrêté au niveau 2/4, 70/96 en
   rétention stricte).
6. **Le prochain entraînement doit attendre que le jumeau reproduise le robot (porte 2 du dossier).**
   Les changements de configuration proposés sont au §5, avec des valeurs.

---

## 1. Ce qui a changé côté robot depuis STAND-06

| | Avant (30/11 – 02/12) | Maintenant (06/12) |
|---|---|---|
| Zéros articulaires | posés à la main au wizard à chaque allumage | **zero reference au rapporteur sur une cale**, restaurée par Set ref (secteurs de 45° des AKE90-8 corrigés) ✅ |
| Pose Home (équilibre, torse à plat) | + 78 mm au curseur bassin, cames 50,90/50,68, cuisses 8,71/8,45 | **+ 70 mm**, cames 51,47/51,25, cuisses 9,55/9,28 (tient aussi à + 78) ✅ |
| Lancement | web UI | terminal (`policy_cli`), web UI fermée ✅ |

Conséquence pour toi : la pose debout mesurée le 30/11, sur laquelle STAND-06 a été construite, est
toujours valable à < 1° près. **L'écart E1 (torse du jumeau à − 2,9° là où le robot est à plat) ne vient
donc pas des zéros** (hypothèse H1 du dossier quasi écartée). Restent H2 (souplesse / jeu entre codeur
et articulation) et H3 (géométrie). Le test T1 à l'inclinomètre doit trancher.

## 2. Ce qu'on a observé

| Run | Tangage au départ* | Durée | Fin | Issue (vidéo) |
|---|---|---|---|---|
| R1 09:32 | − 5,7° | 2,5 s | arrêt opérateur | arrière |
| R3 09:52 | **− 2,3°** | 1,3 s | garde workspace genou G | **avant-gauche**, genou G plie |
| R4 09:56 | − 5,9° | 2,5 s utiles | retenu à la main | arrière |
| R5 09:58 | **− 1,7°** | 1,2 s | garde workspace genou G | **avant-gauche**, genou G plie |
| R6 10:01 | − 6,4° | 2,1 s | came G emballée (10 500 ERPM) → LIMP | arrière, sur les fesses |

\* `asin(grav_x)` du log, < 0 = en arrière (sens confirmé par les vidéos). R2 (09:46) ne compte pas :
arrêt dur à l'armement (télémétrie périmée, web UI ouverte). Heures : horloge du Pi.

![Tangage, raideur et écart de la cuisse gauche](../logs/2026-12-06_runs/fig_runs_pitch_kp_cuisse_gauche.png)

- ✅ Au départ, les six articulations sont à ≤ 0,1° de la pose de la politique dans les 5 runs. Le
  tangage du torse, lui, varie de 4,7°. Sur sol plat, ce n'est possible que si les semelles ne sont pas
  posées à plat de la même façon (talon / pointe) ou si le harnais porte une partie du poids.
- ✅ Les deux runs « avant » sont quasi identiques, les trois « arrière » aussi : la politique est
  déterministe, et sa réponse bascule entre deux stratégies selon le tangage initial.
- ✅ Vidéos : les semelles restent posées jusqu'à la chute. C'est la jambe gauche qui plie (avant) ou
  le torse qui tourne en arrière jambes presque droites (arrière).

## 3. Analyse de la politique

### 3.1 Le relâchement de la cuisse gauche (le point principal)

✅ **Les faits.** En 0,2 s, kp de la cuisse gauche passe de ≈ 130 à 20 (le plancher), dans les 5 runs, et
y reste (moyenne 23–38 sur un run). La cuisse droite reste à 200–230. Avec kp 20, l'écart
mesure − consigne de la cuisse gauche atteint 10–15° (runs arrière) ou + 18° (runs avant, la jambe
plie sous le poids).

🟡 **Ordre de grandeur.** Conversion du bundle : 200 N·m/rad ↔ 108 A/rad, donc ≈ 1,85 N·m par ampère.
À Home, la cuisse droite porte 4,6 A ≈ 8,5 N·m et la gauche 2,8 A ≈ 5 N·m. Sans couple d'anticipation
(il n'y en a pas), l'affaissement statique vaut couple / kp :

| kp cuisse (N·m/rad) | affaissement sous 5 N·m | sous 8,5 N·m |
|---|---|---|
| 20 (plancher actuel) | 14° | 24° |
| 50 | 6° | 10° |
| 100 | 3° | 5° |
| 200 (nominal) | 1,4° | 2,4° |

À kp 20, une cuisse porteuse ne peut pas tenir la pose : c'est exactement ce qu'on voit.

🟡 **Pourquoi la politique le fait.** Trois éléments de la configuration vont dans ce sens :
- `w_gain = 0.02` (pénalité sur kp / kp_hi moyen) et `w_torque = 0.5` (pénalité sur (τ/τ_peak)²)
  **récompensent le relâchement** de toute articulation dont la sim n'a pas besoin. Le commentaire de
  `config.py` le dit déjà : avec 0,1, la première campagne avait fait descendre Kp de 200 à 92–130.
- **Dans le jumeau, les cuisses ne portent presque rien** à cette pose : − 1,5 A prédit (cames
  6,4 A). Sur le robot à Home : cames ≈ 0,4 A, cuisses 2,8–4,6 A. Le jumeau ne voit donc aucun coût à
  relâcher une cuisse ; le robot, si.
- **`w_sym = 0`** dans tous les presets `stand_*` (donc `quiet_xshape_measured_fwd`) : rien n'empêche
  une stratégie asymétrique. ❓ Le côté gauche a pu être choisi parce que le jumeau est lui-même
  asymétrique à cette pose (semelles à + 3,52° et + 2,32°, cf. STATUS de STAND-06 : la jambe gauche y
  est probablement moins chargée).

❓ **À vérifier en premier (rapide, de ton côté)** : rejouer la politique dans le plant d'entraînement
depuis la pose de référence et tracer kp par joint. Si la cuisse gauche part aussi au plancher en sim,
c'est appris (et le §5.1 corrige). Sinon, c'est l'observation réelle qui l'y pousse (et le problème
est dans le jumeau ou l'IMU).

### 3.2 Les cames et les deux issues

✅ Selon le tangage initial :
- **départ ≈ − 2° (R3, R5)** : la politique descend aussi les cames à kp ≈ 20 (moyenne sur 0,5 s :
  57–67 / 73–83, puis 20 / 20). Les cames se déchargent (7 A → 0,1–1 A), la jambe gauche s'effondre,
  le robot part en avant-gauche ;
- **départ ≈ − 6° (R1, R4, R6)** : elle raidit les cames (kp 240–400, 15–23 A) pour se redresser, mais
  la cuisse gauche reste molle et le torse part en arrière à ≈ − 3 °/s puis accélère. Fin typique :
  la came gauche s'emballe (10 500 ERPM en R6, 8 610 ERPM le 02/12) et la sécurité relâche tout.

🟡 Aucune des deux stratégies n'est un équilibre sur le robot : il n'y a **pas de bon départ** pour
cette politique.

### 3.3 Sensibilité au tangage de départ et rôle de l'IMU

- ✅ Entraînement : départs à **± 2°** de tangage et ± 20 mm de bassin autour de la référence
  (STATUS STAND-06). Robot : **4,7°** de dispersion à angles identiques.
- ✅ Biais IMU randomisé à **− 3,6 ± 4°** (`dr_imu_pitch_bias_deg`). La politique ne peut donc pas
  savoir, au départ, si un tangage lu de − 6° est réel ou un biais. Elle doit l'inférer avec le bloc
  lent (constantes 0,3 / 0,5 / 2 s). Or les chutes se jouent en **1,2 à 2,5 s** : avant que
  l'intégrateur lent ait convergé. 🟡
- ❓ On ne sait pas encore si le daemon applique la correction « à plat » de l'IMU (E3) : selon le cas,
  − 2° lu correspond à − 2° ou à ≈ + 1,6° réels. C'est à fixer côté robot (E3) **avant** de choisir la
  plage de randomisation.

### 3.4 Domaine d'entraînement et robustesse en sim

- ✅ **Aucune poussée** (`push_level_mps` 0), tâche « rester immobile en pose » uniquement. La
  politique n'a jamais appris de rattrapage actif d'une vraie chute.
- ✅ **Pas de gigue de boucle** : les presets `stand_*` mettent `ctrl_jitter_ms = 0` et
  `ctrl_drop_prob = 0`. Robot : 93–95 Hz réalisés, 33–37 % de ticks en retard (E5). Le retard de
  commande (6–18 ms) est bien randomisé.
- ✅ Raideurs : `dr_kp = 0`, `dr_kv = 0`, seul un multiplicateur global 0,965–1,153 est tiré.
- ✅ **Fragile même en sim** : curriculum arrêté au niveau 2 sur 4 ; `best` (44 M) = 86/96 sur 12 s
  mais 70/96 en rétention stricte 30 s ; `final` (100 M) se dégrade à 13/96. Taux de survie par
  niveau : 1,0 / 1,0 / 0,81 / 0,81 / 0,75.
- ✅ **La pose de repos exportée viole la garde de dégagement du workspace** (− 8,56° contre + 1° requis,
  STATUS §Deployment bundle). C'est pour ça que R3 et R5 ont été coupés au genou gauche dès que la
  jambe a plié.

### 3.5 Ce qui va bien

- ✅ Parité export ↔ sim (2e−6), répétition mock, angles de départ à ≤ 0,1° : la chaîne de
  déploiement fait ce qu'elle doit.
- ✅ Sécurités : garde workspace et garde de vitesse ont coupé chaque chute. Températures ≤ 46 °C.

## 4. Ce qui ne va pas côté jumeau (à corriger avant tout entraînement)

| Écart | État au 06/12 | Effet sur la politique |
|---|---|---|
| **E1** torse du jumeau à − 2,9° là où le robot est à plat | ouvert ; **zéros écartés** (§1) ; reste souplesse (H2) ou géométrie (H3) | la politique part d'un état qu'elle n'a jamais vu |
| **E2** répartition de la charge | **inversée** : jumeau = cames (6,4 A), robot = cuisses (2,8–4,6 A) ✅ | relâcher une cuisse est gratuit en sim, fatal sur le robot |
| **E3** « à plat » de l'IMU | ouvert | randomisation large (± 4°) qui rend le départ ambigu |
| **E5** boucle 93–95 Hz | inchangé | non entraîné (pas de gigue) |
| Courants en double appui | 🟡 pour < 1° d'écart de pose, la charge est passée des cames (30/11) aux cuisses (06/12) | ❓ efforts internes entre les deux jambes : un courant de maintien seul ne mesure pas bien le poids ; le critère « courants » de la porte 2 est à reformuler |

**Attention au raccourci « déplacer le centre de masse de 70 mm ».** Le robot tient torse à plat à
+ 70…78 mm au curseur bassin, mais le CdM au fil à plomb n'est qu'à ≈ 9 mm du modèle (30/11) et la
pose du modèle (0 mm) est elle aussi statiquement stable dans le jumeau. Les 70 mm sont la traduction
de E1, pas une masse mal placée. Corriger le CdM seul ne suffira pas.

## 5. Recommandations pour le prochain entraînement

Dans l'ordre. Les valeurs sont des propositions de départ, à discuter.

### 5.1 Empêcher le relâchement d'une jambe porteuse (priorité 1)

| Paramètre | Actuel | Proposé | Pourquoi |
|---|---|---|---|
| `kp_lo` cames / cuisses | 20 N·m/rad | **≥ 100** (par joint ; hanches inchangées) | à 100, l'affaissement sous la charge réelle reste ≤ 5° (§3.1) |
| `w_gain` | 0.02 | **0** pour le debout (ou ne pénaliser que kp > nominal) | ne plus récompenser la mollesse |
| `w_sym` | 0 | **0.5** (défaut de `config.py`) | interdire une stratégie gauche ≠ droite sur un robot symétrique |
| `dr_kp`, `dr_kv` | 0, 0 | 0.15, 0.20 (défauts) | robustesse à la raideur réelle (conversion de gains, E6) |

Alternative si tu veux garder des gains variables bas : ajouter une pénalité sur l'écart
mesure − consigne des articulations porteuses (une jambe qui plie doit coûter).

### 5.2 Corriger le jumeau d'abord (porte 2)

- Attendre T1 (inclinomètre par segment, côté Tim) pour savoir si E1 vient de la souplesse ou de la
  géométrie, puis corriger le jumeau.
- Critères de sortie : à la pose Home mesurée, torse à plat ± 0,5° ; **répartition cames / cuisses
  proche du robot** (cuisses porteuses) ; et **rejeu des départs réels** (§5.4) qui tombe comme le
  robot (avant-gauche depuis − 2°, arrière depuis − 6°) avec la politique actuelle.

### 5.3 Élargir le domaine là où le robot sort

| Paramètre | Actuel | Proposé | Mesure qui le justifie |
|---|---|---|---|
| fenêtre de tangage au reset | ± 2° | **± 4°**, centrée sur le départ réel (test T6 de Tim) | 4,7° de dispersion mesurée |
| `dr_imu_pitch_bias_deg` | (− 3,6, 4) | **(0, 1)** une fois E3 fait côté robot | supprime l'ambiguïté au départ |
| `ctrl_jitter_ms` / `ctrl_drop_prob` | 0 / 0 | **≈ 3 ms / ≈ 0,05** | 93–95 Hz, 33–37 % de ticks en retard |
| poussées | aucune | petites poussées (≈ preset `recover_*`, niveau bas) | apprendre un vrai rattrapage |
| répartition de charge | — | randomiser ce qui la gouverne (zéros `dr_joint_zero_deg` ≥ 1°, liaisons, souplesse si H2) | la charge bascule cames ↔ cuisses pour < 1° (§4) |

### 5.4 Un jeu d'évaluation « départs réels »

Ajouter à l'évaluation les **états initiaux des 5 runs** (angles, tangage, roulis du log, t = 0).
Critère d'export : tenir 10 s depuis chacun **dans le jumeau corrigé**. Les logs sont dans
`logs/2026-12-06_runs/policyrun_*.npz` (colonnes dans `meta_json`, ordre actionneurs du modèle).

### 5.5 Avant export

- Vérifier la garde de dégagement du workspace pour la pose de repos (actuellement − 8,56°).
- `verify_export`, répétition `--mock`, et le préflight de la porte 2 consigné dans le STATUS.

## 5bis. Quelle pose la politique doit-elle viser : la consigne ou la pose réelle ?

Il y a **plusieurs « poses debout »** et il faut en choisir une explicitement. Toutes en degrés
normalisés de la web UI (gauche / droite, abd = − 25° partout) puis en repère modèle (degrés, ordre
`hip_roll_L, cam_L, thigh_L, hip_roll_R, cam_R, thigh_R`, 0 = `STAND_POSE_DEG`).

| # | Pose | came G / D | cuisse G / D | repère modèle (cam_L, thigh_L, cam_R, thigh_R) | Repère de zéro |
|---|---|---|---|---|---|
| P0 | `STAND_POSE_DEG` (qpos0 du modèle, 0 mm) | 55,47 / 55,25 | 17,11 / 16,84 | 0, 0, 0, 0 | — |
| P1 | STAND-06 : pose de référence entraînée = mesure du 30/11 (`default_motor_pos`) | 49,94 / 49,74 | 8,62 / 8,38 | − 5,53, + 8,49, + 5,51, − 8,46 | **ancien zéro (main)** |
| P2 | STAND-06 : consigne à action nulle (`nominal_ctrl`) | 54,17 / 53,90 | 7,12 / 6,92 | − 1,30, + 9,99, + 1,35, − 9,92 | ancien zéro |
| P3 | Home du 30/11 (consignes, + 78 mm) | 50,90 / 50,68 | 8,71 / 8,45 | − 4,57, + 8,40, + 4,57, − 8,39 | ancien zéro |
| **P4** | **Home du 06/12 : consignes envoyées (+ 70 mm)** = `HOME_POSE_DEG` | **51,47 / 51,25** | **9,55 / 9,28** | − 4,00, + 7,56, + 4,00, − 7,56 | **zero reference** ✅ |
| **P5** | **Home du 06/12 : pose réelle mesurée** (MIT kp 300 / kd 1, robot debout immobile) | **51,27 / 51,25** | **9,11 / 8,34** | − 4,20, + 8,00, + 4,00, − 8,50 | **zero reference** ✅ |

Signes normalisé → modèle (déduits de `deploy_map` et vérifiés sur la pose de départ affichée par
`policy_cli` : came G 49,9) : `cam_L = +(n − P0)`, `thigh_L = −(n − P0)`, `cam_R = −(n − P0)`,
`thigh_R = +(n − P0)`, hanches 0 à abd − 25°.

Lecture du tableau :
- **P2 − P1 est l'affaissement que le jumeau prévoit** entre la consigne et la pose sous charge :
  cames + 4,2° (consigne au-dessus de la pose), cuisses − 1,5°. **Sur le robot, P4 − P5 vaut
  cames 0,0–0,2°, cuisses + 0,4 / + 0,9°** : le robot s'affaisse surtout aux cuisses, le jumeau
  surtout aux cames. C'est l'écart E2 (répartition de la charge) vu sous un autre angle.
- P1 et P3 sont dans l'**ancien** repère de zéro ; P4 et P5 dans le **nouveau**. Les deux repères
  diffèrent de < 1° (§1), mais il faut désormais utiliser P4 / P5.
- Le robot tient aussi à + 78 mm : l'équilibre est une plage, P4/P5 en est un point mesuré.

**Décision proposée (à valider par Tim et Léo-Paul) :**
1. **La référence de la tâche (ce que la politique doit tenir) = P5, la pose réelle mesurée.**
   C'est ce que les codeurs lisent quand le robot tient debout ; c'est ce que la politique observe.
2. **La consigne nominale (action nulle) n'est pas imposée** : elle se déduit du jumeau corrigé comme
   la consigne qui, sous charge simulée, s'affaisse jusqu'à P5 (comme pour STAND-06). Critère de
   jumeau : cette consigne doit tomber à ≤ 0,5° de **P4** (la consigne qui donne P5 sur le robot,
   avec kp 300 drive en MIT). Si elle tombe à 4° comme aujourd'hui aux cames, le jumeau est faux.
3. **La pose de départ des runs** (`policy_cli pose`) = P5 elle-même (le bundle l'exporte dans
   `default_motor_pos`), pour que le départ réel et le départ simulé coïncident.

---

## 6. Ce que Tim fait côté robot

- T1 : inclinomètre par segment, à Home, debout puis suspendu (cause de E1).
- **T6 (nouveau)** : déposer 3 fois le robot à la pose de la politique, relever IMU + inclinomètre et
  talon / pointe ; trouver une méthode de pose répétable à ± 0,5°.
- E3 : recalibrer le « à plat » de l'IMU et confirmer si le daemon l'applique.
- Porte 4 : ajouter « tangage au départ dans ± 0,5° de la prédiction du jumeau ».
- Workspace : vérifier / régénérer le profil actif pour la pose de repos.

## 7. Questions pour toi

1. En sim, la cuisse gauche part-elle aussi au plancher de kp depuis la pose de référence (§3.1) ?
2. Pourquoi `w_sym = 0` pour les presets debout : choix délibéré (asymétrie du plant) ou héritage ?
3. Un plancher de kp par joint est-il simple dans `gain_map`, ou préfères-tu la pénalité sur l'écart ?
4. Le jumeau peut-il reproduire « cuisses porteuses » avec la géométrie actuelle, ou faut-il la
   souplesse (H2) ?

## 8. Sources

- Logs : `logs/2026-12-06_runs/policyrun_20260823_{093235,095216,095640,095810,100101}_*.npz`
- Vidéos (hors git) : même dossier, `video_R{3,4,5,6}_*.MOV` ; planches `frames_R*.jpg`
- Capture Home : `logs/2026-12-06_pelvis/pelvis_20260823_090340_+70mm.json`
- Configuration : `BalanceRL/config.py` (presets `stand_xshape_measured_fwd`, `quiet_xshape_measured_fwd`)
- Entraînement : `docs/experiments/stand06_20261201_v1/STATUS.md`
- Contexte : `docs/sim2real/analysis/2026-12-02_analysis_sim2real-gaps.md`, journal du 06/12

---

## 9. Mode d'emploi pour un agent (Claude) : « here you have, do it »

Si tu confies ce fichier à un agent, voici le travail attendu, dans l'ordre. **Il s'arrête et demande
à chaque point marqué ⛔.**

**Règles :** suivre `CLAUDE.md` du dépôt (graphify d'abord, branche `train/<sujet>`, pas de push sans
accord, fichiers > 1 MiB jamais commités). **Aucune commande robot** (pas de `policy_cli`, pas d'API
`:8081`, pas de `deploy_to_pi.sh` sans `--check`). Ne jamais modifier `archive/`, les checkpoints
existants ni `stand_xshape_measured.xml` en place : créer de nouveaux fichiers.

**Étape A — diagnostic en sim (avant toute modification).**
1. Charger `controller/deploy/bundles/stand06_xshape_measured_fwd_best.npz` dans le plant
   `BalanceRL/model/stand_xshape_measured.xml` (mêmes outils que la « Full CAD replay » du STATUS
   STAND-06) et le faire tourner 10 s depuis :
   a. sa pose de référence (P1, torse − 2,9°) ;
   b. les **états initiaux des 5 runs réels** : `logs/2026-12-06_runs/policyrun_*.npz`,
      première ligne de `data` (colonnes dans `meta_json["columns"]` : pos6 en rad repère modèle,
      grav3, gyro3).
2. Tracer kp par joint et l'écart mesure − consigne. **Livrable :** un tableau « en sim, la cuisse
   gauche part-elle au plancher kp 20 ? oui / non, depuis quels départs », et « le jumeau tombe-t-il
   comme le robot (avant-gauche depuis − 2°, arrière depuis − 6°) ? ».
3. ⛔ Rapporter ces résultats à Tim et Léo-Paul avant l'étape B.

**Étape B — jumeau (porte 2).** Ne pas commencer sans le résultat de T1 (inclinomètre, côté Tim).
Corriger le jumeau pour que, aux angles P5, le torse soit à plat (± 0,5°), les deux semelles à plat,
et que la consigne qui donne P5 sous charge tombe à ≤ 0,5° de P4 (§5bis). Livrable : un nouveau
modèle `stand_xshape_<suffixe>.xml` et un STATUS de validation. ⛔ Validation humaine.

**Étape C — configuration d'entraînement.** Nouveau preset (ne pas modifier les anciens), à partir de
`quiet_xshape_measured_fwd`, avec :
- référence de pose = **P5** (§5bis), départs = états réels de l'étape A1b inclus dans la banque de
  resets, fenêtre de tangage ± 4° ;
- `kp_lo` ≥ 100 N·m/rad sur cames et cuisses (hanches inchangées), `w_gain` = 0, `w_sym` = 0.5,
  `dr_kp` = 0.15, `dr_kv` = 0.20 ;
- `ctrl_jitter_ms` ≈ 3, `ctrl_drop_prob` ≈ 0.05 ; petites poussées (niveau bas du preset `recover_*`) ;
- `dr_imu_pitch_bias_deg` = (0, 1) **seulement si** Tim confirme E3 corrigé, sinon garder (− 3.6, 4).
Ajouter les tests unitaires du preset (comme ceux de STAND-06). ⛔ Revue de Léo-Paul avant Izar.

**Étape D — critères avant export** (tous obligatoires) :
- en sim, depuis chacun des 5 départs réels : tient 10 s sans chute ;
- kp moyen de chaque came / cuisse ≥ 100 sur un run ; écart mesure − consigne ≤ 5° ;
- garde de dégagement du workspace ≥ + 1° à la pose de repos exportée (voir STATUS STAND-06) ;
- `verify_export` (parité) et répétition `--mock` ;
- un STATUS dans `docs/experiments/<série>/` et une entrée dans `docs/rl/EXPERIMENTS.md`.

**Ce que l'agent ne décide pas seul :** le choix P5 vs P4 (§5bis, à valider), la cause de E1 (T1),
le lancement d'un entraînement long, tout run sur le robot.

---

## English summary

**Why STAND-06 does not stand on DASH-01 and what to change before the next training (for Léo-Paul).**

- In every run the policy floors the left-thigh kp to 20 N·m/rad within 0.2 s while the right thigh stays at 200–230; on the robot the thighs carry 2.8–4.6 A, so the leg folds (a 5–8.5 N·m load at kp 20 is 14–24° of sag).
- The config encourages it: `w_gain` and `w_torque` reward low gains, `w_sym = 0` in every standing preset, and in the twin the thighs carry almost nothing (cams do).
- The domain is too narrow: start pitch ±2° (robot spread 4.7°), no pushes, no loop jitter (robot 93–95 Hz), IMU bias −3.6 ± 4° that hides the true start pitch during the 1–2.5 s a fall takes.
- Proposed: per-joint kp floor ≥ 100 on cams and thighs, `w_gain` 0, `w_sym` 0.5, gain randomisation back on, start pitch ±4°, loop jitter, small pushes, an evaluation set built from the five real starts, and the twin fixed first (gate 2 of the 2026-12-02 dossier).
