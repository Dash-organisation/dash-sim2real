# Results and analysis

## How to read the numbers

Each table names its protocol. Slash counts are numerator/denominator. Additional transitions measure one control step in one environment, with rounding to complete rollouts. A scheduler finish, an evaluation pass, a fresh replay and a successful robot hold are different observations. Current repo figure copies and immutable result artifacts are listed in [the evidence ledger](08_REFERENCES_AND_EVIDENCE.md).

## Inherited and September evidence

Morand thesis §5.3 (PDF page 39) gives 16/16 completed simulated 100 m dashes, 32.5 s mean, 3.07 m/s mean for a cold sprint-objective run. The old research audit also describes a near-3.06 m/s controller in the speed-first lineage. Use thesis protocol for the sprint headline, and its own exported joystick bundle for the October comparisons. The platform's measured or kinematic ceiling is yet another quantity.

**Morphology screening.** The rigid baseline for the later Stage 3 comparison was 0.993137 m/s on its chosen limiting bound. Each row is the best *sampled* design in one 2D study. The rail and flight bounds are evaluated independently. They do not constitute a biped policy rollout.

| Study | Shin / foot | Ankle delta | 7 ms rail / flight (m/s) | Verified usable stroke (m) | RMS cam/thigh torque (N·m) | Boundary |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| A | 0.450000 / 0.328632 m | 0° | 7.814590 / 15.000000 | 1.0911 | 40.96 / 44.20 | Yes |
| B | 0.500000 / 0.311500 m | −8° | 7.732171 / 12.750000 | 1.1523 | 48.36 / 49.78 | No |
| C | 0.500000 / 0.330190 m | −10° | 8.173249 / 13.250000 | 0.9684 | 59.46 / 61.83 | Yes |

Baseline stroke 1.1993 m and P10 propulsive force at 1.5 BW −28.793 N. The candidates had force 111.247, 13.647 and 75.285 N respectively, with raw target trim fractions 10%, 20% and 40%. The large percentage gains arose in a sampled deterministic study with a low fresh baseline and changing path/controller. Study C exceeds the 55 N·m comparator, and a calibrated thermal model was absent. [E02]

**Early BalanceRL push studies.** At 6 s, zero action stood 32/32 in the nominal plant and 1/32 with full randomisation plus ±3 cm CoM. At 20% plant scale, position-noise probes at standard deviation 0.03 and 0.10 on the then 0.8 rad/unit action scale stood 11/32 and 0/32. Campaign 1 stalled at plant scale 0.50–0.55 and 0.15 m/s-equivalent pushes. Campaign 2 finished full scale but had 0 recorded promotions, 21% quiet falls and 27% at 0.3 m/s. Campaign 3 advanced 0.15→0.23 m/s (13–15 promotions) and had 4–7% unprompted falls. Three seeds had survival ranges 76–83%, 32–50%, 26–42%, 5–20% and 0–6% at 0.1, 0.2, 0.3, 0.5 and 0.8 m/s-equivalent respectively, 0% at ≥1.0. Tests were on the predecessor plant under its own conditions. [E02]

## STOP results

| Series | Evidence |
| --- | --- |
| STOP-01 | Abrupt command change and command-adapter ramp replays failed to establish moving STOP. Long survival is not a successful hold. Protocol is earlier than the later five-second stance benchmark. |
| STOP-02 v3 | Job 3204982, 2,031,616 steps, 0/32 successful five-second holds across the four post-update evaluations. Nominal fixed stance feasibility probe 31/32. |
| STOP-03 | Job 3205920, 2,031,616 PPO steps. Near-standing source 0/32 holds and 0/32 survived 7 s. Imitation 21/32 and 22/32. Best PPO 524,288 steps 21/32 and 22/32. Final 14/32 and 31/32. Mean residual speed among final STOP survivors ~0.0133 m/s. Retained walking against the source gate. |
| STOP-04 | Job 3215784, 1,048,576 steps. Earlier keeper at 262,144 assessed 29/32, 32/32, 30/32 holds on seeds 4102/5102/6102. Metric ablation on a paired final replay measured 13/32 to 31/32 when angular quietness alone was removed. Different final records are retained. |
| STOP-05 | Job 3216384, deliberate guard stop after 262,144 steps, exit 1:0. Keeper remains source. Selected/multiseed 0/32 moving STOPs per seed, nearby standing 29/32, 32/32, 29/32. |
| STOP-06 | Both timed and feedback HOLD arms finished 5,046,272 steps. Selected/source and trained evaluations did not validate moving STOP. 0/32 moving STOPs per held-out seed in each comparison arm. |

