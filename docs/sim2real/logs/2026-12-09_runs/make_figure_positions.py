"""Joint positions vs time for the last three ground runs of STAND-08 (S5-S7, 2026-12-09).
Solid = measured position (pos6), dotted = policy target (target6). Top panel: torso pitch.
Run from anywhere: python make_figure_positions.py"""
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
RUNS = [("113942", "S5", "#00b894"), ("114044", "S6", "#f2a600"), ("114118", "S7", "#ee7fac")]
# columns: t | pos6 | vel6 | tau6 | amps6 | temp6 | grav3 | gyro3 | target6 | ...
# six-vectors in MODEL order: hip_roll_L, cam_L, thigh_L, hip_roll_R, cam_R, thigh_R
POS0, TGT0, GRAV0 = 1, 37, 31
JOINTS = [("abduction", 0, 3), ("came", 1, 4), ("cuisse", 2, 5)]


def load(stamp):
    d = np.load(glob.glob(os.path.join(HERE, "policyrun_20260823_" + stamp + "*.npz"))[0])["data"]
    g = d[:, GRAV0:GRAV0 + 3] / np.linalg.norm(d[:, GRAV0:GRAV0 + 3], axis=1)[:, None]
    return d[:, 0], np.degrees(np.arcsin(g[:, 0])), d


plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID})
fig = plt.figure(figsize=(11, 11))
gs = fig.add_gridspec(4, 2, height_ratios=[1.2, 1, 1, 1])
ax_p = fig.add_subplot(gs[0, :])
ax = [[fig.add_subplot(gs[r + 1, c], sharex=ax_p) for c in range(2)] for r in range(3)]

data = {name: load(stamp) for stamp, name, _ in RUNS}
for stamp, name, c in RUNS:
    t, pitch, d = data[name]
    ax_p.plot(t, pitch, color=c, lw=2, label=name)
    ax_p.annotate(f"{name}  {pitch[-1]:+.1f}°", (t[-1], pitch[-1]), xytext=(6, 0),
                  textcoords="offset points", va="center", color=c)
    for r, (jname, iL, iR) in enumerate(JOINTS):
        for col, i in enumerate((iL, iR)):
            a = ax[r][col]
            a.plot(t, np.degrees(d[:, POS0 + i]), color=c, lw=1.8, label=name)
            a.plot(t, np.degrees(d[:, TGT0 + i]), color=c, lw=1, ls=":", alpha=0.8)

ax_p.set_title("Tangage du torse, asin(grav_x) (négatif = en arrière)", loc="left", fontsize=10.5)
ax_p.set_ylabel("degrés")
ax_p.legend(ncol=3, frameon=False, loc="lower left")
for r, (jname, _, _) in enumerate(JOINTS):
    for col, side in enumerate(("gauche", "droite")):
        a = ax[r][col]
        a.set_title(f"{jname} {side}", loc="left", fontsize=10.5)
        if col == 0:
            a.set_ylabel("position, degrés")
for col in range(2):
    ax[2][col].set_xlabel("temps depuis le départ de la politique, s")
for a in [ax_p] + [x for row in ax for x in row]:
    a.grid(color=GRID, lw=0.8)
    a.set_axisbelow(True)
    for s in ("top", "right"):
        a.spines[s].set_visible(False)
    a.set_xlim(0, 11.3)
ax[0][1].plot([], [], color=MUTED, lw=1.8, label="mesure (pos6)")
ax[0][1].plot([], [], color=MUTED, lw=1, ls=":", label="consigne (target6)")
ax[0][1].legend(frameon=False, loc="upper right", fontsize=9)
fig.suptitle("STAND-08 au sol, 09/12/2026 : positions articulaires des runs S5, S6, S7 (10 s chacun)",
             x=0.01, ha="left", fontsize=12)
fig.tight_layout()
fig.savefig(os.path.join(HERE, "fig_positions_S5-S7.png"), dpi=130)
print("ok")
