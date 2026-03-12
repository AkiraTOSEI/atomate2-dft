from __future__ import annotations

import argparse
from datetime import datetime
import gzip
import math
from pathlib import Path
import re
import shutil
from typing import Any

import numpy as np
import pandas as pd


JOB_DIR_TIMESTAMP_RE = re.compile(
    r"^job_(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d+)-(\d+)$"
)

OUTPUT_COLUMNS = [
    "sample_dir",
    "static_job_dir",
    "bandgap_up_eV",
    "bandgap_down_eV",
    "is_half_metal",
    "magmom_total_uB",
    "magmom_uB_per_atom",
    "magmom_abs_sum_uB",
    "magmom_abs_uB_per_atom",
    "efermi_eV",
    "n_atoms",
    "status",
    "error_reason",
]

NUMERIC_COLUMNS = [
    "bandgap_up_eV",
    "bandgap_down_eV",
    "magmom_total_uB",
    "magmom_uB_per_atom",
    "magmom_abs_sum_uB",
    "magmom_abs_uB_per_atom",
    "efermi_eV",
    "n_atoms",
]

HALF_METAL_ZERO_TOL = 1e-8


def parse_job_timestamp(job_name: str) -> tuple[datetime, int]:
    """
    Parse job directory name into (datetime, tail_int).

    Expected format:
    job_YYYY-MM-DD-hh-mm-ss-us-tail
    """
    match = JOB_DIR_TIMESTAMP_RE.match(job_name)
    if match is None:
        raise ValueError(f"invalid job name format: {job_name}")

    year, month, day, hour, minute, second, microsecond_str, tail_str = match.groups()
    try:
        dt = datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second),
            microsecond=int(microsecond_str[:6]),
        )
    except ValueError as exc:
        raise ValueError(f"invalid timestamp in job name: {job_name}") from exc

    return dt, int(tail_str)


def select_latest_job_dir(sample_dir: Path | str) -> Path:
    """
    Select the latest job directory under sample_dir.

    Priority:
    1) If all `job_*` names are parseable, compare by (parsed datetime, tail_int).
    2) If any `job_*` name is not parseable, fallback to st_mtime comparison.
    """
    sample_path = Path(sample_dir)
    job_dirs = sorted(p for p in sample_path.glob("job_*") if p.is_dir())
    if not job_dirs:
        raise FileNotFoundError(f"no job_* directories found under {sample_path}")

    parsed_keys: dict[Path, tuple[datetime, int]] = {}
    has_parse_error = False
    for job_dir in job_dirs:
        try:
            parsed_keys[job_dir] = parse_job_timestamp(job_dir.name)
        except ValueError:
            has_parse_error = True
            break

    if not has_parse_error:
        return max(job_dirs, key=lambda p: parsed_keys[p])

    mtime_entries: list[tuple[float, Path]] = []
    for job_dir in job_dirs:
        try:
            mtime_entries.append((job_dir.stat().st_mtime, job_dir))
        except OSError:
            continue

    if not mtime_entries:
        raise FileNotFoundError(
            f"failed to determine latest job dir under {sample_path} by mtime"
        )

    return max(mtime_entries, key=lambda entry: entry[0])[1]


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "t", "yes", "y"}:
        return True
    if lowered in {"0", "false", "f", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError(f"invalid bool value: {value}")


def _default_row(sample_dir: Path) -> dict[str, Any]:
    row: dict[str, Any] = {
        "sample_dir": str(sample_dir),
        "static_job_dir": "",
        "is_half_metal": pd.NA,
        "status": "error",
        "error_reason": "",
    }
    for key in NUMERIC_COLUMNS:
        row[key] = math.nan
    return row


def _set_numeric_nan(row: dict[str, Any]) -> None:
    for key in NUMERIC_COLUMNS:
        row[key] = math.nan


def _find_sample_dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.glob("Optimized_based_on_Sample-*") if p.is_dir())


def _check_required_gz_files(job_dir: Path) -> tuple[dict[str, Path], list[str]]:
    file_map = {
        "doscar": ("DOSCAR.gz", "DOSCAR"),
        "outcar": ("OUTCAR.gz", "OUTCAR"),
        "vasprun": ("vasprun.xml.gz", "vasprun.xml"),
    }
    paths: dict[str, Path] = {}
    errors: list[str] = []

    for key, (gz_name, plain_name) in file_map.items():
        gz_path = job_dir / gz_name
        plain_path = job_dir / plain_name
        if gz_path.is_file():
            paths[key] = gz_path
            continue
        if plain_path.exists():
            errors.append(f"missing {gz_name} (found {plain_name})")
        else:
            errors.append(f"missing {gz_name}")

    return paths, errors


