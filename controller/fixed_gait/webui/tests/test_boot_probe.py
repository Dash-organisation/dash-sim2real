"""tools/boot_probe.py and tools/boot_probe_analyze.py, offline.

The probe must decode the servo status frame exactly like canio (raw drive degrees), refuse a bus
somebody else is commanding, and send nothing but SET_CURRENT 0. The analysis must tell an
output-absolute encoder from a single-turn rotor encoder (45 deg sectors on the AKE90-8).
"""
import csv
import os
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import boot_probe as P                                                 # noqa: E402
import boot_probe_analyze as A                                         # noqa: E402

canio = P.canio


class _Frame:
    def __init__(self, arb, data, ext=True):
        self.arbitration_id = arb
        self.data = bytes(data)
        self.is_extended_id = ext


def status_bytes(pos_deg, spd_erpm=0.0, cur_a=0.0, temp_c=31, err=0):
    return (struct.pack(">h", int(round(pos_deg * 10))) + struct.pack(">h", int(spd_erpm / 10))
            + struct.pack(">h", int(round(cur_a * 100))) + struct.pack(">b", temp_c)
            + bytes([err]))


# ------------------------------------------------------------------ frame decoding
def test_status_frame_decodes_raw_degrees():
    f = _Frame((0x29 << 8) | 105, status_bytes(-123.4, 120.0, 0.37, 41, 0))
    kind, cid, st = P.classify(f)
    assert (kind, cid) == ("status", 105)
    assert st["pos"] == pytest.approx(-123.4)
    assert st["spd"] == pytest.approx(120.0)
    assert st["cur"] == pytest.approx(0.37)
    assert st["temp"] == 41 and st["err"] == 0


def test_int16_extremes_and_error_byte():
    _, _, st = P.classify(_Frame((0x29 << 8) | 104, struct.pack(">h", -32768) + bytes(5) + b"\x07"))
    assert st["pos"] == pytest.approx(-3276.8) and st["err"] == 7
    _, _, st = P.classify(_Frame((0x29 << 8) | 104, struct.pack(">h", 32767) + bytes(6)))
    assert st["pos"] == pytest.approx(3276.7)


@pytest.mark.parametrize("cmd", [1, 4, 5, 8])
def test_commands_are_foreign(cmd):
    assert P.classify(_Frame((cmd << 8) | 105, bytes(8))) == ("foreign", cmd)


def test_ignored_frames():
    assert P.classify(None) is None
    assert P.classify(_Frame(0x105, status_bytes(1.0), ext=False)) is None
    assert P.classify(_Frame((0x29 << 8) | 105, b"\x00\x01")) is None


# ------------------------------------------------------------------ summary
def test_summarize_median_std_and_last_error():
    s = [{"pos": p, "spd": 0.0, "cur": 0.0, "temp": 30, "err": e}
         for p, e in ((10.0, 0), (10.1, 3), (10.2, 0), (50.0, 0), (10.1, 0))]
    out = P.summarize(s)
    assert out["pos_raw_deg"] == pytest.approx(10.1)
    assert out["n_samples"] == 5 and out["error_code"] == 3 and out["temp_c"] == 30
    assert P.summarize([])["n_samples"] == 0
    assert P.flags(P.summarize([])) == ["MISSING: no status frame"]


def test_motor_table_matches_paths():
    m = {j: (bus, cid, model) for j, bus, cid, model, _g in P.motors()}
    assert m["right.abd"] == ("can0", 104, "AK60-39")
    assert m["left.cam"] == ("can1", 105, "AKE90-8")
    assert m["left.thigh"] == ("can1", 106, "AKE90-8")
    assert len(m) == 6


# ------------------------------------------------------------------ guards
def test_other_can_programs():
    procs = {10: "python robot/fixed_gait/webui/server.py --port 8081",
             11: "python tools/boot_probe.py --label x", 12: "vim notes.md",
             13: "python3 tools/mit_bench.py --channel can1"}
    assert sorted(p for p, _ in P.other_can_programs(procs, own_pid=11)) == [10, 13]


