#!/usr/bin/env python3
"""Pelvis fore-aft table for the web UI's manual control (plan DASH01_plan_curseur_bassin_2026-11-30).

For a pelvis offset dx (mm, + = pelvis forward over the feet), the (cam, thigh) of each leg that keep
  - the foot's orientation relative to the torso equal to the reference (foot stays parallel to the
    torso: soles flat when the torso is level),
  - the sole's mid-point (heel back edge .. toe front edge, a point fixed on the foot) at the
    reference fore-aft position relative to the torso minus dx (the foot slides back under the
    pelvis when the pelvis moves forward),
the pelvis height being free (recorded as dz). Hip rolls stay at the reference.

REFERENCE 0 = the web UI's standing pose, STAND_POSE_DEG, which deploy_map.json maps to 0 rad on all
six actuated joints. The plant's `stand` keyframe (nominal_ctrl) is NOT exactly that: the gap is
measured and written to the JSON (`ref_vs_keyframe`).

CLOSED CHAIN. Each leg has two loops (equality/connect loop_knee_*, loop_achilles_*). The passive
joints (rod, knee, ankle, achilles) and the two actuated ones are solved together by Gauss-Newton on
[loop residuals, foot pitch error, sole x error] with mj_jacSite / mj_jac (torso fixed and level,
base at the keyframe), continued from 0 towards each end by 2 mm steps. A step stops the table on
that side if the solve fails, the Jacobian becomes ill-conditioned, or a joint reaches its MJCF
range (`feasible_mm`, `stop_reason`).

PREDICTION per point, robot on the floor with soles flat:
  com_x_mm      whole-robot CoM fore-aft relative to the sole mid-point (+ = forward),
  margin_heel_mm / margin_toe_mm   CoM to the heel's back edge / the toe's front edge (> 0 = inside),
  nm / amps     static holding torque of the cams and thighs (model frame, N*m) and the drive current
                it means (motor frame, A = sign * tau / (kt * 0.85)): quasi-static equilibrium of the
                rigid plant on both soles (static_torques). The free-base settle the plan suggested
                (settle_torques, the MIT law at kp 2000 A/rad as in mit_hold_sim.py) is kept as the
                cross-check: it rocks at kd 10, and once damped it reads 5-10 % more because the
                joints sag. null where the CoM is not over the soles. Hip rolls are left out: their
                torque depends on how hard the feet squeeze laterally, which statics cannot fix.
  dz_mm         pelvis height change relative to the reference (+ = up).

dnorm_deg are the joint offsets in the web UI's NORMALIZED degrees (deploy/jointmap.py to_norm_deg),
so they depend on deploy_map.json's signs: its sha256 is stored and the daemon refuses a stale table.

    uv run --no-project --with mujoco --with numpy python tools/twin/pelvis_lut.py
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
MODEL_DIR = os.path.join(ROOT, "BalanceRL", "model")
MODELS = ("stand_xshape_measured.xml", "stand_xshape.xml")       # first that exists
DEPLOY_MAP = os.path.join(ROOT, "controller", "deploy", "deploy_map.json")
OUT = os.path.join(ROOT, "controller", "fixed_gait", "webui", "data", "pelvis_lut.json")
# where the plant's meshes may be: next to the model (../../xshape_closed), the main checkout when
# this runs from a worktree, the NAS mount
MESH_DIRS = (os.path.join(ROOT, "xshape_closed", "meshes"),
             os.path.join(ROOT, "..", "dash-sim2real", "xshape_closed", "meshes"),
             os.path.expanduser("~/mnt/Dash-01/MuJoCo/EXPORT_assembly-xshape/xshape_closed/meshes"))

sys.path.insert(0, os.path.join(ROOT, "controller", "deploy"))
from jointmap import JointMap, MODEL_TO_MOTOR, MOTOR_NAMES, KT_EFFICIENCY   # noqa: E402

LEGS = ("L", "R")
SIDE = {"L": "left", "R": "right"}
PASSIVE = ("rod", "knee", "ankle", "achilles")
SOLVE_TOL_M = 5e-5                 # loop residual target, 0.05 mm
PITCH_TOL_RAD = np.radians(0.05)
COND_MAX = 1e4                     # Jacobian condition number above which the table stops
DRIVE_KP = 2000.0                  # A/rad: the stiff hold of the settle cross-check
HIP_KP, HIP_KD = 120.0, 4.0
TIP_DEG = 3.0                      # settle tilts more than this: the plant does not stand there


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def default_model():
    for n in MODELS:
        p = os.path.join(MODEL_DIR, n)
        if os.path.exists(p):
            return p
    raise FileNotFoundError("no standing plant in " + MODEL_DIR)


def load(path):
    s = open(path).read()
    here = os.path.dirname(os.path.abspath(path))
    for md in (os.path.join(here, "..", "..", "xshape_closed", "meshes"),) + MESH_DIRS:
        if os.path.isdir(md):
            s = re.sub(r'file="[^"]*/meshes/', 'file="' + os.path.abspath(md) + "/", s)
            break
    return mujoco.MjModel.from_xml_string(s)


class Leg:
    """Indices of one leg's joints, loops and sole points."""

    def __init__(self, m, side):
        self.side = side
        j = lambda n: m.joint(n + "_" + side)
        self.cam, self.thigh = j("cam"), j("thigh")
        self.act_q = np.array([self.cam.qposadr[0], self.thigh.qposadr[0]])
        names = ("cam", "thigh") + PASSIVE
        self.jid = np.array([m.joint(n + "_" + side).id for n in names])
        self.q = np.array([m.jnt_qposadr[i] for i in self.jid])
        self.v = np.array([m.jnt_dofadr[i] for i in self.jid])
        self.range = m.jnt_range[self.jid].copy()
        self.limited = m.jnt_limited[self.jid].astype(bool)
        self.names = names
        self.loops = [m.equality("loop_knee_" + side).id, m.equality("loop_achilles_" + side).id]
        self.foot = m.body("foot_" + side).id
        self.toe = m.geom("foot_%s_col" % side).id
        self.heel = m.geom("heel_%s_col" % side).id


