#!/bin/bash -l
#SBATCH --job-name=stand07-pilot
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --mem=48G
#SBATCH --gres=gpu:1
#SBATCH --time=04:00:00
#SBATCH --exclude=i39
#SBATCH --output=stand07-pilot-%j.out
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?submit from the isolated experiment directory}"
module purge
source "$HOME/venvs/dash-v2/bin/activate"
export PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export XLA_PYTHON_CLIENT_PREALLOCATE=false JAX_ENABLE_X64=0 JAX_PLATFORMS=cuda
export PYTHONFAULTHANDLER=1

sha256sum -c source.sha256
python BalanceRL/train.py --preset "${1:-stand07_pilot}" --name "${2:-stand07_pilot_s3}" --seed 3 \
    --initialize-from parents/stand06/best --devices 1 --eval-envs 112 --walltime-hours 3.5
