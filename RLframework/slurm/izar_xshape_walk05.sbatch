#!/bin/bash -l
# WALK-05: slow walking (0.25-0.625 m/s) from random weights on the X-shape plant, one V100 per seed.
# Submit from the repo root, after `mkdir -p RLframework/logs`:
#     sbatch RLframework/slurm/izar_xshape_walk05.sbatch
# Two seeds (0 and 1) run as an array, because one fresh walking seed can fail on its own.
#SBATCH --job-name=walk05
#SBATCH --array=0-1
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=90G
#SBATCH --gres=gpu:1
#SBATCH --time=12:00:00
#SBATCH --exclude=i39
#SBATCH --output=RLframework/logs/%x-%A_%a.out
set -euo pipefail
deadline=$(( $(date +%s) + 43200 ))
module purge
export PATH=$HOME/.local/bin:$PATH
source "${VENV:-$HOME/venvs/dash-v2}/bin/activate"
cd "${REPO:-$SLURM_SUBMIT_DIR}"
export XLA_PYTHON_CLIENT_PREALLOCATE=false OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONUNBUFFERED=1 MUJOCO_GL=egl JAX_ENABLE_X64=0
seed=$SLURM_ARRAY_TASK_ID
name=xshape_walk05_s${seed}
test ! -e "RLframework/runs/$name"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
env JAX_PLATFORMS=cpu timeout 300 python -m unittest RLframework.tests.test_xshape_walk05 \
    RLframework.tests.test_swing_clearance RLframework.tests.test_clearance_eval -q
export JAX_PLATFORMS=cuda
timeout 180 python RLframework/tools/gpu_startup_probe.py --output "validation/gpu-startup-s${seed}.json"
python RLframework/train.py --preset xshape_walk05 --name "$name" --seed "$seed" \
    --eval-envs 12 --deadline-epoch "$deadline" \
    --description "Fresh 0.25-0.625 m/s walking on the STAND-08 X-shape plant; flat-feet recipe, 15-35 mm swing height, 2.8 Hz clock ceiling, 60% stance"
