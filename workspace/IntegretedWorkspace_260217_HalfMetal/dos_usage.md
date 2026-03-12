# DOS/NSCF ワークフローの使い方

## 目的

この作業では、`proposed_half_metal_SCF_dir/` にある「緩和 + static 計算まで完了したディレクトリ」を入力として、

1. NSCF 計算を実行する
2. DOS からスピン別 band gap を取り出す
3. DOS 図を PDF にする

ところまでを扱う。

現在の NSCF 条件は以下。

- 構造緩和はしない
- `ICHARG=11` の NSCF のみ実行する
- `KPOINTS` は static 計算を継承する
- `NBANDS` は static 計算を継承する
- `NEDOS=2001`

## 全体の流れ

1. `template_ws/relax_bandgap.py` で relax + final static 計算を流す
2. `proposed_half_metal_SCF_dir/<proposal_name>/` に static 終了ディレクトリを集める
3. `setup_workspaces_and_submit_nscf_jobs.sh` で `NSCF/<proposal_name>/` を作成し、qsub で NSCF を投入する
4. 各 `NSCF/<proposal_name>/result_one_material.json` を `ws_half_metal/collect_nscf_results.py` で集計する
5. `describe_dos.py` で `DOSCAR.gz` を読み、`NSCF/DOS/<proposal_name>.pdf` を出力する

## 関連ファイル

### 仕様・計画

- `spec_dos.md`
  - DOS/NSCF 対応の仕様メモ
- `plan_dos.md`
  - 実装計画

### 実行用ファイル

- `template_ws/relax_bandgap.py`
  - relax 2段 + final static を作るテンプレート
  - 今回の変更で、最後の static 計算だけ `NEDOS=2001` を入れるようにした

- `setup_workspaces_and_submit_nscf_jobs.sh`
  - static 完了ディレクトリから NSCF 用 workspace を作る
  - `NSCF/<proposal_name>/` を作成し、`qsub` する
  - dry-run と件数制限に対応している前提で運用している

- `ws_half_metal/nscf.py`
  - 1材料分の NSCF 本体
  - static 側の `CHGCAR(.gz)` を使って NSCF を流す
  - `KPOINTS` と `NBANDS` は static を継承する
  - `result_one_material.json` を出力する

- `ws_half_metal/collect_nscf_results.py`
  - `NSCF/*/result_one_material.json` を集計する
  - `result_bg_magmom.csv` の磁化情報も結合して `result_dos_bg_magmom.csv` を作る

- `describe_dos.py`
  - `NSCF/*/result_one_material.json` を読み、`status=ok` のものだけ描画する
  - `DOSCAR.gz` から total DOS を読む
  - up spin は赤・正側、down spin は青・負側で 1 枚にまとめて描画する
  - 横軸は `E - E_F`
  - 出力先は `NSCF/DOS/<proposal_name>.pdf`

### テスト

- `tests/test_nscf_relax_logic.py`
  - `nscf.py` の主要ロジックを確認する
  - `INCAR` 継承、`KPOINTS` 継承、`NBANDS` 継承、`result_one_material.json` 生成などをテストする

- `tests/test_collect_nscf_results.py`
  - `collect_nscf_results.py` の CSV 集計を確認する

- `tests/test_setup_nscf_jobs.py`
  - NSCF workspace 作成と submit サマリ出力を確認する

## 入出力ディレクトリ

### 入力

- `proposed_half_metal_SCF_dir/<proposal_name>/`
  - relax + static 完了済みディレクトリ
  - `CHGCAR(.gz)`, `KPOINTS(.gz)`, `INCAR(.gz)`, `OUTCAR(.gz)` などを含む

### NSCF 実行後の出力

- `NSCF/<proposal_name>/`
  - 1材料分の NSCF workspace

- `NSCF/<proposal_name>/static_dir.txt`
  - 元にした static ディレクトリのパス

- `NSCF/<proposal_name>/result_one_material.json`
  - DOS 由来の gap 取得結果
  - 主なキー:
    - `proposal_name`
    - `static_dir`
    - `bandgap_up_eV`
    - `bandgap_down_eV`
    - `is_half_metal`
    - `efermi_eV`
    - `n_atoms`
    - `status`
    - `error_message`

- `NSCF/<proposal_name>/job_*/`
  - 実際の VASP 実行ディレクトリ
  - `DOSCAR.gz`, `OUTCAR.gz`, `vasprun.xml.gz` などが入る

- `NSCF/submit_summary.csv`
  - submit 状況の一覧
  - `proposal_name`, `static_dir`, `workspace_dir`, `status`, `job_id`, `message` を持つ

### 集計・図

- `result_dos_bg_magmom.csv`
  - DOS gap と磁化情報をまとめた最終 CSV

- `NSCF/DOS/<proposal_name>.pdf`
  - 各材料の DOS 図

## 使い方

### 0. 環境

`atomate2` の conda 環境を使う。

```bash
source ~/.bashrc
conda activate atomate2
```

### 1. NSCF workspace を dry-run で確認する

```bash
DRY_RUN=1 bash setup_workspaces_and_submit_nscf_jobs.sh
```

何を作って何を submit するかだけ確認したいときに使う。

### 2. まず 1 件だけ投入する

```bash
MAX_JOBS=1 bash setup_workspaces_and_submit_nscf_jobs.sh
```

設定確認の最初の一歩として使う。

### 3. 全件投入する

```bash
bash setup_workspaces_and_submit_nscf_jobs.sh
```

### 4. ジョブ状態を確認する

```bash
qstat -u afujii
```

特定ジョブだけ見るなら以下。

```bash
qstat -f <job_id>.jazz
```

### 5. NSCF 結果を集計する

```bash
python ws_half_metal/collect_nscf_results.py
```

既定では以下を読む。

- `NSCF/*/result_one_material.json`
- `result_bg_magmom.csv`

出力は `result_dos_bg_magmom.csv`。

### 6. DOS 図を全件描画する

```bash
python describe_dos.py
```

出力先:

- `NSCF/DOS/*.pdf`

### 7. 1 材料だけ描画する

```bash
python describe_dos.py --proposal Optimized_based_on_Sample-0182__mp-1225108__0d6d3194fb_relaxation
```

## `describe_dos.py` の補足

既定動作は以下。

- `NSCF/*/result_one_material.json` を全件走査する
- `status=ok` の材料だけ描画する
- `DOSCAR` または `DOSCAR.gz` を読む
- `E - E_F` を横軸にする
- up spin DOS は赤の正側
- down spin DOS は青の負側

主なオプション:

```bash
python describe_dos.py --proposal <proposal_name>
python describe_dos.py --nscf-root NSCF
python describe_dos.py --output-dir NSCF/DOS
python describe_dos.py --xmin -5 --xmax 5
```

## 実運用上の注意

- `describe_dos.py` は `status=ok` 以外を描画しない
- NSCF は `CHGCAR(.gz)` が無いと実行できない
- 今回の重さ・失敗要因だった `過密 KPOINTS` と `NBANDS 自動補正ループ` は、static 継承に変更して回避した
- ログに `ValueError: Unrecognised additional store name: data` が出る場合があるが、今回の実行では `result_one_material.json` が `status=ok` なら DOS 取得自体は完了していた

## 最短手順

最短では以下だけでよい。

```bash
source ~/.bashrc
conda activate atomate2
MAX_JOBS=1 bash setup_workspaces_and_submit_nscf_jobs.sh
python ws_half_metal/collect_nscf_results.py
python describe_dos.py
```

1件で問題なければ、`MAX_JOBS=1` を外して全件実行する。
