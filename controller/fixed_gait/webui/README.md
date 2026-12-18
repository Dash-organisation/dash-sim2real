# DASH-01 web control interface

One Flask app, served **on the robot's Raspberry Pi**, reachable from any phone/laptop on the
robot's WiFi hotspot. No internet needed at runtime — every asset is served locally.

```
python controller/fixed_gait/webui/server.py          # real robot (socketcan can0/can1)
python controller/fixed_gait/webui/server.py --mock   # simulated motors — try the UI on any machine
python controller/fixed_gait/webui/server.py --port 8080 --host 0.0.0.0
```

Then browse to `http://<robot-ip>:8080/` (on the hotspot, the Pi's own address).

What it does (one page):

| Panel | Function |
|---|---|
| Telemetry | live raw/normalized position, current, temperature per motor + strip charts |
| Sense HAT (B) | live 9-DOF IMU (attitude horizon, accel/gyro/mag), air temperature/humidity/pressure, ambient light/colour, 4 analog inputs, and the **gyro calibration** (upright reference, gyro zero, a four-tilt axis sequence with flips, a still-robot noise recorder, 3D frame view) — see below |
| Calibration wizard | **blocks all motion after boot** until zero pose + direction check are done |
| Manual control | per-actuator slider that **tracks the live motor position** (grab to jog) + exact-angle box; **🏠 Home** slowly drives both legs to the **standing pose**, in the active hold law (SET_POS or MIT): since 2026-12-02 this is `HOME_POSE_DEG` (`controller/deploy/stand_pose.py`), since 2026-12-06 the equilibrium found on the robot with the pelvis slider in the zero-reference frame (abd −25°, cam +51.47° / +51.25°, thigh +9.55° / +9.28°, left / right; +70 mm on the pelvis table, stable in SET_POS and MIT; the 2026-11-30 Home, +78 mm, was in the old hand-posed zero). The model's standing pose `STAND_POSE_DEG` (cam +55.47° / +55.25°, thigh +17.11° / +16.84°, from `tools/solve_stand_pose.py`) is no longer where Home goes: it stays the calibration's zero pose, the `deploy_map.json` reference and the pelvis slider's 0 mm. The joint trims, the standing hold and ⚖ Balance follow Home's pose and **⌖ Centre** parks both legs where the safe workspace leaves the most room in every direction (the largest inscribed box — the pose to excite from); per-actuator sine (start↔stop **preset to 70% of the safe range**, frequency); workspace-override checkbox |
| ⚖ Balance | manual panel, after 🏠 Home: IMU loop around the standing pose (`balance.py`) — pitch P+D shift the CoM along the soles and I levels the torso, roll P+D shift the CoM sideways; CoM fore/aft + lateral trims; Stop holds, a >15° tilt goes limp. Tested in `tools/balance_sim.py` (MuJoCo, measured SET_POS lag): survives zero errors ~0.75° (vs 0.5° without) and 49 N side pushes (vs 45), but no posture loop beats ~8 N/0.2 s fore-aft on 66 mm soles |
| ↔ Pelvis fore/aft | manual panel, after 🏠 Home (IMU mount calibrated): slides the pelvis ±80 mm over flat feet, both legs, from a table solved on the MuJoCo plant (`tools/twin/pelvis_lut.py` → `data/pelvis_lut.json`, refused if `deploy_map.json` changed since). The offsets are relative to the model's standing pose (`STAND_POSE_DEG` = 0 mm), not to Home: after 🏠 Home the robot is at +70 mm, the inactive slider shows that (`start_mm`) and the first move ramps from there. It starts from any table pose the commanded pose matches, as long as every measured joint is within 4° of it. **Back to 0 goes to the model pose, 70 mm behind Home** (model CoM ≈ 48 mm behind mid-sole). The daemon ramps it at 5 mm/s in the active hold law and freezes it (holds) on \|pitch\| > 15°, a cam/thigh current > 15 A or a stale IMU; Back to 0, Resume, Capture this point (`data/measurements/pelvis_*.json`). Shows the model's CoM on the soles and holding currents next to the measured ones. MIT hold gains are drive units (A/rad, A·s/rad) |
| Safe workspace | abduction bar + (cam, thigh) pixel editor — draw/erase/flood-fill, undo, save/export/import |
| Gait trajectory | hand-**draw** a path, or **teach** by backdriving (record takes), smooth + save |
| Digital twin | the init-pose MJCF (kneeling) rendered in the browser (WebGL), posed live from the six motors — backdrive the robot and the twin follows; also plays the gait preview, and a policy's dry run |
| Playback | position or torque-capped current mode, speed (period) + left/right dephasing live |
| E-STOP | header button (hotkey: Space) — streams zero current, latches until cleared |

## Why the calibration wizard exists

After a 48 V power cycle the CubeMars drives cannot be trusted where they say they are: the
AKE90-8 (cam, thigh) come back exact only **modulo 45°** (one rotor turn; measured 2026-12-02,
`docs/sim2real/journal/2026-12-02_journal.md` §8), and the direction is re-checked by hand. The app
therefore refuses any motion until you either do the wizard:

1. put the robot **standing in its calibration setup** and press *Set zero* (motors are limp), then
2. backdrive each joint in its positive direction and *Confirm* (or *Flip*) its sign;

or, robot on the jig, press **🎯 Set ref** (below).

Everything the app stores (workspaces, gaits, zero) is in this **normalized frame**
(`norm = sign · (raw − offset)`), so recordings survive reboots.

**The zero is captured standing (since 2026-11-17).** Normalized 0° is still the init pose
(kneeling, hips against their outward stops, `dash01_homing_v8` qpos 0) — that frame did not move,
so workspaces, gaits, `fk_lut`, `STAND_POSE_DEG` and `deploy_map.json` are all still valid. What
changed is the pose *Set zero* records: the standing pose the policy starts from,
`calibration.ZERO_POSE_DEG` = `STAND_POSE_DEG` (abd −25°, cam +55.47° / +55.25°, thigh +17.11° /
+16.84°, left / right), which is the MJCF v8 xshape qpos0 = 0 rad in the policy's model. So
`offset = raw − sign · ZERO_POSE_DEG`, recomputed from the captured raw when a sign is flipped. Each
`calibration.json` stores the pose it was captured in (`zero_pose_deg`); a file without it is an
old kneeling capture and is read as one (the summary says "zeroed KNEELING"), and a single-joint
📍 Zero is refused on it — redo the full zero standing. **Never capture kneeling any more**: the
app would read every joint ~25–55° off and Home would drive the robot there. Legacy files from
`calibrate_workspace.py` are converted on import using the zero captured in their session
(`z` key) — files without a stored zero cannot be normalized and are refused.

After a **server** restart the calibration is restored from disk with a warning banner: it is only
valid if the motors were NOT power-cycled in between. Re-zero (or Set ref) when unsure — it never
invalidates saved data.

### 🎯 Set ref: restore the zero from the jig (`bootref.py`, 2026-12-03)

Since the drives only lose whole 45° sectors, a jig that holds the robot within ±5° (at the motor)
of a reference pose is enough to find the exact zero again.

**Reference, once** (redo it after a motor, board, firmware or jig change):
1. Robot on the jig (set with the protractor to `STAND_POSE_DEG`), full wizard on the jig: *Set
   zero*, then every direction confirmed, *Finish calibration*.
2. Open *Capture zero reference — once* under the wizard, type a note (jig, firmware…) and press
   *💾 Capture zero reference* (motors limp, robot still). It writes `data/boot_reference.json`; the
   previous reference is copied, dated, to `data/boot_reference/`.

**Validation still to do** (operator present; not done as of 2026-12-06): calibrate carefully on the jig with the
wizard, then five times: cut the 48 V, move the legs, put the jig back, power up, press Set ref, and compare with a
wizard calibration made right after. The difference must stay under 0.5° per joint, `check_stance` must pass and
Home must work.

**At every power-up**: robot back on the jig, motors limp, press **🎯 Set ref — every power-up (robot on the jig)**
(step 1 of the wizard, or next to *Re-zero* when a calibration was restored from disk). It reads
the motors for 1 s and shows, per motor, `k` (45° sectors lost), `r` (the residual, the jig's own
error) and the restored pose. *Apply* restores the calibration, complete at once
(`BOOTREF_REQUIRE_DIRECTION_CHECK = False` since 2026-12-06; with `True` you confirm each direction
in step 2, and flipping a sign away from the reference cancels Set ref). Once complete, the jig can be removed: the drives count
turns while powered.

Refused (nothing written, do the wizard) when: no reference; not LIMP; a motor silent, moving
(std ≥ 0.2°) or reporting a drive error; a different bus/ID than the reference; cam/thigh residual
`|r|` > 15°; abd deviation > 4° (the AK60-39 is not sector-corrected); a restored pose outside the
joint's hard range. Per-joint 📍 Zero is refused on a Set ref calibration. Every capture, restore
and refusal is in the black box (`bootref.capture`, `calib.bootref_restore`, `bootref.refused`).
API: `GET /api/bootref`, `POST /api/bootref/capture {note}`, `/api/bootref/preview` (writes
nothing), `/api/bootref/restore` (409 + reasons when refused).

## The digital twin (2026-09-21)

The panel draws `dash-01CAD/homing/dash01_homing_v7/dash01_homing_v7.xml` (its README has the
pose, the joint table and what is still on the previous robot), the CAD exported in
the **init pose (kneeling) = normalized 0°**. So the joint map has no offsets, only a sign per
motor: `qpos = radians(sign · norm°)`. The drives are zeroed standing, but that capture records the
standing pose's normalized angles, so this map is unchanged; a joint with no reading, and the whole
robot before the first zero, are drawn at the standing zero pose. Publish (or re-publish after a CAD change) from the desktop,
then copy to the Pi:

```
python controller/fixed_gait/webui/tools/build_twin.py        # -> static/twin/ (torso decimated, 7 MB)
git add controller/fixed_gait/webui/static/twin && git commit -m "twin: ..."
./controller/deploy_to_pi.sh                                   # on the Pi controller/ is ~/running_robot/robot/
```

* **Parsed in the browser** (`static/twin3d.js`, no libraries): the XML is copied verbatim.
* **Signs** are derived from the wizard's convention (thigh + forward, cam + crank down, abduction
  + outward, both legs) and the MJCF axes: L abd/cam/thigh = +1/+1/−1, R = −1/−1/+1 (the right
  sagittal axes are −y). `tests/test_twinmap.py` re-derives them from the published XML. They
  can be overridden in the panel (`data/twin_map.json`, display only).
