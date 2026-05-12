
import os
from dft_db import record_exists
from pathlib import Path
import argparse
from typing import Optional

"""

以下に繋げるためのファイルを作成する

# should_skip.pyを使い、すでに計算済みのファイルが存在するか確認. 存在するなら1を返し、計算を続行するなら0を返す
SKIP_FILE="skip_files/${MP_ID}.skip"
if [ -f "$SKIP_FILE" ]; then
  echo "❌ Skip file found: $SKIP_FILE. Skipping job submission."
  exit 0
fi
"""

# ============================================================================
# 5) 定数（絶対パスは定数化 / PEP8: UPPER_SNAKE_CASE）
# ============================================================================
def env_path(name: str) -> Optional[Path]:
    value = os.getenv(name)
    return Path(value).expanduser() if value else None


DB_PATH = env_path("SMOACS_DFT_DB_PATH")
RELAXED_POSCAR_DIR = env_path("SMOACS_DFT_RELAXED_DIR")
POSCAR_INPUT_DIR = Path("poscars")  # 入力 POSCAR 置き場（相対）


# ============================================================================
def parse_args() -> argparse.Namespace:
    """CLI 引数を解析するだけ（副作用なし）。"""
    parser = argparse.ArgumentParser(
        description="Run VASP relaxation using POSCAR from mp-ID file."
    )
    parser.add_argument("mp_id", type=str, help="Materials Project ID (e.g., mp-13)")
    return parser.parse_args()


def should_skip(mp_id: str) -> bool:
    """DBに mp_id があればスキップ。FORCE_RERUN=1 で強制実行。"""
    if DB_PATH is None:
        print("SMOACS_DFT_DB_PATH is not set; skip check is disabled.")
        return False
    return record_exists(mp_id, DB_PATH) and os.getenv("FORCE_RERUN", "0") != "1"


def main():

    args = parse_args()
    mp_id = args.mp_id
    print(f"Processing Materials Project ID: {mp_id}")

    # a) 事前スキップ
    if should_skip(mp_id):
        print(f"[SKIP] {mp_id} は既に {DB_PATH} に記録済みのため、DFTをスキップします。")
        # スキップファイルを作成
        skip_file = Path(f"skip_files/{mp_id}.skip")
        skip_file.parent.mkdir(parents=True, exist_ok=True)
        skip_file.touch()
        print(f"スキップファイルを作成しました: {skip_file}")
        return 0
    print(f"[RUN] {mp_id} のDFT計算を開始します。")


if __name__ == "__main__":
    main()

    
