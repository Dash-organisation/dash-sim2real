# tools/mit_bench — banc « came libre » : l'oscillation MIT des AKE90-8

Résultats du banc : [journal du 25/11](../../docs/sim2real/journal/2026-11-25_journal.md). Lecture des
résultats : dernière section de ce fichier.

> **English summary.** `controller/tools/mit_bench.py` runs on the Pi, on one drive (left cam, can1
> id 105, unlinked from the leg): SET_CURRENT 0, SET_POS, MIT at a ladder of kp/kd, MIT as a damper,
> MIT in slow rotation and SET_RPM, with speed / current / temperature / error / silence / runaway
> guards. Every stop releases with 1 s of ticks that each send `mit.limp_payload()` then
> SET_CURRENT 0 (SET_CURRENT 0 last), then SET_CURRENT 0 alone. It writes one `.npz` per session.
> `--hold --kp --kd` holds one MIT setpoint until Ctrl+C. **Phase B** (blocked cam, section "Phase B"
> below): finds the stop and its side, then
> either a stop proof load (`--proof`, kp_MIT 50 / kd_MIT 0.5, 2 -> 12 A, operator OK per level) or
> the calibration ladder ((kp_MIT, kd_MIT) x Iq 2 -> 12 A by MIT target offset, a 1 deg / 50 ms kick,
> stable / damped / sustained), optionally SET_CURRENT points (`--with-current`). Iq is capped at
> 12 A for the stop. `tools/mit_bench/stability_map.py` maps the phase B sessions. `tools/mit_bench/analyze.py` runs on the Mac: per-step table and figures, and,
> with the phone audio, alignment on the SYNC tap, dominant lines above A0 and an annotated
> spectrogram. Tests: `controller/fixed_gait/webui/tests/test_mit_bench.py` (bench, fake bus) and
> `tools/mit_bench/test_analyze.py` (analyzer, synthetic session), and
> `controller/fixed_gait/webui/tests/test_mit_bench_blocked.py` (phase B on a simulated stop, the
> detector replayed on the 2026-11-25/30 recordings, the stability map).

| Fichier | Tourne sur | Rôle |
| --- | --- | --- |
| `controller/tools/mit_bench.py` | Pi (python-can, numpy) | le banc : étapes, sécurités, enregistrement `.npz` |
| `tools/mit_bench/analyze.py` | Mac (numpy, scipy, matplotlib ; ffmpeg ou afconvert pour le m4a) | tableau, figures, audio |
| `controller/fixed_gait/webui/tests/test_mit_bench.py` | partout, pytest | chaque coupure relâche (limp 1 s puis 0 A), cible MIT = position mesurée, trames MIT de 8 octets, `--dry-run` n'ouvre pas le bus |
| `tools/mit_bench/test_analyze.py` | Mac, pytest | alignement sur le tapotement, raie à 734 Hz retrouvée, mêmes métriques que le banc |
| `tools/mit_bench/stability_map.py` | Mac (numpy, matplotlib) | phase B : carte de stabilité, temps d'extinction, essai de charge de la butée |
| `controller/fixed_gait/webui/tests/test_mit_bench_blocked.py` | partout, pytest | phase B sur une butée simulée : butée et sens, Δθ = Iq / kp_MIT borné, coup de cible, règle d'arrêt, chaque garde (dont « butée lâchée »), relâche ; détecteur rejoué sur les vrais enregistrements |

## Les étapes (phase A)

