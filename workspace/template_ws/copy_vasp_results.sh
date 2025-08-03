#!/bin/bash

# Script to copy VASP result files from *_relaxation directories
# Excludes directories starting with mp- or agm

# Create the target base directory if it doesn't exist
mkdir -p ../DFT_relaxed_results

# Find all directories matching *_relaxation that don't start with mp- or agm
for relaxation_dir in $(find . -maxdepth 1 -type d -name "*_relaxation" | grep -v "./mp-" | grep -v "./agm"); do
    # Remove ./ prefix and _relaxation suffix to get target_name
    target_name=$(basename "$relaxation_dir" | sed 's/_relaxation$//')
    
    echo "Processing: $relaxation_dir -> target_name: $target_name"
    
    # Create target directory
    target_dir="../DFT_relaxed_results/$target_name"
    mkdir -p "$target_dir"
    
    # Find all job directories in the relaxation directory
    job_dirs=($(find "$relaxation_dir" -maxdepth 1 -type d -name "job*" | sort))
    
    if [ ${#job_dirs[@]} -eq 0 ]; then
        echo "  No job directories found in $relaxation_dir"
        continue
    fi
    
    # Find the newest job directory by modification time
    newest_job=""
    newest_time=0
    
    for job_dir in "${job_dirs[@]}"; do
        job_time=$(stat -c %Y "$job_dir" 2>/dev/null || stat -f %m "$job_dir" 2>/dev/null)
        if [ "$job_time" -gt "$newest_time" ]; then
            newest_time=$job_time
            newest_job=$job_dir
        fi
    done
    
    if [ -n "$newest_job" ]; then
        echo "  Copying from newest job directory: $newest_job"
        # Copy all contents from the newest job directory
        cp -r "$newest_job"/* "$target_dir/"
        echo "  Copied job results to $target_dir"
    else
        echo "  Could not determine newest job directory"
        continue
    fi
    
    # Copy the corresponding .vasp file from poscars directory
    vasp_file="./poscars/${target_name}.vasp"
    if [ -f "$vasp_file" ]; then
        cp "$vasp_file" "$target_dir/"
        echo "  Copied $vasp_file to $target_dir"
    else
        echo "  Warning: $vasp_file not found"
    fi
    
    echo "  Completed processing $target_name"
    echo ""
done

echo "Script completed. Results are in ../DFT_relaxed_results/"