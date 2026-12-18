# DASH-01 — Journal du 30 novembre 2026 : les gains de la boucle de courant agissent sur l'oscillation MIT

> **Bilan de la journée** (fin de soirée) : `DASH01_bilan_2026-11-30.md`. Le robot tient debout seul en
> MIT kp 300 / kd 1, torse à plat, harnais sans tension (§5.15–5.16) ; c'est la pose cible de la
> prochaine politique.

Suite de `DASH01_journal_2026-11-25.md` et du plan `Claude outputs/DASH01_plan_banc_courant_2026-11-26.md`
(question 2 du plan : les gains de la boucle de courant changent-ils l'oscillation ?). Branche
`hw/mit_bench`, outil `controller/tools/mit_bench.py --hold` (nouveau, commit `70814ac`).
Données, figures et script : `Logs/DASH01_banc_courant_2026-11-30/`.

**Résultat principal.** Sur la came gauche détachée (AKE90-8, `can1`, id 105), en hold MIT à
kp_MIT 50 / kd_MIT 1 **inchangés**, on n'a fait varier que les gains de la boucle de courant du
drive (Kp_I / Ki_I, réglés dans l'outil CubeMars). **Aux gains d'origine et × 1,5, le hold décroche
sous un appui léger (vers 3,5 A) ; aux gains ÷ 2, il reste calme deux fois, sous un appui plus
fort (jusqu'à 6 A).** La boucle de courant participe donc à l'oscillation, et ses gains sont un
levier pour rester en MIT. Au passage, la loi statique mesurée est exactement
**Iq [A] = kp_MIT × écart [rad]**, quels que soient Kp_I / Ki_I : le drive traite kp_MIT comme des
A/rad, d'où une raideur réelle ≈ 1,85 × la commande (hypothèse du 25/11 §7.3, confirmée côté drive).

**Banc complet à ÷ 2.** Rejoué avec Kp_I / Ki_I ÷ 2, le banc du 25/11 (A2d–A3b) ne s'emballe plus nulle
part : A2f (kd_MIT 5), coupé à 15,9 A le 25/11, ne montre plus que des bouffées de 0,3–0,5 s qui
s'éteignent seules, et A3b passe d'emballement à calme. **÷ 2 repousse l'instabilité sans la
supprimer** (seuil ≈ 3–4 A à kd_MIT 5) : insuffisant seul pour le robot debout (≈ 11 A, kd_MIT 5).

**Banc complet à ÷ 4.** Avec Kp_I / Ki_I ÷ 4 (0,0517 / 600), plus aucune bouffée sur les étapes avec
appui, A2f (kd_MIT 5) compris, jusqu'à 5,2 A d'appui (là où ÷ 2 en montrait dès 3–4 A). Il reste un
petit ripple borné (± 1,5 A) en rotation à kd_MIT 5 (A3b). La tendance continue ; reste à monter
vers 10–12 A, l'effort debout, et à mesurer ce que coûte une boucle de courant 4 fois plus lente.

---

## 1. Deux paires de gains à ne pas confondre

Le drive contient **deux boucles en cascade**, et chacune a ses gains :

| Nom (dans ce journal) | Rôle | Qui le règle | Unité | Pendant ce banc |
|---|---|---|---|---|
| **kp_MIT, kd_MIT** | raideur et amortissement de la loi d'impédance MIT, ceux de la politique | **le Pi** : ils partent dans chaque trame CAN MIT, à 100 Hz | N·m/rad et N·m·s/rad en théorie (voir §5.3) | **fixes : 50 et 1** |
| **Kp_I, Ki_I** | gains du régulateur PI de la boucle de courant (FOC) | **l'outil CubeMars** (page Advanced), stockés dans le drive | celles de l'outil (non documentées) | origine 0,2 / 2400, puis ÷ 2, × 1,5 |

```
  position, vitesse mesurées par le drive
          │
          ▼
 ┌──────────────────────────────┐  consigne de courant  ┌──────────────────────────────┐
 │ loi MIT (kp_MIT, kd_MIT)     │ ────────────────────▶ │ boucle de courant (FOC)      │ ──▶ moteur
 │ iq_ref = kp_MIT·(θ_ref − θ)  │       iq_ref          │ PI (Kp_I, Ki_I) sur l'erreur │
 │        + kd_MIT·(ω_ref − ω)  │                       │ iq_ref − iq mesuré           │
 │        + τ_ff                │                       │ → tension appliquée          │
 └──────────────────────────────┘                       └──────────────────────────────┘
   « combien de couple je veux »                          « comment je l'obtiens »
```

- **kp_MIT / kd_MIT** décident **quel** courant demander. Ils fixent la raideur vue de l'extérieur.
- **Kp_I / Ki_I** décident **à quelle vitesse et avec quelle stabilité** le courant réel rejoint la
  consigne. Ils ne changent pas la raideur statique (§5.3), seulement la dynamique de la boucle
  interne.
- Multiplier Kp_I **et** Ki_I par le même facteur garde le rapport Ki_I / Kp_I (≈ 12 000 s⁻¹, de
  l'ordre de R/L du moteur, comme le donne une identification automatique) et **multiplie la bande
  passante de la boucle de courant** par ce facteur. Avec le réglage classique Kp_I = L·ω_c,
  Ki_I = R·ω_c, « ÷ 2 » divise la pulsation de coupure ω_c par 2 sans déplacer le zéro du PI. (R et L
  de la came n'ont pas été notés le 25/11 : ω_c n'est pas chiffré ici.)

## 2. Résumé

| Question | Réponse 30/11 | Preuve |
|---|---|---|
| Les gains Kp_I / Ki_I changent-ils l'oscillation MIT ? | **oui** | à kp_MIT / kd_MIT fixes : origine et × 1,5 décrochent sous appui léger, ÷ 2 tient deux fois sous appui plus fort (§5.1–5.2) |
| H2 (la boucle de courant oscille) | **relevée** (le 25/11 : « affaiblie ») | le seuil de décrochage dépend des gains de la boucle de courant ; le 25/11, `SET_CURRENT` n'avait été essayé qu'à 0 A, donc rien ne contredit H2 sous charge |
| ÷ 2 supprime-t-il tout ? | **non, il repousse** | essai ÷ 2 n° 2 : petit ripple (sauts ≤ 1,5 A trame à trame) vers 5–5,5 A, qui ne diverge pas (§5.2) |
| Raideur statique en MIT | **Iq = kp_MIT × écart, en A** | pente 49,2–49,9 A/rad pour kp_MIT = 50, r ≥ 0,998, identique pour tous les Kp_I / Ki_I (§5.3) |
| Le détecteur d'emballement de `mit_bench` | **trop lent** | il a laissé passer 3,6 s d'oscillation à × 1,5 (§5.4) |
| Banc complet à ÷ 4 | **propre sous appui jusqu'à 5–6 A** | A2f : 0 bouffée jusqu'à 5,2 A ; A2e jusqu'à 6,1 A ; seul A3b (rotation, kd_MIT 5) garde un ripple borné ± 1,5 A (§5.6) |
| Banc complet à ÷ 2 (A2d–A3b) contre le 25/11 aux gains d'origine | **plus d'emballement, mais pas propre** | A2f (kd_MIT 5) : coupure à 15,9 A le 25/11 → 5 bouffées de 0,3–0,5 s qui s'éteignent seules ; A3b : emballement → calme ; ton à 700 Hz d'A2e disparu ; ripple dès ≈ 3–4 A à kd_MIT 5 et ≈ 6 A à kd_MIT 1 (§5.5) |

Un essai par réglage (deux pour ÷ 2), appui à la main : la tendance est nette, mais ce n'est pas
encore une mesure de seuil.

## 3. Ce qu'on a fait, dans l'ordre

1. Ajout d'un mode **`--hold`** à `mit_bench.py` : une seule étape MIT à la position mesurée, avec
   kp_MIT / kd_MIT donnés, sans SYNC ni plan, mêmes gardes et même relâche que les étapes du banc,
   Ctrl+C pour relâcher, durée bornée par `--seconds` (600 s par défaut, 1800 max). Tests sur faux
   bus : `fixed_gait/webui/tests/test_mit_bench.py` (29 passent).
2. Déploiement : le Pi était enregistré sur `b25d404` (ancien repo DASH-01), soit `e5aec3a` dans
   `dash-sim2real`. `deploy_to_pi.sh --from e5aec3a --force` (le seul fichier « modifié sur le Pi »
   était l'ancien `mit_bench.py`, identique à `265ecfb`). Le Pi est maintenant enregistré sur
   `70814ac`.
3. Cinq holds MIT kp_MIT 50 / kd_MIT 1 sur la came gauche, en changeant Kp_I / Ki_I dans l'outil
   CubeMars entre deux holds (Write puis Read).

## 4. Méthode

### 4.1 Montage

Comme le 25/11 : came gauche vissée sur son moteur, **non reliée à la jambe**, daemon arrêté
(`sudo systemctl stop runningrobot-ui runningrobot-webui`), une seule source de commandes sur le
bus. L'outil CubeMars n'envoie rien pendant un hold ; les gains sont changés **entre** deux holds.

### 4.2 Commande

```bash
# Pi, daemon arrêté
cd ~/running_robot/robot
python3 tools/mit_bench.py --channel can1 --id 105 --hold --kp 50 --kd 1 [--out <nom>.npz]
```

Le hold envoie à 100 Hz la **même** trame MIT (cible = position mesurée au départ, kp_MIT, kd_MIT,
v = 0, τ = 0) et enregistre toutes les trames d'état du drive (200 Hz : position, vitesse, Iq,
température, erreur). La loi PD tourne **dans le drive** : notre cadence de 100 Hz n'est pas dans la
boucle.

### 4.3 Protocole et limites

- Quelques secondes sans toucher, puis appui à la main sur la came, progressif, dans un sens ou
  les deux, puis Ctrl+C. **L'effort n'est pas calibré** : il varie d'un essai à l'autre (§5.1).
- Température entre 37 et 41 °C sur toute la série.
- À 200 trames/s, une oscillation au-dessus de 100 Hz apparaît **repliée** : les raies vues dans
  l'Iq ne donnent pas la vraie fréquence. Pas d'enregistrement audio exploité pour cette séance.
- L'horloge du Pi est fausse (pas d'internet) : les noms de fichiers portent `20260822_HHMMSS`.

## 5. Résultats

### 5.1 Les cinq holds

Tous à kp_MIT 50 / kd_MIT 1. Gains d'origine de la came gauche : Kp_I 0,2067 / Ki_I 2398,1
(identification du 25/11), notés « 0,2 / 2400 » à la séance.

| Fichier (`mit_hold_105_kp50_kd1_20260822_…`) | Kp_I / Ki_I | Appui | Iq max | Écart max | Issue |
|---|---|---|---|---|---|
| `182751` | origine | aucun | 0,3 A | 0,0° | calme (sans appui : pas une référence) |
| `182856` | ÷ 2 | oui | 4,2 A | 4,5° | **calme** |
| `182957` | **× 1,5** | oui, léger | **11,8 A** | 3,2° | **oscillation**, 3,6 s, arrêtée à la main |
| `183043` | ÷ 2 | oui, les deux sens | 6,1 A | 6,8° | **calme** (petit ripple vers 5,5 A, §5.2) |
| `183455` | **origine** | oui, léger | **15,7 A** | 5,0° | **décrochage**, coupé par la garde 15 A |

![Iq pendant les holds avec appui](Logs/DASH01_banc_courant_2026-11-30/fig_holds_iq.png)

*Figure 1 — Iq pendant les quatre holds avec appui, à kp_MIT / kd_MIT identiques. Seuls
Kp_I / Ki_I changent. Pointillés : garde de courant à 15 A.*

### 5.2 Comment ça décroche

On repère le départ par le premier saut d'Iq de plus de 1 A d'une trame à la suivante (5 ms) :

| Kp_I / Ki_I | Départ | Puis | Sauts > 1 A |
|---|---|---|---|
| origine | Iq 3,5 A, écart 4,3° | > 8 A en **80 ms**, 15,7 A (garde) ; Iq qui change de signe d'une trame à l'autre | 21 en 0,1 s |
| × 1,5 | Iq 3,6 A, écart 2,2° | > 8 A en **10 ms**, puis oscillation entretenue 21 A crête à crête, visible sur la vitesse (écart-type 0,19 rad/s) | 545 |
| ÷ 2, essai 1 | — | saut max 0,45 A | 0 |
| ÷ 2, essai 2 | Iq 5,5 A, écart 5,1° | **reste borné** : sauts ≤ 1,5 A, ne diverge pas | 27 |

- Un Iq qui alterne de signe à chaque trame indique une fréquence d'au moins ≈ 100 Hz, sans doute
  plus haute et repliée. C'est compatible avec les raies ≈ 700 Hz / 7 kHz entendues le 25/11, mais
  pas démontré ici.
- Le départ ne vient pas de l'effort : à 4,3° d'écart, la loi demande ≈ 3,8 A, et il faudrait
  ≈ 17° pour atteindre 15 A par l'appui seul.
- À ÷ 2, le ripple de l'essai 2 apparaît à un courant plus élevé (5,5 A) et reste petit : **÷ 2
  repousse le seuil, rien ne dit encore qu'il le supprime.** Debout, les cames portent ≈ 20 N·m
  (≈ 11 A) : le banc à ÷ 2 doit monter à ces courants avant de conclure pour le robot.

### 5.3 La raideur statique : Iq = kp_MIT × écart, en ampères

Trames quasi statiques (vitesse < 0,02 rad/s, écart > 0,5°, avant tout décrochage), régression de
Iq sur l'écart `θ_ref − θ` :

| Kp_I / Ki_I | Pente | r |
|---|---|---|
| ÷ 2, essai 1 | 49,7 A/rad | 0,999 |
| ÷ 2, essai 2 | 49,9 A/rad | 0,999 |
| origine (avant décrochage) | 49,2 A/rad | 0,998 |
| × 1,5 (avant décrochage, peu de points) | 48,4 A/rad | — |

![Iq en fonction de l'écart](Logs/DASH01_banc_courant_2026-11-30/fig_raideur.png)

*Figure 2 — Iq mesuré en fonction de l'écart de position, trames à vitesse ≈ 0. Trait plein :
Iq = kp_MIT·écart (kp_MIT lu en A/rad). Pointillés : ce qu'on obtiendrait si le drive divisait
par Kt (kp_MIT en N·m/rad), soit ≈ 27 A/rad.*

- Avec kp_MIT = 50, la pente vaut **50 A/rad**, et non 50 / Kt ≈ 27 A/rad. Le firmware applique
  `iq_ref [A] = kp_MIT·écart`, conformément au schéma bloc du manuel (25/11 §7.1, aucune division
  par Kt). C'est le test proposé le 25/11 §7.3, réalisé à kp_MIT 50 au lieu de 10.
- **Le couple réel serait donc ≈ Kt × kp_MIT × écart ≈ 1,85 × la raideur que la politique croit
  commander** (≈ 4 × sur les AK60-39 des hanches, d'après le 24/11). C'est un écart sim-to-real
  direct, indépendant de l'oscillation.
- **Reste à vérifier** : on mesure le courant rapporté par le drive, pas le couple. Une masse
  connue au bout d'un levier sur la came dira si 1 A donne bien ≈ 1,85 N·m.
- La pente ne dépend pas de Kp_I / Ki_I, ce qui est attendu : la boucle de courant suit sa
  consigne en régime statique, quels que soient ses gains.

### 5.4 Le détecteur d'emballement a raté l'essai × 1,5

L'oscillation × 1,5 a duré 3,6 s sans déclencher la garde : écart-type de l'Iq ≈ 4 A, mais pas
au-dessus de 3 A pendant 0,3 s d'affilée dans la fenêtre de 90 ms, v_flip à 0,09 (seuil 0,3), et
11,8 A seulement (garde de courant à 15 A). L'opérateur a arrêté. Même constat que le 25/11 §7.4 :
baisser le seuil à ≈ 1,5 A et ajouter un critère sur les sauts trame à trame (plan banc courant
§3.3), **avant** de refaire des essais à gains élevés.

### 5.5 Le banc complet avec Kp_I / Ki_I ÷ 2

`mit_bench --phase A --steps A2d,A2e,A2f,A2g,A3a,A3b`, même protocole que le 25/11 (5 s sans
toucher, appui chronométré), avec audio. Le coup de SYNC ne se voit pas dans les données (Iq et
vitesse plats à 0 A) : l'audio est recalé par corrélation de son enveloppe 1–3 kHz avec les sauts
d'Iq (décalage −0,50 s, r = 0,77 ; le coup tombe alors dans la fenêtre où le script le demandait).
Analyse : `analyze.py … --sync-audio-t 6.74 --sync-data-t 7.24`.

Comparaison avec le run 2 du 25/11 (`mit_bench_105_20260822_173124.npz`, gains d'origine) :

| Étape | kp_MIT / kd_MIT | 25/11, gains d'origine : issue, I_max, ripple, audio | 30/11, ÷ 2 : issue, I_max, ripple, audio |
|---|---|---|---|
| A2d | 50 / 1 | ok, 3,4 A, 0,07 A, −57 dBFS | ok, 2,5 A, 0,05 A, −47 dBFS |
| A2e | 50 / 0,1 | ok, 4,5 A, 0,31 A, **ton 691 Hz + harmoniques**, −40 dBFS | ok, 1,9 A, 0,03 A, **plus de ton à 700 Hz**, −55 dBFS |
| A2f | 50 / **5** | **abort:current, 15,9 A**, 2,42 A, −19 dBFS | ok, 12,9 A, 0,97 A, **5 bouffées courtes**, −28 dBFS |
| A2g | 200 / 1 | ok, 4,2 A, 0,22 A, 686 Hz | ok, 8,6 A, 0,48 A, ripple vers 6 A pendant ≈ 2,6 s, raie 1,68 kHz |
| A3a | 0 / 1 (rotation) | ok, 1,0 A, 0,06 A | ok, 1,1 A, 0,05 A |
| A3b | 0 / **5** (rotation) | **runaway, 13,7 A**, 2,54 A, −22 dBFS | **ok, 4,1 A, 0,16 A, −55 dBFS** |

(Niveaux audio : position du téléphone non contrôlée d'une séance à l'autre ; les « dB au-dessus de
la référence » de `summary.md` ne sont pas comparables entre les deux jours : A0 le 25/11, les
pauses le 30/11.)

Détail d'A2f (kd_MIT 5, appui à ≈ 3–4,5°) : **cinq bouffées de 0,26 à 0,50 s**, chacune partie
d'un Iq moyen de 2,7 à 4,1 A, avec des pointes à 7–13 A et des à-coups de vitesse jusqu'à
1,2 rad/s, **qui s'éteignent d'elles-mêmes** alors que l'appui continue. Le 25/11, la même étape
partait en oscillation entretenue jusqu'à la coupure à 15,9 A. A2g (kd_MIT 1, appui plus fort
qu'au 25/11 : 6–7 A contre 4 A) : ripple modéré pendant ≈ 2,6 s autour de 6 A, sans divergence, comme
le petit ripple du hold ÷ 2 n° 2 à 5,5 A (§5.2).

![A2f avec Kp_I / Ki_I ÷ 2](Logs/DASH01_banc_courant_2026-11-30/analyse_gains_half/step_A2f.png)

*Figure 3 — A2f (kp_MIT 50 / kd_MIT 5) avec Kp_I / Ki_I ÷ 2 : les bouffées partent sous appui
vers 3–4 A et s'éteignent seules. Avec les gains d'origine, cette étape allait jusqu'à la coupure.*

**Lecture.** ÷ 2 transforme l'emballement en bouffées amorties : l'instabilité est repoussée, pas
supprimée. Le seuil dépend de kd_MIT : ≈ 3–4 A à kd_MIT 5, ≈ 5,5–6 A à kd_MIT 1. Le ton à 700 Hz
d'A2e (kd_MIT 0,1) a disparu, ce qui rattache aussi ce ton à la boucle de courant. **Pour le robot,
÷ 2 seul ne suffit pas** : la politique utilise kd_MIT 5 et les cames tirent ≈ 11 A debout.

### 5.6 Le banc complet avec Kp_I / Ki_I ÷ 4

Même banc (A2d–A3b), Kp_I / Ki_I = 0,0517 / 600. Le fichier a été enregistré sur le Pi sous le nom
`…gains_half.npz` (même `--out`) et renommé `mit_bench_105_gains_quarter.npz` au rapatriement ; la
session démarre à 19:03:15 (horloge du Pi), contre 18:54:51 pour le banc ÷ 2. Cette fois, le coup
de SYNC se voit dans les données : recalage audio automatique (décalage −1,49 s).

On compte comme « bouffée » un groupe de sauts d'Iq > 1 A d'une trame à la suivante ; « appui » =
Iq moyen glissant (90 ms) maximal, l'effort statique réellement appliqué.

| Étape | kp_MIT / kd_MIT | ÷ 2 : appui, I_max, bouffées | ÷ 4 : appui, I_max, bouffées | ÷ 4 : audio |
|---|---|---|---|---|
| A2d | 50 / 1 | 2,4 A, 2,5 A, 0 | 4,7 A, 4,7 A, 0 | −58 dBFS |
| A2e | 50 / 0,1 | 1,9 A, 1,9 A, 0 | 6,1 A, 6,3 A, 0 | −54 dBFS |
| A2f | 50 / **5** | 4,9 A, **12,9 A, 4 bouffées** (dès 3–4 A) | 5,2 A, **5,6 A, 0** | −53 dBFS (÷ 2 : −28) |
| A2g | 200 / 1 | 6,9 A, 8,6 A, 1 (ripple ≈ 2,6 s vers 6 A) | 4,9 A, 4,9 A, 0 | −54 dBFS |
| A3a | 0 / 1 (rotation) | 1,0 A, 1,1 A, 0 | 1,2 A, 1,5 A, 0 | −56 dBFS |
| A3b | 0 / **5** (rotation) | 3,6 A, 4,1 A, 0 | 3,6 A, 4,4 A, **4 petites** (sauts ≤ 3,7 A, ± 1,5 A) | −38 dBFS |

- **A2f, l'étape de la politique (kd_MIT 5)** : à appui comparable (5,2 A contre 4,9 A), ÷ 4 ne
  montre plus aucune bouffée, là où ÷ 2 en montrait quatre et le réglage d'origine allait jusqu'à
  la coupure.
- A2d et A2e ont été appuyés plus fort qu'à ÷ 2 (4,7 et 6,1 A) et restent propres.
- A2g n'a été appuyé qu'à 4,9 A, sous le seuil de ripple vu à ÷ 2 (≈ 6 A) : pas de conclusion sur
  ce point.
- A3b garde deux plages de ripple de ± 1,5 A pendant la rotation à la main, sans divergence. Le
  niveau audio de l'étape (−38 dBFS) mêle ce ripple, le bruit de la main et la came lancée à
  6 rad/s juste après la relâche : non attribuable tel quel.

**Lecture.** La tendance origine → ÷ 2 → ÷ 4 est monotone : le seuil d'apparition de l'oscillation
monte quand la bande passante de la boucle de courant baisse. À ÷ 4, le banc libre est propre sous
appui jusqu'à ≈ 5–6 A, mais **l'effort debout (≈ 11 A à kd_MIT 5) n'a pas encore été essayé**.

### 5.7 Le spectre sonore : origine, ÷ 2, ÷ 4

![Spectres origine / ÷ 2 / ÷ 4](Logs/DASH01_banc_courant_2026-11-30/fig_spectres_gains.png)

*Figure 4 — En haut, les spectrogrammes des trois séances (même came, mêmes étapes A2d–A3b) ; en bas,
le spectre moyen pendant l'appui de A2e, A2f, A2g et A3b. Chaque enregistrement est exprimé en dB
au-dessus de **son propre fond** (moteur à 0 A : A0 le 25/11, l'attente avant SYNC le 30/11), ce qui
rend les trois séances comparables malgré des niveaux d'enregistrement différents. Axe des
fréquences logarithmique.*

- **Origine** : dès que le MIT est engagé, des raies **permanentes** à ≈ 700 Hz, 1,6 kHz et
  7,1–7,6 kHz, même sans toucher ; sous appui, A2e fait ressortir 691 Hz (+52 dB) et ses harmoniques,
  et les emballements d'A2f et A3b remplissent tout le spectre (+40 à +78 dB).
- **÷ 2** : les raies permanentes à 700 Hz et 1,6 kHz disparaissent ; il reste la raie faible à
  7,1 kHz (signature du MIT engagé, déjà vue à loi nulle le 25/11). A2f montre des traits verticaux
  fins : les bouffées courtes qui s'éteignent seules (§5.5). Vers 82 s (A2g, ≈ 8 A), une bouffée vers
  550 Hz avec harmoniques.
- **÷ 4** : A2e et A2f restent à moins de ≈ 10 dB au-dessus du fond sur presque tout le spectre ;
  A2f (kd_MIT 5), qui remplissait le spectre aux gains d'origine, est plat sauf un pic isolé vers
  7 kHz. A3b reste à +20–35 dB : le ripple borné de §5.6, plus la main et la came lancée après la
  relâche.
- La bande large vers 300–450 Hz en A2d / A2e du 30/11 (÷ 2) ne suit aucune étape : bruit de la
  pièce, probablement. Les bouffées d'A2f à ÷ 2 sonnent surtout vers 2,1–2,7 kHz, comme le coup de
  SYNC : une part de ce son peut être la résonance de la came secouée plutôt que la fréquence
  électrique.

**Lecture.** Le spectre confirme la tendance monotone des tableaux : la signature de l'oscillation
(700 Hz, 1,6 kHz et le remplissage large bande) recule à ÷ 2 et disparaît presque à ÷ 4, aux efforts
essayés (≤ 5–6 A). Figure : `make_fig_spectres.py --orig … --half … --quarter …` (audios dans
`dash-reports`).

### 5.8 Essais debout avec Kp_I / Ki_I ÷ 2 (après-midi)

**Réglages.** Les 4 AKE90-8 (cames, cuisses) à Kp_I / Ki_I = 0,1 / 1200 (÷ 2). Abductions non
modifiées. MIT hold kp_MIT 200 (puis 300, le plafond du panneau, `HOLD_KP_MAX`), kd_MIT variable.
Robot dans le harnais. Pose de départ atteinte en **SET_POS**, puis passage en MIT hold : aller vers
la pose en MIT déclenche la garde de suivi (`E-STOPPED: left.cam tracking error +8.0 deg (> 8.0 while
homing)`), car en MIT la jambe chargée traîne derrière une cible qui bouge.

| Essai | kd_MIT | Résultat |
|---|---|---|
| MIT hold, pose de départ (kp 200, puis 300) | 1 | le robot s'affaisse jusqu'à reposer dans le harnais |
| MIT hold, poussé à la main jusqu'au point d'équilibre | **1** | **tient, silencieux** |
| idem | **2** | **vibre** |
| idem | **5** | **vibre** |

**Capture du point d'équilibre** (`capture_pose.py`, lecture seule, 8 échantillons sur 5 s,
`Logs/DASH01_pose_2026-11-30/pose_equilibre_avant_20260822_221648.json`) :

| | équilibre (MIT hold kd 1) | `stand_pose` du daemon | écart |
|---|---|---|---|
| came G / D | 54,07° / 54,25° | 55,47° / 55,25° | −1,4° / −1,0° |
| cuisse G / D | 13,41° / 13,04° | 17,11° / 16,84° | −3,7° / −3,8° |
| abduction G / D | −25,0° / −25,0° | −25,0° / −25,0° | 0 |
| tangage / roulis IMU | **+6,4° (nez en avant)** / −1,6° | ≈ −5,8° en SET_POS (même séance) | **≈ 12° de bascule** |
| courant came G / D | **0,5 / 1,3 A** | 7–11 A en SET_POS (runs 3 à 5) | |
| courant cuisse G / D | 3,8 / 4,2 A | | |
| température | cuisse D 53 °C, cames 48–49 °C | | |

- Les pieds sont plats, mais avec la géométrie en X (came → bielle → genou), des articulations en
  ressort ne portent le poids que dans **une configuration** : celle où il passe dans l'axe de la
  chaîne hanche–genou–pied. Ailleurs, la gravité crée de gros couples, les ressorts cèdent, le robot
  s'effondre. Au point d'équilibre, les cames ne portent presque rien.
- **Le silence à kd 1 a donc été obtenu à faible charge** (cames ≈ 1 A), pas à la charge de la pose
  de départ (7–11 A). La boucle de courant n'est pas encore validée sous vraie charge.
- **Une bonne posture réduit fortement la charge des cames**, donc aussi le risque d'oscillation.
- Le point d'équilibre réel est ≈ 12° plus en avant que la pose de départ : le **centre de gravité
  réel est en arrière** de celui du modèle (cf. 20/11). Mesure à exploiter pour le jumeau (§7).

**Pourquoi le MIT hold ne tient pas la pose de départ.** Ce n'est pas un manque de force : en SET_POS,
les mêmes moteurs tiennent cette pose à 7–11 A (capacité ≈ 30 A continu, ≈ 78 A en pointe). C'est un
manque de **raideur** face à la géométrie : en MIT, une articulation ne produit du couple qu'en cédant
(`Iq = kp_MIT × écart`, ≈ 3° à 11 A et kp 200), ce qui recule encore le centre de gravité, etc. En
SET_POS, l'intégrateur de la boucle de vitesse rend l'articulation infiniment raide à l'arrêt (écart
mesuré 0,07–0,09° sous 7–11 A, runs 3 à 5 : pas d'affaissement, contrairement au commentaire de
`dynstore.py`). Le MIT hold n'a pas d'équilibre actif : c'est le rôle de la politique.

**Les gains de courant ne changent pas la raideur.** `Iq = kp_MIT × écart` est identique pour toutes
les valeurs de Kp_I / Ki_I (§5.3). Les « tenues » d'avant n'en étaient pas : runs 5 à 9 (20/11) de
0,9 à 2,4 s, arrêtés en basculant vers l'avant ; runs figés du 24/11 assis dans le harnais (tangage
−8 à −11°). Diviser Kp_I / Ki_I ralentit la montée du courant (estimée de < 1 ms à quelques ms, **non
mesuré**), très en dessous des ≈ 300 ms d'une chute : sans effet sur la tenue, effet possible sur
l'amortissement rapide (> 10–20 Hz). À vérifier : Rs / Ls dans l'outil (ωc ≈ Kp_I / Ls si
Ki_I / Kp_I ≈ Rs / Ls), et MIT hold debout aux gains d'origine (prédiction : même affaissement, avec
bruit).

**Politique `standing04_xshape_best`** (`Logs/DASH01_policy_2026-11-30/raw/policyrun_20260822_215011…`) :
arrêt après **1,16 s par la garde de cadence (87 Hz)**, onglet de l'interface probablement ouvert.
Came G : 10,4 A moyen, **ondulation 8,6 A rms**, jusqu'à 26 A, oscillation dès 0,1 s même quand la
politique baisse kd à 2,7–3,4 (run 9 du 20/11 aux gains d'origine : 5,3 A). Came D calme (0,7 A rms)
mais presque sans charge (2,4 A) : le robot reposait sur sa jambe gauche. Tangage −3,5 → −1,7° en 1 s.
Sur la came G, ÷ 2 ne suffit pas à kd ≈ 5 et ≈ 10 A, comme le banc le laissait prévoir.

**Seuil de raideur.** Runs figés de la pose de départ à kp_MIT 400 et 500, kd 1 (`kdval_H_kd1_kp400`,
`kdval_I_kd1_kp500`, générés avec `tools/kd_validation/make_frozen_bundles.py`, abductions 120 / 4) :
**ça ne change pas grand-chose**, la pose de départ ne tient toujours pas, même à ≈ 925 N·m/rad
réels. Conclusion : ce n'est ni la force, ni la raideur, ni la boucle de courant, c'est la position du
centre de gravité. Le jumeau est à recaler, puis la politique à réentraîner :
`DASH01_plan_jumeau_2026-11-30.md`.

**Lecture.** kd_MIT est le déclencheur principal à ÷ 2 (1 passe, 2 vibre), et la politique envoie
kd ≈ 5 presque tout le temps. L'opérateur estime ÷ 2 à la limite et propose **÷ 3** ; à valider
**sous vraie charge** (harnais réglé pour que les cames tirent 7–11 A), à kd 1, 2 puis 5.

### 5.9 Centre de gravité au fil à plomb (soir)

Plan `DASH01_plan_jumeau_2026-11-30.md`, M1 et M2b. Données : `Logs/DASH01_twin_2026-11-30/`.

**Pesée (M1).** ≈ 14,4 kg, balance peu précise, sans ressorts de cheville. Modèle `stand_xshape.xml` :
14,54 kg (− 1 %).

**Montage.** Robot en SET_POS dans la pose de départ (cames 53,9 / thighs 14,4 / abductions − 25 en
degrés normalisés, soit 0 rad du modèle à 1,5–2,6° près), pendu à une seule corde passée dans un
des 4 trous des pattes d'extrémité du châssis : Ø 6,2 mm, axe selon X, |x| 89,5 → 104,5 mm,
y = ± 50 mm, z = + 3,5 mm (repère `torso`, trouvés dans le maillage `EXPORT_body-v4_1`). Captures
`tools/twin/capture_hang.py` FL, FR, RL, RR : immobiles (bruit accéléromètre 2 mg, gyro 0,2–0,7 °/s ;
les « NOT STILL » viennent d'un seuil de joints trop serré, corrigé). Inclinaison du robot 42–44°.

**Accéléromètre.** Biais (− 10, − 16, + 26) mg, échelle 0,996, ajusté sur 10 orientations (5 de la
calibration du support + 5 pendaisons), résidus ≤ 1,8 mg. Le biais déplace la verticale de ≈ 2° à 40°
d'inclinaison : il est retiré, et le repère est reconstruit depuis les captures de calibration
(plaque mise de niveau au téléphone ; paires avant/arrière et gauche/droite d'équerre à 0,1°).

**Résultat** (`hang_com.py --fit-bias`, trous au milieu de leur longueur) :

| | réel | modèle (pose de départ) | réel − modèle |
|---|---|---|---|
| x (avant) | + 1,0 ± 1,4 mm | + 9,7 mm | **− 8,7 mm** |
| y (gauche) | + 2,1 ± 1,2 mm | + 0,3 mm | + 1,8 mm |
| z (haut) | − 115 mm (− 105 à − 115 selon le point d'appui de la corde) | − 105,4 mm | − 0 à − 10 mm |

Les 4 droites se croisent à 3–4 mm près. x ne dépend pas de l'endroit où la corde porte dans le trou
(avant et arrière symétriques) ; z en dépend (± 5 mm), d'où la fourchette.

**Lecture.**
- Le centre de gravité réel est ≈ 9 mm **en arrière** de celui du modèle, dans le bon sens pour
  expliquer un équilibre plus en avant, mais **trop peu pour l'expliquer seul** : avancer le centre de
  gravité de 9 mm demande ≈ 0,7° d'inclinaison de tout le robot (hauteur ≈ 0,77 m au-dessus des
  semelles), pas un équilibre nettement plus en avant.
- Correction à porter au modèle : bloc torse + hanches (12,48 kg) décalé de ≈ − 10 mm en x et
  + 2 mm en y ; masse totale inchangée à ± 1 %. Les jambes restent CAD.
- Prochains suspects pour l'écart d'équilibre : zéros des articulations (M0, photo de profil contre
  le modèle) et le comportement du modèle lui-même en MIT dans la pose de départ (s'effondre-t-il
  aussi à kp 500 ? la pose de départ est près du point mort de la 4-barres).
- M3 (identification jambes suspendues) : l'outil de l'interface ne fonctionne pas robot suspendu
  (Tim). Abandonné : les jambes font 14 % de la masse et le centre de gravité global colle au modèle
  à 1 cm près.

### 5.10 Unités de kd_MIT (M4), tirées des bancs déjà faits

Pas de nouvel essai : les étapes A3 (kp_MIT 0, kd_MIT 1 puis 5, came libre tournée à la main) et A4a
(kp_MIT 0, kd_MIT 1, ω* = 1 rad/s) des bancs du 25/11 et du 30/11 suffisent. Vitesse tirée de la
position (dérivée, lissage 25 ms), régression Iq contre ω :

| banc | kd_MIT 1 : dIq/dω | kd_MIT 5 : dIq/dω |
|---|---|---|
| 25/11, gains d'origine | − 0,99 A·s/rad (r = 0,999) | − 5,16 (r = 0,88, emballement) |
| 30/11, ÷ 2 | − 1,00 | − 4,88 |
| 30/11, ÷ 4 | − 1,01 | − 4,86 |

A4a (ω* = 1 rad/s) : pente − 0,96, ordonnée + 0,99 A, soit Iq = 1 × (1 − ω).

**Conclusion : le drive applique Iq = kp_MIT·(θ* − θ) + kd_MIT·(ω* − ω) avec θ en rad et ω en rad/s
côté sortie, kp en A/rad, kd en A·s/rad.** Couple de sortie = Iq × kt_joint × η : 1 unité de kd vaut
≈ 1,85 N·m·s/rad sur un AKE90-8 (2,176 × 0,85, `jointmap.py`), ≈ 4 sur un AK60-39, exactement comme
kp. Un modèle qui lit kp et kd en N·m et N·m·s/rad sous-estime donc raideur ET amortissement réels
d'un facteur 1,85 (cames, cuisses) et ≈ 4 (abductions).

### 5.11 Paramètres des 4 AKE90-8 lus dans l'outil CubeMars (soir)

Relevés par Tim (dictés), avant le passage des gains de courant à ÷ 3 :

| moteur | Rs (mΩ) | Ls (µH) | offset encodeur | paires de pôles | Kp_I | Ki_I | Ki/Kp (s⁻¹) |
|---|---|---|---|---|---|---|---|
| came droite | 55,47 | 40,81 | 343,94 | 21 | 0,0841 | 996,28 | 11 850 |
| cuisse droite | 55,1 | 40,5 | 328,83 | 21 | 0,0825 | 979,63 | 11 870 |
| came gauche | 54,81 | 40,79 | 234,78 | 21 | 0,0850 | 980 | 11 530 |
| cuisse gauche | 53,49 | 41,31 | 316,7 | 21 | 0,0850 (?) | 980 (?) | 11 530 |

(?) dictée ambiguë entre came gauche et cuisse gauche (une première dictée donnait 0,0866 / 997,23
pour la came gauche) ; sans conséquence, les gains sont réécrits ensuite.

- Les 4 moteurs sont quasi identiques : Rs et Ls à ± 4 %, 21 paires de pôles partout.
- Gains en place ≈ ÷ 2,4 des gains d'origine des cames (0,2067 / 2398 gauche, 0,2041 / 2496 droite).
- Ki/Kp ≈ 11 700 s⁻¹ ≠ Rs/Ls ≈ 1 360 s⁻¹ : l'outil n'applique pas Ki/Kp = Rs/Ls (hypothèse du
  25/11 retirée) mais un rapport fixe, identique à celui des gains d'origine.
- Si Kp_I est en V/A, bande passante ≈ Kp_I / Ls : ≈ 810 Hz à l'origine (le sifflement est vers
  700 Hz), ≈ 340 Hz avec ces gains, ≈ 270 Hz à ÷ 3. Hypothèse, unité de Kp_I non confirmée.
- Cible ÷ 3, mêmes valeurs absolues sur les 4 : Kp_I ≈ 0,069, Ki_I ≈ 800 (gains d'origine de la
  came gauche ÷ 3), entre ÷ 2 (0,1 / 1200) et ÷ 4 (0,0517 / 600) validés au banc.

### 5.12 MIT hold à ÷ 3 (soir)

Gains de courant : **ceux du tableau §5.11, propres à chaque moteur** (Kp_I 0,0825–0,0850, Ki_I
980–996, ≈ ÷ 2,4 des gains d'origine), pas la cible ÷ 3 de 0,069 / 800. MIT hold, kp_MIT 300 :
- **kd_MIT 1 : silencieux.**
- **kd_MIT 5 : du bruit revient.**
- kd 2 et 3 : pas encore testés. La charge (harnais, courant des cames) n'est pas notée.

Conséquence : kd 5 est exclu, sur le robot comme à l'entraînement ; le plafond kd_max est entre 1 et 5.

**Décision Tim (soir) : kd_max = 2 A·s/rad** sur les AKE90-8. Avec la conversion d'unités au déploiement
(`cc1bfa5`), le plafond d'entraînement des jambes devient kd_hi = 2 × 1,85 ≈ **3,7 N·m·s/rad**
(aujourd'hui `BalanceRL/config.py` kd_hi = 5,0, et kd0 = 5 sur les jambes : à baisser).

### 5.13 Le jumeau avec des gains figés (simulation, soir)

`tools/twin/mit_hold_sim.py` : `stand_xshape.xml`, base libre sur le sol, les 6 moteurs pilotés par la
loi MIT mesurée (Iq = kp·(q* − q) − kd·q̇ ; couple = 1,85 × Iq sur les AKE90-8, 3,96 × Iq sur les
AK60), évaluée toutes les 1 ms (la loi tourne dans le drive ; le retard CAN ne touche que les
commandes, comme dans `BalanceRL/drive.py`). Abductions kp 120 / kd 4. Départ : keyframe `stand`.
Chute = tangage du torse > 15° ou affaissement > 5 cm. Pas de réflexe ni de politique : gains et
cible figés.

Deux cibles, à ne pas confondre :
- **action 0** = `nominal_cmd` du plant, ce que reçoit le robot pour une action nulle (un bundle le
  range sous le nom `nominal_ctrl` !). Il contient l'affaissement qu'il faut sous kp 200 / kd 5 N·m :
  ≈ 4° de came et 1,6° de cuisse au-delà de la pose debout.
- **pose debout** = `nominal_ctrl` du plant, positions articulaires du keyframe `stand`, sans
  compensation : ce qu'une boucle de position raide (type SET_POS) tient.

| cible | gains (unités) | CoM draft | CoM mesuré (− 8,7 mm) |
|---|---|---|---|
| action 0 | kp 200 / kd 5 N·m (l'entraînement) | **tient** (sur l'équilibre calculé) | tombe en arrière, 1,2 s |
| action 0 | kp 108 / kd 2,7 drive (= 200 / 5 N·m à 0,1 % près) | tombe en arrière, 3,2 s | tombe en arrière, 1,2 s |
| action 0 | kp 200 / kd 1 drive (ce que recevait le robot) | tombe en avant, 0,7 s | tombe en avant, 0,8 s |
| action 0 | kp 500 / kd 1 drive | tombe en avant, 0,5 s | tombe en avant, 0,5 s |
| action 0 | kp 2000 / kd 10 drive | tombe en avant, 0,2 s | tombe en avant, 0,2 s |
| pose debout | kp 200 / kd 5 N·m, 108 / 2,7 ou 200 / 1 drive | tombe en arrière, 0,5 s | tombe en arrière, 0,5 s |
| pose debout | kp 500 / kd 1 drive | tient, penché de 7° en arrière | tombe en arrière, 1,3 s |
| pose debout | kp 2000 / kd 10 drive (hors limites) | tient (− 0,9°) | tient (− 1,0°) |

Mécanisme (pose debout, CoM mesuré, kp 500) : pieds à plat, les cames cèdent de ≈ 2°, les cuisses
de ≈ 1,3°, le torse bascule de 10° en arrière et le centre de gravité recule de ≈ 12 cm en 0,75 s,
jusqu'à passer derrière les talons. **Quelques degrés aux moteurs donnent ≈ 5 fois plus de tangage
au torse** : la jambe en X amplifie, près de son point mort. Couple d'appui prédit dans la pose
debout : cames ≈ 8–10 A, cuisses ≈ 3,5–5 A ; robot en SET_POS : cames 7–11 A. Concorde.

Vidéos (côte à côte, ralenti × 0,5, centre de gravité projeté en rouge), dans ce dossier, hors git
(`.gitignore` exclut les `.mp4`) ; script `tools/twin/render_mit_fige.py` :
- `DASH01_twin_MIT_fige_action0.mp4` : action 0, kp 200 / kd 1 drive (avant correction) contre
  kp 108 / kd 2,7 drive (après correction), CoM mesuré : l'un tombe en avant, l'autre en arrière ;
- `DASH01_twin_MIT_fige_kp200.mp4`, `DASH01_twin_MIT_fige_kp500.mp4` : pose debout, kp 200 ou 500
  contre kp 2000.

**Lecture.**
- **L'équilibre debout à gains figés est étroit et instable.** Avec le CoM draft, il n'existe que
  pour le couple exact (cible action 0, kp 200 / kd 5 N·m) sur lequel `nominal_cmd` a été calculé :
  0,1 % d'écart de gain suffit à le faire tomber en 3 s. Le réflexe de tangage de `BalanceRL` et la
  politique sont ce qui tient le robot debout en simulation, pas la pose.
- **Le robot ne pouvait pas tenir sur l'action 0** : il recevait 1,85 × la raideur d'entraînement,
  donc il allait plus loin que la pose debout, vers l'avant ; et kp plus élevé fait tomber plus vite.
  Cohérent avec « kp 500 ne change pas grand-chose ».
- **Avec le CoM mesuré, même les gains d'entraînement tombent** (en arrière, 1,2 s) : `nominal_cmd`
  est calculé pour un centre de gravité 9 mm trop en avant. Il faut recalculer la pose de départ sur
  le plant mesuré, et réentraîner.
- Pose A (équilibre trouvé à la main, §5.8 : articulations à ≈ 1° de la pose debout, IMU + 6,4° vers
  l'avant) posée de force dans le modèle : torse à + 2,0–2,4° seulement, puis chute en arrière
  ≈ 1,5 s après le passage à kp 200–300. Écart de ≈ 4° de tangage pour les mêmes angles : zéro de
  l'IMU, zéros des articulations, ou harnais pas tout à fait détendu. Ouvert (test `depart_setpos`).
- **Écart de déploiement trouvé et corrigé** : `daemon._policy_send` et `run_policy.send` envoyaient
  au drive les kp / kd de la politique tels quels, alors que le drive les lit en A/rad et A·s/rad
  (§5.10). Correction `cc1bfa5` : division par kt_joint × 0,85 avant l'envoi (non testée sur le
  robot). Les bundles figés `kdval_H` / `kdval_I` envoient désormais kp 216 / 270 au drive.

### 5.14 Plant mesuré `stand_xshape_measured.xml` (build, soir)

Plan `DASH01_plan_jumeau_build_2026-11-30.md`. Branche `twin/measured-com`. Hors robot.

**Construction.** `report/data/standing03/mass-measured-2026-11-30.json` = draft avec le CoM du torse
à (− 25,42 ; + 5,29 ; − 57,87) mm (draft + (− 23,38 ; + 4,84 ; 0)), masses et inerties inchangées.
`build_three_standing.py xshape --masses … --suffix measured` → `BalanceRL/model/stand_xshape_measured.xml`
et `report/data/standing03/built-xshape_measured.json`. Contrôles du constructeur passés : 2 patins
par pied en contact, 72,1 + 70,5 N = poids à 1 %. MuJoCo 3.17.

**Reconstruction du plant actuel (prérequis 1.4).** Pas identique octet pour octet : masses,
géométrie, contacts et actionneurs identiques, seules les sorties du solveur de stance diffèrent
(`nominal_cmd` ≤ 2·10⁻⁴ rad = 0,01°, keyframe ≤ 3·10⁻⁶ rad). Le solveur s'arrête à `nfev` = 700 dans
les deux builds : écart de convergence (version de MuJoCo), pas d'entrée modifiée.
Deux réparations en chemin : `prepare_cad_v2.py` importait au chargement une fonction absente du
`controller/` du Pi (`apply_body_inertials`), le constructeur ne démarrait plus (import déplacé là où
il sert) ; `mit_hold_sim.py --model` ne trouvait pas les maillages dès que `xshape_closed/` est dans le
dépôt (chemins relatifs résolus contre le dossier courant).

| # | Test | Résultat | Critère | |
|---|---|---|---|---|
| V1 | `diff` draft / mesuré | `inertial` du torse (pos seule), `nominal_ctrl`, `nominal_cmd`, keyframe, + nom du modèle (`…_measured`) | limité à ces champs | ✅ |
| V2 | CoM du robot, repère torse (`tools/twin/plant_com.py`) | pose 0 rad : (**+ 1,0 ; + 2,1 ; − 105,4**) mm ; cames − 1,5° / cuisses + 2,6° : (− 0,8 ; + 2,1) ; signes inverses : (+ 2,8 ; + 2,1) | (+ 1,0 ± 3 ; + 2,1 ± 3) | ✅ |
| V3 | action 0, kp 200 / kd 5 N·m | tient 5 s, tangage 0,0° | tient, < 1° | ✅ |
| V4 | action 0, kp 108 / kd 2,7 drive | tombe en arrière à 3,12 s (draft : 3,15 s) | ≥ 3 s | ✅ |
| V5 | pose debout, kp 500 / kd 1 drive | **tient**, penché de 7,3° en arrière (max 9,0°), cames ≈ 9,6 A (draft : idem, 7,3°) | tombe en arrière | ❌ |
| V6 | couples d'appui (V3) | cames 14,5–14,6 N·m (7,9 A), cuisses 5,3 N·m | 12–16 / 4–7 N·m | ✅ |
| V7 | `nominal_cmd` mesuré − draft | cames ∓ 0,4°, cuisses ± 0,95° (pose debout : cames ∓ 0,5°, cuisses ± 1,0°) | ordre du degré | ✅ |

V2 : le draft à 0 rad redonne le + 9,7 / − 105,4 mm du §5.9 (même outil), et le plant mesuré tombe
sur la mesure. Le CoM au keyframe passe de (+ 6,7 ; + 0,3) à (− 2,7 ; + 2,1) mm.

**Lecture de V5.** Le critère venait du §5.13, où le CoM mesuré était appliqué au plant draft
(`--com-shift`) **sans recalculer la pose debout** : la chute à kp 500 y venait de là. Le build
recalcule `nominal_ctrl` pour le CoM mesuré, et le plant redevient le draft à 9 mm près : il tient sur
sa propre pose debout. **Le CoM mesuré n'explique donc pas, à lui seul, que le robot ne tienne pas**
(cohérent avec le §5.9 : 9 mm ≈ 0,7° d'inclinaison). Ce qui reproduit le robot, dans les deux plants,
c'est la pose qu'il reçoit vraiment, 0 rad (`--target zero`) : chute en 0,5–0,8 s pour kp 200, 500
et 2000 drive, draft comme mesuré (en arrière ; le draft à kp 200 s'affaisse de plus de 5 cm). Restent les suspects du §5.9 : zéros des articulations
et de l'IMU (test `depart_setpos`, §7 #17). Rien de changé aux gains ni au plant pour V5.

### 5.15 Premier équilibre trouvé au curseur bassin (nuit)

Curseur « bassin avant / arrière » (branche `webui/pelvis-slider`, déployée `c827e0e`, plan
`DASH01_plan_curseur_bassin_2026-11-30.md`). Robot au sol, pieds à plat, **MIT hold kp 300 / kd 1
(unités drive) sur cames, cuisses et abductions**, harnais sans aucune tension.

- **Curseur à + 54 mm** : le robot **tient**, torse à l'horizontale à l'inclinomètre, « depuis un
  moment ». Il a fallu l'ajuster à la main pour qu'il se pose dessus, puis le pousser jusqu'à
  l'horizontale : l'équilibre existe mais il est étroit.
- **Prédiction de la table** (`pelvis_lut.json`, plant mesuré) à + 54 mm : centre de gravité **au
  milieu de l'appui** (marge talon 136,5 mm, marge pointe 132,6 mm ; à 0 mm il est 48 mm en arrière
  du milieu) ; bassin − 1,4 mm ; cames ≈ 7,5–7,7 A, cuisses ≈ − 2,5–2,7 A (statique, raide).
- **Simulation à gains figés** (`mit_hold_sim`, kp 300 / kd 1 drive partout, cible = table à + 54 mm,
  plant mesuré) : le modèle **tombe en arrière** ≈ 0,8 s après le passage aux gains MIT ; il ne
  tient qu'à + 80 mm (penché de 10° en arrière). Le robot réel tient là où le modèle tombe : il
  manque au jumeau un effet stabilisant (frottements et crantage des drives et de la 4-barres ?
  Kt effectif ? zéros articulaires ?), ou la pose réelle diffère de la cible (affaissement + la
  poussée à la main). La capture (angles réels, courants) tranchera.

### 5.16 La pose d'équilibre mesurée, et le modèle (nuit)

Captures `Logs/DASH01_bassin_2026-11-30/` : `pelvis_20260823_021013_+54mm.json`,
`pelvis_20260823_021359_+54mm.json` (bouton « Capturer ce point », 3 s) et
`pose_equilibre_54mm_20260823_021427.json` (`capture_pose.py`). MIT hold kp 300 / kd 1 (drive) sur les
6 moteurs, torse à l'horizontale à l'inclinomètre, harnais sans tension.

| | came G | cuisse G | came D | cuisse D | abductions |
|---|---|---|---|---|---|
| position mesurée (deg normalisés) | 49,77 | 8,71 | 49,90 | 8,29 | − 25,0 / − 25,1 |
| cible envoyée (deg normalisés) | 50,90 | 8,71 | 50,68 | 8,45 | − 25,0 |
| position mesurée, repère du modèle (deg) | − 5,70 | + 8,40 | + 5,35 | − 8,55 | 0 |
| courant (A) | − 5,6 | − 0,4 | + 4,3 | 0,0 | − 0,2 / − 0,4 |

Contrôle : Iq = kp × écart (cible − position) donne 5,9 A (came G) et 3,8–4,4 A (came D) : conforme.

- **Base du curseur** : la pose politique (cames 53,99 / 53,77, cuisses 14,55 / 14,28 deg normalisés,
  soit cames − 1,5° et cuisses + 2,6° par rapport à la pose stand), pas `STAND_POSE_DEG` comme prévu
  au plan. En termes de table (comptée depuis la pose stand), la cible vaut donc **≈ + 79 mm**, pas
  + 54 mm (cames − 4,57° → ≈ + 80 mm ; cuisses + 8,40° → ≈ + 78 mm).
- **Accord avec le modèle à + 80 mm** : la table prédit cames ≈ 5,6–5,8 A, cuisses ≈ − 0,8 à − 1,0 A
  (mesuré 4,3–5,6 A et 0 à − 0,4 A) ; le jumeau mesuré à gains figés kp 300 / kd 1 **tient** à + 80 mm
  et tombe en arrière à toutes les positions de 0 à + 64 mm (§5.15). Le jumeau est validé sur ce
  point, à ≈ 1 A près sur les courants. Il tient penché de ≈ 10° en arrière là où le robot est à plat
  (à suivre avec le point IMU ci-dessous et les zéros articulaires).
- **Tangage IMU** : torse à plat à l'inclinomètre, l'IMU lit **− 3,6°** (roulis − 1,3°) ; l'accéléromètre
  brut, biais retiré (§5.9), donne ≈ 3,7° par rapport à la capture « à plat » de la calibration : ce
  n'est pas le filtre, c'est la référence de la calibration qui est décalée d'environ 4°. À refaire,
  inclinomètre posé sur la plaque, de préférence dans cette pose.
- Biais du gyro publié ≈ (0,94 ; 0,37 ; − 0,54) °/s : à recapturer robot immobile.
- Affaissement : cames ≈ 0,8–1,1°, cuisses ≈ 0–0,2°. Températures après le maintien : cames 48–49 °C,
  cuisses 43 / 53 °C, abductions 41 °C.

**Décision (Tim)** : cette pose est la nouvelle pose debout de référence ; la prochaine politique doit
l'atteindre et la tenir (`DASH01_plan_config_entrainement_2026-11-30.md`, §6).

## 6. Ce qu'on a compris

1. **La boucle de courant du drive fait partie du problème.** Le 25/11, on concluait que
   l'oscillation vivait dans le chemin MIT du firmware et qu'aucun de nos réglages n'y pouvait
   rien. Cela reste vrai pour **nos** gains (kp_MIT / kd_MIT ne la déclenchent pas seuls), mais un
   réglage **du drive**, Kp_I / Ki_I, déplace nettement le seuil.
2. **Interprétation (non prouvée)** : une boucle de courant plus rapide a moins de marge de phase
   face aux retards du drive (échantillonnage, PWM, estimation de position). Sous charge, la
   cascade MIT + courant devient instable. Diviser Kp_I / Ki_I par 2 rend de la marge.
3. **Ce que ça ne dit pas encore** : si l'oscillation est propre au MIT ou si `SET_CURRENT` sous
   charge la montre aussi, puisque la même boucle de courant est en jeu. C'est le test A5 du plan
   (loi d'impédance calculée sur le Pi, envoyée en `SET_CURRENT`).
4. **Le prix à payer** : une boucle de courant deux fois plus lente suit moins bien un couple qui
   varie vite. À mesurer avant de garder ÷ 2 sur le robot.
5. **kp_MIT est en A/rad pour le drive.** C'est sans lien avec l'oscillation, mais à corriger dans
   la chaîne sim-to-real (diviser par Kt au déploiement, ou réentraîner avec la vraie raideur), une
   fois le couple confirmé.

6. **Le drive lit kp et kd en courant** : Iq = kp·err + kd·(ω* − ω), kp en A/rad, kd en A·s/rad,
   côté sortie (§5.3, §5.10). La politique envoyait ses gains N·m tels quels : 1,85 × la raideur et
   l'amortissement d'entraînement sur les jambes, ≈ 4 × sur les abductions. Corrigé au déploiement
   (`cc1bfa5`).
7. **Le bruit dépend surtout de kd_MIT** : à ≈ ÷ 2,4 des gains de courant d'origine, kd 1 silencieux,
   kd 5 bruyant ; kd_max retenu = 2 A·s/rad, soit ≈ 3,7 N·m·s/rad à l'entraînement (§5.12).
8. **Centre de gravité réel ≈ 9 mm en arrière du modèle** (fil à plomb, § 5.9) ; masse à 1 % près.
9. **Le jumeau reproduit le robot** : aucun jeu de gains figés ne tient le robot debout dans la
   plage du drive ; la jambe en X amplifie ≈ 5 × les défauts articulaires en tangage du torse ; le
   CoM mesuré déplace l'équilibre de la pose de départ (§5.13). D'où : nouveau plant, nouvelle pose
   de départ, réentraînement, gains convertis au déploiement.

## 7. Suite

| # | Action | Ce que ça dit |
|---|---|---|
| 1 | Corriger le détecteur d'emballement (seuil 1,5 A, sauts trame à trame) | sécurité des prochains essais |
| 2 | ~~Kp_I / Ki_I ÷ 2 : `--phase A --steps A2d…A3b`~~ **fait (§5.5)** | plus d'emballement, bouffées amorties à kd_MIT 5 |
| 3 | ~~Kp_I / Ki_I ÷ 4 : même banc~~ **fait (§5.6)** | propre sous appui jusqu'à 5–6 A, A3b ripple borné |
| 3 bis | À ÷ 4 : hold kd_MIT 5, monter vers 10–12 A (effort debout) | le seuil passe-t-il au-delà de l'usage réel ? |
| 4 | Répéter origine / ÷ 2 deux ou trois fois chacun, même geste | passer de « tendance » à « mesure » |
| 5 | Masse + levier sur la came en MIT | confirmer le facteur Kt sur kp_MIT (§5.3) |
| 6 | Réponse de la boucle de courant à ÷ 2 (échelon de couple) | ce qu'on perd en bande passante |
| 7 | Test A5 du plan (`SET_CURRENT` sous charge) | l'oscillation est-elle propre au MIT ? |
| 8 | Relever R, L de la came dans l'outil | chiffrer ω_c de la boucle de courant pour chaque réglage |

**État du drive** : Kp_I / Ki_I à ÷ 4 (0,0517 / 600) sur la came gauche après le banc §5.6.
Gains d'origine à restaurer par Load from file (`came_G_gains_orig`) + Write + Read si on n'y touche plus. Ne pas utiliser *Motor Identification* pour restaurer : elle recalcule les
gains.

**Ajouts après les essais debout (§5.8)**, dans l'ordre :

| # | Action | Ce que ça dit |
|---|---|---|
| 9 | Kp_I / Ki_I **÷ 3** sur les 4 AKE90-8 ; harnais réglé pour cames à 7–11 A ; grille kp_MIT {200, 300} × kd_MIT {1, 2, 5} | le plus grand kd silencieux sous vraie charge |
| 10 | Rs, Ls de chaque AKE90-8 dans l'outil | la vitesse de la boucle de courant pour chaque facteur (le prix à payer) |
| 11 | MIT hold debout aux gains d'origine, kp 300 / kd 1 | confirme que les gains de courant ne changent pas la tenue |
| 12 | Captures `equilibre_B` (autre configuration), `depart_setpos` (harnais détendu), pesée | décalage du centre de gravité, jumeau numérique |
| 13 | Jumeau : unités de kd_MIT (banc), plafond de kd = le kd silencieux trouvé en 9, centre de gravité, masse du tibia (ressort 0,249 kg compté dans `dynstore.py`, déposé sur le robot) | ce que la politique doit apprendre |
| 14 | IMU : zéro du gyro (raté), inclinaisons gauche / droite (16° d'écart) | avant toute nouvelle politique |
| 15 | Politique : onglet de l'interface fermé (≥ 99 Hz) | runs plus longs que 1 s |

**État du robot en fin d'après-midi** : les 4 AKE90-8 à Kp_I / Ki_I = 0,1 / 1200 ; case MIT hold à
décocher en fin de séance (`hold.mit`).

**Ajouts du soir (après §5.9–5.13)**, dans l'ordre :

| # | Action | Qui | Ce que ça dit |
|---|---|---|---|
| 16 | ~~CoM au fil à plomb, pesée, semelle, unités de kd~~ **fait (§5.9, §5.10)** | Tim / Claude | jumeau |
| 17 | Capture `depart_setpos`, robot au sol, SET_POS, harnais détendu (modèle : tangage − 0,2°) | Tim | l'écart de 4° de la pose A |
| 18 | Biais du gyro (robot posé immobile) ; confirmer Kp_I / Ki_I de la came et de la cuisse gauches | Tim | IMU, journal |
| 19 | Construire le plant mesuré : `DASH01_plan_jumeau_build_2026-11-30.md` | Claude Code | nouveau plant + nouvelle pose de départ |
| 20 | Configuration d'entraînement : `DASH01_plan_config_entrainement_2026-11-30.md` | Léo-Paul | nouvelle politique |
| 21 | PR `fix/mit-gain-units` vers `main` (correction `cc1bfa5`), puis copie sur le Pi | Tim | gains au bon niveau sur le robot |
| 22 | Sur le robot, après 21 : run figé, vérifier kp_MIT ≈ 108 pour kp politique 200 | Tim | la correction |
| 23 | ~~Bassin translaté parallèlement au sol (torse à plat) pour trouver l'équilibre~~ **fait (§5.15–5.16)** | Tim | pose de départ réelle, validation du jumeau |
| 24 | Recalibrer le « à plat » de l'IMU dans la pose du §5.16, inclinomètre sur la plaque ; recapturer le biais du gyro | Tim | tangage vu par la politique |
| 25 | Nouvelle politique visant la pose du §5.16 | Léo-Paul | debout en MIT avec politique |

**État du robot en fin de soirée** : les 4 AKE90-8 aux gains du §5.11 (≈ ÷ 2,4) ; kd_MIT ≤ 2.

## 8. Fichiers

`Logs/DASH01_banc_courant_2026-11-30/` :
- `mit_hold_105_kp50_kd1_20260822_182751.npz` (origine, sans appui), `…182856.npz` (÷ 2),
  `…182957.npz` (× 1,5), `…183043.npz` (÷ 2), `…183455.npz` (origine, avec appui) ;
- `mit_bench_105_gains_half.npz` : banc A2d–A3b avec Kp_I / Ki_I ÷ 2 (§5.5) ; analyse dans
  `analyse_gains_half/` (`summary.md`, figures par étape). `analyse_gains_half/spectrogram.png` (2 Mo) est dans
  [`dash-reports/sim2real-logs/DASH01_banc_courant_2026-11-30/`](https://github.com/Dash-organisation/dash-reports/tree/main/sim2real-logs/DASH01_banc_courant_2026-11-30) ;
  l'audio `audio_gains_half.m4a` n'est pas publié ;
- `mit_bench_105_gains_quarter.npz` : banc A2d–A3b avec Kp_I / Ki_I ÷ 4 (§5.6) ; analyse dans
  `analyse_gains_quarter/`. `spectrogram.png` : `dash-reports`, même dossier ; audio `audio_gains_quarter.m4a` non publié ;
- `fig_spectres_gains.png` et `make_fig_spectres.py` : spectres sonores origine / ÷ 2 / ÷ 4 (§5.7) ;
- `../DASH01_pose_2026-11-30/pose_equilibre_avant_20260822_221648.json` : capture du point
  d'équilibre (§5.8) ; script de capture en lecture seule `capture_pose.py` (sur le Pi, dans `~`) ;
- `../DASH01_policy_2026-11-30/raw/policyrun_20260822_215011_standing04_xshape_best.npz` : run de
  politique à ÷ 2 (§5.8). Les autres fichiers de ce dossier sont des copies des runs 5 à 9 (20/11) ;
- `make_figures.py` : relit les cinq `.npz`, écrit `fig_holds_iq.png` et `fig_raideur.png`, et
  imprime le tableau du §5.1 (`python3 docs/sim2real/Logs/DASH01_banc_courant_2026-11-30/make_figures.py`).
