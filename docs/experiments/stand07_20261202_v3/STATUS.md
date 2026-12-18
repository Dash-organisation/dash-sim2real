# STAND-07 handover and start randomization pilot

This 8M-step pilot uses the conservative STAND-07 optimizer and push
curriculum, with the same 44,236,800-step STAND-06 checkpoint as parent.

Each reset samples the pelvis table within ±20 mm of the forward stance.
The checked-in table ends at +80 mm in the original standing coordinates.
The reset builder uses the same continuation solver to generate the full
window around the forward stance. It adds independent ±1° motor angles,
closes the linkages with those angles fixed, and places both feet on the
floor. Each motor starts at an independent ±0.05 rad/s, with the passive
velocities projected through the loop Jacobian.

The episodes use ±1° joint-zero error on cams and thighs and ±0.5° on
abductions. The same error applies to observations and commands throughout
the episode. Each reset draws one global mass multiplier in [0.95, 1.05]
and one whole-robot CoM offset in x in [−15, +15] mm. These draws remain
paired with the settled pose.

The reset builder runs native MuJoCo for 0.5 s with the torso free and the
fixed MIT frame sent by the daemon at handover. The daemon sends this frame
for one tick after its SET_POS hold. The simulation extends the known MIT
law to the requested duration. The policy starts from the resulting state,
with the last torque and the command history primed from the hold.

The train, probe and test banks use separate random seeds. The fixed
push-ladder evaluation uses held-out handovers, including its 0 N group.
The original no-push gate still uses the matched STAND-06 reset bank.
[Reset builder](../../../BalanceRL/tools/build_handover_bank.py)

The bank contains 512 training starts, 96 probe starts and 96 held-out
starts. All 704 completed the handover with a finite state and an upright
torso. The highest final torso tilt was 13.1°. The NPZ SHA-256 is
`e6c500889db05a1db1abe231d6157bb5c80e6453a7c3310372d9801d29afa48f`.

Izar accepted job `3273516`. The staged source archive SHA-256 is
`4df1a09b8b5041c0e6ba46577fc9446cbd3bfe7c821f2fac9db4d825ac7f49d8`.
The job log is `stand07-v3-3273516.out`. All 25 targeted tests passed.
The local smoke run loaded the parent, completed a finite PPO update
with pushes, and exercised the held-out handover evaluation.

## Result

Izar job `3273516` completed 8,017,920 steps on 2 December at 17:46 Zurich
time with exit code 0. Training stayed at the opening 5–15 N stage, and
the checkpoint keeper retained the STAND-06 parent.

| Matched evaluation | Parent | v3 final |
| --- | ---: | ---: |
| 30 s no-push completion on the original STAND-06 resets | 87/96 | 25/96 |
| 30 s no-push completion with randomized handover | 13/16 | 12/16 |
| Push recovery and full episode completion after randomized handover | 47/96 | 2/96 |
| Strict final hold after a push | 40/96 | 0/96 |
| Recorded falls in pushed trials | 1/96 | 1/96 |
| Pushed trials stopped by task rules while upright | 48/96 | 93/96 |
