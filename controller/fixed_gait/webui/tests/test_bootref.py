"""bootref: sector-aware zero restore from a jig reference (pure module, no daemon).

    python -m pytest controller/fixed_gait/webui/tests/test_bootref.py -v
"""
import json
import os

import pytest

import bootref
import paths

SIGNS = {"right.abd": 1, "right.cam": 1, "right.thigh": -1,
         "left.abd": -1, "left.cam": -1, "left.thigh": 1}
OFFSETS = {"right.abd": 12.5, "right.cam": -108.25, "right.thigh": 33.0,
           "left.abd": -7.0, "left.cam": 201.5, "left.thigh": -64.0}
RAW_REF = {"right.abd": 15.0, "right.cam": -53.0, "right.thigh": 10.0,
           "left.abd": -4.0, "left.cam": 150.0, "left.thigh": -20.0}
WIDE = {n: (-180.0, 180.0) for n in paths.MOTOR_NAMES}
STILL = {n: 0.02 for n in paths.MOTOR_NAMES}


def snap(stage="complete"):
    return {"stage": stage, "created": "2026-12-03T09:00:00", "zero_epoch": 12,
            "motors": {n: {"offset_deg": OFFSETS[n], "sign": SIGNS[n], "confirmed": True}
                       for n in paths.MOTOR_NAMES}}


@pytest.fixture
def ref():
    return bootref.capture(RAW_REF, snap(), note="jig v1")


def test_capture_format(ref):
    assert ref["version"] == bootref.BOOTREF_VERSION
    assert ref["note"] == "jig v1" and ref["calib_zero_epoch"] == 12
    m = ref["motors"]["right.cam"]
    assert (m["bus"], m["motor_id"], m["model"], m["sector_deg"]) == ("can0", 105, "AKE90-8", 45.0)
    assert m["norm_ref_deg"] == pytest.approx(55.25)
    assert m["offset_ref_deg"] == pytest.approx(-108.25)
    assert ref["motors"]["left.abd"]["sector_deg"] is None
    assert ref["motors"]["left.thigh"]["bus"] == "can1"


def test_capture_refuses_incomplete_calibration():
    with pytest.raises(bootref.BootRefError, match="not complete"):
        bootref.capture(RAW_REF, snap("zero_set"))


def test_capture_refuses_missing_motor():
    raw = dict(RAW_REF, **{"left.cam": None})
    with pytest.raises(bootref.BootRefError, match="left.cam"):
        bootref.capture(raw, snap())


def test_capture_refuses_moving_robot():
    with pytest.raises(bootref.BootRefError, match="still"):
        bootref.capture(RAW_REF, snap(), std_by_name=dict(STILL, **{"right.thigh": 0.5}))


@pytest.mark.parametrize("k", range(-4, 5))
@pytest.mark.parametrize("jig", [-5.0, 0.0, 5.0])
def test_sector_jumps_restore_the_exact_offset(ref, k, jig):
    raw_now = {}
    for n in paths.MOTOR_NAMES:
        S = bootref.SECTOR_DEG[paths.split_name(n)[1]]
        raw_now[n] = RAW_REF[n] + (k * S + jig if S else 0.0)
    p = bootref.plan_restore(ref, raw_now, STILL, WIDE)
    assert p["ok"], p["reasons"]
    for n in paths.MOTOR_NAMES:
        row = p["motors"][n]
        S = bootref.SECTOR_DEG[paths.split_name(n)[1]]
        if S:
            assert row["k"] == k
            assert row["r"] == pytest.approx(jig, abs=1e-9)
            assert row["offset_now"] == pytest.approx(OFFSETS[n] + k * S, abs=1e-9)
            truth = SIGNS[n] * (RAW_REF[n] - OFFSETS[n]) + SIGNS[n] * jig
        else:
            assert row["k"] == 0 and row["offset_now"] == pytest.approx(OFFSETS[n])
            truth = SIGNS[n] * (RAW_REF[n] - OFFSETS[n])
        # the restored offset reads the pose on the jig right now
        assert SIGNS[n] * (raw_now[n] - row["offset_now"]) == pytest.approx(truth, abs=1e-9)
        assert row["norm_now"] == pytest.approx(truth, abs=1e-9)


