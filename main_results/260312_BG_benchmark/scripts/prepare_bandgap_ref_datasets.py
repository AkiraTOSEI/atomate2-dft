from __future__ import annotations

import argparse
from pathlib import Path

try:
    from .bandgap_ref_utils import case_subdir_name, default_target_count
    from .prepare_mattergen_ref import prepare_mattergen_reference
    from .prepare_megnet_ref import prepare_megnet_reference
except ImportError:
    from bandgap_ref_utils import case_subdir_name, default_target_count
    from prepare_mattergen_ref import prepare_mattergen_reference
    from prepare_megnet_ref import prepare_megnet_reference


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        choices=("mattergen", "megnet", "all"),
        required=True,
    )
    parser.add_argument("--mode", choices=("smoke", "full"), required=True)
    parser.add_argument("--download-if-missing", action="store_true")
    parser.add_argument("--target-count", type=int, default=None)
    parser.add_argument("--work-dir", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--mattergen-repo-dir", type=Path, default=None)
    parser.add_argument(
        "--template-mode",
        choices=("copy", "symlink", "skip"),
        default="copy",
    )
    parser.add_argument("--subdir-suffix", type=str, default="")
    parser.add_argument(
        "--megnet-article-id",
        type=int,
        default=7451351,
    )
    parser.add_argument("--megnet-download-url-override", type=str, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    work_dir = args.work_dir.resolve()
    mattergen_repo_dir = (
        args.mattergen_repo_dir.resolve()
        if args.mattergen_repo_dir is not None
        else work_dir / "external" / "mattergen"
    )
    target_count = args.target_count or default_target_count(args.mode)
    template_source = work_dir / "template_ws"
    results = []

    if args.dataset in {"mattergen", "all"}:
        results.append(
            prepare_mattergen_reference(
                repo_dir=mattergen_repo_dir,
                dataset_workspace=work_dir / "mattergen_ref",
                mode=args.mode,
                template_source=template_source,
                template_mode=args.template_mode,
                download_if_missing=args.download_if_missing,
                target_count=target_count,
                subdir_name=case_subdir_name(
                    "mattergen_mp20",
                    args.mode,
                    args.subdir_suffix,
                ),
            )
        )

    if args.dataset in {"megnet", "all"}:
        results.append(
            prepare_megnet_reference(
                raw_dir=work_dir / "raw_megnet",
                dataset_workspace=work_dir / "megnet_ref",
                mode=args.mode,
                template_source=template_source,
                template_mode=args.template_mode,
                download_if_missing=args.download_if_missing,
                target_count=target_count,
                subdir_name=case_subdir_name(
                    "megnet_mp2018_6_1",
                    args.mode,
                    args.subdir_suffix,
                ),
                article_id=args.megnet_article_id,
                download_url_override=args.megnet_download_url_override,
            )
        )

    for result in results:
        print(result)


if __name__ == "__main__":
    main()
