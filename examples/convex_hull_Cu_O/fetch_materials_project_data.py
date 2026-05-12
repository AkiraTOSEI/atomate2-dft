#!/usr/bin/env python3
"""Generate the Cu-O convex-hull example data from Materials Project."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence

from mp_api.client import MPRester
from pymatgen.analysis.structure_matcher import StructureMatcher
from pymatgen.core import Structure


THERMO_TYPE = "GGA_GGA+U"
MAX_E_ABOVE_HULL = 0.1
CASE_NAME = "Cu_O"
PROPOSAL_ID = "proposal_Cu2O"
PROPOSAL_SOURCE_ID = "mp-361"


@dataclass(frozen=True)
class QuerySpec:
    chemsys: str
    output_csv: str
    material_summary_note: str


QUERY_SPECS = (
    QuerySpec(
        chemsys="Cu",
        output_csv="mp_cu_ehull_lt_0p1.csv",
        material_summary_note="MP unary endpoint reference; E_hull < 0.1 eV/atom",
    ),
    QuerySpec(
        chemsys="O",
        output_csv="mp_o_ehull_lt_0p1.csv",
        material_summary_note="MP unary endpoint reference; E_hull < 0.1 eV/atom",
    ),
    QuerySpec(
        chemsys="Cu-O",
        output_csv="mp_cu_o_ehull_lt_0p1.csv",
        material_summary_note="MP Cu-O reference; E_hull < 0.1 eV/atom",
    ),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch the Cu-O convex-hull example data from Materials Project."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory where generated CSV, JSON, and POSCAR files will be written.",
    )
    parser.add_argument(
        "--verify-against",
        type=Path,
        default=None,
        help="Optional existing example directory to compare against after generation.",
    )
    parser.add_argument(
        "--generated-on",
        default=None,
        help="Override metadata generated_on date, useful for reproducibility checks.",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="Materials Project API key. If omitted, mp-api uses its normal defaults.",
    )
    return parser.parse_args()


def ensure_clean_output_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def doc_sort_key(doc: Any) -> tuple[str, float, str]:
    return (
        str(doc.formula_pretty),
        float(doc.energy_above_hull),
        str(doc.material_id),
    )


def query_thermo_docs(mpr: MPRester, spec: QuerySpec) -> List[Any]:
    docs = mpr.materials.thermo.search(
        chemsys=spec.chemsys,
        energy_above_hull=(0, MAX_E_ABOVE_HULL),
        thermo_types=[THERMO_TYPE],
        fields=[
            "material_id",
            "formula_pretty",
            "energy_above_hull",
            "thermo_type",
            "entries",
        ],
    )
    docs = [doc for doc in docs if str(doc.thermo_type) == THERMO_TYPE]
    docs.sort(key=doc_sort_key)
    for doc in docs:
        if "GGA" not in doc.entries:
            raise RuntimeError(f"GGA entry not found for {doc.material_id}")
    return docs


def write_rows_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def thermo_csv_rows(chemsys: str, docs: Sequence[Any]) -> List[Dict[str, Any]]:
    return [
        {
            "material_id": str(doc.material_id),
            "formula_pretty": str(doc.formula_pretty),
            "energy_above_hull_eV_per_atom": float(doc.energy_above_hull),
            "thermo_type": str(doc.thermo_type),
        }
        for doc in docs
    ]


def unary_csv_rows(grouped_docs: Dict[str, Sequence[Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for chemsys in ("Cu", "O"):
        for doc in grouped_docs[chemsys]:
            rows.append(
                {
                    "chemsys": chemsys,
                    "material_id": str(doc.material_id),
                    "formula_pretty": str(doc.formula_pretty),
                    "energy_above_hull_eV_per_atom": float(doc.energy_above_hull),
                    "thermo_type": str(doc.thermo_type),
                }
            )
    return rows


def dft_record(doc: Any, query_chemsys: str) -> Dict[str, Any]:
    entry = doc.entries["GGA"]
    params = entry.parameters or {}
    hubbards = params.get("hubbards") or {}
    total_energy = float(entry.uncorrected_energy)
    num_sites = entry.structure.num_sites
    return {
        "formula": entry.structure.composition.reduced_formula,
        "hubbards": {str(k): float(v) for k, v in hubbards.items()},
        "is_hubbard": bool(params.get("is_hubbard", False)),
        "material_id": str(doc.material_id),
        "mp_energy_above_hull_eV_per_atom": float(doc.energy_above_hull),
        "mp_energy_per_atom_eV": total_energy / num_sites,
        "mp_entry_id": str(entry.entry_id),
        "mp_formula_pretty": str(doc.formula_pretty),
        "mp_query_chemsys": query_chemsys,
        "mp_thermo_type": str(doc.thermo_type),
        "run_type": str(params.get("run_type", "GGA")),
        "source": "Materials Project",
        "total_Energy": total_energy,
    }


def write_poscar(path: Path, structure: Structure) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    structure.to(fmt="poscar", filename=str(path))


def material_summary_rows(grouped_docs: Dict[str, Sequence[Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    idx = 1
    for spec in QUERY_SPECS:
        for doc in grouped_docs[spec.chemsys]:
            rows.append(
                {
                    "index": idx,
                    "label": str(doc.formula_pretty),
                    "mp_id": str(doc.material_id),
                    "source": "mp",
                    "chemsys": spec.chemsys,
                    "reduced_formula": str(doc.formula_pretty),
                    "mp_e_hull_eV_per_atom": float(doc.energy_above_hull),
                    "thermo_type": str(doc.thermo_type),
                    "note": spec.material_summary_note,
                }
            )
            idx += 1

    rows.append(
        {
            "index": idx,
            "label": "Cu2O proposal from mp-361 structure",
            "mp_id": PROPOSAL_ID,
            "source": "proposal",
            "chemsys": "Cu-O",
            "reduced_formula": "Cu2O",
            "mp_e_hull_eV_per_atom": "",
            "thermo_type": "",
            "note": "proposal structure copied from mp-361 Cu2O",
        }
    )
    return rows


def metadata(grouped_docs: Dict[str, Sequence[Any]], generated_on: str) -> Dict[str, Any]:
    cu_o_ids = [str(doc.material_id) for doc in grouped_docs["Cu-O"]]
    unary_ids = {
        "Cu": [str(doc.material_id) for doc in grouped_docs["Cu"]],
        "O": [str(doc.material_id) for doc in grouped_docs["O"]],
    }
    return {
        "all_reference_ids": [*unary_ids["Cu"], *unary_ids["O"], *cu_o_ids],
        "cu_o_reference_ids": cu_o_ids,
        "entry_selection": (
            "GGA entries from Materials Project materials.thermo.search(..., "
            "thermo_types=['GGA_GGA+U'])"
        ),
        "generated_on": generated_on,
        "materials_project_filters": {
            spec.chemsys: {
                "chemsys": spec.chemsys,
                "energy_above_hull_eV_per_atom": "0 <= E_hull < 0.1",
                "thermo_type": THERMO_TYPE,
            }
            for spec in QUERY_SPECS
        },
        "proposal_id": PROPOSAL_ID,
        "proposal_structure_source": PROPOSAL_SOURCE_ID,
        "unary_endpoint_reference_ids": unary_ids,
    }


def generate(output_dir: Path, api_key: str | None, generated_on: str) -> None:
    ensure_clean_output_dir(output_dir)
    with MPRester(api_key=api_key) as mpr:
        grouped_docs = {spec.chemsys: query_thermo_docs(mpr, spec) for spec in QUERY_SPECS}

    for spec in QUERY_SPECS:
        write_rows_csv(
            output_dir / spec.output_csv,
            ("material_id", "formula_pretty", "energy_above_hull_eV_per_atom", "thermo_type"),
            thermo_csv_rows(spec.chemsys, grouped_docs[spec.chemsys]),
        )

    write_rows_csv(
        output_dir / "mp_unary_endpoints_ehull_lt_0p1.csv",
        ("chemsys", "material_id", "formula_pretty", "energy_above_hull_eV_per_atom", "thermo_type"),
        unary_csv_rows(grouped_docs),
    )

    dft_db: Dict[str, Dict[str, Any]] = {}
    proposed_poscars = output_dir / "proposed_poscars" / CASE_NAME
    relaxed_dir = output_dir / "DFT_relaxed"
    proposal_structure: Structure | None = None

    for spec in QUERY_SPECS:
        for doc in grouped_docs[spec.chemsys]:
            material_id = str(doc.material_id)
            entry = doc.entries["GGA"]
            dft_db[material_id] = dft_record(doc, spec.chemsys)
            write_poscar(proposed_poscars / f"{material_id}.vasp", entry.structure)
            write_poscar(relaxed_dir / f"{material_id}_dft_relaxed.vasp", entry.structure)
            if material_id == PROPOSAL_SOURCE_ID:
                proposal_structure = entry.structure

    if proposal_structure is None:
        raise RuntimeError(f"Proposal source not found in query results: {PROPOSAL_SOURCE_ID}")
    write_poscar(proposed_poscars / f"{PROPOSAL_ID}.vasp", proposal_structure)

    write_rows_csv(
        proposed_poscars / "material_summary.csv",
        (
            "index",
            "label",
            "mp_id",
            "source",
            "chemsys",
            "reduced_formula",
            "mp_e_hull_eV_per_atom",
            "thermo_type",
            "note",
        ),
        material_summary_rows(grouped_docs),
    )

    with (output_dir / "DFT_result.json").open("w", encoding="utf-8") as fh:
        json.dump(dft_db, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
    with (output_dir / "metadata.json").open("w", encoding="utf-8") as fh:
        json.dump(metadata(grouped_docs, generated_on), fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def compare_csv(reference: Path, generated: Path) -> None:
    ref_rows = read_csv_rows(reference)
    gen_rows = read_csv_rows(generated)
    if ref_rows != gen_rows:
        raise AssertionError(f"CSV mismatch: {generated} != {reference}")


def compare_float(expected: float, actual: float, label: str, atol: float = 1e-10) -> None:
    if abs(float(expected) - float(actual)) > atol:
        raise AssertionError(f"Float mismatch for {label}: {actual!r} != {expected!r}")


def compare_dft_result(reference: Path, generated: Path) -> None:
    ref = json.loads(reference.read_text(encoding="utf-8"))
    gen = json.loads(generated.read_text(encoding="utf-8"))
    if set(ref) != set(gen):
        raise AssertionError("DFT_result material_id set mismatch")
    for material_id, ref_rec in ref.items():
        gen_rec = gen[material_id]
        if set(ref_rec) != set(gen_rec):
            raise AssertionError(f"DFT_result fields mismatch for {material_id}")
        for key, ref_val in ref_rec.items():
            gen_val = gen_rec[key]
            if isinstance(ref_val, float):
                compare_float(ref_val, gen_val, f"{material_id}.{key}")
            else:
                if gen_val != ref_val:
                    raise AssertionError(
                        f"DFT_result mismatch for {material_id}.{key}: {gen_val!r} != {ref_val!r}"
                    )


def compare_structures(reference_dir: Path, generated_dir: Path, pattern: str) -> None:
    matcher = StructureMatcher()
    ref_files = sorted(reference_dir.glob(pattern))
    gen_files = sorted(generated_dir.glob(pattern))
    if [p.name for p in ref_files] != [p.name for p in gen_files]:
        raise AssertionError(f"Structure file set mismatch for pattern {pattern}")
    for ref_path, gen_path in zip(ref_files, gen_files):
        ref_structure = Structure.from_file(str(ref_path))
        gen_structure = Structure.from_file(str(gen_path))
        if not matcher.fit(ref_structure, gen_structure):
            raise AssertionError(f"Structure mismatch: {gen_path} != {ref_path}")


def verify(reference_dir: Path, output_dir: Path) -> None:
    for name in (
        "mp_cu_ehull_lt_0p1.csv",
        "mp_o_ehull_lt_0p1.csv",
        "mp_cu_o_ehull_lt_0p1.csv",
        "mp_unary_endpoints_ehull_lt_0p1.csv",
        f"proposed_poscars/{CASE_NAME}/material_summary.csv",
    ):
        compare_csv(reference_dir / name, output_dir / name)
    compare_dft_result(reference_dir / "DFT_result.json", output_dir / "DFT_result.json")
    compare_structures(
        reference_dir / "DFT_relaxed",
        output_dir / "DFT_relaxed",
        "*_dft_relaxed.vasp",
    )
    compare_structures(
        reference_dir / "proposed_poscars" / CASE_NAME,
        output_dir / "proposed_poscars" / CASE_NAME,
        "*.vasp",
    )
    print(f"Verification passed against {reference_dir}")


def main() -> None:
    args = parse_args()
    generated_on = args.generated_on or date.today().isoformat()
    generate(args.output_dir, args.api_key, generated_on)
    if args.verify_against is not None:
        verify(args.verify_against, args.output_dir)


if __name__ == "__main__":
    main()
