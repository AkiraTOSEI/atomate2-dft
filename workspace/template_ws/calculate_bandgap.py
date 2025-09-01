import pandas as pd
from dft_db import _latest_vasprun_in_relax
from pymatgen.io.vasp.outputs import Vasprun
from pymatgen.io.vasp.inputs import Incar
import gzip
from pathlib import Path

bg_data_list = []
for mp_id in pd.read_csv('./poscars/material_summary.csv')['mp_id'].values:

    try:
        vrun_path = _latest_vasprun_in_relax(mp_id,Path('./'))
    except FileNotFoundError:
        print(f"vasprun not found for {mp_id}")
        bg_data_list.append({
            'mp_id': mp_id,
            'bg': None,
            'cbm': None,
            'vbm': None,
            'is_direct': None,
        })
        continue

    with gzip.open(str(vrun_path.parent/'INCAR.gz'), "rt") as f:
        incar = Incar.from_str(f.read())

    if not incar.get("NSW") == 0:
        bg_data_list.append({
            'mp_id': mp_id,
            'bg': None,
            'cbm': None,
            'vbm': None,
            'is_direct': None,
        })
        continue

    vr = Vasprun(str(vrun_path))
    gap, cbm, vbm, is_direct = vr.eigenvalue_band_properties
    bg_data_list.append({
        'mp_id': mp_id,
        'bg': gap,
        'cbm': cbm,
        'vbm': vbm,
        'is_direct': is_direct
    })

pd.DataFrame(bg_data_list).to_csv('band_gaps.csv', index=False)
