"""Build the semester report timeline and the December STAND-06 hardware plot."""

import argparse
from datetime import date
import io
import json
from pathlib import Path
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
HW_REV = "a6b6e11862029ddd0f978d1d3fec240fa6263c94"
HW_DIR = "docs/sim2real/Logs/DASH01_runs_2026-12-06"


def timeline(folder):
    phases = [
        ("Locomotion simulation", "2026-10-02", "2026-10-12", "STOP", "#297099"),
        ("Locomotion simulation", "2026-10-14", "2026-10-20", "GAIT / SPEED / WALK", "#297099"),
        ("Locomotion simulation", "2026-10-25", "2026-10-28", "CLEARANCE", "#297099"),
        ("Standing simulation", "2026-11-09", "2026-11-12", "STAND-03/04/05", "#287c64"),
        ("Standing simulation", "2026-11-22", "2026-11-24", "QUIET / push screen", "#287c64"),
        ("Standing simulation", "2026-12-01", "2026-12-03", "STAND-06/07", "#287c64"),
        ("Standing simulation", "2026-12-07", "2026-12-10", "STAND-08", "#287c64"),
        ("Robot and twin", "2026-11-17", "2026-11-21", "First policy runs", "#aa631e"),
        ("Robot and twin", "2026-11-24", "2026-12-01", "Drive bench / measured twin", "#aa631e"),
        ("Robot and twin", "2026-12-02", "2026-12-07", "STAND-06 trials", "#aa631e"),
    ]
    # Use staggered label rows so adjacent December phases remain readable.
    offsets = [(0.21, 0), (-0.25, 0), (0.21, 0), (0.21, 0), (-0.25, -1),
               (0.21, -1), (-0.25, 0), (0.21, -2.9), (-0.25, -1), (0.21, 1.3)]
    rows = {label: i for i, label in enumerate(("Robot and twin", "Standing simulation", "Locomotion simulation"))}
    fig, ax = plt.subplots(figsize=(10.7, 3.4), layout="constrained")
    for (stream, start, stop, label, colour), (height, shift) in zip(phases, offsets):
        xmin, xmax = mdates.date2num([date.fromisoformat(x) for x in (start, stop)])
        y = rows[stream]
        ax.barh(y, xmax - xmin, left=xmin, height=.17, color=colour)
        ax.text((xmin + xmax) / 2 + shift, y + height, label, color="#243348", fontsize=9,
                ha="center", va="center")
    ax.set_xlim(date(2026, 9, 28), date(2026, 12, 13))
    ax.set_ylim(-.55, 2.55)
    ax.set_yticks(list(rows.values()), list(rows))
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.set_xlabel("2026 · dated experiments and hardware sessions")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#dde4eb")
    ax.set_axisbelow(True)
    fig.savefig(folder / "development-timeline.pdf")
    plt.close(fig)


def hardware_plot(folder):
    cases = [
        ("R1", "093235", 2.54, "backward", "#246891", "-"),
        ("R3", "095216", 1.35, "forward-left", "#ac422b", "-"),
        ("R4", "095640", 2.50, "backward", "#246891", "--"),
        ("R5", "095810", 1.26, "forward-left", "#ac422b", "--"),
        ("R6", "100101", 2.11, "backward", "#246891", ":"),
    ]
    fig, axes = plt.subplots(3, 1, figsize=(8.2, 6.7), sharex=True, layout="constrained")
    for trial, timestamp, end, direction, colour, style in cases:
        path = f"{HW_DIR}/policyrun_20260823_{timestamp}_stand06_xshape_measured_fwd_best.npz"
        raw = subprocess.check_output(["git", "show", f"{HW_REV}:{path}"], cwd=ROOT)
        with np.load(io.BytesIO(raw), allow_pickle=False) as log:
            columns = json.loads(log["meta_json"].item())["columns"]
            prefix = "t | pos6 | vel6 | tau6 | amps6 | temp6 | grav3 | gyro3 | target6 | kp6 |"
            if not columns.startswith(prefix) or "hip_roll_L, cam_L, thigh_L" not in columns:
                raise ValueError(f"Unexpected telemetry format in {path}")
            table = log["data"]
        data = table[(table[:, 0] >= 0.) & (table[:, 0] <= end)]
        t = data[:, 0]
        y = (np.rad2deg(np.arcsin(np.clip(data[:, 31], -1., 1.))),
             data[:, 45], np.rad2deg(data[:, 3] - data[:, 39]))
        for ax, series in zip(axes, y):
            ax.plot(t, series, style, color=colour, linewidth=1.5, label=f"{trial} {direction}")
    axes[1].axhline(20, color="#4b5666", lw=.9, ls=":", label="20 N·m/rad floor")
    for ax, label in zip(axes, ("Logged torso pitch (°)", "Left-thigh Kp (N·m/rad)", "Left-thigh error (°)")):
        ax.set_ylabel(label)
        ax.grid(color="#dde4eb", alpha=.8)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].legend(loc="upper right", frameon=True, framealpha=.95, fontsize=9, ncol=2)
    axes[1].legend(handles=[axes[1].lines[-1]], loc="upper right", frameon=False, fontsize=9)
    axes[-1].set_xlabel("Time since policy engagement (s)")
    fig.savefig(folder / "stand06-hardware-runs.pdf")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "report/figures/semester-2026")
    args = parser.parse_args()
    for section in ("method", "hardware"):
        (args.out / section).mkdir(parents=True, exist_ok=True)
    timeline(args.out / "method")
    hardware_plot(args.out / "hardware")


if __name__ == "__main__":
    main()
