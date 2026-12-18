#!/usr/bin/env python3
"""Plumb-line centre-of-mass capture for DASH-01 — run ON THE PI, by hand, over SSH.

READ-ONLY: only HTTP GETs on the running web UI (/api/sensors, /api/state_hot). It sends nothing
to the motors and changes no setting. The robot must already be holding its pose (SET_POS).

Method (docs/sim2real/journal/2026-11-30_journal.md §5.9, M2b). The robot hangs from ONE cord tied
to one hole of the top plate. At rest the centre of mass (CoM) is on the vertical through the
cord's attachment point. The accelerometer at rest measures the world-up direction in the
sensor's frame, which gives that vertical in the torso frame. Two hangs from two different holes
give two lines; the CoM is where they cross (tools/twin/hang_com.py). Four hangs give a check.

What is recorded, averaged over the window:
  acc_chip   raw accelerometer, CHIP frame [g]       <- the measurement used for the CoM
  up_body    filtered world-up in the IMU body frame [-]
  values.*   every Sense HAT value (body-frame accel ax..az [g], gyro gx..gz [deg/s], roll/pitch [deg])
  motors.*   every numeric field of /api/state_hot (joint positions, currents, temperatures)
plus the raw time series, and a stillness verdict.

Usage (on the Pi):
  python3 capture_hang.py FR            # hung from the front-right hole, 20 s
  python3 capture_hang.py RL --secs 30
  python3 capture_hang.py LEVEL         # reference: top plate checked level with a phone, both axes
Output: ~/hang_<HOLE>_<YYYYmmdd_HHMMSS>.json
"""
import argparse
import json
import math
import os
import time
import urllib.request

ACC_STD_MAX_G = 0.004      # per-axis accel std over the window; above this the robot is swinging
GYRO_STD_MAX_DPS = 1.0     # body-rate std over the window; above this the robot is swinging.
                           # std, not rms: a constant offset (stale gyro bias, slow spin about the
                           # cord) does not move the CoM line and must not fail the capture
JOINT_STD_MAX = 0.5        # per-field std of joint positions (pos_norm, ~deg); 0.05 is encoder
                           # quantisation on the AK60 abductions, a drifting pose is degrees


def get(url):
    with urllib.request.urlopen(url, timeout=2.0) as r:
        return json.load(r)


def flat(o, prefix="", out=None):
    """Numeric leaves of a JSON tree, keyed by dotted path. Lists of numbers keep their index."""
    out = {} if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            flat(v, f"{prefix}{k}.", out)
    elif isinstance(o, list) and len(o) <= 16:
        for i, v in enumerate(o):
            flat(v, f"{prefix}{i}.", out)
    elif isinstance(o, (int, float)) and not isinstance(o, bool) and o == o:
        out[prefix[:-1]] = float(o)
    return out


def stats(rows):
    keys = sorted({k for r in rows for k in r})
    res = {}
    for k in keys:
        v = [r[k] for r in rows if k in r]
        m = sum(v) / len(v)
        s = math.sqrt(sum((x - m) ** 2 for x in v) / len(v))
        res[k] = {"mean": m, "std": s, "n": len(v)}
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("hole", help="FR, FL, RR, RL (front/rear, right/left) or LEVEL")
    ap.add_argument("--secs", type=float, default=20.0, help="averaging window [s]")
    ap.add_argument("--hz", type=float, default=20.0, help="poll rate [Hz]")
    ap.add_argument("--base", default="http://127.0.0.1:8080", help="web UI base URL")
    ap.add_argument("--note", default="", help="free text stored in the file")
    a = ap.parse_args()

    sen, mot, t0 = [], [], time.time()
    period, next_t, last_print = 1.0 / a.hz, time.time(), 0.0
    print(f"capturing {a.hole} for {a.secs:.0f} s -- do not touch the robot or the cord")
    while time.time() - t0 < a.secs:
        try:
            s = get(a.base + "/api/sensors")
            h = get(a.base + "/api/state_hot")
        except Exception as e:                      # one missed poll is not a reason to stop
            print("  poll failed:", e)
            time.sleep(period)
            continue
        if not s.get("available", False):
            raise SystemExit(f"IMU not available: {s.get('error')}")
        t = time.time() - t0
        rs = {"t": t}
        rs.update(flat({"acc_chip": s.get("acc_chip"), "up_body": s.get("up_body"),
                        "values": s.get("values")}))
        rm = {"t": t}
        rm.update(flat(h.get("motors", h)))
        sen.append(rs)
        mot.append(rm)
        if t - last_print >= 1.0:
            ac = s.get("acc_chip") or [float("nan")] * 3
            v = s.get("values") or {}
            print(f"  t={t:5.1f}s acc_chip=({ac[0]:+.4f},{ac[1]:+.4f},{ac[2]:+.4f}) g  "
                  f"roll={v.get('roll', float('nan')):+6.1f}  pitch={v.get('pitch', float('nan')):+6.1f} deg")
            last_print = t
        next_t += period
        time.sleep(max(0.0, next_t - time.time()))

    S, M = stats(sen), stats(mot)
    acc_std = [S[f"acc_chip.{i}"]["std"] for i in range(3)]
    g = [S.get(f"values.g{c}", {"mean": 0.0, "std": 0.0}) for c in "xyz"]
    gyro_std = math.sqrt(sum(x["std"] ** 2 for x in g))
    gyro_mean = math.sqrt(sum(x["mean"] ** 2 for x in g))
    pos_keys = [k for k in M if k.endswith(("pos_norm", "pos", "pos_deg", "q"))]
    joint_std = max([M[k]["std"] for k in pos_keys], default=0.0)
    ok = (max(acc_std) < ACC_STD_MAX_G and gyro_std < GYRO_STD_MAX_DPS and joint_std < JOINT_STD_MAX)
    acc = [S[f"acc_chip.{i}"]["mean"] for i in range(3)]
    out = {"hole": a.hole.upper(), "note": a.note, "t_start": t0, "secs": a.secs,
           "acc_chip_mean_g": acc, "acc_chip_std_g": acc_std, "acc_norm_g": math.sqrt(sum(x * x for x in acc)),
           "gyro_std_dps": gyro_std, "gyro_mean_dps": gyro_mean, "joint_pos_std_max": joint_std, "still": ok,
           "thresholds": {"acc_std_g": ACC_STD_MAX_G, "gyro_std_dps": GYRO_STD_MAX_DPS,
                          "joint_std": JOINT_STD_MAX},
           "sensors": S, "motors": M, "raw_sensors": sen, "raw_motors": mot}
    path = os.path.expanduser(f"~/hang_{a.hole.upper()}_{time.strftime('%Y%m%d_%H%M%S')}.json")
    with open(path, "w") as f:
        json.dump(out, f)
    print(f"\nacc_chip mean = ({acc[0]:+.4f}, {acc[1]:+.4f}, {acc[2]:+.4f}) g, |a| = {out['acc_norm_g']:.4f} g")
    print(f"acc std max = {max(acc_std)*1000:.1f} mg   gyro std = {gyro_std:.2f} deg/s (mean {gyro_mean:.2f})   "
          f"joint pos std max = {joint_std:.4f}")
    print(("STILL: ok" if ok else "NOT STILL: wait for the swing to die out and capture again") + f"\nsaved {path}")
    for k in sorted(pos_keys):
        print(f"  {k:32s} {M[k]['mean']:+9.4f}")


if __name__ == "__main__":
    main()
