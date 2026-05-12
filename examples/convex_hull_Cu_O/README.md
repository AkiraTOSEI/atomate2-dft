# Cu-O Convex Hull Example

This example provides a script to generate Materials Project reference data for
a Cu-O convex hull sample. Generated Materials Project data are not committed.

Query:

- Query: `thermo_type=GGA_GGA+U`, `0 <= energy_above_hull < 0.1 eV/atom`
- Cu-O reference entries: 13
- Cu endpoint reference entries: 5
- O endpoint reference entries: 7
- Proposal sample: `proposal_Cu2O`, copied from the `mp-361` Cu2O structure

Script:

- `fetch_materials_project_data.py`: fetches the Materials Project data and
  writes generated CSV, JSON, and POSCAR files.

Generated files:

- `mp_cu_ehull_lt_0p1.csv`: Materials Project Cu endpoint query result table.
- `mp_o_ehull_lt_0p1.csv`: Materials Project O endpoint query result table.
- `mp_cu_o_ehull_lt_0p1.csv`: Materials Project Cu-O query result table.
- `mp_unary_endpoints_ehull_lt_0p1.csv`: combined Cu and O endpoint table.
- `DFT_result.json`: reference energies in the format consumed by
  `workspace/template_ws/compute_convex_hull.py`.
- `DFT_relaxed/`: reference structures used with `DFT_result.json`.
- `proposed_poscars/Cu_O/`: POSCAR files and `material_summary.csv` for the
  workspace setup script.

To run this sample, create a working directory, generate the Materials
Project-derived data, and point `config.sh` at the generated reference data:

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

Edit `$work_dir/config.sh` and set at least:

```bash
export ATOMATE2_PYTHON="/path/to/conda/env/bin/python"
export ATOMATE2_CONFIG_FILE="/path/to/atomate2.yaml"
export PMG_VASP_PSP_DIR="/path/to/potcar/root"
export PMG_DEFAULT_FUNCTIONAL="PBE_54"
export SMOACS_DFT_DB_PATH="/path/to/work/Cu_O_convex_hull/mp_reference/DFT_result.json"
export SMOACS_DFT_RELAXED_DIR="/path/to/work/Cu_O_convex_hull/mp_reference/DFT_relaxed"
```

Then submit PBS jobs:

```bash
cd "$work_dir"
bash "$repo_root/workspace/setup_workspaces_and_submit_jobs.sh"
```

With the generated `DFT_result.json`, the MP reference rows are skipped by
`should_skip.py`; only `proposal_Cu2O` is submitted.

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

The convex-hull script writes:

- `ws__Cu_O/e_above_hull_analysis.csv`
- `ws__Cu_O/poscars/e_above_hull_results.csv`
- `ws__Cu_O/phase_diagram.png`

This directory contains Materials Project-derived data. Check Materials Project
terms before redistribution.
