"""RobotDaemon — the single thread that owns both CAN buses and runs the 100 Hz control loop.

Mirrors the proven loop structure of fixed_gait/play_trajectory.py:286-373 (drain -> compute ALL
targets -> workspace-check up front -> command -> safety sweep) and the limp discipline of
fixed_gait/record_trajectory.py:142-144 (limp = STREAM SET_CURRENT 0, never just stop sending).

Frames: raw motor degrees only at the CAN boundary; the workspace check, recording buffers and
published telemetry use the normalized zero-pose frame (see calibration.py).

Modes:
    LIMP            zero current streamed; telemetry runs; backdrivable
    MANUAL          per-actuator position hold (sliders) and/or per-actuator sine — SET_POS
    RECORD_GAIT     limp + sample takes for the gait recorder
    RECORD_WS       limp + sample segments for the workspace sweep
    PLAYBACK        trajectory replay, 'position' or 'current' control law
    POLICY          a trained policy bundle, in force control, under the deploy safety governor
    ESTOPPED        latched; zero current streamed until cleared
HTTP handlers never touch the buses — they only post requests into this object and read snapshots.
"""
import gc
import json
import os
import threading
import time
import traceback

import numpy as np

import paths
import balance
import pelvis as pelvismod             # the pelvis slider's table (tools/twin/pelvis_lut.py)
import blackbox
import calibration as calibmod           # PoseAnchor: continuity across a daemon restart
import policy_ws                         # signed workspace clearance for a standing policy run
import policy_worker                     # the control law in its own process (plan B)
import workspace as wsmod                # occupied_box: the cached hard-bounds input
import canio
import ringbuffer

import play_trajectory as pt              # fixed_gait/ — Motor, drain, reconstruct-side helpers
import trajectory as traj                 # fixed_gait/
import thermal_excite                     # controller/deploy/ — the burst law + its envelope
# controller/deploy/, all three pure (numpy / struct / json) and importing nothing from the webui: the
# force-control wire format, the model<->motor joint map, and the policy safety governor. The
# dependency runs one way on purpose, so the deployed control law stays reviewable on its own.
import mit
import jointmap as JM
import safety as SAFE

# ===================================================================== operator bypasses
# Four software limits the operator can switch off deliberately. They exist because every one of
# them is tuned for a plant that keeps changing: the workspace polygon erodes as the robot is
# rebuilt, the playback current cap was chosen for a different leg, and a tracking threshold that
# is right for homing is wrong for a chirp. Refusing to let the person who owns the machine
# override them just means they run the procedure somewhere the recorder cannot see it.
#
# What a bypass does NOT touch, ever:
#   * the joints' own hard limits -- _validate_pose checks those BEFORE the workspace, so a
#     workspace bypass cannot walk a joint into a stop
#   * the drive's own firmware phase-current limit, which is not ours to raise
#   * the E-STOP, the fall/tilt kill, drive error codes, over-temperature, and telemetry staleness
#
# Bypasses are NEVER persisted. A daemon restart re-arms every one of them, because the state a
# bypass leaves behind outlives the reason for it.
BYPASS_NAMES = ("workspace", "speed", "torque", "tracking")
# A torque bypass raises the software cap; it does not remove it. Unbounded is not a setting.
BYPASS_CURRENT_CEILING_A = 40.0

MODES = ("LIMP", "MANUAL", "RECORD_GAIT", "RECORD_WS", "PLAYBACK", "MEASURE", "THERMAL",
         "IDENTIFY", "POLICY",
         "ESTOPPED")
MODE_CODE = {m: i for i, m in enumerate(MODES)}
blackbox.register_modes(MODES)            # so a recorded mode byte is decodable offline
TICK_HZ = 100.0
# The drives broadcast a status frame every 5 ms whatever the loop does, so a drain meets two
# frames per motor per tick, and the per-frame velocity filter differentiates over THIS period.
FRAME_HZ = 200.0
TELEMETRY_DIV = int(round(TICK_HZ / 20.0))  # ring/snapshot update every Nth tick (=> 20 Hz)
MAX_TEMP_C = 80                           # run_hardware.py:102
MAX_TRACK_ERR_DEG = 25.0                  # run_hardware.py:101 (position-command modes)
DEFAULT_SLEW_DPS = 60.0
# TWO range concepts, because they answer different questions and used to be one number.
#
# NOMINAL_RANGE is the CAD/URDF guess (cam +-1.5 rad, thigh +-1.047 rad, abduction +-0.785 rad --
# mujoco/dash01/build_model.py J dict). It is a GUESS (calibrate_workspace.py docstring says so)
# and the real cam is multi-turn, so it is used only where a sensible default span is wanted: the
# manual sliders and the workspace editor's opening view. Both widen to the demonstrated envelope.
#
# HARD_CLAMP is the never-exceed refusal -- the last thing between a bad number and the hardware.
# The knee pair is clamped at +-180 deg because the CAD guess was never the real limit there: the
# cam is a crank driven through the parallel pushrod loop and a recorded workspace routinely runs
# past +-88, which is why _hard_bounds() already had to widen itself out of the way whenever one
# was loaded. A clamp that every real workspace overrides is not a clamp, and it was also the wall
# that stopped the operator drawing a safe region out to where the leg actually reaches. The
# abduction motor is a plain single DOF with a real +-48 and stays there.
#
# What holds the line instead is the pre-move guard's continuity check, which is now anchored to a
# pose the daemon watched (calibration.PoseAnchor) rather than to the zero capture, and the drawn
# workspace grid itself. Range sanity in _premove_guard is correspondingly weaker on the knee pair:
# it still catches the 2026-08-10 class of failure (678 deg on a +-88 axis) and the +-967 deg
# origin steps in the log, but a ~100 deg renumber is now caught by the anchor, not by this.
NOMINAL_RANGE = {"abd": 48.0, "cam": 88.0, "thigh": 62.0}
HARD_CLAMP = {"abd": 48.0, "cam": 180.0, "thigh": 180.0}
HARD_WIDEN_DEG = 10.0

# ---- continuity heartbeat (calibration.PoseAnchor) ----
# The daemon rewrites the live raw pose while it runs so that a RESTART can ask "did an encoder
# origin move while nothing was watching?" instead of "is the robot back in its zero pose?" -- the
# second question has a wrong answer the moment the robot is parked anywhere but zero, and it was
# refusing healthy calibrations on every restart of the web UI.
ANCHOR_MIN_PERIOD_S = 1.0        # never more often than this
ANCHOR_REFRESH_S = 30.0          # ... but at least this often, so a still robot stays anchored
ANCHOR_MOVED_DEG = 0.2           # a pose that changed by more than this is worth a write
ANCHOR_STILL_ERPM = 200.0        # the RAW_JUMP_SPD_MAX threshold: under this the joint is not turning

# Where 🏠 Home goes: HOME_POSE_DEG (since 2026-11-30), the equilibrium measured on the robot with the
# pelvis slider -- the pose the robot STANDS in, which Home holds, the joint trims shift and ⚖ Balance
# regulates around. Its provenance is documented next to it in controller/deploy/stand_pose.py.
#
# STAND_POSE_DEG below is the MODEL's standing pose, which Home used before. It still defines the
# calibration's zero pose, deploy_map.json and the pelvis slider's 0 mm. Normalized degrees, zero =
# the HOMING POSE the drives are zeroed in
# (dash-01CAD/homing/dash01_homing_v8, README.md there: hips 25 deg outward at their stops; same
# motor angles as dash01_homing_v7, only the achilles linkage moved).
#
# It is the v8 (xshape) export pose (dash-01CAD/homing/dash01_homing_v8/EXPORT_assembly-v8_closed.xml):
# hips straight under the torso, both soles flat and level at z -877 mm (x -90..+189 mm), CoM
# x +39 mm, y +0.2 mm, loops closed to 1e-11 m in MuJoCo with the CAD masses (motors not included).
# The former v36 pose stands on the toes with the new achilles (heel 27 mm up). Each value is
# -sign * (export qpos at the init pose), per side: the export's two legs differ by <= 0.27 deg
# and that difference is kept rather than averaged away.
#
# The values live in controller/deploy/stand_pose.py, shared with make_deploy_map.py: this pose is
# the MJCF qpos0, so deploy_map.json's offsets are derived from it (offset = -sign * STAND_POSE_DEG).
# Neither is the pose a policy run starts from -- that is the bundle's default_motor_pos, which the
# "Pose politique" action (policy_pose) drives to.
from stand_pose import HOME_POSE_DEG, STAND_POSE_DEG    # noqa: E402 -- controller/deploy/, on sys.path above

# ⚖ Balance (balance.py): an IMU loop inside MANUAL that trims the standing pose. It is a guided
# move like Home -- the feasibility net instead of the gait polygon, the slow-slew tracking trip --
# with its own slew, fast enough that the drive, not the limiter, is the lag the loop was tuned
# against in tools/balance_sim.py.
BALANCE_SLEW_DPS = 90.0
BALANCE_START_TOL_DEG = 4.0        # every joint this close to the standing pose to start (Home first)

# Per-joint output trim on the STANDING POSE. STAND_POSE_DEG is solved from CAD and is right for a
# robot whose zero is right; when a joint is zeroed a degree or two out, or one hip simply sits
# differently, the whole pose is off and there is nothing to turn. This is that knob: it shifts the
# pose the robot is commanded to hold, per joint.
#
# WHAT IT REACHES, and nothing else: 🏠 Home, the standing hold, and the pose the ⚖ Balance loop
# regulates around. It is deliberately NOT applied to a policy run, to PLAYBACK, or to the manual
# sliders. A manual slider is an absolute angle the operator is looking at and must not be silently
# moved; and a policy is far more sensitive to joint-zero error than anything here -- Jed measured
# 98% upright at +-0.3 deg of it and 54% at +-2 deg (RLframework/tools/homing_tolerance.py,
# 2026-09-17), so a forgotten +-20 deg trim reaching a policy would simply drop the robot.
JOINT_TRIM_LIMIT_DEG = 20.0

# MANUAL hold stiffness. By default a held joint is a SET_POS command, and its stiffness is the
# drive's own servo position loop, configured in the firmware and not adjustable from here. With
# the MIT hold on, MANUAL (the hold-before-move, sliders, Home, the standing hold, ⚖ Balance) sends
# the force-control frame instead, Iq = kp * (p_des - p) - kd * v, with the operator's kp/kd per
# joint role. Same targets, same slew, same tracking trip: only the law at the drive changes. Off
# by default. The caps are the operator's range, well inside mit.py's 0-500 / 0-5 wire spans; the
# policy's impedance channel spans kp 40-500, kd 1-5 for comparison, POLICY_APPROACH_KP 40 carries a
# leg. Kept per role because the hip roll (AK60-39) and the sagittal pair (AKE90-8) differ.
# UNITS: these gains go to the drive as they are, and the drive's MIT law commands CURRENT (measured
# 2026-11-30, journal §5.10, deploy/jointmap.py): kp is in A/rad and kd in A*s/rad at the output
# shaft, NOT N*m/rad. The joint torque is Iq * kt_joint * 0.85, i.e. x1.85 N*m/A on the cams and
# thighs (AKE90-8) and x3.96 on the hip rolls (AK60-39): kp 100 on a cam is ~185 N*m/rad.
HOLD_KP_MAX = 300.0               # A/rad at the output shaft (drive units, see above)
HOLD_KD_MAX = 5.0                 # A*s/rad
HOLD_GAINS_DEFAULT = {"abd": {"kp": 100.0, "kd": 2.0}, "cam": {"kp": 100.0, "kd": 2.0},
                      "thigh": {"kp": 100.0, "kd": 2.0}}
BALANCE_IMU_STALE_S = 0.3         # older attitude than this: stop balancing, hold the pose. A
                                   # shorter gap (a busy Pi, a missed I2C read) holds the last
                                   # correction instead; the policy tolerates 0.2 s the same way
BALANCE_IMU_LATE_S = 0.05          # the IMU runs at 200 Hz: a sample older than this is a hiccup

# Pelvis slider (pelvis.py, plan DASH01_plan_curseur_bassin_2026-11-30): inside MANUAL, slide the
# pelvis fore-aft over flat feet by a table built on the MuJoCo plant (both legs, cams + thighs;
# hip rolls untouched), in whatever hold law hold_settings chose. The ramp and the guards live
# HERE, in the 100 Hz loop, not in the browser: a tab that stalls or closes must not be able to
# leave a target running. A guard FREEZES the slider (the pose stays held, nothing goes limp) until
# the operator resumes or sends it back to 0.
PELVIS_RATE_MM_S = 5.0             # ramp speed of the offset
PELVIS_PITCH_STOP_DEG = 15.0       # |IMU pitch| above this: freeze
PELVIS_AMP_STOP = 15.0             # |current| of a cam or thigh above this (A): freeze
PELVIS_START_TOL_DEG = 4.0         # every joint this close to the standing pose to start (Home first)
PELVIS_CAPTURE_MAX_S = 10.0

# ===================================================================== pre-move safety (2026-08-10)
# On 2026-08-10 a joint destroyed itself: left.cam was commanded absolutely against a calibration
# whose raw origin had moved underneath it, and the drive happily wound the joint to ~678 deg
# normalized (~1.9 output turns) on a +-88 deg axis. Four independent mechanisms now bound that,
# and NONE of them adds a step to the normal zero -> home workflow (see BLACKBOX_TASK.md #4).
#
# (a) HOLD BEFORE MOVING. The first CAN command after leaving LIMP is set_pos(pos_raw as measured
#     right now) for HOLD_BEFORE_MOVE_S. It never consults calibration.offsets, so it is correct
#     even if the zero is nonsense, and it catches the legs sagging under gravity immediately —
#     which is what the operator actually wants after a capture. Only then do we slew anywhere.
HOLD_BEFORE_MOVE_S = 0.35
# (b) RAW-AT-REST. Compare live pos_raw against the fingerprint captured at the last successful
#     zero. Decisive only when we cannot vouch for continuity ourselves (a calibration restored
#     from disk, never re-captured in this process) — after a power cycle the drives re-randomise
#     their raw origin, so a stale file is exactly the trap. Within a live session the continuity
#     watchdog below is used instead, because gravity sag legitimately moves the joints between the
#     capture and the move and must not be mistaken for an origin jump.
RAW_AT_REST_TOL_DEG = 10.0
# ...and the sanity check that is decisive in every case: does calibration + reported raw imply a
# pose the joint can physically be in? 678 deg on a 88 deg axis fails this by 7x.
RANGE_SANITY_SLACK_DEG = 30.0
# (c) Homing is a slow guided slew and should track well, so the 25 deg playback threshold is far
#     too loose for it — a stale zero shows up as tracking error within the first few degrees.
MAX_TRACK_ERR_HOMING_DEG = 8.0
# (d) TRAVEL BUDGET, the backstop for when everything else has been fooled: a guided move that has
#     travelled this multiple of a joint's own range without arriving is not going to arrive.
TRAVEL_BUDGET_FACTOR = 1.3
TRAVEL_ARRIVED_DEG = 2.0

# Continuity watchdog: pos_raw stepping this fast while the joint is LIMP and the drive itself
# reports it is not turning is not motion — it is the driver board's multi-turn origin moving on
# its own (the open question from 2026-08-10). Rate-based, not per-tick, because the loop slips
# ~12% and a doubled dt must not read as a jump.
RAW_JUMP_DEG = 4.0
RAW_JUMP_DPS = 800.0
RAW_JUMP_SPD_MAX = 200.0                  # |ERPM| under which we believe "not turning"

# Warn levels: BELOW the trip thresholds, so a Tier B dump catches the approach and not only the
# fall. These never stop the robot — they only ask the black box to preserve the window.
WARN_TRACK_ERR_DEG = 12.0
WARN_SPD_ERPM = 12000.0
WARN_TEMP_C = 70

# Playback cycle period, seconds. Two independent reasons for the floor:
#
#   1. phase = play_t / period, so a 0 from the PATCH endpoint (no schema, takes what it is handed)
#      is a ZeroDivisionError in the CAN thread -- a daemon death with the motors mid-gait.
#   2. HARDWARE (2026-08-04, after a part failed during a high-cadence run). 0.4 s = 2.5 Hz is a
#      HARD ceiling now, not a slider preference. Measured off gait_drawn_tuesday.npz, the cam is
#      the binding joint: 68.8 deg of travel means a peak of 359 deg/s per Hz of cadence, so it
#      reaches the AKE90-8's 1261 deg/s no-load speed at 3.5 Hz. Past that the command is not
#      merely hard to follow, it is kinematically impossible -- the drive saturates current chasing
#      a target it cannot reach, which is a mechanism for breaking things rather than a tracking
#      nuisance. At 2.5 Hz the cam sits at 71% of no-load (so ~29% of stall torque left) and the
#      thigh at 44%. That is already the aggressive end; it is a limit, not a target.
#
# Raising this needs a hardware argument, not a UI one. See scripts in the commit message.
PERIOD_MIN = 0.4
PERIOD_MAX = 600.0

# ===================================================================== thermal bursts (2026-08-28)
# A burst deliberately saturates ONE motor's torque to deposit a known amount of copper loss in a
# few seconds, so the lumped thermal model can be fitted from the temperature rise that follows.
# Everything about it is bounded twice: once by thermal_excite.Envelope (the law cannot ask for
# more) and once here (the daemon will not accept a spec that asks for more).
# The current here has to be large enough to deposit a READABLE amount of heat -- see the note in
# thermal_excite: 12 A for 30 s moves the case by 0.7 degC, which no handheld probe resolves. The
# real bound on a burst is its predicted WINDING rise, checked in thermal_start; these are the
# outer walls. The drive's own configured phase limit is a separate, lower ceiling and it wins.
THERMAL_MAX_AMPS = 30.0
THERMAL_MAX_DURATION_S = 180.0   # the operator-facing knob; the panel's slider is 1-30 s by default
THERMAL_WINDOW_DEG = 8.0         # half-width of the dither window, before the safe-room intersect
THERMAL_SPEED_ERPM = 600.0       # the PRIMARY bound: reversing on speed keeps the motion small
THERMAL_ABORT_TEMP_C = 70        # well under MAX_TEMP_C (80): the reported temperature LAGS
THERMAL_COOLDOWN_S = 3.0         # forced limp after every burst before the mode will do anything else
# FREE-ROTOR sine defaults (motor off the robot, nothing on the shaft): the run tracks a
# position-mode sine so the current comes from the rotor fighting its own inertia. The knob
# bounds live in thermal_excite (FREE_SINE_*); these are just where the panel opens.
THERMAL_FREE_FREQ_HZ = 6.0
THERMAL_FREE_AMP_DEG = 20.0

# ===================================================================== joint identify (2026-08-28)
# "Is left.thigh the joint I think it is?" precedes every measurement on this robot, and it has
# been answered wrong before -- can0/can1 and the 104/105/106 ids are easy to transpose, and the
# abduction axis has never been mapped by anything in this repo at all. A 5 deg, 2 s sine answers
# it by eye, but the half that actually settles it is MEASURED: every other joint is HELD at the
# raw pose it started in, so the per-joint excursion over the wiggle is a direct read of the
# mapping. Exactly one number should be large. If two are, the joints are coupled or two drives
# share an id; if the wrong one is, the map is wrong.
#
# Excursion is accumulated in RAW encoder degrees, so the verdict does not depend on the
# calibration being right -- which is the whole point of being able to run it.
IDENT_AMP_DEG = 5.0              # a gentle, unmistakable 5 deg
IDENT_MAX_AMP_DEG = 10.0
IDENT_DURATION_S = 2.0
IDENT_MAX_DURATION_S = 10.0
IDENT_MIN_AMP_DEG = 1.5          # below this the wiggle is neither visible nor conclusive
IDENT_FREQ_HZ = 1.0              # 5 deg at 1 Hz peaks at 31 deg/s: obvious, and gentle
IDENT_RAMP_S = 0.25              # raised-cosine in/out -- no velocity step at either end
# Tracking is judged against the amplitude, not against a fixed number of degrees. The command
# is always centre +- amp where centre is the joint's MEASURED position, so calib.raw(centre)
# is exactly where the joint already is: a wrong zero cannot make this slew. What it CAN do is
# invert the direction -- and a joint running the wrong way tracks at 2x amplitude, while a
# joint that simply does not move never exceeds 1x. That gap is what this threshold sits in,
# so it catches a flipped calibration sign (which this project has shipped before) instead of
# duplicating the excursion verdict.
IDENT_TRACK_MARGIN_DEG = 3.0     # abort above amp + this
IDENT_MOVED_DEG = 1.5            # excursion at or above this counts as "this joint moved"


# ===================================================================== policy runs (2026-09-01)
# Running a learned policy is the only mode here whose command is not a shape the operator drew.
# Four things bound it, in this order, and none of them replaces the others:
#
#   1. this block          -- what may be ASKED for (run length, approach speed, watchdog windows)
#   2. safety.SafetyGovernor -- what may be SENT (position, rate, torque, gains; clamp then kill)
#   3. the daemon's own _validate_pose -- the recorded workspace polygon, which the governor cannot
#      see because it bounds each joint independently and self-collision is a joint COMBINATION
#   4. the drive's own firmware phase-current limit, which is not ours to raise
#
# The approach numbers come straight from controller/deploy/run_policy.py, which is the version of this
# that has actually been run. They are deliberately crawling: the first policy tick is only legal
# if the legs are already AT the stance, because the controller's filter starts there, and a step
# at the policy's own 200 N*m/rad is not a gait, it is an impact.
POLICY_DEFAULT_SECONDS = 10.0
POLICY_MAX_SECONDS = 60.0
POLICY_APPROACH_DPS = 25.0        # joint travel during the approach -- deliberately crawling
# N*m/rad: enough to carry a leg, far too little to hurt anything -- and FAR too little to carry the
# robot. Standing needs >= ~305 N*m/rad (kp_crit), and at 40 the nominal_ctrl offset (computed for
# drive_kp 200) yields ~20% of the gravity torque: a standing robot collapses on the first MIT frame
# even from a perfect pose. So since 2026-11-16 the kp-40 hold + approach is the HUNG branch only
# (robot in the harness, feet unloaded, decided by the cam torque measured in SET_POS during the
# hold). A standing robot takes the `handover` phase instead: one frame at nominal_ctrl with the
# bundle's drive_kp/drive_kd, then the policy -- see _tick_policy.
POLICY_APPROACH_KP = 40.0
POLICY_APPROACH_KD = 2.0
POLICY_APPROACH_TRACK_ERR_DEG = 12.0   # abort: the map is wrong, the zero is stale, or it is stuck
POLICY_APPROACH_ARRIVE_DEG = 3.0       # of default_motor_pos, where the joints REST at the stance
# ...and holding still there. Arrival used to be a position test alone, which a leg swinging
# through the tolerance passes on its way past. Both must hold for SETTLE_S before the policy
# takes over. The threshold is set off the 2026-09-23 flight: `vel` is differentiated pos_raw,
# whose LSB is 0.1 deg, so a single count at 100 Hz reads 0.175 rad/s however still the leg is.
# Measured there -- ramping 1.07, still settling 0.56, stopped 0.00 with 0.175 spikes -- so this
# has to clear one count and stay well under the settling rate.
POLICY_APPROACH_SETTLE_RAD_S = 0.25
POLICY_APPROACH_SETTLE_S = 0.30
POLICY_APPROACH_SLACK_S = 5.0     # grace on top of the computed travel time before giving up
POLICY_APPROACH_MAX_S = 30.0      # only used to size the log buffer

# ---- standing start: SET_POS at default_motor_pos -> one MIT frame at drive_kp -> the policy ----
# (2026-11-16, DASH-01 plan "calibration xshape & transition SET_POS -> politique".) The robot is put
# AT the pose the policy was reset into (the bundle's default_motor_pos, the settled stance) before
# arming, by the "Pose politique" action (policy_pose) in MANUAL/SET_POS -- not moved there by the
# approach. The arm refuses anything else:
POLICY_POSE_ERR_DEG = 1.0         # max |model pose - default_motor_pos| per joint, else refuse
POLICY_POSE_WARN_DEG = 0.5        # ...and a warning above this. The policy holds 98% of the time at
                                  # +-0.3 deg of joint-zero error and 54% at +-2 deg (Jed, 2026-09-17)
# The branch is decided during the hold, from the cam torque the SET_POS hold is producing: the
# training settle puts ~14 N*m on each cam (drive_kp 200 x the 4 deg nominal_ctrl - default_motor_pos
# offset; 14-17 measured on the robot), a robot in the harness a fraction of that.
POLICY_STAND_TAU_NM = 5.0
# After a run that started standing, a soft end holds the measured pose in SET_POS (MANUAL) instead
# of going limp -- unless the torso is already tilted this far, a drive faulted, or a joint ran away.
POLICY_END_HOLD_TILT_DEG = 10.0


def approach_miss(pos, rest, cmd):
    """How far each joint is from where the approach could legitimately leave it, in rad.

    Where a leg settles depends on what it is carrying. Unloaded it tracks the COMMAND. Under full
    body weight it sits back at the RESTING pose, because the command is deliberately a gravity
    deflection beyond it -- that offset is what generates the support force, and the bundle defines
    it as stand_torque = drive_kp * (nominal_ctrl - default_motor_pos). With part of its weight on
    a tether it stops somewhere between. So the band between the two endpoints is the whole healthy
    region and this returns the distance OUTSIDE it: zero anywhere in between.

    Judging against either endpoint alone breaks the other case, and both have bitten:
      * against the command, a loaded leg can never arrive. On 2026-09-23 the legs reached the
        stance to 2.9 deg, were scored 8.1 deg against the command, and the run was failed twice.
      * against the rest pose, an unloaded leg never arrives -- which is every mock and every
        bench test with the robot hanging.
    """
    return np.abs(pos - np.clip(pos, np.minimum(rest, cmd), np.maximum(rest, cmd)))
# The dead-man is the panel saying "a human is looking at this", refreshed only while the page is
# VISIBLE. A status poll deliberately does not refresh it: a poll proves a browser is alive, which
# is not the same claim. 1.5 s is ~7 missed 200 ms refreshes.
POLICY_DEADMAN_S = 1.5
# The drives broadcast at exactly 200.0 Hz (measured, 0.14 ms sd), so 50 ms is 10 missed frames.
POLICY_TELEMETRY_STALE_S = 0.05
POLICY_IMU_STALE_S = 0.2          # gravity is the ONLY fall detector; stale gravity is blind
# A workspace refusal is frozen-then-killed rather than killed outright, on the governor's own
# clamp-now-kill-if-persistent rule: 100 ms, longer than a footfall and far shorter than the
# 0.31 s fall timescale.
POLICY_WS_PERSIST_S = 0.1
# A STANDING run is guarded on the measured pose, not on the PD command (policy_ws.py). The command
# sits a gravity deflection beyond the pose -- drive_kp * (target - pos) is the torque carrying the
# robot -- so for standing04_xshape nominal_ctrl is ~2-3 deg past the measured workspace edge (the
# tibia/knee stop minus the workspace margin) while the robot stands ~2 deg inside it. So:
#   * the MEASURED pose must keep this clearance to the edge, or the run ends (standing: in the
#     SET_POS hold at the measured pose) -- the leg itself never reaches the stop;
POLICY_WS_MEAS_MARGIN_DEG = 1.0
#   * the COMMAND may lead past the edge by at most this (the training's standing deflection,
#     5.9 deg cam / 5.0 deg thigh, plus margin); beyond it, the usual freeze-then-kill;
POLICY_WS_CMD_LEAD_DEG = 8.0
#   * and at arm time the start pose (default_motor_pos) must be this far inside.
POLICY_WS_REST_MARGIN_DEG = 1.0
# A run declared hung, or a standing arm that ends up on the approach, keeps the strict command
# check: unloaded, a leg goes where it is commanded.
# A drive holds its last force-control frame, and SET_CURRENT 0 is not the release for that mode.
# After the last force frame, keep streaming the zero-gain frame for this long.
POLICY_FORCE_RELEASE_S = 1.0
POLICY_UPRIGHT_GRAV = np.array([0.0, 0.0, -1.0])   # --no-imu fallback: faked upright, never a fall
# ===================================================================== can this Pi run it?
# THE ROBOT'S PI 3B CANNOT HOLD 200 Hz FOR A POLICY. Measured 2026-09-01, imp_m3d bundle, per tick,
# single-threaded so the numbers are work and not GIL contention:
#
#     controller.step()     4.2 ms           (~1.8 ms of it is BLAS and cannot be removed)
#     SafetyGovernor.step() 1.9 ms           (includes the winding observer)
#     send prep + 6 frames  0.4 ms
#     --------------------------------
#     policy tick core      6.0 ms           against a 5.0 ms budget
#
# Those are standalone medians. The arm-time probe measures the same call INSIDE this process,
# where the IMU thread, Flask and the recorder are competing for the GIL, and reads ~6.4 ms -- which
# is the number the gate should use, because it is the one the robot actually gets.
#
# The first measurement was 14 ms, because Debian's numpy was linked against the REFERENCE netlib
# BLAS: a 593x256 float32 gemv ran at 52 MFLOPS. Installing libopenblas0-pthread (one 3.5 MB
# package, no dependencies; Debian's alternatives system repoints libblas.so.3 and numpy picks it
# up with no rebuild) took that gemv to 519 MFLOPS -- 10x -- and the whole tick from 14 ms to
# 8-9 ms. Worth doing, and not enough on its own.
#
# What is left is not BLAS. It is numpy's per-call overhead on SIX-ELEMENT arrays, where the
# dispatch costs more than the arithmetic. Per tick, counted: the governor makes 177 Python calls
# (14 ufunc reductions, 7 np.all, 6 np.any, 6 np.clip) and the controller 150 (9 np.clip alone).
# Folding the thermal observer INTO the governor (2026-09-01) plus two constant-hoists in
# thermal.step took the core from 8-9 ms to 6.5. Closing the last 1.3x means rewriting
# safety.step, controller.step and fourier_gait in scalar or preallocated form -- and they are the
# bit-exactness-verified deploy path, so every change has to be re-proven with verify_export.py
# against the torch policy.
#
# WHY A SLOW LOOP IS NOT MERELY "A BIT SLOW". control_dt is a CONSTANT inside the control law, and
# the loop free-runs when it slips (next_t is reset, never caught up). So a loop that manages 100 Hz
# while the law still believes 200 Hz produces:
#
#   * a gait clock advancing at half real time -- the whole gait plays in slow motion
#   * a velocity channel of (pos - prev) * 200 computed over a 10 ms interval, so every joint
#     velocity the policy observes is inflated 2x: an observation off the training manifold
#   * a thermal observer integrating 5 ms of heating per 10 ms of real current, which is the one
#     error here that is NOT conservative
#
# The filter, the slew limit and the governor's rate cap are all per-step too, but those err
# toward commanding LESS, so they are not what this guard is about.
#
# Two gates, because a bench measurement and a live loop answer different questions: a probe at arm
# time (is this bundle plausible on this machine at all) and the realised rate during the run (is
# it holding up right now, with the IMU thread, Flask and the recorder all competing). Both can be
# acknowledged away with `allow_slow_loop` -- bringing the drives up to watch them move is a real
# reason to run a knowingly-wrong control law, as long as it is knowingly. Until the hot paths are
# optimised, that acknowledgement is how this robot runs a policy at all.
# The probe times controller.step ALONE, so its ceiling is the tick budget minus everything else
# in the tick -- and that is now measured rather than assumed: governor+observer 2.3 ms, send prep
# 0.4, plus drain, measure, log and the black-box sample. Call it 3.0 ms of non-controller work.
#
# A WORKER run (POLICY_WORKER_VERSIONS, 2026-11-18) changes what the probe measures and what it is
# held to. The step is timed in the worker process, where it will run -- not in this interpreter,
# where the GIL contention it was moved away from would inflate it (3.5 ms alone, 9.2 ms here, on
# 2026-11-17). Its ceiling is the worker's deadline, POLICY_WORKER_DEADLINE_MS after the send, and
# never more than the budget below: the tick is still sequential (measure, wait for the answer,
# governor, send, log), so the 3 ms of non-controller work has not gone anywhere.
POLICY_TICK_OVERHEAD_MS = 3.0
POLICY_PROBE_TICKS = 40           # enough to see past the first-call allocations
POLICY_RATE_WINDOW_S = 1.0        # realised-rate window
POLICY_MIN_RATE_FRAC = 0.90       # kill below 90% of the bundle's own rate

# ===================================================================== the policy worker (plan B)
# 2026-11-17: ctrl.step is 3.5 ms alone on the Pi and 9.2 ms inside this interpreter, which also
# runs the IMU filter, the black box, Flask and the uiproc stream under the one GIL; the loop held
# 60-76 Hz and the rate guard stopped every standing run. For the bundle versions listed here the
# control law runs in its own process (policy_worker.py), pinned to cores 2-3: the tick sends the
# observation, does what does not need the answer, and waits for command N in conn.poll() -- which
# releases the GIL -- until POLICY_WORKER_DEADLINE_MS after the send. Synchronous on purpose: the
# policy trained against 6-18 ms of actuator delay, and a one-tick pipeline would add 10 ms more.
#
# Nothing that keeps the robot safe moved: the governor, both workspace guards, the IMU and rate
# guards, the dead-man and the run's end are all still here. The worker only ADDS stops:
#   late answer      the previous command is re-used for this tick; POLICY_WORKER_MAX_LATE in a
#                    row is a SOFT stop. The late answer is discarded on the next tick (by seq).
#   dead / error /   (EOF, broken pipe, exception in the law, malformed or out-of-order answer)
#   bad              a HARD stop on this tick.
#
# ROLLBACK without touching any other code: POLICY_WORKER_VERSIONS = () puts every bundle back on
# the in-process path. A single run can also opt out with "worker": false in the arm request.
POLICY_WORKER_VERSIONS = (3,)
POLICY_WORKER_DEADLINE_MS = 6.0       # from the send; also the arm-time ceiling on the worker's step
POLICY_WORKER_MAX_LATE = 3            # consecutive late answers before the soft stop
POLICY_WORKER_START_S = 15.0          # spawn + import numpy + load + probe; numpy alone is 1-3 s on a Pi 3B
POLICY_WORKER_BEGIN_MS = 50.0         # ctrl.start() at the handover: one slipped tick beats a hard stop
POLICY_WORKER_CALL_MS = 20.0          # set_speed & co., rare and off the hot path


def policy_worker_max_step_ms(control_hz):
    """The arm-time ceiling on a worker's step time: its deadline, and never more than what the
    rest of the tick leaves -- the tick is still sequential (measure, wait, governor, send, log)."""
    return min(POLICY_WORKER_DEADLINE_MS, policy_max_step_ms(control_hz))


def policy_max_step_ms(control_hz):
    """The per-tick budget for the control law alone, at a bundle's own control rate.

    A v2 (walk_v2) bundle runs at 100 Hz, which is the single biggest thing that makes a policy
    deployable on this Pi at all: the budget goes from 5 ms to 10 ms while the v2 nets are SMALLER
    than v1's (232k MACs against 305k), because the once-block replaced 213 dims of history."""
    return max(0.5, 1000.0 / float(control_hz) - POLICY_TICK_OVERHEAD_MS)


POLICY_MAX_STEP_MS = policy_max_step_ms(TICK_HZ)     # 7.0 ms at the loop's own 100 Hz

# ---- where a control tick's time goes (2026-11-18) ----------------------------------------------
# One row per RUN tick, in milliseconds, into a buffer preallocated at arm time (the loop must not
# allocate). `measure` is everything from the decimation gate to an observation ready to hand the
# control law (IMU, watchdogs, the motor read, velocity, torque); `ctrl` is ctrl.step -- or, for a
# worker run, post + the wait for its answer; `rtt` is that worker round trip alone (0 in-process);
# `wstep` is ctrl.step as timed INSIDE the worker (0 in-process), so ctrl - wstep is the price of
# the pipe; `total` is the whole control tick, so total >= every station. Reported in policy.done, in the
# finished run, and as p50/p90 over the last POLICY_TIMING_LIVE_ROWS ticks in the live status.
POLICY_TIMING_COLS = ("measure", "ctrl", "gov", "ws", "send", "log", "total", "rtt", "wstep")
POLICY_TIMING_LIVE_ROWS = 200
POLICY_TIMING_LIVE_EVERY_S = 0.5      # the live p50/p90 are recomputed at most this often


def policy_timing_stats(tm, n, pcts=(50, 90), with_max=True):
    """{station: {"p50", "p90", "max"}} in ms over the first `n` rows of a timing buffer, or None
    before the first RUN tick."""
    n = int(n)
    if n <= 0:
        return None
    x = tm[:n]
    q = np.percentile(x, pcts, axis=0)
    mx = x.max(axis=0) if with_max else None
    out = {}
    for j, name in enumerate(POLICY_TIMING_COLS):
        d = {"p{}".format(int(pc)): round(float(q[k, j]), 3) for k, pc in enumerate(pcts)}
        if with_max:
            d["max"] = round(float(mx[j]), 3)
        out[name] = d
    return out

# ===================================================================== the runaway that got out
# 2026-09-01, first policy run on the real drives. Four of six drives faulted simultaneously with
# error code 3, across BOTH buses, at 46-52 degC -- so not thermal, and not one bad drive:
#
#     r.abd 12430 ERPM   r.cam 9060 ERPM   r.thigh 15570 ERPM at -19.8 A   (left leg ~1500)
#
# A joint at 15 570 ERPM being braked with 19.8 A of OPPOSING current is pumping energy back into
# the bus. Nothing on this robot can sink that -- there is no brake resistor, and the drives report
# no bus voltage (see the CAN feedback protocol note), so the first evidence of the spike is every
# drive on the bus tripping at once. CubeMars' AK fault table calls code 3 over-voltage, which is
# the only reading consistent with four drives, two buses, one instant and cold motors.
#
# WHAT LET IT HAPPEN: POLICY had no measured-speed kill at all. PLAYBACK has had one since the
# beginning (max_speed 16000 ERPM, warn at 9000) and MEASURE bounds its own excitation, but the
# policy path only ever checked the COMMAND -- the governor's rate clamp bounds how fast the target
# may move, which is a different quantity from how fast the joint is actually turning. So the only
# thing that stopped a runaway was the drives' own over-voltage protection. That is the wrong layer
# to be relying on: it is a hardware fault trip, it takes the whole bus down with it, and it leaves
# the robot limp at speed.
#
# The ceiling is well under playback's 16 000 because a walking policy has no business anywhere
# near no-load speed: in the same recording the leg that was NOT running away sat at ~1500 ERPM.
# The kill is HARD on purpose. A soft stop keeps commanding, and it is the commanded BRAKING that
# generates the over-voltage -- going limp lets the joint spin down through friction instead.
POLICY_MAX_ERPM = 8000.0

