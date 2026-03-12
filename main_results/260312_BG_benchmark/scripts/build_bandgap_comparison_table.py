from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd


REFERENCE_REQUIRED_COLUMNS = {
    "dataset_name",
    "structure_id",
    "reference_bandgap_eV",
}

BAND_REQUIRED_COLUMNS = {
    "mp_id",
    "bg",
    "cbm",
    "vbm",
    "is_direct",
}


def _validate_columns(df: pd.DataFrame, required: set[str], label: str) -> None:
    missing = sorted(required - set(df.columns))
    if missing:
        raise KeyError(f"{label} is missing required columns: {missing}")


def _percentile_summary(series: pd.Series) -> dict[str, float]:
    quantiles = series.quantile([0.10, 0.25, 0.50, 0.75, 0.90])
    return {
        "p10": float(quantiles.loc[0.10]),
        "p25": float(quantiles.loc[0.25]),
        "p50": float(quantiles.loc[0.50]),
        "median": float(series.median()),
        "p75": float(quantiles.loc[0.75]),
        "p90": float(quantiles.loc[0.90]),
    }


def build_valid_comparison_table(
    reference_df: pd.DataFrame,
    band_df: pd.DataFrame,
) -> pd.DataFrame:
    _validate_columns(reference_df, REFERENCE_REQUIRED_COLUMNS, "reference_bandgap.csv")
    _validate_columns(band_df, BAND_REQUIRED_COLUMNS, "band_gaps.csv")

    merged = reference_df.merge(
        band_df,
        left_on="structure_id",
        right_on="mp_id",
        how="inner",
        validate="one_to_one",
    )
    valid = merged.dropna(subset=["bg"]).copy()
    valid["bandgap_error_eV"] = valid["bg"] - valid["reference_bandgap_eV"]
    valid["abs_bandgap_error_eV"] = valid["bandgap_error_eV"].abs()

    ordered_columns = [
        "dataset_name",
        "structure_id",
        "reference_bandgap_eV",
        "bg",
        "bandgap_error_eV",
        "abs_bandgap_error_eV",
        "cbm",
        "vbm",
        "is_direct",
        "source_material_id",
        "source_split",
        "source_index",
        "raw_source",
        "bandgap_column",
        "id_origin",
        "note",
    ]
    available_columns = [column for column in ordered_columns if column in valid.columns]
    return valid.loc[:, available_columns]


def summarize_valid_comparison_table(
    valid_df: pd.DataFrame,
    *,
    total_reference_count: int,
) -> dict[str, Any]:
    if valid_df.empty:
        raise RuntimeError("No valid rows remained after dropping null band gaps.")

    diff = valid_df["bandgap_error_eV"]
    summary: dict[str, Any] = {
        "row_count": int(len(valid_df)),
        "total_reference_count": int(total_reference_count),
        "coverage": float(len(valid_df) / total_reference_count),
        "mae": float(valid_df["abs_bandgap_error_eV"].mean()),
        "rmse": float((diff.pow(2).mean()) ** 0.5),
        "mean_reference_bandgap_eV": float(valid_df["reference_bandgap_eV"].mean()),
        "mean_dft_bandgap_eV": float(valid_df["bg"].mean()),
        "mean_signed_error_eV": float(diff.mean()),
        "max_abs_error_eV": float(valid_df["abs_bandgap_error_eV"].max()),
        "reference_bandgap_eV_percentiles": _percentile_summary(
            valid_df["reference_bandgap_eV"]
        ),
        "dft_bandgap_eV_percentiles": _percentile_summary(valid_df["bg"]),
        "signed_error_eV_percentiles": _percentile_summary(diff),
        "abs_error_eV_percentiles": _percentile_summary(
            valid_df["abs_bandgap_error_eV"]
        ),
    }

    if len(valid_df) >= 2:
        corr = valid_df[["reference_bandgap_eV", "bg"]].corr().iloc[0, 1]
        summary["pearson_corr"] = float(corr)
    else:
        summary["pearson_corr"] = None

    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference-csv", type=Path, required=True)
    parser.add_argument("--band-gaps-csv", type=Path, required=True)
    parser.add_argument("--output-csv", type=Path, required=True)
    parser.add_argument("--summary-json", type=Path, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    reference_df = pd.read_csv(args.reference_csv)
    band_df = pd.read_csv(args.band_gaps_csv)

    valid_df = build_valid_comparison_table(reference_df, band_df)
    summary = summarize_valid_comparison_table(
        valid_df,
        total_reference_count=len(reference_df),
    )

    args.output_csv.parent.mkdir(parents=True, exist_ok=True)
    valid_df.to_csv(args.output_csv, index=False)

    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    print(json.dumps({"output_csv": str(args.output_csv), **summary}, sort_keys=True))


if __name__ == "__main__":
    main()
