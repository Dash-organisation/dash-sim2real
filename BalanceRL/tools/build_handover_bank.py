"""Build standing resets by settling in MuJoCo with the bundle's MIT handover frame."""

import argparse
import json
from pathlib import Path
import sys

import mujoco
import numpy as np
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "BalanceRL")]
from config import get_config
from quiet_reset import Generator, digest
from tools.twin import pelvis_lut


SETTLE_S = .5
ZERO_LIMIT_DEG = np.array([.5, 1., 1., .5, 1., 1.])


def forward_table(generator):
    m, d = generator.m, generator.d
    generator.set(generator.q0)
    legs = {side: pelvis_lut.Leg(m, side) for side in "LR"}
    reference = {}
    for side, leg in legs.items():
        heel, toe, z = pelvis_lut.sole_extent(m, d, leg)
        mid = np.array([.5 * (heel + toe), d.geom_xpos[leg.toe, 1], z])
        local = d.xmat[leg.foot].reshape(3, 3).T @ (mid - d.xpos[leg.foot])
        reference[side] = dict(pitch=pelvis_lut.foot_pitch(d, leg), local=local, x=mid[0])
    solutions, limits, reasons = pelvis_lut.sweep(m, d, legs, reference, -20., 20., .5)
    if limits != [-20., 20.]:
        raise ValueError(f"Requested forward pelvis window is infeasible: {limits}, {reasons}")
    offsets = np.array(sorted(solutions))
    return legs, offsets, np.stack([solutions[x] for x in offsets])


def start_pose(generator, legs, row, motor_error):
    m, d = generator.m, generator.d
    q = row.copy()
    q[generator.act] += motor_error
    generator.set(q)
    for leg in legs.values():
        ok, gap, _ = pelvis_lut.solve_leg(m, d, leg, pelvis_lut.PASSIVE)
        if not ok or pelvis_lut.out_of_range(leg, d):
            raise ValueError(f"Perturbed leg {leg.side} is infeasible, loop gap {gap:.3g} m")
    q = pelvis_lut.on_floor(m, d.qpos, legs).qpos.copy()
    roll, z = generator.base[[3, 2]]

    def gap_difference(roll_rad):
        q[roll] = roll_rad
        generator.set(q)
        return np.diff(generator.gaps())[0]

    centre = q[roll]
    q[roll] = brentq(gap_difference, centre - .08, centre + .08)
    generator.set(q)
    q[z] -= generator.gaps().mean() + .0001
    generator.set(q)
    limited = m.jnt_limited.astype(bool)
    angles = q[m.jnt_qposadr[limited]]
    lower, upper = m.jnt_range[limited].T
    if (np.abs(generator.loops()).max() > 1e-6 or np.abs(generator.gaps() + .0001).max() > 1e-6
        or not ((angles >= lower) & (angles <= upper)).all()):
        raise ValueError("The perturbed pose does not satisfy the joint or contact geometry")
    return q


def tangent_velocity(generator, motor_rates, motor_dofs):
    m, d = generator.m, generator.d
    free = np.setdiff1d(np.arange(6, m.nv), motor_dofs)
    lhs, rhs = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    jac = []
    for first, second in generator.sites:
        mujoco.mj_jacSite(m, d, lhs, None, first)
        mujoco.mj_jacSite(m, d, rhs, None, second)
        jac.append(lhs - rhs)
    constraint = np.concatenate(jac, axis=0)
    velocity = np.zeros(m.nv)
    velocity[motor_dofs] = motor_rates
    velocity[free] = np.linalg.lstsq(constraint[:, free], -constraint @ velocity, rcond=None)[0]
    np.testing.assert_allclose(constraint @ velocity, 0., atol=1e-7)
    return velocity


