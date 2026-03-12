# spec_dos.md
半金属（half-metal候補）材料について、既存の「静的計算（static）結果ディレクトリ」を起点に **DOS 用 NSCF** を回し、DOSCAR.gz から spin別 bandgap を評価して CSV にまとめる仕様

---

## 0. 目的（今回の前提）
- Materials Project との比較は目的ではない
- half-metal（半金属）候補の **spin別 gap をできるだけまともに評価**したい
- すでに **MPGGADoubleRelaxStaticMaker 由来の静的計算結果**（CHGCAR 等が揃っている）を持っている
- なので、今回は **緩和や static をやり直さず**、静的結果を流用して **NSCF（DOS）だけ**を実行する

---

## 1. 入力（起点）
### 1.1 静的計算結果ディレクトリ
入力は構造ファイルではなく、以下の static 結果ディレクトリ群とする：

- `{cwd}/proposed_half_metal_SCF_dir/{提案材料}/`

想定：
- このディレクトリの中に static の成果物がある（例：`CHGCAR`, `CONTCAR` or `POSCAR`, `INCAR`, `KPOINTS`, `POTCAR`, `vasprun.xml` など）
- **CHGCAR がある**ので、NSCF（ICHARG=11）を簡単に回せる

> 重要：NSCF は CHGCAR がないと成立しないので、CHGCAR は必須。

### 1.2 magmom の既存集計 CSV（流用）
- `{cwd}/result_bg_magmom.csv`
  - magmom は今回 **計算しない**
  - この CSV の値を **そのまま流用**して最終 CSV に入れる
  - キーの突合（提案材料名 ↔ CSV 行の対応）は、`spec.md` と `ws_half_metal/summarize_bg_magmom.py` の実装・仕様に必ず合わせる

### 1.3 参照（既存仕様を優先）
- `spec.md`
- `ws_half_metal/summarize_bg_magmom.py`

bandgap の算出ロジック、half-metal 判定、CSV 列の意味・列順、材料キーの定義は **必ずこれらを最優先**で踏襲すること。

---

## 2. 出力
### 2.1 ワークスペース
提案材料ごとに workspace を作成して NSCF を回す。

- workspace root: `{cwd}/NSCF/{workspace}/`
  - `{workspace}` は提案材料名（= `{提案材料}`）を基本とする
  - もし同名衝突や再実行を考慮するなら suffix 付与（例：`{提案材料}__nscf1`）を許可

### 2.2 最終 CSV
- `{cwd}/result_dos_bg_magmom.csv` を作成（集計は一括）
- CSVには最低限以下の列を含める（列順・追加列は `spec.md` / `summarize_bg_magmom.py` に従う）：

必須列（あなたの要望）：
- `bandgap_up_eV`
- `bandgap_down_eV`
- `is_half_metal`
- `magmom_total_uB`
- `magmom_uB_per_atom`
- `magmom_abs_sum_uB`
- `magmom_abs_uB_per_atom`
- `efermi_eV`
- `n_atoms`

推奨（デバッグ用にあると助かる）：
- `proposal_name`（=提案材料名）
- `static_dir`（入力 static の絶対パス or 相対パス）
- `nscf_dir`（NSCF 実行先）
- `status`（ok / failed / skipped など）
- `error_message`（失敗理由の短文）

---

## 3. 実行環境
- `conda activate atomate2` を必ず使用
- VASP 実行コマンド・並列設定などは、既存の `run_vasp.sh` / atomate2 設定（`~/.atomate2.yaml` 等）に従う
- ジョブスケジューラは **PBS / qsub** を前提とし、`sbatch` は使わない

---

## 4. ジョブ投入方式（重要要件）
既存の `setup_workspaces_and_submit_jobs.sh` を参考に、以下の方針で投入する：

- `{cwd}/NSCF/{workspace}/` を材料ごとに作る
- 各 workspace で `qsub` で `run_vasp.sh` を投げる
  - 例：`qsub -v MP_ID={workspace},CAL_MODE=relax -N nscf_{workspace} run_vasp.sh`