def box_corners(m, d, gid):
    h = m.geom_size[gid]
    R = d.geom_xmat[gid].reshape(3, 3)
    c = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]) * h
    return d.geom_xpos[gid] + c @ R.T


def sole_extent(m, d, leg):
    """World x of the heel's back edge and the toe's front edge, lowest z of the soles."""
    h, t = box_corners(m, d, leg.heel), box_corners(m, d, leg.toe)
    return h[:, 0].min(), t[:, 0].max(), min(h[:, 2].min(), t[:, 2].min())


def foot_pitch(d, leg):
    """Sole pitch in the world, about +y (0 = toe pad flat; the foot BODY frame is ~83 deg off)."""
    R = d.geom_xmat[leg.toe].reshape(3, 3)
    return np.arctan2(R[0, 2], R[0, 0])


def solve_leg(m, d, leg, free, target=None, iters=60):
    """Gauss-Newton on this leg's joints `free` (subset of leg.names). Residual: the two loops
    (x, y, z each), plus with `target` = (pitch_rad, sole_local, x_world) the foot pitch and the
    sole point's world x. Returns (ok, max loop residual m, cond)."""
    cols = np.array([k for k, n in enumerate(leg.names) if n in free])
    jacp = np.zeros((3, m.nv))
    jacp2 = np.zeros((3, m.nv))
    jacr = np.zeros((3, m.nv))
    cond = 0.0
    for _ in range(iters):
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        r, J = [], []
        for e in leg.loops:
            s1, s2 = m.eq_obj1id[e], m.eq_obj2id[e]
            mujoco.mj_jacSite(m, d, jacp, None, s1)
            mujoco.mj_jacSite(m, d, jacp2, None, s2)
            r.append(d.site_xpos[s1] - d.site_xpos[s2])
            J.append((jacp - jacp2)[:, leg.v[cols]])
        loop = np.abs(np.concatenate(r)).max()
        if target is not None:
            pitch, local, x = target
            p = d.xpos[leg.foot] + d.xmat[leg.foot].reshape(3, 3) @ local
            mujoco.mj_jac(m, d, jacp, jacr, p, leg.foot)
            r.append([foot_pitch(d, leg) - pitch, p[0] - x])
            J.append(np.vstack([jacr[1, leg.v[cols]], jacp[0, leg.v[cols]]]))
        r = np.concatenate([np.ravel(a) for a in r])
        J = np.vstack(J)
        sv = np.linalg.svd(J, compute_uv=False)
        cond = sv[0] / max(sv[min(len(cols), len(sv)) - 1], 1e-15)
        done = loop < 1e-9 and (target is None or (abs(r[-2]) < 1e-9 and abs(r[-1]) < 1e-9))
        if done:
            break
        dq = -np.linalg.lstsq(J, r, rcond=None)[0]
        dq = np.clip(dq, -0.1, 0.1)
        d.qpos[leg.q[cols]] += dq
    mujoco.mj_kinematics(m, d)
    loop = max(np.abs(d.site_xpos[m.eq_obj1id[e]] - d.site_xpos[m.eq_obj2id[e]]).max() for e in leg.loops)
    ok = loop < SOLVE_TOL_M
    if target is not None:
        p = d.xpos[leg.foot] + d.xmat[leg.foot].reshape(3, 3) @ target[1]
        ok = ok and abs(foot_pitch(d, leg) - target[0]) < PITCH_TOL_RAD and abs(p[0] - target[2]) < 1e-4
    return ok, loop, cond


