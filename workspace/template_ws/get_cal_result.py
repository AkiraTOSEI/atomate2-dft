
import os
import glob
import pandas as pd
import numpy as np
from pymatgen.io.vasp import Vasprun

workdir = './'

data_frame_dict_list = []
all_vasp_run_paths = glob.glob(os.path.join(workdir, '*/job_*/vasprun.xml.gz'))
for vrun_path in all_vasp_run_paths:
    poscar_path = os.path.join(os.path.dirname(vrun_path), 'POSCAR.gz')
    contcar_path = os.path.join(os.path.dirname(vrun_path), 'CONTCAR.gz')
    vrun = Vasprun(vrun_path)
    cal_info = os.path.dirname(os.path.dirname(vrun_path)).split("/")[-1]
    mp_id = cal_info.split("_")[0]
    calculation_setting = cal_info.split("_")[1]
    print(mp_id, vrun.final_energy, vrun.final_structure.num_sites, vrun.final_energy / vrun.final_structure.num_sites)
    data_frame_dict_list.append({
        "mp_id": mp_id,
        f"{calculation_setting}__energy_per_atom": vrun.final_energy / vrun.final_structure.num_sites,
        f"{calculation_setting}__volume": vrun.final_structure.volume,
        'num_sites': vrun.final_structure.num_sites,
    })

df = pd.DataFrame(data_frame_dict_list)
combined_df = df.groupby(['mp_id', 'num_sites'], as_index=False).agg(lambda x: x.dropna().iloc[0] if x.notna().any() else np.nan)
combined_df.to_csv(os.path.join(workdir, "vasp_run_summary.csv"), index=False)