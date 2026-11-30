#!/usr/bin/env python3
"""Free-cam bench: is the AKE90-8 force-control ("MIT") oscillation in the drive, or in the leg?

Plan: docs/sim2real/DASH01_plan_banc_came_2026-11-25.md. Operator procedure: tools/mit_bench/README.md
(repo root). Offline analysis (Mac, with the phone audio): tools/mit_bench/analyze.py.

The left cam (can1, id 105) is screwed on its motor but NOT linked to the leg: a small inertia
that spins freely and that the operator can press on by hand. Phase A runs, on that one drive,
SET_CURRENT 0, SET_POS, MIT at a ladder of kp/kd, MIT as a pure damper, MIT in slow rotation and
SET_RPM at the same speed, and records every status frame of the drive.

    python3 tools/mit_bench.py --channel can1 --id 105 --phase A --dry-run     # print the plan
    python3 tools/mit_bench.py --channel can1 --id 105 --phase A               # run it
    python3 tools/mit_bench.py --channel can1 --id 105 --phase A --steps A2,A3 # replay some steps
    python3 tools/mit_bench.py --channel can1 --id 105 --phase A --mock --yes  # offline

HOLD MODE. One MIT hold at the measured position with the gains you give, no SYNC, no plan, for
tuning the drive between runs (e.g. its current-loop kp/ki in the CubeMars tool). Same guards and
same release as the steps; Ctrl+C releases and ends. --seconds caps it (default 600, max 1800).

    python3 tools/mit_bench.py --channel can1 --id 105 --hold --kp 50 --kd 1
    python3 tools/mit_bench.py --channel can1 --id 105 --hold --kp 50 --kd 1 --seconds 60 --dry-run

ONE PROGRAM ON THE BUS. Stop the web UI daemon first (LIMP in the UI, then
`sudo systemctl stop runningrobot-ui runningrobot-webui`). The preflight refuses to start if it
sees another program's commands on the bus, and a step stops everything if one shows up later.

WIRE FORMAT. Nothing is re-implemented here: MIT frames come from controller/deploy/mit.py
(`pack`, `limp_payload`), servo frames and the status decoder from webui/canio.py. The one
command canio does not have, SET_RPM (servo packet 3, int32 big-endian ERPM, manual section
2.1.4), is defined below on top of canio's sender.

SAFETY (every guard is exercised by fixed_gait/webui/tests/test_mit_bench.py on a fake bus)
  1. kp <= 200, kd <= 5: a step asking more is refused, and so is one mit.pack had to clamp.
  2. |speed| > step limit (3 rad/s at the output by default; for a velocity step |v_des| + 2).
  3. |Iq| > 15 A, temperature >= 60 C, error code != 0, no status frame for 50 ms.
  4. Runaway: std of Iq over a 90 ms window > 1.5 A for > 0.3 s, or Iq jumping by > 2 A between
     frames on > 25 % of the frames over 0.3 s, or the speed changing sign on > 30 % of the frames
     over 0.5 s -> the step stops, marked `runaway`. (Before 2026-11-30: 3 A, no jump criterion;
     it let 3.6 s of oscillation through.)
  5. Release, always (end of step, guard, Ctrl+C, exception): after MIT, 1 s of ticks that each
     send mit.limp_payload() THEN SET_CURRENT 0 (SET_CURRENT 0 is what stops an oscillation, so it
     is the last frame of every tick; daemon._stream_limp sends both), then SET_CURRENT 0 alone.
     After servo commands only, SET_CURRENT 0 alone. Ctrl+C once ends the current step; twice
     stops everything.
  The MIT position target is ALWAYS the position measured at the start of the step, and a step is
  refused if that position is outside the force frame's +-720 deg (daemon._send_hold).
  A speed / current / runaway stop ends the step and the bench moves on (that may be the very
  phenomenon under test); temperature, error code, silence, a foreign command, an exception or a
  second Ctrl+C stop the whole session.

PHASE B: BLOCKED CAM (plan: Claude outputs/DASH01_plan_calibration_boucle_courant.md). The left cam,
on the robot, tibia unlinked, rests against a rigid stop fixed to the frame. Since Iq = kp_MIT x
offset (journal 2026-11-30 §5.3), a MIT target placed BEHIND the stop by d = Iq / kp_MIT gives a
known static current with no mass, and if the stop gives way the cam only travels d.

    --phase B --proof     stop proof load: kp_MIT 50 / kd_MIT 0.5, 2 -> 12 A in steps, each level
                          ramped in, held, ramped out, released; the operator OKs every level
    --phase B             the ladder: (kp_MIT, kd_MIT) in {50, 200} x {1, 5}, Iq 2 -> 12 A, at each
                          point 3 s hold, a +1 deg / 50 ms target kick toward the stop, 2 s watch;
                          classified stable / damped / sustained
    --phase B --with-current   then SET_CURRENT at the same Iq toward the stop (plan B-CUR)

Every session first finds the stop (operator puts the cam on it, Enter) and the side it is on
(MIT kp_MIT 20 at +-2 deg: the blocked side does not move). Iq is capped at BLOCKED_IQ_MAX = 12 A
(the stop); extra guards: the cam moving > 2 deg from the stop, > 2 rad/s, 55 C (pause at 50 C).

Output: one .npz per session (every status frame, the step table, the timestamped journal) and a
summary table printed at the end.
"""
import argparse
import datetime
import json
import math
import os
import signal
import struct
import sys
import time
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
CONTROLLER = os.path.dirname(HERE)                  # robot/ on the Pi
WEBUI = os.path.join(CONTROLLER, "fixed_gait", "webui")
DEPLOY = os.path.join(CONTROLLER, "deploy")
for _p in (WEBUI, DEPLOY):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np                                   # noqa: E402

import canio                                         # noqa: E402
import mit                                           # noqa: E402

# ---------------------------------------------------------------- constants
RATE_HZ = 100.0                  # command rate, like the daemon
RELEASE_S = 1.0                  # limp_payload streamed this long before SET_CURRENT 0
RELEASE_CURRENT_S = 0.2          # then SET_CURRENT 0 streamed this long
PAUSE_S = 3.0                    # beep + pause between steps (an audio and a current marker)
HOLD_DEFAULT_S = 600.0           # --hold: default and maximum duration
HOLD_MAX_S = 1800.0

KP_LIMIT = 200.0
KD_LIMIT = 5.0
I_LIMIT_A = 15.0
TEMP_LIMIT_C = 60.0
SILENCE_S = 0.050
SPEED_LIMIT_RADS = 3.0           # output shaft
SPEED_MARGIN_RADS = 2.0          # for velocity steps: |v_des| + this
RUNAWAY_WIN_S = 0.090            # Iq moving-mean window (as in tools/kd_validation/analyze_runs.py)
RUNAWAY_STD_A = 1.5              # 3.0 until 2026-11-30: missed 3.6 s of oscillation (journal §5.4)
RUNAWAY_HOLD_S = 0.3
JUMP_A = 2.0                     # a frame-to-frame Iq jump larger than this ...
JUMP_FRAC = 0.25                 # ... on more than this fraction of the frames over the hold time
#                                  = runaway. Set on the 2026-11-25/30 recordings: x1.5, run 2 A3b /
#                                  A2f and the /2 A2f bursts are 0.42-0.85; the bounded ripples the
#                                  journal calls harmless (/2 hold 2, /2 A2g, /4 A3b) are 0-0.22.
FLIP_WIN_S = 0.5
FLIP_FRAC = 0.30
FLIP_DEADBAND_RADS = 0.05        # a sign change counts only if both speeds are above this: at rest
#                                  the reported speed dithers by +-1 LSB (10 ERPM, 0.006 rad/s) and
#                                  would otherwise "flip" on every frame

# ERPM <-> output rad/s: 21 pole pairs x 8:1 gear (datasheet). jointmap.py notes this factor has
# never been measured on DASH-01, so the tool also shows the speed derived from the position.
POLE_PAIRS = 21
GEAR = 8.0
ERPM_PER_RADS = POLE_PAIRS * GEAR * 60.0 / (2.0 * math.pi)       # ~1604

# MIT velocity span of the AKE90-8: manual value, not yet verified on DASH-01 (CubeMars "V3 Drive
# Software User Manual" V1.0.1, p. 31). Only passed to mit.pack by steps with v_des != 0.
AKE90_V_RANGE = (-20.0, 20.0)

CAN_PACKET_SET_RPM = 3
# Extended-id command fields that mean "somebody is COMMANDING a drive" (VESC servo packets 0-8 minus
# 0, which MockBus uses for its status frames; real status frames are 0x29).
FOREIGN_CMDS = frozenset((1, 2, 3, 4, 5, 6, 7, 8))

# frame record columns
COLUMNS = ("t", "pos_deg", "spd_erpm", "cur_A", "temp_C", "err", "step", "sub",
           "cmd_kind", "cmd_kp", "cmd_kd", "cmd_val", "cmd_v_des")
KINDS = ("none", "current", "servo_pos", "mit", "servo_rpm", "limp_mit")
KIND_CODE = {k: i for i, k in enumerate(KINDS)}
SUB_PAUSE = -1                   # `sub` column: -1 pause, -2 release, -3 preflight
SUB_RELEASE = -2
SUB_PREFLIGHT = -3


def set_rpm(bus, cid, erpm):
    """Servo speed command (packet 3): ERPM as a big-endian int32 (manual section 2.1.4). Lives
    here and not in canio on purpose: nothing but this bench uses it."""
    val = int(round(erpm))
    val = max(-2_147_483_648, min(2_147_483_647, val))
    return canio._send(bus, cid | (CAN_PACKET_SET_RPM << 8), struct.pack(">i", val))


def rads_to_erpm(w):
    return w * ERPM_PER_RADS


def erpm_to_rads(e):
    return e / ERPM_PER_RADS


# ---------------------------------------------------------------- the step plan
STILL = ("still", 5.0, "hands off")
PRESS = ("press", 10.0, "press on the cam by hand, progressively, then release")
TURN = ("turn", 10.0, "turn the cam slowly by hand, both ways")
PRESS_RELEASE_AT = 7.0           # within a press sub-phase: press until 7 s, then release


