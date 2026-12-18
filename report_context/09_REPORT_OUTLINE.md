# Suggested final report outline

## Narrative and drafting scope

Use the inherited fast-running biped to motivate the current semester's standing work. The central question is how to obtain and measure a repeatable standing behaviour across mechanical setup, simulation, learned control and embedded execution. Follow the supplied EPFL/Overleaf six-chapter structure. Describe September and October locomotion and stopping in the body where they informed the method. Put full configurations, figures and qualifications for these tracks in the annex. Separate the inherited results, this semester's team contributions, and the work completed by each collaborator. Confirm authorship with Tim before the contributions page is finalised. [Project overview](00_PROJECT_OVERVIEW.md) · [Semester chronology](01_CHRONOLOGY.md) · [Template and evidence](08_REFERENCES_AND_EVIDENCE.md)

The strongest conclusion spans three separate results. The robot stood under fixed impedance with an unloaded harness in the recorded 30 November condition. Terminal STAND-04 reached 100.0 Hz briefly on 20 November and then stopped during a fall. The selected STAND-08 follow-up completed 94/96 simulated planted trials and exceeded the same parent on both quiet scores. December STAND-06 policy trials failed physically, and the endpoint of STAND-08 is a checkpoint and offline-verified export. The matched numbers support a simulation result under a specified bank and evaluator.

## Front matter

- **Abstract**. State the standing objective and the two-way mechanics/control workflow. Give the fixed-impedance hardware observation, 100.0 Hz terminal execution together with its short outcome, and the 94/96, 70/96 and 59/96 simulated result with its step-zero comparison. State the remaining transfer question in the closing sentence. Call the NPZ an offline-verified candidate. Use one sentence of background for the speed-oriented inherited platform.
- **Contributions**. Attribute the original mechanism and learned locomotion framework to the respective predecessor work. Describe Tim's mechanical, commissioning and hardware work and Léo-Paul's control, experiment, replay and export work at the level supported by the history. Identify joint decisions about stance, test gates and interpretation separately. Treat collected hardware results and performed simulations as separate contributions.
- **Acknowledgements, symbols and abbreviations**. Follow the local EPFL template and agreed disclosures. Introduce CoM, PPO, MJCF, MIT control, CAN, IMU and ERPM. Define signs, units, forces versus currents, and (K_p, K_d) before using them. If joints use normalized, model and encoder conventions in the same chapter, provide one notation table and a cross-reference.

## 1 Context

### 1.1 Original ambition and baseline

Present the DASH-01 platform and inherited Fourier gait, learning framework, nominal model and deployment effort. Explain the need for a repeatable stance for starting, stopping and conditioning tests. If presenting the 3.07 m/s, 32.5 s, 16/16 simulated 100 m result, cite Morand's thesis and its specific metric. Give the baseline photograph and original control architecture for orientation. The measured gains in the September morphology study belong in the annex with its assumptions and baseline. [Theory and inheritance](02_THEORETICAL_BACKGROUND.md) · [E01, E02 and E14](08_REFERENCES_AND_EVIDENCE.md)

### 1.2 Inherited limits and the problem studied

Identify the mismatch between old and revised mechanisms, changes in ground contact, joint/workspace constraints, uncertainty about static geometry and release conditions, and the difficulty of judging success from survival. Briefly mention the failed direct older-policy transfer as motivation for developing evaluable tasks. Use one photo and a labelled comparison of nominal V1, CAD V2 and X-shape simulation support. Keep contact proxy and hardware foot concepts identifiable.

## 2 Objectives

Define measurable criteria in the report before presenting scores. Describe the mechanics/control exchange from geometry, support, feasible angles and bench limits to action/gain demands, telemetry and evidence of discrepancies. Reuse the same objective labels when cross-referencing Results and Discussion.

| Objective | Operational question and evidence to pair with it |
| --- | --- |
| Standing feasibility | Are feet flat and the harness unloaded in a recorded stance under known fixed impedance? Tie this to the 30 November record. Record the slope/reference, pose and observed support, and give duration only when documented. |
| Twin fidelity | Can measured joint angles, sole and body attitudes, mass/CoM and loads be reconciled under comparable conditions? Report same-input geometry discrepancies before the P5 projection. Treat T1/T6 as unresolved. |
| Controlled testing | Are starts, active guards, limits and stop reasons recorded? Show the protection mechanisms and observed outcomes. Treat repeatable safe operation as its own validation target. |
| Simulation policy | Can matched starts complete 30 s planted and meet the two quietness definitions? Report numerators, denominators, the protocol and selection rule. |
| 100 Hz execution | What controller loop rate and tick distribution were physically observed? Include controller path, run duration and stop reason. Give the STAND-08 software mock timing separately. |
| Learned standing on robot | Does a learned policy maintain standing after release under documented conditions? Give trial durations, stops and unresolved physical transfer. Keep fixed impedance, offline replay and learned-policy operation identifiable. |

