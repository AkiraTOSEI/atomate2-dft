#!/bin/bash 
#PBS -l nodes=1:ppn=16
#PBS -N test
#PBS -j oe
#PBS -o output.log
cd $PBS_O_WORKDIR
export I_MPI_COMPATIBILITY=4
NPROCS=$(cat $PBS_NODEFILE | wc -l)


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

# Main
python relax.py
