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
from pymatgen.io.vasp.sets import MPStaticSet
from atomate2.vasp.flows.mp import MPGGADoubleRelaxStaticMaker
from atomate2.vasp.jobs.mp import MPGGAStaticMaker
#from atomate2.vasp.jobs.core import NonSCFMaker
#from atomate2.vasp.powerups import update_vasp_custodian_handlers
#from atomate2.vasp.powerups import update_user_potcar_functional
#from custodian.vasp.handlers import VaspErrorHandler
#from atomate2.vasp.flows.core import BandStructureMaker, RelaxBandStructureMaker
#from atomate2.vasp.flows.mp import MPGGADoubleRelaxMaker
#from atomate2.vasp.jobs.mp import MPGGAStaticMaker
#from atomate2.vasp.jobs.core import NonSCFMaker
#from atomate2.vasp.sets.core import NonSCFSetGenerator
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


def make_bandgap_static_maker() -> MPGGAStaticMaker:
    """Build a static maker compatible with atomate2 0.0.x and 0.1.x."""
    user_incar_settings = {"NEDOS": 2001}
    try:
        from atomate2.vasp.sets.mp import MPGGAStaticSetGenerator

        input_set_generator = MPGGAStaticSetGenerator(
            user_incar_settings=user_incar_settings,
        )
    except ModuleNotFoundError:
        input_set_generator = MPStaticSet(
            force_gamma=True,
            auto_metal_kpoints=True,
            inherit_incar=False,
            user_incar_settings=user_incar_settings,
        )

    return MPGGAStaticMaker(input_set_generator=input_set_generator)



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
    
    # b) 構造ロード
    structure = load_structure_from_poscar(mp_id)
    print("Structure from MP:", structure)  # デバッグ出力（元のロジックを維持）

    """旧バンドギャップ計算コード """

    # c) フロー生成（final static のみ NEDOS=2001）
    static_maker = make_bandgap_static_maker()
    flow = MPGGADoubleRelaxStaticMaker(static_maker=static_maker).make(structure)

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
    """MatterGen再現用"""
    """
    # ここがポイント：
    # - relax 部分を MPGGADoubleRelaxMaker（MP の GGA relax）
    # - band 部分の static を MPGGAStaticMaker（MP の GGA static）
    relax_bs_maker = RelaxBandStructureMaker(
        relax_maker=MPGGADoubleRelaxMaker(),
        band_structure_maker=BandStructureMaker(
            static_maker=MPGGAStaticMaker(),
            bs_maker=NonSCFMaker(
                input_set_generator=NonSCFSetGenerator(
                    inherit_incar=["ENCUT", "PREC", "ISPIN", "GGA", "LASPH", "LREAL"],
                    auto_ispin=False,   # ISPIN は前計算の値をそのまま使う
                ),
            ),
        ),
    )

    flow = relax_bs_maker.make(structure)
    flow = update_user_potcar_functional(flow, "PBE_54_W_HASH")
    
    # --- ここから NBANDS(auto_nbands) 回避のための追記 ---

    # 2. ここで「auto_nbands」だけ custodian 側で無視させる
    #    - VaspErrorHandler が扱う全エラーキーを取得
    subset = list(VaspErrorHandler.error_msgs.keys())

    #    - auto_nbands があれば削除（無いバージョンでも安全）
    if "auto_nbands" in subset:
        subset.remove("auto_nbands")

    #    - auto_nbands を除いた VaspErrorHandler を定義
    nonscf_handlers = (VaspErrorHandler(errors_subset_to_catch=subset),)

    # 3. フロー全体の VASP ジョブに対して、このハンドラを上書き
    #    ※ class_filter を指定すると手元の atomate2 ではバグるので未指定にする
    flow = update_vasp_custodian_handlers(
        flow,
        custom_handlers=nonscf_handlers,
        # class_filter は渡さない：全 Vasp ジョブの VaspErrorHandler を差し替える
    )

    # 4. あとは以前と同じように run_locally
    docs_store = MemoryStore()
    store = JobStore(docs_store=docs_store)

    root_dir = Path(f"{mp_id}_relax_bs").resolve()
    run_locally(
        flow,
        store=store,
        create_folders=True,
        root_dir=root_dir,
    )
    """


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
