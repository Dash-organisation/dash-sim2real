# CHANGELOG — deployments to the robot

One line per `deploy_to_pi.sh`, most recent first. The deployed commit is tagged `robot-YYYY-MM-DD-<n>`.

| Date | Tag | Commit | What changed on the robot | Result |
| --- | --- | --- | --- | --- |
| 2026-12-09 | (not tagged yet) | `7021cb0`, then 20 s runs (`7226215`; daemon version to confirm) | per-joint kp/kd limits, STAND-08 bundle, `policy_cli run --standing` / `--hung` | STAND-08: three 10 s and four 20 s ground runs, 93 Hz; two runs cut at 89 Hz, robot switched off during the last one ([journal](docs/sim2real/DASH01_journal_2026-12-09.md)) |
| 2026-11-20 | (old repo) | `cfd33c9` | IMU at 200 Hz (revert of 120 Hz), raw CAN | run 9: 100 Hz from the terminal, tips forward after 0.88 s |
