"""tools/mit_bench.py phase B (blocked cam): stop and side search, the Iq ladder by MIT target
offset, the proof load, SET_CURRENT points, every extra guard, offline.

A BlockedBus plays a drive whose cam rests against a rigid stop at STOP deg on the + side: a MIT
target beyond the stop gives Iq = kp x offset with the cam still (the law measured on 2026-11-30),
a target on the free side moves the cam there. Faults inject an oscillation, a damped burst after
the target kick, a stop that gives way, heat.
"""
import math
import os
import struct
import sys
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "tools")
REPO = os.path.dirname(os.path.dirname(TOOLS))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import mit_bench as B                                                  # noqa: E402

canio, mit = B.canio, B.mit
CID = 105
LIMP = bytes(mit.limp_payload())
STOP = 100.0


class _Frame:
    def __init__(self, arb, data):
        self.arbitration_id, self.data, self.is_extended_id = arb, data, True


class BlockedBus:
    """`stop_side` +1: the cam cannot go above STOP. stop=None: no stop at all (free cam).
    osc_from: (kp_min, kd_min, iq) -> from that static |Iq|, an alternating +-5 A rides on Iq.
    burst: after a target kick, a +-4 A alternating burst decaying over `burst` seconds.
    gives_at: from that |Iq| the stop gives way and the cam follows the target.
    temp: callable(now - t0) -> C."""
    channel = "fake"

    def __init__(self, stop=STOP, stop_side=1, osc_from=None, burst=None, gives_at=None,
                 temp=None, status_hz=200.0):
        self.stop, self.side = stop, stop_side
        self.osc_from, self.burst, self.gives_at, self.temp = osc_from, burst, gives_at, temp
        self.dt = 1.0 / status_hz
        self.t0 = time.monotonic()
        self.next_status = self.t0
        self.sent = []
        self.pos = STOP if stop is not None else STOP
        self.cmd = ("none", None)
        self.last_target = None
        self.burst_t = None
        self.gave = False
        self.k = 0

    def send(self, msg):
        cmd = (msg.arbitration_id >> 8) & 0xFF
        data = bytes(msg.data)
        self.sent.append((time.monotonic(), cmd, data))
        if cmd == 8:
            if data == LIMP:
                self.cmd = ("limp", None)
            else:
                u = mit.unpack(data)
                tgt = math.degrees(u["p_des"])
                if self.last_target is not None and \
                        self.side * (tgt - self.last_target) > 0.5 and self.cmd[0] == "mit":
                    self.burst_t = time.monotonic()
                self.last_target = tgt
                self.cmd = ("mit", (tgt, u["kp"], u["kd"]))
        elif cmd == 1:
            self.cmd = ("current", struct.unpack(">i", data)[0] / 1000.0)
            self.last_target = None

    def _clamp(self, p):
        if self.stop is None or self.gave:
            return p
        return min(p, self.stop) if self.side > 0 else max(p, self.stop)

    def _physics(self, now):
        kind, val = self.cmd
        cur = 0.0
        if kind == "mit":
            tgt, kp, kd = val
            self.pos = self._clamp(self.pos + 0.3 * (tgt - self.pos))   # fast first-order
            cur = kp * math.radians(tgt - self.pos)
            if self.gives_at is not None and abs(cur) >= self.gives_at:
                self.gave = True
            if self.osc_from and kp >= self.osc_from[0] - 0.1 and kd >= self.osc_from[1] - 0.01 \
                    and abs(cur) >= self.osc_from[2] - 0.05:
                self.k += 1
                cur += 5.0 if self.k % 2 else -5.0
            if self.burst and self.burst_t is not None:
                age = now - self.burst_t
                if age < self.burst:
                    self.k += 1
                    cur += (4.0 * (1.0 - age / self.burst)) * (1 if self.k % 2 else -1)
        elif kind == "current":
            cur = val
            push = cur * self.side
            if cur != 0.0 and (push < 0 or self.stop is None):
                self.pos += 0.05 if cur > 0 else -0.05          # free: the current turns the cam
            self.pos = self._clamp(self.pos)
        return cur

    def recv(self, timeout=0.0):
        now = time.monotonic()
        if now < self.next_status:
            wait = min(self.next_status - now, timeout or 0.0)
            if wait <= 0:
                return None
            time.sleep(wait)
            now = time.monotonic()
            if now < self.next_status:
                return None
        self.next_status += self.dt
        if self.next_status < now:
            self.next_status = now + self.dt
        cur = self._physics(now)
        temp = int(self.temp(now - self.t0)) if self.temp else 35
        data = (struct.pack(">h", int(round(self.pos * 10))) + struct.pack(">h", 0) +
                struct.pack(">h", int(round(cur * 100))) + struct.pack(">b", temp) + bytes([0]))
        return _Frame(0x2900 | CID, data)

    def shutdown(self):
        pass


