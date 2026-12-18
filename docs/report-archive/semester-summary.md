# DASH-01 Project Summary

**Evidence through 9 December 2026.** The project began with a six-actuator biped and a simulation locomotion stack. This semester covered the V2 mechanical and model changes, locomotion training, standing on three simulated plants, and transfer to the robot. A fixed-impedance stand and a terminal loop at 100 Hz were demonstrated on the robot. The latest learned policy completed 94 of 96 planted holds in simulation and passed offline deployment checks. The December robot runs and the workspace check still identify gaps in transfer. [Project timeline](../../HISTORY.md) · [Experiment catalogue](../rl/EXPERIMENTS.md) · [Figure library](figures/semester-2026/README.md)

## Inherited platform and model changes

Nathann's work supplied the original free-base plant, locomotion policies and the Fourier gait controller. Tim's V2 rebuild changed the hip, foot and homing geometry. The new CAD mass properties and inertias were imported, and a 1 kg torso allowance was included for cables and accessories. The locomotion homing plant has articulated feet, toe and heel contact pads, and four linkage constraints. The standing experiments later used V1, V2 and X-shape plants to compare the effect of the available support and reset poses. [Project context](../rl/PROJECT_CONTEXT.md#objective-and-physical-model) · [Inherited robot](../../report/figures/semester-2026/platform/inherited-robot.jpg) · [Mass audit](../../report/figures/semester-2026/platform/v2-mass-audit.pdf) · [Standing plants](../../report/figures/semester-2026/platform/standing-plants.pdf)

`RLframework` uses a gait generator and learned joint corrections for locomotion. `BalanceRL` uses PPO with MuJoCo MJX. The standing actor outputs the six joint targets and their position and damping gains each 10 ms tick. The plant includes command delay and sensor noise. The exported NumPy controller is checked against the policy on the same simulated sensor inputs. [Locomotion control architecture](../../report/figures/semester-2026/method/control-architecture.pdf) · [BalanceRL stack](../../BalanceRL/README.md)

## Stopping and walking in simulation

| Work | Result | Interpretation |
| --- | --- | --- |
| STOP-01 to STOP-06 | STOP-02 v3 had 0/32 quiet holds. STOP-03 imitation raised the five-second hold result to 21/32. | Quiet holding improved. Reliable braking from locomotion remained open. |
| GAIT-01 to GAIT-11 and SPEED-01 | The CAD-v2 campaigns improved survival and some gait measures. SPEED-01 reached 0.950 m/s at its best eligible checkpoint. | Dragging, microsteps and low clearance persisted. The final SPEED-01 policy reached a higher speed and violated the joint-limit qualification. |
| Original policy transfer | The original actor completed its 20-second replays on its original plant and fell after about 0.7 s after a direct CAD-v2 swap. | Adjusting command bounds and reset offsets removed out-of-range requests in the short replays. The falls persisted. |
| WALK-01 and flat-feet symmetry | A fresh CAD-v2 WALK-01 checkpoint completed 28/28 nominal 30-second trials. Its mean speed error was 0.181 m/s. | The fresh run recovered sustained locomotion. Leg-motion asymmetry and episode-level clearance failures remained. |
| CLEARANCE-01/02 | At a nominal 1.50 m/s command, CLEARANCE-01 logged 12/12 completions in the archived evaluation and 9/12 in a fresh replay. | The gap between the two evaluations remains unresolved. |

[STOP-03 run record](data/notes/stop03-experiment-report.md) · [October experiments](../rl/PROJECT_CONTEXT.md#what-has-been-tried) · [Direct transfer analysis](policy-transfer01.md) · [Locomotion figures](figures/semester-2026/README.md#locomotion)

## From survival to quiet standing

STAND-03 tested standing across the three plants. STAND-04 added push recovery and produced the X-shape policy used in November robot runs. STAND-05 implemented pose return and completed its tests. Its training was left open. QUIET-01v2 then trained and evaluated the return to a reference pose on three plants, with separate retention tests. On the 96-start return bank, the selected policies scored 71 on V1, 85 on V2 and 89 on X-shape. The hardest starting poses remained less reliable. [Standing experiment catalogue](../rl/EXPERIMENTS.md) · [QUIET-01v2 results](quiet01-v2-results.md)

The push-only screen applied 100 ms torso pulses to the quiet-policy checkpoints. X-shape survived both 60 N lateral repeats, with foot slip visible in the traces, and missed the quiet-pose return. The two repeats per condition make this an exploratory result. [Push evaluation and plots](quiet-push01-results.md)

## Robot deployment and twin checks

The first STAND-04 robot runs held roughly 60 Hz and 76 Hz before the rate guard intervened. Raw CAN reduced overhead, and IMU sampling was restored to 200 Hz. Terminal Run 9 reached 100.0 Hz on 20 November with a 90th-percentile tick of 8.9 ms. The robot tipped forward and the run stopped after 0.88 s. That run demonstrated the loop rate under those conditions. [Hardware journal](../sim2real/DASH01_journal_2026-11-20.md) · [Controller deployment workflow](../../controller/README.md#deploying-to-the-robots-pi)

Bench work in late November found a sustained drive oscillation under MIT force control. The trials distinguished the impedance gains sent by the policy from the drive's internal current-loop gains. The latter changed the measured oscillation response. These observations made effective stiffness and drive stability part of the robot-side checks. [Bench records](../sim2real/README.md) · [Drive bench spectra](../../report/figures/semester-2026/hardware/mit-bench-spectra.png)

On 30 November, the X-shape robot held a flat-footed posture under fixed impedance with the harness unloaded. The measured centre of mass was incorporated into the standing plant. At the captured forward stance, the robot's inclinometer read 0° while the plant required about −2.9° torso pitch to level the mean sole angle. That check established a geometric or alignment discrepancy to measure before treating the rigid plant as a reproduction of the loaded robot. [30 November record](../sim2real/DASH01_journal_2026-11-30.md) · [STAND-06 preflight](../experiments/stand06_20261201_v1/STATUS.md)

STAND-06 trained on a projected forward stance. Its saved best at 44.2M steps scored 86/96 on the 12-second task and 70/96 on 30-second strict retention. On 6 December, five hardware attempts ended in backward or forward-left failures. The commanded left-thigh stiffness reached the 20 N·m/rad floor in all five. Replays from the first logged policy tick reproduced the low stiffness and completed 10 seconds of simulated survival. The reconstruction used zero initial linear and joint velocities. Load sharing and harness support at release were unmeasured. [STAND-06 record](../experiments/stand06_20261201_v1/STATUS.md) · [Hardware traces](../../report/figures/semester-2026/hardware/stand06-hardware-runs.pdf) · [Reconstruction details](../experiments/stand08_20261207/STATUS.md#stand-06-replay-on-7-december)

STAND-07 explored training after pushes from the STAND-06 parent, including randomised handovers in v3. On the matched v3 push bank, recovery plus completion fell from 47/96 for the parent to 2/96 for the final checkpoint. Both recorded one physical fall. The final policy had 93 task exits while upright, and the checkpoint keeper retained the parent. [STAND-07 v3 results](../experiments/stand07_20261202_v3/STATUS.md#result)

## STAND-08 provisional Home and planted standing

P4 is the command sent at the 6 December Home capture. P5 is the measured posture under that command. STAND-08 projected P5 onto the rigid plant and used the resulting reference for fresh no-push training. The hip-roll stiffness floor remained 20 N·m/rad. The floor for each cam and thigh rose to 125 N·m/rad. Training included gain variation, tick jitter and held commands. The stander reads joint and IMU observations and emits joint targets and gains at each tick. Small corrections around Home are part of that position-control policy. [STAND-08 setup](../experiments/stand08_20261207/STATUS.md) · [Balance controller](../../controller/deploy/controller_balance.py)

The original job `3278706` completed about 100M steps. Its checkpoint keeper used a 12-second pose score and selected the checkpoint at 36.86M steps. The saved best and final both completed 77/96 on the original 30-second test, with 48 and 47 strict holds respectively. The final checkpoint had no recorded physical falls in that evaluation. Seventeen of its 19 early exits coincided with the initial quiet-hold deadline. The later evaluation therefore treated the deadline as diagnostic and kept the foot and fall guards active. [Original training curves](../../report/figures/semester-2026/standing/stand08-training.png) · [Original retention by start](../../report/figures/semester-2026/standing/stand08-retention.png) · [Trial 0 quiet-hold trace](../../report/figures/semester-2026/standing/stand08-trial00.png)

The 50M-step follow-up `3284663` used 30-second episodes and scored the same 96 held-out starts throughout. Planted completion requires reaching 30 seconds with the fall and foot guards clear. Tolerant quiet hold allows time outside the quiet band during up to 5% of the final five seconds, with each gap at most 0.20 s. Strict quiet hold requires the uninterrupted final hold. The parent was scored under those rules before any update. [Run protocol and results](../experiments/stand08_20261209_planted_hold/STATUS.md) · [All 15 evaluations](../../report/tables/semester-stand08-followup-20261209.csv)

| Checkpoint | Planted completion | Tolerant hold | Strict hold |
| --- | ---: | ---: | ---: |
| Parent at 0 additional steps | 94/96 | 57/96 | 48/96 |
| Saved best at 22.12M | 94/96 | 70/96 | 59/96 |
| Most tolerant holds at 29.49M | 91/96 | 79/96 | 62/96 |
| Final at 50.01M | 88/96 | 67/96 | 51/96 |

The checkpoint rule prioritised planted completion and used tolerant holds to break ties. At 22.12M the policy matched the parent's completion count and improved quiet holds. The 29.49M peak in tolerant holds came with fewer planted completions. These differences were measured on a single training seed and one matched bank. [Follow-up curves](../../report/figures/semester-2026/standing/stand08-planted-training.png) · [Outcomes by reset group](../../report/figures/semester-2026/standing/stand08-planted-starts.png)

### The eight final planted misses

All eight ended on a foot guard within 2.01 s in the original log. No fall was recorded. Each replay crossed 50 mm of horizontal sole drift from the reset position, and none reached the lift-duration limit. Three replay exits differed from their logged counterpart by one 10 ms control tick. Trial 81 illustrates how a guard can end a trial during early recovery, well before the final quiet-hold window. [Failures across training](../../report/figures/semester-2026/standing/stand08-planted-failures.png) · [Trial 81 guard traces](../../report/figures/semester-2026/standing/stand08-planted-trial81.png)

| Trial | Archived exit | Sole crossing the drift limit in replay |
| ---: | ---: | --- |
| 2 | 0.18 s | Left |
| 6 | 0.24 s | Left |
| 54 | 0.64 s | Right |
| 64 | 0.24 s | Right |
| 75 | 0.21 s | Right |
| 77 | 0.75 s | Right |
| 81 | 2.01 s | Both |
| 84 | 0.04 s | Right |

Trials 54 and 84 missed at every logged checkpoint. The eight side-by-side replay videos and raw artefacts are recorded in the local review at `results/stand08_planted_job_3284663/index.html`. [Run and candidate record](../experiments/stand08_20261209_planted_hold/STATUS.md)

## Deployment candidate and remaining hardware checks

The v3 NPZ exports the saved best at 22,118,400 additional steps. The runtime now accepts either shared or per-joint gain limits and applies the six trained stiffness floors. The bundle passed 600 ticks of simulation-to-runtime parity and a five-second mock run with zero late ticks and no clamping. These checks cover the exported control law and offline execution. [Deployment bundle](../../controller/deploy/bundles/stand08_planted_hold_s2_best_3284663.npz) · [Verification record](../experiments/stand08_20261209_planted_hold/STATUS.md#results-and-hardware-test-candidate)

The exported Home pose was 8.9° outside the more permissive checked-in workspace profile with the checked-in joint map. The hardware gate calls for at least 1° of Home-pose clearance using the Pi's active profile and joint map. The outstanding twin comparison uses loaded and suspended segment measurements at Home and matching encoder angles. Timing and support at the handover, along with the IMU alignment, remain conditions to measure during hardware validation. [Validation plan](../experiments/stand08_20261207/STATUS.md#acceptance-before-export)
