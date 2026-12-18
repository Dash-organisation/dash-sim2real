# DASH-01 Semester Report Outline

Follow the six Overleaf chapters and annex. The thread is how the team established standing on DASH-01 and what still limits transfer of a learned stand to the robot. Use locomotion and stopping in the body to explain decisions and methods. Place their run configurations, curves and detailed results in the annex. [Report guide](README.md)

## Front matter

- **Abstract** · Connect the standing objective to the two coupled branches, mechanics and control. Report the fixed-impedance hardware stand, terminal 100 Hz run and 94/96 simulated planted holds. Close with the unresolved learned-policy transfer. [Robot evidence](../docs/sim2real/README.md) · [STAND-08 record](../docs/experiments/stand08_20261209_planted_hold/STATUS.md)
- **Contributions** · Agree the attribution with Tim. Cover inherited mechanics and control, Tim's robot and twin work, Léo-Paul's training and export work, and the shared tests and interpretation. [Project history](../HISTORY.md)

## 1 Context

- **DASH-01 and the original ambition** · Present the fast biped. Explain why repeatable standing matters for starting, stopping and testing. [Inherited robot photo](figures/semester-2026/platform/inherited-robot.jpg)
- **What Max and Nathann left behind** · Credit the original mechanics, simulated plant, Fourier gait, running policy and deployment stack. [Locomotion architecture](figures/semester-2026/method/control-architecture.pdf) · [Project history](../HISTORY.md)
- **The problems to solve** · Introduce foot support, linkage workspace, plant fidelity, repeatable tests and real-policy transfer. These become measurable objectives in Chapter 2. [Three support layouts](figures/semester-2026/platform/standing-plants.pdf)

## 2 Objectives

- **Objectives and success criteria** · Use six rows for standing, a faithful twin, safe tests, simulation policies, 100 Hz execution and learned standing on the robot. Give each a criterion, such as unloaded harness, a measured-versus-model pose comparison, a guard event, matched holds, measured tick timing, or unaided duration and end condition. Reuse the rows in Results and Conclusions.
- **Mechanics and control coupling** · Mechanics supplies geometry, workspace and a feasible pose. Control returns target and gain demands and measured robot behaviour. The template's diagram can show this exchange. [Support layouts](figures/semester-2026/platform/standing-plants.pdf) · [Sim-to-real records](../docs/sim2real/README.md)

## 3 Methodology