- `run_vasp.sh` は **python スクリプト（例：relax.py）を呼んで atomate2 workflow を実行**する

今回のNSCF用に、workspace 内に置く python エントリは以下のいずれかでよい：

- 案A（推奨）：`nscf.py` を作って `run_vasp.sh` から呼ぶ
- 案B（既存と完全互換）：workspace 内に `relax.py` という名前で **NSCF専用処理**を書き、既存 run_vasp.sh を一切変えず流用する

※ “既存 run_vasp.sh が relax.py 前提”なら案Bがラク。

---

## 5. ワークフロー（1材料あたり）
### 5.1 全体像
入力は static ディレクトリなので、1材料のジョブは次の2段でよい：

1. **DOS用 NSCF（uniform）** を実行（static_dir の CHGCAR を使用）
2. **解析**：NSCF の DOSCAR.gz から bandgap_up/down と efermi を評価  
   + magmom は `result_bg_magmom.csv` から流用して結合

### 5.2 NSCF 計算（DOS向け）
#### 必須条件
- `ICHARG=11`（static の CHGCAR を固定して固有値/DOSを得る）
- `ISMEAR=-5`（tetrahedron / DOS向け）
- `LORBIT=11`（PDOS を取りたい場合）
- `NEDOS` または `DEDOS` でエネルギー分解能を確保
- `ISPIN=2`（half-metal候補なので基本はスピン分極）

#### k点密度（半金属向けの推奨）
- 半金属は EF 近傍が敏感なので、k点は “盛る” 方針
- atomate2 の `NonSCFSetGenerator(mode="uniform")` を使い、
  - `reciprocal_density_metal` を高め（例：1500〜3000）に
  - `reciprocal_density` も必要なら上げる（例：400〜800）
- どの値を採用するかは、まず `spec.md` の思想（あなたの既存設計）に合わせる

#### NBANDS
- gap 推定に必要な unoccupied band が足りないと解析が不安定になる
- `nbands_factor` を 1.2〜1.5 程度にして保険をかける（必要なら）

#### 重要：static_dir からのファイル流用
NSCFは workspace 内で回すが、入力は static_dir を参照する：

- 構造：
  - 原則 `static_dir/CONTCAR` を使用（なければ POSCAR）
- CHGCAR：
  - 必ず `static_dir/CHGCAR` を使用（コピー or 参照）
- POTCAR：
  - 原則 workspace 側で atomate2 が生成する想定でもよいが、
    “既存staticと同じポテンシャルで揃える” なら static_dir 由来を使う方針も可
  - ただし、運用が複雑になるなら POTCAR は atomate2 に任せてよい（その場合は整合性に注意）

---

## 6. 解析（bandgap / half-metal 判定）
### 6.1 bandgap の算出
- 対象：NSCF の `DOSCAR.gz`
- 手段：pymatgen を用いて DOS を読み、spin別 bandgap を計算
- 詳細：
  - **`spec.md` と `ws_half_metal/summarize_bg_magmom.py` のロジックに完全準拠**
  - “ギャップの閾値（0.0扱い）”や “DOS の扱い（平滑化・閾値）” も完全に合わせる

### 6.2 efermi
- `DOSCAR.gz` から得られる EF（efermi）を採用する
- 単位は eV

### 6.3 half-metal 判定
- `is_half_metal` は `summarize_bg_magmom.py` と同じ定義で作る
  - 例：片スピンがギャップあり、もう片方がギャップ 0（あるいは閾値以下）等

---

## 7. magmom の扱い（今回の要件）
- magmom は **NSCF結果から評価しない**
- `{cwd}/result_bg_magmom.csv` の値を流用して最終CSVへ入れる

### 7.1 なぜNSCFから取らないか（仕様として固定）
- NSCF（ICHARG=11）は自己無撞着ではないため、磁気モーメント評価には不向き
- よって今回のワークフローでは magmom を再評価しない

### 7.2 結合方法（重要）
- `result_bg_magmom.csv` の「材料キー」と、`{提案材料}` の対応は
  - `spec.md` と `ws_half_metal/summarize_bg_magmom.py` のキー定義に完全に合わせること
