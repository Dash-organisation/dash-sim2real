# Problems, investigations and solutions

Each item pairs an observation with a response and its status. An implementation change proves the software has that behaviour. Its physical benefit still needs an appropriate measurement.

## September geometry and speed bounds

| Problem or observation | Diagnostic and response | Status |
| --- | --- | --- |
| An illustration-derived toe Jacobian could be mistaken for the robot's actual geometry. | Used the diagram only to initialise a simple planar illustration, then audited upstream MJCF, linkage equality sites, contact radii/offsets and left/right ankle axis signs. Preserved source manifests and branch selection. | The audit confirms source representation. Hardware dimensions and manufacturing changes cannot be inferred from the illustration. |
| A single geometry score can hide closure, motor saturation and thermal problems. | Stage 3 sampled pairwise grids, used speed/closure gates, retained failed points, and kept rail and flight limits separately. Annotated trim fraction and torque histories. | Best C has the largest sampled velocity bound, with RMS above 55 N·m. Best A/C are at study boundaries. Findings depend strongly on the fitted path and selected controller. |
| Early balance curricula and exploration policies gave dense experience without harder recoveries. | Decoupled plant scale from push promotion and measured the sensitivity basin. More exploration produced shorter episodes, motivating smaller position noise, a target filter, slower features and a modest feedback prior. Lowered the historical gain cost after observing low chosen stiffness. | The `bal5` campaign improved its own test envelope and advanced the curriculum. The exact effect of each change in that multi-change campaign was not isolated. |

## STOP and locomotion

### A brake command did not teach quiet balance

Abrupt stop and smoothed reference adapters still led to falls. Diagnosis isolated the later stance task: the inherited policy also failed near-standing holds, whereas a fixed stance control could satisfy the physics feasibility criterion. This supported trying imitation and reference-conditioned learning rather than only reducing the ramp speed. Critic prefit and actor rehearsal were treated as preservation tools.

STOP-03 imitation produced 21/32 holds. Subsequent PPO improved survival at the final checkpoint and reduced continuous stillness, so the earlier keeper remained the better hold policy. In a paired STOP-04 criterion ablation, removing angular-motion quietness changed a final-policy trace score from 13/32 to 31/32. The result pinpoints a criterion in that dataset. It does not demonstrate the causal effect of an angular reward change. STOP-04 preserved standing/walking with rehearsal. STOP-05's preservation guard stopped the moving transition, and two STOP-06 gating variants achieved zero qualifying stops. The record supports successful standing preparation in simulation and unresolved moving STOP. [E03, E15]

### CAD replacement changed the learned plant

The old joystick policy survived its original simulation and fell within about 0.7 s on CAD-v2. Position bounds and reset offsets were tested as controls. Their correction removed some out-of-bounds requests, with little change in fall time. Matching actuator names and command units failed to guarantee matched geometry, support, inertia or zero pose. Fresh WALK-01 recovered nominal sustained locomotion. It was never a physical transfer result.

GAIT-01 v1 also failed a GPU support preflight. A passing later startup check allowed GAIT-01 v2 to train, and was independent of whether the policy learned. GAIT-05 fresh training failed at every test speed with physical height loss and no numerical divergence indicated in the replay record. The later curriculum delayed demanding bilateral criteria until the policy survived enough to experience them. This improved survival and helped generate both-foot motions in some variants. Models could then exploit the acceptance measure through drag, shallow stepping and repeated contact interruptions. [E04–E06]

### Strong scores hid contact and clearance failures

