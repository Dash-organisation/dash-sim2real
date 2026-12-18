# DASH-01 project overview

## Purpose of this handoff

This is a source-grounded reconstruction of the September–December 2026 semester project on DASH-01 at EPFL REHAssist. It is intended for a reader who has never seen the code, robot or conversations. The first-person decisions and instructions in the source conversations are historical evidence. This folder can be uploaded as a set of Markdown files. The numerical tables and evidence descriptions carry the essential context even when relative repository links are unavailable in another chat.

The reconstruction was made on 14 December 2026 from the local project records. The last documented STAND-08 training and offline export evidence is from 9 December. The report material was organised on 13 December. A live robot, SCITAS account or Overleaf service is unnecessary to interpret the results here.

## One-paragraph orientation

DASH-01 is a six-actuator biped conceived as a fast running platform. The inherited project had a simulated running policy, a closed-chain leg and an export/deployment stack. The semester explored morphology, stopping and locomotion, then concentrated on the prerequisite of standing repeatably on a modified robot. Mechanics supplied new foot support geometry, a plant and measured reference poses. Control supplied policies, requested gains and paired simulation and robot logs. The hardware demonstrated a fixed-impedance stand and a 100 Hz terminal control run under specific conditions. The STAND-06 learned policy failed in five analysed December standing trials, although reconstructions survived 10 s in the provisional simulator. The later STAND-08 checkpoint completed 94/96 paired 30 s planted holds in simulation and passed offline runtime checks. Its robot transfer and active workspace clearance remain open. [Evidence map](08_REFERENCES_AND_EVIDENCE.md)

## People, project boundaries and work streams

| Work stream | What belongs in the semester account |
| --- | --- |
| Inherited research | Max Aebi's V1 mechanical work and Nathann Morand's model, controller, deployable inference and locomotion research. The reported 100 m simulated dash at 3.07 m/s is inherited evidence. The 180M joystick checkpoint used in October transfers is a separate artifact. |
| September morphology | Illustration-derived planar model, later audit against upstream MJCF, source regression and candidate shin/foot/ankle screening. These speed-bound studies are an exploratory antecedent. The X-shape standing platform has its own design and test lineage. |
| Semester mechanics and robot | Tim's V2 and X-shape work, foot and linkage constraints, CAD-to-MJCF and measured CoM, calibration and zero reference, current-loop and MIT measurements, bench and robot trials. The exact allocation of shared work should be agreed by the authors. |
| Semester simulation and control | Léo-Paul's STOP, GAIT, SPEED, WALK and CLEARANCE work, then standing, quiet return, recovery and policy export. Shadow inference, socket timing and the hardware evidence link the control work to the robot. |
| Shared investigation | Freeze source inputs, identify a hardware discrepancy, reconstruct its initial conditions, test competing hypotheses, choose a new pose or training domain, and evaluate the result under a fixed protocol. |

The report can use the early running and STOP work to establish the development method and why standing became a priority. The earlier rewards, all gait pilots, morphology grids and detailed replay cases belong in the annex. The main results follow the measured standing capability, model alignment, safety checks, learned simulation policies, timing, and physical transfer.

## Objectives and report research questions

The questions below synthesise the actual objectives and experiment records. Treat them as a framing for the academic report. Dates and proof of pre-registration require dated source records.