* **The loops.** Two four-bars per leg, read from the MJCF's `<equality><connect site1 site2>`:
  the knee (cam → pushrod → tibia) and, hanging off it, the achilles (thigh → achilles → foot).
  They are solved in that order, each in closed form on the branch the CAD was assembled in; all
  four pins coincide at qpos 0. Homing sits near the knee's full stretch (the thigh alone can only
  swing ~4° backward), so a zero that is a few degrees off can ask for a pose that doesn't exist.
  The leg then turns orange and draws its closest pose, and the worst gap of its two loops is
  shown under the canvas.
* **The base follows the IMU** (pitch and roll from the attitude filter; yaw stays 0 because it
  drifts). It turns about the torso origin, which never moves, so the robot can only rotate
  against the fixed yellow world marker (level ring, plumb line, a ring at foot level) and the
  world triad; paler axes turn with the body. Needs a calibrated mount without a conflict, and
  can be switched off in the panel.
* **Three sources, in this order:** the gait preview (an explicit toggle, so it wins), then a
  **dry run**, then live telemetry. The line under the canvas names whichever is on screen.
* **A dry run moves it** (2026-09-23). A dress rehearsal runs the whole control law against a mock
  bus, so the robot stays limp and the live telemetry underneath is a still picture — the log tail
  used to be the only evidence it produced. `run_policy.py --pose-file` now publishes the
  **commanded** joint angles as JSON at 20 Hz, the server passes it on every rehearsal, and the
  panel polls `/api/policy/rehearse/pose` at 10 Hz and hands them here. What you see is the pose
  the policy is *asking for*, not what the mock drives report: the mock plant is a first-order lag
  with noise, the command is the thing under test. Nothing is energised; the base tilt is still the
  real IMU's. The poll self-schedules (a slow link lowers the frame rate instead of queueing
  requests), the pose is dropped once it is a second old, and the runner removes the file when the
  run ends. Off with **drive the digital twin** in the rehearsal row.

