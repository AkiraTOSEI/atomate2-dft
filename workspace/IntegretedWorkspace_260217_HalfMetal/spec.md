# spec.md — ws_half_metal: spin別 bandgap（DOSCAR）+ magmom（OUTCAR/vasprun）集計

## 1. 目的（概要）
カレントディレクトリ配下の

- `ws_half_metal/Optimized_based_on_Sample-*/job_*/`

にある VASP 出力から、以下を抽出して CSV にまとめる。

- **bandgap_up / bandgap_down（eV）**：`DOSCAR.gz` の total DOS（spin up/down）から計算
- **magmom（µB/cell, µB/atom）**：`OUTCAR.gz` を主、`vasprun.xml.gz` を補助として計算・整形

出力ファイルは `result_bg_magmom.csv` とする。

---

## 2. 前提（ディレクトリ構造）
- `ws_half_metal/Optimized_based_on_Sample-*` は `ws_half_metal/relax_bandgap.py` により生成された計算結果群。
- 正常に完了していれば各 sample 直下に `job_*` ディレクトリが **少なくとも3つ**存在する想定：
  - `[構造緩和1] → [構造緩和2] → [静的計算]` の順に生成される
- **最終評価（bandgap/magmom）は最新の job（= 最後に生成された job）を静的計算とみなして行う。**

---

## 3. 「最新の job_*」の判定ルール（重要）
`job_*` は名前にタイムスタンプを含む。例：

- `job_2026-02-16-20-43-56-461250-24230`

### 3.1 ルール（必須）
1. sample 配下の `job_*` を列挙する
2. 各 `job_*` 名を以下の正規表現でパースし、**タイムスタンプから比較**して最新を決める  
   - regex:
     - `^job_(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d+)-(\d+)$`
   - key（推奨）:
     - `dt = datetime(Y,M,D,h,m,s, microsecond=int(us[:6]))`
     - tie-break: `tail_int = int(last_group)`
     - `key = (dt, tail_int)`
3. パースに失敗する `job_*` が存在する場合は、その sample について **フォールバック**として `os.stat(job_dir).st_mtime` で比較して最新を決めてよい（ただし原則はタイムスタンプ優先）。

---

## 4. 入力ファイル要件（最新 job 内）
### 4.1 必須ファイル
最新 job（静的計算とみなす）ディレクトリ内に以下が必要：

- `DOSCAR.gz`（必須）… bandgap 計算に使う
- `OUTCAR.gz`（必須）… magmom 計算の主ソース
- `vasprun.xml.gz`（必須）… magmom 計算の補助（原子数や整合性確認など）

### 4.2 `.gz` 運用ルール（必須）
- 上記3ファイルが **`.gz` で存在しない場合はエラー扱い**とする  
  （例：`DOSCAR` があるが `DOSCAR.gz` がない → エラー）
- `.gz` を必須とするのは本ワークフローの完了判定（運用ルール）であり、非 gz は未完了とみなす。

---

## 5. 抽出する量と定義
## 5.1 bandgap（spin別, DOSCAR.gz 由来）
### 5.1.1 想定（必須）
- 本パイプラインでは **スピン分極（ISPIN=2）しか存在しない前提**。
- したがって `bandgap_up` と `bandgap_down` の **両方**が計算できる必要がある。
  - down が存在しない（非分極相当）/ DOSCAR の列が不足 → **エラー扱い**

### 5.1.2 DOSCAR の読み取り範囲（必須）
- DOSCAR の **total DOS ブロック（NEDOS行）**だけを使う（部分DOSは不要）
- total DOS ブロックの各行が **5列**であることを要求する：
  - `E  DOS(up)  DOS(down)  IDOS(up)  IDOS(down)`
- 5列でない場合は **エラー扱い**

### 5.1.3 bandgap の計算方法（推奨：pymatgen Dos.get_gap）
1. `DOSCAR.gz` から以下をパースする
   - `efermi`
   - `energies`（NEDOS長）
   - `densities_up`, `densities_down`
2. `pymatgen.electronic_structure.dos.Dos` を生成：
   - `Dos(efermi=efermi, energies=energies, densities={Spin.up: densities_up, Spin.down: densities_down})`
3. スピン別にギャップを計算：
   - `bandgap_up_eV   = dos.get_gap(spin=Spin.up,   tol=TOL, abs_tol=ABS_TOL)`
   - `bandgap_down_eV = dos.get_gap(spin=Spin.down, tol=TOL, abs_tol=ABS_TOL)`

#### パラメータ（再現性のため固定）
- `TOL`：デフォルト `1e-4`（CLIで変更可能にする）
- `ABS_TOL`：デフォルト `False`（CLIで変更可能にする）

---

