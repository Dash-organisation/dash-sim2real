"""Independent first-episode recovery evaluations and direction-balanced curriculum probes."""
import json
import jax
import jax.numpy as jnp
import numpy as np

from env import BalanceEnv, EnvParams
from plant import Override
from recovery_curriculum import update as update_curriculum

LADDER = (0., .10, .15, .20, .30)
ROBUST_FORCE_LADDER = (0., 5., 10., 15., 30., 45., 60.)


def _runner(agent, env, quiet_n, probing):
    pose_mode = agent.cfg.recovery_pose_return
    robust = env.cfg.robust_pose_recovery
    n = env.n_envs
    ticks = env.max_steps if robust else (2500 if pose_mode else 2000)
    groups = len(ROBUST_FORCE_LADDER) if robust else len(LADDER)
    if probing:
        sectors = np.tile(np.arange(8), (n-quiet_n)//8)
        sectors = np.r_[np.zeros(quiet_n, int), sectors]
    else:
        sectors = np.tile(np.floor(np.arange(quiet_n)*8/quiet_n).astype(int), groups)

    def run(weights, mean, var, count, key, level, stage, noise_stage):
        from ppo import ObsStats
        normalization = ObsStats(mean, var, count)
        kr, ka, kd = jax.random.split(key, 3)
        if probing:
            angles = (jnp.asarray(sectors)+jax.random.uniform(ka, (n,)))*2*np.pi/8
            levels = jnp.where(jnp.arange(n) < quiet_n, 0., level*(.9+.1*jax.random.uniform(kd, (n,))))
        else:
            ladder = np.asarray(ROBUST_FORCE_LADDER) * .1 / env.plant.total_mass if robust else LADDER
            angles = jnp.asarray(np.tile(np.arange(quiet_n)*2*np.pi/quiet_n, groups))
            levels = jnp.asarray(np.repeat(ladder, quiet_n))
        prm = EnvParams(plant_scale=1., push_level=level, push_on=1., push_stage=stage,
                        pose_level=env.cfg.quiet_pose_level_start if robust else 0.,
                        pose_split=1. if probing else 2., noise_stage=noise_stage)
        # NaN elevation means random elevation according to the staged task.
        state, obs = env.reset(kr, prm, Override(push_dv=levels, push_az=angles))
        def tick(carry, _):
            state, obs, alive, recovered, quiet, ended, fell, violated, steps, path, settle, peak_torque = carry[:12]
            action = agent._greedy(weights, normalization.normalize(obs))
            state, obs, _, done, info = env.step(state, jnp.clip(action, -1., 1.), prm)
            returned = info['pose_returned'] if pose_mode else info['push_ok']
            recovered = recovered | (alive & returned)
            quiet = jnp.where(alive, info['quiet_ok'], quiet)
            ended = jnp.where(alive & done, info['ep_len'], ended)
            fell = fell | (alive & info['fallen'])
            violated = violated | (alive & info['task_violation'])
            steps = steps+jnp.where(alive, info['step_event'], 0)
            path = path+jnp.where(alive, info['path_increment'], 0.)
            settle = jnp.where(alive & returned, info['settling_time'], settle)
            peak_torque = jnp.maximum(peak_torque, jnp.where(alive, info['torque_util'], 0.))
            next_carry = (state, obs, alive & ~done, recovered, quiet, ended, fell, violated,
                          steps, path, settle, peak_torque)
            if pose_mode:
                balanced, balance_time, return_time, joint_error, foot_error, tilt_error, height_error = carry[12:]
                balanced = balanced | (alive & info['balance_recovered'])
                balance_time = jnp.where(alive & info['balance_recovered'],info['balance_time'],balance_time)
                return_time = jnp.where(alive & returned,info['pose_return_time'],return_time)
                joint_error = jnp.where(alive,info['pose_joint_rms'],joint_error)
                foot_error = jnp.where(alive,info['pose_foot_error'],foot_error)
                tilt_error = jnp.where(alive,info['pose_tilt_error'],tilt_error)
                height_error = jnp.where(alive,info['pose_height_error'],height_error)
                next_carry += (balanced,balance_time,return_time,joint_error,foot_error,tilt_error,height_error)
            return next_carry, None
        initial = (state, obs, jnp.ones(n, bool), jnp.zeros(n, bool), jnp.zeros(n, bool),
            jnp.full(n, ticks), jnp.zeros(n, bool), jnp.zeros(n, bool), jnp.zeros(n, jnp.int32),
            jnp.zeros(n), jnp.full(n, -1.), jnp.zeros(n))
        if pose_mode:
            initial += (jnp.zeros(n,bool),jnp.full(n,-1.),jnp.full(n,-1.),
                        jnp.zeros(n),jnp.zeros(n),jnp.zeros(n),jnp.zeros(n))
        return jax.lax.scan(tick, initial, None, length=ticks)[0][2:]
    return jax.jit(run), sectors


def evaluate(agent, params=None, stats=None, seed=1234, probe=False):
    robust = agent.cfg.robust_pose_recovery
    ladder = ROBUST_FORCE_LADDER if robust else LADDER
    if probe:
        from dataclasses import replace
        if not hasattr(agent, '_recovery_probe_env'):
            agent._recovery_probe_env = BalanceEnv(replace(agent.cfg, push_interval_s=(100., 100.)), agent.cfg.recovery_probe_trials)
        env = agent._recovery_probe_env
        quiet_n = env.n_envs//6  # 40 quiet, 200 near-level pushes
        assert quiet_n >= 40 and (env.n_envs-quiet_n) % 8 == 0
        attr = '_recovery_probe_run'
    else:
        env = agent.eval_env
        assert env.n_envs % len(ladder) == 0
        quiet_n = env.n_envs//len(ladder)
        attr = '_recovery_eval_run'
    if not hasattr(agent, attr):
        setattr(agent, attr, _runner(agent, env, quiet_n, probe))
    runner, sectors = getattr(agent, attr)
    p = agent.params if params is None else params
    s = agent.stats if stats is None else stats
    stage = float(agent.cur.get('push_stage', 0)) if probe else (0. if robust else 3.)
    level = float(agent.cur['push_level'])
    noise_stage = float(agent.cur.get('stand07_noise_stage', 0)) if robust and probe else 0.
    values = jax.device_get(runner(p, s.mean, s.var, s.count, jax.random.PRNGKey(seed), level, stage, noise_stage))
    alive, recovered, quiet, ended, fell, violated, steps, path, settle, torque = values[:10]
    no_push = np.arange(env.n_envs) < quiet_n
    completed = (~fell & ~violated & (ended == env.max_steps)) if robust else alive
    final_hold = completed & quiet
    strict_pass = final_hold & (no_push | recovered)
    passed = completed if agent.cfg.upright_success else strict_pass
    quiet_rate = float(passed[no_push].mean())
    out = dict(step=agent.step, protocol='recovery-v1: full 20 s + final 5 s quiet; pushed trials also settle within 3 s + 5 s after actual pulse end',
        score=float(passed.mean()), quiet_falls=int(fell[no_push].sum()), quiet_rate=quiet_rate,
        full_duration_fraction=float(completed.mean()), physical_fall_fraction=float(fell.mean()),
        step_violation_fraction=float(violated.mean()), stage=stage, level=level, seed=seed,
        trials=env.n_envs, per_trial=dict(passed=passed.tolist(), duration_s=(ended*.01).tolist(),
            physical_fall=fell.tolist(), task_violation=violated.tolist(), steps=steps.tolist(),
            sole_path_m=path.tolist(), settling_s=settle.tolist(), max_mean_torque_util=torque.tolist()))
    if agent.cfg.recovery_pose_return:
        balanced,balance_time,return_time,joint_error,foot_error,tilt_error,height_error = values[10:]
        out['protocol'] = 'pose-return-v1: first 25 s; regain support within 3 s, start reference-posture hold within 4 s after that, hold 5 s; final 5 s quiet at reference posture; recovered floor location allowed'
        out['per_trial'].update(balance_recovered=balanced.tolist(),balance_time_s=balance_time.tolist(),
            pose_return_time_s=return_time.tolist(),final_joint_rms_rad=joint_error.tolist(),
            final_foot_error_m=foot_error.tolist(),final_tilt_error_rad=tilt_error.tolist(),
            final_height_error_m=height_error.tolist())
    if robust:
        out['protocol'] = 'stand07: 30 s, one torso pulse; completion, timed pose return and final hold'
        return_completed = completed & recovered
        out['push_recovery_rate'] = float(return_completed[~no_push].mean())
        out['pushed_completion_rate'] = float(completed[~no_push].mean())
        out['strict_push_hold_rate'] = float(strict_pass[~no_push].mean())
        out['unpushed_completion_rate'] = float(completed[no_push].mean())
        out['per_trial'].update(horizon_completed=completed.tolist(), pose_returned=recovered.tolist())
        if agent.cfg.upright_success:
            out['protocol'] = 'stand07-upright: 30 s, one torso pulse; complete without falling or leaving workspace; pose hold and timed return are diagnostics'
            out['final_push_hold_rate'] = float(final_hold[~no_push].mean())
            out['per_trial']['final_quiet_hold'] = final_hold.tolist()
    if probe:
        verdict = return_completed if robust and not agent.cfg.upright_success else passed
        out.update(hard_trials=int((~no_push).sum()), hard_rate=float(verdict[~no_push].mean()),
                   sector_rates=[float(verdict[(sectors == i) & ~no_push].mean()) for i in range(8)])
        name = 'recovery_curriculum_probes.jsonl'
    else:
        out['survival'] = {
            (f'{v:g}N' if robust else f'{v:.2f}'): float(passed[i*quiet_n:(i+1)*quiet_n].mean())
            for i,v in enumerate(ladder)}
        out['qualified'] = quiet_rate >= .95
        name = 'recovery_evaluations.jsonl'
    with (agent.run/name).open('a') as f:
        f.write(json.dumps(out)+'\n')
    return out

