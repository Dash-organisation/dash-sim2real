# DASH-01 — Dossier sim-to-real de la tenue debout (02/12/2026)

**But.** Arrêter d'entraîner des politiques « dans le vent ». Ce dossier pose sur la table tout ce que
la chaîne sim → robot suppose, maillon par maillon, en séparant ce qui est **mesuré**, ce qui est
**supposé** et ce qui est **inconnu**. Il liste les écarts ouverts, le test qui tranche chacun, et
les **portes** à passer avant le prochain entraînement et le prochain déploiement.

**Règle proposée (à valider par Tim et Léo-Paul) : pas de nouvel entraînement debout avant que les
portes 1 et 2 (§4) soient passées.**

Légende des statuts : ✅ mesuré sur le robot · 🟡 supposé (CAD, fiche technique, hypothèse) · ❌ inconnu
ou contredit par une mesure.

---

## 1. Ce qui s'est passé le 02/12 (STAND-06 sur le robot)

Bundle `stand06_xshape_measured_fwd_best.npz` (Léo-Paul, 44,2 M pas, plant
`stand_xshape_measured_fwd.xml`). Logs : `logs/2026-12-02_stand06/`.

| | essai suspendu (030005) | run 1 (030237) | run 2 (030432) |
|---|---|---|---|
| départ | harnais, branche « approche » | au sol, depuis SET_POS | au sol, tenu à la main |
| écart articulaire à `default_motor_pos` | jusqu'à 4,8° (suspendu, normal) | **≤ 0,08°** | ≤ 0,11° |
| gravité vue par la politique, axe avant | − 0,104 | **− 0,113** | − 0,177 |
| fin | garde de rythme (85 Hz), 1,5 s | **came G emballée 8 610 ERPM → LIMP, 2,4 s** | 10 s complètes |
| boucle | 85,3 Hz | 90,7 Hz | 92,8 Hz |

Lecture du run 1 :
- **Les angles articulaires étaient ceux de la politique** (≤ 0,08°). Ce n'est pas la pose articulaire.
- **L'IMU montrait exactement la référence de la sim** : la référence (`gravity_body` x = − 0,0505)
  tournée par le biais central de l'entraînement (− 3,6°) donne − 0,1131 ; le robot a donné − 0,1127.
  La politique a vu un départ « nominal ».
- **Le couple de départ est celui de la sim** : à la passation, les cames portent 15–17 N·m (8–9 A),
  la précharge de `nominal_ctrl` (≈ 4,2° au-delà de la pose). Le 30/11, à l'équilibre dans la même
  pose articulaire, le robot n'en demandait que 4,3–5,6 A (≈ 8–10 N·m). Le tangage reste plat 0,25 s,
  puis le robot part en arrière de façon continue jusqu'à 35°.

**Cause : le jumeau et le robot ne sont pas d'accord sur ce que veut dire « cette pose
articulaire ».** C'est l'écart E1 ci-dessous. La politique est bonne pour le robot du jumeau.

Note de procédure : STAND-06 a été construit sur les **angles mesurés** du 30/11 (cames 49,77 /
49,90), comme le demandaient le bilan du 30/11 §4 et le plan d'entraînement §6. Le préflight de
Léo-Paul a fait la vérification prévue (torse à plat ?) et trouvé **− 2,9°** ; l'écart a été noté
dans `docs/experiments/stand06_20261201_v1/STATUS.md` mais pas corrigé avant d'entraîner. Le trou est
dans l'enchaînement, pas dans un choix de Léo-Paul. Ce dossier sert à fermer ce genre de trou.

---

## 2. La chaîne, maillon par maillon

