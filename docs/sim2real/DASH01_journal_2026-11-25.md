# DASH-01 — Journal du 25 novembre 2026 : l'oscillation vit dans le mode MIT du drive

Suite de `DASH01_journal_2026-11-24.md`. Branche `hw/mit_bench`. Plan du banc :
`DASH01_plan_banc_came_2026-11-25.md` ; outils : `controller/tools/mit_bench.py` (Pi) et
`tools/mit_bench/analyze.py` (Mac), mode d'emploi `tools/mit_bench/README.md`.
Données et figures : `Logs/DASH01_banc_came_2026-11-25/`.

**Résultat principal.** Sur un AKE90-8 seul (came gauche, détachée de la jambe), l'oscillation se
reproduit avec **la même signature sonore** que sur le robot debout. Une fois lancée, elle **continue
en MIT même avec kp = kd = 0**, et elle **s'arrête instantanément dès qu'on envoie `SET_CURRENT 0`**
(mode courant servo). Les modes servo (SET_POS, SET_CURRENT, SET_RPM) n'ont jamais oscillé.
L'oscillation est donc portée par le **chemin force control (MIT) du firmware**, pas par la mécanique
de la jambe, ni par nos gains, ni par la loi kp/kd.

---

## 1. Consigne de sécurité (mise à jour)

- **Pour arrêter une oscillation : `SET_CURRENT 0` (ou LIMP), tout de suite.** Une trame MIT à
  gains nuls (`mit.limp_payload()`) **ne l'arrête pas** : sur le banc, l'oscillation a continué à
  pleine amplitude (Iq ± 12–15 A) pendant toute la seconde de trames MIT nulles (§5.4).
- `_stream_limp` du daemon envoie `SET_CURRENT 0` **et** la trame MIT nulle à chaque tick : c'est
  ce qui marchait le 24/11. Ne pas changer cet ordre.
- Toujours pas de MIT sous charge sur le robot tant que la cause n'est pas corrigée.

## 2. Résumé

| Hypothèse | Verdict 25/11 | Preuve principale |
|---|---|---|
| H1 : chemin MIT du firmware | **retenue, forte** | l'oscillation continue sous MIT kp = kd = 0 et s'arrête net au `SET_CURRENT 0` (§5.4) ; MIT engagé à vide = raies faibles à 7,1 / 7,6 / 9,3 kHz absentes en servo (§5.3) |
| H2 : boucle de courant du drive, en général | **affaiblie** | en `SET_CURRENT` (même boucle de courant, consigne nulle) : jamais d'oscillation, même juste après une oscillation à 15 A. Reste possible : le MIT utilise la boucle de courant avec un autre réglage (question pour CubeMars) |
| H3 : mécanique de la jambe | **éliminée** pour le bruit | came libre, sans jambe : mêmes raies (≈ 700 Hz + harmoniques, ≈ 7,1 kHz) que le robot debout en politique (§5.1, §5.3) |
| H4 : saturation à fort courant | **pas nécessaire** | l'emballement part à 2–4 A sous appui ; une fois lancé il monte à 12–17 A |
| kd = 5 (le maximum, celui de la politique) | **facteur aggravant** | kd 5 : 4 emballements sur 4 ; kd 1 : 2 sur 8 ; kd ≤ 0,5 : 0 sur 8 (§5.2) |

Ce que j'avais dit en cours de journée puis **corrigé** après lecture des `.npz` :
- « A4b (servo SET_RPM) oscille aussi à 17 A » → **faux** : le SET_RPM est propre ; le bruit
  vient de la relâche en MIT nul qui suit, à 1 rad/s (§5.4).
- « kd 1 est calme » → **seulement au run 2** : au run 1, A2d (kp 50 / kd 1) et A2g (kp 200 / kd 1)
  se sont aussi emballés sous appui.

## 3. Ce qu'on a fait, dans l'ordre

1. **Lecture du manuel CubeMars** (« V3 Drive Software User Manual » V1.0.1, juin 2026) : §7.1.
2. **Session dans l'outil CubeMars** : lecture des gains, identification moteur et encodeur à vide
   sur la came gauche, puis abandon de l'outil pour les essais (il ne permet pas de scripter, ni
   d'enregistrer proprement) : §7.2.
