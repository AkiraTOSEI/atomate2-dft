#!/bin/bash 
#PBS -l nodes=1:ppn=16
#PBS -j oe 
cd $PBS_O_WORKDIR
export I_MPI_COMPATIBILITY=4
NPROCS=$(cat $PBS_NODEFILE | wc -l)

# 使い方: qsub -v MP_ID=mp-13 test.sh

# AtoMate Jobflow
export JOBFLOW_CONFIG_FILE="/home/afujii/atomate2/config/jobflow.yaml"

# IP Addressの確認
echo "VASP Calulation Running on host: $(hostname)"
hostname -I
ip a | grep inet


source ~/.bashrc
conda activate atomate2

# MongoDB test
# MongoDB test (hostはログインノードのIPにする)
python -c "
from pymongo import MongoClient
try:
    client = MongoClient('mongodb://192.168.0.100:27017/', serverSelectionTimeoutMS=3000)
    client.admin.command('ping')
    print('✅ MongoDB connection successful.')
except Exception as e:
    print('❌ MongoDB connection failed:', e)
"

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
  python relax.py "$MP_ID"
elif [ "$CAL_MODE" = "static" ]; then
  python static.py "$MP_ID"
else
  echo "❌ Unknown CAL_MODE: $CAL_MODE"
  echo "✅ Supported modes: relax, relax_static"
  exit 1
fi
