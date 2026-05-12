# smoacs-atomate2-dft

This repository provides PBS/qsub workflows for evaluating SMOACS-proposed crystal structures with atomate2/VASP. It runs DFT relax/static calculations and supports post-processing for total energies, band gaps, and convex-hull stability. The workflows are intended for third-party researchers who want to reproduce or inspect the calculations in a compatible PBS/qsub environment.

## Tested environments

Paper/reproduction environment:
- Python 3.9
- atomate2 == 0.0.12
- pymatgen == 2024.8.9
- Conda environment file: `environment.yml`

Latest validation environment:
- Python 3.13
- atomate2 == 0.1.3
- pymatgen == 2026.5.4
- Conda environment file: `environment-latest.yml`

Shared runtime requirements:
- PBS/qsub
- VASP

VASP and POTCAR files are not included. Users must provide their own licensed VASP executable and POTCAR files.

## Conda environments

Use the paper/reproduction environment to reproduce the Python stack used for
the original calculations.

```bash
conda env create -f /path/to/smoacs-atomate2-dft/environment.yml
conda activate atomate2
python -c "import sys, atomate2; from importlib.metadata import version; print(sys.executable); print(atomate2.__version__); print(version('pymatgen'))"
```

Use the latest validation environment to test the current Python 3.13 stack.

```bash
conda env create -f /path/to/smoacs-atomate2-dft/environment-latest.yml
conda activate atomate2-latest
python -c "import sys, atomate2; from importlib.metadata import version; print(sys.executable); print(atomate2.__version__); print(version('pymatgen'))"
```

Use the printed Python executable path as `ATOMATE2_PYTHON` in `config.sh`.
For example:

```bash
export ATOMATE2_PYTHON="$HOME/anaconda3/envs/atomate2/bin/python"
```

The environment files use only Conda packages from `conda-forge`. VASP itself
and POTCAR files are not installed by these files.

## Configuration

These workflows assume that VASP, atomate2, and pymatgen are already configured
for your local environment. VASP must be installed separately with a valid
license, atomate2 must know how to launch the VASP executable, and pymatgen must
be able to find the licensed POTCAR files. This README documents only the
repository-specific wrapper scripts and `config.sh` variables; refer to the
VASP, atomate2, and pymatgen documentation for full installation and
configuration instructions.

Copy `config.example.sh` to `config.sh` in each working directory and edit the paths.

```bash
cp /path/to/smoacs-atomate2-dft/config.example.sh config.sh
vi config.sh
```

The setup scripts copy `config.sh` into each generated workspace. PBS jobs read it
at runtime, so users do not need to export these variables manually for every
login session.

`config.sh` is a shell script. Use absolute paths so the copied file behaves
the same way inside generated workspaces.

Example:

```bash
# Python executable in the atomate2 Conda environment.
export ATOMATE2_PYTHON="$HOME/anaconda3/envs/atomate2/bin/python"

# atomate2 settings. This is where VASP_CMD is usually configured.
export ATOMATE2_CONFIG_FILE="$HOME/atomate2/config/atomate2.yaml"

# Optional jobflow settings. The current relax workflow uses a local MemoryStore,
# but this can still be useful for other atomate2/jobflow scripts.
# export JOBFLOW_CONFIG_FILE="$HOME/atomate2/config/jobflow.yaml"

# POTCAR root for pymatgen. Do not place POTCAR files in this repository.
export PMG_VASP_PSP_DIR="/path/to/potcar/root"
export PMG_DEFAULT_FUNCTIONAL="PBE_54"

# Required only when using DFT result recording or convex-hull post-processing.
export SMOACS_DFT_DB_PATH="/path/to/work/DFT_result.json"
export SMOACS_DFT_RELAXED_DIR="/path/to/work/DFT_relaxed"
```

Minimal `atomate2.yaml` example:

```yaml
VASP_CMD: "mpirun -np 16 /path/to/vasp_std"
```

Minimal local `jobflow.yaml` example:

```yaml
JOB_STORE:
  docs_store:
    type: MemoryStore
  additional_stores:
    data:
      type: MemoryStore
```

For production use with MongoDB, write `jobflow.yaml` according to the official
atomate2/jobflow documentation and keep credentials outside this repository.

## Usage
Both public setup scripts expect a working directory containing:

- `template_ws/`: copied from `workspace/template_ws/`
- `config.sh`: copied from `config.example.sh` and edited for your environment
- one input directory whose name depends on the workflow

The setup scripts create one generated workspace per case directory and submit
PBS jobs with `qsub`.

### Convex Hull / Formation-Energy Workflow

Use this workflow for relax/static calculations and convex-hull post-processing.
Inputs must be placed under `proposed_poscars/`.

Required input layout:

- `proposed_poscars/<case>/material_summary.csv`
- `proposed_poscars/<case>/<mp_id>.vasp`

`<case>` is an arbitrary case name. It becomes the generated workspace name
`ws__<case>`. `material_summary.csv` must contain an `mp_id` column; the current
shell driver reads the third CSV column as the material ID. Each non-empty
`mp_id` must have a matching POSCAR file named `<mp_id>.vasp` in the same case
directory.

If the input `material_summary.csv` was generated by
`calculate_mattersim_convex_hull_energy.py` in the SMOACS repository, normalize
it for this atomate2 workflow before submitting jobs:

```bash
cd "$work_dir"
python "$repo_root/convert_mattersim_material_summary_for_atomate2.py" --root "$work_dir" --dry-run
python "$repo_root/convert_mattersim_material_summary_for_atomate2.py" --root "$work_dir"
```

