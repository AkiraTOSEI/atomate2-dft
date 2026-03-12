# plan_dos.md

## 1. 目的
- `proposed_half_metal_SCF_dir/*/` を入力に、static 結果を再利用した DOS 用 NSCF を実行する。
- NSCF の `DOSCAR.gz` から spin 別 `bandgap_up_eV` / `bandgap_down_eV` と `efermi_eV` を抽出する。
- `result_bg_magmom.csv` の magmom 列を join して `result_dos_bg_magmom.csv` を作る。

## 2. 制約（必須）
- ジョブ投入は `qsub` 前提（PBS）。
- `./template_ws/*` のファイル内容は変更しない。
- `setup_workspaces_and_submit_jobs.sh` のファイル内容は変更しない。
- 重い実行確認は必ず段階実行（`DRY_RUN=1`、`MAX_JOBS=1`）から始める。

## 3. 現状整理（実装前提）
- 実ディレクトリ名は `ws__half_metal`（`ws_half_metal` ではない）。
- `proposed_half_metal_SCF_dir/*/` は各提案材料ディレクトリ直下に `CHGCAR.gz`, `CONTCAR.gz`, `DOSCAR.gz`, `OUTCAR.gz`, `vasprun.xml.gz` などを持つ。
- `result_bg_magmom.csv` の `sample_dir` basename と `proposed_half_metal_SCF_dir` の basename は一致している（6件）。

## 4. 新規作成ファイル
- `setup_workspaces_and_submit_nscf_jobs.sh`
- `NSCF_TEMPLATE_RELAX.py`（または同等の雛形ファイル。最終的に workspace 内 `relax.py` として配置）
- `ws__half_metal/collect_nscf_results.py`
- （必要なら）`ws__half_metal/nscf_utils.py`（DOS 解析・json I/O 共通化用）

## 5. 実装方針（全体）
- 既存 `run_vasp.sh` の呼び出し仕様（`MP_ID`, `CAL_MODE=relax`）に合わせる。
- workspace ごとに `static_dir.txt` を置き、workspace 内 `relax.py` がそれを読んで NSCF を実行する。
- NSCF 後に workspace 内へ `result_one_material.json` を保存する。
- 集計スクリプトは `result_one_material.json` を読み、`result_bg_magmom.csv` と proposal 名で join して最終 CSV を作る。

## 6. ファイル別詳細計画

### 6.1 `setup_workspaces_and_submit_nscf_jobs.sh`
#### 役割
- `proposed_half_metal_SCF_dir/*/` を走査し、材料ごとの `NSCF/<proposal_name>/` を作成して `qsub` する。

#### 入力
- 環境変数:
  - `DRY_RUN`（`1` なら submit せず表示のみ）
  - `MAX_JOBS`（最初の N 件だけ処理）
  - `NSCF_ROOT`（省略時 `./NSCF`）
  - `INPUT_ROOT`（省略時 `./proposed_half_metal_SCF_dir`）

#### 処理
1. 前提チェック（`INPUT_ROOT`, `template_ws/run_vasp.sh` など）。
2. `INPUT_ROOT/*/` を proposal 名順で列挙。
3. 各 proposal について:
   - `NSCF/<proposal_name>/` を作成（再実行時は上書き方針を明示）。
   - `template_ws/run_vasp.sh` をコピー（内容は変更しない）。
   - workspace 用 `relax.py` を配置。
   - `static_dir.txt` に入力 static dir を保存。
   - `logs/` を作成。
   - `qsub -v MP_ID=<proposal_name>,CAL_MODE=relax -N nscf_<short_name> -o logs/<proposal_name>.log run_vasp.sh` を実行。
4. submit 結果を `NSCF/submit_summary.csv` に記録（proposal, workspace, job_id, status, message）。

#### 失敗時
- 入力 static dir 不正: `submit_summary.csv` に `skipped` 記録して次へ。
- `qsub` 失敗: `failed` 記録して次へ（全体は継続）。

### 6.2 workspace 内 `relax.py`（NSCF 専用）
#### 役割
- static 結果から NSCF(DOS) を 1 材料ぶん実行し、解析結果 JSON を出す。

#### 入力
- `MP_ID`（run_vasp.sh から渡る。ログ識別用）
- `static_dir.txt`（必須）

#### 処理
1. `static_dir.txt` を読む。
2. `CONTCAR(.gz)` 優先で構造読込（無ければ `POSCAR(.gz)`）。
3. `CHGCAR(.gz)` 存在確認（無ければ `status=skipped` で JSON 出力して終了）。
4. atomate2 NSCF フロー生成:
   - `NonSCFMaker` + `NonSCFSetGenerator(mode="uniform", ...)`
   - `ICHARG=11`, `ISMEAR=-5`, `ISPIN=2`, `NEDOS` を設定
   - `prev_dir`/コピー経由で static CHGCAR を使う
5. `run_locally(..., create_folders=True)` 実行。
6. 生成された最新 `job_*` を特定し、`DOSCAR -> DOSCAR.gz` を保証。
7. bandgap 計算:
   - `ws__half_metal/summarize_bg_magmom.py` と同一ロジック（`_compute_spin_bandgaps_from_doscar`, `_is_half_metal`）を再利用
