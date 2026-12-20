# Standing checkpoint handoff

| Run | Izar job | Saved best | Training preset | Files |
| --- | ---: | ---: | --- | --- |
| STAND-06 | 3272023 | 44,236,800 steps | `quiet_xshape_measured_fwd` | [Weights](stand06/best.msgpack), [checkpoint metadata](stand06/best.json), [resolved config](stand06/config.json), [experiment record](https://github.com/Dash-organisation/dash-reports/blob/main/docs/experiments/stand06_20261201_v1/STATUS.md) |
| STAND-08 planted hold | 3284663 | 22,118,400 additional steps | `stand08_planted_hold` | [Weights](stand08_planted_hold/best.msgpack), [checkpoint metadata](stand08_planted_hold/best.json), [resolved config](stand08_planted_hold/config.json), [experiment record](https://github.com/Dash-organisation/dash-reports/blob/main/docs/experiments/stand08_20261209_planted_hold/STATUS.md) |

Keep `best.msgpack` and `best.json` together. `BalanceRL/train.py` loads the weights and the observation normalizer from this pair. Each `config.json` records the original settings. The training CLI takes those settings through the preset and optional overrides. The STAND-06 config comes from `best.json` and matches the preset resolved from the frozen training source. The STAND-08 config is the original run file.

Run from the repository root with the BalanceRL training environment active. Use a fresh run name and a new PPO optimizer for fine-tuning. The examples retain the original training seed and evaluation bank size. Set `--steps` for the new run's budget if needed.

```bash
python BalanceRL/train.py --preset quiet_xshape_measured_fwd --name stand06_ft_s2 --seed 2 --devices 1 --eval-envs 96 --initialize-from checkpoints/stand06/best
python BalanceRL/train.py --preset stand08_planted_hold --name stand08_planted_ft_s2 --seed 2 --devices 1 --eval-envs 96 --initialize-from checkpoints/stand08_planted_hold/best
```

The archived checkpoint pair supports warm starts. An exact continuation of optimizer state would require the optimizer snapshot from the same update. The original STAND-06 config uses the measured forward stance. The STAND-08 config uses the provisional December Home stance. Use the matching preset for each checkpoint.

| File | SHA-256 |
| --- | --- |
| `stand06/best.msgpack` | `321da73acb1148f70fa97ac844efe144b5b62636ce392f0db4ce0fdb300f4b1c` |
| `stand08_planted_hold/best.msgpack` | `6888e5641546e692cc3b7d8d4c8e294da69aa4ba4222ca76402a733797e6f9b4` |
