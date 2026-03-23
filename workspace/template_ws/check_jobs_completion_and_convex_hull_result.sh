#!/bin/bash

set -eo pipefail

echo "Monitoring job completion..."
if [ ! -f "new_jobs.txt" ]; then
    echo "Error: new_jobs.txt not found."
    exit 1
fi

while true; do
    # Get currently queued/running jobs. Keep this robust even when no jobs exist.
    qstat -u afujii 2>/dev/null | awk 'NR > 5 && $2 == "afujii" {print $1}' | cut -d'.' -f1 > running_jobs.txt

    # Check if any new jobs are still running
    still_running=$(comm -12 <(sort new_jobs.txt) <(sort running_jobs.txt))

    if [ -z "$still_running" ]; then
        echo "All submitted jobs have finished!"
        break
    else
        echo "Jobs still running. Waiting 30 seconds..."
        sleep 30
    fi
done

# Clean up temporary files
rm -f initial_jobs.txt current_jobs.txt new_jobs.txt running_jobs.txt

# Convex hullの計算と結果のコピーを行う
ATOMATE2_PYTHON="${ATOMATE2_PYTHON:-/home/afujii/anaconda3/envs/atomate2/bin/python}"
if [ ! -x "$ATOMATE2_PYTHON" ]; then
    echo "Error: atomate2 python not found: $ATOMATE2_PYTHON"
    exit 1
fi

echo "Running convex hull with: $ATOMATE2_PYTHON"
"$ATOMATE2_PYTHON" compute_convex_hull.py
./copy_vasp_results.sh

# 計算ディレクトリの削除（検証時は保持）
rm -rf mp-*_relaxation agm*_relaxation
rm -rf __pycache__ logs/mp-* logs/agm*

# Keep only the latest log lines without truncating to zero.
if [ -f check_jobs.log ]; then
    tail -n 50 check_jobs.log > check_jobs.log.tmp
    mv check_jobs.log.tmp check_jobs.log
fi
