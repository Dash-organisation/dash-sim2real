"""Pelvis slider (pelvis.py + daemon.pelvis_*): the table, the ramp, the guards, the capture.

MockBus + the fake IMU of test_balance.py; the shipped table data/pelvis_lut.json.

    python -m pytest controller/fixed_gait/webui/tests/test_pelvis.py -v
"""
import json
import os
import time

import numpy as np
import pytest

import daemon as daemon_mod
import paths
import pelvis
from test_balance import FakeIMU, _homed
from test_blackbox import capture_zero, robot, wait_mode      # noqa: F401  (pytest fixtures)


# ---------------------------------------------------------------- the table alone
def test_shipped_table_loads_and_is_zero_at_zero():
    lut, why = pelvis.PelvisLut.load()
    assert lut is not None, why
    assert lut.feasible[0] < 0 < lut.feasible[1]
    assert all(v == pytest.approx(0.0, abs=1e-9) for v in lut.offsets(0.0).values())
    p = lut.predict(0.0)
    assert {"dz_mm", "com_x_mm", "margin_heel_mm", "margin_toe_mm"} <= set(p)
    assert set(p["amps"]) == set(pelvis.JOINTS)
    # both legs move the same in normalized degrees (mirrored legs, mirrored sign map)
    o = lut.offsets(20.0)
    assert o["left.cam"] == pytest.approx(o["right.cam"], abs=0.2)
    assert o["left.thigh"] == pytest.approx(o["right.thigh"], abs=0.2)


def test_a_table_built_for_another_deploy_map_is_refused(tmp_path):
    doc = json.load(open(pelvis.LUT_FILE))
    doc["deploy_map_sha256"] = "0" * 64
    p = tmp_path / "lut.json"
    p.write_text(json.dumps(doc))
    lut, why = pelvis.PelvisLut.load(str(p))
    assert lut is None and "stale" in why
    lut, why = pelvis.PelvisLut.load(str(tmp_path / "none.json"))
    assert lut is None and "pelvis_lut.py" in why


def test_snap_and_range():
    lut, _ = pelvis.PelvisLut.load()
    assert lut.snap(5.3) == 6.0 and lut.snap(-0.9) == 0.0
    assert lut.inside(lut.feasible[1]) and not lut.inside(lut.feasible[1] + 2)


# ---------------------------------------------------------------- daemon (MockBus)
def _at_model_stand(d, cal):
    """Guided move from Home's pose to the slider's 0 mm (the model standing pose), so the tests
    below exercise the slider from 0 as it was built; Home's own +70 mm start has its own tests."""
    with d.lock:
        base = d._model_stand_targets()
    ok, why = d.manual_update(targets=base, override=True)
    assert ok, why
    assert _wait(lambda: all(abs(cal.norm(n, m.pos) - base[n]) < 0.3
                             for n, m in d.by_name.items()), 15.0)


def _ready(d, cal):
    imu = FakeIMU()
    d.sense = imu
    _homed(d, cal)
    _at_model_stand(d, cal)
    return imu


def _pel(d):
    return d.pelvis_state()


def _wait(pred, timeout=5.0):
    t_end = time.time() + timeout
    while time.time() < t_end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def test_refused_outside_manual_and_away_from_the_stand(robot):
    d, cal, _b, _dir = robot
    capture_zero(d, cal)
    d.sense = FakeIMU()
    ok, why = d.pelvis_set(10)
    assert not ok and "MANUAL" in why
    _homed(d, cal)
    far = daemon_mod.STAND_POSE_DEG["left.thigh"] + 8.0
    ok, why = d.manual_update(targets={"left.thigh": far}, override=True)
    assert ok, why
    assert _wait(lambda: abs(cal.norm("left.thigh", d.by_name["left.thigh"].pos) - far) < 1.0)
    ok, why = d.pelvis_set(10)
    assert not ok and "not on the pelvis table" in why