The improvement was a controllable quiet standing stage in nominal simulation, with preservation of a walking baseline in stated tests. A continuous unaided sequence from walking into a quiet hold was unresolved. [E03, E15]

## Locomotion transfer, gait and clearance

**180M joystick transfer.** At requested speeds 0.25, 0.50 and 0.75 m/s, original plant gave 20 s each with recorded mean world-X speeds 0.524, 0.590 and 0.654 m/s. CAD-v2 falls occurred at 0.74, 0.72 and 0.71 s respectively. Approximate invalid requested position fractions on CAD-v2 27.0%, 27.8%, 25.4%. Bounds-only changed fall times to 0.74, 0.73, 0.72 s. Bounds plus reset-relative shifts gave 0.75, 0.73, 0.72 s. These are CPU MuJoCo nominal single starts with the unchanged actor. The high original tracking mismatch at the lower requests is part of the result. [E04–E06]

| Run and evaluation | Reportable result |
| --- | --- |
| GAIT-03 | 0.35 m/s, 12/12 survive and 0/12 qualify, error 0.03574 m/s, 10/0 valid L/R events in each trial after 5 s. |
| GAIT-04 | At 14,680,064, 12/12 survive at the test target, error 0.03165 m/s, 10/5–8 valid steps, mean right 6.58. Final survives 8/12 with 2–6 right steps among survivors. Candidate 8,388,608 has zero right steps and ranked among unqualified cases. |
| GAIT-05 | At 0.20/0.25/0.35 m/s, 0/12 each. Terminations tied to height threshold 0.60 m in the reviewed falls. |
| GAIT-06 final | At 0.20/0.25/0.35, 0/12, 8/12, 1/12 survival and zero qualified. Mean duration 4.29/22.54/12.36 s. At target only one valid step each side across 12 trials. |
| GAIT-07 final | Survival 12/12, 12/12, 11/12 at those three speeds. At 0.25 mean L/R steps 0.25/8.50, fresh replay 0/11. At 0.20 m/s one fresh replay fell at 19.25 s. |
| GAIT-08 final | Survival 6/12, 12/12, 10/12, qualification 0/12 each. At 0.25, 10.17/10.00 valid steps, mean speed error 0.017 m/s, slip 0.0075 m/s, cycle symmetry and clear-time criteria failed. Candidate at 25,165,824 had 10/10 and 100% counted alternation. |
| GAIT-09 final | 0.25 m/s 12/12 survive, error 0.00881 m/s, 10/10 valid from about 20/20 attempts, ~50% incomplete. 0.20 m/s 12/12, 0.35 m/s 0/12 (mean 3.61 s). |
| GAIT-10 final | 0.25 m/s 12/12 survive, error 0.00988 m/s, ~10 valid steps per foot. Reported slip increase 0.00593→0.01641 m/s in the relevant fixed test. Zero qualified. |
| GAIT-11 final | 0.15 m/s 12/12 survive, error 0.0164 m/s. Accepted 9.92/9.92 from 11.25/15.17 attempts. Incomplete 24.44%, repeated 0.83/4.75. Whole sole ≥15 mm for 4.72%/1.43% versus required 8%, asymmetry 0.310 vs 0.20, slip 0.0214 m/s. Across 64 evaluations no fully qualified trial. Transfer to 0.10/0.20 gives 0/12 and 6/12. |
| SPEED-01 | Eligible 37,748,736-step best 0.950 m/s average (0.961 after 5 s), final 1.215 m/s (1.235 after 5 s). Both survived 16/16, qualified 16/16 vs 0/16. Final joint-limit overshoot 0.0185–0.0203 rad exceeds 0.01 rad allowance. Best contact-slip L/R 0.318/0.124 m/s and near-zero clear time. |
| WALK-01 | Best 169,574,400, 28/28 on seven-speed 30 s ladder, mean error 0.181 m/s, at 0.25/0.5/0.75/1.0 m/s errors 0.071/0.061/0.068/0.092 m/s. At 199,065,600, 28/28 and 0.328 m/s error. Final command-redraw trial reached 30 s on all 28, with `alive` false at timeout. |
| Flat-feet symmetry | Best 184,320,000, 28/28, 0.0489 m/s. Late periodic 27/28, 0.0442 m/s. Separate final command-redraw 26/28, zero physical falls; reason for two early exits not logged there. Best 0.75 m/s replay had recorded 1/80 L/R valid cycles, final 77/68 and final 1.5 m/s symmetry termination. |
| CLEARANCE-01 final | At 1.50 m/s 12/12 archived, mean L/R lift 23.62/20.91 mm, mean speed error 0.0292 m/s. Coverage ≥20 mm 57.18%/71.43%, required 80% each. Standalone fell 3.67 s, matched batch 12/12 25 s (trial 0 23.55/20.91 mm, 80/80 cycles after warmup). |
| CLEARANCE-02 best | At 132,710,400, parent→best mean lift 2.47/2.27→16.94/20.06 mm, ≥10 mm coverage 0%→100% both, peak 30.22/30.04 mm. Archived 12/12 complete, fresh replay 9/12, 0/12 qualified in every relevant checkpoint. Trial 0 clip 25 s, speed error 0.0360 m/s and 80/80 cycles. |
| CLEARANCE-02 final | 200,005,632, 12/12 archived, mean lift 15.82/18.20 mm, peaks 31.75/34.74 mm, speed error 0.0271 m/s. Peak cap criterion ≤26 mm (25 mm plus 1 mm tolerance). Both best/final pass 100% ≥10 mm mid-swing but 0/12 overall qualify. |

