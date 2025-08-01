import json, os, tempfile, fcntl
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
from pymatgen.io.vasp.outputs import Vasprun


DB_DEFAULT = Path("/home/afujii/coding/atomate_dft/data/DFT_result.json")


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
    except Exception:
        # 壊れていた場合に備え、読み取り失敗でも空扱い（必要ならバックアップ運用を）
        pass
    return {}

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

def _is_recordable_id(material_id: str) -> bool:
    """DBに記録してよいIDか判定（mp- または agm- で始まる）"""
    if not material_id:
        return False
    mid = material_id.strip().lower()
    return mid.startswith("mp-") or mid.startswith("agm")

def record_static_energy_to_db(
    mp_id: str,
    db_path: Path = DB_DEFAULT,
    relax_root: Optional[Path] = None,
    save_poscar_dir: Optional[Path] = None,   # ← 追加
) -> Dict[str, Any]:
    

    if not _is_recordable_id(mp_id):
        print(f"[DB] skip: '{mp_id}' does not start with 'mp-' or 'agm-'. No DB write.")
        return None
    
    vasprun_path = _latest_vasprun_in_relax(mp_id, relax_root=relax_root)
    v = Vasprun(str(vasprun_path), parse_dos=False, parse_projected_eigen=False, parse_potcar_file=False)

    total_Energy = float(v.final_energy)
    formula = v.final_structure.composition.reduced_formula

    # ここで static であることをログしたい場合
    ibrion = v.incar.get("IBRION", None); nsw = v.incar.get("NSW", None)
    print(f"[pick] {vasprun_path} (IBRION={ibrion}, NSW={nsw})")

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
