# STAND-06 pose preflight

On 1 December 2026 the simulated torso pitched −2.92° when the average sole
pitch was level. The inclinometer on DASH-01 read 0° in the captured pose.
The soles differed by 1.20°, so pitching the torso alone cannot bring both
soles flat. The initial preflight paused training for review of the joint
zeros or model geometry. [Training plan, §6](../../sim2real/DASH01_plan_config_entrainement_2026-11-30.md)

| Model joint | Measured position (deg) |
| --- | ---: |
| `hip_roll_L` | 0.00 |
| `cam_L` | −5.70 |
| `thigh_L` | +8.40 |
| `hip_roll_R` | 0.00 |
| `cam_R` | +5.35 |
| `thigh_R` | −8.55 |

The joint angles and inclinometer reading come from the 30 November
hardware capture. [Robot journal, §5.16](../../sim2real/DASH01_journal_2026-11-30.md#516-la-pose-déquilibre-mesurée-et-le-modèle-nuit)

| Simulated pose | Left sole pitch, torso level | Right sole pitch, torso level | Torso pitch, mean sole pitch level |
| --- | ---: | ---: | ---: |
| Original `stand` keyframe | −0.0002° | −0.0010° | +0.0006° |
| Measured joint angles | +3.5200° | +2.3177° | −2.9189° |

The check used MuJoCo 3.13.0 and
[`stand_xshape_measured.xml`](../../../BalanceRL/model/stand_xshape_measured.xml)
(Git blob `7637aecb0c4e008a2ba994320373d4b7095ffeae`). Starting from the
`stand` keyframe with the torso level, the check fixed the actuated joints to
the measured angles and used `solve_leg` with `PASSIVE` for each leg. The
maximum closure residual was below 1e−12 m. The `on_floor` helper levels the
mean sole pitch and grounds the lowest contact pad. The local check omitted
the visual meshes in memory and retained the explicit inertias, contact boxes
and linkage constraints. [Kinematic helpers](../../../tools/twin/pelvis_lut.py)

The journal’s roughly −10° result comes from a fixed-gain simulation that lets
the joints settle. This check fixes them at the measured positions. The
reported −3.6° IMU reading is a separate sensor calibration offset. [Robot journal, §§5.15–5.16](../../sim2real/DASH01_journal_2026-11-30.md#515-premier-équilibre-trouvé-au-curseur-bassin-nuit)

## Simulation training target

Léo-Paul authorized proceeding in simulation after the preflight. The
measured angles were projected onto a stance with both feet supported before
recomputing the nominal spring preload. The resulting target shifts each
measured motor angle by at most 0.175°, with −2.895° torso pitch.
[Reference and equilibrium audit](../../../BalanceRL/model/quiet_xshape_measured_fwd.json)

The `quiet_xshape_measured_fwd` preset reuses the QUIET-01v2 no-push task and
five reset rungs. All generated starts stay within ±20 mm of the reference
pelvis position relative to the feet and ±2° of its pitch. Independent
retention evaluation lasts 30 seconds. A cold start avoids importing a policy
whose action offsets, damping and observation normalization were learned
relative to the old stance. Izar runs seed 2 for up to 100 million steps.
[Slurm script](../../../BalanceRL/slurm/izar_stand06.sbatch)

## Izar submission

Slurm accepted job `3272023` on 1 December 2026. It was pending on
priority at the first check. The frozen inputs and outputs live at
`/home/rizkalla/running_robot_experiments/stand06_20261201_v1/` and the
Slurm log is `stand06-quiet-3272023.out`. The transferred source archive has
SHA-256 `07bd6ba1ba3a62804dcbb3e50bf17591e1b5cb2e90c36bd9aaa8c6eda563183c`.
The checksum manifest passed on Izar. The three STAND-06 tests and the five
existing drive-gain conversion tests passed locally. A CPU smoke run completed
one PPO update through the same preset.

## Result

Slurm completed job `3272023` on 1 December at 17:52 Zurich time with exit
code 0. Training reached 100,012,032 steps in 6 h 13 min and ended at reset
curriculum level 2 of 4.

| Checkpoint | Steps | 12 s pose passes | 30 s completed | 30 s strict pose passes | Exact starts, completed / pose passes |
| --- | ---: | ---: | ---: | ---: | --- |
| `best` | 44,236,800 | 86/96 | 86/96 | 70/96 | 16/16 completed, 15/16 held |
| `final` | 100,012,032 | 73/96 | 72/96 | 13/96 | 13/16 completed, 2/16 held |

Completion requires reaching 30 seconds without a fall or task violation.
Strict pose retention additionally requires a timely initial hold and the
final five-second hold within the pose and stillness thresholds. In the best
checkpoint's trial 64, both feet moved at most 1.2 mm on the floor over the
final five seconds. The foot error relative to the target in the torso frame
was 20.4–29.9 mm over that window, above the 20 mm limit.
In a CPU replay of trial 9, the only strict miss from the exact target, both
feet carried load throughout the final five seconds. The torso-relative foot
error exceeded 20 mm for six ticks, peaked at 21.5 mm, and left a final
quiet streak of 4.94 seconds.

Both checkpoints are stored in `BalanceRL/runs/stand06_quiet_s2/` under the
Izar experiment directory.

### Full CAD replay

The 44.2M checkpoint was replayed in MJX using the measured X-shape standing
model with all 15 original v8 CAD meshes loaded. Each mesh hash matched the
frozen QUIET-01v2 source manifest. The full model uses explicit measured
inertial parameters, rigid linkages and four sole contact pads. The mesh
geometries are visual. Native MuJoCo acceleration, constraint forces and
contact counts agreed on six starting poses.

The full CAD replay completed all four 30-second trials (0, 32, 64 and 80)
without a fall or task violation. The same three trials passed the strict
pose test as in the simplified rendering. Peak torso translation difference
between the two replays was 10.0 mm across all frames. The replay used
seed 1234 and the original held-out start poses and noise keys.

## Deployment bundle

The 44,236,800-step checkpoint was exported as a
[v3 balance bundle](../../../controller/deploy/bundles/stand06_xshape_measured_fwd_best.npz).
The compressed bundle is 936,337 bytes with SHA-256
`4013d81228379ac93e0e1d7dd3c48cbc1568ed86c5bdcf3fe04b93f2f72eebc8`.
The 600-tick parity check passed. The largest action difference was
`2.15e-6`. The mock runner reached 531 ticks, and all 22 targeted balance
deployment and gain-conversion tests passed.

The bundle preserves the forward plant's preload command and settled joint
positions. The nominal leg gains convert to about 108.1 A/rad and
1.35 A·s/rad using the checked-in joint map. The leg damping ceiling
converts to 1.89 A·s/rad.

Both workspace profiles in this checkout fail the standing clearance guard
for the exported rest pose. Its minimum clearance is −8.56° in
`workspace_full_default.npz` and −12.00° in `workspace_web_august.npz`,
against the required +1.00°. Tim should confirm the active Pi workspace and
joint calibration with the robot in LIMP before the supported handover
trial. [Robot merge and validation checklist](../../../README.md#8-contributing)
