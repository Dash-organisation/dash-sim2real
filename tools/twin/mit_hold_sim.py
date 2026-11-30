#!/usr/bin/env python3
"""Does the standing plant hold a frozen MIT pose the way the robot does? (twin validation, plan §5)

Runs BalanceRL/model/stand_xshape_measured.xml (the measured-CoM plant; --model for another), free base on the floor, the six actuated joints driven by the
DRIVE's MIT law as measured on the robot (journal 2026-11-30 §5.3, §5.10):
    Iq = kp*(q* - q) + kd*(0 - qdot)   [A],  tau = c * Iq,  c = kt_joint * 0.85
    c = 1.85 N*m/A on the AKE90-8 (cams, thighs), 3.96 on the AK60-39 (hip rolls)
evaluated every 1 ms on the current state (the law runs inside the drive: the 7 ms CAN delay
delays commands, not this feedback; BalanceRL/drive.py does the same) and the motors' torque limits. --units si instead reads kp
and kd as N*m/rad and N*m*s/rad (what a model taking the gains at face value applies).

Variants: --com-shift DX DY moves the torso's centre of mass [m]. The default plant already carries the
plumb-line correction; on the draft plant (--model BalanceRL/model/stand_xshape.xml) it is -0.0234 +0.0048
(the whole robot then moves -8.7 / +1.8 mm). --model another plant.
Targets (q*):
  action0  the plant's `nominal_cmd`: the policy's action 0, i.e. what the frozen kdval bundles and
           a zero action send (a bundle stores it under the name `nominal_ctrl`!). It contains the
           sag a kp 200 / kd 5 N*m drive needs: only that drive stands still on it.
  stand    the plant's `nominal_ctrl` = the joint positions of the `stand` keyframe (no sag
           compensation): what a stiff position loop (SET_POS-like) would hold.
  zero     0 rad (STAND_POSE_DEG, the web UI's stand pose).

    python3 mit_hold_sim.py --target action0 --kp 108 --kd 2.7
    python3 mit_hold_sim.py --grid
"""
import argparse
import os
import re

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "..", "..", "BalanceRL", "model", "stand_xshape_measured.xml")
MESHDIR = os.path.expanduser("~/mnt/Dash-01/MuJoCo/EXPORT_assembly-xshape/xshape_closed/meshes/")
C_AKE, C_AK60 = 2.176 * 0.85, 4.655 * 0.85         # N*m per A at the joint (deploy/jointmap.py)


def load(com_shift=(0.0, 0.0), model=None):
    path = model or MODEL
    s = open(path).read()
    here = os.path.dirname(os.path.abspath(path))
    if os.path.exists(os.path.join(here, "../../xshape_closed/meshes")):
        # from_xml_string resolves relative files against the cwd, not the model: make them absolute
        s = re.sub(r'file="(?!/)([^"]*)"',
                   lambda g: 'file="' + os.path.normpath(os.path.join(here, g.group(1))) + '"', s)
    else:
        s = re.sub(r'file="[^"]*/meshes/', 'file="' + MESHDIR, s)
    m = mujoco.MjModel.from_xml_string(s)
    t = m.body("torso").id
    m.body_ipos[t, 0] += com_shift[0]
    m.body_ipos[t, 1] += com_shift[1]
    return m


