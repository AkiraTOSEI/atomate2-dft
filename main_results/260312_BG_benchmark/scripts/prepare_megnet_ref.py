from __future__ import annotations

import argparse
import json
import shutil
import urllib.request
import zipfile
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
        resolve_column_name,
        sanitize_structure_id,
        select_records,
        write_markdown_report,
        write_material_summary_csv,
        write_reference_bandgap_csv,
    )

DATASET_NAME = "megnet_mp2018_6_1"
DEFAULT_FIGSHARE_ARTICLE_ID = 7451351
DEFAULT_JSON_NAME = "mp.2018.6.1.json"


def download_file(download_url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(download_url) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)
    return destination


def fetch_figshare_article(article_id: int) -> dict[str, Any]:
    article_url = f"https://api.figshare.com/v2/articles/{article_id}"
    with urllib.request.urlopen(article_url) as response:
        return json.load(response)


def extract_json_from_zip(
    zip_path: Path,
    *,
    output_path: Path,
    preferred_name_fragment: str = "mp.2018.6.1",
) -> Path:
    with zipfile.ZipFile(zip_path) as archive:
        json_members = [member for member in archive.namelist() if member.endswith(".json")]
        if not json_members:
            raise FileNotFoundError(f"No JSON member found in archive: {zip_path}")

        preferred_members = [
            member
            for member in json_members
            if preferred_name_fragment in member
        ]
        target_member = preferred_members[0] if preferred_members else json_members[0]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(target_member) as source, output_path.open("wb") as destination:
            shutil.copyfileobj(source, destination)
    return output_path


def discover_existing_megnet_json(raw_dir: Path) -> Path | None:
    expected = raw_dir / DEFAULT_JSON_NAME
    if expected.exists():
        return expected

    json_candidates = sorted(raw_dir.glob("*.json"))
    if json_candidates:
        picked = json_candidates[0]
        if picked.name != DEFAULT_JSON_NAME:
            shutil.copyfile(picked, expected)
            return expected
        return picked

    zip_candidates = sorted(raw_dir.glob("*.zip"))
    if zip_candidates:
        return extract_json_from_zip(zip_candidates[0], output_path=expected)
    return None


def locate_or_download_megnet_json(
    raw_dir: Path,
    *,
    download_if_missing: bool,
    article_id: int = DEFAULT_FIGSHARE_ARTICLE_ID,
    download_url_override: str | None = None,
) -> tuple[Path, list[str]]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    discovered = discover_existing_megnet_json(raw_dir)
    if discovered is not None:
        notes.append(f"Using existing MEGNet JSON: {discovered.name}")
        return discovered, notes

    if not download_if_missing:
        raise FileNotFoundError(
            f"MEGNet JSON not found under {raw_dir}. Pass --download-if-missing to fetch it."
        )

    if download_url_override is not None:
        downloaded = download_file(download_url_override, raw_dir / Path(download_url_override).name)
        notes.append(f"Downloaded MEGNet dataset from override URL: {download_url_override}")
    else:
        article = fetch_figshare_article(article_id)
        files = article.get("files", [])
        if not files:
            raise RuntimeError(f"No downloadable files were found in figshare article {article_id}")

        preferred = [
            file_info
            for file_info in files
            if "mp.2018.6.1" in str(file_info.get("name", ""))
        ]
        if not preferred:
            raise RuntimeError(
                f"Unable to find mp.2018.6.1 file in figshare article {article_id}: "
                f"{[file_info.get('name') for file_info in files]}"
            )

        picked = preferred[0]
        downloaded = download_file(
            str(picked["download_url"]),
            raw_dir / str(picked["name"]),
        )
        notes.append(
            f"Downloaded MEGNet dataset via figshare article {article_id}: {picked['name']}"
        )

    if downloaded.suffix == ".zip":
        extracted = extract_json_from_zip(downloaded, output_path=raw_dir / DEFAULT_JSON_NAME)
        notes.append(f"Extracted JSON from archive: {downloaded.name} -> {extracted.name}")
        return extracted, notes

    target = raw_dir / DEFAULT_JSON_NAME
    if downloaded != target:
        shutil.copyfile(downloaded, target)
        notes.append(f"Copied downloaded JSON to canonical filename: {target.name}")
    return target, notes