### 2.1 Repères et zéros articulaires — **le maillon le plus sensible**

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Repère normalisé | `norm = signe · (raw − offset)`, 0° = pose d'init à genoux (homing v8) | ✅ | `calibration.py` |
| Pose du zéro | **debout**, `ZERO_POSE_DEG = STAND_POSE_DEG` (cames 55,47 / 55,25, cuisses 17,11 / 16,84, abd − 25), = qpos 0 du MJCF v8 | ✅ (code) | `stand_pose.py` |
| Comment on la tient | **plaque MDF découpée laser, à goupilles** (`dash-cad/fusion/calibration/calibrateur_robot_v5`, `DASH_01_calib_abduc_v3`) | ✅ (existe) | `dash-cad/TIPS.md` |
| Précision de la plaque (trous, goupilles, jeu) | ? | ❌ | jamais mesurée |
| Répétabilité du zéro (deux « Set zero » de suite) | ? | ❌ | jamais mesurée |
| Le zéro est perdu à chaque coupure des moteurs | oui, re-zéro à chaque mise sous tension | ✅ | `calibration.py` |
| Passage normalisé → modèle | `offset = − signe · STAND_POSE_DEG` (`deploy_map.json`) | ✅ (code) | `make_deploy_map.py` |
| Randomisation des zéros à l'entraînement | **± 0,5°** uniforme (`dr_joint_zero_deg`) | ✅ (config) | `BalanceRL/config.py` |
| Sensibilité | la jambe en X amplifie **≈ 5 ×** un écart articulaire en tangage du torse | ✅ (sim) | journal 30/11 §5.13 |
| Tolérance d'une politique | 98 % debout à ± 0,3°, 54 % à ± 2° (Jed, 17/09) | ✅ (sim) | `RLframework/tools/homing_tolerance.py` |

**Conséquence.** Un zéro faux de 0,5–1° sur une came, invisible à l'œil, déplace le torse de
2,5–5°. C'est l'ordre de grandeur de E1. Tant que la précision de la plaque et la répétabilité du zéro
ne sont pas mesurées, rien ne permet de l'exclure.

### 2.2 Géométrie et cinématique

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Géométrie | CAD v8 xshape (export Fusion), liaisons fermées à 1e-11 m | 🟡 | `stand_pose.py` |
| Robot = CAD ? | « plusieurs pièces ne sont pas vissées comme dessiné ; des corrections faites sur place » | ❌ | `dash-cad/TIPS.md` §6 |
| Semelles dans le modèle, aux angles du 30/11 | **1,2° d'écart entre pied G et pied D** | ❌ (modèle seul) | STATUS STAND-06 |
| Semelles sur le robot, même pose | à plat toutes les deux (visuel) | 🟡 | journal 30/11 §5.15 |
| Ressorts de cheville (achille) | dans le modèle (raideur + précharge) ; masse du ressort 0,249 kg comptée puis déposée | 🟡 | journal 30/11 §7 #13 |
| Point mort de la 4-barres | la pose debout est près du point mort : forte amplification | ✅ (sim) | §5.9, §5.13 |

