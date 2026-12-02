"""Check the measured-plant pose-tracking assets and episode randomizations."""

from pathlib import Path
import sys
import unittest

import jax
import jax.numpy as jnp
import numpy as np

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))

from config import get_config
from plant import Plant, draw_plant


class Stand06Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = get_config('quiet_xshape_measured_fwd')
        cls.plant = Plant(cls.cfg)

    def test_pose_bank_stays_inside_start_window(self):
        for entries in self.plant.quiet_bank_meta['audits'].values():
            for level in entries:
                for pose in level:
                    self.assertLessEqual(abs(pose['pelvis_x_offset_m']), .02)
                    self.assertLessEqual(abs(pose['pitch_offset_deg']), 2.)
                    self.assertLess(pose['loop_max_m'], .0001)

    def test_gain_and_pitch_are_stable_within_episode_and_vary_between_episodes(self):
        cfg = get_config('quiet_xshape_measured_fwd', dr_imu_rot_deg=0.)
        draw = jax.jit(jax.vmap(lambda key: draw_plant(key, cfg, self.plant, 1.)))
        keys = jax.random.split(jax.random.PRNGKey(1), 32)
        episodes = draw(keys)
        np.testing.assert_array_equal(episodes.kp_scale, episodes.kv_scale)
        np.testing.assert_array_equal(episodes.kp_scale, draw(keys).kp_scale)
        np.testing.assert_array_equal(episodes.imu_R, draw(keys).imu_R)
        self.assertGreater(float(jnp.ptp(episodes.kp_scale, axis=1).min()), 0.)
        self.assertGreaterEqual(float(episodes.kp_scale.min()), .82/.85)
        self.assertLessEqual(float(episodes.kp_scale.max()), .98/.85)
        pitch = np.rad2deg(np.arctan2(-episodes.imu_R[:, 0, 2], episodes.imu_R[:, 0, 0]))
        self.assertGreater(float(np.ptp(pitch)), 1.)
        self.assertGreaterEqual(float(pitch.min()), -7.6)
        self.assertLessEqual(float(pitch.max()), .4)

    def test_new_randomizations_default_to_identity_and_respect_disabled_dr(self):
        key = jax.random.PRNGKey(2)
        legacy = get_config('stand_xshape')
        self.assertEqual(legacy.dr_effective_gain_range, (1., 1.))
        self.assertEqual(legacy.dr_imu_pitch_bias_deg, (0., 0.))
        for cfg in (legacy, get_config('quiet_xshape_measured_fwd', dr_enable=False)):
            episode = draw_plant(key, cfg, self.plant, 1.)
            np.testing.assert_array_equal(episode.kp_scale, np.ones(6))
            np.testing.assert_array_equal(episode.kv_scale, np.ones(6))
            np.testing.assert_array_equal(episode.imu_R, np.eye(3))
