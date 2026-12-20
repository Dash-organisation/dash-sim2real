# dash-sim2real

Everything needed to train a policy for the DASH-01 robot and run it on the hardware: the robot stack, the training code, the model of the current robot, and the sim-to-real journals.

- **You want to see the robot stand:** [section 2](#2-run-the-demo).
- **You take over the training work:** [`docs/howto/continue_training.md`](docs/howto/continue_training.md).
- **You have just cloned the repo:** [section 7](#7-first-time-setup), once per clone.

## 1. What DASH-01 is

DASH-01 is a biped robot of about 14.4 kg (weighed on 30 November 2026), built and run by EPFL students. Each leg has three motors: 4× AKE90-8 and 2× AK60-39 in total, on CAN (can0 = right leg, can1 = left leg). A Raspberry Pi 3B runs the policies, which are trained by reinforcement learning in MuJoCo. The other repositories are listed on the [organisation page](https://github.com/Dash-organisation), and the hardware is described in [`controller/README.md`](controller/README.md) and [`controller/IMU.md`](controller/IMU.md).

## 2. Run the demo

The robot stands on its feet for 20 s with the STAND-08 policy. This is the short version. **Read [`docs/howto/run_demo.md`](docs/howto/run_demo.md) before your first run**: it explains each step, the options and the error messages.

**Before you start**

- Battery charged to 50–51 V, never above 52 V, and charger unplugged ([`docs/hardware/README.md`](docs/hardware/README.md)).
- Robot on the calibration jig, harness attached, one person next to it with the physical E-STOP.
- Computer connected to the Wi-Fi network of the robot, `runningmachine`.

**1. Deploy**, only if the code has changed since the last deployment. The script copies the committed files of `controller/` to `~/running_robot/robot/` on the Pi.

```bash
./controller/deploy_to_pi.sh --check   # shows what would change on the Pi, writes nothing
./controller/deploy_to_pi.sh           # asks before copying, then before restarting
```

**2. Calibrate** at <http://192.168.4.1:8080/>. With the robot on the jig, press **🎯 Set ref**, then **Apply**. Check that **MIT hold** is not ticked. Remove the jig, hang the robot in the harness with its feet off the ground, and close the page.

**3. Run the policy** from a terminal:

```bash
ssh nemo@192.168.4.1
cd ~/running_robot/robot
sudo systemctl stop runningrobot-ui        # the web page only, never runningrobot-webui

python3 tools/policy_cli.py pose stand08_kpcam200_kdcam1.npz
# wait for "arrived", then lower the robot onto its feet: harness slack, torso upright
python3 tools/policy_cli.py run stand08_kpcam200_kdcam1.npz --standing --allow-uncalibrated-thermal --seconds 20

# take the weight of the robot with the harness, then
python3 tools/policy_cli.py limp           # releases every motor
sudo systemctl start runningrobot-ui
```

**What to expect.** The run is a success when the robot stands for 20 s with the harness slack and without being touched. This does not happen every time (section 4). The loop runs at 91 to 95 Hz instead of 100 Hz. If it falls below 90 Hz, the rate guard stops the policy and the robot holds its pose: take its weight with the harness and start again from `pose`.

**Why this policy file.** `stand08_kpcam200_kdcam1.npz` is the STAND-08 policy with higher minimum gains on the cams. On 16 December, the robot settled better after a disturbance with these gains than with the original ones, in `stand08_planted_hold_s2_best_3284663.npz`. The original file gave the only run of 20 s without any contact, on 9 December. [The comparison](docs/howto/run_demo.md#choosing-the-policy-file) rests on few runs.

## 3. Safety

- **E-STOP from a second terminal:** `curl -X POST http://192.168.4.1:8081/api/estop`. Before each run, type it without pressing Enter. It works with the web page stopped.
- **Ctrl+C once** stops the policy and the robot holds its pose. **Twice** releases the motors at once.
- **`policy_cli.py limp`** releases every motor, so the harness must carry the robot.
- **Keep the harness attached** during every run, and do not push the robot: the policy was not trained with pushes.
- **Never use `--hung` with the feet on the ground:** the legs go to a stiffness of 40 N·m/rad and the robot drops.

The daemon on the Pi checks every step of the loop. These are its limits for the STAND-08 files:

| Check | Limit | Effect |
| --- | --- | --- |
| Loop rate | below 90 Hz over 100 steps | policy stopped, pose held |
| Terminal lost | 1.5 s | policy stopped, pose held |
| Measured pose | less than 1° from the edge of the safe workspace | policy stopped, pose held |
| Joint torque | 144.5 N·m on cams and thighs, 61.2 N·m on hip rolls | command limited, policy stopped after 0.2 s at the limit |
| Joint speed of the command | 22 rad/s on cams and thighs, 10.3 rad/s on hip rolls | same |
| Joint angle of the command | range of the model the policy was trained on, reduced by the limits of the robot | same |
| Joint far from its target | 0.35 rad | policy stopped after 0.2 s |
| Torso tilt | 60° | motors released |
| Torso rotation speed | 12 rad/s | motors released |
| Temperature reported by a drive | 80 °C | motors released |
| Motor messages | none for 50 ms | motors released |
| Motor speed | 8000 ERPM (electrical) | motors released |

"Pose held" becomes "motors released" if the torso already leans by 10° or more. The code is in [`safety.py`](controller/deploy/safety.py) and [`daemon.py`](controller/fixed_gait/webui/daemon.py). The torque and speed limits are stored in each policy file.

## 4. Current status (16 December 2026)

- **The robot stands with a learned policy, but not every time.** On 9 December, STAND-08 was launched eight times for 20 s. The criterion of the project (10 s of stable standing, torso pitch within 2°) was met in three launches, without touching the robot. One of them lasted the full 20 s, and the rate guard stopped the two others after 13 s.
- **Disturbed runs.** On 16 December, three runs of 20 s were completed while the robot was disturbed. Over these 11 launches, the robot stood for more than 10 s in six.
- **The main limits are in the hardware.** The Raspberry Pi 3B is too slow for 100 Hz, and the cams move mechanically, which makes the real start pose uncertain.
- **The walking policies have only been tested in simulation** ([`docs/rl/EXPERIMENTS.md`](docs/rl/EXPERIMENTS.md)).

The open gaps between the robot and the simulation, and the journals of every session, are in [`docs/sim2real/README.md`](docs/sim2real/README.md).

## 5. Repository layout

The folders keep their names from the old repo, because paths in the code and on the Pi depend on them.

| Folder | Contents |
| --- | --- |
| `controller/` | robot stack: daemon and web UI, CAN, IMU, policy worker, `policy_cli`, `deploy_to_pi.sh`. Maps to `~/running_robot/robot/` on the Pi |
| `controller/deploy/bundles/` | exported policies (`.npz`), including the ones used on the robot |
| `dash-01CAD/` | model of the current robot: homing v8 export (web UI twin), meshes, `dash01.xml` |
| `BalanceRL/` | standing training (STAND, QUIET) and the `stand_*.xml` plants |
| `RLframework/` | locomotion training (STOP, GAIT, SPEED, WALK, CLEARANCE), without `results/` |
| `checkpoints/` | parents for a warm start: STAND-03/04 and QUIET-01v2 `best.msgpack` files, STAND-06 and STAND-08 with their `best.json` ([`checkpoints/README.md`](checkpoints/README.md)) |
| `tools/` | repo tooling: git hooks, `install-hooks.sh`; bench, twin and validation tools |
| `docs/sim2real/` | state of the robot tests, open gaps, dated journals, analyses and logs (in French, with English summaries) |
| `docs/howto/` | procedures: run the demo, continue the training, test the drives again |
| `docs/explainers/` | [`command-chain.html`](docs/explainers/command-chain.html): what `controller/` sends to the motors at each step, with which gains and units (web page in French, open it from a local clone) |
| `docs/hardware/` | battery, power and charging: the drives accept 18–52 V, so charge the 13S pack to 50–51 V |
| `docs/rl/` | `EXPERIMENTS.md` (catalogue of the series) and `PROJECT_CONTEXT.md` |
| `docs/scitas/` | how to use the EPFL SCITAS cluster (Izar) to train: SSH, venv, Slurm jobs |

Every document of `docs/` is listed in [`docs/README.md`](docs/README.md).

Reports, galleries, experiment records, videos and raw robot logs are in [`dash-reports`](https://github.com/Dash-organisation/dash-reports). Clone it next to this repo: the tools that write reports expect `../dash-reports`, or the folder given by `DASH_REPORTS_DIR`. Theses and presentations are not published. The CAD is in [`dash-cad`](https://github.com/Dash-organisation/dash-cad).

The MuJoCo model comes from Fusion 360 through ACDC4Robot v1.1.1 (GitHub release, not the App Store package), see [`dash-cad/pipeline/README.md` §0](https://github.com/Dash-organisation/dash-cad/blob/main/pipeline/README.md#0-install-acdc4robot-once).

## 6. Train a policy

1. [`docs/howto/continue_training.md`](docs/howto/continue_training.md) describes a complete series: choosing a starting checkpoint, training, export, checks, and where to put the results.
2. [`docs/scitas/README.md`](docs/scitas/README.md) explains the EPFL cluster: SSH keys, environment, jobs.
3. [`docs/rl/EXPERIMENTS.md`](docs/rl/EXPERIMENTS.md) lists what has already been tried.

## 7. First-time setup

This repo comes with **git hooks**: small scripts that git runs on its own at certain moments.

- **Before every commit**, a hook refuses any file larger than 1 MiB (except deployed policies in `controller/deploy/bundles/`, `best.msgpack` checkpoints and the meshes in `xshape_closed/`). Videos, progress logs and traces must not end up in this repo; they go to `dash-reports`.
- **After every commit, checkout or merge**, a hook refreshes the graphify graph in the background. Claude Code uses that graph to find code without reading whole files, which saves tokens. Without graphify installed, this hook does nothing.

**Git never installs hooks by itself when you clone or pull**: for security, it does not run scripts that come from a repo until you allow it. You have to run the install script **once per clone**:

```bash
uv tool install graphifyy     # optional but recommended (or: pipx install graphifyy)
tools/install-hooks.sh        # activates the hooks and builds the graph
```

After that, the hooks stay active in your clone, and any later change to them arrives with a normal `git pull`. To check that they are active, run `git config core.hooksPath`: it must print `tools/hooks`.

**If you use Claude Code (or another AI assistant):** just ask it to "set up the repo". `CLAUDE.md` and `AGENTS.md` tell it to check the hooks and run the script above. The Claude Code settings in `.claude/settings.json` are shared and active as soon as you open the repo in Claude Code and accept to trust the folder.

### Simulation and tests (Mac)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r controller/requirements-webui.txt -r RLframework/requirements.txt pytest

# offline tests: no motors, simulated CAN bus
python -m pytest controller/fixed_gait/webui/tests controller/deploy/tests
python -m pytest BalanceRL/tests RLframework/tests
python RLframework/smoke_test.py

# view the current standing plant (measured CoM, 2026-11-30; use it for new training and twin checks)
python -m mujoco.viewer --mjcf BalanceRL/model/stand_xshape_measured.xml
# older plant with the draft CoM (STAND-03/04, QUIET), kept for the records
python -m mujoco.viewer --mjcf BalanceRL/model/stand_xshape.xml
```

## 8. Contributing

- **Branches.** `main` must be able to run on the robot at any time. Other branches are `train/<topic>` for training, `hw/<topic>` for mechanics, calibration, CAN and IMU (bench test required before merging), and `exp/<topic>` for throwaway experiments (never merged as is).
- **Commit messages.** Format `area: what changes`, for example `canio: RawCanBus drains with poll(0)`.
- **Before merging into `main`.** A change limited to `BalanceRL/`, `RLframework/` or `docs/` stops at level 1. Anything touching `controller/` goes up to level 3.
  - *Level 1, offline:* the tests of section 7 pass, with no new failure. `verify_export` passes on every bundle. The replay of run 9 (`docs/sim2real/logs/2026-11-20_runs6-9/replay_policy_offline.py`) stays within 0.17°.
  - *Level 2, Pi, robot in LIMP:* `deploy_to_pi.sh --check` is clean. Both services are `active` and all 6 motors are seen alive. `can_probe.py` is OK, and `policy_cli limp` releases everything.
  - *Level 3, robot in the harness, operator present, E-STOP in hand:* the start pose is reached. The loop holds at least 99 Hz, with `total` p90 ≤ 10 ms (the runs of December did not reach this: 91 to 95 Hz). The rate guard, the fall-kill and the E-STOP are tested once per session. The run is logged in `CHANGELOG.md` and the commit is tagged.

- **After each deployment to the robot:** add a line to [`CHANGELOG.md`](CHANGELOG.md) and tag the commit `robot-YYYY-MM-DD-<n>`.

### Git workflow

Code goes in this repo, on one branch. Records, figures and reports go in `dash-reports`.

```bash
# once: clone, then the first-time setup (section 7)
git clone https://github.com/Dash-organisation/dash-sim2real.git && cd dash-sim2real
tools/install-hooks.sh

# each topic
git switch -c train/<topic>        # e.g. train/quiet02
# ... train, evaluate ...
git add -A && git commit -m "BalanceRL: ..."    # files > 1 MiB are refused, they stay untracked
git push -u origin train/<topic>
git pull origin main               # from time to time, to get the latest robot code
```

- **What gets committed:** code, configs, tests and the `docs/rl/EXPERIMENTS.md` entry, as long as each file is under 1 MiB.
- **What stays untracked:** videos, `progress.jsonl`, archives, traces, `runs/`, `results/`.
- **What goes in `dash-reports`:** the run records (`docs/experiments/<series>/`), write-ups, galleries, figures and videos. Commit them there, on a branch.
- **Reading other repos:** clone `dash-reports` or `dash-cad` next to this repo, and `git pull` there when needed.
- **Claude Code:** `CLAUDE.md` and `.claude/settings.json` are shared. Claude asks before any `git push`, `ssh`, `curl` or deployment, never force-pushes, and uses the graphify graph instead of reading whole files. Personal settings go in `.claude/settings.local.json` (ignored).

## 9. History and credits

- **Nathann Morand** and **Max Aebi**: V1 robot and theses; original authors of `RLframework/` and `BalanceRL/`.
- **Léo-Paul** (GitHub `leorizkallah`): RL series from STOP to STAND-08, and the deployed policies.
- **Tim**: V2 rebuild, robot stack and sim-to-real.

The timeline is in [`HISTORY.md`](HISTORY.md). The full git history from before the migration is in [`nathmo/running_robot`](https://github.com/nathmo/running_robot) (up to 2026-09-30) and [`leorizkallah/DASH-01`](https://github.com/leorizkallah/DASH-01) (October–November 2026, Léo-Paul's branches). Tim's `policy-worker` branch was not published; its final state is the first two commits of this repo (`cfd33c9`, then `b25d404`), and its commits are described in `docs/sim2real/`.

## License

[Mozilla Public License 2.0](LICENSE), the same as the old DASH-01 repo.