- **Strategy per objective** · Explain the progression from static support to actuated holding, simulation and instrumented robot tests. Label provisional studies by the conditions tested. [STAND-06 preflight](../docs/experiments/stand06_20261201_v1/STATUS.md)
- **Managing the coupling** · Trace the plant to training, the policy bundle to deployment, and robot logs back to simulation. Use the STAND-06 hardware reconstruction as the example. [Reconstruction method](../docs/experiments/stand08_20261207/STATUS.md#stand-06-replay-on-7-december)
- **Resolution steps** · Use the timeline to show the move from locomotion to standing. The direct CAD-v2 swap tested transfer sensitivity, STOP showed the need to define a quiet hold, and CLEARANCE exposed an evaluation-versus-replay gap. Give each one sentence and refer to the annex. [Development timeline](figures/semester-2026/method/development-timeline.pdf) · [October run records](../docs/rl/PROJECT_CONTEXT.md#what-has-been-tried)
- **Common principles** · Explain matched starts, metrics fixed before checkpoint selection, and full traceability. Rescoring the parent at step zero shows how a score can change before the weights do. [Follow-up design](../docs/experiments/stand08_20261209_planted_hold/STATUS.md)
- **Limits of the method** · State which findings rely on a single training seed, the provisional rigid Home plant and reconstructed release conditions.

## 4 Developments

- **Mechanics** · Explain Tim's V2-to-X-shape changes that affect support, linkage workspace and the standing reference. [Standing plant comparison](figures/semester-2026/platform/standing-plants.pdf) · [V2 mass audit](figures/semester-2026/platform/v2-mass-audit.pdf)
- **Model and digital twin** · Cover CAD-to-MJCF, loop closure, measured centre of mass and preload. Define P4 as the Home command and P5 as the measured pose. Explain the projection used to prepare a feasible P5 reference for STAND-08. [CAD import](../docs/report-archive/cad-v2-import.md) · [Home model and reset bank](../docs/experiments/stand08_20261207/STATUS.md)
- **Learning** · Describe observations, the PPO reset curriculum and the 100 Hz position, stiffness and damping outputs. Trace STAND-03/04, STAND-05 pose return, QUIET-01v2, the measured forward stance in STAND-06, STAND-07 recovery and STAND-08 Home. Explain the 20 N·m/rad hip-roll floors and 125 N·m/rad cam and thigh floors, then the 30-second planted follow-up. [BalanceRL](../BalanceRL/README.md) · [Experiment catalogue](../docs/rl/EXPERIMENTS.md)
- **Deployment** · Explain the checkpoint-to-NPZ path, joint map, calibration, handover, timing and telemetry. Describe export parity and the mock test. [Controller workflow](../controller/README.md#deploying-to-the-robots-pi) · [Offline checks](../docs/experiments/stand08_20261209_planted_hold/STATUS.md#results-and-hardware-test-candidate)
- **Diagnosis** · Connect the stance discrepancy, bench impedance observations and logged low left-thigh stiffness to the hypotheses examined. [Bench spectra](figures/semester-2026/hardware/mit-bench-spectra.png) · [STAND-06 replay](../docs/experiments/stand08_20261207/STATUS.md#stand-06-replay-on-7-december)

## 5 Results

| Objective | Result to report | Evidence |
| --- | --- | --- |
| Standing | 30 November fixed-impedance stand with flat feet and unloaded harness. Treat the 6 December Home capture as a pose measurement. | [Hardware record](../docs/sim2real/DASH01_bilan_2026-11-30.md) |
| Faithful twin | The measured torso read 0° at the forward stance. At the same joint angles, the model needed about −2.9° to level the mean sole angle. Define that comparison before introducing P5. | [Pose preflight](../docs/experiments/stand06_20261201_v1/STATUS.md) |
| Safe robot | Report protections and documented guard events with their observed end conditions. | [Hardware logs](../docs/sim2real/README.md) |
| Policies in simulation | Give one compact progression table for earlier standing experiments. For STAND-08, the original selected checkpoint completed 77/96. Under the revised scoring the same parent reached 94/96 before training. Use the matched follow-up results below. | [STAND-04 curves](figures/semester-2026/standing/stand04-convergence.pdf) · [Original STAND-08 retention](figures/semester-2026/standing/stand08-retention.png) · [50M follow-up](figures/semester-2026/standing/stand08-planted-training.png) |
| Execution at 100 Hz | Terminal Run 9 reached 100.0 Hz with an 8.9 ms 90th-percentile tick. Report offline STAND-08 parity and mock timing with their own test conditions. | [Run 9 timing](../docs/sim2real/DASH01_journal_2026-11-20.md) · [Export checks](../docs/experiments/stand08_20261209_planted_hold/STATUS.md#results-and-hardware-test-candidate) |
| Learned standing on the robot | Five STAND-06 trials failed on 6 December. Each reached 20 N·m/rad on the left thigh. The reconstructions survived 10 seconds under their replay assumptions. STAND-08 remains a candidate pending the active workspace check. | [Five hardware traces](figures/semester-2026/hardware/stand06-hardware-runs.pdf) · [R3 fall frames](figures/semester-2026/hardware/stand06-r3-frames.jpg) |

The follow-up scores 30-second planted completion, tolerant quiet holds and strict quiet holds. The checkpoint rule prioritised planted completion and broke ties using tolerant holds.

| Checkpoint | Planted | Tolerant | Strict |
| --- | ---: | ---: | ---: |
| Parent at step zero | 94/96 | 57/96 | 48/96 |
| Saved best at 22.12M | 94/96 | 70/96 | 59/96 |
| Peak tolerant count at 29.49M | 91/96 | 79/96 | 62/96 |
| Final at 50.01M | 88/96 | 67/96 | 51/96 |

[All 15 matched evaluations](tables/semester-stand08-followup-20261209.csv)

## 6 Discussion and conclusion

- **Why the policy still falls** · The STAND-06 replay reproduced the low gain alongside 10 seconds of simulated survival. Treat load sharing, release state, IMU alignment and timing as open explanations. [Reconstruction assumptions](../docs/experiments/stand08_20261207/STATUS.md#stand-06-replay-on-7-december)
- **What the coupling taught** · Show how measured geometry changed the reference and how policy logs supplied a load-bearing condition for the twin to reproduce.
- **What the method changed** · Explain why 36.86M was selected in the original run and 22.12M in the follow-up. Use the step-zero parent result to show the effect of evaluation design. [Original training](figures/semester-2026/standing/stand08-training.png) · [Follow-up curves](figures/semester-2026/standing/stand08-planted-training.png)
- **Validity** · State the single-seed and matched-bank limits. All eight final misses ended on a foot guard within 2.01 s. Replays crossed the 50 mm sole-drift limit, with no archived physical falls in those trials. [Trial 81 guard traces](figures/semester-2026/standing/stand08-planted-trial81.png)
- **Conclusions** · Close against the six criteria. Cover the measured fixed-impedance stand and terminal timing, the simulation improvement and offline export, and the open robot transfer.
- **Recommendations** · Prioritise loaded and suspended Home measurements, the active Pi workspace and joint map, and IMU and handover checks. A 50 Hz study can use the same starts as the 100 Hz evaluation. [Validation plan](../docs/experiments/stand08_20261207/STATUS.md#acceptance-before-export)

## Annex

- **Discarded options and dead-end tests** · Keep the foot and transmission alternatives and the timing experiments, including Plan B and the 120 Hz IMU trial. [Plan B notes](../docs/sim2real/old_journal_plan/DASH01_plan_B_RAPPORT.md) · [CAN and IMU journal](../docs/sim2real/DASH01_journal_2026-11-20.md)
- **RL outside standing** · Give the full STOP, GAIT/SPEED/WALK, direct CAD transfer, flat-feet and CLEARANCE series. Distinguish commanded and measured speed. [STOP curves](figures/semester-2026/locomotion/stop03-outcomes.pdf) · [CAD transfer](figures/semester-2026/locomotion/cad-policy-transfer.png) · [Walking curves](figures/semester-2026/locomotion/walking-learning.pdf) · [Clearance](figures/semester-2026/locomotion/clearance-comparison.png)
- **Test sheets and logbook** · Include standing bank definitions, earlier return and push tests, full matched scores, failure IDs and hardware stop reasons. [QUIET-01v2](figures/semester-2026/standing/quiet01v2-convergence.pdf) · [Push screen](figures/semester-2026/standing/push-screen.pdf) · [Outcomes by starting group](figures/semester-2026/standing/stand08-planted-starts.png) · [Failure map](figures/semester-2026/standing/stand08-planted-failures.png)
- **Procedures, tools, BOM, AI and symbols** · Record the CAD conversion, export checks and reference restoration. Include the agreed tool and AI-use disclosure, relevant mass assumptions and the symbols used in the text. [Set ref capture](figures/semester-2026/hardware/set-ref-interface.png) · [Mass audit](figures/semester-2026/platform/v2-mass-audit.pdf)
