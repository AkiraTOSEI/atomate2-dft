# survey.md

## 概要

`spec.md` に基づく band gap 参照ベンチマーク開発に着手する前提で、現行コードベースを調査した。  
この workspace には、既存の VASP band gap 計算 workflow とそのテンプレートはあるが、`spec.md` が要求する dataset 取得・schema inspection・サンプリング・`reference_bandgap.csv` 生成までは未実装である。

この調査では実装変更は行っていない。追加したのは本ファイルのみ。

## 現在の構成

現時点のトップレベルはほぼ以下のみ。

- `spec.md`
- `setup_bandgap_workspaces_and_submit_jobs.sh`
- `template_ws/`
- `AGENTS.md`

現時点で存在しないもの:

- `external/mattergen/`
- `raw_megnet/`
- `mattergen_ref/`
- `megnet_ref/`
- `summarize_bandgap_ref_cal.py`
- `reference_bandgap.csv`
- `notes.md`
- `schema_inspection.md`

`template_ws/poscars/` は存在するが、中身は空だった。

また、`git status --short -- .` ではこの workspace 配下が parent repo に対して未追跡 (`??`) だった。  
つまり、この workspace 自体はまだ親 git 管理下で正式に組み込まれていない前提で見るのがよい。

## `spec.md` から見た今回の責務

`spec.md` が最低限要求している成果物は以下。

- コードベース調査結果 `survey.md`
- MatterGen / MEGNet の dataset 取得処理
- schema inspection
- 0.0-5.0 eV を 0.5 eV 幅 10 bin でサンプリングする処理
- `reference_bandgap.csv` 生成
- `proposed_poscars_bandgap/*.vasp` 出力
- downstream に合わせた `material_summary.csv` 生成
- smoke test 2 件 / full run 50 件

このうち、現状コードで直接使えそうなのは「既に `.vasp` と `material_summary.csv` が用意されている前提の DFT 実行部分」のみ。

## 現行 band gap workflow の流れ

現行コードの実フローは以下。

1. `setup_bandgap_workspaces_and_submit_jobs.sh`
2. `template_ws/submit_all_jobs_bandgap.sh`
3. `template_ws/submit_job_bandgap.sh`
4. `template_ws/run_vasp_bandgap.sh`
5. `template_ws/relax_bandgap.py`
6. `template_ws/check_jobs_completion_and_bandgap.sh`
7. `template_ws/calculate_bandgap.py`

役割を分解すると次の通り。

| ファイル | 現在の役割 |
| --- | --- |
| `setup_bandgap_workspaces_and_submit_jobs.sh` | `./proposed_poscars_bandgap/*/` の各サブディレクトリから `ws__<subdir>` を作り、`template_ws/` を丸ごとコピーして即 `submit_all_jobs_bandgap.sh` を実行する |
| `template_ws/submit_all_jobs_bandgap.sh` | `poscars/material_summary.csv` を読み、各 ID ごとに `submit_job_bandgap.sh` を呼ぶ |
| `template_ws/submit_job_bandgap.sh` | `poscars/<mp_id>.vasp` の存在を確認し、`qsub` で `run_vasp_bandgap.sh` を投入する |
| `template_ws/run_vasp_bandgap.sh` | `conda activate atomate2` 後に `python relax_bandgap.py "$MP_ID"` を実行する |
| `template_ws/relax_bandgap.py` | `poscars/<mp_id>.vasp` を読み、`MPGGADoubleRelaxStaticMaker` + static `NEDOS=2001` でローカル workflow を流す |
| `template_ws/check_jobs_completion_and_bandgap.sh` | `qstat -u afujii` を監視し、完了後 `python calculate_bandgap.py` を実行する |
| `template_ws/calculate_bandgap.py` | `material_summary.csv["mp_id"]` を順に読み、最新 static `vasprun.xml.gz` から band gap を取り `band_gaps.csv` を出力する |

## 現行 workflow が前提にしている入出力

### `proposed_poscars_bandgap` の現在の期待形

root launcher は flat な `.vasp` 群を期待していない。  
`setup_bandgap_workspaces_and_submit_jobs.sh` は `./proposed_poscars_bandgap/*/` のような「サブディレクトリ群」を前提にしている。

実質的には以下の形が必要。

```text
./proposed_poscars_bandgap/<case_name>/
  material_summary.csv
  <structure_id>.vasp
  <structure_id>.vasp
  ...
```

その `<case_name>` ディレクトリ全体が `ws__<case_name>/poscars/` にコピーされる。

これは `spec.md` に書かれた `<DATASET_WS>/proposed_poscars_bandgap/*.vasp` という表現とは少しずれている。  
`spec.md` の dataset workspace モデルと、現在の root launcher の multi-case fan-out モデルはまだ一致していない。

### `material_summary.csv` について確認できた事実

現行 reader から確認できた必須条件は以下。

- `template_ws/submit_all_jobs_bandgap.sh` は header 名を見ず、CSV の 3 列目を `mp_id` 相当として読む
- `template_ws/calculate_bandgap.py` は pandas で `mp_id` 列を名前参照して読む
- `template_ws/compute_convex_hull.py` は `mp_id` 列に加えて `source` または `source_type` 列も要求する

つまり band gap workflow に限れば、少なくとも以下が確定している。

- `mp_id` 列は必要
- `mp_id` は 3 列目に置く必要がある

一方で、1 列目・2 列目の名前と意味は、band gap workflow 単体からは確定できない。  
ただし将来 `compute_convex_hull.py` まで同じ adapter を使い回すなら、`source` 列も最初から持たせた方が整合的である。

### ID / ファイル名の制約

現行 workflow では ID は以下にそのまま使われる。