def out_of_range(leg, d):
    q = d.qpos[leg.q]
    bad = [n for n, qq, (lo, hi), lim in zip(leg.names, q, leg.range, leg.limited)
           if lim and not (lo <= qq <= hi)]
    return bad


def reference(m):
    """Torso fixed and level at the keyframe base, actuated joints at 0 rad (STAND_POSE_DEG),
    passive joints closed. Returns (data, per-leg target dict, keyframe comparison)."""
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)
    mujoco.mj_kinematics(m, d)
    key = {}
    legs = {s: Leg(m, s) for s in LEGS}
    for s, leg in legs.items():
        key[s] = {"pitch": foot_pitch(d, leg), "q": d.qpos[leg.q].copy()}
    for s, leg in legs.items():
        d.qpos[leg.act_q] = 0.0
        ok, loop, _ = solve_leg(m, d, leg, PASSIVE)
        if not ok:
            raise RuntimeError("reference pose does not close (leg %s, %.2e m)" % (s, loop))
    d.qpos[[m.joint("hip_roll_L").qposadr[0], m.joint("hip_roll_R").qposadr[0]]] = 0.0
    mujoco.mj_kinematics(m, d)
    ref, gap = {}, {}
    for s, leg in legs.items():
        heel, toe, zmin = sole_extent(m, d, leg)
        mid = np.array([0.5 * (heel + toe), d.geom_xpos[leg.toe][1], zmin])
        R = d.xmat[leg.foot].reshape(3, 3)
        local = R.T @ (mid - d.xpos[leg.foot])
        ref[s] = {"pitch": foot_pitch(d, leg), "local": local, "x": mid[0], "z": mid[2]}
        gap[s] = {"foot_pitch_deg": float(np.degrees(ref[s]["pitch"] - key[s]["pitch"])),
                  **{n: float(np.degrees(qq - kq)) for n, qq, kq in
                     zip(leg.names, d.qpos[leg.q], key[s]["q"])}}
    return d, legs, ref, gap


def sweep(m, d0, legs, ref, lo_mm, hi_mm, step_mm):
    """Continuation from 0 to each end. Returns {offset_mm: qpos} and the feasible range."""
    sol = {0: d0.qpos.copy()}
    feas, why = [0, 0], {}
    for sign, end in ((1, hi_mm), (-1, lo_mm)):
        d = mujoco.MjData(m)
        d.qpos[:] = d0.qpos
        k = 0
        while abs((k + 1) * step_mm) <= abs(end) + 1e-9:
            k += 1
            dx = sign * k * step_mm
            ok_all, reason = True, ""
            trial = d.qpos.copy()
            for s, leg in legs.items():
                r = ref[s]
                ok, loop, cond = solve_leg(m, d, leg, leg.names, (r["pitch"], r["local"], r["x"] - dx * 1e-3))
                bad = out_of_range(leg, d)
                if not ok:
                    ok_all, reason = False, "no closed solution (leg %s, loop %.1e m)" % (s, loop)
                elif cond > COND_MAX:
                    ok_all, reason = False, "near-singular Jacobian (leg %s, cond %.0f)" % (s, cond)
                elif bad:
                    ok_all, reason = False, "joint range reached: %s_%s" % (bad[0], s)
                if not ok_all:
                    break
            if not ok_all:
                d.qpos[:] = trial
                why["+" if sign > 0 else "-"] = "%+g mm: %s" % (dx, reason)
                break
            sol[dx] = d.qpos.copy()
            feas[0 if sign < 0 else 1] = dx
        else:
            why["+" if sign > 0 else "-"] = "requested end reached"
    return sol, feas, why


