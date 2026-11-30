#!/usr/bin/env python3
"""Centre of mass (CoM) of DASH-01 from plumb-line hangs (captures of capture_hang.py). Off-robot.

Each hang i: robot hung from one cord at attachment point S_i (torso frame, known from CAD), at
rest, every joint held in the SAME pose (SET_POS). The CoM c lies on the vertical through S_i:
    c = S_i - lambda_i * up_i,   up_i = world-up in the torso frame = R_ct @ acc_chip_i / |acc_chip_i|
Least squares over all hangs (P_i = I - up_i up_i^T projects onto the plane normal to line i):
    (sum P_i) c = sum P_i S_i
Two non-parallel lines fix c; a third and fourth give the residual, i.e. a measured error bar.

Torso frame = the `torso` body of BalanceRL/model/stand_xshape.xml: X forward, Y left, Z up, origin
at the IMU site. ASSUMPTION: the top aluminium plate is parallel to the torso XY plane.

Chip -> torso rotation R_ct (the accelerometer is the measurement; its frame must be known):
  z_torso  = up measured by a LEVEL capture (top plate level on both axes, checked with a phone)
  x_torso  = body X of the mount calibration (data/sensehat_mount.json, `_R_chip_to_body`),
             orthogonalised against z. Without --level, the mount rotation is used as is, and
             its "upright" reference (the robot hanging in the harness) is NOT the plate: expect
             a bias of several degrees, i.e. centimetres on c.

Usage:
  python3 hang_com.py --holes holes.json --mount sensehat_mount.json --level hang_LEVEL_*.json \
      hang_FR_*.json hang_RL_*.json [hang_FL_*.json hang_RR_*.json] [--model-com X Y Z]
  python3 hang_com.py --selftest
holes.json: {"FR": [x, y, z], "RL": [...], ...} in metres, torso frame, at the point where the cord
bears (centre of the hole at the plate's top face, or the centre of an eye bolt's eye).
"""
import argparse
import json
import sys

import numpy as np

SIGMA_HOLE_M = 0.0015      # 1 sigma per axis: CAD vs real hole position + where the cord bears
SIGMA_TILT_DEG = 0.3       # 1 sigma: level reference (phone) and accel noise/bias
SIGMA_HEADING_DEG = 2.0    # 1 sigma: rotation of the IMU about the vertical (mount tilt sequence)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def rot_chip_to_torso(R_mount, up_level_chip=None):
    """Rows = torso axes in chip coordinates."""
    R_mount = np.asarray(R_mount, float)
    if up_level_chip is None:
        return R_mount
    z = unit(up_level_chip)
    x = R_mount[0] - np.dot(R_mount[0], z) * z
    x = unit(x)
    return np.vstack([x, np.cross(z, x), z])



def fit_acc_bias(vectors):
    """Accelerometer bias b [g] and scale s from still captures in many orientations:
    |a_i - b| = s for all i, linear least squares in (b, s^2 - |b|^2). Needs >= 4 orientations
    that are not coplanar; returns b, s, per-capture residual [g]."""
    A = np.asarray(vectors, float)
    M = np.c_[2 * A, np.ones(len(A))]
    y = (A ** 2).sum(1)
    p = np.linalg.lstsq(M, y, rcond=None)[0]
    b = p[:3]
    s = np.sqrt(p[3] + b @ b)
    return b, s, np.linalg.norm(A - b, axis=1) - s


def frame_from_mount(mount, bias):
    """Chip -> torso rotation rebuilt from the mount calibration's own still captures, bias removed:
    z = the level capture's up, x from the fore-aft tilt pair, checked against the lateral pair."""
    lev = np.asarray(mount["up_chip"], float) * mount["captures"]["level"]["acc_mag_g"]
    t = {k: unit(np.asarray(v["acc"], float) - bias) for k, v in mount["tilts"].items()}
    z = unit(lev - bias)
    hp = lambda v: v - (v @ z) * z
    xf = unit(hp(t["back"] - t["fwd"]))
    yl = unit(hp(t["right"] - t["left"]))
    pair_deg = np.degrees(np.arccos(np.clip(np.cross(z, xf) @ yl, -1, 1)))
    x = unit(xf + np.cross(yl, z))
    return np.vstack([x, np.cross(z, x), z]), pair_deg

