#!/usr/bin/env bash
set -Eeuo pipefail
shopt -s nullglob

VASP_DIR="poscar_list"   # ここは必要なら変更
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_RUN_VASP="$SCRIPT_DIR/run_vasp.sh"
SRC_PY="$SCRIPT_DIR/phonon_wf.py"

if [[ ! -d "$VASP_DIR" ]]; then
  echo "Error: directory '$VASP_DIR' not found." >&2
  exit 1
fi
if [[ ! -f "$SRC_RUN_VASP" || ! -f "$SRC_PY" ]]; then
  echo "Error: run_vasp.sh or phonon_wf.py not found next to this script." >&2
  exit 1
fi

files=( "$VASP_DIR"/*.vasp )
if (( ${#files[@]} == 0 )); then
  echo "No .vasp files under '$VASP_DIR'."
  exit 0
fi

for vasp in "${files[@]}"; do
  base="$(basename "$vasp")"   # AAA.vasp
  name="${base%.vasp}"         # AAA

  # 既存ディレクトリがあれば削除して作り直す
  if [[ -d "$name" ]]; then
    echo "[INFO] Remove existing dir: $name"
    rm -rf -- "$name"
  fi
  mkdir -p "$name"

  mkdir -p "$name"
  cp -f "$vasp" "$name/"
  cp -f "$SRC_RUN_VASP" "$SRC_PY" "$name/"

  (
    cd "$name"
    chmod +x run_vasp.sh
    # 重要：--file は使わない。-v で環境変数として渡す
    jobid=$(qsub -N "ph_${name}" -v VASP_FILE="$base" run_vasp.sh)
    echo "Submitted '$name' -> $jobid"
  )
done
