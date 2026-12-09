#!/bin/bash -l
#SBATCH --job-name=stand08-planted
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=48G
#SBATCH --gres=gpu:1
#SBATCH --time=06:00:00
#SBATCH --exclude=i39
#SBATCH --output=stand08-planted-%j.out
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?submit from the isolated experiment directory}"
module purge
source "$HOME/venvs/dash-v2/bin/activate"
export PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export XLA_PYTHON_CLIENT_PREALLOCATE=false JAX_ENABLE_X64=0 JAX_PLATFORMS=cuda
export PYTHONFAULTHANDLER=1

sha256sum --quiet -c source.sha256
python BalanceRL/train.py --preset stand08_planted_hold \
    --name stand08_planted_hold_s2 --seed 2 --devices 1 --eval-envs 96 \
    --initialize-from parent/best --walltime-hours 5.5
