"""Figure of the 2026-12-09 ground runs of STAND-08: torso pitch, stiffness, cam torque.
Run from anywhere: python make_figure.py"""
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
RUNS = [("111705", "S3", "#257de0"), ("113818", "S4", "#f47230"), ("113942", "S5", "#00b894"),
        ("114044", "S6", "#f2a600"), ("114118", "S7", "#ee7fac")]


def load(stamp):
    d = np.load(glob.glob(os.path.join(HERE, "policyrun_20260823_" + stamp + "*.npz"))[0])["data"]
    g = d[:, 31:34] / np.linalg.norm(d[:, 31:34], axis=1)[:, None]
    return d[:, 0], np.degrees(np.arcsin(g[:, 0])), d


plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID})
fig, ax = plt.subplots(3, 1, figsize=(9, 9.6), sharex=True,
                       gridspec_kw={"height_ratios": [1.3, 1, 1]})
for stamp, name, c in RUNS:
    t, pitch, d = load(stamp)
    ax[0].plot(t, pitch, color=c, lw=2, label=name)
    ax[0].annotate(name, (t[-1], pitch[-1]), xytext=(6, 0), textcoords="offset points", va="center")
    if t[-1] > 5:
        ax[2].plot(t, np.abs(d[:, 14]), color=c, lw=1.6, label=name + " gauche")
        ax[2].plot(t, np.abs(d[:, 17]), color=c, lw=1.2, ls=(0, (4, 2)), label=name + " droite")
ax[0].set_title("Tangage du torse au sol (négatif = en arrière) ; S3 et S4 coupés par la garde de rythme",
                loc="left", fontsize=10.5)
ax[0].set_ylabel("degrés")
t, _, d = load("114044")
for col, name, c in ((45, "cuisse gauche", "#257de0"), (44, "came gauche", "#f47230"),
                     (43, "abduction gauche", "#00b894")):
    ax[1].plot(t, d[:, col], color=c, lw=2, label=name)
ax[1].axhline(125, color=MUTED, lw=1, ls=":")
ax[1].annotate("plancher 125", (5.2, 125), xytext=(0, -13), textcoords="offset points", color=MUTED)
ax[1].set_title("Raideur demandée par la politique, run S6 (jambe gauche)", loc="left", fontsize=10.5)
ax[1].set_ylabel("kp, N·m/rad")
ax[2].set_title("Couple des cames, valeur absolue (trait plein = gauche, tirets = droite)",
                loc="left", fontsize=10.5)
ax[2].set_ylabel("N·m")
ax[2].set_xlabel("temps depuis le départ de la politique, s")
for a in ax:
    a.grid(color=GRID, lw=0.8)
    a.set_axisbelow(True)
    for s in ("top", "right"):
        a.spines[s].set_visible(False)
    a.set_xlim(0, 10.6)
ax[0].legend(ncol=5, frameon=False, loc="lower right", bbox_to_anchor=(0.95, 0))
ax[1].legend(frameon=False, loc="upper right")
ax[2].legend(ncol=3, frameon=False, loc="upper left", fontsize=9)
ax[2].set_ylim(0, 42)
fig.tight_layout()
fig.savefig(os.path.join(HERE, "fig_runs_stand08_sol.png"), dpi=130)