The GAIT-01/02 precursor details and run identifiers are in the chronology. The later results demonstrate better tracking, bilateral event counts or clearance depending on the task, with persistent test-specific failures. A healthy high-level progress curve is compatible with a stationary, dragging or unsafe low-level gait. [E05–E07]

## Multi-plant standing and quiet control

| Trial family and model | Parent / fixed evaluation | Selected | Final | Important observation |
| --- | ---: | ---: | ---: | --- |
| STAND-03 V1 | 80 trials | 78/80 at 81,100,800 | 74/80 | 78/80 full duration. |
| STAND-03 V2 | 80 trials | 69/80 at 73,728,000 | 53/80 | Best 73/80 full duration. |
| STAND-03 X | 80 trials | 70/80 at 29,491,200 | 56/80 | Best 80/80 full duration. |
| STAND-04 V1, new protocol | 58/80 | 60/80 (169.57M additional) | 49/80 | Fresh replay 59/80, no landing in 60 archived passes. |
| STAND-04 V2 | 48/80 | 52/80 (58.98M) | 37/80 | Fresh replay 52/80, no landing in 52 archived passes. |
| STAND-04 X | 60/80 | 71/80 (132.71M) | 66/80 | Fresh replay 72/80, 2/71 archived passes had at least one whole-foot landing. |
| QUIET-01v2 V1 | 59/96 | 71/96 (66.36M) | 68/96 | 16/16 reference return and 16/16 reference retention. Hardest bank 4/16. |
| QUIET-01v2 V2 | 37/96 | 85/96 (100.01M) | 85/96 | 16/16 reference return and 15/16 reference retention. Hardest bank 7/16. |
| QUIET-01v2 X | 45/96 | 89/96 (58.98M) | 85/96 | 16/16 reference return and 16/16 reference retention. Hardest bank 11/16. |

STAND-03 and STAND-04 use 200,005,632 steps per model per stage. QUIET-01v2 uses 100,012,032 additional steps each. In earlier QUIET-01 v1, exact-reference ever-completed/accepted was 16/16 and 16/16 on V1, 15/16 and 10/16 on V2, 11/16 and 10/16 on X, zero falls across this baseline. The independent V2 v1 diagnostic gave 11/16 accepted versus archived 10/16. In QUIET-PUSH-01 X-shape survived both left and right 60 N repeats but did not regain the quiet pose. The corresponding lateral cases showed about 74–109 mm sole translation, loaded-foot slip peaks ~0.46–0.81 m/s and 0.0–0.1 mm whole-foot clearance. This supports grounded slip/shifting rather than demonstrated useful recovery steps. No grid cell has enough trials to establish a safety limit. [E08]