## The FK lookup table (workspace EE paths)

No longer drawn by the UI (the twin replaced the 2D linkage view); the server still uses it for
the gait files' `ee_path`. `fk_lut.npz` is generated **on the desktop** (needs mujoco, the Pi doesn't have it):

```
python mujoco/dash01/gen_fk_lut.py --check
```

It Newton-solves the closed 4-bar at every (cam, thigh) grid cell via
`mujoco/dash01/plot_reachability.py` and stores all linkage node positions. The Pi only
bilinearly interpolates it. After loading/importing a workspace, press **“verify FK map
(sign + offset)”** in the EE panel once: per side and per sign combination it FITS the offset
that lands the workspace band on the LUT assembly band (thin diagonal ⇒ sharp fit) and enables
the EE display per leg only when the winner is decisive.

> **Two zero poses — resolved (2026-07-11).** The robot's captured zero pose is NOT the model's
> qpos-0 pose, so the map is `model° = sign·norm° + offset°` per side. Two facts, both verified
> against recorded data:
> 1. **The cam is a crank.** The 4-bar assembles at EVERY cam angle (checked by sweeping loop
>    closure over the full circle); the MJCF's ±86° cam range is a CAD guess. The LUT is now
>    generated over cam ∈ [−90°, +270°] (`gen_fk_lut.py` default), which is why the old sign-only
>    verify failed (17% coverage): most of the real ~245° cam travel fell off the old grid.
> 2. **The captured zero sits far from model zero.** The zero pose is taken with the leg
>    near-extended — exactly the 4-bar dead-center, where big cam rotations barely move the leg —
>    so the captured cam zero is unrepeatable and lands far from model cam 0 (fitted ≈ +135° on
>    `joint_limits.npz`, both legs consistent, coverage 1.00 vs ≤0.95 for wrong signs). The EE
>    panel shows both: ○ = calibrated zero, ◆ = URDF/model zero.
>
> All recordings map onto the same model window (cam ≈ [−64°, +183°]) — that window is the real
> hard-stop travel expressed in model coordinates. `data/model_map.json` stores signs + offsets
> and can still be hand-edited / force-enabled in the UI.

## Drive control loops (read off the motor driver boards, 2026-08-04)

This app closes **no** control loop. `canio` speaks CubeMars servo mode — `SET_POS` and
`SET_CURRENT` only — so the drives close everything with their own three cascaded loops. These are
their configured gains, recorded in `dynstore.DRIVE_GAINS` and shipped with every measurement run so
a capture is self-describing. They are **not settable from here** (no gain-write packet; use the
CubeMars tool), and editing the PID table in the UI changes nothing on the robot.

| group | motors | current kp / ki | speed kp / ki | position kp / ki / kd |
|---|---|---|---|---|
| left sagittal | `left.cam`, `left.thigh` | 0.1255 / 1704.8199 | 0.002 / 0.1 | 0.003 / 0 / 0 |
| right sagittal | `right.cam`, `right.thigh` | 0.2066 / 2544.6150 | 0.002 / 0.1 | 0.003 / 0 / 0 |
| abduction | `left.abd`, `right.abd` | 0.1190 / 2290.1199 | 0.002 / 0.06 | 0.009 / 0 / 0 |

"Thigh+Knee" on the driver board is a leg's **sagittal pair**: the knee is driven by the cam through
the pushrod, so cam and thigh share a board and a tune. Left and right current-loop gains differ
despite identical AKE90-8 motors — that is per-board autotuning against the real winding R/L, not an
asymmetry in the robot.