def _step(sid, kind, what, subs, kp=0.0, kd=0.0, v_des=0.0, rpm=0.0, runaway=True,
          v_limit=None):
    return {"id": sid, "kind": kind, "kp": float(kp), "kd": float(kd), "v_des": float(v_des),
            "rpm": float(rpm), "subs": [list(s) for s in subs], "what": what, "runaway": runaway,
            "v_limit": v_limit}


SYNC_STEP = _step("SYNC", "current", "alignment: one sharp tap on the cam (audio + Iq peak)",
                  [("tap", 5.0, "TAP the cam ONCE, sharply, when told")], runaway=False,
                  v_limit=30.0)     # 0 A: a sharp tap may spin the free cam, and that is harmless

PHASE_A = [
    _step("A0", "current", "measurement noise floor", [STILL]),
    _step("A1", "servo_pos", "servo reference (should be quiet)", [STILL, PRESS]),
    _step("A2a", "mit", "MIT engaged, null law: oscillation with no current? (H1)", [STILL]),
    _step("A2b", "mit", "reproduces 2026-11-24", [STILL], kp=0.1, kd=0.1),
    _step("A2c", "mit", "", [STILL, PRESS], kp=5.0, kd=0.5),
    _step("A2d", "mit", "the 2026-11-24 press-test setting", [STILL, PRESS], kp=50.0, kd=1.0),
    _step("A2e", "mit", "effect of kd", [STILL, PRESS], kp=50.0, kd=0.1),
    _step("A2f", "mit", "effect of kd", [STILL, PRESS], kp=50.0, kd=5.0),
    _step("A2g", "mit", "the policy's max effort", [STILL, PRESS], kp=200.0, kd=1.0),
    _step("A3a", "mit", "kd term alone, moving", [TURN], kp=0.0, kd=1.0),
    _step("A3b", "mit", "kd term alone, moving", [TURN], kp=0.0, kd=5.0),
    _step("A4a", "mit", "MIT in slow rotation", [STILL], kp=0.0, kd=1.0, v_des=1.0),
    _step("A4b", "servo_rpm", "same speed in servo (reference)", [STILL],
          rpm=round(rads_to_erpm(1.0))),
]


def hold_step(kp, kd, seconds=HOLD_DEFAULT_S, runaway=True):
    """--hold: one MIT step at the measured position. Gains are checked by Bench._command_for
    like any step (kp <= KP_LIMIT, kd <= KD_LIMIT, nothing clamped by mit.pack)."""
    seconds = float(seconds)
    if not 0.0 < seconds <= HOLD_MAX_S:
        raise ValueError("--seconds must be in (0, {:g}]".format(HOLD_MAX_S))
    return _step("HOLD", "mit", "MIT hold, Ctrl+C to release",
                 [("hold", seconds, "hold; Ctrl+C releases")], kp=kp, kd=kd, runaway=runaway)


def select_steps(plan, spec):
    """`spec` "A2,A3b": each token is a step id or a prefix of ids (A2 -> A2a..A2g). Plan order is
    kept. An unknown token is an error, not a silent no-op."""
    if not spec:
        return list(plan)
    toks = [t.strip() for t in spec.split(",") if t.strip()]
    keep = set()
    for t in toks:
        hit = [s["id"] for s in plan if s["id"] == t or s["id"].startswith(t)]
        if not hit:
            raise ValueError("unknown step {!r} (known: {})".format(
                t, ", ".join(s["id"] for s in plan)))
        keep.update(hit)
    return [s for s in plan if s["id"] in keep]


def step_seconds(step):
    return sum(s[1] for s in step["subs"])


def speed_limit(step):
    if step.get("v_limit"):
        return float(step["v_limit"])
    if step["kind"] == "mit" and step["v_des"]:
        return abs(step["v_des"]) + SPEED_MARGIN_RADS
    if step["kind"] == "servo_rpm":
        return abs(erpm_to_rads(step["rpm"])) + SPEED_MARGIN_RADS
    return SPEED_LIMIT_RADS


def describe(step):
    k = step["kind"]
    if k == "current":
        cmd = "SET_CURRENT 0"
    elif k == "servo_pos":
        cmd = "SET_POS at the measured position"
    elif k == "servo_rpm":
        cmd = "SET_RPM {:+.0f} ERPM (~{:+.2f} rad/s output)".format(step["rpm"],
                                                                    erpm_to_rads(step["rpm"]))
    else:
        cmd = "MIT kp {:g} kd {:g}".format(step["kp"], step["kd"])
        if step["v_des"]:
            cmd += " v_des {:+g} rad/s".format(step["v_des"])
        cmd += ", target = measured position"
    return cmd


def print_plan(steps, out=print):
    total = 0.0
    out("{:<5} {:>5}  {:<48} {}".format("step", "s", "command", "operator"))
    for s in steps:
        d = step_seconds(s)
        total += d + PAUSE_S + RELEASE_S + RELEASE_CURRENT_S
        ops = " + ".join("{:g} s {}".format(sub[1], sub[0]) for sub in s["subs"])
        out("{:<5} {:>5.0f}  {:<48} {}".format(s["id"], d, describe(s), ops))
        if s["what"]:
            out("{:<5} {:>5}  -> {}".format("", "", s["what"]))
        out("{:<5} {:>5}  speed limit {:.1f} rad/s ({:.0f} ERPM){}".format(
            "", "", speed_limit(s), rads_to_erpm(speed_limit(s)),
            "" if s["runaway"] else ", runaway detector off"))
    out("total ~{:.0f} s ({:.1f} min) including pauses and releases".format(total, total / 60.0))


