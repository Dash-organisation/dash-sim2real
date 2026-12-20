# Continuing the training work

This guide is for the student who takes over the RL training, and for the AI assistants they work with. It covers the setup, one complete training series, and where each file goes. The examples use a new standing series called STAND-09.

## Repositories

Continue in the existing repositories of the [`Dash-organisation`](https://github.com/Dash-organisation) GitHub organisation. Work on DASH-01 does not need a new repository or a fork.

| Repo | What it holds | When you change it |
| --- | --- | --- |
| `dash-sim2real` | training code, robot code, robot models, exported policies, index of the series | every series |
| [`dash-reports`](https://github.com/Dash-organisation/dash-reports) | experiment records, figures, galleries, videos, raw robot logs | every series |
| [`dash-cad`](https://github.com/Dash-organisation/dash-cad) | CAD files | when the mechanical design changes |

Each file lives in one repo only, and there is nothing to synchronise between them. `nathmo/running_robot` and `leorizkallah/DASH-01` are the previous repositories. Use them only to look something up.

### New projects

A project belongs in `dash-sim2real` if its result has to run on DASH-01 with the current robot code. It needs the same robot model, export and safety layer, and a copy of them in another repo would miss later fixes.

| Project | Where |
| --- | --- |
| New behaviour on DASH-01, such as running or turning | new branch and new series in `dash-sim2real` |
| Different training method for DASH-01 | `dash-sim2real`, in a new folder next to `BalanceRL/` and `RLframework/` if the code is very different |
| Modified DASH-01, such as new feet or motors | new model in `dash-sim2real`, CAD in `dash-cad` |
| Another robot, with its own electronics and code | new repo in the organisation |
| Tool that is useful without DASH-01 | new repo in the organisation |

At the end of a student project, tag the commits used for the report (for example `autumn-2026-final`). The next student continues from `main`.

## Setup

1. Ask an owner of the organisation for write access.
2. Clone the repos side by side. The tools that write reports look for `../dash-reports`, or for the folder given by `DASH_REPORTS_DIR`.

   ```bash
   git clone https://github.com/Dash-organisation/dash-sim2real.git
   git clone https://github.com/Dash-organisation/dash-reports.git    # about 900 MB
   cd dash-sim2real && tools/install-hooks.sh
   ```

3. Get access to the EPFL cluster with your own account and build the Python environment there: [`docs/scitas/README.md`](../scitas/README.md).
4. Read [`docs/rl/EXPERIMENTS.md`](../rl/EXPERIMENTS.md) for the list of series, then the record of the latest one in `dash-reports/docs/experiments/`. [`docs/rl/PROJECT_CONTEXT.md`](../rl/PROJECT_CONTEXT.md) has Léo-Paul's notes up to 23 November 2026.

## Choosing the starting point

Standing policies are trained in `BalanceRL/`, walking policies in `RLframework/`. The configurations are the presets in each `config.py`.

A new standing run can start from the weights of an earlier one with `--initialize-from <folder>/best`. Three conditions apply:

- **Both files are needed:** `best.msgpack` (weights) and `best.json` (configuration and observation statistics).
- **The robot model must be the same.** `train.py` stops with `incompatible parent` if the model, the start pose, the network sizes or the base gains differ. Changing the model means training from zero.
- **The run name must be new.** To continue an interrupted run, use `--resume auto` instead.

| Parent | Model | Weights (`best.msgpack`) | `best.json` |
| --- | --- | --- | --- |
| STAND-03, STAND-04 | `stand_v1`, `stand_v2`, `stand_xshape` | `checkpoints/standing03/`, `checkpoints/standing04/` | `dash-reports/report/data/standing03/results/<model>/`, same for `standing04` |
| QUIET-01v2 | same three | `checkpoints/quiet01v2/` | `dash-reports/report/data/quiet01v2/results/<model>/` |
| STAND-06 | `stand_xshape_measured_fwd` | `checkpoints/stand06/` | same folder |
| STAND-07 | `stand_xshape_measured_fwd` | **not in the repos** | **not in the repos** |
| STAND-08 (planted hold, job 3284663) | `stand_xshape_measured_home_dec06` | `checkpoints/stand08_planted_hold/` | same folder |

[`checkpoints/README.md`](../../checkpoints/README.md) gives the preset, the Slurm job and a warm-start command for STAND-06 and STAND-08. STAND-07 and the other runs of these series are only in Léo-Paul's SCITAS home, under `/home/rizkalla/running_robot_experiments/`. The exported `.npz` policies in `controller/deploy/bundles/` run on the robot, but `BalanceRL/train.py` cannot start from them.

Some older presets do not load from a fresh clone (checked on 18 December 2026). The presets ending in `_v2` need the folder `dash-01CAD-v2/`, which is not in the repo. `return_v1`, `quiet_v1`, `return_xshape` and `quiet_xshape` stop with `posture reference belongs to a different model`, because their reference was computed on a model file with Windows line endings. The STAND-06, STAND-07 and STAND-08 presets load.

`RLframework/train.py` has its own options: `--warm-start` for a checkpoint and `--warm-bundle` for an exported policy.

## One training series

### 1. Create the branch and the configuration

```bash
git switch main && git pull
git switch -c train/stand09
```

Add a preset to `BalanceRL/config.py`, and a test in `BalanceRL/tests/` if you change the environment or the rewards. Add an entry to `docs/rl/EXPERIMENTS.md` with the template in that file. Write the goal and the success criterion before training.

### 2. Try it on your computer

A run of a few steps finds most errors before the cluster queue does:

```bash
python BalanceRL/train.py --preset <preset> --name try --n-envs 8 --n-steps 8 --steps 64 --eval-envs 6 --set episode_s=2.0
python -m pytest BalanceRL/tests
```

`--eval-envs` must be a multiple of 6 for the quiet-standing presets (QUIET, STAND-06, STAND-08). Other presets have their own rule and stop with an assertion if it is not met.

### 3. Train on the cluster

Copy the closest job file, for example `BalanceRL/slurm/izar_stand08_planted_hold.sbatch`, and change the job name, the preset, the run name and the `--initialize-from` path (remove that option to start from zero). The STAND-06 to STAND-08 jobs ran from a separate folder with a checksum file, `source.sha256`, and the script that prepared it is not in the repo. In your copy, replace the `sha256sum` line with `git rev-parse HEAD`, so that the log shows the commit that was trained.

Commit and push the branch, then on the cluster:

```bash
cd ~/dash-sim2real && git fetch && git switch train/stand09 && git pull
sbatch BalanceRL/slurm/izar_stand09.sbatch
```

Following a job and copying the run back to your computer are explained in [`docs/scitas/README.md`](../scitas/README.md), sections 5.5 and 5.6.

### 4. Export and check the policy

```bash
python BalanceRL/export.py --run BalanceRL/runs/<run> --out controller/deploy/bundles/<name>.npz
python controller/deploy/run_policy.py --bundle controller/deploy/bundles/<name>.npz --mock --max-seconds 5
```

The export compares the policy with the simulation and must end with `[verify] PASS`. The second command runs it on a simulated CAN bus; keep `--mock`, because without it the command drives the motors.

### 5. Save the checkpoint

Copy the best checkpoint and its `best.json` into the repo, so that the next series can start from it:

```bash
mkdir -p checkpoints/stand09/<model>
cp BalanceRL/runs/<run>/best.msgpack BalanceRL/runs/<run>/best.json checkpoints/stand09/<model>/
```

Add a row for it to `checkpoints/README.md`. The git hook accepts `best.msgpack` files there even above 1 MiB. Nobody else can count on files that are only in a personal cluster folder.

### 6. Write the record in `dash-reports`

On a branch of `dash-reports`, create `docs/experiments/stand09_<YYYYMMDD>/STATUS.md` and add a row to `docs/experiments/README.md`. [`stand08_20261209_planted_hold`](https://github.com/Dash-organisation/dash-reports/blob/main/docs/experiments/stand08_20261209_planted_hold/STATUS.md) is a good example. A record contains:

- the question, the starting checkpoint and the preset;
- the Slurm job number, the commit and the cluster folder;
- the results with the number of trials, including what failed;
- the name of the exported policy and what is left to check on the robot.

Put small result files next to it, figures in `report/figures/` and videos in `report/videos/` (under 25 MB per file). After a change in `report/`, run `python report/scripts/build_report.py --manifest-only`.

Then complete the entry in `docs/rl/EXPERIMENTS.md` with the main result and a link to the record.

### 7. Test on the robot

Follow [`run_demo.md`](run_demo.md) to deploy and run the policy, with the name of your file, and section 8 of the main [README](../../README.md) for the checks. Someone must be next to the robot, with the E-STOP within reach. Write what happened in `docs/sim2real/journal/YYYY-MM-DD_journal.md`, and put the raw logs in `dash-reports/sim2real-logs/`.

### 8. Merge

Open one pull request per repo, each with a link to the other. Merge `dash-reports` first, so that the links from `EXPERIMENTS.md` work.

## Where each file goes

| File | Place |
| --- | --- |
| Code, presets, tests, cluster jobs | `dash-sim2real`: `BalanceRL/` or `RLframework/` |
| Exported policy (`.npz`) | `dash-sim2real`: `controller/deploy/bundles/` |
| `best.msgpack` and `best.json` | `dash-sim2real`: `checkpoints/<series>/<model>/` |
| Short entry: goal, result, status | `dash-sim2real`: `docs/rl/EXPERIMENTS.md` |
| Full record of a run | `dash-reports`: `docs/experiments/<series>_<date>/` |
| Figures, galleries, videos | `dash-reports`: `report/` |
| Journal of the robot tests | `dash-sim2real`: `docs/sim2real/journal/` |
| Raw robot logs | `dash-reports`: `sim2real-logs/` |
| `runs/`, `results/`, `logs/` | not in git |

A semester report or thesis is a separate document and does not go in these repos.
