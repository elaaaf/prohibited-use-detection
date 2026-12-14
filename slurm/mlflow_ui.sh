#!/bin/bash
#SBATCH --job-name=mlflow_ui
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=02:00:00
#SBATCH --output=results/logs/mlflow_ui_%j.out
# Starts the MLflow web page on a compute node. Submit from the repo root:
#   sbatch slurm/mlflow_ui.sh
# Then open the log: it prints the exact ssh command to run ON YOUR LAPTOP.
set -eo pipefail   # (no -u: module scripts can trip over unset variables)
cd "$SLURM_SUBMIT_DIR"

module load python/3.12.1
unset PYTHONPATH
source /ibex/user/$USER/venvs/eval-tools/bin/activate

PORT=$((5000 + RANDOM % 1000))          # random port, so you never clash with another user
NODE=$(hostname)
echo "================================================================"
echo "MLflow is starting on node ${NODE}, port ${PORT}."
echo "On YOUR LAPTOP, open a new terminal and run:"
echo ""
echo "   ssh -N -L ${PORT}:${NODE}:${PORT} ${USER}@ilogin.ibex.kaust.edu.sa"
echo ""
echo "(use the login address you normally ssh to, if different)"
echo "Then open in your browser:  http://localhost:${PORT}"
echo "The page stays up until this job ends (2 hours) or: scancel ${SLURM_JOB_ID}"
echo "================================================================"

# Ibex Python has no built-in sqlite3: start MLflow with pysqlite3 in its place
python -c "import sys, pysqlite3; sys.modules['sqlite3'] = pysqlite3; from mlflow.cli import cli; cli()" \
       server --backend-store-uri "sqlite:///$PWD/results/mlflow/mlflow.db" --host 0.0.0.0 --port "$PORT"