The converter scans `<root>/*/*/material_summary.csv`, so run it with `--root`
set to the parent directory that contains `proposed_poscars/`. It edits each CSV
in place after creating a `.bak` backup, inserts a leftmost `dummy` column,
clears the existing `path` column, and appends `_relaxed` to non-empty `mp_id`
values that do not already have it. It does not rename POSCAR files; make sure
the final `mp_id` values still match files named `<mp_id>.vasp`.

For convex-hull post-processing, `material_summary.csv` must also identify each
row's source with a `source` or `source_type` column. Rows with `source=proposal`
are treated as target structures; rows with `source=mp` are treated as reference
structures. `SMOACS_DFT_DB_PATH` and `SMOACS_DFT_RELAXED_DIR` must point to the
reference energies and relaxed structures used by `compute_convex_hull.py`.

Cu-O convex-hull sample:

First generate the Materials Project-derived reference data and POSCAR inputs:

```bash
repo_root=/path/to/smoacs-atomate2-dft
work_dir=$PWD/work/Cu_O_convex_hull
mp_data_dir="$work_dir/mp_reference"
atomate2_python=/path/to/conda/env/bin/python

mkdir -p "$work_dir"

# Set MP_API_KEY first if required by your Materials Project account setup.
"$atomate2_python" "$repo_root/examples/convex_hull_Cu_O/fetch_materials_project_data.py" \
  --output-dir "$mp_data_dir"
```

Then prepare the working directory:

```bash
rsync -a "$repo_root/workspace/template_ws/" "$work_dir/template_ws/"
cp "$repo_root/config.example.sh" "$work_dir/config.sh"
rsync -a "$mp_data_dir/proposed_poscars/" "$work_dir/proposed_poscars/"
```

This copies the Cu-O convex-hull material list to
`$work_dir/proposed_poscars/Cu_O/material_summary.csv`. The list contains the
Materials Project reference rows and the `proposal_Cu2O` target row needed by
the convex-hull calculation. It also copies the matching POSCAR files to
`$work_dir/proposed_poscars/Cu_O/<mp_id>.vasp`.

Edit `config.sh` and point the reference database paths to:

```bash
export ATOMATE2_PYTHON="/path/to/conda/env/bin/python"
export SMOACS_DFT_DB_PATH="/path/to/work/Cu_O_convex_hull/mp_reference/DFT_result.json"
export SMOACS_DFT_RELAXED_DIR="/path/to/work/Cu_O_convex_hull/mp_reference/DFT_relaxed"
```

Then submit PBS jobs:

```bash
cd "$work_dir"
bash "$repo_root/workspace/setup_workspaces_and_submit_jobs.sh"
```

The Materials Project reference rows are skipped when `SMOACS_DFT_DB_PATH`
points to the generated `DFT_result.json`; only `proposal_Cu2O` is submitted.

The setup script starts a background `nohup` monitor in the generated workspace.
The monitor waits for the submitted PBS jobs to finish, then runs
`compute_convex_hull.py` and `copy_vasp_results.sh`.

If the monitor fails or the expected CSV files are not created, rerun the
convex-hull post-processing manually after all submitted PBS jobs have finished:

```bash
cd "$work_dir/ws__Cu_O"

# Check the submitted job IDs and wait until they disappear from qstat.
cat new_jobs.txt
qstat -u "$USER"

# Run after the jobs have finished.
. ./config.sh
"$ATOMATE2_PYTHON" compute_convex_hull.py

# Optional: collect the newest VASP output files under ../DFT_relaxed_results/.
./copy_vasp_results.sh
```

Expected convex-hull outputs:

- `ws__Cu_O/e_above_hull_analysis.csv`
- `ws__Cu_O/poscars/e_above_hull_results.csv`
- `ws__Cu_O/phase_diagram.png`

See `examples/convex_hull_Cu_O/README.md` for details.

### Band-Gap Workflow

Use this workflow for relax/static calculations followed by band-gap extraction.
Inputs must be placed under `proposed_poscars_bandgap/`.

Required input layout:

- `proposed_poscars_bandgap/<case>/material_summary.csv`
- `proposed_poscars_bandgap/<case>/<mp_id>.vasp`

`<case>` is an arbitrary case name. It becomes the generated workspace name
`ws__<case>`. `material_summary.csv` must contain an `mp_id` column; the current
shell driver reads the third CSV column as the material ID. Each non-empty
`mp_id` must have a matching POSCAR file named `<mp_id>.vasp` in the same case
directory.

Si band-gap sample:

```bash
repo_root=/path/to/smoacs-atomate2-dft
work_dir=$PWD/work/Si_bandgap

mkdir -p "$work_dir/proposed_poscars_bandgap/sample_Si"
rsync -a "$repo_root/workspace/template_ws/" "$work_dir/template_ws/"
cp "$repo_root/config.example.sh" "$work_dir/config.sh"
cp "$repo_root/examples/POSCAR_Si" "$work_dir/proposed_poscars_bandgap/sample_Si/sample_Si.vasp"
cp "$repo_root/examples/material_summary.csv" "$work_dir/proposed_poscars_bandgap/sample_Si/material_summary.csv"

# Edit config.sh before submitting jobs.

cd "$work_dir"
bash "$repo_root/workspace/setup_bandgap_workspaces_and_submit_jobs.sh"
```

Expected band-gap output:

- `ws__sample_Si/band_gaps.csv`
