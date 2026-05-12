#!/usr/bin/env python3

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import matplotlib.pyplot as plt
import pandas as pd
from pymatgen.analysis.phase_diagram import PDPlotter, PhaseDiagram
from pymatgen.core import Composition, Element, Structure
from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
from pymatgen.entries.computed_entries import ComputedStructureEntry
from pymatgen.io.vasp.outputs import Vasprun


def required_env_path(name: str) -> Path:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Configure it in config.sh.")
    return Path(value).expanduser()


DFT_DB_PATH = required_env_path("SMOACS_DFT_DB_PATH")
DFT_RELAXED_DIR = required_env_path("SMOACS_DFT_RELAXED_DIR")
MATERIAL_SUMMARY_CSV = Path("./poscars/material_summary.csv")
OUTPUT_ALL_CSV = Path("./e_above_hull_analysis.csv")
OUTPUT_PROPOSAL_CSV = Path("./poscars/e_above_hull_results.csv")
OUTPUT_PHASE_DIAGRAM = Path("./phase_diagram.png")


@dataclass
class MaterialSummaryRow:
    material_id: str
    source: str


@dataclass
class MaterialRecord:
    material_id: str
    source: str
    structure: Structure
    total_energy: float
    run_type: str
    is_hubbard: bool
    hubbards: Dict[str, float]


def chemsys_by_atomic_number(elements: Sequence[str]) -> str:
    uniq = sorted({str(e) for e in elements}, key=lambda e: Element(e).Z, reverse=True)
    return "-".join(uniq)


def reduced_formula(value: Composition | Structure | str) -> str:
    if isinstance(value, Structure):
        comp = value.composition
    elif isinstance(value, Composition):
        comp = value
    else:
        comp = Composition(value)
    return comp.reduced_formula


def normalize_chemsys(chemsys: str) -> str:
    elems = [e.strip() for e in chemsys.replace(",", "-").split("-") if e.strip()]
    if not elems:
        raise ValueError(f"Invalid chemsys: {chemsys!r}")
    return chemsys_by_atomic_number(elems)


def is_static_incar(incar: Dict[str, Any]) -> bool:
    ibrion = incar.get("IBRION")
    nsw = incar.get("NSW")
    return (ibrion == -1) or (nsw == 0)


def canonical_source(source_raw: str, material_id: str) -> str:
    source = str(source_raw).strip().lower()
    if source in {"proposal", "proposed", "target"}:
        return "proposal"
    if source in {"mp", "materials_project", "materialsproject"}:
        return "mp"
    if source in {"alex", "agm", "alexandria"}:
        return "alex"
    if material_id.startswith("mp-"):
        return "mp"
    if material_id.startswith("agm"):
        return "alex"
    return "proposal"


def load_material_summary(csv_path: Path) -> List[MaterialSummaryRow]:
    if not csv_path.exists():
        raise FileNotFoundError(f"material_summary.csv not found: {csv_path}")
    df = pd.read_csv(csv_path)
    if "mp_id" not in df.columns:
        raise ValueError(f"'mp_id' column is required in {csv_path}")

    source_col = "source" if "source" in df.columns else ("source_type" if "source_type" in df.columns else None)
    if source_col is None:
        raise ValueError(f"'source' (or 'source_type') column is required in {csv_path}")

    rows: List[MaterialSummaryRow] = []
    seen_ids = set()
    for _, rec in df.iterrows():
        material_id = str(rec["mp_id"]).strip()
        if not material_id or material_id.lower() == "nan" or material_id in seen_ids:
            continue
        source = canonical_source(str(rec[source_col]), material_id)
        rows.append(MaterialSummaryRow(material_id=material_id, source=source))
        seen_ids.add(material_id)
    return rows


def load_dft_database(db_path: Path) -> Dict[str, Dict[str, Any]]:
    if not db_path.exists():
        raise FileNotFoundError(f"DFT database not found: {db_path}")
    with db_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"DFT database must be dict format: {db_path}")
    return data