class ScriptedOperator(B.Operator):
    def __init__(self, answers=None):
        super().__init__(auto=False, out=lambda *_: None)
        self.answers = list(answers or [])
        self.prompts = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        self._ans = self.answers.pop(0) if self.answers else ""


FAST_POINT = {"ramp_s": 0.1, "hold_s": 0.4, "kick_deg": 1.0, "kick_s": 0.05, "watch_s": 0.7,
              "rest_s": 0.05}
FAST_PROOF = {"ramp_s": 0.1, "hold_s": 0.3, "down_s": 0.1, "rest_s": 0.05}
FAST_CURRENT = {"ramp_s": 0.1, "hold_s": 0.3, "tap_at_s": 0.1, "down_s": 0.05, "rest_s": 0.05}


@pytest.fixture(autouse=True)
def fast_search(monkeypatch):
    monkeypatch.setattr(B, "SIDE_S", 0.4)


def bench_for(bus, points, mode="ladder", answers=None, **kw):
    lines = []
    op = ScriptedOperator(answers if answers is not None else ["", "go"] + [""] * 50)
    bench = B.BlockedBench(bus, CID, points, mode=mode, operator=op, kt_eff=1.85,
                           point_prof=FAST_POINT, proof_prof=FAST_PROOF,
                           current_prof=FAST_CURRENT, release_s=0.1, release_current_s=0.05,
                           pause_s=0.0, out=lines.append, beep=False, **kw)
    return bench, lines


def mit_targets(bus):
    return [math.degrees(mit.unpack(d)["p_des"]) for _, c, d in bus.sent if c == 8 and d != LIMP]


def is_cur0(f):
    return f[1] == 1 and struct.unpack(">i", f[2])[0] == 0


def points_of(table):
    return [r for r in table if "iq_target" in r]


# ------------------------------------------------------------------ the plan
def test_offset_is_iq_over_kp_and_bounded():
    assert B.offset_deg(12.0, 50.0) == pytest.approx(math.degrees(12.0 / 50.0))
    assert B.offset_deg(2.0, 200.0) == pytest.approx(0.573, abs=1e-3)
    with pytest.raises(ValueError):
        B.offset_deg(12.5, 50.0)                       # the stop's cap
    with pytest.raises(ValueError):
        B.offset_deg(12.0, 40.0)                       # 17.2 deg > 15 deg behind the stop
    with pytest.raises(ValueError):
        B.parse_iq_list("2,13", B.LADDER_IQ)
    assert B.parse_pairs("50/1,200/5") == [(50.0, 1.0), (200.0, 5.0)]
    with pytest.raises(ValueError):
        B.parse_pairs("250/1")


def test_plans():
    proof = B.blocked_plan("proof", B.LADDER_PAIRS, B.LADDER_IQ)
    assert [p["iq"] for p in proof] == list(B.LADDER_IQ)
    assert all(p["kp"] == B.PROOF_KP and p["kd"] == B.PROOF_KD for p in proof)
    ladder = B.blocked_plan("ladder", B.LADDER_PAIRS, B.LADDER_IQ, with_current=True)
    assert len(ladder) == 4 * 6 + 6
    assert max(p["iq"] for p in ladder) == B.BLOCKED_IQ_MAX
    assert ladder[-1]["kind"] == "current"


def test_kt_comes_from_the_deploy_map():
    assert B.left_cam_kt_eff() == pytest.approx(2.176 * 0.85, abs=1e-3)


