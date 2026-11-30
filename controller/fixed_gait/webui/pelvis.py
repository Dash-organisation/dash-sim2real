"""The pelvis fore-aft table for MANUAL's pelvis slider (plan DASH01_plan_curseur_bassin_2026-11-30).

The table is built offline on the MuJoCo standing plant by tools/twin/pelvis_lut.py (closed-chain
IK: soles parallel to the torso, sole mid-point slid under the pelvis) and shipped as
data/pelvis_lut.json. For an offset in mm (+ = pelvis forward over the feet) it gives the four
cam / thigh offsets in NORMALIZED degrees to add to the standing pose, and the model's prediction
(CoM over the soles, holding currents, pelvis height).

Its normalized offsets are only right for the deploy_map.json signs it was built against, so a
table whose `deploy_map_sha256` no longer matches is refused rather than used: a flipped sign would
move a foot the wrong way, i.e. tip the robot instead of balancing it.

Pure numpy, no daemon state: the daemon owns the ramp and the guards.
"""
import hashlib
import json
import math
import os

import numpy as np

import paths

LUT_FILE = os.path.join(paths.DATA, "pelvis_lut.json")
DEPLOY_MAP = os.path.join(paths.DEPLOY, "deploy_map.json")
JOINTS = ("left.cam", "left.thigh", "right.cam", "right.thigh")
PREDICTED = ("dz_mm", "com_x_mm", "margin_heel_mm", "margin_toe_mm")


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _arr(v):
    return np.array([np.nan if x is None else float(x) for x in v], float)


class PelvisLut:
    def __init__(self, doc):
        self.doc = doc
        self.offset = np.asarray(doc["offset_mm"], float)
        if self.offset.size < 2 or np.any(np.diff(self.offset) <= 0):
            raise ValueError("offset_mm must be increasing")
        self.step = float(doc.get("step_mm", 2.0))
        lo, hi = doc.get("feasible_mm", [self.offset[0], self.offset[-1]])
        self.feasible = (max(float(lo), self.offset[0]), min(float(hi), self.offset[-1]))
        self.dnorm = {n: _arr(doc["dnorm_deg"][n]) for n in JOINTS}
        self.pred = {k: _arr(doc[k]) for k in PREDICTED if k in doc}
        self.amps = {n: _arr(v) for n, v in (doc.get("amps") or {}).items() if n in JOINTS}
        self.nm = {n: _arr(v) for n, v in (doc.get("nm") or {}).items() if n in JOINTS}
        for name, v in list(self.dnorm.items()) + list(self.pred.items()):
            if v.size != self.offset.size:
                raise ValueError(f"{name}: {v.size} values for {self.offset.size} offsets")

    @classmethod
    def load(cls, path=LUT_FILE, deploy_map=DEPLOY_MAP):
        """(lut, "") or (None, why). Refuses a table built against another deploy_map.json."""
        if not os.path.exists(path):
            return None, ("no pelvis table (data/pelvis_lut.json): build it with "
                          "tools/twin/pelvis_lut.py")
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            lut = cls(doc)
        except (OSError, ValueError, KeyError, TypeError) as e:
            return None, f"pelvis table unreadable: {e}"
        try:
            sha = _sha256(deploy_map)
        except OSError:
            return None, "deploy_map.json is missing: the pelvis table's signs cannot be checked"
        if doc.get("deploy_map_sha256") != sha:
            return None, ("pelvis table is stale: built for another deploy_map.json (its joint "
                          "signs may differ) -- rebuild it with tools/twin/pelvis_lut.py")
        return lut, ""

    def snap(self, mm):
        """Round to the table's step."""
        return round(float(mm) / self.step) * self.step

    def inside(self, mm):
        return self.feasible[0] - 1e-9 <= mm <= self.feasible[1] + 1e-9

    def offsets(self, mm):
        """{motor: normalized-degree offset} for the four sagittal joints at `mm` (linear)."""
        return {n: float(np.interp(mm, self.offset, v)) for n, v in self.dnorm.items()}

    def predict(self, mm):
        """The model's prediction at `mm`: CoM / margins / dz (mm), and per-joint current (A,
        motor frame) and torque (N*m, model frame). None where the table has none (tips)."""
        def f(v):
            x = float(np.interp(mm, self.offset, v))
            return None if math.isnan(x) else round(x, 2)
        out = {k: f(v) for k, v in self.pred.items()}
        out["amps"] = {n: f(v) for n, v in self.amps.items()}
        out["nm"] = {n: f(v) for n, v in self.nm.items()}
        return out

    def info(self):
        d = self.doc
        return {"feasible_mm": list(self.feasible), "step_mm": self.step, "model": d.get("model"),
                "generated": d.get("generated"), "ref": d.get("ref"),
                "torso_pitch_on_floor_deg": d.get("torso_pitch_on_floor_deg")}


def stats(samples, keys):
    """{key: {"mean", "std"}} over a list of flat dicts (None / NaN entries skipped)."""
    out = {}
    for k in keys:
        v = np.array([s[k] for s in samples if s.get(k) is not None], float)
        v = v[np.isfinite(v)]
        out[k] = (None if v.size == 0 else
                  {"mean": round(float(v.mean()), 4), "std": round(float(v.std()), 4), "n": int(v.size)})
    return out