8. `result_one_material.json` を保存（成功/失敗共通）。

#### `result_one_material.json` 例
```json
{
  "proposal_name": "Optimized_based_on_Sample-XXXX_relaxation",
  "static_dir": ".../proposed_half_metal_SCF_dir/...",
  "nscf_dir": ".../NSCF/.../job_....",
  "bandgap_up_eV": 0.0,
  "bandgap_down_eV": 0.73,
  "is_half_metal": true,
  "efermi_eV": 1.23,
  "n_atoms": 7,
  "status": "ok",
  "error_message": ""
}
```

#### 失敗時
- 解析失敗・ファイル欠損時も JSON を必ず書く。
- `status` は `ok` / `failed` / `skipped` を使い、`error_message` は短文化。

### 6.3 `ws__half_metal/collect_nscf_results.py`
#### 役割
- `NSCF/*/result_one_material.json` を収集し、`result_bg_magmom.csv` と join して `result_dos_bg_magmom.csv` を作成する。

#### 入力
- `--nscf-root`（default: `NSCF`）
- `--magmom-csv`（default: `result_bg_magmom.csv`）
- `--output`（default: `result_dos_bg_magmom.csv`）

#### 処理
1. `NSCF/*/result_one_material.json` を収集。
2. `result_bg_magmom.csv` を読み、`proposal_name = basename(sample_dir)` を作る。
3. proposal 名で 1:1 join（NSCF 側主導）。
4. 出力列を固定順で作成:
   - `proposal_name`, `static_dir`, `nscf_dir`
   - `bandgap_up_eV`, `bandgap_down_eV`, `is_half_metal`
   - `magmom_total_uB`, `magmom_uB_per_atom`, `magmom_abs_sum_uB`, `magmom_abs_uB_per_atom`
   - `efermi_eV`, `n_atoms`
   - `status`, `error_message`
5. join 不成立や JSON 欠損は `status=failed` で明示。

## 7. API 事前確認タスク（実装前）
- atomate2 の以下 API を実機で `python - <<'PY'` で確認:
  - `NonSCFMaker.make(...)` の引数
  - `NonSCFSetGenerator` の `mode`, `reciprocal_density_metal`, `user_incar_settings` の受け方
  - `prev_dir` で CHGCAR を継承できるか
- API 不一致時は:
  - `StaticMaker` 系の既知動作 + powerup（`update_user_incar_settings`）で代替設計に切替。

## 8. 検証計画

### 8.1 静的チェック
- `bash -n setup_workspaces_and_submit_nscf_jobs.sh`
- `python -m py_compile ws__half_metal/collect_nscf_results.py`
- `python -m py_compile <workspace用 relax.py 雛形>`

### 8.2 軽量動作確認（ジョブ非投入）
- `DRY_RUN=1 MAX_JOBS=1 bash setup_workspaces_and_submit_nscf_jobs.sh`
- 期待:
  - workspace 1件生成
  - `static_dir.txt` と `run_vasp.sh` と `relax.py` 配置
  - `qsub` コマンドが表示される（実行されない）

### 8.3 最小実行確認（ジョブ1件）
- `MAX_JOBS=1 bash setup_workspaces_and_submit_nscf_jobs.sh`
- 完了後確認:
  - `NSCF/<proposal>/result_one_material.json`
  - `DOSCAR.gz` 生成

### 8.4 集計確認
- `python ws__half_metal/collect_nscf_results.py`
- 期待:
  - `result_dos_bg_magmom.csv` 作成
  - 1件以上 `status=ok`
  - join 失敗時は `status=failed` で理由あり

## 9. リスクと対策
- atomate2 API 差分:
  - 実装前に API introspection を実施し、必要なら設計を即時修正。
- CHGCAR 継承失敗:
  - `prev_dir` 方式が不安定な場合は workspace に CHGCAR を明示コピーする。
- scheduler 依存差分:
  - `qsub` オプションは最小限（`-v`, `-N`, `-o`）に限定。
- join キー不一致:
  - basename 正規化関数を単一化して両側で共有する。

## 10. 実装順序（作業ステップ）
1. `setup_workspaces_and_submit_nscf_jobs.sh` 作成（DRY_RUN/MAX_JOBS 付き）
2. workspace 用 `relax.py` 雛形作成（JSON 出力まで）
3. atomate2 NSCF 実行部分を実装
4. DOS 解析・half-metal 判定を組み込み
5. `collect_nscf_results.py` 実装
6. dry-run -> 1件実行 -> 集計 の順で検証
7. 使い方を `spec_dos.md` に追記（必要なら）

## 11. 完了条件
- 新規スクリプトだけで NSCF 投入・結果収集・最終 CSV 生成まで再現できる。
- `template_ws/*` と `setup_workspaces_and_submit_jobs.sh` の内容は未変更。
- `qsub` 環境での最小実行（1件）が成功し、`result_dos_bg_magmom.csv` が生成される。