3. **Enregistrement B** : robot debout, SET_POS puis politique (MIT) puis LIMP : §5.1.
4. **Méthode** : une seule question (« d'où vient l'oscillation ? »), quatre hypothèses avec leurs
   prédictions, le reste en liste de côté (§4).
5. **Banc came libre** écrit par Claude Code d'après le plan, puis trois sessions :
   `…172204` (interrompue après A0, sans intérêt), **run 1** `…172637` (sans audio) et
   **run 2** `…173124` (avec audio `audio_run2.m4a`).
6. Analyse : tableau du banc, audio aligné sur le tapotement, relâches.

L'horloge du Pi est fausse (pas de RTC ni de NTP) : les fichiers portent `20260822_*`.

## 4. Méthode

### 4.1 Les hypothèses et leurs prédictions

| | H1 : chemin MIT | H2 : boucle de courant | H3 : mécanique | H4 : saturation |
|---|---|---|---|---|
| came libre, MIT, sans toucher | oscille ou raie | possible, faible | **rien** | rien |
| came libre, MIT kp = kd = 0 | oscille ou raie | rien | rien | rien |
| fréquence quand la mécanique change | fixe | fixe | **change** | fixe |
| servo au même courant | silencieux | **oscille aussi** | silencieux | **oscille aussi** |

Règles : un seul changement par essai ; prédiction écrite avant ; tout ce qui n'est pas la question
du jour va dans une liste de côté (§8).

### 4.2 Le montage

- Came gauche (`can1`, id `105`) vissée sur le moteur, **non reliée à la jambe** : petite inertie,
  rotation libre, on peut appuyer dessus à la main ; un emballement ne casse rien.
- Daemon arrêté, autres drives en LIMP, batterie 50–51 V sans chargeur.
- Téléphone en enregistrement continu à environ 20 cm de la came.

### 4.3 Le banc (`mit_bench.py --phase A`)

Commande à 100 Hz, lecture des trames d'état à 200 Hz (pos, vitesse ERPM, Iq, température, erreur).
Étapes, dans l'ordre, chacune séparée par 3 s à 0 A :

| id | commande | réglage | consigne |
|---|---|---|---|
| SYNC | SET_CURRENT 0 | — | un tapotement sec (repère audio + Iq) |
| A0 | SET_CURRENT 0 | — | ne pas toucher (bruit de fond) |
| A1 | SET_POS à la position mesurée | servo | 5 s sans toucher + 10 s d'appui |
| A2a | MIT | kp 0, kd 0 | sans toucher |
| A2b | MIT | kp 0,1, kd 0,1 | sans toucher |
| A2c | MIT | kp 5, kd 0,5 | sans toucher + appui |
| A2d | MIT | kp 50, kd 1 | sans toucher + appui |
| A2e | MIT | kp 50, kd 0,1 | sans toucher + appui |
| A2f | MIT | kp 50, kd 5 | sans toucher + appui |
| A2g | MIT | kp 200, kd 1 | sans toucher + appui |
| A3a | MIT amortisseur | kp 0, kd 1 | tourner la came à la main |
| A3b | MIT amortisseur | kp 0, kd 5 | tourner la came à la main |
| A4a | MIT vitesse | kp 0, kd 1, v_des +1 rad/s | ne pas toucher |
| A4b | SET_RPM | +1604 ERPM (≈ 1 rad/s en sortie) | ne pas toucher |

Cible MIT = position mesurée au début de l'étape. Sécurités : kp ≤ 200, kd ≤ 5, |v| > 3 rad/s,
|Iq| > 15 A, T ≥ 60 °C, code d'erreur, silence > 50 ms, détecteur d'emballement (écart-type d'Iq
sur 90 ms > 3 A pendant 0,3 s, ou vitesse qui change de signe sur > 30 % des trames). Chaque arrêt
« relâche » : 1 s de trame MIT nulle **puis** `SET_CURRENT 0`. C'est cette séquence qui a donné,
sans le vouloir, l'expérience décisive (§5.4).