Two consequences worth remembering when reading identification data:

* **The position loop is P-only** (ki = kd = 0 on all six). A pure proportional loop droops under a
  constant load, so a joint holding against gravity settles *short* of its target by roughly
  (gravity torque / gain). That is a systematic bias in a quasi-static run, not noise.
* **Abduction is ~3x stiffer** than the sagittal axes (kp 0.009 vs 0.003), so it droops ~3x less.

## Sense HAT (B) — the sensor panel

The Waveshare **Sense HAT (B)** sits on the Pi's 40-pin header and answers on **I2C bus 1**. The
chips are read by background threads of their own (`sensehat.py`), never by the Flask handlers and
never by the CAN daemon — an I2C stall must not be able to delay a motor command.

**Two threads, split by timescale.** The IMU polls at `--imu-hz` (200 by default, matching the
control loop); the air/pressure/light/ADC chips run at 1-5 Hz on a second thread. That split is not
tidiness: those drivers spend nearly all their time *asleep* waiting for a conversion (the SHTC3
alone sleeps 15 ms), which inline cost the fast loop ~43 ms every second — about 8 missed ticks —
and capped it at ~192 Hz. Out of the way, the IMU thread holds **199.5 Hz**.

| Address | Chip | Published |
|---|---|---|
| 0x68 | ICM-20948 | accel (g), gyro (deg/s), die temperature; magnetometer via the AK09916 at 0x0C |
| 0x70 | SHTC3 | air temperature, relative humidity |
| 0x5C | LPS22HB | barometric pressure + its own die temperature |
| 0x29 | TCS34725 | ambient light (lux), correlated colour temperature, raw RGBC |
| 0x48 | ADS1015 | AIN0..AIN3, volts (one channel per tick) |

Measured on the robot (100 kHz I2C, at rest, DLPF cfg 3):

| | accel | gyro |
|---|---|---|
| range / resolution | ±4 g, 0.1221 mg/LSB | ±1000 dps, 0.0305 dps/LSB |
| 3 dB bandwidth | 50.4 Hz | 51.2 Hz |
| noise (RMS) | 1.8 mg (~218 µg/√Hz) | 0.08 dps (~0.0096 dps/√Hz) |
| bias | scale error −0.03% | turn-on ~1 dps; 0.011 dps/s in-run |

Quantisation sits ~15x below the noise floor on both, so widening the ranges costs nothing real if
footfall impacts start clipping ±4 g. Sensor ODR is 225 Hz (`SMPLRT_DIV` derived from `ODR_HZ`); an
accel+gyro burst costs 1.68 ms and the magnetometer ~1 ms, hence the mag's decimation to 25 Hz.
The panel publishes the rate the IMU thread actually achieves, not the one it was asked for.

```
python controller/fixed_gait/webui/sensehat.py          # CLI self-test: one live line per second
python controller/fixed_gait/webui/sensehat.py --mock   # synthetic values, no hardware
python controller/fixed_gait/webui/server.py --no-sensors   # do not touch I2C at all
```

Things worth knowing before trusting a number here:

* **Roll and pitch are absolute** (a 6-axis Madgwick filter references them to gravity); **yaw is
  gyro-integrated and drifts.** The magnetometer is deliberately *not* fused into the attitude —
  it sits centimetres from two brushless motors and the battery, so its heading is published as an
  advisory number only.
* **Values are in the IMU chip's own frame until the mount is calibrated** (below), and in robot
  body axes after. The HAT is bolted UNDER the robot — it reads gravity on chip −Z — so the two
  frames are nowhere near each other and the difference is not cosmetic.
* Missing HAT, missing `smbus2`, or I2C disabled → the panel shows the reason and the rest of the
  UI is unaffected. Per-chip failures are counted and shown, not silent.

### Gyro calibration — upright, zero, axes, noise

`mountcal.py` (the frame, persisted to `data/sensehat_mount.json`) and `sensehat.py` (the captures,
the sequence and the recorder); panel block "IMU mount & frame". Every step that moves the frame is
refused while ⚖ Balance runs on it.

**Step 1 — upright reference.** Hang the robot on the test rig in its upright pose and capture.
This measures the direction of gravity in chip axes, which fixes the tilt. It does *not* separate
accelerometer bias from mount misalignment — a robot tilted 1° and a sensor with a 17 mg cross-axis
bias read identically — and it does not need to: both are absorbed into the frame in which the
reference pose reads roll = pitch = 0. **The repeatability of that pose is the accuracy ceiling of
everything downstream.**

**Step 2 — zero gyro.** Averages the zero-rate offset for 1.5 s with the robot still, and refuses
if it moved (it says so rather than storing a bad bias). Redo it once the robot is warm.

**Step 3 — axes: the tilt sequence.** Gravity fixes only *two* of the three rotation DOF: rotation
about the vertical is invisible to an accelerometer at rest, and that is exactly the DOF separating
**pitch from roll**. Press ▶ Start, then tilt the robot **forward, left, right, backward**, 10–20°
each and back upright in between. Each tilt is **captured on its own** (both hands are on the
robot): back within 4° of upright arms the next step, and a tilt of ≥ 8° held with the gyro under
2°/s for 0.3 s starts the usual 1.5 s still average. Each tilt gives one direction — the horizontal
swing of the up-vector — and only the direction is used, never the angle.

