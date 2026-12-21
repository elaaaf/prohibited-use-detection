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
echo ""
echo "TO SHARE IT with another person who has an Ibex account, send them these two lines."
echo "They run the first one on THEIR laptop, with THEIR own Ibex username:"
echo ""
echo "   ssh -N -L ${PORT}:${NODE}:${PORT} THEIR_IBEX_USERNAME@ilogin.ibex.kaust.edu.sa"
echo "   then open http://localhost:${PORT}"
echo ""
echo "You both see the same runs and save to the same decisions file."
echo "================================================================"

python dashboard/server.py --port "$PORT"