## Hardware measurements and STAND-06/07

| November run | Measured condition and result |
| --- | --- |
| STAND-04 run 3/4, 17 Nov | ~60 Hz, rate stop after 1.69 s and ~76 Hz, rate stop after 1.32 s. Some correction of roughly −7 to −9° heel tilt. |
| Run 5, 20 Nov | ~83 Hz in the Plan C chain with worker active. |
| Runs 6–8, 20 Nov | ~88.5–88.8 Hz from web UI. |
| Run 9, 20 Nov | Terminal 100.0 Hz, 90th-percentile tick 8.9 ms, hard stop after 0.88 s, pitch +0.1→+14.1°. |
| 30 Nov static standing | Flat feet, unloaded harness, inclinometer level at one tested fixed MIT hold. Wire stiffness/damping settings 300/1 in the journal convention. Slider displayed +54 mm relative to a policy start equivalent to about +79 mm from model stand. IMU −3.6°, gyro bias around 1°/s. |

The 30 Nov capture (3 s averages) has normalized left/right cam angles 49.77°/49.90°, thighs 8.71°/8.29°, hips approximately −25.0°/−25.1°. Normalized command cams 50.90°/50.68°, thighs 8.71°/8.45°. Measured current left/right cam −5.6/+4.3 A and thigh −0.4/0.0 A. At a comparable +80 mm table entry the model estimated cam 5.6–5.8 A magnitudes and thigh about −0.8 to −1.0 A. These are specific pose comparisons. The 2 Dec dossier separately reports E2 sim 14.7 N·m versus robot ~9 N·m at the cams. Conditions and units must be restated when citing either comparison. [E09–E11]

**STAND-06 simulation.** At fixed measured angles (model joints left/right cams −5.70°/+5.35°, thighs +8.40°/−8.55°, hip roll 0°), level torso gives sole pitch +3.5200° and +2.3177°. Levelling mean sole pitch yields −2.9189° torso pitch versus measured inclinometer 0°. Projection shifts any motor at most 0.175° and gives −2.895° torso pitch. Best 44,236,800 gives 86/96 12 s passes, 86/96 30 s completions, 70/96 strict holds, with reference 16/16 completed and 15/16 held. Final 100,012,032 gives 73, 72 and 13 respectively, reference 13/16 and 2/16. Full CAD replay at trials 0,32,64,80 all completed, three strict; peak torso translation difference 10.0 mm compared to simplified replay. The exported best is 936,337 bytes and passed 600 ticks (max action difference 2.15e−6), 531 mock ticks and 22 targeted tests. Two checkout workspace profiles gave rest clearance −8.56° and −12.00° vs +1.00° criterion.

**December physical vs replay.** Tim's Git report at `a6b6e11` records five analysed 6 December failures. Reported duration refers to the useful/active interval and is rounded here as in the primary report.

| Case | Start pitch | Duration | Recorded stop or outcome | Replay time to 20 N·m/rad, zero/−3.6° bias |
| --- | ---: | ---: | --- | ---: |
| R1 | −5.7° | 2.5 s | Operator stop, rearward | 0.57 / 0.33 s |
| R3 | −2.3° | 1.3 s | Left knee workspace guard, forward-left | 0.46 / 0.23 s |
| R4 | −5.9° | 2.5 s useful | Caught by operator, rearward | 0.58 / 0.27 s |
| R5 | −1.7° | 1.2 s | Left knee workspace guard, forward-left | 0.30 / 0.24 s |
| R6 | −6.4° | 2.1 s | Left cam overspeed ~10,500 ERPM, LIMP, rearward | 1.11 / 0.50 s |

All five replays survived 10 s in both bias cases on the provisional model. The reference condition reached the floor at 0.36/0.33 s. Hardware angles, gyro, timings and stop reasons come from trial records; simulated time-to-floor comes from a different run log. The hardware report attributes a 4.7° pitch spread, 93–95 Hz and 33–37% late ticks to the analysed dataset. Release loads were unknown. R3 stills and the five-run pitch/Kp/position-error PDF are the main figures. [E11]

