# DASH-01 — Plan : configuration d'entraînement de la nouvelle politique debout

Rédigé le 30/11/2026 pour Léo-Paul. Prérequis : le plant mesuré
(`DASH01_plan_jumeau_build_2026-11-30.md`) et la correction d'unités au déploiement (`cc1bfa5`,
PR `fix/mit-gain-units`). Mesures et raisons : `DASH01_journal_2026-11-30.md` §5.9–5.13.

## 1. Ce qui a changé côté robot (à lire d'abord)

1. **Unités des gains.** Le drive lit kp en A/rad et kd en A·s/rad (mesuré, §5.10). Depuis `cc1bfa5`,
   le déploiement divise les gains de la politique par kt × 0,85 (1,85 jambes, 3,96 abductions).
   **L'entraînement reste en N·m/rad et N·m·s/rad** : rien à convertir côté BalanceRL. Avant cette
   correction, le robot recevait 1,85 × (jambes) et ≈ 4 × (abductions) l'impédance entraînée.
2. **Plafond de kd.** Au-delà de kd_MIT 2 A·s/rad, les AKE90-8 sifflent (boucle de courant, §5.12).
   2 A·s/rad = **3,7 N·m·s/rad** aux jambes.
3. **Centre de gravité** ≈ 9 mm plus en arrière que dans `stand_xshape.xml` (§5.9).
4. **Aucun jeu de gains figés ne tient le robot debout** dans la plage du drive : l'équilibre à gains
   d'entraînement existe seulement sur le `nominal_cmd` calculé, et il est instable (§5.13). La
   politique (et le réflexe de tangage) doivent équilibrer activement dès t = 0.

## 2. Modifications de `BalanceRL/config.py` (série STAND-06, à partir de la config STAND-05)

| Paramètre | Actuel | Nouveau | Pourquoi |
|---|---|---|---|
| plant | `stand_xshape.xml` | `stand_xshape_measured.xml` | CoM mesuré |
| `kd_hi` | 5,0 (« MIT wire maximum ») | **3,5** | kd_MIT 2 A·s/rad = 3,7 N·m·s/rad aux jambes, marge 5 % ; corriger le commentaire |
| `drive_kd` (a = 0) | (4, 5, 5, 4, 5, 5) | **(3,5, 2,5, 2,5, 3,5, 2,5, 2,5)** | le centre de la plage doit être sous le plafond ; abductions plafonnées aussi tant que `kd_hi` est un scalaire |
| `kd_lo` | 0,2 | 0,2 | inchangé |
| `kp_lo` / `kp_hi` | 20 / 500 | 20 / 500 | 500 N·m/rad = 270 A/rad aux jambes, 126 aux abductions : dans la plage du drive ; corriger le commentaire « MIT wire maximum » |
| `drive_kp` (a = 0) | (120, 200, 200, 120, 200, 200) | inchangé | |
| `nominal_cmd` / keyframe | du plant draft | **ceux du plant mesuré** (lus dans le XML) | |
| `com_shift_m` | ± 30 mm par axe | ± 30 mm en x (centré sur le CoM mesuré), ± 15 mm en y, ± 15 mm en z | l'incertitude est maintenant de quelques mm ; garder de la marge en x pour la batterie et les câbles |
| `dr_mass_global` / `dr_mass_body` | 0,10 / 0,10 | 0,05 / 0,10 | masse totale pesée à ± 1 % |
| retard `drive_delay_range_ms` | 6–18 ms | inchangé | 7 ms mesuré |
| **nouveau** : échelle de gain effective | — | **× U(0,82 ; 0,98) / 0,85** sur kp et kd, par épisode et par moteur | Kt effectif mesuré 82–98 % (`jointmap.py`) : c'est l'erreur restante de la conversion |
| **nouveau** : biais de tangage IMU | (bruit seulement) | **± 3°** constant par épisode (± 1° une fois `depart_setpos` fait) | écart de 4° non résolu sur la pose A (§5.13) |
| réflexe de tangage | activé | activé, inchangé | stabilise l'équilibre instable |

Si `kd_hi` peut devenir un tuple par moteur : abductions 4,0 (AK60, = 1,0 A·s/rad, pas de bruit
constaté), jambes 3,5.

