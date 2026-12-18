"""STAND-08 with the cam gain floors at kp 125 / kd 0.2 (run A) and kp 200 / kd 1 (runs B, C), 2026-12-16.
Draws torso pitch and cam torque side by side and prints the numbers used in the journal.
Run from anywhere: python make_figure_kp125_kp200.py"""
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
RUNS = [("132533", "A : kp min 125, kd min 0,2", "#f47230"),
        ("135159", "B : kp min 200, kd min 1", "#257de0"),
        ("135241", "C : kp min 200, kd min 1", "#257de0")]
T0 = 2.0          # s, the start transient is left out of the numbers
CALM = 1.0        # deg/s, on the pitch smoothed over 0.5 s


def load(stamp):
    d = np.load(glob.glob(os.path.join(HERE, "policyruns", "*_" + stamp + "_*.npz"))[0])["data"]
    d = d[d[:, 43:49].min(1) > 0]                      # drop the ramp-down ticks
    g = d[:, 31:34] / np.linalg.norm(d[:, 31:34], axis=1)[:, None]
    t = np.arange(d[0, 0], d[-1, 0], 0.01)
    on = lambda y: np.interp(t, d[:, 0], y)
    pitch = on(np.degrees(np.arcsin(g[:, 0])))
    smooth = np.convolve(np.pad(pitch, 25, "edge"), np.ones(50) / 50, "same")[25:-25]
    return dict(t=t, pitch=pitch, rate=np.gradient(smooth, 0.01), gyro=on(np.degrees(d[:, 35])),
                tau=on((d[:, 14] - d[:, 17]) / 2), kp=on((d[:, 44] + d[:, 47]) / 2),
                kd=on((d[:, 50] + d[:, 53]) / 2))


def stretches(mask):
    e = np.flatnonzero(np.diff(np.r_[0, mask.astype(int), 0]))
    return list(zip(e[::2], e[1::2]))


plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID})
fig, ax = plt.subplots(2, 3, figsize=(13, 6), sharex=True, sharey="row")
for j, (stamp, title, color) in enumerate(RUNS):
    r = load(stamp)
    t, p, s = r["t"], r["pitch"], r["t"] > T0
    calm = s & (abs(r["rate"]) < CALM)
    for a in ax[:, j]:
        for i, k in stretches(calm):
            if k - i >= 50:                            # shade the calm stretches of 0.5 s or more
                a.axvspan(t[i], t[k - 1], color="#00b894", alpha=0.16, lw=0)
        a.grid(color=GRID, lw=0.8)
        a.set_axisbelow(True)
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
    ax[0, j].plot(t, p, color=color, lw=1.8)
    ax[1, j].plot(t, r["tau"], color=color, lw=1.4)
    ax[0, j].set_title(title, loc="left", fontsize=10.5)
    ax[1, j].set_xlabel("temps, s")
    i, k = max(stretches(calm), key=lambda x: x[1] - x[0])
    lean = s & (p >= -4) & (p < -2)
    print("{}  kp {:.0f} kd {:.2f} (medians) | calm {:.0f} % | longest calm {:.1f} s at {:.1f} deg | "
          "pitch min {:.1f} max {:.1f} std {:.2f} | between -4 and -2 deg: {:.1f} s, rate {:.1f} deg/s, "
          "cam torque {:.0f} N.m".format(stamp, np.median(r["kp"][s]), np.median(r["kd"][s]),
                                        100 * calm.sum() / s.sum(), (k - i) / 100, p[i:k].mean(),
                                        p[s].min(), p[s].max(), p[s].std(), lean.sum() / 100,
                                        np.median(r["rate"][lean]), np.median(r["tau"][lean])))
ax[0, 0].set_ylabel("tangage du torse, degrés")
ax[1, 0].set_ylabel("couple des cames, N·m")
fig.tight_layout()
fig.savefig(os.path.join(HERE, "fig_kp125_kp200.png"), dpi=140)
