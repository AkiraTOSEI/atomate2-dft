import json, os, tempfile, fcntl, shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from pymatgen.io.vasp.outputs import Vasprun
from atomate2.vasp.flows.mp import MPGGADoubleRelaxStaticMaker
import re
from typing import Dict, Any
from pymatgen.io.vasp.inputs import VaspInput, Incar, Potcar
from pymatgen.core import Structure


DB_DEFAULT = Path("/home/afujii/coding/atomate_dft/data/DFT_result.json")
CORRUPT_BACKUP_KEEP = 3


class _InterProcessFileLock:
    """Advisory lock using fcntl.flock (Unix)."""
    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self._fh = None
    def __enter__(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.lock_path, "w")
        fcntl.flock(self._fh, fcntl.LOCK_EX)
        return self
    def __exit__(self, exc_type, exc, tb):
        try:
            fcntl.flock(self._fh, fcntl.LOCK_UN)
        finally:
            self._fh.close()

def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", delete=False, dir=str(path.parent), encoding="utf-8") as tf:
        json.dump(data, tf, ensure_ascii=False, indent=2)
        tmp_name = tf.name
    os.replace(tmp_name, path)  # atomic on POSIX


def _backup_corrupt_db(path: Path, keep: int = CORRUPT_BACKUP_KEEP) -> Optional[Path]:
    """Backup a potentially corrupted DB file and prune old backups."""
    if not path.exists():
        return None

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = path.with_name(f"{path.name}.corrupt.{timestamp}")
    shutil.copy2(path, backup_path)

    backups = sorted(
        path.parent.glob(f"{path.name}.corrupt.*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in backups[keep:]:
        try:
            old.unlink()
        except OSError:
            pass

    return backup_path


def _load_db(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        # 設計：{material_id: record} を前提
        if isinstance(data, dict):
            return data
        # もし配列で保存されていた場合は互換対応
        if isinstance(data, list):
            return {rec["material_id"]: rec for rec in data if "material_id" in rec}
        raise ValueError(f"Unsupported DB format type: {type(data).__name__}")
    except Exception as exc:
        backup_path = None
        try:
            backup_path = _backup_corrupt_db(path)
        except Exception:
            backup_path = None

        backup_note = f" Backup saved to: {backup_path}" if backup_path else ""
        raise RuntimeError(
            f"Failed to load DB: {path}.{backup_note} "
            f"Original error: {type(exc).__name__}: {exc}"
        ) from exc

def _update_db(path: Path, record: Dict[str, Any]) -> None:
    lock = _InterProcessFileLock(path.with_suffix(path.suffix + ".lock"))
    with lock:
        db = _load_db(path)
        db[record["material_id"]] = record
        _atomic_write_json(path, db)

def _is_static_vasprun(path: Path) -> bool:
    v = Vasprun(str(path), parse_dos=False, parse_projected_eigen=False, parse_potcar_file=False)
    ibrion = v.incar.get("IBRION", None)
    nsw = v.incar.get("NSW", None)
    return (ibrion == -1) or (nsw == 0)

def _latest_vasprun_in_relax(mp_id: str, relax_root: Optional[Path] = None) -> Path:
    base = (relax_root or Path.cwd()) / f"{mp_id}_relaxation"
    cands = list(base.glob("*/vasprun.xml.gz"))
    if not cands:
        base = (relax_root or Path.cwd()) / f"{mp_id}_relax_bs"
        cands = list(base.glob("*/vasprun.xml.gz"))
        if not cands:
            raise FileNotFoundError(f"vasprun not found under {base}/*/")

    # static（IBRION=-1 または NSW=0）のみを対象
    static_cands = []
    for p in cands:
        try:
            if _is_static_vasprun(p):
                static_cands.append(p)
        except Exception:
            # 壊れた/未完の vasprun は無視
            pass

    if not static_cands:
        raise FileNotFoundError(
            f"static vasprun not found under {base}/*/ (no IBRION=-1 or NSW=0)."
        )

    # static 候補が複数あれば更新時刻が最新のもの
    return sorted(static_cands, key=lambda x: x.stat().st_mtime, reverse=True)[0]


def _energy_and_formula(vasprun_path: Path) -> Tuple[float, str]:
    v = Vasprun(
        filename=str(vasprun_path),
        parse_dos=False,
        parse_projected_eigen=False,
        parse_potcar_file=False,
    )
    e = float(v.final_energy)
    formula = v.final_structure.composition.reduced_formula
    return e, formula


def extract_params_from_vasp_input(vasp_input: VaspInput) -> Dict[str, Any]:
    """
    VaspInput (vasp_input.incar, vasp_input.potcar) から
    Materials Project 互換の params を返す関数。

    Args:
        vasp_input (VaspInput): Pymatgen VaspInput

    Returns:
        dict: {"run_type": str, "is_hubbard": bool, "hubbards": dict}
    """
    incar: Incar = vasp_input.incar
    potcar: Potcar = vasp_input.potcar

    # --- POTCAR のシンボル順を抽出 ---
    raw_symbols = potcar.symbols  # e.g. ["Li_sv", "Fe_pv", "O"]
    elems = [re.match(r"^[A-Z][a-z]?", s).group(0) for s in raw_symbols]

    # --- run_type 判定 ---
    if incar.get("METAGGA") not in (None, "None"):
        run_type = str(incar.get("METAGGA"))
    elif incar.get("LHFCALC", False):
        run_type = "HYB"
    else:
        ldau = bool(incar.get("LDAU", False))
        ldauu = incar.get("LDAUU", [])
        # 配列に直す
        if isinstance(ldauu, str):
            ldauu = [float(x) for x in ldauu.split()]
        has_positive_u = any(float(u) > 0 for u in ldauu)
        run_type = "GGA+U" if (ldau and has_positive_u) else "GGA"

    # --- Hubbard 辞書作成 ---
    is_hubbard = bool(incar.get("LDAU", False))
    hubbards: Dict[str, float] = {}
    if is_hubbard:
        ldaul = incar.get("LDAUL", [])
        ldauu = incar.get("LDAUU", [])
        # 文字列ならリスト化
        if isinstance(ldaul, str):
            ldaul = [int(x) for x in ldaul.split()]
        if isinstance(ldauu, str):
            ldauu = [float(x) for x in ldauu.split()]
        # 長さを POTCAR の元素数に合わせる
        n = len(elems)
        if len(ldaul) < n: ldaul += [-1] * (n - len(ldaul))
        if len(ldauu) < n: ldauu += [0.0] * (n - len(ldauu))

        for el, lval, uval in zip(elems, ldaul, ldauu):
            if int(lval) >= 0 and float(uval) > 0.0:
                hubbards[el] = float(uval)

    return {
        "run_type": run_type,
        "is_hubbard": is_hubbard,
        "hubbards": hubbards,
    }

import glob

def record_static_energy_to_db(
    mp_id: str,
    db_path: Path = DB_DEFAULT,
    relax_root: Optional[Path] = None,
    save_poscar_dir: Optional[Path] = None,   # ← 追加
) -> Dict[str, Any]:
    
    flow_maker = MPGGADoubleRelaxStaticMaker()
    static_maker = flow_maker.static_maker
    gen = static_maker.input_set_generator  # VaspInputGenerator
    
    try:
        vasprun_path = _latest_vasprun_in_relax(mp_id, relax_root=relax_root)
        
    except FileNotFoundError:
        # 計算結果が見つからない、つまり計算が収束しなかった等で失敗した場合は、ダミー値を登録する
        poscar_path = glob.glob(str(Path(relax_root)/f"{mp_id}_relaxation/*/POSCAR"))[-1]
        structure = Structure.from_file(poscar_path)
        vasp_input = gen.get_input_set(structure)
        run_parmas = extract_params_from_vasp_input(vasp_input)
        dummy_rec = {
            "material_id": mp_id,
            "formula": structure.reduced_formula,
            "total_Energy": 999.9,
            "run_type": run_parmas["run_type"],
            "is_hubbard": run_parmas["is_hubbard"],
            "hubbards": run_parmas["hubbards"],
        }
        _update_db(Path(db_path), dummy_rec)
        raise RuntimeError(f"vasprun not found for {mp_id}, recorded dummy values.")
    
    v = Vasprun(str(vasprun_path), parse_dos=False, parse_projected_eigen=False, parse_potcar_file=False)

    total_Energy = float(v.final_energy)
    formula = v.final_structure.composition.reduced_formula

    # ここで static であることをログしたい場合
    ibrion = v.incar.get("IBRION", None); nsw = v.incar.get("NSW", None)
    print(f"[pick] {vasprun_path} (IBRION={ibrion}, NSW={nsw})")

    # poscarファイルから、ハバードパラメータを読み取る
    poscar_path = vasprun_path.parent / "POSCAR.gz"
    structure = Structure.from_file(poscar_path)
    vasp_input = gen.get_input_set(structure)
    run_parmas = extract_params_from_vasp_input(vasp_input)

    # POSCAR 保存（任意）
    if save_poscar_dir is not None:
        save_poscar_dir.mkdir(parents=True, exist_ok=True)
        out_path = save_poscar_dir / f"{mp_id}_dft_relaxed.vasp"
        v.final_structure.to(fmt="poscar", filename=str(out_path))
        print(f"[save] relaxed POSCAR -> {out_path}")

    rec = {
        "material_id": mp_id,
        "formula": formula,
        "total_Energy": total_Energy,
        "run_type": run_parmas["run_type"],
        "is_hubbard": run_parmas["is_hubbard"],
        "hubbards": run_parmas["hubbards"],
    }
    _update_db(Path(db_path), rec)
    return rec

def record_exists(mp_id: str, db_path: Path = DB_DEFAULT) -> bool:
    """material_id=mp_id のレコードがDBにあるかを返す。"""
    db = _load_db(Path(db_path))
    return mp_id in db

def get_record(mp_id: str, db_path: Path = DB_DEFAULT) -> Optional[Dict[str, Any]]:
    """存在すればレコード(dict)を返す。無ければ None。"""
    db = _load_db(Path(db_path))
    return db.get(mp_id)

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("mp_id", help="e.g., mp-1018134_relaxed")
    p.add_argument("--db", default=str(DB_DEFAULT))
    p.add_argument("--root", default=None, help="root dir that contains {mp_id}_relaxation")
    args = p.parse_args()
    rec = record_static_energy_to_db(args.mp_id, Path(args.db), Path(args.root) if args.root else None)
    print(json.dumps(rec, ensure_ascii=False, indent=2))