**Mesures.** `I_ripple_A` = écart-type d'Iq autour de sa moyenne glissante sur 90 ms ; `v_flip` =
part des trames où la vitesse change de signe. Iq lu à 200 Hz ne voit qu'un **repli** d'une
oscillation à plusieurs centaines de Hz : il dit *qu'il y a* une oscillation et son amplitude, pas
sa fréquence. La fréquence vient de l'audio.

**Audio.** Alignement sur le tapotement de SYNC (`analyze.py --audio`, décalage audio − session
= 4,68 s au run 2, ± 0,1 s). Spectre moyen par étape comparé à A0 : on garde les raies > 15 dB
au-dessus du fond.

### 4.4 Refaire le banc

```bash
# Pi, daemon arrêté, came détachée
cd ~/running_robot/robot
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A --dry-run
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A
# Mac, depuis code/dash-sim2real
python3 tools/mit_bench/analyze.py <session>.npz --audio <enregistrement>.m4a --out <dossier>
```

## 5. Résultats

### 5.1 Robot debout, SET_POS puis politique (enregistrement B)

![](Logs/DASH01_banc_came_2026-11-25/robot_debout_politique_B_spectrogramme.png)

- 0–11,6 s, SET_POS debout : presque silencieux (petite famille à 311 Hz).
- 11,6 s, départ de la politique (MIT) : début brutal, puis régime **stable** pendant 10 s, environ
  +20 dB sur tout le spectre ; 21,8 s, LIMP : arrêt net.