## 3 Methodology

### 3.1 Strategy and development phases

Use the timeline or a condensed diagram covering four phases. Start with baseline and morphology, then cover the gait and braking studies, standing and deployment, and the measured reference and follow-up simulation. Give the actual dates and milestone dependencies from the chronology. Briefly describe the rigid preflight, torque/impedance probes, supervised imitation where used, PPO training, checkpoint evaluations, software parity, instrumented hardware and paired replay. The experiment workflow links a source commit, frozen run configuration, start bank, checkpoint, evaluation outcomes, fresh replay, exported bundle and hardware log. [Chronology](01_CHRONOLOGY.md) · [Methods](03_METHODOLOGY.md)

### 3.2 Experiments that shaped the method

Give three examples in short paragraphs. The October transfer test held actor and commands steady and compared plants plus bounds/reset variants. STOP distinguished near-standing hold from braking out of a walking distribution and exposed the effect of angular quietness on success. CLEARANCE showed that acceptable aggregate progress can coexist with requirement failures and that archived and fresh replay conditions must be reported. Leave the actual run ladders and comparison tables for the annex. Explain use of matched starts and report both the selected checkpoint and the training endpoint.

### 3.3 Measurements and protocols

Describe body and sole angle references, encoder normalization, hardware timing source, mock scope and hardware selection. State that the 30 s original termination logic and the follow-up planted/strict/tolerant scoring answer different experimental questions. Give the five-second streak, loading and stillness conditions, early hold deadline, support and drift guards, hold retention and allowed interruptions in one table derived from the configuration. Define “step” as an environment transition. State the single optimisation seed and the reused 96-start bank for the follow-up. [Methodology](03_METHODOLOGY.md) · [Technical implementation](04_TECHNICAL_IMPLEMENTATION.md)

## 4 Developments

### 4.1 Mechanics and model

Describe inherited linkage and actuation and the V2/existing X-shape geometry relevant to standing. Include measured mass/CoM and distinguish static geometry audit, fitted rigid plant and measured, load-bearing hardware. Explain the implications of closed-chain constraints for joint limits and feasible pose projection. Use the three-plant visual and mass audit where they help. Include a compact provenance table for normalized encoders, model angle conversion, torso reference and measurement date. Define P4 commanded Home and P5 measured Home, then identify the projected P5 and +70 mm provisional Home model that trained STAND-08. [Technical implementation](04_TECHNICAL_IMPLEMENTATION.md) · [E04, E10–E12](08_REFERENCES_AND_EVIDENCE.md)

### 4.2 Learning and evaluation design

Introduce the earlier phase-modulated locomotion controller to explain the run-to-standing transition. Draw a separate standing data path from simulated or measured observations, through history and the actor, to position and impedance. State 438 inputs, 18 outputs, the training-time critic distinction, joint order, 100 Hz policy step and settings specific to STAND-08. Include target and gain equations, reset curriculum, model randomisation and asymmetric lower (K_p) settings. Explain why the per-joint floor requires matching runtime metadata. Trace STAND-03/04, STAND-05 pose return, QUIET-01, STAND-06 forward stance, STAND-07 and STAND-08. Give the exact objective and held-out evaluation for each claim. Detailed weights and variants can sit in the annex. [Theory](02_THEORETICAL_BACKGROUND.md) · [Implementation](04_TECHNICAL_IMPLEMENTATION.md)

### 4.3 Deployment and diagnostic instruments

Draw checkpoint/export, calibration, target and gain conversion, scheduled policy, MIT control, safety guards and logs as separate blocks. Explain observations and signs passed to the policy, hold/raise-to-ready handover in earlier tests and the significance of loop rate. Describe the source NPZ metadata, simulator/runtime comparison and independent mock. Summarise the drive bench loop comparisons without assigning a single electrical or mechanical cause to the fall. Describe the STAND-06 replay initial joint/body state, bias variants and omitted release loads. Keep the main text descriptive and report physical and numerical outcomes in Chapter 5. [Implementation](04_TECHNICAL_IMPLEMENTATION.md) · [Problem history](05_PROBLEMS_AND_SOLUTIONS.md)

## 5 Results

