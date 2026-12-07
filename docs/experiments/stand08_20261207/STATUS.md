# STAND-08 preparation

The 6 December hardware report records five STAND-06 failures and a left-thigh
command that reaches the 20 N·m/rad floor in each run. The report, hardware
logs, and +70 mm Home capture are in commit `a6b6e11862029ddd0f978d1d3fec240fa6263c94`
on `origin/feat/boot-zero-restore`. On 7 December Léo-Paul authorized full
quiet-standing training on the provisional rigid twin while he and Tim
validate it against hardware.

## Izar submission

Slurm accepted job `3278706` at 11:29 Zurich time on 7 December. The initial
state was pending on priority. The run requests one GPU and 12 hours for
100 million steps, from fresh weights with seed 2 and 96 evaluation
environments. The preset is `stand08_quiet_provisional`.
The job started on node `i28`, detected one CUDA device, and logged its first
PPO update at 18,432 steps with KL 0.0002 and mean commanded Kp of 179 N·m/rad.

The [provisional model](../../../BalanceRL/model/stand_xshape_measured_home_dec06.xml)
projects P5 onto the current rigid twin's loaded equilibrium. The largest
change to an encoder angle is 0.167° and the fitted torso pitch is +0.768°.
The reset bank contains 320 training and 80 each promotion and evaluation
starts. The ±4° pitch window is centered on the projected P5 because T6 is
pending. This phase uses no pushes, and preserves the STAND-06 IMU bias range
pending E3. The five hardware reconstructions remain separate acceptance
cases for the validated twin.

The isolated job directory on Izar is
`/home/rizkalla/running_robot_experiments/stand08_20261207_v1/`. The job log
is `stand08-quiet-3278706.out`. The source commit is
`eb6e8162289e0b16721e79a29b0063307af5ae95` and the archive SHA-256 is
`ed809f1f5863fd340527b89d1103d9974dba729647aed230682b40c2a22ae0d9`.
All source checksums matched on Izar. A local CPU smoke update completed
eight steps with finite PPO metrics, and 18 focused tests passed. Two other
tests require the legacy V2 CAD meshes absent from this checkout.

## STAND-06 replay on 7 December

The exported 44.2M policy ran for 10 seconds from its reference and all five
hardware starts in native MuJoCo, using the checked-in STAND-06 forward plant
and the bundle's observation and command code. The replay used a fixed 12 ms
drive delay and nominal plant parameters. The hardware starts use the first
logged policy tick. Motor angles and IMU gravity and gyro come from the logs.
Passive joints were solved for loop closure and the lowest sole point was
placed on the floor. Initial linear and joint velocities were set to zero.
The logs lack pelvis translation, contact load and harness support at release.

The second replay assumes a −3.6° IMU bias while preserving the logged initial
gravity reading. It changes the reconstructed physical tilt of each hardware
start and changes the policy observation for the fixed reference pose.

| Start | Initial logged pitch | Hardware outcome | Left thigh first reaches 20 N·m/rad, 0° / −3.6° bias | Replay outcome, both biases |
| --- | ---: | --- | ---: | --- |
| STAND-06 reference | −2.89° physical | — | 0.36 / 0.33 s | 10 s without falling |
| R1 | −5.69° | Backward | 0.57 / 0.33 s | 10 s without falling |
| R3 | −2.32° | Forward-left | 0.46 / 0.23 s | 10 s without falling |
| R4 | −5.90° | Backward | 0.58 / 0.27 s | 10 s without falling |
| R5 | −1.74° | Forward-left | 0.30 / 0.24 s | 10 s without falling |
| R6 | −6.42° | Backward | 1.11 / 0.50 s | 10 s without falling |

In the reference replay with zero IMU bias, the left thigh reached 20 N·m/rad
and 8.18° peak absolute position error, while the right thigh stayed above
134.61 N·m/rad. The actor therefore produces the same asymmetry in simulation.
The current twin did not reproduce either hardware failure under these
reconstructed starts. The 10-second result measures physical survival. Quiet
pose acceptance, controller workspace guards and hardware aborts are outside
this replay.

