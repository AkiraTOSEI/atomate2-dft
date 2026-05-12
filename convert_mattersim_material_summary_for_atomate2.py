#!/usr/bin/env python3
# convert_mattersim_material_summary_for_atomate2.py

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
import pandas as pd


SUFFIX = "_relaxed"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Normalize MatterSim material_summary.csv files for atomate2 inputs. "
            "For all <root>/*/*/material_summary.csv: "
            "fill 'path' with NaN (must exist), "
            "insert leftmost 'dummy' filled with NaN, "
            "append '_relaxed' to mp_id if missing, "
            "backup then overwrite the same file."
        )
    )
    p.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Search root; scans <root>/*/*/material_summary.csv (default: .)",
    )
    p.add_argument("--dry-run", action="store_true", help="Do not write/backup; just show actions")
    p.add_argument("--encoding", default="utf-8", help="CSV encoding (default: utf-8)")
    p.add_argument("--sep", default=",", help="CSV separator (default: ,)")
    return p.parse_args()


def find_targets(root: Path) -> list[Path]:
    return sorted(root.resolve().glob("*/*/material_summary.csv"))


def next_backup_path(csv_path: Path) -> Path:
    # material_summary.csv -> material_summary.csv.bak, .bak1, .bak2, ...
    base = csv_path.with_suffix(csv_path.suffix + ".bak")
    if not base.exists():
        return base
    for i in range(1, 10000):
        cand = csv_path.with_suffix(csv_path.suffix + f".bak{i}")
        if not cand.exists():
            return cand
    raise RuntimeError(f"Too many backups exist for: {csv_path}")


def fix_mp_id_series(s: pd.Series, suffix: str = SUFFIX) -> tuple[pd.Series, int]:
    # 空/NaNはそのまま。末尾がsuffixでなければ付加。
    updated = 0

    def _fix(x):
        nonlocal updated
        if pd.isna(x):
            return x
        xs = str(x)
        xs_strip = xs.strip()
        if xs_strip == "" or xs_strip.lower() == "nan":
            return x  # そのまま
        if xs_strip.endswith(suffix):
            return x  # そのまま（余計な整形はしない）
        updated += 1
        return xs_strip + suffix  # 付加（前後の余計な空白は落とす）

    out = s.map(_fix)
    return out, updated


def main() -> int:
    args = parse_args()
    root = args.root.resolve()
    targets = find_targets(root)

    print(f"[INFO] root     : {root}")
    print(f"[INFO] targets  : {len(targets)} file(s)")
    print(f"[INFO] dry_run  : {args.dry_run}")
    print(f"[INFO] encoding : {args.encoding}")
    print(f"[INFO] sep      : {repr(args.sep)}")
    print(f"[INFO] mp_id suffix to ensure: {SUFFIX}")

    if not targets:
        print("[INFO] No material_summary.csv found under ./*/*/")
        return 0

    ok, fail = 0, 0
    total_mp_updates = 0

    for csv_path in targets:
        try:
            # 読み込み（余計なNA解釈を避けたいので keep_default_na=False）
            df = pd.read_csv(
                csv_path,
                encoding=args.encoding,
                sep=args.sep,
                dtype=object,
                keep_default_na=False,
            )

            # 必須列チェック
            if "path" not in df.columns:
                raise KeyError(f"'path' column not found in {csv_path}")
            if "mp_id" not in df.columns:
                raise KeyError(f"'mp_id' column not found in {csv_path}")

            # 変更内容の適用
            df["path"] = np.nan

            # dummy列を左端に（既存があれば作り直し）
            if "dummy" in df.columns:
                df = df.drop(columns=["dummy"])
            df.insert(0, "dummy", np.nan)

            df["mp_id"], n_upd = fix_mp_id_series(df["mp_id"], suffix=SUFFIX)
            total_mp_updates += n_upd

            if args.dry_run:
                print(f"[DRY] would backup+overwrite: {csv_path} (mp_id updates: {n_upd})")
                ok += 1
                continue

            # バックアップ
            bak = next_backup_path(csv_path)
            shutil.copy2(csv_path, bak)
            print(f"[BACKUP] {bak}")

            # 上書き保存
            df.to_csv(csv_path, index=False, encoding=args.encoding, sep=args.sep)
            print(f"[WRITE]  {csv_path} (mp_id updates: {n_upd})")
            ok += 1

        except Exception as e:
            fail += 1
            print(f"[ERROR] {csv_path}: {type(e).__name__}: {e}")

    print("\n[SUMMARY]")
    print(f"  ok files          : {ok}")
    print(f"  failed files      : {fail}")
    print(f"  total mp_id fixes : {total_mp_updates}" if args.dry_run else f"  total mp_id fixes : {total_mp_updates}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
