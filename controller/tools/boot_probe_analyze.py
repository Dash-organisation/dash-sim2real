#!/usr/bin/env python3
"""Compare boot_probe.py trials: does a drive's raw position survive a power cycle? Offline, Mac or Pi.

All angles are in the RAW DRIVE frame (what boot_probe.py records). Signs: the operator turns a joint
by a physical "+X deg"; whether that reads +X or -X raw depends on the wiring, so every test below
accepts either sign and reports which one it saw.

Protocol (feat/boot-zero-restore, step 1):
  A  boot, read; power cycle without moving; read. Three times. -> --repeat
  B  motor off, turn one joint by +10 deg; boot; read.          -> --trial B:10:right.cam
  C  motor off, turn an AKE90-8 joint by +60 deg; boot; read.   -> --trial C:60:right.cam

    python controller/tools/boot_probe_analyze.py --csv boot_probe.csv \\
        --repeat A1_before A1_after A2_after A3_after \\
        --trial B_plus10:10:right.cam --trial C_plus60:60:right.cam

--ref is the reading the trials are compared to (default: the last --repeat label). Per moved joint
the verdict says which hypothesis the delta fits:
  output-absolute   |delta| ~ X: the boot reading tracks the output shaft (multi-turn or
                    output-side encoder). The zero would survive a power cycle as is.
  rotor-sector      delta ~ +-X modulo 360/gear (45 deg for the AKE90-8, 9.23 deg for the AK60-39):
                    a single-turn rotor encoder; the output is known only within one sector.
                    For C (+60 on an AKE90-8) this is delta = +-15 or -+30.
  boot-at-zero      the reading is 0.0 at boot whatever the pose: no information survives.
  unexplained       none of the above within --tol.
A passes trivially if the drive always boots at 0.0; B is what separates that case.
"""
import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from boot_probe import MOTOR_MODEL                     # noqa: E402

REPEAT_TOL_DEG = 0.2             # criterion for A: every reading within +-0.2 deg of the first
MATCH_TOL_DEG = 2.0              # hand-turned joints: how close a delta must be to a prediction


# ===================================================================== pure helpers (tested)
def wrap_deg(x, period):
    """x folded into [-period/2, +period/2)."""
    return (float(x) + period / 2.0) % period - period / 2.0


def gear_of(joint):
    return MOTOR_MODEL[joint.split(".")[1]][1]


def model_of(joint):
    return MOTOR_MODEL[joint.split(".")[1]][0]


def load(path):
    """{label: {joint: row}}; a label recorded twice keeps its LAST run (with a warning)."""
    out, seen = {}, set()
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["label"], r["joint"])
            if key in seen:
                print("(label {!r} recorded more than once for {}: keeping the last run)"
                      .format(*key))
            seen.add(key)
            out.setdefault(r["label"], {})[r["joint"]] = r
    return out


def pos_of(row):
    """Raw drive deg, or None when that motor gave no frame."""
    if row is None or row.get("pos_raw_deg", "") in ("", None):
        return None
    return float(row["pos_raw_deg"])


def repeatability(values, tol=REPEAT_TOL_DEG):
    """values: raw deg of one motor across the A readings (None = missing).

    Returns {"n", "max_dev_deg" (max |x - first|), "span_deg", "ok", "all_zero"}."""
    v = [x for x in values if x is not None]
    if len(v) < 2 or len(v) != len(values):
        return {"n": len(v), "max_dev_deg": None, "span_deg": None, "ok": False,
                "all_zero": False}
    dev = max(abs(x - v[0]) for x in v)
    return {"n": len(v), "max_dev_deg": round(dev, 3), "span_deg": round(max(v) - min(v), 3),
            "ok": dev <= tol + 1e-9, "all_zero": all(x == 0.0 for x in v)}


def verdict(delta_deg, moved_deg, gear, pos_after_deg=None, tol=MATCH_TOL_DEG):
    """Which hypothesis fits a moved joint's raw delta. Returns (name, detail)."""
    sector = 360.0 / gear
    if pos_after_deg == 0.0 and abs(moved_deg) > tol:
        return "boot-at-zero", "reads exactly 0.0 after the boot"
    for s in (1.0, -1.0):
        if abs(delta_deg - s * moved_deg) <= tol:
            return "output-absolute", "delta {:+.2f} ~ {:+.1f} (raw sign {:+d})".format(
                delta_deg, s * moved_deg, int(s))
    for s in (1.0, -1.0):
        r = wrap_deg(delta_deg - s * moved_deg, sector)
        if abs(r) <= tol:
            return "rotor-sector", ("delta {:+.2f} = {:+.1f} mod {:.2f} (residual {:+.2f}, raw "
                                    "sign {:+d})".format(delta_deg, s * moved_deg, sector, r,
                                                         int(s)))
    return "unexplained", "delta {:+.2f}; {:+.1f} mod {:.2f} -> {:+.2f}".format(
        delta_deg, moved_deg, sector, wrap_deg(delta_deg - moved_deg, sector))


