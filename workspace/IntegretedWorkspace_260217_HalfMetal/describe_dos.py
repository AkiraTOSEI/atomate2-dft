from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read NSCF/*/result_one_material.json (status=ok), parse DOSCAR(.gz), "
            "and write DOS PDFs."
        )
    )
    parser.add_argument(
        "--nscf-root",
        type=Path,
        default=Path("NSCF"),
        help="NSCF root directory (default: NSCF)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory for PDFs (default: <nscf-root>/DOS)",
    )
    parser.add_argument(
        "--proposal",
        type=str,
        default=None,
        help="If set, process only this proposal_name directory.",
    )
    parser.add_argument(
        "--xmin",
        type=float,
        default=-4.0,
        help="Lower x limit in eV for E - Efermi (default: -4)",
    )
    parser.add_argument(
        "--xmax",
        type=float,
        default=4.0,
        help="Upper x limit in eV for E - Efermi (default: 4)",
    )
    return parser.parse_args()


def sanitize_name(name: str) -> str:
    sanitized = re.sub(r"[^0-9A-Za-z._-]+", "_", name)
    sanitized = sanitized.strip("._")
    return sanitized or "unknown"


def _read_text_maybe_gz(path: Path) -> str:
    if path.suffix == ".gz":
        with gzip.open(path, mode="rt", encoding="utf-8") as fh:
            return fh.read()
    return path.read_text(encoding="utf-8")


def _parse_doscar_total_spin(doscar_path: Path) -> tuple[float, list[float], list[float], list[float]]:
    text = _read_text_maybe_gz(doscar_path)
    lines = text.splitlines()
    if len(lines) < 6:
        raise ValueError(f"DOSCAR header is too short: {doscar_path}")

    meta = lines[5].split()
    if len(meta) < 4:
        raise ValueError(f"invalid DOSCAR header row: {doscar_path}")
    nedos = int(float(meta[2]))
    efermi = float(meta[3])

    energies: list[float] = []
    dos_up: list[float] = []
    dos_down: list[float] = []
    start = 6
    end = start + nedos
    if len(lines) < end:
        raise ValueError(
            f"DOSCAR is truncated (expected >= {end} lines, got {len(lines)}): {doscar_path}"
        )
    for idx in range(start, end):
        cols = lines[idx].split()
        if len(cols) < 3:
            raise ValueError(f"invalid DOS row at line {idx+1}: {doscar_path}")
        energies.append(float(cols[0]))
        dos_up.append(float(cols[1]))
        dos_down.append(float(cols[2]))
    return efermi, energies, dos_up, dos_down


def _resolve_job_dir_from_result(workspace_dir: Path, payload: dict[str, object]) -> Path:
    nscf_dir_raw = payload.get("nscf_dir")
    if isinstance(nscf_dir_raw, str) and nscf_dir_raw.strip():
        p = Path(nscf_dir_raw.strip())
        if p.exists():
            return p

    job_dirs = sorted(
        [p for p in workspace_dir.glob("job_*") if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not job_dirs:
        raise FileNotFoundError(f"no job_* directory found under {workspace_dir}")
    return job_dirs[0]


def _resolve_doscar_path(job_dir: Path) -> Path:
    for name in ("DOSCAR.gz", "DOSCAR"):
        p = job_dir / name
        if p.exists():
            return p
    raise FileNotFoundError(f"DOSCAR(.gz) not found in {job_dir}")


def _window_abs_max(
    energies_rel: list[float], dos_up: list[float], dos_down: list[float], xmin: float, xmax: float
) -> float:
    vals: list[float] = []
    for e, up, down in zip(energies_rel, dos_up, dos_down):
        if xmin <= e <= xmax:
            vals.append(abs(float(up)))
            vals.append(abs(float(down)))
    if not vals:
        return 1.0
    return max(max(vals), 1.0)


def write_combined_spin_dos_pdf(
    proposal_name: str,
    efermi: float,
    energies: list[float],
    dos_up: list[float],
    dos_down: list[float],
    output_pdf: Path,
    xmin: float,
    xmax: float,
) -> None:
    energies_rel = [e - efermi for e in energies]
    dos_down_neg = [-float(v) for v in dos_down]
    y_abs_max = _window_abs_max(energies_rel, dos_up, dos_down, xmin, xmax)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(energies_rel, dos_up, color="red", linewidth=2.5, label="Spin up")
    ax.plot(energies_rel, dos_down_neg, color="blue", linewidth=2.5, label="Spin down")
    ax.axvline(0.0, color="black", linestyle="--", linewidth=1.4)
    ax.axhline(0.0, color="black", linewidth=1.2)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(-y_abs_max, y_abs_max)
    ax.set_xlabel("Energy - Efermi (eV)", fontsize=20)
    ax.set_ylabel("DOS (states/eV)", fontsize=20)
    ax.set_title(proposal_name)
    ax.tick_params(axis="both", labelsize=17, width=1.6, length=6)
    for spine in ax.spines.values():
        spine.set_linewidth(1.6)
    ax.legend(loc="upper right", fontsize=17)
    ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(output_pdf, format="pdf")
    plt.close(fig)


def _iter_workspace_dirs(nscf_root: Path, proposal: str | None) -> list[Path]:
    if proposal is not None:
        ws = nscf_root / proposal
        return [ws] if ws.is_dir() else []
    return sorted([p for p in nscf_root.iterdir() if p.is_dir() and p.name != "DOS"])


def main() -> int:
    args = parse_args()
    nscf_root = args.nscf_root
    if not nscf_root.is_dir():
        raise FileNotFoundError(f"NSCF root not found: {nscf_root}")

    output_dir = args.output_dir or (nscf_root / "DOS")
    output_dir.mkdir(parents=True, exist_ok=True)

    workspaces = _iter_workspace_dirs(nscf_root=nscf_root, proposal=args.proposal)
    if args.proposal is not None and not workspaces:
        raise FileNotFoundError(f"proposal not found under {nscf_root}: {args.proposal}")

    total = 0
    ok_rows = 0
    plotted = 0
    for ws in workspaces:
        total += 1
        result_json = ws / "result_one_material.json"
        if not result_json.is_file():
            print(f"[skip] missing result JSON: {result_json}", flush=True)
            continue

        payload = json.loads(result_json.read_text(encoding="utf-8"))
        if payload.get("status") != "ok":
            print(f"[skip] status is not ok: {ws.name}", flush=True)
            continue
        ok_rows += 1

        proposal_name = str(payload.get("proposal_name") or ws.name)
        try:
            job_dir = _resolve_job_dir_from_result(ws, payload)
            doscar_path = _resolve_doscar_path(job_dir)
            efermi, energies, dos_up, dos_down = _parse_doscar_total_spin(doscar_path)
            out_pdf = output_dir / f"{sanitize_name(proposal_name)}.pdf"
            write_combined_spin_dos_pdf(
                proposal_name=proposal_name,
                efermi=efermi,
                energies=energies,
                dos_up=dos_up,
                dos_down=dos_down,
                output_pdf=out_pdf,
                xmin=args.xmin,
                xmax=args.xmax,
            )
            plotted += 1
            print(f"[ok] {proposal_name} -> {out_pdf}", flush=True)
        except Exception as exc:
            print(f"[failed] {proposal_name}: {type(exc).__name__}: {exc}", flush=True)

    print(
        f"[done] workspaces={total} status_ok={ok_rows} plotted={plotted} output_dir={output_dir}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
