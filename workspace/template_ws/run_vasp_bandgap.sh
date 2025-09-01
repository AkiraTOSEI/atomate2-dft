#!/bin/bash 
#PBS -l nodes=1:ppn=16
#PBS -j oe 
cd $PBS_O_WORKDIR
export I_MPI_COMPATIBILITY=4
NPROCS=$(cat $PBS_NODEFILE | wc -l)

# 使い方: qsub -v MP_ID=mp-13 test.sh

# AtoMate Jobflow
export JOBFLOW_CONFIG_FILE="/home/afujii/atomate2/config/jobflow.yaml"
echo "JOBFLOW_CONFIG_FILE=$JOBFLOW_CONFIG_FILE"
head -20 "$JOBFLOW_CONFIG_FILE"

# Python 3.9 では EncodingWarning が特殊なので env ではなくコード側で抑止（→ 次節参照）
unset PYTHONWARNINGS

# IP Addressの確認
echo "VASP Calulation Running on host: $(hostname)"
hostname -I
ip a | grep inet


source ~/.bashrc
conda activate atomate2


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
  python relax_bandgap.py "$MP_ID"
elif [ "$CAL_MODE" = "static" ]; then
  raise "❌ static mode is not supported in this script. Use relax_static mode instead."
else
  echo "❌ Unknown CAL_MODE: $CAL_MODE"
  echo "✅ Supported modes: relax, relax_static"
  exit 1
fi