def solve(S, U):
    """S, U: (n,3) attachment points and up directions. Returns c, per-line distances, A's cond."""
    A, b = np.zeros((3, 3)), np.zeros(3)
    for s, u in zip(S, U):
        P = np.eye(3) - np.outer(u, u)
        A += P
        b += P @ s
    c = np.linalg.solve(A, b)
    d = [np.linalg.norm((np.eye(3) - np.outer(u, u)) @ (c - s)) for s, u in zip(S, U)]
    return c, np.array(d), np.linalg.cond(A)


def rot_axis(axis, deg):
    a = unit(axis)
    t = np.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


def monte_carlo(S, U, n=4000, seed=0, frame_tilt_deg=SIGMA_TILT_DEG):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        Rh = rot_axis([0, 0, 1], rng.normal(0, SIGMA_HEADING_DEG))      # shared by all hangs
        Rl = rot_axis([1, 0, 0], rng.normal(0, frame_tilt_deg)) @ rot_axis([0, 1, 0], rng.normal(0, frame_tilt_deg))
        Up = []
        for u in U:
            e = rng.normal(0, np.radians(SIGMA_TILT_DEG) / 2, 3)          # per-capture noise
            Up.append(unit(Rh @ Rl @ (u + np.cross(e, u))))
        Sp = S + rng.normal(0, SIGMA_HOLE_M, S.shape)
        out.append(solve(Sp, np.array(Up))[0])
    return np.std(out, axis=0)


def report(names, S, U, model_com=None, frame_tilt_deg=SIGMA_TILT_DEG):
    c, d, cond = solve(S, U)
    print("\nhang   attachment S [mm] (torso)        up in torso        tilt from upright")
    for n, s, u in zip(names, S, U):
        print(f"  {n:5s} ({s[0]*1e3:+7.1f},{s[1]*1e3:+7.1f},{s[2]*1e3:+7.1f})   "
              f"({u[0]:+.3f},{u[1]:+.3f},{u[2]:+.3f})   {np.degrees(np.arccos(np.clip(u[2], -1, 1))):5.1f} deg")
    ang = [np.degrees(np.arccos(abs(np.dot(U[i], U[j])))) for i in range(len(U)) for j in range(i + 1, len(U))]
    sd = monte_carlo(S, U, frame_tilt_deg=frame_tilt_deg)
    print(f"\nCoM, torso frame:  x = {c[0]*1e3:+7.1f} +- {sd[0]*1e3:.1f} mm  (forward)")
    print(f"                   y = {c[1]*1e3:+7.1f} +- {sd[1]*1e3:.1f} mm  (left)")
    print(f"                   z = {c[2]*1e3:+7.1f} +- {sd[2]*1e3:.1f} mm  (up)")
    print(f"line-to-CoM distances [mm]: {np.round(d*1e3, 1).tolist()}   "
          f"(2 hangs: 0 by construction; >= 3 hangs: the measured scatter)")
    print(f"angle between lines [deg]: {np.round(ang, 1).tolist()}   cond(A) = {cond:.1f}")
    if min(ang) < 15:
        print("WARNING: two lines are within 15 deg of each other -> poorly conditioned; use holes further apart")
    if model_com is not None:
        m = np.asarray(model_com, float)
        dd = c - m
        print(f"\nmodel CoM (same pose)  ({m[0]*1e3:+.1f}, {m[1]*1e3:+.1f}, {m[2]*1e3:+.1f}) mm")
        print(f"measured - model       ({dd[0]*1e3:+.1f}, {dd[1]*1e3:+.1f}, {dd[2]*1e3:+.1f}) mm")
    return c, sd