Present results in the order of the objectives, ending with the physical transfer comparison.

1. **Physical standing feasibility**. State the exact 30 November configuration, body level reference and measured values available. Use logged fixed-impedance settings and translate their units only where the wire convention is identifiable. Explain the evidential role of December Home measurements.
2. **Twin fidelity**. Compare 0° measured torso with −2.9189° model torso for mean sole levelling at the same forward joint angles. Give P5 separately with its actual date and reference. Explain that geometric projection finds a compatible rigid configuration and that static/dynamic validation requires additional measures. [E10–E12](08_REFERENCES_AND_EVIDENCE.md)
3. **Test protections**. Report observed early rate stops, workspace stops, left-cam overspeed/LIMP and manual interventions with denominators and exact conditions. Any claim about operational safety needs its defined scope. Use the workspace calculation and its negative margins in the export subsection.
4. **Policies in simulation**. Include a compact STAND-03/04 through QUIET-01v2 progression, retaining denominators and protocol changes. Summarise what STAND-07 recovered and what its final policies lost. Show the original STAND-08 keeper at 36,864,000, final and old retention curves. Pair the follow-up four-row table below with `stand08-planted-training.png`. Put both full curves/tables in an annex if page constraints apply.
5. **100 Hz execution and offline checks**. Report terminal STAND-04 Run 9, 100.0 Hz, 8.9 ms P90 tick and 0.88 s hard stop. For the follow-up, report numerical parity over 600 ticks with tolerance (10^{-4}), 531 mock ticks and the remaining workspace check. The timing test on the physical terminal and the timing test in offline mock involve different controllers and conditions.
6. **Learned standing on the robot**. Give the five analysed December STAND-06 trials with pitch spread, active duration, end conditions and minimum left-thigh (K_p). Compare each to both ten-second simulation variants using the hardware traces and their replay counterpart. Explain how one repeated symptom appeared in both while outcomes diverged. [Results and analysis](06_RESULTS_AND_ANALYSIS.md)

| STAND-08 follow-up evaluation | Planted / 96 | Tolerant / 96 | Strict / 96 |
| --- | ---: | ---: | ---: |
| Same parent at step zero | 94 | 57 | 48 |
| Saved best at 22,118,400 added steps | 94 | 70 | 59 |
| Best tolerant count at 29,491,200 | 91 | 79 | 62 |
| Final at 50,006,016 | 88 | 67 | 51 |

The original keeper completed 77/96 in its archived 30 s evaluation. The same parent reached 94/96 before learning updates under the revised evaluator. The selected follow-up added 13 tolerant and 11 strict holds at unchanged planted completion on its own bank. Quote all three objectives together when discussing why the checkpointer selected an earlier model. [Full results](06_RESULTS_AND_ANALYSIS.md)

## 6 Discussion and conclusions

- **Why the policy could fall**. Grade evidence from the run logs and reconstructed starts separately. The low left-thigh stiffness is observed and reproducible in simulation. The simulation still survived, so it traces only one part of the mechanism in the tested model. Cover load transfer, release contact/velocity, datum alignment, delay and actuator/compliance mismatch as open hypotheses. Compare differences against nominal harness, reset and IMU assumptions.
- **What coupling taught**. Use two concrete feedback loops. Measured angles and CoM exposed a reference mismatch leading to projected Home. Learning requests and hardware telemetry identified gain demand and timing conditions to reproduce. The old policy transfer and September morphology are examples that establish background scope.
- **What the method changed**. Use the matched step-zero result to show protocol sensitivity. Use the 22.1184M versus 29.4912M result to show outcome priority. An aggregate reward or a completion curve alone omits quietness, failure mode and checkpoint selection. Cite the final eight drift-guard failures and the replay trace as examples.
- **Validity**. Specify repeat scope for seed, plant, start distribution and a fixed bank that also influenced selection. Give measurement validity limits, missing T1/T6, unreconciled raw trial details and the active workspace gate. Point to CLEARANCE for archived/fresh discrepancies and explain which December records were reproduced. Avoid attaching confidence intervals that assume independent runs to outcomes selected on one reused bank. [Limitations](07_LIMITATIONS_AND_FUTURE_WORK.md)
- **Conclusions by objective**. Include what was physically observed, what the provisional model learned, what remained in late detection rather than prevention, the observed timing, and the absence of a demonstrated learned hold on hardware. End on the measurement-and-validation sequence the project records support, with the active current profile checked first for candidate use.
- **Planned work**. Pair T1 and T6 measurements with the questions they would answer. Record the active workspace/calibration and handover state before instrumented trials. Separate a same-bank robustness study across seeds from any retuning of thresholds. Consider a 50 Hz study as a change in observation, action/hold and delay timing. Compare in physical seconds with matching starts. [Limitations and future work](07_LIMITATIONS_AND_FUTURE_WORK.md)