def normalize_record_list(payload: Any) -> tuple[list[dict[str, Any]], str | None]:
    if isinstance(payload, list):
        if not payload:
            raise ValueError("MEGNet JSON root list is empty")
        return payload, None

    if isinstance(payload, dict):
        candidate_keys = []
        for key, value in payload.items():
            if isinstance(value, list) and value and all(
                isinstance(item, dict) for item in value[:5]
            ):
                candidate_keys.append(key)
        if not candidate_keys:
            raise ValueError(
                f"Unable to find record list inside MEGNet dict root. Keys: {list(payload.keys())}"
            )
        if len(candidate_keys) > 1 and "data" in candidate_keys:
            chosen_key = "data"
        else:
            chosen_key = candidate_keys[0]
        return list(payload[chosen_key]), chosen_key

    raise TypeError(f"Unsupported MEGNet JSON root type: {type(payload).__name__}")


def resolve_megnet_columns(first_record: dict[str, Any]) -> tuple[dict[str, str | None], list[str]]:
    keys = list(first_record.keys())
    notes: list[str] = []

    structure_key, structure_alias = resolve_column_name(
        keys,
        "structure",
        aliases=("cif",),
    )
    bandgap_key, bandgap_alias = resolve_column_name(
        keys,
        "band_gap",
        aliases=("bandgap", "gap"),
    )
    material_id_key, material_id_alias = resolve_column_name(
        keys,
        "material_id",
        aliases=("mp_id", "id"),
        optional=True,
    )

    if structure_alias is not None:
        notes.append(
            f"`structure` expected but `{structure_key}` was used "
            f"(matched alias `{structure_alias}`)."
        )
    if bandgap_alias is not None:
        notes.append(
            f"`band_gap` expected but `{bandgap_key}` was used "
            f"(matched alias `{bandgap_alias}`)."
        )
    if material_id_key is None:
        notes.append("No existing ID column was found. structure_id will be generated from source_index.")
    elif material_id_alias is not None:
        notes.append(
            f"`material_id` expected but `{material_id_key}` was used "
            f"(matched alias `{material_id_alias}`)."
        )

    return {
        "structure": structure_key,
        "bandgap": bandgap_key,
        "material_id": material_id_key,
    }, notes


def structure_from_megnet_value(raw_value: Any) -> Structure:
    if isinstance(raw_value, str):
        return Structure.from_str(raw_value, fmt="cif")
    if isinstance(raw_value, dict):
        return Structure.from_dict(raw_value)
    raise TypeError(f"Unsupported structure payload type: {type(raw_value).__name__}")


def load_megnet_candidates(
    json_path: Path,
    *,
    dataset_name: str = DATASET_NAME,
) -> tuple[list[dict[str, Any]], list[str], list[tuple[str, list[str]]]]:
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    record_list, records_key = normalize_record_list(payload)
    first_record = record_list[0]
    column_map, resolution_notes = resolve_megnet_columns(first_record)

    notes: list[str] = [
        f"record_count={len(record_list)}",
        f"root_type={type(payload).__name__}",
    ]
    if records_key is not None:
        notes.append(f"record_list_key={records_key}")
    notes.extend(resolution_notes)

    inspection_sections = [
        (
            "Root",
            [
                f"type={type(payload).__name__}",
                f"record_list_key={records_key or '(root list)'}",
                f"record_count={len(record_list)}",
            ],
        ),
        (
            "First Record Keys",
            [f"`{key}`" for key in first_record.keys()],
        ),
        (
            "First Record Value Types",
            [f"{key}: {type(value).__name__}" for key, value in first_record.items()],
        ),
        (
            "Resolved Columns",
            [
                f"structure={column_map['structure']}",
                f"band_gap={column_map['bandgap']}",
                f"material_id={column_map['material_id'] or '(generated from source_index)'}",
            ],
        ),
    ]

    df = pd.DataFrame(record_list)
    bandgaps = pd.to_numeric(df[column_map["bandgap"]], errors="coerce")
    missing_count = int(bandgaps.isna().sum())
    in_range_mask = bandgaps.ge(0.0) & bandgaps.le(5.0)
    out_of_range_count = int((~bandgaps.isna() & ~in_range_mask).sum())
    notes.append(
        f"numeric_missing={missing_count}, out_of_range={out_of_range_count}, "
        f"retained={int(in_range_mask.sum())}"
    )

    filtered_df = df.loc[in_range_mask].copy()
    filtered_df["__bandgap_numeric__"] = bandgaps.loc[in_range_mask]

    records: list[dict[str, Any]] = []
    for row_index, row in filtered_df.iterrows():
        material_id_key = column_map["material_id"]
        if material_id_key is None:
            structure_id = f"megnet_{int(row_index):06d}"
            source_material_id = ""
            id_origin = "generated_from_index"
        else:
            source_material_id = str(row[material_id_key]).strip()
            if not source_material_id:
                raise ValueError(f"Existing ID column is empty at row {row_index}")
            structure_id = source_material_id
            id_origin = "existing_id_column"

        sanitized = sanitize_structure_id(structure_id)
        if sanitized != structure_id:
            raise ValueError(f"MEGNet structure_id is not filesystem-safe: {structure_id!r}")

        records.append(
            {
                "dataset_name": dataset_name,
                "structure_id": structure_id,
                "reference_bandgap_eV": float(row["__bandgap_numeric__"]),
                "source_material_id": source_material_id,
                "source_split": "",
                "source_index": int(row_index),
                "raw_source": json_path.name,
                "bandgap_column": str(column_map["bandgap"]),
                "id_origin": id_origin,
                "note": "",
                "_structure_payload": row[column_map["structure"]],
            }
        )

    return records, notes, inspection_sections


