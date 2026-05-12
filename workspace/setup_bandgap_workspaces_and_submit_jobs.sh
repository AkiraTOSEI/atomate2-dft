#!/bin/bash

# Script to set up workspaces for each subdirectory in ./proposed_poscars

if [ -f "./config.sh" ]; then
    . ./config.sh
fi

# Check if proposed_poscars_bandgap directory exists
if [ ! -d "./proposed_poscars_bandgap" ]; then
    echo "Error: ./proposed_poscars_bandgap directory not found!"
    exit 1
fi

# Ensure at least one subdirectory exists
if ! compgen -G "./proposed_poscars_bandgap/*/" > /dev/null; then
    echo "Error: no subdirectories found in ./proposed_poscars_bandgap"
    exit 1
fi

# Check if template_ws directory exists
if [ ! -d "./template_ws" ]; then
    echo "Error: ./template_ws directory not found!"
    exit 1
fi

# Loop through each subdirectory in ./proposed_poscars
for subdir in ./proposed_poscars_bandgap/*/; do
    # Skip if not a directory
    [ ! -d "$subdir" ] && continue
    
    # Extract subdirectory name (remove path and trailing slash)
    subdir_name=$(basename "$subdir")
    
    echo "Processing subdirectory: $subdir_name"
    
    # 1. Create workspace directory
    workspace_dir="ws__${subdir_name}"
    # 2) ステージング領域（workspace_dir と同じFS直下に作ること）
    stage="$(mktemp -d "${workspace_dir}.staging.XXXX")"

    # 3) ステージングにディレクトリ構造を用意
    mkdir -p "$stage/poscars" "$stage/logs"
    echo "  Created directory: $workspace_dir"
    echo "  Created directory: ${workspace_dir}/poscars"
    
    # 3. Copy all files from subdirectory to workspace/poscars
    rsync -a --delete  "${subdir}"/ "${stage}/poscars"/
    echo "  Copied files from ${subdir} to ${stage}/poscars/"
    
	    # 4. Copy .sh and .py files from template_ws to workspace
	    rsync -a  ./template_ws/ "$stage"/
	    if [ -f "./config.sh" ]; then
	        cp ./config.sh "$stage/config.sh"
	    fi
	    chmod +x "$stage"/*.sh 2>/dev/null || true
    echo "  Staged template files into $stage/"
    #cp ./template_ws/*.sh "${workspace_dir}/" 2>/dev/null
    #cp ./template_ws/*.py "${workspace_dir}/" 2>/dev/null
    #cp ./template_ws/should_skip* "${workspace_dir}/" 2>/dev/null
    #chmod +x "${workspace_dir}"/*.sh 2>/dev/null
    #echo "  Copied template files to $workspace_dir/"
    ## 完了セマフォ（読む側は .READY を見れば“出来上がり”と判定できる）
    #date +"%F %T %z" > "$workspace_dir/.READY"

    # 6) 原子的置換（同一FSなら mv は原子的）
    #    mv -T が無い環境のフォールバックも用意
    if mv -T "$stage" "$workspace_dir" 2>/dev/null; then
      :
    else
      if [ -e "$workspace_dir" ]; then
        echo "Error: $workspace_dir already exists; refusing to delete it automatically."
        echo "Staged workspace remains at: $stage"
        exit 1
      fi
      mv "$stage" "$workspace_dir"
    fi
    echo "  Activated workspace: $workspace_dir"
    
    
    # 7) 完了セマフォ（読む側は .READY を見て start できる）
    date +"%F %T %z" > "$workspace_dir/.READY"
    echo "  Marked ready: $workspace_dir/.READY"


    # 8) cd into workspace and run submit_all_jobs.sh
    echo "  Entering $workspace_dir and running submit_all_jobs.sh..."
    (
        cd "$workspace_dir" && ./submit_all_jobs_bandgap.sh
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
