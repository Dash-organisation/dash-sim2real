"""Project measured stance angles onto a loaded simulation equilibrium."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "BalanceRL")]

from pose_reference import features
from RLframework.model.make_cad_v2_plant import solve_loaded_stance
from standing_math import sole_centers
from tools.twin import pelvis_lut


MODEL_DIR = ROOT / "BalanceRL" / "model"
MODEL = "xshape_measured_fwd"
MEASURED_DEG = (0., -5.70, 8.40, 0., 5.35, -8.55)
HOME_DEC06_DEG = (0., -4.20, 8.00, 0., 4.00, -8.50)


def simulation_xml(path):
    root = ET.parse(path).getroot()
    if root.find("compiler").get("inertiafromgeom") != "false" or any(
        body.find("inertial") is None for body in root.findall(".//body")
    ):
        raise ValueError("The measured plant must supply all body inertias explicitly")
    for parent in root.iter():
        for mesh in parent.findall("mesh"):
            parent.remove(mesh)
        for geom in parent.findall("geom[@type='mesh']"):
            if geom.get("contype") != "0" or geom.get("conaffinity") != "0":
                raise ValueError("A contact mesh is required by this plant")
            parent.remove(geom)
    return root


def forward_stance(model, legs, measured_deg=MEASURED_DEG):
    data = mujoco.MjData(model)
    mujoco.mj_resetDataKeyframe(model, data, model.key("stand").id)
    data.qpos[[0, 1, 3, 4, 5]] = 0.
    motors, _ = pelvis_lut.actuated(model)
    data.qpos[motors] = np.deg2rad(measured_deg)
    for leg in legs.values():
        closed, gap, _ = pelvis_lut.solve_leg(model, data, leg, pelvis_lut.PASSIVE)
        if not closed or pelvis_lut.out_of_range(leg, data):
            raise ValueError(f"Cannot close measured leg {leg.side} (loop residual {gap:g} m)")
    seed = pelvis_lut.on_floor(model, data.qpos, legs).qpos.copy()
    pads = [gid for leg in legs.values() for gid in (leg.toe, leg.heel)]
    free = np.array([i for i in range(model.nq) if i not in (0, 1, 5)])

    def residual(values):
        data.qpos[free] = values
        mujoco.mj_kinematics(model, data)
        delta = data.qpos - seed
        loops = data.site_xpos[model.eq_obj1id] - data.site_xpos[model.eq_obj2id]
        rotation = data.geom_xmat[pads].reshape(-1, 3, 3)
        gaps = data.geom_xpos[pads, 2] - np.sum(
            np.abs(rotation[:, 2]) * model.geom_size[pads], axis=1)
        return np.r_[loops.ravel() * 1e5, rotation[:, :2, 2].ravel() * 1e4,
                     (gaps + .0001) * 1e5, delta[motors] * 100, delta[3:5] * 20, delta[free]]

    data.qpos[:] = seed
    fit = least_squares(residual, seed[free], bounds=(seed[free] - .05, seed[free] + .05),
                        max_nfev=400, x_scale="jac", gtol=1e-10, ftol=1e-10, xtol=1e-10)
    fit_residual = residual(fit.x)
    if not fit.success or np.abs(fit_residual[:24]).max() > .01:
        raise ValueError("Could not fit both soles to the floor near the measured pose")
    torques, _ = pelvis_lut.static_torques(model, data.qpos, legs)
    initial = np.array([torques[model.actuator(i).name] for i in range(model.nu)])
    qpos, command, torque, audit = solve_loaded_stance(model, data.qpos.copy(), initial)
    return qpos, command, torque, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home-dec06", action="store_true",
                        help="project the 6 December P5 Home measurement onto the rigid twin")
    home_dec06 = parser.parse_args().home_dec06
    name = "xshape_measured_home_dec06" if home_dec06 else MODEL
    measured_deg = HOME_DEC06_DEG if home_dec06 else MEASURED_DEG
    source = ("6 December P5 measured angles projected onto the rigid twin" if home_dec06 else
              "30 November measured angles projected onto loaded contacts")
    pitch_window = 4. if home_dec06 else 2.
    root = simulation_xml(MODEL_DIR / "stand_xshape_measured.xml")
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    legs = {side: pelvis_lut.Leg(model, side) for side in "LR"}
    qpos, command, torque, audit = forward_stance(model, legs, measured_deg)
    motors, _ = pelvis_lut.actuated(model)
    for path, values in (
        ("custom/numeric[@name='nominal_ctrl']", qpos[motors]),
        ("custom/numeric[@name='nominal_cmd']", command),
        ("keyframe/key[@name='stand']", qpos),
    ):
        attribute = "qpos" if path.startswith("keyframe") else "data"
        root.find(path).set(attribute, " ".join(format(value, ".15g") for value in values))
    root.set("model", "standing_compare_" + name)
    ET.indent(root, space="  ")
    xml = (ET.tostring(root, encoding="unicode") + "\n").encode("utf-8")
    (MODEL_DIR / f"stand_{name}.xml").write_bytes(xml)

    data = mujoco.MjData(model)
    data.qpos[:] = qpos
    mujoco.mj_forward(model, data)
    body = model.body("torso").id
    pads = SimpleNamespace(m=model, foot_gids=[leg.toe for leg in legs.values()],
                           heel_gids=[leg.heel for leg in legs.values()])
    target = features(qpos[motors], data.xmat[body].reshape(3, 3), data.xpos[body],
                      sole_centers(data, pads))
    record = dict(model=name, source=source,
                  model_sha256=hashlib.sha256(xml).hexdigest(), measured_deg=measured_deg,
                  projected_deg=np.rad2deg(qpos[motors]).tolist(), torso_pitch_deg=np.rad2deg(qpos[4]),
                  nominal_command_rad=command.tolist(), holding_torque_nm=torque.tolist(),
                  equilibrium=audit, reset_window=dict(pelvis_x_m=.02, pitch_deg=pitch_window),
                  features={key: np.asarray(value).tolist() for key, value in target.items()},
                  reference_qpos_for_visualization_only=qpos.tolist())
    reference = json.dumps(record, indent=2) + "\n"
    (MODEL_DIR / f"quiet_{name}.json").write_bytes(reference.encode("utf-8"))
    print(reference)


if __name__ == "__main__":
    main()
