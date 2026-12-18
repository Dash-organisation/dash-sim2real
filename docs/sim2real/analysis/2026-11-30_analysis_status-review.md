# DASH-01 — Bilan de la journée du 30/11/2026

**Résultat : le robot tient debout tout seul en MIT.** Pieds à plat, torse à l'horizontale (vérifié à
l'inclinomètre), harnais sans tension, MIT hold kp 300 / kd 1 (unités du drive) sur les 6 moteurs.
Cette pose est **la nouvelle pose debout de référence** : c'est celle que la prochaine politique doit
atteindre et tenir. Détails : journal §5.15–5.16.

## 1. Ce qu'on a atteint

| # | Résultat | Où |
|---|---|---|
| 1 | **Sifflement des AKE90-8 compris et maîtrisé** : il vient de la boucle de courant du drive et se déclenche surtout avec kd_MIT. Gains de courant ≈ ÷ 2,4 sur les 4 AKE90-8 ; **kd_MIT ≤ 2** (kd 1 silencieux, kd 5 bruyant). | §5.5–5.8, 5.11, 5.12 |
| 2 | **Unités du drive mesurées** : Iq = kp·(θ* − θ) + kd·(ω* − ω), kp en A/rad, kd en A·s/rad. 1 unité = 1,85 N·m(/s)/rad sur un AKE90-8, ≈ 4 sur un AK60. | §5.3, 5.10 |
| 3 | **Bug de déploiement trouvé et corrigé** : la politique envoyait ses gains N·m tels quels (1,85 × trop raide et trop amorti aux jambes, ≈ 4 × aux abductions). Correction `cc1bfa5`, déployée sur le Pi. | §5.13, `cc1bfa5` |
| 4 | **Jumeau mesuré** : masse 14,4 kg (modèle − 1 %), centre de gravité au fil à plomb ≈ 9 mm plus en arrière que le modèle, biais de l'accéléromètre corrigé, semelle = CAD. Nouveau plant `stand_xshape_measured.xml`. | §5.9, plans jumeau |
| 5 | **Le jumeau reproduit le robot** : à gains figés, la pose de départ s'effondre (la jambe en X amplifie ≈ 5 × les écarts articulaires en tangage du torse). Vidéos pour le rapport. | §5.13, `DASH01_twin_MIT_fige_*.mp4` |
| 6 | **Curseur « bassin avant / arrière » dans la web UI** (pied à plat, torse à plat, loi calculée sur le modèle), avec rampe, garde-fous, capture et prédiction du modèle. Déployé. | plan curseur, `c827e0e` |
| 7 | **Premier équilibre debout en MIT** au curseur, et le modèle le confirme (§2 ci-dessous). | §5.15–5.16 |

## 2. La pose d'équilibre trouvée

Mesures (captures `logs/2026-11-30_pelvis/`, moyennes sur 3 s) :

| | came G | cuisse G | came D | cuisse D | abductions |
|---|---|---|---|---|---|
| **position mesurée** (deg normalisés) | 49,77 | 8,71 | 49,90 | 8,29 | − 25,0 / − 25,1 |
| cible envoyée (deg normalisés) | 50,90 | 8,71 | 50,68 | 8,45 | − 25,0 |
| position mesurée, **repère du modèle** (deg) | − 5,70 | + 8,40 | + 5,35 | − 8,55 | 0 |
| courant (A) | − 5,6 | − 0,4 | + 4,3 | 0,0 | − 0,2 / − 0,4 |

- Le curseur affichait **+ 54 mm**, mais il partait de la pose politique (cames − 1,5°, cuisses + 2,6° par
  rapport à la pose « stand ») : la cible équivaut à **≈ + 79 mm** de la table, comptés depuis la
  pose stand.
- **Le modèle est d'accord** : à + 80 mm, la table prédit cames ≈ 5,6–5,8 A et cuisses ≈ − 0,8 à − 1,0 A
  (mesuré : 4,3–5,6 A et 0 à − 0,4 A), et le jumeau à gains figés kp 300 / kd 1 **tient** à + 80 mm
  alors qu'il tombe à toutes les positions en dessous. Le centre de gravité y est au-dessus de l'avant
  de la semelle plutôt qu'au milieu.
- Affaissement sous la charge : cames ≈ 1°, cuisses ≈ 0,1°.
- Températures après un long maintien : cames 48–49 °C, cuisse droite 53 °C.

## 3. Ce qui reste ouvert

1. **Tangage de l'IMU** : torse à l'horizontale à l'inclinomètre, l'IMU lit **− 3,6°** (l'accéléromètre
   brut le confirme, ce n'est pas le filtre). La calibration « à plat » du support est décalée d'environ
   4°. À refaire, idéalement dans cette pose, inclinomètre posé sur la plaque ; sinon la politique verra
   un tangage faux.
2. **Biais du gyro** à refaire, robot posé et immobile (≈ 1 °/s aujourd'hui).
3. La correction d'unités n'a pas encore été essayée avec une politique.
4. Les masses des segments restent celles de la CAD corrigée.

## 4. La suite : la nouvelle politique

- **Objectif** : que la politique amène le robot dans la pose du §2 et l'y tienne, en MIT, kd ≤ 2 côté
  drive, sous petites poussées.
- **Plant** : `stand_xshape_measured.xml`. **Pose nominale** : les angles mesurés du §2 (repère du
  modèle), avec la cible qui compense l'affaissement aux gains d'entraînement. Vérifier sur le modèle
  qu'à ces angles, pieds à plat, le torse est à plat.
- **Entraînement** : `kd_hi` = 3,5 N·m·s/rad, kd au centre 2,5 aux jambes, randomisation du centre de
  gravité, du gain effectif (82–98 %) et d'un décalage du tangage IMU (± 4° tant que le point ouvert 1
  n'est pas réglé). Plan : `DASH01_plan_config_entrainement_2026-11-30.md`.
- **Déploiement** : la correction d'unités est déjà sur le Pi ; premier essai à l'action 0, puis runs de
  10 s.

À pousser sur GitHub pour Léo-Paul : la branche `hw/mit_bench` (journaux, plans, données), la PR
`fix/mit-gain-units`, et la branche `webui/pelvis-slider`.