## 3. Critères en simulation (avant export)

| # | Critère | Seuil |
|---|---|---|
| S1 | Tenir debout sans poussée, depuis le keyframe du plant mesuré | 30 s, 100 % des épisodes d'éval |
| S2 | Poussées de l'éval STAND-05 | ≥ taux de STAND-05 |
| S3 | kd utilisé (jambes) | 99e centile ≤ 3,5 N·m·s/rad (le plafond le garantit) ; noter la médiane |
| S4 | kp utilisé | médiane et 99e centile ; > 400 N·m/rad rare (courant élevé) |
| S5 | Robustesse au CoM | tient sur les deux bords de `com_shift_m` en x |
| S6 | Contrôle croisé, loi du drive | `tools/twin/mit_hold_sim.py` n'évalue que des gains figés ; pour la politique, rejouer quelques épisodes avec la loi « drive » (kp_drive = kp / 1,85, couple = 1,85 × Iq) : doit être identique à la loi N·m à l'arrondi près |

## 4. Export et remise au robot

1. Export du bundle, `verify_export.py` contre la politique torch.
2. Vérifier dans le bundle : `kd_hi` = 3,5, `nominal_ctrl` du bundle (= `nominal_cmd` du plant) =
   celui du plant mesuré.
3. Sur le Pi, la correction `cc1bfa5` doit être en place (sinon le robot reçoit 1,85 × les gains).
   Test : `pytest controller/deploy/tests/test_drive_gains.py`.
4. Premier essai robot (Tim) : run figé à l'action 0 (`make_frozen_bundles.py`), harnais juste tendu,
   onglet de l'interface fermé ; vérifier dans le journal que kp_MIT envoyé ≈ 108 et kd_MIT ≈ 1,35
   pour l'action 0 ; puis runs de politique de 10 s.

## 5. Ce qui reste incertain (à suivre)

- Le tangage IMU (± 4° possible) : test `depart_setpos` (journal §7, #17), puis resserrer la
  randomisation.
- Le zéro des articulations : non mesuré au degré près ; la jambe en X l'amplifie ≈ 5 × en tangage.
- Les masses des segments restent celles de la CAD corrigée (draft).
- La pose d'équilibre réelle, torse à plat (bassin translaté), sera mesurée plus tard par Tim : elle
  servira à valider le plant mesuré et, si besoin, à recentrer `com_shift_m`.

## 6. Mise à jour du 30/11 au soir : la pose cible

Le robot tient debout seul en MIT kp 300 / kd 1 (drive) dans la pose suivante (journal §5.16),
**c'est la pose que la politique doit atteindre et tenir** :

| repère du modèle (deg) | cam_L | thigh_L | cam_R | thigh_R | hip_roll |
|---|---|---|---|---|---|
| position mesurée | − 5,70 | + 8,40 | + 5,35 | − 8,55 | 0 |
| cible envoyée (avec affaissement à kp 300 drive) | − 4,57 | + 8,40 | + 4,57 | − 8,40 | 0 |

À faire avant l'entraînement :
1. Sur `stand_xshape_measured.xml`, poser le modèle à ces angles (positions mesurées), pieds à plat :
   noter le tangage du torse. Le robot réel est à 0° à l'inclinomètre ; le jumeau à gains figés tient
   à cet endroit mais penché de ≈ 10° en arrière (§5.15) : l'écart dit ce qu'il reste à corriger
   (zéros articulaires, ou géométrie).
2. Recalculer `nominal_cmd` pour cette pose aux gains d'entraînement (kp 200 / kd 2,5 N·m aux jambes) :
   c'est l'action 0. Garder l'ancien en commentaire.
3. États initiaux de l'entraînement : autour de cette pose (et non du keyframe `stand` d'origine).
4. Tangage IMU : l'IMU du robot lit − 3,6° quand le torse est à plat. Tant que la calibration n'est pas
   refaite (journal §7 #24), randomiser un décalage de tangage IMU de ± 4° centré sur − 3,6° ; une fois
   refaite, revenir à ± 1° centré sur 0.

Critère supplémentaire en simulation : depuis des départs dans un rayon de ± 20 mm de bassin autour de
cette pose, la politique y revient et tient 30 s.