The 6 December normalized P4 left/right cams are 51.47°/51.25°, thighs 9.55°/9.28°. P5 cams 51.27°/51.25°, thighs 9.11°/8.34°. In model coordinates the four values are P4 [−4.00,+7.56,+4.00,−7.56]°, P5 [−4.20,+8.00,+4.00,−8.50]°, ordered cam L/thigh L/cam R/thigh R. The rigid P5 projection moves an encoder angle at most 0.167° and predicts +0.768° torso pitch. At the proposed P5 in the earlier measured plant, with level torso, soles have about −0.11°/−1.42° pitch. Under equal-foot-load assumption cam torque magnitudes are 10.26/9.82 N·m, thighs 1.38/1.03 N·m. Use these as fitted/inferred conditions and retain the P4, P5, projected stance and export reference distinctions.

| STAND-07 protocol | Parent → final original-bank no push | Parent → final push recovery/completion | Strict final hold after push | Other comparison |
| --- | ---: | ---: | ---: | --- |
| v1, 3273369 | 87/96 → 79/96 | 64/96 → 52/96 | 56/96 → 42/96 | Exact no push 16→15/16, extra noise 75→61/96. |
| v2, 3273491 | 86/96 → 51/96 | 65/96 → 17/96 | 56/96 → 0/96 | Exact 16→8/16, extra noise 74→41/96. |
| v3, 3273516 | 87/96 → 25/96 | 47/96 → 2/96 under prepared handovers | 40/96 → 0/96 | Randomized handover no-push 13→12/16, pushed physical falls 1→1/96, upright task exits 48→93/96. |

All three retained the parent and stopped at 8,017,920 added transitions. The parent counts differ with protocol/reset sampling and should be quoted within their pair. [E11, E12]

## Original STAND-08 archived results, job 3278706

All rows are archived test seed 1234 with 96 trials. Original 12 s score is the task pass count. The 30 s numbers are strict/complete/fall/task-violation. Fall and task flags can overlap. Numbers are recomputed from archived per-trial booleans, not from display rounding.

| Steps | 12 s passes | 30 s strict | 30 s complete | 30 s fall | 30 s task violation | Rung |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 7,372,800 | 29 | 5 | 29 | 2 | 65 | 0 |
| 14,745,600 | 48 | 31 | 49 | 1 | 46 | 0 |
| 22,118,400 | 62 | 12 | 62 | 3 | 32 | 0 |
| 29,491,200 | 65 | 20 | 65 | 1 | 31 | 1 |
| 36,864,000 | 79 | 48 | 77 | 1 | 19 | 1 |
| 44,236,800 | 72 | 50 | 72 | 0 | 24 | 1 |
| 51,609,600 | 71 | 39 | 70 | 0 | 26 | 1 |
| 58,982,400 | 64 | 15 | 64 | 0 | 32 | 1 |
| 66,355,200 | 74 | 57 | 74 | 0 | 22 | 1 |
| 73,728,000 | 74 | 50 | 73 | 1 | 23 | 1 |
| 81,100,800 | 69 | 42 | 69 | 0 | 27 | 1 |
| 88,473,600 | 69 | 32 | 69 | 0 | 27 | 1 |
| 95,846,400 | 74 | 49 | 75 | 0 | 21 | 1 |
| 100,012,032 | 75 | 47 | 77 | 0 | 19 | 1 |

The saved best is the 36,864,000-step 12 s keeper. The highest archived strict 30 s count is at 66,355,200, in between the original periodic checkpoint schedule, with no exact saved candidate verified in the retained inventory. In the 30 s final, 17/19 early exits coincided with the initial hold deadline and 30 of the 77 completed episodes missed strict retention. Later GPU replay `3284636` recorded cases 0, 2 and 64, matching the selected outcomes in both checkpoints. Full outcome/duration matches 95/96 best and 93/96 final. The near-quiet trial 0 trace and airborne/slide event trace must be cited with its recorded protocol. [E12]

## Matched 50M planted follow-up, job 3284663

Archived seed 1234, 96 cases per row, pose rung 1 throughout. Task and fall flags may overlap. Deadline miss is an independent diagnostic. The new evaluation gives the same parent 94 planted/57 tolerant/48 strict at **step zero**, before learning.

