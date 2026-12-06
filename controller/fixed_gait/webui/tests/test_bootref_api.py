"""The Set ref HTTP layer: /api/bootref, /capture, /preview, /restore (MockBus, Flask test client).

    python -m pytest controller/fixed_gait/webui/tests/test_bootref_api.py -v
"""
import os

import pytest

import bootref
import paths
import server
from test_blackbox import capture_zero, robot, wait_mode    # noqa: F401  (pytest fixtures)
from test_thermal_api import client                          # noqa: F401  (the wired test client)


@pytest.fixture
def ref_files(tmp_path, monkeypatch):
    f = str(tmp_path / "boot_reference.json")
    monkeypatch.setattr(paths, "BOOT_REF_FILE", f)
    monkeypatch.setattr(paths, "BOOT_REF_ARCHIVE_DIR", str(tmp_path / "boot_reference"))
    monkeypatch.setattr(server, "BOOTREF_READ_S", 0.3)        # the real reading is 1 s
    return f


def _shift(d, name, delta):
    m = d.by_name[name]
    m.bus.shift_origin(m.cid, delta)


def test_get_without_reference(client, ref_files):
    c, _d = client
    j = c.get("/api/bootref").get_json()
    assert j["ok"] and j["reference"] is None
    assert j["require_direction_check"] is bootref.BOOTREF_REQUIRE_DIRECTION_CHECK


def test_capture_refused_without_complete_calibration(client, ref_files):
    c, _d = client
    server.STATE["calib"].reset()
    r = c.post("/api/bootref/capture", json={"note": "x"})
    assert r.status_code == 400 and "not complete" in r.get_json()["error"]
    assert not os.path.exists(ref_files)


def test_capture_shift_preview_restore(client, ref_files):
    c, d = client
    r = c.post("/api/bootref/capture", json={"note": "jig v1"})
    assert r.status_code == 200, r.get_json()
    assert os.path.exists(ref_files)
    assert c.get("/api/bootref").get_json()["reference"]["note"] == "jig v1"

    cal = server.STATE["calib"]
    wiz = {n: (cal.offsets[n], cal.signs[n]) for n in paths.MOTOR_NAMES}
    _shift(d, "left.cam", 135.0)                              # +3 sectors
    _shift(d, "right.thigh", -45.0)                           # -1 sector
    import time
    time.sleep(0.15)

    epoch = cal.zero_epoch
    r = c.post("/api/bootref/preview")
    assert r.status_code == 200, r.get_json()
    plan = r.get_json()["plan"]
    assert plan["ok"], plan["reasons"]
    assert plan["motors"]["left.cam"]["k"] == 3 and plan["motors"]["right.thigh"]["k"] == -1
    assert cal.zero_epoch == epoch and cal.offsets["left.cam"] == wiz["left.cam"][0], \
        "preview must write nothing"

    r = c.post("/api/bootref/restore")
    assert r.status_code == 200, r.get_json()
    assert cal.source == "bootref" and cal.stage == ("zero_set" if bootref.BOOTREF_REQUIRE_DIRECTION_CHECK
                                                     else "complete")
    assert cal.offsets["left.cam"] == pytest.approx(wiz["left.cam"][0] + 135.0, abs=0.5)
    assert cal.offsets["right.thigh"] == pytest.approx(wiz["right.thigh"][0] - 45.0, abs=0.5)
    assert cal.offsets["right.abd"] == pytest.approx(wiz["right.abd"][0], abs=0.5)


def test_restore_refused_when_a_motor_moved(client, ref_files):
    c, d = client
    assert c.post("/api/bootref/capture", json={}).status_code == 200
    cal = server.STATE["calib"]
    before = dict(cal.offsets)
    _shift(d, "left.thigh", 18.0)                             # not a sector: the leg is off the jig
    import time
    time.sleep(0.15)
    r = c.post("/api/bootref/restore")
    assert r.status_code == 409
    j = r.get_json()
    assert "left.thigh" in j["error"] and not j["plan"]["ok"]
    assert cal.offsets == before and cal.source == "wizard"


def test_restore_without_reference_is_refused(client, ref_files):
    c, _d = client
    r = c.post("/api/bootref/restore")
    assert r.status_code == 409 and "no zero reference" in r.get_json()["error"]


def test_bootref_refused_when_not_limp(client, ref_files):
    c, d = client
    d.request_mode("MANUAL")
    assert wait_mode(d, "MANUAL")
    try:
        for url in ("/api/bootref/capture", "/api/bootref/preview", "/api/bootref/restore"):
            r = c.post(url, json={})
            assert r.status_code == 400 and "LIMP" in r.get_json()["error"], url
    finally:
        d.request_mode("LIMP")
