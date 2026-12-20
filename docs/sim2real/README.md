# Sim-to-real: state, open gaps and journals

This folder records the deployment of the standing policies on DASH-01, from 17 November to 16 December 2026. The journals and analyses are written in French. Each one ends with an English summary, except the status review of 30 November.

## Current state (16 December 2026)

- **Standing with a policy works, but not reliably.** On 9 December, the STAND-08 policy stood for the full 20 s once, untouched and with the harness slack (run S8). In two other runs (S11, S12) the robot was untouched and stable for 13 s, until the safety check on the loop rate stopped it. In the other five 20 s runs the robot fell or was held by hand, and it switched off during the last one, probably because of a low battery (not proven).
- **Raising the minimum gains of the cams seems to help.** On 16 December, three 20 s runs were done while the robot was disturbed. It was calm 35 % and 48 % of the time with the higher gains, and 14 % with the original ones. Stiffness and damping changed together and the disturbances were not measured, so the cause is not established.
- **The control loop is too slow.** It runs at 91 to 95 Hz with the policy instead of 100 Hz, close to the 90 Hz limit that stops a run. On the afternoon of 16 December, this limit stopped 9 of 17 launches.
- **The cams move mechanically**, so the real start pose can differ from what the encoders report. The play has not been measured.

## Open gaps between the robot and the simulation

The numbers come from the [analysis of 2 December](analysis/2026-12-02_analysis_sim2real-gaps.md), which explains each gap and the tests T1 to T5.

