from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pandas as pd
from pymatgen.core import Structure

try:
    from .bandgap_ref_utils import (
        build_material_summary_rows,
        case_subdir_name,
        default_target_count,
        ensure_case_directory,
        ensure_dataset_workspace,
        normalize_token,
        resolve_column_name,
        sanitize_structure_id,
        select_records,
        write_markdown_report,
        write_material_summary_csv,
        write_reference_bandgap_csv,
    )
except ImportError:
    from bandgap_ref_utils import (
        build_material_summary_rows,
        case_subdir_name,
        default_target_count,
        ensure_case_directory,
        ensure_dataset_workspace,
        normalize_token,
        resolve_column_name,
        sanitize_structure_id,
        select_records,
        write_markdown_report,
        write_material_summary_csv,
        write_reference_bandgap_csv,
    )

MATTERGEN_REPO_URL = "https://github.com/microsoft/mattergen.git"
DATASET_NAME = "mattergen_mp20"
DATASET_KEY = "mp_20"
TARGET_SPLITS = ("train", "val", "test")


def run_command(command: list[str], *, cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def ensure_mattergen_repo(
    repo_dir: Path,
    *,
    download_if_missing: bool,
    repo_url: str = MATTERGEN_REPO_URL,
) -> None:
    if repo_dir.exists():
        return
    if not download_if_missing:
        raise FileNotFoundError(
            f"MatterGen repo not found: {repo_dir}. Pass --download-if-missing to clone it."
        )
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    run_command(["git", "clone", repo_url, str(repo_dir)])


def ensure_mattergen_dataset_downloaded(
    repo_dir: Path,
    *,
    download_if_missing: bool,
    dataset_key: str = DATASET_KEY,
) -> None:
    expected_dir = repo_dir / "datasets" / dataset_key
    if expected_dir.exists():
        return

    zip_path = repo_dir / "data-release" / "mp-20" / "mp_20.zip"
    if zip_path.exists():
        run_command(["unzip", "-o", str(zip_path), "-d", "datasets"], cwd=repo_dir)
        if expected_dir.exists():
            return
        raise FileNotFoundError(
            f"MatterGen archive was extracted but dataset directory is still missing: "
            f"{expected_dir}"
        )

    if not download_if_missing:
        raise FileNotFoundError(
            f"MatterGen dataset directory not found: {expected_dir}. "
            "Pass --download-if-missing to fetch Git LFS data, or provide a repo "
            "that already contains data-release/mp-20/mp_20.zip."
        )

    if shutil.which("git-lfs") is None:
        raise RuntimeError(
            "git-lfs is not installed, and MatterGen archive was not found at "
            f"{zip_path}. Install git-lfs or point --repo-dir to a MatterGen clone "
            "that already has data-release/mp-20/mp_20.zip."
        )

    run_command(["git", "lfs", "install"], cwd=repo_dir)
    run_command(
        ["git", "lfs", "pull", "-I", "data-release/mp-20/", "--exclude="],
        cwd=repo_dir,
    )
    if not zip_path.exists():
        raise FileNotFoundError(f"MatterGen archive not found after git lfs pull: {zip_path}")
    run_command(["unzip", "-o", str(zip_path), "-d", "datasets"], cwd=repo_dir)


def _path_matches_dataset(path: Path, dataset_key: str) -> bool:
    normalized_dataset = normalize_token(dataset_key)
    return normalized_dataset in normalize_token(str(path.parent))


def find_mattergen_split_csvs(
    repo_dir: Path,
    *,
    dataset_key: str = DATASET_KEY,
) -> dict[str, Path]:
    expected_dir = repo_dir / "datasets" / dataset_key
    expected = {split: expected_dir / f"{split}.csv" for split in TARGET_SPLITS}
    if all(path.exists() for path in expected.values()):
        return expected

    discovered: dict[str, Path] = {}
    for split in TARGET_SPLITS:
        matching = [
            path
            for path in repo_dir.rglob(f"{split}.csv")
            if _path_matches_dataset(path, dataset_key)
        ]
        if len(matching) == 1:
            discovered[split] = matching[0]
            continue
        if len(matching) > 1:
            raise RuntimeError(
                f"Multiple candidate CSV files found for split '{split}': {matching}"
            )
        raise FileNotFoundError(f"Unable to find MatterGen split CSV: {split}.csv")

    return discovered


def resolve_mattergen_columns(columns: list[str]) -> tuple[dict[str, str], list[str]]:
    notes: list[str] = []
    material_id_col, material_alias = resolve_column_name(
        columns,
        "material_id",
        aliases=("mp_id", "id"),
    )
    cif_col, cif_alias = resolve_column_name(columns, "cif", aliases=("structure",))
    bandgap_col, bandgap_alias = resolve_column_name(
        columns,
        "dft_band_gap",
        aliases=("band_gap", "bandgap"),
    )

    if material_alias is not None:
        notes.append(
            f"`material_id` expected but `{material_id_col}` was used as ID column "
            f"(matched alias `{material_alias}`)."
        )
    if cif_alias is not None:
        notes.append(
            f"`cif` expected but `{cif_col}` was used as structure column "
            f"(matched alias `{cif_alias}`)."
        )
    if bandgap_alias is not None:
        notes.append(
            f"`dft_band_gap` expected but `{bandgap_col}` was used as band gap column "
            f"(matched alias `{bandgap_alias}`)."
        )

    return {
        "material_id": str(material_id_col),
        "cif": str(cif_col),
        "bandgap": str(bandgap_col),
    }, notes


def load_mattergen_candidates(
    split_paths: dict[str, Path],
    *,
    repo_dir: Path,
    dataset_name: str = DATASET_NAME,
) -> tuple[list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    notes: list[str] = []
    seen_material_ids: set[str] = set()
    duplicate_ids: list[str] = []

    for split_name in TARGET_SPLITS:
        path = split_paths[split_name]
        header = list(pd.read_csv(path, nrows=0).columns)
        column_map, mapping_notes = resolve_mattergen_columns(header)
        notes.extend(
            [f"{split_name}: columns={header}"]
            + [f"{split_name}: {note}" for note in mapping_notes]
        )

        df = pd.read_csv(path)
        numeric_bandgaps = pd.to_numeric(df[column_map["bandgap"]], errors="coerce")

        missing_count = int(numeric_bandgaps.isna().sum())
        in_range_mask = numeric_bandgaps.ge(0.0) & numeric_bandgaps.le(5.0)
        out_of_range_count = int((~numeric_bandgaps.isna() & ~in_range_mask).sum())
        notes.append(
            f"{split_name}: rows={len(df)}, numeric_missing={missing_count}, "
            f"out_of_range={out_of_range_count}, retained={int(in_range_mask.sum())}"
        )

        filtered_df = df.loc[in_range_mask].copy()
        filtered_df["__bandgap_numeric__"] = numeric_bandgaps.loc[in_range_mask]

        for row_index, row in filtered_df.iterrows():
            material_id = str(row[column_map["material_id"]]).strip()
            if not material_id:
                notes.append(f"{split_name}: skipped empty material_id at row {row_index}")
                continue
            if material_id in seen_material_ids:
                duplicate_ids.append(material_id)
                continue

            sanitized = sanitize_structure_id(material_id)
            if sanitized != material_id:
                raise ValueError(
                    f"MatterGen material_id is not filesystem-safe: {material_id!r}"
                )

            seen_material_ids.add(material_id)
            records.append(
                {
                    "dataset_name": dataset_name,
                    "structure_id": material_id,
                    "reference_bandgap_eV": float(row["__bandgap_numeric__"]),
                    "source_material_id": material_id,
                    "source_split": split_name,
                    "source_index": int(row_index),
                    "raw_source": path.relative_to(repo_dir).as_posix(),
                    "bandgap_column": column_map["bandgap"],
                    "id_origin": "material_id",
                    "note": "",
                    "_cif": str(row[column_map["cif"]]),
                }
            )

    if duplicate_ids:
        unique_duplicates = sorted(set(duplicate_ids))
        notes.append(
            "Duplicate material_id across splits were skipped to keep structure_id unique: "
            + ", ".join(unique_duplicates[:20])
        )

    return records, notes


def prepare_mattergen_reference(
    *,
    repo_dir: Path,
    dataset_workspace: Path,
    mode: str,
    template_source: Path | None = None,
    template_mode: str = "copy",
    download_if_missing: bool = False,
    target_count: int | None = None,
    subdir_name: str | None = None,
) -> dict[str, Any]:
    ensure_mattergen_repo(repo_dir, download_if_missing=download_if_missing)
    ensure_mattergen_dataset_downloaded(
        repo_dir,
        download_if_missing=download_if_missing,
    )
    ensure_dataset_workspace(
        dataset_workspace,
        template_source=template_source,
        template_mode=template_mode,
    )

    split_paths = find_mattergen_split_csvs(repo_dir)
    candidates, load_notes = load_mattergen_candidates(split_paths, repo_dir=repo_dir)
    if not candidates:
        raise RuntimeError("No MatterGen candidates remained after initial filtering")

    current_target = target_count or default_target_count(mode)
    case_name = subdir_name or case_subdir_name(DATASET_NAME, mode)
    case_dir = ensure_case_directory(dataset_workspace, case_name)

    validation_notes: list[str] = []

    def validator(record: dict[str, Any]) -> tuple[bool, str | None]:
        if "_structure" in record:
            return True, None
        try:
            record["_structure"] = Structure.from_str(record["_cif"], fmt="cif")
        except Exception as exc:  # fail fast outside the expected conversion error
            return (
                False,
                f"Skipped {record['structure_id']} during structure reconstruction: "
                f"{type(exc).__name__}: {exc}",
            )
        return True, None

    selected_records, validation_notes = select_records(
        candidates,
        target_total=current_target,
        bandgap_key="reference_bandgap_eV",
        validator=validator,
        random_seed=42,
    )

    for record in selected_records:
        structure = record.get("_structure")
        if structure is None:
            raise RuntimeError(f"Structure cache missing for {record['structure_id']}")
        output_path = case_dir / f"{record['structure_id']}.vasp"
        structure.to(fmt="poscar", filename=str(output_path))

    reference_rows = [
        {key: value for key, value in record.items() if not key.startswith("_")}
        for record in selected_records
    ]
    material_summary_rows = build_material_summary_rows(
        DATASET_NAME,
        [record["structure_id"] for record in selected_records],
        source="proposal",
    )

    write_reference_bandgap_csv(
        dataset_workspace / "reference_bandgap.csv",
        reference_rows,
    )
    write_material_summary_csv(case_dir / "material_summary.csv", material_summary_rows)

    notes_sections = [
        (
            "Dataset",
            [
                f"dataset_name={DATASET_NAME}",
                f"mode={mode}",
                f"target_count={current_target}",
                f"subdir={case_name}",
                "structure_id uses material_id directly.",
                "source_index uses the row index within each split CSV.",
            ],
        ),
        (
            "Split Inspection",
            load_notes,
        ),
        (
            "Sampling And Validation",
            validation_notes,
        ),
        (
            "Material Summary Adapter",
            [
                "material_summary.csv columns are dataset_name, source, mp_id.",
                "mp_id is placed in the 3rd column to match submit_all_jobs_bandgap.sh.",
                "source is set to proposal to stay compatible with compute_convex_hull.py.",
            ],
        ),
        (
            "Outputs",
            [
                f"reference_bandgap.csv rows={len(reference_rows)}",
                f"material_summary.csv rows={len(material_summary_rows)}",
                f"POSCAR directory={case_dir}",
            ],
        ),
    ]
    write_markdown_report(
        dataset_workspace / "notes.md",
        "MatterGen Notes",
        notes_sections,
    )

    return {
        "dataset_name": DATASET_NAME,
        "dataset_workspace": dataset_workspace,
        "case_dir": case_dir,
        "reference_bandgap_csv": dataset_workspace / "reference_bandgap.csv",
        "material_summary_csv": case_dir / "material_summary.csv",
        "selected_count": len(reference_rows),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-dir", type=Path, required=True)
    parser.add_argument("--dataset-workspace", type=Path, required=True)
    parser.add_argument("--mode", choices=("smoke", "full"), required=True)
    parser.add_argument("--template-source", type=Path, default=None)
    parser.add_argument(
        "--template-mode",
        choices=("copy", "symlink", "skip"),
        default="copy",
    )
    parser.add_argument("--download-if-missing", action="store_true")
    parser.add_argument("--target-count", type=int, default=None)
    parser.add_argument("--subdir-name", type=str, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = prepare_mattergen_reference(
        repo_dir=args.repo_dir,
        dataset_workspace=args.dataset_workspace,
        mode=args.mode,
        template_source=args.template_source,
        template_mode=args.template_mode,
        download_if_missing=args.download_if_missing,
        target_count=args.target_count,
        subdir_name=args.subdir_name,
    )
    print(result)


if __name__ == "__main__":
    main()
