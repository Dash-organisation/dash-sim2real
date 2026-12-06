"""Boot reference ("Set ref"): restore the session calibration at power-up from a jig reference.

Measured on 2026-12-02 (docs/sim2real/DASH01_journal_2026-12-02.md, section 8): the AKE90-8 drives
(cam, thigh) have ONE encoder, single-turn absolute, on the rotor side of the 8:1 gearbox. One rotor
turn is 45 deg at the output. At power-up the drive knows the output angle exactly WITHIN its 45 deg
sector but may pick the wrong sector: after a 48 V power cycle the raw angle is the old one plus an
exact multiple of 45 deg (to 0.2 deg). The AK60-39 (abd) never jumped in the tests; it is not
corrected here, only checked.

So a jig that holds every motor within +-5 deg (at the motor) of a reference pose is enough to find
the right sector again:

    reference (once)  : raw_ref, norm_ref = calib.norm(raw_ref), sign s,
                        offset_ref = raw_ref - s * norm_ref
    at power-up       : d = raw_now - raw_ref
                        k = round(d / S)                  # sectors lost, S = 45 deg
                        r = d - k * S                     # real deviation, due to the jig
    check             : |r| <= BOOTREF_JIG_TOL_DEG        (abd: k = 0, |d| <= BOOTREF_ABD_TOL_DEG)
    result            : offset_now = offset_ref + k * S
                        norm_now   = norm_ref + s * r     (the pose on the jig right now)

Pure module: no daemon, no Flask, no CAN. The web UI (server.py) reads the motors, calls
plan_restore() and hands an accepted plan to Calibration.restore_from_reference().

The reference is only as good as the wizard it was captured from: a reference wrong by 2 deg shifts
every pose by 2 deg forever, without alarm. Capture it from a careful wizard done ON the jig.
A new motor, board, firmware or encoder identification invalidates it.
"""
import json
import math
import os
import shutil
import time

import paths

BOOTREF_VERSION = 1

MOTOR_MODEL = {"abd": "AK60-39", "cam": "AKE90-8", "thigh": "AKE90-8"}
# output degrees per rotor turn: the sector a drive can lose at power-up. None = not corrected.
SECTOR_DEG = {"cam": 45.0, "thigh": 45.0, "abd": None}

# |r| above this: the robot is not on the jig. Must stay well under half a sector (22.5 deg): a robot
# off the jig by 45 - T .. 45 + T deg would be accepted one sector off. 15 deg: Tim, 2026-12-06.
BOOTREF_JIG_TOL_DEG = 15.0
# abd: no sector correction, |d| above this is refused. If an AK60-39 ever lost a sector it would be
# 360/39 = 9.23 deg; tolerance + jig error (5 deg) must stay under that: 4 deg is the maximum.
BOOTREF_ABD_TOL_DEG = 4.0
# True: after "Set ref" the operator still confirms each direction in the wizard (stage zero_set).
# False (Tim, 2026-12-06): "Set ref" gives a complete calibration at once; the signs are the
# reference's, checked once when the zero reference was captured.
BOOTREF_REQUIRE_DIRECTION_CHECK = False
STILL_STD_DEG = 0.2            # std of the ~1 s reading above this: the robot is moving, refuse


class BootRefError(ValueError):
    """A reference cannot be captured or read; the message is for the operator."""


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _role(name):
    return paths.split_name(name)[1]


def expected_hw(name):
    """(bus, motor_id) the code drives `name` on, from paths."""
    side, role = paths.split_name(name)
    return paths.SIDE_CHANNEL[side], paths.ROLE_ID[role]


