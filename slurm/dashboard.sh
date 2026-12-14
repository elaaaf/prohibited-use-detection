#!/bin/bash
#SBATCH --job-name=dashboard
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=08:00:00
#SBATCH --output=results/logs/dashboard_%j.out
# Starts the review dashboard on a compute node (no GPU needed). Submit from the repo root:
#   sbatch slurm/dashboard.sh
# Then open the log: it prints the exact ssh command to run ON YOUR LAPTOP.
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

module load python/3.12.1
unset PYTHONPATH
source /ibex/user/$USER/venvs/eval-tools/bin/activate

PORT=$((8600 + RANDOM % 1000))          # random port, so you never clash with another user
NODE=$(hostname)
echo "================================================================"
echo "The dashboard is starting on node ${NODE}, port ${PORT}."
echo "On YOUR LAPTOP, open a new terminal and run:"
echo ""
echo "   ssh -N -L ${PORT}:${NODE}:${PORT} ${USER}@ilogin.ibex.kaust.edu.sa"
echo ""
echo "(use the login address you normally ssh to, if different)"
echo "Then open in your browser:  http://localhost:${PORT}"
echo "The dashboard stays up until this job ends (8 hours) or: scancel ${SLURM_JOB_ID}"
echo "================================================================"

python dashboard/server.py --port "$PORT"
