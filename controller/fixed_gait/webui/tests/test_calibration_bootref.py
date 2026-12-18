"""Calibration.restore_from_reference ("Set ref") on a MockBus daemon.

The power cycle is simulated with MockBus.shift_origin(k * 45): the shaft does not move, the drive
reports another 45 deg sector (journal 2026-12-02, section 8). The jig deviation is simulated by
capturing the reference while the encoders read `delta` away from where the shaft is now, which is
the same arithmetic as the jig holding the leg `delta` away from the reference pose.

    python -m pytest controller/fixed_gait/webui/tests/test_calibration_bootref.py -v
"""
import time

import pytest

import bootref
import paths
from test_blackbox import capture_zero, robot     # noqa: F401  (pytest fixtures)

K = {"right.cam": -1, "right.thigh": 3, "left.cam": 4, "left.thigh": -4,
     "right.abd": 0, "left.abd": 0}
DELTA = {"right.cam": 4.0, "right.thigh": -3.5, "left.cam": -5.0, "left.thigh": 2.0,
         "right.abd": 1.0, "left.abd": -1.5}
STILL = {n: 0.01 for n in paths.MOTOR_NAMES}


def _bounds(d):
    return {n: d._hard_bounds(*paths.split_name(n)) for n in paths.MOTOR_NAMES}


def _power_cycle_and_plan(d, cal):
    """Wizard -> reference -> simulated sector loss -> plan. Returns (plan, truth_fn)."""
    capture_zero(d, cal)
    wiz_off, wiz_sgn = dict(cal.offsets), dict(cal.signs)
    raw0 = d.latest_raw_positions()
    ref = bootref.capture({n: raw0[n] - DELTA[n] for n in paths.MOTOR_NAMES},
                          cal.snapshot(precise=True), note="test jig")
    shift = {}
    for n in paths.MOTOR_NAMES:
        S = bootref.SECTOR_DEG[paths.split_name(n)[1]] or 0.0
        shift[n] = K[n] * S
        if shift[n]:
            m = d.by_name[n]
            m.bus.shift_origin(m.cid, shift[n])
    time.sleep(0.15)                                  # let the status frames carry the new origin
    raw_now = d.latest_raw_positions()
    plan = bootref.plan_restore(ref, raw_now, STILL, _bounds(d))

    def truth(n, raw):                                # the wizard's reading of the same shaft
        return wiz_sgn[n] * (raw - shift[n] - wiz_off[n])
    return plan, raw_now, truth


def test_restore_reads_the_real_pose_and_the_guard_passes(robot):
    d, cal, _b, _dir = robot
    plan, raw_now, truth = _power_cycle_and_plan(d, cal)
    assert plan["ok"], plan["reasons"]
    for n in paths.MOTOR_NAMES:
        assert plan["motors"][n]["k"] == K[n], n
    epoch = cal.zero_epoch
    ok, why = cal.restore_from_reference(plan, require_direction_check=True)
    assert ok, why
    assert cal.source == "bootref" and cal.zero_epoch == epoch + 1
    assert cal.stage == "zero_set", "with the direction check, the directions are re-confirmed"
    assert not any(cal.confirmed.values())
    for n in paths.MOTOR_NAMES:
        assert cal.norm(n, raw_now[n]) == pytest.approx(truth(n, raw_now[n]), abs=1e-6), n
        assert cal.zero_raw[n] == raw_now[n]
    snap = cal.snapshot()
    assert snap["source"] == "bootref" and snap["zero_pose"] == "standing"

    for n in paths.MOTOR_NAMES:                       # the operator confirms each direction
        ok, why = cal.confirm(n)
        assert ok, why
    assert cal.complete
    time.sleep(0.1)                                   # a tick sees the new epoch, clears jump history
    ok, why, _detail = d._premove_guard()
    assert ok, why


def test_restore_without_direction_check_is_complete(robot):
    d, cal, _b, _dir = robot
    plan, _raw, _t = _power_cycle_and_plan(d, cal)
    ok, why = cal.restore_from_reference(plan, require_direction_check=False)
    assert ok, why
    assert cal.complete and all(cal.confirmed.values())


def test_a_refused_plan_restores_nothing(robot):
    d, cal, _b, _dir = robot
    plan, _raw, _t = _power_cycle_and_plan(d, cal)
    plan = dict(plan, ok=False)
    before = dict(cal.offsets)
    ok, why = cal.restore_from_reference(plan)
    assert not ok and cal.offsets == before and cal.source == "wizard"


def test_sign_change_cancels_a_bootref_calibration(robot):
    d, cal, _b, _dir = robot
    plan, _raw, _t = _power_cycle_and_plan(d, cal)
    assert cal.restore_from_reference(plan)[0]
    ok, _ = cal.set_sign("left.cam", cal.signs["left.cam"])       # same sign: fine
    assert ok and cal.source == "bootref"
    ok, why = cal.set_sign("left.cam", -cal.signs["left.cam"])
    assert not ok and "wizard" in why
    assert cal.stage == "none" and cal.source is None


def test_zero_one_refuses_on_a_bootref_calibration(robot):
    d, cal, _b, _dir = robot
    plan, raw_now, _t = _power_cycle_and_plan(d, cal)
    assert cal.restore_from_reference(plan)[0]
    ok, why = cal.set_zero_one("left.thigh", raw_now["left.thigh"])
    assert not ok and "Set ref" in why and "KNEELING" not in why


def test_set_zero_marks_the_source_wizard(robot):
    d, cal, _b, _dir = robot
    capture_zero(d, cal)
    assert cal.source == "wizard" and cal.snapshot()["source"] == "wizard"
