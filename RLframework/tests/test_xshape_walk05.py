"""WALK-05 preset: the right plant, a slow walking command, and gains the robot accepts."""

import unittest

import mujoco
import numpy as np

from RLframework.config import get_config
from RLframework.plant import Plant


class XshapeWalk05Tests(unittest.TestCase):
    def setUp(self):
        self.c = get_config("xshape_walk05")

    def test_plant_loads_without_meshes_and_has_both_loops(self):
        p = Plant(self.c)
        self.assertEqual((p.m.nq, p.m.nu, p.m.neq), (20, 6, 4))
        self.assertEqual(len(p.loop_sites), 8)
        self.assertEqual(p.m.nmesh, 0)
        d = mujoco.MjData(p.m)
        mujoco.mj_resetDataKeyframe(p.m, d, p.key_id)
        mujoco.mj_forward(p.m, d)
        self.assertLess(np.abs(d.efc_pos[d.efc_type == mujoco.mjtConstraint.mjCNSTR_EQUALITY]).max(), 1e-3)
        self.assertGreater(p.height_stand, self.c.height_floor_m)
        self.assertGreater(self.c.height_floor_m, self.c.term_height)

    def test_commands_are_slow_and_the_evaluation_is_half_a_metre_per_second(self):
        c = self.c
        np.testing.assert_allclose(np.array(c.cmd_range) * c.v_max, (0.25, 0.625))
        self.assertAlmostEqual(c.clearance_eval_cmd * c.v_max, 0.5)
        self.assertGreater(c.stance_ratio_final, 0.5)

    def test_gain_range(self):
        c = self.c
        kp, kd = np.array(c.drive_kp), np.array(c.drive_kd)
        np.testing.assert_allclose((kp / c.imp_kp_dn)[[1, 2, 4, 5]], 125.0)
        np.testing.assert_allclose(kd / c.imp_kd_dn, 1.0)
        np.testing.assert_allclose(kd * c.imp_kd_up, 3.5)

    def test_older_presets_keep_their_evaluation(self):
        for name in ("cad_v2_clearance01", "cad_v2_clearance02"):
            self.assertEqual(get_config(name).clearance_eval_cmd, 0.0)


if __name__ == "__main__":
    unittest.main()
