# HISTORY — DASH-01 timeline

One line per milestone. The details, with the full git history from before the migration, are in two archive repos: [`nathmo/running_robot`](https://github.com/nathmo/running_robot) (Nathann's era, up to 2026-09-30) and [`leorizkallah/DASH-01`](https://github.com/leorizkallah/DASH-01) (October–November 2026: Léo-Paul's RL branches). Tim's `homing-v7` and `policy-worker` branches were never pushed: their final state is the first two commits of this repo (`controller/` at `cfd33c9`, then at `b25d404`), and the commits along the way are described in `docs/sim2real/`.

| When | Milestone | Where to read more |
| --- | --- | --- |
| before 2026 | **Theses of Nathann Morand and Max Aebi**: V1 robot, RL sprint m1→m6, Fourier gait, `walk_mit`, `leg2d`; 3 m/s in simulation, with a historical wall at m3 | theses not published; `training/`, `walk_mit/`, `leg2d/`, `walk_v2/`, `rl/` stacks in [`nathmo/running_robot`](https://github.com/nathmo/running_robot) (removed from the tree on 2026-09-17, `0031885`) |
| 2026-09-17 | Nathann creates `RLframework/` (`7180ee5`) | `RLframework/` |
| 2026-09-24 | Nathann creates `BalanceRL/` (`356c10f`) | `BalanceRL/` |
| 2026-10-12 to 11-04 | **Tim's V2 rebuild**: hip, foot, homing v7 then v8, locked ankle (Fusion v34 on 10-12, homing v7 on 10-27, xshape v8 on 11-04, [`dash-cad/CHANGELOG.md`](https://github.com/Dash-organisation/dash-cad/blob/main/CHANGELOG.md)) | `dash-01CAD/homing/dash01_homing_v8/`, `controller/README.md` |
| 2026-10-02 to 10-12 | Léo-Paul, **STOP-01 to 06** series (stopping and holding: PPO, imitation, rehearsal) | `docs/rl/EXPERIMENTS.md`, `dash-reports/docs/experiments/` |
| 2026-10-14 to 10-19 | **GAIT-01 to 11**, **SPEED-01**, **WALK-01** (walking on the CAD-v2 plant) | same |
| 2026-10-25 to 10-27 | **CLEARANCE-01/02** (lifting the foot while walking) | same |
| 2026-11-09 to 11-11 | **STAND-03**, **STAND-04** (three standing plants), then **STAND-05** pose-return (implemented, not trained). The `standing04_xshape_best` policy comes out of this | `docs/rl/PROJECT_CONTEXT.md`, `BalanceRL/` |
| 2026-11-22 to 11-23 | Léo-Paul, **QUIET-01** v1 then v2 (return to and hold the quiet posture, 3 plants) and **QUIET-PUSH-01** (push-only evaluation), simulation only | `docs/rl/EXPERIMENTS.md`, `dash-reports/docs/experiments/quiet01_*`, `dash-reports/docs/report-archive/quiet*` |
| 2026-11-11 | The xshape robot stands without any controller. **First try of a policy on the robot**, `standing04_xshape_best`: the robot looks for its start pose for more than 1 s before the policy starts, not conclusive | [semester journal](https://github.com/Dash-organisation/dash-reports/blob/main/journal/2026-autumn_semester-journal.md), week S9 |
| 2026-11-17 | **Runs 1 to 4 on the robot** with `standing04_xshape_best`; the loop holds 60 then 76 Hz instead of 100 | `docs/sim2real/journal/2026-11-17_journal.md` |
| 2026-11-18 to 11-19 | **Plan B**: inference in a separate process (policy worker), `policy-worker` branch | `docs/sim2real/analysis/2026-11-18_analysis_plan-b-policy-process.md` |
| 2026-11-20 | **Plan C**: raw CAN socket, IMU back at 200 Hz (`cfd33c9`); runs 5 to 9. Run 9: 100 Hz from the terminal, but the policy lets the robot tip forward | `docs/sim2real/journal/2026-11-20_journal.md` |
| 2026-11-22 to 11-23 | **Migration to `dash-sim2real`**: fresh history; the old history stays in [`nathmo/running_robot`](https://github.com/nathmo/running_robot) and [`leorizkallah/DASH-01`](https://github.com/leorizkallah/DASH-01) | `docs/sim2real/DASH-sim2real_plan_migration.md` in the tag `pre-cleanup-2026-12-18` |
| 2026-11-30 | The robot stands with fixed gains, feet flat and harness unloaded. Its centre of mass is measured, and the gains sent to the drives are converted to the right unit | `docs/sim2real/journal/2026-11-30_journal.md` |
| 2026-12-06 | **STAND-06** on the robot: the policy starts in five runs and the robot falls in all five | `docs/sim2real/journal/2026-12-06_journal.md` |
| 2026-12-09 | **STAND-08: first time the robot stands with a learned policy**, 20 s without being touched (run S8). The criterion is met in three of eight launches | `docs/sim2real/journal/2026-12-09_journal.md` |
| 2026-12-16 | STAND-08 stays up for 20 s in three runs where the robot is disturbed, two of them with higher minimum gains on the cams | `docs/sim2real/journal/2026-12-16_journal.md` |
| 2026-12-18 | `report/`, `docs/experiments/` and `docs/report-archive/` moved to [`dash-reports`](https://github.com/Dash-organisation/dash-reports), now their only home. `archive/` (frozen copies) removed; it is in the tag `pre-cleanup-2026-12-18` | `dash-reports/README.md` |
| 2026-12-18 | `docs/sim2real/` reorganised in `journal/`, `analysis/` and `logs/`, with dates first in the names; finished plans removed (they are in tags) | `docs/sim2real/README.md`, "Old file names" |

The documents under `docs/sim2real/` are in French; [`docs/sim2real/README.md`](docs/sim2real/README.md) lists them in English.