def parse_trial(spec):
    """'LABEL:DEG[:joint,joint]' -> (label, deg, [joints] or None = every joint moved)."""
    parts = spec.split(":")
    if len(parts) not in (2, 3):
        raise ValueError("--trial wants LABEL:DEG[:joint,joint], got {!r}".format(spec))
    joints = parts[2].split(",") if len(parts) == 3 and parts[2] else None
    return parts[0], float(parts[1]), joints


# ===================================================================== report
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--repeat", nargs="*", default=[],
                    help="labels of the A readings (same pose, power cycles in between)")
    ap.add_argument("--ref", default=None, help="reference label for the trials "
                                                "(default: last --repeat label)")
    ap.add_argument("--trial", action="append", default=[],
                    help="LABEL:DEG[:joint,joint] (repeatable): joints turned by DEG before boot")
    ap.add_argument("--tol", type=float, default=MATCH_TOL_DEG)
    ap.add_argument("--repeat-tol", type=float, default=REPEAT_TOL_DEG)
    args = ap.parse_args(argv)

    data = load(args.csv)
    missing = [l for l in args.repeat + [parse_trial(t)[0] for t in args.trial]
               + ([args.ref] if args.ref else []) if l not in data]
    if missing:
        print("labels not in {}: {} (known: {})".format(args.csv, missing, sorted(data)))
        return 2
    joints = [j for j in next(iter(data.values()))]

    print("all angles: raw drive frame, deg")
    if args.repeat:
        print("\nA. repeatability across {} (criterion +-{:.2f} deg of the first)".format(
            ", ".join(args.repeat), args.repeat_tol))
        print("  {:<12} {:<8} {:>4} {:>12} {:>9}  {}".format(
            "joint", "model", "n", "max_dev_deg", "span_deg", "verdict"))
        for j in joints:
            vals = [pos_of(data[l].get(j)) for l in args.repeat]
            r = repeatability(vals, args.repeat_tol)
            v = "PASS" if r["ok"] else "FAIL"
            if r["all_zero"]:
                v += " (always 0.0 at boot: says nothing on its own, see B)"
            if r["max_dev_deg"] is None:
                v = "INCOMPLETE (a reading is missing)"
            print("  {:<12} {:<8} {:>4} {:>12} {:>9}  {}".format(
                j, model_of(j), r["n"], "-" if r["max_dev_deg"] is None else r["max_dev_deg"],
                "-" if r["span_deg"] is None else r["span_deg"], v))
            print("      " + "  ".join("{}={}".format(l, "-" if x is None else x)
                                       for l, x in zip(args.repeat, vals)))

    ref = args.ref or (args.repeat[-1] if args.repeat else None)
    if args.trial and ref is None:
        print("trials need --ref or --repeat")
        return 2
    for spec in args.trial:
        label, deg, moved = parse_trial(spec)
        print("\n{}: turned {:+.1f} deg ({}) before boot; reference {}".format(
            label, deg, ", ".join(moved) if moved else "every joint", ref))
        print("  {:<12} {:<8} {:>10} {:>10} {:>10}  {}".format(
            "joint", "model", "ref_deg", "now_deg", "delta_deg", "verdict"))
        unstable = []
        for j in joints:
            a, b = pos_of(data[ref].get(j)), pos_of(data[label].get(j))
            if a is None or b is None:
                print("  {:<12} {:<8} {:>10} {:>10} {:>10}  MISSING".format(
                    j, model_of(j), "-" if a is None else a, "-" if b is None else b, "-"))
                continue
            d = b - a
            if moved is None or j in moved:
                name, detail = verdict(d, deg, gear_of(j), b, args.tol)
                sector = 360.0 / gear_of(j)
                if name == "rotor-sector" and args.tol > sector / 4.0:
                    detail += " [weak: tol {:.1f} vs sector {:.2f}]".format(args.tol, sector)
                v = "{}: {}".format(name, detail)
            else:
                v = ("unmoved, OK" if abs(d) <= args.repeat_tol
                     else "unmoved but delta {:+.2f} > {:.2f}".format(d, args.repeat_tol))
            if moved is not None and j not in moved and abs(d) > args.repeat_tol:
                unstable.append(j)
            print("  {:<12} {:<8} {:>10.2f} {:>10.2f} {:>+10.2f}  {}".format(
                j, model_of(j), a, b, d, v))
        if unstable:
            # a random delta lands within +-tol of a sector multiple 4*tol/sector of the time
            # (18 % for the AKE90-8 at 2 deg): the moved-joint verdict means nothing when the
            # joints nobody touched did not come back either
            print("  !! unmoved joints changed ({}): the origins are not stable across this boot, "
                  "so the verdicts above are not evidence of anything".format(", ".join(unstable)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
