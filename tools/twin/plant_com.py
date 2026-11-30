#!/usr/bin/env python3
"""Whole-robot centre of mass of a standing plant, in the torso frame, at a given joint pose. Off-robot.

Compares a plant with the plumb-line measurement (hang_com.py), which is taken with the robot in the
SET_POS start pose: model 0 rad to within a few degrees. The closed loops (rods, achilles) must be
re-solved for that pose, so the pose is reached by continuation from the plant's `stand` keyframe:
gravity and contacts off, base frozen, the 6 motors pinned along a ramp, the passive joints pulled
along by the loop constraints, velocities zeroed every step.

Pose arguments are the LEFT leg's angles in degrees; the right leg is mirrored (axes along -y), as in
RLframework/model/make_plant.py:mirror_targets.

Usage:
  python3 tools/twin/plant_com.py BalanceRL/model/stand_xshape.xml [more.xml] [--cam -1.5 --thigh 2.6 --hip 0]
  python3 tools/twin/plant_com.py ... --keyframe          # CoM at the stand keyframe as is
"""
import argparse
import copy

import mujoco
import numpy as np

ACTUATED = ["hip_roll_L", "cam_L", "thigh_L", "hip_roll_R", "cam_R", "thigh_R"]


def com_in_torso(model, data):
    torso = model.body("torso").id
    c = data.subtree_com[0]   # world body: the whole robot
    return data.xmat[torso].reshape(3, 3).T @ (c - data.xpos[torso])


def pose_com(model, targets_rad=None, n_ramp=2000, n_hold=1000):
    """CoM in the torso frame and worst loop-closure error [m] at the given actuated pose."""
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, model.key("stand").id)
    mujoco.mj_forward(model, data)
    if targets_rad is None:
        return com_in_torso(model, data), loop_error(model, data)
    model = _copy_without_gravity_or_contacts(model)
    adr = [model.joint(n).qposadr[0] for n in ACTUATED]
    free = slice(0, 7)
    start, base = data.qpos[adr].copy(), data.qpos[free].copy()
    targets = np.asarray(targets_rad, float)
    data.ctrl[:] = 0
    for i in range(n_ramp + n_hold):
        a = min(1.0, (i + 1) / n_ramp)
        data.qpos[adr] = start + a * (targets - start)
        data.qpos[free] = base
        data.qvel[:] = 0
        mujoco.mj_step(model, data)
    data.qpos[adr] = targets
    data.qpos[free] = base
    data.qvel[:] = 0
    mujoco.mj_forward(model, data)
    return com_in_torso(model, data), loop_error(model, data)


def loop_error(model, data):
    err = 0.
    for i in range(model.neq):
        if model.eq_type[i] != mujoco.mjtEq.mjEQ_CONNECT:
            continue
        s1, s2 = model.eq_obj1id[i], model.eq_obj2id[i]
        if model.eq_objtype[i] == mujoco.mjtObj.mjOBJ_SITE:
            err = max(err, float(np.linalg.norm(data.site_xpos[s1] - data.site_xpos[s2])))
    return err


def _copy_without_gravity_or_contacts(model):
    m = copy.copy(model)
    m.opt.gravity[:] = 0
    m.opt.disableflags |= mujoco.mjtDisableBit.mjDSBL_CONTACT
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("models", nargs="+")
    ap.add_argument("--hip", type=float, default=0.0, help="left hip roll [deg]")
    ap.add_argument("--cam", type=float, default=-1.5, help="left cam [deg]")
    ap.add_argument("--thigh", type=float, default=2.6, help="left thigh [deg]")
    ap.add_argument("--keyframe", action="store_true", help="use the stand keyframe instead of the pose")
    a = ap.parse_args()
    q = np.radians([a.hip, a.cam, a.thigh])
    targets = None if a.keyframe else np.array([q[0], q[1], q[2], -q[0], -q[1], -q[2]])
    where = "stand keyframe" if a.keyframe else f"pose hip {a.hip:+.1f} / cam {a.cam:+.1f} / thigh {a.thigh:+.1f} deg (left; right mirrored)"
    print(f"CoM in the torso frame [mm], {where}")
    for path in a.models:
        model = mujoco.MjModel.from_xml_path(path)
        c, err = pose_com(model, targets)
        print(f"  {path}: x {c[0]*1e3:+7.2f}  y {c[1]*1e3:+7.2f}  z {c[2]*1e3:+8.2f}   "
              f"(mass {model.body_mass.sum():.3f} kg, loop error {err*1e3:.2f} mm)")


if __name__ == "__main__":
    main()