| Objective | Report question | Evidence or acceptance condition |
| --- | --- | --- |
| Establish a reproducible physical stance | Can the robot hold a known pose, and how do the contact layout and actuator preload affect it? | Flat feet, torso attitude by independent inclinometer, harness unloaded, pose and gains recorded. |
| Calibrate the standing twin | Does the plant reproduce the robot's measured pose, loaded deflection and contact/load distribution? | Compare mass and CoM, matched encoder/segment geometry, P4 command and P5 posture, current/torque under matched conditions, and relevant failure modes. |
| Run controlled tests | Can the team start repeatably, measure behaviour and terminate at unsafe conditions? | Verified zero reference and joint map, logged guard events, workspace clearance, timing, and test end reasons. |
| Learn standing in simulation | Which choices improve survival, timely return and sustained quietness on paired starts? | Held-out initial poses, fixed seeds and noise conventions, separate horizon, pose and fall metrics. |
| Execute the deployable law | Does the runtime reproduce the simulation action path and achieve the intended cadence on its target hardware? | Offline simulation/runtime parity, mock execution, measured Pi timing and observed guard behaviour. |
| Transfer learned standing | Under what measured handover and model conditions can a learned policy stand unaided on the robot? | Record duration, attitude, contact and abort cause from instrumented trials, and compare to reconstructed simulation under declared assumptions. |
| Understand ancillary locomotion objectives | Can the inherited controller stop, walk on a new plant and clear the ground without exploiting the metrics? | Separate STOP, walking retention, gait qualification, speed, lift, sliding and start protocol. These campaigns document methodology and negative results. |

## Definitions the report should keep separate

- **Fixed-impedance stand** means position and damping gains are held by the hardware controller. The 30 November observation belongs here.
- **Policy stand** means a learned controller changes targets and gains based on measurements. The 6 December STAND-06 trials belong here.
- **Planted completion** in the 50M STAND-08 follow-up means 30 s without physical fall or the foot guard. The pose deadline is diagnostic. Treat the strict and tolerant hold counts as separate outcomes.
- **Strict hold** in the 30 s quiet-retention protocols combines a timely initial completion with uninterrupted final quiet retention and the loading requirement. The final-window tolerant STAND-08 metric instead requires sufficient quiet and loaded samples plus a bound on the longest gap.
- **Recovery** and **survival** have experiment-specific timing. A push may let the robot remain upright while the reference-pose criterion fails. A gait may survive while its foot motion fails qualification.
- **Model frames** require version labels. P4 is the command sent to the 6 December Home pose, P5 is the measured posture, and the STAND-08 simulation reference is a rigid projection of P5. The fitted nominal preload is a further derived quantity.
- **Commanded gains** in simulation and bundle are joint-space SI. The hardware wire gains are expressed in current units after conversion. Keep internal drive current-loop PI gains separate from both.

## Evidence convention

| Label used in this packet | Meaning |
| --- | --- |
| **Hardware observation** | A measurement or observed event on a stated robot/bench setup. |
| **Archived simulation** | A result retained by a training or evaluation job, under its own scoring rules. |
| **Reconstruction or replay** | A later evaluation intended to match archived weights and initial conditions. Report parity and mismatches. |
| **Implementation or calculation** | A result from source code, config, export inspection or a stated equation. |
| **Hypothesis** | An explanation compatible with observations, open to a discriminating test. |
| **Plan or requirement** | A proposed next step or acceptance gate. It does not establish a completed outcome. |
| **Unresolved** | The available sources conflict, omit a necessary detail or lack the underlying record. |

Use original experiment records, immutable logs and run configs for exact values, then use the chronological notes and conversations to explain intent. A late report can clarify an earlier preliminary claim. Preserve both observations when the metrics or test conditions differ. [Limitations and contradictions](07_LIMITATIONS_AND_FUTURE_WORK.md) · [Evidence ledger](08_REFERENCES_AND_EVIDENCE.md)

## Reading order

1. Use [the chronology](01_CHRONOLOGY.md) to orient the work and identify predecessor versions.
2. Read [theory](02_THEORETICAL_BACKGROUND.md), [methods](03_METHODOLOGY.md) and [implementation](04_TECHNICAL_IMPLEMENTATION.md) together when drafting technical chapters.
3. Use [failure investigations](05_PROBLEMS_AND_SOLUTIONS.md), [results](06_RESULTS_AND_ANALYSIS.md) and [limitations](07_LIMITATIONS_AND_FUTURE_WORK.md) to keep claims tied to the right test.
4. Use [references and evidence](08_REFERENCES_AND_EVIDENCE.md) to resolve each source, then [the outline](09_REPORT_OUTLINE.md) to decide what belongs in the main text or annex.
