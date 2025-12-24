#!/bin/bash
set -euo pipefail
shopt -s nullglob

usage() {
  cat <<'EOF'
Usage:
  setup_bandgap_workspaces_and_submit_jobs.sh [options]

Options:
  -p, --poscars-root PATH    入力ルート (default: ./proposed_poscars_bandgap)
  -e, --experiment NAME      experiment 名 (optional)
  -w, --workspace-dir PATH   作業ディレクトリのベース (default: test, empty -> current)
  -t, --template-dir PATH    テンプレートディレクトリ (default: ./template_ws)
      --dry-run              submit を行わず、作業ディレクトリ作成のみ
  -h, --help                 このヘルプを表示

Examples:
  # dry-run（デフォルトの test 配下に作成）:
  ./setup_bandgap_workspaces_and_submit_jobs.sh --experiment exp1 --dry-run
  => ./test/exp1/ws__<name>

  # 実行（workspace_dir を空にしてカレント配下に作成し、投入まで行う）:
  ./setup_bandgap_workspaces_and_submit_jobs.sh --experiment exp1 --workspace-dir ""
  => ./exp1/ws__<name> を作成し submit を実行

  # 入力ルート変更:
  ./setup_bandgap_workspaces_and_submit_jobs.sh -p ./my_poscars -e exp2 -w ""

  # テンプレートディレクトリ変更:
  ./setup_bandgap_workspaces_and_submit_jobs.sh -t ../template_ws -e exp1 --dry-run
EOF
}

die() {
  echo "Error: $*" >&2
  exit 1
}

process_input_dir() {
  local current_input_dir="$1"
  local experiment_name="$2"
  local vasp_files=()
  local workspace_base=""
  local workspace_root=""

  vasp_files=("${current_input_dir}"/*.vasp)
  if [ ${#vasp_files[@]} -eq 0 ]; then
    return 1
  fi

  if [ -z "$workspace_dir" ]; then
    workspace_base="."
  else
    workspace_base="$workspace_dir"
  fi

  if [ -n "$experiment_name" ]; then
    workspace_root="${workspace_base}/${experiment_name}"
  else
    workspace_root="${workspace_base}"
  fi

  mkdir -p "$workspace_root"

  for vasp_file in "${vasp_files[@]}"; do
    subdir_name="$(basename "$vasp_file" .vasp)"
    workspace_path="${workspace_root}/ws__${subdir_name}"

    echo "Processing input: $vasp_file"
    stage="$(mktemp -d "${workspace_path}.staging.XXXX")"

    mkdir -p "$stage/poscars" "$stage/logs"
    echo "  Created directory: $workspace_path"
    echo "  Created directory: ${workspace_path}/poscars"

    cp "$vasp_file" "$stage/poscars/"
    echo "  Copied file to ${stage}/poscars/$(basename "$vasp_file")"

    rsync -a "$template_dir"/ "$stage"/
    chmod +x "$stage"/*.sh 2>/dev/null || true
    echo "  Staged template files into $stage/"

    if mv -T "$stage" "$workspace_path" 2>/dev/null; then
      :
    else
      rm -rf "$workspace_path"
      mv "$stage" "$workspace_path"
    fi
    echo "  Activated workspace: $workspace_path"

    date +"%F %T %z" > "$workspace_path/.READY"
    echo "  Marked ready: $workspace_path/.READY"

    if [ "$dry_run" -eq 1 ]; then
      echo "  DRY RUN: skip submit for $workspace_path"
    else
      echo "  Entering $workspace_path and running submit_all_jobs_bandgap.sh..."
      (
        cd "$workspace_path" && ./submit_all_jobs_bandgap.sh
      )
    fi

    echo "  Completed processing $subdir_name"
    echo "----------------------------------------"
  done

  return 0
}

poscars_root="./proposed_poscars_bandgap"
experiment=""
workspace_dir="test"
template_dir="./template_ws"
dry_run=0

while [ $# -gt 0 ]; do
  case "$1" in
    -p|--poscars-root)
      [ $# -ge 2 ] || die "Missing value for $1"
      poscars_root="$2"
      shift 2
      ;;
    -e|--experiment)
      [ $# -ge 2 ] || die "Missing value for $1"
      experiment="$2"
      shift 2
      ;;
    -w|--workspace-dir)
      [ $# -ge 2 ] || die "Missing value for $1"
      workspace_dir="$2"
      shift 2
      ;;
    -t|--template-dir)
      [ $# -ge 2 ] || die "Missing value for $1"
      template_dir="$2"
      shift 2
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
done

if [ -n "$experiment" ]; then
  input_dir="${poscars_root}/${experiment}"
else
  input_dir="${poscars_root}"
fi

[ -d "$input_dir" ] || die "Input directory not found: $input_dir"
[ -d "$template_dir" ] || die "template directory not found: $template_dir"

if ! process_input_dir "$input_dir" "$experiment"; then
  if [ -n "$experiment" ]; then
    die "No .vasp files found in: $input_dir"
  fi

  processed_any=0
  for subdir in "$poscars_root"/*/; do
    [ -d "$subdir" ] || continue
    subdir_name="$(basename "$subdir")"
    if process_input_dir "${subdir%/}" "$subdir_name"; then
      processed_any=1
    fi
  done

  if [ "$processed_any" -eq 0 ]; then
    die "No .vasp files found in: $poscars_root or its subdirectories"
  fi
fi

echo "All inputs processed successfully!"