# ------------------------------------------------------------------ stop and side
def test_stop_and_side_are_found():
    bus = BlockedBus()
    pts = B.blocked_plan("ladder", [(50.0, 1.0)], [2.0])
    bench, _ = bench_for(bus, pts)
    bench.run()
    assert bench.stop_reason is None
    assert bench.theta_stop == pytest.approx(STOP, abs=0.2)
    assert bench.side == 1 and bench.iq_sign == 1.0
    ids = [r["id"] for r in bench.table]
    assert ids[:4] == ["STOP", "SIDE+", "SIDE-", "SEAT"]


def test_stop_on_the_other_side():
    bus = BlockedBus(stop_side=-1)
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]))
    bench.run()
    assert bench.stop_reason is None and bench.side == -1 and bench.iq_sign == -1.0
    # every ladder target lies on the stop's side
    tg = mit_targets(bus)[-20:]
    assert all(t < bench.theta_stop for t in tg)


def test_no_stop_is_stop_not_found_and_nothing_else_runs():
    bus = BlockedBus(stop=None)
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0, 4.0]))
    bench.run()
    assert bench.stop_reason.startswith("stop_not_found")
    assert not points_of(bench.table)
    assert is_cur0(bus.sent[-1])


def test_operator_quits_at_the_stop():
    bus = BlockedBus()
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]), answers=["q"])
    bench.run()
    assert "quit" in bench.stop_reason
    assert not any(c == 8 and d != LIMP for _, c, d in bus.sent)


# ------------------------------------------------------------------ the ladder
def test_ladder_targets_and_measured_current():
    bus = BlockedBus()
    pts = B.blocked_plan("ladder", [(50.0, 1.0)], [2.0, 6.0])
    bench, _ = bench_for(bus, pts)
    table = bench.run()
    rows = points_of(table)
    assert [r["class"] for r in rows] == ["stable", "stable"]
    for r in rows:
        assert r["iq_meas"] == pytest.approx(r["iq_target"], rel=0.05)
        assert abs(r["deflection_deg"]) < 0.2
    # no target ever further behind the stop than offset + kick
    worst = max(t - bench.theta_stop for t in mit_targets(bus))
    assert worst <= B.offset_deg(6.0, 50.0) + 1.0 + 1e-3


def test_sustained_skips_the_rest_of_its_pair_only():
    bus = BlockedBus(osc_from=(50.0, 5.0, 4.0))
    pts = B.blocked_plan("ladder", [(50.0, 5.0), (50.0, 1.0)], [2.0, 4.0, 6.0])
    bench, _ = bench_for(bus, pts)
    table = bench.run()
    rows = {r["id"]: r for r in points_of(table)}
    assert rows["M50/5-2A"]["class"] == "stable"
    assert rows["M50/5-4A"]["class"] == "sustained"
    assert rows["M50/5-4A"]["outcome"] == "runaway"
    assert "M50/5-6A" not in rows                                  # skipped
    assert [rows["M50/1-{}A".format(i)]["class"] for i in (2, 4, 6)] == ["stable"] * 3
    assert bench.stop_reason is None


def test_a_damped_burst_after_the_kick_is_classified_damped():
    bus = BlockedBus(burst=0.25)
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [4.0]))
    table = bench.run()
    r = points_of(table)[0]
    assert r["class"] == "damped", r
    assert 0.15 < r["ext_s"] < 0.45


def test_the_stop_giving_way_stops_the_session_and_releases():
    bus = BlockedBus(gives_at=5.5)
    pts = B.blocked_plan("ladder", [(50.0, 1.0)], [2.0, 6.0, 8.0])
    bench, _ = bench_for(bus, pts)
    table = bench.run()
    rows = points_of(table)
    assert rows[-1]["outcome"] == "abort:stop_moved"
    assert "8A" not in rows[-1]["id"]
    assert bench.stop_reason.startswith("abort:stop_moved")
    assert is_cur0(bus.sent[-1])


def test_heat_pauses_then_stops():
    bus = BlockedBus(temp=lambda t: 52)
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]),
                         temp_wait_max_s=0.5)
    bench.run()
    assert bench.stop_reason.startswith("still 52 C")
    assert not points_of(bench.table)

    bus = BlockedBus(temp=lambda t: 56 if t > 0.1 else 35)
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]))
    bench.run()
    assert "abort:temp" in bench.stop_reason


