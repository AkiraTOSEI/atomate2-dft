import warnings
import argparse
import os
import sys
from jobflow import JobStore, run_locally
from maggma.stores import MemoryStore
from pymatgen.core import Structure

from atomate2.vasp.flows.phonons import PhononMaker
from atomate2.vasp.jobs.core import DielectricMaker

warnings.filterwarnings("ignore")

def main():
    parser = argparse.ArgumentParser(description="Run phonon workflow for a given .vasp file")
    parser.add_argument("-f", "--file", dest="vasp_path", required=True,
                        help="Path to the input structure file (.vasp)")
    args = parser.parse_args()

    vasp_path = args.vasp_path
    if not os.path.isfile(vasp_path):
        print(f"[phonon_wf.py] ERROR: file not found: {vasp_path}", file=sys.stderr)
        sys.exit(2)

    job_store = JobStore(MemoryStore(), additional_stores={"data": MemoryStore()})
    structure = Structure.from_file(vasp_path)

    flow = PhononMaker(
        use_symmetrized_structure="primitive",
        create_thermal_displacements=False,
        store_force_constants=True,
        born_maker=DielectricMaker(),
    ).make(structure, supercell_matrix=[[4, 0, 0], [0, 4, 0], [0, 0, 4]])

    print("check1")

    run_locally(
        flow,
        create_folders=True,
        ensure_success=True,
        raise_immediately=True,
        store=job_store,
    )

    print("check2")

    from pymatgen.phonon.bandstructure import PhononBandStructureSymmLine
    from pymatgen.phonon.dos import PhononDos
    from pymatgen.phonon.plotter import PhononBSPlotter, PhononDosPlotter

    job_store.connect()

    result = job_store.query_one(
        {"name": "generate_frequencies_eigenvectors"},
        properties=[
            "output.phonon_dos",
            "output.phonon_bandstructure",
        ],
        load=True,
        sort={"completed_at": -1},
    )

    print("check3")

    ph_bs = PhononBandStructureSymmLine.from_dict(result["output"]["phonon_bandstructure"])
    ph_dos = PhononDos.from_dict(result["output"]["phonon_dos"])

    dos_plot = PhononDosPlotter()
    dos_plot.add_dos(label="a", dos=ph_dos)
    dos_plot.get_plot()  

    bs_plot = PhononBSPlotter(bs=ph_bs)
    bs_plot.get_plot()   

if __name__ == "__main__":
    main()
