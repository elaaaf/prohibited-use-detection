#!/bin/bash
#SBATCH --job-name=run_model
#SBATCH --gpus=1
#SBATCH --constraint=a100   # required: without it Slurm gives the oldest GPU
#SBATCH --cpus-per-task=16
#SBATCH --mem=100G          # Ibex limit is 120G per A100
#SBATCH --time=04:00:00     # resumable: if cut off, just resubmit
#SBATCH --output=results/logs/run_model_%j.out
# Runs the model from configs/models.yaml (active_model) on one results folder.
# Submit from the repo root:
#   sbatch slurm/run_model.sh my_run                  (results/my_run/items.csv)
#   sbatch slurm/run_model.sh my_run --limit 10       (quick test on 10 items)
#   sbatch slurm/run_model.sh my_run --model <key>    (another model from models.yaml)
set -eo pipefail   # (no -u: module scripts can trip over unset variables)
cd "$SLURM_SUBMIT_DIR"
NAME="${1:?give a results folder name, e.g. my_run}"; shift

# Environment routine: load Python, clear PYTHONPATH, activate the venv
module load python/3.12.1
unset PYTHONPATH
module load cuda/12.4.1                    # nvcc compiler for on-the-fly GPU kernels
export CUDA_HOME=$(dirname $(dirname $(which nvcc)))
export VLLM_USE_FLASHINFER_SAMPLER=0       # use the PyTorch sampler, no compiling needed
source /ibex/user/$USER/venvs/vllm-cu12/bin/activate
export HF_HOME=/ibex/user/$USER/hf_cache  # models are downloaded here

nvidia-smi --query-gpu=name,memory.total --format=csv   # confirm you got an 80GB A100
python detectors/run_model.py --items "results/$NAME/items.csv" --out-dir "results/$NAME/predictions" "$@"

# then write the AI summary shown in the dashboard's overview (skipped for --limit test runs)
if [[ " $* " != *" --limit "* ]]; then
    python evaluation/summarise.py --name "$NAME" $(echo "$@" | grep -o -- "--model [^ ]*" || true)
fi
