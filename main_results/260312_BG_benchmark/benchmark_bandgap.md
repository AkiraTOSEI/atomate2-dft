# Band Gap Benchmark 手順

## 目的

`reference_bandgap.csv` を真値、DFT 計算後の `band_gaps.csv` を再計算値として比較し、
valid 行だけを使った benchmark 指標を作る。

比較の最終成果物は以下。

- `mattergen_ref/comparison_valid__mattergen_mp20_full.csv`
- `mattergen_ref/comparison_valid__mattergen_mp20_full.summary.json`
- `megnet_ref/comparison_valid__megnet_mp2018_6_1_full.csv`
- `megnet_ref/comparison_valid__megnet_mp2018_6_1_full.summary.json`

## 前提

- 作業ディレクトリ: `/home/afujii/coding/atomate_dft/workspace/Codex_BG_ref`
- Python 環境: `atomate2`
- MatterGen はローカル clone を使う:
  `/home/afujii/coding/atomate_dft/mattergen`

最初に以下を実行する。

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref
source ~/.bashrc
conda activate atomate2
```

## 1. ベンチマーク用 50 構造を作る

MatterGen と MEGNet の full 用入力を作る。

```bash
python scripts/prepare_bandgap_ref_datasets.py \
  --dataset all \
  --mode full \
  --mattergen-repo-dir /home/afujii/coding/atomate_dft/mattergen \
  --download-if-missing
```

主な生成物:

- `mattergen_ref/reference_bandgap.csv`
- `mattergen_ref/proposed_poscars_bandgap/mattergen_mp20_full/material_summary.csv`
- `megnet_ref/reference_bandgap.csv`
- `megnet_ref/proposed_poscars_bandgap/megnet_mp2018_6_1_full/material_summary.csv`

件数確認:

```bash
find mattergen_ref/proposed_poscars_bandgap/mattergen_mp20_full -maxdepth 1 -name '*.vasp' | wc -l
find megnet_ref/proposed_poscars_bandgap/megnet_mp2018_6_1_full -maxdepth 1 -name '*.vasp' | wc -l
```

どちらも `50` になることを確認する。

## 2. DFT band gap 計算を投入する

### MatterGen

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/mattergen_ref
source ~/.bashrc
conda activate atomate2
bash ../setup_bandgap_workspaces_and_submit_jobs.sh
```

### MEGNet

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/megnet_ref
source ~/.bashrc
conda activate atomate2
bash ../setup_bandgap_workspaces_and_submit_jobs.sh
```

進捗確認:

```bash
qstat -u afujii
tail -n 50 /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/mattergen_ref/ws__mattergen_mp20_full/check_jobs.log
tail -n 50 /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/megnet_ref/ws__megnet_mp2018_6_1_full/check_jobs.log
```

## 3. `band_gaps.csv` を再集計して確定する

ジョブ完了後に明示的に再集計する。

### MatterGen

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/mattergen_ref/ws__mattergen_mp20_full
source ~/.bashrc
conda activate atomate2
python calculate_bandgap.py
```

### MEGNet

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref/megnet_ref/ws__megnet_mp2018_6_1_full
source ~/.bashrc
conda activate atomate2
python calculate_bandgap.py
```

この段階で使う入力は以下。

- `mattergen_ref/reference_bandgap.csv`
- `mattergen_ref/ws__mattergen_mp20_full/band_gaps.csv`
- `megnet_ref/reference_bandgap.csv`
- `megnet_ref/ws__megnet_mp2018_6_1_full/band_gaps.csv`

## 4. valid 行だけで比較表を作る

`reference_bandgap.csv` と `band_gaps.csv` を
`structure_id == mp_id` で 1 対 1 join し、`bg` が `NaN` の行を落とす。

### MatterGen

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref
source ~/.bashrc
conda activate atomate2

python scripts/build_bandgap_comparison_table.py \
  --reference-csv mattergen_ref/reference_bandgap.csv \
  --band-gaps-csv mattergen_ref/ws__mattergen_mp20_full/band_gaps.csv \
  --output-csv mattergen_ref/comparison_valid__mattergen_mp20_full.csv \
  --summary-json mattergen_ref/comparison_valid__mattergen_mp20_full.summary.json
```

### MEGNet

```bash
cd /home/afujii/coding/atomate_dft/workspace/Codex_BG_ref
source ~/.bashrc
conda activate atomate2

python scripts/build_bandgap_comparison_table.py \
  --reference-csv megnet_ref/reference_bandgap.csv \
  --band-gaps-csv megnet_ref/ws__megnet_mp2018_6_1_full/band_gaps.csv \
  --output-csv megnet_ref/comparison_valid__megnet_mp2018_6_1_full.csv \
  --summary-json megnet_ref/comparison_valid__megnet_mp2018_6_1_full.summary.json
```

## 5. benchmark で見る指標

比較表 CSV には少なくとも以下の列が入る。

- `dataset_name`
- `structure_id`
- `reference_bandgap_eV`
- `bg`
- `bandgap_error_eV`
- `abs_bandgap_error_eV`
- `cbm`
- `vbm`
- `is_direct`
- `source_material_id`
- `source_split`
- `source_index`
- `raw_source`
- `bandgap_column`
- `id_origin`
- `note`

summary JSON には少なくとも以下の情報が入る。

- `row_count`
- `total_reference_count`
- `coverage`
- `mae`
- `rmse`
- `pearson_corr`
- `mean_reference_bandgap_eV`
- `mean_dft_bandgap_eV`
- `mean_signed_error_eV`
- `max_abs_error_eV`
- `reference_bandgap_eV_percentiles`
- `dft_bandgap_eV_percentiles`
- `signed_error_eV_percentiles`
- `abs_error_eV_percentiles`

percentile は以下を出す。

- `p10`
- `p25`
- `p50`
- `median`
- `p75`
- `p90`

## 6. 結果確認

summary を確認するコマンド:

```bash
cat mattergen_ref/comparison_valid__mattergen_mp20_full.summary.json
cat megnet_ref/comparison_valid__megnet_mp2018_6_1_full.summary.json
```

比較表の件数を確認するコマンド:

```bash
python - <<'PY'
import pandas as pd

for path in [
    "mattergen_ref/comparison_valid__mattergen_mp20_full.csv",
    "megnet_ref/comparison_valid__megnet_mp2018_6_1_full.csv",
]:
    df = pd.read_csv(path)
    print(path, len(df))
PY
```

## 7. 補足

- `comparison_valid__*.csv` は valid 行だけを残す
- `band_gaps.csv` に行はあっても `bg` が `NaN` のものは benchmark から除外する
- 欠損 case の再投入と benchmark 集計は分けて扱う