## 5.2 magmom（OUTCAR.gz 主 + vasprun.xml.gz 補助）
### 5.2.1 目的（MP互換寄せ）
CSVには最低限以下を出す：

- `magmom_total_uB`（µB / cell）
- `magmom_uB_per_atom`（µB / atom） = `magmom_total_uB / n_atoms`

補助的に（任意だが有用）：
- `magmom_abs_sum_uB`（各原子の |magmom| 合計, µB / cell）
- `magmom_abs_uB_per_atom`（µB / atom） = `magmom_abs_sum_uB / n_atoms`
  - AFM（total≈0だが局所モーメント大）を検出しやすくするため

### 5.2.2 取得ルール（必須）
- `OUTCAR.gz` を pymatgen でパースし、**total magnetization** を取得する：
  - `magmom_total_uB = Outcar.total_mag`（float）
- `n_atoms` は `vasprun.xml.gz` から取得する（最も堅い）：
  - `n_atoms = len(Vasprun.final_structure)`（推奨）
- （任意）局所モーメントが取れる場合：
  - `Outcar.magnetization` の `tot` を原子ごとに取り、`sum(abs(tot_i))` を `magmom_abs_sum_uB` とする

※ 静的計算（NSW=0）でも OUTCAR には最終電子状態の magnetization 情報が出るため、これを「最終状態」として扱う。

### 5.2.3 フォールバック（推奨だが任意）
- `OUTCAR.gz` のパースが失敗した場合でも `vasprun.xml.gz` から原子磁気モーメント情報が取得できる場合がある。
- ただし VASP 出力設定に依存するため、**基本は OUTCAR 必須**とし、vasprun のみで total を推定するのは「補助」に留める。
- OUTCAR が読めない場合は原則エラー扱い（NaN埋め）にする。

---

## 6. エラーハンドリング（NaN埋めルール）
各 `Optimized_based_on_Sample-*` について、以下は **エラー扱い**：

### 6.1 ディレクトリ要因
- `job_*` が 3つ未満
- 最新 job が決められない（全job名がパース不能かつ mtime取得失敗など）

### 6.2 ファイル要因（最新 job 内）
- `DOSCAR.gz` が無い（または `DOSCAR` のみ）
- `OUTCAR.gz` が無い（または `OUTCAR` のみ）
- `vasprun.xml.gz` が無い（または `vasprun.xml` のみ）

### 6.3 パース/計算要因
- DOSCAR total DOS が 5列になっていない（spin down が無い等）
- `Dos.get_gap` が例外を投げる、または数値が得られない
- OUTCAR から `total_mag` が得られない
- vasprun から `final_structure` が得られない（n_atoms不明）

### 6.4 エラー時の出力
- 数値列（bandgap, magmom など）は `NaN`
- 追跡のため `status="error"` と `error_reason`（短い理由文字列）を必ず埋める
- `sample_dir` と `static_job_dir`（最新job候補）は可能な限り埋める

---

## 7. 出力（CSV）
ファイル名：`result_bg_magmom.csv`（カレントディレクトリ直下）

列（推奨）：
- `sample_dir`（例：`ws_half_metal/Optimized_based_on_Sample-113`）
- `static_job_dir`（例：`ws_half_metal/Optimized_based_on_Sample-113/job_...`）
- `bandgap_up_eV`
- `bandgap_down_eV`
- `magmom_total_uB`
- `magmom_uB_per_atom`
- `magmom_abs_sum_uB`（任意）
- `magmom_abs_uB_per_atom`（任意）
- `efermi_eV`（DOSCAR由来）
- `n_atoms`
- `status`（`ok` / `error`）
- `error_reason`（ok の場合は空）

並び順：
- `sample_dir` の辞書順（安定化）

---

## 8. 実装方針（推奨）
### 8.1 言語・依存
- Python 3.10+
- numpy, pandas
- pymatgen
- `monty.io.zopen`（`.gz` 透過読み推奨）

### 8.2 CLI（推奨）
例：
- `python summarize_bg_magmom.py --root ws_half_metal --output result_bg_magmom.csv --tol 1e-4 --abs-tol false`

引数（推奨）：
- `--root`（default: `ws_half_metal`）
- `--output`（default: `result_bg_magmom.csv`）
- `--tol`（default: `1e-4`）
- `--abs-tol`（default: `False`）

---

## 9. テスト観点（最低限）
- job 名タイムスタンプで最新が正しく選べる（タイブレーク含む）
- job 名パース不能が混じっても mtime フォールバックで動く
- DOSCAR が 5列でない → error
- spin down が欠損 → error
- OUTCAR/vasprun が gz でない → error
- half-metal 的に片スピン gap=0, 片スピン gap>0 でも落ちずに出力される
- total≈0 でも abs_sum が大きい（AFMっぽい）ケースを検出できる（任意列）

