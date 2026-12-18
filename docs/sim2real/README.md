# docs/sim2real — sim-to-real journals and analyses

Journals, plans and reports from deploying `standing04_xshape_best` on DASH-01 (2026-11-17 to 11-20). **The documents are in French**; each one is summarised in English below.

The `Logs/…` paths are the ones from the original folder (`Dash-01/SimToReal/`), so that the links inside the journals stay valid.

**Raw data** (`.bbseg`, `.bbdump`, CSV, JSON and NPZ of runs 3 to 9 and of the plan C benches) is not in this repo. It is in [`dash-reports`](https://github.com/Dash-organisation/dash-reports), under `sim2real-logs/`, with the same layout as `Logs/` here.

## Journals

**[`old_journal_plan/DASH01_journal_2026-11-17.md`](old_journal_plan/DASH01_journal_2026-11-17.md): first deployment, runs 1 to 4.**
First tests of the standing policy on the real robot. Introduces the scripted `deploy_to_pi.sh` and the decision to zero the motors standing. Three input bugs are fixed on the robot: the IMU mount was 180° off, the gyro was in deg/s instead of rad/s, and a calibration sign was missing on the torque observation. A workspace guard stops run 2, so the knee stop is moved mechanically. Runs 3 and 4 show the policy does right the robot from a −7 to −9° heel tilt, but the rate guard stops it because the loop only holds 60 Hz (run 3) and 76 Hz (run 4) instead of 100. The blamed cause is Python GIL contention in the daemon, which leads to plan B.

**[`DASH01_journal_2026-11-20.md`](DASH01_journal_2026-11-20.md): plans B and C, runs 5 to 9. This is the reference state.**
- **Plan B** (inference in a separate process) works and is bit-identical, but brings no gain on the Pi.
- An investigation of the daemon loop leads to **plan C**: a raw CAN socket, and the IMU tried at 120 Hz and then put back to 200 Hz (`cfd33c9`, the version now on the Pi).
- **Runs 5 to 9.** Launched from the web UI, runs reach 83 to 89 Hz. Run 9, launched from the terminal with `policy_cli.py`, holds 100.0 Hz, which settles the loop-rate problem.
- **The policy does not stop the robot tipping forward.** An offline replay (§3.11) shows that it corrects in the right direction but weakly, and that it softens the thigh gains. The real robot also sits at −6.5° on its heels in the start pose, while the simulated robot stands on its own: the robot is outside the domain the policy was trained on.
- **Decisions:** do not re-zero the IMU while standing. Measure the centre-of-mass gap, then retrain if it exceeds about 3 cm.
- §6 is a step-by-step procedure for running the policy without the web UI.

**[`DASH01_journal_2026-11-24.md`](DASH01_journal_2026-11-24.md): the Kd test. The whistle comes from the drives' force-control (MIT) mode.**
- The first frozen run (A) cut the power to the whole robot after 0.87 s. The cause is not proven; the robot may have been charging.
- The frozen-frame runs (kd 0.5 to 5, kp 100 and 200) all whistle the same way, while SET_POS under the same load is nearly silent. The policy, kp and kd are not the cause.
- On the panel (MIT hold), it whistles even at kp = kd = 0.1, at a fixed 2.5 kHz, louder under load. Above some torque the whole leg goes into a **self-sustained oscillation that only LIMP stops**. **Safety rule: no MIT under load until this is fixed.**
- The static stiffness measured in MIT is 1.7 to 1.9 times the commanded kp, a direct sim-to-real gap to confirm with a known mass.
- It also explains, from Nathann's thesis, why the stack uses MIT (bandwidth 6 Hz against 1.9 Hz in servo mode, and a law that matches MuJoCo), and whether SET_POS could work (standing probably, running no). It ends with next steps and a message to CubeMars.

**[`DASH01_journal_2026-11-25.md`](DASH01_journal_2026-11-25.md): free-cam bench. The oscillation lives in the drives' force-control (MIT) path.**
- On one AKE90-8 detached from the leg (left cam), `mit_bench` reproduces the oscillation with the same acoustic lines as the standing robot (about 700 Hz with harmonics, about 7.1 kHz): the leg mechanics are not the cause.
- **Once started, the oscillation continues under MIT frames with kp = kd = 0, and stops within one feedback frame when SET_CURRENT 0 is sent.** Servo modes (SET_POS, SET_CURRENT, SET_RPM) never oscillated. To stop it, send SET_CURRENT 0 (LIMP), not a zero-gain MIT frame.
- It needs a disturbance to start (press, turning by hand, a moving rotor). kd = 5 makes it start every time; kd ≤ 0.5 never did.
- Also: what the CubeMars manual says (MIT block diagram, AKE90-8 ranges and Kt), the drive gains read with the CubeMars tool (the 2026-11-24 left/right gains came from the `DRIVE_GAINS` constant, not from the drives), and the kp factor of about 1.85 (legs) and 4 (hip rolls), consistent with the firmware using kp·err as a current.
- Next: write to CubeMars, run the same bench on a thigh and a hip roll, a LIMP guard in the daemon, and evaluate an impedance law sent as SET_CURRENT instead of MIT.

**[`DASH01_journal_2026-11-30.md`](DASH01_journal_2026-11-30.md): current-loop gains act on the MIT oscillation.**
- Explains the two gain pairs that are easy to mix up: kp_MIT / kd_MIT (the impedance law, sent by the Pi in every MIT frame, the policy's gains) and Kp_I / Ki_I (the drive's current-loop PI, set in the CubeMars tool).
- New `mit_bench.py --hold`: one MIT hold at given kp_MIT / kd_MIT, same guards and release as the bench steps.
- Left cam, free, MIT hold at kp_MIT 50 / kd_MIT 1 with only Kp_I / Ki_I changed: **original and × 1.5 run away under a light press (≈ 3.5 A, up to 15.7 A); ÷ 2 stays calm twice under a heavier press (up to 6 A)**, with a small bounded ripple near 5.5 A. The current loop is part of the oscillation and its gains are a lever. One trial per setting, hand press.
- Static law measured: **Iq [A] = kp_MIT × error [rad]** for every current-loop setting (slope 49–50 A/rad at kp_MIT 50): the drive reads kp_MIT as A/rad, so the real stiffness is ≈ 1.85 × the commanded one (confirms the 2026-11-25 hypothesis on the drive side; a known-mass check is still needed).
- Full bench (A2d–A3b) replayed at ÷ 2: no runaway anywhere. A2f (kd_MIT 5), cut at 15.9 A on 2026-11-25, now shows short bursts (0.3–0.5 s) that die out; A3b goes from runaway to calm; A2e's 700 Hz tone is gone. **÷ 2 pushes the instability back without removing it** (onset ≈ 3–4 A at kd_MIT 5): not enough alone for the standing robot (≈ 11 A, kd_MIT 5).
- At ÷ 4 (0.0517 / 600): **no burst left under press up to 5–6 A, A2f (kd_MIT 5) included**; only A3b (turning, kd_MIT 5) keeps a bounded ±1.5 A ripple. The onset rises monotonically from original to ÷ 2 to ÷ 4. Standing effort (≈ 11 A) not tried yet.
- The bench's runaway detector missed 3.6 s of oscillation. Next: fix it, hold at kd_MIT 5 up to 10–12 A at ÷ 4, measure the bandwidth cost.

- Twin (§5.9–5.14): plumb-line CoM ≈ 9 mm behind the model; drive gains are A/rad and A·s/rad (deploy fix `cc1bfa5`); **new plant `BalanceRL/model/stand_xshape_measured.xml` built and validated (V1–V4, V6, V7 pass)**. It holds its own stand pose at kp 500 like the draft, so the CoM alone does not explain the robot's fall; the 0 rad pose the robot actually receives does fall, in both plants.

**[`DASH01_journal_2026-12-02.md`](DASH01_journal_2026-12-02.md): 🏠 Home goes to the 2026-11-30 equilibrium pose; first STAND-06 runs.**
- Home, in SET_POS or MIT hold, drives to the new `HOME_POSE_DEG` (`controller/deploy/stand_pose.py`): cam 50.90° / 50.68°, thigh 8.71° / 8.45°, abd −25° (left / right). These are the targets sent when the robot stood level on 2026-11-30, not the measured angles (≈ 1° of cam sag under MIT kp 300).
- The joint trims, the standing hold and ⚖ Balance follow the new pose. `STAND_POSE_DEG` (the model pose) still defines the calibration zero, `deploy_map.json` and the pelvis slider's 0 mm.
- The new pose is the pelvis table's +78 mm entry (within 0.11°). After Home, the slider shows +78 mm and moves from there; "Back to 0" goes to the model pose, 78 mm further back.
- Checked on the robot and merged (PR #3).
- §7: STAND-06 armed only from the SET_POS hold. On the floor it fell backward (left cam runaway, then LIMP); the analysis is in the dossier below.
- §8: do the drives keep their zero across a 48 V power cycle? Measured with `controller/tools/boot_probe.py` (read-only). AKE90-8 (cam, thigh): one single-turn absolute encoder on the rotor (confirmed by the CubeMars V3.2.0 manual). At boot the position is exact within a 45° output sector, but the sector can be wrong: untouched joints jumped by exact multiples of 45° (within 0.2°). Robot untouched: no jump. So a jig holding each motor within ±5° recovers the exact zero. AK60-39 (abd): no jump seen, not studied (9.2° sector).

**[`DASH01_plan_boot_zero_restore_2026-12-02.md`](DASH01_plan_boot_zero_restore_2026-12-02.md): plan for a "Set ref" button that restores the zero from the jig at every boot.**
A one-time reference calibration on the jig (redoable), then one button per boot. The button writes the same `session_calibration.json` as the wizard, after per-motor checks, and falls back to the wizard if a check fails. Written so that an agent can implement it alone: decisions with defaults, files and functions to touch, seven increments with their tests, what the agent must never do, and the git procedure (including the 2026-12-02 branch clean-up). Increments 1–6 implemented on `feat/boot-zero-restore` (2026-12-03: `webui/bootref.py`, the API and the 🎯 Set ref button; procedure in `controller/fixed_gait/webui/README.md`); increment 7, the validation on the robot, is still to do.

**[`DASH01_dossier_sim2real_debout_2026-12-02.md`](DASH01_dossier_sim2real_debout_2026-12-02.md): the standing sim-to-real chain, link by link. Read this before training a new standing policy.**
- Why: STAND-06 fell backward on the robot on 2026-12-02. Its joints started within 0.08° of the policy pose and the IMU matched the simulation exactly. But at those encoder angles the twin has the torso at −2.9°, while the real robot stands level. So the handover applied the simulation's cam torque, about 60% too high.
- For each link (joint zeros and calibration plate, geometry, masses, actuators, IMU, loop and deployment, reference pose), the dossier marks what is measured, assumed or unknown.
- It lists the open gaps E1–E10 and the robot tests that settle them. T1, the key test, measures each segment's angle with an inclinometer and compares it with the twin.
- Four gates come before training and deploying. The strongest: the corrected twin must make STAND-06 fall backward the way the robot did.

**[`DASH01_tuto_retest_CubeMars.md`](DASH01_tuto_retest_CubeMars.md): step-by-step procedure for the next session.**
Record the six drives' configuration and firmware with the CubeMars tool, then run a reference "press test" (suspended, MIT hold). Change one setting on one board at a time and retest after each change. Once the press test passes, validate standing (SET_POS, MIT hold, frozen runs D and B) and analyse the logs. Includes the safety rules and the sheets to fill in.

**[`DASH01_journal_2026-12-06.md`](DASH01_journal_2026-12-06.md): Set ref in service, new Home at +70 mm, STAND-06 replayed six times with four videos.**
- Set ref: protractor zero reference, cam/thigh residual ≤ 15°, abd ≤ 4°, no direction re-check after Set ref (5-cycle validation not done).
- New Home = pelvis table +70 mm in the zero-reference frame. Changing the zero moved the level-torso stance by < 1°, so joint zeros alone do not explain gap E1. Holding currents moved from the cams to the thighs for < 1° of pose change: in double support they are dominated by internal forces.
- STAND-06 (logs and videos in `Logs/DASH01_runs_2026-12-06/`, Pi clock + 7 h 12 min 32 s = CET): the policy floors the left-thigh kp to 20 within 0.2 s in every run, then collapses forward-left when the torso starts near −2° or falls backward when it starts near −6°. Feet never slip. Identical joint angles give a 4.7° spread of start pitch: the handover is not reproducible (proposed test T6).
- One capture file was written empty (0 bytes) although the UI said "captured": writes need fsync.

**[`DASH01_journal_2026-12-09.md`](DASH01_journal_2026-12-09.md): STAND-08 stands 20 s untouched; two hardware limits for the report.**
- Per-joint kp floors (125 on cams and thighs) and a level-torso start. One run (S8) stands 20 s untouched with slack cords, on video. Of the seven other 20 s attempts, two stand 13 s untouched until the loop drops to 89 Hz (limit 90), and five fall, are held by hand, or both; the robot switched off during the last one (probably a low battery, not proven).
- `policy_cli run` requires `--standing` or `--hung`: near Home the cam torque can take a standing robot for a hung one.
- **For the report (§6):** the Raspberry Pi 3B is too slow and should be replaced; the cams move mechanically, so the real start pose is uncertain, and they must be fixed (play not measured yet).
- Logs, figures and the Pi's active workspace profile: `Logs/DASH01_runs_2026-12-09/`.

**[`DASH01_journal_2026-12-16.md`](DASH01_journal_2026-12-16.md): STAND-08 with higher cam gain floors (kp 125 to 200, kd 0.2 to 1).**
Three disturbed 20 s runs compared: calm 35 % and 48 % of the time with the raised floors, 14 % with the original ones. One backward lean to −9.1° remains, and kp and kd changed together, so the effect is not attributed to kp alone. Logs and figure: `Logs/DASH01_runs_2026-12-16/`.

**[`DASH01_rapport_STAND06_pour_LeoPaul_2026-12-06.md`](DASH01_rapport_STAND06_pour_LeoPaul_2026-12-06.md): why STAND-06 does not stand on DASH-01 and what to change before the next training (for Léo-Paul).**
- In every run the policy floors the left-thigh kp to 20 N·m/rad within 0.2 s while the right thigh stays at 200–230; on the robot the thighs carry 2.8–4.6 A, so the leg folds (a 5–8.5 N·m load at kp 20 is 14–24° of sag).
- The config encourages it: `w_gain` and `w_torque` reward low gains, `w_sym = 0` in every standing preset, and in the twin the thighs carry almost nothing (cams do).
- The domain is too narrow: start pitch ±2° (robot spread 4.7°), no pushes, no loop jitter (robot 93–95 Hz), IMU bias −3.6 ± 4° that hides the true start pitch during the 1–2.5 s a fall takes.
- Proposed: per-joint kp floor ≥ 100 on cams and thighs, `w_gain` 0, `w_sym` 0.5, gain randomisation back on, start pitch ±4°, loop jitter, small pushes, an evaluation set built from the five real starts, and the twin fixed first (gate 2 of the 2026-12-02 dossier).

## Plans and reports

**[`DASH01_plan_jumeau_build_2026-11-30.md`](DASH01_plan_jumeau_build_2026-11-30.md): build the measured plant (done 2026-11-30).**
Result: `BalanceRL/model/stand_xshape_measured.xml`, the standing plant to use from now on; validation in the 30/11 journal §5.14. Training follow-up: [`DASH01_plan_config_entrainement_2026-11-30.md`](DASH01_plan_config_entrainement_2026-11-30.md).

**[`DASH01_plan_banc_came_2026-11-25.md`](DASH01_plan_banc_came_2026-11-25.md): free-cam bench for the MIT oscillation.**
A bench on one drive (left cam, unlinked from the leg) to tell where the force-control oscillation comes from: the drive's MIT path (H1), its current loop (H2), the leg's mechanics (H3) or saturation at high current (H4). Phase A runs SET_CURRENT 0, SET_POS, MIT at a ladder of kp/kd, MIT as a damper and in slow rotation, and SET_RPM, with the phone recording. Tools: `controller/tools/mit_bench.py` (Pi) and `tools/mit_bench/analyze.py` (Mac); operator procedure in [`tools/mit_bench/README.md`](../../tools/mit_bench/README.md). Phase B (blocked output, MIT against SET_CURRENT) comes later.

**[`old_journal_plan/DASH01_plan_B_policy_process.md`](old_journal_plan/DASH01_plan_B_policy_process.md): plan B.**
Handover document for an overnight agent: run the policy inference in its own process (the policy worker) to get around the GIL. It covers the synchronous protocol, the 6 ms deadline, refusing to arm when the worker fails to start, and the tests.

**[`old_journal_plan/DASH01_plan_B_RAPPORT.md`](old_journal_plan/DASH01_plan_B_RAPPORT.md): plan B implementation report.**
The commits on `policy-worker`: per-stage tick timing, `policy_worker.py`, daemon integration, tests and bench. It also gives the rollback switches.

**[`DASH01_plan_C_can_imu.md`](DASH01_plan_C_can_imu.md): plan C.**
Handover document, with measurements, for replacing python-can with a raw `AF_CAN` socket and running the IMU at 120 Hz to free CPU time in the 10 ms tick.

**[`DASH01_plan_C_RAPPORT.md`](DASH01_plan_C_RAPPORT.md): plan C execution report.**
The work was done in five commits:
- `can_probe.py`, a passive probe;
- `RawCanBus`;
- `txqueuelen 100`;
- the IMU at 120 Hz (later reverted);
- draining the CAN queue with `poll(0)`, measured on the Pi at 5 µs against 55 µs for the exception path.

The CAN share of the CPU drops from 33 to 17 %. On-robot tests sent no frame to any motor.

**[`DASH01_plan_tests_bruit_moteurs.md`](DASH01_plan_tests_bruit_moteurs.md) and [`Logs/ANALYSE_bruit_moteurs.md`](Logs/ANALYSE_bruit_moteurs.md): high-pitched motor noise during the policy.**
The analysis covers runs 3 and 4:
- the noise is not a current limit;
- the cam motors show a 4 to 6 A rms current ripple in MIT mode, against nearly zero in SET_POS;
- the cam and the thigh fight each other through the foot.

The test plan lists hypotheses (gains: kd stuck at 5 and kp jumping between ticks; the cam–thigh fight; the loop rate) and tests to separate them.

**[`DASH01_plan_test_Kd_2026-11-24.md`](DASH01_plan_test_Kd_2026-11-24.md): is Kd the sim-to-real problem? (test of 2026-11-24, branch `hw/Kd_validation`).**
Six bundles (`controller/deploy/bundles/kdval_B` … `G`, constant action head, no robot code change) send one fixed MIT frame. Since the power cut on the first run (24/11) it is the bundle's action 0 — the standing stance `nominal_ctrl`, kp 200 / 120, the handover frame the daemon already sends — instead of a frozen policy step. They differ only in the leg gains: kd 5 / 2 / 1 / 0.5 at kp 200, kd 5 / 1 at kp 100. Each runs 10 s on the robot in the harness, once still (noise) and once with gentle pushes (effective kp/kd). Prepared evidence:
- in runs 7–8, the cam at kd ≈ 1.4 ripples 0.2 A while the cam at kd 5 ripples 3.4–3.9 A;
- in simulation the policy also pins the cam kd at 5, but capping it at 1 does not break the policy;
- the frozen step falls on its own in simulation, so the harness must hold the torso.

Tools and analysis: `tools/kd_validation/`.

**[`DASH-sim2real_plan_migration.md`](DASH-sim2real_plan_migration.md): migration plan.**
How this repo, `dash-reports` and the archive were built from the old DASH-01 repo, plus the branch rules and the checklist before merging into `main`.

## Run analyses

| File | Summary |
| --- | --- |
| [`Logs/DASH01_run3_2026-11-17/ANALYSE.md`](Logs/DASH01_run3_2026-11-17/ANALYSE.md) | run 3: the policy rights a −7° heel tilt, but the loop holds only 60 Hz and the rate guard stops it after 1.69 s |
| [`Logs/DASH01_run4_2026-11-17/ANALYSE.md`](Logs/DASH01_run4_2026-11-17/ANALYSE.md) | run 4, with the web UI throttled: 76 Hz, stopped after 1.32 s |
| [`Logs/DASH01_run5_2026-11-20/ANALYSE.md`](Logs/DASH01_run5_2026-11-20/ANALYSE.md) | run 5, first run after plan C (`cfd33c9`, worker active): 83 Hz; the run file logs the gains the policy requests at every tick |
| [`Logs/DASH01_runs6-9_2026-11-20/ANALYSE.md`](Logs/DASH01_runs6-9_2026-11-20/ANALYSE.md) | runs 6 to 8 from the web UI (88.5–88.8 Hz), run 9 from the terminal (100.0 Hz, tips forward +0.1 → +14.1°, hard stop after 0.88 s); §4 is the offline replay analysis |

## Scripts

| File | Purpose |
| --- | --- |
| [`Logs/DASH01_runs6-9_2026-11-20/replay_policy_offline.py`](Logs/DASH01_runs6-9_2026-11-20/replay_policy_offline.py) | offline replay of a run through the real controller (level 1 of the checklist). Its paths are hard-coded to the original Mac layout |
| [`Logs/plan_C/`](Logs/plan_C/) `cores.py`, `bench_gov.py`, `vcan_check.py` | plan C bench scripts run on the Pi: per-core CPU load from `/proc/stat`; pure compute cost of `ctrl.step` and `SafetyGovernor.step` with the real bundle (no CAN); byte identity and tick cost of python-can vs `RawCanBus` on a virtual CAN interface only |