### 2.3 Masses et centre de gravité

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Masse totale | 14,4 kg (balance peu précise) ; modèle 14,54 kg (− 1 %) | ✅ | §5.9 |
| CdG x (avant) | réel + 1,0 ± 1,4 mm ; ancien modèle + 9,7 → **corrigé** dans `stand_xshape_measured` | ✅ | §5.9, §5.14 V2 |
| CdG y | + 2,1 ± 1,2 mm (corrigé) | ✅ | idem |
| CdG z | − 105 à − 115 mm (selon l'appui de la corde) ; modèle − 105,4 | 🟡 ± 5 mm | idem |
| Masses des segments | CAD corrigée (pas pesées) ; jambes = 14 % de la masse | 🟡 | §5.9 |
| Randomisation | CdG ± 30 / 15 / 15 mm, masse globale ± 5 %, par corps ± 10 % | ✅ (config) | config |

**Le CdG mesuré n'explique pas E1** : 9 mm ≈ 0,7° d'inclinaison de tout le robot (§5.9, §5.14 V5).

### 2.4 Actionneurs (4 × AKE90-8, 2 × AK60-39)

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Loi MIT du drive | **Iq = kp·(θ* − θ) + kd·(ω* − ω)**, kp en A/rad, kd en A·s/rad, côté sortie | ✅ | §5.3, §5.10 |
| Conversion au déploiement | gains N·m ÷ (kt × 0,85) : ÷ 1,85 (AKE90-8), ÷ 3,96 (AK60) | ✅ code `cc1bfa5` ; **jamais vérifiée avec une masse connue** | §5.13, §7 #5, #22 |
| Kt effectif | 82–98 % du nominal | 🟡 (randomisé 82–98 %) | plan entraînement |
| Gains de boucle de courant | ≈ ÷ 2,4 des gains d'origine sur les 4 AKE90-8 (tableau §5.11) | ✅ | §5.11 |
| kd_MIT silencieux | ≤ 2 A·s/rad (kd 1 silencieux, kd 5 siffle) ; kd_hi d'entraînement 3,5 N·m·s/rad | ✅ | §5.12 |
| Retard | mesuré ≈ 7 ms ; sim 6–18 ms | ✅ | plan entraînement |
| Affaissement sous charge, MIT kp 300 | cames 0,8–1,1°, cuisses 0–0,2° (codeur vs cible) | ✅ | §5.16 |
| **Où est le codeur ?** (côté moteur, avant le réducteur 8:1 ; ou côté sortie) | ? | ❌ | fiche AKE90-8 à lire |
| **Jeu et élasticité entre codeur et articulation** (réducteur, poussoir, 4-barres, vis) | ? | ❌ | jamais mesuré ; non modélisé (sim rigide) |
| SET_POS (boucle servo du drive) | plus raide que MIT kp 300 ; loi exacte inconnue (intégrateur ?) | 🟡 | — |

### 2.5 IMU (Sense HAT)

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Fréquence | 200 Hz, âge vu par le tick ≈ 1,4 ms | ✅ | journal 20/11 |
| **Référence « à plat »** | torse à plat à l'inclinomètre → IMU lit **− 3,6°** (roulis − 1,3°) : calibration du support décalée d'≈ 4° | ✅ (mesuré) ❌ (pas corrigé, #24) | §5.16 |
| Biais accéléromètre | (− 10, − 16, + 26) mg, échelle 0,996 — retiré dans l'analyse CdG ; **dans le daemon ?** | 🟡 | §5.9 |
| Biais gyro | ≈ (0,94 ; 0,37 ; − 0,54) °/s, à recapturer robot immobile (#18) | ❌ | §5.16 |
| Entraînement | biais de tangage − 3,6 ± 4° par épisode ; rotation ± 1° ; fuite d'accélération 15 % | ✅ (config) | config |

### 2.6 Boucle de contrôle et déploiement

| Élément | Valeur | Statut | Source |
|---|---|---|---|
| Fréquence visée | 100 Hz (la politique a dt constant) | ✅ | |
| Fréquence obtenue (`policy_cli`, sans web UI) | 100 Hz le 20/11 (run 9) ; **85–93 Hz le 02/12** | ✅ | runs |
| Garde de rythme | coupe sous 90 % (90 Hz) | ✅ | `daemon.py` |
| Critère de la checklist | ≥ 99 Hz, `total` p90 < 10 ms : **non tenu le 02/12** (p90 9,5–9,7 ms, max 16–18 ms) | ❌ | |
| Passation debout | maintien SET_POS → 1 trame MIT à `nominal_ctrl` aux gains du bundle | ✅ (code) | `daemon.py` |
| Garde de dégagement workspace | la pose de repos de STAND-06 échoue dans les profils du repo (− 8,6° / − 12°) ; profil du Pi : passé le 02/12 | 🟡 | STATUS STAND-06 |
| Fin de run en « mode POLICY » | vue le 24/11 et le 02/12, non expliquée | ❌ | |

### 2.7 La pose de référence

| | came G | cuisse G | came D | cuisse D | abd |
|---|---|---|---|---|---|
| **cible envoyée le 30/11** (= Home, `HOME_POSE_DEG`, norm.) | 50,90 | 8,71 | 50,68 | 8,45 | − 25 |
| **position mesurée le 30/11** (codeurs, sous charge, MIT kp 300) | 49,77 | 8,71 | 49,90 | 8,29 | − 25 |
| STAND-06 `default_motor_pos` (norm.) | 49,94 | 8,62 | 49,74 | 8,38 | − 25 |

Ce que dit le **modèle** :
- aux **angles cibles** : torse à plat et semelles à plat **par construction** (c'est l'entrée
  + 78 mm de la table du curseur, à 0,11°), cames ≈ 5,6–5,8 A prédits → **d'accord avec le robot** ;
- aux **angles mesurés** : semelles à plat ⇒ torse à **− 2,9°**, semelles décalées de 1,2°,
  14,7 N·m aux cames (≈ 8 A), 5,2 N·m aux cuisses (≈ 2,8 A) → **pas d'accord** (robot : torse à plat,
  4,3–5,6 A et 0 à − 0,4 A).

Le robot, lui, est **aux angles mesurés** (ses codeurs) **avec le torse à plat**. L'écart entre les
deux lignes, ≈ 1,1° aux cames, est exactement ce que le modèle et le robot ne partagent pas.

---

## 3. Les écarts ouverts

### E1 — Aux mêmes angles codeur, le torse du modèle et celui du robot diffèrent de ≈ 3° ❌ (bloquant)

Vu **deux fois**, indépendamment :
- pose A (30/11 §5.13) : articulations à ≈ 1° de la pose debout, modèle torse + 2,0–2,4°, robot
  ≈ 4° d'écart (ouvert, test `depart_setpos`, journal §7 #17, jamais fait) ;
- pose d'équilibre (30/11 §5.16 → préflight STAND-06) : modèle − 2,9°, robot 0°.

C'est E1 qui fait tomber STAND-06 (couple de départ de la sim ≈ 60 % trop fort aux cames).

Hypothèses, de la plus à la moins probable à mon avis, **toutes compatibles avec les données** :
- **H1 — zéros des cames décalés d'≈ 1°** (plaque, goupilles, jeu au moment du « Set zero »).
- **H2 — élasticité ou jeu entre codeur et articulation** : sous charge, le codeur bouge (≈ 1°
  d'affaissement mesuré) mais l'articulation réelle bouge moins, ou autrement, que la sim rigide ne le
  suppose. Si le codeur est côté moteur, le jeu du réducteur et la souplesse du poussoir sont invisibles.
- **H3 — géométrie** de la cheville, de la semelle ou de la 4-barres différente de la CAD (cf. l'écart
  de 1,2° entre les deux semelles du modèle, et « pas vissé comme dessiné »).
- **H4 — IMU** : écarté pour le run du 02/12 (biais couvert et retrouvé à 0,0004 près), mais la
  référence « à plat » n'est toujours pas corrigée (E3).

Tests qui tranchent (robot en LIMP ou en SET_POS, sans politique) :

| # | Test | Ce qu'il dit | Durée |
|---|---|---|---|
| **T1** | **Inclinomètre par segment** : robot debout à Home (SET_POS), mesurer à l'inclinomètre l'angle absolu du torse (plaque), de chaque cuisse, de chaque tibia, de chaque semelle ; relever les codeurs. Comparer à la cinématique du modèle aux mêmes angles codeur. Puis recommencer **suspendu** (pieds en l'air), même cible. | **où** naissent les 3° (quel segment), et s'ils dépendent de la charge (H2) ou non (H1, H3) | 30 min |
| **T2** | **Répétabilité du zéro** : trois « Set zero » de suite sur la plaque (retirer / remettre le robot entre chaque), relever les offsets | l'incertitude réelle des zéros → valeur de `dr_joint_zero_deg` | 15 min |
| **T3** | **Plaque vs CAD** : vérifier sur la plaque les angles qu'elle impose (rapporteur / inclinomètre sur les segments posés dans la plaque) contre `STAND_POSE_DEG` | si la plaque elle-même porte l'erreur (H1) | 15 min |
| **T4** | **Codeur sous charge** : SET_POS à Home, suspendu puis posé ; même chose en MIT kp 300 ; relever codeurs et inclinomètre sur la came / le tibia | sépare l'affaissement vu par le codeur de celui de l'articulation (H2) | 15 min |
| T5 | Fiche AKE90-8 : position du codeur (moteur ou sortie), jeu du réducteur annoncé | borne H2 sans toucher au robot | 5 min |

Une fois la cause trouvée, la correction est l'une de :
- H1 → corriger la plaque ou les zéros (et donc `deploy_map.json` à travers `STAND_POSE_DEG` ou un
  décalage mesuré par joint) ;
- H2 → modéliser la souplesse (raideur série par joint) ou le jeu dans la sim, mesurée en T4 ;
- H3 → corriger la géométrie du modèle (longueurs, points d'attache) jusqu'à reproduire T1.

### E2 — Couple de maintien : sim 14,7 N·m, robot ≈ 9 N·m aux cames ❌

Conséquence attendue de E1 (aux angles cibles, le modèle prédit ≈ 5,7 A, comme le robot). À
revérifier une fois E1 corrigé : c'est un critère de la porte 2.

### E3 — Référence « à plat » de l'IMU décalée de 3,6° ❌ (journal §7 #24)

L'entraînement la couvre (− 3,6 ± 4°), mais au prix d'une plage large. Recalibrer le « à plat »
robot à Home, inclinomètre sur la plaque, puis resserrer la randomisation à ± 1° centrée sur 0.
Aussi : vérifier que le biais accéléromètre mesuré le 30/11 est appliqué par le daemon (ou pas).

### E4 — Biais du gyro ≈ 1 °/s ❌ (#18)

Recapturer robot posé, immobile.

### E5 — Boucle à 85–93 Hz au lieu de 100 ❌

Le 20/11 : 100,0 Hz au run 9 ; le 02/12 : 85–93 Hz avec le même réseau (même architecture, 247 488
paramètres). `send` et `gov` ont des pics de 6–8 ms. À instrumenter sur les logs du 02/12 (quels
ticks, quelles étapes), et vérifier qu'aucun processus ne traîne sur le Pi. Décision à prendre :
garder la garde à 90 % ou viser ≥ 99 Hz avant tout run debout.

### E6 — Conversion des gains jamais vérifiée avec une masse connue 🟡 (#5, #22)

`cc1bfa5` divise par kt × 0,85. Le Kt effectif mesuré est 82–98 %. Un essai masse + levier sur une
came, en MIT, donne la raideur réelle en N·m/rad.

### E7 — Semelles du modèle décalées de 1,2° entre elles ❌

Un écart G/D dans le modèle seul ne peut pas venir du CdG. À relire dans T1 (les deux semelles
réelles sont-elles à plat ?) et dans la CAD (pieds et chevilles G/D).

### E8 — Garde de dégagement du workspace 🟡

La pose de repos de STAND-06 échoue dans les profils du repo, passe sur le Pi. Fixer quel profil est
la référence, et le versionner.

### E9 — Fin de run en « mode POLICY » ❌

Vu deux fois. À lire dans le code de fin de run (`_policy_end`) et les logs d'événements.

### E10 — Passation SET_POS → MIT ou MIT → MIT 🟡

Décision reportée (02/12) : regarder d'abord la passation dans les logs une fois E1 corrigé.

---

## 4. Les portes

### Porte 1 — Mesures sur le robot (Tim) — avant tout nouvel entraînement

- [ ] T1 inclinomètre par segment, debout et suspendu
- [ ] T2 répétabilité du zéro
- [ ] T3 plaque vs CAD
- [ ] T4 codeur sous charge
- [ ] T5 fiche AKE90-8
- [ ] E3 recalibration « à plat » de l'IMU, E4 biais gyro

### Porte 2 — Le jumeau reproduit le robot (Claude / Léo-Paul) — avant tout nouvel entraînement

Le jumeau corrigé, **aux angles codeur mesurés sur le robot**, doit donner :

| Critère | Valeur robot (30/11 + T1) | Tolérance |
|---|---|---|
| tangage du torse, semelles au sol | 0° (inclinomètre) | ± 0,5° |
| les deux semelles à plat | oui | ± 0,5° chacune |
| courant de maintien des cames | 4,3–5,6 A | ± 1 A |
| courant de maintien des cuisses | 0 à − 0,4 A | ± 1 A |
| MIT figé kp 300 / kd 1 drive, à la cible du 30/11 | **tient** (comme le robot) | 10 s, < 2° |
| angles segment par segment (T1) | mesurés | ± 0,5° |
| **rejeu du run 1 du 02/12** (STAND-06, même départ) | **tombe en arrière** | même sens, même ordre de temps |

Le dernier critère est le plus fort : un jumeau qui fait tomber STAND-06 comme le robot est un jumeau
auquel on peut confier le prochain entraînement.

### Porte 3 — Configuration d'entraînement (Léo-Paul)

- [ ] Pose de référence = **angles codeur du robot**, passés par le jumeau corrigé (plus de « angles
  mesurés vs angles cibles » : le jumeau corrigé doit être d'accord avec les deux)
- [ ] `dr_joint_zero_deg` = la répétabilité mesurée en T2 (pas ± 0,5° par défaut)
- [ ] Biais IMU : ± 1° centré sur 0 si E3 fait, sinon − 3,6 ± 4°
- [ ] Souplesse / jeu articulaire randomisés si H2
- [ ] Préflight : la porte 2 repassée sur le plant exact de l'entraînement, consigné dans le STATUS ;
  **un préflight qui échoue arrête l'entraînement** (pas de « continuer en sim »)

### Porte 4 — Avant un run sur le robot (Tim)

- [ ] `verify_export` (parité) et répétition `--mock`
- [ ] boucle ≥ 99 Hz à vide, ou décision explicite (E5)
- [ ] pose de départ : écart ≤ 0,5° partout (le daemon refuse à 1°)
- [ ] courants de maintien à la passation dans ± 1 A de la prédiction du jumeau
- [ ] robot dans le harnais détendu, E-STOP en main, premier run de 3 s

---

## 5. Décisions à prendre (Tim + Léo-Paul)

1. Adopter la règle « pas d'entraînement avant les portes 1 et 2 ».
2. Qui fait la porte 2 (correction du jumeau) : Claude (outils `tools/twin/`) avec Léo-Paul en revue,
   ou l'inverse.
3. Après T1–T4 : quelle correction pour E1 (zéros, souplesse, géométrie, ou plusieurs).
4. E5 : seuil de fréquence exigé avant un run debout.
5. E10 : passation SET_POS → MIT gardée, ou MIT → MIT.

## 6. Sources

Journal 30/11 §5.9–5.16 et §7 ; bilan 30/11 ; plan d'entraînement 30/11 §6 ; `STATUS.md` de
STAND-06 ; `BalanceRL/config.py` (preset `quiet_xshape_measured_fwd`) ;
`BalanceRL/model/quiet_xshape_measured_fwd.json` ; `controller/fixed_gait/webui/calibration.py` ;
`dash-cad/TIPS.md` ; journal 02/12 ; logs `logs/2026-12-02_stand06/`.

---

## English summary

**The standing sim-to-real chain, link by link. Read this before training a new standing policy.**

- Why: STAND-06 fell backward on the robot on 2026-12-02. Its joints started within 0.08° of the policy pose and the IMU matched the simulation exactly. But at those encoder angles the twin has the torso at −2.9°, while the real robot stands level. So the handover applied the simulation's cam torque, about 60% too high.
- For each link (joint zeros and calibration plate, geometry, masses, actuators, IMU, loop and deployment, reference pose), the dossier marks what is measured, assumed or unknown.
- It lists the open gaps E1–E10 and the robot tests that settle them. T1, the key test, measures each segment's angle with an inclinometer and compares it with the twin.
- Four gates come before training and deploying. The strongest: the corrected twin must make STAND-06 fall backward the way the robot did.