def _find_global_structure_path(material_id: str, structure_dir: Path) -> Path | None:
    candidates = [
        structure_dir / f"{material_id}_dft_relaxed.vasp",
        structure_dir / f"{material_id}.vasp",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def _parse_hubbards_from_potcar_symbols(potcar_symbols: Sequence[str], ldauu: Sequence[float]) -> Dict[str, float]:
    symbols: List[str] = []
    for raw in potcar_symbols:
        parts = str(raw).split()
        if len(parts) < 2:
            raise ValueError(f"Cannot parse POTCAR symbol: {raw!r}")
        symbols.append(parts[1].split("_", 1)[0])
    if len(symbols) != len(ldauu):
        raise ValueError(
            f"POTCAR symbols and LDAUU length mismatch: symbols={symbols}, LDAUU={ldauu}"
        )
    hubbards: Dict[str, float] = {}
    for sym, uval in zip(symbols, ldauu):
        if float(uval) > 0.0:
            hubbards[sym] = float(uval)
    return hubbards


def _run_params_from_db_record(record: Dict[str, Any]) -> Tuple[str, bool, Dict[str, float]]:
    run_type = str(record.get("run_type", "GGA"))
    is_hubbard = bool(record.get("is_hubbard", False))
    hub_raw = record.get("hubbards", {})
    hubbards: Dict[str, float] = {}
    if isinstance(hub_raw, dict):
        for key, val in hub_raw.items():
            try:
                hubbards[str(key)] = float(val)
            except (TypeError, ValueError):
                continue
    return run_type, is_hubbard, hubbards


def _run_params_from_vasprun(vrun: Vasprun) -> Tuple[str, bool, Dict[str, float]]:
    ldau = bool(vrun.incar.get("LDAU", False))
    ldauu_raw = vrun.incar.get("LDAUU", [])
    if isinstance(ldauu_raw, str):
        ldauu = [float(x) for x in ldauu_raw.split()]
    else:
        ldauu = [float(x) for x in ldauu_raw] if isinstance(ldauu_raw, (list, tuple)) else []
    has_u = ldau and any(u > 0.0 for u in ldauu)
    run_type = "GGA+U" if has_u else "GGA"
    hubbards = _parse_hubbards_from_potcar_symbols(getattr(vrun, "potcar_symbols", []), ldauu) if has_u else {}
    return run_type, has_u, hubbards


def load_reference_records(
    summary_rows: Sequence[MaterialSummaryRow],
    dft_db: Dict[str, Dict[str, Any]],
    structure_dir: Path,
) -> Tuple[Dict[str, MaterialRecord], Dict[str, List[str]]]:
    records: Dict[str, MaterialRecord] = {}
    missing_energy: List[str] = []
    missing_structure: List[str] = []

    for row in summary_rows:
        if row.source == "proposal":
            continue
        material_id = row.material_id
        if material_id in records:
            continue

        db_rec = dft_db.get(material_id)
        if not db_rec or "total_Energy" not in db_rec:
            missing_energy.append(material_id)
            continue

        struct_path = _find_global_structure_path(material_id, structure_dir)
        if struct_path is None:
            missing_structure.append(material_id)
            continue

        structure = Structure.from_file(str(struct_path))
        total_energy = float(db_rec["total_Energy"])
        run_type, is_hubbard, hubbards = _run_params_from_db_record(db_rec)

        records[material_id] = MaterialRecord(
            material_id=material_id,
            source=row.source,
            structure=structure,
            total_energy=total_energy,
            run_type=run_type,
            is_hubbard=is_hubbard,
            hubbards=hubbards,
        )

    return records, {"missing_energy": missing_energy, "missing_structure": missing_structure}


def _find_latest_static_vasprun(material_id: str, workspace_dir: Path) -> Tuple[Path, Vasprun]:
    base_dirs = [
        workspace_dir / f"{material_id}_relaxation",
        workspace_dir / f"{material_id}_relax_bs",
    ]
    static_candidates: List[Tuple[float, Path, Vasprun]] = []
    for base in base_dirs:
        if not base.exists():
            continue
        for path in base.glob("*/vasprun.xml.gz"):
            try:
                vrun = Vasprun(
                    str(path),
                    parse_dos=False,
                    parse_projected_eigen=False,
                    parse_potcar_file=False,
                )
            except Exception:
                continue
            if is_static_incar(vrun.incar):
                static_candidates.append((path.stat().st_mtime, path, vrun))

    if not static_candidates:
        raise FileNotFoundError(
            f"Static vasprun.xml.gz not found for proposal {material_id} "
            f"under {workspace_dir}/{material_id}_relaxation or {workspace_dir}/{material_id}_relax_bs"
        )

    static_candidates.sort(key=lambda item: item[0], reverse=True)
    _, picked_path, picked_vrun = static_candidates[0]
    return picked_path, picked_vrun


def load_proposal_records(
    summary_rows: Sequence[MaterialSummaryRow],
    workspace_dir: Path,
) -> Dict[str, MaterialRecord]:
    records: Dict[str, MaterialRecord] = {}
    for row in summary_rows:
        if row.source != "proposal":
            continue
        material_id = row.material_id
        if material_id in records:
            continue
        vasprun_path, vrun = _find_latest_static_vasprun(material_id, workspace_dir)
        run_type, is_hubbard, hubbards = _run_params_from_vasprun(vrun)
        print(
            f"[proposal] {material_id}: picked static {vasprun_path} "
            f"(IBRION={vrun.incar.get('IBRION')}, NSW={vrun.incar.get('NSW')})"
        )
        records[material_id] = MaterialRecord(
            material_id=material_id,
            source="proposal",
            structure=vrun.final_structure,
            total_energy=float(vrun.final_energy),
            run_type=run_type,
            is_hubbard=is_hubbard,
            hubbards=hubbards,
        )
    return records


def select_reference_records_for_proposal(
    proposal_record: MaterialRecord,
    reference_records: Sequence[MaterialRecord],
) -> List[MaterialRecord]:
    proposal_elems = {el.symbol for el in proposal_record.structure.composition.elements}
    selected = []
    for rec in reference_records:
        elems = {el.symbol for el in rec.structure.composition.elements}
        if elems.issubset(proposal_elems):
            selected.append(rec)
    return selected


def _to_computed_entry(record: MaterialRecord) -> ComputedStructureEntry:
    return ComputedStructureEntry(
        structure=record.structure,
        energy=record.total_energy,
        parameters={
            "run_type": record.run_type,
            "is_hubbard": record.is_hubbard,
            "hubbards": record.hubbards,
        },
        entry_id=f"{record.material_id}__{record.source}",
    )


def compute_rows_for_proposal(
    proposal_record: MaterialRecord,
    reference_records: Sequence[MaterialRecord],
) -> Tuple[List[Dict[str, Any]], PhaseDiagram]:
    scoped_refs = select_reference_records_for_proposal(proposal_record, reference_records)
    if not scoped_refs:
        raise RuntimeError(f"No reference records selected for proposal {proposal_record.material_id}")

    all_records = [*scoped_refs, proposal_record]
    all_entries = [_to_computed_entry(rec) for rec in all_records]
    record_by_entry_id = {entry.entry_id: rec for entry, rec in zip(all_entries, all_records)}

    compat = MaterialsProject2020Compatibility(check_potcar_hash=False, check_potcar=False)
    processed_entries = compat.process_entries(all_entries, clean=True)

    expected_reference_entry_ids = {f"{rec.material_id}__{rec.source}" for rec in scoped_refs}
    processed_entry_ids = {str(entry.entry_id) for entry in processed_entries}
    dropped_reference_ids = sorted(expected_reference_entry_ids - processed_entry_ids)
    if dropped_reference_ids:
        dropped_sample = ", ".join(dropped_reference_ids[:10])
        raise RuntimeError(
            "Reference entries were filtered by MaterialsProject2020Compatibility. "
            f"dropped={len(dropped_reference_ids)} sample=[{dropped_sample}]"
        )

    target_entry_id = f"{proposal_record.material_id}__proposal"
    target_entry = next((entry for entry in processed_entries if entry.entry_id == target_entry_id), None)
    if target_entry is None:
        raise RuntimeError(
            f"Proposal entry was filtered by MaterialsProject2020Compatibility: {proposal_record.material_id}"
        )

    phase_diagram = PhaseDiagram(processed_entries)
    rows: List[Dict[str, Any]] = []
    for entry in processed_entries:
        rec = record_by_entry_id.get(entry.entry_id)
        if rec is None:
            continue
        chem_sys = chemsys_by_atomic_number([el.symbol for el in entry.composition.elements])
        rows.append(
            {
                "target_material_id": proposal_record.material_id,
                "mp_id": rec.material_id,
                "source": rec.source,
                "chemsys": chem_sys,
                "reduced_formula": reduced_formula(entry.composition),
                "e_hull_eV_per_atom": float(phase_diagram.get_e_above_hull(entry)),
                "total_energy_eV": float(entry.energy),
                "is_proposal": rec.source == "proposal",
            }
        )
    return rows, phase_diagram


def sort_output_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        rows,
        key=lambda row: (
            0 if bool(row.get("is_proposal")) else 1,
            str(row.get("chemsys", "")),
            str(row.get("reduced_formula", "")),
            str(row.get("mp_id", "")),
            str(row.get("target_material_id", "")),
        ),
    )