def actuated(m):
    return np.array([m.jnt_qposadr[m.actuator_trnid[i, 0]] for i in range(m.nu)]), \
        np.array([m.jnt_dofadr[m.actuator_trnid[i, 0]] for i in range(m.nu)])


def on_floor(m, qpos, legs):
    """qpos with the base tilted so the soles are flat, and lowered onto the floor."""
    d = mujoco.MjData(m)
    d.qpos[:] = qpos
    ip = m.joint("base_pitch").qposadr[0]
    iz = m.joint("base_z").qposadr[0]
    for _ in range(5):
        mujoco.mj_kinematics(m, d)
        tilt = np.mean([foot_pitch(d, legs[s]) for s in LEGS])
        d.qpos[ip] -= tilt
    mujoco.mj_kinematics(m, d)
    zmin = min(sole_extent(m, d, legs[s])[2] for s in LEGS)
    d.qpos[iz] -= zmin - 1e-4
    mujoco.mj_kinematics(m, d)
    return d


def com_prediction(m, qpos, legs):
    d = on_floor(m, qpos, legs)
    mujoco.mj_comPos(m, d)
    com = d.subtree_com[m.body("torso").id]
    heel = np.mean([sole_extent(m, d, legs[s])[0] for s in LEGS])
    toe = np.mean([sole_extent(m, d, legs[s])[1] for s in LEGS])
    mid = 0.5 * (heel + toe)
    return {"com_x_mm": (com[0] - mid) * 1e3, "margin_heel_mm": (com[0] - heel) * 1e3,
            "margin_toe_mm": (toe - com[0]) * 1e3,
            "torso_pitch_deg": float(np.degrees(d.qpos[m.joint("base_pitch").qposadr[0]]))}


def static_torques(m, qpos, legs):
    """Quasi-static holding torques (model frame, N*m, by actuator name), robot standing on both
    soles at this pose: solve  qfrc_bias(q) = B tau + J_loops^T lambda + J_feet^T F  in least
    squares over all dofs, each foot carrying half the weight with its centre of pressure under the
    CoM (fore-aft) and under its own sole (lateral). The heel/toe split does not matter: only each
    foot's net wrench reaches the joints. None when the CoM is not over the soles (no static
    solution). Returns (tau dict, base residual N or N*m)."""
    d = on_floor(m, qpos, legs)
    d.qvel[:] = 0.0
    mujoco.mj_forward(m, d)
    mujoco.mj_comPos(m, d)
    com = d.subtree_com[m.body("torso").id]
    heel = np.mean([sole_extent(m, d, legs[s])[0] for s in LEGS])
    toe = np.mean([sole_extent(m, d, legs[s])[1] for s in LEGS])
    if not heel < com[0] < toe:
        return None, None
    weight = -m.opt.gravity[2] * m.body_subtreemass[m.body("torso").id]
    rhs = d.qfrc_bias.copy()
    for s in LEGS:
        leg = legs[s]
        pt = np.array([com[0], d.geom_xpos[leg.toe][1], sole_extent(m, d, leg)[2]])
        f = np.zeros(m.nv)
        mujoco.mj_applyFT(m, d, np.array([0.0, 0.0, weight / 2]), np.zeros(3), pt, leg.foot, f)
        rhs -= f
    jq, jv = actuated(m)
    B = np.zeros((m.nv, m.nu))
    B[jv, np.arange(m.nu)] = m.actuator_gear[:, 0]
    cols = [B]
    jacp, jacp2 = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    for e in range(m.neq):
        mujoco.mj_jacSite(m, d, jacp, None, m.eq_obj1id[e])
        mujoco.mj_jacSite(m, d, jacp2, None, m.eq_obj2id[e])
        cols.append((jacp - jacp2).T)
    A = np.hstack(cols)
    x = np.linalg.lstsq(A, rhs, rcond=1e-10)[0]
    resid = np.abs(A @ x - rhs).max()
    return dict(zip([m.actuator(i).name for i in range(m.nu)], x[:m.nu])), resid


