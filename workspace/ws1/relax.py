# usage e.g.) python relax.py mp-13
import argparse
import os
from atomate2.vasp.jobs.core import RelaxMaker
from atomate2.vasp.flows.mp import MPGGADoubleRelaxStaticMaker
from jobflow import run_locally
from pymatgen.core import Structure
from jobflow import SETTINGS

#
from jobflow import SETTINGS
print("SETTINGS.JOB_STORE:",SETTINGS.JOB_STORE)

parser = argparse.ArgumentParser(description="Run VASP relaxation using POSCAR from mp-ID file.")
parser.add_argument("mp_id", type=str, help="Materials Project ID (e.g., mp-13)")
args = parser.parse_args()

# --- ファイル名を作成 ---
poscar_file = f"poscars/{args.mp_id}_POSCAR.vasp"

# --- 存在確認 ---
if not os.path.exists(poscar_file):
    raise FileNotFoundError(f"❌ POSCARファイルが見つかりません: {poscar_file}\n"
                            f"まず download_poscar.py を使って構造をダウンロードしてください。")

structure = Structure.from_file(poscar_file)

# 構造を表示（デバッグ用）
print("Structure from MP:", structure)
# make a relax job to optimise the structure

relax_job = MPGGADoubleRelaxStaticMaker().make(structure)


# run the job
run_locally(relax_job, create_folders=True, root_dir=f"{args.mp_id}_relaxation") # jobflow 0.2.0以降


