#!/usr/bin/env python3
"""Stability map of blocked-cam sessions (controller/tools/mit_bench.py --phase B), on the Mac.

    python tools/mit_bench/stability_map.py a.npz [b.npz ...] [--out DIR]

Plan: Claude outputs/DASH01_plan_calibration_boucle_courant.md §3.6. One session = one current-loop
setting (Kp_I / Ki_I, named by the session's --tag). For each session and each (kp_MIT, kd_MIT)
pair: the largest Iq still stable, the first damped Iq, the first sustained Iq; and, per point, the
extinction time after the target kick (how close the threshold is above the last stable Iq).
A proof-load session (--proof) gets the stop deflection per level instead.

Writes <out>/stability_map.md and stability_map.png (+ extinction.png for ladder sessions, and
proof.png for proof sessions). Default out: next to the first .npz.
"""
import argparse
import json
import os

import numpy as np

CLASS_STYLE = {          # status-like states: colour AND marker AND legend label, never colour alone
    "stable": ("#0aac23", "o", "stable"),
    "damped": ("#f2a600", "s", "amorti"),
    "sustained": ("#ec4647", "X", "entretenu"),
    "unquiet": ("#f2a600", "s", "ripple au maintien"),
    "aborted": ("#6b6b6b", "^", "coupé (garde)"),
}
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e7e7e7"


def load(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta_json"]))
    if meta.get("phase") != "B":
        raise SystemExit("{}: not a phase B session".format(path))
    steps = json.loads(str(z["steps_json"]))
    pts = [r for r in steps if "iq_target" in r]
    name = meta.get("tag") or os.path.splitext(os.path.basename(path))[0]
    return {"path": path, "name": name, "meta": meta, "points": pts}


def pair_summary(points):
    """{pair: {max_stable, first_damped, first_sustained, points}} in plan order."""
    out = {}
    for r in points:
        pr = r.get("pair") or ("proof" if r.get("profile") == "proof" else "?")
        out.setdefault(pr, {"points": []})["points"].append(r)
    for pr, d in out.items():
        rs = sorted(d["points"], key=lambda r: r["iq_target"])
        stable = None
        for r in rs:
            if r.get("class") != "stable":
                break
            stable = r["iq_target"]
        d["max_stable"] = stable
        d["first_damped"] = next((r["iq_target"] for r in rs if r.get("class") == "damped"), None)
        d["first_sustained"] = next((r["iq_target"] for r in rs
                                     if r.get("class") == "sustained"), None)
        d["points"] = rs
    return out


def fmt(v, nd=1):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    return ("{:.%df}" % nd).format(v) if isinstance(v, float) else str(v)


def markdown(sessions):
    lines = ["# Carte de stabilité — came bloquée", ""]
    for s in sessions:
        m = s["meta"]
        lines += ["## {}".format(s["name"]), "",
                  "`{}` — mode {}, butée {:+.2f}° (côté {}), arrêt : {}".format(
                      os.path.basename(s["path"]), m.get("mode"),
                      m.get("theta_stop_deg") or float("nan"), m.get("side"),
                      m.get("stop_reason") or "aucun"), ""]
        if m.get("mode") == "proof":
            lines += ["| palier | Iq mesuré (A) | enfoncement butée (°) | couple estimé (N·m) | "
                      "issue |", "|---|---|---|---|---|"]
            for r in s["points"]:
                tau = (m.get("kt_eff") or 1.85) * (r.get("iq_meas") or 0.0)
                lines.append("| {} | {} | {} | {} | {} |".format(
                    r["id"], fmt(r.get("iq_meas"), 2), fmt(r.get("deflection_deg"), 2),
                    fmt(tau, 1), r["outcome"]))
            lines.append("")
            continue
        lines += ["| kp_MIT / kd_MIT | Iq max stable (A) | 1er amorti (A) | 1er entretenu (A) |",
                  "|---|---|---|---|"]
        for pr, d in pair_summary(s["points"]).items():
            lines.append("| {} | {} | {} | {} |".format(pr, fmt(d["max_stable"]),
                                                        fmt(d["first_damped"]),
                                                        fmt(d["first_sustained"])))
        lines += ["", "| point | Iq visé | Iq mesuré | extinction (s) | std max (A) | classe | "
                  "issue |", "|---|---|---|---|---|---|---|"]
        for r in s["points"]:
            lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
                r["id"], fmt(r["iq_target"]), fmt(r.get("iq_meas"), 2), fmt(r.get("ext_s"), 3),
                fmt(r.get("watch_std_max"), 2), r.get("class", "—"), r["outcome"]))
        lines.append("")
    return "\n".join(lines)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _style(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def map_figure(sessions, path):
    plt = _plt()
    ladders = [s for s in sessions if s["meta"].get("mode") != "proof"]
    if not ladders:
        return None
    pairs = []
    for s in ladders:
        for pr in pair_summary(s["points"]):
            if pr not in pairs:
                pairs.append(pr)
    fig, axes = plt.subplots(len(ladders), 1, figsize=(7.0, 1.0 + 0.45 * len(pairs) *
                                                        len(ladders) + 0.6 * len(ladders)),
                             squeeze=False, sharex=True)
    seen = set()
    for ax, s in zip(axes[:, 0], ladders):
        summ = pair_summary(s["points"])
        for y, pr in enumerate(pairs):
            for r in summ.get(pr, {"points": []})["points"]:
                c, mk, lab = CLASS_STYLE.get(r.get("class"), CLASS_STYLE["aborted"])
                ax.scatter(r["iq_target"], y, s=70, color=c, marker=mk,
                           edgecolors="white", linewidths=1.5, zorder=3,
                           label=None if lab in seen else lab)
                seen.add(lab)
        ax.set_yticks(range(len(pairs)))
        ax.set_yticklabels(pairs, fontsize=8, color=INK2)
        ax.set_ylim(-0.6, len(pairs) - 0.4)
        ax.set_title(s["name"], loc="left", fontsize=9, color=INK)
        _style(ax)
    axes[-1, 0].set_xlabel("Iq statique contre la butée (A)", fontsize=8, color=INK2)
    axes[-1, 0].set_xlim(0, 13)
    fig.legend(loc="upper right", fontsize=8, frameon=False, ncol=4)
    fig.suptitle("Carte de stabilité, came bloquée (lignes : kp_MIT / kd_MIT)", fontsize=10,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)
    return path


def extinction_figure(sessions, path):
    """One panel per (kp_MIT, kd_MIT) pair, one line per session: extinction time vs Iq."""
    plt = _plt()
    ladders = [s for s in sessions if s["meta"].get("mode") != "proof"]
    pairs = []
    for s in ladders:
        for pr in pair_summary(s["points"]):
            if pr not in pairs and pr != "SET_CURRENT":
                pairs.append(pr)
    if not pairs:
        return None
    colors = ["#257de0", "#f47230", "#00b894", "#6a4ce2", "#ee7fac", "#008a17"]
    fig, axes = plt.subplots(1, len(pairs), figsize=(2.6 * len(pairs) + 0.6, 3.0),
                             squeeze=False, sharey=True)
    for ax, pr in zip(axes[0], pairs):
        for i, s in enumerate(ladders):
            pts = pair_summary(s["points"]).get(pr, {"points": []})["points"]
            xs = [r["iq_target"] for r in pts if r.get("ext_s") is not None]
            ys = [r["ext_s"] for r in pts if r.get("ext_s") is not None]
            if xs:
                ax.plot(xs, ys, color=colors[i % len(colors)], linewidth=2, marker="o",
                        markersize=5, label=s["name"])
        ax.axhline(0.5, color=INK2, linewidth=0.8, linestyle=(0, (4, 3)))
        ax.set_title("kp_MIT / kd_MIT {}".format(pr), fontsize=9, color=INK, loc="left")
        ax.set_xlim(0, 13)
        _style(ax)
        ax.set_xlabel("Iq (A)", fontsize=8, color=INK2)
    axes[0, 0].set_ylabel("extinction après le coup (s)", fontsize=8, color=INK2)
    axes[0, 0].text(0.3, 0.52, "limite amorti / entretenu", fontsize=7, color=INK2)
    axes[0, -1].legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)
    return path


