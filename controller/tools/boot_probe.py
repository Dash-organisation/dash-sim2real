#!/usr/bin/env python3
"""Boot probe: what raw position does each drive report right after a power cycle? READ-ONLY.

Question (feat/boot-zero-restore, step 1): controller/deploy/README.md §2 and jointmap.invalidate()
say the drives "re-randomise" their raw origin on every power cycle. Nobody has measured it. This
tool reads the six raw positions with the robot limp and appends one CSV row per motor, so a series
of power cycles can be compared afterwards (tools/boot_probe_analyze.py).

What it sends, and nothing else: SET_CURRENT 0 (servo command 1, 0 A = limp) to the six drives at
STREAM_HZ for DURATION_S. That is needed, not decoration: most drives broadcast status every 5 ms
on their own, but right.cam only answers commands (can_probe.py, 2026-11-20). No position command,
no MIT frame, no gain, no SET_ORIGIN, no call to the web UI.

ONE PROGRAM ON THE BUS. It refuses to start if
  * the web UI service is active (systemctl runningrobot-webui / runningrobot-ui), or
  * another process that talks CAN is running (web UI server, run_policy, mit_bench, ...), or
  * someone else's commands are seen on either bus during a passive listen of LISTEN_S, or
  * python-can is missing (canio would silently fall back to MOCK buses: refused, not measured).
It aborts without writing anything if foreign commands appear during the read.

Angles: every position here is in the RAW DRIVE frame (the int16 status field x 0.1 deg, output
side, before calibration offset and sign). Not the web UI's normalized frame, not MuJoCo radians.

On the robot's Pi (web UI stopped: LIMP in the UI, then
`sudo systemctl stop runningrobot-ui runningrobot-webui`):

    cd ~/running_robot/robot && ../.venv/bin/python tools/boot_probe.py --label A1_before
    # power-cycle the 48 V, robot untouched, then:
    ../.venv/bin/python tools/boot_probe.py --label A1_after

Offline (no hardware, canio.MockBus; its offsets are random per process, so it checks the plumbing,
not any hypothesis):

    python controller/tools/boot_probe.py --mock --label dry --csv /tmp/boot_probe.csv

CSV: one row per motor per run, appended (default fixed_gait/webui/data/boot_probe/boot_probe.csv,
gitignored, machine-local). The Pi clock has no NTP: trust the label, not the timestamp.
Decoding is tested offline in fixed_gait/webui/tests/test_boot_probe.py.
"""
import argparse
import csv
import datetime
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CONTROLLER = os.path.dirname(HERE)                  # robot/ on the Pi
WEBUI = os.path.join(CONTROLLER, "fixed_gait", "webui")
DEPLOY = os.path.join(CONTROLLER, "deploy")
for _p in (WEBUI, DEPLOY):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np                                   # noqa: E402

import canio                                         # noqa: E402
import paths                                         # noqa: E402

# ---------------------------------------------------------------- constants
STREAM_HZ = 50.0                 # SET_CURRENT 0 rate per drive
DURATION_S = 1.0                 # read window
LISTEN_S = 0.5                   # passive listen before sending anything
STILL_STD_DEG = 0.2              # std above this: the joint moved during the read (warned)

# Extended-id command fields that mean "somebody is COMMANDING a drive" (VESC servo packets 1-8,
# same set as tools/mit_bench.py). Real status frames carry 0x29, MockBus's carry 0.
FOREIGN_CMDS = frozenset((1, 2, 3, 4, 5, 6, 7, 8))

SERVICES = ("runningrobot-webui", "runningrobot-ui")
# command lines of the other programs in this repo that open the CAN buses
CAN_PROGRAMS = ("webui/server.py", "uiproc.py", "run_policy.py", "thermal_calibrate.py",
                "thermal_excite.py", "mit_bench.py", "mit_identify.py", "mit_probe.py",
                "ak_servo_sweep.py", "ak_servo_torque.py", "ak_position_sweep.py",
                "ak_bode_sweep.py", "ak_monitor.py", "record_trajectory.py",
                "play_trajectory.py", "run_hardware.py", "calibrate_workspace.py")

# role -> (drive model, gear ratio). A single-turn encoder on the rotor would make the boot reading
# ambiguous by 360/gear deg of output: 45 deg for the AKE90-8, 9.23 deg for the AK60-39.
MOTOR_MODEL = {"abd": ("AK60-39", 39.0), "cam": ("AKE90-8", 8.0), "thigh": ("AKE90-8", 8.0)}

CSV_DEFAULT = os.path.join(paths.DATA, "boot_probe", "boot_probe.csv")
CSV_COLUMNS = ("timestamp", "label", "bus", "motor_id", "joint", "model", "pos_raw_deg",
               "n_samples", "std_raw_deg", "temp_c", "error_code", "note")


# ===================================================================== pure helpers (tested)
def motors():
    """[(joint, bus, motor_id, model, gear)] in paths.MOTOR_NAMES order."""
    out = []
    for name in paths.MOTOR_NAMES:
        side, role = paths.split_name(name)
        model, gear = MOTOR_MODEL[role]
        out.append((name, paths.SIDE_CHANNEL[side], paths.ROLE_ID[role], model, gear))
    return out


