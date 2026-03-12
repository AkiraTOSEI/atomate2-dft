from __future__ import annotations

import csv
import hashlib
import shutil
from pathlib import Path
from typing import Any, Callable, Optional


REFERENCE_BANDGAP_COLUMNS = [
    "dataset_name",
    "structure_id",
    "reference_bandgap_eV",
    "source_material_id",
    "source_split",
    "source_index",
    "raw_source",
    "bandgap_column",
    "id_origin",
    "note",
]

MATERIAL_SUMMARY_COLUMNS = [
    "dataset_name",
    "source",
    "mp_id",
]

ValidationFn = Callable[[dict[str, Any]], tuple[bool, Optional[str]]]

BIN_WIDTH = 0.5
BIN_COUNT = 10


def normalize_token(value: str) -> str:
    return "".join(ch.lower() for ch in str(value) if ch.isalnum())


def resolve_column_name(
    columns: list[str] | tuple[str, ...],
    required_name: str,
    aliases: list[str] | tuple[str, ...] = (),
    *,
    optional: bool = False,
) -> tuple[str | None, str | None]:
    normalized = {normalize_token(col): col for col in columns}
    candidates = [required_name, *aliases]

    for candidate in candidates:
        if candidate in columns:
            origin = None if candidate == required_name else candidate
            return candidate, origin

    for candidate in candidates:
        normalized_candidate = normalize_token(candidate)
        if normalized_candidate in normalized:
            actual = normalized[normalized_candidate]
            origin = None if actual == required_name else candidate
            return actual, origin

    if optional:
        return None, None
    raise KeyError(
        f"Required column '{required_name}' not found. Available columns: {list(columns)}"
    )


def bandgap_bin_edges() -> list[tuple[float, float]]:
    edges = []
    for idx in range(BIN_COUNT):
        lower = idx * BIN_WIDTH
        upper = lower + BIN_WIDTH
        edges.append((lower, upper))
    return edges


def bandgap_bin_center(index: int) -> float:
    lower, upper = bandgap_bin_edges()[index]
    return (lower + upper) / 2.0


