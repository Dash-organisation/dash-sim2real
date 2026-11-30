"""Tests of the pelvis fore-aft table (tools/twin/pelvis_lut.py).

    uv run --no-project --with mujoco --with numpy --with pytest python -m pytest tools/twin/test_pelvis_lut.py
"""
import json
import os
import sys

import numpy as np
import pytest

mujoco = pytest.importorskip("mujoco")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pelvis_lut as P  # noqa: E402


@pytest.fixture(scope="module")
def plant():
    m = P.load(P.default_model())
    d0, legs, ref, gap = P.reference(m)
    sol, feas, why = P.sweep(m, d0, legs, ref, -80, 80, 2)
    return m, d0, legs, ref, sol, feas


@pytest.fixture(scope="module")
def table():
    return P.build(P.default_model(), -20, 20, 2, torques=True, log=lambda *_: None)


def _kin(m, q):
    d = mujoco.MjData(m)
    d.qpos[:] = q
    mujoco.mj_kinematics(m, d)
    return d


def test_full_range_feasible(plant):
    assert plant[5] == [-80, 80]


def test_loops_closed_foot_flat_and_dx_reached(plant):
    m, d0, legs, ref, sol, _ = plant
    for o, q in sol.items():
        d = _kin(m, q)
        for e in range(m.neq):
            assert np.abs(d.site_xpos[m.eq_obj1id[e]] - d.site_xpos[m.eq_obj2id[e]]).max() < 5e-5
        for s, leg in legs.items():
            assert abs(np.degrees(P.foot_pitch(d, leg) - ref[s]["pitch"])) < 0.05
            p = d.xpos[leg.foot] + d.xmat[leg.foot].reshape(3, 3) @ ref[s]["local"]
            assert abs((ref[s]["x"] - p[0]) * 1e3 - o) < 0.1
            assert not P.out_of_range(leg, d)


def test_reference_is_stand_pose_deg(plant):
    """Offset 0 = actuated joints at 0 rad = STAND_POSE_DEG through deploy_map.json."""
    m, d0, legs, ref, sol, _ = plant
    jq, _ = P.actuated(m)
    assert np.allclose(sol[0][jq], 0.0)
    # and that pose stands on flat soles with the torso level
    for s, leg in legs.items():
        assert abs(np.degrees(ref[s]["pitch"])) < 0.05


def test_left_right_symmetric(plant):
    """Mirrored legs: the model angles of the two sides are opposite (hinge axes flipped)."""
    m, d0, legs, ref, sol, _ = plant
    for o, q in sol.items():
        for n in ("cam", "thigh"):
            l, r = q[m.joint(n + "_L").qposadr[0]], q[m.joint(n + "_R").qposadr[0]]
            assert abs(np.degrees(l + r)) < 0.5, (o, n)


def test_zero_offset_zero_everywhere_and_continuous(table):
    i0 = table["offset_mm"].index(0.0)
    for k, v in list(table["dnorm_deg"].items()) + list(table["dmodel_rad"].items()):
        assert abs(v[i0]) < 1e-9, k
        assert np.abs(np.diff(v)).max() < (3.0 if k in table["dnorm_deg"] else np.radians(3.0)), k
    assert abs(table["dz_mm"][i0]) < 1e-6
    assert set(table["dnorm_deg"]) == {"left.cam", "left.thigh", "right.cam", "right.thigh"}


def test_normalized_offsets_follow_the_deploy_map(table):
    from jointmap import JointMap
    jm = JointMap.load(P.DEPLOY_MAP)
    model_name = {"left.cam": "cam_L", "left.thigh": "thigh_L", "right.cam": "cam_R", "right.thigh": "thigh_R"}
    for motor, act in model_name.items():
        sign = jm.e[motor]["sign"]
        got = np.array(table["dnorm_deg"][motor])
        want = np.degrees(table["dmodel_rad"][act]) / sign
        assert np.allclose(got, want, atol=1e-9)


def test_pelvis_forward_moves_com_forward(table):
    c = np.array(table["com_x_mm"])
    assert np.all(np.diff(c) > 0)
    assert np.allclose(np.array(table["margin_heel_mm"]) + np.array(table["margin_toe_mm"]),
                       table["margin_heel_mm"][0] + table["margin_toe_mm"][0], atol=1e-6)


def test_static_torques_match_a_damped_settle(plant):
    m, d0, legs, ref, sol, _ = plant
    tau, resid = P.static_torques(m, sol[0], legs)
    assert resid < 0.5            # base roll only: the CoM is 2 mm off the mid-plane
    settle = P.settle_torques(m, sol[0], legs)
    assert settle is not None
    for n in ("cam_L", "thigh_L", "cam_R", "thigh_R"):
        assert np.sign(tau[n]) == np.sign(settle[n])
        assert abs(settle[n] - tau[n]) < 0.15 * abs(settle[n]) + 0.5, (n, tau[n], settle[n])


def test_shipped_table_matches_the_maps(tmp_path):
    """The committed JSON was built from the current deploy_map.json and plant."""
    path = P.OUT
    if not os.path.exists(path):
        pytest.skip("no table built")
    doc = json.load(open(path))
    assert doc["deploy_map_sha256"] == P.sha256(P.DEPLOY_MAP)
    assert doc["model_sha256"] == P.sha256(os.path.join(P.ROOT, doc["model"]))
    n = len(doc["offset_mm"])
    assert n == len(doc["dz_mm"]) == len(doc["com_x_mm"])
    for v in list(doc["dnorm_deg"].values()) + list(doc["amps"].values()):
        assert len(v) == n
