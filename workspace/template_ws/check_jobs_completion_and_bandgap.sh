#!/bin/bash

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
JOB_USER="${USER:-${PBS_O_LOGNAME:?USER or PBS_O_LOGNAME is not set}}"
while true; do
    # Get currently running jobs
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

# Band gapの計算を行う
ATOMATE2_PYTHON="${ATOMATE2_PYTHON:-python}"
"$ATOMATE2_PYTHON" calculate_bandgap.py