POLICY_LOG_COLS = 65
POLICY_LOG_COLUMNS = ("t | pos6 | vel6 | tau6 | amps6 | temp6 | grav3 | gyro3 | target6 | kp6 | "
                      "kd6 | t_winding6 | gait_phase | gait_freq | stop | task0  "
                      "(every six-vector is in MODEL actuator order: "
                      "hip_roll_L, cam_L, thigh_L, hip_roll_R, cam_R, thigh_R; task0 is the v2 "
                      "command channel exactly as the policy saw it -- 1/0 green light on a "
                      "run/stop bundle, commanded speed / v_max on a joystick bundle, always 0 "
                      "for a v1 bundle, whose command is a velocity fixed at arm time)")


# ===================================================================== the v2 run/stop command
# A v2 (walk_v2) policy has no velocity command. Its task channel is [run, distance_to_go], and
# `run` is a green light: 1 while the policy is being asked to travel, 0 for the red-light phases
# of the stop curriculum and for everything past the finish line. Dropping it stops the speed
# income and (in a stoplight-trained checkpoint) pays the policy for tracking a deceleration ramp
# down to standing still.
#
# So the panel's RUN / STOP button IS that flag, and it is the ONLY command a v2 run takes. Two
# things follow, and both are deliberate:
#
#   * a run always comes up STOPPED. The approach crawls the legs to the stance, the policy takes
#     over holding it, and nothing moves off until somebody presses RUN. A policy that came up
#     already asked to travel would take its first step before anyone had pressed anything.
#   * pressing STOP is not the same as stopping the run. STOP asks the POLICY to halt, at full
#     gains, with the governor untouched -- whether the robot actually stops is a property of the
#     checkpoint, which is what the stop curriculum is being trained for. Ending the run is the
#     separate soft-stop/kill pair, which take the machine away from the policy instead.
#
# THE JOYSTICK LINEAGE (objective='joystick') REPLACES THE BUTTON WITH A SLIDER. There, task[0] is
# not a flag at all: it is the commanded speed over v_max, a number the policy has been trained at
# every value of. The panel offers a slider in m/s, a run comes up at 0 -- walking in place, which
# is a trained operating point rather than a red light -- and there is no separate stop, because
# asking for 0 IS the stop. Everything below that says "run flag" applies to the run/stop lineage
# only, and `command_kind` on the armed run says which one is loaded. What the two share is the
# rule in the first bullet: the command starts at rest and the browser cannot change that.
POLICY_V2_START_RUNNING = False