Four tilts over-determine the heading, so they check themselves:

* forward and backward must point opposite ways, so must left and right (a pair that points the
  *same* way was tilted wrong, and is left out of the fit);
* the fore/aft pair must sit at a right angle to the left/right pair **on the right-handed side**.

The panel then shows the result as chip axes (`forward = chip −X …`) with the per-tilt fit
residuals, and two **flip** buttons that negate what a pair is taken to mean. A rotation cannot flip
one horizontal axis alone — that would be a mirror — so flipping *one* pair of a good calibration
shows a **conflict** instead of silently averaging it: the fore/aft pair then sets the frame alone,
and ⚖ Balance is refused until the pairs agree again (flip the other one too: the robot's front was
the other end). Any single tilt can be redone with its ↻ button.

A calibration from the old one-tilt procedure keeps working: it is loaded as a forward tilt and the
panel says it is an old capture until the sequence is run.

**Step 4 — noise.** ● Record while the robot stands still, ■ Stop & analyse: accel and gyro noise
(RMS and density, using the chip's DLPF noise bandwidth), what is left of the gyro zero, the 1 s
wander, and the pitch/roll jitter the ⚖ Balance loop steers on. The record is judged by the same
stillness gate as `tools/imu_bench.py` (both use `imunoise.py`) and a record where the robot moved
is flagged as motion, not noise. The raw record goes to `data/imu_noise/imu_noise_*.npz` (same keys
as `imu_bench --save`, plus pitch/roll).

The 3D view shows the base mesh, the body triad and the chip's own axes as the calibration places
them, plus the live measured up-vector — the visual check that the calibration says what you think
it does. The **digital twin** tilts its base by the same pitch and roll (see *The digital twin*).

**Changing the mount resets the attitude filter.** A filter's quaternion is expressed in the frame
it was integrated in and is meaningless the moment that frame moves — and a near-antipodal Madgwick
error sits on a saddle where the correction vanishes, so it never converges out on its own. Without
the reset, finishing the wizard left the attitude stuck ~165° wrong.

In `--mock` the HAT is simulated with a known mount; the mock-tools panel poses it (upright, tilt
forward / left / right / backward), and the sequence recovers the mount (`tests/test_mountcal.py`).

(The lever-arm compensation — IMU offset from the base centre, CAD or fitted by rocking — was
removed on 2026-09-21: it was never configured on the robot.)

## Black box (flight recorder) — `blackbox.py` / `blackbox_read.py`

On 2026-08-10 a joint destroyed itself and the investigation was impossible: the only telemetry
that existed was a 4096-sample RAM ring at 20 Hz, of which the HTTP API can only ever hand out the
last 512 (25.6 s), and nothing on disk. By the time anyone looked the window had rolled past.

Everything now lands in `data/blackbox/`, always on, in three tiers — because 200 Hz x 6 motors
streamed continuously is 35 kB/s, 3 GB/day, and that kills the SD card:

| tier | what | rate | file |
|---|---|---|---|
| A | continuous history, every field | 20 Hz | `A_<session>_<n>_<stamp>.bbseg` (rotated, budgeted) |
| B | the actual black box: the full-rate RAM ring dumped on a trigger, **pre-trigger history included** | 200 Hz, 40 s ring + 3 s tail | `B_<session>_<n>_<reason>.bbdump` |
| C | one JSON line per event, `fsync`ed, never deleted without archiving | — | `events.jsonl` |

Tier B triggers: every `_trip()`, e-stop, mode transition, a *warn*-level tracking error / speed /
temperature (below the trip thresholds, so the dump catches the approach and not only the fall),
any motor error code, any calibration or `dynstore` write, an encoder-origin jump, and the manual
"dump now" endpoint. A dump carries the calibration + drive gains + dynamics live at that instant,
with a content hash, so it is self-describing without external context.

**The control loop is not touched.** The 200 Hz thread only appends a tuple to a bounded deque (no
lock, ~2 us); a separate writer thread owns every file. A full queue **drops and counts**, and the
count is stamped into the next accepted record — a black box that lies about its own gaps is worse
than none. If the writer thread dies the robot keeps running and `state.blackbox.alive` goes false
in the UI.

**Time.** The Pi has no RTC and serves an AP with no guaranteed internet, so `t_wall` can be years
wrong. Every record carries `t_mono` (the primary base), `t_wall`, `wall_trusted`, a per-boot
`boot_id` and a per-run `session_id`. A `clock.step` event records the jump when NTP finally syncs,
so earlier stamps can be retro-corrected. **Power-off is inferred from the last heartbeat** (every
8 s) before a gap — the process that dies with the power cannot log its own death.

**Disk.** A global byte budget (default 1.2 GB, `--blackbox-budget-mb`) plus a free-space floor.
Oldest Tier A segments are deleted first; Tier B dumps and the event log are the evidence and go
last. Every deletion is logged. A full SD card can never stop the robot.

### Reading it back

```
python controller/fixed_gait/webui/blackbox_read.py --postmortem      # the five questions, answered
python controller/fixed_gait/webui/blackbox_read.py --list
python controller/fixed_gait/webui/blackbox_read.py --timeline 80
python controller/fixed_gait/webui/blackbox_read.py --dump B_xxx.bbdump --csv out.csv
```

`--postmortem` answers, from disk alone: when the Pi booted and when it last lost power; what
`pos_raw` was at the last zero capture versus now; commanded vs reported position per motor at
200 Hz for >= 10 s *before* a trip; which calibration / drive PID gains / dynamics were live at
that instant; and whether `pos_raw` ever moved while the robot was LIMP and untouched.

Over HTTP: `GET /api/blackbox/list`, `GET /api/blackbox/download?name=`,
`POST /api/blackbox/mark` (operator annotation — it lands on the same timeline) and
`POST /api/blackbox/dump`. Downloads are plain reads of append-only files, so they never block the
daemon.

### The pre-move guard

The 2026-08-10 damage was a full-authority absolute slew against a calibration whose raw origin had
moved underneath it. Four mechanisms now bound that, and **none of them adds a step to the normal
zero -> Home workflow** — homing straight after a capture is the correct operator action, because
the legs are limp and sagging and homing is what catches them:

a. **Hold before moving.** The first CAN command after leaving LIMP is `set_pos(pos_raw measured
   right now)`, held for 0.35 s. It never consults the offsets, so it is safe even against a
   completely wrong zero, and it stops the sag immediately.
b. **Raw-at-rest.** `pos_raw` is compared against the fingerprint captured at the last zero.
   Decisive when we cannot vouch for continuity ourselves — a calibration restored from disk and
   never re-captured in this process, i.e. after a power cycle, where the drives re-randomise their
   raw origin. Within a live session the continuity watchdog is used instead, because gravity sag
   legitimately moves the joints and must not be mistaken for an origin jump. Plus a range-sanity
   check that is decisive in every case: 678 deg on a +-88 deg axis is refused.
c. **A tighter tracking threshold while homing** (8 deg, not the 25 deg playback value): a slow
   guided slew should track well, so a stale zero shows up within the first few degrees.
d. **A per-joint travel budget** as the backstop: a guided move that has swept more than 1.3x the
   joint's own range without arriving is stopped. `left.cam` reached ~1.9 output turns on
   2026-08-10; this cuts it at ~0.6 of a turn whatever the calibration claims.

A refusal is latched, surfaced in `state.premove` with both raw poses, logged, and dumped.

### Tests

```
python -m pytest controller/fixed_gait/webui/tests -v
```

MockBus only, no hardware. The last test reproduces the 2026-08-10 incident shape end to end:
capture a zero, move the raw origin underneath the daemon (`MockBus.shift_origin`, which shifts the
reported *and* commanded frame while the shaft stays put and reports zero speed), command an
absolute move — and asserts the guard refuses it, the event carries both raw poses, the dump holds
>= 10 s of pre-trigger 200 Hz data, and `--postmortem` states what happened.

## Policy worker — the control law in its own process (plan B, 2026-11-18)

**Why.** 2026-11-17, `standing04_xshape_best` on the Pi 3B: `controller.step` takes 3.5 ms alone
and 9.2 ms inside the daemon, whose single interpreter also runs the 200 Hz IMU filter, the black
box, Flask and the uiproc stream under one GIL. The loop held 60–76 Hz instead of 100 and the
governor stopped every run on the rate guard.

**What.** For a bundle whose version is in `daemon.POLICY_WORKER_VERSIONS` (today `(3,)`), arming
starts `policy_worker.py` in its own process (`multiprocessing`, `spawn`), pinned to cores 2–3
where Linux allows it, with `OPENBLAS_NUM_THREADS=1`. The worker loads the bundle, times its own
`step` (that is the `step_ms` the arm-time check compares with `POLICY_WORKER_DEADLINE_MS`) and
waits. On each control tick the daemon:

1. measures, then **sends** observation N (pos, vel, tau, grav, gyro: 24 float64, no pickle);
2. does what does not need the answer: the run deadline, the rate count, the measured-pose
   workspace guard;
3. **waits** for command N in `conn.poll()` -- which releases the GIL -- at most 6 ms after the send;
4. carries on exactly as before: governor, workspace guard on the command, send, log.

Synchronous on purpose: the policy trained with 6–18 ms of actuator delay, and a "last tick's
command" pipeline would add a whole 10 ms tick on top. `ctrl.start` and the commands (`set_run`,
`set_speed`, `zero_heading`, the brake) go to the worker by name, still only from the CAN thread.

