#!/bin/bash

###############################################################################
# submit_all_jobs.sh
#
# 📘 Description:
#   Submit a series of VASP calculations (relaxation, static, etc.) to an HPC cluster.
#   This script reads a list of mp-ids from a CSV file and submits a job for each.
#
# 🧩 Script Relationships & Responsibilities:
#
#   - submit_all_jobs.sh
#       └─ 呼び出し元。material_summary.csv を読み、各 mp-id に対して submit_job.sh を呼ぶ。
#
#   - submit_job.sh
#       └─ 1つの mp-id に対して構造をダウンロード（download_poscar.py）し、qsub でジョブを投入。
#            ├─ モード relax        → run_vasp.sh を1回
#            └─ モード relax_static → run_vasp.sh を2回（relaxとstaticを別ジョブで）
#
#   - run_vasp.sh
#       └─ 実際にジョブノードで動くPBSスクリプト。以下のように動作分岐する：
#            ├─ CAL_MODE=relax      → relax.py を実行（構造最適化）
#            ├─ CAL_MODE=static     → static.py を実行（固定構造でSC計算）
#            └─ その他              → エラー終了
#
#   - relax.py
#       └─ 既に保存された構造（${MP_ID}_POSCAR.vasp）を使って構造緩和計算をセットアップ・実行。
#
#   - static.py
#       └─ relax後の構造を用い、再度静的（SCF）計算を行う。
#
# 🧪 Usage (Dry run):
#   bash submit_all_jobs.sh  # echoだけ出して確認したいときはbreak付きで
#
# 🚀 Usage (Full run):
#   bash submit_all_jobs.sh  # breakを外せば全ジョブ実行
#
# 📄 Assumes:
#   - ./poscar/material_summary.csv に mp-id が3列目に書かれている
#   - download_poscar.py により POSCAR が取得できる
#   - PBS 環境で qsub が使える（ログは logs/${MP_ID}.log）
###############################################################################



# CSVファイルのパス
workspace_dir="$(pwd -P)"          # ← $(...) が必須。-Pで物理パス
echo "  Activated workspace: $workspace_dir"
CSV_FILE="$workspace_dir/poscars/material_summary.csv"
if [ -f "./config.sh" ]; then
  . ./config.sh
fi
JOB_USER="${USER:?USER is not set}"

# 今流れているジョブの確認
echo "Getting initial job IDs..."
qstat -u "$JOB_USER" | grep "$JOB_USER" | awk '{print $1}' | cut -d'.' -f1 > initial_jobs.txt
echo "Initial job IDs saved to initial_jobs.txt:"
cat initial_jobs.txt

# 実行モード（relax, static, relax_static など）
CAL_MODE="relax"
# ヘッダーをスキップし、3列目（mp_id）を取り出して1行ずつ処理
tail -n +2 "$CSV_FILE" | cut -d, -f3 | grep -v '^$' | while read -r mp_id; do
  echo "bash submit_job_bandgap.sh \"$mp_id\" \"$CAL_MODE\""
  bash submit_job_bandgap.sh "$mp_id" "$CAL_MODE"
  # break  # 🔒 1件だけで止める
done

# 流したジョブの確認をする
qstat -u "$JOB_USER" | grep "$JOB_USER" | awk '{print $1}' | cut -d'.' -f1 > current_jobs.txt
### Find newly submitted jobs
new_jobs=$(comm -23 <(sort current_jobs.txt) <(sort initial_jobs.txt))
echo "Newly submitted job IDs:"
echo "$new_jobs"
### Save new job IDs to file
echo "$new_jobs" > new_jobs.txt

# ジョブ完了後の後処理も PBS に任せる。
# nohup/disown だとログアウトや非対話実行環境で監視プロセスが落ちることがある。
dependency_ids="$(grep -v '^[[:space:]]*$' new_jobs.txt | paste -sd: -)"
if [ -n "$dependency_ids" ]; then
  echo "Submitting post-processing job after: $dependency_ids"
  qsub -W depend=afterany:"$dependency_ids" -N post_bandgap -j oe -o check_jobs.log ./check_jobs_completion_and_bandgap.sh
else
  echo "No new jobs submitted; running post-processing now."
  ./check_jobs_completion_and_bandgap.sh > check_jobs.log 2>&1
fi
