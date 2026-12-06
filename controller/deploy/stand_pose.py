"""The standing poses, in normalized degrees -- shared by the daemon and make_deploy_map.py.

Two poses live here: STAND_POSE_DEG (the model's, below) and HOME_POSE_DEG (where 🏠 Home goes,
measured on the robot, at the end of the file).

Normalized degrees, zero = the HOMING POSE the drives are zeroed in
(dash-01CAD/homing/dash01_homing_v8, README.md there: hips 25 deg outward at their stops; same
motor angles as dash01_homing_v7, only the achilles linkage moved).

It is the v8 (xshape) export pose (dash-01CAD/homing/dash01_homing_v8/EXPORT_assembly-v8_closed.xml):
hips straight under the torso, both soles flat and level at z -877 mm (x -90..+189 mm), CoM
x +39 mm, y +0.2 mm, loops closed to 1e-11 m in MuJoCo with the CAD masses (motors not included).
Each value is -sign * (export qpos at the init pose), per side: the export's two legs differ by
<= 0.27 deg and that difference is kept rather than averaged away.

This pose IS the MJCF v8 xshape qpos0. So deploy_map.json's offsets follow from it directly:
with trims at 0, STAND_POSE_DEG must map to 0 rad in the model on all six joints, i.e.

    offset_deg_j = -sign_j * STAND_POSE_DEG_j

(make_deploy_map.py derives them that way). Lives here, not in the daemon, so that the desktop
tool does not have to import the whole CAN stack to read six numbers.
"""

STAND_POSE_DEG = {"left.abd": -25.0, "left.cam": 55.47, "left.thigh": 17.11,
                  "right.abd": -25.0, "right.cam": 55.25, "right.thigh": 16.84}


# Where 🏠 Home goes (SET_POS or MIT hold), and the pose the daemon then holds, trims and ⚖ Balances
# around. NOT the model pose above: STAND_POSE_DEG stays the MJCF qpos0, the calibration's zero
# pose and the deploy_map.json reference, and none of those may move.
#
# It is the equilibrium found by hand on the robot on 2026-12-06 with the pelvis slider, in the
# frame of the zero reference captured that day (protractor on the jig, restored by Set ref at every
# power-up): the robot stood still, stable in both SET_POS and MIT hold (kp 300 / kd 1, drive
# units). Capture docs/sim2real/Logs/DASH01_bassin_2026-12-06/pelvis_20260823_090340_+70mm.json
# (Pi clock, no NTP). The values are the pelvis table's +70 mm entry (data/pelvis_lut.json), the
# TARGETS that were sent, rounded to 0.01 deg; measured under MIT: cam 51.27 / 51.25, thigh
# 9.11 / 8.34 (left / right), torso pitch +1.1 deg, roll -1.5 deg.
# Previous Home (2026-11-30, the old hand-posed zero): cam 50.90 / 50.68, thigh 8.71 / 8.45, +78 mm.
HOME_POSE_DEG = {"left.abd": -25.0, "left.cam": 51.47, "left.thigh": 9.55,
                 "right.abd": -25.0, "right.cam": 51.25, "right.thigh": 9.28}
