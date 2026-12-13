# DASH-01 Report Guide

The [chapter outline](semester-report-outline.md) maps the standing work to the Overleaf template. This guide covers the semester from September through the evidence compiled on 9 December 2026. The running, walking and stopping experiments explain the methodology in the body and supply the detailed results for the annex.

## Where to find things

| Location | Use |
| --- | --- |
| [`figures/semester-2026/`](figures/semester-2026/) | Ready-to-use figures grouped by platform, methods, locomotion, standing and hardware. The [figure index](../docs/report-archive/figures/semester-2026/README.md) gives captions and sources. The [checksums](figures/semester-2026/SHA256SUMS.txt) identify the versions. |
| [`tables/`](tables/) | Compact tables for the report, including the [15 matched STAND-08 evaluations](tables/semester-stand08-followup-20261209.csv). |
| [`data/`](data/), [`scripts/`](scripts/) and [`manifest.json`](manifest.json) | Supporting measurements, figure builders and provenance. The [experiment records](../docs/experiments/README.md) give the run identifiers and source configurations. |
| [Simulation galleries](index.html) | Historical replays for reference. The local STAND-08 guard clips are under `results/stand08_planted_job_3284663/` when the replay outputs are available. |
| [Report archive](../docs/report-archive/) | Detailed experiment notes, the [full semester summary](../docs/report-archive/semester-summary.md), the [work log](../docs/report-archive/work-log.md) and the [previous report index](../docs/report-archive/workspace-history.md). |

## Semester in brief

| Period | Work and evidence |
| --- | --- |
| September | Baseline platform, Fourier gait and running policy. `RLframework` and `BalanceRL` were created, and early standing and push-recovery campaigns established the training stack. [History](../HISTORY.md) · [September BalanceRL campaigns](../BalanceRL/README.md) |
| Early October | STOP-01–06 tested braking, quiet holding, imitation and walking retention. STOP-03 reached 21/32 five-second holds in its near-standing evaluation. Braking from motion remained open. [STOP evidence](../docs/report-archive/data/notes/stop03-experiment-report.md) |
| Mid to late October | CAD-v2 import and GAIT/SPEED/WALK explored the new plant. The inherited policy fell after a direct plant swap. Fresh WALK-01 sustained nominal walking, while asymmetry and clearance remained issues. CLEARANCE-01 exposed an archived-versus-replay discrepancy. [Locomotion run history](../docs/rl/PROJECT_CONTEXT.md#what-has-been-tried) · [Transfer study](../docs/report-archive/policy-transfer01.md) |
| November standing | STAND-03/04 compared three plants and produced the deployed X-shape stander. STAND-05 implemented pose return. QUIET-01v2 evaluated quiet return, and the push screen measured survival and return under short pulses. [Experiment catalogue](../docs/rl/EXPERIMENTS.md) · [QUIET-01v2](../docs/report-archive/quiet01-v2-results.md) |
| November robot and twin | STAND-04 terminal Run 9 reached 100 Hz. Drive bench work and improved measurement informed the twin and calibration. On 30 November the robot stood with flat feet and an unloaded harness under fixed impedance. [Robot records](../docs/sim2real/README.md) |
| December | STAND-06 hardware trials failed, and the reconstructed simulation starts survived. STAND-07 explored pushes and handover variation. STAND-08 trained at a provisional Home reference and refined the evaluation. The selected follow-up completed 94/96 planted holds in simulation and passed offline export checks. [STAND-06 replay and STAND-08 setup](../docs/experiments/stand08_20261207/STATUS.md) · [50M follow-up and deployment status](../docs/experiments/stand08_20261209_planted_hold/STATUS.md) |

When drafting, use the individual run records for exact rates, policies and metrics. Keep fixed-impedance hardware holds, learned-policy trials, simulation, and offline rehearsal identifiable by their conditions. The deployment record gives the outstanding checks for the STAND-08 candidate.