def test_release_after_mit_ends_every_tick_with_current_zero():
    bus = BlockedBus()
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]))
    bench.run()
    last_mit = max(i for i, (_, c, d) in enumerate(bus.sent) if c == 8 and d != LIMP)
    tail = bus.sent[last_mit + 1:]
    assert tail[0][2] == LIMP and is_cur0(tail[1]) and tail[2][2] == LIMP and is_cur0(tail[3])
    assert is_cur0(bus.sent[-1])


# ------------------------------------------------------------------ the proof load
def test_proof_runs_every_level_at_kp50_kd05():
    bus = BlockedBus()
    pts = B.blocked_plan("proof", None, [2.0, 4.0])
    bench, lines = bench_for(bus, pts, mode="proof")
    table = bench.run()
    rows = points_of(table)
    assert [r["outcome"] for r in rows] == ["ok", "ok"]
    assert [round(r["iq_meas"]) for r in rows] == [2, 4]
    gains = {(round(mit.unpack(d)["kp"]), round(mit.unpack(d)["kd"], 1))
             for _, c, d in bus.sent if c == 8 and d != LIMP}
    assert (50, 0.5) in gains
    assert any("stop pushed in" in ln for ln in lines)


def test_proof_stops_when_the_operator_says_q():
    bus = BlockedBus()
    pts = B.blocked_plan("proof", None, [2.0, 4.0, 6.0])
    bench, _ = bench_for(bus, pts, mode="proof", answers=["", "go", "", "q"])
    table = bench.run()
    assert [r["id"] for r in points_of(table)] == ["P2A"]
    assert bench.stop_reason is None


def test_proof_stops_at_the_first_abnormal_level():
    bus = BlockedBus(osc_from=(50.0, 0.5, 4.0))
    pts = B.blocked_plan("proof", None, [2.0, 4.0, 6.0])
    bench, _ = bench_for(bus, pts, mode="proof")
    table = bench.run()
    rows = points_of(table)
    assert [r["id"] for r in rows] == ["P2A", "P4A"] and rows[-1]["outcome"] == "runaway"


# ------------------------------------------------------------------ SET_CURRENT points
def test_current_points_push_into_the_stop_and_stay_bounded():
    bus = BlockedBus(stop_side=-1)
    pts = [p for p in B.blocked_plan("ladder", [(50.0, 1.0)], [2.0, 4.0], with_current=True)
           if p["kind"] == "current"]
    bench, lines = bench_for(bus, pts)
    table = bench.run()
    rows = points_of(table)
    assert [r["outcome"] for r in rows] == ["ok", "ok"]
    amps = [struct.unpack(">i", d)[0] / 1000.0 for _, c, d in bus.sent if c == 1]
    assert min(amps) == pytest.approx(-4.0, abs=0.01)                # iq_sign -1, into the stop
    assert max(abs(a) for a in amps) <= B.BLOCKED_IQ_MAX
    assert any("TAP" in ln for ln in lines)


