"""First-episode quiet-pose tests, independent from training starts and push tasks."""
import json
import jax
import jax.numpy as jnp
import numpy as np
from env import EnvParams
from plant import Override


def _runner(agent,env=None):
    env=agent.eval_env if env is None else env
    n=env.n_envs
    assert n%6==0, 'quiet evaluation needs equal reference + five difficulty groups'
    group=n//6
    levels=jnp.repeat(jnp.arange(-1,5),group)
    members=jnp.tile(jnp.arange(group),6)
    cfg=agent.cfg
    window_ticks=round(cfg.quiet_pose_hold_s/env.control_dt)

    def run(weights,stats,key,split):
        prm=EnvParams(plant_scale=1.,push_level=0.,push_on=0.,pose_split=split)
        state,obs=env.reset(key,prm,Override(pose_level=levels,pose_index=members))
        def tick(carry,_):
            (st,ob,alive,passed,completed,fallen,bad,settling,joint,feet,tilt,height,duration,
             quiet_ticks,gap,max_gap,missed_deadline)=carry
            action=agent._greedy(weights,stats.normalize(ob))
            st,ob,_,done,info=env.step(st,jnp.clip(action,-1.,1.),prm)
            passed=passed|(alive&info['quiet_success'])
            completed=completed|(alive&info['truncated'])
            fallen=fallen|(alive&info['fallen'])
            bad=bad|(alive&info['task_violation'])
            duration=jnp.where(alive,info['ep_len']*env.control_dt,duration)
            settling=jnp.where(alive,info['settling_s'],settling)
            joint=jnp.where(alive,info['pose_joint_rms'],joint)
            feet=jnp.where(alive,info['pose_foot_error'],feet)
            tilt=jnp.where(alive,info['pose_tilt_error'],tilt)
            height=jnp.where(alive,info['pose_height_error'],height)
            if cfg.quiet_pose_planted_hold:
                in_window=alive&(info['ep_len']>env.max_steps-window_ticks)
                loaded=(info['normal_force']>=cfg.standing_contact_force_n).all(axis=1)
                quiet=(info['quiet_s']>0)&loaded
                quiet_ticks=quiet_ticks+(in_window&quiet)
                gap=jnp.where(in_window&~quiet,gap+1,0)
                max_gap=jnp.maximum(max_gap,gap)
                missed_deadline=missed_deadline|(alive&info['pose_timeout'])
            return (st,ob,alive&~done,passed,completed,fallen,bad,settling,joint,feet,tilt,height,duration,
                    quiet_ticks,gap,max_gap,missed_deadline),None
        zero=jnp.zeros(n)
        counts=jnp.zeros(n,jnp.int32)
        initial=(state,obs,jnp.ones(n,bool),jnp.zeros(n,bool),jnp.zeros(n,bool),jnp.zeros(n,bool),jnp.zeros(n,bool),
                 jnp.full(n,-1.),zero,zero,zero,zero,zero,counts,counts,counts,jnp.zeros(n,bool))
        final=jax.lax.scan(tick,initial,None,length=env.max_steps)[0]
        return (*final[3:13],final[13]/window_ticks,final[15]*env.control_dt,final[16])
    return jax.jit(run)