def prepare_megnet_reference(
    *,
    raw_dir: Path,
    dataset_workspace: Path,
    mode: str,
    template_source: Path | None = None,
    template_mode: str = "copy",
    download_if_missing: bool = False,
    target_count: int | None = None,
    subdir_name: str | None = None,
    article_id: int = DEFAULT_FIGSHARE_ARTICLE_ID,
    download_url_override: str | None = None,
) -> dict[str, Any]:
    ensure_dataset_workspace(
        dataset_workspace,
        template_source=template_source,
        template_mode=template_mode,
    )
    json_path, download_notes = locate_or_download_megnet_json(
        raw_dir,
        download_if_missing=download_if_missing,
        article_id=article_id,
        download_url_override=download_url_override,
    )
    candidates, load_notes, inspection_sections = load_megnet_candidates(json_path)
    if not candidates:
        raise RuntimeError("No MEGNet candidates remained after initial filtering")

    current_target = target_count or default_target_count(mode)
    case_name = subdir_name or case_subdir_name(DATASET_NAME, mode)
    case_dir = ensure_case_directory(dataset_workspace, case_name)

    def validator(record: dict[str, Any]) -> tuple[bool, str | None]:
        if "_structure" in record:
            return True, None
        try:
            record["_structure"] = structure_from_megnet_value(record["_structure_payload"])
        except Exception as exc:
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
    write_markdown_report(
        dataset_workspace / "schema_inspection.md",
        "MEGNet Schema Inspection",
        inspection_sections,
    )

    notes_sections = [
        (
            "Dataset",
            [
                f"dataset_name={DATASET_NAME}",
                f"mode={mode}",
                f"target_count={current_target}",
                f"subdir={case_name}",
                f"json_path={json_path}",
            ],
        ),
        (
            "Download",
            download_notes,
        ),
        (
            "Schema Resolution",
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
        "MEGNet Notes",
        notes_sections,
    )

    return {
        "dataset_name": DATASET_NAME,
        "dataset_workspace": dataset_workspace,
        "case_dir": case_dir,
        "reference_bandgap_csv": dataset_workspace / "reference_bandgap.csv",
        "material_summary_csv": case_dir / "material_summary.csv",
        "schema_inspection_md": dataset_workspace / "schema_inspection.md",
        "selected_count": len(reference_rows),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, required=True)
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
    parser.add_argument("--article-id", type=int, default=DEFAULT_FIGSHARE_ARTICLE_ID)
    parser.add_argument("--download-url-override", type=str, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = prepare_megnet_reference(
        raw_dir=args.raw_dir,
        dataset_workspace=args.dataset_workspace,
        mode=args.mode,
        template_source=args.template_source,
        template_mode=args.template_mode,
        download_if_missing=args.download_if_missing,
        target_count=args.target_count,
        subdir_name=args.subdir_name,
        article_id=args.article_id,
        download_url_override=args.download_url_override,
    )
    print(result)


if __name__ == "__main__":
    main()
