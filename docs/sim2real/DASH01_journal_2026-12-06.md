# DASH-01 — Journal du 06/12/2026 : Set ref en service, nouveau Home, STAND-06 rejoué (6 runs, 4 vidéos)

Branche `feat/boot-zero-restore`. Code : commits `718746f` → `9a194f1` (détail §1–2). Robot : Set ref,
capture bassin et 6 runs de STAND-06 lancés par Tim depuis le terminal (`policy_cli`), web UI fermée.
Données : `Logs/DASH01_bassin_2026-12-06/` (captures + 70 mm et + 74 mm), `Logs/DASH01_setref_2026-12-06/`
(captures d'écran de la web UI : Set ref refusé à l'ancienne tolérance abd de 3°, wizard, vérification
des directions après Set ref) et `Logs/DASH01_runs_2026-12-06/` (runs, vidéos, planches d'images, figure).

**En une phrase :** la calibration est maintenant fiable et reproductible (zero reference au rapporteur
+ Set ref à chaque allumage), mais STAND-06 tombe toujours, dans un sens qui dépend de l'inclinaison
du torse au moment où on pose le robot ; cela confirme les écarts E1–E3 du
[dossier du 02/12](DASH01_dossier_sim2real_debout_2026-12-02.md) et ajoute un fait nouveau (§4.4).

---

## 1. Set ref : réglages adoptés aujourd'hui

- **Zero reference capturée** sur la cale, angles réglés au rapporteur une fois pour toutes
  (`boot_reference.json` sur le Pi, 2026-08-23T08:23 horloge Pi).
- **Tolérances** (`a15f6d2`, décision Tim) :
  - came / cuisse : résidu `r` ≤ **15°** (au lieu de 7°). Reste sous le demi-secteur de 22,5° ; la marge
    contre une erreur de secteur de 45° passe de 38° à 30° ;
  - abd : écart ≤ **4°** (au lieu de 3°). C'est le maximum sûr : tolérance + erreur de cale (5°) doit
    rester sous un secteur AK60-39 (360/39 = 9,23°).
- **Plus de vérification des directions après Set ref** (`0f51c40`, décision Tim,
  `BOOTREF_REQUIRE_DIRECTION_CHECK = False`) : Set ref → Apply donne une calibration complète. Les
  signes sont ceux de la référence, vérifiés une fois à sa capture. La validation sur 5 coupures (plan,
  incrément 7) n'est **pas** faite.
- AK60-39 (abd) : CubeMars annonce un « dual encoder » pour la V3.0 ; le côté sortie n'est pas
  explicitement confirmé. Aucun abd n'a jamais sauté. Test pour trancher : tourner un abd moteur éteint.
- Set ref fonctionne aussi depuis le terminal (`POST /api/bootref/preview`, puis `/restore`), mêmes
  contrôles que le bouton. **Piège vu aujourd'hui** : l'aperçu compare la pose *actuelle* à la
  référence ; lancé hors cale (robot à Home), il refuse, ce qui est normal et n'efface rien.

## 2. Nouveau Home : + 70 mm dans le repère de la zero reference

Capture `Logs/DASH01_bassin_2026-12-06/pelvis_20260823_090340_+70mm.json` (MIT kp 300 / kd 1, unités
drive) : le robot tient debout, immobile, en SET_POS comme en MIT. Tim : il tient aussi à + 78 mm.

| | came G | came D | cuisse G | cuisse D |
|---|---|---|---|---|
| cible = entrée + 70 mm de la table | 51,47 | 51,25 | 9,55 | 9,28 |
| mesuré (MIT kp 300) | 51,27 | 51,25 | 9,11 | 8,34 |
| ancien Home (30/11, ancien zéro, + 78 mm) | 50,90 | 50,68 | 8,71 | 8,45 |
| modèle `STAND_POSE_DEG` | 55,47 | 55,25 | 17,11 | 16,84 |

- `HOME_POSE_DEG` = la ligne « cible » (`fab0dcf`, `9a194f1`), déployé.
- Torse : tangage + 1,1°, roulis − 1,5° (`imu.pitch/roll`). Températures 39–47 °C.
- **Changer de zéro n'a déplacé l'équilibre que de 0,6° (cames) et 0,8° (cuisses).** L'ancien zéro
  à la main n'était donc pas faux de plus d'≈ 1°. Pour E1 (≈ 3° entre torse du modèle et du robot),
  l'hypothèse H1 (zéros des cames) n'explique au mieux qu'une petite partie. C'est en pratique le test
  T3 du dossier (plaque vs CAD), fait au rapporteur.
- **Courants de maintien très différents du 30/11 pour une pose presque identique :**

  | | cames G / D | cuisses G / D |
  |---|---|---|
  | 06/12 (+ 70 mm) | − 0,50 / + 0,28 A | + 2,75 / − 4,58 A |
  | 30/11 (+ 78 mm, ancien zéro) | 4,3–5,6 A | 0 à − 0,4 A |
  | prédiction du modèle à + 70 mm | 6,4 / 6,5 A | − 1,5 / − 1,6 A |

  La charge est passée des cames aux cuisses pour < 1° d'écart de pose. Hypothèse (à vérifier) : en
  double appui, les deux jambes forment une chaîne fermée ; avec une raideur de 300 sur les six
  moteurs, de petits écarts de position créent des **efforts internes** (les jambes « tirent » l'une
  contre l'autre) qui dominent les courants. Conséquence : **un courant de maintien en double appui,
  seul, ne mesure pas bien le poids porté.** Le critère « courant des cames 4,3–5,6 A » de la porte 2
  est à revoir (mesurer aussi en appui sur une jambe, ou en baissant la raideur d'une jambe).
- Asymétrie : la cuisse droite fournit 1,7 × l'effort de la gauche, roulis − 1,5° vers la droite.

**Incident :** une capture à 08:59 (`pelvis_20260823_085932_+70mm.json`) existe mais fait **0 octet**
sur le Pi, alors que l'interface avait affiché « captured ». Disque à 29 %. L'écriture
(`daemon.py`, `pelvis_capture`) ouvre le fichier et y écrit sans `fsync` : une coupure du Pi dans les
secondes qui suivent laisse un fichier vide. Même risque pour `bootref.save` et la calibration
(remplacement atomique mais sans `fsync`). Correction proposée, pas faite : écrire dans un temporaire,
`fsync`, puis renommer.

## 3. Lancer STAND-06 depuis le terminal : ce qui a été appris

- Deux services : `runningrobot-ui` (port 8080, la page seule) et `runningrobot-webui` (8081, le
  daemon). Pour un run : **arrêter `runningrobot-ui`** et fermer l'onglet ; **ne jamais arrêter le
  daemon**, c'est lui que `policy_cli` commande.
- R2 (09:46) n'a jamais démarré : la page venait d'être relancée et était ouverte ; à l'armement,
  télémétrie vieille de 51 ms → arrêt dur, gains à zéro, le robot debout s'est effondré vers l'avant.
  C'est la règle de sécurité qui a joué, pas la politique.
- Lever un E-STOP logiciel : `curl -X POST http://127.0.0.1:8081/api/estop/clear`. Après le bouton
  physique (48 V coupé) : refaire Set ref sur la cale.
- Récupérer les logs : `data/policyruns/` sur le Pi (`scp`).

## 4. STAND-06 sur le robot : 6 runs, 4 vidéos

Politique `stand06_xshape_measured_fwd_best.npz` (`stand06_quiet_s2`, Léo-Paul), lancée avec
`policy_cli pose` puis `run --allow-uncalibrated-thermal --seconds 10`, harnais.

### 4.1 Les runs

Heures = horloge du Pi (sans NTP). **Recalage vidéo ↔ log** : heure Pi + 7 h 12 min 32 s = heure
locale (CET). Vérifié sur les 4 vidéos : les intervalles entre fins de vidéo (4 min 25, 1 min 29,
2 min 51) sont ceux entre les sauvegardes des runs, à la seconde. Tangage = `asin(grav_x)` du log ;
**< 0 = torse en arrière**, sens confirmé par les vidéos.

| Run | Vidéo | Tangage au départ | Durée | Fin | Ce qu'on voit |
|---|---|---|---|---|---|
| R1 09:32 | — | − 5,7° | 2,5 s | arrêt opérateur | tombe en arrière (− 22°) |
| R2 09:46 | — | — | 0 s | télémétrie périmée → arrêt dur | lâché par la sécurité (§3) |
| R3 09:52 | IMG_9717 | **− 2,3°** | 1,3 s | workspace genou gauche | **avant-gauche** (+ 14°, roulis + 11°) |
| R4 09:56 | IMG_9718 | − 5,9° | 10 s | durée max | part en arrière, **retenu à la main dès ≈ 2,5 s** |
| R5 09:58 | IMG_9719 | **− 1,7°** | 1,2 s | workspace genou gauche | **avant-gauche** (+ 15°, roulis + 12°) |
| R6 10:01 | IMG_9720 | − 6,4° | 2,1 s | came gauche emballée 10 500 ERPM → LIMP | **arrière**, tombe sur les fesses |

Dans les 5 runs qui démarrent, les articulations partent toutes à ≤ 0,1° de la pose de la politique
(cames − 5,6 / + 5,4°, cuisses + 8,4…8,6 / − 8,5° en repère modèle). R4 n'est exploitable que sur
ses ≈ 2,5 premières secondes : le palier à − 11° qui suit est la main de Tim (vidéo 18,9–26 s).

![Tangage, raideur et écart de la cuisse gauche](Logs/DASH01_runs_2026-12-06/fig_runs_pitch_kp_cuisse_gauche.png)

### 4.2 Ce que montrent les vidéos

Planches d'images : `Logs/DASH01_runs_2026-12-06/frames_R*.jpg` (pas de 0,2–0,33 s).
- **Les pieds ne glissent pas** : dans les 4 vidéos, les semelles restent posées jusqu'à la chute.
  Ce sont les jambes qui plient ou le torse qui bascule, pas un appui qui part.
- **R3 et R5 (avant-gauche)** : même film à quelques dixièmes près. La jambe gauche (à droite de
  l'image) **plie au genou**, le torse plonge en avant et vers la gauche, le harnais le rattrape.
- **R6 (arrière)** : le torse bascule lentement en arrière, jambes presque droites, puis tourne d'un
  coup (6,4–7,0 s de la vidéo) quand la came gauche s'emballe et que les moteurs sont relâchés.
  Même fin que le run 1 du 02/12 (came gauche emballée à 8 610 ERPM).
- **R4** : même départ en arrière ; Tim le retient à la main.

### 4.3 Ce que fait la politique (logs)

**La cuisse gauche est relâchée dans tous les runs.** En 0,2 s, la politique descend son kp de
≈ 130 au plancher `kp_lo` = 20 N·m/rad et l'y laisse (moyenne 23 à 38 sur un run). La cuisse droite
reste raide (kp 200–230). Avec kp 20, la cuisse gauche ne suit plus sa consigne : 10 à 18° d'écart
(figure, panneau du bas). La politique ne s'en sert donc jamais pour se rattraper.

Ensuite, **deux comportements**, décidés dans la première demi-seconde :

| | Départ presque droit (− 2°) : R3, R5 | Départ penché en arrière (− 6°) : R1, R4, R6 |
|---|---|---|
| kp moyen sur 0,5 s (came G / came D) | **57–67 / 73–83, puis ≈ 20 / 20** | 150–180 / 190–250 |
| courant des cames | 7 A → **0,1–1 A** (déchargées) | 7 A → **15–23 A** |
| cuisse gauche | plie sous le poids (écart + 18°) | reste en arrière de sa consigne (− 10 à − 15°) |
| issue | jambe gauche s'effondre → avant-gauche en ≈ 1,3 s | le torse part en arrière, ≈ − 3 °/s, accélère |

Les deux runs du même groupe sont presque identiques : la politique est **déterministe** et le seul
paramètre qui change entre les groupes est l'inclinaison du torse à la passation.

### 4.4 Fait nouveau : à angles articulaires identiques, le torse part entre − 1,7° et − 6,4°

Dans les 5 runs, les six articulations sont à ≤ 0,1° les unes des autres au départ, mais le tangage
du torse varie de 4,7°. Sur sol plat, semelles à plat, la pose articulaire fixe le tangage. Donc
**les semelles ne sont pas posées à plat de façon reproductible** quand on dépose le robot depuis le
harnais (appui talon ou pointe), et/ou le harnais porte une partie du poids au départ.

Conséquences :
- la passation n'est **pas un état reproductible**, et la politique y est très sensible (deux
  issues opposées pour 4° d'écart) ;
- c'est la même famille d'écart que E1 (« aux mêmes angles codeur, le torse diffère ») : on ne
  peut pas séparer une erreur du jumeau d'une pose de départ mal maîtrisée tant que la porte 4
  n'impose pas un **tangage de départ** connu ;
- aucune des deux issues n'est un équilibre : départ droit → effondrement à gauche ; départ en
  arrière → chute en arrière. **Il n'existe pas de bon départ pour cette politique sur ce robot.**

### 4.5 Autres constats

- **Boucle** : 93–95 Hz réalisés, 33–37 % de ticks en retard, p90 total 8,7–9,3 ms (E5, inchangé).
- **Fin en mode POLICY** après un arrêt par la garde workspace (R3) : E9 toujours ouvert.
- **Sécurités** : la garde workspace du genou gauche coupe les chutes avant-gauche à 1,2–1,3 s ;
  la garde de vitesse a relâché les moteurs en R6 plutôt que freiner une came à 10 500 ERPM. Les
  deux ont fait leur travail ; la seconde laisse tomber le robot, d'où l'intérêt d'un harnais tendu.
- Températures max 36–46 °C : pas de souci thermique.
- Le robot tient torse à plat à + 70…78 mm du curseur bassin, mais **ce n'est pas un décalage de
  centre de masse de 70 mm** : le CdM mesuré au fil à plomb n'est qu'à ≈ 9 mm du modèle (30/11,
  §5.9–5.14), et dans le jumeau la pose du modèle (0 mm) est elle aussi statiquement stable (CdM
  ≈ 48 mm derrière le milieu de semelle, dans l'appui). Les 70 mm traduisent l'écart E1 entre angles
  codeur et attitude réelle (zéros, souplesse ou géométrie), pas une masse mal placée.

## 5. Synthèse

1. **La calibration n'est plus suspecte** : zéro au rapporteur, Set ref reproductible, l'équilibre
   n'a bougé que de < 1° en changeant de zéro. H1 seule n'explique pas E1.
2. **STAND-06 n'a pas de départ qui tienne** sur ce robot : relâchement systématique de la cuisse
   gauche, puis effondrement à gauche ou chute en arrière selon l'inclinaison de départ. C'est le
   comportement d'une politique dont le jumeau ne reproduit pas le robot (E1, E2), pas un réglage
   côté robot.
3. **La passation n'est pas maîtrisée** (§4.4) : 4,7° de dispersion du torse à angles identiques.
4. **Les courants en double appui ne mesurent pas le poids** de façon fiable (§2) : un critère de
   porte 2 est à reformuler.
5. Le relâchement asymétrique (cuisse gauche seule au plancher) est à chercher **dans la sim** :
   le jumeau a des asymétries connues (E7, semelles décalées de 1,2°) qui peuvent l'avoir appris.

## 6. Suite proposée

Analyse de la politique et recommandations d'entraînement détaillées pour Léo-Paul :
[`DASH01_rapport_STAND06_pour_LeoPaul_2026-12-06.md`](DASH01_rapport_STAND06_pour_LeoPaul_2026-12-06.md).

Dans l'ordre, en restant dans les portes du dossier du 02/12 :

1. **Porte 1, compléments à faire au robot (Tim)** :
   - T1 inclinomètre par segment, à Home, debout puis suspendu (toujours le test clé) ;
   - **nouveau T6** : tangage du torse à la passation. Déposer le robot 3 fois à la pose de la
     politique, relever `grav` et l'inclinomètre, noter talon / pointe. Objectif : connaître la
     dispersion et une méthode de pose qui la ramène à ± 0,5° ;
   - E3 : recalibrer le « à plat » de l'IMU.
2. **Rejeu hors ligne** des runs R3 et R6 dans le jumeau (`replay_policy_offline.py`, porte 2) :
   la politique relâche-t-elle aussi la cuisse gauche en sim, avec les mêmes départs (− 2° et − 6°) ?
   Si oui, c'est appris ; sinon, c'est l'observation réelle qui l'y pousse.
3. **Porte 2 (jumeau)** : corriger le jumeau selon la cause de E1 que T1 désignera (zéros,
   souplesse ou géométrie ; le CdM seul est déjà mesuré à ≈ 9 mm près), jusqu'à ce que son attitude
   torse à plat tombe vers + 70–78 mm comme le robot ; critère « courants » reformulé (§2, point 4).
4. **Porte 3 (entraînement, Léo-Paul)** : randomisation à la mesure de ce qui reste incertain après
   la porte 2 ; plancher `kp_lo` plus
   haut ou pénalité sur les raideurs basses d'une jambe porteuse ; randomiser le tangage de départ
   d'au moins ± 3° (la dispersion mesurée).
5. **Porte 4** : ajouter « tangage du torse au départ dans ± 0,5° de la prédiction du jumeau ».
6. Code (petit) : écriture des fichiers avec `fsync` (§2, incident).

---

## English summary

Set ref is in service (protractor zero reference, cam/thigh residual ≤ 15°, abd ≤ 4°, no direction
re-check). New Home = pelvis table +70 mm in the zero-reference frame; changing the zero moved the
equilibrium by < 1°, so joint zeros alone do not explain the 3° torso gap E1. Holding currents moved
from the cams to the thighs for < 1° of pose change: in double support, currents are dominated by
internal forces and are a poor weight measure. STAND-06 replayed 6 times (4 videos synced to the logs,
Pi clock + 7 h 12 min 32 s = CET): it always floors the left-thigh kp to 20 within 0.2 s, then either
collapses forward-left (start pitch ≈ −2°) or falls backward (start pitch ≈ −6°); feet never slip.
With identical joint angles the start pitch spreads over 4.7°, so the handover is not reproducible.
The +70–78 mm level-torso stance is not a 70 mm CoM error (the plumb-line CoM is within ≈ 9 mm of
the model): it is gap E1 between encoder angles and real attitude. Next: inclinometer test T1 plus a
new handover test T6, offline replay of R3/R6 in the twin, correct the twin for the cause T1 finds,
then retrain with start-pitch randomisation and a higher stiffness floor. One empty capture file (0 bytes) shows writes need fsync.
