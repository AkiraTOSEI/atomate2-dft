import argparse
from pymatgen.ext.matproj import MPRester
import os

# --- 引数のパース ---
parser = argparse.ArgumentParser(description="Download structure from Materials Project and save as POSCAR.")
parser.add_argument("mp_id", type=str, help="Materials Project ID (e.g., mp-13)")
parser.add_argument("--api_key", type=str, default=None, help="Materials Project API key (optional)")
args = parser.parse_args()

mp_id = args.mp_id
os.makedirs('poscars', exist_ok=True)  # ディレクトリを作成
filename = f"poscars/{mp_id}_POSCAR.vasp"

if os.path.exists(filename):
    print(f"File {filename} already exists. Skipping download.")
    exit(0) # ファイルが存在する場合は正常終了
    
# --- Materials Projectから構造を取得 ---
with MPRester() as mpr:
    print(f"Fetching structure for {mp_id} ...")
    structure = mpr.get_structure_by_material_id(mp_id)

# --- POSCARファイルとして保存 ---
structure.to(fmt="poscar", filename=filename)
print(f"Structure saved to {filename}")