def settle_torques(m, qpos, legs, seconds=3.0, kd=40.0):
    """Cross-check of static_torques: settle the free-base plant on the floor, joints held stiff at
    this pose; mean joint torque (model frame, N*m) over the last second, or None if it tips. At the
    plan's kd 10 the stiff drive rocks the plant on its soles (cam torque +-1.4 N*m), hence kd 40
    here and the static solve above for the table. The settled plant sags (0.35 deg of cam tilts the
    torso 1.2 deg back on flat soles), so it reads a few % more torque than the rigid solve."""
    d = on_floor(m, qpos, legs)
    d.qvel[:] = 0.0
    jq, jv = actuated(m)
    names = [m.actuator(i).name for i in range(m.nu)]
    is_hip = np.array(["hip" in n for n in names])
    jm = JointMap()
    c = (jm.kt_joint * jm.kt_efficiency)          # MODEL_TO_MOTOR order == actuator order
    KP = np.where(is_hip, HIP_KP, DRIVE_KP)
    KD = np.where(is_hip, HIP_KD, kd)
    lim = m.actuator_ctrlrange[:, 1]
    qstar = d.qpos[jq].copy()
    ip = m.joint("base_pitch").qposadr[0]
    p0 = d.qpos[ip]
    taus = []
    n = int(seconds / m.opt.timestep)
    for k in range(n):
        tau = np.clip(c * (KP * (qstar - d.qpos[jq]) - KD * d.qvel[jv]), -lim, lim)
        d.ctrl[:] = tau
        mujoco.mj_step(m, d)
        if abs(d.qpos[ip] - p0) > np.radians(TIP_DEG):
            return None
        if k * m.opt.timestep > seconds - 1.0:
            taus.append(tau.copy())
    return dict(zip(names, np.mean(taus, 0)))