def classify(msg):
    """("status", motor_id, status_dict) | ("foreign", command) | None for one received frame.

    status_dict is canio.parse_status: pos (raw drive deg), spd (ERPM), cur (A), temp (degC), err."""
    if msg is None or not getattr(msg, "is_extended_id", True):
        return None
    arb = msg.arbitration_id
    cmd = (arb >> 8) & 0xFF
    if cmd in FOREIGN_CMDS:
        return ("foreign", cmd)
    st = canio.parse_status(msg.data)
    if st is None:
        return None
    return ("status", arb & 0xFF, st)


def summarize(samples):
    """Median raw position and spread of a list of status dicts. Empty list -> n_samples 0."""
    if not samples:
        return {"pos_raw_deg": None, "n_samples": 0, "std_raw_deg": None, "temp_c": None,
                "error_code": None, "spd_max_erpm": None}
    pos = np.array([s["pos"] for s in samples], float)
    errs = [int(s["err"]) for s in samples]
    nonzero = [e for e in errs if e]
    return {"pos_raw_deg": round(float(np.median(pos)), 2),
            "n_samples": len(samples),
            "std_raw_deg": round(float(np.std(pos)), 3),
            "temp_c": int(round(float(np.median([s["temp"] for s in samples])))),
            # the last non-zero code if the drive reported any during the window, else 0
            "error_code": nonzero[-1] if nonzero else 0,
            "spd_max_erpm": float(np.max(np.abs([s["spd"] for s in samples])))}


def flags(summary):
    """Human warnings for one motor's summary (empty list = clean)."""
    f = []
    if summary["n_samples"] == 0:
        return ["MISSING: no status frame"]
    if summary["error_code"]:
        f.append("drive error code {}".format(summary["error_code"]))
    if summary["std_raw_deg"] > STILL_STD_DEG:
        f.append("moved during the read (std {:.2f} deg)".format(summary["std_raw_deg"]))
    if summary["pos_raw_deg"] == 0.0:
        f.append("reads exactly 0.0 (daemon.py: signature of a board renumbering its origin)")
    return f


def csv_rows(label, summaries, note="", now=None):
    """One CSV dict per motor. summaries: {joint: summarize(...)}."""
    ts = (now or datetime.datetime.now()).isoformat(timespec="seconds")
    rows = []
    for joint, bus, cid, model, _gear in motors():
        s = summaries.get(joint) or summarize([])
        rows.append({"timestamp": ts, "label": label, "bus": bus, "motor_id": cid,
                     "joint": joint, "model": model,
                     "pos_raw_deg": "" if s["pos_raw_deg"] is None else s["pos_raw_deg"],
                     "n_samples": s["n_samples"],
                     "std_raw_deg": "" if s["std_raw_deg"] is None else s["std_raw_deg"],
                     "temp_c": "" if s["temp_c"] is None else s["temp_c"],
                     "error_code": "" if s["error_code"] is None else s["error_code"],
                     "note": note})
    return rows


def append_csv(path, rows):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