- 一致しない場合は：
  - `status=failed` にして原因を明記する（silent に欠損させない）

---

## 8. Codex が実装するべきもの（Deliverables）
### 8.1 workspace 作成＆submit スクリプト
- `setup_workspaces_and_submit_nscf_jobs.sh`（新規作成）
  - 既存 `setup_workspaces_and_submit_jobs.sh` を参考にする
  - 入力：`{cwd}/proposed_half_metal_SCF_dir/*/` を列挙
  - それぞれについて：
    - `{cwd}/NSCF/{workspace}/` を作成
    - workspace に `run_vasp.sh` と python エントリ（`nscf.py` or `relax.py`）を配置
    - `qsub` で `run_vasp.sh` を投げる
  - `static_dir` のパスは workspace 側に引数または設定ファイルで渡す（例：`static_dir.txt`）

### 8.2 run_vasp.sh（workspace内）
- conda を有効化して python を実行する
  - `conda activate atomate2`
- 既存 run_vasp.sh を流用できるなら流用（relax.py 前提なら workspace に relax.py を置く）
- `template_ws/*` 配下の既存ファイル内容は変更しない（コピーして利用）

### 8.3 python エントリ（workspace内で実行される）
例：`nscf.py` or `relax.py`
- 受け取る入力：
  - `static_dir`（必須）
  - `workspace_dir`（自分の cwd でも可）
- やること：
  1. static_dir から構造（CONTCAR優先）を読み込む
  2. atomate2 標準 Maker で NSCF（uniform）を作って実行
     - `NonSCFMaker` + `NonSCFSetGenerator(mode="uniform", ...)`
     - CHGCAR を使う（copy/prev_dir の扱いを確実に）
  3. NSCF 終了後に `DOSCAR` を gzip（`DOSCAR.gz` を必ず作る）
  4. 解析関数を呼んで bandgap_up/down, efermi, n_atoms, is_half_metal を作る
  5. workspace 内に中間 JSON/CSV（例：`result_one_material.json`）を保存（失敗時解析用）

### 8.4 集計スクリプト（最後に一括でCSV作成）
- `ws_half_metal/collect_nscf_results.py`（新規）
  - `{cwd}/NSCF/*/` を走査し、中間結果を集める
  - `{cwd}/result_bg_magmom.csv` を読み、キーで join
  - `{cwd}/result_dos_bg_magmom.csv` を作る
  - 欠損や失敗は `status` 列で明示

> 注意：NSCFジョブが分散実行なので、CSVの一括生成は「全ジョブ終了後に手動で1回」方式が安全。

---

## 9. Done（受け入れ条件）
- `bash setup_workspaces_and_submit_nscf_jobs.sh` で材料ごとに workspace が作成され、`qsub` で `run_vasp.sh` が投げられる
- 各 workspace の NSCF が完走すると：
  - `DOSCAR.gz` が生成される
  - bandgap_up/down, efermi, is_half_metal, n_atoms が中間結果として保存される
- 全ジョブ完了後に：
  - `python ws_half_metal/collect_nscf_results.py`
  - で `{cwd}/result_dos_bg_magmom.csv` が生成され、
    必須列が埋まっている（magmom列は result_bg_magmom.csv から流用）

---

## 10. エラーハンドリング方針（必須）
- CHGCAR がない → `skipped`（理由明記）
- DOSCAR がない / gzip できない → `failed`（理由明記）
- result_bg_magmom.csv と join できない → `failed`（silent欠損禁止）
- 解析例外（pymatgen読み込み等）→ `failed`（例外メッセージ短文化）

---

## 11. 変更禁止ファイル（今回の制約）
- `./template_ws/*` のファイル内容は変更しない
- `setup_workspaces_and_submit_jobs.sh` のファイル内容は変更しない
- 上記ファイルは参照のみ行い、必要な差分は新規ファイル（例：`setup_workspaces_and_submit_nscf_jobs.sh`）で実装する

---