def _clamp_period(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return PLAYBACK_DEFAULTS["period"]
    if v != v:                                  # NaN: json.loads happily produces one
        return PLAYBACK_DEFAULTS["period"]
    return min(PERIOD_MAX, max(PERIOD_MIN, v))


# track_err_estop: does exceeding max_track_err latch the E-STOP, or only warn?
#
# Tracking error conflates two different things. A JAM (the leg is against a hard stop, the drive is
# winding up against it) must stop the robot. LAG (the commanded cadence is faster than the drive can
# follow) is not a fault -- it grows with period^-1 and is exactly what you see when deliberately
# pushing playback speed. The trip cannot tell them apart, so at high cadence it fires on the benign
# one and the run is unusable.
#
# Setting this False decouples ONLY this check. Everything else still latches: workspace violation,
# runaway ERPM (max_speed), over-temperature, motor error codes, and the user E-STOP. The peak error
# is tracked and published either way, so "warn" is not "ignore" -- the UI shows how far behind the
# robot actually is, which is the number you want when deciding whether the cadence is realistic.
PLAYBACK_DEFAULTS = dict(period=8.0, mode="position", current_limit=3.0, kp=0.8, ki=0.4, kd=0.02,
                         ramp=3.0, max_track_err=30.0, speed_limit=9000.0, max_speed=16000.0,
                         track_err_estop=True,
                         left_phase=None, legs="both", abd_right=None, abd_left=None)

# System-ID excitation (position mode: stream SET_POS chirps, the drive tracks, we log the current).
# One leg at a time; per-role amplitude + a linear frequency chirp f0->f1 (f0==f1 => pure sine) with
# a per-role phase so the joints decorrelate. 'quasi_static' is the SAME machinery run very slowly
# (velocity ~ 0 -> every sample is a gravity measurement, for Kt/CoM/Coulomb); 'dynamic' chirps
# faster to excite inertia + viscous friction. The WHOLE planned trajectory is workspace-validated
# up front (envelope pre-check) so the run cannot start into unsafe space. See the plan.
MEASURE_DEFAULTS = dict(
    leg="right", profile="dynamic", duration=20.0, ramp=2.0, max_track_err=30.0,
    hold_other=True, override=False,
    amp=dict(abd=8.0, cam=12.0, thigh=12.0),
    f0=dict(abd=0.05, cam=0.05, thigh=0.05),
    f1=dict(abd=0.40, cam=0.50, thigh=0.50),
    phase=dict(abd=0.0, cam=1.5708, thigh=3.1416),
)
MEASURE_ENVELOPE_SAMPLES = 480          # trajectory samples validated before a run may start

# No-load OUTPUT speed per role, deg/s: abduction is an AK60-39 (10.3 rad/s), cam and thigh are
# AKE90-8 (22 rad/s) — the same 1261 deg/s the PERIOD_MIN argument above is built on.
NO_LOAD_DPS = {"abd": 590.0, "cam": 1261.0, "thigh": 1261.0}

# What a DEFAULT excitation should claim of the hardware, on both axes at once: `frac` of the safe
# travel the leg actually has around its current pose, and `frac` of the motor's no-load speed.
# Amplitude and frequency are not independent — a sine of amplitude A at f Hz peaks at 2*pi*f*A
# deg/s — so the two couple, and asking for more range costs you frequency. Measurements taken at
# 0.6 Hz / 9 deg put only 0.7-4.8% of the drive current into the qddot column (the rest was Coulomb
# friction), which is why the identified inertia was garbage: excitation, not estimator.
MEASURE_FRAC = 0.8
# Ceiling on chirp frequency, and the SINGLE source of truth: _merge_measure_spec clamps f0/f1 to
# it. It used to be 3.0 mirrored by a hard-coded 3.0 in that clamp, so a 9 Hz sweep typed into the
# web UI was silently executed as a 3 Hz one (2026-08-19: two runs saved as *_9hz are bit-for-bit
# 0.05->3 Hz chirps -- 0.12% of the command energy sat above 3 Hz, i.e. none).
# 15 Hz because the drive now closes at ~4.7-5.0 Hz on both legs, so the interesting part of the
# response -- gain crossover and the phase margin that goes with it -- lives at 5-12 Hz and was
# entirely outside the old window. The measurement CANNOT see a margin it never excites.
# Not higher than TICK_HZ / 13.3: the command stream and the log both run at the loop rate, and
# below ~13 samples per cycle the commanded "sine" degrades into a staircase. That was 15 Hz on the
# old 200 Hz loop; on the 100 Hz loop it is 7.5 Hz, which no longer reaches the top of that band.
# NOTE this raises what a HAND-TYPED spec may ask for. measure_defaults() still sizes amplitude
# against no-load speed and predicted tracking error, but a manual spec bypasses that sizing --
# at 12 Hz, 15 deg peaks at 1131 deg/s, which is 90% of no-load for cam/thigh and ~192% for
# abduction. Type the amplitude DOWN when you raise the frequency; the max_speed and max_track_err
# trips are the net, and a latching trip costs the whole run.
MEASURE_F_MAX = round(TICK_HZ / 13.3, 1)
MEASURE_F_STATIC = 0.03                 # quasi-static: velocity ~ 0, every sample is gravity

# Measured closed-loop response of the drive's POSITION loop (swept-sine on all six joints,
# 2026-08-05 measure_*_dyn_2.npz). It is a first-order roll-off at 0.8 Hz plus ~25 ms of transport
# delay, and it is the same on both legs to two decimals -- 0.71 gain / -48 deg at 0.8 Hz, 0.50/-71
# at 1.4, 0.37/-86 at 2.0, 0.28/-104 at 2.9. This is the REAL ceiling on excitation: above ~1 Hz the
# commanded chirp is mostly not executed, and the un-executed part IS the tracking error.
POS_LOOP_BW_HZ = 0.8
POS_LOOP_DELAY_S = 0.025
# Keep predicted tracking error to this fraction of max_track_err. The trip is latching and costs a
# whole run, so leave real headroom: a 32.4 deg abduction sweep reached 30.0 deg of error at 1.2 Hz
# and e-stopped the right leg mid-run.
MEASURE_TRACK_FRAC = 0.55


def _pos_loop_error_ratio(f):
    """|1 - G(f)| for the position loop: the fraction of a commanded sine amplitude that shows up as
    tracking error. ~0 when the drive tracks, ->1 once it has given up and stopped following."""
    if f <= 0.0:
        return 0.0
    g = 1.0 / np.hypot(1.0, f / POS_LOOP_BW_HZ)
    phi = -np.arctan2(f, POS_LOOP_BW_HZ) - 2.0 * np.pi * f * POS_LOOP_DELAY_S
    return float(abs(1.0 - g * np.exp(1j * phi)))


class RobotDaemon(threading.Thread):
    def __init__(self, interface="socketcan", mock=False, calib=None, wstore=None, fklut=None,
                 bb=None, balance_file=None, anchor_file=None, can_backend=None,
                 pelvis_lut_file=None):
        super().__init__(daemon=True, name="RobotDaemon")
        self.interface = interface
        self.mock = mock
        # "raw" (canio.RawCanBus) or "python-can"; server.py --can-backend. See canio.CANIO_BACKEND.
        self.can_backend = can_backend or canio.CANIO_BACKEND
        self.calib = calib
        self.wstore = wstore
        self.fklut = fklut
        # The flight recorder. None is a fully supported configuration: every call site goes
        # through the tiny _bb_* helpers below, so the robot runs identically without it.
        self.bb = bb

        self.lock = threading.Lock()
        self.estop_event = threading.Event()
        self.stop_event = threading.Event()

        # -------- requests (web -> daemon, guarded by self.lock) --------
        self._req_mode = None
        self._req_clear_estop = False
        self._manual_targets = {}          # name -> desired normalized deg
        self._manual_override = False
        self._slew_dps = DEFAULT_SLEW_DPS
        self._home_active = False           # slow guided move engaged (feasibility-net checked)
        self._home_kind = "stand"           # "stand" (Home) or "center" (max-room pose) — label only
        self._bal = None                    # balance.Balancer while ⚖ Balance runs (MANUAL only)
        self._bal_pub = None                # its last outputs, for the snapshot
        self._bal_trim = {"pitch_deg": 0.0, "com_x_mm": 0.0, "com_y_mm": 0.0}   # survives restarts
        self._joint_trim = {n: 0.0 for n in paths.MOTOR_NAMES}   # per-joint standing-pose trim
        self._bal_gains = {k: balance.DEFAULTS[k] for k in balance.TUNABLE}
        # MANUAL hold law: SET_POS (drive's servo loop) or the MIT frame at these gains per role
        self._hold_mit = False
        self._hold_gains = {r: dict(g) for r, g in HOLD_GAINS_DEFAULT.items()}
        self._hold_note = ""                # why a joint fell back to SET_POS on the last tick
        self._mit_engaged = False           # a MANUAL MIT frame went out since the last LIMP
        # trims + gains + hold law persisted here (server passes data/balance.json; tests pass nothing)
        self._bal_file = balance_file
        self._load_balance_settings()
        self._stand_hold = False            # holding the (trimmed) standing pose: trims re-pose it
        # pelvis slider: active / requested and ramped offset (mm) / freeze + reason / the pose
        # the offsets are added to (the trimmed standing pose at activation, never the current one)
        self._pelvis = dict(active=False, req_mm=0.0, cur_mm=0.0, frozen=False, why="", base=None,
                            homing=False, relax=False)
        self._pelvis_cap = None             # a running "capture this point" window (tick fills it)
        self._pelvis_lut, self._pelvis_lut_why = pelvismod.PelvisLut.load(
            pelvis_lut_file or pelvismod.LUT_FILE)
        self._home_relax = False            # guided move started from a pose the band net rejects
        self._home_slew = 20.0
        self._sine = {n: dict(enabled=False, a=-10.0, b=10.0, freq=0.3, _blend0=None)
                      for n in paths.MOTOR_NAMES}
        self._playback_req = None          # dict: params + 'data'
        self._playback_patch = None
        self._record_cmds = []             # (cmd, leg) tuples
        self._thermal_req = None           # dict: burst spec (motor, amps, duration_s)
        self._thermal_stop = False
        self._therm = None                 # live burst state; see thermal_start/_tick_thermal
        self._wiggle_req = None            # dict: identify spec (motor, amp_deg, duration_s)
        self._wiggle_stop = False
        # NOT _ident: RobotDaemon is a threading.Thread and Thread._set_ident() assigns
        # self._ident = get_ident(). That collision cost an afternoon on 2026-08-28 -- the
        # daemon crashed publishing an int as if it were the wiggle state.
        self._wiggle = None                # live identify state; see identify_start
        self._plan_cache = None            # (key, t_mono, result) -- see IDENT_PLAN_CACHE_S
        # deliberately not restored from anywhere: see BYPASS_NAMES
        self.bypass = {n: False for n in BYPASS_NAMES}
        self._pol_req = None               # dict: a request already validated by policy_arm
        self._policy_worker_opts = {}      # tests only: policy_worker.worker_main's opts
        self._pol_stop = None              # "soft" | "hard", consumed by _tick_policy
        self._pol_run_req = None           # v2 run/stop flag posted by the panel; see policy_set_run
        self._pol_speed_req = None         # joystick speed (m/s) posted by the panel; see policy_set_speed
        self._pol_zero_heading = False     # "this way is straight ahead"; see policy_zero_heading
        self._pol = None                   # live/finished policy run; see _start_policy
        self._pol_arming = False           # policy_arm in progress (its timing probe included)
        self._pol_deadman = 0.0            # monotonic stamp of the last panel keepalive
        self._measure_req = None           # dict: excitation spec (MEASURE_DEFAULTS merged)
        self._measure_stop = False         # request to end the active excitation (keep the log)

        # -------- daemon-internal state --------
        self.mode = "LIMP"
        self.estop_reason = ""
        self.loop_error = None
        self.buses = {}
        self.motors = []                   # pt.Motor list in paths.MOTOR_NAMES order
        self.by_name = {}
        self.motors_by_bus = {}
        self.side_groups = {}
        self._held = {}                    # name -> commanded normalized target (MANUAL)
        self._last_cmd_raw = {}            # name -> last raw SET_POS (tracking-error guard)
        self._pb = None                    # playback state dict
        self._meas = None                  # MEASURE excitation + high-rate log buffers
        self._rec = dict(kind=None, active=False, leg=None, buf_t=[], buf_p=[], t0=0.0,
                         takes={"right": [], "left": []}, segments={"right": [], "left": []},
                         centers={"right": None, "left": None}, outside=False)
        self._last_reject = ""             # last workspace-check refusal (surfaced in snapshot)
        # The Sense HAT is created by the server AFTER the daemon (so a wedged I2C bus can never
        # delay motor bring-up), so it is attached rather than passed in. None is supported
        # everywhere; only POLICY needs it, and it refuses to arm without one unless told to.
        self.sense = None
        self._rx_at = {}                   # motor name -> t_mono of its last status frame
        self._tick_mono = 0.0              # this tick's monotonic stamp (read by _stream_limp)
        self._force_until = 0.0            # keep streaming the zero-gain force frame until here
        self._tick_count = 0
        self._slip_count = 0
        self.ring = ringbuffer.TelemetryRing()
        self.snapshot = {"daemon_alive": False, "mode": "LIMP"}
        self._cap = None                   # latest plain-data capture from the control loop
        self._cap_ver = 0
        self._snap_ver = -1                # version self.snapshot was formatted from
        self._started_ok = threading.Event()

        # -------- black box + pre-move guard state --------
        self._bb_prev_mono = None
        self._bb_buf = [[0.0] * paths.N_MOTORS for _ in range(8)]   # reused: zero alloc per tick
        self._zero_epoch_at_start = getattr(calib, "zero_epoch", 0) if calib else 0
        self._cmd_zero_epoch = None        # zero_epoch in force when we last commanded absolutely
        # The anchor the PREVIOUS process left behind, frozen for our whole lifetime: it is the
        # evidence the guard weighs at startup and it must not quietly become the pose we are
        # writing ourselves, or it would always match and prove nothing. self._anchor is the live
        # writer; self._anchor_at_start is the witness.
        # anchor_file is injectable so a test daemon never writes into the operator's data/ --
        # the fixtures promise "NO writes to the real data directory" and a heartbeat is a write.
        self._anchor = calibmod.PoseAnchor.load(anchor_file)
        self._anchor_at_start = calibmod.PoseAnchor.load(anchor_file)
        self._continuity_ok = False        # latched once the startup comparison has been passed
        self._raw_prev = [None] * paths.N_MOTORS      # continuity watchdog
        self._raw_jumps = []               # discontinuities seen since the last zero capture
        self._jump_epoch = self._zero_epoch_at_start
        self._hold_until = 0.0             # (a) hold-before-move deadline
        self._hold_raw = {}                # raw pose measured at the instant we left LIMP
        self._travel = {}                  # (d) |raw| travelled since the guided move started
        self._travel_prev = {}
        self._guard_latched = ""           # why the last activation was refused (UI + snapshot)
        self._guard_detail = {}
        self._guard_logged = (None, -1e9)
        self._was_homing = False
        self._warn_last = {}               # warn-level trigger debounce
        self._bb_status = {"alive": False}
        self._can_err_seen = 0             # canio send-failure counter, sampled per tick
        self._can_err_last = ("", "")
        self._can_err_logged = -1e9
        self._can_bad_ticks = 0

    # ================================================================= web-facing API
    def request_mode(self, mode):
        with self.lock:
            self._req_mode = mode

    def estop(self, reason="user e-stop"):
        with self.lock:
            self.estop_reason = reason
        self.estop_event.set()

    def clear_estop(self):
        with self.lock:
            self._req_clear_estop = True

    def _widen_to_workspace(self, side, role, lo, hi):
        """Widen (lo, hi) to the DEMONSTRATED envelope of this leg's workspace, +HARD_WIDEN_DEG.

        For the knee pair this is the bounding box of the grid's OCCUPIED cells, not the extent of
        the array. The two used to be the same thing because the array was built to hug the swept
        samples, but the editor can now grow the canvas past the sweep so a region can be drawn out
        to where the leg actually reaches -- and a canvas that has merely been made bigger is not a
        demonstration of anything. Sizing off the array would let empty padding quietly push the
        never-exceed clamp outwards, which is the one thing a clamp must not do."""
        leg = self.wstore.legs.get(side) if self.wstore else None
        if not leg:
            return lo, hi
        if role == "abd":
            olo, ohi = leg["abd_observed"]
            return min(lo, olo - HARD_WIDEN_DEG), max(hi, ohi + HARD_WIDEN_DEG)
        if "knee_grid" not in leg:
            return lo, hi
        # The occupied bounding box is CACHED on the leg dict (workspace.occupied_box, refreshed
        # by WorkspaceStore._rebuild_limits on every edit). This is the hot path -- _validate_pose
        # asks for hard bounds once per joint and measure_defaults validates 480 poses per request
        # -- and scanning the grid here instead cost 45x per call, which on the Pi was seconds per
        # request and showed up as "control process unreachable" from the UI proxy's 4 s timeout.
        box = leg.get("knee_occupied")
        if box is None:
            box = wsmod.occupied_box(leg.get("knee_grid"))    # older dict, or never rebuilt
        if box is None:                             # an empty grid demonstrates nothing
            return lo, hi
        i0, i1, j0, j1 = box
        c0, c1 = (i0, i1) if role == "cam" else (j0, j1)
        o = leg["knee_cam_origin"] if role == "cam" else leg["knee_thigh_origin"]
        r = leg["knee_grid_deg"]
        return (min(lo, o + c0 * r - HARD_WIDEN_DEG),
                max(hi, o + (c1 + 1) * r + HARD_WIDEN_DEG))

    def _hard_bounds(self, side, role):
        """(lo, hi) never-exceed clamp: HARD_CLAMP, widened by the demonstrated workspace."""
        return self._widen_to_workspace(side, role, -HARD_CLAMP[role], HARD_CLAMP[role])

    def _nominal_bounds(self, side, role):
        """(lo, hi) for the UI to span -- sliders, the editor's opening view and how far a region
        may be drawn. The CAD guess widened by what has been demonstrated, never the +-180 deg
        refusal threshold: a slider that spans the never-exceed clamp is a loaded gun with a long
        trigger, and the operator asked for room to draw, not room to drag."""
        lo, hi = self._widen_to_workspace(side, role, -NOMINAL_RANGE[role], NOMINAL_RANGE[role])
        h_lo, h_hi = self._hard_bounds(side, role)
        return max(lo, h_lo), min(hi, h_hi)

    def _validate_pose(self, targets, override, net=True):
        """Check a FULL normalized pose {name: deg} (hard clamps + workspace / feasibility).
        Called from HTTP threads at request time so refusals are immediate and the daemon never
        chases an out-of-band target. net=False skips the feasibility net (a pelvis slider whose
        standing pose the net itself rejects, like Home's relax); the hard clamps always apply."""
        for n, v in targets.items():
            side, role = paths.split_name(n)
            lo, hi = self._hard_bounds(side, role)
            if not lo <= v <= hi:
                return False, f"{n} {v:+.1f} deg exceeds the hard limit [{lo:+.0f}, {hi:+.0f}]"
        # NB the hard-limit loop above has already run and is not bypassable -- only the
        # workspace/feasibility half below can be switched off.
        limits = (self.wstore.limits
                  if (self.wstore and not override and not self.bypass["workspace"]) else None)
        if limits is not None:
            for side in paths.SIDES:
                if not limits.has_leg(side):
                    continue
                ok, reason = limits.validate(side, targets[f"{side}.abd"],
                                             targets[f"{side}.cam"], targets[f"{side}.thigh"])
                if not ok:
                    return False, reason
        if override and net and self.fklut is not None and self.fklut.available:
            for side in paths.SIDES:
                ok, reason = self.fklut.feasible_check(side, targets[f"{side}.cam"],
                                                       targets[f"{side}.thigh"])
                if not ok:
                    return False, reason
        return True, ""

    def _merged_pose(self, updates):
        """Current held/desired pose merged with an update dict -> full 6-name pose."""
        with self.lock:
            base = {n: self._manual_targets.get(
                        n, self._held.get(n, self.calib.norm(n, self.by_name[n].pos)
                                          if self.by_name and self.by_name[n].pos is not None
                                          else 0.0))
                    for n in paths.MOTOR_NAMES}
        base.update({k: float(v) for k, v in (updates or {}).items() if k in base})
        return base

    def manual_update(self, targets=None, override=None, slew_dps=None):
        """Returns (ok, reason). Targets are validated as a full pose BEFORE being accepted;
        ENTERING manual additionally requires the current pose itself to be inside the safe set
        (else the hold command would be refused every tick) — backdrive the leg into the green
        region first, extend the workspace, or use override."""
        with self.lock:
            eff_override = self._manual_override if override is None else bool(override)
        if self.mode != "MANUAL" and self.by_name \
                and all(m.pos is not None for m in self.motors):
            pose_now = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
            ok, reason = self._validate_pose(pose_now, eff_override)
            if not ok:
                reason = ("cannot enter manual hold: the leg's CURRENT pose is outside the safe "
                          "workspace (" + reason + ") — backdrive it inside the green region, "
                          "extend the workspace in the editor, or use override")
                with self.lock:
                    self._last_reject = reason
                return False, reason
        if targets:
            pose = self._merged_pose(targets)
            ok, reason = self._validate_pose(pose, eff_override)
            if not ok:
                with self.lock:
                    self._last_reject = reason
                return False, reason
        with self.lock:
            if targets:
                self._manual_targets.update({k: float(v) for k, v in targets.items()
                                             if k in self.by_name})
                self._home_active = False           # user jogging cancels a homing move
                self._bal = None                    # ... and balancing
                self._stand_hold = False            # ... and it no longer holds the stand
                self._pelvis_drop()                 # ... and the pelvis slider
            if override is not None:
                self._manual_override = bool(override)
            if slew_dps is not None:
                self._slew_dps = float(np.clip(slew_dps, 5.0, 240.0))
            self._req_mode = "MANUAL"
        return True, ""

    def sine_update(self, actuator, enabled=None, a=None, b=None, freq=None):
        if actuator not in self._sine:
            return False, f"unknown actuator {actuator}"
        with self.lock:
            s = dict(self._sine[actuator])
            override = self._manual_override
        if a is not None:
            s["a"] = float(a)
        if b is not None:
            s["b"] = float(b)
        will_enable = s["enabled"] if enabled is None else bool(enabled)
        if will_enable:
            # both endpoints must be reachable with the other joints where they are now
            for v in (s["a"], s["b"]):
                ok, reason = self._validate_pose(self._merged_pose({actuator: v}), override)
                if not ok:
                    with self.lock:
                        self._last_reject = reason
                    return False, f"sine endpoint {v:+.1f}: {reason}"
        with self.lock:
            st = self._sine[actuator]
            st["a"], st["b"] = s["a"], s["b"]
            if freq is not None:
                st["freq"] = float(np.clip(freq, 0.01, 3.0))
            if enabled is not None:
                if enabled and not st["enabled"]:
                    st["_blend0"] = time.time()
                st["enabled"] = bool(enabled)
            self._home_active = False               # touching sine cancels a homing move
            self._bal = None                        # ... and balancing
            self._stand_hold = False
            self._pelvis_drop()
            self._req_mode = "MANUAL"
        return True, ""

    def _pose_rejected_by_band(self):
        """Does the CURRENT pose already fail the assembly-band net? A guided move that starts here
        has to be allowed to leave it (see _tick_manual), or the robot is pinned where it stands."""
        if self.fklut is None or not self.fklut.available or not self.by_name:
            return False
        if any(m.pos is None for m in self.motors):
            return False
        pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
        for side in paths.SIDES:
            ok, _ = self.fklut.feasible_check(side, pose[f"{side}.cam"], pose[f"{side}.thigh"])
            if not ok:
                return True
        return False

    def home(self, slew_dps=None):
        """Slowly drive every joint to the standing pose (_stand_targets: HOME_POSE_DEG, the
        equilibrium measured on the robot on 2026-11-30, plus the trims). Same move whether MANUAL
        holds with SET_POS or with the MIT law: only the law at the drive differs. Trusts the pose: it slews under the physical-feasibility net (like override) rather
        than the eroded gait polygon, so it still gets there when the stance sits a degree or so
        outside the hand-drawn safe region."""
        ok, why = self._activation_allowed()
        if not ok:
            with self.lock:
                self._last_reject = why
            return False, why
        relax = self._pose_rejected_by_band()
        with self.lock:
            self._manual_targets = self._stand_targets()
            self._bal = None
            self._pelvis_drop()
            self._stand_hold = True
            self._home_active = True
            self._home_kind = "stand"
            self._home_relax = relax
            self._home_slew = float(np.clip(slew_dps if slew_dps else 20.0, 5.0, 120.0))
            for s in self._sine.values():
                s["enabled"] = False
            self._req_mode = "MANUAL"
        return True, ""

    def _policy_bundle_and_map(self, fname):
        """(bundle, jointmap, "") or (None, None, why) for a bundle file name. No validation of
        the bundle beyond loading it: policy_arm does the rest."""
        fname = os.path.basename(str(fname or ""))
        if not fname.endswith(".npz") or not fname[:-4]:
            return None, None, "a policy bundle is a .npz file"
        path = paths.find_policy_bundle(fname)
        if path is None:
            return None, None, "no bundle {!r} in data/policies/ or deploy/bundles/".format(fname)
        try:
            from bundle import Bundle
            b = Bundle.load(path)
        except Exception as e:                              # noqa: BLE001 -- surfaced as data
            return None, None, "not a loadable policy bundle: {}".format(e)
        try:
            jm = JM.JointMap.load(os.path.join(paths.DEPLOY, "deploy_map.json"))
        except OSError:
            return None, None, ("controller/deploy/deploy_map.json does not exist -- run "
                                "controller/deploy/make_deploy_map.py")
        except (ValueError, KeyError) as e:
            return None, None, "deploy_map.json is unreadable: {}".format(e)
        return b, jm, ""

    def _policy_stand_targets(self, b, jm):
        """The pose a policy run starts from, as MANUAL targets: the bundle's default_motor_pos
        (the stance the simulation settled into under gravity at drive_kp, which is where every
        training episode was reset), in normalized degrees. No trim, no CoM trim: the policy
        never sees either, so neither may move the pose it is handed."""
        norm = jm.to_norm_deg(np.asarray(b["default_motor_pos"], float))
        return {n: float(norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)}

    def policy_pose(self, fname, slew_dps=None):
        """"Pose politique": slowly drive every joint to the policy's start pose
        (_policy_stand_targets) in MANUAL, the same guided SET_POS slew as Home. Do it with the robot
        hung in the harness, then lower it onto its soles: SET_POS holds the pose rigidly, and the
        arm then hands over from there without moving. HOME_POSE_DEG is untouched -- Home and
        balance.py still use it."""
        ok, why = self._activation_allowed()
        if not ok:
            with self.lock:
                self._last_reject = why
            return False, why, {}
        b, jm, why = self._policy_bundle_and_map(fname)
        if b is None:
            return False, why, {}
        targets = self._policy_stand_targets(b, jm)
        for n, v in targets.items():
            lo, hi = self._hard_bounds(*paths.split_name(n))
            if not lo <= v <= hi:
                return False, ("the policy pose puts {} at {:+.1f} deg, outside its hard limit "
                               "[{:+.0f}, {:+.0f}] -- the joint map or the calibration is wrong"
                               .format(n, v, lo, hi)), {}
        if self.fklut is not None and self.fklut.available:
            for side in paths.SIDES:
                ok, why = self.fklut.feasible_check(side, targets[f"{side}.cam"],
                                                    targets[f"{side}.thigh"])
                if not ok:
                    return False, "the policy pose is not physically assemblable: {}".format(why), {}
        relax = self._pose_rejected_by_band()
        with self.lock:
            self._manual_targets = dict(targets)
            self._bal = None
            self._pelvis_drop()
            self._stand_hold = False            # a trim must not re-pose it: the policy sees none
            self._home_active = True
            self._home_kind = "policy"
            self._home_relax = relax
            self._home_slew = float(np.clip(slew_dps if slew_dps else 20.0, 5.0, 120.0))
            for s in self._sine.values():
                s["enabled"] = False
            self._req_mode = "MANUAL"
        self._bb_event("policy.pose", file=os.path.basename(str(fname)),
                       targets={k: round(v, 2) for k, v in targets.items()})
        return True, "", {k: round(v, 2) for k, v in targets.items()}

    # ---------------------------------------------------------------- ⚖ balance (balance.py)
    def balance_start(self):
        """Start the IMU balance loop around the standing pose. Refused unless the robot is already
        HOLDING the standing pose in MANUAL (press 🏠 Home first) and the IMU is live: the loop
        trims a pose by a few degrees, it is not a way to get there."""
        if self.mode != "MANUAL":
            return False, "balance runs from MANUAL: press 🏠 Home first (it stands the robot up)"
        with self.lock:
            homing = self._home_active
        pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items() if m.pos is not None}
        if len(pose) != paths.N_MOTORS:
            return False, "a drive is silent"
        with self.lock:
            stand = self._stand_targets()
        off = {n: pose[n] - stand[n] for n in paths.MOTOR_NAMES}
        worst = max(off, key=lambda n: abs(off[n]))
        if abs(off[worst]) > BALANCE_START_TOL_DEG:
            return False, (f"not at the standing pose ({worst} is {off[worst]:+.1f} deg off, limit "
                           f"{BALANCE_START_TOL_DEG:.0f}){' — Home is still moving' if homing else ''}: "
                           "press 🏠 Home and wait for it to arrive")
        imu = self._balance_imu(max_age=0.1)
        if imu is None:
            return False, ("no live IMU attitude (server started with --no-sensors, or the Sense "
                           "HAT is not publishing) — balance needs it")
        mount = getattr(self.sense, "mount", None)
        if mount is not None and not getattr(mount, "calibrated", True):
            return False, ("the IMU mount is not calibrated: its attitude is in CHIP axes, not the "
                           "robot's — run the mount calibration in the sensor panel first")
        if mount is not None and getattr(mount, "conflict", False):
            return False, ("the IMU axis tilts disagree (fore/aft vs left/right would make a mirror) "
                           "— flip or redo one pair in the Gyro calibration panel first")
        pitch, roll, _, _ = imu
        with self.lock:
            bal = balance.Balancer(self._stand_pose(), **self._bal_gains)
        if bal.falling(pitch, roll):
            return False, f"the IMU reads the robot tilted {pitch:+.1f} / {roll:+.1f} deg (pitch/roll)"
        with self.lock:
            bal.set_trim(**self._bal_trim)
            self._bal = bal
            self._pelvis_drop()
            self._home_active = False
            self._manual_override = False
            for s in self._sine.values():
                s["enabled"] = False
        self._bb_event("balance.start", pitch=pitch, roll=roll, trim=dict(self._bal_trim),
                       gains=dict(bal.p))
        return True, ""

    def balance_stop(self, why="stopped by operator"):
        """Stop balancing and HOLD where it is (not limp): the targets freeze at the last command,
        held as a guided hold like Home's (feasibility net), because the standing pose need not
        be inside a safe workspace that was drawn before the drives were zeroed at homing."""
        with self.lock:
            was = self._bal is not None
            self._bal = None
            self._manual_targets.update(self._held)
            if was:
                self._home_active, self._home_kind, self._home_relax = True, "balance_hold", False
                self._home_slew = 20.0
        if was:
            self._bb_event("balance.stop", reason=why)
        return True, ""

    def balance_trim(self, com_x_mm=None, com_y_mm=None, pitch_deg=None):
        """Operator trims (balance.Balancer.set_trim): where the CoM sits on the soles, and the
        pitch the torso is held at. Kept across stop/start and restarts, clipped to the balancer's
        ranges. The CoM trims shape the STANDING POSE itself, PID or not: Home drives to the trimmed
        pose, and while the robot holds it (Home arrived, or Balance stopped) a trim change re-poses
        it at Home's slew. The pitch trim is only the loop's setpoint."""
        with self.lock:
            probe = balance.Balancer(STAND_POSE_DEG)
            probe.set_trim(**self._bal_trim)
            probe.set_trim(pitch_deg=pitch_deg, com_x_mm=com_x_mm, com_y_mm=com_y_mm)
            self._bal_trim = dict(probe.trim)
            if self._bal is not None:
                self._bal.set_trim(**self._bal_trim)
            elif self._stand_hold and self.mode == "MANUAL":
                self._manual_targets = self._stand_targets()
                self._home_active, self._home_kind, self._home_relax = True, "stand", False
                self._home_slew = 20.0
            out = dict(self._bal_trim)
        self._save_balance_settings()
        return out

    def joint_trim(self, trims):
        """Per-joint standing-pose trim, {motor: deg}, clipped to +-JOINT_TRIM_LIMIT_DEG.

        Behaves like the CoM trim it sits next to: kept across stop/start and restarts, and if the
        robot is currently HOLDING the standing pose it re-poses at Home's slow slew rather than
        waiting for the next Home. A running ⚖ Balance loop is re-based on the spot, so the loop
        keeps regulating around the pose the operator just asked for instead of fighting back to
        the old one.

        Returns (trims, note). The note is advisory, never a refusal: the trim is clipped to a
        range the joint can physically take, and Home drives there under the feasibility net that
        already guards every guided move."""
        bad = [k for k in trims if k not in self._joint_trim]
        if bad:
            return None, "unknown motor(s): " + ", ".join(sorted(bad))
        lim = JOINT_TRIM_LIMIT_DEG
        with self.lock:
            for n, v in trims.items():
                if v is not None:
                    self._joint_trim[n] = float(np.clip(float(v), -lim, lim))
            pose = self._stand_pose()
            out = dict(self._joint_trim)
            if self._bal is not None:
                # balance.Balancer.stand is the pose it regulates AROUND (see its targets()):
                # rewriting it moves the setpoint without disturbing the integrator or the
                # filtered rates, so the loop keeps its state and simply holds the new pose.
                self._bal.stand = {n: float(v) for n, v in pose.items()}
            elif self._stand_hold and self.mode == "MANUAL":
                self._manual_targets = self._stand_targets()
                self._home_active, self._home_kind, self._home_relax = True, "stand", False
                self._home_slew = 20.0
        note = ""
        for side in paths.SIDES:
            if self.fklut is not None and getattr(self.fklut, "available", False):
                ok, _ = self.fklut.feasible_check(side, pose[f"{side}.cam"], pose[f"{side}.thigh"])
                if not ok:
                    note = (f"the trimmed {side} knee pose (cam {pose[side + '.cam']:+.1f}, thigh "
                            f"{pose[side + '.thigh']:+.1f}) is outside the linkage's feasible band "
                            f"— Home will refuse to go there")
        self._save_balance_settings()
        self._bb_event("joint.trim", trim=out, stand_pose=pose, note=note,
                       note_kind="advisory", mode=self.mode,
                       balancing=self._bal is not None,
                       note_detail="per-joint standing-pose trim; never applied to a policy run")
        return out, note

    def balance_gains(self, **gains):
        """Live-tune the loop (balance.TUNABLE: kp, kd, ki, kp_roll, kd_roll), clipped to
        balance.GAIN_RANGE. Applies to a running loop at once, and to every later start."""
        with self.lock:
            for k, v in gains.items():
                if k in balance.TUNABLE and v is not None:
                    lo, hi = balance.GAIN_RANGE[k]
                    self._bal_gains[k] = float(np.clip(float(v), lo, hi))
            if self._bal is not None:
                self._bal.p.update(self._bal_gains)
            out = dict(self._bal_gains)
        self._save_balance_settings()
        self._bb_event("balance.gains", **out)
        return out

    # ---------------------------------------------------------------- pelvis slider (pelvis.py)
    def _pelvis_pose(self, base, mm):
        """The full 6-joint pose for offset `mm`: base + the table's cam/thigh offsets."""
        pose = dict(base)
        for n, v in self._pelvis_lut.offsets(mm).items():
            pose[n] = base[n] + v
        return pose

    def _pelvis_start(self, pose, base, cmd=None):
        """(mm, worst joint, its error deg): where the slider picks up. The table offset whose pose
        is nearest the COMMANDED pose `cmd` (largest per-joint error over all six; the measured
        `pose` when no full command is given), within the feasible range, and the MEASURED pose's
        largest error from that table pose -- what the start tolerance is checked on. Matching the
        command rather than the measurement keeps the sag under load (~1 deg on the cams) from
        moving the start: Home's HOME_POSE_DEG is the +70 mm entry."""
        lut = self._pelvis_lut
        names = list(paths.MOTOR_NAMES)
        ref = cmd if cmd and all(n in cmd for n in names) else pose
        grid = lut.offset[(lut.offset >= lut.feasible[0] - 1e-9)
                          & (lut.offset <= lut.feasible[1] + 1e-9)]
        table = np.empty((grid.size, len(names)))
        for j, n in enumerate(names):
            d = np.interp(grid, lut.offset, lut.dnorm[n]) if n in lut.dnorm else 0.0
            table[:, j] = base[n] + d
        dist = np.abs(np.array([ref[n] for n in names], float) - table)
        dist[np.isnan(dist)] = np.inf
        i = int(np.argmin(np.max(dist, axis=1)))
        err = np.array([pose[n] for n in names], float) - table[i]
        j = int(np.argmax(np.abs(err)))
        return float(grid[i]), names[j], float(err[j])

    def _pelvis_drop(self):
        """Another MANUAL action took over (caller holds self.lock): the slider lets go, the pose
        that action commands wins. Nothing moves because of this."""
        p = self._pelvis
        if p["active"]:
            p.update(active=False, homing=False)
            return True
        return False

    def pelvis_set(self, offset_mm, _homing=False):
        """Ask for a pelvis offset (mm, + = pelvis forward over the feet). Returns (ok, why).

        Refused outside MANUAL, without a valid table, outside the table's feasible range, during
        ⚖ Balance, without a live IMU (the pitch guard needs it), and -- on the first request -- unless
        the robot stands on one of the table's poses (_pelvis_start; 🏠 Home puts it at +70 mm).
        The offset is always added to the trimmed MODEL standing pose (_model_stand_targets), the
        pose the table was built around, so it always means the same thing; the ramp starts from
        the offset the robot is found at, not from 0. The whole path from the current
        offset to the request is checked like a manual target (_validate_pose, feasibility net)
        before it is accepted. A frozen slider stays frozen: resume or send it home."""
        lut = self._pelvis_lut
        if lut is None:
            return False, self._pelvis_lut_why
        if self.mode != "MANUAL":
            return False, "the pelvis slider works in MANUAL: press 🏠 Home first"
        try:
            req = float(offset_mm)
        except (TypeError, ValueError):
            return False, "offset_mm must be a number"
        if not np.isfinite(req):
            return False, "offset_mm must be a finite number"
        req = lut.snap(req)
        if not lut.inside(req):
            return False, (f"{req:+.0f} mm is outside the table's feasible range "
                           f"[{lut.feasible[0]:+.0f}, {lut.feasible[1]:+.0f}] mm")
        if not _homing:
            if self._balance_imu() is None:
                return False, ("no live IMU attitude: the pelvis slider freezes on pitch, it needs "
                               "the Sense HAT running")
            mount = getattr(self.sense, "mount", None)
            if mount is not None and (not getattr(mount, "calibrated", True)
                                      or getattr(mount, "conflict", False)):
                return False, ("the IMU mount is not calibrated (or its tilts conflict): the pitch "
                               "guard would read chip axes -- run the mount calibration in the "
                               "sensor panel first")
        with self.lock:
            if self._bal is not None:
                return False, "⚖ Balance is running: stop it first"
            p = dict(self._pelvis)
            if not p["active"]:
                base = self._model_stand_targets()
                cmd = dict(self._manual_targets or {})
        if not p["active"]:
            pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()
                    if m.pos is not None}
            if len(pose) != paths.N_MOTORS:
                return False, "a drive is silent"
            start_mm, worst, err = self._pelvis_start(pose, base, cmd)
            if abs(err) > PELVIS_START_TOL_DEG:
                return False, (f"not on the pelvis table (nearest {start_mm:+.0f} mm: {worst} is "
                               f"{err:+.1f} deg off, limit {PELVIS_START_TOL_DEG:.0f}): press 🏠 Home "
                               "and wait for it to arrive")
            # Home's rule: if the feasibility net rejects the standing pose ITSELF (a model_map that
            # does not fit this robot), it cannot judge offsets around it either -- run on the hard
            # clamps and the tracking trip, as Home does to get there, and say so in the state
            relax = any(not self.fklut.feasible_check(side, base[f"{side}.cam"],
                                                      base[f"{side}.thigh"])[0]
                        for side in paths.SIDES) if (
                self.fklut is not None and getattr(self.fklut, "available", False)) else False
            p.update(base=base, cur_mm=start_mm, relax=relax)
        a, b = sorted((p["cur_mm"], req))
        for mm in list(np.arange(a, b, lut.step)) + [b]:
            ok, why = self._validate_pose(self._pelvis_pose(p["base"], float(mm)), True,
                                          net=not p["relax"])
            if not ok:
                with self.lock:
                    self._last_reject = f"pelvis {mm:+.0f} mm: {why}"
                return False, f"pelvis {mm:+.0f} mm: {why}"
        with self.lock:
            if self.mode != "MANUAL" or self._bal is not None:
                return False, "MANUAL ended meanwhile"
            q = self._pelvis
            first = not q["active"]
            if first:
                q.update(active=True, base=p["base"], cur_mm=p["cur_mm"], frozen=False, why="",
                         relax=p["relax"])
                self._home_active = False
                self._stand_hold = False
                for s in self._sine.values():
                    s["enabled"] = False
                self._manual_targets.update(self._pelvis_pose(q["base"], q["cur_mm"]))
            q["req_mm"] = req
            q["homing"] = bool(_homing)
            frozen, why = q["frozen"], q["why"]
        self._bb_event("pelvis.set", req_mm=req, first=first, homing=bool(_homing),
                       frozen=frozen)
        if frozen:
            return True, f"recorded, but the slider is frozen ({why}): resume to move"
        return True, ""

    def pelvis_home(self):
        """Back to 0 mm along the same ramp. Lifts a freeze, and the guards do not freeze the way
        back (it is the way out of what tripped them); the hard and feasibility checks still apply."""
        with self.lock:
            p = self._pelvis
            if not p["active"]:
                return False, "the pelvis slider is not active"
            was = p["frozen"], p["why"]
            p.update(frozen=False, why="")
        ok, why = self.pelvis_set(0.0, _homing=True)
        if not ok:
            with self.lock:
                if not self._pelvis["active"] or self._pelvis["req_mm"] != 0.0:
                    self._pelvis.update(frozen=was[0], why=was[1])
            return False, why
        self._bb_event("pelvis.home", was_frozen=was[0], why=was[1])
        return True, ""

    def pelvis_resume(self):
        """Lift a freeze. If what tripped it is still true, the next tick freezes it again."""
        with self.lock:
            p = self._pelvis
            if not p["active"]:
                return False, "the pelvis slider is not active"
            was = p["why"]
            p.update(frozen=False, why="")
        self._bb_event("pelvis.resume", why=was)
        return True, ""

    def _pelvis_guard(self):
        """Why the slider must not move right now, or "" -- IMU pitch, a cam / thigh current, a
        stale IMU."""
        imu = self._balance_imu()
        if imu is None:
            return "IMU attitude missing or stale"
        if abs(imu[0]) > PELVIS_PITCH_STOP_DEG:
            return f"IMU pitch {imu[0]:+.1f} deg beyond {PELVIS_PITCH_STOP_DEG:.0f}"
        for n, m in self.by_name.items():
            if n.endswith(".abd") or m.pos is None:
                continue
            if abs(m.cur) > PELVIS_AMP_STOP:
                return f"{n} current {m.cur:+.1f} A beyond {PELVIS_AMP_STOP:.0f}"
        return ""

    def _tick_pelvis(self, now, dt):
        """Ramp the slider one tick (caller: _tick_manual, past the hold-before-move window) and
        write its pose into the MANUAL targets. Returns True while the slider is active."""
        with self.lock:
            p = self._pelvis
            if not p["active"] or self._bal is not None:
                return False
            cur, req, frozen, homing, base = p["cur_mm"], p["req_mm"], p["frozen"], p["homing"], p["base"]
            relax = p["relax"]
        why = self._pelvis_guard()
        froze = ""
        new = cur
        if why and not homing and not frozen:
            froze = why
        elif not frozen and cur != req:
            step = PELVIS_RATE_MM_S * dt
            new = cur + float(np.clip(req - cur, -step, step))
            ok, reason = self._validate_pose(self._pelvis_pose(base, new), True, net=not relax)
            if not ok:
                froze, new = f"target refused: {reason}", cur
        with self.lock:
            p = self._pelvis
            if not p["active"]:
                return False
            if froze:
                p.update(frozen=True, why=froze)
            p["cur_mm"] = new
            if p["homing"] and new == p["req_mm"]:
                p["homing"] = False
            self._manual_targets.update(self._pelvis_pose(base, new))
            cap = self._pelvis_cap
        if froze:
            self._bb_event("pelvis.freeze", why=froze, cur_mm=new, req_mm=req)
        if cap is not None and not cap["done"].is_set():
            self._pelvis_sample(cap, now, new)
        return True

    def _pelvis_sample(self, cap, now, cur_mm):
        s = {"t": now, "cur_mm": cur_mm}
        with self.lock:
            tg = dict(self._manual_targets)
        for n, m in self.by_name.items():
            s["target." + n] = tg.get(n)
            if m.pos is not None:
                s["pos." + n] = self.calib.norm(n, m.pos)
                s["cur." + n] = float(m.cur)
                s["temp." + n] = float(m.temp)
        imu = self._balance_imu()
        if imu is not None:
            s["imu.pitch"], s["imu.roll"] = float(imu[0]), float(imu[1])
        sh = self.sense
        if sh is not None and hasattr(sh, "snapshot"):
            acc = (sh.snapshot() or {}).get("acc_chip")
            if acc:
                for k, v in zip("xyz", acc):
                    s["imu.acc_chip_" + k] = v
        cap["samples"].append(s)
        if time.monotonic() >= cap["t_end"]:
            cap["done"].set()

    def pelvis_capture(self, seconds=3.0):
        """"Capture this point": mean and std over `seconds` of the ramped offset, targets,
        positions, currents, temperatures, IMU pitch / roll / acc_chip, with the hold law and the
        table's prediction at the same offset. Written to data/measurements/pelvis_<stamp>_<mm>mm.json.
        Blocks for the window. Returns (path, summary, "") or (None, None, why)."""
        try:
            seconds = float(seconds)
        except (TypeError, ValueError):
            return None, None, "seconds must be a number"
        if not 0.2 <= seconds <= PELVIS_CAPTURE_MAX_S:
            return None, None, f"seconds must be within [0.2, {PELVIS_CAPTURE_MAX_S:.0f}]"
        with self.lock:
            if not self._pelvis["active"] or self.mode != "MANUAL":
                return None, None, "the pelvis slider is not active"
            if self._pelvis_cap is not None and not self._pelvis_cap["done"].is_set():
                return None, None, "a capture is already running"
            cap = {"samples": [], "t_end": time.monotonic() + seconds, "done": threading.Event(),
                   "aborted": ""}
            self._pelvis_cap = cap
            hold = self._hold_snapshot()
            p = dict(self._pelvis)
        self._bb_event("pelvis.capture_start", seconds=seconds, cur_mm=p["cur_mm"])
        cap["done"].wait(seconds + 2.0)
        with self.lock:
            if self._pelvis_cap is cap:
                self._pelvis_cap = None
            p_end = dict(self._pelvis)
        if cap["aborted"] or not cap["done"].is_set():
            return None, None, "capture interrupted: " + (cap["aborted"] or "the loop stopped sampling")
        sm = cap["samples"]
        if len(sm) < 5:
            return None, None, "capture got too few samples"
        keys = sorted({k for s in sm for k in s if k != "t"})
        st = pelvismod.stats(sm, keys)
        mm = st["cur_mm"]["mean"]
        lut = self._pelvis_lut
        hold["drive_units"] = "kp A/rad, kd A*s/rad (the drive's MIT law)"
        doc = {"kind": "pelvis_capture", "saved": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "seconds": seconds, "n_samples": len(sm), "offset_mm": mm,
               "req_mm": p_end["req_mm"], "frozen": p_end["frozen"], "why": p_end["why"],
               "moving": st["cur_mm"]["std"] > 1e-6, "base": p["base"], "hold_law": hold,
               "stats": st, "predicted": lut.predict(mm), "table": lut.info()}
        name = "pelvis_{}_{:+.0f}mm.json".format(time.strftime("%Y%m%d_%H%M%S"), mm)
        path = os.path.join(paths.MEASURE_DIR, name)
        os.makedirs(paths.MEASURE_DIR, exist_ok=True)
        paths.write_json_durable(path, doc, indent=1)
        summary = {"file": name, "offset_mm": mm, "n_samples": len(sm),
                   "pitch_deg": (st.get("imu.pitch") or {}).get("mean"),
                   "amps": {n: (st.get("cur." + n) or {}).get("mean") for n in pelvismod.JOINTS},
                   "predicted_amps": doc["predicted"]["amps"]}
        self._bb_event("pelvis.capture", file=name, offset_mm=mm, n=len(sm))
        return path, summary, ""

    def _pelvis_pub(self):
        """The slider's state for the snapshot (caller holds self.lock)."""
        p = self._pelvis
        lut = self._pelvis_lut
        out = {"available": lut is not None, "why_unavailable": self._pelvis_lut_why,
               "active": p["active"], "req_mm": p["req_mm"], "cur_mm": round(p["cur_mm"], 2),
               "frozen": p["frozen"], "why": p["why"], "homing": p["homing"],
               "relaxed": p["active"] and p["relax"],
               "capturing": self._pelvis_cap is not None and not self._pelvis_cap["done"].is_set(),
               "rate_mm_s": PELVIS_RATE_MM_S, "pitch_stop_deg": PELVIS_PITCH_STOP_DEG,
               "amp_stop": PELVIS_AMP_STOP, "imu_pitch_deg": None}
        imu = self._balance_imu() if self.sense is not None else None
        if imu is not None:
            out["imu_pitch_deg"] = round(float(imu[0]), 2)
        if lut is not None:
            out.update(lut.info())
            # inactive: where the robot stands on the table now (Home = +70 mm), so the UI puts
            # the slider there and the first move starts from it; None off the table
            out["start_mm"] = None if p["active"] else self._pelvis_start_now()
            at = p["cur_mm"] if p["active"] else (out["start_mm"] or 0.0)
            out["predicted"] = lut.predict(at)
        return out

    def _pelvis_start_now(self):
        """_pelvis_start for the measured pose, or None when a drive is silent or the robot is
        further than PELVIS_START_TOL_DEG from every pose of the table (caller holds self.lock)."""
        pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items() if m.pos is not None}
        if len(pose) != paths.N_MOTORS:
            return None
        try:
            mm, _, err = self._pelvis_start(pose, self._model_stand_targets(),
                                            self._manual_targets)
        except (KeyError, ValueError):
            return None
        return mm if abs(err) <= PELVIS_START_TOL_DEG else None

    def pelvis_state(self):
        with self.lock:
            return self._pelvis_pub()

    def _stand_pose(self):
        """HOME_POSE_DEG (where Home goes) with the per-joint trims applied (caller holds self.lock).

        Every use of the standing pose goes through here, so the trim reaches the Home target, the
        standing hold, the pose ⚖ Balance regulates around AND the tolerance check that decides
        whether the robot is close enough to start balancing. That last one matters: comparing a
        trimmed Home against an untrimmed reference would refuse to balance a robot standing
        exactly where it was just told to stand."""
        return {n: HOME_POSE_DEG[n] + self._joint_trim.get(n, 0.0) for n in HOME_POSE_DEG}

    def _model_stand_targets(self):
        """The pelvis slider's 0 mm (caller holds self.lock): the MODEL's standing pose
        STAND_POSE_DEG, with the same joint and CoM trims as _stand_targets. The pelvis table was
        built around this pose, so its offsets and predictions only mean something from here."""
        pose = {n: STAND_POSE_DEG[n] + self._joint_trim.get(n, 0.0) for n in STAND_POSE_DEG}
        return balance.Balancer(pose).targets(
            0.0, self._bal_trim["com_x_mm"], self._bal_trim["com_y_mm"])

    def _stand_targets(self):
        """The standing pose (per-joint trims included) moved by the CoM trims (caller holds
        self.lock). The two trims compose: the joint trim says where the pose IS, the CoM trim
        slides the whole body over the soles from there."""
        return balance.Balancer(self._stand_pose()).targets(
            0.0, self._bal_trim["com_x_mm"], self._bal_trim["com_y_mm"])

    def _load_balance_settings(self):
        if not self._bal_file or not os.path.exists(self._bal_file):
            return
        try:
            with open(self._bal_file, encoding="utf-8") as f:
                d = json.load(f)
            probe = balance.Balancer(STAND_POSE_DEG)
            probe.set_trim(**{k: float(v) for k, v in (d.get("trim") or {}).items()
                              if k in self._bal_trim})
            self._bal_trim = dict(probe.trim)
            for k, v in (d.get("gains") or {}).items():
                if k in balance.TUNABLE:
                    lo, hi = balance.GAIN_RANGE[k]
                    self._bal_gains[k] = float(np.clip(float(v), lo, hi))
            lim = JOINT_TRIM_LIMIT_DEG
            for k, v in (d.get("joint_trim") or {}).items():
                if k in self._joint_trim:
                    self._joint_trim[k] = float(np.clip(float(v), -lim, lim))
            hold = d.get("hold") or {}
            self._hold_mit = bool(hold.get("mit", False))
            self._set_hold_gains(hold.get("gains") or {})
        except (OSError, ValueError, TypeError) as e:
            print(f"(could not read {self._bal_file}: {e} — balance trims/gains at defaults)")

    def _save_balance_settings(self):
        if not self._bal_file:
            return
        with self.lock:
            d = {"trim": dict(self._bal_trim), "gains": dict(self._bal_gains),
                 "joint_trim": dict(self._joint_trim),
                 "hold": {"mit": self._hold_mit,
                          "gains": {r: dict(g) for r, g in self._hold_gains.items()}}}
        try:
            paths.write_json_durable(self._bal_file, d)
        except OSError as e:
            print(f"!! could not save {self._bal_file}: {e}")

    # ---------------------------------------------------------------- MANUAL hold stiffness
    def _set_hold_gains(self, gains):
        """Merge {role: {"kp", "kd"}} into the hold gains, clipped to the operator caps. Raises
        ValueError on an unknown role or key, or a value that is not a number."""
        for role, g in gains.items():
            if role not in self._hold_gains:
                raise ValueError(f"unknown joint role '{role}' (abd, cam, thigh)")
            for k, v in (g or {}).items():
                if k not in ("kp", "kd"):
                    raise ValueError(f"{role}: unknown gain '{k}' (kp, kd)")
                v = float(v)
                if not np.isfinite(v):
                    raise ValueError(f"{role}.{k} must be a finite number")
                cap = HOLD_KP_MAX if k == "kp" else HOLD_KD_MAX
                self._hold_gains[role][k] = float(np.clip(v, 0.0, cap))

    def hold_settings(self, mit=None, gains=None):
        """Set the MANUAL hold law. mit: True = MIT force frame at the hold gains, False = SET_POS.
        gains: {role: {"kp", "kd"}}, clipped to HOLD_KP_MAX / HOLD_KD_MAX. Takes effect on the next
        tick (a held pose keeps its target, only the law at the drive changes) and is kept across
        restarts. Returns (settings, error)."""
        with self.lock:
            if (mit is not None and not mit and self._hold_mit and self.mode == "MANUAL"
                    and self._mit_engaged):
                # back to SET_POS mid-hold: not shown to supersede a force frame on these drives
                return None, ("the MIT hold is driving the joints: go LIMP first (it releases the "
                              "force frame), then switch back to the servo hold")
            backup = {r: dict(g) for r, g in self._hold_gains.items()}
            try:
                self._set_hold_gains(gains or {})
            except (TypeError, ValueError) as e:
                self._hold_gains = backup
                return None, str(e)
            if mit is not None:
                self._hold_mit = bool(mit)
            out = self._hold_snapshot()
        self._save_balance_settings()
        self._bb_event("manual.hold_law", mit=out["mit"], gains=out["gains"])
        return out, ""

    def _hold_snapshot(self):
        return {"mit": self._hold_mit, "gains": {r: dict(g) for r, g in self._hold_gains.items()},
                "defaults": {r: dict(g) for r, g in HOLD_GAINS_DEFAULT.items()},
                "kp_max": HOLD_KP_MAX, "kd_max": HOLD_KD_MAX, "note": self._hold_note}

    def _send_hold(self, n, m, raw):
        """One MANUAL position command for motor `n` at `raw` encoder degrees, in the hold law the
        operator chose. The MIT frame's position field spans only +-12.56 rad (+-720 deg) of RAW
        angle, and the encoder origin is random after a power cycle: a target outside it would be
        CLAMPED to the edge, i.e. a jump of hundreds of degrees at the hold kp. That joint stays on
        SET_POS instead, and the note says so."""
        if self._hold_mit and abs(np.radians(raw)) < mit.P_MAX:
            _side, role = paths.split_name(n)
            g = self._hold_gains[role]
            payload, _ = mit.pack(np.radians(raw), g["kp"], g["kd"])
            canio.force_control(m.bus, m.cid, payload)
            # a LIMP / E-STOP now has to release the force frame too (_stream_limp)
            self._force_until = self._tick_mono + POLICY_FORCE_RELEASE_S
            self._mit_engaged = True
            return ""
        canio.set_pos(m.bus, m.cid, raw)
        if self._hold_mit:
            return f"{n}: raw {raw:+.0f} deg is outside the MIT frame's +-720 deg, held on SET_POS"
        return ""

    def _mit_hold_guard(self):
        """(ok, why) for starting a SET_POS / SET_CURRENT activity (playback, measure, thermal,
        sys-ID) straight from a MANUAL hold that has been sending MIT frames. The drive holds its last
        command, and it has not been shown on these drives that a servo command supersedes a force
        frame (SET_CURRENT 0 does not release one: _stream_limp), so such a start goes through LIMP,
        which streams the release."""
        if self.mode == "MANUAL" and self._mit_engaged:
            return False, ("the MIT hold is driving the joints: go LIMP first (it releases the force "
                           "frame), then start this")
        return True, ""

    def _balance_imu(self, max_age=BALANCE_IMU_STALE_S):
        """(pitch_deg, roll_deg, gyro_dps[3], age_s) from the Sense HAT fast path, or None if
        absent or older than `max_age`."""
        sh = self.sense
        f = sh.fast() if sh is not None else None
        if f is None:
            return None
        t, up, gyr = f
        age = max(0.0, time.time() - t)
        if age > max_age:
            return None
        pitch, roll = balance.attitude_from_up(up)
        return pitch, roll, np.asarray(gyr, float), age

    # ---------------------------------------------------------------- centering (max room around)
    @staticmethod
    def _largest_safe_square(grid, res, cam_origin, thigh_origin):
        """Centre of the LARGEST axis-aligned square of safe (cam, thigh) cells, as
        (cam_deg, thigh_deg, half_width_deg), or None if the grid holds no safe cell.

        A square (not a disc) because the thing that has to fit inside is a box: the excitation
        moves cam and thigh independently, so the swept set is [c±A_cam] x [t±A_thigh], and the
        half-width returned here is exactly the amplitude that is guaranteed to stay safe on both
        axes at once. Integral image, no scipy (this runs on the Pi). Ties go to the square nearest
        the zero pose, so the leg travels as little as possible to get there."""
        g = np.asarray(grid, bool)
        h, w = g.shape
        integ = np.zeros((h + 1, w + 1), np.int64)
        integ[1:, 1:] = g.cumsum(0).cumsum(1)
        hits, half = None, 0
        for r in range(min(h, w) // 2 + 1):
            n = 2 * r + 1
            # block sum over every n x n window, indexed by its top-left cell
            blocks = integ[n:, n:] - integ[:-n, n:] - integ[n:, :-n] + integ[:-n, :-n]
            found = np.argwhere(blocks == n * n)
            if not len(found):
                break
            hits, half = found, r
        if hits is None:
            return None
        # cell centres: a safe cell is safe across its whole width (the check floors into the grid),
        # so the room around the centre of the middle cell is (half + 0.5) cells on every side
        cam = cam_origin + (hits[:, 0] + half + 0.5) * res
        thigh = thigh_origin + (hits[:, 1] + half + 0.5) * res
        k = int(np.argmin(np.hypot(cam, thigh)))
        return float(cam[k]), float(thigh[k]), float((half + 0.5) * res)

    def workspace_center(self, sides=None):
        """Per-leg pose with the MOST room around it, as ({name: deg}, {side: info}).

        This is the pose a system-ID chirp is most likely to fit in: near a hard limit or a
        workspace edge every amplitude is refused at t=0, which is the usual reason a measurement
        will not start. `room` is the symmetric amplitude each joint can take FROM that pose:
        cam/thigh share the inscribed-square half-width (both move at once), abduction is half its
        safe range. A leg with no workspace falls back to the zero (homing) pose."""
        targets, info = {}, {}
        for side in (sides or paths.SIDES):
            leg = self.wstore.legs.get(side) if self.wstore else None
            got = None
            if leg is not None and leg.get("knee_grid") is not None:
                got = self._largest_safe_square(leg["knee_grid"], leg["knee_grid_deg"],
                                                leg["knee_cam_origin"], leg["knee_thigh_origin"])
            if got is None:
                for role in paths.ROLES:
                    targets[f"{side}.{role}"] = 0.0
                # NOMINAL_RANGE, not HARD_CLAMP: with no workspace to measure against, the CAD
                # guess is the only honest estimate of how far a chirp may swing. The +-180 deg
                # never-exceed clamp is a refusal threshold, not an invitation.
                info[side] = dict(source="zero pose (no workspace for this leg)",
                                  room={r: NOMINAL_RANGE[r] for r in paths.ROLES})
                continue
            cam, thigh, room = got
            lo, hi = leg["abd_safe"]
            abd = 0.5 * (lo + hi)
            targets[f"{side}.abd"] = round(abd, 1)
            targets[f"{side}.cam"] = round(cam, 1)
            targets[f"{side}.thigh"] = round(thigh, 1)
            info[side] = dict(source="workspace centre",
                              room=dict(abd=round(min(abd - lo, hi - abd), 1),
                                        cam=round(room, 1), thigh=round(room, 1)))
        return targets, info

    def center(self, sides=None, slew_dps=None):
        """Slew to workspace_center(). Uses the same guided move as home(): the feasibility net
        rather than the eroded polygon, so it also works when the leg is currently parked OUTSIDE
        the safe region — which is exactly when you reach for this button.
        Returns (targets, info, "") or (None, None, reason)."""
        ok, why = self._activation_allowed()
        if not ok:
            with self.lock:
                self._last_reject = why
            return None, None, why
        targets, info = self.workspace_center(sides)
        relax = self._pose_rejected_by_band()
        with self.lock:
            self._manual_targets.update(targets)
            self._bal = None
            self._pelvis_drop()
            self._home_active = True
            self._home_kind = "center"
            self._stand_hold = False
            self._home_relax = relax
            self._home_slew = float(np.clip(slew_dps if slew_dps else 20.0, 5.0, 120.0))
            for s in self._sine.values():
                s["enabled"] = False
            self._req_mode = "MANUAL"
        return targets, info, ""

    def sine_defaults(self, frac=0.7):
        """Per-actuator sine endpoints = `frac` of the contiguous SAFE travel around the CURRENT
        pose (the other joints held where they are now). So the caller gets start/stop presets that
        stay inside the safe workspace without having to think about angles. Returns
        ({name: {a, b, center, room_up, room_down}}, "") or (None, reason)."""
        if not self.by_name or any(m.pos is None for m in self.motors):
            return None, "not all motors are reporting yet"
        frac = float(np.clip(frac, 0.05, 0.98))
        pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
        out = {}
        for n in paths.MOTOR_NAMES:
            side, role = paths.split_name(n)
            c = pose[n]
            # _nominal_bounds, not _hard_bounds: this is how far to LOOK, and _safe_room looks in
            # 2 deg steps. Bounding the search by the +-180 deg never-exceed clamp searches a range
            # three times larger than any joint can travel, for an answer the workspace cuts short
            # anyway -- see _safe_room's own note.
            lo, hi = self._nominal_bounds(side, role)
            room_up = self._safe_room(pose, n, +1.0, hi - c)
            room_dn = self._safe_room(pose, n, -1.0, c - lo)
            out[n] = dict(a=round(c - frac * room_dn, 1), b=round(c + frac * room_up, 1),
                          center=round(c, 1), room_up=round(room_up, 1),
                          room_down=round(room_dn, 1))
        return out, ""

    def measure_defaults(self, leg="right", profile="dynamic", frac=MEASURE_FRAC):
        """Excitation sized to what the hardware actually offers from the CURRENT pose.

        Per role: amplitude = `frac` of the contiguous safe travel (the smaller of the two
        directions — the chirp is a sine centred on the pose, so it needs symmetric room), and the
        chirp's end frequency = the one whose peak sine velocity 2*pi*f*A reaches `frac` of that
        motor's no-load speed at that amplitude, capped at MEASURE_F_MAX.

        Per-role room does NOT compose: cam and thigh share the 4-bar assembly band, so three
        individually-safe amplitudes can still leave the workspace when swept together. The whole
        envelope is therefore validated here and the amplitudes backed off uniformly until it fits,
        which is the same check measure_start will apply. Returns ({amp, f0, f1, room}, "") or
        (None, reason)."""
        if not self.by_name or any(m.pos is None for m in self.motors):
            return None, "not all motors are reporting yet"
        if leg not in paths.SIDES:
            return None, f"leg must be right|left (got {leg})"
        frac = float(np.clip(frac, 0.05, 0.98))
        pose = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
        room = {}
        for role in paths.ROLES:
            n = f"{leg}.{role}"
            c = pose[n]
            lo, hi = self._nominal_bounds(leg, role)      # how far to LOOK -- see _safe_room
            room[role] = min(self._safe_room(pose, n, +1.0, hi - c),
                             self._safe_room(pose, n, -1.0, c - lo))

        def freq_for(role, a):
            if profile == "quasi_static" or a < 0.1:
                return MEASURE_F_STATIC
            return min(MEASURE_F_MAX, frac * NO_LOAD_DPS[role] / (2.0 * np.pi * a))

        def size(role, a_room):
            """Trade amplitude against frequency until BOTH the no-load speed and the position
            loop's tracking error are satisfied. A and f fight each other -- peak speed is 2*pi*f*A,
            and error is A*|1-G(f)| -- so solve by iterating rather than in closed form. Quasi-static
            is untouched: at 0.03 Hz the loop tracks perfectly and amplitude is free."""
            a = a_room
            for _ in range(6):
                f = freq_for(role, a)
                room_for_err = MEASURE_TRACK_FRAC * meas["max_track_err"]
                a_track = room_for_err / max(_pos_loop_error_ratio(f), 1e-6)
                a_new = min(a_room, a_track)
                if abs(a_new - a) < 0.05:
                    a = a_new
                    break
                a = a_new
            return round(a, 1), round(freq_for(role, a), 2)

        meas = self._merge_measure_spec(dict(leg=leg, profile=profile))
        meas["base"] = pose
        scale, amp, f0, f1 = 1.0, {}, {}, {}
        for _ in range(12):
            sized = {r: size(r, frac * room[r] * scale) for r in paths.ROLES}
            amp = {r: sized[r][0] for r in paths.ROLES}
            f1 = {r: sized[r][1] for r in paths.ROLES}
            f0 = {r: (MEASURE_F_STATIC if profile == "quasi_static"
                      else MEASURE_DEFAULTS["f0"][r]) for r in paths.ROLES}
            meas["amp"], meas["f0"], meas["f1"] = amp, f0, f1
            T = meas["duration"]
            if all(self._validate_pose(self._measure_pose(meas, T * k / (MEASURE_ENVELOPE_SAMPLES - 1)),
                                       meas["override"])[0]
                   for k in range(MEASURE_ENVELOPE_SAMPLES)):
                break
            scale *= 0.8
        else:
            return None, "no excitation amplitude fits here — centre the leg first"
        return dict(amp=amp, f0=f0, f1=f1, frac=frac, scale=round(scale, 3),
                    room={r: round(room[r], 1) for r in paths.ROLES}), ""

    def _safe_room(self, pose, name, direction, max_reach):
        """Largest contiguous safe displacement of `name` from its current value in `direction`
        (+1/-1), up to `max_reach` deg, judged by the safe-workspace check with the other joints
        held at `pose`. Coarse outward scan then a bisection on the boundary.

        `max_reach` COSTS: the outward scan walks it in 2 deg steps and every step is a full
        _validate_pose. Callers must pass a plausible travel range -- _nominal_bounds -- and never
        the +-180 deg never-exceed clamp. Passing the clamp on 2026-09-23 took measure_defaults
        from 18 pose checks to 719, which on the Pi is ~1.9 s, and the UI proxy gives up at 4 s:
        the operator saw "control process unreachable" while the control process was perfectly
        alive and simply still counting."""
        if max_reach <= 0.5:
            return max(0.0, float(max_reach))
        base = pose[name]
        trial = dict(pose)

        def ok_at(d):
            trial[name] = base + direction * d
            ok, _ = self._validate_pose(trial, override=False)
            return ok

        if not ok_at(0.0):
            return 0.0                                     # current pose already outside safe set
        step = 2.0
        last_ok, d = 0.0, step
        while d <= max_reach:
            if not ok_at(d):
                break
            last_ok, d = d, d + step
        else:
            return float(max_reach)                        # safe all the way to the hard bound
        lo, hi = last_ok, min(d, max_reach)
        for _ in range(14):
            mid = 0.5 * (lo + hi)
            if ok_at(mid):
                lo = mid
            else:
                hi = mid
        return lo

    def playback_start(self, data, params):
        p = {**PLAYBACK_DEFAULTS, **params}
        p["period"] = _clamp_period(p["period"])
        # coerce explicitly: JSON "false" is a truthy string, and this flag disables a safety check
        p["track_err_estop"] = p["track_err_estop"] not in (False, 0, "false", "False", "0", "", None)
        with self.lock:
            self._playback_req = {"data": data, **p}

    def playback_patch(self, patch):
        with self.lock:
            self._playback_patch = dict(patch)

    def record_command(self, cmd, leg, kind=None):
        """cmd: start_mode|take_start|take_stop|undo|center|reset ; kind: gait|workspace."""
        with self.lock:
            self._record_cmds.append((cmd, leg, kind))

    def get_recording(self):
        """Copy of accumulated takes/segments/centers for the finish endpoints."""
        with self.lock:
            r = self._rec
            return dict(kind=r["kind"],
                        takes={s: list(r["takes"][s]) for s in ("right", "left")},
                        segments={s: list(r["segments"][s]) for s in ("right", "left")},
                        centers=dict(r["centers"]))

    # ---------------------------------------------------------------- system-ID (MEASURE)
    @staticmethod
    def _merge_measure_spec(spec):
        """Merge a web spec over MEASURE_DEFAULTS and clamp every field to a sane/safe range."""
        m = {k: (dict(v) if isinstance(v, dict) else v) for k, v in MEASURE_DEFAULTS.items()}
        for k, v in (spec or {}).items():
            if k in ("amp", "f0", "f1", "phase") and isinstance(v, dict):
                m[k].update({r: float(v[r]) for r in paths.ROLES if v.get(r) is not None})
            elif k in m and k not in ("amp", "f0", "f1", "phase"):
                m[k] = v
        m["leg"] = str(m["leg"])
        m["profile"] = str(m["profile"])
        m["duration"] = float(np.clip(m["duration"], 1.0, 600.0))
        m["ramp"] = float(np.clip(m["ramp"], 0.0, m["duration"] / 2.0))
        m["max_track_err"] = float(np.clip(m["max_track_err"], 5.0, 60.0))
        m["hold_other"] = bool(m["hold_other"])
        m["override"] = bool(m["override"])
        for r in paths.ROLES:
            m["amp"][r] = float(np.clip(m["amp"][r], 0.0, 60.0))
            m["f0"][r] = float(np.clip(m["f0"][r], 0.0, MEASURE_F_MAX))
            m["f1"][r] = float(np.clip(m["f1"][r], 0.0, MEASURE_F_MAX))
            m["phase"][r] = float(m["phase"][r])
        return m

    @staticmethod
    def _measure_ramp(t, T, ramp):
        """Amplitude envelope: ease in over `ramp` s and ease back out near the end (clean stop)."""
        if ramp <= 0:
            return 1.0
        return float(np.clip(min(t / ramp, (T - t) / ramp), 0.0, 1.0))

    @staticmethod
    def _measure_phase(meas, role, t):
        """Instantaneous chirp phase: 2*pi*integral(f) with f linear f0->f1 over the run."""
        T = max(meas["duration"], 1e-6)
        f0, f1 = meas["f0"][role], meas["f1"][role]
        return 2.0 * np.pi * (f0 * t + (f1 - f0) * t * t / (2.0 * T)) + meas["phase"][role]

    def _measure_pose(self, meas, t):
        """Full 6-name normalized pose at time t: the selected leg tracks its per-role chirp about
        the captured base pose; the other leg stays at base."""
        pose = dict(meas["base"])
        leg = meas["leg"]
        a = self._measure_ramp(t, meas["duration"], meas["ramp"])
        for role in paths.ROLES:
            n = f"{leg}.{role}"
            pose[n] = meas["base"][n] + a * meas["amp"][role] * np.sin(
                self._measure_phase(meas, role, t))
        return pose

    def measure_start(self, spec):
        """Validate the FULL excitation envelope against the safe workspace, then arm a MEASURE run.
        Returns (ok, reason). Refuses if any point of the planned trajectory (or the current pose)
        leaves the safe set — the run can never start into unsafe space (mirrors sine_update's
        both-endpoints pre-check, extended to the whole chirp)."""
        ok, why = self._activation_allowed()
        if not ok:
            return False, why
        if not self.by_name or any(m.pos is None for m in self.motors):
            return False, "not all motors are reporting yet"
        meas = self._merge_measure_spec(spec)
        if meas["leg"] not in paths.SIDES:
            return False, f"leg must be right|left (got {meas['leg']})"
        meas["base"] = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
        T = meas["duration"]
        for k in range(MEASURE_ENVELOPE_SAMPLES):
            t = T * k / (MEASURE_ENVELOPE_SAMPLES - 1)
            ok, reason = self._validate_pose(self._measure_pose(meas, t), meas["override"])
            if not ok:
                return False, (f"excitation would leave the safe workspace at t={t:.1f}s "
                               f"({reason}) — reduce amplitude, re-center the leg first, "
                               f"or enable override")
        with self.lock:
            self._measure_req = meas
        return True, ""

    def measure_stop(self):
        with self.lock:
            self._measure_stop = True

    def get_measurement(self):
        """Copy of the high-rate log + run metadata for the finish/export endpoints (or None)."""
        with self.lock:
            m = self._meas
            if m is None:
                return None
            n = len(m["buf_t"])

            def arr(key):
                return (np.array(m[key], float) if n else
                        np.zeros((0, paths.N_MOTORS), float))
            run = dict(t=np.array(m["buf_t"], float), cmd_norm=arr("buf_cmd"),
                       pos_norm=arr("buf_posn"), pos_raw=arr("buf_posr"),
                       spd=arr("buf_spd"), cur=arr("buf_cur"))
            meta = dict(leg=m["leg"], profile=m["profile"], duration=m["duration"],
                        ramp=m["ramp"], amp=dict(m["amp"]), f0=dict(m["f0"]), f1=dict(m["f1"]),
                        phase=dict(m["phase"]), hold_other=m["hold_other"],
                        override=m["override"], base=dict(m["base"]),
                        running=m["running"], done=m.get("done", False),
                        started=m.get("started"))
        return run, meta

    def latest_raw_positions(self):
        return {n: (self.by_name[n].pos if self.by_name else None) for n in paths.MOTOR_NAMES}

    def latest_drive_status(self):
        """Read-only {name: {"pos", "err", "age_s"}} for the web UI's Set ref reading (bootref).
        age_s = seconds since that motor's last status frame, None if never heard from."""
        now = time.monotonic()
        out = {}
        for n in paths.MOTOR_NAMES:
            m = self.by_name.get(n) if self.by_name else None
            t = self._rx_at.get(n)
            out[n] = {"pos": (m.pos if m else None), "err": (int(m.err or 0) if m else 0),
                      "age_s": (None if t is None else max(0.0, now - t))}
        return out

    def mock_drag(self, name, norm_target=None):
        """Test hook: pull a limp mock joint toward a normalized angle (None = release)."""
        if not self.mock or name not in self.by_name:
            return False
        m = self.by_name[name]
        if norm_target is None:
            m.bus.drag_release(m.cid)
        else:
            m.bus.drag(m.cid, self.calib.raw(name, float(norm_target)))
        return True

    # ================================================================= lifecycle
    def run(self):
        try:
            self._setup()
            self._started_ok.set()
            self._loop()
        except Exception:
            self.loop_error = traceback.format_exc()
            print(f"!! RobotDaemon crashed:\n{self.loop_error}")
            self._bb_event("daemon.crash", traceback=self.loop_error, mode=self.mode)
            self._bb_dump("daemon_crash")
        finally:
            for r in (self._pol, self._pol_req):      # no worker outlives the daemon's loop
                w = r.get("worker") if r else None
                if w is not None:
                    try:
                        w.stop(timeout=0.5, wait=True)
                    except Exception:                   # noqa: BLE001 -- shutting down regardless
                        pass
            self._bb_event("daemon.loop_exit", mode=self.mode, ticks=self._tick_count,
                           slip=self._slip_count, loop_error=self.loop_error)
            self._release_and_close()
            snap = self.get_snapshot()
            with self.lock:
                snap["daemon_alive"] = False
                snap["loop_error"] = self.loop_error
                snap["blackbox"] = (self.bb.status() if self.bb is not None
                                    else {"alive": False, "error": "not configured"})
                snap["can_errors"] = canio.send_errors()
                snap["can_bus"] = canio.send_stats()
                self.snapshot = snap

    def _setup(self):
        canio.install_send_error_hook(self._can_error)
        channels = sorted(set(paths.SIDE_CHANNEL.values()))
        self.buses = canio.open_buses(self.interface, channels, mock=self.mock,
                                      backend=self.can_backend)
        for side in paths.SIDES:
            ch = paths.SIDE_CHANNEL[side]
            self.motors_by_bus.setdefault(ch, {})
            for col, role in enumerate(paths.ROLES):
                m = pt.Motor(self.buses[ch], paths.ROLE_ID[role], side, col)
                self.motors.append(m)
                self.by_name[f"{side}.{role}"] = m
                self.motors_by_bus[ch][m.cid] = m
        self.side_groups = pt.group_by_side(self.motors)
        self._name_of = {id(m): n for n, m in self.by_name.items()}
        # preflight: limp-stream + wait for every motor to report (play_trajectory.preflight)
        t_end = time.time() + 2.0
        while time.time() < t_end and any(m.pos is None for m in self.motors):
            for m in self.motors:
                canio.set_current(m.bus, m.cid, 0.0)
            # _drain rather than pt.drain so _rx_at is populated from the very first frame: the
            # telemetry watchdog reports "no drive has ever spoken" as infinitely stale, and the
            # preflight is exactly where a drive first speaks.
            self._drain(time.monotonic(), 0.0)
            time.sleep(0.005)
        silent = [self._name_of[id(m)] for m in self.motors if m.pos is None]
        raw = {n: m.pos for n, m in self.by_name.items()}
        self._bb_event("daemon.preflight", mock=self.mock, interface=self.interface,
                       can_backend=self.can_backend,
                       silent=silent, raw=raw,
                       calibration=self.calib.snapshot() if self.calib else None,
                       raw_vs_last_zero=self.calib.compare_raw(raw) if self.calib else None,
                       note="raw_vs_last_zero with the robot untouched answers 'does pos_raw "
                            "still match the last zero capture'")
        if silent:
            print(f"!! preflight: no status from {silent} — motion blocked until they report")
            self._bb_event("can.silent", motors=silent,
                           note="no status frames — the bus, the wiring or the drives are down")

    def _release_and_close(self):
        for m in self.motors:
            try:
                canio.set_current(m.bus, m.cid, 0.0)
            except Exception:
                pass
        time.sleep(0.02)
        for b in self.buses.values():
            try:
                b.shutdown()
            except Exception:
                pass
        print("RobotDaemon: motors released (0 A), buses closed.")

    # ================================================================= main loop
    def _loop(self):
        dt = 1.0 / TICK_HZ
        next_t = time.time()
        prev_mono = time.monotonic()
        while not self.stop_event.is_set():
            now = time.time()
            t_mono = time.monotonic()
            dt_actual = t_mono - prev_mono
            prev_mono = t_mono
            self._tick_mono = t_mono

            # 1) e-stop first — latch (limp is streamed by the mode body below)
            if self.estop_event.is_set() and self.mode != "ESTOPPED":
                self._set_mode("ESTOPPED", self.estop_reason or "e-stop latched")
                self._pb = None
                if self._meas:
                    self._meas["running"] = False       # keep the partial log; stop exciting
                if self._pol is not None and self._pol["phase"] != "done":
                    # end it rather than drop it: an e-stop during a policy run is exactly when
                    # the full-rate log is worth keeping
                    self._policy_end(self._pol, now, self.estop_reason or "e-stop",
                                     allow_hold=False)
                with self.lock:
                    self._manual_targets = {}
                    self._manual_override = False

            # 2) always drain feedback (telemetry works even limp)
            self._drain(t_mono, 1.0 / FRAME_HZ)

            # 3) consume web requests
            self._consume_requests(now)

            # 4) mode body
            if self.mode in ("LIMP", "RECORD_GAIT", "RECORD_WS", "ESTOPPED"):
                self._stream_limp()
                if self.mode in ("RECORD_GAIT", "RECORD_WS"):
                    self._tick_recording(now)
            elif self.mode == "MANUAL":
                self._tick_manual(now, dt)
            elif self.mode == "PLAYBACK":
                self._tick_playback(now, dt)
            elif self.mode == "MEASURE":
                self._tick_measure(now, dt)
            elif self.mode == "THERMAL":
                self._tick_thermal(now, dt)
            elif self.mode == "IDENTIFY":
                self._tick_identify(now, dt)
            elif self.mode == "POLICY":
                self._tick_policy(now, dt)

            # 5) safety sweep (err flag / temp in every mode; run_hardware.safety_check semantics)
            for m in self.motors:
                if m.pos is None:
                    continue
                if m.err:
                    self._trip(f"{self._name_of[id(m)]} error code {m.err}")
                elif m.temp >= MAX_TEMP_C:
                    self._trip(f"{self._name_of[id(m)]} temp {m.temp}C >= {MAX_TEMP_C}")

            # 6) black box: EVERY tick at the full rate (a bounded deque append, no I/O)
            self._bb_tick(t_mono, now, dt_actual)

            # 6b) continuity heartbeat, rate-limited inside (a few hundred bytes, seconds apart)
            self._tick_anchor(t_mono)

            # 7) telemetry + snapshot at 20 Hz
            self._tick_count += 1
            if self._tick_count % TELEMETRY_DIV == 0:
                self._publish(now)

            next_t += dt
            sleep = next_t - time.time()
            if sleep > 0:
                time.sleep(sleep)
            else:
                self._slip_count += 1
                next_t = time.time()

    def _set_mode(self, mode, reason, **fields):
        """The ONE place the mode changes, so every transition is on the timeline with its reason
        and gets a Tier B dump of the full-rate window around it."""
        old = self.mode
        self.mode = mode
        if old == "POLICY" and mode != "POLICY":
            gc.enable()
        if old == "POLICY" and mode != "POLICY" and self._pol is not None:
            # whatever took the daemon out of POLICY, the run's worker does not outlive it
            self._policy_worker_release(self._pol, "mode {} -> {}: {}".format(old, mode, reason))
        if mode != "MANUAL":
            self._stand_hold = False            # a trim must never move a robot that left MANUAL
            with self.lock:
                dropped = self._pelvis_drop()   # the slider lives inside MANUAL, like balancing
                cap = self._pelvis_cap
            if cap is not None and not cap["done"].is_set():
                cap["aborted"] = f"mode {old} -> {mode}"
                cap["done"].set()
            if dropped:
                self._bb_event("pelvis.stop", reason=f"mode {old} -> {mode}: {reason}")
        if mode != "MANUAL" and self._bal is not None:
            with self.lock:
                self._bal = None                # balancing lives inside MANUAL and never outlives it
            self._bb_event("balance.stop", reason=f"mode {old} -> {mode}: {reason}")
        if old == mode:
            return
        for i in range(paths.N_MOTORS):
            self._raw_prev[i] = None            # continuity chains do not span a mode change
        raw = {n: m.pos for n, m in self.by_name.items()}
        self._bb_event("mode", **{"from": old, "to": mode, "reason": reason, "raw": raw,
                                  "raw_vs_last_zero": self.calib.compare_raw(raw),
                                  "zero_epoch": self.calib.zero_epoch,
                                  "slip": self._slip_count, **fields})
        # routine, so a long cooldown: an operator toggling LIMP/MANUAL must not evict the
        # continuous Tier A history one 1.7 MB dump at a time
        self._bb_dump(f"mode_{old}_to_{mode}", cooldown_s=blackbox.ROUTINE_COOLDOWN_S, why=reason)

    def _trip(self, reason):
        if not self.estop_event.is_set():
            with self.lock:
                self.estop_reason = reason
            self.estop_event.set()
            print(f"!! SAFETY STOP: {reason}")
            self._bb_event("trip", reason=reason, mode=self.mode,
                           raw={n: m.pos for n, m in self.by_name.items()},
                           cmd_raw=dict(self._last_cmd_raw),
                           norm={n: (None if m.pos is None else round(self.calib.norm(n, m.pos), 3))
                                 for n, m in self.by_name.items()},
                           temp={n: m.temp for n, m in self.by_name.items()},
                           err={n: m.err for n, m in self.by_name.items()},
                           cur={n: m.cur for n, m in self.by_name.items()},
                           spd={n: m.spd for n, m in self.by_name.items()},
                           slip=self._slip_count, homing=self._home_active)
            self._bb_dump("trip", why=reason)

    def _drain(self, t_mono, dt):
        """play_trajectory.drain, plus a per-motor arrival stamp.

        pt.drain returns nothing, so a caller cannot tell a live drive from a dead one -- and the
        question that matters is not "did any frame arrive" but "has ONE drive gone quiet while its
        five neighbours keep talking". One dict store per frame buys that; the POLICY governor's
        telemetry watchdog is the first thing that needs it, and the answer it gets is the age of
        the OLDEST motor rather than of the newest frame."""
        rx, name_of = self._rx_at, self._name_of
        for ch, bus in self.buses.items():
            by_id = self.motors_by_bus[ch]
            while True:
                msg = bus.recv(timeout=0.0)
                if msg is None:
                    break
                if not msg.is_extended_id:
                    continue
                m = by_id.get(msg.arbitration_id & 0xFF)
                if m is None:
                    continue
                st = canio.parse_status(msg.data)
                if st:
                    m.update_from(st, dt)
                    rx[name_of[id(m)]] = t_mono

    def _stream_limp(self):
        for m in self.motors:
            canio.set_current(m.bus, m.cid, 0.0)
        # A force-control run leaves the drive holding its last kp/kd frame, and SET_CURRENT 0 is
        # not the release for THAT mode. So for a second after the last force frame, stream the
        # zero-gain force frame alongside -- streamed, because "stop sending" is never "stop
        # commanding". Outside that window this is the same six frames it has always been.
        if self._tick_mono < self._force_until:
            payload = mit.limp_payload()
            for m in self.motors:
                canio.force_control(m.bus, m.cid, payload)
        self._last_cmd_raw.clear()
        self._mit_engaged = False

    def _motion_allowed(self):
        if not self.calib.complete:
            return False, "calibration incomplete — finish the zero/direction wizard first"
        silent = [self._name_of[id(m)] for m in self.motors if m.pos is None]
        if silent:
            return False, f"motor(s) silent: {', '.join(silent)} — never commanding blind"
        return True, ""

    # ================================================================= black box
    def _bb_event(self, kind, /, **fields):
        bb = self.bb
        if bb is not None:
            bb.log_event(kind, **fields)

    def _bb_dump(self, reason, /, cooldown_s=None, **fields):
        bb = self.bb
        return bb.trigger_dump(reason, cooldown_s=cooldown_s, **fields) if bb is not None else None

    def _bb_tick(self, t_mono, t_wall, dt_actual):
        """One full-rate sample into the recorder, plus the two watchdogs that need every tick.

        Everything here is O(6) arithmetic on preallocated lists and one deque append — no locks,
        no allocation beyond the outgoing tuple, no file I/O. The tick already slips ~12%; this
        must not make that worse.
        """
        pr, pn, cr, cn, sp, cu, tp, er = self._bb_buf
        calib, nan = self.calib, float("nan")
        for i, n in enumerate(paths.MOTOR_NAMES):
            m = self.by_name[n]
            p = m.pos
            if p is None:
                pr[i] = pn[i] = sp[i] = cu[i] = tp[i] = nan
                er[i] = 0.0
            else:
                pr[i] = p
                pn[i] = calib.norm(n, p)
                sp[i], cu[i], tp[i], er[i] = m.spd, m.cur, m.temp, m.err
            c = self._last_cmd_raw.get(n)
            if c is None:
                cr[i] = cn[i] = nan
            else:
                cr[i] = c
                cn[i] = calib.norm(n, c)

        bb = self.bb
        if bb is not None:
            # the IMU as this tick saw it (NaN without a Sense HAT): the 2026-09-22 balance fall
            # had to be read back out of the motor commands because the record had no attitude
            sh = self.sense
            f = sh.fast() if sh is not None else None
            if f is None:
                imu = blackbox._NO_IMU
            else:
                ti, up, gyr = f
                pitch, roll = balance.attitude_from_up(up)
                imu = (pitch, roll, float(gyr[0]), float(gyr[1]), float(gyr[2]),
                       max(0.0, t_wall - ti))
            bb.push_sample((t_mono, t_wall, dt_actual, MODE_CODE.get(self.mode, 0),
                            1.0 if self.mode == "ESTOPPED" else 0.0, self._slip_count,
                            *pr, *pn, *cr, *cn, *sp, *cu, *tp, *er, *imu))

        self._watch_continuity(t_mono, dt_actual, pr, sp)
        self._watch_warnings(t_mono, pr, cr, sp, tp, er)
        self._can_watch(t_mono)

    def _watch_continuity(self, t_mono, dt_actual, pr, sp):
        """Did a driver board's multi-turn origin move on its own? (question 5 of the brief)

        Only meaningful while we are commanding nothing: then any change in pos_raw is either the
        joint physically moving — which the drive reports as speed — or the encoder origin being
        rewritten underneath us, which it does not. A jump with the drive claiming standstill is
        the latter, and it invalidates the calibration instantly. This lives in the daemon rather
        than in blackbox.py because the pre-move guard must keep working even if the recorder dies.
        """
        if self.calib.zero_epoch != self._jump_epoch:      # a fresh zero starts a fresh history
            self._jump_epoch = self.calib.zero_epoch
            self._raw_jumps = []
        prev = self._raw_prev
        if self.mode not in ("LIMP", "ESTOPPED", "RECORD_GAIT", "RECORD_WS"):
            for i in range(paths.N_MOTORS):
                prev[i] = None
            return
        thr = max(RAW_JUMP_DEG, RAW_JUMP_DPS * dt_actual)
        for i in range(paths.N_MOTORS):
            p, q = pr[i], prev[i]
            prev[i] = None if p != p else p                # NaN (silent motor) breaks the chain
            if q is None or p != p:
                continue
            d = p - q
            if abs(d) <= thr or abs(sp[i]) >= RAW_JUMP_SPD_MAX:
                continue
            n = paths.MOTOR_NAMES[i]
            self._raw_jumps.append({"motor": n, "t_mono": round(t_mono, 4),
                                    "before": round(q, 3), "after": round(p, 3),
                                    "delta": round(d, 3), "spd": round(sp[i], 1),
                                    "mode": self.mode})
            del self._raw_jumps[:-64]
            self._bb_event("raw.jump", motor=n, before=q, after=p, delta_deg=d, spd=sp[i],
                           mode=self.mode, dt=dt_actual, threshold_deg=thr,
                           zero_epoch=self.calib.zero_epoch,
                           note="pos_raw stepped while limp and the drive reported no motion — "
                                "the encoder origin moved, the joint did not. The calibration is "
                                "now stale and the pre-move guard will refuse to leave LIMP.")
            self._bb_dump("raw_origin_jump", motor=n, delta_deg=d)

    def _can_error(self, channel, exc):
        """canio's send-failure hook. Called from the control thread, so it does nothing but count
        and (rarely) log — the escalation decision is made in _can_watch, once per tick."""
        self._can_err_last = (channel, f"{type(exc).__name__}: {exc}")
        t = time.monotonic()
        if t - self._can_err_logged > 30.0:
            self._can_err_logged = t
            self._bb_event("can.error", channel=channel, error=str(exc),
                           exc_type=type(exc).__name__, mode=self.mode,
                           stats=canio.send_stats(),
                           note="the bus would not accept the frame. With the motor power off "
                                "nothing ACKs, socketcan's TX queue fills and every send fails — "
                                "expected at boot, a fault if it happens mid-motion")

    def _can_watch(self, t_mono):
        """A bus that will not take frames is survivable while we are commanding nothing, and a
        fault the moment we are. Never a daemon death: the telemetry loop and the recorder have to
        keep running so the operator can see WHY the robot is not responding."""
        total = sum(canio.send_errors().values())
        grew = total > self._can_err_seen
        self._can_err_seen = total
        self._can_bad_ticks = self._can_bad_ticks + 1 if grew else 0
        if (self._can_bad_ticks > 0.5 * TICK_HZ
                and self.mode in ("MANUAL", "PLAYBACK", "MEASURE")):
            ch, err = self._can_err_last
            self._trip(f"CAN bus {ch} is not accepting frames ({err}) — commands are not "
                       f"reaching the drives")
            self._can_bad_ticks = 0

    def _watch_warnings(self, t_mono, pr, cr, sp, tp, er):
        """Warn levels sit BELOW the trip thresholds so a dump catches the approach, not only the
        fall. These never stop the robot."""
        if self.bb is None:
            return
        for i in range(paths.N_MOTORS):
            n = paths.MOTOR_NAMES[i]
            hit = None
            if cr[i] == cr[i] and pr[i] == pr[i] and abs(pr[i] - cr[i]) > WARN_TRACK_ERR_DEG:
                hit = ("track", f"{n} tracking error {pr[i] - cr[i]:+.1f} deg "
                                f"(warn {WARN_TRACK_ERR_DEG})")
            elif abs(sp[i]) > WARN_SPD_ERPM:
                hit = ("speed", f"{n} speed {sp[i]:.0f} ERPM (warn {WARN_SPD_ERPM:.0f})")
            elif tp[i] == tp[i] and tp[i] >= WARN_TEMP_C:
                hit = ("temp", f"{n} temp {tp[i]:.0f}C (warn {WARN_TEMP_C})")
            elif er[i]:
                hit = ("err", f"{n} drive error code {int(er[i])}")
            if hit is None:
                continue
            key = f"{hit[0]}:{n}"
            if t_mono - self._warn_last.get(key, -1e9) < 30.0:
                continue
            self._warn_last[key] = t_mono
            self._bb_event("warn", kind=hit[0], motor=n, message=hit[1], mode=self.mode,
                           pos_raw=pr[i], cmd_raw=cr[i], spd=sp[i], temp=tp[i], err=int(er[i]))
            self._bb_dump(f"warn_{hit[0]}", motor=n, message=hit[1])

    # ================================================================= continuity heartbeat
    def _tick_anchor(self, t_mono):
        """Rewrite the pose anchor while the robot is stationary and fully reporting.

        This is what lets the next process tell a renumbered encoder origin from a robot that is
        simply parked away from its zero pose. It writes only what it can vouch for:

          * a COMPLETE pose -- a joint we never heard from is a joint the next process cannot
            compare, and a partial anchor would silently narrow the check to whoever was awake;
          * a STATIONARY pose -- if the daemon is killed mid-move the last write must not be from
            before the travel, or the next process reads that travel as an origin jump;
          * the zero_epoch it belongs to, so an anchor older than the calibration is discarded
            rather than believed.

        Never on the critical path: a failed write costs the heartbeat, not the tick."""
        if self.calib is None or not self.calib.complete:
            return                                   # nothing to be continuous WITH yet
        raw, still = {}, True
        for n, m in self.by_name.items():
            if m.pos is None or m.pos != m.pos:      # silent or NaN: the pose is not complete
                return
            if abs(m.spd or 0.0) >= ANCHOR_STILL_ERPM:
                still = False
                break
            raw[n] = float(m.pos)
        if not still or len(raw) != paths.N_MOTORS:
            return
        if not self._anchor.should_write(raw, t_mono, ANCHOR_MIN_PERIOD_S,
                                         ANCHOR_REFRESH_S, ANCHOR_MOVED_DEG):
            return
        try:
            self._anchor.write(raw, self.calib.zero_epoch, self.mode, t_mono)
        except OSError as e:
            if t_mono - getattr(self, "_anchor_err_logged", -1e9) > 300.0:
                self._anchor_err_logged = t_mono
                self._bb_event("anchor.write_failed", error=str(e), mode=self.mode,
                               note="the continuity heartbeat is not being written; the next "
                                    "restart will fall back to the zero-capture comparison and "
                                    "may ask for a re-zero it does not need")

    # ================================================================= pre-move guard
    def _premove_guard(self):
        """Is it safe to command absolute positions right now? (ok, reason, detail) — pure.

        Three checks, none of which fires on the normal zero -> home workflow:

          (i)   RANGE SANITY, always decisive. calibration + the reported raw must imply a pose the
                joint can physically be in. On 2026-08-10 left.cam implied 678 deg on a +-88 deg
                axis; this alone would have refused the move.
          (ii)  CONTINUITY, decisive whenever we have watched every tick since the zero capture. A
                logged origin jump means the calibration is stale, full stop.
          (iii) RAW-AT-REST, decisive only when we CANNOT vouch for continuity — a calibration
                restored from disk and never re-captured in this process. The drives re-randomise
                their raw origin on every power cycle, so a stale file is precisely the trap; and
                since gravity sag also moves the joints while we were dead, a mismatch is
                genuinely ambiguous and must be resolved by a re-zero rather than by guessing.

        WHAT (iii) COMPARES AGAINST, and why it changed. The reference is the pose anchor the
        previous process left behind (calibration.PoseAnchor): where the encoders read a second or
        so before the daemon went down. It falls back to the zero capture only when there is no
        usable anchor.

        That fallback used to be the ONLY reference, and it made the check ask the wrong question.
        `zero_raw` is where the encoders read while the operator held the robot in its zero pose,
        so comparing against it asks "is the robot back in the zero pose?" -- which stops being the
        same question as "did an origin move?" the first time the robot is commanded anywhere.
        After a Home the cams sat at 46 deg (the previous robot's STAND_POSE_DEG), four times the tolerance, so
        restarting the web UI on a parked robot refused a healthy calibration and demanded a
        re-zero, every time. Measured on the robot 2026-09-23: right.cam +45.0, left.cam -41.5,
        both thighs ~21 deg off the zero capture, with a calibration in perfect health.

        The anchor restores the original question without weakening it. A power cycle still
        re-randomises the origins and still fails; a joint moved by hand while the daemon was down
        still fails; an origin that renumbered itself in the blind window still fails. Only the
        false alarm goes away.

        ONCE PASSED, DONE. Continuity established at startup is latched: from then on check (ii),
        which watches every tick, is a strictly better witness than any stored pose, and re-running
        (iii) against a startup snapshot would refuse the robot the moment it legitimately moved.
        """
        raw_now = {n: m.pos for n, m in self.by_name.items()}
        anchored = self._anchor_at_start.valid_for(self.calib.zero_epoch)
        detail = {"raw_now": {n: (None if v is None else round(v, 3)) for n, v in raw_now.items()},
                  "raw_at_last_zero": self.calib.raw_at_rest(),
                  "compare": self.calib.compare_raw(raw_now),
                  "zero_epoch": self.calib.zero_epoch,
                  "zeroed_this_session": self.calib.zero_epoch != self._zero_epoch_at_start,
                  "moved_since_zero": self._cmd_zero_epoch == self.calib.zero_epoch,
                  "continuity_ok": self._continuity_ok,
                  "anchor": self._anchor_at_start.snapshot(),
                  "anchor_usable": anchored,
                  "anchor_compare": (self._anchor_at_start.compare(raw_now) if anchored else None),
                  "origin_jumps_since_zero": list(self._raw_jumps)}

        # (i) range sanity
        for n, m in self.by_name.items():
            if m.pos is None:
                continue
            side, role = paths.split_name(n)
            lo, hi = self._hard_bounds(side, role)
            norm = self.calib.norm(n, m.pos)
            if not (lo - RANGE_SANITY_SLACK_DEG <= norm <= hi + RANGE_SANITY_SLACK_DEG):
                return False, (f"{n}: calibration says this joint is at {norm:+.1f} deg, but its "
                               f"range is [{lo:.0f}, {hi:.0f}] — the raw origin and the zero do "
                               f"not agree. Re-zero before moving."), detail

        # (ii) an origin jump seen with our own eyes since the last capture
        if self._raw_jumps:
            j = self._raw_jumps[-1]
            return False, (f"{j['motor']}: pos_raw jumped {j['delta']:+.1f} deg while LIMP and not "
                           f"turning ({j['before']:.1f} -> {j['after']:.1f}) — the encoder origin "
                           f"moved, so the zero is stale. Re-zero before moving."), detail

        # (iii) raw-at-rest, when continuity is unknowable
        if not detail["zeroed_this_session"] and not self._continuity_ok:
            if anchored:
                ref = detail["anchor_compare"]
                what = "the pose this daemon last recorded before it went down"
                advice = ("A leg moved, settled, or the motor power was cycled while the UI was "
                          "down. Re-zero before moving.")
            elif detail["raw_at_last_zero"]:
                ref = detail["compare"]
                what = "the zero capture"
                advice = ("There is no continuity record from the previous run (it was killed "
                          "before writing one, or this is the first run since the feature "
                          "landed), so the zero pose is the only reference left and the robot is "
                          "not standing in it. Re-zero before moving.")
            else:
                ref = None
            if ref:
                off = {n: c for n, c in ref.items()
                       if abs(c["delta"]) > RAW_AT_REST_TOL_DEG}
                if off:
                    worst = max(off, key=lambda n: abs(off[n]["delta"]))
                    # An origin renumber lands pos_raw on EXACTLY 0.0 (8264 of them in 9.87 h of
                    # log on 2026-08-26), which is worth saying out loud: it separates "the board
                    # renumbered itself" from "the leg settled" without changing the verdict.
                    renum = sorted(n for n, c in off.items() if c["now"] == 0.0)
                    hint = ((" " + ", ".join(renum) + " now read exactly 0.0, which is the "
                             "signature of a driver board rewriting its own origin.")
                            if renum else "")
                    return False, (
                        f"{worst}: pos_raw is {off[worst]['now']:.1f} but {what} recorded "
                        f"{off[worst]['then']:.1f} ({off[worst]['delta']:+.1f} deg, "
                        f"{len(off)} joint(s) off by more than "
                        f"{RAW_AT_REST_TOL_DEG:.0f}).{hint} {advice}"), detail
                # Nothing is off: the origins did not move in the blind window. Continuity is
                # established, and from here the tick-by-tick watchdog (ii) carries it.
                self._continuity_ok = True
                self._bb_event("premove.continuity_ok", reference=what,
                               compare=ref, tol_deg=RAW_AT_REST_TOL_DEG,
                               anchor=detail["anchor"], zero_epoch=self.calib.zero_epoch,
                               note="restart continuity confirmed against a watched pose; the "
                                    "restored calibration stands without a re-zero")
        return True, "", detail

    def _activation_allowed(self):
        """_motion_allowed() plus the pre-move guard. Every transition out of LIMP goes through
        here; refusals are latched, logged with BOTH raw poses, and dumped."""
        ok, why = self._motion_allowed()
        if not ok:
            return False, why
        ok, why, detail = self._premove_guard()
        if ok:
            self._guard_latched, self._guard_detail = "", {}
            return True, ""
        self._guard_latched, self._guard_detail = why, detail
        self._last_reject = why
        last_why, last_t = self._guard_logged
        now = time.monotonic()
        if why != last_why or (now - last_t) > 30.0:      # do not spam on a polling UI
            self._guard_logged = (why, now)
            # one dict, for the reason spelled out at the thermal.done call site: a key
            # appearing in both halves is a TypeError at binding, not a merge
            self._bb_event("premove.refused",
                           **dict(detail, reason=why, mode=self.mode))
            self._bb_dump("premove_guard_refused", why=why)
        return False, why

    # ----------------------------------------------------------------- requests
    def _consume_requests(self, now):
        with self.lock:
            req_mode = self._req_mode
            self._req_mode = None
            clear = self._req_clear_estop
            self._req_clear_estop = False
            pb_req = self._playback_req
            self._playback_req = None
            pb_patch = self._playback_patch
            self._playback_patch = None
            rec_cmds = self._record_cmds
            self._record_cmds = []
            meas_req = self._measure_req
            self._measure_req = None
            meas_stop = self._measure_stop
            self._measure_stop = False
            th_req = self._thermal_req
            self._thermal_req = None
            th_stop = self._thermal_stop
            self._thermal_stop = False
            id_req = self._wiggle_req
            self._wiggle_req = None
            id_stop = self._wiggle_stop
            self._wiggle_stop = False
            pol_req = self._pol_req
            self._pol_req = None

        if clear and self.mode == "ESTOPPED":
            self.estop_event.clear()
            with self.lock:
                was = self.estop_reason
                self.estop_reason = ""
            self._bb_event("estop.clear", previous_reason=was)
            self._set_mode("LIMP", "e-stop cleared by operator")

        if self.mode == "ESTOPPED":
            self._policy_drop_req(pol_req, "the e-stop is latched")
            return                                          # latched: ignore everything else

        for cmd, leg, kind in rec_cmds:
            self._handle_record_cmd(cmd, leg, kind, now)

        if pb_req is not None:
            ok, why = self._activation_allowed()
            if ok:
                ok, why = self._mit_hold_guard()
            if ok:
                self._start_playback(pb_req, now)
            else:
                self._last_reject = why

        if pb_patch is not None and self._pb is not None:
            self._apply_playback_patch(pb_patch, now)

        if meas_stop and self._meas is not None:
            self._meas["running"] = False               # user-ended; keep the log for saving
            self._bb_event("measure.stop", leg=self._meas.get("leg"),
                           n_samples=len(self._meas.get("buf_t", [])))
        if meas_req is not None:
            ok, why = self._activation_allowed()
            if ok:
                ok, why = self._mit_hold_guard()
            if ok:
                self._start_measure(meas_req, now)
            else:
                self._last_reject = why

        if th_stop and self._therm is not None:
            self._therm["running"] = False
            self._therm["abort"] = self._therm["abort"] or "stopped by operator"
            self._bb_event("thermal.stop", motor=self._therm["motor"])
        if th_req is not None:
            ok, why = self._activation_allowed()
            if ok:
                ok, why = self._mit_hold_guard()
            if ok:
                self._start_thermal(th_req, now)
            else:
                self._last_reject = why

        if id_stop and self._wiggle is not None:
            self._wiggle["running"] = False
            self._wiggle["abort"] = self._wiggle["abort"] or "stopped by operator"
            self._bb_event("identify.stop", motor=self._wiggle["motor"])
        if id_req is not None:
            ok, why = self._activation_allowed()
            if ok:
                ok, why = self._mit_hold_guard()
            if ok:
                self._start_identify(id_req, now)
            else:
                self._last_reject = why

        if pol_req is not None:
            ok, why = self._activation_allowed()
            if ok:
                self._start_policy(pol_req, now)
            else:
                self._last_reject = why
                self._policy_drop_req(pol_req, why)

        if req_mode and req_mode != self.mode:
            if req_mode == "LIMP":
                if self._pol is not None and self._pol["phase"] != "done":
                    # end it, do NOT drop it: the run log is the whole point of having run it
                    self._policy_end(self._pol, now, "operator requested LIMP",
                                     allow_hold=False)
                self._pb = None
                self._meas = None                          # finished/aborted run is cleared here
                self._therm = None
                self._wiggle = None
                self._end_active_record()
                self._enter_hold(None)
                with self.lock:
                    self._manual_targets = {}
                    self._manual_override = False          # override never survives a mode change
                self._set_mode("LIMP", "operator requested LIMP")
            elif req_mode == "MANUAL":
                ok, why = self._activation_allowed()
                if ok:
                    if self.mode != "MANUAL":
                        # enter without a jump: hold the current pose; keep targets that were
                        # posted with this request, fill the rest from the held pose
                        self._held = {n: self.calib.norm(n, m.pos)
                                      for n, m in self.by_name.items()}
                        with self.lock:
                            for n, v in self._held.items():
                                self._manual_targets.setdefault(n, v)
                            for s in self._sine.values():
                                s["enabled"] = False
                        self._enter_hold(now)
                    self._set_mode("MANUAL", "operator requested MANUAL")
                else:
                    self._last_reject = why

    def _enter_hold(self, now):
        """(a) hold-before-move: latch the raw pose to hold, and reset the travel budget.

        `now is None` cancels it (going limp). The held raw is the MEASURED encoder value, not
        anything derived from the calibration, which is what makes this safe when the zero is
        wrong: whatever the offsets say, set_pos(where you already are) cannot slew anywhere."""
        if now is None:
            self._hold_until, self._hold_raw = 0.0, {}
            self._travel, self._travel_prev = {}, {}
            return
        self._hold_raw = {n: m.pos for n, m in self.by_name.items() if m.pos is not None}
        self._hold_until = now + HOLD_BEFORE_MOVE_S
        self._travel = {n: 0.0 for n in self._hold_raw}
        self._travel_prev = dict(self._hold_raw)
        self._bb_event("premove.hold", hold_s=HOLD_BEFORE_MOVE_S, raw=self._hold_raw,
                       note="first command after enable is set_pos(current raw) — "
                            "calibration-independent, stops the sag, cannot slew")

    # ----------------------------------------------------------------- MANUAL (hold + sine)
    def _tick_manual(self, now, dt):
        ok, why = self._motion_allowed()
        if not ok:
            self._trip(why)
            return

        # (a) hold-before-move. For the first HOLD_BEFORE_MOVE_S after enabling we command each
        # joint to the raw angle it was measured at — NOT through the calibration. This catches
        # the sag instantly and is safe even against a completely wrong zero; only after it do we
        # start slewing toward absolute targets.
        if now < self._hold_until:
            notes = []
            for n, m in self.by_name.items():
                raw = self._hold_raw.get(n)
                if raw is None:
                    continue
                notes.append(self._send_hold(n, m, raw))
                self._last_cmd_raw[n] = raw
            self._hold_note = "; ".join(x for x in notes if x)
            self._held = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()
                          if m.pos is not None}
            return

        # pelvis slider: ramps its offset and writes the pose into _manual_targets. Like ⚖ Balance
        # it is a guided move under the feasibility net (its whole path was checked at request time)
        pelvis_on = self._tick_pelvis(now, dt)
        with self.lock:
            desired = dict(self._manual_targets)
            homing = self._home_active
            bal = self._bal
            # homing (and the pelvis slider) trusts the feasibility net, not the eroded gait polygon
            override = self._manual_override or homing or pelvis_on
            pelvis_relax = pelvis_on and self._pelvis["relax"]
            slew = self._home_slew if homing else self._slew_dps
            sine = {n: dict(s) for n, s in self._sine.items()}

        if bal is not None:
            # ⚖ Balance: the IMU loop writes the targets. A guided move like Home (feasibility net,
            # homing tracking limit), at its own slew so the drive is the only lag in the loop.
            imu = self._balance_imu()
            if imu is None:
                self.balance_stop("IMU attitude missing or stale")
                self._last_reject = "balance stopped: IMU attitude missing or stale — holding"
                bal = None
            elif imu[3] > BALANCE_IMU_LATE_S:
                # a late sample (not yet a stale one): hold the last correction, do not steer on it
                desired = dict(desired)
                override, slew = True, BALANCE_SLEW_DPS
            else:
                pitch, roll, gyr, _ = imu
                if bal.falling(pitch, roll):
                    self._trip(f"balance: tilt {pitch:+.1f} / {roll:+.1f} deg (pitch/roll) beyond "
                               f"{bal.p['fall_deg']:.0f} deg — falling")
                    return
                desired = bal.step(dt, pitch, roll, float(gyr[1]), float(gyr[0]))
                override, slew = True, BALANCE_SLEW_DPS
                with self.lock:
                    self._manual_targets.update(desired)      # what Stop freezes at, and the UI shows
                    self._bal_pub = dict(pitch=round(pitch, 2), roll=round(roll, 2),
                                         pitch_corr=round(bal.out["pitch"], 2),
                                         com_x=round(bal.out["com_x"], 1),
                                         com_y=round(bal.out["com_y"], 1),
                                         i_pitch=round(bal.i_pitch, 2),
                                         saturated=bool(bal.last.get("sat_pitch") or
                                                        bal.last.get("sat_com_x")))
        balancing = bal is not None

        held_before = dict(self._held)
        targets_norm = {}
        for n, m in self.by_name.items():
            cur = self._held.get(n, self.calib.norm(n, m.pos))
            s = sine[n]
            if s["enabled"]:
                mid, amp = (s["a"] + s["b"]) / 2.0, (s["b"] - s["a"]) / 2.0
                want = mid + amp * np.sin(2.0 * np.pi * s["freq"] * (now - (s["_blend0"] or now)))
            else:
                want = desired.get(n, cur)
            step = slew * dt                              # slew applies to sine too: no jumps ever
            tgt = cur + float(np.clip(want - cur, -step, step))
            self._held[n] = tgt
            side, role = paths.split_name(n)
            lo, hi = self._hard_bounds(side, role)
            targets_norm[n] = float(np.clip(tgt, lo, hi))

        # workspace check on the FULL tick before sending anything (play_trajectory.py:299-309)
        if not override:
            limits = self.wstore.limits if self.wstore else None
            tgt_by_motor = {self.by_name[n]: targets_norm[n] for n in targets_norm}
            ok, reason = pt.check_workspace(self.side_groups, tgt_by_motor, limits)
            if not ok:
                self._last_reject = reason
                self._held = held_before                   # do NOT advance through refused space
                return                                     # hold previous commands, don't send
        note = ""
        if override and self.fklut is not None and self.fklut.available:
            bad = ""
            for side in paths.SIDES:                       # physically-assemblable band net
                ok, reason = self.fklut.feasible_check(side, targets_norm[f"{side}.cam"],
                                                       targets_norm[f"{side}.thigh"])
                if not ok:
                    bad = reason
                    break
            if not bad:
                self._home_relax = False                   # back in the band: re-arm the net
            elif not ((homing and self._home_relax) or pelvis_relax):
                self._last_reject = bad
                self._held = held_before
                return
            else:
                # The move STARTED from a pose the band net rejects, so enforcing it here would
                # pin the robot in that pose forever — and getting out of it is the whole point of
                # Home / ⌖ Centre. The destination was validated before the move was accepted, the
                # slew is slow, and the hard clamps, the tracking-error trip and the E-STOP all
                # still apply. The net re-arms the moment the leg is back inside the band (above).
                note = (f"pelvis slider on the hard clamps only (the net rejects its standing "
                        f"pose) — {bad}" if pelvis_relax and not homing
                        else f"recovering toward a checked target — {bad}")
        self._last_reject = note

        if homing and not self._was_homing:              # (d) each new guided move: fresh budget
            self._travel, self._travel_prev = {}, {}
        self._was_homing = homing
        # (c) homing is a slow guided slew and should track well — a stale zero shows up as
        # tracking error within the first few degrees, long before the 25 deg playback threshold.
        track_lim = MAX_TRACK_ERR_HOMING_DEG if homing else MAX_TRACK_ERR_DEG
        self._cmd_zero_epoch = self.calib.zero_epoch     # we are commanding ABSOLUTE positions now
        notes = []
        for n, m in self.by_name.items():
            raw = self.calib.raw(n, targets_norm[n])
            notes.append(self._send_hold(n, m, raw))
            self._last_cmd_raw[n] = raw
            self._hold_note = "; ".join(x for x in notes if x)
            if not self.bypass["tracking"] and abs(m.pos - raw) > track_lim:
                self._trip(f"{n} tracking error {m.pos - raw:+.1f} deg (> {track_lim}"
                           f"{' while homing' if homing else ''})")
                return
        if homing and self._over_travel_budget(desired):
            return

    # ----------------------------------------------------------------- PLAYBACK
    def _over_travel_budget(self, desired):
        """(d) the backstop. A guided move that has swept more than TRAVEL_BUDGET_FACTOR times a
        joint's own range without arriving is not going to arrive — something between the command
        and the joint is lying, and the only safe thing left is to stop.

        Scoped to guided moves (Home / Centre) because only there is "arriving" well defined; free
        manual sliding legitimately accumulates unlimited travel. On 2026-08-10 left.cam reached
        ~1.9 output turns on a +-88 deg joint: this cuts that at ~0.6 of a turn whatever the
        calibration claims.

        Sized off _nominal_bounds, NOT _hard_bounds. The two were the same number until the knee
        pair's never-exceed clamp went to +-180 deg to let a workspace be drawn out to where the
        leg really reaches; budgeting off that would have quietly raised this backstop from 0.6 of
        an output turn to 1.3 of one, which is past the very excursion it was built to cut.
        test_travel_budget_is_bounded_by_the_joint_range asserts the budget stays under 360 deg.
        """
        for n, m in self.by_name.items():
            if m.pos is None:
                continue
            prev = self._travel_prev.get(n)
            self._travel_prev[n] = m.pos
            if prev is None:
                self._travel[n] = 0.0
                continue
            self._travel[n] = self._travel.get(n, 0.0) + abs(m.pos - prev)
            side, role = paths.split_name(n)
            lo, hi = self._nominal_bounds(side, role)
            budget = TRAVEL_BUDGET_FACTOR * (hi - lo)
            if self._travel[n] <= budget:
                continue
            want = desired.get(n)
            # `desired` is the FINAL target of the guided move, never the per-tick slew step —
            # comparing against the step would make every joint look permanently "arrived".
            if want is None or abs(self.calib.norm(n, m.pos) - want) <= TRAVEL_ARRIVED_DEG:
                self._travel[n] = 0.0                    # arrived; a fresh move gets a fresh budget
                continue
            self._trip(f"{n} travel budget: swept {self._travel[n]:.0f} deg without arriving "
                       f"(> {budget:.0f} = {TRAVEL_BUDGET_FACTOR}x its {hi - lo:.0f} deg range) — "
                       f"the commanded target does not correspond to a reachable pose")
            return True
        return False

    def _start_playback(self, req, now):
        data = req["data"]
        sides = [s for s in (("right", "left") if req["legs"] == "both" else (req["legs"],))
                 if data.get(s) is not None]
        if not sides:
            self._last_reject = f"trajectory has no data for legs={req['legs']}"
            return
        if req["left_phase"] is not None and data.get("left") is not None:
            data["left"]["phase_shift"] = float(req["left_phase"])
        for m in self.motors:
            m.integ = 0.0
            m.prev_target = None
            m.tvel = 0.0
        self._pb = dict(req, data=data, sides=sides, t0=now,
                        track_err_peak=0.0, track_err_worst=None, track_err_over=False,
                        start_pos={id(m): self.calib.norm(self._name_of[id(m)], m.pos)
                                   for m in self.motors})
        # no _enter_hold here: playback already ramps out of start_pos, whose first command is
        # calib.raw(calib.norm(pos)) == pos exactly, i.e. it holds where the robot already is.
        self._set_mode("PLAYBACK", "playback started", period=req.get("period"),
                       mode_law=req.get("mode"), sides=list(sides),
                       max_track_err=req.get("max_track_err"),
                       track_err_estop=req.get("track_err_estop"))

    def _apply_playback_patch(self, patch, now):
        pb = self._pb
        old_period = pb["period"]
        elapsed = now - pb["t0"]
        play_t = max(0.0, elapsed - pb["ramp"])
        phase = (play_t / old_period) % 1.0
        for k in ("period", "current_limit", "kp", "ki", "kd", "speed_limit",
                  "max_speed", "max_track_err"):
            if k in patch and patch[k] is not None:
                pb[k] = float(patch[k])
        pb["period"] = _clamp_period(pb["period"])   # live patch: never let phase divide by 0
        if patch.get("track_err_estop") is not None:
            pb["track_err_estop"] = bool(patch["track_err_estop"])
        if patch.get("reset_track_err"):
            # the peak is a per-attempt statistic: let the UI zero it when re-arming or retuning
            pb["track_err_peak"], pb["track_err_worst"] = 0.0, None
            pb["track_err_over"] = False
        if "left_phase" in patch and patch["left_phase"] is not None \
                and pb["data"].get("left") is not None:
            pb["data"]["left"]["phase_shift"] = float(patch["left_phase"])
        if pb["period"] != old_period and elapsed > pb["ramp"]:
            # keep phase continuity: re-anchor t0 so phase is unchanged at the new period
            pb["t0"] = now - pb["ramp"] - phase * pb["period"]

    def _tick_playback(self, now, dt):
        pb = self._pb
        if pb is None:
            self._set_mode("LIMP", "playback state vanished")
            return
        ok, why = self._motion_allowed()
        if not ok:
            self._trip(why)
            return
        self._cmd_zero_epoch = self.calib.zero_epoch    # commanding absolute positions
        # === re-implementation of play_trajectory.py:286-373 in the normalized frame ===
        elapsed = now - pb["t0"]
        ramp = min(1.0, elapsed / pb["ramp"]) if pb["ramp"] > 0 else 1.0
        play_t = max(0.0, elapsed - pb["ramp"])
        phase = (play_t / pb["period"]) % 1.0
        lim = ramp * (BYPASS_CURRENT_CEILING_A if self.bypass["torque"]
                      else pb["current_limit"])
        abd_override = {"right": pb["abd_right"], "left": pb["abd_left"]}
        active = [m for m in self.motors if m.side in pb["sides"]]

        targets_norm = {}
        for m in active:
            tgt_full = traj.reconstruct(pb["data"], m.side, phase,
                                        abduction_override=abd_override[m.side])[m.col]
            targets_norm[m] = (1 - ramp) * pb["start_pos"][id(m)] + ramp * float(tgt_full)

        limits = self.wstore.limits if self.wstore else None
        ok, reason = pt.check_workspace(pt.group_by_side(active), targets_norm, limits)
        if not ok:
            self._trip(f"playback workspace: {reason}")
            return

        pb["phase"] = phase
        for m in active:
            n = self._name_of[id(m)]
            target_raw = self.calib.raw(n, targets_norm[m])
            if pb["mode"] == "position":
                canio.set_pos(m.bus, m.cid, target_raw)
                self._last_cmd_raw[n] = target_raw
                err_deg = target_raw - m.pos
                if abs(err_deg) > pb["track_err_peak"]:
                    pb["track_err_peak"] = abs(err_deg)
                    pb["track_err_worst"] = n
                if abs(err_deg) > pb["max_track_err"]:
                    if pb["track_err_estop"]:
                        self._trip(f"{n} tracking err {err_deg:+.0f} deg "
                                   f"(> {pb['max_track_err']:.0f}) — hitting a stop?")
                        return
                    # override: keep running, but say so. The other trips are untouched.
                    pb["track_err_over"] = True
            else:
                # current mode: software PID in RAW frame -> SET_CURRENT, hard torque cap
                # (play_trajectory.py:325-345 verbatim, incl. governor + runaway cut)
                if m.prev_target is not None:
                    m.tvel = 0.3 * (target_raw - m.prev_target) / dt + 0.7 * m.tvel
                m.prev_target = target_raw
                err = target_raw - m.pos
                if ramp >= 1.0 and pb["ki"] > 0:
                    m.integ += err * dt
                    m.integ = float(np.clip(m.integ, -lim / pb["ki"], lim / pb["ki"]))
                curr = pb["kp"] * err + pb["ki"] * m.integ + pb["kd"] * (m.tvel - m.vel)
                curr = float(np.clip(curr, -lim, lim))
                if (not self.bypass["speed"] and pb["speed_limit"] > 0
                        and curr * m.spd > 0 and abs(m.spd) > pb["speed_limit"]):
                    band = 0.3 * pb["speed_limit"]
                    curr *= float(np.clip((pb["speed_limit"] + band - abs(m.spd)) / band, 0.0, 1.0))
                canio.set_current(m.bus, m.cid, curr)
                if not self.bypass["speed"] and abs(m.spd) > pb["max_speed"]:
                    self._trip(f"{n} runaway {m.spd:.0f} ERPM (> {pb['max_speed']:.0f})")
                    return

    # ----------------------------------------------------------------- MEASURE (system-ID)
    # ---------------------------------------------------------------- thermal bursts
    def thermal_start(self, spec):
        """Validate a burst request and queue it. Returns (ok, why) -- the CAN thread starts it.

        Every bound is computed HERE, against the pose the joint is actually in, rather than being
        trusted from the web request. The window is intersected with the joint's hard band and with
        the safe-workspace room it has right now, so a burst can never dither a leg into a stop or
        into the other leg."""
        if self._wiggle is not None and self._wiggle["running"]:
            return False, "an identification wiggle is still running"
        # The free-joint dither this panel shipped with self-excited on right.cam at 30 A and
        # destroyed its envelope in 0.21 s (2026-08-28); see the retraction at the top of
        # thermal_excite.py. There is no current-mode law that is both worth depositing and
        # gentle on an unloaded JOINT, so a leg on the robot has to be held by something other
        # than software.
        # Two ways a burst is allowed, and neither is the retracted free-JOINT dither:
        #   blocked -- the joint is clamped and must not move; unidirectional saturated current.
        #   free    -- the motor is off the robot with NOTHING on the shaft. Tracks a
        #              position-mode sine so the current comes from the rotor fighting its own
        #              inertia (thermal_excite.step_sine) -- unidirectional current cannot heat a
        #              free rotor (back-EMF), and the sine only works unloaded.
        rotor = str(spec.get("rotor_mode", "blocked" if spec.get("rotor_is_blocked") else ""))
        if rotor not in ("blocked", "free"):
            return False, ("a burst needs the rotor declared: 'blocked' (joint clamped, the "
                           "experiment that works) or 'free' (motor off the robot, nothing on the "
                           "shaft). The free-JOINT dither -- a leg on a spinning shaft -- is "
                           "retracted: it self-excited on right.cam at 30 A and left its window "
                           "in 0.21 s.")
        name = str(spec.get("motor", ""))
        if name not in paths.MOTOR_NAMES:
            return False, "unknown motor {!r}".format(name)
        m = self.by_name[name]
        if m.pos is None:
            return False, "{} is not reporting -- never energising a drive we cannot watch".format(name)
        try:
            amps = float(spec.get("amps", 6.0))
            duration = float(spec.get("duration_s", 5.0))
        except (TypeError, ValueError):
            return False, "amps and duration_s must be numbers"
        if not (amps == amps and duration == duration):            # NaN: json.loads makes them
            return False, "amps and duration_s must be numbers"
        if amps <= 0 or amps > THERMAL_MAX_AMPS:
            return False, "amps must be in (0, {:.0f}]".format(THERMAL_MAX_AMPS)
        # Predicted-energy gate. The parameters this uses are placeholders until the campaign is
        # finished, so it is a floor on the risk rather than a measurement -- but it is the only
        # thing standing between a 30 s burst at 30 A and a winding nobody can see cooking.
        ok, why, pred = thermal_excite.check_burst(self._thermal_params(name), amps, duration)
        if not ok:
            return False, why
        if not (thermal_excite.MIN_DURATION_S <= duration <= THERMAL_MAX_DURATION_S):
            return False, "duration must be {:.0f}-{:.0f} s".format(
                thermal_excite.MIN_DURATION_S, THERMAL_MAX_DURATION_S)

        side, role = paths.split_name(name)
        centre = self.calib.norm(name, m.pos)
        if rotor == "free":
            # Off the robot there is no workspace to intersect and no hard stop to respect --
            # the drift band in step_sine is the position bound. The sine is centred on the
            # MEASURED position, so like the wiggle it cannot slew on a wrong zero.
            try:
                freq = float(spec.get("freq_hz", THERMAL_FREE_FREQ_HZ))
                amp = float(spec.get("amp_deg", THERMAL_FREE_AMP_DEG))
            except (TypeError, ValueError):
                return False, "freq_hz and amp_deg must be numbers"
            if not (freq == freq and amp == amp):                  # NaN survives float()
                return False, "freq_hz and amp_deg must be numbers"
            if not (thermal_excite.FREE_SINE_FREQ_MIN_HZ <= freq
                    <= thermal_excite.FREE_SINE_FREQ_MAX_HZ):
                return False, "sine frequency must be {:.1f}-{:.0f} Hz".format(
                    thermal_excite.FREE_SINE_FREQ_MIN_HZ, thermal_excite.FREE_SINE_FREQ_MAX_HZ)
            if not (1.0 <= amp <= thermal_excite.FREE_SINE_AMP_MAX_DEG):
                return False, "sine amplitude must be 1-{:.0f} deg".format(
                    thermal_excite.FREE_SINE_AMP_MAX_DEG)
            try:
                env = thermal_excite.Envelope(
                    amps=amps, duration_s=duration, centre_deg=centre,
                    window_deg=amp, speed_erpm=THERMAL_SPEED_ERPM,
                    temp_abort_c=THERMAL_ABORT_TEMP_C, blocked=True, mode="free",
                    freq_hz=freq, sine_amp_deg=amp)
            except ValueError as e:
                return False, str(e)
            with self.lock:
                self._thermal_req = {"motor": name, "env": env,
                                     "ambient_c": spec.get("ambient_c")}
            return True, ""
        lo, hi = self._hard_bounds(side, role)
        # how far this joint can actually travel from here without leaving the safe workspace
        pose = {n: self.calib.norm(n, mm.pos) for n, mm in self.by_name.items()
                if mm.pos is not None}
        room_up = self._safe_room(pose, name, +1.0, THERMAL_WINDOW_DEG) if len(pose) == paths.N_MOTORS else 0.0
        room_dn = self._safe_room(pose, name, -1.0, THERMAL_WINDOW_DEG) if len(pose) == paths.N_MOTORS else 0.0
        window = min(THERMAL_WINDOW_DEG, max(room_up, room_dn))
        try:
            env = thermal_excite.Envelope(
                amps=amps, duration_s=duration, centre_deg=centre, window_deg=max(window, 1.0),
                speed_erpm=THERMAL_SPEED_ERPM, temp_abort_c=THERMAL_ABORT_TEMP_C,
                pos_lo=max(lo, centre - room_dn), pos_hi=min(hi, centre + room_up),
                blocked=True, mode=rotor)
        except ValueError as e:
            return False, str(e)
        with self.lock:
            self._thermal_req = {"motor": name, "env": env,
                                 "ambient_c": spec.get("ambient_c")}
        return True, ""

    def _thermal_params(self, motor_name):
        """Thermal parameters for one motor, fitted if we have them and placeholders otherwise.

        Deliberately re-read per call rather than cached: the whole point of the campaign is that
        these numbers change while the robot is powered, and a burst gated on a stale copy of them
        is gated on nothing."""
        import thermal as _th
        role = paths.split_name(motor_name)[1]
        kind = "AK60-39" if role == "abd" else "AKE90-8"
        try:
            fitted = _th.load_params(os.path.join(paths.DEPLOY, "thermal_params.json"))
            if kind in fitted:
                return fitted[kind]
        except (OSError, ValueError, KeyError):
            pass
        return _th.DEFAULT_PARAMS[kind]

    def thermal_stop(self):
        with self.lock:
            self._thermal_stop = True

    def get_thermal(self):
        """The finished burst, for the HTTP layer to persist. None while one is still running."""
        t = self._therm
        if t is None or t["running"]:
            return None
        return {"motor": t["motor"], "envelope": t["env"].as_dict(),
                "summary": t["ex"].summary(), "abort": t["abort"],
                "drive_t_start_c": t["t_start"], "drive_t_peak_c": t["t_peak"],
                "ambient_c": t["ambient_c"],
                "elapsed_since_end_s": (time.monotonic() - t["t_end"]) if t["t_end"] else 0.0,
                "log": {k: list(v) for k, v in t["buf"].items()}}

    def _start_thermal(self, req, now):
        m = self.by_name[req["motor"]]
        free = req["env"].free_rotor
        self._therm = {
            "motor": req["motor"], "env": req["env"],
            # the sine gets a longer ramp: its first cycles are the position loop settling, and a
            # velocity step into a bare rotor is exactly the impulse the raised cosine removes
            "ex": thermal_excite.BurstExciter(req["env"], ramp_s=1.0 if free else 0.25),
            "t0": now, "t_end": None, "running": True, "abort": None,
            # hold-before-move for the position-mode sine, same rule as manual/identify: the first
            # commands are set_pos(measured raw), which cannot slew whatever the zero says
            "t_move": now + (HOLD_BEFORE_MOVE_S if free else 0.0),
            "raw0": m.pos,
            "t_start": m.temp, "t_peak": m.temp, "ambient_c": req.get("ambient_c"),
            "buf": {"t": [], "amps_cmd": [], "amps_meas": [], "pos": [], "pos_cmd": [],
                    "spd": [], "temp": []},
            "last_rx": now,
        }
        self._last_reject = ""
        self._set_mode("THERMAL", "thermal burst started", motor=req["motor"],
                       **req["env"].as_dict())

    def _tick_thermal(self, now, dt):
        """One tick of a burst -- or of the WAIT that follows it.

        The wait is not idle time. The case temperature peaks roughly a winding time constant
        AFTER the current stops, so the drive's own peak is still ahead of us when the burst ends;
        the mode therefore stays in THERMAL, streaming limp, tracking that peak, until the operator
        saves. Dropping to LIMP at the end of the burst would throw away the measurement."""
        t = self._therm
        if t is None:
            self._set_mode("LIMP", "thermal state vanished")
            return
        m = self.by_name[t["motor"]]
        if m.pos is not None:
            t["last_rx"] = now
        # the peak keeps being tracked through the whole wait, not just the burst
        if m.temp is not None:
            t["t_peak"] = max(t["t_peak"] if t["t_peak"] is not None else m.temp, m.temp)

        if not t["running"]:
            self._stream_limp()
            return

        ok, why = self._motion_allowed()
        if not ok:
            t["running"] = False
            t["abort"] = why
            t["t_end"] = now
            self._stream_limp()
            self._trip(why)
            return

        # EVERY other drive is actively held limp for the whole burst -- unaddressed is not the
        # same as commanded, and only one motor is supposed to be moving here
        for n, mm in self.by_name.items():
            if n != t["motor"]:
                canio.set_current(mm.bus, mm.cid, 0.0)

        pos_norm = self.calib.norm(t["motor"], m.pos) if m.pos is not None else t["env"].centre
        if t["env"].free_rotor:
            # position-mode sine: the drive's own loop closes the fast loop (stable against the
            # actuation delay, unlike the retracted current-mode dither), and the heat comes from
            # the rotor fighting its own inertia. Hold-before-move first, like manual/identify.
            if now < t["t_move"]:
                if t["raw0"] is not None:
                    canio.set_pos(m.bus, m.cid, t["raw0"])
                    self._last_cmd_raw[t["motor"]] = t["raw0"]
                return
            el = now - t["t_move"]
            want, done, abort = t["ex"].step_sine(
                el, pos_norm, m.spd, m.temp, m.err, now - t["last_rx"],
                i_meas=None if m.pos is None else m.cur)
            amps_cmd = None
            if not done:
                raw = self.calib.raw(t["motor"], float(want))
                canio.set_pos(m.bus, m.cid, raw)
                self._last_cmd_raw[t["motor"]] = raw
        else:
            el = now - t["t0"]
            amps, done, abort = t["ex"].step(
                el, pos_norm, m.spd, m.temp, m.err, now - t["last_rx"],
                i_meas=None if m.pos is None else m.cur)
            canio.set_current(m.bus, m.cid, float(amps))
            amps_cmd, want = float(amps), None
        b = t["buf"]
        b["t"].append(round(el, 4))
        b["amps_cmd"].append(None if amps_cmd is None else round(amps_cmd, 3))
        b["amps_meas"].append(None if m.pos is None else round(float(m.cur), 3))
        b["pos"].append(None if m.pos is None else round(self.calib.norm(t["motor"], m.pos), 3))
        b["pos_cmd"].append(None if want is None else round(float(want), 3))
        b["spd"].append(None if m.pos is None else round(float(m.spd), 1))
        b["temp"].append(None if m.pos is None else int(m.temp))
        if done:
            t["running"] = False
            t["abort"] = abort
            t["t_end"] = now
            canio.set_current(m.bus, m.cid, 0.0)
            self._stream_limp()
            # Merge into ONE dict rather than passing abort= alongside **summary(): the
            # exciter's summary already carries `abort`, so the two collided and TypeError'd at
            # argument binding -- inside the branch that handles an ABORT, killing the control
            # loop at the exact moment it was shutting a runaway burst down (2026-08-28). Argument
            # binding happens before the callee runs, so no try/except in _bb_event could have
            # caught it; the fix has to be here, at the call.
            self._bb_event("thermal.done", **dict(t["ex"].summary(),
                                                  motor=t["motor"], abort=abort))
            self._bb_dump("thermal_burst", why=abort or "burst complete")

    # ---------------------------------------------------------------- joint identify
    # A plan costs two _safe_room scans -- about 40 _validate_pose evaluations -- and it is
    # served from the process that runs the CAN loop, on the same GIL. It is also POLLED by
    # the panel, and on 2026-08-29 a stale browser tab polled it 4x a second. The client is rate
    # limited now, but a client is not a safety boundary: memoise the answer briefly so no caller
    # can turn a poll into control-loop jitter. Keyed on the pose, so it still tracks a joint that
    # is actually being moved by hand.
    IDENT_PLAN_CACHE_S = 0.5

    def set_bypass(self, name, on, note=""):
        """Turn one safety limit off (or back on). Every change is an event in the black box.

        Returns (ok, message). The message is what the UI shows: it names what is now unguarded,
        because a bypass nobody remembers enabling is the failure mode this whole feature has."""
        if name not in BYPASS_NAMES:
            return False, "unknown bypass {!r} (have: {})".format(name, ", ".join(BYPASS_NAMES))
        on = bool(on)
        was = self.bypass[name]
        self.bypass[name] = on
        if was != on:
            self._bb_event("bypass", name=name, on=on, note=str(note)[:200], mode=self.mode,
                           active=[k for k, v in self.bypass.items() if v])
            if on:
                # worth a dump: whatever happens next, the record should say this was off
                self._bb_dump("bypass_enabled", why="{} limit bypassed by the operator".format(name))
        return True, ""

    def bypass_active(self):
        return [n for n in BYPASS_NAMES if self.bypass[n]]

    def identify_plan(self, spec):
        """Validate a wiggle and report the amplitude it would actually use. Queues NOTHING.

        Split out of identify_start so the panel can ask "would this work?" without energising a
        drive, and so a refusal can say which bound produced it. Returns (ok, why, plan).

        Bounds are computed HERE against the pose the joint is in right now -- the same treatment
        thermal_start gives a burst -- so a wiggle can never be argued into a hard stop by the web
        request."""
        if self._therm is not None and self._therm["running"]:
            return False, "a thermal burst is still running", None
        name = str(spec.get("motor", ""))
        if name not in paths.MOTOR_NAMES:
            return False, "unknown motor {!r}".format(name), None
        m = self.by_name[name]
        if m.pos is None:
            return False, "{} is not reporting -- never energising a drive we cannot watch".format(name), None
        try:
            want_amp = float(spec.get("amp_deg", IDENT_AMP_DEG))
            duration = float(spec.get("duration_s", IDENT_DURATION_S))
        except (TypeError, ValueError):
            return False, "amp_deg and duration_s must be numbers", None
        if not (want_amp == want_amp and duration == duration):   # NaN survives float()
            return False, "amp_deg and duration_s must be numbers", None
        if not (0.0 < want_amp <= IDENT_MAX_AMP_DEG):
            return False, "amplitude must be in (0, {:.0f}] deg".format(IDENT_MAX_AMP_DEG), None
        if not (0.5 <= duration <= IDENT_MAX_DURATION_S):
            return False, "duration must be 0.5-{:.0f} s".format(IDENT_MAX_DURATION_S), None

        side, role = paths.split_name(name)
        centre = self.calib.norm(name, m.pos)
        lo, hi = self._nominal_bounds(side, role)
        pose = {n: self.calib.norm(n, mm.pos) for n, mm in self.by_name.items()
                if mm.pos is not None}
        if len(pose) != paths.N_MOTORS:
            return False, "not every joint is reporting -- cannot bound the wiggle", None

        # pose rounded to 0.5 deg: fine enough that a hand-moved joint re-plans, coarse enough
        # that encoder dither does not defeat the cache
        ckey = (name, round(want_amp, 2), round(duration, 2), self.calib.zero_epoch,
                tuple(round(pose[n] * 2.0) for n in paths.MOTOR_NAMES))
        hit = self._plan_cache
        if hit is not None and hit[0] == ckey and (time.monotonic() - hit[1]) < self.IDENT_PLAN_CACHE_S:
            return hit[2]

        # The joint's OWN band. This is the bound that actually stops a joint hitting an end stop,
        # and it always applies -- so it is the NOMINAL range (the CAD travel widened by what this
        # robot has demonstrated), not the +-180 deg never-exceed clamp. The clamp is a refusal
        # threshold for a number that should never have been computed; it is not a statement that
        # the joint can swing 180 deg, and sizing a wiggle off it would size it off nothing.
        hard_up, hard_dn = max(0.0, hi - centre), max(0.0, centre - lo)

        # The gait-feasibility polygon, which is a different question: can the LEGS be in this
        # configuration. It can only advise from inside itself -- _safe_room scans outward from the
        # current pose and returns 0.0 for every direction when that pose is already outside the
        # recorded set. A robot hanging limp on a stand, sagging, is routinely outside it, and
        # taking that 0.0 at face value refused every wiggle on the real robot (2026-08-28) with a
        # message about being near a stop that was not true.
        #
        # Homing already resolves exactly this: "_manual_override = homing -- homing trusts the
        # feasibility net, not the eroded gait polygon". A +-5 deg dither about a joint's MEASURED
        # position, clamped to its hard band, is in the same category. So the polygon SHRINKS the
        # amplitude when it can speak, and is skipped -- loudly, in the returned plan -- when it
        # cannot.
        pose_ok, pose_why = self._validate_pose(pose, override=False)
        if pose_ok:
            amp = min(want_amp, self._safe_room(pose, name, +1.0, want_amp),
                      self._safe_room(pose, name, -1.0, want_amp), hard_up, hard_dn)
            bound = "safe workspace"
            note = ""
        else:
            amp = min(want_amp, hard_up, hard_dn)
            bound = "hard limits"
            note = ("the current pose is outside the recorded safe workspace ({}), so the wiggle "
                    "is bounded by {}'s own hard limits instead".format(pose_why, name))

        # The pre-move guard, asked here rather than only on the CAN thread. _activation_allowed
        # is the authority and still runs when the request is consumed, but it runs AFTER the HTTP
        # call has already returned 200 -- so a guard refusal reached the operator as a button that
        # did nothing. _premove_guard is documented pure, so asking it early costs nothing and
        # turns "nothing happened" into the sentence that says what to do about it.
        guard_ok, guard_why = self._motion_allowed()
        if guard_ok:
            guard_ok, guard_why, _detail = self._premove_guard()

        plan = {"motor": name, "amp_deg": float(amp), "duration_s": duration,
                "centre_deg": centre, "lo": lo, "hi": hi,
                "requested_amp_deg": want_amp, "bound": bound, "note": note,
                "hard_room_deg": round(min(hard_up, hard_dn), 2),
                "pose_in_workspace": bool(pose_ok),
                "guard_ok": bool(guard_ok), "guard_why": guard_why}
        if not guard_ok:
            return False, guard_why, plan
        if amp < IDENT_MIN_AMP_DEG:
            out = (False, ("{} has only {:.1f} deg of room here (bounded by {}) and the wiggle "
                           "needs {:.1f} -- move it away from the stop first"
                           .format(name, amp, bound, IDENT_MIN_AMP_DEG)), plan)
        else:
            out = (True, "", plan)
        self._plan_cache = (ckey, time.monotonic(), out)
        return out

    def identify_start(self, spec):
        """identify_plan, plus queueing it for the CAN thread."""
        ok, why, plan = self.identify_plan(spec)
        if not ok:
            return False, why
        with self.lock:
            self._wiggle_req = plan
        return True, ""

    def identify_stop(self):
        with self.lock:
            self._wiggle_stop = True

    def get_identify(self):
        """The finished wiggle and its verdict. None while one is still running."""
        i = self._wiggle
        if i is None or i["running"]:
            return None
        return self._identify_result(i)

    def _start_identify(self, req, now):
        self._wiggle = {
            "motor": req["motor"], "amp_deg": req["amp_deg"], "duration_s": req["duration_s"],
            "centre_deg": req["centre_deg"], "lo": req["lo"], "hi": req["hi"],
            "bound": req.get("bound", ""), "note": req.get("note", ""),
            "t0": now, "t_move": now + HOLD_BEFORE_MOVE_S, "t_end": None,
            "running": True, "abort": None,
            # raw pose at entry: what the other five are commanded to for the whole run, and the
            # datum every excursion is measured from. Raw, so none of this trusts the calibration.
            "raw0": {n: mm.pos for n, mm in self.by_name.items() if mm.pos is not None},
            "raw_lo": {}, "raw_hi": {}, "track_err": 0.0,
        }
        for n, r in self._wiggle["raw0"].items():
            self._wiggle["raw_lo"][n] = r
            self._wiggle["raw_hi"][n] = r
        self._last_reject = ""
        self._set_mode("IDENTIFY", "joint identification wiggle", motor=req["motor"],
                       amp_deg=round(req["amp_deg"], 2), duration_s=req["duration_s"])

    def _wiggle_envelope(self, u):
        """Raised-cosine in/out over IDENT_RAMP_S at each end, as a fraction of full amplitude.

        The sine already starts and ends at the centre after whole cycles; the envelope is what
        removes the velocity step, so the joint eases in and eases out instead of snapping."""
        i = self._wiggle
        ramp = min(IDENT_RAMP_S, 0.4 * i["duration_s"])
        if ramp <= 0.0:
            return 1.0
        if u < ramp:
            return 0.5 * (1.0 - np.cos(np.pi * u / ramp))
        if u > i["duration_s"] - ramp:
            return 0.5 * (1.0 - np.cos(np.pi * max(0.0, i["duration_s"] - u) / ramp))
        return 1.0

    def _tick_identify(self, now, dt):
        """One tick of the wiggle: sine on the selected joint, position hold on the other five.

        The other five are commanded to the RAW angle they were measured at when the run started,
        never through the calibration -- identical to the hold-before-move rule and for the same
        reason. It also makes the measurement clean: a LIMP joint can be back-driven through the
        4-bar by the joint that is moving, which would read as a second joint responding and would
        answer the mapping question wrongly."""
        i = self._wiggle
        if i is None:
            self._set_mode("LIMP", "identify state vanished")
            return

        # excursions are tracked across the whole run, including the hold and the tail
        for n, mm in self.by_name.items():
            if mm.pos is None or n not in i["raw_lo"]:
                continue
            i["raw_lo"][n] = min(i["raw_lo"][n], mm.pos)
            i["raw_hi"][n] = max(i["raw_hi"][n], mm.pos)

        if not i["running"]:
            self._stream_limp()                    # finished: hold limp until the panel clears it
            return

        ok, why = self._motion_allowed()
        if not ok:
            i["running"], i["abort"], i["t_end"] = False, why, now
            self._stream_limp()
            self._trip(why)
            return

        # every joint that is not under test holds where it started, for the whole run
        for n, mm in self.by_name.items():
            if n == i["motor"]:
                continue
            raw = i["raw0"].get(n)
            if raw is not None:
                canio.set_pos(mm.bus, mm.cid, raw)
                self._last_cmd_raw[n] = raw

        m = self.by_name[i["motor"]]
        if now < i["t_move"]:                      # (a) hold-before-move, on the test joint too
            raw = i["raw0"].get(i["motor"])
            if raw is not None:
                canio.set_pos(m.bus, m.cid, raw)
                self._last_cmd_raw[i["motor"]] = raw
            return

        u = now - i["t_move"]
        want = i["centre_deg"] + (i["amp_deg"] * self._wiggle_envelope(u)
                                 * float(np.sin(2.0 * np.pi * IDENT_FREQ_HZ * u)))
        want = float(np.clip(want, i["lo"], i["hi"]))
        if m.pos is not None:
            err = abs(self.calib.norm(i["motor"], m.pos) - want)
            i["track_err"] = max(i["track_err"], err)
            if err > i["amp_deg"] + IDENT_TRACK_MARGIN_DEG:
                i["running"] = False
                i["abort"] = ("{} is {:.1f} deg off a +-{:.1f} deg command -- more than a joint "
                              "that simply refuses to move could be. Most likely the calibration "
                              "sign is inverted and it is being driven away from the target."
                              .format(i["motor"], err, i["amp_deg"]))
                i["t_end"] = now
                self._stream_limp()
                self._bb_dump("identify_track_error", why=i["abort"])
                return
        raw = self.calib.raw(i["motor"], want)
        canio.set_pos(m.bus, m.cid, raw)
        self._last_cmd_raw[i["motor"]] = raw

        if u >= i["duration_s"]:                   # the envelope has already returned it to centre
            i["running"], i["t_end"] = False, now
            res = self._identify_result(i)
            self._bb_event("identify.done", motor=i["motor"], verdict=res["verdict"],
                           excursions=res["excursions"])
            self._bb_dump("identify", why="identify complete: " + res["verdict"])

    def _identify_result(self, i):
        """Per-joint excursion over the run, and what it says about the mapping.

        Excursion is max-min of the RAW encoder angle. calib.norm is sign*(raw-offset), so this is
        the same number of degrees the normalized axis moved -- but it is computed without the
        calibration, which is exactly what lets it be used to CHECK a calibration."""
        exc = {n: round(float(i["raw_hi"][n] - i["raw_lo"][n]), 2) for n in i["raw_lo"]}
        moved = sorted([n for n, v in exc.items() if v >= IDENT_MOVED_DEG], key=lambda n: -exc[n])
        sel = i["motor"]
        if i["abort"]:
            verdict, detail = "aborted", i["abort"]
        elif moved == [sel]:
            verdict = "confirmed"
            detail = "{} moved {:.1f} deg, and nothing else moved more than {:.1f}".format(
                sel, exc.get(sel, 0.0), IDENT_MOVED_DEG)
        elif not moved:
            verdict = "no-motion"
            detail = ("nothing moved more than {:.1f} deg. That drive is not following position "
                      "commands, or it is not the drive you think it is.".format(IDENT_MOVED_DEG))
        elif sel not in moved:
            verdict = "mismatch"
            detail = ("you selected {} but it barely moved ({:.1f} deg) -- {} moved instead. The "
                      "motor map is wrong.".format(sel, exc.get(sel, 0.0), " and ".join(moved)))
        else:
            others = [n for n in moved if n != sel]
            verdict = "coupled"
            detail = ("{} moved {:.1f} deg as commanded, but so did {}. Either they are "
                      "mechanically coupled, or two drives answer to the same id.".format(
                          sel, exc.get(sel, 0.0),
                          " and ".join("{} ({:.1f} deg)".format(n, exc[n]) for n in others)))
        return {"motor": sel, "amp_deg": round(i["amp_deg"], 2), "duration_s": i["duration_s"],
                "abort": i["abort"], "track_err_deg": round(i["track_err"], 2),
                "bound": i.get("bound", ""), "note": i.get("note", ""),
                "excursions": exc, "moved": moved, "verdict": verdict, "detail": detail,
                "threshold_deg": IDENT_MOVED_DEG}

    def _identify_pub(self, now):
        """Live wiggle state for the panel. None when none has been run this session."""
        i = self._wiggle
        if i is None:
            return None
        out = {"motor": i["motor"], "running": bool(i["running"]),
               "amp_deg": round(i["amp_deg"], 2), "duration_s": i["duration_s"],
               "elapsed_s": round(max(0.0, now - i["t_move"]), 2),
               "holding": now < i["t_move"], "abort": i["abort"]}
        if not i["running"]:
            out.update(self._identify_result(i))
        return out

    # ================================================================= POLICY (learned control)
    # A trained policy running on the drives, from the web UI, in this thread.
    #
    # WHY IT LIVES HERE AND NOT IN A SUBPROCESS
    # -----------------------------------------
    # controller/deploy/run_policy.py does exactly this from a terminal, and it refuses to start while
    # this daemon is up -- correctly, because the CAN bus has exactly ONE owner and two writers
    # race, the loser being a motor holding whichever frame arrived last. So "run a policy from the
    # panel" cannot mean "launch run_policy.py"; it has to mean running the control law inside the
    # loop that already owns the buses, the way THERMAL and IDENTIFY do.
    #
    # Everything that decides behaviour is still the deploy package, imported, not reimplemented:
    #   bundle.Bundle          the .npz that IS the control law (nets, stance, scales, gait cfg)
    #   controller.PolicyController   the 200 Hz law, byte-identical to what verify_export.py
    #                          proved against the torch policy inside MuJoCo
    #   safety.SafetyGovernor  clamp-then-kill on position/rate/torque/gains + the watchdogs
    #   thermal.MotorThermalModel     the winding observer that derates the torque budget
    #   jointmap.JointMap      model radians <-> normalized degrees, per joint, verified
    #   mit.pack               the force-control frame (kp-first, DLC 8 always)
    # This module contributes the parts that need the robot: the phase machine, the daemon's own
    # pre-move guard and workspace polygon, the flight-recorder events, and the dead-man.
    #
    # WHAT IT STILL DOES NOT DO: balance. Every bundle that can be deployed at all is railed in
    # roll and yaw in training (a policy that reads the privileged base velocity cannot run here at
    # all, and is refused at arm time). SUPPORT THE TORSO -- that is the `supported` acknowledgement
    # and it is the one hazard no check in this file can see.
    def policy_quiet_ui(self):
        """True while a policy is being armed or run: the UI side should go quiet.

        Everything the daemon does for the UI -- the 20 Hz stream to uiproc (telemetry, sensors and
        a full formatted snapshot per frame), proxied requests -- runs in THIS interpreter and
        competes with the control tick for the GIL. 2026-11-17, run 3 of standing04_xshape: the
        control law takes 3.5 ms alone on the Pi and 9.2 ms inside the daemon, the loop ran at
        60 Hz instead of 100, and the governor stopped the run. server.api_stream drops to
        STREAM_HZ_POLICY while this is True, and the browser stops polling telemetry and sensors."""
        if self._pol_arming or self.mode == "POLICY":
            return True
        p = self._pol
        return p is not None and p.get("phase") not in (None, "done")

    def policy_arm(self, spec):
        """policy_arm, with the UI kept quiet while it runs -- its timing probe measures the
        control law under the load a run will actually see (policy_quiet_ui)."""
        self._pol_arming = True
        try:
            return self._policy_arm(spec)
        finally:
            self._pol_arming = False

    def _policy_arm(self, spec):
        """Validate a run request end to end and queue it. Returns (ok, why, info).

        Runs on the HTTP thread on purpose: loading a bundle, building the nets and scanning the
        workspace for the stance are tens of milliseconds of work, and none of it may happen inside
        the control tick. What crosses into the CAN thread is finished objects only."""
        info = {}
        busy = self._policy_busy_with()
        if busy:
            return False, busy, info
        if self._pol is not None and self._pol["phase"] not in ("done",):
            return False, "a policy run is already active", info

        # ---- the acknowledgement no software check can replace ---------------------------------
        if spec.get("supported") is not True:
            return False, ("confirm the torso is physically supported. A fall is the expected "
                           "outcome of removing that support: a planar-plant bundle was trained "
                           "with the base's roll and yaw RAILED, has never experienced them free "
                           "and is open-loop there -- and a free-plant v2 bundle has only ever "
                           "balanced in simulation, which is not the same as on this machine."), info

        # ---- the bundle -----------------------------------------------------------------------
        fname = os.path.basename(str(spec.get("file", "")))
        if not fname.endswith(".npz") or not fname[:-4]:
            return False, "a policy bundle is a .npz file", info
        # both bundle directories: export_policy.py writes to deploy/bundles/, the panel's upload
        # writes to data/policies/, and a name resolves against whichever has it
        path = paths.find_policy_bundle(fname)
        if path is None:
            return False, "no bundle {!r} in data/policies/ or deploy/bundles/".format(fname), info
        try:
            from bundle import Bundle
            from controller import PolicyController
            from controller_v2 import PolicyControllerV2
            from controller_balance import PolicyControllerBalance
            import thermal as TH
            b = Bundle.load(path)
        except Exception as e:                              # noqa: BLE001 -- surfaced as data
            return False, "not a loadable policy bundle: {}".format(e), info

        # ---- the control rate ------------------------------------------------------------------
        # control_dt is a CONSTANT inside both control laws, so the loop must give the bundle its
        # own rate exactly. The loop runs at TICK_HZ (100 Hz), a v2 bundle's own rate, so v2 gets
        # every tick and the whole 10 ms. A slower bundle gets every Nth tick, with the frame it
        # produced re-sent on the ticks in between; a v1 bundle (200 Hz) is faster than the loop
        # and is refused. An integer ratio only: 100/66.7 is not a control law, it is a rounding
        # error with gains.
        hz = 1.0 / float(b.control_dt)
        decim = int(round(TICK_HZ / hz))
        if decim < 1 or abs(TICK_HZ / decim - hz) > 0.5:
            why = ("faster than the loop itself" if hz > TICK_HZ
                   else "not a whole fraction of the loop rate")
            return False, ("this bundle wants {:.1f} Hz control and the loop runs at {:.0f} -- "
                           "{}. The gait clock, the slew limit and the governor's rate cap are all "
                           "per-step constants, so there is no tick pattern that delivers it and "
                           "running it at a rate it was not trained at is a different control law."
                           .format(hz, TICK_HZ, why)), info
        ctrl_dt = 1.0 / hz
        if bool(b.meta.get("obs_base_vel")):
            return False, ("this bundle was trained with the PRIVILEGED base velocity in its "
                           "observation (obs_base_vel=True). No robot can produce that number, so "
                           "the policy cannot be deployed at all -- re-train or export a checkpoint "
                           "with obs_base_vel=False."), info

        # ---- the joint map: a sign error here drives corrections the WRONG WAY at 200 N*m/rad ---
        if tuple(JM.MOTOR_NAMES) != tuple(paths.MOTOR_NAMES):
            return False, ("jointmap and paths disagree about motor ordering -- refusing to guess "
                           "which column is which joint"), info
        jm_path = os.path.join(paths.DEPLOY, "deploy_map.json")
        try:
            jm = JM.JointMap.load(jm_path)
        except OSError:
            return False, ("controller/deploy/deploy_map.json does not exist -- the model->motor joint "
                           "map has never been built on this robot. Run "
                           "controller/deploy/make_deploy_map.py after verifying fklut."), info
        except (ValueError, KeyError) as e:
            return False, "deploy_map.json is unreadable: {}".format(e), info
        jm_ok, jm_why = jm.check_ready()
        if not jm_ok and spec.get("skip_jointmap_check") is not True:
            return False, jm_why, info

        # ---- the IMU: gravity is the only thing that can say the robot has fallen ---------------
        sh = self.sense
        no_imu = spec.get("no_imu") is True
        if not no_imu:
            if sh is None:
                return False, ("no Sense HAT: the fall detector reads gravity and there is none. "
                               "Start the server without --no-sensors, or acknowledge no_imu and "
                               "keep the robot physically restrained."), info
            if sh.fast() is None:
                return False, ("the IMU has not produced a sample yet -- refusing to run a "
                               "balance-relevant controller blind"), info
            if not self.mock and not getattr(getattr(sh, "mount", None), "calibrated", False):
                return False, ("the IMU mount rotation has not been calibrated, so 'up' is in CHIP "
                               "axes rather than body axes. Every gravity reading the policy sees "
                               "would be rotated. Run the mount calibration first."), info

        # ---- the thermal observer ---------------------------------------------------------------
        try:
            amb = float(spec.get("ambient_c", 25.0))
        except (TypeError, ValueError):
            return False, "ambient_c must be a number", info
        chain = [self._thermal_params(n) for n in JM.MODEL_TO_MOTOR]
        uncal = sorted({p.name for p in chain if not p.calibrated})
        if uncal and spec.get("allow_uncalibrated_thermal") is not True:
            return False, ("the thermal parameters for {} are UNCALIBRATED placeholders, so the "
                           "winding-temperature estimate that derates every torque budget is a "
                           "guess. Fit them (thermal panel), or acknowledge "
                           "allow_uncalibrated_thermal.".format(", ".join(uncal))), info
        try:
            # dt is the CONTROL period, not the loop period: the observer is stepped once per
            # control tick (`gov.observe` has exactly one caller). Give it the loop period while it
            # is only stepped every second tick and it integrates half the heating that happened
            # -- the one error in this file that would not be conservative.
            thermal = TH.MotorThermalModel(chain, dt=ctrl_dt, t_amb=amb,
                                           names=list(JM.MODEL_ACTUATORS),
                                           allow_uncalibrated=True)
        except ValueError as e:
            return False, str(e), info

        # ---- the governor's envelope ------------------------------------------------------------
        # Start from what the policy was TRAINED against (the model's own ctrlrange and force
        # ranges) and narrow it with THIS robot's hard bounds. Narrowing is the only direction that
        # is ever safe, and it is the direction the daemon's own limits point.
        lo_norm = np.empty(paths.N_MOTORS)
        hi_norm = np.empty(paths.N_MOTORS)
        for i, n in enumerate(paths.MOTOR_NAMES):
            lo_norm[i], hi_norm[i] = self._hard_bounds(*paths.split_name(n))
        e0, e1 = jm.to_model_rad(lo_norm), jm.to_model_rad(hi_norm)
        hard_lo, hard_hi = np.minimum(e0, e1), np.maximum(e0, e1)

        i_cont = np.array([p.i_continuous(amb) for p in chain])
        peak = np.asarray(b["forcerange"], float)
        tau_cont = np.minimum(peak, jm.kt_joint * jm.kt_efficiency * i_cont)
        try:
            amp_cap = spec.get("drive_amp_limit")
            amp_cap = None if amp_cap in (None, "") else float(amp_cap)
        except (TypeError, ValueError):
            return False, "drive_amp_limit must be a number", info
        if amp_cap:
            peak = np.minimum(peak, jm.kt_joint * jm.kt_efficiency * amp_cap)
        try:
            max_s = float(spec.get("max_seconds", POLICY_DEFAULT_SECONDS))
        except (TypeError, ValueError):
            return False, "max_seconds must be a number", info
        if not (max_s == max_s) or not (1.0 <= max_s <= POLICY_MAX_SECONDS):
            return False, "max_seconds must be 1-{:.0f}".format(POLICY_MAX_SECONDS), info

        limits = SAFE.Limits.from_bundle(b, hard_lo=hard_lo, hard_hi=hard_hi, tau_cont=tau_cont,
                                         deadman_s=POLICY_DEADMAN_S,
                                         telemetry_stale_s=POLICY_TELEMETRY_STALE_S,
                                         # persist_ticks is a DWELL, so it is a time, not a count:
                                         # 40 ticks at 200 Hz is the 0.2 s this was tuned to, and
                                         # at 100 Hz that is 20.
                                         persist_ticks=max(1, int(round(0.2 * hz))))
        limits.tau_peak = peak
        gov = SAFE.SafetyGovernor(limits, ctrl_dt, thermal=thermal,
                                  names=list(JM.MODEL_ACTUATORS))

        # ---- the stance has to be somewhere this robot can actually stand ----------------------
        stance = np.asarray(b["nominal_ctrl"], float)
        # ...and `stance` is the PD COMMAND for that pose, not the pose. It sits a gravity
        # deflection beyond where the joints rest, by construction: the bundle's own
        # stand_torque IS drive_kp * (nominal_ctrl - default_motor_pos), which is 5.9 deg of cam
        # and 5.0 of thigh on this robot. Nothing can ever arrive AT it -- a leg standing there
        # would be carrying no weight. So the approach ramps the command to `stance` (that offset
        # is what holds the robot up) and judges tracking against `rest` below. 2026-09-23: the
        # legs reached the stance to 2.9 deg, were scored 8.1 deg against the command, and the run
        # was failed for it.
        rest = np.asarray(b["default_motor_pos"], float)
        stance_norm = jm.to_norm_deg(stance)
        pose = {n: float(stance_norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)}
        rest_norm = jm.to_norm_deg(rest)
        rest_pose = {n: float(rest_norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)}
        # A standing start is judged on clearances (policy_ws.py): the start pose must be inside
        # with POLICY_WS_REST_MARGIN_DEG to spare, and the stance COMMAND may lead past the edge by
        # up to POLICY_WS_CMD_LEAD_DEG. Declared hung -- or no gridded workspace to measure
        # against -- keeps the strict rule: the command itself must be inside.
        ws_lim = (self.wstore.limits
                  if (self.wstore and not self.bypass["workspace"]) else None)
        ws_clear = None
        ws_info = {}
        if (spec.get("hung") is not True and ws_lim is not None
                and policy_ws.WorkspaceClearance.supports(ws_lim)):
            ws_clear = policy_ws.WorkspaceClearance(ws_lim)
            rest_c, rest_where = ws_clear.pose(rest_pose)
            stance_c, stance_where = ws_clear.pose(pose)
            ws_info = {"ws_rest_clearance_deg": round(rest_c, 2), "ws_rest_where": rest_where,
                       "ws_stance_clearance_deg": round(stance_c, 2),
                       "ws_stance_where": stance_where}
            info.update(ws_info)
            if rest_c < POLICY_WS_REST_MARGIN_DEG:
                return False, ("the policy's start pose (default_motor_pos) is {:.1f} deg from the "
                               "safe-workspace edge at the {} (needs {:.1f} inside) -- the robot "
                               "would stand at its limit. Extend the recorded workspace there if "
                               "the leg can really go further.".format(
                                   rest_c, rest_where, POLICY_WS_REST_MARGIN_DEG)), info
            if stance_c < -POLICY_WS_CMD_LEAD_DEG:
                return False, ("the stance this policy commands (nominal_ctrl) is {:.1f} deg past the "
                               "safe-workspace edge at the {}, more than the {:.0f} deg a standing "
                               "command may lead the pose by.".format(
                                   -stance_c, stance_where, POLICY_WS_CMD_LEAD_DEG)), info
        else:
            ok, why = self._validate_pose(pose, override=False)
            if not ok:
                return False, ("the stance this policy centres its gait on is not a pose this robot "
                               "may hold: {}. The approach would refuse on its first tick. Extend the "
                               "recorded workspace, or switch the workspace guard off in the top bar "
                               "and accept that self-collision is no longer checked.".format(why)), info
        for n, v in pose.items():
            lo, hi = self._hard_bounds(*paths.split_name(n))
            if not lo <= v <= hi:
                return False, ("the policy's stance puts {} at {:+.1f} deg, outside its hard limit "
                               "[{:+.0f}, {:+.0f}] -- the joint map or the calibration is wrong"
                               .format(n, v, lo, hi)), info

        # ---- the start pose: refused BEFORE anything moves, not halfway through an approach ----
        # A standing robot cannot be moved to the policy's pose under MIT (kp_crit ~305 N*m/rad),
        # so it must already be there, held by SET_POS ("Pose politique"), and the handover then
        # changes the control law without moving. `hung` is the operator saying the robot hangs in
        # the harness: the old kp-40 crawl, which is only safe with the feet unloaded (the hold
        # re-checks that from the cam torque and aborts if they are not).
        # `standing` is the opposite statement: the robot is on its feet, so the hold's cam torque
        # does not get to send it to the kp-40 approach (_policy_choose_branch).
        hung = spec.get("hung") is True
        standing = spec.get("standing") is True
        if hung and standing:
            return False, "a run is declared either standing or hung, not both", info
        trims = {n: v for n, v in self._joint_trim.items() if abs(float(v)) > 1e-9}
        if trims:
            return False, ("joint trim is non-zero on {} -- a trim says the calibration is off, and "
                           "the policy never sees it. Fix the zero / deploy_map.json and set every "
                           "trim back to 0 first.".format(", ".join(
                               "{} {:+.1f} deg".format(n, v) for n, v in sorted(trims.items())))), info
        if any(m.pos is None for m in self.by_name.values()):
            return False, "a drive is silent -- cannot check the start pose", info
        norm_now = np.array([self.calib.norm(n, self.by_name[n].pos) for n in paths.MOTOR_NAMES])
        pose_err = np.degrees(np.abs(jm.to_model_rad(norm_now) - rest))
        worst = int(np.argmax(pose_err))
        info["pose_err_deg"] = {JM.MODEL_ACTUATORS[k]: round(float(pose_err[k]), 2)
                                for k in range(len(pose_err))}
        warnings = []
        if not hung:
            if self.mode != "MANUAL" or self._hold_mit or self._mit_engaged:
                return False, ("a standing start goes from the SET_POS hold: put the robot in the "
                               "policy pose with 🤖 Pose politique (MANUAL, MIT hold off) first -- "
                               "or tick 'robot suspendu' if it hangs in the harness"), info
            if self._bal is not None:
                return False, "⚖ Balance is running: stop it and use 🤖 Pose politique", info
            if pose_err[worst] > POLICY_POSE_ERR_DEG:
                return False, ("{} is {:.1f} deg from the policy's start pose (default_motor_pos; "
                               "limit {:.1f}) -- use 🤖 Pose politique and let it arrive. If it "
                               "has arrived and still reads off, the joint map is wrong.".format(
                                   JM.MODEL_ACTUATORS[worst], float(pose_err[worst]),
                                   POLICY_POSE_ERR_DEG)), info
            if pose_err[worst] > POLICY_POSE_WARN_DEG:
                warnings.append("{} is {:.2f} deg from default_motor_pos (> {:.1f})".format(
                    JM.MODEL_ACTUATORS[worst], float(pose_err[worst]), POLICY_POSE_WARN_DEG))
        info["warnings"] = warnings
        # the handover's gains: the PD the simulation settled default_motor_pos under. v2/v3 carry
        # them; a v1 bundle does not, and can only start hung.
        drive_kp, drive_kd = b.a.get("drive_kp"), b.a.get("drive_kd")
        nu = stance.size
        if drive_kp is None or drive_kd is None or np.size(drive_kp) != nu or np.size(drive_kd) != nu:
            drive_kp = drive_kd = None
            if not hung:
                return False, ("this bundle carries no drive_kp / drive_kd, which the standing "
                               "handover commands -- it can only be started hung"), info
        else:
            drive_kp, drive_kd = np.asarray(drive_kp, float), np.asarray(drive_kd, float)

        # ---- the command channel ----------------------------------------------------------------
        # v1 takes a velocity and a yaw rate, inside the box the checkpoint was trained to. v2 has
        # neither: its whole command is the run/stop flag, and it always starts stopped, so there
        # is nothing here to validate and nothing the arming form can get wrong.
        v_cmd = yaw_cmd = 0.0
        v_want = yaw_want = 0.0
        if b.version == 1:
            try:
                v_want = float(spec.get("v_cmd", 0.0))
                yaw_want = float(spec.get("yaw_cmd", 0.0))
            except (TypeError, ValueError):
                return False, "v_cmd and yaw_cmd must be numbers", info
            if not (v_want == v_want and yaw_want == yaw_want):
                return False, "v_cmd and yaw_cmd must be numbers", info
            v_cmd = float(np.clip(v_want, -float(b.cmd_v_back_trained),
                                  float(b.cmd_v_fwd_trained)))
            yaw_lim = float(b.cmd_yaw_trained)
            yaw_cmd = float(np.clip(yaw_want, -yaw_lim, yaw_lim))

        try:
            # v3 = BalanceRL: no gait and no command; the action is the MIT frame itself
            ctrl = (PolicyControllerBalance(b) if b.version == 3
                    else PolicyControllerV2(b) if b.version == 2 else PolicyController(b))
        except ValueError as e:                             # noqa: BLE001 -- surfaced as data
            return False, str(e), info
        # Can this machine actually run it? Timed HERE, on the HTTP thread, with the real bundle
        # and the real numpy -- not estimated. ctrl.step mutates the controller, which is fine:
        # _tick_policy calls ctrl.start() when it enters RUN and start() reallocates everything.
        # A WORKER run is timed in the worker, the process that will run it, and its ceiling is
        # the worker's deadline (policy_worker_max_step_ms). The local controller then only lends
        # its metadata (command_kind, v_max, brake, ...) to the request below and is dropped.
        worker = None
        worker_info = {}
        if int(b.version) in POLICY_WORKER_VERSIONS and spec.get("worker") is not False:
            worker = policy_worker.PolicyWorkerClient(self._policy_worker_opts)
            try:
                ready = worker.start(path, timeout=POLICY_WORKER_START_S)
            except policy_worker.PolicyWorkerError as e:
                # no silent fallback to the in-process path: that is the path that cannot hold the
                # rate, and a run that quietly took it would look like a worker run that failed
                self._bb_event("policy.worker", file=fname, cause="start", why=str(e))
                return False, ("{} -- refusing the run. (POLICY_WORKER_VERSIONS = () in daemon.py "
                               "runs the control law in the daemon again.)".format(e)), info
            step_ms = float(ready["step_ms"])
            max_step_ms = policy_worker_max_step_ms(hz)
            worker_info = {"worker_pid": ready.get("pid"), "worker_affinity": ready.get("affinity"),
                           "worker_step_p90_ms": round(float(ready.get("step_p90_ms", 0.0)), 2)}
            self._bb_event("policy.worker", file=fname, cause="ready", **{
                k: ready.get(k) for k in ("pid", "affinity", "step_ms", "step_p90_ms",
                                          "openblas_threads", "version")})
        else:
            step_ms = self._policy_probe(ctrl, b)
            max_step_ms = policy_max_step_ms(hz)
        budget_ms = 1000.0 / hz
        slow = step_ms > max_step_ms
        if slow and spec.get("allow_slow_loop") is not True:
            if worker is not None:
                worker.stop(wait=True)
            return False, (
                "this machine needs {:.1f} ms per control tick for this bundle and its control "
                "period is {:.1f} ms. The control law's dt is a CONSTANT, so running it anyway "
                "plays the gait at about {:.2f}x speed and inflates every joint velocity the "
                "policy observes by about {:.1f}x -- an observation it was never trained on. "
                "Acknowledge allow_slow_loop to bring the drives up anyway and watch them move; "
                "the lasting fix is a numpy linked against OpenBLAS, since most of that time is "
                "three matrix multiplies running on the reference BLAS.".format(
                    step_ms, budget_ms, min(1.0, budget_ms / max(step_ms, 1e-6)),
                    max(1.0, step_ms / budget_ms))), info
        # preallocated, because the loop must not allocate. One row per CONTROL tick.
        rows = int((max_s + POLICY_APPROACH_MAX_S + 2.0) * hz) + 8
        stop_meta = b.meta.get("stop") or {}
        never_stopped = b.version == 2 and not float(stop_meta.get("stoplight_prob_final") or 0.0)
        req = {
            "file": fname, "bundle": b, "ctrl": (None if worker is not None else ctrl),
            "worker": worker, "worker_has_heading": bool(worker is not None and ready.get("has_heading")),
            "gov": gov, "thermal": thermal, "jm": jm,
            "stance": stance, "rest": rest, "v_cmd": v_cmd, "yaw_cmd": yaw_cmd,
            "ws_clear": ws_clear, "ws_meas_min": float("inf"), "ws_meas_where": None,
            "ws_cmd_min": float("inf"), "ws_cmd_where": None,
            "max_seconds": max_s,
            "ambient_c": amb, "no_imu": no_imu, "log": np.zeros((rows, POLICY_LOG_COLS), np.float32),
            "tm": np.zeros((rows, len(POLICY_TIMING_COLS))), "tm_n": 0,
            "jm_verified": jm_ok, "thermal_uncalibrated": bool(uncal),
            "step_ms": step_ms, "slow_loop": slow, "max_step_ms": max_step_ms,
            "version": int(b.version), "ctrl_hz": hz, "decim": decim, "ctrl_dt": ctrl_dt,
            "command_kind": (ctrl.command_kind if b.version in (2, 3) else "velocity"),
            "v_max": float(getattr(ctrl, "v_max", 0.0) or 0.0),
            "v_min": float(getattr(ctrl, "v_min", 0.0) or 0.0),
            "cmd_slew": float(getattr(ctrl, "cmd_slew_mps2", 0.0) or 0.0),
            "v_trained": [float(x) for x in getattr(ctrl, "v_trained", (0.0, 0.0))],
            "has_run_flag": (b.version == 2 and ctrl.command_kind == "run_stop"
                             and not ctrl.task_is_constant),
            # A JOYSTICK WITH A SWITCH (RLframework stop_flag, dash_joy2 onward): task[1] is the
            # operator's RUN/STOP input. controller_v2.start() comes up with it at STOP, and before
            # this field existed nothing here ever set it to RUN on a speed bundle -- so such a policy
            # sat under STOP for the whole run whatever the slider said (found 2026-09-21, before
            # the first such bundle reached the robot).
            "has_stop_switch": bool(b.version == 2 and ctrl.command_kind == "speed"
                                    and getattr(ctrl, "stop_flag", False)),
            "has_brake": b.version == 2 and ctrl.brake is not None,
            "brake_window_s": (float(ctrl.brake.window_s) if getattr(ctrl, "brake", None) else 0.0),
            "never_stopped": never_stopped,
            "hung": hung, "standing": standing, "arm_pose_err_deg": pose_err,
            "drive_kp": drive_kp, "drive_kd": drive_kd,
        }
        info_pose = {k: info[k] for k in ("pose_err_deg", "warnings")}
        info = {"file": fname, "run": b.meta.get("run"), "checkpoint": b.meta.get("checkpoint"),
                "v_cmd": v_cmd, "yaw_cmd": yaw_cmd, "max_seconds": max_s,
                "v_cmd_clamped": v_cmd != v_want, "yaw_cmd_clamped": yaw_cmd != yaw_want,
                "stance_norm_deg": {k: round(v, 2) for k, v in pose.items()},
                "tau_peak": np.round(peak, 1).tolist(),
                "tau_cont": np.round(tau_cont, 1).tolist(),
                "thermal_uncalibrated": bool(uncal), "jointmap_verified": jm_ok,
                "no_imu": no_imu, "log_rows": rows,
                "step_ms": round(step_ms, 2), "slow_loop": slow,
                "bundle_version": int(b.version), "control_hz": round(hz, 1), "decimation": decim,
                "has_run_flag": req["has_run_flag"], "never_stopped": never_stopped,
                "has_stop_switch": req["has_stop_switch"],
                "command_kind": req["command_kind"], "v_max": req["v_max"],
                "v_min": req["v_min"], "cmd_slew": req["cmd_slew"],
                "v_trained": req["v_trained"],
                "has_brake": req["has_brake"], "brake_window_s": req["brake_window_s"],
                "tick_budget_ms": round(budget_ms, 2), "max_step_ms": round(max_step_ms, 2),
                "worker": worker is not None, **worker_info,
                "hung": hung, "standing": standing, **info_pose}
        info.update(ws_info)        # the workspace clearances, for the panel and the log
        # Python's garbage collector stops every thread while it walks the heap. Runs cut by the rate
        # guard show one 70-115 ms stall outside the policy tick, in their first half second
        # (2026-11-20 to 2026-12-09): the collector is the suspect. So pay for a full collection HERE,
        # before the run is queued, set the survivors aside, and keep it off until the run ends
        # (_start_policy / _policy_end). gc_ms in the log says what it cost.
        t_gc = time.perf_counter()
        gc.unfreeze()
        gc.collect()
        gc.freeze()
        req["gc_ms"] = info["gc_ms"] = round((time.perf_counter() - t_gc) * 1e3, 1)
        self._pol_deadman = time.monotonic()          # arm the dead-man before the mode change
        with self.lock:
            old, self._pol_req = self._pol_req, req
        self._policy_drop_req(old, "replaced by a newer arm request")
        return True, "", info

    def _policy_drop_req(self, req, why):
        """A validated request that will never become a run: stop the worker it already started."""
        w = req.get("worker") if req else None
        if w is not None:
            w.stop(wait=False)
            self._bb_event("policy.worker", file=req.get("file"), cause="dropped", why=why)

    def _policy_probe(self, ctrl, b):
        """Median milliseconds per ctrl.step() on THIS machine, with THIS bundle. Measured, never
        assumed: the same numpy on the same Pi is 90x off the figure the port was estimated at,
        because whether it found OpenBLAS is not something the code can see."""
        nu = int(b.meta.get("nu", 6))
        pos = np.asarray(b["nominal_ctrl"], float)
        zero6, grav, gyro = np.zeros(nu), POLICY_UPRIGHT_GRAV.copy(), np.zeros(3)
        ctrl.start(pos, zero6, zero6, grav, gyro)
        for _ in range(5):                                   # first calls allocate; discard them
            ctrl.step(pos, zero6, zero6, grav, gyro)
        ts = []
        for _ in range(POLICY_PROBE_TICKS):
            t0 = time.perf_counter()
            ctrl.step(pos, zero6, zero6, grav, gyro)
            ts.append(time.perf_counter() - t0)
        ts.sort()
        return float(ts[len(ts) // 2]) * 1e3                 # median: one scheduler hiccup is not it

    def _policy_busy_with(self):
        """The other exclusive activities. One thread, one bus, one thing at a time."""
        if self.mode == "ESTOPPED":
            return "the e-stop is latched -- clear it first"
        if self._therm is not None and self._therm["running"]:
            return "a thermal burst is still running"
        if self._wiggle is not None and self._wiggle["running"]:
            return "an identification wiggle is still running"
        if self._meas is not None and self._meas["running"]:
            return "a system-ID excitation is still running"
        if self.mode == "PLAYBACK":
            return "a gait playback is running -- stop it first"
        return ""

    def policy_stop(self, hard=False):
        """END the run. SOFT freezes the target and bleeds the gains out over ~0.3 s, which puts
        the robot down under control; HARD zeroes them this tick.

        This is not the v2 run/stop flag -- see `policy_set_run`. This one takes the machine away
        from the policy; that one asks the policy to halt."""
        with self.lock:
            self._pol_stop = "hard" if hard else "soft"

    def policy_set_run(self, run, mode="brake"):
        """The v2 command. Returns (ok, why).

        `run=True` is GO: cancel any brake and let the policy drive its own latched spec.
        `run=False` is STOP, and there are two of those (see controller_v2's docstring):

          mode="brake"  the fitted open-loop schedule, with the run flag HELD AT 1. The default,
                        and the only one the panel offers, because the alternative is measured at
                        3/512 upright against 512/512 for not doing it.
          mode="flag"   drop the task flag -- literally tell the policy it has finished. Kept
                        because it is what the stop curriculum trains and it has to stay testable
                        on the day a checkpoint finally learns it. It is not a brake today.

        Posted from the HTTP thread and consumed by the CAN thread on its next control tick, which
        is where every command in this file crosses that boundary."""
        p = self._pol
        if p is None or p["phase"] == "done":
            return False, "no policy run is active"
        if p["version"] != 2:
            return False, ("this is a v{} bundle. Its command is a velocity, fixed at arm time -- "
                           "there is no run/stop channel to drive.".format(p["version"]))
        if p.get("command_kind") == "speed" and p.get("has_stop_switch"):
            # the switch IS the task flag on this lineage: there is no brake schedule to prefer
            with self.lock:
                self._pol_run_req = (bool(run), "flag")
            return True, ""
        if p.get("command_kind") == "speed":
            return False, ("this bundle's command is a SPEED, not a flag: its task[0] is the "
                           "commanded speed over v_max and there is no green light in it. Post "
                           "{\"speed\": <m/s>} instead -- 0 is the stop, and it is a speed the "
                           "policy was trained at.")
        if mode not in ("brake", "flag"):
            return False, "stop mode must be 'brake' or 'flag'"
        if not run and mode == "brake" and not p.get("has_brake"):
            return False, ("this bundle carries no brake schedule, so STOP has nothing to run. On "
                           "this lineage a stop is a 12-number open-loop schedule fitted per "
                           "checkpoint (walk_v2/tools/brake_search.py, then walk_v2/export.py "
                           "--brake), NOT the task flag: dropping the flag is measured at 3/512 "
                           "upright against 512/512 for leaving it alone. Fit one, or send "
                           "mode='flag' if you are deliberately testing the flag itself.")
        if mode == "flag" and not p.get("has_run_flag"):
            return False, ("this bundle was trained with objective='speed', whose task channel is "
                           "the constant [1, 1]. The policy cannot see a red light, so the flag "
                           "would change nothing on the wire.")
        with self.lock:
            self._pol_run_req = (bool(run), mode)
        return True, ""

    def policy_set_speed(self, v_mps):
        """THE JOYSTICK. Ask the policy for `v_mps` metres per second. Returns (ok, why).

        0 is not a stop command, it is a speed -- walking in place, which this lineage is trained
        at and which the run comes up in. That is the whole reason this replaced the RUN/STOP pair:
        the flag was a step change onto an input the policy only ever met at the finish line, and
        the cluster measured what that does (3/512 upright against 512/512 for leaving it alone).
        A slider is the same channel at every value in between.

        The number is clamped to the trained range and then SLEWED by the control law, so what
        arrives here is a target and not a step, however fast the slider was dragged. Posted from
        the HTTP thread and consumed by the CAN thread on its next control tick, like every other
        command that crosses that boundary in this file."""
        p = self._pol
        if p is None or p["phase"] == "done":
            return False, "no policy run is active"
        if p.get("command_kind") != "speed":
            return False, ("this bundle's command is not a speed. A v{} bundle takes a velocity "
                           "fixed at arm time, and a v2 run/stop bundle takes the RUN / STOP flag "
                           "-- see /api/policy/command.".format(p["version"]))
        try:
            v = float(v_mps)
        except (TypeError, ValueError):
            return False, "speed must be a number of metres per second"
        if not np.isfinite(v):
            return False, "speed must be finite"
        lo, hi = p["v_min"], p["v_max"]
        if not lo - 1e-9 <= v <= hi + 1e-9:
            return False, ("{:+.2f} m/s is outside the range this checkpoint was trained over "
                           "({:+.2f} to {:+.2f}). The sim clips task[0] at those rails, so asking "
                           "for more does not ask for more -- it asks for the rail while the panel "
                           "says something else.".format(v, lo, hi))
        with self.lock:
            self._pol_speed_req = float(v)
        return True, ""

    def policy_zero_heading(self):
        """Declare the direction the robot is pointing NOW to be straight ahead. Returns (ok, why).

        The v3 frame carries a heading channel built by integrating the gyro's z rate, and the
        policy is penalised for leaving zero -- so "straight" means "the bearing the estimate was
        zeroed at", nothing more. It is zeroed when the policy starts, which is the right default
        (point the robot, then start it). This exists for the two cases that default cannot cover:
        the robot was turned by hand after the start, and a long run has accumulated enough drift
        in the integral that the policy is holding a bearing the operator can see is wrong.

        Applied on the CAN thread with every other command, so the only thread that ever touches
        the control law is the one that owns the bus."""
        p = self._pol
        if p is None or p["phase"] == "done":
            return False, "no policy run is active"
        if not p.get("has_heading"):
            return False, ("this bundle's frame carries no heading channel, so there is no origin "
                           "to move. Heading arrived with the v3 joystick policies (frame width "
                           "34); a v2 bundle steers on nothing and cannot be re-aimed.")
        with self.lock:
            self._pol_zero_heading = True
        return True, ""

    def policy_keepalive(self):
        """The dead-man. The panel refreshes this while the run is visible on screen; if it stops
        arriving -- tab closed, page hidden, Wi-Fi gone -- the governor soft-stops within
        POLICY_DEADMAN_S. It is deliberately NOT refreshed by the status poll: a poll proves a
        browser is alive, not that anyone is watching.

        Lock-free on purpose, and _deadman_age below reads it the same way: a single float store
        is atomic under the GIL, and taking self.lock here would be a bug rather than caution --
        _publish() calls _policy_pub() while ALREADY holding it, threading.Lock is not reentrant,
        and the deadlock lands in the thread that owns both CAN buses."""
        self._pol_deadman = time.monotonic()

    def policy_brief(self):
        """The four fields policy_cli prints during a run, without formatting the whole snapshot:
        that cost the control loop ~6-10 ms at every keepalive."""
        p = self._pol
        if p is None:
            return None
        return {"phase": p["phase"], "running": p["phase"] != "done",
                "elapsed_s": round(p["run_seconds"], 2), "rate_hz": round(float(p["rate_hz"]), 1)}

    def get_policy(self):
        """The finished run, for the HTTP layer to persist. None while one is still active."""
        p = self._pol
        if p is None or p["phase"] != "done":
            return None
        g = p["gov"].status()
        return {
            "file": p["file"], "run": p["run_name"], "checkpoint": p["checkpoint"],
            "v_cmd": p["v_cmd"], "yaw_cmd": p["yaw_cmd"], "max_seconds": p["max_seconds"],
            "ambient_c": p["ambient_c"], "exit_reason": p["exit_reason"],
            "reached_run": p["reached_run"], "run_seconds": round(p["run_seconds"], 2),
            "governor": g, "no_imu": p["no_imu"],
            "step_ms": round(float(p["step_ms"]), 2), "slow_loop": bool(p["slow_loop"]),
            "bundle_version": p["version"], "control_hz": round(float(p["ctrl_hz"]), 1),
            "decimation": int(p["decim"]), "loop_hz": float(TICK_HZ),
            "has_run_flag": bool(p.get("has_run_flag")), "run_flag_s": round(p["run_flag_s"], 2),
            "has_stop_switch": bool(p.get("has_stop_switch")),
            "command_kind": str(p.get("command_kind") or "velocity"),
            "v_max": float(p.get("v_max", 0.0)), "v_min": float(p.get("v_min", 0.0)),
            "speed_want": round(float(p.get("speed_want", 0.0)), 3),
            "moving_s": round(float(p.get("moving_s", 0.0)), 2),
            "has_brake": bool(p.get("has_brake")), "brake_s": round(p.get("brake_s", 0.0), 2),
            "brake_window_s": float(p.get("brake_window_s", 0.0)),
            "commits": int(p["commits"]), "never_stopped": bool(p.get("never_stopped")),
            "realised_hz": round(float(p["rate_hz"]), 1), "nominal_hz": float(p["ctrl_hz"]),
            "thermal_uncalibrated": p["thermal_uncalibrated"],
            "jointmap_verified": p["jm_verified"],
            "peak_winding_c": np.round(p["thermal"].peak_w, 1).tolist(),
            "ticks": int(p["n"]), "late_ticks": int(self._slip_count - p["slip0"]),
            "timing_ms": policy_timing_stats(p["tm"], p["tm_n"]),
            "tick_budget_ms": round(1000.0 / float(p["ctrl_hz"]), 3),
            "worker": p.get("worker") is not None,
            "worker_late_total": int(p.get("worker_late", 0)),
            "worker_failed": p.get("worker_failed"),
            "columns": POLICY_LOG_COLUMNS,
            "log": p["log"][:int(p["n"])],
        }

    def _start_policy(self, req, now):
        gc.disable()                       # back on in _policy_end, or in _set_mode leaving POLICY
        p = dict(req)
        b = req["bundle"]
        p.update(phase="hold", t0=now, t_move=now + HOLD_BEFORE_MOVE_S, t_phase=now,
                 t_end=None, run_t0=None, run_seconds=0.0, reached_run=False,
                 exit_reason=None, n=0, slip0=self._slip_count, ws_block=0, ws_blocked_total=0,
                 last_ws_target=None, prev_pos=None, approach_total=0.0, approach_f=0.0,
                 settled_since=None,
                 # the hold weighs the robot (cam torque under SET_POS) to pick the branch
                 tau_sum=np.zeros(6), tau_n=0, tau_meas=None, branch=None,
                 freq=0.0, gait_phase=0.0, saturated=0,
                 rate_t0=None, rate_n=0, rate_hz=float(p["ctrl_hz"]),
                 run_name=b.meta.get("run"), checkpoint=b.meta.get("checkpoint"),
                 imu_age=0.0, tel_age=0.0,
                 # a bundle slower than the loop gets every `decim`-th tick and the frame it
                 # produced is re-sent on the ones in between (see _policy_resend)
                 sub=0, resend=None, commits=0, run_since=None, run_flag_s=0.0,
                 braking=False, brake_frac=0.0, brake_s=0.0,
                 speed_want=0.0, speed_cmd=0.0, speed_est=0.0, moving_s=0.0,
                 heading_deg=0.0,
                 has_heading=bool(getattr(p.get("ctrl"), "has_heading", False)
                                  or p.get("worker_has_heading")),
                 # the worker run's own book-keeping (policy_worker.py); inert in process
                 worker_seq=0, worker_late=0, worker_late_run=0, worker_late_max_run=0,
                 worker_failed=None, last_cmd=None, last_sent=None,
                 # a joystick with a switch comes up in RUN: its rest state is the bottom of the
                 # slider, and STOP is a learned behaviour the operator asks for deliberately
                 run_flag=bool((POLICY_V2_START_RUNNING and p["has_run_flag"])
                               or p.get("has_stop_switch")))
        # The SET_POS the hold keeps sending. Coming from a MANUAL servo hold (🤖 Pose politique),
        # it is the command that hold was already sending, so nothing at the drive changes; from
        # LIMP, or when that command is not near the joint any more, it is the measured pose.
        from_setpos = self.mode == "MANUAL" and not self._mit_engaged
        p["setpos_raw"] = {}
        for n, m in self.by_name.items():
            if m.pos is None:
                continue
            last = self._last_cmd_raw.get(n)
            p["setpos_raw"][n] = (last if from_setpos and last is not None
                                  and abs(last - m.pos) < POLICY_APPROACH_TRACK_ERR_DEG else m.pos)
        self._pol = p
        with self.lock:
            # a stop posted after the previous run had already ended is still sitting there, and
            # it would kill this one on its first tick
            self._pol_stop = None
            self._pol_run_req = None
        self._last_reject = ""
        self._enter_hold(now)
        # the observer must start at the drives' reported temperature, never at ambient: a robot
        # switched on after a run is not cold, and this is the one estimate that must never be
        # optimistic
        t_now = np.array([float(self.by_name[n].temp) for n in JM.MODEL_TO_MOTOR])
        p["thermal"].reset(t_now, t_amb=p["ambient_c"])
        self._set_mode("POLICY", "policy run armed", file=p["file"], run=p["run_name"],
                       checkpoint=p["checkpoint"], v_cmd=p["v_cmd"], yaw_cmd=p["yaw_cmd"],
                       max_seconds=p["max_seconds"], no_imu=p["no_imu"],
                       step_ms=round(p["step_ms"], 2), slow_loop=p["slow_loop"],
                       bundle_version=p["version"], control_hz=round(p["ctrl_hz"], 1),
                       decimation=p["decim"], run_flag=p["run_flag"],
                       jointmap_verified=p["jm_verified"],
                       thermal_uncalibrated=p["thermal_uncalibrated"],
                       bypass=[k for k, v in self.bypass.items() if v])

    # ---------------------------------------------------------------- POLICY: the tick
    def _policy_imu(self):
        """(gravity_body, gyro_body_rad_s, age_s) in the MuJoCo convention the controller expects.

        The Sense HAT publishes world UP in body axes; gravity is world DOWN, so grav = -up.
        Its body rate is in DEG/S (sensehat.fast(), the unit _balance_imu reads it in); the policy
        and the governor's gyro_max work in RAD/S. Until 2026-11-17 this passed deg/s through: the
        policy saw every body rate 57x too large, and the first standing run was hard-stopped on
        "body rate 16.1 rad/s over the 12.0 limit" for a torso turning at 16 deg/s -- and dropped."""
        sh = self.sense
        if sh is None:
            return POLICY_UPRIGHT_GRAV.copy(), np.zeros(3), 0.0
        f = sh.fast()
        if f is None:
            return POLICY_UPRIGHT_GRAV.copy(), np.zeros(3), 1e9
        t, up, gyr = f
        return (-np.asarray(up, float), np.radians(np.asarray(gyr, float)),
                max(0.0, time.time() - t))

    def _policy_measure(self, p):
        """Everything the controller and the governor read, in the MODEL frame.

        `amps` comes back in the NORMALIZED direction (x the calibration sign), like the positions:
        jm.torque_to_model only applies the deploy_map sign (normalized -> model), so a raw current
        on a drive whose calibration sign is -1 came out as a model torque of the wrong sign.
        2026-11-17, first standing run: hip_roll_L, cam_L and thigh_R -- exactly the three drives
        at sign -1 -- read the opposite of the simulation's standing torques, the other three agreed.
        Magnitudes (thermal, the governor) are unaffected; the policy's torque observation was not."""
        jm = p["jm"]
        norm = np.array([self.calib.norm(n, self.by_name[n].pos) for n in paths.MOTOR_NAMES])
        amps = np.array([self.calib.signs[n] * self.by_name[n].cur for n in paths.MOTOR_NAMES])
        temp = np.array([float(self.by_name[n].temp) for n in JM.MODEL_TO_MOTOR])
        err = np.array([int(self.by_name[n].err) for n in JM.MODEL_TO_MOTOR])
        return jm.to_model_rad(norm), amps, temp, err

    def _policy_send(self, p, target_model, kp_model, kd_model):
        """Model-frame command -> six force-control frames. Returns the clamped wire fields.

        Force control, not SET_POS: kp and kd are per-joint per-tick outputs of the policy's
        impedance channel, in the model's N*m/rad and N*m*s/rad. The drive's law is in CURRENT,
        Iq = kp*(p_des - p) - kd*v (measured, journal 2026-11-30 §5.10), so jm.drive_gains divides
        them by the effective torque constant before packing; the joint torque is then the MuJoCo
        position actuator the policy trained against. (Before 2026-11-30 they were sent as-is: 1.85x
        the trained impedance on the AKE90-8 joints, ~4x on the hip rolls.) v_des and tau_ff stay at
        zero because their wire spans have never been identified for these motors (see mit.py)."""
        jm = p["jm"]
        norm_deg = jm.to_norm_deg(target_model)
        kp_m, kd_m = jm.drive_gains(kp_model, kd_model)
        clamped = set()
        frames = []
        self._cmd_zero_epoch = self.calib.zero_epoch          # commanding absolute positions
        for i, n in enumerate(paths.MOTOR_NAMES):
            m = self.by_name[n]
            raw = self.calib.raw(n, float(norm_deg[i]))
            payload, cl = mit.pack(np.radians(raw), float(kp_m[i]), float(kd_m[i]))
            clamped.update(cl)
            canio.force_control(m.bus, m.cid, payload)
            frames.append((m, payload))
            self._last_cmd_raw[n] = raw
        p["resend"] = frames
        if p.get("worker") is not None:          # what a worker run holds if its first answer is late
            p["last_sent"] = (np.array(target_model, float), np.array(kp_model, float),
                              np.array(kd_model, float))
        self._force_until = self._tick_mono + POLICY_FORCE_RELEASE_S
        return clamped

    @staticmethod
    def _policy_held_cmd(p):
        """A worker run whose FIRST answer is missing has no previous command to re-use: hold the
        last frame that actually went out (the handover's, or the approach's end)."""
        import types
        tgt, kp, kd = p["last_sent"]
        return types.SimpleNamespace(target=tgt, kp=kp, kd=kd, phase=0.0, freq=0.0,
                                     saturated=False, commit=False, run_flag=0.0, speed_cmd=0.0,
                                     vel_est=None, brake_frac=0.0, heading_deg=p["heading_deg"],
                                     braking=False, step_ms=0.0)

    def _policy_resend(self, p):
        """Re-stream the last force-control frame, byte for byte.

        This is the loop tick BETWEEN two control ticks of a bundle slower than the loop. The drive
        holds its last force-control command either way, so this is not what makes the command
        continuous -- what it buys is that a policy run looks exactly like every other mode on the
        bus (six frames every loop tick), which is what the telemetry watchdogs, the flight recorder and
        anyone with a CAN analyser expect to see. The payload is the one already packed: nothing is
        recomputed here, so an off tick cannot produce a command a control tick did not."""
        frames = p.get("resend")
        if not frames:
            return
        for m, payload in frames:
            canio.force_control(m.bus, m.cid, payload)
        self._force_until = self._tick_mono + POLICY_FORCE_RELEASE_S

    def _policy_workspace(self, p, target_model):
        """(ok, why) for a MODEL-frame command, against the recorded safe workspace.

        This is the check the governor cannot make. The governor bounds each joint independently,
        and self-collision is a property of the COMBINATION -- two individually-legal angles can
        put the legs through each other. It is also the one guard here the operator can switch off
        (the `workspace` bypass in the top bar), and _validate_pose already honours that."""
        norm = p["jm"].to_norm_deg(target_model)
        pose = {n: float(norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)}
        return self._validate_pose(pose, override=False)

    def _policy_ws_clearance(self, p, model_rad):
        """(signed clearance deg, where) of a MODEL-frame pose to the workspace (policy_ws.py)."""
        norm = p["jm"].to_norm_deg(model_rad)
        return p["ws_clear"].pose({n: float(norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)})

    def _policy_ws_command(self, p, target_model):
        """(ok, why) for a STANDING run's command: inside the hard limits, and leading the safe
        workspace's edge by at most POLICY_WS_CMD_LEAD_DEG. The measured pose has its own,
        stricter check (POLICY_WS_MEAS_MARGIN_DEG) -- see policy_ws.py for why the two differ."""
        norm = p["jm"].to_norm_deg(target_model)
        for i, n in enumerate(paths.MOTOR_NAMES):
            lo, hi = self._hard_bounds(*paths.split_name(n))
            if not lo <= float(norm[i]) <= hi:
                return False, "{} {:+.1f} deg exceeds the hard limit [{:+.0f}, {:+.0f}]".format(
                    n, float(norm[i]), lo, hi)
        c, where = p["ws_clear"].pose({n: float(norm[i]) for i, n in enumerate(paths.MOTOR_NAMES)})
        if c < p["ws_cmd_min"]:
            p["ws_cmd_min"], p["ws_cmd_where"] = c, where
        if c < -POLICY_WS_CMD_LEAD_DEG:
            return False, ("the command leads the safe-workspace edge by {:.1f} deg at the {} "
                           "(limit {:.0f})".format(-c, where, POLICY_WS_CMD_LEAD_DEG))
        return True, ""

    def _policy_setpos_hold(self, p):
        """SET_POS at the raw pose latched when the run was armed -- the command the MANUAL hold was
        already sending when it came from 🤖 Pose politique, else the measured pose (from LIMP).

        Never passes through calibration.offsets, so it is correct even against a wrong zero, and
        it is the law that is carrying a standing robot at this instant: changing it here, before
        the handover, is what dropped the robot under the old kp-40 MIT hold frame."""
        for n, m in self.by_name.items():
            raw = p["setpos_raw"].get(n)
            if raw is None:
                continue
            canio.set_pos(m.bus, m.cid, raw)
            self._last_cmd_raw[n] = raw
        p["resend"] = None                 # nothing to re-stream: SET_POS goes out every tick

    def _policy_choose_branch(self, p, now, pos):
        """End of the hold: standing (-> handover) or hung (-> the kp-40 approach), from the cam
        torque the SET_POS hold has been producing, averaged over the hold.

        A run DECLARED standing takes the handover whatever the cams carry. Near Home a
        robot on its feet can have almost unloaded cams (2026-12-06: under 0.6 A, threshold ~2.7 A),
        so the torque alone can call it hung and drop it on the kp-40 approach. The pose check below
        still applies."""
        tau_meas = p["tau_sum"] / max(1, p["tau_n"])
        cam_tau = float(max(abs(tau_meas[1]), abs(tau_meas[4])))
        standing = bool(p.get("standing")) or cam_tau > POLICY_STAND_TAU_NM
        pose_err = np.degrees(np.abs(pos - p["rest"]))
        branch = "handover" if standing else "approach"
        p["tau_meas"] = tau_meas
        p["branch"] = "stand" if standing else "hung"
        refuse = ""
        if standing and p["hung"]:
            refuse = ("declared hung, but the cams carry {:.1f} N*m (> {:.0f}): the robot is on its "
                      "feet, and the kp-40 approach would drop it. Holding in SET_POS. Untick 'robot "
                      "suspendu' and start from 🤖 Pose politique.".format(cam_tau, POLICY_STAND_TAU_NM))
        elif standing and p.get("drive_kp") is None:
            refuse = "standing, and this bundle has no drive_kp for the handover -- holding in SET_POS"
        elif standing and float(np.max(pose_err)) > POLICY_POSE_ERR_DEG:
            k = int(np.argmax(pose_err))
            refuse = ("{} drifted {:.1f} deg from default_motor_pos during the hold (limit {:.1f}) "
                      "-- holding in SET_POS".format(JM.MODEL_ACTUATORS[k], float(pose_err[k]),
                                                     POLICY_POSE_ERR_DEG))
        kp = p["drive_kp"] if standing and p.get("drive_kp") is not None else np.full(6, POLICY_APPROACH_KP)
        kd = p["drive_kd"] if standing and p.get("drive_kd") is not None else np.full(6, POLICY_APPROACH_KD)
        self._bb_event("policy.handover", file=p["file"], branch=("refused" if refuse else branch),
                       standing=standing, declared_hung=bool(p["hung"]),
                       declared_standing=bool(p.get("standing")),
                       tau_meas=np.round(tau_meas, 2).tolist(), cam_tau=round(cam_tau, 2),
                       pose_err_deg=np.round(pose_err, 2).tolist(),
                       arm_pose_err_deg=np.round(p["arm_pose_err_deg"], 2).tolist(),
                       ws_guard=("measured pose + command lead"
                                 if p.get("ws_clear") is not None and standing else "command"),
                       ws_meas_clearance_deg=(round(self._policy_ws_clearance(p, pos)[0], 2)
                                              if p.get("ws_clear") is not None else None),
                       q_des=np.round(np.degrees(p["stance"]), 2).tolist(),
                       kp=np.round(kp, 1).tolist(), kd=np.round(kd, 2).tolist(),
                       why=refuse)
        if refuse:
            self._policy_end(p, now, refuse)
            return
        p["phase"] = branch
        p["t_phase"] = now
        if branch == "approach":
            p["approach_start"] = pos.copy()
            travel = float(np.max(np.abs(p["stance"] - pos)))
            p["approach_total"] = travel / np.radians(POLICY_APPROACH_DPS)
            self._bb_event("policy.approach", file=p["file"],
                           travel_deg=round(float(np.degrees(travel)), 1),
                           seconds=round(p["approach_total"], 2), dps=POLICY_APPROACH_DPS)

    def _policy_enter_run(self, p, now, pos, tau, grav, gyro):
        """Hand the joints to the policy: the controller's start() reproduces the episode reset."""
        p["phase"] = "run"
        p["t_phase"] = now
        p["run_t0"] = now
        p["reached_run"] = True
        w = p.get("worker")
        if w is not None:
            # the same start() as below, in the worker; v2's commands go the same way, by name
            p["worker_seq"] += 1
            st = w.begin(p["worker_seq"], pos, np.zeros(6), tau, grav, gyro,
                         timeout=POLICY_WORKER_BEGIN_MS / 1e3)
            if st != policy_worker.OK:
                self._policy_worker_fail(p, st, "start")
            elif p["version"] == 2:
                if p["command_kind"] == "speed":
                    self._policy_ctrl_call(p, "set_speed", p["speed_want"])
                    if p.get("has_stop_switch"):
                        self._policy_ctrl_call(p, "set_run", p["run_flag"])
                else:
                    self._policy_ctrl_call(p, "set_run", p["run_flag"])
        elif p["version"] == 3:
            # the balance stander: nothing to command, it holds the stance it starts in
            p["ctrl"].start(pos, np.zeros(6), tau, grav, gyro)
        elif p["version"] == 2:
            # v2 comes up STOPPED and holds the stance until the panel commands otherwise.
            # Any command posted during the approach is honoured here, once, rather than
            # dropped -- for the joystick that means the slider's position, and start()
            # has just put the applied speed back to 0, so it ramps up from rest either way.
            p["ctrl"].start(pos, np.zeros(6), tau, grav, gyro)
            if p["command_kind"] == "speed":
                p["ctrl"].set_speed(p["speed_want"])
                if p.get("has_stop_switch"):
                    p["ctrl"].set_run(p["run_flag"])
            else:
                p["ctrl"].set_run(p["run_flag"])
        else:
            p["ctrl"].start(pos, np.zeros(6), tau, grav, gyro,
                            v_cmd=p["v_cmd"], yaw_cmd=p["yaw_cmd"])
        self._bb_event("policy.run", file=p["file"], v_cmd=p["v_cmd"],
                       yaw_cmd=p["yaw_cmd"], max_seconds=p["max_seconds"],
                       bundle_version=p["version"], run_flag=p["run_flag"],
                       branch=p.get("branch"))

    def _policy_ctrl_call(self, p, name, *args, fail=None):
        """A command to the control law: on the controller in process, or by name in the worker.
        A worker that cannot answer is a HARD stop (an answer arriving later would sit in front of
        the next command), and `fail` stands in for the return value."""
        w = p.get("worker")
        if w is None:
            return getattr(p["ctrl"], name)(*args)
        if p.get("worker_failed"):
            return fail
        st, res = w.call(name, *args, timeout=POLICY_WORKER_CALL_MS / 1e3, seq=p["worker_seq"] + 1)
        if st != policy_worker.OK:
            self._policy_worker_fail(p, st, name)
            return fail
        return res

    def _policy_worker_fail(self, p, st, where):
        """The worker is dead, raised, or said something that cannot be trusted: HARD stop, now."""
        w = p["worker"]
        why = "policy worker {} at {}: {}".format(
            {"late": "too slow"}.get(st, st), where, w.why or "no answer")
        p["gov"].kill(why, hard=True)
        if not p.get("worker_failed"):
            p["worker_failed"] = why
            self._bb_event("policy.worker", file=p["file"], cause=st, where=where, why=w.why,
                           seq=int(p["worker_seq"]), alive=w.alive(),
                           elapsed_s=round(float(p["run_seconds"]), 3))

    def _policy_worker_release(self, p, why):
        """Stop a run's worker (idempotent, never waits on the CAN thread) and log what it did."""
        w = p.get("worker") if p else None
        if w is None or p.get("worker_released"):
            return
        p["worker_released"] = True
        w.stop(wait=False)
        rtt = p["tm"][:p["tm_n"], 7]
        q = np.percentile(rtt, (50, 90)) if rtt.size else (None, None)
        self._bb_event("policy.worker", file=p["file"], cause="stopped", why=why,
                       late_total=int(p["worker_late"]), late_max_run=int(p["worker_late_max_run"]),
                       stale_discarded=int(w.stale), failed=p.get("worker_failed"),
                       rtt_p50_ms=(None if q[0] is None else round(float(q[0]), 3)),
                       rtt_p90_ms=(None if q[1] is None else round(float(q[1]), 3)),
                       ticks=int(p["tm_n"]))

    def _policy_limp(self):
        """Zero-gain force frame AND SET_CURRENT 0, streamed. Both, because the drive holds its
        last command in whichever mode it is in and 'stop sending' is not 'stop commanding'."""
        payload = mit.limp_payload()
        for m in self.motors:
            canio.force_control(m.bus, m.cid, payload)
            canio.set_current(m.bus, m.cid, 0.0)
        self._last_cmd_raw.clear()

    def _policy_end(self, p, now, reason, allow_hold=True):
        """End the run. LIMP, except after a STANDING start (the robot is on its feet: limp drops
        it), where a soft end holds the measured pose in SET_POS and leaves the daemon in MANUAL.
        Still LIMP for a standing robot if the torso is already tilted >= POLICY_END_HOLD_TILT_DEG,
        the IMU is stale, a drive faulted or a joint ran away (`allow_hold=False`) -- braking a
        falling robot is what puts the bus into over-voltage."""
        p["phase"] = "done"
        p["t_end"] = now
        p["exit_reason"] = reason
        p["resend"] = None                 # nothing to re-stream once we are limp
        hold, tilt = False, None
        if p.get("branch") is None and p.get("standing"):
            p["branch"] = "stand"          # declared: holds even if it ends on the hold's first tick
        elif p.get("branch") is None and p.get("tau_n"):
            tm = p["tau_sum"] / p["tau_n"]
            p["branch"] = ("stand" if max(abs(tm[1]), abs(tm[4])) > POLICY_STAND_TAU_NM
                           else "hung")
        try:
            if allow_hold and p.get("branch") == "stand" and self.mode == "POLICY":
                grav, _gyro, imu_age = self._policy_imu()
                g = np.asarray(grav, float)
                gn = float(np.linalg.norm(g))
                if gn > 1e-6 and (p["no_imu"] or imu_age <= POLICY_IMU_STALE_S):
                    tilt = float(np.degrees(np.arccos(np.clip(-g[2] / gn, -1.0, 1.0))))
                    hold = (tilt < POLICY_END_HOLD_TILT_DEG
                            and all(m.pos is not None for m in self.by_name.values())
                            and not any(int(m.err) for m in self.by_name.values()))
            if hold:
                self._policy_end_hold(now, reason, tilt)
            else:
                self._policy_limp()
                self._force_until = self._tick_mono + POLICY_FORCE_RELEASE_S
        finally:
            # AFTER the drives have their SET_POS hold or their limp frame, never before: the
            # worker is the last thing a run lets go of, and letting go never waits on the CAN
            # thread (the reaper joins it)
            self._policy_worker_release(p, reason)
            gc.enable()
        g = p["gov"].status()
        self._bb_event("policy.done", file=p["file"], run=p["run_name"],
                       checkpoint=p["checkpoint"], reason=reason, reached_run=p["reached_run"],
                       branch=p.get("branch"), ended_in=("SET_POS hold" if hold else "LIMP"),
                       tilt_deg=(None if tilt is None else round(tilt, 1)),
                       run_seconds=round(p["run_seconds"], 2), ticks=int(p["n"]),
                       late_ticks=int(self._slip_count - p["slip0"]), governor=g,
                       ws_blocked_ticks=int(p["ws_blocked_total"]),
                       ws_guard=("measured pose + command lead" if p.get("ws_clear") is not None
                                 and p.get("branch") == "stand" else "command"),
                       ws_meas_clearance_min_deg=(None if p.get("ws_meas_where") is None
                                                  else round(p["ws_meas_min"], 2)),
                       ws_meas_clearance_where=p.get("ws_meas_where"),
                       ws_cmd_clearance_min_deg=(None if p.get("ws_cmd_where") is None
                                                 else round(p["ws_cmd_min"], 2)),
                       ws_cmd_clearance_where=p.get("ws_cmd_where"),
                       peak_winding_c=np.round(p["thermal"].peak_w, 1).tolist(),
                       realised_hz=round(float(p["rate_hz"]), 1),
                       timing_ms=policy_timing_stats(p["tm"], p["tm_n"]),
                       timing_ticks=int(p["tm_n"]),
                       tick_budget_ms=round(1000.0 / float(p["ctrl_hz"]), 3),
                       worker=p.get("worker") is not None,
                       worker_late_total=int(p.get("worker_late", 0)),
                       worker_late_max_run=int(p.get("worker_late_max_run", 0)),
                       worker_failed=p.get("worker_failed"), gc_ms=p.get("gc_ms"))
        self._bb_dump("policy_run", why=reason)

    def _policy_end_hold(self, now, reason, tilt):
        """The standing end: SET_POS at the MEASURED raw pose right now, then MANUAL holding it --
        the same hold-before-move MANUAL itself starts with, then a guided hold (feasibility net,
        like ⚖ Balance's stop) because the pose need not be inside the drawn workspace."""
        for n, m in self.by_name.items():
            canio.set_pos(m.bus, m.cid, m.pos)
            self._last_cmd_raw[n] = m.pos
        self._held = {n: self.calib.norm(n, m.pos) for n, m in self.by_name.items()}
        relax = self._pose_rejected_by_band()
        with self.lock:
            self._manual_targets = dict(self._held)
            self._manual_override = False
            self._bal = None
            self._stand_hold = False
            self._home_active, self._home_kind, self._home_relax = True, "policy_end", relax
            self._home_slew = 20.0
            for sn in self._sine.values():
                sn["enabled"] = False
        self._enter_hold(now)
        self._set_mode("MANUAL", "policy ended standing -- SET_POS hold at the measured pose",
                       policy_exit=reason, tilt_deg=round(tilt, 1))

    def _policy_log(self, p, t, pos, vel, tau, amps, temp, grav, gyro, v, stop_code,
                    task0=0.0):
        """One row into the preallocated buffer. `amps` arrives in MOTOR order and every other
        six-vector here is in MODEL actuator order, so it is reindexed -- a log whose columns are
        in two different orders is a log that will be read wrong once."""
        n = int(p["n"])
        if n >= p["log"].shape[0]:
            return
        row = p["log"][n]
        row[0] = t
        row[1:7] = pos
        row[7:13] = vel
        row[13:19] = tau
        row[19:25] = np.asarray(amps, float)[p["jm"].model_from_motor]
        row[25:31] = temp
        row[31:34] = grav
        row[34:37] = gyro
        row[37:43] = v.target
        row[43:49] = v.kp
        row[49:55] = v.kd
        row[55:61] = p["thermal"].t_winding
        row[61] = p["gait_phase"]
        row[62] = p["freq"]
        row[63] = stop_code
        row[64] = task0
        p["n"] = n + 1

    @staticmethod
    def _policy_time(p, measure, ctrl, gov, ws, send, log, total, rtt, wstep_ms=0.0):
        """One row of POLICY_TIMING_COLS, in ms, into the preallocated buffer (no allocation)."""
        n = p["tm_n"]
        tm = p["tm"]
        if n >= tm.shape[0]:
            return
        row = tm[n]
        row[0] = measure * 1e3
        row[1] = ctrl * 1e3
        row[2] = gov * 1e3
        row[3] = ws * 1e3
        row[4] = send * 1e3
        row[5] = log * 1e3
        row[6] = total * 1e3
        row[7] = rtt * 1e3
        row[8] = wstep_ms                    # already ms: the worker's own clock
        p["tm_n"] = n + 1

    def _policy_timing_live(self, p):
        """p50/p90 per station over the last POLICY_TIMING_LIVE_ROWS run ticks, for the panel.
        Called from _publish on the CAN thread, so it is cached and recomputed at most every
        POLICY_TIMING_LIVE_EVERY_S: a percentile over the whole run at 20 Hz is CAN-thread time."""
        t = time.monotonic()
        cache = p.get("tm_live")
        if cache is not None and t - cache[0] < POLICY_TIMING_LIVE_EVERY_S:
            return cache[1]
        n = int(p["tm_n"])
        lo = max(0, n - POLICY_TIMING_LIVE_ROWS)
        st = policy_timing_stats(p["tm"][lo:n], n - lo, with_max=False)
        p["tm_live"] = (t, st)
        return st

    def _tick_policy(self, now, _loop_dt):
        # _loop_dt is the loop period and is deliberately not used: below the decimation
        # gate, `dt` is the BUNDLE's control period, which is what every per-step constant in the
        # control law, the observer and the governor was dimensioned in.
        p = self._pol
        if p is None:
            self._set_mode("LIMP", "policy state vanished")
            return
        if p["phase"] == "done":
            self._policy_limp()
            return

        ok, why = self._motion_allowed()
        if not ok:
            self._policy_end(p, now, why, allow_hold=False)
            self._trip(why)
            return

        # ---- measured speed, at the FULL loop rate ----------------------------------------------
        # Checked before the decimation gate, not after: this is the guard that was missing on
        # 2026-09-01 when four drives faulted at once, and a bundle running at half the loop rate
        # is no reason to look for a runaway half as often. It reads telemetry the drain already
        # collected, so it costs nothing.
        if not self.bypass["speed"]:
            for n, m in self.by_name.items():
                if m.pos is not None and abs(m.spd) > POLICY_MAX_ERPM:
                    why = ("{} runaway {:.0f} ERPM (> {:.0f}) -- going limp rather than braking, "
                           "because braking a joint at this speed is what puts the bus into "
                           "over-voltage".format(n, m.spd, POLICY_MAX_ERPM))
                    self._policy_end(p, now, why, allow_hold=False)
                    self._trip(why)
                    return

        # ---- the decimation gate ----------------------------------------------------------------
        # The loop is TICK_HZ and the control law is the bundle's own rate. On an off tick the last
        # frame is re-streamed and nothing else happens: no observation is built, no action is
        # computed, no state advances. Anything that must run at the full loop rate belongs ABOVE
        # this line.
        p["sub"] += 1
        if p["sub"] < p["decim"]:
            self._policy_resend(p)
            return
        p["sub"] = 0
        dt = p["ctrl_dt"]
        t_tick = time.perf_counter()               # POLICY_TIMING_COLS: the control tick starts here

        gov = p["gov"]
        stale = self._telemetry_age()
        deadman = self._deadman_age()
        grav, gyro, imu_age = self._policy_imu()
        p["tel_age"], p["imu_age"] = stale, imu_age

        with self.lock:
            req_stop = self._pol_stop
            self._pol_stop = None
            req_run = self._pol_run_req
            self._pol_run_req = None
            req_speed = self._pol_speed_req
            self._pol_speed_req = None
            req_zero_heading = self._pol_zero_heading
            self._pol_zero_heading = False
        if req_stop:
            gov.kill("stopped by the operator", hard=(req_stop == "hard"))
        if req_run is not None and p["version"] == 2:
            # the v2 command. Applied here rather than in policy_set_run so that the only thread
            # that ever touches the controller is the one that owns the CAN bus.
            want, mode = req_run
            call = self._policy_ctrl_call
            if want:
                call(p, "cancel_brake")
                call(p, "set_run", True)
                p["run_flag"], p["braking"] = True, False
            elif mode == "brake":
                ok, why = call(p, "start_brake", fail=(False, "the policy worker failed"))
                p["braking"] = bool(ok)
                if not ok:                       # policy_set_run refused this already; belt+braces
                    self._last_reject = why
            else:
                call(p, "set_run", False)
                p["run_flag"] = False
            self._bb_event("policy.command", file=p["file"], run=bool(want), mode=mode,
                           run_flag=p["run_flag"], braking=p["braking"], phase=p["phase"],
                           elapsed_s=round(p["run_seconds"], 2))
        if req_zero_heading and p.get("has_heading"):
            # the heading channel is an INTEGRATED gyro rate, so it is only ever a bearing
            # relative to an origin, and the origin is set when the policy starts. Moving it is
            # the operator saying "the direction it is pointing now is the one I want it to hold"
            # -- after squaring the robot up by hand, or after a long run has walked the estimate.
            # Nothing else touches it: a heading that re-zeroed itself would make the robot veer
            # and there would be nothing in the log to say why.
            self._policy_ctrl_call(p, "zero_heading")
            self._bb_event("policy.zero_heading", file=p["file"], phase=p["phase"],
                           was_deg=round(float(p.get("heading_deg", 0.0)), 1),
                           elapsed_s=round(p["run_seconds"], 2))
            p["heading_deg"] = 0.0
        if req_speed is not None and p.get("command_kind") == "speed":
            # the joystick. The control law clamps and slews it; what is recorded here is what the
            # operator asked for, which is the thing a log reader will want to line up against
            # what the robot then did.
            ok, applied = self._policy_ctrl_call(p, "set_speed", req_speed, fail=(False, 0.0))
            if ok:
                p["speed_want"] = float(applied)
                self._bb_event("policy.speed", file=p["file"], speed=float(applied),
                               phase=p["phase"], elapsed_s=round(p["run_seconds"], 2))

        # ---- watchdogs that apply in EVERY phase, not just under the policy --------------------
        if stale > POLICY_TELEMETRY_STALE_S:
            gov.kill("telemetry stale by {:.0f} ms -- never command a joint we cannot see"
                     .format(stale * 1e3), hard=True)
        if deadman > POLICY_DEADMAN_S:
            gov.kill("dead-man not refreshed for {:.2f} s -- the panel stopped saying it is "
                     "watching".format(deadman), hard=False)
        if not p["no_imu"] and imu_age > POLICY_IMU_STALE_S:
            gov.kill("IMU sample is {:.0f} ms old -- gravity is the only fall detector there is"
                     .format(imu_age * 1e3), hard=True)

        pos, amps, temp, err = self._policy_measure(p)
        if p["prev_pos"] is None:
            p["prev_pos"] = pos.copy()
        # Joint velocity from the DIFFERENTIATED model position at the NOMINAL CONTROL period,
        # exactly as run_policy.py does: the drive reports ERPM and nothing in this repo has ever
        # measured the ERPM-to-joint-speed scale. Noisy but unambiguous, and inside the noise band
        # the policy trained against. The period is the bundle's, not the loop's -- `prev_pos` is
        # the position at the last CONTROL tick, so dividing by the loop period would inflate
        # every observed joint velocity by the decimation factor.
        vel = (pos - p["prev_pos"]) / dt
        p["prev_pos"] = pos.copy()
        tau = p["jm"].torque_to_model(amps)
        amps_model = np.abs(amps)[p["jm"].model_from_motor]
        t_meas = time.perf_counter()

        # ---- HOLD: stay in SET_POS where the joints already are, and weigh the robot ------------
        # No MIT frame here: the old kp-40 hold frame dropped a standing robot on its first tick
        # (kp_crit ~305 N*m/rad). The SET_POS hold is what is already carrying it, and the torque
        # it takes to do so says which start this is -- standing (cams ~14 N*m) or hung.
        if p["phase"] == "hold":
            if gov.stop != SAFE.STOP_NONE:
                self._policy_end(p, now, "; ".join(gov.reasons) or "stopped before the approach",
                                 allow_hold=gov.stop == SAFE.STOP_SOFT)
                return
            if np.any(err):
                bad = ", ".join(JM.MODEL_ACTUATORS[i] for i in np.flatnonzero(err))
                self._policy_end(p, now, "drive error flag on {} during the hold".format(bad),
                                 allow_hold=False)
                return
            gov.observe(amps_model, omega=np.abs(vel), drive_temp=temp, t_amb=p["ambient_c"])
            self._policy_setpos_hold(p)
            p["tau_sum"] = p["tau_sum"] + tau
            p["tau_n"] += 1
            if now < p["t_move"]:
                return
            self._policy_choose_branch(p, now, pos)
            return

        # ---- HANDOVER: SET_POS -> MIT without a torque step, then straight into the policy -------
        # The robot is AT default_motor_pos (checked at arm time and again at the end of the hold).
        # One frame at q_des = nominal_ctrl with the bundle's drive_kp/drive_kd reproduces the
        # simulation's settled state exactly: kp * (nominal_ctrl - default_motor_pos) is the torque
        # the training settle carried (cam ~14 N*m, hip roll ~3.5), and the controller's start()
        # reproduces the episode reset. No ramp, no arrival test, no tau_ff (mit.pack refuses one
        # until t_range is identified -- phase 2, only if this shows a jolt).
        if p["phase"] == "handover":
            if gov.stop != SAFE.STOP_NONE:
                self._policy_end(p, now, "; ".join(gov.reasons) or "stopped at the handover",
                                 allow_hold=gov.stop == SAFE.STOP_SOFT)
                return
            if np.any(err):
                bad = ", ".join(JM.MODEL_ACTUATORS[i] for i in np.flatnonzero(err))
                self._policy_end(p, now, "drive error flag on {} at the handover".format(bad),
                                 allow_hold=False)
                return
            gov.observe(amps_model, omega=np.abs(vel), drive_temp=temp, t_amb=p["ambient_c"])
            self._policy_send(p, p["stance"], p["drive_kp"], p["drive_kd"])
            p["last_ws_target"] = p["stance"].copy()
            self._policy_enter_run(p, now, pos, tau, grav, gyro)
            return

        # ---- APPROACH: crawl to the stance at a gain that can carry a leg and nothing more ------
        if p["phase"] == "approach":
            if gov.stop != SAFE.STOP_NONE:
                self._policy_end(p, now, "; ".join(gov.reasons) or "stopped during the approach")
                return
            if np.any(err):
                bad = ", ".join(JM.MODEL_ACTUATORS[i] for i in np.flatnonzero(err))
                self._policy_end(p, now, "drive error flag on {} during the approach".format(bad))
                return
            el = now - p["t_phase"]
            f = 1.0 if p["approach_total"] <= 0 else min(1.0, el / p["approach_total"])
            p["approach_f"] = f
            tgt = p["approach_start"] + (p["stance"] - p["approach_start"]) * f
            # the same ramp in POSE space: where the joints should be as the command sweeps, which
            # is what the two tests below compare against. It ends at `rest`, not at the command.
            rest_tgt = p["approach_start"] + (p["rest"] - p["approach_start"]) * f
            # The endpoints were both checked -- the stance at arm time, the measured pose is
            # where the robot already is -- but a straight line between two safe poses is not
            # itself safe, and this one sweeps both legs at once. Aborted rather than frozen: the
            # approach is a deterministic ramp, so a refusal here is permanent, not transient.
            ws_ok, ws_why = self._policy_workspace(p, tgt)
            if not ws_ok:
                p["ws_blocked_total"] += 1
                self._policy_end(p, now, "the approach path leaves the safe workspace: {} -- move "
                                         "the legs closer to the policy's stance by hand, or "
                                         "extend the recorded workspace".format(ws_why))
                return
            p["last_ws_target"] = tgt.copy()
            miss = approach_miss(pos, rest_tgt, tgt)
            if float(np.max(miss)) > np.radians(POLICY_APPROACH_TRACK_ERR_DEG):
                i = int(np.argmax(miss))
                self._policy_end(p, now, (
                    "{} is {:.1f} deg from where it should be resting -- either the joint map is "
                    "wrong, the zero is stale, or the leg is obstructed".format(
                        JM.MODEL_ACTUATORS[i], float(np.degrees(miss[i])))))
                return
            # the observer tracks through the approach as well -- the drive's case temperature
            # is what corrects it, and that correction should not wait for the policy to start
            gov.observe(amps_model, omega=np.abs(vel), drive_temp=temp, t_amb=p["ambient_c"])
            self._policy_send(p, tgt, np.full(6, POLICY_APPROACH_KP),
                              np.full(6, POLICY_APPROACH_KD))
            at_rest = (f >= 1.0
                       and float(np.max(approach_miss(pos, p["rest"], p["stance"])))
                       < np.radians(POLICY_APPROACH_ARRIVE_DEG)
                       and float(np.max(np.abs(vel))) < POLICY_APPROACH_SETTLE_RAD_S)
            p["settled_since"] = (p["settled_since"] or now) if at_rest else None
            if at_rest and now - p["settled_since"] >= POLICY_APPROACH_SETTLE_S:
                self._policy_enter_run(p, now, pos, tau, grav, gyro)
                return
            if el > p["approach_total"] + POLICY_APPROACH_SLACK_S:
                self._policy_end(p, now, "the approach did not converge within its budget")
            return

        # ---- RUN --------------------------------------------------------------------------------
        # A WORKER run sends the observation FIRST, so the control law runs in its own process
        # while this one does everything that does not need the answer -- the deadline, the rate,
        # the measured-pose guard -- and then waits for it in conn.poll(), which frees the GIL.
        w = p.get("worker")
        posted = False
        t_c0 = time.perf_counter()
        if w is not None and not p["worker_failed"]:
            p["worker_seq"] += 1
            posted = w.post(p["worker_seq"], pos, vel, tau, grav, gyro)
        t_p1 = time.perf_counter()

        t = now - p["run_t0"]
        p["run_seconds"] = t
        if t >= p["max_seconds"]:
            gov.kill("max run time {:.0f} s reached".format(p["max_seconds"]), hard=False)

        # Realised rate, measured over a rolling window. The arm-time probe says the machine
        # CAN; this says it IS -- with the IMU thread, Flask, the recorder and the GC all competing
        # for the same four cores. See the POLICY_MAX_STEP_MS block for why a slow loop is not a
        # slightly-degraded control law but a different one.
        hz_nom = p["ctrl_hz"]
        if p["rate_t0"] is None:
            p["rate_t0"], p["rate_n"] = now, 0
        p["rate_n"] += 1
        if p["rate_n"] >= max(1, int(round(POLICY_RATE_WINDOW_S * hz_nom))):
            el = max(now - p["rate_t0"], 1e-9)
            p["rate_hz"] = p["rate_n"] / el
            p["rate_t0"], p["rate_n"] = now, 0
            if p["rate_hz"] < POLICY_MIN_RATE_FRAC * hz_nom and not p["slow_loop"]:
                gov.kill("the control loop is running at {:.0f} Hz, not {:.0f} -- the control law's "
                         "dt is a constant, so the gait is playing at {:.2f}x and every observed "
                         "joint velocity is inflated {:.1f}x".format(
                             p["rate_hz"], hz_nom, p["rate_hz"] / hz_nom,
                             hz_nom / max(p["rate_hz"], 1e-6)), hard=False)

        # ---- standing: the MEASURED pose keeps its clearance to the workspace edge ------------
        # (policy_ws.py). Checked before the governor steps, so the soft stop it latches -- the
        # SET_POS hold at the measured pose, for a standing run -- goes out on this very tick. It
        # needs no command, so it runs before the control law (in process) or while the worker
        # computes it.
        stand_ws = p.get("ws_clear") is not None and p.get("branch") == "stand"
        t_m0 = time.perf_counter()
        if stand_ws:
            c, where = self._policy_ws_clearance(p, pos)
            if c < p["ws_meas_min"]:
                p["ws_meas_min"], p["ws_meas_where"] = c, where
            if c < POLICY_WS_MEAS_MARGIN_DEG:
                gov.kill("the measured pose is {:.1f} deg from the safe-workspace edge at the {} "
                         "(limit {:.1f})".format(c, where, POLICY_WS_MEAS_MARGIN_DEG), hard=False)
        t_m1 = time.perf_counter()

        wstep_ms = 0.0
        if w is None:
            t_s0 = time.perf_counter()
            cmd = p["ctrl"].step(pos, vel, tau, grav, gyro)
            t_c1 = time.perf_counter()
            ctrl_s = t_c1 - t_s0
            rtt = 0.0
        else:
            t_s0 = time.perf_counter()
            if posted:
                cmd, st = w.collect(p["worker_seq"], t_c0 + POLICY_WORKER_DEADLINE_MS / 1e3)
            elif p["worker_failed"]:
                cmd, st = None, None              # already stopped hard; the governor limps it
            else:
                cmd, st = None, policy_worker.DEAD
            t_c1 = time.perf_counter()
            ctrl_s = (t_p1 - t_c0) + (t_c1 - t_s0)
            rtt = t_c1 - t_c0
            if cmd is not None:
                p["last_cmd"] = cmd
                p["worker_late_run"] = 0
                wstep_ms = float(cmd.step_ms)
            else:
                if st == policy_worker.LATE:
                    # this tick re-uses the previous command; the late answer is thrown away on
                    # the next collect, by its sequence number
                    p["worker_late"] += 1
                    p["worker_late_run"] += 1
                    p["worker_late_max_run"] = max(p["worker_late_max_run"], p["worker_late_run"])
                    if p["worker_late_run"] >= POLICY_WORKER_MAX_LATE:
                        why = ("the policy worker missed its {:.1f} ms deadline {} ticks in a row"
                               .format(POLICY_WORKER_DEADLINE_MS, p["worker_late_run"]))
                        gov.kill(why, hard=False)
                        if p["worker_late_run"] == POLICY_WORKER_MAX_LATE:
                            self._bb_event("policy.worker", file=p["file"], cause="late",
                                           why=why, late_total=int(p["worker_late"]),
                                           seq=int(p["worker_seq"]), elapsed_s=round(t, 3))
                elif st is not None:
                    self._policy_worker_fail(p, st, "step")
                cmd = p["last_cmd"] or self._policy_held_cmd(p)

        p["gait_phase"], p["freq"] = float(cmd.phase), float(cmd.freq)
        p["saturated"] += 1 if cmd.saturated else 0
        if getattr(cmd, "commit", False):
            p["commits"] += 1
        if p["run_flag"]:
            p["run_flag_s"] += dt
        if p.get("command_kind") == "speed":
            p["speed_cmd"] = float(getattr(cmd, "speed_cmd", 0.0) or 0.0)
            # the policy's OWN estimate of how fast it is going, forward component. Nothing on
            # this robot measures ground speed, so this is the only speedometer there is -- and it
            # is the estimator the policy itself is steering by, which is what makes it worth
            # showing next to the command.
            ve = getattr(cmd, "vel_est", None)
            if ve is not None and len(ve):
                p["speed_est"] = float(ve[0])
            if abs(p["speed_cmd"]) > 1e-3:
                p["moving_s"] += dt
        if p.get("has_heading"):
            # what the POLICY thinks straight ahead is, which is the quantity it is actually
            # steering on -- not a ground-truth bearing. Worth showing precisely because the two
            # can disagree: a drifting integral is how a robot runs straight by its own arithmetic
            # and diagonally across the floor. A worker sends it with the command.
            p["heading_deg"] = float(p["ctrl"].heading_deg() if w is None else cmd.heading_deg)
        if getattr(cmd, "brake_frac", 0.0) or p["braking"]:
            p["brake_frac"] = float(getattr(cmd, "brake_frac", 0.0))
            p["braking"] = bool(getattr(p["ctrl"], "braking", False) if w is None
                                else getattr(cmd, "braking", False))
            if p["braking"]:
                p["brake_s"] += dt
        # the governor steps the winding observer itself, off `current` -- see
        # safety.SafetyGovernor.observe for why that is not the caller's job any more
        t_g0 = time.perf_counter()
        v = gov.step(cmd.target, cmd.kp, cmd.kd, pos, vel, grav, gyro,
                     telemetry_age=stale, deadman_age=deadman, drive_temp=temp, drive_err=err,
                     current=amps_model, t_amb=p["ambient_c"])
        t_g1 = time.perf_counter()

        # ---- the daemon's own workspace polygon, which the governor knows nothing about ---------
        # The governor bounds each joint independently; only the recorded workspace knows that two
        # individually-legal joint angles can put the legs through each other. It cannot be
        # clamped (it is a polygon, not an interval), so: FREEZE at the last pose that passed, and
        # kill if the policy is still asking for the same forbidden place 100 ms later. Same
        # clamp-now-kill-if-persistent rule the governor uses, for the same reason -- dropping a
        # standing robot on one transient is worse than the transient.
        if not v.limp:
            ws_ok, ws_why = (self._policy_ws_command(p, v.target) if stand_ws
                             else self._policy_workspace(p, v.target))
            if ws_ok:
                p["ws_block"] = 0
                p["last_ws_target"] = v.target.copy()
            elif p["last_ws_target"] is not None:
                p["ws_block"] += 1
                p["ws_blocked_total"] += 1
                v.target = p["last_ws_target"].copy()
                self._last_reject = ws_why
                # a DWELL, so it is a time and not a count
                if p["ws_block"] >= POLICY_WS_PERSIST_S * hz_nom - 1e-9:
                    gov.kill("the policy has been commanding outside the safe workspace for "
                             "{:.0f} ms: {}".format(p["ws_block"] * 1000.0 / hz_nom, ws_why),
                             hard=False)
            else:
                # nothing safe to fall back to: the very first commanded pose is already outside
                gov.kill("the first commanded pose is outside the safe workspace: {}".format(
                    ws_why), hard=True)
        t_w1 = time.perf_counter()

        if v.stop == SAFE.STOP_SOFT and p.get("branch") == "stand":
            # A soft stop ramps kp/kd to zero over soft_stop_s -- under a standing robot that is
            # a slow collapse. Standing, the soft end is the SET_POS hold at the measured pose
            # instead (_policy_end), taken now, before a single ramped frame goes out.
            self._policy_log(p, t, pos, vel, tau, amps, temp, grav, gyro, v, float(v.stop),
                             task0=float(getattr(cmd, "run_flag", 0.0) or 0.0))
            t_l1 = time.perf_counter()
            self._policy_time(p, t_meas - t_tick, ctrl_s, t_g1 - t_g0, t_w1 - t_g1 + t_m1 - t_m0, 0.0,
                              t_l1 - t_w1, t_l1 - t_tick, rtt, wstep_ms)
            self._policy_end(p, now, "; ".join(v.reasons) or "stopped")
            return
        if v.limp:
            self._policy_limp()
        else:
            self._policy_send(p, v.target, v.kp, v.kd)
        t_s1 = time.perf_counter()

        self._policy_log(p, t, pos, vel, tau, amps, temp, grav, gyro, v, float(v.stop),
                         task0=float(getattr(cmd, "run_flag", 0.0) or 0.0))
        t_l1 = time.perf_counter()
        self._policy_time(p, t_meas - t_tick, ctrl_s, t_g1 - t_g0, t_w1 - t_g1 + t_m1 - t_m0,
                          t_s1 - t_w1, t_l1 - t_s1, t_l1 - t_tick, rtt, wstep_ms)
        if v.stop != SAFE.STOP_NONE and v.limp:
            self._policy_end(p, now, "; ".join(v.reasons) or "stopped",
                             allow_hold=v.stop == SAFE.STOP_SOFT)

    def _policy_pub(self, now):
        """Live run state for the panel. None when no run has been armed this session."""
        p = self._pol
        if p is None:
            return None
        g = p["gov"].status()
        out = {
            "file": p["file"], "run": p["run_name"], "checkpoint": p["checkpoint"],
            "phase": p["phase"], "running": p["phase"] not in ("done",),
            "v_cmd": p["v_cmd"], "yaw_cmd": p["yaw_cmd"], "max_seconds": p["max_seconds"],
            "elapsed_s": round(p["run_seconds"], 2),
            "approach_frac": round(float(p["approach_f"]), 3),
            # standing (handover at drive_kp) or hung (kp-40 approach); None until the hold ends
            "branch": p.get("branch"), "hung": bool(p.get("hung")),
            "tau_meas": (None if p.get("tau_meas") is None
                         else np.round(p["tau_meas"], 2).tolist()),
            "gait_freq_hz": round(p["freq"], 2),
            "rate_hz": round(float(p["rate_hz"]), 1), "step_ms": round(float(p["step_ms"]), 2),
            "slow_loop": bool(p["slow_loop"]),
            # the v2 command channel. `has_run_flag` is what the panel's RUN/STOP pair keys off:
            # false means there is nothing here a button could drive.
            "bundle_version": p["version"], "control_hz": round(float(p["ctrl_hz"]), 1),
            "decimation": int(p["decim"]), "nominal_hz": float(p["ctrl_hz"]),
            "command_kind": str(p.get("command_kind") or "velocity"),
            "v_max": float(p.get("v_max", 0.0)), "v_min": float(p.get("v_min", 0.0)),
            "cmd_slew": round(float(p.get("cmd_slew", 0.0)), 3),
            "v_trained": list(p.get("v_trained") or (0.0, 0.0)),
            # the joystick: where the slider is, what the slewed command actually is this tick,
            # and the policy's own forward-speed estimate -- the only speedometer on the robot.
            "speed_want": round(float(p.get("speed_want", 0.0)), 3),
            "speed_cmd": round(float(p.get("speed_cmd", 0.0)), 3),
            "speed_est": round(float(p.get("speed_est", 0.0)), 3),
            # the v3 heading channel: present only on a bundle whose frame carries it
            "has_heading": bool(p.get("has_heading")),
            "heading_deg": round(float(p.get("heading_deg", 0.0)), 1),
            "moving_s": round(float(p.get("moving_s", 0.0)), 2),
            "has_run_flag": bool(p.get("has_run_flag")),
            "has_stop_switch": bool(p.get("has_stop_switch")),
            "run_flag": bool(p["run_flag"]), "never_stopped": bool(p.get("never_stopped")),
            "run_flag_s": round(float(p["run_flag_s"]), 2), "commits": int(p["commits"]),
            "has_brake": bool(p.get("has_brake")), "braking": bool(p.get("braking")),
            "brake_frac": round(float(p.get("brake_frac", 0.0)), 3),
            "brake_s": round(float(p.get("brake_s", 0.0)), 2),
            "brake_window_s": float(p.get("brake_window_s", 0.0)),
            "gait_phase": round(p["gait_phase"], 3),
            "stop": g["stop"], "reasons": g["reasons"], "clamps": g["clamp_counts"],
            "saturated_now": [k for k, n in g["saturated_now"].items() if n],
            "ramp": round(float(g["ramp"]), 3),
            "ticks": int(p["n"]), "late_ticks": int(self._slip_count - p["slip0"]),
            "ws_blocked_ticks": int(p["ws_blocked_total"]),
            # standing runs: how close the leg (measured) and the command came to the workspace edge
            "ws_meas_clearance_min_deg": (None if p.get("ws_meas_where") is None
                                          else round(float(p["ws_meas_min"]), 2)),
            "ws_meas_clearance_where": p.get("ws_meas_where"),
            "ws_cmd_clearance_min_deg": (None if p.get("ws_cmd_where") is None
                                         else round(float(p["ws_cmd_min"]), 2)),
            "target_clip_ticks": int(p["saturated"]),
            "winding_c": [round(float(x), 1) for x in p["thermal"].t_winding],
            "peak_winding_c": [round(float(x), 1) for x in p["thermal"].peak_w],
            "winding_names": list(JM.MODEL_ACTUATORS),
            "thermal_uncalibrated": p["thermal_uncalibrated"],
            "jointmap_verified": p["jm_verified"], "no_imu": p["no_imu"],
            "telemetry_age_ms": round(p["tel_age"] * 1e3, 1),
            "imu_age_ms": round(p["imu_age"] * 1e3, 1),
            "deadman_age_s": round(self._deadman_age(), 2),
            "exit_reason": p["exit_reason"], "reached_run": p["reached_run"],
            # where the control tick's time goes, p50/p90 ms over the last few hundred run ticks
            "timing_ms": self._policy_timing_live(p),
            "tick_budget_ms": round(1000.0 / float(p["ctrl_hz"]), 3),
            "worker": p.get("worker") is not None,
            "worker_late": int(p.get("worker_late", 0)),
            "worker_failed": p.get("worker_failed"),
        }
        return out

    def _deadman_age(self):
        return max(0.0, time.monotonic() - self._pol_deadman)   # lock-free: see policy_keepalive

    def _telemetry_age(self):
        """Seconds since the OLDEST motor last said anything.

        Not the newest frame: a bus-wide 'did anything arrive' would miss the case that actually
        matters, which is ONE drive going quiet while its five neighbours keep talking."""
        if len(self._rx_at) < paths.N_MOTORS:
            return 1e9
        return max(0.0, self._tick_mono - min(self._rx_at.values()))

    def _start_measure(self, meas, now):
        meas["t0"] = now
        meas["running"] = True
        meas["done"] = False
        meas["started"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        for k in ("buf_t", "buf_cmd", "buf_posn", "buf_posr", "buf_spd", "buf_cur"):
            meas[k] = []
        self._meas = meas
        self._last_reject = ""
        self._set_mode("MEASURE", "measurement excitation started", leg=meas["leg"],
                       profile=meas["profile"], duration=meas["duration"], base=dict(meas["base"]))

    def _tick_measure(self, now, dt):
        meas = self._meas
        if meas is None:
            self._set_mode("LIMP", "measurement state vanished")
            return
        if not meas["running"]:
            self._stream_limp()                     # completed/stopped: hold limp until saved+cleared
            return
        ok, why = self._motion_allowed()
        if not ok:
            self._trip(why)
            return
        self._cmd_zero_epoch = self.calib.zero_epoch    # commanding absolute positions
        t = now - meas["t0"]
        if t >= meas["duration"]:
            meas["running"] = False
            meas["done"] = True
            self._stream_limp()
            return

        leg = meas["leg"]
        pose = self._measure_pose(meas, t)
        for n in paths.MOTOR_NAMES:                  # never-exceed hard clamp
            side, role = paths.split_name(n)
            lo, hi = self._hard_bounds(side, role)
            pose[n] = float(np.clip(pose[n], lo, hi))
        # live workspace net (the envelope was already validated at start; this catches drift)
        if not meas["override"]:
            limits = self.wstore.limits if self.wstore else None
            tgt_by_motor = {self.by_name[n]: pose[n] for n in paths.MOTOR_NAMES}
            ok, reason = pt.check_workspace(self.side_groups, tgt_by_motor, limits)
            if not ok:
                self._trip(f"measure workspace: {reason}")
                return
        elif self.fklut is not None and self.fklut.available:
            for side in paths.SIDES:
                ok, reason = self.fklut.feasible_check(side, pose[f"{side}.cam"],
                                                       pose[f"{side}.thigh"])
                if not ok:
                    self._trip(f"measure feasibility: {reason}")
                    return
        self._last_reject = ""

        cmd_row = [np.nan] * paths.N_MOTORS
        for i, n in enumerate(paths.MOTOR_NAMES):
            side, _ = paths.split_name(n)
            m = self.by_name[n]
            if side == leg or meas["hold_other"]:       # excited leg tracks; other leg holds or limps
                raw = self.calib.raw(n, pose[n])
                canio.set_pos(m.bus, m.cid, raw)
                self._last_cmd_raw[n] = raw
                cmd_row[i] = pose[n]
                if m.pos is not None and abs(m.pos - raw) > meas["max_track_err"]:
                    self._trip(f"{n} tracking error {m.pos - raw:+.1f} deg "
                               f"(> {meas['max_track_err']:.0f}) — hitting a stop?")
                    return
            else:
                canio.set_current(m.bus, m.cid, 0.0)
        self._measure_log(t, cmd_row)

    def _measure_log(self, t, cmd_row):
        """Append one high-rate (loop-rate) row: t + per-motor commanded/measured pos, speed, current."""
        meas = self._meas
        posn = [np.nan] * paths.N_MOTORS
        posr = [np.nan] * paths.N_MOTORS
        spd = [np.nan] * paths.N_MOTORS
        cur = [np.nan] * paths.N_MOTORS
        for i, n in enumerate(paths.MOTOR_NAMES):
            m = self.by_name[n]
            if m.pos is not None:
                posr[i] = m.pos
                posn[i] = self.calib.norm(n, m.pos)
                spd[i] = m.spd
                cur[i] = m.cur
        meas["buf_t"].append(t)
        meas["buf_cmd"].append(cmd_row)
        meas["buf_posn"].append(posn)
        meas["buf_posr"].append(posr)
        meas["buf_spd"].append(spd)
        meas["buf_cur"].append(cur)

    # ----------------------------------------------------------------- RECORDING
    def _handle_record_cmd(self, cmd, leg, kind, now):
        r = self._rec
        if cmd == "start_mode":
            ok, why = ((True, "") if self.calib.complete
                       else (False, "calibration incomplete — recordings must be normalized"))
            if not ok:
                self._last_reject = why
                return
            r["kind"] = kind
            self._set_mode("RECORD_GAIT" if kind == "gait" else "RECORD_WS",
                           f"recording mode: {kind}")
            self._pb = None
        elif cmd == "take_start" and not r["active"]:
            r.update(active=True, leg=leg, buf_t=[], buf_p=[], t0=now)
        elif cmd == "take_stop" and r["active"]:
            self._end_active_record()
        elif cmd == "undo" and not r["active"]:
            store = r["takes"] if r["kind"] == "gait" else r["segments"]
            if store[leg]:
                store[leg].pop()
        elif cmd == "center":
            r["centers"][leg] = [self.calib.norm(f"{leg}.{role}",
                                                 self.by_name[f"{leg}.{role}"].pos)
                                 for role in paths.ROLES]
        elif cmd == "reset":
            r["takes"] = {"right": [], "left": []}
            r["segments"] = {"right": [], "left": []}
            r["centers"] = {"right": None, "left": None}
            r["active"] = False

    def _end_active_record(self):
        r = self._rec
        if not r["active"]:
            return
        r["active"] = False
        leg = r["leg"]
        if r["kind"] == "gait" and len(r["buf_t"]) > 20:      # record_trajectory.py:158 min length
            r["takes"][leg].append((np.array(r["buf_t"]), np.array(r["buf_p"])))
        elif r["kind"] == "workspace" and len(r["buf_p"]) > 10:
            r["segments"][leg].append(np.array(r["buf_p"], float))
        r["buf_t"], r["buf_p"] = [], []

    def _tick_recording(self, now):
        r = self._rec
        leg = r["leg"]
        if r["active"] and leg:
            names = [f"{leg}.{role}" for role in paths.ROLES]
            if all(self.by_name[n].pos is not None for n in names):
                r["buf_t"].append(now - r["t0"])
                r["buf_p"].append([self.calib.norm(n, self.by_name[n].pos) for n in names])
        # live outside-workspace warning (record_trajectory.py:180-185)
        limits = self.wstore.limits if self.wstore else None
        r["outside"] = False
        if leg and limits is not None and limits.has_leg(leg):
            vals = [self.by_name[f"{leg}.{role}"].pos for role in paths.ROLES]
            if all(v is not None for v in vals):
                normed = [self.calib.norm(f"{leg}.{r_}", v) for r_, v in zip(paths.ROLES, vals)]
                ok, _ = limits.validate(leg, *normed)
                r["outside"] = not ok

    # ----------------------------------------------------------------- publish
    def _publish(self, now):
        raw = np.full(paths.N_MOTORS, np.nan)
        spd = np.full(paths.N_MOTORS, np.nan)
        cur = np.full(paths.N_MOTORS, np.nan)
        temp = np.full(paths.N_MOTORS, np.nan)
        err = np.zeros(paths.N_MOTORS)
        # commanded target alongside the measurement: NaN wherever nothing is being commanded (limp,
        # e-stopped, or a mode that does not stream SET_POS), so the chart simply has no target line
        # there rather than a stale one held flat. _last_cmd_raw is cleared on every mode change.
        cmd_raw = np.full(paths.N_MOTORS, np.nan)
        for i, n in enumerate(paths.MOTOR_NAMES):
            m = self.by_name[n]
            if m.pos is not None:
                raw[i], spd[i], cur[i], temp[i], err[i] = m.pos, m.spd, m.cur, m.temp, m.err
            c = self._last_cmd_raw.get(n)
            if c is not None:
                cmd_raw[i] = c
        norm = self.calib.norm_array(raw)
        cmd_norm = self.calib.norm_array(cmd_raw)
        self.ring.push(now, dict(pos_raw=raw, pos_norm=norm, spd=spd, cur=cur, temp=temp, err=err,
                                 cmd_raw=cmd_raw, cmd_norm=cmd_norm))
        self._bb_status = self.bb.status() if self.bb is not None else {"alive": False,
                                                                       "error": "not configured"}

        # ---- CAPTURE, not FORMAT ------------------------------------------------------------
        # Everything below reads live daemon state, so it has to happen on this thread -- but it
        # only READS. The rounding, the nesting and the six-motor comprehension that used to sit
        # here are 1.24 ms of pure Python per call, at 20 Hz, on the thread that owes a CAN frame
        # every 5 ms. They now happen in _format_snapshot(), on whichever Flask thread asked, and
        # only when one actually does.
        #
        # The capture holds PLAIN DATA ONLY: arrays this method already built, scalars, and dicts
        # that are copied here rather than referenced. That is the whole thread-safety argument --
        # a formatter running later on another thread can never observe a half-written _pb or
        # iterate a dict the control loop is still mutating.
        r = self._rec
        with self.lock:
            cap = dict(
                mode=self.mode, mock=self.mock, estop_reason=self.estop_reason,
                slip=self._slip_count, ticks=self._tick_count, loop_error=self.loop_error,
                last_reject=self._last_reject, blackbox=self._bb_status,
                can_errors=canio.send_errors(), can_bus=canio.send_stats(),
                bypass=dict(self.bypass),
                # these three already return plain dicts of scalars, and only when their mode has
                # ever run -- so they cost nothing in the common case and are safe to hand over
                thermal=self._thermal_pub(now),
                identify=self._identify_pub(now),
                policy=self._policy_pub(now),
                raw=raw, norm=norm, spd=spd, cur=cur, temp=temp, err=err,
                alive=[self.by_name[n].pos is not None for n in paths.MOTOR_NAMES],
                guard_refused=self._guard_latched,
                guard_raw_now=self._guard_detail.get("raw_now"),
                guard_raw_at_zero=self._guard_detail.get("raw_at_last_zero"),
                guard_compare=self._guard_detail.get("compare"),
                guard_continuity=self._continuity_ok,
                guard_anchor=self._anchor_at_start.snapshot(),
                guard_anchor_usable=self._anchor_at_start.valid_for(self.calib.zero_epoch)
                if self.calib else False,
                origin_jumps=len(self._raw_jumps), holding=now < self._hold_until,
                manual_targets=dict(self._manual_targets), override=self._manual_override,
                hold=self._hold_snapshot(), hold_mit_engaged=self._mit_engaged,
                slew_dps=self._slew_dps, homing=self._home_active, homing_kind=self._home_kind,
                pelvis=self._pelvis_pub(),
                balance=dict(active=self._bal is not None, trim=dict(self._bal_trim),
                             joint_trim=dict(self._joint_trim),
                             joint_trim_limit=JOINT_TRIM_LIMIT_DEG,
                             stand_pose=self._stand_pose(),
                             gains=dict(self._bal_gains), defaults={k: balance.DEFAULTS[k]
                                                                    for k in balance.TUNABLE},
                             stand_hold=self._stand_hold,
                             out=(dict(self._bal_pub) if self._bal is not None and self._bal_pub
                                  else None)),
                # copied, not referenced: the sine dicts are mutated by sine_update()
                sine={n: dict(v) for n, v in self._sine.items()},
                pb=None if self._pb is None else {
                    k: self._pb.get(k) for k in
                    ("phase", "period", "mode", "sides", "current_limit", "max_track_err",
                     "track_err_estop", "track_err_peak", "track_err_worst", "track_err_over")},
                meas=None if self._meas is None else dict(
                    running=self._meas["running"], done=self._meas.get("done", False),
                    leg=self._meas["leg"], profile=self._meas["profile"],
                    duration=self._meas["duration"], t0=self._meas.get("t0", now),
                    n_samples=len(self._meas["buf_t"]), now=now),
                rec=dict(kind=r["kind"], active=r["active"], leg=r["leg"],
                         outside=r["outside"], n_samples=len(r["buf_p"]),
                         takes={k: len(v) for k, v in r["takes"].items()},
                         segments={k: len(v) for k, v in r["segments"].items()},
                         centers={k: (None if v is None else list(v))
                                  for k, v in r["centers"].items()}),
            )
            self._cap = cap
            self._cap_ver += 1

    @staticmethod
    def _format_snapshot(cap):
        """Capture -> the JSON-shaped dict the UI reads. PURE: no daemon state, no locks, no live
        objects, so it is safe on any thread and cheap to test."""
        raw, norm = cap["raw"], cap["norm"]
        spd, cur, temp, err = cap["spd"], cap["cur"], cap["temp"], cap["err"]
        meas, pb = cap["meas"], cap["pb"]
        return dict(
            daemon_alive=True, mode=cap["mode"], mock=cap["mock"],
            estop=dict(latched=cap["mode"] == "ESTOPPED", reason=cap["estop_reason"]),
            # ticks is here so the ACTUAL loop rate is observable without the recorder.
            # The 2026-08-10 lesson twice over: nothing measured the tick period, so a
            # loop running at a third of its rate looked exactly like a healthy one.
            loop=dict(hz=TICK_HZ, slip=cap["slip"], ticks=cap["ticks"]),
            thermal=cap["thermal"], identify=cap["identify"], policy=cap["policy"],
            bypass=cap["bypass"], loop_error=cap["loop_error"],
            can_errors=cap["can_errors"], can_bus=cap["can_bus"],
            last_reject=cap["last_reject"],
            # the recorder's own health, so a dead writer thread is visible in the UI rather
            # than being discovered after the next incident
            blackbox=cap["blackbox"],
            # the pre-move guard: why the last activation was refused, with both raw poses
            premove=dict(refused=cap["guard_refused"], raw_now=cap["guard_raw_now"],
                         raw_at_last_zero=cap["guard_raw_at_zero"],
                         compare=cap["guard_compare"], origin_jumps=cap["origin_jumps"],
                         holding=cap["holding"],
                         # continuity across the restart: whether the daemon could vouch for the
                         # restored calibration from a watched pose instead of asking for a re-zero
                         continuity_ok=cap["guard_continuity"],
                         anchor=cap["guard_anchor"], anchor_usable=cap["guard_anchor_usable"]),
            motors={n: dict(alive=cap["alive"][i],
                            pos_raw=None if np.isnan(raw[i]) else round(float(raw[i]), 2),
                            pos_norm=None if np.isnan(norm[i]) else round(float(norm[i]), 2),
                            spd=None if np.isnan(spd[i]) else round(float(spd[i]), 0),
                            cur=None if np.isnan(cur[i]) else round(float(cur[i]), 2),
                            temp=None if np.isnan(temp[i]) else int(temp[i]),
                            err=int(err[i]))
                    for i, n in enumerate(paths.MOTOR_NAMES)},
            manual=dict(targets=cap["manual_targets"], override=cap["override"],
                        slew_dps=cap["slew_dps"],
                        sine={n: {k: v for k, v in sv.items() if not k.startswith("_")}
                              for n, sv in cap["sine"].items()},
                        homing=cap["homing"], homing_kind=cap["homing_kind"],
                        balance=cap["balance"], hold=cap["hold"], pelvis=cap["pelvis"],
                        hold_mit_engaged=cap["hold_mit_engaged"]),
            playback=(None if pb is None else dict(
                running=cap["mode"] == "PLAYBACK", phase=round(pb.get("phase") or 0.0, 3),
                period=pb["period"], mode=pb["mode"], sides=pb["sides"],
                current_limit=pb["current_limit"], max_track_err=pb["max_track_err"],
                track_err_estop=pb["track_err_estop"],
                track_err_peak=round(pb.get("track_err_peak") or 0.0, 1),
                track_err_worst=pb.get("track_err_worst"),
                track_err_over=pb.get("track_err_over") or False)),
            measure=(None if meas is None else dict(
                running=meas["running"], done=meas["done"], leg=meas["leg"],
                profile=meas["profile"], duration=meas["duration"],
                elapsed=round(float(np.clip(meas["now"] - meas["t0"],
                                            0.0, meas["duration"])), 2),
                n_samples=meas["n_samples"])),
            recording=dict(kind=cap["rec"]["kind"], active=cap["rec"]["active"],
                           leg=cap["rec"]["leg"], outside_workspace=cap["rec"]["outside"],
                           n_samples=cap["rec"]["n_samples"],
                           takes={s: cap["rec"]["takes"][s] for s in ("right", "left")},
                           segments={s: cap["rec"]["segments"][s] for s in ("right", "left")},
                           centers={s: (None if cap["rec"]["centers"][s] is None
                                        else [round(v, 1) for v in cap["rec"]["centers"][s]])
                                    for s in ("right", "left")}),
        )

    def _thermal_pub(self, now):
        """Live burst state for the panel. None when no burst has been run this session."""
        t = self._therm
        if t is None:
            return None
        el = now - t["t0"]
        d = {"motor": t["motor"], "running": bool(t["running"]),
             "elapsed_s": round(el, 2),
             "duration_s": t["env"].duration_s,
             "amps": t["env"].amps,
             "since_end_s": round(now - t["t_end"], 1) if t["t_end"] else None,
             "drive_t_start_c": t["t_start"], "drive_t_peak_c": t["t_peak"],
             "abort": t["abort"], "reversals": t["ex"].n_reversals,
             "i_rms": round(t["ex"].summary()["i_rms"], 2),
             "travel_deg": t["ex"].summary()["travel_deg"],
             "peak_erpm": t["ex"].spd_peak,
             "free_rotor": t["env"].free_rotor}
        if t["env"].free_rotor:
            d.update(freq_hz=t["env"].freq_hz, sine_amp_deg=t["env"].sine_amp)
        return d

    def get_snapshot(self):
        """The UI-shaped state. Built HERE, on the calling thread, from the control loop's latest
        capture -- and memoised on the capture version, so the many _ok() envelopes inside one
        request format it once and a quiet robot formats it never."""
        with self.lock:
            cap, ver = self._cap, self._cap_ver
            if ver == self._snap_ver and self.snapshot is not None:
                return dict(self.snapshot)
        if cap is None:
            # Before the first capture, hand back the seed -- NOT a freshly-read self.mode. A
            # snapshot that reports a live mode it has no data for lets a caller believe the loop
            # has published a state it never published; the identify tests catch exactly that.
            with self.lock:
                return dict(self.snapshot)
        built = self._format_snapshot(cap)      # outside the lock: this is the expensive part
        with self.lock:
            # last writer wins, and both wrote the same thing unless a newer capture landed
            # mid-format, in which case the next call rebuilds
            self.snapshot, self._snap_ver = built, ver
        return dict(built)