Toujours en premier : **SYNC**, 5 s à 0 A ; tape **une fois**, sec, sur la came quand l'écran dit
« TAPE MAINTENANT » (pic dans l'audio et dans Iq/vitesse → alignement).

| id | commande | réglage | consigne | durée |
|---|---|---|---|---|
| A0 | `SET_CURRENT 0` | — | ne pas toucher | 5 s |
| A1 | `SET_POS` à la position mesurée | servo | 5 s sans toucher + 10 s appui | 15 s |
| A2a | MIT | kp 0, kd 0 | sans toucher | 5 s |
| A2b | MIT | kp 0,1, kd 0,1 | sans toucher | 5 s |
| A2c | MIT | kp 5, kd 0,5 | sans toucher + appui | 15 s |
| A2d | MIT | kp 50, kd 1 | sans toucher + appui | 15 s |
| A2e | MIT | kp 50, kd 0,1 | sans toucher + appui | 15 s |
| A2f | MIT | kp 50, kd 5 | sans toucher + appui | 15 s |
| A2g | MIT | kp 200, kd 1 | sans toucher + appui | 15 s |
| A3a | MIT amortisseur | kp 0, kd 1 | faire tourner la came à la main, lentement | 10 s |
| A3b | MIT amortisseur | kp 0, kd 5 | idem | 10 s |
| A4a | MIT vitesse | kp 0, kd 1, v_des +1 rad/s | ne pas toucher | 5 s |
| A4b | `SET_RPM` | +1604 ERPM (≈ 1 rad/s sortie) | ne pas toucher | 5 s |

Entre deux étapes : annonce, bip (cloche du terminal, donc sur le Mac si tu es en ssh), 3 s à 0 A.
**Dis l'id de l'étape à voix haute** pendant la pause : c'est l'annotation de l'audio.
Étape « appui » : « APPUIE PROGRESSIVEMENT » pendant 7 s, puis « RELÂCHE » pendant 3 s.
Total ≈ 3 min 20 s pour toute la phase A.

La cible MIT est toujours la position mesurée au début de l'étape. A4a est refusée si la came est
trop près du bord du champ position MIT (±720° brut) : la ramener vers 0 à la main.

**Sécurités** (toutes testées) : kp ≤ 200, kd ≤ 5 ; |vitesse| > 3 rad/s sortie (A4 : 3 rad/s
aussi, v_des + 2) ; |Iq| > 15 A ; T ≥ 60 °C ; code d'erreur ≠ 0 ; aucune trame d'état depuis 50 ms ;
emballement (écart-type d'Iq sur 90 ms > 1,5 A pendant > 0,3 s, ou Iq qui saute de plus de 2 A
d'une trame à l'autre sur > 25 % des trames en 0,3 s, ou vitesse qui change de signe sur > 30 % des
trames en 0,5 s, au-delà de ±0,05 rad/s ; avant le 30/11 : 3 A et pas de critère de sauts, ce qui a
laissé passer 3,6 s d'oscillation). Vitesse, courant, emballement : l'étape s'arrête,
le banc passe à la suivante. Température, erreur, silence, commande d'un autre programme sur le bus,
exception : tout s'arrête. **Ctrl+C une fois = fin de l'étape, deux fois = arrêt de tout.** Chaque
arrêt relâche : après du MIT, 1 s de ticks « `limp_payload` puis `SET_CURRENT 0` » (le
`SET_CURRENT 0` toujours en dernier : c'est lui qui coupe une oscillation), puis `SET_CURRENT 0`
seul ; après du servo seulement, `SET_CURRENT 0` seul.

À savoir en lisant les résultats :
- la trame d'A2a (kp = kd = 0) ne diffère du `limp_payload` de la relâche que par le champ position.
  Si A2a oscille, la relâche peut osciller aussi pendant 1 s : c'est le `SET_CURRENT 0` qui suit
  qui coupe ;
- le facteur 1604 ERPM par rad/s (21 paires × 8) vient de la datasheet, jamais mesuré : l'outil
  affiche aussi la vitesse dérivée de la position (`v_pos`), compare les deux en A4a/A4b ;
- la plage vitesse MIT ±20 rad/s (A4a) vient du manuel V1.0.1 p. 31, pas encore vérifiée sur DASH-01 :
  si A4a ne tourne pas à ≈ 1 rad/s, c'est la plage qui est fausse ;
- l'horloge du Pi est fausse (pas de NTP) : l'heure murale du journal ne sert pas à aligner, le
  SYNC si.

## Phase B : came bloquée (calibration de la boucle de courant)

Le plan du 30/11 n'est pas publié : cette section en reprend le montage et le déroulé. Aucun journal ne
rapporte de session de phase B. Came gauche **sur le robot,
tibia non relié**, contre une **butée rigide fixée au châssis** ; corps du robot fixé. Le principe :
Iq = kp_MIT × écart (journal du 30/11 §5.3), donc une cible MIT placée **derrière** la butée de
Δθ = Iq / kp_MIT donne un courant connu ; si la butée lâche, la came ne va qu'à Δθ plus loin.

**Plafond 12 A** (`BLOCKED_IQ_MAX`), refusé au-delà. Couple estimé τ ≈ 1,85 N·m/A × Iq (Kt de
`deploy_map.json` × 0,85) : à 12 A, ≈ 22 N·m, soit ≈ 280 N si le contact est à 80 mm de l'axe
(`--contact-mm 80` imprime le tableau pour ta butée).

Chaque session commence pareil :
1. **Butée** : à 0 A, pose la came contre la butée, **lâche-la**, Entrée. Le script lit θ_butée
   (0,5 s, la came ne doit pas bouger de plus de 0,5°).
2. **Sens** : MIT kp_MIT 20 / kd_MIT 1, cible θ_butée ± 2°, 1 s chacune. Le côté bloqué ne bouge pas
   (< 0,3°, |Iq| ≈ 0,7 A), l'autre décolle la came de ≥ 1°. Sinon : `stop_not_found`, rien d'autre ne
   tourne. Puis la came est ramenée sur la butée (`SEAT`) et θ_butée relu.
3. Le script affiche θ_butée, le sens, le tableau des efforts, et attend `go`.

**1. L'essai de charge de la butée, d'abord** (`--proof`) : kp_MIT 50 / kd_MIT 0,5 (kd ≤ 0,5 ne
s'est jamais emballé le 25/11), paliers 2, 4, 6, 8, 10, 12 A. Chaque palier : montée en 1 s,
maintien 2 s, descente en 0,5 s, relâche, puis le script affiche l'Iq mesuré et **l'enfoncement de
la butée** (°), et attend Entrée pour le palier suivant (q = arrêter). Regarde la butée à chaque
palier. Tout palier anormal (garde, emballement) arrête l'essai.
```bash
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase B --proof --contact-mm <mm> --dry-run
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase B --proof --contact-mm <mm>
```

**2. L'échelle de calibration** (une session = un réglage Kp_I / Ki_I, nommé par `--tag`) : pour
chaque (kp_MIT, kd_MIT) de {50, 200} × {1, 5}, Iq 2 → 12 A ; à chaque point 0,5 s de montée, 3 s de
maintien, **coup de cible de +1° vers la butée pendant 50 ms**, 2 s d'observation, relâche, 3 s à
0 A. Classement sur l'observation : **stable** (écart-type d'Iq sur 90 ms < 0,3 A dès la fin du
transitoire du coup, ≤ 0,12 s), **amorti** (retombe sous 0,3 A en ≤ 0,5 s ; le temps d'extinction
est noté), **entretenu** (au-delà, ou garde d'emballement : 1,5 A pendant 0,5 s, ou sauts > 2 A sur
plus de la moitié des trames en 0,5 s). Au premier « entretenu » d'un couple, ses Iq supérieurs
sont sautés. ≈ 5 min par session.
```bash
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase B --tag gains_quarter
../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase B --tag gains_half --pairs 50/5 --iq 2,4,6
```
`--with-current` ajoute ensuite des points `SET_CURRENT` aux mêmes Iq, vers la butée (un **coup de
marteau léger** quand l'écran dit « TAP ») : seulement si la butée a tenu toute l'échelle.

**Sécurités de la phase B**, en plus de celles du banc : la came qui s'éloigne de θ_butée de plus de
2° (`--stop-move-deg`) arrête tout (butée lâchée) ; vitesse > 2 rad/s ; pause à 0 A au-dessus de
50 °C jusqu'à 47 °C (10 min au plus), arrêt à 55 °C ; |Iq| > 15 A. Ctrl+C pendant une question (à
0 A) : arrêt ; pendant un point : fin du point (l'échelle continue, l'essai de charge s'arrête).

**Analyse** (Mac) :
```bash
python tools/mit_bench/stability_map.py <proof>.npz <gains_quarter>.npz <gains_half>.npz --out <dossier>
```
`stability_map.md` (par session et par couple : Iq max stable, premier amorti, premier entretenu ;
enfoncement de la butée par palier pour `--proof`), `stability_map.png`, `extinction.png`,
`proof.png`.

## Déroulé opérateur

1. **Montage** (journal du 25/11). Came gauche dévissée de la liaison (vissée sur le moteur, libre). Robot sur
   son support ou suspendu. Batterie 50–51 V, chargeur débranché, E-STOP à portée. Téléphone à 20 cm
   de la came, toujours au même endroit.
2. **Interface web : LIMP.** Puis arrêter le daemon, en ssh sur le Pi. C'est `runningrobot-webui`
   (`server.py`, le daemon) qui ouvre le CAN ; `runningrobot-ui` ne touche pas au matériel, mais il
   a `Wants=runningrobot-webui` et redémarrerait le daemon s'il redémarre lui-même : arrête les deux.
   ```bash
   ssh nemo@192.168.4.1
   sudo systemctl stop runningrobot-ui runningrobot-webui
   systemctl is-active runningrobot-ui runningrobot-webui     # inactive inactive
   pgrep -af server.py                                         # rien
   ```
3. **Déployer l'outil** (depuis le Mac, à la racine du repo, une fois le commit fait). Depuis le
   30/11 le Pi est enregistré sur un commit de ce repo, `deploy_to_pi.sh` suffit ; répondre **non**
   au redémarrage du service.
   ```bash
   ./controller/deploy_to_pi.sh --check
   ./controller/deploy_to_pi.sh
   ```
4. **Relire le plan et vérifier les imports**, sur le Pi :
   ```bash
   cd ~/running_robot/robot
   ../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A --dry-run
   ../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A --mock --yes --steps A0 --out /tmp/mock.npz
   ```
   (le `--mock` n'ouvre pas le CAN ; ≈ 20 s.)
5. **Lancer l'enregistrement du téléphone**, puis :
   ```bash
   ../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A
   ```
   Taper `go`. Suivre les consignes. Le préflight écoute 0,5 s sans rien envoyer : il refuse de
   démarrer s'il voit un autre programme commander le bus, si l'id 105 ne répond pas, si le drive
   est en erreur ou à ≥ 60 °C. Pour rejouer : `--steps A2d,A3` (un id ou un préfixe).
   Sortie : `mit_bench_105_<date>.npz` dans le dossier courant (ou `--out`).
6. **Rapatrier** le `.npz` et l'audio dans `docs/sim2real/logs/<date>_cam-bench/` (fichiers
   > 1 MiB → `dash-reports`, voir `CLAUDE.md`) :
   ```bash
   scp nemo@192.168.4.1:running_robot/robot/mit_bench_105_*.npz docs/sim2real/logs/<date>_cam-bench/
   python tools/mit_bench/analyze.py docs/sim2real/logs/<date>_cam-bench/mit_bench_105_<ts>.npz \
       --audio <audio>.m4a --out docs/sim2real/logs/<date>_cam-bench/analyse
   ```
   Si le tapotement est mal repéré dans l'audio, `summary.md` liste les candidats : relancer avec
   `--sync-audio-t <t>` (et `--sync-data-t <t>` si besoin).
7. **Relancer le daemon** et vérifier que les 6 moteurs répondent (interface web) :
   ```bash
   sudo systemctl start runningrobot-webui runningrobot-ui
   journalctl -u runningrobot-webui -n 30 --no-pager
   ```
8. Au remontage de la came sur la jambe : refaire la calibration du zéro de cette articulation
   (`session_calibration.json`).

**À renvoyer** : `summary.md`, les figures, l'audio, et tes remarques (ce que tu as entendu, à quelle
étape).

## Lecture des résultats

Les hypothèses H1 à H4 et ce que chacune prédit sont dans le
[journal du 25/11](../../docs/sim2real/journal/2026-11-25_journal.md), §4.1.

| Résultat | Conclusion | Suite |
|---|---|---|
| A2a (kp = kd = 0) oscille | H1 : le mode MIT oscille sans loi ni courant | dossier pour CubeMars ; pas de réglage possible chez nous |
| A2a calme, A2b–A2g oscillent sans appui | H1 ou H2 : la loi MIT déclenche, même sans charge | phase B (MIT vs `SET_CURRENT`) |
| Rien sans appui, oscillation avec appui, seuil en Iq net | H4 (saturation) ou H2 à fort courant | phase B ; relever Duty/Vq dans l'outil CubeMars au seuil |
| Aucune oscillation en came libre, même en appui | **H3** : la mécanique de la jambe est nécessaire | remonter la liaison, refaire le banc pièce par pièce |
| Fréquences en came libre ≠ 734 Hz / 7 kHz du 25/11 | la fréquence dépend de la mécanique (H3 participe) | comparer au même enregistrement avec jambe montée |
| A1, A4b (servo) calmes et A3/A4a (MIT) oscillent | confirme : propre au chemin MIT | |
