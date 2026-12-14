#!/bin/bash
#SBATCH --job-name=summarise
#SBATCH --gpus=1
#SBATCH --constraint=a100
#SBATCH --cpus-per-task=8
#SBATCH --mem=100G
#SBATCH --time=00:30:00
#SBATCH --output=results/logs/summarise_%j.out
# Writes the AI summary of a results folder (shown in the dashboard's overview).
# Submit from the repo root:   sbatch slurm/summarise.sh sample
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
NAME="${1:?give a results folder name, e.g. sample}"; shift

module load python/3.12.1
unset PYTHONPATH
module load cuda/12.4.1
export CUDA_HOME=$(dirname $(dirname $(which nvcc)))
export VLLM_USE_FLASHINFER_SAMPLER=0
source /ibex/user/$USER/venvs/vllm-cu12/bin/activate
export HF_HOME=/ibex/user/$USER/hf_cache

python evaluation/summarise.py --name "$NAME" "$@"
