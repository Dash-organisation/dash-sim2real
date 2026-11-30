# DASH-01 — Plan : recaler le jumeau numérique et réentraîner la politique de tenue debout

Rédigé le 30/11/2026, après les essais debout (`DASH01_journal_2026-11-30.md` §5.8). Pour Tim (mesures,
robot), Claude Code (scripts, modèle) et Léo-Paul (entraînement). Branche proposée : `hw/twin_recal`.

> **À Claude Code** : tu écris les scripts et tu reconstruis le modèle hors ligne ; tu ne lances rien
> qui fasse bouger un moteur et tu ne te connectes pas au Pi (`CLAUDE.md`). Les mesures sont faites
> par l'opérateur.

---

## 1. Pourquoi

- **Le robot réel est en équilibre ≈ 12° plus en avant que la pose de départ du modèle.** En MIT hold,
  la pose de départ s'effondre dans le harnais même à kp 500 (≈ 925 N·m/rad réels) ; poussé à la
  main jusqu'au point d'équilibre, il tient avec des cames à ≈ 1 A (contre 7–11 A dans la pose de
  départ en SET_POS). La cause est la position du centre de gravité, pas la force, la raideur ou la
  boucle de courant (journal 30/11 §5.8).
- **Le modèle d'entraînement a des masses provisoires.** `BalanceRL/model/stand_xshape.xml` (14,54 kg)
  est construit par `BalanceRL/model/build_three_standing.py` à partir de
  `report/data/standing03/mass-transfer-draft.json`, dont le statut est « DRAFT: no corrected XML
  written and no training authorized by this audit » : 1 kg ajouté au torse par estimation, centres
  de gravité des pièces modifiées issus de la CAD.
- **L'actionneur du modèle n'est pas celui du robot** : le drive lit kp_MIT en A/rad (≈ × 1,85 en
  N·m/rad, ≈ × 4 sur les hanches), et kd_MIT au-delà de ≈ 1 fait vibrer les AKE90-8 avec la boucle de
  courant à ÷ 2 (journal 30/11 §5.3, §5.8).

## 2. Ce que le nouveau jumeau doit avoir juste

| # | Élément | Valeur actuelle du modèle | Ce qu'on sait du robot | Mesure prévue |
|---|---|---|---|---|
| 1 | masse totale | 14,54 kg | **≈ 14,4 kg (30/11, balance peu précise), sans ressorts de cheville, tubes carbone conformes au modèle** ; 15,14 kg le 03/08 avec ressorts | **M1 fait** |
| 2 | centre de gravité (avant–arrière, hauteur, côté) | draft (CAD + 1 kg estimé) | ≈ 12° de bascule nécessaire | **M2** planche sur deux balances |
| 3 | masses des segments de jambe | draft | — | **M3** balayages statiques jambes suspendues |
| 4 | loi MIT | τ = kp·err − kd·ω en N·m | Iq [A] = kp·err ; kd non mesuré | **M4** banc |
| 5 | kd maximal supporté | 0,2–5 | ≤ 1 à ÷ 2 ; ÷ 3 à valider | **M5** essai sous charge |
| 6 | pose de départ | `NOMINAL_CTRL` résolue sur le modèle draft | pose réelle d'équilibre ≈ 12° plus en avant | **M6** pose « torse plat » |
| 7 | semelle (longueur, patin TPU 3 mm, position) | CAD | — | **M7** règle |
| 8 | retard | 6–18 ms (randomisé) | ≈ 7 ms | déjà couvert |
| 9 | IMU | idéale + bruit | étalonnage gauche/droite imprécis | refaire avant tout essai |

**Pourquoi pas seulement des « points d'équilibre » en MIT.** Les pieds sont plats : un équilibre
trouvé à la main en MIT dit que le centre de gravité est au-dessus de la semelle, sans dire où, et
le harnais peut fausser la mesure. Ces captures (A, B) servent de **validation**, pas de mesure
principale. La mesure principale est la planche sur deux balances (M2), robot rigide en SET_POS.

## 3. Les mesures (Tim, ≈ 2–3 h au total)

Conditions communes : harnais **détendu** pendant chaque relevé (le robot ne doit rien lui
transmettre), robot immobile, IMU recalibrée (zéro du gyro, inclinaisons), températures < 50 °C.
Chaque relevé passe par `capture_pose.py <nom>` (lecture seule, sur le Pi, dans `~`), rangé dans
`docs/sim2real/Logs/DASH01_twin_<date>/`.

