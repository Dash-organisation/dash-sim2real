# DASH-01 — Journal du 30 novembre 2026 : les gains de la boucle de courant agissent sur l'oscillation MIT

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

## 7. Suite

| # | Action | Ce que ça dit |
|---|---|---|
| 1 | Corriger le détecteur d'emballement (seuil 1,5 A, sauts trame à trame) | sécurité des prochains essais |
| 2 | Kp_I / Ki_I ÷ 2 : `--phase A --steps A2d,A2f,A2g,A3b` (appui chronométré) | ÷ 2 tient-il à kd_MIT 5, à kp_MIT 200, en amortisseur pur ? |
| 3 | Kp_I / Ki_I ÷ 2 : monter vers 10–12 A (effort debout) | le seuil est-il repoussé au-delà de l'usage réel ? |
| 4 | Répéter origine / ÷ 2 deux ou trois fois chacun, même geste | passer de « tendance » à « mesure » |
| 5 | Masse + levier sur la came en MIT | confirmer le facteur Kt sur kp_MIT (§5.3) |
| 6 | Réponse de la boucle de courant à ÷ 2 (échelon de couple) | ce qu'on perd en bande passante |
| 7 | Test A5 du plan (`SET_CURRENT` sous charge) | l'oscillation est-elle propre au MIT ? |
| 8 | Relever R, L de la came dans l'outil | chiffrer ω_c de la boucle de courant pour chaque réglage |

**État du drive en fin de séance** : à noter (gains ÷ 2 laissés ou origine restaurée par Load from
file + Write + Read). Ne pas utiliser *Motor Identification* pour restaurer : elle recalcule les
gains.

## 8. Fichiers

`Logs/DASH01_banc_courant_2026-11-30/` :
- `mit_hold_105_kp50_kd1_20260822_182751.npz` (origine, sans appui), `…182856.npz` (÷ 2),
  `…182957.npz` (× 1,5), `…183043.npz` (÷ 2), `…183455.npz` (origine, avec appui) ;
- `make_figures.py` : relit les cinq `.npz`, écrit `fig_holds_iq.png` et `fig_raideur.png`, et
  imprime le tableau du §5.1 (`python3 docs/sim2real/Logs/DASH01_banc_courant_2026-11-30/make_figures.py`).