def test_refusals_at_the_stand(robot):
    d, cal, _b, _dir = robot
    _ready(d, cal)
    lut = d._pelvis_lut
    ok, why = d.pelvis_set(lut.feasible[1] + 10)
    assert not ok and "feasible" in why
    ok, why = d.pelvis_set(float("nan"))
    assert not ok
    d.sense = None
    ok, why = d.pelvis_set(4)
    assert not ok and "IMU" in why
    d.sense = FakeIMU()
    d.sense.mount = type("M", (), {"calibrated": False})()
    ok, why = d.pelvis_set(4)
    assert not ok and "mount" in why                     # chip axes are not robot axes
    d.sense = FakeIMU()
    d._pelvis_lut, d._pelvis_lut_why = None, "pelvis table is stale: test"
    ok, why = d.pelvis_set(4)
    assert not ok and "stale" in why


def test_ramp_rounding_and_direction(robot):
    d, cal, _b, _dir = robot
    _ready(d, cal)
    with d.lock:
        base = d._model_stand_targets()
    ok, why = d.pelvis_set(9.1)                    # rounded to the 2 mm step
    assert ok, why
    st = _pel(d)
    assert st["active"] and st["req_mm"] == 10.0
    t0 = time.time()
    time.sleep(1.0)
    cur = _pel(d)["cur_mm"]
    el = time.time() - t0
    assert 0.5 * daemon_mod.PELVIS_RATE_MM_S * el < cur <= daemon_mod.PELVIS_RATE_MM_S * el + 0.5
    assert _wait(lambda: _pel(d)["cur_mm"] == 10.0, 4.0)
    off = d._pelvis_lut.offsets(10.0)
    with d.lock:
        tg = dict(d._manual_targets)
    for n in paths.MOTOR_NAMES:
        want = base[n] + off.get(n, 0.0)
        assert tg[n] == pytest.approx(want, abs=1e-6), n
    for n in ("left.abd", "right.abd"):
        assert tg[n] == pytest.approx(base[n])
    assert _wait(lambda: d.get_snapshot()["manual"]["pelvis"]["cur_mm"] == 10.0, 1.0)
    # the joints follow (the mock drives track their SET_POS targets)
    assert _wait(lambda: all(abs(cal.norm(n, m.pos) - tg[n]) < 1.0 for n, m in d.by_name.items()), 3.0)


def test_pitch_freeze_resume_and_home_back_to_zero(robot):
    d, cal, _b, _dir = robot
    imu = _ready(d, cal)
    assert d.pelvis_set(20)[0]
    assert _wait(lambda: _pel(d)["cur_mm"] >= 2.0)
    imu.pitch = 20.0
    assert _wait(lambda: _pel(d)["frozen"], 1.0)
    st = _pel(d)
    assert "pitch" in st["why"]
    stuck = st["cur_mm"]
    time.sleep(0.4)
    assert _pel(d)["cur_mm"] == stuck              # frozen: not moving ...
    assert d.get_snapshot()["mode"] == "MANUAL"    # ... and still holding, not limp
    ok, why = d.pelvis_set(30)
    assert ok and "frozen" in why
    d.pelvis_resume()                             # pitch still high: freezes again
    assert _wait(lambda: _pel(d)["frozen"], 1.0)
    ok, why = d.pelvis_home()                     # the way back is allowed with pitch still high
    assert ok, why
    assert _wait(lambda: _pel(d)["cur_mm"] == 0.0, 6.0)
    # back at 0 the guards are armed again: still pitched, it freezes there (holding, not limp)
    assert _wait(lambda: _pel(d)["frozen"], 1.0)
    assert d.get_snapshot()["mode"] == "MANUAL"
    imu.pitch = 0.0
    d.pelvis_resume()
    time.sleep(0.1)
    assert not _pel(d)["frozen"]


