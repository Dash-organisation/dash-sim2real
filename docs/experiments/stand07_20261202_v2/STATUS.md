# STAND-07 conservative pilot

The first pilot selected its unchanged STAND-06 parent. It had a median
learning rate of `3e-5` after update 35, and its final scores regressed on
both the fixed push ladder and the 30-second quiet test. This pilot starts
from the same 44,236,800-step parent for a further 8M steps using seed 3.
[First pilot results](../stand07_20261202_v1/STATUS.md)

- Half of training episodes are push-free, up from one-third.
- PPO starts at `3e-6`, with a `5e-6` ceiling, two epochs per rollout and a
  target KL of `0.005`. The velocity estimator uses `1e-4`.
- The plant, 5–15 N opening stage, hold criteria, push-ladder cases, noise
  checks and promotion thresholds come from v1. Checkpoint evaluations run
  every 110 rollouts, or about 2M steps.

The run is isolated at `/home/rizkalla/running_robot_experiments/stand07_20261202_v2/`
on Izar and uses the `stand07_conservative` preset.

Slurm started job `3273491` on 2 December 2026 at 14:42 Zurich time on
node `i35`. The job log is
`stand07-v2-3273491.out`. Izar verified the manifest for source archive
SHA-256 `8b00895cdd43a336fc76dd85f30a12bb49feb6fee0a2310da5304c85f73f58aa`.
All 24 targeted tests passed and a local CPU smoke run loaded the parent and
completed a finite PPO update with pushes.

## Result

Job `3273491` completed on 2 December at 16:01 Zurich time with exit code 0.
It reached 8,017,920 additional steps and stayed at the initial 5–15 N
training stage. The checkpoint keeper retained the STAND-06 parent.

| Matched evaluation | Parent | v2 final |
| --- | ---: | ---: |
| 30 s no-push completion | 86/96 | 51/96 |
| Exact-start no-push completion | 16/16 | 8/16 |
| Push recovery and full episode completion | 65/96 | 17/96 |
| Strict final hold after a push | 56/96 | 0/96 |
| 30 s completion under extra noise, with zero pushes | 74/96 | 41/96 |

The convergence and push-ladder figures use the archived Izar evaluations.
The CAD video compares the parent with the final policy on paired 0 N and
15 N test cases, selected because the parent passed the strict hold and
the final policy missed it on Izar.