- `poscars/<mp_id>.vasp`
- `<mp_id>_relaxation/`
- PBS job 名 `relax_<mp_id>`
- `band_gaps.csv` の `mp_id`

したがって `spec.md` の「filesystem-safe な `structure_id`」という要求は妥当で、現行コードとの整合も取れている。  
特に空白・`/`・長すぎる文字列は避けるべきである。

## 既存コードで再利用できる部分

そのまま、または軽微な adapter 追加で再利用できそうな部分は以下。

- `setup_bandgap_workspaces_and_submit_jobs.sh`
- `template_ws/submit_all_jobs_bandgap.sh`
- `template_ws/submit_job_bandgap.sh`
- `template_ws/run_vasp_bandgap.sh`
- `template_ws/relax_bandgap.py`
- `template_ws/check_jobs_completion_and_bandgap.sh`
- `template_ws/calculate_bandgap.py`
- `template_ws/dft_db.py` の `_latest_vasprun_in_relax`

要するに「POSCAR 群と `material_summary.csv` を渡せば VASP 計算を流す」部分はすでにある。

## `spec.md` に対して未実装の部分

現時点で不足しているのは主に dataset preparation 側である。

- MatterGen repo の取得と raw CSV 探索
- MEGNet raw JSON の取得
- MEGNet の mandatory schema inspection
- MatterGen / MEGNet の band gap 列の numeric 化と欠損除外
- 0.0-5.0 eV / 10 bin / seed=42 のサンプリング
- CIF から `Structure.from_str(..., fmt="cif")` する処理
- `reference_bandgap.csv` 生成
- `notes.md` / `schema_inspection.md` 出力
- `material_summary.csv` 自動生成
- smoke test 用 2 件選定

`spec.md` の変数で挙がっている `summarize_bandgap_ref_cal.py` も、この workspace には存在しない。

## `spec.md` と現行コードの主なギャップ

### 1. dataset workspace モデルの不一致

`spec.md` は `<MATTERGEN_WS>` と `<MEGNET_WS>` を分ける前提だが、現行 launcher は root 直下の `proposed_poscars_bandgap/<subdir>/` を複数展開するモデルである。  
今後は以下のどちらかを決める必要がある。

- dataset workspace ごとに launcher を実行する形へ寄せる
- root launcher を dataset workspace モデルに合わせて変える

まだ現時点では設計が固まっていない。

### 2. `reference_bandgap.csv` 系が完全に未実装

現行コードは「再計算後の band gap を `band_gaps.csv` に出す」までで、参照値との join 元になる `reference_bandgap.csv` を扱っていない。

### 3. 出力ファイル名のズレ

`spec.md` では将来的に `reference_bandgap.csv` と再計算後の `band_gap.csv` を `structure_id` で join する想定だが、現行コードの出力名は `band_gaps.csv` である。  
命名は後で揃える必要がある。

### 4. smoke test / dry-run しにくい

AGENTS の方針では job 投入系は dry-run 優先だが、現行 `setup_bandgap_workspaces_and_submit_jobs.sh` は workspace 作成後に即 `submit_all_jobs_bandgap.sh` を実行する。  
また `submit_all_jobs_bandgap.sh` には 1 件で止める `break` がコメントアウトで残っているだけで、引数や環境変数で安全に smoke test 件数を制御する仕組みは無い。

### 5. 環境依存が強い

現行スクリプトには以下の固定値がある。

- `qstat -u afujii`
- `JOBFLOW_CONFIG_FILE=/home/afujii/atomate2/config/jobflow.yaml`
- `DB_PATH=/home/afujii/coding/atomate_dft/data/DFT_result.json`
- `RELAXED_POSCAR_DIR=/home/afujii/coding/atomate_dft/data/DFT_relaxed`

このため、dataset preparation 側を作っても、実ジョブ投入は今の実行環境前提のままである。

### 6. bandgap 用 Python workflow は skip / DB 登録を使っていない

`template_ws/relax_bandgap.py` には `should_skip()` と `record_static_energy_to_db` の import があるが、`relax.py` と違って実際には呼ばれていない。  
つまり band gap workflow 側は、現状では「既存 DB を見てスキップする」「結果を DFT DB に登録する」という経路を通っていない。

これは参照値ベンチマークの実装とは独立だが、現行コードの性格を理解するうえで重要である。

### 7. MP 由来の名残が残っている

bandgap workflow はすでに `poscars/<mp_id>.vasp` を直接読むため、`download_poscar.py` は実質不要である。  
ただしコメントやエラーメッセージには「Materials Project からダウンロード」という前提がまだ残っている。

## 実装に向けた判断ポイント

実装前に決めるべき点は以下。

- `spec.md` の dataset workspace 単位で進めるか、現行 root launcher の case-subdir 単位に寄せるか
- `material_summary.csv` を band gap 用最小 schema にするか、`compute_convex_hull.py` 互換の `source` 列まで含めるか
- 再計算結果のファイル名を `band_gaps.csv` のまま使うか、`spec.md` に合わせて後で揃えるか
- smoke test 2 件を job 投入前段だけで確認するか、既存 launcher に最小限の制御を足すか

## 現時点の結論

現行コードベースは「参照データから `.vasp` と `material_summary.csv` を作った後の DFT 実行部分」はすでに持っている。  
一方で、今回の `spec.md` で本質的に必要なのはその前段、つまり MatterGen / MEGNet からの dataset extraction と reference metadata 生成であり、そこは未実装である。

従って、次の実装フェーズでは以下を主対象にするのが自然である。

- dataset 取得と schema inspection
- 候補選定と POSCAR 書き出し
- `reference_bandgap.csv` / `notes.md` / `schema_inspection.md` / `material_summary.csv` 生成
- 現行 launcher と dataset workspace モデルの接続整理