- Raies fixes (± 0,2 %) : **734 Hz** (+38 dB, harmoniques 3 et 5 : 2203, 3690 Hz), **1444 Hz**
  (+39 dB, une seconde famille), un groupe de **4 raies à 7037–7111 Hz** (+50 à +54 dB, ≈ 25 Hz
  d'écart), **8530 Hz** (+56 dB). Rien de marqué à 2,5 kHz (note du 24/11, à revérifier).

### 5.2 Le banc : déroulé des deux runs

| étape | kp / kd | run 1 : issue (Iq max) | run 2 : issue (Iq max) |
|---|---|---|---|
| A1 SET_POS | servo | ok (5,2 A) | ok (4,3 A) |
| A2a | 0 / 0 | ok | ok |
| A2b | 0,1 / 0,1 | ok | ok |
| A2c | 5 / 0,5 | ok (2,2 A) | ok (2,6 A) |
| A2d | 50 / 1 | **coupure à 15,5 A** (oscillation) | ok (3,4 A) |
| A2e | 50 / 0,1 | ok (2,4 A) | ok (4,5 A), **bruit tonal** |
| A2f | 50 / 5 | **emballement** (14 A) | **coupure à 15,9 A** |
| A2g | 200 / 1 | **coupure à 15,2 A** | ok (4,2 A) |
| A3a | 0 / 1, tourné | ok | ok |
| A3b | 0 / 5, tourné | **emballement** (14,6 A) | **emballement** (13,7 A) |
| A4a | MIT v_des 1 rad/s | ok | ok |
| A4b | SET_RPM | coupure à 17,2 A, **puis oscillation pendant la relâche MIT** | idem (17,4 A) |

Tableaux complets : `Logs/DASH01_banc_came_2026-11-25/analyse_run2/summary.md` et la console
`mit_bench_run2_console.txt`.

- **Rien n'oscille sans perturbation.** Toutes les étapes « sans toucher » sont calmes. Il faut un
  appui, une rotation à la main, ou un rotor en mouvement.
- **kd = 5 est le plus fragile** (4/4), kd = 1 s'emballe parfois sous appui (2/8), kd ≤ 0,5 jamais
  (0/8). L'appui à la main n'est pas reproductible : ce sont des tendances, pas des seuils.
- A4b : le pic de 17 A en fin de SET_RPM arrive à vitesse constante (1 rad/s) ; cause **non
  expliquée** (came qui touche quelque chose ? à regarder).

### 5.3 Le spectre, étape par étape (run 2)

![](Logs/DASH01_banc_came_2026-11-25/banc_came_spectrogramme.png)

| étape | niveau 0,5–10 kHz vs A0 | raies principales (dB au-dessus de A0) |
|---|---|---|
| A0, A1 (servo, appui à 4,3 A) | 0 dB | aucune |
| A2a, A2b (MIT, ≈ 0 A) | +3 dB | 7,14 kHz (+34), 7,63 kHz (+25), 9,3 kHz, 1,6 kHz (+16–19) |
| A2c, A2d sous appui | +5 à +8 dB | ≈ 640–700 Hz (+16 à +27) |
| **A2e** sous appui (kd 0,1) | **+29 dB** | **691 Hz (+57)**, 1380, 2071 Hz, 7,24 kHz (+52) |
| A2g sous appui | +19 dB | 686 Hz (+47), 1371, 2060 Hz |
| **A2f** emballement | **+50 dB** | 691–706 Hz, 1360–1424 Hz (+60–65), **7,13 kHz (+84)** |
| **A3b** emballement | **+46 dB** | 738, 1468 Hz, **7,06 kHz (+84)**, 7,77, 8,53 kHz |
| A4a (MIT en rotation) | 0 dB | 7,13 kHz (+25) |

- **Mêmes raies que le robot debout** (≈ 700–740 Hz et harmoniques, ≈ 7,06–7,13 kHz, 8,53 kHz) :
  la fréquence ne dépend pas de la mécanique de la jambe (H3 éliminée pour le bruit). Le léger
  écart (691 contre 734 Hz) dépend peut-être du courant ou de la température.
- **Le MIT a une signature même à vide** : 7,1 / 7,6 / 9,3 kHz dès que le MIT est engagé, à loi
  nulle et Iq ≈ 0, absente en SET_CURRENT 0 et en SET_POS. Le drive ne fonctionne pas de la même
  façon en MIT, même sans courant.
- **À courant égal (≈ 4 A), MIT siffle et SET_POS non** (A2e, A2g contre A1).

### 5.4 La relâche : l'expérience décisive

![](Logs/DASH01_banc_came_2026-11-25/relache_mit_vs_setcurrent.png)

Après chaque emballement, le banc envoie 1 s de trame MIT nulle (kp = kd = 0, `limp_payload`),
puis `SET_CURRENT 0` :

| phase (les 8 relâches des runs 1 et 2) | commande | écart-type d'Iq | Iq max |
|---|---|---|---|
| dernière 0,5 s de l'étape | MIT, loi de l'étape | 1,8–5,3 A | 11–17 A |
| relâche 0–1 s | **MIT kp = kd = 0** | **4,0–6,0 A** | 10–15 A |
| juste après | **SET_CURRENT 0** | **0,00 A** | 0,0 A |

- Avec une loi nulle, le MIT devrait demander un courant nul. Il maintient une oscillation de
  ± 12–15 A. Le simple passage en mode courant servo, à la même consigne nulle, l'éteint en
  moins de 5 ms (une trame).
- A4b : le SET_RPM (servo) tourne proprement à 1 rad/s ; **dès le passage en MIT nul à 1 rad/s**,
  oscillation immédiate. Un rotor en mouvement suffit à la déclencher en MIT.

## 6. Ce qu'on a compris

1. **L'oscillation est un état propre au mode force control (MIT) du firmware AKE90-8.** Elle a
   besoin d'une perturbation pour partir (appui, rotation, vitesse), puis elle s'entretient
   **indépendamment de la loi kp/kd**, y compris à loi nulle. Elle disparaît dès qu'on quitte le
   mode MIT. Interprétation (non prouvée) : le chemin MIT contient un état interne (estimateur de
   vitesse, filtre, intégrateur, ou un réglage de boucle de courant propre au MIT) qui entre dans un
   cycle limite vers 700 Hz / 7 kHz.
2. **Ni la jambe, ni nos gains, ni la politique ne sont la cause.** Ils ne font que fournir la
   perturbation et l'effort qui la déclenchent. Debout, les cames portent environ 20 N·m et la
   politique utilise kd = 5 : c'est le cas le plus défavorable.
3. **On ne peut pas le corriger par un réglage de nos gains.** Le levier est chez CubeMars
   (firmware, réglage MIT non exposé dans l'outil), ou dans notre façon de commander (§8).
4. Ce que ça explique : le « sifflement atroce » du 24/11, l'oscillation « qui ne s'arrête qu'en
   LIMP », l'ondulation de 5–7 A des cames dans les logs, l'échauffement à 55–59 °C.

## 7. Autres constats de la journée

### 7.1 Le manuel CubeMars (V3 Drive Software User Manual V1.0.1)

- Schéma bloc du force control (p. 31) : `kp·(θ_ref−θ) + kd·(V_ref−V) + T_ref` → limite →
  `iq_ref` → FOC. Aucune division par Kt dessinée. En servo, la commande passe par la boucle de
  vitesse (« ADRC », p. 3).
- Plages MIT de l'AKE90-8 : P ± 12,56 rad, **V ± 20 rad/s**, **T ± 200**, kp 0–500, kd 0–5,
  Kt 1,8265 N·m/A ; AK60-39 : V ± 10, T ± 80, Kt 3,4616. `mit.py` disait V et T « non documentés ».
- `float_to_uint` du manuel : `((1<<bits)−1)/span` ; `mit.py` : `(1<<bits)/span` (choix délibéré,
  écart ≤ 1 LSB).
- Outil : page Advanced = limites (courant, tension, température), Rs/Ls, paires de pôles, rapport,
  gains courant / vitesse / position. **Aucun réglage propre au MIT, pas de fréquence de PWM.**
  Identification moteur et encodeur **à vide uniquement** ; « Restore » remet les valeurs d'usine ;
  toujours « Read » avant « Write ». Une mise à jour du firmware impose une recalibration à vide.

### 7.2 Session outil CubeMars

- Came gauche ré-identifiée deux fois à vide : cur kp 0,2066 / ki 2407,2, puis **0,2067 / 2398,1**
  (répétable à 0,4 %). Le 04/08, `dynstore.py` notait 0,1255 / 1704,8 pour la jambe gauche.
  Speed 0,002 / 0,1 (inchangé), **pos kp 0,006** (0,003 noté le 04/08).
- Came droite : cur kp **0,2041** / ki **2496,3** (`dynstore.py` : 0,2066 / 2544,6). Speed
  0,002 / 0,1. Pos kp non relevé.
- Les cames ont été ré-identifiées depuis août, à des dates non notées. **Les gains « came G 0,126 /
  came D 0,207 » cités le 24/11 venaient de la constante `DRIVE_GAINS`, recopiée dans chaque
  snapshot, pas d'une lecture des drives** : l'écart G/D du journal du 24/11 n'est pas une mesure.
- **Paires de pôles différentes d'un essai à l'autre** à l'identification encodeur (valeurs non
  notées ; la datasheet dit 21). Rs et Ls cohérents.

### 7.3 Le facteur 1,8 sur kp (sim-to-real, sans lien avec l'oscillation)

Recalculé depuis `Logs/DASH01_kd_2026-11-24/summary.json` : `kp_static / kp_cmd` = 1,62–1,91 sur
cames et cuisses (AKE90-8) et **3,88–4,28 sur les hip roll** (AK60-39). Notre Kt effectif
(`deploy_map.json` × 0,85) vaut 1,85 et 3,96. Hypothèse cohérente avec le schéma bloc : **le
firmware applique `iq_ref [A] = kp·err + kd·(…)`**, sans diviser par Kt. La raideur réelle serait
donc ≈ 1,85 × (jambes) et ≈ 4 × (hanches) la commande. Test : MIT kp 10, articulation tenue à
0,1 rad → Iq = 1,0 A (hypothèse) ou 0,55 A (division par Kt). À traiter après l'oscillation.

### 7.4 Le banc lui-même

- Le détecteur d'emballement est **trop lent** : en A3b, l'oscillation est audible ≈ 3 s avant la
  coupure. Iq à 200 Hz ne voit qu'un repli ; seuil à baisser (≈ 1,5 A) ou à combiner avec `v_flip`.
- La relâche « MIT nul puis SET_CURRENT 0 » prolonge l'oscillation d'une seconde : envoyer
  `SET_CURRENT 0` **en premier**, en gardant les trames MIT nulles intercalées comme le daemon.

## 8. Suite

| # | Action | Ce que ça dit |
|---|---|---|
| 1 | **Écrire à CubeMars** avec les figures §5.3–5.4 (texte ci-dessous) | c'est leur firmware ; demander ce qui dans le chemin MIT a un état, et s'il existe un réglage ou un firmware corrigé |
| 2 | Même banc sur **une cuisse** (AKE90-8) et **une abduction** (AK60-39) | propre à l'AKE90-8 ou à tous les drives V3 ? Le 24/11, les AK60-39 restaient calmes |
| 3 | **Version du firmware** de chaque drive (Real-time Status) | indispensable pour le support |
| 4 | Banc : gains de courant ÷ 2 sur la came de test (après Save to file), phase A refaite | si rien ne change, le MIT n'utilise pas ces gains |
| 5 | Garde logicielle dans le daemon : à l'emballement, `SET_CURRENT 0` immédiat | protège le robot en attendant ; touche `controller/` → checklist README §8 |
| 6 | Évaluer une **alternative au MIT** : la loi d'impédance calculée sur le Pi et envoyée en `SET_CURRENT` (100–200 Hz), ou un hybride | le servo n'oscille pas ; coût : bande passante (boucle à 100 Hz, 7 ms de retard) contre la boucle interne du MIT ; écart à la simulation à remodeler. Décision à prendre avec Léo-Paul (réentraînement) |
| 7 | Corriger `DRIVE_GAINS` (gains lus drive par drive) | hygiène ; touche `controller/` |

Liste de côté : facteur 1,85 / 4 sur kp (§7.3) ; paires de pôles instables (§7.2) ; coupure
d'alimentation du run A (24/11) ; pic de 17 A en A4b (§5.2).

Message à CubeMars (brouillon, à compléter avec les versions de firmware) :

> AKE90-8 KV35, V3 driver board, force-control (MIT) mode, extended id, control mode 8. On a single
> motor with only a light cam attached (no load), a disturbance (pressing on the output, turning it
> by hand, or the rotor moving at about 1 rad/s) makes the drive enter a self-sustained oscillation
> (phase current ±12–15 A, acoustic lines near 700 Hz with harmonics and near 7.1 kHz). Once started,
> it **continues when we stream force-control frames with kp = kd = 0, v = 0, t = 0**, and it stops
> within one frame when we send the servo SET_CURRENT 0 command. Servo modes (SET_POS, SET_CURRENT,
> SET_RPM) never oscillate under the same conditions. With kd = 5 it starts every time; with
> kd ≤ 0.5 we never saw it. Which internal state of the force-control path can sustain an
> oscillation with zero gains? Is there a setting or a firmware version that fixes it? Firmware: …

## 9. Fichiers

`Logs/DASH01_banc_came_2026-11-25/` :
- `mit_bench_105_20260822_172204.npz` (session interrompue), `…172637.npz` (run 1, sans audio),
  `…173124.npz` (run 2) ; `mit_bench_run2_console.txt` ;
- `banc_came_spectrogramme.png`, `relache_mit_vs_setcurrent.png`,
  `robot_debout_politique_B_spectrogramme.png` ;
- `analyse_run2/` (sortie de `analyze.py` : `summary.md`, `summary.json`, figures par étape).
- `analyse_run2/spectrogram.png` (2,0 Mo, plus de 1 MiB) est dans
  [`dash-reports/sim2real-logs/DASH01_banc_came_2026-11-25/`](https://github.com/Dash-organisation/dash-reports/tree/main/sim2real-logs/DASH01_banc_came_2026-11-25).
  Les enregistrements audio (`audio_run2.m4a`, `B.m4a`) ne sont pas publiés.