def test_current_and_stale_imu_freeze(robot, monkeypatch):
    d, cal, _b, _dir = robot
    imu = _ready(d, cal)
    assert d.pelvis_set(10)[0]
    monkeypatch.setattr(daemon_mod, "PELVIS_AMP_STOP", -1.0)     # every current is "too high"
    assert _wait(lambda: _pel(d)["frozen"], 1.0)
    assert "current" in _pel(d)["why"]
    monkeypatch.setattr(daemon_mod, "PELVIS_AMP_STOP", 15.0)
    d.pelvis_resume()
    time.sleep(0.1)
    assert not _pel(d)["frozen"]
    imu.age = 0.5
    assert _wait(lambda: _pel(d)["frozen"], 1.0)
    assert "IMU" in _pel(d)["why"]


def test_after_home_the_slider_picks_up_at_plus_70_mm(robot):
    """Home stands the robot at HOME_POSE_DEG, ~+70 mm on the table: the state says so while the
    slider is inactive (the UI puts the slider there), and the first request ramps from there."""
    d, cal, _b, _dir = robot
    d.sense = FakeIMU()
    _homed(d, cal)
    st = _pel(d)
    assert not st["active"] and st["start_mm"] == 70.0
    assert st["predicted"]["com_x_mm"] == d._pelvis_lut.predict(70.0)["com_x_mm"]
    ok, why = d.pelvis_set(66)
    assert ok, why
    st = _pel(d)
    assert st["active"] and st["req_mm"] == 66.0 and st["cur_mm"] > 66.0   # from 70, not from 0
    assert _wait(lambda: _pel(d)["cur_mm"] == 66.0, 3.0)
    with d.lock:
        base = d._model_stand_targets()
        tg = dict(d._manual_targets)
    off = d._pelvis_lut.offsets(66.0)
    for n in paths.MOTOR_NAMES:
        assert tg[n] == pytest.approx(base[n] + off.get(n, 0.0), abs=1e-6), n


def test_off_the_table_there_is_no_start(robot):
    d, cal, _b, _dir = robot
    d.sense = FakeIMU()
    _homed(d, cal)
    far = daemon_mod.HOME_POSE_DEG["left.abd"] + 8.0       # the table never moves a hip roll
    assert d.manual_update(targets={"left.abd": far}, override=True)[0]
    assert _wait(lambda: abs(cal.norm("left.abd", d.by_name["left.abd"].pos) - far) < 1.0)
    assert _pel(d)["start_mm"] is None


class FakeNet:
    """fklut stand-in: rejects any pose with a thigh above `thigh_max` (normalized deg)."""
    available = True

    def __init__(self, thigh_max):
        self.thigh_max = thigh_max

    def feasible_check(self, side, cam, thigh):
        if thigh > self.thigh_max:
            return False, f"{side} thigh {thigh:+.1f} outside the band"
        return True, ""


def test_the_feasibility_net_refuses_a_path_that_leaves_the_band(robot):
    d, cal, _b, _dir = robot
    _ready(d, cal)
    lut = d._pelvis_lut
    with d.lock:
        base = d._model_stand_targets()
    # negative offsets raise the thigh (dnorm > 0 for -mm): put the band edge 4 deg above the stand
    assert lut.offsets(-80)["left.thigh"] > 4.0
    d.fklut = FakeNet(base["left.thigh"] + 4.0)
    ok, why = d.pelvis_set(-80)
    assert not ok and "band" in why
    ok, why = d.pelvis_set(-10)
    assert ok, why
    assert not _pel(d)["relaxed"]


def test_a_net_that_rejects_the_stand_itself_runs_relaxed_like_home(robot):
    d, cal, _b, _dir = robot
    _ready(d, cal)
    with d.lock:
        base = d._model_stand_targets()
    d.fklut = FakeNet(base["left.thigh"] - 5.0)          # the stand is "outside the band"
    ok, why = d.pelvis_set(6)
    assert ok, why
    assert _pel(d)["relaxed"]
    assert _wait(lambda: _pel(d)["cur_mm"] == 6.0, 3.0)
    assert not _pel(d)["frozen"]
    off = d._pelvis_lut.offsets(6.0)
    # the tick did not hold the pose back: the joints reach the offset targets
    assert _wait(lambda: all(abs(cal.norm(n, d.by_name[n].pos) - (base[n] + off[n])) < 1.0
                             for n in off), 3.0)