def selftest():
    """Synthetic robot: known CoM, a mount rotated nowhere near the body axes, four holes."""
    rng = np.random.default_rng(1)
    holes = {"FR": [0.09, -0.06, 0.02], "FL": [0.09, 0.06, 0.02],
             "RR": [-0.09, -0.06, 0.02], "RL": [-0.09, 0.06, 0.02]}
    c_true = np.array([-0.012, 0.003, -0.105])
    R_mount = rot_axis([0.3, 1.0, 0.2], 97.0)           # chip -> torso (true)
    ok = True
    for keys in (("FR", "RL"), ("FR", "RL", "FL", "RR")):
        S = np.array([holes[k] for k in keys])
        U = np.array([unit(c_true - s) * -1 for s in S])  # up = from CoM towards S, normalised
        acc_chip = [R_mount.T @ u + rng.normal(0, 2e-4, 3) for u in U]
        level_chip = R_mount.T @ np.array([0, 0, 1.0])
        R_ct = rot_chip_to_torso(R_mount, level_chip)
        Um = np.array([R_ct @ unit(a) for a in acc_chip])
        c, _, _ = solve(S, Um)
        err = np.linalg.norm(c - c_true) * 1e3
        print(f"selftest {keys}: recovered ({c[0]*1e3:+.1f},{c[1]*1e3:+.1f},{c[2]*1e3:+.1f}) mm, error {err:.2f} mm")
        ok &= err < 1.0
    print("SELFTEST", "PASS" if ok else "FAIL")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("captures", nargs="*", help="hang_<HOLE>_*.json from capture_hang.py")
    ap.add_argument("--holes", help="JSON {hole: [x,y,z] m, torso frame}")
    ap.add_argument("--mount", help="data/sensehat_mount.json copied from the Pi")
    ap.add_argument("--level", help="hang_LEVEL_*.json (top plate level) -- strongly recommended")
    ap.add_argument("--model-com", nargs=3, type=float, metavar=("X", "Y", "Z"),
                    help="model CoM in the torso frame at the same pose [m], for comparison")
    ap.add_argument("--frame-sigma-deg", type=float, default=1.5,
                    help="1-sigma tilt of the mount's upright vs the real torso, used without --level "
                         "(default 1.5: robot held upright by hand during the mount calibration)")
    ap.add_argument("--fit-bias", action="store_true",
                    help="estimate the accelerometer bias from the mount captures + the hangs, remove it, "
                         "and rebuild the chip->torso frame from the mount captures")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(0 if selftest() else 1)
    if not (a.holes and a.mount and len(a.captures) >= 2):
        ap.error("need --holes, --mount and at least two captures")

    holes = json.load(open(a.holes))
    mount = json.load(open(a.mount))
    R_mount = mount["_R_chip_to_body"]
    level = json.load(open(a.level))["acc_chip_mean_g"] if a.level else None
    bias = np.zeros(3)
    if a.fit_bias:
        vecs = [np.asarray(mount["up_chip"]) * mount["captures"]["level"]["acc_mag_g"]]
        vecs += [v["acc"] for v in mount["tilts"].values()]
        vecs += [json.load(open(p))["acc_chip_mean_g"] for p in a.captures]
        bias, scale, res = fit_acc_bias(vecs)
        print(f"accelerometer bias = ({bias[0]*1e3:+.1f}, {bias[1]*1e3:+.1f}, {bias[2]*1e3:+.1f}) mg, "
              f"scale {scale:.4f}, residuals {np.round(res*1e3, 1).tolist()} mg ({len(vecs)} orientations)")
        R_ct, pair = frame_from_mount(mount, bias)
        print(f"frame rebuilt from the mount captures, bias removed; fore-aft/lateral pairs agree to {pair:.2f} deg")
    else:
        if level is None:
            print(f"no --level capture: torso frame = IMU mount frame, assumed level to +-{a.frame_sigma_deg} deg (1 sigma)")
        R_ct = rot_chip_to_torso(R_mount, level)

    names, S, U, poses = [], [], [], []
    for p in a.captures:
        d = json.load(open(p))
        h = d["hole"]
        if h not in holes:
            sys.exit(f"{p}: hole {h} not in {a.holes}")
        if not d.get("still", False):
            print(f"WARNING: {p} was flagged NOT STILL")
        names.append(h)
        S.append(holes[h])
        U.append(R_ct @ unit(np.asarray(d["acc_chip_mean_g"]) - bias))
        poses.append({k: v["mean"] for k, v in d["motors"].items()
                      if k.endswith(("pos_norm", "pos", "pos_deg", "q"))})
    common = set.intersection(*(set(p) for p in poses)) if poses else set()
    if common:
        spread = max(max(p[k] for p in poses) - min(p[k] for p in poses) for k in common)
        print(f"joint pose spread across hangs (max over joints, API units): {spread:.4f}")
    report(names, np.array(S, float), np.array(U, float), a.model_com,
           frame_tilt_deg=a.frame_sigma_deg if (level is None and not a.fit_bias) else SIGMA_TILT_DEG)


if __name__ == "__main__":
    main()