## Annex plan

| Annex material | Include and preserve |
| --- | --- |
| A. Mechanical alternatives and calibration | September 2D morphology cases, limiting rail/flight calculations and screening assumptions, CAD-v2 audit, measured reference tables, unit/sign maps, validated vs assumed static quantities. Add component/mass information where relevant and available. |
| B. October learning studies | STOP-01–06, old-policy transfer, GAIT-01–11, SPEED-01, WALK-01, flat-feet symmetry, CLEARANCE-01 and both CLEARANCE-02 attempts. List frozen configuration, model, checkpoint, command, metric, physical end condition and replay protocol. Include separate surviving and qualified counts. |
| C. Standing simulation and failures | Model and reset-bank definitions, quiet and push evaluation details, STAND-03 through STAND-08, all 14 original and 15 follow-up rows, failure classification and eight STAND-08 final cases. Include time series for Trial 81 and map its replay crossing to the archived guard. |
| D. Hardware and reconstruction | Dated run sheet, test duration definitions, handover sequence, rate/drive bench experiments, P0–P5 and T1/T6 definitions, failed trials and replay initial conditions. Include procedure only from valid dated records and label any still-open check. |
| E. Reproducibility and documentation | Source/Git map, figure checksums, job/checkpoint IDs, policy and run data contract, tools/BOM, agreed AI-use disclosure, glossary and bibliography. Use the working semester chronology to reconstruct the logbook. |

## Figure and caption shortlist

Figure identifiers below are filenames. Prefix them with `report/figures/semester-2026/`. Use the figure ledger for provenance and book-keeping. [Figure ledger](08_REFERENCES_AND_EVIDENCE.md#figure-ledger-for-writing)

| Placement | Figure | Caption facts to preserve |
| --- | --- | --- |
| Context | `platform/inherited-robot.jpg`, `platform/standing-plants.pdf` | Inherited hardware and three tested simulation contact layouts. Identify the contact proxies and panel order. |
| Methodology | `method/development-timeline.pdf` | Dates of major stages and the boundary between inherited baseline, this semester's experiments and provisional deployments. |
| Developments | `method/control-architecture.pdf`, `platform/v2-mass-audit.pdf` | The architecture diagram depicts locomotion. Explain the standing path separately. The mass audit is model/CAD evidence. |
| Results | `standing/stand04-convergence.pdf`, `standing/stand08-retention.png`, `standing/stand08-planted-training.png` | State bank size, protocol, thresholds, 12 vs 30 s semantics, selected step and final step. Define every plotted metric. Mark the step-zero point when distinguishing protocol effects. |
| Results or discussion | `hardware/stand06-hardware-runs.pdf`, `hardware/stand06-r3-frames.jpg` | Five analysed trials, time alignment and channel units, and R3 photo sequence. Include stop reason and relation to the traces. |
| Discussion or Annex C | `standing/stand08-planted-trial81.png`, `standing/stand08-planted-starts.png`, `standing/stand08-planted-failures.png` | Mark archived guard versus replay and the 50 mm sole drift threshold. Indicate whether a plot is one trial or the bank. |
| Annex B/D | `locomotion/stop03-outcomes.pdf`, `locomotion/cad-policy-transfer.png`, `locomotion/walking-learning.pdf`, `locomotion/clearance-comparison.png`, `hardware/mit-bench-spectra.png` | Define commands, measurement interval, timing and distinction between qualified and complete. Bench spectrum claims require the tested mode and loop timing. |

## Handoff for the drafting assistant

Read [Project overview](00_PROJECT_OVERVIEW.md), [Results](06_RESULTS_AND_ANALYSIS.md) and [Limitations](07_LIMITATIONS_AND_FUTURE_WORK.md) before drafting the abstract or claims. Use the chronology to recover why a method was tried and the methodology/implementation pages to explain procedures and equations. Resolve every E-code with [References and evidence](08_REFERENCES_AND_EVIDENCE.md). When drafting figures, request actual source figures or traces if the ten Markdown files were uploaded alone. Keep older archive summaries as orientation and cite individual test artifacts wherever they disagree. Ask the authors to resolve actual contribution splits, unavailable repositories or experiment details before turning inferred context into definitive manuscript statements.