def build(cfg, count, heldout):
    package = ROOT / "BalanceRL"
    model = package / cfg.model_path
    reference = package / cfg.quiet_reference_path
    g = Generator(model, reference)
    m, d = g.m, g.d
    m.opt.disableflags |= int(mujoco.mjtDisableBit.mjDSBL_AUTORESET)
    legs, offsets, table = forward_table(g)
    _, motor_dofs = pelvis_lut.actuated(m)
    mass, inertia, ipos = m.body_mass.copy(), m.body_inertia.copy(), m.body_ipos.copy()
    kp, kd = np.asarray(cfg.drive_kp), np.asarray(cfg.drive_kd)
    kt, resistance = np.asarray(cfg.motor_kt_joint), np.asarray(cfg.motor_r_ohm)
    peak = m.actuator_forcerange[:, 1].copy()
    nominal = m.numeric("nominal_cmd").data.copy()
    samples = {}
    for split, seed, size in [('train', 7201, count), ('probe', 8201, heldout), ('test', 9201, heldout)]:
        rng = np.random.default_rng(seed)
        rows = []
        for _ in range(size):
            dx = rng.uniform(-20., 20.)
            seed_q = np.array([np.interp(dx, offsets, values) for values in table.T])
            error_deg = rng.uniform(-1., 1., 6)
            q = start_pose(g, legs, seed_q, np.deg2rad(error_deg))
            rate = rng.uniform(-.05, .05, 6)
            v = tangent_velocity(g, rate, motor_dofs)
            joint_zero = np.deg2rad(rng.uniform(-ZERO_LIMIT_DEG, ZERO_LIMIT_DEG))
            scale, com_x = rng.uniform(.95, 1.05), rng.uniform(-.015, .015)
            m.body_mass[:] = scale * mass
            m.body_inertia[:] = scale * inertia
            m.body_ipos[:] = ipos
            m.body_ipos[g.bid, 0] += com_x * mass.sum() / mass[g.bid]
            mujoco.mj_setConst(m, d)
            mujoco.mj_resetData(m, d)
            d.qpos[:], d.qvel[:] = q, v
            mujoco.mj_forward(m, d)
            for _ in range(round(SETTLE_S / m.opt.timestep)):
                qd = d.qvel[motor_dofs]
                voltage = np.maximum(cfg.motor_bus_volts - kt * np.abs(qd), 0.)
                limit = np.minimum(peak, kt * voltage / resistance)
                drive = kp * (nominal + joint_zero - d.qpos[g.act]) - kd * qd
                d.ctrl[:] = np.clip(drive, -limit, limit)
                mujoco.mj_step(m, d)
            mujoco.mj_forward(m, d)
            tilt = np.rad2deg(np.arccos(np.clip(d.xmat[g.bid, 8], -1., 1.)))
            if (not np.isfinite(d.qpos).all() or not np.isfinite(d.qvel).all()
                or np.abs(d.qvel).max() >= 200 or tilt > 45.
                or d.qpos[g.base[2]] < .65 * g.q0[g.base[2]]):
                raise ValueError(f"Unstable 0.5 s handover at {dx:.2f} mm, tilt {tilt:.1f} deg")
            rows.append(dict(qpos=d.qpos.copy(), qvel=d.qvel.copy(), tau=d.ctrl.copy(),
                             mass_scale=scale, com_x=com_x, joint_zero=joint_zero,
                             start_qpos=q, start_qvel=v, motor_error_deg=error_deg, pelvis_mm=dx,
                             hip_height=d.qpos[g.base[2]], tilt_deg=tilt, elapsed_s=d.time))
        samples.update({f"{split}_{key}": np.array([row[key] for row in rows]) for key in rows[0]})
        print(f"{split}: {size} starts, pelvis {min(r['pelvis_mm'] for r in rows):+.1f} to "
              f"{max(r['pelvis_mm'] for r in rows):+.1f} mm, max handover tilt "
              f"{max(r['tilt_deg'] for r in rows):.1f} deg", flush=True)
    meta = dict(model_sha256=digest(model), reference_sha256=digest(reference), settle_s=SETTLE_S,
                table_window_mm=[-20., 20.], motor_noise_deg=1., joint_zero_limit_deg=ZERO_LIMIT_DEG.tolist(),
                motor_velocity_rad_s=.05, com_x_m=.015, mass_fraction=.05, drive_kp=list(cfg.drive_kp),
                drive_kd=list(cfg.drive_kd), law="constant bundle MIT handover frame, torso free")
    return samples, meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=int, default=512)
    parser.add_argument("--heldout", type=int, default=96)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cfg = get_config("stand07_handover")
    arrays, meta = build(cfg, args.train, args.heldout)
    path = args.out or ROOT / "BalanceRL" / cfg.handover_bank
    np.savez_compressed(path, **arrays, meta=np.array(json.dumps(meta)))
    print(path, flush=True)


if __name__ == "__main__":
    main()
