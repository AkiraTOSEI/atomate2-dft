#!/bin/bash

set -eo pipefail

if [ -n "${PBS_O_WORKDIR:-}" ]; then
    cd "$PBS_O_WORKDIR" || exit 1
fi

if [ -n "${PBS_O_PATH:-}" ]; then
    export PATH="$PBS_O_PATH:$PATH"
fi

if [ -f "./config.sh" ]; then
    . ./config.sh
fi

echo "Monitoring job completion..."
if [ ! -f "new_jobs.txt" ]; then
    echo "Error: new_jobs.txt not found."
    exit 1
fi

while true; do
    # Get currently queued/running jobs. Keep this robust even when no jobs exist.
    JOB_USER="${USER:-${PBS_O_LOGNAME:?USER or PBS_O_LOGNAME is not set}}"
    (qstat -u "$JOB_USER" 2>/dev/null || true) \
        | awk -v user="$JOB_USER" 'NR > 5 && $2 == user {print $1}' \
        | cut -d'.' -f1 > running_jobs.txt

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

# Convex hullの計算と結果のコピーを行う
ATOMATE2_PYTHON="${ATOMATE2_PYTHON:-python}"
if ! command -v "$ATOMATE2_PYTHON" >/dev/null 2>&1; then
    echo "Error: atomate2 python not found: $ATOMATE2_PYTHON"
    exit 1
fi

echo "Running convex hull with: $ATOMATE2_PYTHON"
"$ATOMATE2_PYTHON" compute_convex_hull.py
./copy_vasp_results.sh
