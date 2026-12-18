# EXPERIMENTS — catalogue of the RL series

> **Skeleton, to be filled in with Léo-Paul.** Results come from `docs/rl/PROJECT_CONTEXT.md` (updated 2026-11-23). They are **simulation-only** results unless stated otherwise.

Artifact rule (from `docs/experiments/README.md`): code and small metrics are versioned; raw traces and checkpoints stay on SCITAS (`/home/rizkalla/running_robot_experiments/`). Write-ups and galleries are in `report/`; files over 1 MiB (videos, progress logs, traces) are in `dash-reports`.

## Overview

| Series | Dates | Question | Known result | Tested on the robot |
| --- | --- | --- | --- | --- |
| WALK-05 | 16/12 | Walk at about 0.5 m/s on the X-shape plant of STAND-08, so that the robot's joint map applies | **not trained yet** | no |
| STAND-08 | 07–09/12 | Can load-bearing gain floors and longer training episodes improve standing at the measured Home pose? | Provisional run `3278706` finished 100M steps. Follow-up `3284663` finished another 50M. Its saved best completed 94/96 planted holds, with 70/96 tolerant and 59/96 strict holds. The deployment bundle passed offline checks. | no |
| STAND-07 | 02/12 | Warm-start the STAND-06 best and learn to recover from random pushes without losing quiet standing | All three runs kept the STAND-06 parent. Push recovery fell from 65/96 to 17/96 in v2 and from 47/96 to 2/96 with randomized handover in v3. | no |
| STAND-06 | 01–06/12 | Retrain quiet-pose tracking for the measured forward stance on the measured-CoM X-shape plant | Completed 100M steps. Best at 44.2M scored 86/96 on the 12 s test and 70/96 on 30 s retention. | yes, all five standing attempts failed on 06/12 |
| QUIET-PUSH-01 | 23/11 | push-only evaluation of the best QUIET-01v2 checkpoints (66 trials per plant, torso pulses 0–60 N for 100 ms) | V2 returns reliably under moderate pushes; X-shape survives 60 N lateral pulses but does not regain the quiet posture; exploratory (two repeats) | no |
| QUIET-01 v1, v2 | 22–23/11 | return to and hold the quiet posture, 3 plants (`BalanceRL/quiet_tracking*.py`) | v1 superseded by v2 after an acceptance fix; v2 best test passes out of 96: V1 71, V2 85, X 89; all-96 retention 62/78/78 (one seed) | no |
| STAND-05 pose-return | 11/11 | return to the rest posture after a recovery | implemented, 23 tests; **not trained** | no |
| STAND-04 | 10–11/11 | stand, plus a recovery step after a push, 3 plants | V1 59/80, V2 52/80, X 72/80 (80-trial replay); `standing04_xshape_best` | **yes, deployed (runs 1–9, 17–20/11)** |
| STAND-03 | 09/11 | stand, 3 plants | best 78/80 (V1), 69/80 (V2), 70/80 (X) | no |
| CLEARANCE-01/02 | 25–27/10 | lift the foot while walking | archived 12/12 trials of 30 s at 1.50 m/s; fresh replay 9/12, gap **not explained** | no |
| SPEED-01, WALK-01 | 19/10 | speed and walking on the CAD-v2 plant | to be summarised | no |
| GAIT-01 to 11 | 14–19/10 | walking on the new CAD plant; bilateral shaping, contact drag | videos from 0.10 to 0.35 m/s | no |
| STOP-01 to 06 | 02–12/10 | stop and hold: PPO, imitation, rehearsal, stopping while moving | STOP-02 v3: 0/32 holds; STOP-03 (imitation): 21/32 | no |
| Before Léo-Paul (Nathann) | 2026 | sprint m1→m6, Fourier gait, `walk_mit`, `leg2d` | 3 m/s in simulation; historical wall at m3 | no |

## The three standing plants (STAND-03/04)

| File (`BalanceRL/model/`) | Foot | Rest reference | STAND-04, 80-trial replay |
| --- | --- | --- | --- |
| `stand_v1.xml` | continuous sole (original V1) | `quiet_v1.json` | 59/80; fails the fixed-push trial at 6.90 s |
| `stand_v2.xml` | two pads | `quiet_v2.json` | 52/80; fails at 6.80 s |
| `stand_xshape.xml` | two pads, **provisional** X masses, draft CoM | `quiet_xshape.json` | 72/80; holds the full 20 s |
| **`stand_xshape_measured.xml`** (2026-11-30, **current**) | same as `stand_xshape`, torso CoM from the plumb-line measurement, stance recomputed | none yet (to build for QUIET presets) | not trained yet; target of STAND-06 |

