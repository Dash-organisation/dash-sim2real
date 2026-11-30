"""MIT gains go to the drive in ITS units (journal 2026-11-30 §5.3, §5.10).

The drive commands Iq = kp*(p* - p) + kd*(v* - v): kp in A/rad, kd in A*s/rad, at the output
shaft. The policy's impedance is in N*m/rad and N*m*s/rad. Every sender must divide by the
effective torque constant kt_joint * kt_efficiency, or the robot gets 1.85x (AKE90-8) and ~4x
(AK60-39) the impedance it was trained with."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import jointmap                                        # noqa: E402
from jointmap import JointMap, MODEL_TO_MOTOR, MOTOR_NAMES   # noqa: E402

MAP = os.path.join(os.path.dirname(HERE), "deploy_map.json")


def _jm():
    return JointMap.load(MAP)


def test_unit_gains_become_one_over_the_effective_torque_constant():
    jm = _jm()
    kp, kd = jm.drive_gains(np.ones(6), np.ones(6))
    k_motor = (jm.kt_joint * jm.kt_efficiency)[jm.motor_from_model]
    assert np.allclose(kp, 1.0 / k_motor)
    assert np.allclose(kd, 1.0 / k_motor)
    for i, n in enumerate(MOTOR_NAMES):            # AKE90-8 ~ 1/1.85, AK60-39 ~ 1/3.96
        expect = 1.0 / (4.655 * 0.85) if n.endswith("abd") else 1.0 / (2.176 * 0.85)
        assert kp[i] == pytest.approx(expect, rel=1e-6), n


def test_gains_are_reordered_to_motor_order():
    jm = _jm()
    kp_model = np.arange(1.0, 7.0)                 # distinct per actuator
    kp, _ = jm.drive_gains(kp_model, np.zeros(6))
    k = jm.kt_joint * jm.kt_efficiency
    for i, n in enumerate(MOTOR_NAMES):
        j = MODEL_TO_MOTOR.index(n)
        assert kp[i] == pytest.approx(kp_model[j] / k[j]), n


def test_the_drive_then_produces_the_trained_torque():
    """Close the loop with the measured law: Iq = kp_drive * err, tau = Iq * kt * eff = kp_model * err."""
    jm = _jm()
    kp_model = np.array([120.0, 200.0, 200.0, 120.0, 200.0, 200.0])
    kp, _ = jm.drive_gains(kp_model, np.zeros(6))
    err = 0.01
    tau_motor = kp * err * (jm.kt_joint * jm.kt_efficiency)[jm.motor_from_model]
    assert np.allclose(tau_motor, kp_model[jm.motor_from_model] * err)


def test_the_policys_max_kd_now_fits_under_the_quiet_limit_scaled():
    """kd 5 N*m*s/rad (the policy's max) is 2.7 A*s/rad on the legs, no longer 5."""
    jm = _jm()
    _, kd = jm.drive_gains(np.zeros(6), np.full(6, 5.0))
    legs = [i for i, n in enumerate(MOTOR_NAMES) if not n.endswith("abd")]
    assert np.allclose(kd[legs], 5.0 / (2.176 * 0.85))


def test_rollback_switch_sends_the_model_numbers(monkeypatch):
    jm = _jm()
    monkeypatch.setattr(jointmap, "DRIVE_GAIN_UNITS", "si")
    kp, kd = jm.drive_gains(np.arange(1.0, 7.0), np.arange(1.0, 7.0))
    assert np.allclose(kp, np.arange(1.0, 7.0)[jm.motor_from_model])
    monkeypatch.setattr(jointmap, "DRIVE_GAIN_UNITS", "bogus")
    with pytest.raises(ValueError):
        jm.drive_gains(np.ones(6), np.ones(6))