def classify_bandgap(value: float) -> int:
    if value < 0.0 or value > 5.0:
        raise ValueError(f"band gap is out of supported range 0.0-5.0 eV: {value}")
    if value == 5.0:
        return BIN_COUNT - 1
    return int(value // BIN_WIDTH)


def allocate_bin_quotas(total_target: int, num_bins: int = BIN_COUNT) -> list[int]:
    if total_target <= 0:
        raise ValueError(f"total_target must be positive: {total_target}")

    base, remainder = divmod(total_target, num_bins)
    quotas = [base] * num_bins
    if remainder == 0:
        return quotas

    if remainder == 1:
        positions = [num_bins // 2]
    else:
        positions = sorted(
            {
                round(idx * (num_bins - 1) / (remainder - 1))
                for idx in range(remainder)
            }
        )
        next_pos = 0
        while len(positions) < remainder:
            if next_pos not in positions:
                positions.append(next_pos)
            next_pos += 1
        positions.sort()

    for pos in positions:
        quotas[pos] += 1
    return quotas


def _stable_tie_key(seed: int, selection_index: int, target_bin: int) -> str:
    payload = f"{seed}:{selection_index}:{target_bin}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sanitize_structure_id(value: str) -> str:
    raw = str(value).strip()
    if not raw:
        raise ValueError("structure_id must not be empty")

    sanitized_chars: list[str] = []
    previous_was_separator = False
    for char in raw:
        if char.isalnum() or char in {"-", "_", "."}:
            sanitized_chars.append(char)
            previous_was_separator = False
            continue

        if char.isspace() and not previous_was_separator:
            sanitized_chars.append("_")
            previous_was_separator = True
            continue

        if not previous_was_separator:
            sanitized_chars.append("_")
            previous_was_separator = True

    sanitized = "".join(sanitized_chars).strip("._-")
    while "__" in sanitized:
        sanitized = sanitized.replace("__", "_")
    if not sanitized:
        raise ValueError(f"structure_id became empty after sanitization: {value!r}")
    return sanitized


def default_target_count(mode: str) -> int:
    if mode == "smoke":
        return 2
    if mode == "full":
        return 50
    raise ValueError(f"Unsupported mode: {mode}")


def case_subdir_name(dataset_name: str, mode: str, suffix: str = "") -> str:
    base = f"{dataset_name}_{mode}"
    if suffix:
        base = f"{base}_{suffix}"
    return sanitize_structure_id(base)


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_template_workspace(
    dataset_workspace: Path,
    template_source: Path | None,
    *,
    template_mode: str = "copy",
) -> Path | None:
    if template_source is None or template_mode == "skip":
        return None

    template_dest = dataset_workspace / "template_ws"
    if template_dest.exists():
        return template_dest

    if template_mode == "copy":
        shutil.copytree(template_source, template_dest)
        return template_dest

    if template_mode == "symlink":
        template_dest.symlink_to(template_source.resolve(), target_is_directory=True)
        return template_dest

    raise ValueError(f"Unsupported template_mode: {template_mode}")


def ensure_dataset_workspace(
    dataset_workspace: Path,
    *,
    template_source: Path | None = None,
    template_mode: str = "copy",
) -> Path:
    ensure_directory(dataset_workspace)
    ensure_directory(dataset_workspace / "proposed_poscars_bandgap")
    ensure_template_workspace(
        dataset_workspace,
        template_source,
        template_mode=template_mode,
    )
    return dataset_workspace


def ensure_case_directory(dataset_workspace: Path, subdir_name: str) -> Path:
    return ensure_directory(dataset_workspace / "proposed_poscars_bandgap" / subdir_name)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    ensure_directory(path.parent)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def write_reference_bandgap_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv(path, REFERENCE_BANDGAP_COLUMNS, rows)


def write_material_summary_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv(path, MATERIAL_SUMMARY_COLUMNS, rows)


def write_markdown_report(
    path: Path,
    title: str,
    sections: list[tuple[str, list[str]]],
) -> None:
    ensure_directory(path.parent)
    lines = [f"# {title}", ""]
    for heading, items in sections:
        lines.append(f"## {heading}")
        lines.append("")
        if not items:
            lines.append("- none")
            lines.append("")
            continue
        for item in items:
            if item.startswith(("- ", "* ", "1. ")):
                lines.append(item)
            else:
                lines.append(f"- {item}")
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def build_material_summary_rows(
    dataset_name: str,
    structure_ids: list[str],
    *,
    source: str = "proposal",
) -> list[dict[str, Any]]:
    return [
        {
            "dataset_name": dataset_name,
            "source": source,
            "mp_id": structure_id,
        }
        for structure_id in structure_ids
    ]


def select_records(
    records: list[dict[str, Any]],
    *,
    target_total: int,
    bandgap_key: str,
    validator: ValidationFn | None = None,
    random_seed: int = 42,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not records:
        raise ValueError("No candidate records were provided for selection")

    prepared: list[dict[str, Any]] = []
    for selection_index, record in enumerate(records):
        bandgap = float(record[bandgap_key])
        prepared_record = dict(record)
        prepared_record["_selection_index"] = selection_index
        prepared_record["_bandgap"] = bandgap
        prepared_record["_bin_index"] = classify_bandgap(bandgap)
        prepared.append(prepared_record)

    quotas = allocate_bin_quotas(target_total)
    selected: list[dict[str, Any]] = []
    used_indices: set[int] = set()
    skip_messages: list[str] = []

    def try_accept(record: dict[str, Any], fallback_reason: str) -> bool:
        selection_index = int(record["_selection_index"])
        if selection_index in used_indices:
            return False

        if validator is not None:
            is_valid, reason = validator(record)
            if not is_valid:
                used_indices.add(selection_index)
                skip_messages.append(reason or fallback_reason)
                return False

        used_indices.add(selection_index)
        selected.append(record)
        return True

    grouped: dict[int, list[dict[str, Any]]] = {idx: [] for idx in range(BIN_COUNT)}
    for record in prepared:
        grouped[int(record["_bin_index"])].append(record)

    deficits: dict[int, int] = {}
    for bin_index in range(BIN_COUNT):
        if quotas[bin_index] == 0:
            continue
        center = bandgap_bin_center(bin_index)
        own_bin_records = sorted(
            grouped[bin_index],
            key=lambda rec: (
                abs(float(rec["_bandgap"]) - center),
                _stable_tie_key(
                    random_seed,
                    int(rec["_selection_index"]),
                    bin_index,
                ),
            ),
        )
        accepted = 0
        for record in own_bin_records:
            fallback_reason = (
                f"validation failed for bin {bin_index} record "
                f"{record.get('structure_id', record.get('source_index', '?'))}"
            )
            if try_accept(record, fallback_reason):
                accepted += 1
            if accepted == quotas[bin_index]:
                break
        if accepted < quotas[bin_index]:
            deficits[bin_index] = quotas[bin_index] - accepted

    for target_bin, deficit in deficits.items():
        if deficit <= 0:
            continue
        center = bandgap_bin_center(target_bin)
        fallback_candidates = [
            record
            for record in prepared
            if int(record["_selection_index"]) not in used_indices
            and int(record["_bin_index"]) != target_bin
        ]
        fallback_candidates.sort(
            key=lambda rec: (
                abs(int(rec["_bin_index"]) - target_bin),
                abs(float(rec["_bandgap"]) - center),
                _stable_tie_key(
                    random_seed + 1,
                    int(rec["_selection_index"]),
                    target_bin,
                ),
            )
        )
        accepted = 0
        for record in fallback_candidates:
            fallback_reason = (
                f"validation failed for fallback target_bin={target_bin} record "
                f"{record.get('structure_id', record.get('source_index', '?'))}"
            )
            if try_accept(record, fallback_reason):
                accepted += 1
            if accepted == deficit:
                break

    if len(selected) < target_total:
        global_fallback = [
            record
            for record in prepared
            if int(record["_selection_index"]) not in used_indices
        ]
        global_fallback.sort(
            key=lambda rec: (
                abs(
                    float(rec["_bandgap"])
                    - bandgap_bin_center(int(rec["_bin_index"]))
                ),
                _stable_tie_key(
                    random_seed + 2,
                    int(rec["_selection_index"]),
                    int(rec["_bin_index"]),
                ),
            )
        )
        for record in global_fallback:
            fallback_reason = (
                f"validation failed for global fallback record "
                f"{record.get('structure_id', record.get('source_index', '?'))}"
            )
            try_accept(record, fallback_reason)
            if len(selected) == target_total:
                break

    if len(selected) < target_total:
        raise ValueError(
            f"Unable to select enough valid records: requested={target_total}, "
            f"selected={len(selected)}"
        )

    return selected, skip_messages
