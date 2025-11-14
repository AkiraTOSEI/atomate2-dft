#!/bin/bash
#PBS -l nodes=1:ppn=16
#PBS -j oe
#PBS -N ph_job

export LANG="${LANG:-C}"
export LC_ALL="${LC_ALL:-$LANG}"
export LC_CTYPE="${LC_CTYPE:-$LANG}"


set -Eeuo pipefail

# To work directory where qsub was called
cd "${PBS_O_WORKDIR:-$PWD}"
export I_MPI_COMPATIBILITY=4
if [[ -n "${PBS_NODEFILE:-}" && -f "$PBS_NODEFILE" ]]; then
  NPROCS=$(wc -l < "$PBS_NODEFILE")
else
  NPROCS=$(command -v nproc >/dev/null 2>&1 && nproc || echo 1)
fi

# AtoMate Jobflow
export JOBFLOW_CONFIG_FILE="/home/afujii/atomate2/config/jobflow.yaml"
echo "JOBFLOW_CONFIG_FILE=$JOBFLOW_CONFIG_FILE"
head -20 "$JOBFLOW_CONFIG_FILE" || true

unset PYTHONWARNINGS
echo "VASP Calculation Running on host: $(hostname)"
hostname -I || true
ip a | grep inet || true


set +u
source ~/.bashrc
conda activate atomate2-py310-custom
set -u
# ---------------------------------------------------------------


which python || true
python -V || true
conda env list 2>/dev/null | grep -E '^\s*atomate2' || true


VASP_FILE_FROM_ENV="${VASP_FILE:-}"
VASP_FILE_ARG=""
show_help() { cat <<'EOF'
Usage:
  qsub -v VASP_FILE=<STRUCTURE.vasp> run_vasp.sh
  # またはローカル:
  # bash run_vasp.sh --file <STRUCTURE.vasp>
EOF
}
while [[ $# -gt 0 ]]; do
  case "$1" in
    --file|-f) VASP_FILE_ARG="${2:-}"; shift 2;;
    -h|--help) show_help; exit 0;;
    *) echo "[run_vasp.sh] Warning: unknown argument '$1' (ignored)"; shift;;
  esac
done

INPUT_VASP_FILE="${VASP_FILE_ARG:-$VASP_FILE_FROM_ENV}"
if [[ -z "$INPUT_VASP_FILE" ]]; then
  echo "[run_vasp.sh] ERROR: No input .vasp specified." >&2
  show_help
  exit 2
fi
if [[ ! -f "$INPUT_VASP_FILE" ]]; then
  echo "[run_vasp.sh] ERROR: File not found: $INPUT_VASP_FILE" >&2
  exit 2
fi
echo "[run_vasp.sh] Using structure file: $INPUT_VASP_FILE"


export MPLBACKEND="${MPLBACKEND:-Agg}"

python phonon_wf.py --file "$INPUT_VASP_FILE"