| Gap | Last known status |
| --- | --- |
| **E1.** At the same joint angles, the torso is about 3° further back in the simulation than on the robot (30 November) | Open. The joint zeros alone do not explain it (6 December). On 7 December, a kinematic check on the measured model at the encoder angles P5 gave a gap of +0.8° ([STAND-08 status](https://github.com/Dash-organisation/dash-reports/blob/main/docs/experiments/stand08_20261207/STATUS.md)). Next: test T1, an inclinometer on each leg segment |
| **E2.** The load is shared differently: the cams carry it in the simulation, the thighs on the robot | Open, to check again once E1 is corrected |
| **E3.** The IMU reads −3.6° when the torso is level | The IMU was recalibrated on 9 December. Not confirmed: whether the calibration was complete |
| **E4.** The gyroscope has a bias of about 1 °/s | No later measurement in the journals |
| **E5.** The loop does not reach 100 Hz | Open. A faster Raspberry Pi is proposed (9 December, §6.1) |
| **E6.** The conversion of the gains was never checked with a known mass | Not done |
| **E7.** The two soles of the model differ by 1.2° | Open |
| **E8.** The start pose is rejected by the workspace profiles of the repo | The profile used on the Pi accepts it and is saved in `logs/2026-12-09_runs/` |
| **E9.** A run can end while the robot stays in POLICY mode | Still open on 6 December |
| **E10.** How to hand over from position hold to the policy | Not decided |

Two other points are open:

- **Set ref** (restoring the joint zeros at power-up) is in use, but its validation over five power cycles is not done. The procedure is in [`controller/fixed_gait/webui/README.md`](../../controller/fixed_gait/webui/README.md).
- The start pose changes between two placements of the robot at the same joint angles: 4.7° of torso pitch on 6 December. Test T6 (6 December) is meant to measure this.

The last journals list the next steps: [9 December, §8](journal/2026-12-09_journal.md) and [16 December, §6](journal/2026-12-16_journal.md).

## Documents

| Date | Type | Content |
| --- | --- | --- |
| 2026-11-17 | [journal](journal/2026-11-17_journal.md) | First deployment, runs 1 to 4: three input errors fixed, loop at 60 then 76 Hz |
| 2026-11-17 | [analysis](analysis/2026-11-17_analysis_motor-noise.md) | Motor noise in runs 3 and 4: current ripple in the cams, not a current limit |
| 2026-11-18 | [analysis](analysis/2026-11-18_analysis_plan-b-policy-process.md) | Plan B: the policy runs in its own process |
| 2026-11-20 | [journal](journal/2026-11-20_journal.md) | Plans B and C, runs 5 to 9: 100 Hz from the terminal, the robot tips forward |
| 2026-11-20 | [analysis](analysis/2026-11-20_analysis_plan-c-raw-can.md) | Plan C: faster CAN reading with a raw socket |
| 2026-11-24 | [journal](journal/2026-11-24_journal.md) | Test of the damping gain: the whistle comes from the force-control mode of the drives |
| 2026-11-24 | [analysis](analysis/2026-11-24_analysis_kd-test.md) | Plan of that test, kept for its results on the damping gain in runs 5 to 9 and in simulation (§2) |
| 2026-11-25 | [journal](journal/2026-11-25_journal.md) | Bench with one free cam: the oscillation does not need the leg |
| 2026-11-30 | [journal](journal/2026-11-30_journal.md) | Lower current-loop gains, measured centre of mass, robot standing with fixed gains in force-control mode |
| 2026-11-30 | [analysis](analysis/2026-11-30_analysis_status-review.md) | Status review of 30 November |
| 2026-12-02 | [journal](journal/2026-12-02_journal.md) | New Home pose, first STAND-06 runs, zeros of the drives after a power cycle |
| 2026-12-02 | [analysis](analysis/2026-12-02_analysis_sim2real-gaps.md) | Every link between simulation and robot, gaps E1 to E10. Read it before training a standing policy |
| 2026-12-06 | [journal](journal/2026-12-06_journal.md) | Set ref in use, Home moved to +70 mm, six STAND-06 runs |
| 2026-12-06 | [analysis](analysis/2026-12-06_analysis_stand06-on-robot.md) | Why STAND-06 falls on the robot, with the training changes proposed |
| 2026-12-09 | [journal](journal/2026-12-09_journal.md) | STAND-08 stands for 20 s untouched; slow Raspberry Pi and moving cams |
| 2026-12-16 | [journal](journal/2026-12-16_journal.md) | STAND-08 with higher minimum gains on the cams |

The procedure to test the drives again after a change of settings is in [`docs/howto/retest_cubemars.md`](../howto/retest_cubemars.md) (in French).

## Logs

`logs/<date>_<topic>/` holds the analysis, the figures and the small data files of each session. Folders of the same name in [`dash-reports/sim2real-logs/`](https://github.com/Dash-organisation/dash-reports/tree/main/sim2real-logs) hold the raw data that is in git. The videos of 6 and 9 December and the audio recordings are not in the repositories. File names often carry the clock of the Raspberry Pi, which is wrong (August 2026).

## Adding a document

- Journal of a session: `journal/YYYY-MM-DD_journal.md`
- Analysis of one question: `analysis/YYYY-MM-DD_analysis_<topic>.md`
- Data of a session: `logs/YYYY-MM-DD_<topic>/`, with the raw data under the same name in `dash-reports/sim2real-logs/`

Add a line to the table above, and update the current state and the gaps when they change.

## Old file names

The files were renamed on 18 December 2026. Older texts use the previous names: `DASH01_journal_2026-12-09.md` is now `journal/2026-12-09_journal.md`, and `Logs/DASH01_runs_2026-12-09/` is now `logs/2026-12-09_runs/`. Some topics were translated: `banc_came` is `cam-bench`, `banc_courant` is `current-loop-bench`, `bassin` is `pelvis`. The finished plans (`DASH01_plan_*.md`) were removed. They are in the tag [`pre-cleanup-2026-12-18`](https://github.com/Dash-organisation/dash-sim2real/tree/pre-cleanup-2026-12-18/docs/sim2real), except the plan for Set ref, which is in [`stand08-robot-2026-12-09`](https://github.com/Dash-organisation/dash-sim2real/blob/stand08-robot-2026-12-09/docs/sim2real/DASH01_plan_boot_zero_restore_2026-12-02.md).
