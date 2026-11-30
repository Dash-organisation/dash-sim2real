#!/usr/bin/env python3
"""Figures and numbers for DASH01_journal_2026-11-30.md (free-cam MIT holds vs current-loop gains).

    python3 docs/sim2real/Logs/DASH01_banc_courant_2026-11-30/make_figures.py

Reads the five mit_hold_105_*.npz next to this file (mit_bench.py --hold, kp_MIT 50, kd_MIT 1) and
writes fig_holds_iq.png (Iq over time, one panel per current-loop setting) and fig_raideur.png
(Iq against the position error, quasi-static frames). Prints the table used in the journal.
File names carry the Pi's wrong clock (2026-08-22); only the HHMMSS part matters.
"""
import json
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
KP_MIT = 50.0
KT_EFF = 1.85            # N*m/A, deploy_map Kt x 0.85 (journal 2026-11-25 §7.3)

# HHMMSS -> (label, current-loop setting, pressed?)
RUNS = [
    ("182751", "origine, sans appui", "origine", False),
    ("182856", "÷ 2 (essai 1)", "div2", True),
    ("182957", "× 1,5", "x1p5", True),
    ("183043", "÷ 2 (essai 2)", "div2", True),
    ("183455", "origine, avec appui", "origine", True),
]
COLOR = {"origine": "#257de0", "x1p5": "#f47230", "div2": "#00b894"}
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e7e7e7"


def load(hhmmss):
    f = next(os.path.join(HERE, n) for n in os.listdir(HERE)
             if n.startswith("mit_hold_105_") and n.endswith(hhmmss + ".npz"))
    z = np.load(f)
    F = z["frames"]
    meta = json.loads(str(z["meta_json"]))
    tab = json.loads(str(z["steps_json"]))
    c = {n: i for i, n in enumerate(meta["columns"])}
    m = (F[:, c["step"]] == 0) & (F[:, c["sub"]] >= 0)          # the hold itself
    H = F[m]
    t = H[:, c["t"]] - H[0, c["t"]]
    pos = H[:, c["pos_deg"]]
    err = np.radians(tab[0]["pos0_deg"] - pos)
    spd = H[:, c["spd_erpm"]] / meta["erpm_per_rads"]
    return dict(file=os.path.basename(f), t=t, pos=pos, err=err, spd=spd, iq=H[:, c["cur_A"]],
                temp=H[:, c["temp_C"]], outcome=tab[0]["outcome"])


def before_runaway(d, i_runaway=8.0, margin_s=0.1):
    """Frames before the first |Iq| > i_runaway (minus a margin): the static law only."""
    hit = np.where(np.abs(d["iq"]) > i_runaway)[0]
    if not len(hit):
        return np.ones(len(d["t"]), bool)
    return d["t"] < d["t"][hit[0]] - margin_s


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def main():
    data = {k: load(k) for k, *_ in RUNS}

    # ---- table
    print("{:<8} {:<22} {:>6} {:>8} {:>9} {:>10} {:>8}  {}".format(
        "run", "gains courant", "dur_s", "Iq_max", "err_max°", "pente A/rad", "T °C", "issue"))
    for k, lab, _g, _p in RUNS:
        d = data[k]
        q = (np.abs(d["spd"]) < 0.02) & (np.abs(np.degrees(d["err"])) > 0.5) & before_runaway(d)
        slope = np.polyfit(d["err"][q], d["iq"][q], 1)[0] if q.sum() > 50 else float("nan")
        print("{:<8} {:<22} {:>6.1f} {:>8.2f} {:>9.1f} {:>10.1f} {:>4.0f}-{:<3.0f}  {}".format(
            k, lab, d["t"][-1], np.abs(d["iq"]).max(), np.degrees(np.abs(d["err"]).max()), slope,
            d["temp"].min(), d["temp"].max(), d["outcome"]))

    # ---- figure 1: Iq over time, one panel per pressed run, shared y
    pressed = [r for r in RUNS if r[3]]
    order = ["183455", "182957", "182856", "183043"]                   # origine, x1.5, /2, /2
    pressed = sorted(pressed, key=lambda r: order.index(r[0]))
    fig, axes = plt.subplots(len(pressed), 1, figsize=(7.0, 7.2), sharey=True)
    for ax, (k, lab, g, _p) in zip(axes, pressed):
        d = data[k]
        ax.plot(d["t"], d["iq"], color=COLOR[g], linewidth=1.0)
        ax.axhline(15.0, color=INK2, linewidth=0.8, linestyle=(0, (4, 3)))
        ax.axhline(-15.0, color=INK2, linewidth=0.8, linestyle=(0, (4, 3)))
        ax.set_ylim(-17, 17)
        ax.set_xlim(0, max(10.0, d["t"][-1]))
        ax.set_title("Kp_I / Ki_I {} — I_max {:.1f} A, {}".format(
            lab, np.abs(d["iq"]).max(), d["outcome"]), loc="left", fontsize=9, color=INK)
        ax.set_ylabel("Iq (A)", fontsize=8, color=INK2)
        style(ax)
    axes[0].text(0.2, 15.6, "garde 15 A", fontsize=7, color=INK2, va="bottom")
    axes[-1].set_xlabel("temps depuis le début du hold (s)", fontsize=8, color=INK2)
    fig.suptitle("Hold MIT kp_MIT 50 / kd_MIT 1, came libre, appui à la main",
                 fontsize=10, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "fig_holds_iq.png"), dpi=160, facecolor="white")
    plt.close(fig)

    # ---- figure 2: Iq vs error, quasi-static frames, all pressed runs
    fig, ax = plt.subplots(figsize=(6.0, 4.4))
    seen = set()
    for k, lab, g, _p in sorted(pressed, key=lambda r: r[2] == "origine"):   # origine on top
        d = data[k]
        q = (np.abs(d["spd"]) < 0.02) & before_runaway(d)
        name = {"origine": "Kp_I / Ki_I origine", "x1p5": "Kp_I / Ki_I × 1,5",
                "div2": "Kp_I / Ki_I ÷ 2"}[g]
        ax.scatter(np.degrees(d["err"][q]), d["iq"][q], s=8, color=COLOR[g], alpha=0.5,
                   linewidths=0, label=None if name in seen else name)
        seen.add(name)
    e = np.linspace(-7, 7, 2)
    ax.plot(e, KP_MIT * np.radians(e), color=INK, linewidth=1.5)
    ax.plot(e, KP_MIT / KT_EFF * np.radians(e), color=INK2, linewidth=1.2,
            linestyle=(0, (4, 3)))
    ax.text(6.9, KP_MIT * np.radians(6.9), " Iq = kp_MIT·écart\n (kp_MIT lu en A/rad)",
            fontsize=8, color=INK, va="center", ha="left")
    ax.text(6.9, KP_MIT / KT_EFF * np.radians(6.9), " Iq = kp_MIT·écart / Kt\n (kp_MIT en N·m/rad)",
            fontsize=8, color=INK2, va="center", ha="left")
    ax.set_xlim(-7, 11.5)
    ax.set_xlabel("écart cible − position (°, sortie)", fontsize=8, color=INK2)
    ax.set_ylabel("Iq mesuré (A)", fontsize=8, color=INK2)
    ax.set_title("Raideur statique en MIT, kp_MIT = 50 (trames à vitesse ≈ 0)",
                 loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "fig_raideur.png"), dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