**Nothing that keeps the robot safe moved; the worker only adds stops** (each logs a
`policy.worker` black-box event with its cause):

| what | what the daemon does |
|---|---|
| answer past the deadline | re-uses the previous command for that tick; the late answer is discarded on the next one (by sequence number). **3 in a row: soft stop** |
| worker dead, exception in the law (`E` + its text), malformed or out-of-order answer | **hard stop** on that tick |
| worker does not start at arm time | **arm refused** with the reason -- no silent fallback to the in-process path |

The worker is stopped after the SET_POS hold / LIMP frame has gone out at the end of a run, on any
exit from POLICY mode, for an arm request that never became a run, and when the daemon's loop
exits. The CAN thread never waits for the process to exit (a reaper thread joins it).

**Where the tick goes.** Every run records, per control tick, `measure / ctrl / gov / ws / send / log
/ total / rtt / wstep` in ms. `policy.done` and the finished run carry p50/p90/max; the live status
carries p50/p90 over the last 200 ticks. For a worker run `ctrl` is send + wait, `wstep` is the
step as timed inside the worker, so `ctrl - wstep` is what the pipe and the GIL cost.

**Rolling back** without touching anything else: `POLICY_WORKER_VERSIONS = ()` in `daemon.py`
puts every bundle back in process; `"worker": false` in one arm request does it for that run.