**Current standing plant: `BalanceRL/model/stand_xshape_measured.xml`** (2026-11-30): the X-shape plant rebuilt with the torso CoM measured by plumb line (whole robot −8.7 / +1.8 mm vs the draft) and its stand pose / `nominal_cmd` recomputed. `stand_xshape.xml` (draft CoM) is kept unchanged because every STAND/QUIET record and checkpoint up to STAND-05 was trained on it. New training (STAND-06) and twin checks use the measured plant; no preset or checkpoint uses it yet. Build and validation: `docs/sim2real/DASH01_journal_2026-11-30.md` §5.14. Training changes: `docs/sim2real/DASH01_plan_config_entrainement_2026-11-30.md`.

The STAND-03/04 and QUIET-01v2 `best.msgpack` checkpoints are in `checkpoints/standing0{3,4}/{v1,v2,xshape}/` and `checkpoints/quiet01v2/{v1,v2,xshape}/` (parents for a warm start). A frozen copy of the three plants is in `archive/models/standing/`.

## Entries

Template, one per series:

```text
### <SERIES>
- Goal and hypothesis:
- Plant (.xml and its hash):
- Config (preset in config.py):
- Number of steps:
- Success criterion (set beforehand):
- Numerical result:
- What was learned:
- SCITAS path of the artifacts:
- Exported policy:
- Status:
```

### WALK-05
- Goal and hypothesis: a slow walk (0.25 to 0.625 m/s, evaluated at 0.5) that can be exported to the robot. The flat-feet recipe learned to walk from random weights on the CAD-v2 plant. The hypothesis is that it also does so at low speed on the X-shape plant once the speed income is raised.
- Plant: `RLframework/model/dash01_xshape_home_dec06.xml`, which is `BalanceRL/model/stand_xshape_measured_home_dec06.xml` plus the `cad_v2` flag.
- Config: preset `xshape_walk05`. From flat-feet: two-pad contact, symmetry, flat support, slip cost. From CLEARANCE-02: the swing-height band, moved from 10-25 mm to 15-35 mm. New: speed income 30 instead of 10, clock 1.2-2.8 Hz instead of up to 4 Hz, stance target 60 % instead of 42 %, cam and thigh kp at least 125, kd 1 to 3.5.
- Number of steps: 200M or 12 h per seed, seeds 0 and 1 (`RLframework/slurm/izar_xshape_walk05.sbatch`).
- Success criterion (set beforehand): at 0.5 m/s on the nominal plant, at least 11 of 12 trials survive with a speed error of at most 0.15 m/s, a mean swing height of at least 15 mm on both feet and no swing peak above 36 mm (`keeper_eligible` in `clearance_eval.py`).
- Numerical result: none yet.
- Status: preset, job and export checked on a Mac with a 2,048-step run; not trained.

### STAND-08

Use the 6 December measured Home pose after validating the twin's segment
angles and loaded joint deflection. Train with per-joint gain floors, wider
handover conditions, and a quiet-standing checkpoint before light pushes.
[Baseline replay and proposed changes](../experiments/stand08_20261207/STATUS.md)

The 50M-step follow-up uses 30-second training episodes and evaluates planted
completion, tolerant quiet hold, and strict quiet hold on matched starts.
[Planted-standing follow-up](../experiments/stand08_20261209_planted_hold/STATUS.md)

### STAND-07

Warm-start from the 44.2M STAND-06 checkpoint. Preserve the matched 30-second
no-push completion rate while learning to regain the measured pose after
random torso pushes. [First pilot](../experiments/stand07_20261202_v1/STATUS.md) ·
[Conservative pilot](../experiments/stand07_20261202_v2/STATUS.md) ·
[Handover randomization pilot](../experiments/stand07_20261202_v3/STATUS.md)

### STAND-06

Repeat QUIET-01v2-style tracking of a new target based on the standing pose
captured on DASH-01 on 30 November. The recorded joint angles on
`stand_xshape_measured.xml` require −2.92° of torso pitch to level the soles on
average, and leave the two soles pitched in opposite directions by 0.60° each.
The simulation training target uses a loaded stance within 0.175° per motor
of the measured positions. [Pose preflight and training record](../experiments/stand06_20261201_v1/STATUS.md)

### QUIET-PUSH-01
_to be filled in_

### QUIET-01 v1, v2
_to be filled in_

### STAND-05 pose-return
_to be filled in_

### STAND-04
_to be filled in_

### STAND-03
_to be filled in_

### CLEARANCE-01/02
_to be filled in_

### SPEED-01, WALK-01
_to be filled in_

### GAIT-01 to 11
_to be filled in_

### STOP-01 to 06
_to be filled in_