def _read_doscar_total_spin_block(
    doscar_path: Path,
) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
    with gzip.open(doscar_path, mode="rt", encoding="utf-8") as fh:
        header_lines = [next(fh) for _ in range(6)]
        meta_tokens = header_lines[5].split()
        if len(meta_tokens) < 4:
            raise ValueError("invalid DOSCAR header: NEDOS/EFERMI not found")

        try:
            nedos = int(float(meta_tokens[2]))
            efermi = float(meta_tokens[3])
        except ValueError as exc:
            raise ValueError("invalid DOSCAR header values") from exc

        energies: list[float] = []
        densities_up: list[float] = []
        densities_down: list[float] = []
        for idx in range(nedos):
            line = fh.readline()
            if not line:
                raise ValueError(
                    f"unexpected EOF in DOSCAR total DOS block at row {idx}/{nedos}"
                )

            cols = line.split()
            if len(cols) != 5:
                raise ValueError(
                    "DOSCAR total DOS row must have exactly 5 columns "
                    "(E DOS(up) DOS(down) IDOS(up) IDOS(down))"
                )

            try:
                energies.append(float(cols[0]))
                densities_up.append(float(cols[1]))
                densities_down.append(float(cols[2]))
            except ValueError as exc:
                raise ValueError(f"non-numeric DOSCAR value at row {idx}") from exc

    return (
        efermi,
        np.asarray(energies, dtype=float),
        np.asarray(densities_up, dtype=float),
        np.asarray(densities_down, dtype=float),
    )


def _compute_spin_bandgaps_from_doscar(
    doscar_path: Path, tol: float, abs_tol: bool
) -> tuple[float, float, float]:
    from pymatgen.electronic_structure.core import Spin
    from pymatgen.electronic_structure.dos import Dos

    efermi, energies, densities_up, densities_down = _read_doscar_total_spin_block(
        doscar_path
    )
    dos = Dos(
        efermi=efermi,
        energies=energies,
        densities={Spin.up: densities_up, Spin.down: densities_down},
    )

    gap_up = dos.get_gap(spin=Spin.up, tol=tol, abs_tol=abs_tol)
    gap_down = dos.get_gap(spin=Spin.down, tol=tol, abs_tol=abs_tol)
    if gap_up is None or gap_down is None:
        raise ValueError("failed to compute spin-resolved bandgap")

    gap_up_f = float(gap_up)
    gap_down_f = float(gap_down)
    if not np.isfinite(gap_up_f) or not np.isfinite(gap_down_f):
        raise ValueError("non-finite bandgap value detected")

    return efermi, gap_up_f, gap_down_f


def _is_half_metal(gap_up_eV: float, gap_down_eV: float, zero_tol: float = HALF_METAL_ZERO_TOL) -> bool:
    up_is_metal = abs(gap_up_eV) <= zero_tol
    down_is_metal = abs(gap_down_eV) <= zero_tol
    up_is_gapped = gap_up_eV > zero_tol
    down_is_gapped = gap_down_eV > zero_tol
    return (up_is_metal and down_is_gapped) or (down_is_metal and up_is_gapped)


def _extract_magmom_metrics(outcar_path: Path, vasprun_path: Path) -> tuple[float, float, float, float, int]:
    from pymatgen.io.vasp.outputs import Outcar, Vasprun

    outcar = Outcar(str(outcar_path))
    total_mag = outcar.total_mag
    if total_mag is None:
        raise ValueError("OUTCAR total_mag not found")

    vasprun = Vasprun(
        str(vasprun_path),
        parse_dos=False,
        parse_eigen=False,
        parse_projected_eigen=False,
        parse_potcar_file=False,
    )
    if vasprun.final_structure is None:
        raise ValueError("vasprun final_structure not found")

    n_atoms = len(vasprun.final_structure)
    if n_atoms <= 0:
        raise ValueError("invalid atom count from vasprun final_structure")

    total_mag_f = float(total_mag)
    magmom_uB_per_atom = total_mag_f / n_atoms

    abs_sum = math.nan
    abs_per_atom = math.nan
    magnetization = getattr(outcar, "magnetization", None)
    if magnetization:
        abs_values: list[float] = []
        for idx, mag_entry in enumerate(magnetization):
            try:
                abs_values.append(abs(float(mag_entry["tot"])))
            except Exception as exc:
                raise ValueError(
                    f"failed to parse OUTCAR magnetization at atom index {idx}"
                ) from exc
        abs_sum = float(np.sum(abs_values))
        abs_per_atom = abs_sum / n_atoms

    return total_mag_f, magmom_uB_per_atom, abs_sum, abs_per_atom, n_atoms


