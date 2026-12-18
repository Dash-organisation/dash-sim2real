"""Replay the STAND-06 bundle offline from its reference and the five hardware starts."""

import argparse
import csv
import io
import json
from pathlib import Path
import subprocess
import sys

import jax
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "controller" / "deploy"
sys.path[:0] = [str(ROOT), str(ROOT / "BalanceRL"), str(DEPLOY)]

from bundle import Bundle
from config import get_config
from controller_balance import PolicyControllerBalance
from drive import live_command, pd_torque, torque_limit
from quiet_reset import ACT_NAMES
from standing_math import contacts
from tools.twin import pelvis_lut

# Path at LOG_REVISION; the folder is docs/sim2real/logs/2026-12-06_runs since 2026-12-18.
LOG_DIR = "docs/sim2real/Logs/DASH01_runs_2026-12-06"
HARDWARE_RUNS = {"R1": "093235", "R3": "095216", "R4": "095640", "R5": "095810", "R6": "100101"}
LOG_REVISION = "a6b6e11862029ddd0f978d1d3fec240fa6263c94"
BUNDLE = DEPLOY / "bundles" / "stand06_xshape_measured_fwd_best.npz"


def read_start(revision, stamp):
    filename = f"policyrun_20260823_{stamp}_{BUNDLE.name}"
    blob = subprocess.check_output(["git", "show", f"{revision}:{LOG_DIR}/{filename}"], cwd=ROOT)
    with np.load(io.BytesIO(blob), allow_pickle=False) as log:
        columns = json.loads(log["meta_json"].item())["columns"]
        expected = "t | pos6 | vel6 | tau6 | amps6 | temp6 | grav3 | gyro3 |"
        if not columns.startswith(expected) or ", ".join(ACT_NAMES) not in columns:
            raise ValueError(f"Unexpected telemetry columns in {filename}")
        row = log["data"][0].astype(float)
    if not (np.isfinite(row[:37]).all() and 0 <= row[0] < .025 and np.linalg.norm(row[31:34]) > .9):
        raise ValueError(f"Invalid first policy sample in {filename}")
    return row[1:7], row[31:34], row[34:37]