# ===================================================================== capture
def capture(raw_by_name, calib_snapshot, note="", std_by_name=None):
    """Build a reference from the current raw reading and a COMPLETE calibration.

    raw_by_name    : {name: raw_deg} for all six motors, read with the robot on the jig.
    calib_snapshot : Calibration.snapshot()-shaped dict (stage, created, zero_epoch,
                     motors{name: {offset_deg, sign}}); pass exact offsets (snapshot(precise=True)).
    std_by_name    : optional {name: std of the reading}; refused above STILL_STD_DEG.
    Returns the reference dict (the content of boot_reference.json). Raises BootRefError.
    """
    if calib_snapshot.get("stage") != "complete":
        raise BootRefError("the calibration is not complete: do the full wizard on the jig "
                           "(zero + direction check) before capturing the reference")
    missing = [n for n in paths.MOTOR_NAMES if raw_by_name.get(n) is None]
    if missing:
        raise BootRefError(f"no position from {', '.join(missing)}: cannot capture the reference")
    if std_by_name:
        moving = [n for n in paths.MOTOR_NAMES
                  if std_by_name.get(n) is not None and std_by_name[n] > STILL_STD_DEG]
        if moving:
            raise BootRefError(f"{', '.join(moving)} not still (std > {STILL_STD_DEG} deg): "
                               f"keep the robot still on the jig")
    cm = calib_snapshot.get("motors", {})
    motors = {}
    for n in paths.MOTOR_NAMES:
        role = _role(n)
        bus, mid = expected_hw(n)
        s = 1 if float(cm[n]["sign"]) >= 0 else -1
        off = float(cm[n]["offset_deg"])
        raw = float(raw_by_name[n])
        norm = s * (raw - off)
        motors[n] = {"bus": bus, "motor_id": mid, "model": MOTOR_MODEL[role],
                     "sector_deg": SECTOR_DEG[role], "raw_ref_deg": raw,
                     "norm_ref_deg": norm, "sign": s, "offset_ref_deg": raw - s * norm}
    t = _now()
    return {"version": BOOTREF_VERSION, "ref_id": t, "created": t, "note": str(note or ""),
            "jig_tol_deg": BOOTREF_JIG_TOL_DEG, "abd_tol_deg": BOOTREF_ABD_TOL_DEG,
            "calib_created": calib_snapshot.get("created"),
            "calib_zero_epoch": calib_snapshot.get("zero_epoch"),
            "motors": motors}


# ===================================================================== restore plan
def _round_half_up(x):
    return int(math.floor(x + 0.5))


def check_reference(ref):
    """List of reasons the reference file itself is unusable ([] = fine)."""
    if not isinstance(ref, dict):
        return ["no zero reference: capture it once first (robot on the jig, complete wizard, then Capture zero reference)"]
    if ref.get("version") != BOOTREF_VERSION:
        return [f"unknown boot reference version {ref.get('version')!r} "
                f"(this code reads version {BOOTREF_VERSION})"]
    motors = ref.get("motors") or {}
    reasons = []
    if sorted(motors) != sorted(paths.MOTOR_NAMES):
        reasons.append("the reference does not list exactly the six motors "
                       f"({', '.join(sorted(motors)) or 'none'})")
    for n, m in motors.items():
        if n not in paths.MOTOR_NAMES:
            continue
        if (m.get("bus"), m.get("motor_id")) != expected_hw(n):
            reasons.append(f"{n}: the reference was taken on {m.get('bus')}/{m.get('motor_id')}, "
                           f"the code drives it on {'/'.join(map(str, expected_hw(n)))}")
    return reasons