def run(m, target="action0", kp=500.0, kd=1.0, units="drive", seconds=5.0, delay_s=0.001, hip=(120.0, 4.0)):
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)
    mujoco.mj_forward(m, d)
    names = [m.actuator(i).name for i in range(m.nu)]
    jq = np.array([m.jnt_qposadr[m.actuator_trnid[i, 0]] for i in range(m.nu)])
    jv = np.array([m.jnt_dofadr[m.actuator_trnid[i, 0]] for i in range(m.nu)])
    num = {m.numeric(i).name: m.numeric_data[m.numeric_adr[i]:m.numeric_adr[i] + m.numeric_size[i]].copy()
           for i in range(m.nnumeric)}
    qstar = {"stand": num["nominal_ctrl"], "zero": np.zeros(m.nu), "action0": num["nominal_cmd"]}[target]
    is_hip = np.array(["hip" in n for n in names])
    KP = np.where(is_hip, hip[0], kp)
    KD = np.where(is_hip, hip[1], kd)
    if units == "drive":
        c = np.where(is_hip, C_AK60, C_AKE)
    else:
        c = np.ones(m.nu)
    lim = m.actuator_ctrlrange[:, 1]
    nd = max(1, int(round(delay_s / m.opt.timestep)))
    buf = [(d.qpos[jq].copy(), d.qvel[jv].copy())] * nd
    z0 = d.qpos[2]
    out = {"fell": False, "t_fall": None}
    pitch_max = 0.0
    taus = []
    for k in range(int(seconds / m.opt.timestep)):
        q, qd = buf.pop(0)
        tau = np.clip(c * (KP * (qstar - q) - KD * qd), -lim, lim)
        d.ctrl[:] = tau
        mujoco.mj_step(m, d)
        buf.append((d.qpos[jq].copy(), d.qvel[jv].copy()))
        pitch = d.qpos[4]
        pitch_max = max(pitch_max, abs(pitch))
        if k * m.opt.timestep > seconds - 1.0:
            taus.append(tau.copy())
        if not out["fell"] and (z0 - d.qpos[2] > 0.05 or abs(pitch) > np.radians(15)):
            out.update(fell=True, t_fall=k * m.opt.timestep, why=("pitch %+.0f deg" % np.degrees(pitch)) if abs(pitch) > np.radians(15) else "sank > 5 cm")
            break
    q = d.qpos[jq]
    out.update(dz_mm=(d.qpos[2] - z0) * 1e3, pitch_deg=np.degrees(d.qpos[4]),
               pitch_max_deg=np.degrees(pitch_max),
               defl_deg=dict(zip(names, np.round(np.degrees(qstar - q), 2))),
               tau_last=dict(zip(names, np.round(np.mean(taus, 0), 2))) if taus else None,
               amps_last=dict(zip(names, np.round(np.mean(taus, 0) / c, 2))) if (taus and units == "drive") else None)
    return out


def show(label, r):
    if r["fell"]:
        print(f"{label:58s} FALLS at t = {r['t_fall']:.2f} s ({r['why']}; + = nose down)")
    else:
        a = r["amps_last"] or r["tau_last"]
        unit = "A" if r["amps_last"] else "N*m"
        print(f"{label:58s} holds: dz {r['dz_mm']:+6.1f} mm, pitch {r['pitch_deg']:+5.1f} deg (max {r['pitch_max_deg']:.1f}), "
              f"cam {a['cam_L']:+.1f}/{a['cam_R']:+.1f} {unit}, thigh {a['thigh_L']:+.1f}/{a['thigh_R']:+.1f} {unit}, "
              f"defl cam {r['defl_deg']['cam_L']:+.1f} thigh {r['defl_deg']['thigh_L']:+.1f} deg")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default="action0", choices=["action0", "stand", "zero"])
    ap.add_argument("--model", default=None, help="plant XML (default BalanceRL/model/stand_xshape_measured.xml; the journal §5.13 runs used stand_xshape.xml)")
    ap.add_argument("--kp", type=float, default=500.0)
    ap.add_argument("--kd", type=float, default=1.0)
    ap.add_argument("--units", default="drive", choices=["drive", "si"])
    ap.add_argument("--com-shift", nargs=2, type=float, default=(0.0, 0.0))
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--delay", type=float, default=0.001)
    ap.add_argument("--grid", action="store_true")
    a = ap.parse_args()
    if not a.grid:
        show(f"{a.target} kp {a.kp:g} kd {a.kd:g} {a.units} com {a.com_shift}",
             run(load(a.com_shift, a.model), a.target, a.kp, a.kd, a.units, a.seconds, a.delay))
        return
    for com, cl in (((0.0, 0.0), "draft CoM"), ((-0.0234, 0.0048), "measured CoM")):
        m = load(com, a.model)
        print(f"--- {cl} (total CoM x = {mujoco_com_x(m)*1e3:+.1f} mm at the keyframe)")
        for target in ("action0", "stand"):
            for units, kp, kd in (("si", 200, 5), ("drive", 108, 2.7), ("drive", 200, 1), ("drive", 500, 1), ("drive", 2000, 10)):
                show(f"  {target:4s} kp {kp} kd {kd} [{units}]", run(m, target, kp, kd, units, a.seconds, a.delay))


def mujoco_com_x(m):
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)
    mujoco.mj_forward(m, d)
    return d.subtree_com[m.body("torso").id][0] - d.xpos[m.body("torso").id][0]


if __name__ == "__main__":
    main()
