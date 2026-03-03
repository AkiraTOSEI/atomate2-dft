#!/bin/bash


echo "Monitoring job completion..."
while true; do
    # Get currently running jobs
    qstat -u afujii | grep "afujii" | awk '{print $1}' | cut -d'.' -f1 > running_jobs.txt
    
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
conda activate atomate2
python compute_convex_hull.py
./copy_vasp_results.sh

# 計算ディレクトリの削除（検証時は保持）
rm -rf mp-*_relaxation agm*_relaxation
rm -rf __pycache__ logs/mp-* logs/agm*
tail -n 50 check_jobs.log > check_jobs.log
