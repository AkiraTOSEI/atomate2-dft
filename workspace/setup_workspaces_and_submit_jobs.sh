#!/bin/bash

# Script to set up workspaces for each subdirectory in ./proposed_poscars

# Check if proposed_poscars directory exists
if [ ! -d "./proposed_poscars" ]; then
    echo "Error: ./proposed_poscars directory not found!"
    exit 1
fi

# Check if template_ws directory exists
if [ ! -d "./template_ws" ]; then
    echo "Error: ./template_ws directory not found!"
    exit 1
fi

# Loop through each subdirectory in ./proposed_poscars
for subdir in ./proposed_poscars/*/; do
    # Skip if not a directory
    [ ! -d "$subdir" ] && continue
    
    # Extract subdirectory name (remove path and trailing slash)
    subdir_name=$(basename "$subdir")
    
    echo "Processing subdirectory: $subdir_name"
    
    # 1. Create workspace directory
    workspace_dir="ws__${subdir_name}"
    mkdir -p "$workspace_dir"
    echo "  Created directory: $workspace_dir"
    
    # 2. Create poscars subdirectory
    mkdir -p "${workspace_dir}/poscars"
    echo "  Created directory: ${workspace_dir}/poscars"
    
    # 3. Copy all files from subdirectory to workspace/poscars
    cp "$subdir"* "${workspace_dir}/poscars/" 2>/dev/null
    echo "  Copied files from $subdir to ${workspace_dir}/poscars/"
    
    # 4. Copy .sh and .py files from template_ws to workspace
    cp ./template_ws/*.sh "${workspace_dir}/" 2>/dev/null
    cp ./template_ws/*.py "${workspace_dir}/" 2>/dev/null
    cp ./template_ws/should_skip* "${workspace_dir}/" 2>/dev/null
    chmod +x "${workspace_dir}"/*.sh 2>/dev/null
    echo "  Copied template files to $workspace_dir/"
    
    # 5. cd into workspace and run submit_all_jobs.sh
    echo "  Entering $workspace_dir and running submit_all_jobs.sh..."
    (
        cd "$workspace_dir" && ./submit_all_jobs.sh
    )
    ## 5. cd into workspace and run test_echo.sh
    #echo "  Entering $workspace_dir and running test_echo.sh..."
    #(
    #    cd "$workspace_dir" && ./test_echo.sh
    #)
    
    echo "  Completed processing $subdir_name"
    echo "----------------------------------------"
done

echo "All subdirectories processed successfully!"
