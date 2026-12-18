# STAND-07 robustness pilot

The simulation pilot fine-tunes STAND-06's 44,236,800-step best checkpoint
on the same measured forward-stance plant. It carries over the weights and
observation normalization and starts fresh PPO optimizers. The first run
budgets 8M additional steps at seed 3 and starts at a learning rate of
`1e-5`. [STAND-06 parent record](../stand06_20261201_v1/STATUS.md)

Training uses 30-second episodes with starts from the original reset bank
through rung 2. One-third of episodes are push-free. The rest receive one
100 ms centered torso push at 5–10 seconds in a random horizontal direction.
Initial forces span approximately 5–15 N at nominal mass. A bounded recovery
step is allowed, followed by a return to the reference pose.

Two successive probes must reach 90% recovery overall, 80% in the weakest
direction, and preserve the parent's matched no-push completion, including
the exact-start group. Promotion raises the force ceiling through 30 N and
50 N, then adds duration, elevation and off-center application. Encoder-zero
variation and drive latency are widened in separate later stages. The fixed
test ladder spans 0–60 N. Completion, timed pose return and strict final
hold are reported separately. The frozen parent and final policy also receive
a noise-only test with ±0.8° encoder-zero error and 6–22 ms drive delay.

The first pilot runs in `/home/rizkalla/running_robot_experiments/stand07_20261202_v1/`
on Izar. [Slurm script](../../../BalanceRL/slurm/izar_stand07.sbatch)

Slurm accepted job `3273369` on 2 December 2026. Its log is
`stand07-pilot-3273369.out`. The frozen source archive SHA-256 is
`a344c651d4f19bf8a94f99b37224a8a6903f0b747232abbb424629f3d7494b0d`.
Izar verified the manifest and parent files. A local CPU smoke test loaded
the parent, completed one finite PPO update with pushes and exercised the
fixed-force evaluator. All 24 targeted tests passed.

## Result

Job `3273369` completed on 2 December at 14:14 Zurich time with exit code 0.
It reached 8,017,920 additional steps in 1 h 4 min 40 s.

| Evaluation | STAND-06 parent | STAND-07 final |
| --- | ---: | ---: |
| 30 s no-push completion | 87/96 | 79/96 |
| No-push exact-start completion | 16/16 | 15/16 |
| Recovery on matched push ladder | 64/96 | 52/96 |
| Strict final hold on matched push ladder | 56/96 | 42/96 |
| 30 s completion under extra noise, with zero pushes | 75/96 | 61/96 |

The first 5–15 N probe reached 90% push recovery with 88% in the weakest
direction. Its 84/96 no-push completion missed the parent benchmark, and
the later probes also missed promotion. The run stayed at the initial
push ceiling. The checkpoint keeper selected the STAND-06 parent, saved
as `best` at pilot step 0. All evaluation files are in
`BalanceRL/runs/stand07_pilot_s3/` under the Izar experiment directory.
