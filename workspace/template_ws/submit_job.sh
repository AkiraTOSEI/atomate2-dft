#!/bin/bash

###############################################################################
# submit_relax_job.sh
#
# 📘 Usage:
#     bash submit_job.sh mp-XXX
#
# 📝 Description:
#   This script automates the process of:
#     1. Downloading a structure from the Materials Project using `download_poscar.py`
#     2. Submitting a VASP relaxation job to an HPC cluster via `qsub test.sh`
#
# 🛠️ Requirements:
#   - download_poscar.py (in the same directory)
#   - test.sh (PBS job script that accepts MP_ID and runs relax.py)
#   - relax.py (reads ${MP_ID}_POSCAR.vasp and runs relaxation)
#   - A valid Materials Project API key (in ~/.pmgrc.yaml or passed explicitly)
#   - Conda environment with atomate2, pymatgen, jobflow, etc.
#
# 🔁 Example (single job):
#     bash submit_job.sh mp-13
#å
# 🔁 Example (batch jobs):
#     for id in mp-13 mp-149 mp-6972; do
#         bash submit_job.sh "$id"
#     done
#
# ❗ Notes:
#   - This script must be run from a login/head node that can access the internet
#   - The HPC cluster must use PBS (`qsub`) for job submission
###############################################################################

# --- Check input arguments ---
if [ $# -lt 2 ]; then
  echo "❌ Usage: $0 mp-XXX [relax | relax_static]"
  exit 1
fi

MP_ID="$1"
CAL_MODE="${2:-relax}"  # default: relax

# job script name
JOB_SCRIPT="run_vasp.sh"


# --- Check file existence ---
POSCAR_FILE="poscars/${MP_ID}.vasp"
if [ ! -f "$POSCAR_FILE" ]; then
  echo "❌ POSCAR file not found: $POSCAR_FILE"
  exit 1
fi

# --- create logs directory if it doesn't exist ---
mkdir -p logs


### 以下の処理は、jobの投入時間が長くなるため、コメントアウト。relax.pyの中で計算済みのファイルが存在するか確認し、存在しない場合のみ計算を行うようにする 
# should_skip.pyを使い、すでに計算済みのファイルが存在するか確認. 存在するなら1を返し、計算を続行するなら0を返す
#SKIP_FILE="skip_files/${MP_ID}.skip"
#python should_skip.py "$MP_ID"
#if [ -f "$SKIP_FILE" ]; then
#  echo "✅ Skip file found: $SKIP_FILE. Skipping job submission."
#  exit 0
#fi

# --- ジョブ投入分岐 ---
if [ "$CAL_MODE" = "relax_static" ]; then
  echo "🚀 Submitting RELAX job for $MP_ID"
  RELAX_JOB_ID=$(qsub -v MP_ID=$MP_ID,CAL_MODE=relax -N relax_$MP_ID -o logs/${MP_ID}_relax.log run_vasp.sh)

  echo "🚀 Submitting STATIC job for $MP_ID (after relax job completes)"
  qsub -v MP_ID=$MP_ID,CAL_MODE=static -N static_$MP_ID -o logs/${MP_ID}_static.log -W depend=afterok:$RELAX_JOB_ID run_vasp.sh

else
  echo "🚀 Submitting $CAL_MODE job for $MP_ID"
  qsub -v MP_ID=$MP_ID,CAL_MODE=$CAL_MODE -N ${CAL_MODE}_$MP_ID -o logs/${MP_ID}_${CAL_MODE}.log run_vasp.sh
fi