**Measuring** (no CAN, no motors): `controller/tools/bench_policy_worker.py` simulates the 100 Hz
tick with Python threads competing for the GIL, in process vs. worker, at the daemon's 0.5 ms GIL
switch interval:

```
python3 controller/tools/bench_policy_worker.py                    # Mac
cd ~/running_robot/robot && taskset -c 0,1 python3 tools/bench_policy_worker.py \
    --bundle fixed_gait/webui/data/policies/standing04_xshape_best.npz --seconds 10   # Pi
```

Tests: `tests/test_policy_worker.py` (the process and the protocol, bit-exactness included) and
`tests/test_policy_worker_daemon.py` (a whole MockBus run; slow, killed and failing worker;
rollback); `tests/test_policy_timing.py` (the per-station timing).

## CAN access — raw socket (plan C, 2026-11-20)

The daemon reads and writes the two buses through `canio.RawCanBus`, a bare non-blocking
`AF_CAN`/`CAN_RAW` socket, instead of python-can's `can.Bus`. Measured on the Pi 3B (passive
reads, robot LIMP): a waiting frame cost **88 µs p50 / 245 µs p90** through python-can's
`bus.recv(timeout=0)`, against **8 / 39 µs** through the raw socket. With ~12 status frames per
10 ms tick that was ~1.6 ms of every tick under the GIL, before the control law. Sends skip
`can.Message` too, and they write the same bytes as python-can, byte for byte.

- **Rollback:** `server.py --can-backend python-can` (default `raw`, `canio.CANIO_BACKEND`). Nothing
  else changes.
- A refused frame (`ENOBUFS` when the TX queue is full, `EAGAIN`, a downed interface) takes the
  same path as before: `canio.send_errors()` and `send_stats()`, the daemon's hook, the backoff and
  `_can_watch`.