**M1 — Pesée.** Robot entier (balance suspendue ou pèse-personne), à ± 50 g. Noter ce qui est monté
(batterie, harnais, câbles). Vérifier aussi ce que contient chaque tibia (ressort de cheville déposé
ou non : `dynstore.py` compte encore 0,249 kg par tibia ; le modèle d'entraînement a un « achilles »
de 50 g).

**Résultat M1 (30/11).** ≈ 14,4 kg pour le robot entier, sans ressorts de cheville ; les « achilles » sont
les tubes carbone, de même forme que dans le modèle. Le modèle fait 14,54 kg : écart ≈ − 1 %, dans la
précision de la balance. **La masse totale n'explique donc pas les ≈ 12°.** Dans le modèle, torse +
hanches = 12,5 kg sur 14,5 (86 %) : c'est la position avant–arrière de ce bloc qui décide de
l'équilibre, d'où la priorité à M0 et M2. À noter : 15,14 − 2 × 0,249 + 2 × 0,04 ≈ 14,72 kg attendus
par rapport au 03/08, soit ≈ 0,3 kg d'écart (précision de la balance, ou batterie/câbles différents).

**M0 — Angles réels contre angles du modèle (avant M2, 15 min).** Un décalage de zéro d'un codeur
déplace la pose sans changer la masse, et donnerait le même symptôme. Robot en pose de départ en
SET_POS, pieds à plat : photo de profil (appareil à hauteur des hanches, perpendiculaire) +
`capture_pose.py m0_depart`. Comparer à la pose du modèle mise aux mêmes angles : angle du torse
(tangage IMU contre tangage calculé), angle de la cuisse, de la came, du tibia. Écart > 2–3° sur un
segment → recaler le zéro de ce joint avant tout ajustement de masse.

**M2 — Planche sur deux balances (centre de gravité).** Une planche rigide posée sur deux appuis
étroits (cornières, tubes) espacés de L ≈ 40–60 cm, chaque appui sur une balance. Robot debout sur la
planche, en **SET_POS** (rigide), pieds à une position connue (repérer l'arrière des talons).
- Tare planche seule ; puis robot : F_av, F_ar. Position du centre de gravité le long de la planche :
  x = L · F_av / (F_av + F_ar), depuis l'appui arrière.
- Refaire **robot tourné de 90°** sur la planche (centre de gravité de côté), et dans **2–3 poses**
  différentes (pose de départ, plus accroupi, plus tendu) : la variation de x avec la pose sépare le
  centre de gravité du torse de celui des jambes.
- Option hauteur : surélever un appui d'un angle connu (cale, ≈ 5–10°) et refaire : le déplacement de
  x donne la hauteur du centre de gravité.
- Capture `capture_pose.py m2_<pose>` à chaque relevé (angles réels, IMU).

**M2b — Fil à plomb (méthode retenue le 30/11, remplace M2 si elle passe ses contrôles).** Le robot
pend à **une seule** ficelle attachée à un trou de la plaque alu du haut (4 trous M6/M8 aux coins),
toutes les articulations tenues en SET_POS dans la pose de départ. Au repos, le centre de gravité est
sur la verticale du point d'attache ; l'accéléromètre donne cette verticale dans le repère du torse.
Deux trous en diagonale (avant droit, arrière gauche) → deux droites → le centre de gravité ; les deux
autres trous → contrôle (écart des droites = erreur mesurée).
- Capture : `tools/twin/capture_hang.py <TROU>` sur le Pi (lecture seule), 20 s, verdict « STILL ».
- Référence de repère : `capture_hang.py LEVEL`, plaque mise de niveau sur les deux axes au téléphone.
  Sans elle, le repère est celui de la calibration du support de l'IMU, dont la référence « debout »
  est le robot pendu au harnais, donc incliné d'un angle qui dépend justement du centre de gravité.
- **Fait (Tim, 30/11) :** la calibration du support de l'IMU a été faite plaque mise de niveau au
  téléphone ; le repère de l'IMU est donc celui de la plaque à ≈ ± 0,3°. Pas de capture LEVEL ;
  `hang_com.py --frame-sigma-deg 0.3`. Vérifier la date `updated` de `sensehat_mount.json`.
- Calcul : `tools/twin/hang_com.py` (auto-test : `--selftest`). Incertitude attendue ≈ ± 2 mm (1σ) si
  les trous sont connus à ± 1,5 mm et le repère à ± 0,3° (inclinaison) / ± 2° (cap).
- À fournir : coordonnées des 4 points d'attache dans le repère `torso` du modèle (X avant, Y gauche,
  Z haut, origine au site `imu`), depuis Fusion. Introuvables dans le maillage `EXPORT_body-v4_1`.