def test_residual_beyond_the_jig_tolerance_is_refused(ref):
    raw = dict(RAW_REF, **{"left.thigh": RAW_REF["left.thigh"] + 90.0 + 18.0})
    p = bootref.plan_restore(ref, raw, STILL, WIDE)
    assert not p["ok"]
    assert not p["motors"]["left.thigh"]["ok"]
    assert any("left.thigh" in r and "exceeds" in r for r in p["reasons"])
    assert p["motors"]["right.cam"]["ok"]


@pytest.mark.parametrize("d", [4.5, -4.5, 45.0])
def test_abd_is_not_sector_corrected(ref, d):
    raw = dict(RAW_REF, **{"right.abd": RAW_REF["right.abd"] + d})
    p = bootref.plan_restore(ref, raw, STILL, WIDE)
    assert not p["ok"]
    row = p["motors"]["right.abd"]
    assert row["k"] == 0 and not row["ok"]


def test_missing_motor_is_refused(ref):
    raw = dict(RAW_REF, **{"right.cam": None})
    p = bootref.plan_restore(ref, raw, STILL, WIDE)
    assert not p["ok"] and "right.cam: no answer" in " ".join(p["reasons"])


def test_reference_with_a_different_motor_id_is_refused(ref):
    ref["motors"]["left.cam"]["motor_id"] = 106
    p = bootref.plan_restore(ref, RAW_REF, STILL, WIDE)
    assert not p["ok"] and "left.cam" in p["reasons"][0]


def test_reference_missing_a_motor_or_wrong_version_is_refused(ref):
    del ref["motors"]["left.abd"]
    assert not bootref.plan_restore(ref, RAW_REF, STILL, WIDE)["ok"]
    assert not bootref.plan_restore({"version": 99, "motors": {}}, RAW_REF, STILL, WIDE)["ok"]
    assert not bootref.plan_restore(None, RAW_REF, STILL, WIDE)["ok"]


def test_moving_robot_is_refused(ref):
    p = bootref.plan_restore(ref, RAW_REF, dict(STILL, **{"left.cam": 0.3}), WIDE)
    assert not p["ok"] and "moving" in " ".join(p["reasons"])


def test_restored_pose_out_of_bounds_is_refused(ref):
    norm = SIGNS["right.cam"] * (RAW_REF["right.cam"] - OFFSETS["right.cam"])
    bounds = dict(WIDE, **{"right.cam": (norm + 10.0, norm + 20.0)})
    p = bootref.plan_restore(ref, RAW_REF, STILL, bounds)
    assert not p["ok"] and "outside its range" in " ".join(p["reasons"])


def test_drive_error_is_refused(ref):
    p = bootref.plan_restore(ref, RAW_REF, STILL, WIDE, err_by_name={"left.thigh": 3})
    assert not p["ok"] and "error code 3" in " ".join(p["reasons"])


def test_save_load_round_trip_and_archive(tmp_path, ref):
    path = str(tmp_path / "boot_reference.json")
    arch = str(tmp_path / "boot_reference")
    assert bootref.load(path) is None
    assert bootref.save(ref, path, arch) is None
    assert bootref.load(path) == json.loads(json.dumps(ref))
    ref2 = dict(ref, note="second", created="2026-12-04T08:00:00")
    archived = bootref.save(ref2, path, arch)
    assert archived and os.path.exists(archived)
    assert "2026-12-03" in os.path.basename(archived) or ref["created"][:10] in archived
    with open(archived) as f:
        assert json.load(f)["note"] == "jig v1"
    assert bootref.load(path)["note"] == "second"
    # a second archive of a reference with the same date does not overwrite the first
    archived2 = bootref.save(dict(ref2, note="third"), path, arch)
    assert archived2 != archived and len(os.listdir(arch)) == 2
    assert not os.path.exists(path + ".tmp")


def test_load_unreadable_raises(tmp_path):
    p = tmp_path / "boot_reference.json"
    p.write_text("{not json")
    with pytest.raises(bootref.BootRefError):
        bootref.load(str(p))