class _RecordingBus:
    """Wraps a MockBus and records every frame sent."""

    def __init__(self, inner, inject=None):
        self.inner, self.channel, self.sent, self.inject = inner, inner.channel, [], inject

    def send(self, msg):
        self.sent.append((msg.arbitration_id, bytes(msg.data)))
        self.inner.send(msg)

    def recv(self, timeout=0.0):
        if self.inject:
            return self.inject.pop(0)
        return self.inner.recv(timeout)

    def shutdown(self):
        pass


def test_listen_sends_nothing_and_counts_foreign():
    b = _RecordingBus(canio.MockBus("can0", seed=1),
                      inject=[_Frame((4 << 8) | 105, bytes(8))])
    foreign, status = P.listen({"can0": b}, 0.1)
    assert foreign["can0"] == 1 and status["can0"] > 0
    assert b.sent == []


def test_probe_sends_only_set_current_zero_and_reads_all_six():
    buses = {ch: _RecordingBus(canio.MockBus(ch, seed=3)) for ch in ("can0", "can1")}
    samples, foreign, fail = P.probe(buses, duration_s=0.3, rate_hz=50.0)
    assert fail == 0 and not any(foreign.values())
    for ch, b in buses.items():
        assert b.sent, ch
        for arb, data in b.sent:
            assert (arb >> 8) == canio.CAN_PACKET_SET_CURRENT
            assert data == struct.pack(">i", 0)
            assert arb & 0xFF in (104, 105, 106)
    assert all(len(v) > 5 for v in samples.values()) and len(samples) == 6


def test_mock_run_appends_csv(tmp_path):
    path = str(tmp_path / "bp.csv")
    for label in ("A1", "A2"):
        P.main(["--mock", "--label", label, "--csv", path, "--duration", "0.3"])
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 12
    assert set(rows[0]) == set(P.CSV_COLUMNS)
    assert {r["label"] for r in rows} == {"A1", "A2"}
    assert all(int(r["n_samples"]) > 0 for r in rows)


# ------------------------------------------------------------------ analysis
def test_wrap():
    assert A.wrap_deg(60, 45) == pytest.approx(15)
    assert A.wrap_deg(-30, 45) == pytest.approx(15)
    assert A.wrap_deg(30, 45) == pytest.approx(-15)
    assert -22.5 <= A.wrap_deg(1234.5, 45) < 22.5


@pytest.mark.parametrize("delta,expect", [
    (60.0, "output-absolute"), (-60.1, "output-absolute"),
    (15.0, "rotor-sector"), (-30.0, "rotor-sector"), (-15.2, "rotor-sector"), (30.0, "rotor-sector"),
    (5.0, "unexplained")])
def test_verdict_c_on_ake90(delta, expect):
    assert A.verdict(delta, 60.0, 8.0, pos_after_deg=100.0)[0] == expect


def test_verdict_boot_at_zero():
    assert A.verdict(-37.2, 10.0, 8.0, pos_after_deg=0.0)[0] == "boot-at-zero"


def test_repeatability():
    assert A.repeatability([12.3, 12.4, 12.2, 12.5])["ok"] is True
    r = A.repeatability([12.3, 12.6])
    assert r["ok"] is False and r["max_dev_deg"] == pytest.approx(0.3)
    assert A.repeatability([0.0, 0.0, 0.0])["all_zero"] is True
    assert A.repeatability([1.0, None])["ok"] is False


def test_analyze_end_to_end(tmp_path, capsys):
    path = str(tmp_path / "bp.csv")
    base = {"right.abd": 3.0, "right.cam": 40.0, "right.thigh": -7.0,
            "left.abd": 1.0, "left.cam": 12.0, "left.thigh": 5.0}

    def write(label, pos):
        P.append_csv(path, [dict(r, pos_raw_deg=pos[r["joint"]]) for r in P.csv_rows(
            label, {j: P.summarize([{"pos": 0, "spd": 0, "cur": 0, "temp": 30, "err": 0}])
                    for j in base})])

    write("A1", base)
    write("A2", {j: v + 0.1 for j, v in base.items()})
    write("C", dict(base, **{"right.cam": 40.0 - 30.0}))   # +60 on a rotor-sector drive: -30
    assert A.main(["--csv", path, "--repeat", "A1", "A2", "--trial", "C:60:right.cam"]) == 0
    out = capsys.readouterr().out
    assert "rotor-sector" in out and "PASS" in out
