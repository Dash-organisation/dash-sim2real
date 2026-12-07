"""Check the provisional STAND-08 reset assets and action map."""

import json
from pathlib import Path
import sys
import unittest

import numpy as np

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))

from config import config_from_dict, config_to_dict, get_config
from env import BalanceEnv


class Stand08Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = get_config("stand08_quiet_provisional")
        cls.env = BalanceEnv(cls.cfg, 1)

    def test_squashed_actions_reach_the_per_joint_limits(self):
        cfg = self.cfg
        gravity, gyro = np.array([0., 0., -1.]), np.zeros(3)
        for action, gains in ((-1., cfg.kp_lo), (0., cfg.drive_kp), (1., cfg.kp_hi)):
            _, kp, _ = self.env.action_to_frame(np.full(18, action), gravity, gyro)
            np.testing.assert_allclose(kp, np.broadcast_to(gains, (6,)), rtol=1e-6)
        self.assertEqual(get_config("quiet_xshape_measured_fwd").kp_lo, 20.)
        restored = config_from_dict(json.loads(json.dumps(config_to_dict(cfg))))
        self.assertEqual(restored.kp_lo, cfg.kp_lo)

    def test_reference_and_reset_bank_use_the_provisional_home_window(self):
        plant = self.env.plant
        recorded_home = np.array([0., -4.2, 8., 0., 4., -8.5])
        np.testing.assert_allclose(np.rad2deg(plant.default_motor_pos), recorded_home, atol=.2)
        np.testing.assert_array_equal(plant.quiet_bank_counts, [64, 16, 16])
        for bank in plant.quiet_bank_meta["audits"].values():
            for rung in bank:
                for reset in rung:
                    self.assertLessEqual(abs(reset["pitch_offset_deg"]), 4.)
                    self.assertLessEqual(abs(reset["pelvis_x_offset_m"]), .02)
                    self.assertLess(reset["loop_max_m"], .0001)