def evaluate(agent,params=None,stats=None,seed=1234,probe=False,retention=False):
    if retention and probe:
        raise ValueError('Retention is separate from curriculum promotion probes')
    attr='_quiet_pose_retention_run' if retention else '_quiet_pose_eval_run'
    if not hasattr(agent,attr):
        env=agent.eval_env
        if retention:
            from dataclasses import replace
            from env import BalanceEnv
            env=BalanceEnv(replace(agent.cfg,quiet_pose_retention_eval=True,
                                  episode_s=agent.cfg.quiet_pose_retention_s),env.n_envs)
            agent._quiet_pose_retention_env=env
        setattr(agent,attr,_runner(agent,env))
    p=agent.params if params is None else params
    s=agent.stats if stats is None else stats
    result=jax.device_get(getattr(agent,attr)(p,s,jax.random.PRNGKey(seed),1. if probe else 2.))
    passed,completed,fallen,bad,settling,joint,feet,tilt,height,duration,quiet_fraction,max_gap_s,missed_deadline=result
    group=len(passed)//6
    names=['reference']+[str(i) for i in range(5)]
    def group_rates(mask):
        return {name:float(mask[i*group:(i+1)*group].mean()) for i,name in enumerate(names)}
    strict=passed
    if agent.cfg.quiet_pose_planted_hold:
        passed=completed
    rates=group_rates(passed)
    level=int(agent.cur.get('pose_level',0))
    quiet_rate=rates['reference']
    score=float(passed.mean())
    protocol='quiet-pose-v2: 12 s, zero initial velocity, no pushes; timely five-second hold completion latched; survive full episode; no whole-foot lift >5 mm for >100 ms or drift >50 mm'
    if retention:
        protocol=f'quiet-pose-v2-retention: {agent.cfg.quiet_pose_retention_s:g} s; timely initial five-second hold AND independent final five-second quiet window; no original return deadline applied to final window'
        if agent.cfg.upright_success:
            protocol=f'quiet-pose-upright-retention: {agent.cfg.quiet_pose_retention_s:g} s without falling; timely initial and final five-second pose holds are diagnostics'
    out=dict(step=agent.step,protocol=protocol,
        trials=len(passed),seed=seed,split='probe' if probe else 'test',level=level,
        rates=rates,survival=rates,quiet_rate=quiet_rate,quiet_falls=int(fallen[:group].sum()),
        score=score,qualified=quiet_rate>=.95,
        horizon_completion_rate=float(completed.mean()),
        reference_horizon_completion_rate=float(completed[:group].mean()),
        physical_fall_count=int(fallen.sum()),task_violation_count=int(bad.sum()),
        per_trial=dict(passed=passed.tolist(),horizon_completed=completed.tolist(),
            physical_fall=fallen.tolist(),task_violation=bad.tolist(),
            settling_s=settling.tolist(),final_joint_rms_rad=joint.tolist(),final_foot_error_m=feet.tolist(),
            final_tilt_error_rad=tilt.tolist(),final_height_error_m=height.tolist(),duration_s=duration.tolist()))
    if agent.cfg.quiet_pose_planted_hold:
        cfg=agent.cfg
        tolerant=(completed&(quiet_fraction>=cfg.quiet_pose_min_quiet_fraction)
                  &(max_gap_s<=cfg.quiet_pose_max_quiet_gap_s+1e-6))
        out.update(protocol=f'{cfg.episode_s:g} s planted stand, no pushes; pose deadline is diagnostic; '
                            f'tolerant hold requires {cfg.quiet_pose_min_quiet_fraction:.0%} quiet and loaded in the '
                            f'final {cfg.quiet_pose_hold_s:g} s, with gaps of at most {cfg.quiet_pose_max_quiet_gap_s:g} s',
                   tolerant_hold_rate=float(tolerant.mean()),tolerant_rates=group_rates(tolerant),
                   strict_hold_rate=float(strict.mean()),strict_rates=group_rates(strict),
                   missed_pose_deadline_count=int(missed_deadline.sum()))
        out['per_trial'].update(tolerant_hold=tolerant.tolist(),strict_hold=strict.tolist(),
            final_quiet_fraction=quiet_fraction.tolist(),final_longest_gap_s=max_gap_s.tolist(),
            missed_pose_deadline=missed_deadline.tolist())
    name='quiet_pose_retention.jsonl' if retention else 'quiet_pose_probes.jsonl' if probe else 'quiet_pose_evaluations.jsonl'
    with (agent.run/name).open('a') as f:
        f.write(json.dumps(out)+'\n')
    return out