class Replay:
    def __init__(self, bundle):
        self.bundle = bundle
        self.cfg = cfg = get_config("quiet_xshape_measured_fwd")
        self.m = m = mujoco.MjModel.from_xml_path(str(ROOT / "BalanceRL" / cfg.model_path))
        self.legs = {side: pelvis_lut.Leg(m, side) for side in "LR"}
        self.floor_gid = m.geom("floor").id
        self.foot_gids = [leg.toe for leg in self.legs.values()]
        self.heel_gids = [leg.heel for leg in self.legs.values()]
        self.foot_bids = [leg.foot for leg in self.legs.values()]
        self.torso = m.body("torso").id
        self.qadr, self.dadr = pelvis_lut.actuated(m)
        self.roll, self.pitch, self.z = [m.joint(f"base_{j}").qposadr[0] for j in ("roll", "pitch", "z")]
        self.angular_dofs = [m.joint(f"base_{axis}").dofadr[0] for axis in ("roll", "pitch", "yaw")]
        self.gyro_adr = m.sensor("imu_gyro").adr[0]
        self.key = m.key("stand").id
        np.testing.assert_allclose(m.key_qpos[self.key, self.qadr], bundle["default_motor_pos"], atol=1e-7)
        self.steps_per_tick = round(bundle.control_dt / m.opt.timestep)
        self.peak, self.kt, self.resistance = [np.asarray(x) for x in (
            m.actuator_forcerange[:, 1], cfg.motor_kt_joint, cfg.motor_r_ohm)]
        self.delay_indices = np.asarray(live_command(
            np.arange(self.steps_per_tick), cfg.drive_delay_ms, np.arange(3), m.opt.timestep * 1000))
        self.torque = jax.jit(self._torque)

    def _torque(self, pos, vel, frame):
        limit = torque_limit(vel, self.peak, 1., self.kt, self.resistance, self.cfg.motor_bus_volts)
        return pd_torque(pos, vel, *frame, limit)

    def measure(self, data, imu):
        rotation = data.xmat[self.torso].reshape(3, 3)
        return dict(motor_pos=data.qpos[self.qadr], motor_vel=data.qvel[self.dadr],
                    motor_tau=data.actuator_force.copy(), grav=imu.apply(-rotation[2]),
                    gyro=imu.apply(data.sensordata[self.gyro_adr:self.gyro_adr + 3]))

    def run(self, start, bias_deg, writer):
        imu = Rotation.from_rotvec([0, -bias_deg, 0], degrees=True)
        m = self.m
        data = mujoco.MjData(m)
        mujoco.mj_resetDataKeyframe(m, data, self.key)
        mujoco.mj_forward(m, data)
        stand_height = data.xpos[self.torso, 2]
        if start is not None:
            pos, grav, gyro = start
            gx, gy, gz = imu.inv().apply(grav / np.linalg.norm(grav))
            data.qpos[self.qadr] = pos
            data.qpos[self.roll] = -np.arcsin(gy)
            data.qpos[self.pitch] = np.arctan2(gx, -gz)
            for leg in self.legs.values():
                closed, residual, _ = pelvis_lut.solve_leg(m, data, leg, pelvis_lut.PASSIVE)
                if not closed or pelvis_lut.out_of_range(leg, data):
                    raise ValueError(f"Cannot close leg {leg.side}, residual {residual:g} m")
            lowest = min(pelvis_lut.sole_extent(m, data, leg)[2] for leg in self.legs.values())
            data.qpos[self.z] -= lowest
            mujoco.mj_forward(m, data)
            rotation = data.xmat[self.torso].reshape(3, 3)
            jacobian = np.zeros((3, m.nv))
            mujoco.mj_jacBody(m, data, None, jacobian, self.torso)
            data.qvel[self.angular_dofs] = np.linalg.solve(
                jacobian[:, self.angular_dofs], rotation @ imu.inv().apply(gyro))
            mujoco.mj_forward(m, data)
            np.testing.assert_allclose(self.measure(data, imu)["grav"], grav / np.linalg.norm(grav), atol=1e-6)
        controller = PolicyControllerBalance(self.bundle)
        measured = self.measure(data, imu)
        initial_pitch = float(np.rad2deg(np.arcsin(measured["grav"][0])))
        controller.start(**measured)
        initial_frame = np.stack([controller.nominal, controller.kp0, controller.kd0])
        frames = [initial_frame] * 3
        initial_xy = data.xpos[self.torso, :2].copy()
        min_kp = np.full(m.nu, np.inf)
        max_error = np.zeros(m.nu)
        floor_s = None
        fallen = False
        for _ in range(round(10 / self.bundle.control_dt)):
            measured = self.measure(data, imu)
            cmd = controller.step(**measured)
            error_deg = np.rad2deg(measured["motor_pos"] - cmd.target)
            writer.writerow([data.time, np.rad2deg(data.qpos[self.pitch]), *cmd.kp, *error_deg])
            min_kp = np.minimum(min_kp, cmd.kp)
            max_error = np.maximum(max_error, np.abs(error_deg))
            if floor_s is None and cmd.kp[2] <= controller.kp_lo + .001:
                floor_s = data.time
            frames = [np.stack([cmd.target, cmd.kp, cmd.kd]), *frames[:-1]]
            for index in self.delay_indices:
                data.ctrl[:] = self.torque(data.qpos[self.qadr], data.qvel[self.dadr], frames[index])
                mujoco.mj_step(m, data)
            mujoco.mj_forward(m, data)
            torso_z = data.xmat[self.torso, 8]
            finite = np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
            fallen = bool(not finite or np.abs(data.qvel).max() >= 200
                          or torso_z < np.sqrt(.5) or data.xpos[self.torso, 2] < .65 * stand_height
                          or contacts(data, self, self.cfg)["floor_violation"])
            if fallen:
                break
        return dict(start_pitch_deg=initial_pitch, elapsed_s=round(data.time, 3), fallen=fallen,
                    torso_delta_xy_m=(data.xpos[self.torso, :2] - initial_xy).round(3).tolist(),
                    thigh_l_floor_s=None if floor_s is None else round(floor_s, 3),
                    min_kp=min_kp.round(2).tolist(), max_error_deg=max_error.round(2).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-revision", default=LOG_REVISION)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    replay = Replay(Bundle.load(BUNDLE))
    starts = {"reference": None, **{name: read_start(args.log_revision, stamp)
                                    for name, stamp in HARDWARE_RUNS.items()}}
    fields = ["time_s", "torso_pitch_deg", *[f"kp_{name}" for name in ACT_NAMES],
              *[f"error_deg_{name}" for name in ACT_NAMES]]
    summary = {}
    for name, start in starts.items():
        for bias in (0., -3.6):
            key = f"{name}_{bias:g}deg_bias"
            with (args.output / f"{key}.csv").open("w", newline="") as trace:
                writer = csv.writer(trace)
                writer.writerow(fields)
                summary[key] = replay.run(start, bias, writer)
            print(key, json.dumps(summary[key]), flush=True)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