def build(model_path, lo_mm=-80, hi_mm=80, step_mm=2, torques=True, log=print):
    m = load(model_path)
    if list(m.actuator(i).name for i in range(m.nu)) != [
            "hip_roll_L", "cam_L", "thigh_L", "hip_roll_R", "cam_R", "thigh_R"]:
        raise RuntimeError("actuator order differs from deploy/jointmap.py MODEL_ACTUATORS")
    d0, legs, ref, gap = reference(m)
    log("reference vs keyframe `stand`: " + json.dumps(
        {s: {k: round(v, 3) for k, v in g.items()} for s, g in gap.items()}))
    sol, feas, why = sweep(m, d0, legs, ref, lo_mm, hi_mm, step_mm)
    log("feasible %s mm; stops: %s" % (feas, why))
    jm = JointMap.load(DEPLOY_MAP)
    jq, _ = actuated(m)
    offs = sorted(sol)
    n0 = jm.to_norm_deg(np.zeros(m.nu))
    out = {"offset_mm": [float(o) for o in offs], "dnorm_deg": {}, "dmodel_rad": {},
           "dz_mm": [], "com_x_mm": [], "margin_heel_mm": [], "margin_toe_mm": [],
           "amps": {n: [] for n in MOTOR_NAMES if not n.endswith(".abd")},
           "nm": {n: [] for n in MOTOR_NAMES if not n.endswith(".abd")},
           "passive_rad": {}}
    dn, dm = [], []
    worst_resid = 0.0
    for o in offs:
        q = sol[o]
        dm.append(q[jq].copy())
        dn.append(jm.to_norm_deg(q[jq]) - n0)
        d = mujoco.MjData(m)
        d.qpos[:] = q
        mujoco.mj_kinematics(m, d)
        # pelvis height = minus the soles' drop relative to the torso (torso fixed in the solve)
        z = np.mean([sole_extent(m, d, legs[s])[2] for s in LEGS])
        out["dz_mm"].append(-(z - np.mean([ref[s]["z"] for s in LEGS])) * 1e3)
        cp = com_prediction(m, q, legs)
        for k in ("com_x_mm", "margin_heel_mm", "margin_toe_mm"):
            out[k].append(cp[k])
        tau, resid = static_torques(m, q, legs) if torques else (None, None)
        if resid is not None:
            worst_resid = max(worst_resid, resid)
        for i, act in enumerate(MODEL_TO_MOTOR):
            if act.endswith(".abd"):
                continue        # hip rolls: set by the feet's lateral squeeze, not determined here
            if tau is None:
                out["nm"][act].append(None)
                out["amps"][act].append(None)
                continue
            t = tau[m.actuator(i).name]
            out["nm"][act].append(t)
            out["amps"][act].append(jm.e[act]["sign"] * t / (jm.kt_joint[i] * jm.kt_efficiency))
        for s, leg in legs.items():
            for n, qi in zip(leg.names, leg.q):
                out["passive_rad"].setdefault("%s_%s" % (n, s), []).append(q[qi] - d0.qpos[qi])
        if o % 20 == 0:
            log("%+4d mm: dz %+5.1f mm, CoM %+5.1f mm (heel %+5.1f, toe %+5.1f), cam L/R %s" % (
                o, out["dz_mm"][-1], cp["com_x_mm"], cp["margin_heel_mm"], cp["margin_toe_mm"],
                "-" if tau is None else "%+.2f/%+.2f A" % (out["amps"]["left.cam"][-1], out["amps"]["right.cam"][-1])))
    dn, dm = np.array(dn), np.array(dm)
    for k, act in enumerate(MOTOR_NAMES):
        if act.endswith(".abd"):
            continue
        out["dnorm_deg"][act] = dn[:, k].tolist()
    for i in range(m.nu):
        a = m.actuator(i).name
        if not a.startswith("hip"):
            out["dmodel_rad"][a] = dm[:, i].tolist()
    torso_pitch = com_prediction(m, sol[0], legs)["torso_pitch_deg"]
    doc = {"model": os.path.relpath(model_path, ROOT), "model_sha256": sha256(model_path),
           "deploy_map_sha256": sha256(DEPLOY_MAP),
           "generated": datetime.datetime.now().isoformat(timespec="seconds"),
           "generator": "tools/twin/pelvis_lut.py",
           "ref": "STAND_POSE_DEG", "step_mm": step_mm, "feasible_mm": feas, "stop_reason": why,
           "ref_vs_keyframe_deg": gap,
           "torso_pitch_on_floor_deg": torso_pitch,
           "conventions": {
               "offset_mm": "+ = pelvis forward over the feet",
               "dnorm_deg": "normalized-degree offsets added to the standing pose, MOTOR_NAMES keys",
               "dz_mm": "+ = pelvis up",
               "com_x_mm": "whole-robot CoM relative to the soles' mid-point, + = forward",
               "nm": "static joint torque, model frame (MuJoCo actuator sign), keyed by motor",
               "amps": "the drive current that torque means, motor frame: sign * nm / (kt * %.2f)" % KT_EFFICIENCY,
               "torso_pitch_on_floor_deg": "torso pitch when the soles are flat on the floor (the "
                                           "reference foot is not exactly parallel to the torso)"},
           "torques_from": "quasi-static equilibrium on both soles (gravity, closed loops, each foot "
                           "half the weight under the CoM); null = CoM not over the soles",
           "torques_static_residual": worst_resid}
    doc.update(out)
    return doc


def _round(x):
    if isinstance(x, float):
        return round(x, 5)
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_round(v) for v in x]
    return x


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=None, help="plant XML (default: %s, the first that exists)" % " / ".join(MODELS))
    ap.add_argument("--lo", type=float, default=-80)
    ap.add_argument("--hi", type=float, default=80)
    ap.add_argument("--step", type=float, default=2)
    ap.add_argument("--no-torques", action="store_true")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    doc = build(a.model or default_model(), a.lo, a.hi, a.step, not a.no_torques)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(_round(doc), f, indent=1)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