def plan_restore(ref, raw_by_name, std_by_name, bounds_by_name, err_by_name=None):
    """What "Set ref" would do, and whether it may. Pure: writes nothing.

    raw_by_name    : {name: raw_deg} median of the ~1 s reading (None = no answer)
    std_by_name    : {name: std of that reading}
    bounds_by_name : {name: (lo, hi)} the never-exceed normalized range (daemon._hard_bounds)
    err_by_name    : optional {name: nonzero drive error code seen during the reading, or 0}

    Returns {"ok", "reasons", "ref_id", "motors": {name: {...}}}; each motor carries raw_now,
    raw_ref, d, k, r, sign, offset_now, norm_now, ok, reasons.
    """
    out = {"ok": False, "reasons": [], "ref_id": None, "motors": {}}
    reasons = check_reference(ref)
    if reasons:
        out["reasons"] = reasons
        return out
    out["ref_id"] = ref.get("ref_id")
    err_by_name = err_by_name or {}
    all_reasons = []
    for n in paths.MOTOR_NAMES:
        m = ref["motors"][n]
        role = _role(n)
        S = SECTOR_DEG[role]
        s = 1 if float(m["sign"]) >= 0 else -1
        raw_ref = float(m["raw_ref_deg"])
        row = {"raw_ref": raw_ref, "raw_now": None, "d": None, "k": None, "r": None, "sign": s,
               "sector_deg": S, "offset_now": None, "norm_now": None, "std": None,
               "ok": False, "reasons": []}
        out["motors"][n] = row
        raw = raw_by_name.get(n)
        if raw is None:
            row["reasons"].append(f"{n}: no answer from the motor")
            all_reasons += row["reasons"]
            continue
        raw = float(raw)
        d = raw - raw_ref
        if S:
            k = _round_half_up(d / S)
            r = d - k * S
            tol, what = BOOTREF_JIG_TOL_DEG, "residual"
        else:
            k, r = 0, d
            tol, what = BOOTREF_ABD_TOL_DEG, "deviation (abd, no sector correction)"
        offset_now = float(m["offset_ref_deg"]) + k * (S or 0.0)
        norm_now = float(m["norm_ref_deg"]) + s * r
        std = std_by_name.get(n) if std_by_name else None
        row.update(raw_now=raw, d=d, k=k, r=r, offset_now=offset_now, norm_now=norm_now, std=std)
        if abs(r) > tol:
            row["reasons"].append(f"{n}: {what} {r:+.1f} deg exceeds {tol:.0f} deg "
                                  f"(is the robot on the jig?)")
        if std is None:
            row["reasons"].append(f"{n}: no stillness measure")
        elif std > STILL_STD_DEG:
            row["reasons"].append(f"{n}: moving during the reading (std {std:.2f} > "
                                  f"{STILL_STD_DEG} deg)")
        b = bounds_by_name.get(n)
        if b is None:
            row["reasons"].append(f"{n}: no hard bound to check the restored pose against")
        elif not b[0] <= norm_now <= b[1]:
            row["reasons"].append(f"{n}: restored pose {norm_now:+.1f} deg is outside its range "
                                  f"[{b[0]:+.0f}, {b[1]:+.0f}]")
        if err_by_name.get(n):
            row["reasons"].append(f"{n}: drive error code {int(err_by_name[n])} during the reading")
        row["ok"] = not row["reasons"]
        all_reasons += row["reasons"]
    out["reasons"] = all_reasons
    out["ok"] = not all_reasons
    return out


# ===================================================================== file
def load(path):
    """The reference at `path`, or None if there is none. Raises BootRefError if unreadable."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (ValueError, OSError) as e:
        raise BootRefError(f"cannot read {os.path.basename(path)}: {e}")


def save(ref, path, archive_dir):
    """Write `ref` atomically; the previous reference is first copied into archive_dir, dated.
    Returns the archive path (or None if there was no previous reference)."""
    archived = None
    if os.path.exists(path):
        os.makedirs(archive_dir, exist_ok=True)
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                stamp = json.load(f).get("created") or ""
        except (ValueError, OSError):
            stamp = ""
        if not stamp:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(path)))
        base = "boot_reference_" + stamp.replace(":", "-")
        archived = os.path.join(archive_dir, base + ".json")
        i = 1
        while os.path.exists(archived):
            archived = os.path.join(archive_dir, f"{base}_{i}.json")
            i += 1
        shutil.copy2(path, archived)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ref, f, indent=2)
    os.replace(tmp, path)
    return archived
