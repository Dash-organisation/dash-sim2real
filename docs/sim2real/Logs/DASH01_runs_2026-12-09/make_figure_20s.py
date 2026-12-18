"""Figure of the 20 s attempts of STAND-08 (S8-S15, 2026-12-09): torso pitch, one panel per group.
S15 comes from the 20 Hz black box (its run log was lost with the power). Hand contact read on the videos.
Run from anywhere: python make_figure_20s.py"""
import csv
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
GROUPS = [("Personne ne touche le robot (S11 et S12 coupés par la garde de rythme)",
           [("120111", "S8", "#257de0"), ("120441", "S11", "#f47230"), ("120549", "S12", "#00b894")]),
          ("Tombe ou retenu à la main (S15 : boîte noire, le robot s'éteint)",
           [("120215", "S9", "#257de0"), ("120311", "S10", "#f47230"), ("121153", "S13", "#00b894"),
            ("121257", "S14", "#f2a600"), ("S15", "S15", "#ee7fac")])]


def load(stamp):
    if stamp == "S15":
        with open(os.path.join(HERE, "S15_blackbox_20Hz.csv")) as f:
            r = [(float(x["t_run"]), float(x["imu.pitch"])) for x in csv.DictReader(f)]
        a = np.array(r)
        return a[a[:, 0] >= 0].T
    d = np.load(glob.glob(os.path.join(HERE, "policyrun_20260823_" + stamp + "*.npz"))[0])["data"]
    g = d[:, 31:34] / np.linalg.norm(d[:, 31:34], axis=1)[:, None]
    return d[:, 0], np.degrees(np.arcsin(g[:, 0]))


plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID})
fig, ax = plt.subplots(2, 1, figsize=(9, 7.6), sharex=True, sharey=True)
for a, (title, runs) in zip(ax, GROUPS):
    for stamp, name, c in runs:
        t, p = load(stamp)
        a.plot(t, p, color=c, lw=1.8, label=name)
        a.annotate(name, (t[-1], p[-1]), xytext=(6, {"S11": 8, "S12": -8}.get(name, 0)),
                   textcoords="offset points", va="center")
    a.set_title(title, loc="left", fontsize=10.5)
    a.set_ylabel("tangage du torse, degrés")
    a.grid(color=GRID, lw=0.8)
    a.set_axisbelow(True)
    for s in ("top", "right"):
        a.spines[s].set_visible(False)
    a.legend(ncol=5, frameon=False, loc="upper center")
ax[0].set_xlim(0, 21)
ax[0].set_ylim(-16, 18)
ax[1].set_xlabel("temps depuis le départ de la politique, s (négatif = torse en arrière)")
fig.tight_layout()
fig.savefig(os.path.join(HERE, "fig_runs_stand08_20s.png"), dpi=130)
