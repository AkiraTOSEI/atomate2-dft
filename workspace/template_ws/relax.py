#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Run VASP double-relax + static (MPGGADoubleRelaxStaticMaker) for a given mp_id,
then record the final (static) total energy and save the relaxed POSCAR.
- If the mp_id already exists in the JSON DB, the run is skipped (unless FORCE_RERUN=1).
"""

# ============================================================================
# 0) 事前環境クリーンアップ（jobflow/atomate2 import より前）  # noqa: E402
#    * PEP8 E402 を抑制するためこの行にのみ noqa を付与
#    * JOBFLOW/atomate2 が読む環境変数を「削除」してローカル実行へ誘導
# ============================================================================
import os  # noqa: E402

for var in ("JOBFLOW_JOB_STORE", "JOB_STORE", "JOBFLOW_CONFIG_FILE"):  # noqa: E402
    if var in os.environ:  # noqa: E402
        os.environ.pop(var)  # noqa: E402  # 空文字ではなく「削除」するのがポイント

# ============================================================================
# 1) 標準ライブラリ import
# ============================================================================
import sys
import argparse
import logging
import warnings
from pathlib import Path
from typing import Optional

# ============================================================================
# 2) サードパーティ import
#    * import 順序を整理（標準 → サードパーティ → ローカル）
# ============================================================================
from pymatgen.core import Structure
from atomate2.vasp.flows.mp import MPGGADoubleRelaxStaticMaker
from jobflow import run_locally, JobStore, SETTINGS
from maggma.stores import MemoryStore

# ============================================================================
# 3) ローカル import
# ============================================================================
from dft_db import record_static_energy_to_db, record_exists


# ============================================================================
# 4) ノイズ警告の抑制（必要最低限）
#    * EncodingWarning（Py3.10+）に互換レイヤー
#    * jobflow ローカルマネージャの詳細ログを抑制
# ============================================================================
try:
    from warnings import EncodingWarning  # py>=3.10
except Exception:  # py<3.10
    class EncodingWarning(UserWarning):
        pass

warnings.filterwarnings("ignore", category=EncodingWarning)
warnings.filterwarnings("ignore", message="Using UFloat objects with std_dev==0")
logging.getLogger("jobflow.managers.local").setLevel(logging.ERROR)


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
# 6) ユーティリティ
# ============================================================================
def parse_args() -> argparse.Namespace:
    """CLI 引数を解析するだけ（副作用なし）。"""
    parser = argparse.ArgumentParser(
        description="Run VASP relaxation using POSCAR from mp-ID file."
    )
    parser.add_argument("mp_id", type=str, help="Materials Project ID (e.g., mp-13)")
    return parser.parse_args()


def load_structure_from_poscar(mp_id: str) -> Structure:
    """poscars/{mp_id}.vasp を読み込む。無ければ明示的に例外。"""
    poscar_file = POSCAR_INPUT_DIR / f"{mp_id}.vasp"
    if not poscar_file.exists():
        raise FileNotFoundError(
            f"❌ POSCARファイルが見つかりません: {poscar_file}\n"
            f"まず download_poscar.py を使って構造をダウンロードしてください。"
        )
    return Structure.from_file(str(poscar_file))


def should_skip(mp_id: str) -> bool:
    """DBに mp_id があればスキップ。FORCE_RERUN=1 で強制実行。"""
    if DB_PATH is None:
        return False
    return record_exists(mp_id, DB_PATH) and os.getenv("FORCE_RERUN", "0") != "1"



# ============================================================================
# 7) メイン処理
#    手順:
#      a) 引数取得 / 事前スキップ判定
#      b) 構造ロード
#      c) フロー生成
#      d) Mongo不要の JobStore でローカル実行
#      e) static の vasprun からエネルギー記録 & 緩和構造保存
# ============================================================================
def main() -> int:
    # デバッグ: 現在の JobStore 設定を可視化（元のロジックを維持）
    print("SETTINGS.JOB_STORE:", SETTINGS.JOB_STORE)

    args = parse_args()
    mp_id = args.mp_id

    ## a) 事前スキップ
    if should_skip(mp_id):
        print(f"[SKIP] {mp_id} は既に {DB_PATH} に記録済みのため、DFTをスキップします。")
        return 0

    # b) 構造ロード
    structure = load_structure_from_poscar(mp_id)
    print("Structure from MP:", structure)  # デバッグ出力（元のロジックを維持）

    # c) フロー生成（MPGGADoubleRelaxStaticMaker）
    flow = MPGGADoubleRelaxStaticMaker().make(structure)

    # d) Mongo不要の JobStore を用いてローカル実行
    docs_store = MemoryStore()  # 永続化したければ JSONStore 等に差し替え
    store = JobStore(docs_store=docs_store)

    root_dir = Path(f"{mp_id}_relaxation").resolve()
    run_locally(
        flow,
        store=store,
        create_folders=True,  # job_000001 などを先に切る
        root_dir=root_dir,
    )

    # e) static の vasprun から DB 記録 & 緩和構造保存
    # 提案材料は、保存しない。
    if mp_id.startswith("mp-") or mp_id.startswith("agm") :
        if DB_PATH is None:
            raise RuntimeError("SMOACS_DFT_DB_PATH is not set. Configure it in config.sh.")
        record_static_energy_to_db(
            mp_id,
            db_path=DB_PATH,
            relax_root=Path.cwd(),
            save_poscar_dir=RELAXED_POSCAR_DIR,
        )

    return 0


# ============================================================================
# 8) エントリポイント
# ============================================================================
if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # 例外は見やすく1行で出す（ジョブ監視時の可読性向上）
        print(f"[ERROR] {type(exc).__name__}: {exc}")
        raise