def proof_figure(sessions, path):
    plt = _plt()
    proofs = [s for s in sessions if s["meta"].get("mode") == "proof"]
    if not proofs:
        return None
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    colors = ["#257de0", "#f47230", "#00b894"]
    for i, s in enumerate(proofs):
        pts = [r for r in s["points"] if r.get("iq_meas") is not None]
        ax.plot([r["iq_meas"] for r in pts], [r["deflection_deg"] for r in pts],
                color=colors[i % 3], linewidth=2, marker="o", markersize=5, label=s["name"])
    lim = proofs[0]["meta"].get("blocked", {}).get("stop_move_deg", 2.0)
    ax.axhline(lim, color="#ec4647", linewidth=0.8, linestyle=(0, (4, 3)))
    ax.text(0.3, lim, "coupure : la came quitte la butée de {:g}°".format(lim), fontsize=7,
            color=INK2, va="bottom")
    ax.set_xlim(0, 13)
    ax.set_xlabel("Iq mesuré (A)", fontsize=8, color=INK2)
    ax.set_ylabel("enfoncement de la butée (°)", fontsize=8, color=INK2)
    ax.set_title("Essai de charge de la butée (kp_MIT 50 / kd_MIT 0,5)", loc="left", fontsize=10,
                 color=INK)
    if len(proofs) > 1:
        ax.legend(fontsize=8, frameon=False)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sessions", nargs="+")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    sessions = [load(p) for p in a.sessions]
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.sessions[0])), "stability_map")
    os.makedirs(out, exist_ok=True)
    md = markdown(sessions)
    figs = [map_figure(sessions, os.path.join(out, "stability_map.png")),
            extinction_figure(sessions, os.path.join(out, "extinction.png")),
            proof_figure(sessions, os.path.join(out, "proof.png"))]
    figs = [f for f in figs if f]
    if figs:
        md += "\n## Figures\n\n" + "\n".join("- `{}`".format(os.path.basename(f)) for f in figs)
    with open(os.path.join(out, "stability_map.md"), "w", encoding="utf-8") as f:
        f.write(md + "\n")
    print(md)
    print("\nwritten to {}".format(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