- Only the daemon (and `server.py`'s e-stop fallback) use it. The tools, `run_policy.py` and
  `thermal_calibrate.py` keep python-can: `open_buses()` defaults to `backend="python-can"`.
- Measure before and after any change to this path with `controller/tools/can_probe.py`, which
  only listens. It reports frames per tick, `tx_dropped`, each drive's status period and delay
  after a command, the per-frame read cost of each method (`--bench`), and the daemon's CPU per
  thread (`--threads`).

Tests: `tests/test_canio_raw.py` covers decoding and encoding against python-can's own socketcan
packer, a full TX queue, the switch and the fallback to mock. `tests/test_can_probe.py` covers the
probe's analysis.

## Install on the Pi (offline)

```
# on the desktop (internet):
pip download flask smbus2 -d wheels/
scp -r wheels nemo@<pi>:running_robot/

# on the Pi:
pip install -r requirements-rpi.txt          # if not already there (numpy, python-can)
pip install --no-index --find-links wheels/ flask smbus2
# smbus2 is pure Python, so if Raspberry Pi OS already ships it system-wide you can instead just
# drop it into the venv:  cp -r /usr/lib/python3/dist-packages/smbus2 .venv/lib/python3*/site-packages/
sudo ip link set can0 up type can bitrate 1000000
sudo ip link set can1 up type can bitrate 1000000
python controller/fixed_gait/webui/server.py
```

### Run at boot (two systemd units)

Bringing CAN up needs root (`CAP_NET_ADMIN`); the web UI does not. Splitting them keeps the
app running as the unprivileged `nemo` user, and keeps the interfaces up even if the app
restarts. **One** unit brings CAN up (root, oneshot), the **other** starts the UI (as `nemo`)
and waits for the first.

**1. CAN bring-up — `/etc/systemd/system/can-up.service`** (runs as root; no `User=`):

```
[Unit]
Description=Bring up CAN interfaces (can0/can1)
After=sys-subsystem-net-devices-can0.device

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/sbin/ip link set can0 up type can bitrate 1000000
ExecStart=/sbin/ip link set can1 up type can bitrate 1000000
ExecStart=/sbin/ip link set can0 txqueuelen 100
ExecStart=/sbin/ip link set can1 txqueuelen 100

[Install]
WantedBy=multi-user.target
```

`txqueuelen 100` (plan C, step 2) gives the TX queue headroom; each tick queues up to six frames
per bus in one burst. Applying it to a running interface needs no restart:
`sudo ip link set can0 txqueuelen 100`. Set on the robot on 2026-11-20 (live and in this unit).

**It is NOT what `can0`'s `tx_dropped` counts.** That counter keeps rising by ~2.4-3 per second
with the queue at 100 as it did at 10. And over 10 s the kernel's CAN core accepted 6 012 frames
(`/proc/net/can/stats`, TXF) while the two interfaces sent 6 013 (`tx_packets`). Every frame the
daemon sends goes out, and it has seen no send error. The count comes from the `mcp251xfd` driver
on `can0` only, with no matching frame from any program (`can1`: 0). Its cause is still open. Do
not read it as lost commands.

**2. Web UI — ship the unit that is in the repo**, `systemd/runningrobot-webui.service`. It is
version-controlled precisely because the only surviving record of 2026-08-10 was a terminal that
happened to still be open; a hand-started process has no journal and no restart.

```
sudo cp controller/fixed_gait/webui/systemd/runningrobot-webui.service /etc/systemd/system/
```

> On the current Pi the code lives in `~/running_robot/robot/`, not `controller/`, and the installed
> unit runs `robot/fixed_gait/webui/server.py`. The unit in the repo says `controller/...`: edit
> that path before copying it, or the service will not start. Code updates go through
> `./controller/deploy_to_pi.sh` (see [`controller/README.md`](../../README.md#deploying-to-the-robots-pi)).

It runs as `nemo`, waits for `can-up.service`, sets `PYTHONUNBUFFERED=1` so the journal never loses
the last lines before a crash, restarts always (bounded to 5 restarts / 60 s so a boot loop stays
down visibly instead of power-cycling the motors), and stops with `SIGINT` so `atexit` runs — that
is what streams 0 A to every motor and lets the black box write its clean `daemon.stop` record,
whose ABSENCE is how a postmortem infers a power cut.

Note `ExecStart` uses the venv's Python by absolute path — systemd runs no shell, so it won't
find `python` on `PATH` or activate a venv. Enable both:

```
sudo systemctl daemon-reload
sudo systemctl enable --now can-up.service runningrobot-webui.service
ip -details link show can0                     # confirm state UP, bitrate 1000000
systemctl status runningrobot-webui         # confirm active (running)
journalctl -u runningrobot-webui -f         # live logs
```

> Don't put `ip link set` in the webui unit's `ExecStartPre`: that step would run as `nemo` and
> fail with `RTNETLINK answers: Operation not permitted`. If you must keep it in one unit, run
> just that line elevated with the `+` prefix (`ExecStartPre=+-/sbin/ip link set can0 up …`).

## First hardware bring-up (in this order)

1. Legs held by hand: press **E-STOP**, verify motors are limp; clear it.
2. Unplug one motor: the app must flag it silent and refuse all motion.
3. Run the calibration wizard for real; sanity-check a normalized angle with a protractor.
4. Import yesterday's workspace (`fixed_gait/joint_limits_right_2.npz`) in the workspace panel.
5. Press *verify FK map (sign + offset)* — both legs should be decisive; the EE panels light up.
6. Small manual moves near zero with safety checks ON (override OFF). The sliders track the live
   position, so watch a joint follow your drag; then press **🏠 Home** and confirm all six slew
   back to zero at the (slow) home speed. Homing trusts the CAD zero: it slews under the physical
   feasibility net rather than the eroded gait polygon, so it still reaches 0 when 0 sits a degree
   or so outside the hand-drawn safe region (a plain manual hold at zero is refused there).
7. Record a workspace sweep + a gait via the UI; play it back slow in **position** mode
   (period ≥ 10 s), then try **current** mode with the 3 A default.

## Architecture (for maintenance)

**Two processes since 2026-08-19.** `server.py` (control, `:8081`) owns the daemon, CAN,
calibration and the black box. `uiproc.py` (front end, `:8080`) serves the browser and proxies
everything it does not build itself. They are separate *processes*, not threads, because the
problem was the GIL: measured with candump, the motors' own status frames arrived at 200.1 Hz with
0.04 ms jitter while the Pi's own transmit stream managed 156.6 Hz and dropped 21.6% of its slots —
stalls of >10 ms at 9.16/s against a browser polling at 9.1/s, one per request. `setswitchinterval`
was already 0.5 ms and `SCHED_FIFO` cannot preempt a thread holding the lock you need, so a second
interpreter was the only fix. `uiproc.py` carries the full measurement in its docstring.

Operator URL is unchanged (`:8080`). **If the front end dies, the whole UI including E-STOP is
still on `:8081`.** Running `server.py --port 8080` alone is the rollback and needs no code change.

- `daemon.py` — the only thread touching CAN (200 Hz; mirrors `play_trajectory.py`'s loop).
  Limp/e-stop = **streaming** `SET_CURRENT 0` (never just "stop sending"). All targets are
  workspace-checked as a full pose *before anything is sent*.
- `calibration.py` — normalized↔raw conversion at the daemon boundary only; legacy converters.
- `workspace.py` / `gaitstore.py` — normalized-frame stores wrapping `calibrate_workspace.py`,
  `joint_limits.py`, `trajectory.py` (files stay compatible with the CLI tools).
- `fklut.py` — pure-numpy LUT runtime + the sign-map verifier.
- `canio.py` — real socketcan or `--mock` simulated motors (random boot offsets included).
- `sensehat.py` — Sense HAT (B) I2C drivers + its own poll thread (100 Hz IMU / 20 Hz logged);
  `--mock` simulates a HAT with a known mount, posed upright or tilted. Also runs the auto-capturing
  tilt sequence and the noise recorder. Publishes a snapshot + a `ScalarRing`, same
  read-by-sequence contract as motor telemetry.
- `mountcal.py` — IMU mount rotation from the upright capture and the four tilts (fit, pair checks,
  flips), persisted to `data/sensehat_mount.json`. No I2C, no threads of its own.
- `imunoise.py` — the stillness gate and the noise analysis, shared by the panel's recorder and
  `tools/imu_bench.py`.
- `static/` — vanilla JS, no CDN. `server.py` — thin Flask routes.
- Runtime data lives in `webui/data/` (git-ignored, machine-local).