def summarize_sample(sample_dir: Path, tol: float, abs_tol: bool) -> dict[str, Any]:
    row = _default_row(sample_dir)
    errors: list[str] = []

    job_dirs = sorted(p for p in sample_dir.glob("job_*") if p.is_dir())
    if len(job_dirs) < 3:
        errors.append("job_count_lt_3")

    static_job_dir: Path | None = None
    try:
        static_job_dir = select_latest_job_dir(sample_dir)
        row["static_job_dir"] = str(static_job_dir)
    except Exception as exc:
        errors.append(f"latest_job_select_failed: {exc}")

    if static_job_dir is not None:
        paths, file_errors = _check_required_gz_files(static_job_dir)
        errors.extend(file_errors)
    else:
        paths = {}

    if not errors:
        try:
            efermi, bandgap_up, bandgap_down = _compute_spin_bandgaps_from_doscar(
                paths["doscar"], tol=tol, abs_tol=abs_tol
            )
            row["efermi_eV"] = efermi
            row["bandgap_up_eV"] = bandgap_up
            row["bandgap_down_eV"] = bandgap_down
            row["is_half_metal"] = _is_half_metal(
                gap_up_eV=bandgap_up,
                gap_down_eV=bandgap_down,
            )
        except Exception as exc:
            errors.append(f"bandgap_failed: {exc}")

        try:
            (
                magmom_total,
                magmom_per_atom,
                magmom_abs_sum,
                magmom_abs_per_atom,
                n_atoms,
            ) = _extract_magmom_metrics(paths["outcar"], paths["vasprun"])
            row["magmom_total_uB"] = magmom_total
            row["magmom_uB_per_atom"] = magmom_per_atom
            row["magmom_abs_sum_uB"] = magmom_abs_sum
            row["magmom_abs_uB_per_atom"] = magmom_abs_per_atom
            row["n_atoms"] = int(n_atoms)
        except Exception as exc:
            errors.append(f"magmom_failed: {exc}")

    if errors:
        _set_numeric_nan(row)
        row["is_half_metal"] = pd.NA
        row["status"] = "error"
        row["error_reason"] = "; ".join(errors)
    else:
        row["status"] = "ok"
        row["error_reason"] = ""

    return row


def summarize_root(root: Path, tol: float, abs_tol: bool) -> pd.DataFrame:
    sample_dirs = _find_sample_dirs(root)
    total = len(sample_dirs)
    rows = []
    for idx, sample_dir in enumerate(sample_dirs, start=1):
        row = summarize_sample(sample_dir=sample_dir, tol=tol, abs_tol=abs_tol)
        rows.append(row)

        if row["status"] == "ok":
            msg = (
                f"[sample {idx}/{total}] status=ok sample={row['sample_dir']} "
                f"half_metal={row['is_half_metal']} "
                f"gap_up={row['bandgap_up_eV']:.6f} gap_down={row['bandgap_down_eV']:.6f}"
            )
        else:
            msg = (
                f"[sample {idx}/{total}] status=error sample={row['sample_dir']} "
                f"reason={row['error_reason']}"
            )
        print(msg, flush=True)

    if not rows:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df = pd.DataFrame(rows)
    # Keep deterministic output schema and ordering.
    df = df.reindex(columns=OUTPUT_COLUMNS).sort_values("sample_dir").reset_index(drop=True)
    return df


def _proposal_name_from_sample_dir(sample_dir: str) -> str:
    return Path(str(sample_dir)).name