| Additional steps | Planted | Tolerant | Strict | Fall | Task flag | Deadline miss |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 94 | 57 | 48 | 1 | 2 | 17 |
| 3,686,400 | 93 | 47 | 37 | 0 | 3 | 20 |
| 7,372,800 | 93 | 72 | 61 | 1 | 3 | 20 |
| 11,059,200 | 92 | 76 | 61 | 0 | 4 | 17 |
| 14,745,600 | 92 | 62 | 50 | 0 | 4 | 29 |
| 18,432,000 | 91 | 65 | 43 | 0 | 5 | 33 |
| **22,118,400 saved best** | **94** | **70** | **59** | 1 | 2 | 24 |
| 25,804,800 | 90 | 64 | 55 | 0 | 6 | 22 |
| **29,491,200 most holds** | 91 | **79** | **62** | 1 | 4 | 20 |
| 33,177,600 | 89 | 66 | 50 | 0 | 7 | 23 |
| 36,864,000 | 89 | 61 | 47 | 1 | 7 | 29 |
| 40,550,400 | 89 | 57 | 46 | 1 | 7 | 25 |
| 44,236,800 | 92 | 69 | 54 | 0 | 4 | 27 |
| 47,923,200 | 92 | 77 | 58 | 0 | 4 | 26 |
| **50,006,016 final** | **88** | **67** | **51** | 0 | 8 | 29 |

The selected policy preserved the parent's 94/96 planted completions and gained 13 tolerant and 11 strict holds. The checkpoint at 29.49M optimised a different aggregate. The original 77/96 to step-zero 94/96 change illustrates the protocol effect, while the within-protocol changes measure training outcomes. Later updates failed to preserve the best value of all objectives. The paired evidence supports claims on this bank only.

### Why the final policy ended early

| Trial ID, zero-based | Original final exit, s | Final replay exit, s | Sole above 50 mm in replay |
| ---: | ---: | ---: | --- |
| 2 | 0.18 | 0.18 | Left |
| 6 | 0.24 | 0.24 | Left |
| 54 | 0.64 | 0.64 | Right |
| 64 | 0.24 | 0.23 | Right |
| 75 | 0.21 | 0.21 | Right |
| 77 | 0.75 | 0.74 | Right |
| 81 | 2.01 | 2.02 | Both |
| 84 | 0.04 | 0.04 | Right |

Each archived final exit is a foot guard and zero were physical falls. Replay explains the specific guard as horizontal sole drift, rather than a 100 ms airborne timeout. Saved best completed six of these starts. Trials 54 and 84 miss at every checkpoint in the archived follow-up. For saved best 54 exits at 1.00 s (replayed left drift); 84 exits at 0.05 s and has both physical fall and foot flags (right drift in replay). In follow-up GPU replay 3285044, 96/96 best and 93/96 final records have outcome/duration matches. For all eight displayed cases in both checkpoints the completion verdict matches. The three final duration mismatches are each one 10 ms tick. [E13]

### Offline export and hardware gate

The committed compressed candidate is the 22,118,400-step 438-input/18-output v3 balance bundle, SHA-256 `30e0923ebcedb7cf21200d4dbab9dcffba57736442a5bcfca1a540fc1519ca93`. Over 600 simulation/runtime parity ticks, the maximum absolute differences were approximately 1.79e−7 for observations, 1.19e−6 for actions, 3.74e−8 for joint targets, and 1.09e−7 and 7.50e−8 for the relative gains. The tolerance was 1e−4. The offline checked-in bundle mock run reached 531 ticks (~5.3 s), zero late ticks and no clamping. The mock explicitly used placeholder thermal parameters and bypassed complete zero/direction calibration. The verification log says “pushes to 0.8 m/s”, which is a verifier argument/print label. The planted quiet simulation path has no applied push. The result establishes parity under the tested simulation conditions.

With the checked-in joint map, the full-default profile has rest clearance −8.933981° (right knee) and nominal command −8.5° (left knee), and the web-August profile returns −12.0° for both (right knee). The requirement is ≥+1° measured/rest clearance in the active workspace. No physical test result for this STAND-08 export was found. These offline positives and the workspace gate should be presented together. [E13]
