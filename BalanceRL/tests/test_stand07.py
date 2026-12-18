"""Checks for the phased disturbance and baseline gate in STAND-07."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import jax
import jax.numpy as jnp
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drive import live_command
from config import get_config
from env import BalanceEnv, EnvParams
from plant import Override, resolve
import recovery_eval
from stand07_eval import update


class Stand07Tests(unittest.TestCase):
    def test_delays_crossing_twenty_ms_can_use_the_third_previous_frame(self):
        frames = jnp.array([10., 9., 8., 7.])
        self.assertEqual(float(live_command(0, 22., frames)), 7.)
        self.assertEqual(float(live_command(1, 22., frames)), 7.)
        self.assertEqual(float(live_command(2, 22., frames)), 8.)
        self.assertEqual(float(live_command(0, 20., frames)), 8.)
        self.assertEqual(float(live_command(8, 6., frames)), 10.)

    def test_promotion_requires_two_direction_balanced_probes_with_quiet_preserved(self):
        parent = dict(completion=.9, exact_completion=1.)
        trainer = SimpleNamespace(
            cur=dict(stand07_parent_quiet=parent, push_stage=0, push_level=.10),
            env=SimpleNamespace(plant=SimpleNamespace(total_mass=15.)),
        )
        good = dict(hard_trials=200, hard_rate=.95, sector_rates=[.90]*8, no_push=parent)
        weak_sector = dict(good, sector_rates=[.90]*7 + [.76])
        quiet_regression = dict(good, no_push=dict(completion=.92, exact_completion=.94))
        for bad in (weak_sector, quiet_regression):
            self.assertIsNone(update(trainer, good))
            self.assertIsNone(update(trainer, bad))
            self.assertEqual(trainer.cur['probe_streak'], 0)
        self.assertIsNone(update(trainer, good))
        self.assertEqual(update(trainer, good), 'nominal force ceiling -> 30 N')
        self.assertEqual(trainer.cur['push_level'], .20)

    def test_policy_reset_uses_the_settled_pose_and_its_calibration_draw(self):
        cfg = get_config('stand07_handover')
        env = BalanceEnv(cfg, 2)
        with np.load(resolve(cfg.handover_bank), allow_pickle=False) as bank:
            for split in ('train', 'probe', 'test'):
                np.testing.assert_allclose(bank[f'{split}_elapsed_s'], .5, atol=1e-12, rtol=0)
                self.assertLessEqual(np.abs(bank[f'{split}_pelvis_mm']).max(), 20.)
                self.assertLessEqual(np.abs(bank[f'{split}_motor_error_deg']).max(), 1.)
                self.assertLessEqual(np.abs(bank[f'{split}_start_qvel'][:, env.plant.act_dadr]).max(), .05)
            states, _ = env.reset(jax.random.PRNGKey(0), EnvParams(pose_split=2.),
                                  Override(pose_index=jnp.arange(2)))
            np.testing.assert_allclose(states.data.qpos, bank['test_qpos'][:2], rtol=0, atol=1e-7)
            np.testing.assert_allclose(states.data.qvel, bank['test_qvel'][:2], rtol=0, atol=1e-7)
            np.testing.assert_allclose(states.draw.joint_zero, bank['test_joint_zero'][:2], atol=1e-8)
            np.testing.assert_allclose(states.draw.mass_scale, bank['test_mass_scale'][:2], rtol=0, atol=1e-7)
            np.testing.assert_allclose(states.draw.com_shift[:, 0], bank['test_com_x'][:2], atol=1e-8)
            expected = env.nominal[None] + states.draw.joint_zero
            np.testing.assert_allclose(states.cmd_buf[:, 0, :6], expected, atol=1e-8)

    def test_upright_evaluation_counts_completion_with_and_without_a_pose_hold(self):
        cfg = get_config('stand07_handover_relaxed')
        env = SimpleNamespace(n_envs=7, max_steps=3000)
        fallen = np.array([False, False, False, True, False, False, False])
        outside = np.array([False, False, False, False, True, False, False])
        completed = ~(fallen | outside)
        ended = np.where(completed, env.max_steps, 1200)
        returned = np.array([False, False, True, False, False, False, False])
        final_quiet = np.array([True, False, True, False, False, True, False])
        zeros = np.zeros(env.n_envs)
        values = (zeros.astype(bool), returned, final_quiet, ended, fallen, outside, *([zeros] * 11))
        stats = SimpleNamespace(mean=0., var=1., count=1.)
        with TemporaryDirectory() as folder:
            agent = SimpleNamespace(cfg=cfg, eval_env=env, params=None, stats=stats,
                                    step=0, run=Path(folder), cur={'push_level': .10})
            agent._recovery_eval_run = (lambda *args: values, None)
            result = recovery_eval.evaluate(agent)

        self.assertEqual(result['per_trial']['passed'], completed.tolist())
        self.assertEqual(result['pushed_completion_rate'], 4/6)
        self.assertEqual(result['push_recovery_rate'], 1/6)
        self.assertEqual(result['strict_push_hold_rate'], 1/6)
        self.assertEqual(result['final_push_hold_rate'], 2/6)
