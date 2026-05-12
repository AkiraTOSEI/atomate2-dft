#!/bin/bash
#PBS -l nodes=1:ppn=16
#PBS -j oe 
cd "$PBS_O_WORKDIR" || exit 1
if [ -f "./config.sh" ]; then
    . ./config.sh
fi
export I_MPI_COMPATIBILITY=4
NPROCS=$(wc -l < "$PBS_NODEFILE")

# 使い方: qsub -v MP_ID=mp-13 test.sh

# AtoMate Jobflow
if [ -n "${JOBFLOW_CONFIG_FILE:-}" ]; then
    echo "JOBFLOW_CONFIG_FILE=$JOBFLOW_CONFIG_FILE"
    if [ -f "$JOBFLOW_CONFIG_FILE" ]; then
        echo "JOBFLOW_CONFIG_FILE exists"
    else
        echo "Error: JOBFLOW_CONFIG_FILE not found: $JOBFLOW_CONFIG_FILE"
        exit 1
    fi
else
    echo "JOBFLOW_CONFIG_FILE is not set"
fi

# Python 3.9 では EncodingWarning が特殊なので env ではなくコード側で抑止（→ 次節参照）
unset PYTHONWARNINGS

# IP Addressの確認
echo "VASP Calulation Running on host: $(hostname)"
hostname -I
ip a | grep inet


ATOMATE2_PYTHON="${ATOMATE2_PYTHON:-python}"
echo "ATOMATE2_PYTHON=$ATOMATE2_PYTHON"


# --- CAL_MODE 確認 ---
if [ -z "$MP_ID" ]; then
    echo "❌ エラー: MP_ID 環境変数が未定義です。-v MP_ID=mp-13 のように指定してください。"
    exit 1
fi
echo "Using mp_id: $MP_ID"

# --- CAL_MODE 確認 ---
if [ -z "$CAL_MODE" ]; then
    CAL_MODE="relax"
    echo "CAL_MODE not specified; defaulting to relax"
else
    echo "Calculation mode: $CAL_MODE"
fi

# === 実行分岐 ===
if [ "$CAL_MODE" = "relax" ]; then
  "$ATOMATE2_PYTHON" relax.py "$MP_ID"
elif [ "$CAL_MODE" = "static" ]; then
  "$ATOMATE2_PYTHON" static.py "$MP_ID"
else
  echo "❌ Unknown CAL_MODE: $CAL_MODE"
  echo "✅ Supported modes: relax, static"
  exit 1
fi