# ---------------------------------------------------------------- metrics (shared with the summary)
def movmean_centered(x, n):
    x = np.asarray(x, float)
    if n < 2 or x.size == 0:
        return x.copy()
    k = np.ones(n) / n
    pad = np.pad(x, (n // 2, n - 1 - n // 2), mode="edge")
    return np.convolve(pad, k, mode="valid")


def step_metrics(t, cur, spd, temp, pos=None):
    """The summary numbers of one step. Same definitions as tools/kd_validation/analyze_runs.py:
    I_ripple_A = std of (Iq - its 90 ms centred moving mean); v_flip = fraction of consecutive
    frames whose reported speed changes sign (no deadband, so comparable with the Kd runs)."""
    t = np.asarray(t, float)
    n = t.size
    if n < 2:
        return {"frames": int(n), "rx_hz": None, "I_mean": None, "I_ripple_A": None,
                "v_flip": None, "I_max": None, "temp_max": None, "v_erpm_rads": None,
                "v_pos_rads": None}
    dur = t[-1] - t[0]
    rx_hz = (n - 1) / dur if dur > 0 else None
    w = max(2, int(round(RUNAWAY_WIN_S * (rx_hz or RATE_HZ))))
    cur = np.asarray(cur, float)
    spd = np.asarray(spd, float)
    ripple = cur - movmean_centered(cur, w)
    out = {"frames": int(n), "rx_hz": rx_hz, "I_mean": float(cur.mean()),
           "I_ripple_A": float(ripple.std()),
           "v_flip": float(np.mean(np.sign(spd[1:]) * np.sign(spd[:-1]) < 0)),
           "I_max": float(np.abs(cur).max()), "temp_max": float(np.max(temp)),
           "v_erpm_rads": float(erpm_to_rads(spd.mean())), "v_pos_rads": None}
    if pos is not None and dur > 0:
        out["v_pos_rads"] = float(math.radians((pos[-1] - pos[0]) / dur))
    return out


# ---------------------------------------------------------------- guards
class Guards:
    """Per-frame checks for one step. `check(frame)` -> None or an outcome string."""

    def __init__(self, step, std_a=None, hold_s=None, temp_limit=None, extra=None, jump_frac=None):
        self.v_lim = speed_limit(step)
        self.runaway = step["runaway"]
        self.mit = step["kind"] == "mit"
        self.std_a = RUNAWAY_STD_A if std_a is None else float(std_a)
        self.hold_s = RUNAWAY_HOLD_S if hold_s is None else float(hold_s)
        self.temp_limit = TEMP_LIMIT_C if temp_limit is None else float(temp_limit)
        self.jump_frac = JUMP_FRAC if jump_frac is None else float(jump_frac)
        self.extra = extra              # extra(t, st) -> None or an outcome (phase B: the stop)
        self.iq = deque()               # (t, cur) within RUNAWAY_WIN_S
        self.jumps = deque()            # (t, |dIq| > JUMP_A) within hold_s
        self.last_cur = None
        self.std_since = None           # t at which the Iq std first went over the threshold
        self.sp = deque()               # (t, rad/s) within FLIP_WIN_S
        self.t_first = None
        self.detail = {}

    def check(self, t, st):
        if self.t_first is None:
            self.t_first = t
        v = erpm_to_rads(st["spd"])
        cur = st["cur"]
        if st["err"]:
            return "abort:error"
        if st["temp"] >= self.temp_limit:
            return "abort:temp"
        if abs(cur) > I_LIMIT_A:
            return "abort:current"
        if abs(v) > self.v_lim:
            return "abort:speed"
        if self.mit and abs(math.radians(st["pos"])) >= mit.P_MAX:
            return "abort:mit_range"
        if self.extra is not None:
            why = self.extra(t, st)
            if why:
                return why
        if not self.runaway:
            return None
        # frame-to-frame jumps: an oscillation above the 100 Hz Nyquist shows up as Iq flipping
        # between frames long before the std over 90 ms settles above a threshold
        jp = self.jumps
        if self.last_cur is not None:
            jp.append((t, abs(cur - self.last_cur) > JUMP_A))
        self.last_cur = cur
        while jp and t - jp[0][0] > self.hold_s:
            jp.popleft()
        if len(jp) >= 10 and t - self.t_first >= self.hold_s * 0.9:
            frac = sum(1 for _, j in jp if j) / len(jp)
            if frac > self.jump_frac:
                self.detail = {"trigger": "iq_jumps", "jump_frac": frac, "iq_mean": cur, "t": t}
                return "runaway"
        # Iq std about its moving mean
        iq = self.iq
        iq.append((t, cur))
        while iq and t - iq[0][0] > RUNAWAY_WIN_S:
            iq.popleft()
        if len(iq) >= 3:
            vals = [c for _, c in iq]
            m = sum(vals) / len(vals)
            sd = math.sqrt(sum((c - m) ** 2 for c in vals) / len(vals))
            if sd > self.std_a:
                if self.std_since is None:
                    self.std_since = t
                elif t - self.std_since > self.hold_s:
                    self.detail = {"trigger": "iq_std", "iq_std": sd, "iq_mean": m, "t": t}
                    return "runaway"
            else:
                self.std_since = None
        # speed sign flips
        sp = self.sp
        sp.append((t, v))
        while sp and t - sp[0][0] > FLIP_WIN_S:
            sp.popleft()
        if len(sp) >= 10 and t - self.t_first >= FLIP_WIN_S * 0.9:
            flips = 0
            prev = None
            for _, x in sp:
                if prev is not None and abs(x) > FLIP_DEADBAND_RADS and \
                        abs(prev) > FLIP_DEADBAND_RADS and (x > 0) != (prev > 0):
                    flips += 1
                prev = x
            frac = flips / (len(sp) - 1)
            if frac > FLIP_FRAC:
                vals = [c for _, c in iq] or [cur]
                self.detail = {"trigger": "v_flip", "v_flip": frac,
                               "iq_mean": sum(vals) / len(vals), "t": t}
                return "runaway"
        return None


# ---------------------------------------------------------------- operator interrupts
class Interrupts:
    """Ctrl+C once = end the current step, twice = stop everything. Never raises, so a Ctrl+C can
    not land in the middle of a release and cut it short."""

    def __init__(self):
        self.count = 0

    def install(self):
        try:
            signal.signal(signal.SIGINT, self._handler)
        except ValueError:              # not the main thread (tests)
            pass

    def _handler(self, *_):
        self.count += 1
        print("\n!! Ctrl+C ({}): {}".format(
            self.count, "ending this step" if self.count == 1 else "STOPPING EVERYTHING"),
            flush=True)

    def new_step(self):
        if self.count < 2:
            self.count = 0

    @property
    def end_step(self):
        return self.count >= 1

    @property
    def stop_all(self):
        return self.count >= 2


# ---------------------------------------------------------------- the bench
class StopAll(Exception):
    pass


class Bench:
    def __init__(self, bus, cid, steps, rate_hz=RATE_HZ, release_s=RELEASE_S,
                 release_current_s=RELEASE_CURRENT_S, pause_s=PAUSE_S, clock=time.monotonic,
                 out=print, beep=True, interrupts=None, live_every_s=1.0, sync=True):
        self.bus, self.cid, self.steps = bus, int(cid), steps
        self.sync = sync                                 # False: no SYNC step (--hold)
        self.dt = 1.0 / rate_hz
        self.release_s, self.release_current_s, self.pause_s = release_s, release_current_s, pause_s
        self.clock, self.out, self.beep = clock, out, beep
        self.intr = interrupts or Interrupts()
        self.live_every_s = live_every_s
        self.t0 = clock()
        self.t0_wall = datetime.datetime.now().isoformat(timespec="milliseconds")
        self.rows = []
        self.journal = []
        self.table = []
        self.last_rx = None
        self.last_st = None
        self.foreign = 0
        self.tx = {"current": 0, "servo_pos": 0, "mit": 0, "servo_rpm": 0, "limp_mit": 0}
        self.cmd = ("none", 0.0, 0.0, 0.0, 0.0)          # kind, kp, kd, val, v_des
        self.mit_engaged = False         # a real MIT frame went out since the last release
        self.extra_meta = {}
        self.step_idx, self.sub_idx = -1, SUB_PREFLIGHT

    # -- journal
    def log(self, event, **kw):
        e = {"t": self.clock() - self.t0,
             "wall": datetime.datetime.now().isoformat(timespec="milliseconds"),
             "event": event}
        e.update(kw)
        self.journal.append(e)
        self.out("[{:8.3f} s | {}] {}{}".format(
            e["t"], e["wall"][11:], event,
            "".join(" {}={}".format(k, v) for k, v in kw.items())))

    # -- commands
    def _send_current0(self):
        self.cmd = ("current", 0.0, 0.0, 0.0, 0.0)
        self.tx["current"] += 1
        canio.set_current(self.bus, self.cid, 0.0)

    def _send_limp(self):
        self.cmd = ("limp_mit", 0.0, 0.0, 0.0, 0.0)
        self.tx["limp_mit"] += 1
        canio.force_control(self.bus, self.cid, mit.limp_payload())

    def _send_limp_then_current0(self):
        """One release tick: the zero-gain MIT frame, then SET_CURRENT 0 LAST. On 2026-11-25 the
        oscillation went on through a whole second of zero MIT frames and stopped at the first
        SET_CURRENT 0; the daemon's _stream_limp sends both every tick."""
        self._send_limp()
        self._send_current0()

    def _send_mit(self, payload, kp, kd, val, vd=0.0):
        self.cmd = ("mit", kp, kd, val, vd)
        self.tx["mit"] += 1
        self.mit_engaged = True
        canio.force_control(self.bus, self.cid, payload)

    # -- reception
    def _rx(self, timeout):
        """Read at most one frame (waiting up to `timeout`), record it, return its status or None.
        Our drive's status frames are recorded; another program's commands are counted."""
        msg = self.bus.recv(timeout=timeout)
        if msg is None or not getattr(msg, "is_extended_id", True):
            return None
        arb = msg.arbitration_id
        if ((arb >> 8) & 0xFF) in FOREIGN_CMDS:
            self.foreign += 1
            return None
        if arb & 0xFF != self.cid:
            return None
        st = canio.parse_status(msg.data)
        if st is None:
            return None
        t = self.clock()
        self.last_rx, self.last_st = t, st
        k, kp, kd, val, vd = self.cmd
        self.rows.append((t - self.t0, st["pos"], st["spd"], st["cur"], st["temp"], st["err"],
                          self.step_idx, self.sub_idx, KIND_CODE[k], kp, kd, val, vd))
        return t, st

    def _pump(self, seconds, send, guards=None, on_tick=None, stoppable=False):
        """Send `send()` every tick for `seconds`, reading every frame in between.
        Returns None, or the outcome that ended it early (only if guards / stoppable)."""
        start = self.clock()
        end = start + seconds
        nxt = start
        while True:
            now = self.clock()
            if now >= end:
                return None
            if now >= nxt:
                send()
                nxt += self.dt
                if nxt < now:                         # fell behind: do not burst to catch up
                    nxt = now + self.dt
                if on_tick is not None:
                    on_tick(now - start)
            r = self._rx(max(0.0, min(nxt, end) - self.clock()))
            if guards is not None:
                if r is not None:
                    why = guards.check(*r)
                    if why:
                        return why
                if self.last_rx is None or self.clock() - self.last_rx > SILENCE_S:
                    return "abort:silent"
                if self.foreign:
                    return "abort:foreign_cmd"
            if stoppable and self.intr.end_step:
                return "abort:operator"

    def release(self, why="", force_mit=False):
        """After MIT: 1 s of (limp_payload, SET_CURRENT 0) per tick, SET_CURRENT 0 always last;
        then SET_CURRENT 0 alone. After servo commands only: SET_CURRENT 0 alone. Never cut short."""
        self.log("release", why=why)
        self.sub_idx = SUB_RELEASE
        if self.mit_engaged or force_mit:
            self._pump(self.release_s, self._send_limp_then_current0)
        else:
            self._pump(self.release_s, self._send_current0)
        self._pump(self.release_current_s, self._send_current0)
        self.mit_engaged = False

    def _wait_fresh(self, seconds=0.5):
        """Stream SET_CURRENT 0 until a status frame newer than SILENCE_S is in hand."""
        end = self.clock() + seconds
        while self.clock() < end:
            self._send_current0()
            self._rx(self.dt)
            if self.last_rx is not None and self.clock() - self.last_rx < SILENCE_S:
                return True
        return False

    # -- phases of the session
    def preflight(self):
        self.log("preflight")
        self.sub_idx = SUB_PREFLIGHT
        # listen without commanding first: a running daemon shows up as foreign commands
        end = self.clock() + 0.5
        n = 0
        while self.clock() < end:
            if self._rx(0.01) is not None:
                n += 1
        t_listen = 0.5
        if self.foreign:
            raise StopAll("another program is commanding the bus ({} frames in 0.5 s): stop the "
                          "daemon (sudo systemctl stop runningrobot-ui runningrobot-webui)"
                          .format(self.foreign))
        if n == 0:
            raise StopAll("no status frame from id {} in 0.5 s: wrong channel/id, drive off, or "
                          "the drive only answers commands".format(self.cid))
        st = self.last_st
        self.log("preflight_ok", rx_hz=round(n / t_listen, 1), pos_deg=st["pos"],
                 temp=st["temp"], err=st["err"])
        if st["err"]:
            raise StopAll("drive reports error code {}".format(st["err"]))
        if st["temp"] >= TEMP_LIMIT_C:
            raise StopAll("drive at {} C".format(st["temp"]))
        # whatever the drive was holding (a daemon MIT hold included), release it first
        self.release("session start", force_mit=True)

    def pause(self, step):
        self.sub_idx = SUB_PAUSE
        self.out("")
        self.out("=" * 78)
        self.out("NEXT: {}  ({:g} s)  {}".format(step["id"], step_seconds(step), describe(step)))
        if step["what"]:
            self.out("      {}".format(step["what"]))
        for name, d, txt in step["subs"]:
            self.out("      {:>5}: {:g} s  {}".format(name, d, txt))
        self.out("      say the step id aloud for the recording")
        self.out("=" * 78)
        if self.beep:
            sys.stdout.write("\a")
            sys.stdout.flush()
        shown = [None]

        def countdown(el):
            left = int(math.ceil(self.pause_s - el))
            if left != shown[0] and left > 0:
                shown[0] = left
                self.out("   starts in {} ...".format(left))
        self._pump(self.pause_s, self._send_current0, on_tick=countdown)

    def run_step(self, k, step):
        """One step. Returns its table row."""
        self.intr.new_step()
        self.step_idx = k
        row = {"id": step["id"], "kind": step["kind"], "kp": step["kp"], "kd": step["kd"],
               "v_des": step["v_des"], "rpm": step["rpm"], "outcome": None, "detail": {}}
        self.pause(step)
        if self.intr.stop_all:
            row["outcome"] = "abort:operator"
            return row
        if not self._wait_fresh():
            row["outcome"] = "abort:silent"
            return row
        pos0 = self.last_st["pos"]
        row["pos0_deg"] = pos0
        send, why = self._command_for(step, pos0)
        if send is None:
            row["outcome"] = "refused:" + why
            self.log("refused", step=step["id"], why=why)
            return row

        guards = Guards(step)
        t_start = self.clock()
        row["t_start"] = t_start - self.t0
        self.log("step_start", step=step["id"], cmd=describe(step), pos0_deg=pos0)
        outcome = None
        live = {"next": 0.0}
        try:
            for j, sub in enumerate(step["subs"]):
                self.sub_idx = j
                name, dur, _txt = sub
                self.log("sub_start", step=step["id"], sub=name)
                cue = self._cue(step, name, dur, live, t_start)
                outcome = self._pump(dur, send, guards=guards, on_tick=cue, stoppable=True)
                if outcome:
                    break
        except Exception as e:                       # noqa: BLE001 -- release, then re-raise
            row["outcome"] = "abort:exception"
            row["detail"] = {"error": repr(e)}
            row["t_end"] = self.clock() - self.t0
            self.log("step_end", step=step["id"], outcome=row["outcome"])
            self.table.append(row)
            self.release("exception")
            self._released_on_exception = True
            raise
        row["t_end"] = self.clock() - self.t0
        row["outcome"] = outcome or "ok"
        row["detail"] = guards.detail
        if self.last_st is not None:
            row["detail"] = dict(row["detail"], last_iq=self.last_st["cur"],
                                 last_spd_erpm=self.last_st["spd"])
        self.log("step_end", step=step["id"], outcome=row["outcome"],
                 **({"trigger": guards.detail.get("trigger"),
                     "iq_mean": round(guards.detail.get("iq_mean", float("nan")), 3)}
                    if guards.detail else {}))
        self.release(row["outcome"])
        return row

    def _cue(self, step, name, dur, live, t_start):
        """Countdown / live line, once per second."""
        shown = [None]

        def cue(el):
            sec = int(el)
            if sec == shown[0]:
                return
            shown[0] = sec
            left = int(math.ceil(dur - el))
            if name == "press":
                word = "APPUIE PROGRESSIVEMENT" if el < PRESS_RELEASE_AT else "RELÂCHE"
            elif name == "tap":
                word = "TAPE MAINTENANT (une fois)" if 1.5 <= el < 3.0 else "attends"
            elif name == "turn":
                word = "fais tourner lentement"
            elif name == "hold":
                word = "HOLD (Ctrl+C = relâche)"
            else:
                word = "ne touche pas"
            st = self.last_st or {"pos": float("nan"), "spd": float("nan"),
                                  "cur": float("nan"), "temp": float("nan")}
            vpos = self._v_from_pos(0.5)
            self.out("  {:>4} {:>2}s  {:<26} pos {:+8.1f}  v {:+6.2f} rad/s (pos {:+6.2f})  "
                     "Iq {:+6.2f} A  {:>3.0f} C".format(
                         step["id"], left, word, st["pos"], erpm_to_rads(st["spd"]),
                         vpos, st["cur"], st["temp"]))
        return cue

    def _v_from_pos(self, window):
        """Output speed from the recorded positions over the last `window` s (rad/s)."""
        if len(self.rows) < 2:
            return float("nan")
        t_end = self.rows[-1][0]
        i = len(self.rows) - 1
        while i > 0 and t_end - self.rows[i - 1][0] <= window:
            i -= 1
        dt = t_end - self.rows[i][0]
        if dt <= 0:
            return float("nan")
        return math.radians((self.rows[-1][1] - self.rows[i][1]) / dt)

    def _command_for(self, step, pos0):
        """(send function, None) or (None, why refused). Every frame is built here, once."""
        k = step["kind"]
        if k == "current":
            return self._send_current0, None
        if k == "servo_pos":
            def send_pos():
                self.cmd = ("servo_pos", 0.0, 0.0, pos0, 0.0)
                self.tx["servo_pos"] += 1
                canio.set_pos(self.bus, self.cid, pos0)
            return send_pos, None
        if k == "servo_rpm":
            erpm = step["rpm"]

            def send_rpm():
                self.cmd = ("servo_rpm", 0.0, 0.0, erpm, 0.0)
                self.tx["servo_rpm"] += 1
                set_rpm(self.bus, self.cid, erpm)
            return send_rpm, None
        if k != "mit":
            return None, "unknown kind " + k
        kp, kd, vd = step["kp"], step["kd"], step["v_des"]
        if kp > KP_LIMIT or kd > KD_LIMIT or kp < 0 or kd < 0:
            return None, "gains kp {:g} kd {:g} outside 0..{:g} / 0..{:g}".format(
                kp, kd, KP_LIMIT, KD_LIMIT)
        p_des = math.radians(pos0)
        if abs(p_des) >= mit.P_MAX:
            return None, "position {:+.1f} deg outside the MIT frame's +-720 deg".format(pos0)
        if vd:
            # time at v_des must keep the shaft inside the MIT frame (the bench does not unwind)
            travel = abs(vd) * step_seconds(step)
            if abs(p_des) + travel >= mit.P_MAX:
                return None, ("{:+.0f} deg + {:.0f} deg of rotation leaves the MIT frame: turn the "
                              "cam back toward 0 by hand".format(pos0, math.degrees(travel)))
            payload, clamped = mit.pack(p_des, kp, kd, v_des=vd, v_range=AKE90_V_RANGE)
        else:
            payload, clamped = mit.pack(p_des, kp, kd)      # no tau_ff in phase A
        if clamped:
            return None, "mit.pack clamped " + ",".join(clamped)
        if len(payload) != mit.DLC:
            return None, "payload of {} bytes".format(len(payload))

        def send_mit():
            self._send_mit(payload, kp, kd, pos0, vd)
        return send_mit, None

    # -- session
    def run(self):
        self.intr.install()
        stop_reason = None
        try:
            self.preflight()
            for k, step in enumerate(self._session_steps()):
                row = self.run_step(k, step)
                self.table.append(row)
                o = row["outcome"]
                if self.intr.stop_all:
                    stop_reason = "operator (Ctrl+C twice)"
                elif o in ("abort:temp", "abort:error", "abort:silent", "abort:foreign_cmd"):
                    stop_reason = o
                elif step is SYNC_STEP and o != "ok":
                    self.log("warning", why="SYNC ended " + o + ": align the audio by hand")
                if stop_reason:
                    self.log("stop_all", why=stop_reason)
                    break
        except StopAll as e:
            stop_reason = str(e)
            self.log("stop_all", why=stop_reason)
            self.release("stop_all")
        except BaseException as e:                   # noqa: BLE001 -- release, then re-raise
            self.log("exception", error=repr(e))
            if not getattr(self, "_released_on_exception", False):
                self.release("exception")
            raise
        finally:
            self.sub_idx = SUB_RELEASE
        self.stop_reason = stop_reason
        self._fill_metrics()
        return self.table

    def _session_steps(self):
        return ([SYNC_STEP] if self.sync else []) + list(self.steps)

    def frames(self):
        if not self.rows:
            return np.zeros((0, len(COLUMNS)))
        return np.asarray(self.rows, dtype=float)

    def _fill_metrics(self):
        F = self.frames()
        for k, row in enumerate(self.table):
            if F.size:
                m = (F[:, 6] == k) & (F[:, 7] >= 0)
                row.update(step_metrics(F[m, 0], F[m, 3], F[m, 2], F[m, 4], F[m, 1]))
            else:
                row.update(step_metrics([], [], [], []))

    def save(self, path):
        meta = {"tool": "mit_bench", "cid": self.cid, "t0_wall": self.t0_wall,
                "columns": list(COLUMNS), "kinds": list(KINDS),
                "sub_codes": {"pause": SUB_PAUSE, "release": SUB_RELEASE,
                              "preflight": SUB_PREFLIGHT},
                "steps": self._session_steps(), "rate_hz": 1.0 / self.dt,
                "erpm_per_rads": ERPM_PER_RADS, "v_range_mit": AKE90_V_RANGE,
                "limits": {"kp": KP_LIMIT, "kd": KD_LIMIT, "I_A": I_LIMIT_A,
                           "temp_C": TEMP_LIMIT_C, "silence_s": SILENCE_S,
                           "speed_rads": SPEED_LIMIT_RADS, "runaway_std_A": RUNAWAY_STD_A,
                           "jump_A": JUMP_A, "jump_frac": JUMP_FRAC,
                           "runaway_hold_s": RUNAWAY_HOLD_S, "flip_frac": FLIP_FRAC,
                           "flip_deadband_rads": FLIP_DEADBAND_RADS},
                "tx": self.tx, "foreign_cmd_frames": self.foreign,
                "stop_reason": getattr(self, "stop_reason", None),
                "send_stats": canio.send_stats()}
        meta.update(self.extra_meta)
        np.savez_compressed(path, frames=self.frames(), meta_json=json.dumps(meta),
                            steps_json=json.dumps(self.table), journal_json=json.dumps(self.journal))
        return path


def fmt(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float):
        if math.isnan(v):
            return "-"
        return ("{:.%df}" % nd).format(v)
    return str(v)


def summary_lines(table):
    keys = ("rx_hz", "I_mean", "I_ripple_A", "v_flip", "I_max", "temp_max", "v_erpm_rads",
            "v_pos_rads")
    hdr = "{:<5} {:>7} {:>7} {:>10} {:>6} {:>6} {:>8} {:>8} {:>8}  {}".format(
        "step", "rx_Hz", "I_mean", "I_ripple_A", "v_flip", "I_max", "temp_max", "v_rad/s",
        "v_pos", "outcome")
    lines = [hdr, "-" * len(hdr)]
    for r in table:
        vals = [fmt(r.get(k), 1 if k in ("rx_hz", "temp_max") else 2) for k in keys]
        lines.append("{:<5} {:>7} {:>7} {:>10} {:>6} {:>6} {:>8} {:>8} {:>8}  {}".format(
            r["id"], *vals, r["outcome"]))
    return lines


# ---------------------------------------------------------------- phase B: blocked cam
# Plan: Claude outputs/DASH01_plan_calibration_boucle_courant.md. Iq = kp_MIT x offset (journal
# 2026-11-30 §5.3): a MIT target BEHIND the stop by d = Iq / kp_MIT holds a known current.
BLOCKED_IQ_MAX = 12.0            # A. The stop's limit, set by the operator: nothing above, ever.
BLOCKED_DTHETA_MAX_DEG = 15.0    # target offset behind the stop, at most
BLOCKED_SPEED_RADS = 2.0
BLOCKED_STOP_MOVE_DEG = 2.0      # cam further than this from the stop: it gave way, or the cam left it
BLOCKED_TEMP_PAUSE_C = 50.0      # rotor locked: it heats. Pause at 0 A above this ...
BLOCKED_TEMP_RESUME_C = 47.0     # ... until back below this ...
BLOCKED_TEMP_WAIT_MAX_S = 600.0  # ... for at most this long
BLOCKED_TEMP_LIMIT_C = 55.0      # and stop the session here
BLOCKED_SUSTAINED_S = 0.5        # runaway hold time in phase B: a damped burst (< 0.5 s) may finish
BLOCKED_JUMP_FRAC = 0.5          # and jumps on > half the frames over those 0.5 s (phase A: 0.25 /
#                                  0.3 s would cut a 0.15 s burst before it could die out). The 15 A
#                                  guard stays: the stop never sees more than that.
STABLE_STD_A = 0.3               # rolling Iq std (90 ms) under which the drive counts as quiet
STABLE_EXT_S = 0.12              # extinction this short = only the kick's own transient: stable
DAMPED_EXT_S = 0.5               # longer than this (or not quiet by the end): sustained

LADDER_PAIRS = ((50.0, 1.0), (50.0, 5.0), (200.0, 1.0), (200.0, 5.0))
LADDER_IQ = (2.0, 4.0, 6.0, 8.0, 10.0, 12.0)
PROOF_KP, PROOF_KD = 50.0, 0.5   # proof load: kd <= 0.5 never ran away on 2026-11-25
SIDE_KP, SIDE_KD, SIDE_DEG, SIDE_S = 20.0, 1.0, 2.0, 1.0
SIDE_STILL_DEG = 0.3             # blocked side: the cam moves less than this ...
SIDE_IQ_RANGE = (0.35, 1.4)      # ... and |Iq| is about SIDE_KP x 2 deg = 0.70 A
SIDE_FREE_DEG = 1.0              # free side: the cam moves at least this much toward the target

POINT = {"ramp_s": 0.5, "hold_s": 3.0, "kick_deg": 1.0, "kick_s": 0.05, "watch_s": 2.0,
         "down_s": 0.0, "rest_s": 3.0}
PROOF = {"ramp_s": 1.0, "hold_s": 2.0, "kick_deg": 0.0, "kick_s": 0.0, "watch_s": 0.0,
         "down_s": 0.5, "rest_s": 2.0}
CURRENT = {"ramp_s": 0.5, "hold_s": 3.0, "tap_at_s": 1.5, "down_s": 0.3, "rest_s": 3.0}


def left_cam_kt_eff():
    """N*m/A at the joint: deploy_map Kt of left.cam x the measured gearbox efficiency (1.85).
    Only used to PRINT force estimates; never in a command."""
    import jointmap
    path = os.path.join(DEPLOY, "deploy_map.json")
    jm = jointmap.JointMap.load(path) if os.path.exists(path) else jointmap.JointMap()
    return float(jm.kt_joint[jointmap.MOTOR_NAMES.index("left.cam")] * jm.kt_efficiency)


def offset_deg(iq, kp):
    """Target offset behind the stop (deg) for a static current `iq` at `kp` (Iq = kp x offset)."""
    iq, kp = float(iq), float(kp)
    if not 0.0 < iq <= BLOCKED_IQ_MAX:
        raise ValueError("Iq {:g} A outside (0, {:g}] A (the stop's limit)".format(iq, BLOCKED_IQ_MAX))
    if not 0.0 < kp <= KP_LIMIT:
        raise ValueError("kp_MIT {:g} outside (0, {:g}]".format(kp, KP_LIMIT))
    d = math.degrees(iq / kp)
    if d > BLOCKED_DTHETA_MAX_DEG:
        raise ValueError("{:g} A at kp_MIT {:g} needs {:.1f} deg behind the stop (> {:g})".format(
            iq, kp, d, BLOCKED_DTHETA_MAX_DEG))
    return d


def parse_iq_list(spec, default):
    if not spec:
        return list(default)
    vals = [float(x) for x in spec.split(",") if x.strip()]
    for v in vals:
        if not 0.0 < v <= BLOCKED_IQ_MAX:
            raise ValueError("Iq {:g} A outside (0, {:g}] A".format(v, BLOCKED_IQ_MAX))
    return sorted(vals)


def parse_pairs(spec):
    """"50/1,200/5" -> [(50, 1), (200, 5)]."""
    if not spec:
        return list(LADDER_PAIRS)
    out = []
    for tok in spec.split(","):
        kp, kd = (float(x) for x in tok.strip().split("/"))
        if not (0.0 < kp <= KP_LIMIT and 0.0 <= kd <= KD_LIMIT):
            raise ValueError("pair {} outside kp (0, {:g}] / kd [0, {:g}]".format(tok, KP_LIMIT,
                                                                                KD_LIMIT))
        out.append((kp, kd))
    return out


def blocked_plan(mode, pairs, iqs, with_current=False):
    """The points of one session, in order. Each point: id, kind (mit / current), kp, kd, iq, d."""
    pts = []
    if mode == "proof":
        for iq in iqs:
            pts.append({"id": "P{:g}A".format(iq), "kind": "mit", "kp": PROOF_KP, "kd": PROOF_KD,
                        "iq": iq, "d": offset_deg(iq, PROOF_KP), "profile": "proof"})
        return pts
    for kp, kd in pairs:
        for iq in iqs:
            pts.append({"id": "M{:g}/{:g}-{:g}A".format(kp, kd, iq), "kind": "mit", "kp": kp,
                        "kd": kd, "iq": iq, "d": offset_deg(iq, kp), "profile": "point",
                        "pair": "{:g}/{:g}".format(kp, kd)})
    if with_current:
        for iq in iqs:
            pts.append({"id": "C{:g}A".format(iq), "kind": "current", "kp": 0.0, "kd": 0.0,
                        "iq": iq, "d": 0.0, "profile": "current", "pair": "SET_CURRENT"})
    return pts


def point_seconds(p):
    prof = {"proof": PROOF, "point": POINT, "current": CURRENT}[p["profile"]]
    return (prof["ramp_s"] + prof["hold_s"] + prof.get("kick_s", 0.0) + prof.get("watch_s", 0.0) +
            prof["down_s"] + prof["rest_s"] + RELEASE_S + RELEASE_CURRENT_S)


def force_lines(iqs, kt_eff, contact_mm=None):
    radii = [contact_mm] if contact_mm else [50.0, 80.0, 120.0]
    hdr = "{:>6} {:>8}  ".format("Iq A", "tau N*m") + "  ".join(
        "F@{:g}mm N".format(r) for r in radii)
    lines = [hdr]
    for iq in iqs:
        tau = kt_eff * iq
        lines.append("{:>6.1f} {:>8.1f}  ".format(iq, tau) + "  ".join(
            "{:>{w}.0f}".format(tau / (r / 1000.0), w=len("F@{:g}mm N".format(r))) for r in radii))
    lines.append("tau = {:.2f} N*m/A x Iq: datasheet Kt x the gearbox efficiency measured on "
                 "2026-08-05 (82-89 %); with the bare datasheet Kt the force is 18 % higher"
                 .format(kt_eff))
    return lines


def print_blocked_plan(pts, kt_eff, contact_mm=None, out=print):
    total = 0.0
    out("{:<14} {:>7} {:>6} {:>6} {:>8}  {}".format("point", "kp_MIT", "kd_MIT", "Iq A",
                                                    "offset", "profile"))
    for p in pts:
        total += point_seconds(p)
        out("{:<14} {:>7g} {:>6g} {:>6g} {:>7.2f}°  {}".format(
            p["id"], p["kp"], p["kd"], p["iq"], p["d"], p["profile"]))
    out("+ stop and side search (~10 s) ; total ~{:.0f} s ({:.1f} min) before any skip".format(
        total + 10, (total + 10) / 60.0))
    out("")
    out("Load on the stop (Iq cap {:g} A):".format(BLOCKED_IQ_MAX))
    for line in force_lines(sorted({p["iq"] for p in pts}), kt_eff, contact_mm):
        out("  " + line)


def rolling_std(t, x, win=RUNAWAY_WIN_S):
    """Trailing-window std of x (the window spans `win` seconds of samples)."""
    t, x = np.asarray(t, float), np.asarray(x, float)
    if x.size < 2:
        return np.zeros_like(x)
    dt = np.median(np.diff(t)) if x.size > 2 else RUNAWAY_WIN_S
    n = max(2, int(round(win / dt)))
    c1 = np.concatenate([[0.0], np.cumsum(x)])
    c2 = np.concatenate([[0.0], np.cumsum(x * x)])
    i = np.arange(1, x.size + 1)
    lo = np.maximum(0, i - n)
    k = i - lo
    m = (c1[i] - c1[lo]) / k
    v = np.maximum(0.0, (c2[i] - c2[lo]) / k - m * m)
    return np.sqrt(v)


def classify_watch(t, cur, t_from, watch_s, tripped):
    """(class, extinction s, max rolling std) over [t_from, t_from + watch_s]. Extinction = last
    time the 90 ms rolling Iq std is >= STABLE_STD_A, counted from t_from."""
    if tripped:
        return "sustained", None, None
    t, cur = np.asarray(t, float), np.asarray(cur, float)
    rs = rolling_std(t, cur)
    m = (t >= t_from) & (t <= t_from + watch_s)
    if not m.any():
        return "unknown", None, None
    tt, rr = t[m], rs[m]
    above = rr >= STABLE_STD_A
    if not above.any():
        return "stable", 0.0, float(rr.max())
    ext = float(tt[above][-1] - t_from)
    if above[-1] or ext > DAMPED_EXT_S:
        return "sustained", ext, float(rr.max())
    return ("stable" if ext <= STABLE_EXT_S else "damped"), ext, float(rr.max())


class Operator:
    """A question to the operator while the drive keeps receiving frames: ask() reads stdin on a
    thread, answer() is None until a line comes. auto=True answers "" at once (--yes, tests)."""

    def __init__(self, auto=False, out=print):
        self.auto, self.out = auto, out
        self._ans = None

    def ask(self, prompt):
        self._ans = None
        if self.auto:
            self.out(prompt + "[auto]")
            self._ans = ""
            return
        import threading

        def read():
            try:
                self._ans = input(prompt)
            except EOFError:
                self._ans = "q"
        threading.Thread(target=read, daemon=True).start()

    def answer(self):
        return self._ans


class BlockedBench(Bench):
    """Phase B. Each segment (stop search, side search, every point) is one row of self.table and
    one step index in the frames, so the generic metrics and the .npz stay consistent."""

    def __init__(self, bus, cid, points, mode="ladder", operator=None, contact_mm=None,
                 stop_move_deg=BLOCKED_STOP_MOVE_DEG, kt_eff=None, point_prof=None,
                 proof_prof=None, current_prof=None, temp_wait_max_s=BLOCKED_TEMP_WAIT_MAX_S,
                 **kw):
        super().__init__(bus, cid, [], sync=False, **kw)
        self.points, self.mode = points, mode
        self.operator = operator or Operator(out=self.out)
        self.contact_mm, self.stop_move_deg = contact_mm, float(stop_move_deg)
        self.kt_eff = left_cam_kt_eff() if kt_eff is None else float(kt_eff)
        self.prof = {"point": dict(POINT, **(point_prof or {})),
                     "proof": dict(PROOF, **(proof_prof or {})),
                     "current": dict(CURRENT, **(current_prof or {}))}
        self.temp_wait_max_s = temp_wait_max_s
        self.theta_stop = None           # deg
        self.side = None                 # +1 / -1: the stop is on this side of the cam
        self.iq_sign = None              # sign of Iq when pushing into the stop
        self.skipped_pairs = set()

    # -- segments
    def _begin(self, sid, **kw):
        self.intr.new_step()
        self.step_idx = len(self.table)
        self.sub_idx = 0
        row = {"id": sid, "kind": kw.pop("kind", "mit"), "kp": kw.pop("kp", 0.0),
               "kd": kw.pop("kd", 0.0), "v_des": 0.0, "rpm": 0.0, "outcome": None, "detail": {},
               "t_start": self.clock() - self.t0}
        row.update(kw)
        return row

    def _end(self, row, outcome="ok"):
        row["outcome"] = row["outcome"] or outcome
        row["t_end"] = self.clock() - self.t0
        self.table.append(row)
        return row

    def _guards(self, kind="mit", runaway=True, stop_check=True):
        step = {"kind": kind, "runaway": runaway, "v_limit": BLOCKED_SPEED_RADS, "v_des": 0.0,
                "rpm": 0.0}

        def extra(t, st):
            if stop_check and self.theta_stop is not None and \
                    abs(st["pos"] - self.theta_stop) > self.stop_move_deg:
                return "abort:stop_moved"
            return None
        return Guards(step, std_a=RUNAWAY_STD_A, hold_s=BLOCKED_SUSTAINED_S,
                      temp_limit=BLOCKED_TEMP_LIMIT_C, extra=extra, jump_frac=BLOCKED_JUMP_FRAC)

    def _window(self, t_from_rel, t_to_rel=None):
        """Recorded frames of the current step between two session times: (t, pos, cur)."""
        rows = [r for r in self.rows if r[6] == self.step_idx and r[0] >= t_from_rel and
                (t_to_rel is None or r[0] <= t_to_rel)]
        if not rows:
            return np.zeros(0), np.zeros(0), np.zeros(0)
        a = np.asarray(rows, float)
        return a[:, 0], a[:, 1], a[:, 3]

    def _wait_operator(self, prompt):
        """Stream SET_CURRENT 0 until the operator answers. Returns the answer (stripped, lower)."""
        self.operator.ask(prompt)
        g = self._guards(kind="current", runaway=False, stop_check=False)
        while self.operator.answer() is None:
            why = self._pump(0.05, self._send_current0, guards=g)
            if why:
                raise StopAll("while waiting for the operator: " + why)
            if self.intr.end_step:              # at 0 A, one Ctrl+C is enough to leave
                raise StopAll("operator (Ctrl+C while waiting)")
        return self.operator.answer().strip().lower()

    def _mit_sender(self, kp, kd, target_fn, t0):
        """A send() that packs the MIT frame for target_fn(elapsed) (deg) on every tick."""
        def send():
            tgt = target_fn(self.clock() - t0)
            payload, clamped = mit.pack(math.radians(tgt), kp, kd)
            if clamped or len(payload) != mit.DLC:
                raise StopAll("mit.pack clamped {} at target {:+.1f} deg".format(clamped, tgt))
            self._send_mit(payload, kp, kd, tgt)
        return send

    def _check_target(self, deg):
        if abs(math.radians(deg)) >= mit.P_MAX:
            raise StopAll("target {:+.1f} deg is outside the MIT frame's +-720 deg: turn the cam "
                          "back toward 0".format(deg))

    def _session_abort(self, outcome):
        return outcome in ("abort:temp", "abort:error", "abort:silent", "abort:foreign_cmd",
                           "abort:stop_moved", "abort:mit_range")

    # -- 1. the stop
    def find_stop(self):
        row = self._begin("STOP", kind="current")
        ans = self._wait_operator(
            "\nPut the cam AGAINST THE STOP, let go of it, then press Enter (q to quit): ")
        if ans.startswith("q"):
            self._end(row, "abort:operator")
            raise StopAll("operator quit at the stop search")
        t_from = self.clock() - self.t0
        g = self._guards(kind="current", runaway=False, stop_check=False)
        why = self._pump(0.5, self._send_current0, guards=g)
        if why:
            self._end(row, why)
            raise StopAll("stop search: " + why)
        _, pos, _ = self._window(t_from)
        if pos.size < 20:
            self._end(row, "abort:silent")
            raise StopAll("stop search: too few status frames")
        if np.ptp(pos) > 0.5:
            self._end(row, "abort:moving")
            raise StopAll("the cam moved by {:.1f} deg while measuring the stop".format(np.ptp(pos)))
        self.theta_stop = float(pos.mean())
        row["theta_stop_deg"] = self.theta_stop
        self.log("stop_found", theta_stop_deg=round(self.theta_stop, 2))
        self._end(row)

    # -- 2. the side
    def _side_probe(self, sign):
        sid = "SIDE{}".format("+" if sign > 0 else "-")
        tgt = self.theta_stop + sign * SIDE_DEG
        self._check_target(tgt)
        row = self._begin(sid, kp=SIDE_KP, kd=SIDE_KD, target_deg=tgt)
        t0 = self.clock()
        send = self._mit_sender(SIDE_KP, SIDE_KD, lambda el: tgt, t0)
        # the free side legitimately moves SIDE_DEG: only a gross move counts as a fault here
        g = self._guards(stop_check=False)
        g_extra = g.extra

        def far(t, st):
            if abs(st["pos"] - self.theta_stop) > SIDE_DEG + 3.0:
                return "abort:stop_moved"
            return g_extra(t, st)
        g.extra = far
        why = self._pump(SIDE_S, send, guards=g, stoppable=True)
        t_end = self.clock() - self.t0
        _, pos, cur = self._window(t_end - 0.3)
        row["move_deg"] = float(pos.mean() - self.theta_stop) if pos.size else float("nan")
        row["iq_A"] = float(cur.mean()) if cur.size else float("nan")
        self.release(why or "side probe")
        self._end(row, why or "ok")
        self.log("side_probe", side=sid, move_deg=round(row["move_deg"], 2),
                 iq_A=round(row["iq_A"], 2), outcome=row["outcome"])
        if why and why != "abort:operator":
            raise StopAll("side probe {}: {}".format(sid, why))
        if self.intr.end_step:
            raise StopAll("operator stopped the side search")
        return row

    def find_side(self):
        rows = {s: self._side_probe(s) for s in (+1, -1)}

        def blocked(r):
            return abs(r["move_deg"]) < SIDE_STILL_DEG and \
                SIDE_IQ_RANGE[0] <= abs(r["iq_A"]) <= SIDE_IQ_RANGE[1]

        def free(r):
            return abs(r["move_deg"]) >= SIDE_FREE_DEG

        hits = [s for s in (+1, -1) if blocked(rows[s]) and free(rows[-s])]
        if len(hits) != 1:
            desc = "; ".join("{:+d}: moved {:+.2f} deg, Iq {:+.2f} A".format(
                s, rows[s]["move_deg"], rows[s]["iq_A"]) for s in (+1, -1))
            raise StopAll("stop_not_found ({}). Expected one side still (< {:g} deg, |Iq| "
                          "{:g}-{:g} A) and the other moving (>= {:g} deg)".format(
                              desc, SIDE_STILL_DEG, SIDE_IQ_RANGE[0], SIDE_IQ_RANGE[1],
                              SIDE_FREE_DEG))
        self.side = hits[0]
        self.iq_sign = 1.0 if rows[self.side]["iq_A"] > 0 else -1.0
        self.log("side_found", side=self.side, iq_sign=self.iq_sign)

    def seat(self):
        """Pull the cam back onto the stop (the free-side probe left it off) and re-read it."""
        tgt = self.theta_stop + self.side * SIDE_DEG
        row = self._begin("SEAT", kp=SIDE_KP, kd=SIDE_KD, target_deg=tgt)
        send = self._mit_sender(SIDE_KP, SIDE_KD, lambda el: tgt, self.clock())
        g = self._guards(stop_check=False)
        why = self._pump(SIDE_S, send, guards=g, stoppable=True)
        t_end = self.clock() - self.t0
        _, pos, _ = self._window(t_end - 0.3)
        self.release(why or "seat")
        self._end(row, why or "ok")
        if why:
            raise StopAll("seat: " + why)
        new = float(pos.mean())
        if abs(new - self.theta_stop) > 0.5:
            self.log("warning", why="stop re-read {:+.2f} deg from the first reading".format(
                new - self.theta_stop))
        self.theta_stop = new
        row["theta_stop_deg"] = new

    def confirm(self):
        self.out("")
        self.out("Stop at {:+.2f} deg, on the {} side; pushing into it gives Iq {}".format(
            self.theta_stop, "+" if self.side > 0 else "-", "> 0" if self.iq_sign > 0 else "< 0"))
        for line in force_lines(sorted({p["iq"] for p in self.points}), self.kt_eff,
                                self.contact_mm):
            self.out("  " + line)
        ans = self._wait_operator("Type 'go' to start the {} (anything else quits): ".format(
            self.mode))
        if not (self.operator.auto or ans == "go"):
            raise StopAll("operator did not confirm the stop")

    # -- temperature
    def temp_gate(self):
        st = self.last_st
        if st is None or st["temp"] <= BLOCKED_TEMP_PAUSE_C:
            return
        self.log("temp_pause", temp=st["temp"])
        g = self._guards(kind="current", runaway=False, stop_check=False)
        end = self.clock() + self.temp_wait_max_s
        while self.last_st["temp"] > BLOCKED_TEMP_RESUME_C:
            if self.clock() > end:
                raise StopAll("still {} C after {:g} s at 0 A".format(self.last_st["temp"],
                                                                     self.temp_wait_max_s))
            why = self._pump(1.0, self._send_current0, guards=g)
            if why:
                raise StopAll("temperature pause: " + why)
            if self.intr.stop_all:
                raise StopAll("operator (Ctrl+C twice)")
        self.log("temp_resume", temp=self.last_st["temp"])

    # -- 3. one point
    def run_point(self, p):
        self.temp_gate()
        prof = self.prof[p["profile"]]
        row = self._begin(p["id"], kind=p["kind"], kp=p["kp"], kd=p["kd"], iq_target=p["iq"],
                          offset_deg=p["d"], pair=p.get("pair"), profile=p["profile"])
        th, sd = self.theta_stop, self.side
        ramp, hold, down = prof["ramp_s"], prof["hold_s"], prof["down_s"]
        kick_deg, kick_s = prof.get("kick_deg", 0.0), prof.get("kick_s", 0.0)
        watch = prof.get("watch_s", 0.0)
        t_kick = ramp + hold
        t_watch = t_kick + kick_s
        t_down = t_watch + watch
        t_total = t_down + down

        if p["kind"] == "mit":
            d = p["d"]
            self._check_target(th + sd * (d + kick_deg))

            def target(el):
                if el < ramp:
                    off = d * el / ramp
                elif el < t_kick:
                    off = d
                elif el < t_watch:
                    off = d + kick_deg
                elif el < t_down:
                    off = d
                else:
                    off = d * max(0.0, 1.0 - (el - t_down) / down) if down > 0 else d
                return th + sd * off
            t0 = self.clock()
            send = self._mit_sender(p["kp"], p["kd"], target, t0)
            g = self._guards(kind="mit")
        else:
            amps = self.iq_sign * p["iq"]

            def amps_at(el):
                if el < ramp:
                    return amps * el / ramp
                if el < t_down:
                    return amps
                return amps * max(0.0, 1.0 - (el - t_down) / down) if down > 0 else amps
            t0 = self.clock()
            tap = {"done": False}

            def send():
                el = self.clock() - t0
                a = amps_at(el)
                self.cmd = ("current", 0.0, 0.0, a, 0.0)
                self.tx["current"] += 1
                canio.set_current(self.bus, self.cid, a)
                if not tap["done"] and el >= ramp + prof["tap_at_s"]:
                    tap["done"] = True
                    self.out("  >>> TAP the cam once, lightly, NOW")
            g = self._guards(kind="current")
            t_down = ramp + hold
            t_total = t_down + down
        self.log("point_start", point=p["id"], kp=p["kp"], kd=p["kd"], iq=p["iq"],
                 offset_deg=round(p["d"], 3))
        t0_rel = t0 - self.t0
        bounds = [("ramp", ramp), ("hold", t_kick if p["kind"] == "mit" else t_down),
                  ("kick", t_watch), ("watch", t_down), ("down", t_total)]
        why, prev = None, 0.0
        try:
            for j, (name, t_to) in enumerate(bounds):
                dur = t_to - prev
                prev = t_to
                if dur <= 0:
                    continue
                self.sub_idx = j
                why = self._pump(dur, send, guards=g, stoppable=True)
                if why:
                    break
        except StopAll:
            self._end(row, "abort:exception")
            self.release("stop_all")
            raise
        except Exception as e:                       # noqa: BLE001 -- release, then re-raise
            row["detail"] = {"error": repr(e)}
            self._end(row, "abort:exception")
            self.release("exception")
            self._released_on_exception = True
            raise
        row["detail"] = g.detail
        # what the point did, from the frames
        t, pos, cur = self._window(t0_rel)
        hold_m = (t >= t0_rel + ramp + 0.2) & (t <= t0_rel + (t_kick if p["kind"] == "mit"
                                                              else t_down))
        last = hold_m & (t >= t0_rel + (t_kick if p["kind"] == "mit" else t_down) - 1.0)
        row["iq_meas"] = float(np.mean(np.abs(cur[last]))) if last.any() else None
        row["deflection_deg"] = (float(sd * (np.mean(pos[last]) - th)) if last.any() else None)
        rs = rolling_std(t, cur)
        row["hold_std_max"] = float(rs[hold_m].max()) if hold_m.any() else None
        row["temp"] = self.last_st["temp"] if self.last_st else None
        tripped = why == "runaway"
        if p["profile"] == "point" and not why:
            cls, ext, mx = classify_watch(t, cur, t0_rel + t_watch, watch, tripped)
        elif tripped:
            cls, ext, mx = "sustained", None, None
        elif why:
            cls, ext, mx = "aborted", None, None
        else:
            # proof / current: no kick, judge the hold itself
            q = row["hold_std_max"]
            cls = "stable" if q is not None and q < STABLE_STD_A else "unquiet"
            ext, mx = None, q
        row["class"], row["ext_s"], row["watch_std_max"] = cls, ext, mx
        self.log("point_end", point=p["id"], outcome=why or "ok", cls=cls,
                 iq_meas=None if row["iq_meas"] is None else round(row["iq_meas"], 2),
                 deflection_deg=None if row["deflection_deg"] is None
                 else round(row["deflection_deg"], 2),
                 ext_s=None if ext is None else round(ext, 3))
        self.release(why or "point end")
        self._end(row, why or "ok")
        if self._session_abort(row["outcome"]):
            raise StopAll("{} at {}".format(row["outcome"], p["id"]))
        if self.intr.stop_all:
            raise StopAll("operator (Ctrl+C twice)")
        # rest at 0 A between points
        self.sub_idx = SUB_PAUSE
        g = self._guards(kind="current", runaway=False, stop_check=False)
        why = self._pump(prof["rest_s"], self._send_current0, guards=g)
        if why and self._session_abort(why):
            raise StopAll("rest after {}: {}".format(p["id"], why))
        return row

    # -- 4. the session
    def run_points(self):
        for p in self.points:
            if p.get("pair") in self.skipped_pairs:
                self.log("skip", point=p["id"], why="pair already sustained")
                continue
            if self.mode == "proof":
                tau = self.kt_eff * p["iq"]
                extra = ", ~{:.0f} N at {:g} mm".format(tau / (self.contact_mm / 1000.0),
                                                        self.contact_mm) if self.contact_mm else ""
                ans = self._wait_operator(
                    "\nNext: {:g} A into the stop (tau ~{:.0f} N*m{}). Enter = go, q = stop: ".format(
                        p["iq"], tau, extra))
                if ans.startswith("q"):
                    self.log("proof_stopped", before=p["id"])
                    break
            row = self.run_point(p)
            if self.mode == "proof":
                self.out("  {:>5}: Iq {:.2f} A, stop pushed in {:+.2f} deg, {}{}".format(
                    p["id"], row["iq_meas"] or float("nan"),
                    row["deflection_deg"] if row["deflection_deg"] is not None
                    else float("nan"), row["outcome"],
                    "" if row["class"] == "stable" else " ({})".format(row["class"])))
                if row["outcome"] != "ok":
                    self.log("proof_stopped", after=p["id"], why=row["outcome"])
                    break
            elif row["class"] == "sustained" or row["outcome"] in ("runaway", "abort:current",
                                                                  "abort:speed"):
                self.skipped_pairs.add(p.get("pair"))
                self.log("pair_stop", pair=p.get("pair"), at=p["id"], cls=row["class"],
                         outcome=row["outcome"])

    def run(self):
        self.intr.install()
        stop_reason = None
        self.extra_meta = {"phase": "B", "mode": self.mode, "points": self.points,
                           "blocked": {"iq_max": BLOCKED_IQ_MAX, "stop_move_deg":
                                       self.stop_move_deg, "speed_rads": BLOCKED_SPEED_RADS,
                                       "temp_limit_C": BLOCKED_TEMP_LIMIT_C,
                                       "temp_pause_C": BLOCKED_TEMP_PAUSE_C,
                                       "sustained_s": BLOCKED_SUSTAINED_S,
                                       "jump_frac": BLOCKED_JUMP_FRAC,
                                       "stable_std_A": STABLE_STD_A, "stable_ext_s": STABLE_EXT_S,
                                       "damped_ext_s": DAMPED_EXT_S},
                           "profiles": self.prof, "kt_eff": self.kt_eff,
                           "contact_mm": self.contact_mm}
        try:
            self.preflight()
            self.find_stop()
            self.find_side()
            self.seat()
            self.confirm()
            self.run_points()
        except StopAll as e:
            stop_reason = str(e)
            self.log("stop_all", why=stop_reason)
            self.release("stop_all")
        except BaseException as e:                   # noqa: BLE001 -- release, then re-raise
            self.log("exception", error=repr(e))
            if not getattr(self, "_released_on_exception", False):
                self.release("exception", force_mit=True)
            raise
        finally:
            self.sub_idx = SUB_RELEASE
            self.extra_meta.update({"theta_stop_deg": self.theta_stop, "side": self.side,
                                    "iq_sign": self.iq_sign,
                                    "skipped_pairs": sorted(p for p in self.skipped_pairs if p)})
        self.stop_reason = stop_reason
        self._fill_metrics()
        return self.table


def blocked_summary_lines(table):
    pts = [r for r in table if "iq_target" in r]
    hdr = "{:<14} {:>6} {:>7} {:>8} {:>7} {:>8} {:>6}  {:<10} {}".format(
        "point", "Iq_set", "Iq_meas", "defl_deg", "ext_s", "std_max", "temp", "class", "outcome")
    lines = [hdr, "-" * len(hdr)]
    for r in pts:
        lines.append("{:<14} {:>6} {:>7} {:>8} {:>7} {:>8} {:>6}  {:<10} {}".format(
            r["id"], fmt(r["iq_target"], 1), fmt(r.get("iq_meas")), fmt(r.get("deflection_deg")),
            fmt(r.get("ext_s"), 3), fmt(r.get("watch_std_max") if r.get("watch_std_max")
                                        is not None else r.get("hold_std_max")),
            fmt(r.get("temp"), 0), r.get("class", "-"), r["outcome"]))
    pairs = []
    for r in pts:
        if r.get("pair") and r["pair"] not in pairs:
            pairs.append(r["pair"])
    if pairs:
        lines.append("")
        lines.append("{:<12} {:>14} {:>14} {:>16}".format("pair", "max stable A",
                                                          "first damped A", "first sustained A"))
        for pr in pairs:
            rs = [r for r in pts if r.get("pair") == pr]
            stable = None
            for r in rs:
                if r.get("class") != "stable":
                    break
                stable = r["iq_target"]
            damped = next((r["iq_target"] for r in rs if r.get("class") == "damped"), None)
            sust = next((r["iq_target"] for r in rs if r.get("class") == "sustained"), None)
            lines.append("{:<12} {:>14} {:>14} {:>16}".format(pr, fmt(stable, 1), fmt(damped, 1),
                                                              fmt(sust, 1)))
    return lines


def main_blocked(a):
    try:
        iqs = parse_iq_list(a.iq, LADDER_IQ)
        pairs = parse_pairs(a.pairs)
        mode = "proof" if a.proof else "ladder"
        pts = blocked_plan(mode, pairs, iqs, with_current=a.with_current and not a.proof)
    except ValueError as e:
        print("!! " + str(e))
        return 2
    kt_eff = left_cam_kt_eff()
    print("mit_bench phase B ({})  channel {} id {}{}".format(
        "STOP PROOF LOAD" if a.proof else "ladder", a.channel, a.id, "  [MOCK]" if a.mock else ""))
    print_blocked_plan(pts, kt_eff, a.contact_mm)
    if a.dry_run:
        print("dry run: bus not opened")
        return 0
    if not a.yes:
        print("\nCheck: tibia UNLINKED, cam against a RIGID stop fixed to the frame, robot body "
              "fixed, daemon stopped, other drives LIMP, battery 50-51 V, charger off, E-STOP in "
              "reach, phone RECORDING. No Write in the CubeMars tool while this runs.")
        try:
            if input("Type 'go' to open the bus: ").strip().lower() != "go":
                print("not started")
                return 1
        except EOFError:
            return 1
    tag = "proof" if a.proof else "ladder"
    out = a.out or "mit_bench_{}_B{}_{}{}.npz".format(
        a.id, tag, time.strftime("%Y%m%d_%H%M%S"), "_" + a.tag if a.tag else "")
    bus = canio.open_buses(a.interface, [a.channel], mock=a.mock)[a.channel]
    bench = BlockedBench(bus, a.id, pts, mode=mode, operator=Operator(auto=a.yes),
                         contact_mm=a.contact_mm, stop_move_deg=a.stop_move_deg, kt_eff=kt_eff,
                         beep=not a.no_beep)
    bench.extra_meta = {"tag": a.tag}
    try:
        bench.run()
    finally:
        try:
            bench._fill_metrics()
            bench.extra_meta["tag"] = a.tag
            bench.save(out)
            print("\nsaved {}  ({} frames)".format(out, len(bench.rows)))
        finally:
            bus.shutdown()
    print("")
    for line in blocked_summary_lines(bench.table):
        print(line)
    if bench.stop_reason:
        print("\nSTOPPED: {}".format(bench.stop_reason))
    return 0 if not bench.stop_reason else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--channel", default="can1")
    ap.add_argument("--id", type=int, default=105)
    ap.add_argument("--interface", default="socketcan")
    ap.add_argument("--phase", default="A", choices=["A", "B"])
    ap.add_argument("--steps", default=None, help="comma list of step ids or prefixes (A2,A3b)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and exit, bus untouched")
    ap.add_argument("--mock", action="store_true", help="canio MockBus (offline)")
    ap.add_argument("--yes", action="store_true", help="do not ask for the go")
    ap.add_argument("--out", default=None, help="session .npz (default mit_bench_<id>_<ts>.npz)")
    ap.add_argument("--no-beep", action="store_true")
    ap.add_argument("--hold", action="store_true",
                    help="one MIT hold at the measured position (no SYNC, no plan)")
    ap.add_argument("--kp", type=float, default=None, help="--hold: kp, N*m/rad (<= 200)")
    ap.add_argument("--kd", type=float, default=None, help="--hold: kd, N*m*s/rad (<= 5)")
    ap.add_argument("--seconds", type=float, default=HOLD_DEFAULT_S,
                    help="--hold: duration cap, s (default {:g}, max {:g})".format(
                        HOLD_DEFAULT_S, HOLD_MAX_S))
    ap.add_argument("--no-runaway", action="store_true",
                    help="--hold: runaway detector off (current/speed/temp limits stay)")
    ap.add_argument("--tag", default="", help="free text kept in the .npz meta and its name "
                    "(e.g. gains_quarter)")
    ap.add_argument("--proof", action="store_true",
                    help="phase B: stop proof load (kp_MIT 50 / kd_MIT 0.5, Iq 2 -> 12 A, one "
                    "operator OK per level)")
    ap.add_argument("--iq", default=None, help="phase B: comma list of Iq, A (max {:g})".format(
        BLOCKED_IQ_MAX))
    ap.add_argument("--pairs", default=None,
                    help="phase B ladder: kp_MIT/kd_MIT list, e.g. 50/1,50/5 (default 50/1,50/5,"
                    "200/1,200/5)")
    ap.add_argument("--with-current", action="store_true",
                    help="phase B ladder: then SET_CURRENT at the same Iq into the stop")
    ap.add_argument("--contact-mm", type=float, default=None,
                    help="phase B: distance axis -> stop contact, mm (force estimates only)")
    ap.add_argument("--stop-move-deg", type=float, default=BLOCKED_STOP_MOVE_DEG,
                    help="phase B: abort if the cam leaves the stop by more than this (deg)")
    a = ap.parse_args(argv)

    if a.hold:
        return main_hold(a)
    if a.phase == "B":
        return main_blocked(a)

    try:
        steps = select_steps(PHASE_A, a.steps)
    except ValueError as e:
        print("!! " + str(e))
        return 2
    print("mit_bench phase {}  channel {} id {}{}".format(
        a.phase, a.channel, a.id, "  [MOCK]" if a.mock else ""))
    print("SYNC (always first): {}".format(SYNC_STEP["what"]))
    print_plan(steps)
    if a.dry_run:
        print("dry run: bus not opened")
        return 0
    if not a.yes:
        print("\nCheck: cam NOT linked to the leg, daemon stopped, battery 50-51 V, charger off, "
              "E-STOP in reach, phone RECORDING 20 cm from the cam.")
        try:
            if input("Type 'go' to start: ").strip().lower() != "go":
                print("not started")
                return 1
        except EOFError:
            return 1
    out = a.out or "mit_bench_{}_{}.npz".format(a.id, time.strftime("%Y%m%d_%H%M%S"))
    bus = canio.open_buses(a.interface, [a.channel], mock=a.mock)[a.channel]
    bench = Bench(bus, a.id, steps, beep=not a.no_beep)
    try:
        bench.run()
    finally:
        try:
            bench._fill_metrics()
            bench.save(out)
            print("\nsaved {}  ({} frames)".format(out, len(bench.rows)))
        finally:
            bus.shutdown()
    print("")
    for line in summary_lines(bench.table):
        print(line)
    if bench.stop_reason:
        print("\nSTOPPED: {}".format(bench.stop_reason))
    print("tx frames: {}   foreign command frames: {}".format(bench.tx, bench.foreign))
    return 0 if not bench.stop_reason else 1


def main_hold(a):
    if a.kp is None or a.kd is None:
        print("!! --hold needs --kp and --kd")
        return 2
    if not (0.0 <= a.kp <= KP_LIMIT and 0.0 <= a.kd <= KD_LIMIT):
        print("!! kp {:g} kd {:g} outside 0..{:g} / 0..{:g}".format(a.kp, a.kd, KP_LIMIT, KD_LIMIT))
        return 2
    try:
        step = hold_step(a.kp, a.kd, a.seconds, runaway=not a.no_runaway)
    except ValueError as e:
        print("!! " + str(e))
        return 2
    print("mit_bench HOLD  channel {} id {}{}".format(a.channel, a.id,
                                                      "  [MOCK]" if a.mock else ""))
    print_plan([step])
    if a.dry_run:
        print("dry run: bus not opened")
        return 0
    if not a.yes:
        print("\nCheck: cam NOT linked to the leg, daemon stopped, E-STOP in reach. "
              "Do not Write gains in the CubeMars tool while the hold runs.")
        try:
            if input("Type 'go' to start: ").strip().lower() != "go":
                print("not started")
                return 1
        except EOFError:
            return 1
    out = a.out or "mit_hold_{}_kp{:g}_kd{:g}_{}.npz".format(
        a.id, a.kp, a.kd, time.strftime("%Y%m%d_%H%M%S"))
    bus = canio.open_buses(a.interface, [a.channel], mock=a.mock)[a.channel]
    bench = Bench(bus, a.id, [step], beep=not a.no_beep, sync=False)
    try:
        bench.run()
    finally:
        try:
            bench._fill_metrics()
            bench.save(out)
            print("\nsaved {}  ({} frames)".format(out, len(bench.rows)))
        finally:
            bus.shutdown()
    print("")
    for line in summary_lines(bench.table):
        print(line)
    if bench.stop_reason:
        print("\nSTOPPED: {}".format(bench.stop_reason))
    return 0 if not bench.stop_reason else 1


if __name__ == "__main__":
    sys.exit(main())