At the proposed P5 encoder angles, a separate rigid-link kinematics check on
`stand_xshape_measured.xml` gave left/right sole pitches of −0.11° and −1.42°
with a level torso. Leveling the mean sole pitch required +0.77° torso pitch.
Under the equal-foot-load assumption, the static solver estimated cam torque
magnitudes of 10.26 / 9.82 N·m and thigh magnitudes of 1.38 / 1.03 N·m.
The solution is still cam-dominant. T1 is needed to identify geometry or
compliance changes. Use loaded joint deflection and segment inclinations in
validation, since double-support current also depends on internal leg forces.

Run the replay from the repository root in the BalanceRL Python environment.
The program writes per-joint gain and position-error traces and a JSON summary.

```sh
git fetch origin feat/boot-zero-restore
python BalanceRL/tools/replay_stand06.py --output results/stand06_replay_20261207
```

## Proposed training changes

1. **Validate a new measured twin before training.** Use Tim's T1 loaded and
   unloaded segment angles to choose geometry or compliance changes. Propose
   P5, the measured 6 December Home pose, as the task reference and the
   handover pose. At P5, check both soles and torso are level within 0.5°.
   At the matched Home drive gains, solve the loaded equilibrium and require
   its nominal command to be within 0.5° per joint of P4. Compare the resulting
   cam and thigh deflections with the loaded hardware capture. Check whether
   the old policy reproduces the forward-left R3/R5 and backward R1/R4/R6
   failures from the reconstructed starts.
2. **Preserve load-bearing stiffness.** Give the cams and thighs a commanded
   floor of 125 N·m/rad and keep the hip-roll floor at 20. With `dr_kp=0.15`
   and the existing effective gain range, the minimum simulated load-bearing
   gain is 102.5 N·m/rad. Set `dr_kv=0.20`. Make the quiet and recovery
   gain costs read `w_gain` while retaining the existing 0.02 default for
   historical presets. The new preset uses `w_gain=0` and `w_sym=0.5`. The
   symmetry setting regularizes mirrored actor means. The common standing
   preset inherited `w_sym=0` from the initial BalanceRL import and the Git
   history here gives no further rationale. Carry per-joint gain floors
   through export and controller parity while accepting older scalar bundles.
3. **Train for measured handover conditions.** Center a ±4° pitch reset
   window on the T6 handover measurements. Build physically feasible variants
   of the logged starts and retain the five exact reconstructions as named
   regression cases. Keep the existing IMU bias range until Tim confirms E3,
   then use `(0, 1)` degrees. Start with 3 ms of tick jitter and a 5% chance
   of holding the previous action. Check achieved tick rate and delay against
   the hardware logs, because zero-mean jitter alone keeps the mean rate at
   100 Hz. Start joint-zero randomization at ±1° and set any compliance or
   load-sharing ranges from the measurements.
4. **Train quiet standing first, then introduce pushes.** Use a fresh quiet
   policy for the new reference and gain map. Require 30-second no-push
   retention before continuing from that checkpoint into recovery with
   5–15 N torso pulses of 100 ms. Use the existing recovery task for the
   second phase. The quiet task explicitly zeros pushes in its trainer and
   does not run recovery termination rules. Preserve the quiet checkpoint
   and evaluate both phases on the same no-push starts before promotion.

## Acceptance before export

- All five hardware starts complete 10 seconds in the validated twin. Record
  per-joint commanded and effective gains and require load-bearing mean gains
  of at least 100 N·m/rad and at most 5° absolute joint tracking error.
- Compare 30-second no-push retention and light-push recovery on fixed
  held-out starts. Record physical falls and task-rule exits separately.
- Check at least +1° of clearance at the exported reference against the
  active workspace profile. Pass export parity and a mock rehearsal.

The twin correction depends on T1 and review of the proposed P5/P4 references.
T6 and E3 determine the final handover and IMU settings. Hardware validation
and the export checks apply to any candidate from the provisional run.
