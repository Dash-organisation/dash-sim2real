# CLAUDE.md — dash-sim2real

DASH-01: a 6-DoF biped (Raspberry Pi 3B, CAN motors, 100 Hz loop targeted, 91 to 95 Hz measured). This repo holds the robot stack, the RL training and the robot model. Reports and experiment records are in `dash-reports`. Human docs: `README.md`. Write code, docs and commit messages in English.

## Setup check (start of every session)

Run `git config core.hooksPath`. If it does not print `tools/hooks`, the git hooks are not installed in this clone: tell the user in one sentence (they block files over 1 MiB and keep the graphify graph fresh) and offer to run `tools/install-hooks.sh`. If `graphify` is missing, also offer `uv tool install graphifyy` (or `pipx install graphifyy`) first. When the user asks to "set up the repo", do both. Details: `README.md`, "First-time setup".

## Layout (phase 1 names, do not rename)

- `controller/` — robot stack (= `~/running_robot/robot/` on the Pi). Owner: Tim.
- `BalanceRL/` (standing: STAND, QUIET) and `RLframework/` (locomotion) — training. Owner: Léo-Paul.
  The current standing plant is `BalanceRL/model/stand_xshape_measured.xml` (measured CoM, 2026-11-30); `stand_xshape.xml` is the draft-CoM plant kept for the past records. Use the measured one for new work.
- `docs/rl/EXPERIMENTS.md` — one entry per series; `docs/rl/PROJECT_CONTEXT.md` — RL handoff notes.
- `docs/sim2real/` — robot tests: `README.md` (current state, open gaps E1–E10, index), `journal/`, `analysis/`, `logs/`, names starting with the date. French, with an English summary at the end of each document. All docs: `docs/README.md`.
- `dash-01CAD/` — current robot model; `checkpoints/` — warm-start `best.msgpack` (and its `best.json`); `xshape_closed/` — meshes of the xshape standing plants.

## Workflow

- **Training work (new series, continuing a run, export, records): read `docs/howto/continue_training.md` first and follow it.** It says which checkpoint can be a parent, which files go in which repo, and what a record contains. Work for DASH-01, including a new behaviour such as running, stays in the existing repos. A new repo is only for another robot or a tool that is useful without DASH-01: ask the user first.
- Work on one branch: `train/<topic>` (training), `hw/<topic>` (hardware), `exp/<topic>` (throwaway). Never commit to `main` directly.
- Commit messages: `area: what changes` (e.g. `BalanceRL: add quiet-pose curriculum`).
- **Files over 1 MiB never go in this repo** (pre-commit hook; only `controller/deploy/bundles/*.npz`, `checkpoints/**/best.msgpack` and `xshape_closed/meshes/*.stl` are allowed). Videos, `progress.jsonl`, archives and traces go in the `dash-reports` repo. Do not use `--no-verify` to get around it.
- `runs/`, `results/`, `logs/` are training outputs: ignored, never commit them.
- New series: entry in `docs/rl/EXPERIMENTS.md`, best checkpoint in `checkpoints/<series>/<model>/`, record in `docs/experiments/<series>_<date>/` of `dash-reports`.
- Other repos are cloned next to this one: `../dash-reports` (reports, experiment records, videos, raw logs) and `../dash-cad` (CAD). The tools that write reports use `../dash-reports` or `$DASH_REPORTS_DIR` (`RLframework/tools/reports_dir.py`). Writing the record of a series in `dash-reports` is part of the training workflow. Otherwise edit those repos only when the user asks. Always use a separate branch and PR there, and read that repo's `CLAUDE.md` first.

## Tests

```bash
python -m pytest BalanceRL/tests RLframework/tests          # training
python -m pytest controller/fixed_gait/webui/tests controller/deploy/tests   # robot stack, offline (mock CAN)
```
Known failures on `main` (18 December 2026), because some files are not in the repo or a test is flaky: web UI 7, `controller/deploy` 2, `BalanceRL` 7, `RLframework` 4 failures and 5 errors. `RLframework/tests/test_cad_v2.py` fails at import: add `--ignore=RLframework/tests/test_cad_v2.py`. Only a new failure matters. Run the web UI tests alone: next to another suite in the same clone, they give false errors.

## Robot safety (always)

- Never run anything that can move the motors: `policy_cli.py pose|run`, `run_policy.py` without `--mock`, the web UI API (`curl …:8081/api/…`), or `deploy_to_pi.sh` without `--check`. Ask the user and let the operator do it.
- `ssh`/`scp` to the Pi (`nemo@192.168.4.1`) only when the user asks.
- Touching `controller/` means the full checklist in `README.md` §8 before merging into `main`; tell Tim.

## Saving tokens

- Do not open large or generated files: `*.npz`, `*.msgpack`, `graphify-out/graph.json`. Use `head`, `jq` or a short Python one-liner on what you need.
- Do not read `docs/sim2real/` journals whole: use `graphify section "<heading>"`.

## graphify

The knowledge graph lives in `graphify-out/` (built locally, not committed; `tools/install-hooks.sh` builds it and the git hooks refresh it after each commit/checkout/merge).

- When `graphify-out/graph.json` exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened.
- Read `graphify-out/GRAPH_REPORT.md` only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` (AST only, no API cost) if the git hooks are not installed.
- If `graphify` is not installed, skip these rules and say once that `uv tool install graphifyy` would enable them.
