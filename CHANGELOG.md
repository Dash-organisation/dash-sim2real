# CHANGELOG — deployments to the robot

One line per `deploy_to_pi.sh`, most recent first. The deployed commit is tagged `robot-YYYY-MM-DD-<n>`.

| Date | Tag | Commit | What changed on the robot | Result |
| --- | --- | --- | --- | --- |
| 2026-12-16 | (not tagged) | not recorded | `stand08_kpcam200_kdcam1.npz` added on the Pi: STAND-08 with higher minimum gains on the cams. The way it was copied was not recorded; the file is in git since `6ce8e47` | two launches, both reached 20 s while the robot was disturbed, 92 to 94 Hz. Last recorded runs on the robot ([journal](docs/sim2real/journal/2026-12-16_journal.md)) |
| 2026-12-09 | (not tagged yet) | `7021cb0`, then `6e09f29` (daemon) and `7226215` (`policy_cli`) | per-joint kp/kd limits, STAND-08 bundle, `policy_cli run --standing` / `--hung` | STAND-08: stands 20 s untouched once in eight attempts, 93 Hz; two runs cut at 89 Hz, robot switched off during the last one ([journal](docs/sim2real/journal/2026-12-09_journal.md)) |
| 2026-11-20 | (old repo) | `cfd33c9` | IMU at 200 Hz (revert of 120 Hz), raw CAN | run 9: 100 Hz from the terminal, tips forward after 0.88 s |