def save_phase_diagram(phase_diagram: PhaseDiagram, chem_sys: str, output_png: Path) -> None:
    if len(chem_sys.split("-")) >= 4:
        print(f"Skip phase diagram plot for {chem_sys} (>=4 elements)")
        return
    plotter = PDPlotter(phase_diagram, show_unstable=0.1, backend="matplotlib")
    _ = plotter.get_plot()
    plt.title(f"Convex Hull - {chem_sys}")
    plt.tight_layout()
    plt.savefig(output_png, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"Saved convex hull diagram: {output_png}")


def main() -> None:
    print("=== Convex Hull Analysis (DFT refs + static proposal) ===")

    summary_rows = load_material_summary(MATERIAL_SUMMARY_CSV)
    if not summary_rows:
        raise RuntimeError(f"No rows found in {MATERIAL_SUMMARY_CSV}")
    proposal_ids = [row.material_id for row in summary_rows if row.source == "proposal"]
    if not proposal_ids:
        raise RuntimeError("No proposal rows found in material_summary.csv")
    print(f"Loaded material_summary rows: {len(summary_rows)} (proposals={len(proposal_ids)})")

    dft_db = load_dft_database(DFT_DB_PATH)
    reference_map, missing = load_reference_records(summary_rows, dft_db, DFT_RELAXED_DIR)
    reference_records = list(reference_map.values())
    print(f"Loaded reference records: {len(reference_records)}")
    print(
        f"Skipped references: missing_energy={len(missing['missing_energy'])}, "
        f"missing_structure={len(missing['missing_structure'])}"
    )
    if missing["missing_energy"]:
        print("  missing_energy sample:", ", ".join(missing["missing_energy"][:5]))
    if missing["missing_structure"]:
        print("  missing_structure sample:", ", ".join(missing["missing_structure"][:5]))
    if not reference_records:
        raise RuntimeError("No reference records available for convex hull calculation")

    proposal_map = load_proposal_records(summary_rows, Path.cwd())
    if not proposal_map:
        raise RuntimeError("No proposal static vasprun could be loaded")

    all_rows: List[Dict[str, Any]] = []
    proposal_only_rows: List[Dict[str, Any]] = []
    first_phase_diagram: PhaseDiagram | None = None
    first_chem_sys: str | None = None

    for proposal_id in proposal_ids:
        proposal_record = proposal_map.get(proposal_id)
        if proposal_record is None:
            raise RuntimeError(f"Proposal record missing after load: {proposal_id}")
        rows, phase_diagram = compute_rows_for_proposal(proposal_record, reference_records)
        all_rows.extend(rows)
        only_target = [row for row in rows if row["source"] == "proposal" and row["mp_id"] == proposal_id]
        if not only_target:
            raise RuntimeError(f"E_hull not computed for proposal: {proposal_id}")
        proposal_only_rows.extend(only_target)
        if first_phase_diagram is None:
            first_phase_diagram = phase_diagram
            first_chem_sys = only_target[0]["chemsys"]
        print(
            f"[result] {proposal_id}: e_hull={only_target[0]['e_hull_eV_per_atom']:.6f} eV/atom, "
            f"refs_used={len(rows)-1}"
        )

    sorted_rows = sort_output_rows(all_rows)
    df_all = pd.DataFrame(sorted_rows)
    if df_all.empty:
        raise RuntimeError("No convex hull rows generated")
    df_all = df_all[
        [
            "target_material_id",
            "mp_id",
            "source",
            "chemsys",
            "reduced_formula",
            "e_hull_eV_per_atom",
            "total_energy_eV",
        ]
    ]
    df_all.to_csv(OUTPUT_ALL_CSV, index=False)
    print(f"Saved all convex hull rows: {OUTPUT_ALL_CSV} ({len(df_all)} rows)")

    df_prop = pd.DataFrame(sort_output_rows(proposal_only_rows))
    df_prop = df_prop[
        [
            "target_material_id",
            "mp_id",
            "chemsys",
            "reduced_formula",
            "e_hull_eV_per_atom",
            "total_energy_eV",
        ]
    ]
    OUTPUT_PROPOSAL_CSV.parent.mkdir(parents=True, exist_ok=True)
    df_prop.to_csv(OUTPUT_PROPOSAL_CSV, index=False)
    print(f"Saved proposal-only convex hull rows: {OUTPUT_PROPOSAL_CSV} ({len(df_prop)} rows)")

    if first_phase_diagram is not None and first_chem_sys is not None:
        save_phase_diagram(first_phase_diagram, first_chem_sys, OUTPUT_PHASE_DIAGRAM)

    print("=== Analysis Complete ===")


if __name__ == "__main__":
    main()
