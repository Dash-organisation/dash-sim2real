# DASH-01 semester figure library

Figures for the [DASH-01 project summary](../../semester-summary.md), with evidence through 9 December 2026. Vector plots use PDF. Photographs, interface captures and plots from the replay review retain their image formats. [SHA-256 manifest](../../../../report/figures/semester-2026/SHA256SUMS.txt)

## Platform and methods

| Figure | Content | Report use | Source |
| --- | --- | --- | --- |
| [platform/inherited-robot.jpg](../../../../report/figures/semester-2026/platform/inherited-robot.jpg) | Photograph of inherited DASH-01 | Context | Report template Figures/dash01-realife.jpg |
| [platform/standing-plants.pdf](../../../../report/figures/semester-2026/platform/standing-plants.pdf) | Contact layout of V1, V2 and X-shape plants | Mechanics and model | report/figures/standing03_contact_layout.pdf |
| [platform/v2-mass-audit.pdf](../../../../report/figures/semester-2026/platform/v2-mass-audit.pdf) | V2 mass-property audit | Model | report/figures/cad_v2_mass_audit.pdf |
| [method/control-architecture.pdf](../../../../report/figures/semester-2026/method/control-architecture.pdf) | Locomotion architecture with Fourier gait and joint residuals | Learning background | report/figures/control_architecture.pdf |
| [method/development-timeline.pdf](../../../../report/figures/semester-2026/method/development-timeline.pdf) | Dated experiment and hardware milestones, 2 October to 9 December | Methodology | report/scripts/build_semester_figures.py |

## Locomotion

| Figure | Content | Report use | Source |
| --- | --- | --- | --- |
| [locomotion/stop03-outcomes.pdf](../../../../report/figures/semester-2026/locomotion/stop03-outcomes.pdf) | STOP-03 hold and survival outcomes | Locomotion appendix | report/figures/stop03_outcomes.pdf |
| [locomotion/cad-policy-transfer.png](../../../../report/figures/semester-2026/locomotion/cad-policy-transfer.png) | Direct policy transfer between original and V2 plants | Locomotion appendix | report/figures/policy_transfer01.png |
| [locomotion/walking-learning.pdf](../../../../report/figures/semester-2026/locomotion/walking-learning.pdf) | WALK-01, flat-feet and CLEARANCE-01 training curves | Locomotion appendix | report/figures/learning_curves_overview.pdf |
| [locomotion/clearance-comparison.png](../../../../report/figures/semester-2026/locomotion/clearance-comparison.png) | Clearance comparison under the nominal 1.50 m/s command | Locomotion appendix | report/figures/clearance01_comparison.png |

## Standing

| Figure | Content | Report use | Source |
| --- | --- | --- | --- |
| [standing/stand04-convergence.pdf](../../../../report/figures/semester-2026/standing/stand04-convergence.pdf) | STAND-04 training across three plants | Simulation results | report/figures/standing04_convergence_comparison.pdf |
| [standing/quiet01v2-convergence.pdf](../../../../report/figures/semester-2026/standing/quiet01v2-convergence.pdf) | QUIET-01v2 training and evaluation | Simulation results | report/figures/quiet01v2_convergence.pdf |
| [standing/push-screen.pdf](../../../../report/figures/semester-2026/standing/push-screen.pdf) | QUIET-PUSH-01 exploratory push screen | Simulation results | report/figures/quiet_push01_outcomes.pdf |
| [standing/stand08-training.png](../../../../report/figures/semester-2026/standing/stand08-training.png) | STAND-08 job 3278706 original evaluation and training logs | Simulation results | results/stand08_job_3278706/plots/training-and-retention.png |
| [standing/stand08-retention.png](../../../../report/figures/semester-2026/standing/stand08-retention.png) | STAND-08 original held-out verdicts per starting group | Simulation results | results/stand08_job_3278706/plots/retention-by-start.png |
| [standing/stand08-trial00.png](../../../../report/figures/semester-2026/standing/stand08-trial00.png) | Matched seed-1234 Trial 0 telemetry from GPU replay 3284636 | Discussion | results/stand08_job_3278706/plots/trial-00-telemetry.png |
| [standing/stand08-planted-training.png](../../../../report/figures/semester-2026/standing/stand08-planted-training.png) | Planted completion, tolerant and strict holds, and termination counts through 50M steps | Simulation results | results/stand08_planted_job_3284663/plots/training-and-holds.png |
| [standing/stand08-planted-starts.png](../../../../report/figures/semester-2026/standing/stand08-planted-starts.png) | Planted completion by group at four matched checkpoints | Supporting figure | results/stand08_planted_job_3284663/plots/completion-by-start.png |
| [standing/stand08-planted-failures.png](../../../../report/figures/semester-2026/standing/stand08-planted-failures.png) | Archived exit types and times for every start that missed across training | Evaluation appendix | results/stand08_planted_job_3284663/plots/failed-trials-across-training.png |
| [standing/stand08-planted-trial81.png](../../../../report/figures/semester-2026/standing/stand08-planted-trial81.png) | Matched Trial 81 foot drift and lift time at saved best and final | Discussion | results/stand08_planted_job_3284663/plots/trial-81-guards.png |

The original STAND-08 figures use the quiet-pose deadline as a termination rule. The planted follow-up treats it as diagnostic and retains the foot and fall guards. The failure map uses archived exits. The Trial 81 figure uses a replay that detected the final exit one 10 ms control tick later.

## Hardware and deployment

| Figure | Content | Report use | Source |
| --- | --- | --- | --- |
| [hardware/mit-bench-spectra.png](../../../../report/figures/semester-2026/hardware/mit-bench-spectra.png) | Bench spectra for different current-loop gain settings | Diagnosis | docs/sim2real/Logs/DASH01_banc_courant_2026-11-30/fig_spectres_gains.png |
| [hardware/stand06-r3-frames.jpg](../../../../report/figures/semester-2026/hardware/stand06-r3-frames.jpg) | Camera frames from the forward-left R3 fall | Hardware results | `a6b6e11` `docs/sim2real/Logs/DASH01_runs_2026-12-06/frames_R3_chute.jpg` |
| [hardware/set-ref-interface.png](../../../../report/figures/semester-2026/hardware/set-ref-interface.png) | Set ref interface after reference restoration | Deployment appendix | `a6b6e11` `docs/sim2real/Logs/DASH01_setref_2026-12-06/ui_apres_setref_verif_directions.png` |
| [hardware/stand06-hardware-runs.pdf](../../../../report/figures/semester-2026/hardware/stand06-hardware-runs.pdf) | Five recorded December standing attempts with pitch, left-thigh Kp and tracking error | Hardware results | `report/scripts/build_semester_figures.py` |

## Figure provenance

Run `python report/scripts/build_semester_figures.py` from the project repository to rebuild the timeline and December hardware plot. The hardware plot reads the recorded policy logs from commit `a6b6e11`. The original STAND-08 plots come from Izar job `3278706`, with Trial 0 replayed in job `3284636`. The follow-up plots come from Izar job `3284663`, with Trial 81 replayed in job `3285044`.
