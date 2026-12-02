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
# It is the equilibrium found by hand on the robot on 2026-11-30 with the pelvis slider, MIT hold
# kp 300 / kd 1 (drive units) on all six motors: soles flat, torso level at the inclinometer, no
# harness tension (journal 2026-11-30 §5.15-5.16, summary DASH01_bilan_2026-11-30.md §2, capture
# docs/sim2real/Logs/DASH01_bassin_2026-11-30/pelvis_20260823_021359_+54mm.json). The values are
# the TARGETS that were sent, rounded to 0.01 deg: under kp 300 the robot settled ~1 deg lower on
# the cams (measured 49.77 / 49.95) and ~0.1 deg on the thighs. They sit 0.11 deg from the pelvis
# table's +78 mm entry (data/pelvis_lut.json), i.e. the pelvis ~78 mm forward of STAND_POSE_DEG.
HOME_POSE_DEG = {"left.abd": -25.0, "left.cam": 50.90, "left.thigh": 8.71,
                 "right.abd": -25.0, "right.cam": 50.68, "right.thigh": 8.45}