- GAIT-03 survived 12/12 while moving one valid foot. GAIT-08 found alternating scored events and still produced incomplete attempts and drag. GAIT-11 guaranteed accepted alternating foot order by construction and still could not qualify clean gait. Equal accepted left and right counts are insufficient once order has become a supervisor constraint.
- Flat-feet best 0.75 m/s replay recorded only 1/80 completed cycles in the archived left/right field. Short contact bouts could avoid a penalty that required completed stance/swing cycles. The raw contact events, completed cycles, sliding and grounded coverage matter in addition to speed error.
- CLEARANCE-01 demonstrated improvement in mean lift but only 57.18%/71.43% mid-swing coverage over ≥20 mm against an 80% per-foot requirement. A standalone replay fell while its archived and matched-batch checks completed. CLEARANCE-02 ≥10 mm requirement was easier to clear, and the upper-height ceiling remained unqualified. Raising rewards and adding penalties changed the behaviour and did not guarantee the threshold.
- The first CLEARANCE-02 job did not finish preflight over its allocation. The retry used startup checks and a measured timeout mechanism. Excluding a node was precautionary, with no proof of a bad node in the status. The later 9/12 replay using archived reset commands still differs from the recorded 12/12. Compiler, clock, reset and backend differences are candidate explanations where the evidence shows a mismatch, rather than established causes. [E06, E07]

## Standing metrics and training

### Reward plateau versus repeatable recovery

STAND-03 and STAND-04 showed similar late dense rewards while fixed-set evaluations varied. In STAND-04 V2 later recorded zero on a fixed evaluation and later recovered. V1 logged approximate KL infinities at +3.078144M, +6.248448M and +14.505984M. Audit identified an underflow-prone log(exp(Δ log probability)) implementation in the diagnostic. It did not demonstrate nonfinite policy weights or explain the V2 collapse. STAND-04's quiet gate could reduce push strength even when push performance was good. V2's late probe example gave 97% push success with 82.5% quiet success. Low late push exposure and rare landings are compatible with an inherited planted strategy, not a proved unique mechanism.

STAND-05 added balanced → reference return → quiet logic and tested it without a new training run. QUIET-01 v1 could record physical completion of an initial quiet window and then lose the verdict by requiring final uninterrupted quiet. The v2 correction latched success and left final retention as a separately declared condition. This matters for the user-observed clips where the torso appears stable and a brief foot error or rotation restarts the timer.

STAND-06 trial 64 had ≤1.2 mm of world sole movement in its final five seconds but torso-relative foot error 20.4–29.9 mm, above 20 mm. Exact-start trial 9 carried load on both feet, exceeded 20 mm foot error on six ticks, peaked at 21.5 mm, and ended after a 4.94 s clean streak. The physical condition and scoring condition answer different questions. A task result is neither invalidated by a smooth video nor proof of a fall. [E08–E11]

### Recovery fine-tuning sacrificed retained standing

STAND-07 v1 improved some logs and stayed at 5–15 N. The first probe reached 90% push recovery and 88% weakest direction. Its 84/96 no-push result failed the parent gate. Conservative v2 reduced learning rate and increased push-free episodes. v3 addressed start realism with settled, physically projected handovers. All three retained the parent, and the final checkpoints lost standing and/or recovery. In v3 the parent and final had 1/96 physical falls each on the push test while upright task exits increased 48→93. Interpreting this as 93 falling robots would misstate the evidence. The STAND-08 decision restored a quiet no-push focus with a new stance and gain map. [E11, E12]

## Physical robot failure investigations

### November timing, sensing and control path

1. The first learned runs exposed a reversed IMU mounting assumption, gyro deg/s vs rad/s and missing sign in torque observations. Calibration and units were corrected. A workspace refusal in run 2 motivated work on the knee stop. Runtime timing still limited early runs.
2. Plan B tested the GIL hypothesis with separate inference and stage timings. It reproduced inference and brought no measured performance gain in that investigation. Plan C reduced CAN overhead through a raw socket, a queue length change and poll-based draining. The reported poll path was about 5 µs versus 55 µs for the exception path, and CAN CPU share fell 33%→17%.
3. 120 Hz IMU was tried and reverted to 200 Hz. Run 9 showed terminal timing was feasible, but attitude still ran away forward. Log replay gave corrections in the right direction but weak and softening at the thigh in the observed region. The robot leaned roughly −6.5° at its starting pose where the training plant stood unaided. This prompted direct stance/CoM and actuator investigations rather than attributing failure solely to runtime rate. [E09]

