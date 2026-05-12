# Copy this file to config.sh in your working directory and edit the paths.
# Do not commit config.sh.

# Optional atomate2 config. Use this to set VASP_CMD for atomate2.
# export ATOMATE2_CONFIG_FILE="/path/to/atomate2.yaml"

# Optional jobflow config. Uncomment if you use a jobflow YAML file.
# export JOBFLOW_CONFIG_FILE="/path/to/jobflow.yaml"

# Python executable with atomate2, pymatgen, jobflow, and dependencies installed.
# This may point to an Anaconda/Miniconda environment.
export ATOMATE2_PYTHON="python"

# Optional pymatgen POTCAR directory. Keep POTCAR files outside this repository.
# export PMG_VASP_PSP_DIR="/path/to/potcar/root"
# export PMG_DEFAULT_FUNCTIONAL="PBE_54"

# Required for convex-hull workflows and DFT result recording.
# export SMOACS_DFT_DB_PATH="/path/to/DFT_result.json"
# export SMOACS_DFT_RELAXED_DIR="/path/to/DFT_relaxed"
