"""Matched quiet checks and promotion for the STAND-07 pilot."""

from types import SimpleNamespace

from config import get_config
from env import BalanceEnv
import quiet_tracking_eval
import recovery_eval


TRAIN_FORCE_CEILINGS_N = (15., 30., 50.)


def quiet_check(trainer, stress=False):
    name = 'noise_only' if stress else 'no_push'
    attr = '_stand07_' + name
    if not hasattr(trainer, attr):
        noise = dict(dr_joint_zero_deg=.8, drive_delay_range_ms=(6., 22.)) if stress else {}
        cfg = get_config('quiet_xshape_measured_fwd', episode_s=30.,
                         quiet_pose_retention_eval=True,
                         upright_success=trainer.cfg.upright_success, **noise)
        run = trainer.run / name
        run.mkdir(exist_ok=True)
        env = BalanceEnv(cfg, 96)
        task = SimpleNamespace(cfg=cfg, run=run, cur={}, _greedy=trainer._greedy)
        task._quiet_pose_retention_run = quiet_tracking_eval._runner(task, env)
        setattr(trainer, attr, task)
    task = getattr(trainer, attr)
    task.step = trainer.step
    retained = quiet_tracking_eval.evaluate(task, params=trainer.params, stats=trainer.stats,
                                             seed=1234, retention=True)
    return dict(completion=retained['horizon_completion_rate'],
                exact_completion=retained['reference_horizon_completion_rate'],
                strict_hold=retained['score'], falls=retained['physical_fall_count'])


def quiet_preserved(current, parent):
    return (current['completion'] >= parent['completion']
            and current['exact_completion'] >= parent['exact_completion'])


def evaluate(trainer, stress=False):
    quiet = quiet_check(trainer)
    parent = trainer.cur.setdefault('stand07_parent_quiet', quiet)
    result = recovery_eval.evaluate(trainer)
    score_metric = 'pushed_completion_rate' if trainer.cfg.upright_success else 'push_recovery_rate'
    result.update(no_push=quiet, score=result[score_metric], qualified=quiet_preserved(quiet, parent))
    if stress:
        result['noise_only'] = quiet_check(trainer, stress=True)
    final_hold = result.get('final_push_hold_rate', result['strict_push_hold_rate'])
    print(f"[stand07] no push {quiet['completion']:.1%}, reference starts {quiet['exact_completion']:.1%}; "
          f"pushed completion {result['pushed_completion_rate']:.1%}, "
          f"timed return {result['push_recovery_rate']:.1%}, final hold {final_hold:.1%}",
          flush=True)
    return result


def probe(trainer, seed):
    result = recovery_eval.evaluate(trainer, seed=seed, probe=True)
    result['no_push'] = quiet_check(trainer)
    return result


def update(trainer, result):
    cur = trainer.cur
    passed = (result['hard_trials'] >= 200 and result['hard_rate'] >= .90
              and min(result['sector_rates']) >= .80
              and quiet_preserved(result['no_push'], cur['stand07_parent_quiet']))
    cur['probe_streak'] = cur.get('probe_streak', 0) + 1 if passed else 0
    if cur['probe_streak'] < 2:
        return None
    cur['probe_streak'] = 0
    rung = cur.get('stand07_force_rung', 0)
    if rung + 1 < len(TRAIN_FORCE_CEILINGS_N):
        force = TRAIN_FORCE_CEILINGS_N[rung + 1]
        cur.update(stand07_force_rung=rung + 1, push_level=force * .1 / trainer.env.plant.total_mass)
        return f"nominal force ceiling -> {force:g} N"
    if cur['push_stage'] < 3:
        cur['push_stage'] += 1
        return f"push variety stage -> {cur['push_stage']}"
    if not trainer.cfg.handover_bank and cur.get('stand07_noise_stage', 0) < 2:
        cur['stand07_noise_stage'] = cur.get('stand07_noise_stage', 0) + 1
        return f"noise stage -> {cur['stand07_noise_stage']}"
    return None