# ===================================================================== bus guards
def active_services():
    """Names of the web UI services that systemd reports active ([] where there is no systemctl)."""
    out = []
    for s in SERVICES:
        try:
            r = subprocess.run(["systemctl", "is-active", "--quiet", s + ".service"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            out.append(s)
    return out


def other_can_programs(cmdlines=None, own_pid=None):
    """[(pid, cmdline)] of running processes whose command line names a CAN program of this repo.
    cmdlines: {pid: cmdline} (tests); default reads `ps`."""
    own_pid = os.getpid() if own_pid is None else own_pid
    if cmdlines is None:
        cmdlines = {}
        try:
            r = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True,
                               timeout=5)
            for line in r.stdout.splitlines():
                pid, _, args = line.strip().partition(" ")
                if pid.isdigit():
                    cmdlines[int(pid)] = args
        except (OSError, subprocess.TimeoutExpired):
            return []
    hits = []
    for pid, cl in cmdlines.items():
        if pid == own_pid or "boot_probe" in cl:
            continue
        if any(p in cl for p in CAN_PROGRAMS):
            hits.append((pid, cl))
    return hits


def listen(buses, seconds, clock=time.monotonic):
    """Passive listen, nothing sent. Returns ({channel: foreign_count}, {channel: status_count})."""
    foreign = {ch: 0 for ch in buses}
    status = {ch: 0 for ch in buses}
    end = clock() + seconds
    while clock() < end:
        got = False
        for ch, bus in buses.items():
            c = classify(bus.recv(timeout=0.0))
            if c is None:
                continue
            got = True
            if c[0] == "foreign":
                foreign[ch] += 1
            else:
                status[ch] += 1
        if not got:
            time.sleep(0.001)
    return foreign, status


# ===================================================================== the read
def probe(buses, duration_s=DURATION_S, rate_hz=STREAM_HZ, clock=time.monotonic):
    """Stream SET_CURRENT 0 to the six drives and collect their status frames.

    Returns ({(channel, motor_id): [status, ...]}, {channel: foreign_count}, send_failures)."""
    ids = {}
    for _joint, bus, cid, _model, _gear in motors():
        if bus in buses:
            ids.setdefault(bus, []).append(cid)
    samples = {(ch, cid): [] for ch in ids for cid in ids[ch]}
    foreign = {ch: 0 for ch in buses}
    send_fail = 0
    period = 1.0 / rate_hz
    t0 = clock()
    next_send = t0
    while True:
        now = clock()
        if now - t0 >= duration_s:
            break
        if now >= next_send:
            for ch, cids in ids.items():
                for cid in cids:
                    if not canio.set_current(buses[ch], cid, 0.0):   # 0 A: limp. Nothing else.
                        send_fail += 1
            next_send += period
        got = False
        for ch, bus in buses.items():
            c = classify(bus.recv(timeout=0.0))
            if c is None:
                continue
            got = True
            if c[0] == "foreign":
                foreign[ch] += 1
            elif (ch, c[1]) in samples:
                samples[(ch, c[1])].append(c[2])
        if not got:
            time.sleep(min(0.001, max(0.0, next_send - clock())))
    return samples, foreign, send_fail


# ===================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--label", required=True,
                    help="trial label written in every row, e.g. A1_before, A1_after, B_plus10")
    ap.add_argument("--note", default="", help="free text stored in the CSV")
    ap.add_argument("--csv", default=CSV_DEFAULT)
    ap.add_argument("--channels", nargs="+", default=["can0", "can1"])
    ap.add_argument("--interface", default="socketcan")
    ap.add_argument("--duration", type=float, default=DURATION_S, help="read window, s")
    ap.add_argument("--rate", type=float, default=STREAM_HZ, help="SET_CURRENT 0 rate, Hz")
    ap.add_argument("--mock", action="store_true", help="canio.MockBus, no hardware")
    args = ap.parse_args(argv)

    if not args.mock:
        svc = active_services()
        if svc:
            print("REFUSED: web UI service active ({}). LIMP in the UI, then "
                  "`sudo systemctl stop runningrobot-ui runningrobot-webui`.".format(", ".join(svc)))
            return 2
        procs = other_can_programs()
        if procs:
            print("REFUSED: another program that uses the CAN bus is running:")
            for pid, cl in procs:
                print("   pid {}: {}".format(pid, cl))
            return 2
        if canio.can is None:
            print("REFUSED: python-can is not installed; canio would fall back to MOCK buses.")
            return 2

    buses = canio.open_buses(args.interface, args.channels, mock=args.mock)
    try:
        if not args.mock and any(isinstance(b, canio.MockBus) for b in buses.values()):
            print("REFUSED: canio opened MOCK buses without --mock; not measuring a simulator.")
            return 2
        foreign, heard = listen(buses, LISTEN_S)
        if any(foreign.values()):
            print("REFUSED: someone is commanding the bus ({} in {:.1f} s). Stop the web UI / "
                  "other tool first.".format(foreign, LISTEN_S))
            return 2
        samples, foreign, send_fail = probe(buses, args.duration, args.rate)
    finally:
        for b in buses.values():
            try:
                b.shutdown()
            except Exception:                          # noqa: BLE001 (closing, nothing to save)
                pass
    if any(foreign.values()):
        print("ABORTED, nothing written: another program sent commands during the read "
              "({}).".format(foreign))
        return 2

    summaries = {}
    for joint, bus, cid, _model, _gear in motors():
        if (bus, cid) in samples:
            summaries[joint] = summarize(samples[(bus, cid)])
    rows = csv_rows(args.label, summaries, note=args.note)
    append_csv(args.csv, rows)

    print("boot_probe  label={}  {}  (raw drive frame, deg){}".format(
        args.label, rows[0]["timestamp"], "  [MOCK]" if args.mock else ""))
    print("  passive listen {:.1f} s: status frames {}".format(LISTEN_S, heard))
    print("  {:<12} {:<8} {:<5} {:>4} {:>11} {:>8} {:>5} {:>5} {:>4}".format(
        "joint", "model", "bus", "id", "pos_raw_deg", "std_deg", "n", "temp", "err"))
    bad = 0
    for joint, bus, cid, model, _gear in motors():
        s = summaries.get(joint) or summarize([])
        f = flags(s)
        bad += bool(f)
        fmt = (lambda v, spec: format(v, spec) if v is not None else "-")
        print("  {:<12} {:<8} {:<5} {:>4} {:>11} {:>8} {:>5} {:>5} {:>4}  {}".format(
            joint, model, bus, cid, fmt(s["pos_raw_deg"], ".2f"), fmt(s["std_raw_deg"], ".3f"),
            s["n_samples"], fmt(s["temp_c"], "d"), fmt(s["error_code"], "d"), "; ".join(f)))
    if send_fail:
        print("  !! {} SET_CURRENT 0 frames were refused by socketcan (bus down / drives off?)"
              .format(send_fail))
    print("  appended {} rows to {}".format(len(rows), args.csv))
    return 1 if bad or send_fail else 0


if __name__ == "__main__":
    sys.exit(main())
