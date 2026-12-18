"""The two standing poses (controller/deploy/stand_pose.py).

🏠 Home drives to daemon.HOME_POSE_DEG, the equilibrium measured on the robot on 2026-11-30 with the
pelvis slider. daemon.STAND_POSE_DEG is the model's standing pose: the v8 export pose of the rebuilt
robot with the relocated achilles (soles flat, CoM over them), written in the normalized frame
that is zeroed in the init pose (dash01_homing_v8 = same motor angles as v7).
dash-01CAD/homing/dash01_homing_v8/README.md has the derivation.

    python -m pytest controller/fixed_gait/webui/tests/test_stand_pose.py -v
"""
import daemon as daemon_mod
import paths
from test_blackbox import capture_zero, robot, wait_mode      # noqa: F401  (pytest fixtures)


def test_home_targets_the_measured_equilibrium_pose(robot):
    d, cal, _b, _dir = robot
    capture_zero(d, cal)
    ok, why = d.home()
    assert ok, why
    with d.lock:
        assert d._manual_targets == {n: daemon_mod.HOME_POSE_DEG[n] for n in paths.MOTOR_NAMES}
        assert d._home_kind == "stand"
    assert wait_mode(d, "MANUAL")


def test_home_pose_is_the_2026_12_06_equilibrium():
    """The targets sent during the 2026-12-06 equilibrium (zero reference frame, capture
    Logs/DASH01_bassin_2026-12-06/pelvis_20260823_090340_+70mm.json), rounded to 0.01 deg."""
    assert daemon_mod.HOME_POSE_DEG == {"left.abd": -25.0, "left.cam": 51.47, "left.thigh": 9.55,
                                        "right.abd": -25.0, "right.cam": 51.25,
                                        "right.thigh": 9.28}


def test_home_pose_is_inside_the_hard_clamps_and_close_to_symmetric():
    for n, v in daemon_mod.HOME_POSE_DEG.items():
        assert abs(v) < daemon_mod.HARD_CLAMP[paths.split_name(n)[1]], n
    for role in paths.ROLES:
        assert abs(daemon_mod.HOME_POSE_DEG[f"left.{role}"]
                   - daemon_mod.HOME_POSE_DEG[f"right.{role}"]) < 0.3


def test_home_pose_is_on_the_pelvis_table_near_plus_70_mm():
    """The pose was found with the pelvis slider, so it must sit on the table built around the
    model pose: within 0.2 deg of its +70 mm entry, hip rolls unchanged."""
    import pelvis
    lut, why = pelvis.PelvisLut.load()
    assert lut is not None, why
    off = lut.offsets(70.0)
    for n, v in daemon_mod.HOME_POSE_DEG.items():
        want = daemon_mod.STAND_POSE_DEG[n] + off.get(n, 0.0)
        assert abs(v - want) < 0.2, (n, v, want)


def test_the_model_pose_still_defines_the_calibration_zero():
    """Moving Home must not move the zero pose (calibration) nor deploy_map's reference."""
    import calibration
    assert calibration.ZERO_POSE_DEG == {n: daemon_mod.STAND_POSE_DEG[n] for n in paths.MOTOR_NAMES}


def test_stand_pose_is_symmetric_and_inside_the_hard_clamps():
    for side in paths.SIDES:
        for role in paths.ROLES:
            assert abs(daemon_mod.STAND_POSE_DEG[f"{side}.{role}"]) < daemon_mod.HARD_CLAMP[role]
    for role in paths.ROLES:      # normalized frame: both legs read the same in a mirrored pose,
        # up to the 0.27 deg by which the v8 export's own two legs differ
        assert abs(daemon_mod.STAND_POSE_DEG[f"left.{role}"]
                   - daemon_mod.STAND_POSE_DEG[f"right.{role}"]) < 0.3


def test_stand_pose_is_the_v8_export_pose():
    """norm = -sign * (v8 export qpos at the init pose), with the twin signs (twinmap.DEFAULT_SIGNS)
    and the export qpos printed by dash01_homing_v8/tools/derive_init.py (README section 3). Hips
    straight under the torso is 25 deg inward of the init stops."""
    import twinmap
    export_qpos_at_init = {"left.abd": 25.00, "left.cam": -55.47, "left.thigh": 17.11,
                           "right.abd": -25.00, "right.cam": 55.25, "right.thigh": -16.84}
    for n, q in export_qpos_at_init.items():
        assert daemon_mod.STAND_POSE_DEG[n] == -twinmap.DEFAULT_SIGNS[n] * q, n