# ------------------------------------------------------------------ CLI
def test_cli_refuses_above_the_cap_and_dry_runs(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("bus opened")
    monkeypatch.setattr(canio, "open_buses", boom)
    assert B.main(["--phase", "B", "--iq", "4,13"]) == 2
    assert B.main(["--phase", "B", "--pairs", "40/1", "--iq", "12"]) == 2   # 17 deg offset
    assert B.main(["--phase", "B", "--proof", "--dry-run", "--contact-mm", "80"]) == 0
    out = capsys.readouterr().out
    assert "P12A" in out and "F@80mm" in out
    assert B.main(["--phase", "B", "--dry-run", "--with-current"]) == 0
    assert "C12A" in capsys.readouterr().out


def test_save_roundtrip(tmp_path):
    import json
    bus = BlockedBus()
    bench, _ = bench_for(bus, B.blocked_plan("ladder", [(50.0, 1.0)], [2.0]))
    bench.run()
    path = bench.save(str(tmp_path / "b.npz"))
    z = np.load(path)
    meta = json.loads(str(z["meta_json"]))
    assert meta["phase"] == "B" and meta["theta_stop_deg"] == pytest.approx(STOP, abs=0.2)
    steps = json.loads(str(z["steps_json"]))
    assert steps[-1]["class"] == "stable"


# ------------------------------------------------------------------ detector on real recordings
LOGS = os.path.join(REPO, "docs", "sim2real", "Logs")


def _replay(path, step_id=None):
    """Feed the recorded frames of one step through a fresh Guards; return trip time (s from the
    step's first frame) or None, and the time of the first |dIq| > 1 A."""
    import json
    if not os.path.exists(path):
        pytest.skip("recording not in this checkout: " + path)
    z = np.load(path)
    F = z["frames"]
    steps = json.loads(str(z["steps_json"]))
    k = next(i for i, r in enumerate(steps) if r["id"] == (step_id or steps[-1]["id"]))
    m = (F[:, 6] == k) & (F[:, 7] >= 0)
    H = F[m]
    g = B.Guards(B._step("R", "mit", "", [("x", 1.0, "")], kp=50.0, kd=1.0))
    g.v_lim = 1e9                                   # replaying Iq only
    trip = None
    for row in H:
        st = {"pos": 0.0, "spd": row[2], "cur": row[3], "temp": 30, "err": 0}
        if g.check(row[0], st) == "runaway":
            trip = row[0] - H[0, 0]
            break
    jumps = np.where(np.abs(np.diff(H[:, 3])) > 1.0)[0]
    onset = H[jumps[0] + 1, 0] - H[0, 0] if len(jumps) else None
    return trip, onset


def test_detector_catches_the_x1p5_oscillation_within_half_a_second():
    """2026-11-30, current-loop gains x1.5: 3.6 s of oscillation the old detector let through."""
    trip, onset = _replay(os.path.join(
        LOGS, "DASH01_banc_courant_2026-11-30", "mit_hold_105_kp50_kd1_20260822_182957.npz"))
    assert trip is not None and trip - onset < 0.5


def test_detector_catches_run2_a3b_within_one_second():
    """2026-11-25 run 2, A3b: audible ~3 s before the old detector cut it."""
    trip, onset = _replay(os.path.join(
        LOGS, "DASH01_banc_came_2026-11-25", "mit_bench_105_20260822_173124.npz"), "A3b")
    assert trip is not None and trip - onset < 1.0


def test_detector_stays_quiet_on_the_calm_holds():
    for name in ("mit_hold_105_kp50_kd1_20260822_182856.npz",
                 "mit_hold_105_kp50_kd1_20260822_183043.npz"):
        trip, _ = _replay(os.path.join(LOGS, "DASH01_banc_courant_2026-11-30", name))
        assert trip is None, name


# ------------------------------------------------------------------ the stability map (Mac side)
def test_stability_map_reads_ladder_and_proof_sessions(tmp_path):
    pytest.importorskip("matplotlib")
    sys.path.insert(0, os.path.join(REPO, "tools", "mit_bench"))
    import stability_map as SM
    paths = []
    for tag, bus, mode, pts in (
            ("gains_quarter", BlockedBus(), "ladder",
             B.blocked_plan("ladder", [(50.0, 5.0)], [2.0, 4.0])),
            ("gains_half", BlockedBus(osc_from=(50.0, 5.0, 4.0)), "ladder",
             B.blocked_plan("ladder", [(50.0, 5.0)], [2.0, 4.0, 6.0])),
            ("proof", BlockedBus(), "proof", B.blocked_plan("proof", None, [2.0, 4.0]))):
        bench, _ = bench_for(bus, pts, mode=mode)
        bench.run()
        bench.extra_meta["tag"] = tag
        paths.append(bench.save(str(tmp_path / (tag + ".npz"))))
    assert SM.main(paths + ["--out", str(tmp_path / "map")]) == 0
    md = (tmp_path / "map" / "stability_map.md").read_text()
    assert "| 50/5 | 4.0 | — | — |" in md          # quarter: stable up to 4 A
    assert "| 50/5 | 2.0 | — | 4.0 |" in md        # half: sustained at 4 A, 6 A skipped
    assert "P4A" in md
    for f in ("stability_map.png", "extinction.png", "proof.png"):
        assert (tmp_path / "map" / f).exists()