- Sécurité : anneau ou manille vissé (pas la ficelle dans le filetage), corde ≥ 50 kg, harnais en
  secours détendu, rien sous le robot, arrêt d'urgence à portée, pas de câble attaché (SSH en Wi-Fi).

**Résultat M2b (30/11, journal 30/11 §5.9) :** centre de gravité réel (+ 1,0 ; + 2,1 ; − 105…− 115) mm,
soit ≈ 9 mm en arrière du modèle. **M3 abandonné** (outil non fonctionnel robot suspendu, et inutile à
ce niveau d'écart).

**M3 — Jambes suspendues, balayage statique.** Robot suspendu, pieds dans le vide. Chaque jambe
parcourt ≈ 10 poses en SET_POS (mode **MEASURE** statique de l'interface). `controller/identification/
run.py` en tire Kt, frottement et masses × centres de gravité des segments (outil existant ;
`apply_identified.py` écrit les paramètres).

**M4 — Actionneur, sur le banc came libre** (`mit_bench`) : unités de kd_MIT (came tournée à vitesse
connue, kp_MIT = 0 : Iq / ω), et confirmation de kp_MIT (déjà mesuré : Iq = kp·err en A).

**Résultat M4 (30/11, journal §5.10) :** kd_MIT en A·s/rad côté sortie, comme kp en A/rad ; mesuré
sur les bancs existants, aucun nouvel essai.

**M5 — Boucle de courant ÷ 3 sous vraie charge** (décision Tim 30/11 : on passe à ÷ 3 ; retour à ÷ 2 si ça
ne marche pas). Les 4 AKE90-8 à ÷ 3 (≈ 0,069 / 800, depuis la
sauvegarde de chacun). Pose de départ en SET_POS, MIT hold, harnais réglé pour que les cames tirent
7–11 A ; kd_MIT 1, 2 puis 5. Résultat : **kd_max**, le plus grand kd silencieux. S'il est < 2, essayer
÷ 4. Relever Rs, Ls de chaque drive (vitesse de la boucle de courant, ωc ≈ Kp_I / Ls si
Ki_I / Kp_I ≈ Rs / Ls).

**M6 — Pose « torse plat ».** En SET_POS, avec les curseurs, avancer les hanches (came et cuisse, les
deux côtés pareil) en gardant le tangage IMU ≈ 0°, jusqu'à ce que les cames tombent vers 1–2 A.
`capture_pose.py torse_plat`. Vérification : en MIT hold kp 200 / kd 1, il doit rester en place.

**M7 — Semelle (CAD, 30/11).** Deux patins par pied dans le modèle (`foot_*_col`, `heel_*_col`, tirés du
maillage par `build_three_standing.py`) : 5,3 × 3,5 cm et 4,7 × 3,5 cm, emprise totale ≈ 27 cm le long
du pied. **Confirmé par Tim le 30/11 : la semelle réelle est celle de la CAD.** Rien à changer.

**Déjà en main** : pose A (`DASH01_pose_2026-11-30/pose_equilibre_avant_…json`) ; pose de départ en
SET_POS des runs 3 à 5 (courants 7–11 A, harnais non contrôlé) ; seuil de raideur (pose de départ
non tenue en MIT même à kp 500, `kdval_H` / `kdval_I`).

## 4. La mise à jour du modèle (Claude Code)

1. **Script d'analyse M2** (`tools/twin/reaction_board.py`) : centre de gravité réel (x, y, z) dans
   le repère des pieds, pour chaque pose, avec incertitude (± lecture des balances, ± position des
   pieds).
2. **Script de recalage** (`tools/twin/fit_com.py`) : pour chaque relevé, mettre le modèle dans la
   configuration mesurée (angles, tangage, roulis, pieds à plat) ; ajuster **la masse et le centre de
   gravité du torse** (et, si M3 est fait, les masses de jambe) pour reproduire : la masse totale
   (M1), les centres de gravité de M2, les couples statiques mesurés (courant × 1,85 N·m/A) ; moindres
   carrés, pondérés par l'incertitude.
3. **Reconstruire le plant** : remplacer `mass-transfer-draft.json` par un fichier de masses mesurées
   (`report/data/standing03/mass-measured-<date>.json`, statut « MEASURED »), relancer
   `build_three_standing.py xshape`, et garder l'ancien `stand_xshape.xml` pour comparaison.
4. **Actionneur** : couple appliqué = 1,85 × kp_MIT × err (et le facteur mesuré pour kd), au lieu de
   kp en N·m/rad ; ou garder le modèle en N·m et diviser kp, kd par le facteur au déploiement. Choix à
   faire avec Léo-Paul (le premier garde la politique fidèle à ce que le drive fait réellement).
5. **Nouvelle pose de départ** : `solve_flat_stance` / `solve_stand_pose.py` avec trois conditions —
   semelle à plat, **torse à plat**, centre de gravité **au milieu de la semelle** — sur le modèle
   recalé ; comparer à la pose M6.

## 5. Validation du jumeau (avant tout entraînement)

Le modèle recalé doit reproduire, sans réglage supplémentaire :

| Test | Critère |
|---|---|
| masse totale | ± 2 % de M1 |
| centre de gravité des relevés M2 | ± 5 mm |
| couples statiques en SET_POS (cames, cuisses), poses M2 et runs 3 à 5 | ± 20 % ou ± 1 A |
| pose A (équilibre trouvé à la main) | centre de gravité au-dessus de la semelle |
| pose M6 (torse plat) | modèle en équilibre, cames prédites ≈ 1–2 A |
| seuil de raideur | pose de départ actuelle non tenue en MIT même à kp 500 |
| nouvelle pose de départ, sur le robot | SET_POS : cames ≤ 2 A, tangage ≈ 0° ; MIT hold kp 200 / kd 1 : tient sans s'affaisser |

## 6. Le réentraînement (Léo-Paul)

- Nouvelle série dans `docs/rl/EXPERIMENTS.md` (après STAND-05), sur le plant recalé.
- **Pose de départ** : la nouvelle pose du §4.5.
- **Actionneur** : loi du drive réel (§4.4) ; **kd plafonné à kd_max** (M5) dans la carte des gains
  (`kd_hi`), et kd0 ≤ kd_max ; kp dans la plage actuelle.
- **Randomisation** autour des valeurs mesurées : centre de gravité ± l'incertitude de M2 (au moins
  ± 1 cm), masses ± 5 %, retard 6–18 ms, frottement, biais et bruit IMU.
- Critère simulation : tenir debout 30 s sous poussées, et revenir dans la pose de départ.

## 7. Déploiement (Tim)

1. Bundle exporté, `verify_export` ; puis un **run figé** de la nouvelle pose (comme `kdval`) : il doit
   tenir en MIT sans politique, silencieux.
2. Politique : onglet de l'interface fermé (≥ 99 Hz), harnais juste tendu, runs de 10 s ; comparer au
   run 9 (20/11) et au run `215011` (30/11) : tangage, ondulation des cames, temps tenu.

## 8. Ordre et dépendances

```
M5 (÷ 3, kd_max) ─────────────────────────────┐
M0, M1 ✓, M2, M7 ── fit_com ── plant recalé ── §5 validation ── §6 entraînement ── §7 déploiement
M3 (option) ─┘                 │
M4 (kd) ───────────── actionneur┘
M6 (torse plat) ───────────────────────────── validation de la nouvelle pose
```

M5 et M1/M2 peuvent se faire dans la même séance. Rien n'est entraîné avant que le §5 passe.

---

## Mise à jour du 30/11 au soir

Fait : M1 (pesée), M2b (fil à plomb, remplace M2), M4 (unités de kd), M7 (semelle = CAD). M3
abandonné. M5 : kd_max = 2 A·s/rad (Tim). M0 : photo qualitativement conforme ; reste le test
`depart_setpos`. Validation par simulation à gains figés : journal §5.13. Correction d'unités au
déploiement : `cc1bfa5`.

Suite : construction du plant → `DASH01_plan_jumeau_build_2026-11-30.md` ; entraînement →
`DASH01_plan_config_entrainement_2026-11-30.md`. Plus tard : pose d'équilibre réelle, torse à plat
(bassin translaté parallèlement au sol), pour valider le plant mesuré.