def _save_half_metal_poscars(df: pd.DataFrame, output_dir: Path) -> tuple[int, int]:
    if df.empty:
        return 0, 0

    mask = (df["status"] == "ok") & (df["is_half_metal"] == True)
    half_metal_df = df.loc[mask]
    total = len(half_metal_df)
    if total == 0:
        return 0, 0

    output_dir.mkdir(parents=True, exist_ok=True)

    saved = 0
    for idx, (_, row) in enumerate(half_metal_df.iterrows(), start=1):
        sample_dir = str(row["sample_dir"])
        proposal_name = _proposal_name_from_sample_dir(sample_dir)
        static_job_dir = Path(str(row["static_job_dir"]))
        poscar_gz_path = static_job_dir / "POSCAR.gz"
        out_path = output_dir / f"{proposal_name}.vasp"

        print(
            f"[half-metal {idx}/{total}] sample={sample_dir} poscar={poscar_gz_path}",
            flush=True,
        )

        if not poscar_gz_path.is_file():
            print(
                f"[half-metal {idx}/{total}] skip missing POSCAR.gz: {poscar_gz_path}",
                flush=True,
            )
            continue

        try:
            with gzip.open(poscar_gz_path, mode="rt", encoding="utf-8") as src:
                poscar_text = src.read()
            with out_path.open(mode="w", encoding="utf-8") as dst:
                dst.write(poscar_text)
            saved += 1
            print(f"[half-metal {idx}/{total}] saved {out_path}", flush=True)
        except Exception as exc:
            print(
                f"[half-metal {idx}/{total}] failed save {out_path}: {exc}",
                flush=True,
            )

    return saved, total


def _copy_half_metal_scf_dirs(df: pd.DataFrame, output_dir: Path) -> tuple[int, int]:
    if df.empty:
        return 0, 0

    mask = (df["status"] == "ok") & (df["is_half_metal"] == True)
    half_metal_df = df.loc[mask]
    total = len(half_metal_df)
    if total == 0:
        return 0, 0

    output_dir.mkdir(parents=True, exist_ok=True)

    copied = 0
    for idx, (_, row) in enumerate(half_metal_df.iterrows(), start=1):
        sample_dir = str(row["sample_dir"])
        proposal_name = _proposal_name_from_sample_dir(sample_dir)
        static_job_dir = Path(str(row["static_job_dir"]))
        out_dir = output_dir / proposal_name

        print(
            f"[half-metal-scf {idx}/{total}] sample={sample_dir} src={static_job_dir}",
            flush=True,
        )

        if not static_job_dir.is_dir():
            print(
                f"[half-metal-scf {idx}/{total}] skip missing source dir: {static_job_dir}",
                flush=True,
            )
            continue

        try:
            shutil.copytree(static_job_dir, out_dir, dirs_exist_ok=True)
            copied += 1
            print(f"[half-metal-scf {idx}/{total}] copied {out_dir}", flush=True)
        except Exception as exc:
            print(
                f"[half-metal-scf {idx}/{total}] failed copy {out_dir}: {exc}",
                flush=True,
            )

    return copied, total


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Summarize spin-resolved bandgaps and magnetic moments from VASP outputs."
    )
    parser.add_argument("--root", type=Path, default=Path("ws_half_metal"))
    parser.add_argument("--output", type=Path, default=Path("result_bg_magmom.csv"))
    parser.add_argument("--tol", type=float, default=1e-4)
    parser.add_argument("--abs-tol", type=_parse_bool, default=False)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = args.root
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"root directory not found: {root}")

    df = summarize_root(root=root, tol=args.tol, abs_tol=args.abs_tol)
    df.to_csv(args.output, index=False)

    saved_half_metal, total_half_metal = _save_half_metal_poscars(
        df=df, output_dir=Path("proposed_half_metal")
    )
    copied_half_metal_scf, total_half_metal_scf = _copy_half_metal_scf_dirs(
        df=df, output_dir=Path("proposed_half_metal_SCF_dir")
    )

    n_total = len(df)
    n_error = int((df["status"] == "error").sum()) if n_total else 0
    n_ok = n_total - n_error
    print(
        f"[done] wrote {args.output} rows={n_total} ok={n_ok} error={n_error} "
        f"half_metal_poscar_saved={saved_half_metal}/{total_half_metal} "
        f"half_metal_scf_copied={copied_half_metal_scf}/{total_half_metal_scf}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