def test_leaving_manual_or_another_action_drops_the_slider(robot):
    d, cal, _b, _dir = robot
    _ready(d, cal)
    assert d.pelvis_set(6)[0]
    with d.lock:
        held = dict(d._manual_targets)
    ok, _ = d.manual_update(targets={"left.abd": held["left.abd"]})
    assert ok
    assert not _pel(d)["active"]
    assert d.pelvis_set(0)[0] is False or _pel(d)["active"]   # re-activates only at the stand
    d.request_mode("LIMP")
    assert wait_mode(d, "LIMP")
    assert not _pel(d)["active"]


def test_capture_writes_a_file(robot, tmp_path, monkeypatch):
    d, cal, _b, _dir = robot
    monkeypatch.setattr(paths, "MEASURE_DIR", str(tmp_path))
    _ready(d, cal)
    path, summ, why = d.pelvis_capture(0.5)
    assert path is None and "not active" in why
    assert d.pelvis_set(4)[0]
    assert _wait(lambda: _pel(d)["cur_mm"] == 4.0, 3.0)
    path, summ, why = d.pelvis_capture(0.5)
    assert path, why
    assert os.path.dirname(path) == str(tmp_path) and path.endswith("_+4mm.json")
    doc = json.load(open(path))
    assert doc["offset_mm"] == pytest.approx(4.0)
    for k in ("cur_mm", "imu.pitch", "pos.left.cam", "cur.right.thigh", "temp.left.abd",
              "target.right.cam"):
        assert doc["stats"][k] is not None, k
    assert doc["hold_law"]["mit"] in (True, False)
    assert doc["predicted"]["amps"]["left.cam"] is not None
    assert summ["file"] == os.path.basename(path)
    assert doc["n_samples"] >= 20


# ---------------------------------------------------------------- the HTTP routes (server.py)
def test_api_routes(robot, tmp_path, monkeypatch):
    import server
    d, cal, _b, _dir = robot
    monkeypatch.setattr(paths, "MEASURE_DIR", str(tmp_path))
    _ready(d, cal)
    saved = {k: server.STATE[k] for k in ("daemon", "calib")}
    server.STATE.update(daemon=d, calib=cal)
    server.app.config["TESTING"] = True
    try:
        with server.app.test_client() as c:
            j = c.get("/api/manual/pelvis").get_json()
            assert j["ok"] and j["pelvis"]["available"] and not j["pelvis"]["active"]
            r = c.post("/api/manual/pelvis", json={})
            assert r.status_code == 400
            r = c.post("/api/manual/pelvis", json={"offset_mm": 999})
            assert r.status_code == 400 and "feasible" in r.get_json()["error"]
            r = c.post("/api/manual/pelvis", json={"offset_mm": 4})
            j = r.get_json()
            assert j["ok"], j
            tok = j["token"]
            assert j["pelvis"]["active"] and j["pelvis"]["req_mm"] == 4.0
            assert _wait(lambda: _pel(d)["cur_mm"] == 4.0, 3.0)
            j = c.post("/api/manual/pelvis/capture", json={"seconds": 0.3}).get_json()
            assert j["ok"], j
            assert j["file"].startswith("pelvis_") and os.path.exists(tmp_path / j["file"])
            assert c.post("/api/manual/pelvis/resume", json={"token": tok}).get_json()["ok"]
            j = c.post("/api/manual/pelvis/home", json={"token": tok}).get_json()
            assert j["ok"] and j["pelvis"]["req_mm"] == 0.0
            hot = c.get("/api/state_hot").get_json()
            assert "pelvis" in hot["manual"]
    finally:
        server.STATE.update(saved)