### Audible oscillation and gain units

The bench first tested whether action variation, Kd selection or cam–thigh coupling caused audible oscillation. Fixed frame MIT tests still whistled while SET_POS was comparatively quiet. A detached left cam reproduced characteristic lines, reducing the plausibility of coupled leg mechanics for that component. The free-cam report notes excitation-dependent starts, a residual after zero-gain MIT in one test and rapid end on another drive mode. The measured live daemon release procedure is version-dependent. Treat these as test observations rather than operating instructions.

Repeated changes in internal current-loop gains changed onset and magnitude, supporting a drive-path role. On the 30 November left cam, fixed MIT 50/1 and original or ×1.5 current-loop gain could run away from about 3.5 A to 15.7 A. ÷2 remained bounded twice under a heavier hand press near 6 A but had short bursts in some full-bench cases at larger damping. ÷4 reduced these bursts up to the tested 5–6 A and retained a bounded ripple in slow rotation. Standing required roughly 11 A in the relevant discussion and was beyond this particular bench sweep. The bench watchdog also missed 3.6 s of oscillation. A power cut on an earlier run had no proven cause.

The static slope gave evidence of A/rad on the wire. Previously feeding N·m/rad values directly made the hardware approximately 1.85× over-stiff/over-damped on the leg actuators and ~4× on hip rolls under that estimate. Fix cc1bfa5 applies the conversion. Effective stiffness, tuned current PI gains and a possible limited operating range still require a known-load and hardware test. [E09, E10]

### December mismatch and staged response

- **Observed.** Five STAND-06 attempts showed left-thigh Kp dropping roughly 130→20 N·m/rad in ~0.2 s. Rearward and forward-left failures occurred. Left-thigh measurement-minus-command error reached ~10–15° or about +18° depending on failure type. Pitch spread was ~4.7°, control rate 93–95 Hz, late ticks 33–37%. These are correlated observations from a small sample.
- **Replayed.** The existing model reproduced low stiffness from matched logged starts and still completed 10 s under its nominal and adjusted IMU bias tests. At the reference, the replay produced left-thigh peak pre-floor error about 8.18°, while right thigh stayed above 134.61 N·m/rad. Comparison tests physical survival in provisional model. The missing support forces and unknown release state limit a causal conclusion.
- **Hypotheses.** Open factors include geometry under load, segment compliance, calibration/IMU, actuator conversion and delay/jitter. P4/P5 measured deflection and two different failure directions need separate reproduction. The reported physical left cam vs simulated cam/the thigh load-sharing discrepancy supports collecting better segment/force evidence.
- **Implemented.** STAND-08 chose per-joint stiffness floors, no explicit gain cost, mirrored action regularisation, ±4° projected reference reset, ±1° encoder-zero randomisation, ±3 ms jitter and a 5% held-action rate. The user explicitly chose provisional simulation pending T1 and T6. Zero-mean jitter alone leaves the nominal mean time at 100 Hz. It does not reproduce the measured late-run scheduling without a time-distribution comparison. [E10–E13]

### The export had a separate software defect

The 50M selected checkpoint used vector gain floors. An older NumPy controller expected a scalar. Bundle load and UI formatting were updated to accept per-joint ranges, then verified with 600 parity ticks and a mock run. Offline parity was positive, while workspace checks on both local profiles gave negative actual/nominal clearances. They measure separate gates. The policy has per-joint active corrections around Home, with no periodic gait generator. A 50 Hz policy cadence comparison was discussed but not run. A timing change would change sampling and delay dynamics and cannot be claimed to solve the physical or simulated oscillations. [E13, C33/current handoff]
