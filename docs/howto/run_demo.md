# Run the standing demo

DASH-01 stands on its feet for 20 s with the STAND-08 policy, started from a terminal. This page is the full procedure. The [README](../../README.md#2-run-the-demo) has the short version.

The robot does not stand reliably yet. On 9 December, it stood untouched in three of eight 20 s launches, and only one of the three lasted the full 20 s. Expect to repeat the run, and keep the harness attached.

You need two people: one at the computer, one next to the robot with a hand on the E-STOP.

## 1. Prepare the robot

1. **Charge the battery to 50–51 V**, never above 52 V, then unplug the charger ([`docs/hardware/README.md`](../hardware/README.md)). Note the voltage. On 9 December the robot switched off during a run, probably because the battery was low.
2. Check that the cams and the connectors are tight.
3. Put the robot on the calibration jig, with the harness attached, and switch it on.
4. Keep the physical E-STOP within reach.

## 2. Connect and deploy

Connect your computer to the Wi-Fi network of the robot, `runningmachine`. The Raspberry Pi has no internet. Its address is `192.168.4.1` and its user is `nemo`. The password is not in the repositories: ask Tim.

If the code has not changed since the last deployment, skip to section 3. Otherwise, from the root of this repo, on a Mac:

```bash
./controller/deploy_to_pi.sh --check   # lists what would change on the Pi, writes nothing
./controller/deploy_to_pi.sh           # asks before copying, then before restarting
```

The script copies the committed files of `controller/` to `~/running_robot/robot/` on the Pi. Restarting the service releases the motors, so the robot must be supported. Details and rollback: [`controller/README.md`](../../controller/README.md#deploying-to-the-robots-pi).

After a deployment, add a line to [`CHANGELOG.md`](../../CHANGELOG.md) and tag the commit `robot-YYYY-MM-DD-<n>`.

The script uses the macOS command `md5 -q`, so its last check fails on Linux.

## 3. Calibrate in the web interface

Open <http://192.168.4.1:8080/>.

1. With the robot on the jig and the motors released, press **🎯 Set ref**, read the residuals, then press **Apply**. Do this after every power-up, and after the physical E-STOP, because both cut the 48 V. If Set ref is refused, follow the wizard ([web interface README](../../controller/fixed_gait/webui/README.md#why-the-calibration-wizard-exists)).
2. Check that **MIT hold** is not ticked in the manual panel. A standing run is refused while it is on. To turn it off, release the motors first.
3. In the *Gyro calibration* panel, check that the pitch and the roll follow the torso. If the IMU has moved on the robot, calibrate it again.
4. Remove the jig and hang the robot in the harness, feet off the ground.
5. Close the page on every device. An open page slows down the control loop and keeps control of the robot for 15 s after the last click.

## 4. Run the policy

**Terminal B, for the emergency stop.** Type this command without pressing Enter, and send it if you need it:

```bash
curl -X POST http://192.168.4.1:8081/api/estop
```

**Terminal A:**

```bash
ssh nemo@192.168.4.1
cd ~/running_robot/robot
sudo systemctl stop runningrobot-ui        # the web page only

python3 tools/policy_cli.py status         # expected: mode LIMP, estop False, six positions
python3 tools/policy_cli.py pose stand08_kpcam200_kdcam1.npz
```

Never stop `runningrobot-webui`. It is the program that drives the motors and runs the safety checks, and `policy_cli.py` only sends it requests.

Wait for `arrived (every joint within 0.5 deg)`. The motors now hold the start pose. Lower the robot until its feet are flat on the ground, and leave the harness attached but slack. Then read the torso angles:

```bash
curl -s http://127.0.0.1:8081/api/sensors | python3 -c "import json,sys; v=json.load(sys.stdin)['values']; print('pitch', v['pitch'], 'roll', v['roll'])"
```

Aim for a pitch between −1° and +1° (positive means leaning forward) and a roll under 2°. If the pitch is outside this range, lift the robot and put it down again. On 9 December, the robot left its balance when it started at −2.5° and at +3.5°.

```bash
python3 tools/policy_cli.py run stand08_kpcam200_kdcam1.npz --standing --allow-uncalibrated-thermal --seconds 20
```

Answer `y` to the question. The terminal prints the elapsed time and the loop rate every second.

When the run ends normally, the motors hold the last pose. For another run, lift the robot with the harness and start again from `pose`. To finish, take the weight of the robot with the harness, then:

```bash
python3 tools/policy_cli.py limp           # releases every motor, answer y
sudo systemctl start runningrobot-ui       # the web page is back
```

## 5. Read the result

A run is a success when the robot stands for the 20 s, the harness is slack and nobody touches the robot. `policy_cli.py` does not know whether someone held it, so film the run.

The summary at the end shows:

| Line | Meaning |
| --- | --- |
| `saved` | name of the log file |
| `ended` | why the run stopped. `max run time 20 s reached` is the normal end |
| `rate` | mean rate of the loop. The December runs had 91 to 95 Hz when they were not cut |
| `criterion` | about the loop rate only (at least 99 Hz). `not met` is the usual result with the Raspberry Pi 3B, even when the robot stands |

The logs are in `fixed_gait/webui/data/policyruns/` on the Pi. From your computer:

```bash
scp "nemo@192.168.4.1:running_robot/robot/fixed_gait/webui/data/policyruns/policyrun_*stand08*" .
```

The clock of the Pi is wrong, so the dates in the file names are too (August 2026 for the runs of December). Write down the real time and what you saw in a journal ([where to put it](../sim2real/README.md#adding-a-document)).

## Choosing the policy file

Both files hold the same neural network. Only the minimum gains of the cams differ.

| File | Minimum cam gains (kp, kd) | Results on the robot |
| --- | --- | --- |
| `stand08_kpcam200_kdcam1.npz` | 200 N·m/rad, 1 N·m·s/rad | 16 December: two launches, both reached 20 s while the robot was disturbed. Calm 35 % and 48 % of the time |
| `stand08_planted_hold_s2_best_3284663.npz` | 125 N·m/rad, 0.2 N·m·s/rad | 9 December: the only run of 20 s without any contact (S8). 16 December: 14 % of calm time in the disturbed run used for the comparison |

This page uses the first file because the robot settled better after a disturbance. Two runs are not enough to prove that it is the better choice, and it has not been run without disturbances. To use the other one, change the name in both `pose` and `run`. Details: journals of [9 December](../sim2real/journal/2026-12-09_journal.md) and [16 December](../sim2real/journal/2026-12-16_journal.md).

## Options of `run`

| Option | Meaning |
| --- | --- |
| `--standing` | The robot is on its feet. The policy starts directly from the pose |
| `--hung` | The robot hangs, feet off the ground. **Never use it with the feet on the ground:** the legs first move with a stiffness of 40 N·m/rad, which cannot carry the robot |
| `--seconds 20` | Duration, 10 s by default and 20 s at most |
| `--allow-uncalibrated-thermal` | See below |
| `--takeover` | Takes control when another client still has it |
| `--no-worker` | Runs the policy inside the main program, for comparison only |

`--standing` or `--hung` is required.

**`--allow-uncalibrated-thermal`.** The daemon estimates the temperature of the motor windings, but the parameters of this estimate were never measured on our motors. Without the option, the run is refused. It is acceptable for runs of 20 s, because the limit of 80 °C on the temperature reported by the drives stays active: these temperatures stayed at or below 56 °C in the long runs of December. Between runs, check them in the *Telemetry* panel. Measure the thermal parameters before any longer run ([`controller/deploy/README.md`](../../controller/deploy/README.md)).

## Stopping a run

| Action | Effect in a standing run |
| --- | --- |
| Ctrl+C once | The policy stops and the motors hold the current pose. If the torso leans by 10° or more, they are released |
| Ctrl+C twice | The motors are released at once: the robot drops into the harness |
| Terminal or Wi-Fi lost | Same as one Ctrl+C, after 1.5 s |
| `curl` command, or `policy_cli.py estop` | The motors are released at once |
| Physical E-STOP | Cuts the 48 V |

To clear an E-STOP sent by software: `curl -X POST http://192.168.4.1:8081/api/estop/clear`, then start again from `pose`. After the physical E-STOP, start again from section 3.

## When something goes wrong

| What you see | What to do |
| --- | --- |
| `the control loop is running at 89 Hz, not 100` | The rate guard stopped the run: the loop fell below 90 Hz over 100 steps. The robot holds its pose. Check that the web page is closed everywhere and that `runningrobot-ui` is stopped, lift the robot with the harness, then start again from `pose`. This is common with the Raspberry Pi 3B: it stopped 9 of 17 launches on 16 December. Do not lower the limit, because the policy was trained at 100 Hz |
| `another client is controlling the robot` | Close the web page and wait 15 s, or add `--takeover` |
| `the robot is in LIMP, not MANUAL` | Run `pose` first |
| `a standing start goes from the SET_POS hold` | MIT hold is on. Start `runningrobot-ui`, release the motors and untick it |
| `... deg from the policy's start pose` | A joint is more than 1° away from the start pose. Run `pose` again |
| `the IMU mount rotation has not been calibrated` | Calibrate the IMU in the *Gyro calibration* panel |
| `... from the safe-workspace edge` | The active workspace profile is not the right one. Load `xshape_sans_protege_genoux`, the profile used on 9 and 16 December, in the *Safe workspace* panel |
| `the approach did not converge` | Seen with a start declared as hung. On its feet, the robot needs `--standing` |
| `telemetry stale by ... ms` | No message from the motors for more than 50 ms. The motors were released. The cause is not known. Check that the page is closed, then start again from `pose` |
| The robot switches off | Check the battery voltage and the alarms in the DALY app, then the connectors |
