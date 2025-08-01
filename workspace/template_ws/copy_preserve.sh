#!/usr/bin/env bash
# Copy selected VASP files two levels below the current dir,
# preserving the directory structure under the target.
set -euo pipefail

# デフォルトのコピー先（第一引数で上書き可）
TARGET="${1:-../../main_results/hoge}"

# 先に作っておく
mkdir -p "$TARGET"

# グロブの未マッチを無視（未マッチパターンがそのまま文字列として渡らないように）
shopt -s nullglob

# 対象ファイルを配列に収集（現在地から2階層下）
files=( ./*/*/vasprun.xml.gz ./*/*/CONTCAR.gz ./*/*/POSCAR.gz ./*/*/OUTCAR.gz)

if ((${#files[@]} == 0)); then
  echo "No matching files found under ./*/*/ for {vasprun,CONTCAR,POSCAR}.xml.gz" >&2
  exit 1
fi

# ディレクトリ構造を保ったままコピー (-R/--relative)
rsync -av -R "${files[@]}" "$TARGET/"

echo "Done. Copied ${#files[@]} files to: $TARGET"

